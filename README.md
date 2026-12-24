# Agent per a Pokémon Champions a Showdown (TFG)

Agent que juga combats de **Pokémon Champions** (format `[Gen 9 Champions] BSS Reg M-D`,
individuals, 6 trien 3) en un servidor local de Pokémon Showdown i explica cada decisió.
En acabar cada combat contra l'agent, el jugador rep un **informe de la partida** amb la
probabilitat de guanyar torn a torn i les seves decisions comparades amb les alternatives.
El format es configura en un sol lloc: `agent/config.py`. Per provar-ho tot pas a pas, amb
què s'hi ha de veure i quant tarda cada cosa: [COM_PROVAR.md](COM_PROVAR.md).

També juga a **VGC** (`[Gen 9 Champions] VGC 2026 Reg M-D`, dobles, 6 trien 4), el format oficial de
competició, amb un altre agent, altres models i el mateix informe: [vgc/README.md](vgc/README.md). La
resta d'aquest document és d'individuals.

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
5. **Models** (no es versionen): descarregar les repeticions públiques i entrenar-los. Sense, l'agent
   d'individuals juga només amb les regles, sense informe, i el de VGC no arrenca. Els d'individuals es
   fan amb les tres ordres de [Dades](#dades-de-partides-públiques) i
   [Model](#model-de-probabilitat-de-guanyar); els de VGC, amb les de
   [vgc/README.md](vgc/README.md#dades-i-models).

## Jugar contra l'agent

Doble clic a `2_jugar_contra_agent.bat`. En uns 20 segons (el primer cop, un parell de minuts, perquè
compila el servidor) engega el servidor del joc, el servidor web i els dos agents, i obre el navegador a
`http://localhost:8080/`. Allà:

- **Juga a individuals** o **Juga a dobles (VGC)** comencen una partida amb un clic: posen un nom i un
  equip a l'atzar. A `/equips` es pot triar l'equip, i la portada explica com jugar amb un de propi.
- En començar, l'agent deixa al xat l'enllaç a l'**informe de la partida**, que en acabar també s'obre sol
  (vegeu [Informe de partida per al jugador](#informe-de-partida-per-al-jugador)).
- Les decisions de l'agent surten a la finestra. En tancar-la, s'atura tot.

Cada agent juga fins a tres partides alhora: si algú més el repta, la seva comença quan n'acaba una. Si
es recarrega la pàgina a mitja partida, s'hi torna; i si el jugador se'n va, al cap de mig minut l'agent
posa el temporitzador. Ho engega `agent/jugar.py`, que fa servir el que ja estigui engegat (per exemple,
`1_servidor.bat`).

Per veure jugar l'agent sense navegador: `1_servidor.bat` i, quan estigui a punt, `3_demo_consola.bat`.
Juga un combat contra el bot heurístic de poke-env i, a cada torn, mostra les tres millors accions, la
seva puntuació i el motiu. La repetició queda a `replays_demo/` i s'obre amb doble clic (necessita
internet).

La guia [COM_PROVAR.md](COM_PROVAR.md) ho recorre tot pas a pas.

El client de Showdown (`client/`, `smogon/pokemon-showdown-client`, commit `702e90d`) el
serveix `tools/servidor_web.js`: una sola adreça per al client, els equips de prova
(`/equips`), els informes i el joc, perquè fa de pont cap al servidor del port 8000 (també el
WebSocket). `http://localhost:8000` sol no serveix: redirigeix a `localhost.psim.us`, que el
27-10-2026 donava error 522. `jugar.html` el genera `tools/fer_jugar_html.py` a partir del
client de prova: es connecta a la mateixa adreça des d'on s'obre (també per https, a través d'un
túnel), envia el nom d'usuari directament al servidor local i no demana res al servidor d'inicis
de sessió oficial: ni el nom, ni la sessió, ni els equips desats al compte (fins al 21-12-2026
aquestes dues consultes sortien igualment i el navegador les bloquejava). Com que no hi ha sessió, el
nom es recorda al navegador, i cap combat s'obre fins que han arribat els gràfics: sense això, recarregar
la pàgina a mitja partida la perdia (24-12-2026). Tampoc no carrega la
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
.venv\Scripts\python.exe -m unittest agent.test_estimator aprenentatge.test_parser aprenentatge.test_caracteristiques aprenentatge.test_precisio aprenentatge.test_simulador aprenentatge.test_qualitat aprenentatge.test_informe agent.test_servidor_web -v
```

235 proves, repartides així:

- **Estimador i agents** (`agent.test_estimator`): objectes i habilitats que canvien el dany,
  immunitats, megues, taula d'ús, pantalles, moviments amb potència pròpia (Body Press, Foul Play,
  Knock Off, Last Respects, Weather Ball), Slow Start, el que s'aprèn del rival (dany i velocitat),
  el perfil de cada espècie, les estadístiques exactes, la vista prèvia i la configuració amb què
  decideixen els agents (també la de l'agent de referència del 18-12).
- **Lector de repeticions** (`aprenentatge.test_parser`): estat per torn, accions, habilitats que es
  revelen, Il·lusió, sort i finals de partida.
- **Model i precisió de Lichess** (`test_caracteristiques`, `test_precisio`): simetria, velocitat
  efectiva, avantatge de tipus i fórmules.
- **Simulador** (`test_simulador`): opcions legals, el torn (ordre, precisió, Protect, trampes,
  megues, U-turn, Fake Out, Focus Sash, Intimidate, crítics...), joc de suma zero, dos torns, qui
  entra després d'un KO i el perfil del rival.
- **Validació de les decisions** (`test_qualitat`): quines decisions es jutgen, quants dels punts
  marcats es perden de veritat i el calibratge amb partides reals.
- **Informe** (`test_informe`): narració i sort, apostrofació, frases del «per què», les tries i els
  equips que desa el servidor, escapament de l'HTML i una partida de punta a punta.
- **Servidor web i jugadors** (`agent.test_servidor_web`): clau d'invitació, camins fora del client,
  informes per codi, equips de prova, una partida acabada a la vista prèvia, el llançador (que avisi si
  un servidor no arrenca i que ho aturi tot), els jugadors que repten quan l'agent és ple, que retiren el
  repte o que marxen a mitja partida, i una partida sencera contra cada agent d'un jugador que entra pel
  servidor web, rep l'enllaç al xat i obre l'informe. Set d'aquestes proves necessiten el servidor del joc
  obert (si no hi és, se salten), i les partides senceres, que no hi hagi cap altre `TFGAgent` ni
  `TFGAgentVGC` connectat.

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

```
.venv\Scripts\python.exe -m aprenentatge.experiments_victoria
```

Prova de millorar-lo de sis maneres, entrenades amb les mateixes partides i comparades torn a torn
amb l'oficial: característiques d'enfrontament entre Pokémon, descomptar la força de cada compte,
arbres fets de mitjanes, una xarxa neuronal, un random forest i les partides més recents.
Cap no el millora a M-D, el format que es juga (les d'enfrontament guanyen 0,012 de log-loss a M-C, on
gairebé totes les partides són de bots, i res a M-D), i el model no canvia. Taula completa a
[`results/experiments_victoria/resultats.md`](results/experiments_victoria/resultats.md).

## Analitzar una partida i precisió a l'estil de Lichess

```
.venv\Scripts\python.exe -m aprenentatge.analitzar_partida gen9championsbssregmd-2723448562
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
.venv\Scripts\python.exe -m aprenentatge.qualitat --aprendre
.venv\Scripts\python.exe -m aprenentatge.validar_simulador
```

Per a cada parell «la meva opció × la del rival», el simulador (`aprenentatge/simulador.py`) juga el
torn amb les regles del joc (`aprenentatge/torn.py`) i puntua amb el model cada manera com pot
acabar. La matriu es resol com un joc de suma zero, i el valor de cada opció és la seva Win%
esperada contra el que s'espera del rival. Les opcions que competeixen amb la millor es miren un
torn més enllà: cada estat val la mitjana del que en diu el model i del que val el torn següent.
Després d'un KO també es valora qui entra, segons com va el torn següent amb cada Pokémon.

**El torn, comparat amb el motor de Showdown.** `validar_simulador` posa 2.412 situacions a l'atzar,
amb 363 moviments, al motor real i les juga 100 vegades cadascuna. L'error mitjà del simulador és de
0,30 punts de Win% (només per l'atzar d'aquestes 100 vegades ja seria de 0,27). Amb el d'abans del
23-12-2026 era de 3,75, i l'11% de les situacions fallaven de 10 punts o més; ara, cap
([`results/simulador/resultats.md`](results/simulador/resultats.md)).

**Les decisions.** `aprenentatge.qualitat` valora cada decisió de les partides que el model no ha
vist i comprova tres coses ([`results/qualitat_apren/resultats.md`](results/qualitat_apren/resultats.md)):

- **Que la nota mesuri com es juga i no qui guanya.** Amb el resultat i el rànquing del rival fixats,
  cada 100 punts de rànquing fan triar la millor opció un 1,4% més sovint (± 0,4; entre persones, 1,9% ±
  1,0), i guanyar només suma 0,7 punts de precisió. Amb la versió de Lichess, el rànquing no hi tenia
  cap efecte i guanyar hi sumava 25 punts.
- **Que els punts que es marquen com a perduts es perdin de veritat.** Si una decisió marcada diu que
  s'han perdut 10 punts, aquestes partides s'haurien de guanyar 10 punts menys sovint del que valia la
  millor opció. En diu 9,7 de mitjana i se'n perden 10,1 ± 1,3; amb el simulador del 20-12 en deia 13 i
  se'n perdien 6.
- **Que la gràfica de l'informe encerti.** És el valor de la millor opció a l'inici de cada torn: quan
  diu 65%, es guanyen el 64% de les partides, i prediu qui guanya millor que el model sol.

**El calibratge.** Perquè això surti així, els valors del simulador es corregeixen amb partides reals
(`qualitat.calibrated`): és optimista (els valors dels dos jugadors en un mateix torn sumaven 108 en
lloc de 100) i exagera les diferències entre opcions. Només es compta la part que es perd de veritat: el
70%, i menys si el jugador es prepara en lloc d'atacar (30%) o si tria qui entra després d'un KO (40%).
Ajustat només amb partides de M-C, també quadra a M-D.

`--aprendre` fa servir a cada torn el que ja s'ha après del rival (dany i velocitat), com l'informe.
Triga una hora i mitja amb 18 processos; `--max` limita les partides, `--nomes-analisi` refà només
l'anàlisi (15 segons; n'hi ha prou per canviar el calibratge), `--torns 1` mira un sol torn i
`--equip-complet` suposa que es coneix tot l'equip del jugador, com als combats contra l'agent
(`results/qualitat_equip/`). Com es va fer i què s'ha descartat:
`notes/2026-12-23_informe_jugades.txt`.

L'agent `agent/valor.py` fa servir el mateix simulador en directe. Reconstrueix l'estat amb el
lector de repeticions alimentat amb els missatges del servidor i hi afegeix el que sap del
seu equip. Fa el que diuen les regles de l'agent heurístic, llevat que el model hi vegi una
opció que valgui 4 punts de Win% més. Del rival espera l'equilibri de Nash (barrejat amb un
25% a l'atzar); `--rival-esperat model` fa servir el model d'acció.

Des del 23-12-2026 decideix amb les mateixes peces que l'informe: el torn sencer, el que sol portar
cada espècie i dos torns. Al banc de proves (40 equips; 3.120 combats contra l'agent heurístic de
referència, el del 18-12, i 1.560 contra cada bot; entre parèntesis, l'IC 95% per equips):

| Agent | Contra la referència | Màxima potència | Bot de poke-env |
|---|---|---|---|
| Heurístic | 49,7% (48–52%) | 90,8% | 78,7% |
| Amb el model, com el 20-12 | 52,3% (50–55%) | 91,2% | 79,2% |
| Amb el model, un sol torn (`--profunditat 1`) | 58,8% (56–62%) | 93,3% | 83,3% |
| **Amb el model, dos torns (per defecte)** | **61,7%** (59–65%) | 93,5% | 85,4% |

L'agent nou guanya 9,5 punts més que el del 20-12 (IC 95% de 5,8 a 13,4, parell d'equips a parell
d'equips), i més amb 35 dels 40 equips. Amb un sol torn ja en guanya 6,6 més; el segon n'hi suma 2,9
(de −0,1 a 6,1), al límit del que es pot assegurar, i fa que cada decisió tardi
0,2 segons de mediana (el 90%, menys de 0,7; alguna, fins a 9). Totes les variants:
[`results/banc_23-12/resum.md`](results/banc_23-12/resum.md); detall a
`notes/2026-12-23_informe_jugades.txt`.

La referència té errors que ja estan corregits, i la millora podia venir només d'aprofitar-los. Contra
l'agent heurístic d'ara (`--rivals HeuristicActual`, 1.560 combats), l'agent nou guanya el
59,7% (56–64%), i el del 20-12, el 51,6%: +8,1 punts, de +3,5 a +13,0.

Fins al 20-12-2026 el banc només tenia deu equips, i els resultats d'aquells dies (55,7% el 18-12,
58,3% el 19-12 i 59,7% el 20-12) només valen per a aquells deu: amb quaranta, l'agent del 20-12
en guanya el 52,3%, i no es pot dir que fos millor que l'heurístic. El que se'n va aprendre:

- Esperar del rival el que faria una persona (model d'acció) no canviava res contra l'agent heurístic,
  però feia perdre contra el bot de poke-env (del 81% al 74%), que no juga com una persona. Amb quaranta
  equips no s'ha tornat a provar (`results/banc_valor_variants/resum.md`).
- Desglossar el banc per equips fa trobar errors: amb l'equip dels Regi, l'agent havia baixat del 42%
  al 22% de victòries perquè l'estimador no tenia en compte Slow Start
  ([`results/banc_19-12/resum.md`](results/banc_19-12/resum.md)).
- Amb deu equips, fer la vista prèvia amb el dany nou semblava que feia perdre l'agent
  ([`results/banc_20-12/resum.md`](results/banc_20-12/resum.md)). Amb quaranta dona el mateix
  (+0,6 punts, de −2,5 a +3,8), i es continua fent amb el del 19-12.

## Informe de partida per al jugador

```
.venv\Scripts\python.exe -m aprenentatge.informe gen9championsbssregmd-2723448562 --jugador p1
```

Genera una pàgina web (un sol fitxer HTML, sense cap recurs extern) i l'obre al navegador:

- un resum en frases i quatre xifres: la precisió i les decisions que han estat la millor opció
  (comparades amb la mitjana dels jugadors), les decisions marcades i la sort;
- la probabilitat de guanyar torn a torn si es tria la millor opció, amb les decisions marcades i la
  sort en una fila a part;
- els tres moments clau, desglossats en la decisió, la jugada del rival, l'atzar i, si ha caigut algú,
  qui ha entrat (les parts sumen el canvi), i amb la causa principal en una frase («Latios ha caigut, i
  només queia el 16% de les vegades»);
- cada decisió marcada (?! imprecisió, ? error, ?? errada greu, amb els mateixos llindars que Lichess:
  5, 10 i 15 punts) comparada amb les alternatives i amb el motiu, per exemple «Amb Recover acabaves el
  torn amb un 20% més de vida que amb Baneful Bunker». També es jutja qui s'ha fet entrar després
  d'un KO i el que s'havia triat quan el Pokémon cau abans de moure's;
- el detall de cada torn, els equips i com es calcula.

La sort (cops crítics, fallades, paràlisis, retrocessos, efectes secundaris...) no compta per
a la nota: es jutja la decisió, no el resultat. Té mode clar i fosc i es pot fer servir amb el
teclat. Opcions: `--jugador` (nom o `p1`/`p2`), `--sortida`, `--anonim` (sense noms ni
identificador), `--no-obrir` i `--sense-aprendre`.

**Automàtic contra l'agent.** Amb `2_jugar_contra_agent.bat`, l'agent (`python -m agent.play_vs_human`)
fa l'informe en acabar cada combat i el desa a `informes/web/<codi>.html`, amb un codi aleatori
(128 bits) que només té el jugador; `informes/web/index.jsonl` diu de quina partida és cada codi.
L'agent deixa l'enllaç al xat del combat en començar, amb la salutació (així el jugador el té
encara que tanqui el combat abans d'hora), i en acabar, i en local també l'obre al navegador
(`--sense-informe` i `--no-obrir` per evitar-ho, `--url` per donar l'adreça pública). Mentre
es fa, l'enllaç mostra una pàgina d'espera que es recarrega sola; si falla, ho diu (i si la
partida s'ha acabat a la vista prèvia, explica que no hi ha res a analitzar). L'agent per
defecte és el que fa servir el model (`--agent heuristic` per a l'altre). Les repeticions públiques només mostren els moviments que s'han fet servir, i l'informe
compararia menys opcions de les que hi havia: per això, en engegar el servidor, es copia l'extensió
`tools/showdown/tfg-equips.ts` al servidor, que en acabar cada combat de `TFGAgent` desa els
equips, els tres Pokémon triats per cada jugador i el que han triat a cada torn, a
`showdown/logs/tfg/`. L'informe fa servir l'equip complet i les tries del jugador, però no els de
l'agent, que el jugador no coneixia. En una partida de prova va jutjar 7 decisions en lloc de 3, i la
precisió va passar d'un 98,3 inflat a 86,5.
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
i cap avís; 9,1 decisions jutjades i 0,9 de marcades per informe, de mitjana; pàgines de 41 KB.

Amb l'ordinador lliure i un sol procés, un informe tarda 8,6 s de mediana (64 partides de prova; el
90%, menys de 21 s); fins al 20-12, quan el simulador només mirava un torn, en tardava 3,1. Els temps
de `resum.md` són més llargs perquè la revisió es va fer amb l'ordinador ple.

La primera passada, el 20-12, va trobar 83 noms interns al text («psn», «steelbeam» en lloc de «verí»
i «Steel Beam») i una decisió marcada sense perquè per una diferència d'arrodoniment, i llegint les
frases d'una prova amb 12 informes van sortir apòstrofs que faltaven («en lloc de Aura Sphere»). Tot
està corregit. Les dades de cada informe i una mostra de pàgines són a
`aprenentatge/dades/informe_revisio/` (no es versiona).

## Prova amb jugadors

`4_prova_amb_jugadors.bat` (`python -m agent.prova_jugadors`) prepara la prova pilot amb 3–5
jugadors: engega el servidor del joc, el servidor web amb una clau d'invitació nova, un túnel de
Cloudflare perquè s'hi pugui entrar des de qualsevol lloc, i els dos agents, que accepten fins a
3 partides alhora cadascun. Cada jugador obre l'enllaç i clica un dels dos botons. Escriu l'enllaç d'invitació, que també desa a `informes/web/convidacio.txt`.

- Cal `cloudflared` (`winget install --id Cloudflare.cloudflared`, o deixar-lo a
  `tools/cloudflared/`). És un túnel ràpid: no cal compte, l'adreça (`*.trycloudflare.com`) canvia
  cada vegada i el túnel es tanca en acabar. Sense túnel: `4_prova_amb_jugadors.bat --lan`
  (mateixa xarxa) o `--local` (només aquest ordinador, per provar el circuit de la invitació
  sense cloudflared). Altres opcions: `--port`, `--partides`, `--simultanies`.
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

Compta, per a cada espècie, la probabilitat de cada moviment, de cada habilitat i de
megaevolucionar (dades agregades, sense jugadors; sí que es versionen). L'estimador pondera les
habilitats desconegudes amb aquesta taula i el simulador dona al rival els seus moviments
probables (≥ 20%) i la mega si la fa almenys la meitat de les vegades. N'hi ha dues:

- `agent/data/us_rival.json`: només les partides d'entrenament, totes d'abans de M-D (213
  espècies). La fan servir les validacions i el banc de proves.
- `agent/data/us_rival_producte.json`: totes les partides, les de M-D amb més pes (283 espècies). La
  fan servir l'informe i l'agent quan juga contra persones. Un de cada cinc Pokémon que surten a
  M-D (Heatran, Latios, els Regi...) no és a l'altra. A M-D, el 70% dels moviments que els Pokémon
  fan servir són entre els quatre que se'ls suposa; amb la taula d'entrenament, el 59%
  ([`results/us_rival/resultats.md`](results/us_rival/resultats.md)).

```
.venv\Scripts\python.exe -m aprenentatge.perfil_especie
```

Els punts d'estadística i molts objectes no es veuen mai a les repeticions, però es dedueixen del que
passa: el **perfil de cada espècie** (`agent/perfil.py`) diu quant de dany sol fer i rebre respecte del
que preveu l'estimador, com de ràpida sol ser i quina habilitat hi encaixa. S'ajusta amb els 222.788
cops nets i l'ordre dels torns de les 26.546 partides, i durant el combat el que es veu del rival
concret el corregeix. Amb partides que l'ajust no ha vist, i sumant-hi el que s'aprèn durant el combat,
l'error del dany baixa de 6,2 a 4,6 punts de PS a M-C i de 7,1 a 6,0 a M-D, i qui es mou primer
s'encerta el 91% i el 93% de les vegades (abans, el 87% i el 90%). Taula a
[`results/perfil/resultats.md`](results/perfil/resultats.md). El fan servir l'informe i la validació de
les decisions; l'agent, com a opció (`--opcio profile=1`).

## Equips del metajoc i banc de proves

```
.venv\Scripts\python.exe -m aprenentatge.equips_meta
.venv\Scripts\python.exe -m aprenentatge.equips_meta --equips 40 --carpeta teams/banc
.venv\Scripts\python.exe -m agent.banc --agent heuristic
.venv\Scripts\python.exe -m agent.banc --agent valor --processos 12
```

`equips_meta` tria equips d'individuals reals a partir de la previsualització de les
repeticions (només costats de persones, no bots): els 3 més jugats a M-D i, després, els més
jugats a M-C i M-D, cadascun fet servir per 5 jugadors diferents o més i amb 3 Pokémon en comú
com a màxim. Moviments, habilitat i megapedra són els que aquests jugadors van revelar; l'objecte
i els punts (que no es veuen mai) segueixen regles fixes. Els escriu amb la seva procedència
(`equips.json`) i els valida amb el validador de Showdown. Els 10 primers són a `teams/meta/`, per
jugar-hi, i els 40 que compleixen la norma, a `teams/banc/`, per mesurar l'agent.

`agent.banc` juga cada equip contra tots els altres en tots dos sentits (1.560 parells, 2 combats
per parell), de manera que la força dels equips es compensa: l'agent heurístic contra si mateix ha
de donar el 50%. Escriu `results/banc_<agent>/`, amb el resultat de cada parell d'equips (per
trobar on canvia una variant) i, per a l'agent amb el model, quantes decisions canvia respecte de
les regles. `python -m agent.resum_banc <carpeta>` fa una taula amb totes les execucions d'una
carpeta (`descripcions.json` hi posa el nom de cada variant), i amb `--control <execució>` hi
afegeix la diferència parell d'equips a parell d'equips, amb el seu interval.

L'interval de confiança torna a sortejar els equips, no els combats (`resum_banc.by_teams`): els
agents trien sempre igual i els combats d'un mateix parell surten gairebé tots iguals. Fins al
23-12-2026 el banc eren els 10 equips de `teams/meta/` amb 30 combats per parell, comptats com si fossin
independents. Els resultats d'abans d'aquesta data, doncs, només valen per a aquells deu equips.

L'agent heurístic de referència (rival `AgentHeuristic`) és sempre el del 18-12-2026: no
aprèn del rival, fa la vista prèvia d'abans i fa servir l'estimador d'abans (`classic=True`:
sense els moviments especials ni la velocitat amb Tailwind, Trick Room o el temps). Així els
resultats de dies diferents es poden comparar. Altres opcions: `--processos 9` reparteix els
parells entre processos (per a l'agent amb el model, que és lent), `--sense-aprendre`,
`--profunditat 1` (agent amb el model, un sol torn: va unes sis vegades més ràpid) i
`--opcio clau=valor` per a qualsevol altra opció de l'agent (p. ex. `--opcio preview=cobertura` o
`--opcio learn_speed=0`; les de cada peça són a l'inici d'`agent/valor.py`). Quan l'agent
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
i els crítics baixa l'error de Brier de 0,099 a 0,080. Des del 23-12-2026 hi són els camps, els
moviments de potència variable, Blaze i semblants, Sheer Force, Hustle, la neu i la sorra: als 3.796
cops on canvia la predicció, l'error baixa d'11,8 a 5,9 punts i el KO s'encerta el 93% de les vegades
(abans, el 86%). L'agent amb el model decideix amb aquest estimador; l'heurístic, amb el del 19-12, que
és amb el que es van ajustar les seves regles.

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
| `tools/motor_torn.js` | Juga un torn concret amb el motor de Showdown, per comparar-hi el simulador |
| `tools/showdown/tfg-equips.ts` | Extensió del servidor: desa els equips dels combats de `TFGAgent` per a l'informe i el deixa escriure al xat dels combats (es copia en engegar el servidor) |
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
| `agent/perfil.py`, `agent/data/perfil_especie*.json` | Què sol portar cada espècie: potència, defensa, velocitat i objecte, deduïts dels combats reals |
| `agent/rival.py`, `agent/data/us_rival*.json` | Què porta cada espècie (moviments, habilitats, megues), comptat a les repeticions |
| `agent/tournament.py` | Torneig reproduïble amb IC del 95% (Wilson) |
| `agent/banc.py` | Banc de proves: tots els parells d'equips del metajoc contra cada rival |
| `agent/resum_banc.py` | Taula resum de diverses execucions del banc, amb els intervals per equips (`results/banc_23-12/resum.md`) |
| `agent/play_vs_human.py` | Jugar contra una persona: decisions narrades, enllaç a l'informe al xat i informe en acabar cada combat |
| `agent/jugar.py` | Jugar amb un doble clic: engega els dos servidors i els dos agents i obre el navegador |
| `agent/prova_jugadors.py` | Prova amb jugadors: el mateix, amb una clau d'invitació i un túnel |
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
| `aprenentatge/experiments_victoria.py` | Proves per millorar aquest model: altres característiques, altres models i partides recents |
| `aprenentatge/test_caracteristiques.py` | Proves de les característiques |
| `aprenentatge/precisio.py` | Precisió a l'estil de Lichess i la seva validació |
| `aprenentatge/analitzar_partida.py` | Explica una partida torn a torn |
| `aprenentatge/test_precisio.py` | Proves de la precisió |
| `aprenentatge/simulador.py` | Valor de cada opció: matriu d'un torn (joc de suma zero), segon torn i qui entra després d'un KO |
| `aprenentatge/torn.py` | Un torn sencer amb les regles del joc: canvis, megues, moviments, final de torn i relleus |
| `aprenentatge/validar_simulador.py` | El simulador contra el motor de Showdown, situació per situació (`results/simulador/`) |
| `aprenentatge/perfil_especie.py` | Construeix i avalua el perfil de cada espècie (`results/perfil/`) |
| `aprenentatge/qualitat.py` | Precisió real: cada decisió comparada amb les alternatives |
| `aprenentatge/test_qualitat.py` | Proves de quines decisions es jutgen i de quants punts es perden de veritat |
| `aprenentatge/us_rival.py` | Construeix les dues taules d'ús del rival i les comprova a M-D (`results/us_rival/`) |
| `aprenentatge/equips_meta.py` | Equips del metajoc a partir de les repeticions (`teams/meta/` i `teams/banc/`) |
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
| `teams/` | Equips de prova validats per a Reg M-D (i M-C); `teams/meta/`: 10 equips del metajoc per jugar-hi; `teams/banc/`: els 40 del banc de proves |
| `vgc/` | Mode VGC (dobles): agent, models, informe, banc de proves i les seves proves. Cada fitxer, a [vgc/README.md](vgc/README.md) |
| `teams/vgc/` | Els 30 equips de VGC Reg M-D més fets servir el desembre del 2026 |
| `results/vgc/` | Mesures del mode VGC: models, motor, informe i combats |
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
- Al banc de proves, el mateix codi dona gairebé el mateix resultat (1.612 i 1.611 victòries de
  2.700): els dos agents són deterministes i cada parell d'equips acaba quasi sempre igual. Per
  això les variants es comparen parell a parell i calen molts equips, no molts combats: amb deu,
  semblava que un simulador més precís feia perdre l'agent i que mirar dos torns no servia de res, i
  amb quaranta surt el contrari.
- Arreglar els combats perduts que s'han mirat no vol dir guanyar-ne més: cada canvi s'ha de mesurar
  amb el banc complet.
- El model exagera el que es guanya canviant de jugada: en un experiment en què una moneda decidia si
  l'agent en feia cas, de cada 8 punts que prometia se'n guanyaven 2, i només es notava de veritat quan
  en prometia 15 o més.
- numpy i scipy reserven memòria per a tots els fils del processador encara que no els facin servir:
  amb 24 fils, 1,6 GB per procés. Amb molts processos alhora, Windows es quedava sense memòria virtual
  (WinError 1455). Amb `OPENBLAS_NUM_THREADS=1`, que es posa als `__init__.py`, en reserven 0,14.
- Un model pot fer trampa i donar bones mesures. A VGC, el de victòria marcava quins Pokémon no sortirien
  en tota la partida, i això gairebé sempre vol dir que es guanya sense necessitar-los. No ho van avisar les
  mesures, sinó una situació de prova que va deixar de tenir sentit.
- Separar entrenament i prova per data no n'hi ha prou si hi juguen els mateixos: cinc comptes surten a més
  de la meitat de les repeticions de VGC, i el model que prediu què farà un jugador semblava encertar-ne el
  51%. Amb jugadors que no havia vist mai, el 41%.
- Tots els models que es fan servir junts en una prova han de tenir el mateix tall de data. El de victòria i
  el de les jugades en tenien dos de diferents, i l'informe es comprovava amb partides que un dels dos ja
  havia vist.
- La millor de moltes jugades valorades amb error sembla millor del que és. A dobles, quan el simulador diu
  que se'n perden fins a 10 punts, a les partides reals no es perd res que es pugui mesurar; quan en diu 20 o
  més, se'n perd la meitat. Sense corregir-ho, l'informe marcava errors que no ho eren.
- Si engegar-ho demana dues finestres, un nom, un equip i un repte a mà, qui ho prova no sap què ha de fer.
  Ara és un doble clic i un botó (`agent/jugar.py`), i provar-ho com un jugador va destapar quatre errors
  que les proves automàtiques no veien.
- poke-env comença a escoltar el servidor abans que la classe de l'agent s'acabi de crear: si hi ha un combat
  a mitges, peta. Cal crear-lo amb `start_listening=False` i connectar-lo al final (`HumanMixin.connect`).

## Limitacions conegudes (feina del TFG)

- L'agent amb el model i l'informe suposen que cada rival porta el més habitual de la seva espècie
  (`agent/perfil.py`), i ho corregeixen amb els cops i l'ordre dels torns que veuen. Amb un equip poc
  corrent s'equivoquen més, i els equips del banc de proves porten justament el més habitual.
- Mirar més de dos torns no s'ha provat. Fer cas del model a totes les decisions fa l'agent massa
  prudent: per això segueix les regles de l'agent heurístic llevat que el model hi vegi una opció
  4 punts de Win% millor. El marge es va triar amb un sol torn i no s'ha tornat a ajustar.
- El model de victòria aprèn també qui juga: les espècies que gairebé només porta un compte es poden
  valorar malament (un sol compte té el 63% de les partides amb Torkoal i en guanya el 91%).
- La vista prèvia puntua cada Pokémon només pel dany (sense velocitat, prioritat ni habilitats com
  Emergency Exit) i no fa servir el model.
- Al simulador hi falten coses que gairebé no surten a les partides (Transform, Il·lusió, Copycat,
  Quick Claw...). Les regles de l'agent heurístic no compten el bloqueig dels objectes Choice del
  rival, Weakness Policy, Unaware ni els terrenys; el simulador, sí.
- Els rivals de referència de poke-env decideixen amb les dades de moviments de gen9,
  no amb les de Champions.
- L'informe mira dos torns: el que en treus més tard (un equip preparat per al final, per exemple)
  només es veu si el model ho sap valorar. A les repeticions públiques només coneix els moviments que
  s'han vist i, si el Pokémon cau abans de moure's, no sap què s'havia triat: només compara quedar-se
  amb canviar. No jutja la vista prèvia. Encara no s'ha provat amb jugadors.
- El nom `TFGAgent` només està protegit mentre l'agent és connectat; la protecció de la prova
  amb jugadors és la clau d'invitació. Algunes imatges de megaevolucions de Champions no surten
  al client local.

## Llicència

Codi publicat amb llicència [MIT](LICENSE). Pokémon Showdown i poke-env, en què es basa,
també són MIT. Pokémon és una marca de Nintendo, Creatures Inc. i GAME FREAK; aquest
repositori no inclou cap material seu.
