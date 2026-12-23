# Error de l'estimador de dany amb cops reals

Generat amb `python -m aprenentatge.validar_dany`: 6000 partides de prova, 52681 cops que toquen (n0 = 1 triat amb 1500 partides més).
Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.
«Agent + inferència»: el supòsit de l'agent corregit amb els cops vistos abans en el mateix combat
(agent/inferencia.py). «Amb cops previs»: l'atacant o el defensor ja havien participat en un cop net.

| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |
|---|---|---|---|---|---|---|---|---|---|
| sense pantalles | agent | 32499 | 7.86 | -0.72 | 0.979 | 73% | 92% | 10% | 12% |
| sense pantalles | ofensiu típic | 32499 | 10.52 | -7.31 | 0.848 | 63% | 91% | 18% | 5% |
| sense pantalles | agent + inferència | 32499 | 6.66 | +0.26 | 1.0 | 78% | 94% | 8% | 11% |
| amb pantalles | agent | 1634 | 5.75 | -0.37 | 0.978 | 83% | 94% | 13% | 14% |
| amb pantalles | ofensiu típic | 1634 | 7.87 | -5.55 | 0.837 | 74% | 92% | 23% | 8% |
| amb pantalles | agent + inferència | 1634 | 4.72 | +0.22 | 0.999 | 86% | 96% | 8% | 13% |
| sense pantalles, amb cops previs | agent | 15203 | 7.11 | -2.41 | 0.93 | 76% | 92% | 10% | 9% |
| sense pantalles, amb cops previs | ofensiu típic | 15203 | 10.33 | -8.18 | 0.808 | 63% | 90% | 18% | 4% |
| sense pantalles, amb cops previs | agent + inferència | 15203 | 4.54 | -0.33 | 0.991 | 88% | 95% | 6% | 6% |
| físics | agent | 17173 | 8.23 | -0.28 | 0.977 | 71% | 92% | 10% | 14% |
| físics | ofensiu típic | 17173 | 10.42 | -6.29 | 0.851 | 63% | 91% | 16% | 7% |
| físics | agent + inferència | 17173 | 7.02 | +0.55 | 1.0 | 76% | 93% | 8% | 12% |
| especials | agent | 15326 | 7.44 | -1.21 | 0.98 | 75% | 93% | 10% | 10% |
| especials | ofensiu típic | 15326 | 10.64 | -8.45 | 0.845 | 63% | 91% | 19% | 3% |
| especials | agent + inferència | 15326 | 6.26 | -0.06 | 1.0 | 81% | 94% | 7% | 9% |

## Habilitats i objectes afegits el 20-12-2026

Huge Power, Tough Claws, Parental Bond, Protean, Solar Power, Technician, Fur Coat, Thick Fat,
Fluffy, Filter, Aura Guard, les baies que redueixen el dany i unes quantes més. Primer, només els cops
on canvia la predicció (6443, el 13% dels cops sense pantalles);
després, tots els cops sense pantalles.

| Cops | Estimador | Error absolut mitjà | Biaix | Dins ±10 punts | Encert de KO | Brier del KO (sí/no) | Brier del KO (amb rolls) |
|---|---|---|---|---|---|---|---|
| on canvia | 19-12 | 13.5 | +8.45 | 50% | 85% | 0.1503 | 0.1412 |
| on canvia | 20-12 | 9.37 | -0.62 | 66% | 91% | 0.0862 | 0.0777 |
| tots | 19-12 | 8.88 | +0.31 | 69% | 91% | 0.0917 | 0.0807 |
| tots | 20-12 | 8.39 | -0.78 | 71% | 92% | 0.0835 | 0.0726 |

## Efectes afegits el 23-12-2026

Camps, moviments de potència variable, Blaze, Torrent i semblants, Sheer Force, Hustle, la neu i la sorra...
La predicció canvia en 3796 cops, el 8%. Els moviments que
fan un dany fix o que no es coneixia no hi són: els cops nets els descarten (aprenentatge/cops.py).

| Cops | Estimador | Error absolut mitjà | Biaix | Dins ±10 punts | Encert de KO | Brier del KO (sí/no) | Brier del KO (amb rolls) |
|---|---|---|---|---|---|---|---|
| on canvia | 20-12 | 11.84 | +4.1 | 65% | 86% | 0.1437 | 0.1367 |
| on canvia | 23-12 | 5.93 | +0.14 | 82% | 93% | 0.0661 | 0.0594 |
| tots | 20-12 | 8.39 | -0.78 | 71% | 92% | 0.0835 | 0.0726 |
| tots | 23-12 | 7.86 | -0.72 | 73% | 92% | 0.0777 | 0.067 |

«Brier del KO»: error quadràtic mitjà de la probabilitat de KO prevista (0 és perfecte). «Sí/no»: KO si
el dany mitjà arriba als PS, com feia el simulador fins al 19-12; «amb rolls»: la fracció dels 16 valors de
dany que hi arriben, com fa ara.

## Moviments amb potència o estadística especials

Abans del 19-12-2026 l'estimador els calculava com un atac normal del seu tipus (Body Press amb l'Atac, Knock Off sense el ×1,5, Last Respects a 50, Weather Ball Normal).

| Moviment | Cops | Error absolut mitjà abans | Error absolut mitjà ara | Biaix abans | Biaix ara | Encert de KO abans | Encert de KO ara |
|---|---|---|---|---|---|---|---|
| bodypress | 703 | 19.92 | 8.12 | +18.9 | +5.51 | 84% | 93% |
| foulplay | 316 | 11.93 | 10.29 | -3.29 | -7.69 | 88% | 91% |
| knockoff | 359 | 8.82 | 7.36 | +5.11 | -2.56 | 92% | 94% |
| lastrespects | 335 | 32.16 | 12.17 | +32.14 | +10.61 | 58% | 86% |
| weatherball | 172 | 34.88 | 11.54 | +34.36 | -5.62 | 61% | 92% |
