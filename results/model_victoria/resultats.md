# Model de probabilitat de guanyar

Generat 2026-12-16 19:23 amb `python -m aprenentatge.entrenar_victoria`.

Partides: entrenament 22998 (M-B i M-C fins al 29-11), validació 2931 (M-C recent), prova 617 (M-D). 114 característiques; XGBoost de profunditat 8 triada per log-loss de validació.

## Prova (Reg M-D), per torns

| Model | AUC (IC 95%) | Log-loss (IC 95%) | Brier | ECE |
|---|---|---|---|---|
| Sempre 50% | 0.500 | 0.693 | 0.250 | 0.056 |
| Regla (dif. de vius i PS) | 0.733 (0.699–0.763) | 0.600 (0.579–0.622) | 0.207 | 0.043 |
| Regressió logística (totes) | 0.760 (0.731–0.787) | 0.575 (0.553–0.601) | 0.197 | 0.046 |
| XGBoost | 0.787 (0.759–0.811) | 0.548 (0.525–0.577) | 0.187 | 0.040 |

Diferència XGBoost − regla a prova: AUC +0.030 a +0.077; log-loss -0.069 a -0.032 (IC 95% per bootstrap de partides).

## Validació (M-C recent)

| Model | AUC | Log-loss | Brier | ECE |
|---|---|---|---|---|
| Sempre 50% | 0.500 | 0.693 | 0.250 | 0.017 |
| Regla (dif. de vius i PS) | 0.716 | 0.617 | 0.214 | 0.029 |
| Regressió logística (totes) | 0.736 | 0.601 | 0.207 | 0.025 |
| XGBoost | 0.768 | 0.571 | 0.196 | 0.020 |

## AUC a prova segons el moment de la partida

| Fase | Torns | Regla | Logística | XGBoost |
|---|---|---|---|---|
| torn 1 | 617 | 0.500 | 0.549 | 0.562 |
| torns 2-4 | 1752 | 0.674 | 0.684 | 0.716 |
| torns 5-8 | 1882 | 0.766 | 0.796 | 0.819 |
| torn 9+ | 1544 | 0.805 | 0.843 | 0.869 |

## Experiment dels bots (XGBoost, AUC / log-loss)

Partides de prova: totes 617, sense bots 328, amb bots 289.

| Entrenat amb | Partides | Prova | Prova sense bots | Prova amb bots |
|---|---|---|---|---|
| tot | 22998 | 0.787 / 0.548 | 0.781 / 0.554 | 0.792 / 0.541 |
| sense bots | 5949 | 0.773 / 0.566 | 0.774 / 0.566 | 0.770 / 0.566 |
| mostra mateixa mida | 5949 | 0.769 / 0.565 | 0.760 / 0.572 | 0.780 / 0.555 |
| limit 50 per compte | 8087 | 0.773 / 0.563 | 0.761 / 0.572 | 0.785 / 0.551 |

## Experiment del rànquing

Torns de prova amb rànquing dels dos jugadors: 5632. AUC sense rànquing 0.787, amb rànquing 0.797; només al torn 1 (abans de cap acció) 0.651.

## Característiques més importants (guany total)

- `dif_ps_total`: 23.3%
- `dif_vius`: 9.6%
- `dif_boosts_ofensius`: 3.0%
- `jo_ofensiu`: 2.6%
- `riv_ofensiu`: 2.6%
- `dif_ofensiu`: 2.1%
- `riv_ps_total`: 2.1%
- `jo_ps_total`: 2.1%
- `riv_base_spa`: 1.9%
- `jo_base_atk`: 1.9%
- `jo_base_spa`: 1.9%
- `riv_base_atk`: 1.8%

![Calibratge](calibracio.png)

![AUC per fase](auc_per_fase.png)
