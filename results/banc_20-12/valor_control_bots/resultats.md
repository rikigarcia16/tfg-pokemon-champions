# Banc de proves amb 10 equips del metajoc · agent valor

90 parells ordenats d'equips × 12 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| Aleatori | 1024/1080 | 94.8% | 93.3%–96.0% |
| MaxPotencia | 991/1080 | 91.8% | 90.0%–93.3% |
| HeuristicPokeEnv | 871/1080 | 80.6% | 78.2%–82.9% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| Aleatori | 3974 | 90.8% | 92.7% | 1710 | 88.0% | 92.4% |
| MaxPotencia | 5108 | 89.9% | 93.7% | 2614 | 87.4% | 94.8% |
| HeuristicPokeEnv | 4184 | 87.0% | 93.2% | 1910 | 80.7% | 94.2% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| Aleatori | 10314 | 1248 (12.1%) | 0 |
| MaxPotencia | 9823 | 2194 (22.3%) | 0 |
| HeuristicPokeEnv | 9638 | 1769 (18.4%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | Aleatori | MaxPotencia | HeuristicPokeEnv |
| --- | --- | --- | --- |
| meta01 | 96% | 99% | 90% |
| meta02 | 93% | 73% | 48% |
| meta03 | 93% | 93% | 93% |
| meta04 | 98% | 94% | 94% |
| meta05 | 100% | 98% | 87% |
| meta06 | 93% | 97% | 71% |
| meta07 | 93% | 97% | 82% |
| meta08 | 96% | 97% | 85% |
| meta09 | 89% | 82% | 76% |
| meta10 | 98% | 87% | 81% |
