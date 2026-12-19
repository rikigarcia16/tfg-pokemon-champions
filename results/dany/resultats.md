# Error de l'estimador de dany amb cops reals

Generat amb `python -m aprenentatge.validar_dany`: 6000 partides de prova, 52681 cops que toquen (n0 = 1 triat amb 1500 partides més).
Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.
«Agent + inferència»: el supòsit de l'agent corregit amb els cops vistos abans en el mateix combat
(agent/inferencia.py). «Amb cops previs»: l'atacant o el defensor ja havien participat en un cop net.

| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |
|---|---|---|---|---|---|---|---|---|---|
| sense pantalles | agent | 32499 | 9.59 | +0.43 | 0.993 | 67% | 90% | 11% | 18% |
| sense pantalles | ofensiu típic | 32499 | 11.8 | -6.17 | 0.858 | 60% | 89% | 18% | 11% |
| sense pantalles | agent + inferència | 32499 | 8.34 | +1.0 | 1.005 | 73% | 91% | 9% | 16% |
| amb pantalles | agent | 1634 | 6.73 | -0.01 | 0.975 | 78% | 93% | 14% | 20% |
| amb pantalles | ofensiu típic | 1634 | 8.63 | -5.14 | 0.835 | 70% | 91% | 24% | 12% |
| amb pantalles | agent + inferència | 1634 | 5.54 | +0.6 | 0.999 | 83% | 94% | 10% | 17% |
| sense pantalles, amb cops previs | agent | 15194 | 8.48 | -1.54 | 0.946 | 71% | 90% | 11% | 14% |
| sense pantalles, amb cops previs | ofensiu típic | 15194 | 11.25 | -7.33 | 0.821 | 60% | 89% | 18% | 8% |
| sense pantalles, amb cops previs | agent + inferència | 15194 | 5.82 | -0.31 | 0.992 | 84% | 93% | 7% | 10% |
| físics | agent | 17173 | 10.17 | +1.13 | 1.005 | 64% | 89% | 11% | 22% |
| físics | ofensiu típic | 17173 | 11.78 | -4.88 | 0.873 | 59% | 89% | 16% | 14% |
| físics | agent + inferència | 17173 | 8.89 | +1.46 | 1.011 | 70% | 90% | 9% | 19% |
| especials | agent | 15326 | 8.94 | -0.37 | 0.984 | 71% | 91% | 11% | 14% |
| especials | ofensiu típic | 15326 | 11.82 | -7.62 | 0.849 | 60% | 89% | 20% | 7% |
| especials | agent + inferència | 15326 | 7.73 | +0.48 | 1.001 | 77% | 93% | 9% | 13% |

## Moviments amb potència o estadística especials

Abans del 19-12-2026 l'estimador els calculava com un atac normal del seu tipus (Body Press amb l'Atac, Knock Off sense el ×1,5, Last Respects a 50, Weather Ball Normal).

| Moviment | Cops | Error absolut mitjà abans | Error absolut mitjà ara | Biaix abans | Biaix ara | Encert de KO abans | Encert de KO ara |
|---|---|---|---|---|---|---|---|
| bodypress | 703 | 19.84 | 8.89 | +17.85 | +4.12 | 84% | 92% |
| foulplay | 316 | 14.58 | 12.68 | -5.48 | -9.54 | 86% | 89% |
| knockoff | 359 | 9.47 | 8.52 | +5.2 | -2.34 | 91% | 92% |
| lastrespects | 335 | 31.62 | 11.82 | +31.59 | +9.92 | 59% | 86% |
| weatherball | 172 | 35.14 | 12.82 | +34.91 | -5.28 | 61% | 90% |
