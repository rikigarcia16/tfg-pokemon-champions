# Com provar-ho tot, pas a pas

Aquesta guia recorre tot el que fa el TFG en l'ordre en què es fa servir: el servidor del joc,
l'agent sol, una partida contra l'agent des del navegador, l'informe de la partida, l'informe
d'una partida pública, la prova amb jugadors i les proves de l'agent. Per a cada pas diu què cal
fer, què s'hi ha de veure i quant tarda. En total, uns 30 minuts.

Tot es va comprovar el 21-12-2026 en aquest ordinador. El 23-12-2026, amb l'agent i l'informe
nous, s'han tornat a passar les ordres dels passos 5, 8 i 9 i un combat sencer del pas 3 (jugat
per un programa, sense el navegador). Els temps d'aquests passos són els nous.

## 0. Abans de començar

- Cal tenir-ho instal·lat tal com diu el [README](README.md#installació-des-de-zero). En aquest
  ordinador ja ho està.
- Cal internet: el client del joc baixa els gràfics i les dades del Pokédex de
  play.pokemonshowdown.com, i les partides públiques es baixen de replay.pokemonshowdown.com.
- No hi ha d'haver res obert d'una sessió anterior. Si queda una finestra de `1_servidor.bat` o
  una de minimitzada que es diu *Servidor web (no tancar)*, tanca-les.
- Les ordres d'aquesta guia s'escriuen a PowerShell, des de la carpeta del projecte.

## 1. El servidor del joc: `1_servidor.bat` (uns segons)

1. Doble clic a `1_servidor.bat`.
2. Al cap d'uns segons, la finestra diu `Worker 1 now listening on 0.0.0.0:8000` i
   `Test your server at http://localhost:8000`. El primer cop després d'actualitzar el
   simulador pot tardar un parell de minuts, perquè el recompila.
3. **Deixa aquesta finestra oberta durant tota la prova.** Tots els passos següents la necessiten.

No obris `http://localhost:8000` al navegador: redirigeix a una adreça externa que no funciona.
Per jugar, l'adreça és la del pas 3.

## 2. L'agent sol, a la consola: `3_demo_consola.bat` (menys d'un minut)

1. Doble clic a `3_demo_consola.bat`.
2. L'agent juga un combat sencer contra el bot heurístic de poke-env. A cada torn surt una
   línia com `[Torn 6] garchomp 100% vs incineroar 71%`, i sota, les tres millors accions amb la
   puntuació i el motiu (`earthquake 1.31 treu ~98% (rival a 71%), debilita`).
3. Al final surt `Resultat: VICTÒRIA` o `DERROTA` i on s'ha desat la repetició.
4. La repetició és a `replays_demo/` i s'obre amb doble clic al navegador.

No sempre guanya: amb aquests equips, l'agent guanya el bot unes dues de cada tres partides (34
de 50 al torneig del 17-12-2026). Si al final queda un Pokémon amb Choice Scarf bloquejat en un
moviment que no fa res (per exemple, Earthquake contra un Gyarados), és normal: és l'únic moviment
que pot fer.

## 3. Jugar contra l'agent: `2_jugar_contra_agent.bat` (5–10 minuts)

1. Doble clic a `2_jugar_contra_agent.bat`. S'obren una finestra minimitzada (*Servidor web (no
   tancar)*), la finestra de l'agent i el navegador a `http://localhost:8080/`.
2. A dalt a la dreta, *Choose name* / *Elegir nombre* i escriu qualsevol nom. No cal contrasenya.
3. Carrega un equip:
   - Obre `http://localhost:8080/equips` i copia un equip (botó *Copia l'equip*).
   - Al joc, *Teambuilder* / *Editor de equipos* → *New Team* / *Nuevo equipo* → pestanya
     *Import/Export* / *Importar/Exportar*, i enganxa'l.
   - Al selector de dalt (posa `[Gen 9]`), escriu `M-D` i tria **[Gen 9 Champions] BSS Reg M-D**.
4. Torna a *Home* / *Inicio*, *Find a user* / *Buscar un usuario*, escriu `TFGAgent` i prem
   *Challenge* / *Retar*. Al repte, tria el mateix format; l'equip surt sol. Prem *Retar*.
5. Què has de veure:
   - El combat s'obre de seguida. Al xat de la dreta, l'agent saluda («Hola! Sóc l'agent del
     TFG...») i deixa l'enllaç a l'informe de la partida.
   - Tries 3 dels 6 Pokémon i jugues. Per megaevolucionar, marca la casella *Megaevolución*
     abans de triar el moviment.
   - A la finestra de l'agent hi ha el seu raonament de cada torn.
   - En acabar, l'agent escriu «Partida acabada!» amb el mateix enllaç, i l'informe s'obre sol
     al navegador. Si encara no està fet, surt «Preparant l'informe de la partida…» i la pàgina
     es recarrega sola fins que està llest (entre 10 i 20 segons; una partida molt llarga, més).
6. Per acabar, tanca la finestra de l'agent (o espera que acabi les 10 partides) i la finestra
   minimitzada *Servidor web (no tancar)*.

**Coses que són normals:**

- L'agent gairebé sempre respon en menys d'un segon, però en algun torn pot tardar-ne fins a uns 10:
  mira dos torns endavant, i quan hi ha moltes opcions són molts càlculs.
- Si l'agent no respon el repte, segurament el format no és el bo. Només accepta
  [Gen 9 Champions] BSS Reg M-D, i un repte a un altre format l'ignora sense dir res.
- Si obres la consola del navegador (F12), hi ha molts errors «Failed to load resource: 404» i
  «Refused to execute script ... MIME type» de fitxers com `data/pokedex.js`,
  `data/text/es.js` o `js/server/chat-formatter.js`. El client els busca primer a l'ordinador i,
  com que no hi són, els baixa de play.pokemonshowdown.com. No afecten res.
- Abans hi sortien també errors de CORS cap a `play.pokemonshowdown.com/~~tfg/action.php`. Des
  del 21-12-2026 ja no hi són. Si et tornen a sortir, la pàgina del joc és d'abans: torna-la a
  generar amb `.venv\Scripts\python.exe tools\fer_jugar_html.py`.
- *Sin conexión* / *Offline* a dalt a la dreta vol dir que el servidor web s'ha tancat.

## 4. Llegir l'informe (5 minuts)

Comprova que l'informe té, de dalt a baix:

1. **El resum:** si has guanyat o perdut, quatre frases i quatre xifres. La precisió i les
   decisions que han estat la millor opció surten comparades amb la mitjana dels jugadors; també
   hi ha les decisions marcades i la sort.
2. **La gràfica de probabilitat de guanyar** torn a torn, si tries la millor opció. Passant-hi per
   sobre (o amb el tabulador) es veu el detall de cada torn; clicant-hi, s'hi va.
3. **Els moments clau**, tres com a màxim, amb la causa principal en una frase i el canvi de
   probabilitat repartit entre la teva decisió, la del rival, qui has fet entrar (si algú ha caigut)
   i l'atzar. Les parts sumen el canvi.
4. **Les decisions marcades** (?! imprecisió, ? error, ?? errada greu; 5, 10 i 15 punts, com a
   Lichess), comparades amb les alternatives i amb el motiu. També hi surten les que has triat i no
   s'han arribat a fer, perquè el teu Pokémon ha caigut abans, i qui has fet entrar després d'un KO.
5. **El detall de cada torn**, els equips i com es calcula.

Mira sobretot si estàs d'acord amb les marques, i apunta't les que et semblin injustes: és el que
més ajuda a millorar-lo. De mitjana, els punts que es marquen es perden de veritat (ho hem comprovat
amb 3.505 partides), però una marca concreta es pot equivocar.

L'informe queda desat a `informes/web/<codi>.html`. A `informes/web/index.jsonl` hi ha de quina
partida és cada codi. Aquests fitxers porten els noms dels jugadors i no es pugen a GitHub.

## 5. Informe i anàlisi d'una partida pública (menys d'un minut)

Amb l'identificador d'una partida de M-D o el seu enllaç de replay.pokemonshowdown.com:

```powershell
.venv\Scripts\python.exe -m aprenentatge.informe gen9championsbssregmd-2723448562 --jugador p1
```

Tarda uns 12 segons. Diu «Preparant l'informe...» i, al final, on l'ha desat
(`informes/informe_<partida>_p1.html`), i l'obre al navegador. Amb `--anonim` surt sense noms.
Si la partida no està descarregada, la baixa. És la partida de les figures 9 i 10 de la memòria: té
tres marques de menes diferents (un canvi, qui entra després d'un KO i quan megaevolucionar).

L'anàlisi per consola, amb la probabilitat de cada torn i les decisions dels dos jugadors:

```powershell
.venv\Scripts\python.exe -m aprenentatge.analitzar_partida gen9championsbssregmd-2723448562
```

Tarda uns 12 segons i al final mostra el resum de cada jugador.

## 6. La prova amb jugadors, en aquest ordinador (5–10 minuts)

Això prova el circuit de la invitació sense necessitat de túnel. Amb `1_servidor.bat` obert i
sense la finestra *Servidor web (no tancar)* del pas 3:

```powershell
.\4_prova_amb_jugadors.bat --local
```

1. Al cap d'uns segons escriu l'**enllaç d'invitació**, del tipus
   `http://localhost:8080/?clau=...`, i també el desa a `informes/web/convidacio.txt`.
2. Obre primer `http://localhost:8080/` **sense** la clau: ha de sortir «Cal l'enllaç
   d'invitació».
3. Obre l'enllaç **amb** la clau: s'obre el joc. Des d'aquí es juga igual que al pas 3.
4. L'agent deixa l'enllaç a l'informe al xat en començar i en acabar. Aquí no s'obre sol:
   el jugador el clica al xat.
5. Per acabar, Ctrl+C a la finestra. Els informes es queden a `informes/web/`.

Quan s'acaba la prova, es tanca el servidor web i els enllaços deixen de funcionar fins que en
tornis a obrir un (amb el pas 3 o el 6).

## 7. La prova amb el túnel, per a la prova de veritat (pendent)

Per als jugadors que no són en aquest ordinador cal `cloudflared`, que encara no està instal·lat:

```powershell
winget install --id Cloudflare.cloudflared
```

Després, doble clic a `4_prova_amb_jugadors.bat`. Escriu un enllaç d'invitació
`https://...trycloudflare.com/?clau=...`, que canvia cada vegada. Cal provar-lo des del mòbil
amb dades mòbils, no amb el wifi de casa, per assegurar que funciona des de fora. Aquest pas
encara no s'ha provat.

## 8. Torneig i banc de proves (uns 4 minuts, opcional)

Les dues ordres juguen molts combats sense ningú. Amb `--out` cap a una carpeta temporal no es
toquen els resultats oficials de `results/`:

```powershell
.venv\Scripts\python.exe -m agent.tournament --agent valor --battles 2 --out $env:TEMP\tfg_torneig
```

```powershell
.venv\Scripts\python.exe -m agent.banc --agent valor --equips teams/meta --combats 1 --rivals Aleatori --processos 4 --out $env:TEMP\tfg_banc
```

- El torneig juga 16 combats en uns 2 minuts i acaba amb una taula per rival.
- El banc juga 90 combats en uns 2 minuts, amb els 10 equips de `teams/meta/`. Contra el rival
  aleatori ha de guanyar més o menys el 95%. El banc sencer són 40 equips i 3.120 combats per rival
  (uns 40 minuts per rival, amb `--processos 14`).

Amb tan pocs combats, els percentatges del torneig són soroll: només serveixen per veure que
funciona.

## 9. Les proves automàtiques (uns 2 minuts)

Amb `1_servidor.bat` obert i sense cap altre `TFGAgent` connectat (tanca primer els passos 3 i 6):

```powershell
.venv\Scripts\python.exe -m unittest agent.test_estimator aprenentatge.test_parser aprenentatge.test_caracteristiques aprenentatge.test_precisio aprenentatge.test_simulador aprenentatge.test_qualitat aprenentatge.test_informe agent.test_servidor_web
```

Ha d'acabar amb `Ran 228 tests` i `OK`, en uns 2 minuts. Pel mig surten missatges com
«[Informe] Preparant l'informe...» i «No s'ha pogut fer l'informe de
...provasensetorns»: són de les proves i són normals. Sense el servidor del joc obert, dues
proves se salten.

## Si alguna cosa no va

| Què passa | Per què | Què fer |
|---|---|---|
| «No s'ha pogut engegar el servidor web al port 8080» | Ja hi ha un servidor web obert (la finestra *Servidor web (no tancar)*) | Tanca-la, o fes servir `--port 8090` |
| L'agent no respon el repte | El format no és [Gen 9 Champions] BSS Reg M-D, o l'agent no està engegat | Torna a fer el repte amb el format bo |
| L'agent no es connecta | `1_servidor.bat` no està obert | Obre'l i torna-ho a provar |
| *Sin conexión* / *Offline* al joc | S'ha tancat el servidor web | Torna a obrir el pas 3 o el 6 |
| L'enllaç de l'informe es queda a «Preparant l'informe...» | L'informe encara es fa, o no hi ha cap servidor web obert que el serveixi | Espera mig minut; si no, mira la finestra de l'agent |
| La prova de la partida sencera falla | Hi ha un altre `TFGAgent` connectat | Tanca els passos 3 i 6 i torna-la a passar |
| «Cal l'enllaç d'invitació» al pas 6 | S'ha obert l'adreça sense la clau | Obre l'enllaç sencer, amb `?clau=` |
