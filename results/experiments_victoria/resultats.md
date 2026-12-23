# Proves per millorar el model de victòria

Generat 2026-12-23 19:10 amb `python -m aprenentatge.experiments_victoria`. Cada variant es compara amb el model oficial als mateixos torns: 2931 partides de validació (M-C) i 617 de prova (M-D). Diferència de log-loss ± IC 95% per partides; negativa vol dir que prediu millor que l'oficial.

| Model | Log-loss M-C | AUC M-C | Diferència M-C | Log-loss M-D | AUC M-D | Diferència M-D |
|---|---|---|---|---|---|---|
| **Oficial (XGBoost)** | 0.5711 | 0.7676 | – | 0.5477 | 0.7874 | – |
| XGBoost amb 18 característiques d'enfrontament | 0.5588 | 0.7788 | -0.0123 ± 0.0051 | 0.5471 | 0.7855 | -0.0006 ± 0.0099 |
| XGBoost que descompta la força de cada compte | 0.5763 | 0.7618 | +0.0051 ± 0.0021 | 0.5517 | 0.7823 | +0.0041 ± 0.0065 |
| XGBoost amb 6 arbres per pas | 0.5693 | 0.7691 | -0.0018 ± 0.0015 | 0.5458 | 0.7885 | -0.0019 ± 0.0032 |
| Xarxa neuronal (128 i 64 neurones) | 0.5771 | 0.7609 | +0.0059 ± 0.0037 | 0.5660 | 0.7699 | +0.0183 ± 0.0106 |
| Random forest (400 arbres) | 0.5811 | 0.7569 | +0.0099 ± 0.0051 | 0.5721 | 0.7636 | +0.0245 ± 0.0118 |
| XGBoost amb les partides recents | – | – | – | 0.5488 | 0.7880 | +0.0012 ± 0.0092 |

La validació decideix quan s'atura l'entrenament de cada model (també de l'oficial), i la prova no decideix res. El model amb les partides recents ha vist la validació i només es compara a M-D.

Sabent només quins dos comptes juguen, i res de la partida, la log-loss a l'entrenament és de 0.6333 (cada partida predita sense haver-la vist; a l'atzar, 0,6931). Per això es prova si el model aprèn qui juga en lloc de la posició.
