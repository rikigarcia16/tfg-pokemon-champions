# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-19 14:29 amb `python -m aprenentatge.qualitat`. 3500 partides de validació i prova (no vistes pel model), 58974 decisions jutjades (3.7 opcions de mitjana), 6715 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 61% de les vegades; pèrdua mitjana 2.7 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6578 | +0.492 ± 0.202 | +0.78 ± 0.47 |
| tots encerts | 6578 | +0.013 ± 0.004 | +0.05 ± 0.01 |
| tots perdua mitjana | 6578 | -0.130 ± 0.052 | -0.24 ± 0.12 |
| persones precisio | 1389 | +0.310 ± 0.584 | +0.89 ± 1.19 |
| persones encerts | 1389 | +0.016 ± 0.011 | +0.07 ± 0.02 |
| persones perdua mitjana | 1389 | -0.085 ± 0.155 | -0.31 ± 0.32 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.075 (p=1e-09, n=6578) | -0.078 (p=3e-10, n=6578) | +0.112 (p=1e-19, n=6578) |
| guanyadors | +0.056 (p=0.001, n=3343) | -0.057 (p=0.001, n=3343) | +0.076 (p=1e-05, n=3343) |
| perdedors | +0.083 (p=2e-06, n=3235) | -0.086 (p=9e-07, n=3235) | +0.115 (p=6e-11, n=3235) |
| persones | +0.048 (p=0.07, n=1389) | -0.052 (p=0.05, n=1389) | +0.097 (p=0.0003, n=1389) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 920 | 88.9 | 2.78 | 60% | 40% |
| 1100-1199 | 1429 | 89.6 | 2.54 | 63% | 44% |
| 1200-1299 | 1712 | 90.7 | 2.29 | 65% | 52% |
| 1300-1399 | 1907 | 91.3 | 2.12 | 67% | 57% |
| ≥1400 | 610 | 90.8 | 2.21 | 66% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 89.9 | 2.50 | 62% |
| guanyador | 90.7 | 2.25 | 67% |
| persona | 87.6 | 3.09 | 57% |
| bot | 91.1 | 2.17 | 66% |
