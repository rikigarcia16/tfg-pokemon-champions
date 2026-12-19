# Error de l'estimador de dany amb cops reals

Generat amb `python -m aprenentatge.validar_dany`: 6000 partides, 52434 cops que toquen.
Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.

| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |
|---|---|---|---|---|---|---|---|---|---|
| sense pantalles | agent | 32282 | 10.25 | +1.28 | 1.004 | 66% | 89% | 11% | 21% |
| sense pantalles | ofensiu típic | 32282 | 12.35 | -5.28 | 0.866 | 58% | 88% | 18% | 13% |
| amb pantalles | agent | 1558 | 7.35 | +0.38 | 0.986 | 76% | 92% | 14% | 21% |
| amb pantalles | ofensiu típic | 1558 | 9.27 | -4.75 | 0.842 | 69% | 91% | 24% | 13% |
| físics | agent | 17115 | 11.14 | +2.27 | 1.022 | 62% | 88% | 11% | 25% |
| físics | ofensiu típic | 17115 | 12.64 | -3.71 | 0.886 | 57% | 88% | 17% | 17% |
| especials | agent | 15167 | 9.25 | +0.15 | 0.989 | 70% | 91% | 11% | 16% |
| especials | ofensiu típic | 15167 | 12.02 | -7.05 | 0.853 | 60% | 89% | 20% | 9% |
