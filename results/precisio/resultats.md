# Precisió de les decisions (a l'estil de Lichess)

Generat 2026-12-16 17:30 amb `python -m aprenentatge.precisio`. Partides que el model no ha vist en entrenar (validacio, prova): 3504 (7008 jugadors-partida).

Precisió mitjana 72.8; sense els torns de mala sort 74.3. Torns d'un jugador amb pèrdua i mala sort: 3.5%.

## Validació: correlació de Spearman amb el rànquing

Si la precisió mesura com de bé es juga, els jugadors amb més rànquing n'han de tenir més. Es mira també dins de guanyadors i de perdedors per separat, perquè guanyar ja fa pujar la precisió.

| Grup | Precisió | Sense mala sort | Errades greus |
|---|---|---|---|
| tots | +0.095 (p=5e-15, n=6848) | +0.100 (p=8e-17, n=6842) | -0.036 (p=0.003, n=6848) |
| guanyadors | +0.023 (p=0.2, n=3424) | +0.025 (p=0.1, n=3419) | -0.035 (p=0.04, n=3424) |
| perdedors | -0.093 (p=5e-08, n=3424) | -0.060 (p=0.0005, n=3423) | +0.061 (p=0.0003, n=3424) |
| persones | +0.104 (p=6e-05, n=1499) | +0.107 (p=3e-05, n=1498) | -0.014 (p=0.6, n=1499) |
| persones guanyadors | +0.057 (p=0.1, n=697) | +0.068 (p=0.07, n=697) | -0.010 (p=0.8, n=697) |
| persones perdedors | -0.064 (p=0.07, n=802) | -0.062 (p=0.08, n=801) | +0.068 (p=0.05, n=802) |

## Controlant el resultat i el rival (regressió lineal)

Precisió ~ rànquing propi + rànquing del rival + ha guanyat. Coeficient ± IC 95%.

| Model | n | +100 de rànquing propi | +100 de rànquing del rival | Guanyar |
|---|---|---|---|---|
| tots precisio | 6848 | -0.25 ± 0.21 | -0.00 ± 0.21 | +24.8 |
| tots precisio sense sort | 6842 | -0.14 ± 0.22 | -0.03 ± 0.22 | +23.7 |
| persones precisio | 1499 | -0.04 ± 0.56 | +0.14 ± 0.55 | +23.4 |
| persones precisio sense sort | 1498 | +0.02 ± 0.58 | +0.12 ± 0.57 | +22.6 |

**Conclusió.** La precisió calculada com a Lichess puja amb el rànquing només perquè els jugadors amb més rànquing guanyen més: amb el resultat i el rival fixats, el rànquing propi hi té un efecte nul (-0.04 ± 0.56 punts per cada 100 de rànquing, entre persones), mentre que guanyar en suma 23. A escacs cada jugada és d'un sol jugador i no hi ha atzar; a Pokémon el canvi de Win% d'un torn barreja la decisió pròpia, la del rival i la sort, i no es pot atribuir a cap dels dos. Per puntuar decisions cal comparar l'acció triada amb les alternatives en el mateix estat (valor esperat de cada opció). La Win% torn a torn sí que és vàlida per explicar com ha anat una partida (el model està ben calibrat): és el que fa `python -m aprenentatge.analitzar_partida`.

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Sense mala sort | Errades greus/partida | Guanya |
|---|---|---|---|---|---|
| <1100 | 1005 | 70.7 | 71.9 | 0.36 | 38% |
| 1100-1199 | 1488 | 71.3 | 72.8 | 0.42 | 43% |
| 1200-1299 | 1767 | 73.2 | 74.8 | 0.34 | 52% |
| 1300-1399 | 1963 | 74.0 | 75.6 | 0.35 | 56% |
| ≥1400 | 625 | 75.1 | 76.5 | 0.32 | 60% |

## Guanyadors i perdedors · bots i persones

| Grup | n | Precisió | Sense mala sort | Errades greus/partida |
|---|---|---|---|---|
| perdedor | 3504 | 60.4 | 62.5 | 0.59 |
| guanyador | 3504 | 85.2 | 86.2 | 0.14 |
| persona | 1577 | 71.5 | 73.0 | 0.37 |
| bot | 5431 | 73.2 | 74.7 | 0.36 |

![Precisió per rànquing](precisio_per_rating.png)
