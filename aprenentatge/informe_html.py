"""HTML de l'informe de partida (aprenentatge/informe.py prepara les dades).

Una sola pàgina autònoma: sense fitxers ni connexions externes (funciona sense internet i no
envia res enlloc), amb mode fosc, apta per imprimir i navegable amb el teclat. La gràfica és
un SVG fet aquí mateix; el text que ve del log (noms, espècies) sempre s'escapa, i el poc
JavaScript que hi ha (el detall de cada torn a la gràfica) l'insereix amb textContent.

Colors (paleta validada per a daltonisme, modes clar i fosc): la línia de la probabilitat és
la sèrie 1 (blau); la sort a favor i en contra, les sèries 3 (aqua) i 2 (taronja); les decisions
marcades fan servir els colors d'estat (avís, seriós, crític), sempre amb el símbol i el nom.
"""

from __future__ import annotations

import html
import json
import re

from aprenentatge.informe import DECISION_LABELS, capital, de, elides, per, shown_loss
from aprenentatge.qualitat import ATTACK_TRUST, LOSS_TRUST

MON_RE = re.compile("\x01(p[12])\x02([^\x03]*)\x03")
SEVERITY = {"imprecisió": "avis", "error": "serios", "errada greu": "critic"}
PART_NAMES = {"decisio": "La teva decisió", "rival": "La jugada del rival", "atzar": "Atzar i altres",
              "resta": "El rival i l'atzar", "entrada": "Qui has fet entrar"}
PART_HELP = {
    "decisio": "La diferència entre la teva opció i la millor (mai és positiva).",
    "rival": "Com t'ha anat la jugada que ha fet el rival respecte del que se n'esperava.",
    "atzar": "El que ha passat respecte del que s'esperava amb les dues jugades: crítics, fallades, "
             "el marge de dany i el que el simulador no preveu.",
    "resta": "La jugada del rival i l'atzar junts (el rival ha fet una cosa que encara no s'havia vist).",
    "entrada": "Després del KO: la diferència entre el Pokémon que has triat i el millor que podia entrar.",
}

CSS = """
:root {
  color-scheme: light;
  --page: #f9f9f9; --surface: #ffffff; --ink: #191919; --ink-2: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --serie: #257de0; --sort-favor: #00b894; --sort-contra: #f47230;
  --pos: #257de0; --neg: #ec4647; --neutre: #efefef;
  --avis: #fbb315; --serios: #f18a59; --critic: #dc3c3d; --bo: #0aac23; --bo-text: #006c10;
  --wash: rgba(37,125,224,0.10);
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --serie: #338ced; --sort-favor: #00a888; --sort-contra: #e76624;
    --pos: #338ced; --neg: #eb6263; --neutre: #383838; --bo-text: #53c556;
    --wash: rgba(51,140,237,0.12);
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
  --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
  --serie: #338ced; --sort-favor: #00a888; --sort-contra: #e76624;
  --pos: #338ced; --neg: #eb6263; --neutre: #383838; --bo-text: #53c556;
  --wash: rgba(51,140,237,0.12);
}
* { box-sizing: border-box; }
html { background: var(--page); }
body { margin: 0; color: var(--ink); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 920px; margin: 0 auto; padding: 28px 20px 48px; }
h1 { font-size: 28px; line-height: 1.2; margin: 4px 0 6px; font-weight: 650; }
h2 { font-size: 19px; margin: 0 0 4px; font-weight: 650; }
h3 { font-size: 15px; margin: 0; font-weight: 650; }
p { margin: 0 0 8px; }
a { color: inherit; }
.sobre, .sub, .nota { color: var(--ink-2); }
.sobre { font-size: 13px; margin: 0; }
.sub { font-size: 13.5px; margin-bottom: 14px; }
.nota { font-size: 13px; }
.targeta { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin: 16px 0; }
.titular p { font-size: 16px; margin-bottom: 6px; }
.etiqueta-resultat { display: inline-block; font-size: 13px; font-weight: 650; padding: 2px 10px; border-radius: 999px;
  border: 1px solid var(--border); vertical-align: 4px; margin-right: 6px; }
.etiqueta-resultat .marca { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; vertical-align: 1px; }
.victoria .marca { background: var(--bo); } .derrota .marca { background: var(--critic); } .empat .marca { background: var(--ink-2); }

.rajoles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }
.rajola { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
.rajola .nom { font-size: 13px; color: var(--ink-2); }
.rajola .valor { font-size: 30px; font-weight: 600; line-height: 1.15; margin: 2px 0; }
.rajola.principal .valor { font-size: 44px; }
.rajola .detall { font-size: 12.5px; color: var(--ink-2); }
.rajola .valor .triangle { vertical-align: 0.18em; margin: 0 4px 0 2px; }
.rajola .valor .sep { display: inline-block; width: 14px; }
@media (max-width: 720px) { .rajoles { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

.grafic { position: relative; overflow-x: auto; }
.grafic svg { display: block; width: 100%; min-width: 560px; height: auto; font-family: inherit; }
.grafic .eix text { fill: var(--ink-2); font-size: 12px; font-variant-numeric: tabular-nums; }
.grafic .graella { stroke: var(--grid); stroke-width: 1; }
.grafic .base { stroke: var(--axis); stroke-width: 1; }
.grafic .referencia { stroke: var(--ink-2); stroke-width: 1.5; stroke-dasharray: 6 4; }
.grafic .area { fill: var(--wash); }
.grafic .linia { fill: none; stroke: var(--serie); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.grafic .final { fill: var(--serie); stroke: var(--surface); stroke-width: 2; }
.grafic .etiqueta-final { fill: var(--ink); font-size: 12.5px; font-weight: 600; }
.grafic .marca-decisio { stroke: var(--surface); stroke-width: 2; }
.grafic .simbol { fill: var(--ink); font-size: 11.5px; font-weight: 700; text-anchor: middle; }
.grafic .simbol, .grafic .etiqueta-final, .grafic .moment text {
  paint-order: stroke; stroke: var(--surface); stroke-width: 3px; stroke-linejoin: round; }
.grafic .moment circle { fill: var(--surface); stroke: var(--ink); stroke-width: 1.5; }
.grafic .moment text { fill: var(--ink); font-size: 11px; font-weight: 700; text-anchor: middle; }
.grafic .sort-favor { fill: var(--sort-favor); } .grafic .sort-contra { fill: var(--sort-contra); }
.grafic .creu { stroke: var(--ink-2); stroke-width: 1; visibility: hidden; }
.grafic a.punt rect { fill: transparent; }
.grafic a.punt:focus { outline: none; }
.grafic a.punt:focus rect { fill: var(--wash); }
.tooltip { position: absolute; top: 8px; min-width: 190px; max-width: 290px; pointer-events: none; background: var(--surface);
  border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; font-size: 13px; box-shadow: 0 4px 18px rgba(0,0,0,0.12); }
.tooltip .t-valor { font-size: 17px; font-weight: 650; }
.tooltip .t-fila { color: var(--ink-2); }
.tooltip .t-fila b { color: var(--ink); font-weight: 600; }
.llegenda { display: flex; flex-wrap: wrap; gap: 6px 18px; list-style: none; padding: 0; margin: 10px 0 0; font-size: 12.5px; color: var(--ink-2); }
.llegenda li { display: inline-flex; align-items: center; gap: 6px; }
.clau-linia { display: inline-block; width: 18px; height: 2px; background: var(--serie); border-radius: 1px; }
.clau-punt { display: inline-block; width: 10px; height: 10px; border-radius: 50%; }
.clau-moment { display: inline-flex; width: 16px; height: 16px; border-radius: 50%; border: 1.5px solid var(--ink);
  align-items: center; justify-content: center; font-size: 10px; font-weight: 700; color: var(--ink); }
.triangle { display: inline-block; width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; }
.triangle.favor { border-bottom: 8px solid var(--sort-favor); }
.triangle.contra { border-top: 8px solid var(--sort-contra); }
.avis-bg { background: var(--avis); } .serios-bg { background: var(--serios); } .critic-bg { background: var(--critic); }

.moments { display: grid; gap: 12px; }
.moment-c { border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }
.moment-c header { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin-bottom: 6px; }
.num { display: inline-flex; width: 22px; height: 22px; border-radius: 50%; border: 1.5px solid var(--ink);
  align-items: center; justify-content: center; font-size: 12px; font-weight: 700; }
.canvi { font-variant-numeric: tabular-nums; color: var(--ink-2); }
.canvi b { color: var(--ink); }
.fletxa { display: inline-block; width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; margin-right: 4px; vertical-align: 1px; }
.fletxa.puja { border-bottom: 7px solid var(--pos); } .fletxa.baixa { border-top: 7px solid var(--neg); }
.parts { display: grid; grid-template-columns: minmax(150px, 220px) 1fr 52px; gap: 6px 10px; align-items: center; margin: 10px 0 4px; font-size: 13px; }
.parts .p-nom { color: var(--ink-2); }
.parts .p-barra { position: relative; height: 10px; }
.parts .p-barra::before { content: ""; position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: var(--axis); }
.parts .p-barra i { position: absolute; top: 0; height: 10px; }
.parts .p-barra i.pos { left: 50%; background: var(--pos); border-radius: 0 4px 4px 0; }
.parts .p-barra i.neg { right: 50%; background: var(--neg); border-radius: 4px 0 0 4px; }
.parts .p-valor { text-align: right; font-variant-numeric: tabular-nums; }

.decisio-c { border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }
.decisio-c header { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin-bottom: 8px; }
.insignia { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 650; padding: 2px 9px 2px 6px;
  border-radius: 999px; border: 1px solid var(--border); }
.insignia .punt-estat { width: 10px; height: 10px; border-radius: 50%; }
.insignia.bo { color: var(--bo-text); }
.opcions { display: grid; grid-template-columns: minmax(140px, 230px) 1fr 46px; gap: 5px 10px; align-items: center; margin: 10px 0; font-size: 13px; }
.opcions .o-nom { overflow-wrap: anywhere; }
.opcions .o-nom small { color: var(--ink-2); margin-left: 6px; }
.opcions .o-barra { height: 10px; }
.opcions .o-barra i { display: block; height: 10px; background: var(--serie); border-radius: 0 4px 4px 0; min-width: 2px; }
.opcions .o-valor { text-align: right; font-variant-numeric: tabular-nums; }
.perque { margin: 6px 0; }
table.totes { width: 100%; border-collapse: collapse; font-size: 13.5px; }
table.totes th, table.totes td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--grid); vertical-align: top; }
table.totes th { color: var(--ink-2); font-weight: 600; font-size: 12.5px; }
table.totes td.n { font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }

details.torn { border-bottom: 1px solid var(--grid); }
details.torn summary { cursor: pointer; padding: 10px 4px; display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: baseline; list-style: none; }
details.torn summary::-webkit-details-marker { display: none; }
details.torn summary::before { content: "▸"; color: var(--ink-2); width: 10px; }
details.torn[open] summary::before { content: "▾"; }
details.torn summary .s-torn { font-weight: 650; min-width: 62px; }
details.torn summary .s-acc { color: var(--ink-2); }
details.torn summary .s-acc b { color: var(--ink); font-weight: 600; }
details.torn:target summary, details.torn summary:focus-visible { background: var(--wash); border-radius: 6px; }
.cos-torn { padding: 2px 4px 14px 24px; }
ol.esdev { margin: 0 0 8px; padding-left: 18px; }
ol.esdev li { margin: 2px 0; }
.mon.jo { font-weight: 650; }
.mon.jo::before { content: ""; display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--serie); margin-right: 5px; vertical-align: 1px; }
.mon.rival::before { content: ""; display: inline-block; width: 7px; height: 7px; border-radius: 50%; border: 1.5px solid var(--ink-2); margin-right: 5px; vertical-align: 0; }
.sort-llista { list-style: none; padding: 0; margin: 4px 0 8px; }
.sort-llista li { margin: 3px 0; }
.equips { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 720px) { .equips { grid-template-columns: 1fr; } }
.equip { list-style: none; padding: 0; margin: 8px 0 0; }
.equip li { padding: 8px 0; border-bottom: 1px solid var(--grid); }
.equip li.no-surt { color: var(--ink-2); }
.equip .tipus { display: inline-block; font-size: 11.5px; padding: 0 7px; border-radius: 999px; border: 1px solid var(--border); margin-left: 6px; color: var(--ink-2); }
.equip .ko { font-size: 12px; color: var(--ink-2); margin-left: 6px; }
.equip .info { font-size: 13px; color: var(--ink-2); }
.metode p, .metode li { font-size: 14px; }
.metode ul { padding-left: 20px; margin: 6px 0 10px; }
footer { color: var(--ink-2); font-size: 12.5px; margin-top: 24px; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@media print {
  html, body { background: #fff; }
  .targeta, .rajola { break-inside: avoid; }
  .tooltip, .grafic .creu { display: none !important; }
}
"""

JS = """
(function () {
  var dades = JSON.parse(document.getElementById('dades-grafic').textContent);
  var caixa = document.getElementById('grafic');
  if (!caixa) return;
  var svg = caixa.querySelector('svg'), tip = caixa.querySelector('.tooltip'), creu = svg.querySelector('.creu');
  function fila(nom, valor) {
    var p = document.createElement('div'); p.className = 't-fila';
    p.appendChild(document.createTextNode(nom + ' '));
    var b = document.createElement('b'); b.textContent = valor; p.appendChild(b); return p;
  }
  function mostra(i) {
    var d = dades[i]; if (!d) return;
    creu.setAttribute('x1', d.x); creu.setAttribute('x2', d.x); creu.style.visibility = 'visible';
    tip.replaceChildren();
    var t = document.createElement('div'); t.className = 't-fila'; t.textContent = d.titol; tip.appendChild(t);
    var v = document.createElement('div'); v.className = 't-valor'; v.textContent = d.valor; tip.appendChild(v);
    (d.files || []).forEach(function (f) { tip.appendChild(fila(f[0], f[1])); });
    (d.sort || []).forEach(function (s) { var p = document.createElement('div'); p.className = 't-fila'; p.textContent = s; tip.appendChild(p); });
    tip.hidden = false;
    var r = svg.getBoundingClientRect(), escala = r.width / svg.viewBox.baseVal.width;
    var x = d.x * escala - caixa.scrollLeft, w = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(x + 14 > caixa.clientWidth - w ? x - w - 14 : x + 14, caixa.clientWidth - w)) + 'px';
  }
  function amaga() { tip.hidden = true; creu.style.visibility = 'hidden'; }
  svg.querySelectorAll('a.punt').forEach(function (a) {
    var i = +a.getAttribute('data-i');
    a.addEventListener('pointerenter', function () { mostra(i); });
    a.addEventListener('focus', function () { mostra(i); });
    a.addEventListener('pointerleave', amaga);
    a.addEventListener('blur', amaga);
    a.addEventListener('click', function () {
      var d = document.getElementById('torn-' + a.getAttribute('data-torn'));
      if (d && d.tagName === 'DETAILS') d.open = true;
    });
  });
  window.addEventListener('beforeprint', function () {
    document.querySelectorAll('details').forEach(function (d) { d.open = true; });
  });
})();
"""


# ------------------------------------------------------------------ ajudes
def esc(text) -> str:
    return html.escape(str(text), quote=True)


def minus(x: float, digits: int = 0) -> str:
    """Nombre amb signe i el signe menys de debò: +11, −31."""
    v = round(float(x), digits)
    s = f"{abs(v):.{digits}f}".replace(".", ",")
    return ("+" if v > 0 else "−" if v < 0 else "") + s


def loss_text(loss: float, digits: int = 0) -> str:
    """Pèrdua amb signe menys (informe.shown_loss)."""
    v = shown_loss(loss, digits)
    return minus(-v, digits) if v > 0 else "0"


def pc(x) -> str:
    return "—" if x is None else f"{round(float(x))}%"


ELIDE_RE = re.compile(r"(^|\s)de $", re.IGNORECASE)


def _elide(before: str, species: str) -> str:
    """'de ' davant d'un nom que comença amb vocal (o h + vocal) passa a ser "d'"."""
    if elides(species):
        return ELIDE_RE.sub(lambda m: m.group(1) + ("D'" if m.group(0).strip()[:1] == "D" else "d'"), before)
    return before


def rich(text: str, me: str) -> str:
    """Text amb Pokémon marcats -> HTML: els teus en negreta amb un punt blau, els del rival
    amb un cercle buit i 'del rival'."""
    out, pos = [], 0
    for m in MON_RE.finditer(text):
        before = _elide(text[pos:m.start()], m.group(2))
        out.append(esc(before))
        side, species = m.group(1), m.group(2)
        if side == me:
            out.append(f'<span class="mon jo">{esc(species)}</span>')
        else:
            out.append(f'<span class="mon rival">{esc(species)}</span> del rival')
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def plain(text: str, me: str) -> str:
    out, pos = [], 0
    for m in MON_RE.finditer(text):
        out.append(_elide(text[pos:m.start()], m.group(2)))
        out.append(m.group(2) if m.group(1) == me else f"{m.group(2)} del rival")
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def side_text(ev: dict, me: str) -> str:
    """Condicions de camp d'un costat ('Stealth Rock al camp del rival')."""
    whose = "al teu camp" if ev["costat"] == me else "al camp del rival"
    return f"S'acaba {ev['text']} {whose}" if ev.get("fi") else f"{ev['text']} {whose}"


def event_html(ev: dict, me: str) -> str:
    if ev["tipus"] == "costat":
        return esc(side_text(ev, me))
    return rich(ev["text"], me)


def badge(d: dict) -> str:
    sev = SEVERITY.get(d["valoracio"])
    if sev:
        return (f'<span class="insignia"><span class="punt-estat {sev}-bg" aria-hidden="true"></span>'
                f'{esc(d["simbol"])} {esc(capital(d["valoracio"]))}</span>')
    if d["valoracio"] == "la millor":
        return '<span class="insignia bo">✓ La millor opció</span>'
    return '<span class="insignia">Bona decisió</span>'


def arrow(delta: float) -> str:
    if delta > 0:
        return '<i class="fletxa puja" aria-hidden="true"></i>'
    if delta < 0:
        return '<i class="fletxa baixa" aria-hidden="true"></i>'
    return ""


# ------------------------------------------------------------------ gràfica
W, H = 760, 300
ML, MR, MT, MB = 46, 64, 30, 66


def chart(r: dict) -> tuple[str, list[dict]]:
    """SVG de la probabilitat de guanyar i les dades del detall de cada punt (per al JS)."""
    pts = r["punts"]
    me = r["jo"]
    n = len(pts)
    pw, ph = W - ML - MR, H - MT - MB
    step = pw / (n - 1) if n > 1 else 0

    def x(i):
        return ML + (i * step if n > 1 else pw / 2)

    def y(w):
        return MT + (100 - w) / 100 * ph

    turns = {t["torn"]: t for t in r["torns"]}
    index = {p["torn"]: i for i, p in enumerate(pts)}
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="g-titol g-desc" '
             f'xmlns="http://www.w3.org/2000/svg">']
    first, last = pts[0]["win"], pts[-1]["win"]
    biggest = max((t for t in r["torns"] if t["win_abans"] is not None),
                  key=lambda t: abs(t["win_despres"] - t["win_abans"]), default=None)
    desc = f"Comença al {pc(first)} i acaba al {pc(last)}."
    if biggest is not None:
        desc += (f" El canvi més gran és al torn {biggest['torn']}: del {pc(biggest['win_abans'])} "
                 f"al {pc(biggest['win_despres'])}.")
    parts.append(f'<title id="g-titol">La teva probabilitat de guanyar, torn a torn</title>'
                 f'<desc id="g-desc">{esc(desc)} El detall de cada torn és a la secció Torn a torn.</desc>')
    # eix i graella
    parts.append('<g class="eix">')
    for w in (0, 25, 75, 100):
        cls = "base" if w == 0 else "graella"
        parts.append(f'<line class="{cls}" x1="{ML}" x2="{ML + pw}" y1="{y(w):.1f}" y2="{y(w):.1f}"/>')
    for w in (0, 25, 50, 75, 100):
        parts.append(f'<text x="{ML - 8}" y="{y(w) + 4:.1f}" text-anchor="end">{w}%</text>')
    every = 1 if n <= 16 else 2 if n <= 32 else 5
    for i, p in enumerate(pts):
        last_point = i == n - 1
        if not last_point and (p["torn"] - pts[0]["torn"]) % every:
            continue
        label = "Final" if last_point and p.get("final") else str(p["torn"])
        parts.append(f'<text x="{x(i):.1f}" y="{MT + ph + 18}" text-anchor="middle">{esc(label)}</text>')
    parts.append(f'<text x="{ML + pw / 2:.1f}" y="{MT + ph + 36}" text-anchor="middle">Torn</text>')
    parts.append(f'<text x="{ML - 8}" y="{MT + ph + 56}" text-anchor="end">Sort</text>')
    parts.append("</g>")
    parts.append(f'<line class="referencia" x1="{ML}" x2="{ML + pw}" y1="{y(50):.1f}" y2="{y(50):.1f}"/>')
    # àrea i línia
    line = " ".join(f"{x(i):.1f},{y(p['win']):.1f}" for i, p in enumerate(pts))
    if n > 1:
        parts.append(f'<path class="area" d="M{x(0):.1f},{y(0):.1f} L{line.replace(" ", " L")} '
                     f'L{x(n - 1):.1f},{y(0):.1f} Z"/>')
        parts.append(f'<polyline class="linia" points="{line}"/>')
    parts.append(f'<line class="creu" x1="0" x2="0" y1="{MT}" y2="{MT + ph}"/>')
    # sort: triangles sota l'eix, a mig torn
    for t in r["torns"]:
        i = index.get(t["torn"])
        if i is None or not t["sort"]:
            continue
        cx = x(i) + step / 2 if i < n - 1 else x(i)
        good = any(s["a_favor"] == me for s in t["sort"])
        bad = any(s["a_favor"] != me for s in t["sort"])
        yy = MT + ph + 52
        offs = [-5, 5] if good and bad else [0]
        k = 0
        if good:
            parts.append(f'<path class="sort-favor" d="M{cx + offs[k] - 5:.1f},{yy + 4} L{cx + offs[k] + 5:.1f},{yy + 4} '
                         f'L{cx + offs[k]:.1f},{yy - 4} Z"/>')
            k += 1
        if bad:
            o = offs[k] if k < len(offs) else 0
            parts.append(f'<path class="sort-contra" d="M{cx + o - 5:.1f},{yy - 4} L{cx + o + 5:.1f},{yy - 4} '
                         f'L{cx + o:.1f},{yy + 4} Z"/>')
    # moments clau: número a mig segment
    for m in r["moments"]:
        i = index.get(m["torn"])
        if i is None or i >= n - 1:
            continue
        cx = x(i) + step / 2
        cy = min(y(pts[i]["win"]), y(pts[i + 1]["win"])) - 18
        cy = max(cy, MT - 14)
        parts.append(f'<g class="moment" aria-hidden="true"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="8"/>'
                     f'<text x="{cx:.1f}" y="{cy + 3.8:.1f}">{m["numero"]}</text></g>')
    # decisions marcades: al punt de l'inici del torn; qui entra després d'un KO, cap al final
    for t, d in ((t, d) for t in r["torns"] for d in (t["decisio"], t["entrada"])):
        i = index.get(t["torn"])
        if d is None or i is None or d["valoracio"] not in SEVERITY:
            continue
        cx, cy = x(i), y(pts[i]["win"])
        if d["entrada"] and i < n - 1:
            cx, cy = cx + 0.72 * step, cy + 0.72 * (y(pts[i + 1]["win"]) - cy)
        parts.append(f'<circle class="marca-decisio" cx="{cx:.1f}" cy="{cy:.1f}" r="5" '
                     f'style="fill: var(--{SEVERITY[d["valoracio"]]})"/>'
                     f'<text class="simbol" x="{cx:.1f}" y="{cy - 10:.1f}">{esc(d["simbol"])}</text>')
    # punt final amb l'etiqueta
    if n:
        parts.append(f'<circle class="final" cx="{x(n - 1):.1f}" cy="{y(last):.1f}" r="4"/>'
                     f'<text class="etiqueta-final" x="{x(n - 1) + 9:.1f}" y="{y(last) + 4:.1f}">{pc(last)}</text>')
    # zones actives (una per punt): enllaç al torn, focus amb el teclat i detall
    data = []
    for i, p in enumerate(pts):
        left = x(i) - (step / 2 if i > 0 else 0)
        right = x(i) + (step / 2 if i < n - 1 else 0)
        if n == 1:
            left, right = ML, ML + pw
        t = turns.get(p["torn"])
        final = i == n - 1 and p.get("final")
        if final:
            title, rows, luck = "Final de la partida", [], []
            target = None
        else:
            title = f"Torn {p['torn']}"
            rows = []
            if t is not None:
                if t.get("accio_jo"):
                    rows.append(["Tu:", capital(t["accio_jo"])])
                if t.get("accio_rival"):
                    rows.append(["Rival:", capital(t["accio_rival"])])
                for name, d in (("Decisió:", t["decisio"]), ("Qui entra:", t["entrada"])):
                    if d is not None:
                        rows.append([name, (d["simbol"] + " " if d["simbol"] and d["simbol"] != "✓" else "")
                                     + capital(d["valoracio"]) + (f" ({loss_text(d['perdua'])} punts)"
                                                                  if d["valoracio"] in SEVERITY else "")])
                if t["win_despres"] is not None:
                    rows.append(["Després del torn:", f"{pc(t['win_despres'])} ({minus(t['win_despres'] - t['win_abans'])})"])
            luck = [("▲ " if s["a_favor"] == me else "▼ ") + plain(s["text"], me) for s in (t["sort"] if t else [])]
            target = p["torn"]
        data.append({"x": round(x(i), 1), "titol": title, "valor": f"{pc(p['win'])} per guanyar",
                     "files": rows, "sort": luck})
        label = f"{title}: {pc(p['win'])} de probabilitat de guanyar"
        if target is not None:
            parts.append(f'<a class="punt" href="#torn-{target}" data-i="{i}" data-torn="{target}" '
                         f'aria-label="{esc(label)}"><rect x="{left:.1f}" y="{MT - 20}" width="{max(right - left, 1):.1f}" '
                         f'height="{ph + 20 + 58}"/></a>')
        else:
            parts.append(f'<a class="punt" href="#torns" data-i="{i}" data-torn="" aria-label="{esc(label)}">'
                         f'<rect x="{left:.1f}" y="{MT - 20}" width="{max(right - left, 1):.1f}" '
                         f'height="{ph + 20 + 58}"/></a>')
    parts.append("</svg>")
    return "".join(parts), data


def legend(r: dict) -> str:
    items = ['<li><span class="clau-linia" aria-hidden="true"></span>La teva probabilitat de guanyar</li>']
    shown = {d["valoracio"] for d in r["decisions"]}
    for _, name, symbol in reversed(DECISION_LABELS):
        if name in shown:
            items.append(f'<li><span class="clau-punt {SEVERITY[name]}-bg" aria-hidden="true"></span>'
                         f'{esc(symbol)} {esc(capital(name))}</li>')
    if r["moments"]:
        items.append('<li><span class="clau-moment" aria-hidden="true">1</span>Moment clau</li>')
    if r["resum"]["sort_a_favor"]:
        items.append('<li><span class="triangle favor" aria-hidden="true"></span>Sort a favor</li>')
    if r["resum"]["sort_en_contra"]:
        items.append('<li><span class="triangle contra" aria-hidden="true"></span>Sort en contra</li>')
    items.append('<li>– – 50%: igualat</li>')
    return '<ul class="llegenda">' + "".join(items) + "</ul>"


# ------------------------------------------------------------------ seccions
def header(r: dict) -> str:
    p, names = r["partida"], r["noms"]
    res = r["resultat"]
    word = {"victoria": "Victòria", "derrota": "Derrota", "empat": "Empat"}.get(res, "Partida")
    rival = "el rival" if names["rival"] == "Rival" else names["rival"]
    title = f"contra {rival}"
    who = "" if names["jo"] == "Tu" else f"Tu: {names['jo']} · "
    turns = f"{p['torns']} torns" if p["torns"] != 1 else "1 torn"
    out = [f'<header><p class="sobre">Informe de la partida · {esc(p["format"])} · {esc(p["data"])}</p>',
           f'<h1><span class="etiqueta-resultat {esc(res or "")}"><span class="marca" aria-hidden="true"></span>'
           f'{esc(word)}</span>{esc(title)}</h1>',
           f'<p class="sobre">{esc(who)}{esc(turns)}'
           + (f' · <span class="nota">{esc(p["id"])}</span>' if p["id"] else "") + "</p>",
           '<div class="titular targeta">' + "".join(f"<p>{esc(s)}</p>" for s in r["titular"]) + "</div></header>"]
    return "".join(out)


PLURALS = {"imprecisió": "imprecisions", "error": "errors", "errada greu": "errades greus"}


def tiles(r: dict) -> str:
    s = r["resum"]
    ref = s.get("referencia") or {}
    prec = "—" if s["precisio"] is None else f"{s['precisio']:.0f}"
    prec_ref = []
    if ref.get("precisio"):
        prec_ref.append(f"Mitjana dels jugadors: {ref['precisio']:.0f}")
    if s["precisio_rival"] is not None:
        prec_ref.append(f"El\u00a0rival:\u00a0{s['precisio_rival']:.0f}")
    best = f"{s['encerts']} de {s['jutjades']}" if s["jutjades"] else "—"
    best_ref = (f"Mitjana dels jugadors: {round(100 * ref['millor_opcio'])}%"
                if ref.get("millor_opcio") else "")
    c = s["comptes"]
    flagged = sum(c.values())
    marks = " · ".join(f"{c[name]} {name if c[name] == 1 else PLURALS[name]} ({sym})"
                       for _, name, sym in reversed(DECISION_LABELS))
    good, bad = s["sort_a_favor"], s["sort_en_contra"]
    luck = (f'<span class="triangle favor" aria-hidden="true"></span>{good}<span class="sep"></span>'
            f'<span class="triangle contra" aria-hidden="true"></span>{bad}')
    luck_txt = f"{good} {'cop' if good == 1 else 'cops'} a favor teu · {bad} en contra"
    return ('<section class="rajoles" aria-label="Resum">'
            f'<div class="rajola principal"><div class="nom">Precisió</div><div class="valor">{esc(prec)}</div>'
            f'<div class="detall">{esc(" · ".join(prec_ref))}</div></div>'
            f'<div class="rajola"><div class="nom">{esc(r.get("textos", {}).get("encerts", "Millor opció"))}</div><div class="valor">{esc(best)}</div>'
            f'<div class="detall">{esc(best_ref)}</div></div>'
            f'<div class="rajola"><div class="nom">Decisions marcades</div><div class="valor">{flagged}</div>'
            f'<div class="detall">{esc(marks)}</div></div>'
            f'<div class="rajola"><div class="nom">Sort</div><div class="valor" aria-label="{esc(luck_txt)}">{luck}</div>'
            f'<div class="detall">{esc(luck_txt)}</div></div>'
            "</section>")


def chart_section(r: dict) -> str:
    if len(r["punts"]) < 2:
        return ('<section class="targeta"><h2>Probabilitat de guanyar</h2>'
                '<p class="sub">La partida s\'ha acabat massa aviat per fer-ne la gràfica.</p></section>')
    svg, data = chart(r)
    # Dins d'un <script> el text no s'escapa: < > & passen a \u003c... perquè cap nom del log
    # pugui tancar l'element ni obrir-ne un altre (JSON.parse els torna a convertir).
    blob = (json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026"))
    return ('<section class="targeta" aria-labelledby="t-grafic"><h2 id="t-grafic">Probabilitat de guanyar</h2>'
            '<p class="sub">La teva probabilitat a l\'inici de cada torn, si tries la millor opció. Passa per sobre d\'un torn '
            '(o fes-hi tabulació) per veure\'n el detall, i clica-hi per anar-hi.</p>'
            f'<div class="grafic" id="grafic">{svg}<div class="tooltip" hidden aria-hidden="true"></div></div>'
            f'{legend(r)}<script type="application/json" id="dades-grafic">{blob}</script></section>')


def parts_html(parts: dict, scale: float) -> str:
    rows = []
    for k, v in parts.items():
        width = min(50.0, abs(v) / scale * 50) if scale else 0
        cls = "pos" if v > 0 else "neg"
        bar = f'<i class="{cls}" style="width:{width:.1f}%"></i>' if abs(v) >= 0.05 else ""
        rows.append(f'<div class="p-nom" title="{esc(PART_HELP[k])}">{esc(PART_NAMES[k])}</div>'
                    f'<div class="p-barra" aria-hidden="true">{bar}</div><div class="p-valor">{esc(minus(v))}</div>')
    return '<div class="parts">' + "".join(rows) + "</div>"


def single_option_note(r: dict) -> str:
    """Un torn amb una sola opció: amb l'equip complet és cert; amb una repetició pública només vol dir
    que no se'n coneix cap altra (dels Pokémon del jugador només es veuen els moviments que fa servir)."""
    if r.get("equip_complet"):
        return " No tenies cap altra opció."
    return (" No s'ha pogut comparar amb altres opcions: dels teus Pokémon només es coneixen els moviments "
            "que s'han vist a la partida.")


def shown_events(t: dict) -> list[dict]:
    """Els esdeveniments d'un torn, sense els KO que el moviment d'abans ja ha dit."""
    return [e for e in t["esdeveniments"] if not e.get("ja_dit")]


def moments_section(r: dict) -> str:
    me = r["jo"]
    if not r["moments"]:
        return ('<section class="targeta"><h2>Moments clau</h2><p class="sub">Cap torn ha canviat la probabilitat '
                'de guanyar 8 punts o més: ha estat una partida sense girs grans.</p></section>')
    turns = {t["torn"]: t for t in r["torns"]}
    scale = max((abs(v) for m in r["moments"] if m["parts"] for v in m["parts"].values()), default=0)
    cards = []
    for m in r["moments"]:
        t = turns[m["torn"]]
        delta = m["canvi"]
        evs = [e for e in shown_events(t)
               if e["tipus"] in ("moviment", "debilitat", "estat", "mega", "no_pot", "canvi")]
        body = [f'<article class="moment-c"><header><span class="num" aria-hidden="true">{m["numero"]}</span>'
                f'<h3><a href="#torn-{m["torn"]}">Torn {m["torn"]}</a></h3>'
                f'<span class="canvi">{arrow(delta)}<b>{pc(m["win_abans"])} → {pc(m["win_despres"])}</b> '
                f'({esc(minus(delta))} punts)</span></header>',
                f'<p>Sobretot {esc(per(m["frase"]))}.'
                + (single_option_note(r) if m.get("sense_alternativa") else "") + "</p>"]
        if evs:
            body.append('<ol class="esdev">' + "".join(f"<li>{event_html(e, me)}</li>" for e in evs[:7]) + "</ol>")
        if t["sort"]:
            body.append('<ul class="sort-llista">' + "".join(
                f'<li><span class="triangle {"favor" if s["a_favor"] == me else "contra"}" aria-hidden="true"></span> '
                f'{rich(s["text"], me)} <span class="nota">({"a favor teu" if s["a_favor"] == me else "en contra teva"})</span></li>'
                for s in t["sort"]) + "</ul>")
        if m["parts"]:
            body.append(parts_html(m["parts"], scale))
        body.append("</article>")
        cards.append("".join(body))
    return ('<section class="targeta" aria-labelledby="t-moments"><h2 id="t-moments">Moments clau</h2>'
            '<p class="sub">Els torns que més han canviat la teva probabilitat de guanyar, i d\'on ve el canvi. '
            'Les parts sumen el canvi del torn (passa per sobre del nom de cada part per veure què vol dir).</p>'
            f'<div class="moments">{"".join(cards)}</div></section>')


def options_html(d: dict) -> str:
    rows = []
    for a in d["alternatives"]:
        tags = []
        if a["triada"]:
            tags.append("la teva")
        if a["millor"]:
            tags.append("la millor")
        tag = f'<small>{esc(" · ".join(tags))}</small>' if tags else ""
        rows.append(f'<div class="o-nom">{esc(a["accio"])}{tag}</div>'
                    f'<div class="o-barra" aria-hidden="true"><i style="width:{max(0.0, min(100.0, a["valor"])):.1f}%"></i></div>'
                    f'<div class="o-valor">{pc(a["valor"])}</div>')
    return '<div class="opcions" aria-label="Opcions i probabilitat de guanyar">' + "".join(rows) + "</div>"


def expected_html(d: dict) -> str:
    exp = d.get("rival_esperat") or []
    if not exp:
        return ""
    items = [f"{e['accio']} ({round(100 * e['p'])}%)" for e in exp]
    text = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " o " + items[-1]
    return f'<p class="nota">El simulador esperava que el rival fes {esc(text)}.</p>'


def anchor(d: dict) -> str:
    """Identificador de la targeta d'una decisió (en un torn n'hi pot haver dues: l'acció i qui entra)."""
    return ("entrada-" if d["entrada"] else "decisio-") + str(d["torn"])


def decisions_section(r: dict) -> str:
    turns = {t["torn"]: t for t in r["torns"]}
    flagged = [d for d in r["decisions"] if d["valoracio"] in SEVERITY]
    sub = r.get("textos", {}).get("decisions") or (
        "Cada decisió comparada amb les altres opcions que tenies en aquell torn, mirant dos torns endavant i contra el que "
        "s'esperava del rival. També hi ha a qui has fet entrar després d'un KO. La sort no hi compta: es jutja l'opció, no el "
        "resultat. Marques: ?! imprecisió (5 punts de probabilitat menys que la millor opció, o més), ? error (10 o més) i "
        "?? errada greu (15 o més), com a Lichess.")
    out = ['<section class="targeta" aria-labelledby="t-decisions"><h2 id="t-decisions">Les teves decisions</h2>',
           f'<p class="sub">{esc(sub)}</p>']
    if not r["decisions"]:
        out.append("<p>No hi ha cap decisió que es pugui comparar (calen dues opcions o més).</p></section>")
        return "".join(out)
    if not flagged:
        out.append('<p><b>Cap decisió perd 5 punts o més respecte de la millor opció.</b> Bona partida!</p>')
    for d in flagged:
        t = turns.get(d["torn"], {})
        if d["entrada"] or not t.get("actiu_jo") or not d.get("tria_vista", True):     # el nom ja diu qui és
            who = ""
        elif d["nom_triada"].startswith("canviar"):
            who = f" ({de(t['actiu_jo'])})"
        else:
            who = f" (amb {t['actiu_jo']})"
        if d.get("no_feta"):
            who += f", però {d['no_feta']}"
        after = f", després de perdre {d['caigut']}" if d["entrada"] else ""
        out.append(f'<article class="decisio-c" id="{anchor(d)}"><header>{badge(d)}'
                   f'<h3><a href="#torn-{d["torn"]}">Torn {d["torn"]}</a>{esc(after)}</h3>'
                   f'<span class="canvi"><b>{esc(loss_text(d["perdua"]))}</b> punts respecte de la millor</span></header>'
                   f'<p><b>{"Has triat" if d.get("no_feta") else "Has fet"}:</b> '
                   f'{esc(capital(d["nom_triada"]))}{esc(who)} · <b>Millor:</b> {esc(capital(d["nom_millor"]))}</p>')
        for s in d.get("per_que", []):
            out.append(f'<p class="perque">{esc(s)}</p>')
        if d.get("moviment_suposat"):
            out.append('<p class="nota">El registre de la partida no diu quin moviment havies triat: es compta el '
                       f'millor dels que podies tenir ({esc(d["moviment_suposat"])}).</p>')
        if d["entrada"]:
            out.append('<p class="nota">Es compara com et va el torn següent amb cada un al camp.</p>')
        out.append(options_html(d) + expected_html(d) + "</article>")
    rows = []
    for d in r["decisions"]:
        best = "" if d["valoracio"] == "la millor" else capital(d["nom_millor"])
        done = f' <span class="nota">({esc(d["no_feta"])})</span>' if d.get("no_feta") else ""
        rows.append(f'<tr><td class="n"><a href="#torn-{d["torn"]}">{d["torn"]}</a></td>'
                    f'<td>{esc(capital(d["nom_triada"]))}{done}</td><td>{badge(d)}</td><td>{esc(best)}</td>'
                    f'<td class="n">{esc(loss_text(d["perdua"], 1))}</td></tr>')
    out.append('<h3 style="margin-top:14px">Totes les decisions</h3>'
               '<table class="totes"><thead><tr><th scope="col">Torn</th><th scope="col">Has triat</th>'
               '<th scope="col">Valoració</th><th scope="col">Millor opció</th><th scope="col">Punts</th></tr></thead>'
               f'<tbody>{"".join(rows)}</tbody></table></section>')
    return "".join(out)


def turns_section(r: dict) -> str:
    me = r["jo"]
    out = ['<section class="targeta" id="torns" aria-labelledby="t-torns"><h2 id="t-torns">Torn a torn</h2>',
           '<p class="sub">Tot el que ha passat a cada torn, amb la teva probabilitat de guanyar abans i després. '
           'Obre un torn per veure\'n el detall.</p>']
    if r["inici"]:
        out.append('<p class="nota"><b>Inici:</b> ' + " · ".join(event_html(e, me) for e in r["inici"]) + "</p>")
    for t in r["torns"]:
        made = [d for d in (t["decisio"], t["entrada"]) if d is not None]
        win = ""
        if t["win_abans"] is not None:
            delta = t["win_despres"] - t["win_abans"]
            win = (f'<span class="canvi">{arrow(delta)}<b>{pc(t["win_abans"])} → {pc(t["win_despres"])}</b> '
                   f'({esc(minus(delta))})</span>')
        acts = []
        if t["accio_jo"]:
            acts.append(f'<span class="s-acc">Tu: <b>{esc(capital(t["accio_jo"]))}</b></span>')
        if t["accio_rival"]:
            acts.append(f'<span class="s-acc">Rival: <b>{esc(capital(t["accio_rival"]))}</b></span>')
        luck = "".join(f'<span class="triangle {"favor" if s["a_favor"] == me else "contra"}" '
                       f'title="{esc(plain(s["text"], me))}"></span>' for s in t["sort"])
        luck_sr = (f'<span class="sr">{len(t["sort"])} {"cop" if len(t["sort"]) == 1 else "cops"} de sort</span>'
                   if t["sort"] else "")
        summary = (f'<summary><span class="s-torn">Torn {t["torn"]}</span>{win}{"".join(acts)}'
                   f'{"".join(badge(d) for d in made if d["valoracio"] in SEVERITY)}{luck}{luck_sr}</summary>')
        body = ['<div class="cos-torn">']
        if t["esdeveniments"]:
            body.append('<ol class="esdev">' + "".join(f"<li>{event_html(e, me)}</li>" for e in shown_events(t))
                        + "</ol>")
        if t["sort"]:
            body.append('<ul class="sort-llista">' + "".join(
                f'<li><span class="triangle {"favor" if s["a_favor"] == me else "contra"}" aria-hidden="true"></span> '
                f'Sort {"a favor teu" if s["a_favor"] == me else "en contra teva"}: {rich(s["text"], me)}</li>'
                for s in t["sort"]) + "</ul>")
        for d in made:
            line = f"<p>{badge(d)} " + ("Després del KO: " if d["entrada"] else "")
            if d["es_la_millor"]:
                line += "Has triat la millor opció."
            else:
                line += (f"La millor opció era {esc(d['nom_millor'])} ({pc(d['valor_millor'])}); la teva, "
                         f"{pc(d['valor_triada'])}.")
            body.append(line + "</p>")
            if d["valoracio"] in SEVERITY:
                body.append(f'<p class="nota"><a href="#{anchor(d)}">Per què?</a></p>')
        body.append("</div>")
        out.append(f'<details class="torn" id="torn-{t["torn"]}">{summary}{"".join(body)}</details>')
    out.append("</section>")
    return "".join(out)


def team_html(team: list[dict], title: str) -> str:
    items = []
    for m in team:
        cls = "" if m["ha_sortit"] or m.get("portat") else ' class="no-surt"'
        types = "".join(f'<span class="tipus">{esc(t)}</span>' for t in m["tipus"])
        ko = '<span class="ko">· debilitat</span>' if m["debilitat"] else ""
        info = []
        if m.get("portat") is False:
            info.append("no l'has portat")
        elif not m["ha_sortit"]:
            info.append("l'has portat, però no ha sortit" if m.get("portat") else "no ha sortit al combat")
        if m["objecte"]:
            info.append(m["objecte"])
        if m["habilitat"]:
            info.append(m["habilitat"])
        if m["moviments"]:
            info.append(", ".join(m["moviments"]))
        items.append(f'<li{cls}><b>{esc(m["especie"])}</b>{types}{ko}'
                     f'<div class="info">{esc(" · ".join(info))}</div></li>')
    return f'<div><h3>{esc(title)}</h3><ul class="equip">{"".join(items)}</ul></div>'


def teams_section(r: dict) -> str:
    propi = r.get("textos", {}).get("equips")
    return ('<section class="targeta" aria-labelledby="t-equips"><h2 id="t-equips">Equips</h2>'
            + (f'<p class="sub">{esc(propi)}</p>' if propi else
               '<p class="sub">Els sis de la vista prèvia. Del teu equip, tot el que portaves (el servidor local el '
               'desa en acabar el combat); del rival, el que s\'ha vist a la partida.</p>' if r.get("equip_complet") else
               '<p class="sub">Els sis de la vista prèvia. Dels Pokémon que han sortit, l\'objecte, l\'habilitat i els '
               'moviments que s\'han vist a la partida.</p>')
            + '<div class="equips">'
            + team_html(r["equips"]["jo"], "El teu equip") + team_html(r["equips"]["rival"], "Equip del rival")
            + "</div></section>")


def method_section(r: dict) -> str:
    propi = r.get("textos", {}).get("metode")            # [(títol, text)] d'un altre mode de joc (vgc/informe.py)
    if propi:
        return ('<section class="targeta metode" aria-labelledby="t-metode"><h2 id="t-metode">Com es calcula</h2>'
                + "".join(f"<p><b>{esc(a)}.</b> {esc(b)}</p>" for a, b in propi) + "</section>")
    ref = r["resum"].get("referencia") or {}
    n = f"{ref['partides']:,}".replace(",", ".") if ref.get("partides") else ""
    validated = (f" Amb {n} partides reals s'ha comprovat que els jugadors amb més rànquing en treuen més, també quan "
                 "perden.") if n else ""
    return ('<section class="targeta metode" aria-labelledby="t-metode"><h2 id="t-metode">Com es calcula</h2>'
            '<p><b>Probabilitat de guanyar.</b> És el que val la teva millor opció a l\'inici de cada torn. Surt d\'un '
            'simulador, que juga els torns següents, i d\'un model entrenat amb gairebé 23.000 partides reals de '
            'Champions BSS, que diu qui va guanyant segons la vida, els Pokémon vius, els estats, les millores '
            'd\'estadístiques i el camp de cada jugador. Està ajustada amb partides reals: quan diu 70%, es guanyen '
            'aproximadament 7 de cada 10 partides així.</p>'
            '<p><b>Decisions.</b> El simulador prova totes les teves opcions del torn contra les que es poden esperar '
            'del rival, segueix un torn més les que semblen millors i en treu la probabilitat de guanyar amb cada una. '
            'Després d\'un KO, compara els Pokémon que podies fer entrar segons com et va el torn següent amb cada un. '
            'Del rival només fa servir el que s\'ha vist fins llavors; la resta la suposa amb el que sol portar cada '
            'Pokémon, i el dany es corregeix amb els cops que ja s\'han vist a la partida.</p>'
            f'<p><b>Precisió.</b> De 0 a 100, a partir de la diferència entre la teva opció i la millor de cada '
            f'torn (la mateixa fórmula que fa servir Lichess als escacs). 100 vol dir que has triat sempre la '
            f'millor opció.{esc(validated)} «Millor opció» compta les decisions que són la millor o hi '
            f'queden a menys de mig punt (pràcticament iguals).</p>'
            '<p><b>Sort.</b> Cops crítics, fallades, paràlisis, retrocessos, efectes secundaris, confusió i '
            'descongelacions. No compta per jutjar les decisions, però sí per entendre per què ha canviat la '
            'partida.</p>'
            '<p><b>Limitacions.</b></p><ul>'
            f'<li>El simulador exagera les diferències entre opcions: els punts perduts que veus són només el '
            f'{LOSS_TRUST:.0%} del que ell diu, que és el que es perd de veritat a les partides reals. Si et prepares '
            '(una millora, una curació, un estat, Protect...) i el que surt millor és atacar, només se\'n compta el '
            f'{ATTACK_TRUST:.0%}: mira dos torns endavant, i una jugada així sovint dona fruit més tard.</li>'
            + ('<li>Dels teus Pokémon es tenen en compte tots els moviments i els tres que portaves: el '
               'servidor local desa l\'equip en acabar el combat. Del rival, només el que s\'ha vist.</li>'
               if r.get("equip_complet") else
               '<li>Només es comparen els moviments que s\'han vist a la partida (també els teus). Per mirar el torn '
               'següent, se suposa que els teus Pokémon porten els moviments habituals.</li>')
            + '<li>És una estimació: fes-la servir per trobar què revisar, no com un veredicte.</li>'
            '</ul></section>')


def render(r: dict) -> str:
    body = (header(r) + tiles(r) + chart_section(r) + moments_section(r) + decisions_section(r)
            + turns_section(r) + teams_section(r) + method_section(r)
            + f'<footer>Generat el {esc(r["generat"])} amb el TFG «Agent de Pokémon Champions». '
              "Aquest fitxer no envia res enlloc: tot és en aquesta pàgina.</footer>")
    title = f"Informe de la partida · {r['partida']['id'] or 'Pokémon Champions'}"
    return ('<!DOCTYPE html><html lang="ca"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)}</title><style>{CSS}</style></head>'
            f'<body><main>{body}</main><script>{JS}</script></body></html>')
