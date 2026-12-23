<#
Construeix la memòria del TFG en Word a partir de la plantilla oficial (plantillaTFG.dot)
i del text de memoria/font/memoria.txt.

Ús (des de l'arrel del projecte):
    powershell -ExecutionPolicy Bypass -File memoria\font\construir_memoria.ps1

Genera memoria\Memoria-TFG.docx i memoria\Memoria-TFG.pdf. Necessita Microsoft Word.

Format de memoria.txt:
    @PORTADA / @RESUM_CA / @RESUM_ES / @RESUM_EN / @COS     seccions
    # / ## / ###          títols de nivell 1, 2 i 3 (numerats per la plantilla)
    - text                element de llista
    1. text               element de llista numerada
    [FIG fitxer.png | peu | amplada_cm]
    [TAULA peu]  seguit de files "| a | b | c" (la primera és la capçalera; "#" i "#OK" pinten la cel·la)
    [EQ fórmula | n]      equació centrada i numerada
    [CODI] ... [/CODI]    codi font
    [REF] text            referència bibliogràfica (sagnat francès)
    **text**              negreta
#>
param(
    [string]$Root = (Resolve-Path "$PSScriptRoot\..\..").Path,
    [int]$MaxChapters = 99,      # per depurar: només els primers N capítols
    [switch]$SkipFigures,
    [switch]$SkipTables,
    [switch]$SkipFields,
    [switch]$SkipCover,
    [switch]$SkipResum,
    [switch]$SaveEarly,
    [string]$OutName = "Memoria-TFG"
)
$ErrorActionPreference = "Stop"

# Rutes com a [string] pla: Join-Path retorna un PSObject, i passat a SaveAs2 (paràmetre per
# referència) fa que Word es quedi penjat en desar.
[string]$template = Join-Path $Root "memoria\plantilla\plantillaTFG.dot"
[string]$source   = Join-Path $Root "memoria\font\memoria.txt"
[string]$figDir   = Join-Path $Root "memoria\figures"
[string]$outDocx  = Join-Path $Root "memoria\$OutName.docx"
[string]$outPdf   = Join-Path $Root "memoria\$OutName.pdf"

# ------------------------------------------------------------------ llegir el text font
$lines = Get-Content $source -Encoding UTF8
$sections = @{}
$current = $null
foreach ($l in $lines) {
    if ($l -match '^@(\w+)\s*$') { $current = $Matches[1]; $sections[$current] = New-Object System.Collections.ArrayList; continue }
    if ($current) { [void]$sections[$current].Add($l) }
}
$cover = @{}
foreach ($l in $sections["PORTADA"]) { if ($l -match '^(\w+):\s*(.*)$') { $cover[$Matches[1]] = $Matches[2].Trim() } }
function Join-Block($name) { (($sections[$name] | Where-Object { $_.Trim() }) -join " ").Trim() }

# ------------------------------------------------------------------ constants de Word
$wdStyleNormal = -1; $wdStyleHeading1 = -2; $wdStyleHeading2 = -3; $wdStyleHeading3 = -4; $wdStyleCaption = -35
$wdPageBreak = 7; $wdStory = 6; $wdFieldEmpty = -1
$wdAlignCenter = 1; $wdTabCenter = 1; $wdTabRight = 2
$cm = 28.3465

$logFile = Join-Path $Root "memoria\font\construir.log"
try { [IO.File]::WriteAllText($logFile, "", [Text.Encoding]::UTF8) } catch { }
function Log([string]$m) {
    $line = "{0:HH:mm:ss} {1}" -f (Get-Date), $m
    Write-Host $line
    try { [IO.File]::AppendAllText($logFile, $line + "`r`n", [Text.Encoding]::UTF8) } catch { }  # el registre no ha d'aturar mai la construcció
}

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$word.ScreenUpdating = $false
$word.Options.CheckSpellingAsYouType = $false
$word.Options.CheckGrammarAsYouType = $false
try {
    Log "Word obert"
    # Word bloqueja crear documents des d'un .dot antic, i un .dot obert no es pot desar com a .docx:
    # primer el convertim a .dotx i després creem un document nou a partir d'aquesta plantilla.
    $templateX = [IO.Path]::ChangeExtension($template, ".dotx")
    if (-not (Test-Path $templateX)) {
        $t = $word.Documents.Open($template, $false, $true)
        $t.SaveAs2($templateX, 14)
        $t.Close($false)
        Log "Plantilla convertida a .dotx"
    }
    $doc = $word.Documents.Add($templateX)
    $doc.ShowSpellingErrors = $false
    $doc.ShowGrammaticalErrors = $false
    Log "Plantilla oberta"
    if ($SaveEarly) {
        [string]$early = Join-Path $Root "memoria\font\prova_inicial.docx"
        $doc.SaveAs2($early, 12)
        Log "Desat inicial correcte"
    }
    # Els peus es numeren amb camps SEQ directament: no cal afegir etiquetes a Word,
    # que modificaria la plantilla Normal i faria aparèixer un diàleg en tancar.

    # -------------------------------------------------------------- portada (secció 1)
    $map = @{
        "Nom de l'alumne"                          = $cover["nom"]
        "TÍTOL DEL TREBALL FI DE GRAU"             = $cover["titol"]
        "dirigit per Nom del director del projecte" = $cover["director"]
        "Grau d'Enginyeria Informàtica/Telemàtica" = $cover["grau"]
        "Tarragona"                                = $cover["ciutat"]
        "2018"                                     = $cover["any"]
    }
    foreach ($p in $doc.Sections.Item(1).Range.Paragraphs) {
        if ($SkipCover) { break }
        $t = $p.Range.Text.Trim()
        $t2 = $t.Replace([string][char]0x2019, "'")
        if ($map.ContainsKey($t2)) {
            $r = $p.Range
            $r.MoveEnd(1, -1) | Out-Null
            $r.Text = $map[$t2]
        }
    }

    # -------------------------------------------------------------- resums (secció 2)
    $resums = @(
        @{ start = "Descripció del projecte"; text = (Join-Block "RESUM_CA") },
        @{ start = "Descripción del proyecto"; text = (Join-Block "RESUM_ES") },
        @{ start = "Project summary";          text = (Join-Block "RESUM_EN") }
    )
    foreach ($rs in $resums) {
        if ($SkipResum) { break }
        $paras = @($doc.Sections.Item(2).Range.Paragraphs)
        for ($i = 0; $i -lt $paras.Count; $i++) {
            if ($paras[$i].Range.Text.Trim().StartsWith($rs.start)) {
                # esborrar les dues línies d'instruccions que hi ha a sota
                $paras[$i + 2].Range.Delete() | Out-Null
                $paras[$i + 1].Range.Delete() | Out-Null
                $r = $paras[$i].Range
                $r.MoveEnd(1, -1) | Out-Null
                $r.Text = $rs.text
                $paras[$i].Alignment = 3  # justificat
                break
            }
        }
    }

    # -------------------------------------------------------------- cos (secció 4): esborrar l'exemple
    $body = $doc.Sections.Item(4).Range
    $startPos = $null
    foreach ($p in $body.Paragraphs) {
        if ($p.OutlineLevel -eq 1) { $startPos = $p.Range.Start; break }
    }
    if ($null -eq $startPos) { throw "No s'ha trobat el primer títol de la plantilla" }
    $doc.Range($startPos, $doc.Content.End - 1).Delete() | Out-Null

    $sel = $word.Selection
    $sel.EndKey($wdStory) | Out-Null
    $script:firstChapter = $true

    function Set-Style($style) { $sel.Style = $doc.Styles.Item($style) }

    function Add-Para([string]$text, $style = $wdStyleNormal) {
        Set-Style $style
        $sel.ParagraphFormat.Reset() | Out-Null
        $sel.Font.Reset() | Out-Null
        $sel.TypeText($text)
        $sel.TypeParagraph()
    }

    function Add-Heading([int]$level, [string]$text) {
        # L'estil Títol 1 de la plantilla ja comença pàgina nova: no cal afegir cap salt.
        if ($level -eq 1) { Log "Capítol: $text" }
        $style = @{ 1 = $wdStyleHeading1; 2 = $wdStyleHeading2; 3 = $wdStyleHeading3 }[$level]
        Add-Para $text $style
    }

    function Add-Caption([string]$label, [string]$text) {
        Set-Style $wdStyleCaption
        $sel.TypeText("$label ")
        [void]$sel.Fields.Add($sel.Range, $wdFieldEmpty, "SEQ $label \* ARABIC", $false)
        $sel.TypeText(". $text")
        $sel.ParagraphFormat.KeepWithNext = $true    # el peu no es pot separar de la taula
        $sel.TypeParagraph()
        Set-Style $wdStyleNormal
        $sel.ParagraphFormat.KeepWithNext = $false
    }

    function Add-Figure([string]$file, [string]$caption, [double]$widthCm) {
        Set-Style "Imagen"
        $sel.ParagraphFormat.Alignment = $wdAlignCenter
        $sel.ParagraphFormat.KeepWithNext = $true
        [string]$img = Join-Path $figDir $file
        $shape = $sel.InlineShapes.AddPicture($img, $false, $true)
        $shape.LockAspectRatio = -1
        $shape.Width = $widthCm * $cm
        $sel.TypeParagraph()
        Add-Caption "Figura" $caption
    }

    function Add-Table([string]$caption, $rows) {
        Add-Caption "Taula" $caption
        $cells = @($rows | ForEach-Object { ,@(($_ -split '\|') | Select-Object -Skip 1 | ForEach-Object { $_.Trim() }) })
        $ncol = $cells[0].Count
        $t = $doc.Tables.Add($sel.Range, $cells.Count, $ncol)
        $t.Borders.Enable = 1
        $t.Range.Font.Size = 10
        $t.Range.ParagraphFormat.SpaceBefore = 2
        $t.Range.ParagraphFormat.SpaceAfter = 2
        $t.Range.ParagraphFormat.Alignment = 0
        for ($r = 0; $r -lt $cells.Count; $r++) {
            for ($c = 0; $c -lt $ncol; $c++) {
                $v = if ($c -lt $cells[$r].Count) { $cells[$r][$c] } else { "" }
                $cell = $t.Cell($r + 1, $c + 1)
                if ($v -eq "#")   { $cell.Shading.BackgroundPatternColor = 12611584 ; $v = "" }   # blau (BGR)
                if ($v -eq "#OK") { $cell.Shading.BackgroundPatternColor = 5287936  ; $v = "" }   # verd (BGR)
                $cell.Range.Text = $v
            }
        }
        $t.Rows.Item(1).Range.Font.Bold = $true
        $t.Rows.Item(1).Shading.BackgroundPatternColor = 15132390  # gris clar
        $t.Rows.Item(1).HeadingFormat = -1
        # cada fila (menys l'última) es manté amb la següent perquè les taules curtes no es parteixin
        if ($cells.Count -le 15) { $t.Range.ParagraphFormat.KeepWithNext = $true; $t.Rows.Item($cells.Count).Range.ParagraphFormat.KeepWithNext = $false }
        $t.AutoFitBehavior(1)   # al contingut
        $t.AutoFitBehavior(2)   # a la finestra
        $sel.EndKey($wdStory) | Out-Null
        Set-Style $wdStyleNormal
        $sel.TypeParagraph()
    }

    function Add-Equation([string]$formula, [string]$n) {
        Set-Style $wdStyleNormal
        $sel.ParagraphFormat.TabStops.ClearAll()
        [void]$sel.ParagraphFormat.TabStops.Add(7.75 * $cm, $wdTabCenter)
        [void]$sel.ParagraphFormat.TabStops.Add(15.5 * $cm, $wdTabRight)
        $sel.TypeText("`t$formula`t($n)")
        $sel.TypeParagraph()
        $sel.ParagraphFormat.TabStops.ClearAll()
    }

    # -------------------------------------------------------------- recórrer el cos
    $bodyLines = $sections["COS"]
    $i = 0
    $chapters = 0
    while ($i -lt $bodyLines.Count) {
        $l = $bodyLines[$i]
        if ($l.Trim() -eq "") { $i++; continue }
        if ($l -match '^# ') { $chapters++; if ($chapters -gt $MaxChapters) { break } }

        if ($l -match '^\[TAULA (.+)\]$') {
            $caption = $Matches[1]; $rows = @(); $i++
            while ($i -lt $bodyLines.Count -and $bodyLines[$i].StartsWith("|")) { $rows += $bodyLines[$i]; $i++ }
            if (-not $SkipTables) { Add-Table $caption $rows }
            continue
        }
        if ($l -match '^\[FIG ([^|]+)\|([^|]+)\|\s*([\d.]+)\s*\]$') {
            if (-not $SkipFigures) { Add-Figure $Matches[1].Trim() $Matches[2].Trim() ([double]$Matches[3]) }
            $i++; continue
        }
        if ($l -match '^\[EQ (.+)\|\s*(\d+)\s*\]$') { Add-Equation $Matches[1].Trim() $Matches[2]; $i++; continue }
        if ($l -eq "[CODI]") {
            $i++
            while ($bodyLines[$i] -ne "[/CODI]") { Add-Para $bodyLines[$i] "Codi font"; $i++ }
            $i++; continue
        }
        if ($l -match '^\[REF\] (.+)$') {
            Add-Para $Matches[1] $wdStyleNormal
            $pf = $sel.Paragraphs.Item(1).Previous(1).Format
            $pf.LeftIndent = 1.25 * $cm; $pf.FirstLineIndent = -1.25 * $cm; $pf.Alignment = 0
            $i++; continue
        }
        if ($l -match '^### (.+)$') { Add-Heading 3 $Matches[1]; $i++; continue }
        if ($l -match '^## (.+)$')  { Add-Heading 2 $Matches[1]; $i++; continue }
        if ($l -match '^# (.+)$')   { Add-Heading 1 $Matches[1]; $i++; continue }
        if ($l -match '^- (.+)$')   { Add-Para $Matches[1] "Item"; $i++; continue }
        if ($l -match '^(\d+)\. (.+)$') {
            Add-Para ("$($Matches[1]).`t$($Matches[2])") $wdStyleNormal
            $pf = $sel.Paragraphs.Item(1).Previous(1).Format
            $pf.LeftIndent = 0.75 * $cm; $pf.FirstLineIndent = -0.75 * $cm
            $pf.TabStops.ClearAll(); [void]$pf.TabStops.Add(0.75 * $cm)
            $i++; continue
        }
        if ($l.StartsWith("[Pendent")) {
            Add-Para $l $wdStyleNormal
            $sel.Paragraphs.Item(1).Previous(1).Range.Font.Italic = $true
            $i++; continue
        }
        Add-Para $l $wdStyleNormal
        $i++
    }

    # -------------------------------------------------------------- negretes **text**
    Log "Cos escrit; aplicant negretes"
    $find = $doc.Content.Find
    $find.ClearFormatting(); $find.Replacement.ClearFormatting()
    $find.Replacement.Font.Bold = $true
    [void]$find.Execute('\*\*(*)\*\*', $false, $false, $true, $false, $false, $true, 1, $true, '\1', 2)

    # -------------------------------------------------------------- índexs i camps
    Log "Actualitzant camps i índexs"
    $word.ScreenUpdating = $true
    if (-not $SkipFields) {
        $doc.Fields.Update() | Out-Null
        foreach ($toc in $doc.TablesOfContents) { $toc.Update() }
        foreach ($tof in $doc.TablesOfFigures) { $tof.Update() }
    }
    Log "Índexs actualitzats; desant .docx"

    $doc.AttachedTemplate = ''    # si no, el .docx porta la ruta local de la plantilla
    $doc.SaveAs2($outDocx, 12)   # wdFormatXMLDocument (.docx)
    Log "Desat: $outDocx; exportant PDF"
    $doc.ExportAsFixedFormat($outPdf, 17)
    Log "Desat: $outPdf"
    Log ("Pàgines: " + $doc.ComputeStatistics(2) + " · Paraules: " + $doc.ComputeStatistics(0))
    $doc.Close($false)
    Log "FET"
} finally {
    try { $word.NormalTemplate.Saved = $true } catch { }   # que no pregunti si es desa la plantilla Normal
    $word.Quit()
}
