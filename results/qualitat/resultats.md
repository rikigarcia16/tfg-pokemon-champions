# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-17 11:31 amb `python -m aprenentatge.qualitat`. 3500 partides de validació i prova (no vistes pel model), 58974 decisions jutjades (3.7 opcions de mitjana), 6715 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 61% de les vegades; pèrdua mitjana 2.7 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6578 | +0.429 ± 0.204 | +0.50 ± 0.47 |
| tots encerts | 6578 | +0.012 ± 0.004 | +0.04 ± 0.01 |
| tots perdua mitjana | 6578 | -0.117 ± 0.052 | -0.16 ± 0.12 |
| persones precisio | 1389 | +0.356 ± 0.590 | +0.56 ± 1.21 |
| persones encerts | 1389 | +0.017 ± 0.011 | +0.06 ± 0.02 |
| persones perdua mitjana | 1389 | -0.101 ± 0.157 | -0.21 ± 0.32 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.063 (p=3e-07, n=6578) | -0.066 (p=1e-07, n=6578) | +0.095 (p=9e-15, n=6578) |
| guanyadors | +0.040 (p=0.02, n=3343) | -0.041 (p=0.02, n=3343) | +0.054 (p=0.002, n=3343) |
| perdedors | +0.080 (p=6e-06, n=3235) | -0.083 (p=3e-06, n=3235) | +0.110 (p=3e-10, n=3235) |
| persones | +0.047 (p=0.08, n=1389) | -0.051 (p=0.06, n=1389) | +0.097 (p=0.0003, n=1389) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 920 | 88.8 | 2.79 | 60% | 40% |
| 1100-1199 | 1429 | 89.6 | 2.56 | 62% | 44% |
| 1200-1299 | 1712 | 90.5 | 2.34 | 65% | 52% |
| 1300-1399 | 1907 | 91.0 | 2.19 | 66% | 57% |
| ≥1400 | 610 | 90.6 | 2.29 | 64% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 89.9 | 2.50 | 62% |
| guanyador | 90.4 | 2.34 | 66% |
| persona | 87.4 | 3.15 | 57% |
| bot | 90.9 | 2.22 | 66% |
