# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1501/2700 | 55.6% | 53.7%–57.5% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 11459 | 86.6% | 90.3% | 5920 | 84.6% | 91.8% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| AgentHeuristic | 26895 | 5100 (19.0%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic |
| --- | --- |
| meta01 | 55% |
| meta02 | 62% |
| meta03 | 41% |
| meta04 | 86% |
| meta05 | 53% |
| meta06 | 26% |
| meta07 | 68% |
| meta08 | 64% |
| meta09 | 44% |
| meta10 | 56% |
