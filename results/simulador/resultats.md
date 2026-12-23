# El simulador d'un torn, comparat amb el motor real de Showdown

Generat amb `python -m aprenentatge.validar_simulador`: 2412 situacions a l'atzar amb els 363 moviments més habituals i canvis de Pokémon, cada una jugada 100 vegades amb el motor. Es compara la probabilitat de guanyar mitjana després del torn, en punts de Win%. Només per haver-les jugat un nombre finit de vegades, l'error mitjà ja seria de 0.27.

| | Situacions | Error mitjà | Biaix | RMSE | Error de menys de 2 punts | Error de 10 punts o més |
|---|---|---|---|---|---|---|
| Simulador del 20-12 | 2412 | 3.75 | -0.03 | 7.44 | 61.0% | 11.4% |
| **Simulador del 23-12** | 2412 | 0.30 | -0.02 | 0.56 | 98.8% | 0.0% |

## Per classe d'acció

| | Situacions | Error mitjà | Biaix | RMSE | Error de menys de 2 punts | Error de 10 punts o més |
|---|---|---|---|---|---|---|
| atacs especials, 20-12 | 606 | 4.32 | -0.30 | 8.57 | 58.1% | 14.0% |
| atacs especials, 23-12 | 606 | 0.34 | -0.04 | 0.61 | 98.5% | 0.0% |
| atacs físics, 20-12 | 966 | 3.87 | +0.46 | 7.55 | 60.0% | 11.4% |
| atacs físics, 23-12 | 966 | 0.38 | +0.01 | 0.66 | 98.3% | 0.0% |
| canvis de Pokémon, 20-12 | 240 | 1.45 | +0.14 | 3.55 | 80.0% | 3.3% |
| canvis de Pokémon, 23-12 | 240 | 0.16 | -0.03 | 0.33 | 100.0% | 0.0% |
| moviments d'estat, 20-12 | 600 | 3.88 | -0.63 | 7.18 | 57.8% | 12.2% |
| moviments d'estat, 23-12 | 600 | 0.18 | -0.03 | 0.40 | 99.5% | 0.0% |
