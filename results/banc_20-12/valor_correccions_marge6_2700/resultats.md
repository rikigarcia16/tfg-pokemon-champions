# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1545/2700 | 57.2% | 55.3%–59.1% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 12327 | 85.1% | 89.9% | 6712 | 82.3% | 91.1% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| AgentHeuristic | 27267 | 3929 (14.4%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic |
| --- | --- |
| meta01 | 60% |
| meta02 | 61% |
| meta03 | 36% |
| meta04 | 84% |
| meta05 | 74% |
| meta06 | 38% |
| meta07 | 69% |
| meta08 | 67% |
| meta09 | 29% |
| meta10 | 54% |
