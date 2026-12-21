# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-21 01:02 amb `python -m aprenentatge.qualitat`. 3500 partides de validació i prova (no vistes pel model), 58974 decisions jutjades (3.7 opcions de mitjana), 6715 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 62% de les vegades; pèrdua mitjana 2.5 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6578 | +0.407 ± 0.188 | +1.16 ± 0.43 |
| tots encerts | 6578 | +0.014 ± 0.004 | +0.06 ± 0.01 |
| tots perdua mitjana | 6578 | -0.109 ± 0.048 | -0.32 ± 0.11 |
| persones precisio | 1389 | +0.362 ± 0.543 | +1.55 ± 1.11 |
| persones encerts | 1389 | +0.023 ± 0.011 | +0.07 ± 0.02 |
| persones perdua mitjana | 1389 | -0.096 ± 0.142 | -0.44 ± 0.29 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.087 (p=2e-12, n=6578) | -0.089 (p=5e-13, n=6578) | +0.114 (p=3e-20, n=6578) |
| guanyadors | +0.061 (p=0.0004, n=3343) | -0.061 (p=0.0004, n=3343) | +0.069 (p=6e-05, n=3343) |
| perdedors | +0.096 (p=4e-08, n=3235) | -0.099 (p=2e-08, n=3235) | +0.125 (p=1e-12, n=3235) |
| persones | +0.052 (p=0.05, n=1389) | -0.056 (p=0.04, n=1389) | +0.127 (p=2e-06, n=1389) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 920 | 89.9 | 2.52 | 60% | 40% |
| 1100-1199 | 1429 | 90.4 | 2.35 | 64% | 44% |
| 1200-1299 | 1712 | 91.6 | 2.05 | 67% | 52% |
| 1300-1399 | 1907 | 92.1 | 1.93 | 68% | 57% |
| ≥1400 | 610 | 91.9 | 1.95 | 67% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 90.6 | 2.31 | 62% |
| guanyador | 91.8 | 1.99 | 68% |
| persona | 88.7 | 2.83 | 59% |
| bot | 91.9 | 1.96 | 67% |
