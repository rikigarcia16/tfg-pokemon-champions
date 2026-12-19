# Model del que fa un jugador

Generat amb `python -m aprenentatge.model_accio entrenar`. Entrenament: 79962 decisions; 1183 arbres. Prova: partides de validació i prova (no vistes).

## Totes les decisions

| Model | Decisions | Encert (opció més probable) | −log p de la triada | p mitjana de la triada |
|---|---|---|---|---|
| A l'atzar | 24919 | 39.9% | 1.247 | 0.304 |
| Millor valor (sempre la millor opció) | 24919 | 59.2% | 1.989 | 0.583 |
| 75% Nash + 25% a l'atzar (suposit actual) | 24919 | 56.2% | 1.198 | 0.492 |
| Softmax del valor (T=12) | 24919 | 59.2% | 1.037 | 0.411 |
| XGBoost | 24919 | 67.5% | 0.828 | 0.598 |

## Persones

| Model | Decisions | Encert (opció més probable) | −log p de la triada | p mitjana de la triada |
|---|---|---|---|---|
| A l'atzar | 5552 | 35.6% | 1.308 | 0.287 |
| Millor valor (sempre la millor opció) | 5552 | 50.5% | 2.434 | 0.498 |
| 75% Nash + 25% a l'atzar (suposit actual) | 5552 | 47.8% | 1.451 | 0.426 |
| Softmax del valor (T=12) | 5552 | 50.5% | 1.173 | 0.367 |
| XGBoost | 5552 | 62.2% | 0.951 | 0.539 |

## Bots

| Model | Decisions | Encert (opció més probable) | −log p de la triada | p mitjana de la triada |
|---|---|---|---|---|
| A l'atzar | 19367 | 41.1% | 1.229 | 0.308 |
| Millor valor (sempre la millor opció) | 19367 | 61.7% | 1.861 | 0.608 |
| 75% Nash + 25% a l'atzar (suposit actual) | 19367 | 58.6% | 1.126 | 0.511 |
| Softmax del valor (T=12) | 19367 | 61.7% | 0.999 | 0.423 |
| XGBoost | 19367 | 69.0% | 0.793 | 0.615 |

## Característiques més importants (guany)

- `es_canvi`: 59.4%
- `dif_millor`: 4.9%
- `posicio`: 4.2%
- `es_mega`: 2.8%
- `opcions`: 2.4%
- `eficacia`: 2.0%
- `canvi_amenaca`: 1.9%
- `estat`: 1.6%
- `precisio`: 1.4%
- `pivota`: 1.3%
- `repeteix`: 1.3%
- `protect_seguit`: 1.2%
