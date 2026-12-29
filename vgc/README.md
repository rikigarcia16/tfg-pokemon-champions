# Mode VGC (dobles)

VGC és el format oficial de competició de Pokémon: es juga en **dobles** (dos Pokémon de cada costat
alhora) i de l'equip de sis se'n porten quatre. Aquí es juga el format
`[Gen 9 Champions] VGC 2026 Reg M-D`, amb el mateix reglament que el BSS (individuals) de la resta
del projecte.

Aquesta carpeta té tot el que fa falta per jugar-hi: l'agent, l'informe de partida per al jugador, els
models i les eines per mesurar-ho. D'individuals n'aprofita el servidor, la pàgina de l'informe i
les dades de moviments (`agent/dex.py`); la resta és nova, perquè dobles és un altre joc.

## Jugar-hi

Doble clic a `2_jugar_contra_agent.bat` i, quan s'obri el navegador, clicar **Juga a dobles (VGC)**. Posa
un nom i un dels 30 equips de `teams/vgc/` a l'atzar; a `http://localhost:8080/equips#vgc` se'n pot triar
un. Amb un equip propi: reptar `TFGAgentVGC` al format `[Gen 9 Champions] VGC 2026 Reg M-D`.

L'agent deixa al xat l'enllaç a l'informe en començar i en acabar, com a individuals. Per engegar només
l'agent de dobles, amb els servidors ja engegats:

```
.venv\Scripts\python.exe -m vgc.jugar --equip vgc07 --combats 5
```

Amb `--rapid` juga la jugada més probable sense provar res, i amb `--fulls` accepta jugar amb els fulls
d'equip oberts (els dos jugadors s'ensenyen l'equip, com als tornejos).

## Com decideix l'agent

A cada torn cada jugador tria alhora què fan els seus dos Pokémon. Al primer torn són unes cent parelles de
jugades per costat, més de 10.000 combinacions, i provar-les totes seria massa lent. L'agent (`cervell.py`) ho
fa en quatre passos:

1. **La política** (`politica.py`) diu quines jugades faria un bon jugador i amb quina probabilitat. Se'n
   miren les 24 més probables de l'agent, més les que semblen bones tot i no ser habituals, i les
   10 del rival.
2. **El motor de Showdown** (`motor.js`) juga de veritat cada parella de jugades. No hi ha cap regla de dobles
   reescrita a mà: Protect, Follow Me, Fake Out o Trick Room fan exactament el que fan al joc.
3. **El model de victòria** (`entrenar.py`) diu la probabilitat de guanyar en cada situació final.
4. Amb això surt una taula de les jugades de l'agent contra les del rival. L'agent tria la que dona més
   probabilitat de guanyar contra el que espera: meitat el que diu la política i meitat el que faria un
   rival perfecte (equilibri de Nash). Mirar també el torn següent no li fa guanyar més combats i tarda més
   del doble, així que en mira un de sol.

Quan un Pokémon cau, prova tots els que poden entrar. A la vista prèvia mira les 90 maneres de triar
quatre Pokémon i quins dos surten, contra les parelles que és més probable que tregui el rival.

Del rival, l'agent només sap el que sabria una persona. El que no s'ha vist (objecte, moviments, punts) ho
suposa a partir del que sol portar cada espècie (`conjunts.py`), i ho corregeix amb el que va veient.

## Dades i models

| Fitxer | Què fa |
|---|---|
| `lector.py` | Llegeix una repetició de dobles: què sap cada jugador a cada torn |
| `situacio.py` | Passa d'un combat a la situació completa que necessita el motor |
| `motor.js`, `motor.py` | Juguen torns amb el motor de Showdown des d'una situació donada |
| `conjunts.py`, `suposar.py`, `aprenen.js` | Què sol portar cada Pokémon |
| `caracteristiques.py`, `entrenar.py` | Model de victòria |
| `politica.py` | Quines jugades faria un bon jugador |
| `cervell.py`, `agent.py`, `jugar.py` | L'agent, la connexió amb el servidor i el programa per jugar-hi |
| `qualitat.py`, `narrador.py`, `informe.py`, `refa.js` | L'informe de partida |
| `arena.py`, `arena.js`, `banc.py`, `autojoc.py` | Combats sense servidor: banc de proves i partides contra ell mateix |
| `validar_motor.py` | Compara els torns del motor amb els de partides reals |
| `dades/` | Recomptes per espècie (cap nom de jugador) |

**Repeticions.** 3.799 partides públiques de VGC Reg M-C, el reglament anterior (de M-D gairebé no n'hi havia
quan es va fer), totes de rànquing alt (uns 1.760 punts de mitjana). En 873, els dos jugadors ensenyaven els
fulls d'equip, i se sap tot el que podien fer. Un avís: els comptes que més hi surten juguen a totes hores i
algun ha arribat a 31 partides en una hora. Segurament són programes, i els models aprenen sobretot d'ells.

**Model de victòria.** XGBoost amb 101 característiques calculades (vida, millores, qui pot tombar qui,
qui es mou primer, què aporta el banc...), sense noms de Pokémon. Aprèn de les repeticions i, amb un pes de
0,2, de 9.988 partides de l'agent contra ell mateix. Amb les 570 repeticions més noves té un AUC de 0,791
(IC 95%: 0,765–0,817), i mirar només quants Pokémon i quanta vida queden, 0,758. Amb equips que no havia
vist mai, en partides de l'agent contra ell mateix, 0,848 i 0,807.

**Política.** Un model de tria (logit condicional amb XGBoost): dona una probabilitat a cada opció legal. S'ha
entrenat amb les partides de fulls oberts. Amb jugadors que no havia vist mai, la jugada que fan és la que
creu més probable el 41% de les vegades, i és entre les tres primeres el 77%. Triant només pel que se sol
fer amb cada espècie, el 25% i el 57%. (Amb els mateixos jugadors a l'entrenament i a la prova sortia 51%:
cinc comptes juguen la majoria de partides, i el model els reconeixia.)

**Motor.** Comprovat amb 300 partides de fulls oberts (1.372 torns): es munta la situació com ho fa l'agent, s'hi
juguen les mateixes accions amb 12 atzars i es compara com queda cada Pokémon. La vida cau dins del que dona el
motor (± 6 punts) el 98,7% de les vegades, amb un error mitjà de l'1,3%, i en el 97,8% cauen els mateixos
Pokémon. Jugar un torn costa menys d'una mil·lèsima de segon.

Per refer-ho tot (les dades porten noms d'usuari i els models es tornen a entrenar: no són al repositori).
Primer cal un model fet només amb repeticions, perquè l'agent pugui jugar contra ell mateix:

```
.venv\Scripts\python.exe aprenentatge\descarregar_replays.py all --formats gen9championsvgc2026regmc gen9championsvgc2026regmd
.venv\Scripts\python.exe -m vgc.conjunts             # què porta cada espècie
.venv\Scripts\python.exe -m vgc.entrenar --dades
.venv\Scripts\python.exe -m vgc.entrenar --pes 0     # model de victòria, només amb les repeticions
.venv\Scripts\python.exe -m vgc.politica --dades
.venv\Scripts\python.exe -m vgc.politica
```

I després, amb les partides de l'agent contra ell mateix (una mitja hora amb 12 processos):

```
.venv\Scripts\python.exe -m vgc.autojoc --partides 6000 --fora 10 --nom entrena --llavor 1
.venv\Scripts\python.exe -m vgc.autojoc --partides 4000 --fora 10 --nom entrena_fi --llavor 2 --ajustos cerca=False mostreig=0.4 previa=barreja
.venv\Scripts\python.exe -m vgc.autojoc --partides 1000 --darrers 10 --nom prova --llavor 9
.venv\Scripts\python.exe -m vgc.entrenar --dades
.venv\Scripts\python.exe -m vgc.entrenar             # model de victòria definitiu (results/vgc/victoria.json)
.venv\Scripts\python.exe -m vgc.politica --dades     # la política fa servir el model de victòria: també es refà
.venv\Scripts\python.exe -m vgc.politica             # results/vgc/politica.json
.venv\Scripts\python.exe -m vgc.qualitat             # comprova l'informe (45 minuts): results/vgc/qualitat.json
```

## L'informe de partida

```
.venv\Scripts\python.exe -m vgc.informe battle-gen9championsvgc2026regmd-1 --jugador p1
```

Accepta un combat del servidor local, un fitxer o l'enllaç d'una repetició. Té les mateixes parts que el
d'individuals: la probabilitat de guanyar torn a torn, els moments clau, les decisions marcades (?!, ? i ??,
com a Lichess) amb el motiu, i el detall de cada torn. Cada decisió és la parella de jugades dels dos Pokémon,
comparada amb les que tenia sentit fer i només amb el que el jugador sabia en aquell moment.

El simulador no és exacte, i s'ha comprovat què val el que diu: s'han jutjat 10.143 decisions de 453 partides
que els models no havien vist i s'ha mirat com van acabar (`qualitat.py`, `results/vgc/qualitat.json`).

| El simulador diu que es perden | Decisions | Diu, de mitjana | Es perden de veritat |
|---|---|---|---|
| de 0,5 a 5 punts | 1.953 | 2,4 | 0,3 ± 1,8 |
| de 5 a 10 | 1.134 | 7,3 | 0,2 ± 3,0 |
| de 10 a 20 | 1.168 | 13,8 | 4,6 ± 3,1 |
| 20 o més | 362 | 25,4 | 12,8 ± 5,1 |

Les diferències petites són soroll i de les grans se'n perd una part. Per això l'informe només en compta el
40% (IC 95%: 19–56%). Corregides així, les jugades que marca (5 punts o més, una de cada vuit) perden 7,4 punts
segons l'informe i 6,1 ± 3,6 segons els resultats, en partides que l'ajust no ha vist.

A diferència de l'agent, l'informe sí que mira el torn següent: encerta més el resultat de les partides que
mirant-ne un de sol (log-loss 0,509 contra 0,518, amb una diferència de 0,009 ± 0,003).

## Resultats

Combats sense servidor amb el mateix motor (`banc.py`), amb els 30 equips de `teams/vgc/`. Cada parella d'equips
es juga dos cops, canviant qui porta cada equip, i l'agent no coneix l'equip del rival. Entre claudàtors, l'IC
del 95%.

| Rival | Combats | Victòries |
|---|---|---|
| Aleatori | 200 | 99,5% [98,5, 100] |
| Màxima potència (poke-env) | 200 | 94,0% [90,5, 97,0] |
| `SimpleHeuristicsPlayer` (poke-env) | 400 | 90,5% [87,2, 93,5] |
| Ídem, només amb els 10 equips que els models no han vist mai | 200 | 88,5% [83,5, 93,0] |
| El mateix agent sense cerca (només la política) | 200 | 75,5% [69,5, 80,5] |

En aquests 1.200 combats el motor no li ha refusat cap jugada. Pensa uns 2 segons per torn. Les altres proves
d'ajustos i models són a `notes/2026-12-24_mode_vgc.txt`, i el detall, a `results/vgc/`. Per repetir-ne una:

```
.venv\Scripts\python.exe -m vgc.banc --rival heuristic --combats 400
```

## Proves

```
.venv\Scripts\python.exe -W ignore -m unittest vgc.test_vgc vgc.test_informe
```

60 proves. No cal el servidor obert.

## Limitacions

- Les repeticions són de Reg M-C i de pocs comptes. Què sol portar cada espècie i què sol fer cada jugador surt
  d'aquí. De M-D, els models només en saben el que han après jugant contra ells mateixos amb 20 dels 30 equips.
- El que no s'ha vist del rival se suposa: el que més se sol portar i que encaixa amb el que ja ha ensenyat.
- L'agent mira un torn endavant. Els plans més llargs depenen del que en digui el model de victòria.
- L'informe no jutja la vista prèvia ni qui entra quan un Pokémon cau.
- Els rivals de les mesures són programes. Encara no hi ha cap mesura contra persones.
