# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-23 22:06 amb `python -m aprenentatge.qualitat`. 394 partides de validació i prova (no vistes pel model), 8490 decisions jutjades (5.2 opcions de mitjana), 784 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 55% de les vegades; pèrdua mitjana 1.9 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 774 | +0.378 ± 0.338 | +1.20 ± 0.79 |
| tots encerts | 774 | +0.011 ± 0.011 | +0.06 ± 0.03 |
| tots perdua mitjana | 774 | -0.095 ± 0.083 | -0.30 ± 0.20 |
| persones precisio | 175 | -0.125 ± 1.016 | +0.97 ± 1.98 |
| persones encerts | 175 | +0.002 ± 0.030 | +0.05 ± 0.06 |
| persones perdua mitjana | 175 | +0.007 ± 0.250 | -0.24 ± 0.49 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Els punts que es marquen, es perden de veritat?

Perdut de veritat: quant pitjor acaben les partides del que valia la millor opció, respecte de quan sí que es tria la millor (± IC 95%; cada partida compta com una sola observació). Pendent 1: tot el que es marca es perd; 0: només és soroll.

| Partides | Decisions | Pendent | Decisions marcades | Diu que es perden | S'han perdut |
|---|---|---|---|---|---|
| totes | 7765 | 1.06 ± 0.28 | 1091 | 9.8 | 10.0 ± 2.7 |
| M-C (validació) | 6306 | 1.04 ± 0.32 | 851 | 9.6 | 9.8 ± 3.1 |
| M-D (prova) | 1459 | 1.12 ± 0.54 | 240 | 10.4 | 10.3 ± 5.5 |

| Marca | Decisions | Diu que es perden | S'han perdut |
|---|---|---|---|
| de 5 a 10 punts | 719 | 7.0 | 9.1 ± 3.4 |
| de 10 a 15 | 232 | 11.9 | 5.7 ± 6.5 |
| 15 o més | 140 | 20.3 | 21.4 ± 8.3 |
| totes | 1091 | 9.8 | 10.0 ± 2.7 |

| Jugada triada | Decisions | Pendent | Marcades | Diu que es perden | S'han perdut |
|---|---|---|---|---|---|
| atac | 4702 | 1.24 ± 0.37 | 500 | 9.9 | 11.7 ± 4.2 |
| canvi | 1101 | 0.73 ± 0.48 | 365 | 10.4 | 6.6 ± 4.2 |
| qui entra després d'un KO | 627 | 1.04 ± 1.42 | 58 | 8.1 | 9.4 ± 11.8 |
| millora | 416 | 1.10 ± 1.80 | 44 | 9.0 | 9.9 ± 14.4 |
| estat i altres | 273 | 3.50 ± 2.60 | 40 | 7.8 | 14.5 ± 16.9 |
| cura | 264 | 1.53 ± 3.05 | 19 | 8.4 | 19.3 ± 23.3 |

## Calibratge del simulador

El valor d'una opció surt massa alt: els valors dels dos jugadors en un mateix torn sumen 110.9 de mitjana, en lloc de 100. Se'n resten 0.2 en log-odds (± IC 95%).

| Com s'ha mesurat | Què hi sobra |
|---|---|
| dos jugadors | 0.30 ± 0.01 |
| resultats, M-C (validació) | 0.25 ± 0.01 |
| resultats, M-D (prova) | 0.32 ± 0.04 |

Les diferències entre opcions surten massa grans: només es compta la part que es perd de veritat, menys encara quan la jugada triada no ataca (una millora, una curació, un estat, Protect...) i la millor és un atac, i en triar qui entra després d'un KO. Amb el rànquing dels dos jugadors fixat surt igual: no és que qui tria pitjor també jugui pitjor la resta de la partida.

| Decisions | Partides | Nombre | Part que es perd de veritat | Es fa servir |
|---|---|---|---|---|
| la resta | M-C (validació) | 2500 | 0.66 ± 0.19 | 0.7 |
| la resta | M-D (prova) | 552 | 0.83 ± 0.31 | 0.7 |
| la resta | totes | 3052 | 0.71 ± 0.16 | 0.7 |
| la resta | totes, amb el rànquing dels dos fixat | 3021 | 0.72 ± 0.19 | 0.7 |
| preparar-se en lloc d'atacar | M-C (validació) | 333 | 0.85 ± 0.56 | 0.3 |
| preparar-se en lloc d'atacar | M-D (prova) | 145 | -0.21 ± 0.76 | 0.3 |
| preparar-se en lloc d'atacar | totes | 478 | 0.44 ± 0.51 | 0.3 |
| preparar-se en lloc d'atacar | totes, amb el rànquing dels dos fixat | 474 | 0.53 ± 0.56 | 0.3 |
| qui entra després d'un KO | M-C (validació) | 167 | 0.35 ± 0.52 | 0.4 |
| qui entra després d'un KO | M-D (prova) | 44 | 0.66 ± 1.13 | 0.4 |
| qui entra després d'un KO | totes | 211 | 0.42 ± 0.48 | 0.4 |
| qui entra després d'un KO | totes, amb el rànquing dels dos fixat | 207 | 0.42 ± 0.57 | 0.4 |

## La gràfica de l'informe

A la gràfica, la probabilitat de guanyar a l'inici de cada torn és el valor de la millor opció del jugador, que ja mira els torns següents. Log-loss (més baix, millor) contra el model tot sol, que només mira com està la partida (± IC 95%; cada partida compta com una sola observació).

| Partides | Decisions | Millor opció | Model tot sol | Diferència |
|---|---|---|---|---|
| totes | 7863 | 0.5559 | 0.5850 | -0.0291 ± 0.0110 |
| M-C (validació) | 6371 | 0.5434 | 0.5792 | -0.0358 ± 0.0112 |
| M-D (prova) | 1492 | 0.6091 | 0.6097 | -0.0006 ± 0.0319 |

| Diu (mitjana) | Es guanyen de veritat | Decisions |
|---|---|---|
| 5% | 3% ± 3 | 398 |
| 15% | 13% ± 5 | 451 |
| 26% | 26% ± 5 | 654 |
| 35% | 35% ± 5 | 918 |
| 45% | 44% ± 3 | 1219 |
| 55% | 53% ± 2 | 1247 |
| 65% | 64% ± 4 | 1005 |
| 75% | 74% ± 5 | 717 |
| 85% | 81% ± 5 | 570 |
| 96% | 94% ± 2 | 684 |

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.135 (p=0.0002, n=774) | -0.136 (p=0.0001, n=774) | +0.120 (p=0.0008, n=774) |
| guanyadors | +0.130 (p=0.01, n=387) | -0.131 (p=0.01, n=387) | +0.122 (p=0.02, n=387) |
| perdedors | +0.114 (p=0.03, n=387) | -0.115 (p=0.02, n=387) | +0.094 (p=0.06, n=387) |
| persones | -0.002 (p=1, n=175) | -0.006 (p=0.9, n=175) | +0.063 (p=0.4, n=175) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 121 | 91.2 | 2.19 | 52% | 39% |
| 1100-1199 | 192 | 92.4 | 1.85 | 55% | 43% |
| 1200-1299 | 196 | 92.4 | 1.88 | 55% | 52% |
| 1300-1399 | 196 | 93.5 | 1.59 | 60% | 60% |
| ≥1400 | 69 | 93.5 | 1.61 | 57% | 58% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 92.0 | 1.97 | 53% |
| guanyador | 93.2 | 1.68 | 59% |
| persona | 91.7 | 2.04 | 52% |
| bot | 92.8 | 1.76 | 57% |
