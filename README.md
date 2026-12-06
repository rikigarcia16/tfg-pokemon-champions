# Agent per a Pokémon Champions a Showdown (TFG)

Agent que juga combats de **Pokémon Champions** (format `[Gen 9 Champions] BSS Reg M-D`,
individuals, 6 trien 3) en un servidor local de Pokémon Showdown i explica cada decisió.
El format es configura en un sol lloc: `agent/config.py`.

Reg M-D està vigent del 2-12-2026 al 3-3-2027 i és Reg M-C sense prohibicions (24 Pokémon
i 12 objectes més). El servidor local, amb la versió fixada, la continua jugant després.
La prova de concepte es va fer a Reg M-C: vegeu *Reproduir la prova de concepte*.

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

Resultats a M-D (6-12-2026, 100 combats per rival): 97% contra l'aleatori, 89% contra
el de màxima potència i 73% contra el bot heurístic de poke-env, sense errors.

## Proves

```
.venv\Scripts\python.exe -m unittest agent.test_estimator -v
```

Proves de l'estimador (objectes i habilitats de M-D, immunitats, megues). No cal el servidor.

## Dades de partides públiques

```
.venv\Scripts\python.exe aprenentatge\descarregar_replays.py all
```

Indexa i descarrega les repeticions públiques d'individuals (M-D, M-C i M-B) a
`aprenentatge/dades/` (no es versiona: conté noms d'usuari). Es pot aturar i reprendre.

## Estructura

| Ruta | Què hi ha |
| --- | --- |
| `showdown/` | Pokémon Showdown (commit `7aa073f`, 4-12-2026) amb el mod `champions` |
| `tools/node-v22.11.0-win-x64/` | Node portable (no cal instal·lar res) |
| `tools/export_dex.js` | Exporta espècies, moviments i taula de tipus del mod Champions |
| `tools/validate.js` | Valida un equip contra un format: `node tools/validate.js <format> <fitxer>` |
| `agent/config.py` | Format que juga l'agent |
| `agent/dex.py` | Dades de Champions i fórmula d'estadístiques (punts en lloc d'EV) |
| `agent/estimator.py` | Estimador de dany sota informació parcial |
| `agent/heuristic.py` | Agent: team preview, puntuació de moviments i canvis, formes, traça |
| `agent/tournament.py` | Torneig reproduïble amb IC del 95% (Wilson) |
| `agent/play_vs_human.py` | Demo contra un humà amb decisions narrades |
| `agent/test_estimator.py` | Proves de l'estimador |
| `aprenentatge/descarregar_replays.py` | Índex i descàrrega de repeticions públiques |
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
git -C showdown checkout tfg-regmc
```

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

## Limitacions conegudes (feina del TFG)

- El rival s'estima amb un supòsit fix de punts i, si no se sap l'habilitat, amb una
  probabilitat uniforme; no hi ha inferència amb dades d'ús.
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
