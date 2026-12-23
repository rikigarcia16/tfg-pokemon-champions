# Banc de proves: banc_23-12

Generat amb `python -m agent.resum_banc`. Cada casella: victòries de l'agent / combats (taxa, IC 95% tornant a sortejar els equips: què es pot esperar amb uns altres equips).
Banc de 40 equips (teams/banc): 1.560 parells ordenats, 2 combats per parell contra «AgentHeuristic» i 1 contra cada bot. «AgentHeuristic» és l'agent heurístic del 18-12-2026 (no aprèn, vista prèvia i estimador d'abans). «HeuristicActual» és l'agent heurístic d'ara (1 combat per parell). Si no es diu el contrari, l'agent amb el model espera l'equilibri de Nash amb un 25% a l'atzar i té el marge a 4 punts. Els intervals surten de tornar a sortejar els equips, no els combats.
Diferència amb el control (control) contra l'agent heurístic: punts, parell d'equips a parell d'equips (IC 95%).

| Carpeta | Agent i opcions | Combats per parell | Aleatori | MaxPotencia | HeuristicPokeEnv | AgentHeuristic | HeuristicActual | Diferència amb el control |
|---|---|---|---|---|---|---|---|---|
| `heuristic` | Agent heurístic, versió actual (--agent heuristic) | 2 | – | – | – | 1551/3120 (49.7%, 47.7%–51.8%) | – | -2.6 (-5.6 a +0.8) |
| `control` | Control: agent amb el model tal com decidia el 20-12 (--profunditat 1 i sim_effects, effects_23_12, abilities_20_12, profile i forced_lookahead a 0) | 2 | – | – | – | 1631/3120 (52.3%, 49.7%–54.7%) | – | – |
| `torn` | Torn sencer i estimador corregit (sim_effects, effects_23_12 i abilities_20_12 a 1), un torn | 2 | – | – | – | 1773/3120 (56.8%, 53.9%–59.8%) | – | +4.6 (+1.3 a +8.3) |
| `un_torn` | El mateix + perfil de cada espècie (profile) i torn següent als canvis forçats (forced_lookahead): --profunditat 1 | 2 | – | – | – | 1836/3120 (58.8%, 56.0%–61.6%) | – | +6.6 (+3.3 a +9.8) |
| `dos_torns` | El mateix + dos torns: configuració per defecte des del 23-12 | 2 | – | – | – | 1926/3120 (61.7%, 58.8%–64.8%) | – | +9.5 (+5.8 a +13.4) |
| `un_torn_prev` | Com un_torn, amb el dany nou també a la vista prèvia (preview_20_12=1) | 2 | – | – | – | 1854/3120 (59.4%, 55.9%–62.7%) | – | +7.1 (+3.2 a +11.1) |
| `heuristic_bots` | Agent heurístic contra els bots | 1 | – | 1416/1560 (90.8%, 87.3%–93.9%) | 1227/1560 (78.7%, 74.1%–82.9%) | – | – | – |
| `control_bots` | Control contra els bots | 1 | – | 1423/1560 (91.2%, 87.3%–94.7%) | 1235/1560 (79.2%, 74.9%–83.3%) | – | – | – |
| `un_torn_bots` | un_torn contra els bots | 1 | – | 1456/1560 (93.3%, 90.4%–96.0%) | 1300/1560 (83.3%, 79.5%–86.9%) | – | – | – |
| `dos_torns_bots` | dos_torns contra els bots | 1 | – | 1458/1560 (93.5%, 90.9%–95.8%) | 1333/1560 (85.4%, 81.7%–88.6%) | – | – | – |
| `dos_torns_actual` | dos_torns contra l'agent heurístic d'ara | 1 | – | – | – | – | 931/1560 (59.7%, 55.7%–64.0%) | – |
| `control_actual` | Control contra l'agent heurístic d'ara | 1 | – | – | – | – | 805/1560 (51.6%, 48.4%–54.8%) | – |
