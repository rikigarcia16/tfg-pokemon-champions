# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1611/2700 | 59.7% | 57.8%–61.5% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 11837 | 83.9% | 88.0% | 6326 | 80.3% | 88.0% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| AgentHeuristic | 27420 | 5047 (18.4%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic |
| --- | --- |
| meta01 | 61% |
| meta02 | 59% |
| meta03 | 43% |
| meta04 | 85% |
| meta05 | 71% |
| meta06 | 40% |
| meta07 | 79% |
| meta08 | 59% |
| meta09 | 42% |
| meta10 | 58% |
