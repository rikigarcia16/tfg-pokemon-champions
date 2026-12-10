# Resum del dataset de torns

Generat 2026-12-10 12:44 amb `python -m aprenentatge.construir_dataset`. No conté noms de jugadors ni identificadors de partides.

| | Valor |
|---|---|
| Partides llegides | 26962 |
| Per regulació | M-B: 6765, M-C: 19575, M-D: 622 |
| Com acaben | normal: 21793, forfeit: 4608, timer: 347, not_started: 211, disconnect: 2, other: 1 |
| Mida d'equip | 3: 26549, 0: 211, 4: 130, 6: 61, 1: 11 |
| Incoherents (estat final ≠ resultat) | 6 |
| Avisos del parser | 0 |
| Partides aptes (3v3, amb guanyador, coherents) | 26546 |
| Aptes per partició | entrenament: 22998, validacio: 2931, prova: 617 |
| Torns aptes | 261454 |
| Torns per partició | entrenament: 225763, validacio: 29896, prova: 5795 |
| Mediana de torns per partida | 9 |
| Guanya p1 (aptes) | 49.4% |
| Tall de validació a M-C | 2026-11-29 12:17 |
| Comptes | 5723 |
| Comptes bot pel nom / pel ritme (≥12 partides en 1 h) / pel ritme sense nom | 43 / 99 / 80 |
| Partides amb algun bot | 20348 (M-B: 49.3%, M-C: 85.4%, M-D: 46.9%) |
| Conjunts revelats / espècies | 146064 / 312 |

Rànquing dels jugadors a les partides aptes (percentils 50 / 90 / 99):

- M-B: 1186 / 1369 / 1503
- M-C: 1209 / 1372 / 1482
- M-D: 1111 / 1292 / 1429
