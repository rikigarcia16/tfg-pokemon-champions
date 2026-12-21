# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1474/2700 | 54.6% | 52.7%–56.5% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 12550 | 85.1% | 90.6% | 7025 | 82.5% | 92.2% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| AgentHeuristic | 28229 | 5573 (19.7%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic |
| --- | --- |
| meta01 | 54% |
| meta02 | 58% |
| meta03 | 32% |
| meta04 | 82% |
| meta05 | 63% |
| meta06 | 37% |
| meta07 | 71% |
| meta08 | 61% |
| meta09 | 29% |
| meta10 | 58% |
