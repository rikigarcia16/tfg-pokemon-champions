# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1539/2700 | 57.0% | 55.1%–58.9% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 12404 | 83.0% | 90.1% | 6808 | 78.3% | 91.1% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| AgentHeuristic | 27583 | 5828 (21.1%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic |
| --- | --- |
| meta01 | 56% |
| meta02 | 57% |
| meta03 | 46% |
| meta04 | 79% |
| meta05 | 66% |
| meta06 | 43% |
| meta07 | 75% |
| meta08 | 63% |
| meta09 | 31% |
| meta10 | 53% |
