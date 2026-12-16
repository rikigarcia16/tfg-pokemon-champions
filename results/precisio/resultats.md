# Precisió de les decisions (a l'estil de Lichess)

Generat 2026-12-16 19:24 amb `python -m aprenentatge.precisio`. Partides que el model no ha vist en entrenar (validacio, prova): 3504 (7008 jugadors-partida).

Precisió mitjana 73.2; sense els torns de mala sort 74.6. Torns d'un jugador amb pèrdua i mala sort: 3.5%.

## Validació: correlació de Spearman amb el rànquing

Si la precisió mesura com de bé es juga, els jugadors amb més rànquing n'han de tenir més. Es mira també dins de guanyadors i de perdedors per separat, perquè guanyar ja fa pujar la precisió.

| Grup | Precisió | Sense mala sort | Errades greus |
|---|---|---|---|
| tots | +0.094 (p=6e-15, n=6848) | +0.099 (p=2e-16, n=6842) | -0.025 (p=0.04, n=6848) |
| guanyadors | +0.016 (p=0.4, n=3424) | +0.018 (p=0.3, n=3419) | -0.029 (p=0.1, n=3424) |
| perdedors | -0.086 (p=4e-07, n=3424) | -0.059 (p=0.0005, n=3423) | +0.076 (p=8e-06, n=3424) |
| persones | +0.101 (p=8e-05, n=1499) | +0.102 (p=7e-05, n=1498) | -0.001 (p=1, n=1499) |
| persones guanyadors | +0.055 (p=0.1, n=697) | +0.062 (p=0.1, n=697) | +0.026 (p=0.5, n=697) |
| persones perdedors | -0.052 (p=0.1, n=802) | -0.057 (p=0.1, n=801) | +0.070 (p=0.05, n=802) |

## Controlant el resultat i el rival (regressió lineal)

Precisió ~ rànquing propi + rànquing del rival + ha guanyat. Coeficient ± IC 95%.

| Model | n | +100 de rànquing propi | +100 de rànquing del rival | Guanyar |
|---|---|---|---|---|
| tots precisio | 6848 | -0.24 ± 0.21 | -0.03 ± 0.21 | +25.0 |
| tots precisio sense sort | 6842 | -0.14 ± 0.22 | -0.06 ± 0.22 | +23.9 |
| persones precisio | 1499 | +0.00 ± 0.58 | +0.04 ± 0.56 | +23.2 |
| persones precisio sense sort | 1498 | +0.04 ± 0.60 | -0.01 ± 0.58 | +22.6 |

**Conclusió.** La precisió calculada com a Lichess puja amb el rànquing només perquè els jugadors amb més rànquing guanyen més: amb el resultat i el rival fixats, el rànquing propi hi té un efecte nul (+0.00 ± 0.58 punts per cada 100 de rànquing, entre persones), mentre que guanyar en suma 23. A escacs cada jugada és d'un sol jugador i no hi ha atzar; a Pokémon el canvi de Win% d'un torn barreja la decisió pròpia, la del rival i la sort, i no es pot atribuir a cap dels dos. Per puntuar decisions cal comparar l'acció triada amb les alternatives en el mateix estat (valor esperat de cada opció). La Win% torn a torn sí que és vàlida per explicar com ha anat una partida (el model està ben calibrat): és el que fa `python -m aprenentatge.analitzar_partida`.

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Sense mala sort | Errades greus/partida | Guanya |
|---|---|---|---|---|---|
| <1100 | 1005 | 70.9 | 72.1 | 0.35 | 38% |
| 1100-1199 | 1488 | 71.6 | 73.2 | 0.37 | 43% |
| 1200-1299 | 1767 | 73.6 | 75.0 | 0.33 | 52% |
| 1300-1399 | 1963 | 74.3 | 75.8 | 0.34 | 56% |
| ≥1400 | 625 | 75.6 | 77.0 | 0.32 | 60% |

## Guanyadors i perdedors · bots i persones

| Grup | n | Precisió | Sense mala sort | Errades greus/partida |
|---|---|---|---|---|
| perdedor | 3504 | 60.7 | 62.7 | 0.57 |
| guanyador | 3504 | 85.6 | 86.6 | 0.12 |
| persona | 1577 | 71.5 | 72.9 | 0.37 |
| bot | 5431 | 73.6 | 75.1 | 0.34 |

![Precisió per rànquing](precisio_per_rating.png)
