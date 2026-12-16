# Agent per a Pokémon Champions a Showdown (TFG)

Agent que juga combats de **Pokémon Champions** (format `[Gen 9 Champions] BSS Reg M-D`,
individuals, 6 trien 3) en un servidor local de Pokémon Showdown i explica cada decisió.
El format es configura en un sol lloc: `agent/config.py`.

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

1. S'obre el navegador a `http://localhost:8080/jugar.html`.
2. *Elegir nombre* → qualsevol nom (no cal contrasenya).
3. *Editor de equipos* → *Nuevo equipo* → *Importar*, enganxar `teams/equip_b.txt`,
   i triar el format *[Gen 9 Champions] BSS Reg M-D*.
4. *Buscar un usuario* → `TFGAgent` → *Retar*, amb aquest format i equip. L'agent només
   accepta reptes del seu format: un repte a un altre format s'ignora sense avís.
5. A la finestra de l'agent es veu el raonament de cada torn.

El client de Showdown (`client/`, `smogon/pokemon-showdown-client`, commit `702e90d`)
es serveix en local perquè `http://localhost:8000` redirigeix a `localhost.psim.us`, que
el 27-10-2026 donava error 522. `jugar.html` el genera `tools/fer_jugar_html.py`: és el
client de prova amb el nom d'usuari enviat directament al servidor local, sense passar
pel servidor d'inicis de sessió oficial.

## Torneig contra baselines

```
.venv\Scripts\python.exe -m agent.tournament --battles 50
```

Juga 50 combats per sentit (equips intercanviats) contra tres rivals de poke-env i
escriu `results/regmd/resultats.md` i `.json` (una carpeta per regulació; `--out` en
tria una altra). Desa les repeticions a `replays/` i la traça de cada decisió a `traces/`.
`results/resultats.json` és el resultat de la prova de concepte a M-C i no es toca.

Resultats a M-D (6-12-2026, versió final, 100 combats per rival): 96% contra l'aleatori,
87% contra el de màxima potència i 75% contra el bot heurístic de poke-env, sense errors.
En tres execucions el resultat ha estat estable (96–97%, 87–89% i 73–75%).

## Proves

```
.venv\Scripts\python.exe -m unittest agent.test_estimator aprenentatge.test_parser aprenentatge.test_caracteristiques aprenentatge.test_precisio -v
```

Proves de l'estimador (objectes i habilitats de M-D, immunitats, megues) i del lector de
repeticions (estat per torn, accions, Il·lusió, finals de partida) i de les característiques
del model (simetria, velocitat efectiva, avantatge de tipus) i de la precisió. No cal el servidor.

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

Resultat a M-D (617 partides de prova): AUC 0,786 (IC 95% 0,759–0,811) i log-loss 0,547,
davant de 0,733 i 0,600 de la regla de vius i PS. Ben calibrat (ECE 0,037).

## Analitzar una partida i precisió a l'estil de Lichess

```
.venv\Scripts\python.exe -m aprenentatge.analitzar_partida gen9championsbssregmd-2723734843
.venv\Scripts\python.exe -m aprenentatge.precisio
```

El primer explica una partida torn a torn (també accepta un enllaç de
replay.pokemonshowdown.com): probabilitat de guanyar, moments clau i torns de mala sort.
El segon calcula la precisió de Lichess (fórmules del seu codi font) a totes les partides
que el model no ha vist i la valida amb el rànquing. Resultat: copiada tal qual, **mesura
qui guanya, no com de bé es juga** (amb el resultat i el rival fixats, el rànquing propi no
hi té efecte), perquè a Pokémon el canvi d'un torn barreja les dues decisions i l'atzar.
Detalls a [`results/precisio/resultats.md`](results/precisio/resultats.md).

## Estructura

| Ruta | Què hi ha |
| --- | --- |
| `showdown/` | Pokémon Showdown (commit `7aa073f`, 4-12-2026) amb el mod `champions` (no es versiona) |
| `client/` | Client web de Showdown compilat en local (no es versiona) |
| `tools/node-v22.11.0-win-x64/` | Node portable que fan servir els scripts (no es versiona) |
| `requirements.txt` | Versions exactes dels paquets de Python |
| `tools/export_dex.js` | Exporta espècies, moviments i taula de tipus del mod Champions |
| `tools/validate.js` | Valida un equip contra un format: `node tools/validate.js <format> <fitxer>` |
| `agent/config.py` | Format que juga l'agent |
| `agent/data/champions_dex.json` | Dades de Champions exportades del simulador (`tools/export_dex.js`) |
| `agent/dex.py` | Dades de Champions i fórmula d'estadístiques (punts en lloc d'EV) |
| `agent/estimator.py` | Estimador de dany sota informació parcial |
| `agent/heuristic.py` | Agent: team preview, puntuació de moviments i canvis, formes, traça |
| `agent/tournament.py` | Torneig reproduïble amb IC del 95% (Wilson) |
| `agent/play_vs_human.py` | Demo contra un humà amb decisions narrades |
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
| `aprenentatge/models/` | Model entrenat i llista de columnes (no es versiona) |
| `teams/` | Equips de prova validats per a Reg M-D (i M-C) |
| `memoria/` | Memòria del TFG, figures i Product Vision Board |
| `notes/` | Notes de treball de cada pas |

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

## Limitacions conegudes (feina del TFG)

- El rival s'estima amb un supòsit fix de punts i, si no se sap l'habilitat, amb una
  probabilitat uniforme; no hi ha inferència amb dades d'ús. El supòsit de punts suma 128,
  quan el màxim legal és 66: és el pitjor cas de cada estadística per separat, no un
  repartiment possible.
- Horitzó d'un torn; no hi ha cerca ni simulació.
- A la previsualització, l'agent puntua la forma base: no tria mai els Pokémon amb
  megapedra i, per tant, no megaevoluciona.
- No es modelen el bloqueig dels objectes Choice del rival, Weakness Policy, Unaware ni
  Slow Start. Choice Band, Choice Specs i Assault Vest del rival només es tenen en compte
  si s'han revelat.
- Els rivals de referència de poke-env decideixen amb les dades de moviments de gen9,
  no amb les de Champions.

## Llicència

Codi publicat amb llicència [MIT](LICENSE). Pokémon Showdown i poke-env, en què es basa,
també són MIT. Pokémon és una marca de Nintendo, Creatures Inc. i GAME FREAK; aquest
repositori no inclou cap material seu.
