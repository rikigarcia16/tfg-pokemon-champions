# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 12 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| Aleatori | 1033/1080 | 95.6% | 94.3%–96.7% |
| MaxPotencia | 1002/1080 | 92.8% | 91.1%–94.2% |
| HeuristicPokeEnv | 851/1080 | 78.8% | 76.3%–81.1% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| Aleatori | 3903 | 91.6% | 93.2% | 1653 | 88.4% | 92.3% |
| MaxPotencia | 4968 | 91.0% | 95.0% | 2508 | 88.3% | 96.4% |
| HeuristicPokeEnv | 4276 | 85.8% | 93.5% | 1979 | 78.0% | 94.6% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| Aleatori | 10186 | 1388 (13.6%) | 0 |
| MaxPotencia | 9893 | 2194 (22.2%) | 0 |
| HeuristicPokeEnv | 9780 | 1879 (19.2%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | Aleatori | MaxPotencia | HeuristicPokeEnv |
| --- | --- | --- | --- |
| meta01 | 100% | 96% | 86% |
| meta02 | 88% | 74% | 44% |
| meta03 | 91% | 98% | 84% |
| meta04 | 100% | 100% | 93% |
| meta05 | 98% | 98% | 90% |
| meta06 | 96% | 94% | 71% |
| meta07 | 96% | 95% | 77% |
| meta08 | 99% | 97% | 86% |
| meta09 | 92% | 84% | 72% |
| meta10 | 96% | 91% | 85% |
