# Banc de proves: banc_19-12

Generat amb `python -m agent.resum_banc`. Cada casella: victòries de l'agent / combats (taxa, IC 95% de Wilson). Combats per parell × 90 parells d'equips = combats per rival.
Rival «AgentHeuristic»: l'agent heurístic del 18-12-2026 (no aprèn, vista prèvia i estimador d'abans), excepte a `valor_corregit_rival_nou_2700`. Les files amb «+» afegeixen la correcció a la fila anterior del mateix agent.

| Carpeta | Agent i opcions | Combats per parell | Aleatori | MaxPotencia | HeuristicPokeEnv | AgentHeuristic |
|---|---|---|---|---|---|---|
| `heuristic_sense_aprendre_2700` | Agent heurístic del 18-12 (mirall: ha de donar ~50%) | 30 | – | – | 2131/2700 (78.9%, 77.3%–80.4%) | 1343/2700 (49.7%, 47.9%–51.6%) |
| `heuristic_aprenent_540` | Agent heurístic aprenent el dany del rival | 6 | 516/540 (95.6%, 93.5%–97.0%) | 496/540 (91.9%, 89.2%–93.9%) | 419/540 (77.6%, 73.9%–80.9%) | 279/540 (51.7%, 47.5%–55.9%) |
| `heuristic_aprenent_2700` | Agent heurístic aprenent el dany del rival | 30 | – | – | 2083/2700 (77.1%, 75.5%–78.7%) | 1366/2700 (50.6%, 48.7%–52.5%) |
| `heuristic_corregit_2700` | + els cinc moviments especials a l'estimador | 30 | – | 2515/2700 (93.1%, 92.1%–94.0%) | 2120/2700 (78.5%, 76.9%–80.0%) | – |
| `heuristic_velocitat_2700` | + velocitat apresa, Tailwind, Trick Room i habilitats de temps | 30 | – | 2528/2700 (93.6%, 92.6%–94.5%) | 2155/2700 (79.8%, 78.3%–81.3%) | 1384/2700 (51.3%, 49.4%–53.1%) |
| `heuristic_prioritat_2700` | + atacs amb prioritat del rival | 30 | – | 2524/2700 (93.5%, 92.5%–94.4%) | 2163/2700 (80.1%, 78.6%–81.6%) | 1362/2700 (50.4%, 48.6%–52.3%) |
| `heuristic_final_2700` | + Slow Start (versió final) | 30 | – | 2543/2700 (94.2%, 93.2%–95.0%) | 2133/2700 (79.0%, 77.4%–80.5%) | 1401/2700 (51.9%, 50.0%–53.8%) |
| `valor_sense_aprendre_2700` | Agent amb el model del 18-12 (equilibri, marge 4) | 30 | – | – | – | 1517/2700 (56.2%, 54.3%–58.0%) |
| `valor_aprenent_540` | Agent amb el model aprenent el dany del rival | 6 | – | – | – | 296/540 (54.8%, 50.6%–59.0%) |
| `valor_aprenent_2700` | Agent amb el model aprenent el dany del rival | 30 | – | – | – | 1518/2700 (56.2%, 54.3%–58.1%) |
| `valor_aprenent_pe_540` | Agent amb el model aprenent el dany del rival | 6 | 515/540 (95.4%, 93.3%–96.8%) | 500/540 (92.6%, 90.1%–94.5%) | 426/540 (78.9%, 75.2%–82.1%) | – |
| `valor_corregit_rival_nou_2700` | + moviments especials, baixades pròpies i U-turn (rival AgentHeuristic amb l'estimador nou, no el del 18-12) | 30 | – | – | – | 1427/2700 (52.9%, 51.0%–54.7%) |
| `valor_velocitat_2700` | + moviments especials, baixades pròpies, U-turn i velocitat apresa | 30 | – | – | – | 1460/2700 (54.1%, 52.2%–55.9%) |
| `valor_prioritat_2700` | + atacs amb prioritat del rival | 30 | – | – | – | 1470/2700 (54.4%, 52.6%–56.3%) |
| `valor_final_2700` | + Slow Start (versió final) | 30 | – | – | – | 1575/2700 (58.3%, 56.5%–60.2%) |
| `valor_final_bots` | Versió final contra els altres rivals (1.080 combats per rival) | 12 | 1025/1080 (94.9%, 93.4%–96.1%) | 1000/1080 (92.6%, 90.9%–94.0%) | 862/1080 (79.8%, 77.3%–82.1%) | – |
| `valor_sense_baixades_2700` | Versió final sense Slow Start i sense les baixades pròpies al simulador | 30 | – | – | – | 1425/2700 (52.8%, 50.9%–54.7%) |
| `valor_sense_uturn_2700` | Versió final sense Slow Start i sense U-turn al simulador | 30 | – | – | – | 1479/2700 (54.8%, 52.9%–56.6%) |
| `valor_replica_18-12_2700` | Control: el codi nou configurat com el del 18-12 (classic=1, sense velocitat apresa, baixades pròpies ni U-turn) | 30 | – | – | – | 1493/2700 (55.3%, 53.4%–57.2%) |
| `valor_dos_torns_540` | Agent amb el model, dos torns | 6 | – | – | – | 284/540 (52.6%, 48.4%–56.8%) |
| `vista_previa_duel_b05` | Agent heurístic, vista prèvia per trios (duel, β = 0,5) | 30 | – | – | – | 1288/2700 (47.7%, 45.8%–49.6%) |
| `vista_previa_dany_b05` | Agent heurístic, vista prèvia per trios (dany, β = 0,5) | 30 | – | – | – | 1260/2700 (46.7%, 44.8%–48.6%) |
| `vista_previa_duel_b1` | Agent heurístic, vista prèvia per trios (duel, β = 1) | 30 | – | – | – | 1158/2700 (42.9%, 41.0%–44.8%) |
| `vista_previa_duel_b0` | Agent heurístic, vista prèvia per trios (duel, β = 0) | 30 | – | – | – | 1319/2700 (48.9%, 47.0%–50.7%) |
| `vista_previa_duel_b05_sensepriors` | Agent heurístic, vista prèvia per trios (duel, β = 0,5, sense la taula) | 30 | – | – | – | 1298/2700 (48.1%, 46.2%–50.0%) |
