# Precisió real de les decisions (acció triada contra les alternatives)

Generat 2026-12-23 21:40 amb `python -m aprenentatge.qualitat`. 3505 partides de validació i prova (no vistes pel model), 70618 decisions jutjades (3.7 opcions de mitjana), 6892 jugadors-partida amb 3 decisions o més. Partides amb error del simulador: 0.

Els jugadors trien l'opció que el simulador considera millor el 66% de les vegades; pèrdua mitjana 1.3 punts de Win% per decisió.

## Validació amb el rànquing, controlant el resultat i el rival

Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).

| Mètrica | n | +100 de rànquing propi | Guanyar |
|---|---|---|---|
| tots precisio | 6747 | +0.321 ± 0.092 | +0.68 ± 0.21 |
| tots encerts | 6747 | +0.014 ± 0.004 | +0.04 ± 0.01 |
| tots perdua mitjana | 6747 | -0.080 ± 0.022 | -0.17 ± 0.05 |
| persones precisio | 1441 | +0.318 ± 0.264 | +0.57 ± 0.54 |
| persones encerts | 1441 | +0.019 ± 0.010 | +0.05 ± 0.02 |
| persones perdua mitjana | 1441 | -0.079 ± 0.064 | -0.14 ± 0.13 |

Per comparar, la precisió de Lichess copiada tal qual (results/precisio): -0.24 ± 0.21 per cada 100 de rànquing i +25.0 per guanyar.

## Els punts que es marquen, es perden de veritat?

Perdut de veritat: quant pitjor acaben les partides del que valia la millor opció, respecte de quan sí que es tria la millor (± IC 95%; cada partida compta com una sola observació). Pendent 1: tot el que es marca es perd; 0: només és soroll.

| Partides | Decisions | Pendent | Decisions marcades | Diu que es perden | S'han perdut |
|---|---|---|---|---|---|
| totes | 64205 | 1.00 ± 0.13 | 5911 | 9.7 | 10.1 ± 1.3 |
| M-C (validació) | 54033 | 0.97 ± 0.15 | 4796 | 9.6 | 9.9 ± 1.4 |
| M-D (prova) | 10172 | 1.12 ± 0.27 | 1115 | 10.0 | 11.2 ± 3.0 |

| Marca | Decisions | Diu que es perden | S'han perdut |
|---|---|---|---|
| de 5 a 10 punts | 3911 | 7.0 | 7.8 ± 1.5 |
| de 10 a 15 | 1301 | 12.0 | 12.6 ± 2.8 |
| 15 o més | 699 | 20.4 | 18.7 ± 3.8 |
| totes | 5911 | 9.7 | 10.1 ± 1.3 |

| Jugada triada | Decisions | Pendent | Marcades | Diu que es perden | S'han perdut |
|---|---|---|---|---|---|
| atac | 38184 | 1.20 ± 0.25 | 1964 | 9.2 | 11.6 ± 2.6 |
| canvi | 9513 | 1.06 ± 0.19 | 2518 | 10.4 | 10.6 ± 1.8 |
| qui entra després d'un KO | 5435 | 1.15 ± 0.47 | 463 | 8.1 | 7.8 ± 4.0 |
| millora | 3698 | -0.31 ± 0.61 | 251 | 9.8 | 3.4 ± 8.2 |
| cura | 2065 | 0.39 ± 1.43 | 73 | 7.4 | 3.8 ± 11.8 |
| estat i altres | 1976 | 1.50 ± 0.80 | 213 | 8.7 | 14.5 ± 7.3 |
| atac i canvi (U-turn...) | 1145 | -0.09 ± 0.82 | 204 | 12.3 | -1.4 ± 13.0 |
| trampa | 812 | -0.01 ± 1.62 | 49 | 8.6 | 5.5 ± 15.8 |
| protecció | 798 | 2.02 ± 1.39 | 88 | 8.0 | 21.5 ± 12.8 |
| pantalles i camp | 326 | 1.06 ± 1.53 | 62 | 9.5 | 8.4 ± 14.5 |
| substitut | 253 | -0.37 ± 3.06 | 26 | 6.9 | 4.6 ± 20.1 |

## Calibratge del simulador

El valor d'una opció surt massa alt: els valors dels dos jugadors en un mateix torn sumen 108.0 de mitjana, en lloc de 100. Se'n resten 0.2 en log-odds (± IC 95%).

| Com s'ha mesurat | Què hi sobra |
|---|---|
| dos jugadors | 0.22 ± 0.00 |
| resultats, M-C (validació) | 0.20 ± 0.01 |
| resultats, M-D (prova) | 0.23 ± 0.02 |

Les diferències entre opcions surten massa grans: només es compta la part que es perd de veritat, menys encara quan la jugada triada no ataca (una millora, una curació, un estat, Protect...) i la millor és un atac, i en triar qui entra després d'un KO. Amb el rànquing dels dos jugadors fixat surt igual: no és que qui tria pitjor també jugui pitjor la resta de la partida.

| Decisions | Partides | Nombre | Part que es perd de veritat | Es fa servir |
|---|---|---|---|---|
| la resta | M-C (validació) | 15109 | 0.67 ± 0.10 | 0.7 |
| la resta | M-D (prova) | 3041 | 0.76 ± 0.17 | 0.7 |
| la resta | totes | 18150 | 0.69 ± 0.09 | 0.7 |
| la resta | totes, amb el rànquing dels dos fixat | 17805 | 0.67 ± 0.10 | 0.7 |
| preparar-se en lloc d'atacar | M-C (validació) | 2081 | 0.38 ± 0.34 | 0.3 |
| preparar-se en lloc d'atacar | M-D (prova) | 641 | -0.06 ± 0.42 | 0.3 |
| preparar-se en lloc d'atacar | totes | 2722 | 0.26 ± 0.28 | 0.3 |
| preparar-se en lloc d'atacar | totes, amb el rànquing dels dos fixat | 2654 | 0.28 ± 0.30 | 0.3 |
| qui entra després d'un KO | M-C (validació) | 1586 | 0.32 ± 0.18 | 0.4 |
| qui entra després d'un KO | M-D (prova) | 290 | 0.77 ± 0.33 | 0.4 |
| qui entra després d'un KO | totes | 1876 | 0.42 ± 0.16 | 0.4 |
| qui entra després d'un KO | totes, amb el rànquing dels dos fixat | 1835 | 0.42 ± 0.19 | 0.4 |

## La gràfica de l'informe

A la gràfica, la probabilitat de guanyar a l'inici de cada torn és el valor de la millor opció del jugador, que ja mira els torns següents. Log-loss (més baix, millor) contra el model tot sol, que només mira com està la partida (± IC 95%; cada partida compta com una sola observació).

| Partides | Decisions | Millor opció | Model tot sol | Diferència |
|---|---|---|---|---|
| totes | 65183 | 0.5596 | 0.5874 | -0.0277 ± 0.0039 |
| M-C (validació) | 54795 | 0.5630 | 0.5917 | -0.0287 ± 0.0043 |
| M-D (prova) | 10388 | 0.5416 | 0.5644 | -0.0228 ± 0.0101 |

| Diu (mitjana) | Es guanyen de veritat | Decisions |
|---|---|---|
| 5% | 6% ± 2 | 3609 |
| 15% | 15% ± 2 | 4243 |
| 25% | 27% ± 2 | 5470 |
| 35% | 36% ± 2 | 7901 |
| 45% | 46% ± 1 | 10291 |
| 55% | 55% ± 1 | 10069 |
| 65% | 64% ± 2 | 7836 |
| 75% | 74% ± 2 | 5594 |
| 85% | 83% ± 2 | 4462 |
| 96% | 94% ± 2 | 5708 |

## Correlació de Spearman amb el rànquing

| Grup | Precisió | Pèrdua mitjana | Encerts |
|---|---|---|---|
| tots | +0.119 (p=8e-23, n=6747) | -0.122 (p=1e-23, n=6747) | +0.125 (p=6e-25, n=6747) |
| guanyadors | +0.107 (p=5e-10, n=3366) | -0.107 (p=4e-10, n=3366) | +0.087 (p=4e-07, n=3366) |
| perdedors | +0.106 (p=6e-10, n=3381) | -0.109 (p=2e-10, n=3381) | +0.129 (p=4e-14, n=3381) |
| persones | +0.088 (p=0.0008, n=1441) | -0.090 (p=0.0006, n=1441) | +0.111 (p=3e-05, n=1441) |

## Per franja de rànquing

| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |
|---|---|---|---|---|---|
| <1100 | 967 | 94.5 | 1.35 | 65% | 38% |
| 1100-1199 | 1468 | 94.8 | 1.27 | 66% | 43% |
| 1200-1299 | 1743 | 95.6 | 1.08 | 70% | 52% |
| 1300-1399 | 1947 | 95.8 | 1.03 | 71% | 56% |
| ≥1400 | 622 | 96.1 | 0.96 | 71% | 60% |

## Guanyadors i perdedors · bots i persones

| Grup | Precisió | Pèrdua | Encerts |
|---|---|---|---|
| perdedor | 95.0 | 1.23 | 66% |
| guanyador | 95.7 | 1.05 | 71% |
| persona | 94.3 | 1.40 | 65% |
| bot | 95.6 | 1.07 | 70% |
