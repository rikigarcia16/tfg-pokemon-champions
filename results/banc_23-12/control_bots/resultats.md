# Banc de proves amb 40 equips del metajoc · agent valor

1560 parells ordenats d'equips × 1 combats per rival.

IC 95%: tornant a sortejar els equips (què es pot esperar amb uns altres equips).

| Rival | Victòries agent | Taxa | IC 95% |
| --- | --- | --- | --- |
| MaxPotencia | 1423/1560 | 91.2% | 87.3%–94.7% |
| HeuristicPokeEnv | 1235/1560 | 79.2% | 74.9%–83.3% |

## Qui es mou primer (torns amb la mateixa prioritat)

Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el que l'agent ja havia après del mateix Pokémon.

| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |
| --- | --- | --- | --- | --- | --- | --- |
| MaxPotencia | 5186 | 93.4% | 95.2% | 1977 | 92.4% | 97.0% |
| HeuristicPokeEnv | 4846 | 93.1% | 94.4% | 1821 | 92.9% | 96.4% |

## Decisions de l'agent amb el model

Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció que val més que el marge) i quantes vegades no es pot fer servir el simulador.

| Rival | Decisions | Canviades | Sense simulador |
| --- | --- | --- | --- |
| MaxPotencia | 11498 | 1894 (16.5%) | 0 |
| HeuristicPokeEnv | 12004 | 2065 (17.2%) | 0 |

## Victòries de cada equip quan el porta l'agent (contra cada rival)

| Equip | MaxPotencia | HeuristicPokeEnv |
| --- | --- | --- |
| banc01 | 97% | 92% |
| banc02 | 72% | 41% |
| banc03 | 97% | 95% |
| banc04 | 100% | 85% |
| banc05 | 100% | 95% |
| banc06 | 97% | 87% |
| banc07 | 95% | 97% |
| banc08 | 97% | 92% |
| banc09 | 79% | 72% |
| banc10 | 97% | 79% |
| banc11 | 100% | 85% |
| banc12 | 97% | 87% |
| banc13 | 95% | 62% |
| banc14 | 97% | 87% |
| banc15 | 87% | 62% |
| banc16 | 95% | 90% |
| banc17 | 97% | 72% |
| banc18 | 95% | 85% |
| banc19 | 100% | 92% |
| banc20 | 100% | 85% |
| banc21 | 97% | 87% |
| banc22 | 92% | 77% |
| banc23 | 44% | 33% |
| banc24 | 90% | 90% |
| banc25 | 97% | 85% |
| banc26 | 95% | 87% |
| banc27 | 90% | 85% |
| banc28 | 82% | 95% |
| banc29 | 64% | 64% |
| banc30 | 92% | 79% |
| banc31 | 90% | 69% |
| banc32 | 92% | 82% |
| banc33 | 82% | 62% |
| banc34 | 100% | 90% |
| banc35 | 97% | 64% |
| banc36 | 95% | 85% |
| banc37 | 92% | 90% |
| banc38 | 85% | 54% |
| banc39 | 77% | 64% |
| banc40 | 97% | 85% |
