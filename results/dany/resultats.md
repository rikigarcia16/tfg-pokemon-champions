# Error de l'estimador de dany amb cops reals

Generat amb `python -m aprenentatge.validar_dany`: 6000 partides de prova, 52681 cops que toquen (n0 = 1 triat amb 1500 partides més).
Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.
«Agent + inferència»: el supòsit de l'agent corregit amb els cops vistos abans en el mateix combat
(agent/inferencia.py). «Amb cops previs»: l'atacant o el defensor ja havien participat en un cop net.

| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |
|---|---|---|---|---|---|---|---|---|---|
| sense pantalles | agent | 32499 | 8.97 | -0.88 | 0.972 | 70% | 91% | 11% | 14% |
| sense pantalles | ofensiu típic | 32499 | 11.68 | -7.69 | 0.84 | 60% | 90% | 19% | 7% |
| sense pantalles | agent + inferència | 32499 | 7.7 | +0.11 | 0.999 | 76% | 92% | 9% | 13% |
| amb pantalles | agent | 1634 | 6.33 | -1.16 | 0.949 | 80% | 93% | 14% | 16% |
| amb pantalles | ofensiu típic | 1634 | 8.8 | -6.5 | 0.811 | 69% | 91% | 26% | 9% |
| amb pantalles | agent + inferència | 1634 | 5.27 | -0.11 | 0.985 | 84% | 95% | 10% | 15% |
| sense pantalles, amb cops previs | agent | 15199 | 8.11 | -2.62 | 0.924 | 73% | 91% | 11% | 11% |
| sense pantalles, amb cops previs | ofensiu típic | 15199 | 11.31 | -8.59 | 0.799 | 60% | 89% | 19% | 5% |
| sense pantalles, amb cops previs | agent + inferència | 15199 | 5.38 | -0.51 | 0.99 | 86% | 94% | 7% | 8% |
| físics | agent | 17173 | 9.18 | -0.8 | 0.966 | 68% | 90% | 11% | 16% |
| físics | ofensiu típic | 17173 | 11.45 | -7.12 | 0.838 | 60% | 90% | 18% | 8% |
| físics | agent + inferència | 17173 | 7.84 | +0.15 | 0.998 | 74% | 92% | 9% | 14% |
| especials | agent | 15326 | 8.75 | -0.97 | 0.975 | 72% | 92% | 11% | 13% |
| especials | ofensiu típic | 15326 | 11.93 | -8.32 | 0.841 | 60% | 89% | 20% | 6% |
| especials | agent + inferència | 15326 | 7.53 | +0.06 | 1.0 | 78% | 93% | 9% | 12% |

## Habilitats i objectes afegits el 20-12-2026

Huge Power, Tough Claws, Parental Bond, Protean, Solar Power, Technician, Fur Coat, Thick Fat,
Fluffy, Filter, Aura Guard, les baies que redueixen el dany i unes quantes més. Primer, només els cops
on canvia la predicció (6503, el 13% dels cops sense pantalles);
després, tots els cops sense pantalles.

| Cops | Estimador | Error absolut mitjà | Biaix | Dins ±10 punts | Encert de KO | Brier del KO (sí/no) | Brier del KO (amb rolls) |
|---|---|---|---|---|---|---|---|
| on canvia | 19-12 | 13.4 | +8.03 | 51% | 85% | 0.1487 | 0.1393 |
| on canvia | 20-12 | 9.24 | -0.84 | 67% | 91% | 0.0864 | 0.0775 |
| tots | 19-12 | 9.48 | +0.19 | 68% | 90% | 0.0985 | 0.0876 |
| tots | 20-12 | 8.97 | -0.88 | 70% | 91% | 0.0905 | 0.0797 |

«Brier del KO»: error quadràtic mitjà de la probabilitat de KO prevista (0 és perfecte). «Sí/no»: KO si
el dany mitjà arriba als PS, com feia el simulador fins al 19-12; «amb rolls»: la fracció dels 16 valors de
dany que hi arriben, com fa ara.

## Moviments amb potència o estadística especials

Abans del 19-12-2026 l'estimador els calculava com un atac normal del seu tipus (Body Press amb l'Atac, Knock Off sense el ×1,5, Last Respects a 50, Weather Ball Normal).

| Moviment | Cops | Error absolut mitjà abans | Error absolut mitjà ara | Biaix abans | Biaix ara | Encert de KO abans | Encert de KO ara |
|---|---|---|---|---|---|---|---|
| bodypress | 703 | 19.84 | 8.02 | +17.85 | +4.43 | 84% | 93% |
| foulplay | 316 | 14.51 | 12.68 | -5.55 | -9.54 | 86% | 89% |
| knockoff | 359 | 8.69 | 7.98 | +4.18 | -3.62 | 91% | 93% |
| lastrespects | 335 | 31.62 | 11.82 | +31.59 | +9.92 | 59% | 86% |
| weatherball | 172 | 34.71 | 11.76 | +34.14 | -5.98 | 61% | 91% |
