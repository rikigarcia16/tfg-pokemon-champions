# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-19 17:05 amb `python -m aprenentatge.qualitat`. 3500 partides de validació i prova (no vistes pel model), 58974 decisions jutjades (3.7 opcions de mitjana), 6715 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 61% de les vegades; pèrdua mitjana 2.7 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6578 | +0.398 ± 0.203 | +0.89 ± 0.47 |
| tots encerts | 6578 | +0.012 ± 0.004 | +0.05 ± 0.01 |
| tots perdua mitjana | 6578 | -0.109 ± 0.052 | -0.26 ± 0.12 |
| persones precisio | 1389 | +0.222 ± 0.580 | +0.94 ± 1.18 |
| persones encerts | 1389 | +0.017 ± 0.011 | +0.07 ± 0.02 |
| persones perdua mitjana | 1389 | -0.061 ± 0.153 | -0.30 ± 0.31 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.068 (p=3e-08, n=6578) | -0.071 (p=9e-09, n=6578) | +0.114 (p=2e-20, n=6578) |
| guanyadors | +0.048 (p=0.005, n=3343) | -0.049 (p=0.005, n=3343) | +0.068 (p=8e-05, n=3343) |
| perdedors | +0.076 (p=2e-05, n=3235) | -0.079 (p=7e-06, n=3235) | +0.127 (p=4e-13, n=3235) |
| persones | +0.043 (p=0.1, n=1389) | -0.047 (p=0.08, n=1389) | +0.111 (p=4e-05, n=1389) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 920 | 89.1 | 2.71 | 60% | 40% |
| 1100-1199 | 1429 | 89.7 | 2.53 | 63% | 44% |
| 1200-1299 | 1712 | 90.6 | 2.29 | 66% | 52% |
| 1300-1399 | 1907 | 91.3 | 2.13 | 67% | 57% |
| ≥1400 | 610 | 90.9 | 2.20 | 66% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 89.9 | 2.50 | 62% |
| guanyador | 90.8 | 2.23 | 67% |
| persona | 87.8 | 3.04 | 58% |
| bot | 91.1 | 2.17 | 66% |
