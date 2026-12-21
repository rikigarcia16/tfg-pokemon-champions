# Agent per a Pokémon Champions a Showdown (TFG)

Agent que juga combats de **Pokémon Champions** (format `[Gen 9 Champions] BSS Reg M-D`,
individuals, 6 trien 3) en un servidor local de Pokémon Showdown i explica cada decisió.
En acabar cada combat contra l'agent, el jugador rep un **informe de la partida** amb la
probabilitat de guanyar torn a torn i les seves decisions comparades amb les alternatives.
El format es configura en un sol lloc: `agent/config.py`. Per provar-ho tot pas a pas, amb
què s'hi ha de veure i quant tarda cada cosa: [COM_PROVAR.md](COM_PROVAR.md).

Reg M-D està vigent del 2-12-2026 al 3-3-2027 i és Reg M-C sense prohibicions (24 Pokémon
i 12 objectes més). El servidor local, amb la versió fixada, la continua jugant després.
La prova de concepte es va fer a Reg M-C: vegeu *Reproduir la prova de concepte*.

## Instal·lació des de zero

El repositori no inclou el simulador, el client ni Node.js (són programari d'altres i
pesen molt). A Windows, des de la carpeta del repositori:

1. **Python**: `python -m venv .venv` i `.venv\Scripts\python.exe -m pip install -r requirements.txt`.
2. **Node.js 22**: descomprimir la versió portable `node-v22.11.0-win-x64.zip` de
   https://nodejs.org a `tools\node-v22.11.0-win-x64\` (és el que fa servir `1_servidor.bat`).
3. **Servidor**: `git clone https://github.com/smogon/pokemon-showdown showdown` i
   `git -C showdown checkout 7aa073f`. El primer cop, `1_servidor.bat` el compila sol.
4. **Client web** (només per jugar des del navegador): `git clone
   https://github.com/smogon/pokemon-showdown-client client`, `git -C client checkout 702e90d`,
   compilar-lo segons el seu README (`npm install` i `node build`) i generar la pàgina amb
   `.venv\Scripts\python.exe tools\fer_jugar_html.py`.

## Demo ràpida (per ensenyar)

1. Doble clic a `1_servidor.bat` i deixar la finestra oberta (el primer cop recompila).
2. Doble clic a `3_demo_consola.bat`: l'agent juga un combat contra el bot heurístic de
   poke-env i, a cada torn, mostra les tres millors accions, la seva puntuació i el motiu.
   La repetició queda a `replays_demo/` i s'obre amb doble clic (necessita internet).

**Jugar contra l'agent** (`2_jugar_contra_agent.bat`, amb `1_servidor.bat` obert):

1. S'obre el navegador a `http://localhost:8080/`.
2. *Elegir nombre* (*Choose name*) → qualsevol nom (no cal contrasenya).
3. *Editor de equipos* → *Nuevo equipo* → pestanya *Importar/Exportar*, enganxar
   `teams/equip_b.txt` i, al selector de dalt, triar el format *[Gen 9 Champions] BSS Reg M-D*
   (escrivint «M-D» es troba de seguida).
4. *Buscar un usuario* → `TFGAgent` → *Retar*, amb aquest format i equip. L'agent només
   accepta reptes del seu format: un repte a un altre format s'ignora sense avís.
5. A la finestra de l'agent es veu el raonament de cada torn. Al xat del combat, l'agent
   saluda i deixa l'enllaç a l'informe en començar i en acabar.
6. En acabar cada combat s'obre al navegador l'**informe de la partida** (vegeu
   [Informe de partida per al jugador](#informe-de-partida-per-al-jugador)).

El client de Showdown (`client/`, `smogon/pokemon-showdown-client`, commit `702e90d`) el
serveix `tools/servidor_web.js`: una sola adreça per al client, els equips de prova
(`/equips`), els informes i el joc, perquè fa de pont cap al servidor del port 8000 (també el
WebSocket). `http://localhost:8000` sol no serveix: redirigeix a `localhost.psim.us`, que el
27-10-2026 donava error 522. `jugar.html` el genera `tools/fer_jugar_html.py` a partir del
client de prova: es connecta a la mateixa adreça des d'on s'obre (també per https, a través d'un
túnel), envia el nom d'usuari directament al servidor local i no demana res al servidor d'inicis
de sessió oficial: ni el nom, ni la sessió, ni els equips desats al compte (fins al 21-12-2026
aquestes dues consultes sortien igualment i el navegador les bloquejava). Tampoc no carrega la
configuració remota de play.pokemonshowdown.com, que hi
afegeix publicitat i scripts de seguiment de tercers (Playwire, DoubleClick, Google); els gràfics
i les dades del Pokédex sí que es baixen de play.pokemonshowdown.com.

## Torneig contra baselines

```
.venv\Scripts\python.exe -m agent.tournament --battles 50
.venv\Scripts\python.exe -m agent.tournament --agent valor --battles 50
```

Juga 50 combats per sentit (equips intercanviats) contra tres rivals de poke-env i
escriu `results/regmd/resultats.md` i `.json` (una carpeta per regulació; `--out` en
tria una altra). Desa les repeticions a `replays/` i la traça de cada decisió a `traces/`.
`results/resultats.json` és el resultat de la prova de concepte a M-C i no es toca.
Amb `--agent valor` juga l'agent que fa servir el model (vegeu més avall), desa a
`results/regmd_valor/` i hi afegeix un quart rival: l'agent heurístic.

Resultats a M-D (17-12-2026, amb megaevolució i taula d'ús del rival, 100 combats per rival):
94% contra l'aleatori, 89% contra el de màxima potència i 75% contra el bot heurístic de
poke-env, sense errors. En quatre execucions el resultat ha estat estable (94–97%, 87–89% i
73–75%). L'agent megaevoluciona en 100 dels 300 combats (el Gyarados de l'equip B).

## Proves

```
.venv\Scripts\python.exe -m unittest agent.test_estimator aprenentatge.test_parser aprenentatge.test_caracteristiques aprenentatge.test_precisio aprenentatge.test_simulador aprenentatge.test_informe agent.test_servidor_web -v
```

163 proves: l'estimador (objectes i habilitats de M-D, immunitats, megues, taula d'ús, pantalles,
Body Press, Foul Play, Knock Off, Last Respects, Weather Ball, Slow Start, el que s'aprèn del rival, la
velocitat amb Tailwind, Trick Room i el temps, la velocitat apresa de l'ordre dels torns, els
atacs amb prioritat del rival, l'estimador del 18-12 del rival de referència, les habilitats i
els objectes del 20-12 i la configuració amb què decideixen els agents), la vista prèvia per
trios (també amb el dany del 19-12), el lector de repeticions (estat per torn, accions, Il·lusió, finals de
partida), les característiques del model (simetria, velocitat efectiva, avantatge de tipus), la
precisió i el simulador d'un torn (ordre, precisió, Protect, trampes, megues, baixades pròpies,
U-turn, dos torns, joc de suma zero, pantalles comptades un sol cop, i la fidelitat del 20-12:
Fake Out, Sucker Punch, Focus Sash, Disguise, Intimidate, Rocky Helmet, variació del dany i crítics,
objectes del rival que no s'han vist), l'informe de partida (narració i sort, d'on ve el dany,
apostrofació, frases del «per què», el resum i la targeta diuen la mateixa pèrdua, equips del
servidor, l'habilitat del jugador presa del seu equip, l'habilitat de la mega als equips, escapament del HTML i una prova de punta a punta) i el servidor web (clau d'invitació, camins fora del client, informes per codi, equips
de prova, una partida acabada a la vista prèvia, pont al WebSocket del joc i una partida sencera
d'un jugador que entra pel servidor web, rep l'enllaç al xat i obre l'informe). Les dues últimes necessiten el servidor del joc obert (si
no hi és, se salten) i la partida sencera, que no hi hagi cap altre `TFGAgent` connectat.

## Dades de partides públiques

```
.venv\Scripts\python.exe aprenentatge\descarregar_replays.py all
```

Indexa i descarrega les repeticions públiques d'individuals (M-D, M-C i M-B) a
`aprenentatge/dades/` (no es versiona: conté noms d'usuari). Es pot aturar i reprendre.

```
.venv\Scripts\python.exe -m aprenentatge.construir_dataset
```

Converteix les repeticions en el dataset d'entrenament (`aprenentatge/dades/dataset/`, uns
15 s): una fila per torn amb l'estat públic, les accions i qui guanya; una per partida amb
jugadors pseudonimitzats, rànquings, marques de bot i partició per data (entrenament M-B i
M-C antic, validació M-C recent, prova M-D); i el que s'ha revelat de cada Pokémon. El resum
sense dades personals és a [`results/dataset/resum.md`](results/dataset/resum.md).

## Model de probabilitat de guanyar

```
.venv\Scripts\python.exe -m aprenentatge.entrenar_victoria
```

Entrena un XGBoost que estima, a cada torn, la probabilitat que guanyi cada jugador, i el
compara amb tres referències (sempre 50%, una regla de vius i PS, i regressió logística).
Avalua a M-D amb intervals de confiança per bootstrap de partides i fa dos experiments:
entrenar amb bots i sense, i afegir-hi el rànquing. Uns 5 minuts amb el processador.
Resultats a [`results/model_victoria/resultats.md`](results/model_victoria/resultats.md);
el model, a `aprenentatge/models/victoria_xgb.json` (no es versiona: ocupa 11 MB i es
regenera amb l'ordre de dalt).

Resultat a M-D (617 partides de prova): AUC 0,787 (IC 95% 0,759–0,811) i log-loss 0,548,
davant de 0,733 i 0,600 de la regla de vius i PS. Ben calibrat (ECE 0,040). El model té
restriccions monòtones (més vida o més Pokémon propis mai no baixen la Win%): la precisió
és la mateixa que sense, i és el que cal perquè el simulador compari bé dues opcions.

## Analitzar una partida i precisió a l'estil de Lichess

```
.venv\Scripts\python.exe -m aprenentatge.analitzar_partida gen9championsbssregmd-2723734843
.venv\Scripts\python.exe -m aprenentatge.precisio
```

El primer explica una partida torn a torn (també accepta un enllaç de
replay.pokemonshowdown.com): probabilitat de guanyar, moments clau, torns de mala sort i
les decisions més costoses de cada jugador comparades amb la millor alternativa.
El segon calcula la precisió de Lichess (fórmules del seu codi font) a totes les partides
que el model no ha vist i la valida amb el rànquing. Resultat: copiada tal qual, **mesura
qui guanya, no com de bé es juga** (amb el resultat i el rival fixats, el rànquing propi no
hi té efecte), perquè a Pokémon el canvi d'un torn barreja les dues decisions i l'atzar.
Detalls a [`results/precisio/resultats.md`](results/precisio/resultats.md). La versió que
compara cada decisió amb les alternatives és a la secció següent, i la versió per al jugador,
en una pàgina web, és l'[informe de partida](#informe-de-partida-per-al-jugador).

## Valor de cada opció: precisió real i agent amb el model

```
.venv\Scripts\python.exe -m aprenentatge.qualitat
```

El simulador d'un torn (`aprenentatge/simulador.py`) fa servir l'estat del lector de
repeticions i l'estimador de dany de l'agent: per a cada parell "la meva opció × la del
rival" calcula l'estat del torn següent i el puntua amb el model. La matriu es resol com
un joc de suma zero, i el valor de cada opció és la seva Win% esperada contra el que
s'espera del rival. `aprenentatge.qualitat` ho fa a cada decisió de les partides no vistes
(uns 15 min amb 12 processos; `--nomes-analisi` refà només l'anàlisi) i torna a validar la precisió amb el rànquing:
[`results/qualitat/resultats.md`](results/qualitat/resultats.md).

Primer resultat (16-12-2026, 3.501 partides, 59.039 decisions): ara **la mètrica mesura com
es juga i no qui guanya**. Amb el resultat i el rival fixats, cada 100 punts de rànquing propi fan triar
l'opció millor un 1,5% més sovint (± 0,4; entre persones, +2,6% ± 1,1), i guanyar la
partida només hi suma 0,3 punts de precisió (amb la versió de Lichess en sumava 25).

L'agent `agent/valor.py` fa servir el mateix simulador en directe. Reconstrueix l'estat amb el
lector de repeticions alimentat amb els missatges del servidor i hi afegeix el que sap del
seu equip. Fa el que diuen les regles de l'agent heurístic, llevat que el model hi vegi una
opció que valgui 4 punts de Win% més. Del rival espera l'equilibri de Nash (barrejat amb un
25% a l'atzar); `--rival-esperat model` fa servir el model d'acció.

Al banc de proves de 10 equips (18-12-2026, 540 combats per rival), l'agent amb el model
**guanya l'agent heurístic**: 55,7% (IC 95% 52–60%; l'heurístic contra si mateix, 49,4%).
Contra els altres rivals: 97,0% contra l'aleatori, 90,2% contra el de màxima potència i
81,3% contra el bot heurístic de poke-env (l'agent heurístic: 95,2%, 93,3% i 81,7%).
Esperar del rival el que faria una persona (model d'acció) no canvia res contra l'agent
heurístic, però fa baixar al 74% contra el bot de poke-env, que no juga com una persona.
Taula completa: `results/banc_valor_variants/resum.md`. Amb només 2 equips i 100 combats
(17-12-2026) havia sortit un 46%, dins del soroll.

Amb les millores del 19-12-2026 (estimador i simulador més fidels, velocitat apresa, atacs
amb prioritat i Slow Start; 2.700 combats per variant), l'agent amb el model guanya el
**58,3%** contra l'agent heurístic del 18-12 (IC 95% 56–60%; amb el codi d'abans, 55,9% en
8.100 combats: +2,4 ± 2,2 punts, p = 0,03) i canvia el 19% de les decisions de les regles.
Contra els bots (1.080 combats per rival): 94,9% contra l'aleatori, 92,6% contra el de màxima
potència i 79,8% contra el de poke-env, com l'agent heurístic. Desglossar el banc per equips va
ser el que va fer trobar Slow Start: amb l'equip dels Regi, l'agent amb el model havia baixat
del 42% al 22% de victòries, i ara en guanya el 58%. Totes les variants:
[`results/banc_19-12/resum.md`](results/banc_19-12/resum.md); detall a
`notes/2026-12-19_millores_agent.txt`.

El 20-12-2026 es van afegir a l'estimador les habilitats i els objectes que més canvien el dany
a M-D (Huge Power, Tough Claws, Parental Bond, Thick Fat, Fluffy, baies...), i al simulador els
moviments del primer torn, Sucker Punch, Focus Sash i Sturdy, Disguise, Intimidate, Rocky Helmet
i la variació del dany amb els crítics. El dany i els KO previstos s'acosten molt més als reals
(secció següent), però **l'agent amb el model hi guanya menys**: al banc de proves, amb
qualsevol d'aquestes correccions es queda entre el 52% i el 58%. La causa més gran era la vista
prèvia, que amb el dany nou triava uns altres trios. Per això, per decidir, els dos agents fan
servir l'estimador i el simulador del 19-12, amb l'habilitat de la mega a la vista i les
pantalles comptades un sol cop (fins al 20-12 el simulador les comptava dues vegades). Així
l'agent amb el model guanya el **59,7%** (3.223 de 5.400 combats, IC 95% 58–61%). El 19-12 en feia el
58,3%: la diferència, +1,4 ± 1,2 punts (error estàndard), no és significativa. Contra els bots juga com el 19-12: 94,8% contra
l'aleatori, 91,8% contra el de màxima potència i 80,6% contra el de poke-env (1.080 combats per
rival).
Les correccions es queden com a opcions (`--opcio abilities_20_12=1`, `sim_fidel=1`,
`sim_rolls=1`), i l'informe de partida i `aprenentatge.qualitat` les fan servir. Totes les
variants: [`results/banc_20-12/resum.md`](results/banc_20-12/resum.md); detall a
`notes/2026-12-20_millores_agent.txt`.

Amb l'estimador i el simulador del 20-12-2026, que són els que fa servir l'informe (3.500
partides, 58.974 decisions): els jugadors trien la millor opció el 62% de les vegades, i cada 100
punts de rànquing ho fan un 1,4% més sovint (± 0,4, IC 95%; entre persones, +2,3% ± 1,1). Amb els
del 19-12 sortia pràcticament el mateix (+1,3% ± 0,4). Amb `--aprendre`, a cada torn es fa servir
també el que s'ha après del rival als torns anteriors (dany i velocitat;
`results/qualitat_apren/`, d'on surt la mitjana dels jugadors de l'informe): +1,3% ± 0,4.

## Informe de partida per al jugador

```
.venv\Scripts\python.exe -m aprenentatge.informe gen9championsbssregmd-2723734843 --jugador p1
```

Genera una pàgina web (un sol fitxer HTML, sense cap recurs extern) i l'obre al navegador:

- un resum en frases i quatre xifres: la precisió i les decisions que han estat la millor opció
  (comparades amb la mitjana dels jugadors), les decisions marcades i la sort;
- la probabilitat de guanyar torn a torn, amb les decisions marcades i la sort en una fila a part;
- els tres moments clau, desglossats en el que ja s'esperava del torn, la decisió, la jugada
  del rival i l'atzar (les quatre parts sumen el canvi);
- cada decisió marcada (?! imprecisió, ? error, ?? errada greu, amb els llindars de 5, 10 i 20
  punts) comparada amb les alternatives i amb el motiu, per exemple «Amb Recover acabaves el
  torn amb un 25% més de vida que amb Baneful Bunker»;
- el detall de cada torn, els equips i com es calcula.

La sort (cops crítics, fallades, paràlisis, retrocessos, efectes secundaris...) no compta per
a la nota: es jutja la decisió, no el resultat. Té mode clar i fosc i es pot fer servir amb el
teclat. Opcions: `--jugador` (nom o `p1`/`p2`), `--sortida`, `--anonim` (sense noms ni
identificador), `--no-obrir` i `--sense-aprendre`.

**Automàtic contra l'agent.** `2_jugar_contra_agent.bat` (`python -m agent.play_vs_human`)
fa l'informe en acabar cada combat i el desa a `informes/web/<codi>.html`, amb un codi aleatori
(128 bits) que només té el jugador; `informes/web/index.jsonl` diu de quina partida és cada codi.
L'agent deixa l'enllaç al xat del combat en començar, amb la salutació (així el jugador el té
encara que tanqui el combat abans d'hora), i en acabar, i en local també l'obre al navegador
(`--sense-informe` i `--no-obrir` per evitar-ho, `--url` per donar l'adreça pública). Mentre
es fa, l'enllaç mostra una pàgina d'espera que es recarrega sola; si falla, ho diu (i si la
partida s'ha acabat a la vista prèvia, explica que no hi ha res a analitzar). L'agent per
defecte és el que fa servir el model (`--agent heuristic` per a l'altre). Les repeticions públiques només mostren els moviments que s'han fet servir, i l'informe
compararia menys opcions de les que hi havia: per això `1_servidor.bat` copia l'extensió
`tools/showdown/tfg-equips.ts` al servidor, que en acabar cada combat de `TFGAgent` desa els
equips i els tres Pokémon triats per cada jugador a `showdown/logs/tfg/`. L'informe fa servir
l'equip complet del jugador, però no el de l'agent, que el jugador no coneixia. En una partida
de prova va jutjar 7 decisions en lloc de 3, i la precisió va passar d'un 98,3 inflat a 86,5.
L'extensió també deixa escriure l'agent al xat: el servidor només hi deixa xatejar els usuaris
registrats, i al servidor local no n'hi ha cap. En arrencar, crea una clau a
`showdown/logs/tfg/agent.clau` que només es pot llegir des d'aquest ordinador; l'agent l'envia
amb `/tfgagent` i el servidor el tracta com un usuari verificat. Els missatges privats no són
possibles: els jugadors sense registrar no en poden rebre.

**Privacitat.** Els informes porten els noms dels jugadors: es desen a `informes/` i, com
`replays/` i `showdown/logs/tfg/`, no es versionen. Per a exemples i figures, `--anonim`.

### Revisió amb totes les partides de prova

```
.venv\Scripts\python.exe -m aprenentatge.revisar_informes
```

Fa l'informe anònim de les 617 partides de prova de M-D des de cada costat (1.234 informes) i
comprova que no falli, que les xifres quadrin (probabilitats entre 0 i 100, les parts de cada
moment clau sumen el canvi, cada decisió marcada té el seu perquè) i que el text no tingui restes
(identificadors sense traduir, apòstrofs que falten, `None`...). Resultat
([results/informe_revisio/resum.md](results/informe_revisio/resum.md)): cap error, cap problema
i cap avís; 3,1 s per informe (mediana, un fil; el 90% per sota de 6,0 s); pàgines de 40 KB;
7,6 decisions jutjades i 1,4 de marcades per informe, de mitjana. (Són les xifres amb l'estimador
i el simulador del 20-12, els que fa servir l'informe; amb els del 19-12, 2,1 s i 1,5 marcades.) La primera passada va trobar
83 noms interns al text («psn», «steelbeam» en lloc de «verí» i «Steel Beam») i una decisió
marcada sense perquè per una diferència d'arrodoniment, i llegint les frases d'una prova amb 12
informes van sortir apòstrofs que faltaven («en lloc de Aura Sphere»). Tot està corregit. Les dades de cada informe i una mostra de pàgines són
a `aprenentatge/dades/informe_revisio/` (no es versiona).

## Prova amb jugadors

`4_prova_amb_jugadors.bat` (amb `1_servidor.bat` obert; `python -m agent.prova_jugadors`)
prepara la prova pilot amb 3–5 jugadors: engega el servidor web amb una clau d'invitació nova, un
túnel de Cloudflare perquè s'hi pugui entrar des de qualsevol lloc, i l'agent, que accepta fins a
3 partides alhora. Escriu l'enllaç d'invitació, que també desa a `informes/web/convidacio.txt`.

- Cal `cloudflared` (`winget install --id Cloudflare.cloudflared`, o deixar-lo a
  `tools/cloudflared/`). És un túnel ràpid: no cal compte, l'adreça (`*.trycloudflare.com`) canvia
  cada vegada i el túnel es tanca en acabar. Sense túnel: `4_prova_amb_jugadors.bat --lan`
  (mateixa xarxa) o `--local` (només aquest ordinador, per provar el circuit de la invitació
  sense cloudflared). Altres opcions: `--port`, `--partides`, `--simultanies`, `--team`.
- **Seguretat.** Tot el servidor web, llevat dels informes, demana la galeta que es dona en entrar
  amb l'enllaç d'invitació: sense, respon 403, també al WebSocket. Cada informe té el seu codi
  aleatori. El servidor del joc no s'exposa: només el servidor web, que fa de pont. El servidor
  web no desa adreces IP i no serveix res de fora del client (ni fitxers ocults, ni carpetes).
- El [protocol](prova_jugadors/protocol.md), el
  [full de consentiment](prova_jugadors/consentiment.md) (esborrany per revisar amb el tutor) i
  el [qüestionari](prova_jugadors/questionari.md) (SUS i preguntes sobre l'informe) són a
  `prova_jugadors/`. Les respostes van a `prova_jugadors/respostes/`, que no es versiona.

## Què porta el rival (taula d'ús)

```
.venv\Scripts\python.exe -m aprenentatge.us_rival
```

Compta, per a cada espècie amb 20 conjunts revelats o més a les partides d'entrenament
(213 espècies), la probabilitat de cada moviment, de cada habilitat i de megaevolucionar,
i ho desa a `agent/data/us_rival.json` (dades agregades, sense jugadors; sí que es versiona).
`--totes` fa servir també validació i prova (per a l'agent en directe, no per avaluar).
L'estimador pondera les habilitats desconegudes amb aquesta taula i el simulador dona al
rival els seus moviments probables (≥ 20%) i la mega si la fa almenys la meitat de les
vegades. Els punts d'estadística no es veuen mai a les repeticions: el supòsit de 128 punts
es manté.

## Equips del metajoc i banc de proves

```
.venv\Scripts\python.exe -m aprenentatge.equips_meta
.venv\Scripts\python.exe -m agent.banc --agent heuristic --combats 6
.venv\Scripts\python.exe -m agent.banc --agent valor --combats 6 --rival-esperat model
```

`equips_meta` tria 10 equips d'individuals reals a partir de la previsualització de les
repeticions (només costats de persones, no bots): els 3 més jugats a M-D i 7 més de M-C,
cadascun fet servir per 5–18 jugadors diferents i amb 3 Pokémon en comú com a màxim.
Moviments, habilitat i megapedra són els que aquests jugadors van revelar; l'objecte i els
punts (que no es veuen mai) segueixen regles fixes. Els escriu a `teams/meta/` amb la seva
procedència (`equips.json`) i els valida amb el validador de Showdown.

`agent.banc` juga cada equip contra tots els altres en tots dos sentits (90 parells; 6
combats per parell = 540 per rival), de manera que la força dels equips es compensa:
l'agent heurístic contra si mateix ha de donar el 50%. Escriu `results/banc_<agent>/`, amb el
resultat de cada parell d'equips (per trobar on canvia una variant) i, per a l'agent amb el
model, quantes decisions canvia respecte de les regles. `python -m agent.resum_banc <carpeta>`
fa una taula amb totes les execucions d'una carpeta (`descripcions.json` hi posa el nom de
cada variant).
L'agent heurístic de referència (rival `AgentHeuristic`) és sempre el del 18-12-2026: no
aprèn del rival, fa la vista prèvia d'abans i fa servir l'estimador d'abans (`classic=True`:
sense els moviments especials ni la velocitat amb Tailwind, Trick Room o el temps). Així els
resultats de dies diferents es poden comparar. Altres opcions: `--processos 9` reparteix els
parells entre processos (per a l'agent amb el model, que és lent), `--sense-aprendre`,
`--profunditat 2` (agent amb el model, dos torns) i `--opcio clau=valor` per a qualsevol altra
opció de l'agent (p. ex. `--opcio preview=cobertura` o `--opcio learn_speed=0`). Quan l'agent
aprèn la velocitat del rival, `resultats.md` també diu quantes vegades encerta qui es mou
primer, amb el supòsit i amb el que ha après.

## Validació de l'estimador de dany

```
.venv\Scripts\python.exe -m aprenentatge.validar_dany --max 6000
```

Compara el dany que preveu l'estimador amb el dany real de cada cop a les repeticions
(sense crítics, cops múltiples ni Disguise/Focus Sash/Substitute), amb el supòsit de punts
de l'agent i amb un repartiment ofensiu típic. Escriu `results/dany/`.

També mesura el que l'agent aprèn del rival durant el combat (`agent/inferencia.py`): cada
cop net vist dona la ràtio entre el dany real i el previst, i per a cada Pokémon del rival se'n
treu un multiplicador ofensiu i un de defensiu (físic i especial a part), encongit cap a 1 amb
pocs cops. Quan ja s'han vist cops del mateix Pokémon, l'error baixa de 8,5 a 5,8 punts de % de
PS i els KO reals que no s'esperaven, del 14% al 10%. Des del 19-12-2026 l'estimador també
calcula bé Body Press, Foul Play, Knock Off, Last Respects i Weather Ball (gairebé el 4% dels
atacs); per exemple, l'error de Last Respects baixa de 31,6 a 11,8 punts i el de Body Press,
de 19,8 a 8,9. Des del 20-12-2026 també té les habilitats i els objectes que més canvien el dany
a M-D: als 6.503 cops on canvia la predicció, l'error baixa de 13,4 a 9,2 punts i el biaix, de
+8,0 a −0,8. La probabilitat de KO amb la variació del dany (16 valors del 85% al 100% del màxim)
i els crítics baixa l'error de Brier de 0,099 a 0,080. Per decidir, els agents fan servir
l'estimador del 19-12, perquè al banc de proves hi guanyen més (secció de l'agent amb el model).

Els dos agents ho fan servir en directe (`learn=True`, per defecte) i també aprenen la
velocitat del rival (`learn_speed=True`): quan els dos fan un moviment de la mateixa
prioritat, el que es mou primer és el més ràpid, i com que l'agent sap la seva velocitat
exacta, cada torn així dona un mínim o un màxim de la del rival. Es fa servir la velocitat més
alta de les habituals que hi caben (32 punts amb naturalesa favorable, 32, 0 o 0 amb
naturalesa desfavorable; amb Choice Scarf si és més ràpid que el màxim). Els cops i l'ordre
dels torns es llegeixen amb `aprenentatge/cops.py`, que fan servir tant la validació com els
agents.

## Qui es mou primer

```
.venv\Scripts\python.exe -m aprenentatge.validar_ordre --max 6000
```

Per a cada torn de les repeticions en què els dos actius fan un moviment de la mateixa
prioritat, mira si el supòsit de velocitat de l'estimador (la màxima, per als dos) encerta qui
es mou primer. A les 6.000 partides de prova (24.431 torns) encerta el 87,7%, però només el
72,9% quan les dues velocitats suposades es diferencien menys d'un 10%. Escriu
`results/ordre/`. El que l'agent aprèn de la velocitat del rival es comprova al banc de proves,
on l'agent sap la seva: quan ja ha vist el mateix Pokémon, encerta qui es mou primer el 85–92%
de les vegades, quan el supòsit ho feia el 74–85%.

## Què farà el rival (model d'acció)

```
.venv\Scripts\python.exe -m aprenentatge.model_accio extreure
.venv\Scripts\python.exe -m aprenentatge.model_accio entrenar
```

Per a cada decisió de les repeticions, el simulador dona les opcions del jugador i el seu
valor; un XGBoost aprèn quina tria la gent (5.000 partides d'entrenament, 80.000 decisions).
`--rival-esperat model` fa que l'agent amb el model esperi del rival el que prediu aquest
model en lloc del 75% Nash + 25% a l'atzar (no és el valor per defecte: contra el bot de
poke-env fa jugar pitjor). Escriu `aprenentatge/models/accio.json`
(no es versiona) i `results/model_accio/`.

## Estructura

| Ruta | Què hi ha |
| --- | --- |
| `showdown/` | Pokémon Showdown (commit `7aa073f`, 4-12-2026) amb el mod `champions` (no es versiona) |
| `client/` | Client web de Showdown compilat en local (no es versiona) |
| `tools/node-v22.11.0-win-x64/` | Node portable que fan servir els scripts (no es versiona) |
| `requirements.txt` | Versions exactes dels paquets de Python |
| `tools/export_dex.js` | Exporta espècies, moviments i taula de tipus del mod Champions |
| `tools/validate.js` | Valida un equip contra un format: `node tools/validate.js <format> <fitxer>` |
| `tools/megapedres.js` | Llista les megapedres de Champions i la forma que donen a cada espècie |
| `tools/showdown/tfg-equips.ts` | Extensió del servidor: desa els equips dels combats de `TFGAgent` per a l'informe i el deixa escriure al xat dels combats (la copia `1_servidor.bat`) |
| `tools/servidor_web.js` | Servidor web: client, equips de prova, informes per codi i pont al servidor del joc, amb clau d'invitació |
| `tools/fer_jugar_html.py` | Genera `jugar.html`: el client de prova que es connecta a la mateixa adreça, sense publicitat |
| `agent/config.py` | Format que juga l'agent |
| `agent/data/champions_dex.json` | Dades de Champions exportades del simulador (`tools/export_dex.js`) |
| `agent/dex.py` | Dades de Champions i fórmula d'estadístiques (punts en lloc d'EV) |
| `agent/estimator.py` | Estimador de dany sota informació parcial |
| `agent/inferencia.py` | El que s'aprèn del rival durant el combat: dany (cops vistos) i velocitat (ordre dels torns) |
| `agent/vista_previa.py` | Vista prèvia per trios (cobertura), opcional |
| `agent/heuristic.py` | Agent: team preview, puntuació de moviments i canvis, formes, traça |
| `agent/valor.py` | Agent que fa servir el model: segueix l'estat amb el lector i tria amb el simulador |
| `agent/rival.py`, `agent/data/us_rival.json` | Què porta cada espècie (moviments, habilitats, megues), comptat a les repeticions |
| `agent/tournament.py` | Torneig reproduïble amb IC del 95% (Wilson) |
| `agent/banc.py` | Banc de proves: tots els parells d'equips del metajoc contra cada rival |
| `agent/resum_banc.py` | Taula resum de diverses execucions del banc (`results/banc_19-12/resum.md`) |
| `agent/play_vs_human.py` | Jugar contra una persona: decisions narrades, enllaç a l'informe al xat i informe en acabar cada combat |
| `agent/prova_jugadors.py` | Prova amb jugadors: servidor web amb clau d'invitació, túnel i agent |
| `agent/test_servidor_web.py` | Proves del servidor web i del lliurament de l'informe (amb una partida sencera) |
| `agent/demo.py`, `agent/pilot.py` | Combat narrat contra el bot de poke-env i prova mínima amb jugadors aleatoris |
| `agent/test_estimator.py` | Proves de l'estimador |
| `results/` | Resultats dels torneigs (`resultats.json`: prova de concepte a M-C; `regmd/`: M-D) |
| `aprenentatge/descarregar_replays.py` | Índex i descàrrega de repeticions públiques |
| `aprenentatge/parser.py` | Lector de repeticions: estat públic per torn, accions, conjunts revelats |
| `aprenentatge/construir_dataset.py` | Dataset en Parquet: pseudonimització, bots i partició per data |
| `aprenentatge/test_parser.py` | Proves del lector |
| `aprenentatge/caracteristiques.py` | Característiques d'un torn vistes des de cada jugador (simètriques) |
| `aprenentatge/entrenar_victoria.py` | Entrenament i avaluació del model de probabilitat de guanyar |
| `aprenentatge/test_caracteristiques.py` | Proves de les característiques |
| `aprenentatge/precisio.py` | Precisió a l'estil de Lichess i la seva validació |
| `aprenentatge/analitzar_partida.py` | Explica una partida torn a torn |
| `aprenentatge/test_precisio.py` | Proves de la precisió |
| `aprenentatge/simulador.py` | Simulador d'un torn i valor de cada opció (joc de suma zero) |
| `aprenentatge/qualitat.py` | Precisió real: cada decisió comparada amb les alternatives |
| `aprenentatge/us_rival.py` | Construeix la taula d'ús del rival |
| `aprenentatge/equips_meta.py` | Equips del metajoc a partir de les repeticions (`teams/meta/`) |
| `aprenentatge/validar_dany.py` | Dany previst per l'estimador contra el dany real de les repeticions |
| `aprenentatge/cops.py` | Cops d'atac i ordre de cada torn a partir del protocol (validació i agents) |
| `aprenentatge/validar_ordre.py` | Qui es mou primer a les repeticions: encert del supòsit de velocitat |
| `aprenentatge/model_accio.py` | Model del que tria un jugador entre les seves opcions |
| `aprenentatge/test_simulador.py` | Proves del simulador |
| `aprenentatge/informe.py` | Informe de partida: narració, sort, decisions, per què i moments clau |
| `aprenentatge/informe_html.py` | Pàgina web de l'informe (un sol fitxer, mode clar i fosc) |
| `aprenentatge/test_informe.py` | Proves de l'informe |
| `aprenentatge/revisar_informes.py` | Revisió de l'informe amb les 617 partides de prova (`results/informe_revisio/`) |
| `aprenentatge/models/` | Model entrenat i llista de columnes (no es versiona) |
| `teams/` | Equips de prova validats per a Reg M-D (i M-C); `teams/meta/`: 10 equips del metajoc |
| `memoria/` | Memòria del TFG, figures i Product Vision Board (figures: `memoria/font/figures.py`; captures de l'informe: `memoria/font/captures_informe.py`) |
| `notes/` | Notes de treball de cada pas |
| `prova_jugadors/` | Protocol, full de consentiment i qüestionari de la prova pilot |
| `informes/`, `replays/` | Informes (a `informes/web/`, per codi) i logs dels combats contra l'agent (no es versionen: hi surten noms) |

## Reproduir la prova de concepte (Reg M-C)

Els resultats de `results/resultats.json` es van obtenir amb el Showdown del commit
`cbdc851` i les dades de joc d'aquella versió. El mod de Champions ha canviat després
(precisions, Toxic Boost, habilitats de megues), així que per reproduir-los cal tornar a
les versions etiquetades:

```
git checkout v0.1-regmc
git -C showdown checkout cbdc851
```

(A l'ordinador de l'autor, `cbdc851` també té l'etiqueta local `tfg-regmc`.)

## Coses apreses

- Showdown ja implementa Champions (`data/mods/champions`); poke-env 0.16.1 el juga sense canvis.
- Al mod Champions el camp `EVs` conté **punts d'estadística** (0–32, 66 en total) i la
  fórmula a nivell 50 és `base + punts + 20` (PS: `base + punts + 75`).
- La calculadora de poke-env necessita les estadístiques exactes del rival, que en un
  combat real no es coneixen: per això l'agent té el seu propi estimador.
- Objectes: Choice Band, Choice Specs i Assault Vest estaven prohibits a M-C i es permeten
  a M-D. Heavy-Duty Boots no existeix a Champions.
- poke-env no actualitza l'espècie quan el rival megaevoluciona i té habilitats de megues
  que no són les de Champions: l'agent segueix la forma amb els missatges del protocol.
- Windows 11 amb el Control intel·ligent d'aplicacions bloqueja DLL sense signar de les
  versions més noves d'alguns paquets (pandas 3.1, scikit-learn 1.10): per això
  `requirements.txt` fixa versions anteriors que sí que es carreguen.
- Als logs públics, el 85% de les partides de M-C tenen algun compte que comença 12 partides
  o més en una hora (ritme de bot); 22 comptes en comencen més de 30.
- XGBoost fa servir per defecte tots els fils del processador: amb diversos processos alhora
  (`aprenentatge.qualitat`) cal posar-ne un per procés, o tot va unes 3 vegades més lent.
- Un model que prediu bé qui guanya (AUC) no és per força bo per triar jugades: sense
  restriccions monòtones, l'agent que en feia cas guanyava el 7% contra l'agent heurístic.
- El mateix passa amb les peces de l'agent: un estimador de dany i un simulador més precisos,
  validats amb cops reals, el van fer guanyar 2–3 punts menys al banc de proves (secció de
  l'agent amb el model). Arreglar els combats perduts que s'han mirat tampoc no vol dir guanyar-ne
  més: cada canvi s'ha de mesurar amb el banc complet.
- Al banc de proves, el mateix codi dona gairebé el mateix resultat (1.612 i 1.611 victòries de
  2.700): els dos agents són deterministes i cada parell d'equips acaba quasi sempre igual. Per
  això les variants es comparen parell a parell.
- Amb molts processos alhora (24 del banc de proves i 8 de `aprenentatge.qualitat`), Windows es
  pot quedar sense memòria virtual en carregar XGBoost (WinError 1455): cal repartir-los.

## Limitacions conegudes (feina del TFG)

- Els punts d'estadística del rival es suposen fixos: el supòsit suma 128, quan el màxim
  legal és 66; és el pitjor cas de cada estadística per separat, no un repartiment possible.
  Les repeticions no els revelen mai. Tot i així, el dany previst no té biaix (ràtio mediana
  0,99 amb 34.133 cops reals), i durant el combat l'agent corregeix el dany i la velocitat de
  cada rival amb el que veu; el que no fa és deduir-ne els punts o l'objecte. Les habilitats i
  els moviments surten de la taula d'ús, que sobrevalora les habilitats que s'anuncien soles.
- El simulador mira un sol torn endavant (mirar-ne dos no millora). Fer cas del model a totes
  les decisions fa l'agent massa prudent: per això segueix les regles de l'agent heurístic
  llevat que el model hi vegi una opció 4 punts de Win% millor.
- Per decidir, els agents fan servir l'estimador i el simulador del 19-12, menys precisos que
  els del 20-12: amb els nous guanyen 2–3 punts menys al banc de proves, i no se n'ha trobat la
  causa exacta. La vista prèvia puntua cada Pokémon només pel dany (sense velocitat, prioritat
  ni habilitats com Emergency Exit).
- No es modelen el bloqueig dels objectes Choice del rival, Weakness Policy, Unaware ni els
  terrenys (Psychic Terrain bloqueja la prioritat; Expanding Force, Grassy Glide). Choice
  Band, Choice Specs i Assault Vest del rival només es tenen en compte si s'han revelat.
- Els rivals de referència de poke-env decideixen amb les dades de moviments de gen9,
  no amb les de Champions.
- L'informe de partida hereta els límits del simulador (un sol torn endavant: una jugada que
  prepara els torns següents pot semblar pitjor del que és) i, a les repeticions públiques,
  només coneix els moviments que s'han vist. Si el Pokémon del jugador es debilita abans de
  moure's, la seva tria no surt al log i no es jutja (el servidor la desa, però encara no es fa
  servir). Encara no s'ha provat amb jugadors.
- El nom `TFGAgent` només està protegit mentre l'agent és connectat; la protecció de la prova
  amb jugadors és la clau d'invitació. Algunes imatges de megaevolucions de Champions no surten
  al client local.

## Llicència

Codi publicat amb llicència [MIT](LICENSE). Pokémon Showdown i poke-env, en què es basa,
també són MIT. Pokémon és una marca de Nintendo, Creatures Inc. i GAME FREAK; aquest
repositori no inclou cap material seu.
