# Perfil de cada espècie: què sol portar el rival

Generat amb `python -m aprenentatge.perfil_especie`. Partides que l'ajust no ha vist. Error del dany en punts de PS; KO i ordre: com més baixos el Brier i la log-loss, millor.

## Validació (M-C): 2931 partides, 28942 cops i 11702 ordres

| | Error del dany | Biaix | KO: Brier | KO: log-loss | Ordre: encert | Ordre: log-loss |
|---|---|---|---|---|---|---|
| Punts fixos per a tothom | 6.96 | +0.55 | 0.0597 | 0.3347 | 87.1% | 0.442 |
| Punts fixos + aprendre durant el combat | 6.23 | +0.88 | 0.0510 | 0.2811 | 87.1% | 0.442 |
| Perfil de l'espècie | 5.07 | -0.20 | 0.0376 | 0.1321 | 87.7% | 0.256 |
| Perfil + aprendre durant el combat | 4.63 | -0.04 | 0.0338 | 0.1196 | 91.2% | 0.202 |

## Prova (M-D, un format nou): 617 partides, 5226 cops i 2238 ordres

| | Error del dany | Biaix | KO: Brier | KO: log-loss | Ordre: encert | Ordre: log-loss |
|---|---|---|---|---|---|---|
| Punts fixos per a tothom | 8.70 | -1.60 | 0.0769 | 0.4517 | 90.3% | 0.343 |
| Punts fixos + aprendre durant el combat | 7.13 | -0.27 | 0.0578 | 0.3323 | 90.3% | 0.343 |
| Perfil de l'espècie | 7.10 | -0.93 | 0.0522 | 0.2074 | 91.6% | 0.203 |
| Perfil + aprendre durant el combat | 5.95 | -0.32 | 0.0427 | 0.1623 | 93.5% | 0.166 |
| Perfil també amb partides de M-D (validació creuada) + aprendre | 5.47 | -0.44 | 0.0398 | 0.1455 | 93.7% | 0.155 |
