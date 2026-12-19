# Banc de proves amb 10 equips del metajoc · agent heuristic

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1401/2700 | 51.9% | 50.0%–53.8% |
| HeuristicPokeEnv | 2133/2700 | 79.0% | 77.4%–80.5% |
| MaxPotencia | 2543/2700 | 94.2% | 93.2%–95.0% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 10835 | 81.7% | 86.9% | 5136 | 76.0% | 87.0% |
| HeuristicPokeEnv | 9639 | 91.4% | 93.5% | 3713 | 89.1% | 94.4% |
| MaxPotencia | 11064 | 91.0% | 93.6% | 4736 | 88.2% | 94.3% |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic | HeuristicPokeEnv | MaxPotencia |
| --- | --- | --- | --- |
| meta01 | 55% | 86% | 98% |
| meta02 | 45% | 56% | 79% |
| meta03 | 40% | 81% | 98% |
| meta04 | 95% | 86% | 96% |
| meta05 | 69% | 86% | 99% |
| meta06 | 23% | 77% | 97% |
| meta07 | 58% | 83% | 97% |
| meta08 | 67% | 87% | 98% |
| meta09 | 30% | 70% | 87% |
| meta10 | 37% | 77% | 93% |
