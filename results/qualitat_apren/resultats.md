# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-21 13:00 amb `python -m aprenentatge.qualitat`. 3500 partides de validació i prova (no vistes pel model), 58974 decisions jutjades (3.7 opcions de mitjana), 6715 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 62% de les vegades; pèrdua mitjana 2.5 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6578 | +0.385 ± 0.185 | +1.14 ± 0.43 |
| tots encerts | 6578 | +0.013 ± 0.004 | +0.06 ± 0.01 |
| tots perdua mitjana | 6578 | -0.105 ± 0.047 | -0.32 ± 0.11 |
| persones precisio | 1389 | +0.310 ± 0.541 | +1.46 ± 1.10 |
| persones encerts | 1389 | +0.020 ± 0.011 | +0.08 ± 0.02 |
| persones perdua mitjana | 1389 | -0.082 ± 0.142 | -0.41 ± 0.29 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.083 (p=2e-11, n=6578) | -0.085 (p=5e-12, n=6578) | +0.111 (p=1e-19, n=6578) |
| guanyadors | +0.057 (p=0.001, n=3343) | -0.057 (p=0.001, n=3343) | +0.065 (p=0.0002, n=3343) |
| perdedors | +0.093 (p=1e-07, n=3235) | -0.096 (p=5e-08, n=3235) | +0.124 (p=1e-12, n=3235) |
| persones | +0.045 (p=0.09, n=1389) | -0.049 (p=0.07, n=1389) | +0.119 (p=8e-06, n=1389) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 920 | 90.0 | 2.48 | 60% | 40% |
| 1100-1199 | 1429 | 90.4 | 2.35 | 64% | 44% |
| 1200-1299 | 1712 | 91.7 | 2.02 | 66% | 52% |
| 1300-1399 | 1907 | 92.2 | 1.92 | 67% | 57% |
| ≥1400 | 610 | 91.9 | 1.94 | 67% | 61% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 90.7 | 2.29 | 62% |
| guanyador | 91.8 | 1.98 | 68% |
| persona | 88.8 | 2.81 | 58% |
| bot | 92.0 | 1.95 | 67% |
