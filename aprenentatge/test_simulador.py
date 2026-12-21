"""Proves del simulador d'un torn. Executar:  python -m unittest aprenentatge.test_simulador -v

Els estats es construeixen a mà amb les classes del lector (no cal cap repetició). Les proves
que fan servir el model de probabilitat de guanyar se salten si no s'ha entrenat
(python -m aprenentatge.entrenar_victoria).
"""

import unittest

import numpy as np

from aprenentatge.parser import Battle, Mon
from aprenentatge.simulador import (Action, clone, legal_actions, mega_form, option_values, resolve,
                                    solve_zero_sum, _outcomes, _p_survive, view)


def state(p1, p2, **extra):
    """p1, p2: llistes de (espècie, moviments). El primer de cada llista és l'actiu."""
    b = Battle()
    b.turn = 3
    for key, team in (("p1", p1), ("p2", p2)):
        side = b.sides[key]
        side.teamsize = len(team)
        side.preview = [sp for sp, _ in team]
        for sp, moves in team:
            side.mons.append(Mon(species=sp, preview_species=sp, moves=list(moves)))
        side.active = side.mons[0]
    for k, v in extra.items():
        setattr(b, k, v)
    return b


def expected(branches, fn):
    return sum(p * fn(st) for p, st in branches)


def move(m):
    return Action("move", m)


def switch(b, key, i):
    return Action("switch", "", target=b.sides[key].mons[i])


class Resolve(unittest.TestCase):
    def test_probabilities_sum_to_one(self):
        b = state([("Garchomp", ["earthquake", "focusblast"])], [("Gengar", ["thunderwave"])])
        b.sides["p1"].active.status = "par"
        br = resolve(b, move("focusblast"), move("thunderwave"))
        self.assertAlmostEqual(sum(p for p, _ in br), 1.0)
        self.assertGreater(len(br), 2)          # paràlisi i precisió fan branques

    def test_original_state_untouched(self):
        b = state([("Garchomp", ["earthquake"])], [("Rotom-Wash", ["thunderwave"])])
        resolve(b, move("earthquake"), move("thunderwave"))
        self.assertEqual(b.sides["p2"].active.hp, 1.0)
        self.assertEqual(b.sides["p1"].active.status, "")

    def test_immunity_and_status(self):
        b = state([("Garchomp", ["earthquake"])], [("Rotom-Wash", ["thunderwave"])])
        br = resolve(b, move("earthquake"), move("thunderwave"))
        # Thunder Wave no afecta un tipus Terra, i Rotom-Wash té Levitate
        self.assertEqual(expected(br, lambda s: s.sides["p1"].active.status == "par"), 0)
        self.assertEqual(expected(br, lambda s: s.sides["p2"].active.hp), 1.0)
        b = state([("Kangaskhan", ["earthquake"])], [("Gengar", ["thunderwave"])])
        br = resolve(b, move("earthquake"), move("thunderwave"))
        self.assertAlmostEqual(expected(br, lambda s: s.sides["p1"].active.status == "par"), 0.9)
        self.assertLess(expected(br, lambda s: s.sides["p2"].active.hp), 0.8)

    def test_protect_blocks(self):
        b = state([("Garchomp", ["earthquake"])], [("Kangaskhan", ["protect"])])
        br = resolve(b, move("earthquake"), move("protect"))
        self.assertEqual(expected(br, lambda s: s.sides["p2"].active.hp), 1.0)

    def test_consecutive_protect(self):
        b = state([("Garchomp", ["earthquake"])], [("Kangaskhan", ["protect"])])
        b.sides["p2"].last_move = "protect"
        br = resolve(b, move("earthquake"), move("protect"))
        self.assertAlmostEqual(sum(p for p, _ in br), 1.0)
        self.assertAlmostEqual(expected(br, lambda s: s.sides["p2"].active.hp == 1.0), 1 / 3)

    def test_switch_takes_the_hit_and_hazards(self):
        b = state([("Garchomp", ["earthquake"])], [("Gengar", ["thunderwave"]), ("Charizard", [])])
        b.sides["p2"].conditions["stealthrock"] = 1
        br = resolve(b, move("earthquake"), switch(b, "p2", 1))
        s = br[0][1]
        self.assertEqual(s.sides["p2"].active.species, "Charizard")
        self.assertAlmostEqual(s.sides["p2"].active.hp, 0.5)   # Stealth Rock ×4; Earthquake no l'afecta
        self.assertEqual(s.sides["p2"].mons[0].hp, 1.0)

    def test_boosts_and_heal(self):
        b = state([("Garchomp", ["swordsdance"])], [("Gengar", ["thunderwave"])])
        br = resolve(b, move("swordsdance"), move("thunderwave"))
        self.assertTrue(all(s.sides["p1"].boosts["atk"] == 2 for _, s in br))
        b.sides["p1"].active.hp = 0.3
        b.sides["p1"].active.moves = ["recover"]
        br = resolve(b, move("recover"), move("thunderwave"))
        self.assertAlmostEqual(br[0][1].sides["p1"].active.hp, 0.8)

    def test_attacks_lower_own_stats(self):
        b = state([("Garchomp", ["dracometeor", "closecombat"])], [("Kangaskhan", ["protect"])])
        br = resolve(b, move("dracometeor"), move("protect"))
        self.assertTrue(all(s.sides["p1"].boosts["spa"] == 0 for _, s in br))   # Protect: no hi ha atac
        b.sides["p2"].active.moves = ["swordsdance"]
        br = resolve(b, move("dracometeor"), move("swordsdance"))
        hit = [s for _, s in br if s.sides["p2"].active.hp < 1]
        self.assertTrue(hit and all(s.sides["p1"].boosts["spa"] == -2 for s in hit))
        br = resolve(b, move("closecombat"), move("swordsdance"))
        hit = [s for _, s in br if s.sides["p2"].active.hp < 1]
        self.assertTrue(hit and all(s.sides["p1"].boosts["def"] == -1 and s.sides["p1"].boosts["spd"] == -1
                                    for s in hit))

    def test_pivot_switches_to_best_matchup(self):
        # Meowscarada fa U-turn contra Heatran: entra Basculegion (aigua), no Mimikyu
        b = state([("Meowscarada", ["uturn"]), ("Mimikyu", ["playrough"]), ("Basculegion", ["wavecrash"])],
                  [("Heatran", ["flamethrower"])])
        br = resolve(b, move("uturn"), move("flamethrower"))
        hit = [s for _, s in br if s.sides["p2"].active.hp < 1]
        self.assertTrue(hit)
        for s in hit:
            self.assertEqual(s.sides["p1"].active.species, "Basculegion")
        # sense ningú al banc, es queda
        b = state([("Meowscarada", ["uturn"])], [("Heatran", ["flamethrower"])])
        br = resolve(b, move("uturn"), move("flamethrower"))
        self.assertTrue(all(s.sides["p1"].active.species == "Meowscarada" for _, s in br))

    def test_baton_pass_passes_boosts(self):
        b = state([("Hatterene", ["batonpass"]), ("Garchomp", ["earthquake"])], [("Kangaskhan", ["protect"])])
        b.sides["p1"].boosts["spa"] = 2
        br = resolve(b, move("batonpass"), move("protect"))
        for _, s in br:
            self.assertEqual(s.sides["p1"].active.species, "Garchomp")
            self.assertEqual(s.sides["p1"].boosts["spa"], 2)

    def test_priority_moves_first(self):
        # Garchomp a 1 PS: si Kangaskhan mou primer (Extreme Speed), Garchomp no ataca
        b = state([("Garchomp", ["earthquake"]), ("Charizard", [])], [("Kangaskhan", ["extremespeed"])])
        b.sides["p1"].active.hp = 0.01
        # habilitat i objecte coneguts: ni Rough Skin ni Rocky Helmet (Extreme Speed és de contacte)
        b.sides["p1"].active.ability, b.sides["p1"].active.item = "Sand Veil", "Leftovers"
        br = resolve(b, move("earthquake"), move("extremespeed"))
        self.assertTrue(all(s.sides["p2"].active.hp == 1.0 for _, s in br))
        self.assertTrue(all(s.sides["p1"].active.species == "Charizard" for _, s in br))

    def test_unrevealed_replacement_from_preview(self):
        b = state([("Garchomp", ["earthquake"])], [("Gengar", ["thunderwave"])])
        b.sides["p2"].teamsize = 2
        b.sides["p2"].preview = ["Gengar", "Kangaskhan"]
        b.sides["p2"].active.hp = 0.01
        br = resolve(b, move("earthquake"), move("thunderwave"))
        self.assertTrue(all(s.sides["p2"].active.species == "Kangaskhan" for _, s in br))

    def test_clone_is_independent(self):
        b = state([("Garchomp", ["earthquake"])], [("Gengar", [])])
        c = clone(b)
        c.sides["p1"].active.hp = 0.2
        c.sides["p1"].active.moves.append("x")
        c.sides["p1"].boosts["atk"] = 3
        self.assertEqual(b.sides["p1"].active.hp, 1.0)
        self.assertEqual(b.sides["p1"].active.moves, ["earthquake"])
        self.assertEqual(b.sides["p1"].boosts["atk"], 0)
        self.assertIs(c.sides["p1"].active, c.sides["p1"].mons[0])


class Actions(unittest.TestCase):
    def test_legal_actions_and_mega(self):
        b = state([("Garchomp", ["earthquake", "swordsdance"]), ("Gengar", [])], [("Kangaskhan", [])])
        acts = legal_actions(b, "p1")
        self.assertEqual([a.label for a in acts], ["earthquake", "swordsdance", "canvi a Gengar"])
        b.sides["p1"].active.item = "Garchompite"
        self.assertEqual(mega_form(b.sides["p1"].active, "Garchompite"), "Garchomp-Mega")
        self.assertIn("earthquake + mega", [a.label for a in legal_actions(b, "p1")])
        b.sides["p1"].mega_used = True
        self.assertNotIn("earthquake + mega", [a.label for a in legal_actions(b, "p1")])

    def test_usage_moves_for_opponent(self):
        from agent import rival
        if not rival.usage("gengar"):
            self.skipTest("cal la taula: python -m aprenentatge.us_rival")
        b = state([("Garchomp", ["earthquake"])], [("Gengar", ["thunderwave"])])
        labels = [a.label for a in legal_actions(b, "p2", hypothetical_stab="usage")]
        self.assertIn("thunderwave", labels)
        self.assertIn("shadowball", labels)                  # el més probable de la taula
        self.assertLessEqual(sum(not a.startswith("canvi") for a in labels), 4)
        b = state([("Garchomp", ["earthquake"])], [("Charizard", [])])
        self.assertIn("flamethrower + mega", [a.label for a in legal_actions(b, "p2", hypothetical_stab="usage")])

    def test_hypothetical_stab_for_opponent(self):
        b = state([("Garchomp", ["earthquake"])], [("Gengar", ["thunderwave"])])
        labels = [a.label for a in legal_actions(b, "p2", hypothetical_stab=True)]
        self.assertIn("atac Ghost (suposat)", labels)
        self.assertIn("atac Poison (suposat)", labels)

    def test_matches_dataset_actions(self):
        b = state([("Garchomp", ["earthquake"]), ("Charizard", [])], [("Gengar", [])])
        self.assertTrue(move("earthquake").matches("move:earthquake"))
        self.assertFalse(move("earthquake").matches("move:earthquake", mega=1))
        self.assertTrue(switch(b, "p1", 1).matches("switch:charizard"))


class ZeroSum(unittest.TestCase):
    def test_matching_pennies(self):
        p, v = solve_zero_sum(np.array([[100.0, 0.0], [0.0, 100.0]]))
        np.testing.assert_allclose(p, [0.5, 0.5], atol=1e-6)
        self.assertAlmostEqual(v, 50.0, places=4)

    def test_dominant_action(self):
        p, v = solve_zero_sum(np.array([[70.0, 60.0], [40.0, 50.0]]))
        np.testing.assert_allclose(p, [1.0, 0.0], atol=1e-6)
        self.assertAlmostEqual(v, 60.0, places=4)


class Values(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from aprenentatge.precisio import load_model
            cls.model = load_model()
        except Exception:  # noqa: BLE001
            raise unittest.SkipTest("cal entrenar el model: python -m aprenentatge.entrenar_victoria")

    def test_values_are_probabilities_and_sensible(self):
        # Garchomp contra Gengar a 20% (3 contra 3, com totes les dades): atacar val més que Swords Dance
        b = state([("Garchomp", ["earthquake", "swordsdance"]), ("Kangaskhan", []), ("Rotom-Wash", [])],
                  [("Gengar", ["shadowball"]), ("Charizard", []), ("Tyranitar", [])])
        b.sides["p2"].active.hp = 0.2
        ev = option_values(b, "p1", self.model)
        self.assertTrue(((ev.values >= 0) & (ev.values <= 100)).all())
        self.assertAlmostEqual(ev.opponent_mix.sum(), 1.0)
        labels = [a.label for a in ev.actions]
        self.assertGreater(ev.values[labels.index("earthquake")], ev.values[labels.index("swordsdance")])

    def test_symmetric_sides(self):
        b = state([("Garchomp", ["earthquake"]), ("Kangaskhan", []), ("Rotom-Wash", [])],
                  [("Gengar", ["shadowball"]), ("Charizard", []), ("Tyranitar", [])])
        # Sense l'atac STAB suposat del rival, els dos veuen el mateix joc: v1 + v2 = 100
        v1 = option_values(b, "p1", self.model, hypothetical_stab=False).game_value
        v2 = option_values(b, "p2", self.model, hypothetical_stab=False).game_value
        self.assertAlmostEqual(v1 + v2, 100, delta=0.01)
        # Amb l'atac suposat, cadascú és més pessimista (el rival té una opció més)
        self.assertLessEqual(option_values(b, "p1", self.model).game_value, v1 + 1e-6)
        self.assertLessEqual(option_values(b, "p2", self.model).game_value, v2 + 1e-6)

    def test_opponent_from_action_model(self):
        from aprenentatge.model_accio import MODELS
        if not (MODELS / "accio.json").exists():
            self.skipTest("cal python -m aprenentatge.model_accio entrenar")
        b = state([("Garchomp", ["earthquake", "swordsdance"]), ("Kangaskhan", []), ("Rotom-Wash", [])],
                  [("Gengar", ["shadowball", "sludgebomb"]), ("Charizard", []), ("Tyranitar", [])])
        ev = option_values(b, "p1", self.model, opponent="model")
        self.assertAlmostEqual(ev.opponent_mix.sum(), 1.0)
        self.assertTrue((ev.opponent_mix > 0).all())
        # Gengar sencer davant de Garchomp: és més probable que ataqui que no pas que canviï
        labels = [a.label for a in ev.opponent_actions]
        attack = sum(p for a, p in zip(labels, ev.opponent_mix) if not a.startswith("canvi"))
        self.assertGreater(attack, 0.5)

    def test_forced_switch_looks_ahead(self):
        # Primarina ha caigut davant Heatran. Mirant el torn següent, Garchomp (Earthquake ×4)
        # és molt millor que Mawile (Acer/Fada: Magma Storm i Earth Power li fan ×2).
        b = state([("Primarina", ["moonblast"]), ("Mawile", ["playrough", "suckerpunch"]),
                   ("Garchomp", ["earthquake", "scaleshot"])],
                  [("Heatran", ["magmastorm", "earthpower", "flashcannon"])])
        b.sides["p1"].active.hp, b.sides["p1"].active.fainted = 0.0, True
        mine = [switch(b, "p1", 1), switch(b, "p1", 2)]
        ev = option_values(b, "p1", self.model, mine=mine, forced=True, lookahead=True)
        self.assertEqual(ev.opponent_actions[0].kind, "pass")
        self.assertGreater(ev.values[1], ev.values[0] + 10)

    def test_two_turns(self):
        from aprenentatge.simulador import option_values_deep
        b = state([("Garchomp", ["earthquake", "swordsdance"]), ("Kangaskhan", []), ("Rotom-Wash", [])],
                  [("Gengar", ["shadowball"]), ("Charizard", []), ("Tyranitar", [])])
        one = option_values(b, "p1", self.model)
        last = len(one.actions) - 1
        ev = option_values_deep(b, "p1", self.model, top_mine=1, extra_rows=[last])
        self.assertTrue(((ev.values >= 0) & (ev.values <= 100)).all())
        self.assertEqual(sorted(ev.deep_rows), sorted({int(np.argmax(one.values)), last}))
        # les files que no es miren a dos torns es queden igual
        others = [i for i in range(len(one.actions)) if i not in ev.deep_rows]
        np.testing.assert_allclose(ev.values[others], one.values[others])


if __name__ == "__main__":
    unittest.main()


class FromReplay(unittest.TestCase):
    """L'estat de cada torn d'una repetició i el judici de les decisions (qualitat.py)."""

    @classmethod
    def setUpClass(cls):
        from aprenentatge.test_parser import Basic
        cls.log = Basic.LOG

    def test_turn_states_know_own_moves(self):
        from aprenentatge.qualitat import perspective, turn_states
        final, snaps = turn_states(self.log)
        self.assertEqual(len(snaps), len(final.rows))
        p1, p2 = perspective(snaps[0], "p1"), perspective(snaps[0], "p2")
        # Al torn 1, p1 ja sap que el seu Charizard porta Flare Blitz (el fa servir al torn 2),
        # però p2 encara no ho sap
        self.assertIn("flareblitz", p1.sides["p1"].active.moves)
        self.assertNotIn("flareblitz", p2.sides["p1"].active.moves)
        # p2 sap que el seu Metagross es megaevolucionarà; p1 no ho veu fins que passa
        self.assertEqual(mega_form(p2.sides["p2"].active), "Metagross-Mega")
        self.assertNotEqual(p1.sides["p2"].active.final_species, "Metagross-Mega")
        self.assertEqual(snaps[0].sides["p2"].active.hp, 1.0)    # còpia, no l'estat final

    def test_evaluate_game(self):
        try:
            from aprenentatge.precisio import load_model
            model = load_model()
        except Exception:  # noqa: BLE001
            self.skipTest("cal entrenar el model")
        from aprenentatge.qualitat import evaluate_game
        d = evaluate_game("prova", self.log, model)
        self.assertTrue(d)
        for x in d:
            self.assertGreaterEqual(x["valor_millor"], x["valor_triada"])
            self.assertTrue(0 <= x["precisio"] <= 100)
        self.assertIn("swordsdance", {x["triada"] for x in d if x["torn"] == 1 and x["costat"] == "p1"})


class SlowStart(unittest.TestCase):
    """El lector segueix Slow Start (|-start| i |-end|) i el simulador en fa servir l'efecte."""

    def test_lector_i_vista(self):
        from aprenentatge.simulador import _switch, view
        b = Battle()
        for line in ("|player|p1|a|", "|player|p2|b|", "|poke|p1|Regigigas, L50|", "|poke|p1|Regice, L50|",
                     "|poke|p2|Garchomp, L50|", "|start", "|switch|p1a: Regigigas|Regigigas, L50|100/100",
                     "|switch|p2a: Garchomp|Garchomp, L50|100/100", "|-start|p1a: Regigigas|ability: Slow Start",
                     "|turn|1"):
            b.feed(line)
        side = b.sides["p1"]
        self.assertIn("slowstart", side.volatiles)
        self.assertTrue(view(b, "p1", side.active).slow_start)
        b.feed("|-end|p1a: Regigigas|Slow Start")
        self.assertFalse(view(b, "p1", side.active).slow_start)
        # torna a començar quan entra (també al simulador)
        regice, gigas = Mon(species="Regice", preview_species="Regice"), side.active
        side.mons.append(regice)
        _switch(b, "p1", regice)
        self.assertNotIn("slowstart", side.volatiles)
        _switch(b, "p1", gigas)
        self.assertIn("slowstart", side.volatiles)


class Fidelitat(unittest.TestCase):
    """Correccions del simulador del 20-12-2026 (SIM_OPTIONS["fidel"] i ["rolls"])."""

    @staticmethod
    def known(mon, ability, item):
        mon.ability, mon.item = ability, item
        return mon

    def test_fake_out_nomes_el_primer_torn_i_fa_retrocedir(self):
        b = state([("Incineroar", ["fakeout"])], [("Garchomp", ["earthquake"])])
        self.known(b.sides["p1"].active, "Blaze", "Leftovers")
        self.known(b.sides["p2"].active, "Sand Veil", "Leftovers")
        br = resolve(b, move("fakeout"), move("earthquake"))
        self.assertTrue(all(s.sides["p1"].active.hp == 1.0 for _, s in br))     # Garchomp no s'ha mogut
        self.assertTrue(all(s.sides["p2"].active.hp < 1.0 for _, s in br))
        b.sides["p1"].moves_this_entry = ["fakeout"]                             # ja s'havia mogut
        br = resolve(b, move("fakeout"), move("earthquake"))
        self.assertTrue(all(s.sides["p1"].active.hp < 1.0 for _, s in br))
        self.assertAlmostEqual(expected(br, lambda s: s.sides["p2"].active.hp), 1.0, places=6)

    def test_sucker_punch_falla_si_el_rival_no_ataca(self):
        b = state([("Kingambit", ["suckerpunch"])], [("Garchomp", ["swordsdance", "earthquake"])])
        self.known(b.sides["p2"].active, "Sand Veil", "Leftovers")
        br = resolve(b, move("suckerpunch"), move("swordsdance"))
        self.assertTrue(all(s.sides["p2"].active.hp == 1.0 for _, s in br))
        br = resolve(b, move("suckerpunch"), move("earthquake"))
        self.assertTrue(all(s.sides["p2"].active.hp < 1.0 for _, s in br))

    def test_focus_sash_i_atacs_de_diversos_cops(self):
        b = state([("Garchomp", ["earthquake"])], [("Heatran", ["protect"])])
        self.known(b.sides["p2"].active, "Flash Fire", "Focus Sash")
        br = resolve(b, move("earthquake"), move("swordsdance"))
        for _, s in br:
            heatran = s.sides["p2"].active
            self.assertFalse(heatran.fainted)
            self.assertTrue(heatran.item_lost)
        mon = b.sides["p2"].active
        v = view(b, "p2", mon)
        self.assertEqual(_p_survive(mon, v, {"multihit": [2, 5]}, False), 0.0)
        self.assertEqual(_p_survive(mon, v, {"multihit": None}, False), 1.0)

    def test_objectes_del_rival_no_vistos(self):
        from aprenentatge import simulador as sim
        b = state([("Garchomp", ["earthquake"])], [("Baxcalibur", ["iceshard"])])
        mon = b.sides["p2"].active
        mon.ability = "Thermal Exchange"                 # l'objecte no s'ha vist
        v = view(b, "p2", mon)
        self.assertTrue(v.is_opponent)
        self.assertGreater(_p_survive(mon, v, {"multihit": None}, False), 0.1)   # Focus Sash probable
        sim.SIM_OPTIONS["objectes"] = False
        try:
            self.assertEqual(_p_survive(mon, v, {"multihit": None}, False), 0.0)
            mon.item = "Focus Sash"                      # si se sap, sí que compta
            self.assertEqual(_p_survive(mon, view(b, "p2", mon), {"multihit": None}, False), 1.0)
        finally:
            sim.SIM_OPTIONS["objectes"] = True

    def test_disguise_para_el_primer_cop(self):
        b = state([("Garchomp", ["earthquake"])], [("Mimikyu", ["swordsdance"])])
        br = resolve(b, move("earthquake"), move("swordsdance"))
        for _, s in br:
            self.assertEqual(s.sides["p2"].active.species, "Mimikyu-Busted")
            self.assertAlmostEqual(s.sides["p2"].active.hp, 7 / 8)

    def test_intimidate_en_entrar(self):
        b = state([("Garchomp", ["earthquake"]), ("Salamence", [])], [("Garchomp", ["protect"])])
        self.known(b.sides["p1"].mons[1], "Intimidate", "Leftovers")
        br = resolve(b, switch(b, "p1", 1), move("protect"))
        self.assertTrue(all(s.sides["p2"].boosts["atk"] == -1 for _, s in br))
        b = state([("Garchomp", ["earthquake"]), ("Salamence", [])], [("Metagross", ["protect"])])
        self.known(b.sides["p1"].mons[1], "Intimidate", "Leftovers")
        self.known(b.sides["p2"].active, "Clear Body", "Leftovers")
        br = resolve(b, switch(b, "p1", 1), move("protect"))
        self.assertTrue(all(s.sides["p2"].boosts["atk"] == 0 for _, s in br))

    def test_rocky_helmet_amb_contacte(self):
        b = state([("Garchomp", ["dragonclaw"])], [("Hippowdon", ["slackoff"])])
        self.known(b.sides["p1"].active, "Sand Veil", "Leftovers")
        self.known(b.sides["p2"].active, "Sand Force", "Rocky Helmet")
        b.sides["p1"].active.hp = 0.5
        br = resolve(b, move("dragonclaw"), move("slackoff"), residual=False)
        self.assertTrue(all(abs(s.sides["p1"].active.hp - (0.5 - 1 / 6)) < 1e-9 for _, s in br))

    def test_variacio_del_dany_i_critics(self):
        two = _outcomes(0.5, 0.5)                      # pot debilitar o no: dues branques
        self.assertEqual(len(two), 2)
        self.assertAlmostEqual(sum(p for p, _ in two), 1.0)
        self.assertEqual(two[0][1], 0.5)
        (p, d), = _outcomes(0.2, 1.0)                  # no pot debilitar ni amb un crític
        self.assertEqual(p, 1.0)
        self.assertAlmostEqual(d, 0.2 * (1 + 0.5 / 24))  # els crítics hi sumen de mitjana
        self.assertEqual(_outcomes(2.0, 0.5), [(1.0, 0.5)])

    def test_habilitat_de_la_mega(self):
        b = state([("Mawile", ["playrough"])], [("Garchomp", ["protect"])])
        self.known(b.sides["p1"].active, "Intimidate", "Mawilite")
        br = resolve(b, Action("move", "playrough", mega=True), move("protect"))
        for _, s in br:
            mon = s.sides["p1"].active
            self.assertEqual(mon.species, "Mawile-Mega")
            self.assertEqual(view(s, "p1", mon).ability, "hugepower")


class Pantalles(unittest.TestCase):
    def test_reflect_divideix_el_dany_una_sola_vegada(self):
        # Dragon Claw contra Heatran (poc eficaç): no debilita, i amb Reflect fa la meitat
        b = state([("Garchomp", ["dragonclaw"])], [("Heatran", ["protect"])])
        b.sides["p1"].active.ability, b.sides["p1"].active.item = "Sand Veil", "Leftovers"
        b.sides["p2"].active.ability, b.sides["p2"].active.item = "Flash Fire", "Leftovers"
        lost = lambda s: 1 - s.sides["p2"].active.hp      # noqa: E731
        sense = expected(resolve(b, move("dragonclaw"), move("swordsdance"), residual=False), lost)
        b.sides["p2"].conditions["reflect"] = 1
        amb = expected(resolve(b, move("dragonclaw"), move("swordsdance"), residual=False), lost)
        self.assertGreater(sense, 0.05)
        self.assertAlmostEqual(amb / sense, 0.5, delta=0.03)
        from aprenentatge import simulador as sim     # com fins al 20-12: per quatre
        saved = dict(sim.SIM_OPTIONS)
        sim.SIM_OPTIONS.update({"fidel": False, "pantalles_un_cop": False})
        try:
            twice = expected(resolve(b, move("dragonclaw"), move("swordsdance"), residual=False), lost)
        finally:
            sim.SIM_OPTIONS.clear()
            sim.SIM_OPTIONS.update(saved)
        b.sides["p2"].conditions.pop("reflect")
        self.assertAlmostEqual(twice / sense, 0.25, delta=0.03)
