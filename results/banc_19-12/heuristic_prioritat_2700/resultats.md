# Banc de proves amb 10 equips del metajoc · agent heuristic

90 parells ordenats d'equips × 30 combats per rival.

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| AgentHeuristic | 1362/2700 | 50.4% | 48.6%–52.3% |
| HeuristicPokeEnv | 2163/2700 | 80.1% | 78.6%–81.6% |
| MaxPotencia | 2524/2700 | 93.5% | 92.5%–94.4% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| AgentHeuristic | 10964 | 81.1% | 86.8% | 5221 | 74.3% | 86.3% |
| HeuristicPokeEnv | 9660 | 87.3% | 90.8% | 3698 | 82.4% | 91.5% |
| MaxPotencia | 10565 | 87.9% | 91.4% | 4217 | 83.0% | 91.6% |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | AgentHeuristic | HeuristicPokeEnv | MaxPotencia |
| --- | --- | --- | --- |
| meta01 | 55% | 87% | 99% |
| meta02 | 32% | 51% | 64% |
| meta03 | 39% | 81% | 98% |
| meta04 | 96% | 91% | 99% |
| meta05 | 69% | 88% | 99% |
| meta06 | 26% | 78% | 96% |
| meta07 | 54% | 85% | 98% |
| meta08 | 66% | 88% | 98% |
| meta09 | 30% | 72% | 90% |
| meta10 | 38% | 79% | 95% |
