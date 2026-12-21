# Banc de proves: banc_20-12

Generat amb `python -m agent.resum_banc`. Cada casella: victòries de l'agent / combats (taxa, IC 95% de Wilson). Combats per parell × 90 parells d'equips = combats per rival.
Rival «AgentHeuristic»: l'agent heurístic del 18-12-2026 (no aprèn, vista prèvia i estimador d'abans). Si no es diu el contrari, l'agent amb el model (equilibri, marge 4). «Correccions del 20-12»: simulador fidel (moviments del primer torn, Sucker Punch, Focus Sash, Sturdy, Disguise, Intimidate, baies, Rocky Helmet), variació del dany i crítics, i habilitats i objectes a l'estimador. «Vista prèvia del 19-12»: la vista prèvia amb el dany del 19-12 (opció preview_20_12=0, la de per defecte). Les tres primeres files són amb el codi del 19-12.

| Carpeta | Agent i opcions | Combats per parell | Aleatori | MaxPotencia | HeuristicPokeEnv | AgentHeuristic |
|---|---|---|---|---|---|---|
| `valor_mega_2700` | Megaevolucionar de seguida (mega_now) | 30 | – | – | – | 1541/2700 (57.1%, 55.2%–58.9%) |
| `valor_forcats_2700` | Mirar un torn endavant als canvis forçats (forced_lookahead) | 30 | – | – | – | 1504/2700 (55.7%, 53.8%–57.6%) |
| `valor_mega_forcats_2700` | mega_now + forced_lookahead | 30 | – | – | – | 1501/2700 (55.6%, 53.7%–57.5%) |
| `valor_simulador_estimador_2700` | Correccions del 20-12, vista prèvia amb el dany nou | 30 | – | – | – | 1414/2700 (52.4%, 50.5%–54.2%) |
| `valor_forcats_regles_2700` | El mateix + regles als canvis forçats (forced_rules) | 30 | – | – | – | 1419/2700 (52.6%, 50.7%–54.4%) |
| `valor_sense_rolls_2700` | Correccions del 20-12 sense la variació del dany, vista prèvia amb el dany nou | 30 | – | – | – | 1404/2700 (52.0%, 50.1%–53.9%) |
| `valor_correccions_2700` | Correccions del 20-12, vista prèvia del 19-12 | 30 | – | – | – | 1531/2700 (56.7%, 54.8%–58.6%) |
| `valor_correccions_marge6_2700` | El mateix, marge 6 | 30 | – | – | – | 1545/2700 (57.2%, 55.3%–59.1%) |
| `valor_correccions_marge8_2700` | El mateix, marge 8 | 30 | – | – | – | 1561/2700 (57.8%, 55.9%–59.7%) |
| `valor_sense_objectes_2700` | El mateix, sense els objectes del rival no vistos (sim_items=0) | 30 | – | – | – | 1474/2700 (54.6%, 52.7%–56.5%) |
| `valor_sense_habilitats_2700` | Només el simulador del 20-12 (sense les habilitats a l'estimador) | 30 | – | – | – | 1539/2700 (57.0%, 55.1%–58.9%) |
| `valor_habilitats_2700` | Només l'estimador del 20-12 (habilitats i objectes), vista prèvia del 19-12 | 30 | – | – | – | 1534/2700 (56.8%, 54.9%–58.7%) |
| `valor_control_2700` | Control: codi del 20-12 amb les correccions desactivades (configuració per defecte) | 30 | – | – | – | 1612/2700 (59.7%, 57.8%–61.5%) |
| `valor_control_repeticio_2700` | Control, repetició | 30 | – | – | – | 1611/2700 (59.7%, 57.8%–61.5%) |
| `valor_control_bots` | Control (configuració per defecte) contra els bots, 1.080 combats per rival | 12 | 1024/1080 (94.8%, 93.3%–96.0%) | 991/1080 (91.8%, 90.0%–93.3%) | 871/1080 (80.6%, 78.2%–82.9%) | – |
| `valor_correccions_bots` | Correccions del 20-12, vista prèvia del 19-12, contra els bots | 12 | 1033/1080 (95.6%, 94.3%–96.7%) | 1002/1080 (92.8%, 91.1%–94.2%) | 851/1080 (78.8%, 76.3%–81.1%) | – |
| `heuristic_habilitats_2700` | Agent heurístic amb l'estimador del 20-12, vista prèvia del 19-12 | 30 | – | – | – | 1370/2700 (50.7%, 48.9%–52.6%) |
| `heuristic_habilitats_vista_nova_2700` | Agent heurístic amb l'estimador del 20-12, també a la vista prèvia | 30 | – | – | – | 1208/2700 (44.7%, 42.9%–46.6%) |
