# Agent amb el model: variants

Banc de proves de 10 equips del metajoc (`python -m agent.banc`), 540 combats per variant i rival
(6 per parell d'equips). Taxa de victòries de l'agent amb el model i IC del 95% de Wilson.
Marge: l'agent fa el que diuen les regles de l'heurístic tret que el model vegi una opció que
valgui almenys aquests punts de Win% més (0 = sempre l'opció de més valor). Rival esperat:
l'equilibri de Nash (barrejat amb un 25% a l'atzar) o el model d'acció (`aprenentatge/model_accio.py`).

## Contra l'agent heurístic

Referència: l'agent heurístic contra si mateix, 49.4% (45%–54%).

| Rival esperat | Marge 0 | Marge 2 | Marge 4 | Marge 8 | Marge 15 |
|---|---|---|---|---|---|
| Equilibri de Nash | 51.3% (47%–55%) | – | 55.7% (52%–60%) | 54.3% (50%–58%) | 54.1% (50%–58%) |
| Model d'acció | 52.8% (49%–57%) | 53.1% (49%–57%) | 55.6% (51%–60%) | 55.6% (51%–60%) | 54.1% (50%–58%) |

## Contra tots els rivals

| Agent | Aleatori | MaxPotencia | HeuristicPokeEnv | AgentHeuristic |
|---|---|---|---|---|
| Agent heurístic (`results/banc_heuristic`) | 95.2% (93%–97%) | 93.3% (91%–95%) | 81.7% (78%–85%) | 49.4% (45%–54%) |
| **Nash, marge 4 (per defecte)** | 97.0% (95%–98%) | 90.2% (87%–92%) | 81.3% (78%–84%) | 55.7% (52%–60%) |
| Nash, marge 15 | – | 90.7% (88%–93%) | 78.7% (75%–82%) | 54.1% (50%–58%) |
| Model d'acció, marge 4 | 94.8% (93%–96%) | 86.7% (84%–89%) | 73.9% (70%–77%) | 55.6% (51%–60%) |
| Model d'acció, marge 8 | – | 89.1% (86%–91%) | 77.6% (74%–81%) | 55.6% (51%–60%) |
| Model d'acció, marge 15 | – | 89.8% (87%–92%) | 79.3% (76%–82%) | 54.1% (50%–58%) |
| Versió del 17-12 (Nash, marge 15, sense pantalles, atac STAB suposat) | 96.3% (94%–98%) | 89.8% (87%–92%) | 79.3% (76%–82%) | 53.1% (49%–57%) |

Carpetes: `nash_margeN` i `model_margeN` (contra l'agent heurístic), `pokeenv_*` (contra els dos bots
de poke-env i, per a la versió per defecte, contra l'aleatori), `model_marge4_tots` (els quatre rivals; era
la configuració per defecte durant unes hores el 18-12) i `versio_17-12`.
Vegeu notes/2026-12-18_banc_dany_rival.txt.
