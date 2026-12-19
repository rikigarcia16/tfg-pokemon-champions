# Banc de proves amb 10 equips del metajoc · agent heuristic

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1384/2700 | 51.3% | 49.4%–53.1% |
| HeuristicPokeEnv | 2155/2700 | 79.8% | 78.3%–81.3% |
| MaxPotencia | 2528/2700 | 93.6% | 92.6%–94.5% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 10740 | 80.9% | 86.4% | 4961 | 73.7% | 85.5% |
| HeuristicPokeEnv | 9509 | 86.5% | 90.3% | 3530 | 80.7% | 91.0% |
| MaxPotencia | 10829 | 88.7% | 91.8% | 4476 | 84.9% | 92.4% |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic | HeuristicPokeEnv | MaxPotencia |
| --- | --- | --- | --- |
| meta01 | 55% | 89% | 98% |
| meta02 | 32% | 53% | 74% |
| meta03 | 38% | 86% | 99% |
| meta04 | 96% | 90% | 97% |
| meta05 | 74% | 85% | 98% |
| meta06 | 25% | 76% | 95% |
| meta07 | 53% | 81% | 96% |
| meta08 | 67% | 88% | 98% |
| meta09 | 34% | 73% | 86% |
| meta10 | 38% | 77% | 94% |
