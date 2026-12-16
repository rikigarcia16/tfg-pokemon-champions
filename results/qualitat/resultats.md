# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-16 19:38 amb `python -m aprenentatge.qualitat`. 3501 partides de validació i prova (no vistes pel model), 59039 decisions jutjades (3.8 opcions de mitjana), 6719 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 59% de les vegades; pèrdua mitjana 3.0 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6582 | +0.452 ± 0.219 | +0.34 ± 0.51 |
| tots encerts | 6582 | +0.015 ± 0.004 | +0.05 ± 0.01 |
| tots perdua mitjana | 6582 | -0.124 ± 0.057 | -0.12 ± 0.13 |
| persones precisio | 1391 | +0.373 ± 0.597 | +0.12 ± 1.22 |
| persones encerts | 1391 | +0.026 ± 0.011 | +0.07 ± 0.02 |
| persones perdua mitjana | 1391 | -0.102 ± 0.158 | -0.11 ± 0.32 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.063 (p=3e-07, n=6582) | -0.067 (p=6e-08, n=6582) | +0.121 (p=8e-23, n=6582) |
| guanyadors | +0.047 (p=0.007, n=3344) | -0.049 (p=0.005, n=3344) | +0.081 (p=3e-06, n=3344) |
| perdedors | +0.074 (p=2e-05, n=3238) | -0.079 (p=7e-06, n=3238) | +0.132 (p=5e-14, n=3238) |
| persones | +0.043 (p=0.1, n=1391) | -0.049 (p=0.07, n=1391) | +0.136 (p=3e-07, n=1391) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 922 | 87.9 | 3.03 | 57% | 39% |
| 1100-1199 | 1430 | 88.2 | 2.90 | 59% | 44% |
| 1200-1299 | 1712 | 89.4 | 2.61 | 63% | 52% |
| 1300-1399 | 1908 | 90.0 | 2.44 | 64% | 57% |
| ≥1400 | 610 | 89.2 | 2.63 | 63% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 88.9 | 2.76 | 59% |
| guanyador | 89.3 | 2.63 | 64% |
| persona | 86.6 | 3.37 | 55% |
| bot | 89.7 | 2.51 | 63% |
