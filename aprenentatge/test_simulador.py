"""Proves del simulador d'un torn. Executar:  python -m unittest aprenentatge.test_simulador -v

Els estats es construeixen a mà amb les classes del lector (no cal cap repetició). Les proves
que fan servir el model de probabilitat de guanyar se salten si no s'ha entrenat
(python -m aprenentatge.entrenar_victoria).
"""

import unittest

import numpy as np

from aprenentatge.parser import Battle, Mon
from aprenentatge.simulador import (DEEP_WEIGHT, SIM_OPTIONS, Action, cell_value, clone, continuation_values, deepen,
                                    entry_values, final_states, legal_actions, mega_form, next_turn, option_values,
                                    resolve, settle, solve_zero_sum, _outcomes, _p_survive, view)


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


class SensePerfil(unittest.TestCase):
    """La mecànica del torn, sense el que sol portar cada espècie: la taula canvia amb les dades."""

    def setUp(self):
        SIM_OPTIONS["perfil"] = False

    def tearDown(self):
        SIM_OPTIONS["perfil"] = True


class Resolve(SensePerfil):
    def test_probabilities_sum_to_one(self):
        b = state([("Garchomp", ["earthquake", "focusblast"])], [("Kangaskhan", ["thunderwave"])])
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
        b.sides["p2"].last_move, b.sides["p2"].repeticions = "protect", 1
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


class Actions(SensePerfil):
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

    def test_struggle_nomes_si_se_li_coneixen_tots_els_moviments(self):
        """Un Zangoose del qual només s'ha vist Fake Out (ja no el pot fer) té altres moviments, encara
        que no se sàpiguen: un atac suposat, no Struggle. Amb els quatre coneguts i cap de possible, sí."""
        b = state([("Garchomp", ["earthquake"])], [("Zangoose", ["fakeout"])])
        b.sides["p2"].moves_this_entry = ["fakeout"]
        labels = [a.label for a in legal_actions(b, "p2", hypothetical_stab="usage")]
        self.assertNotIn("struggle", labels)
        self.assertIn("atac Normal (suposat)", labels)
        b = state([("Garchomp", ["earthquake"])], [("Blissey", ["softboiled", "toxic", "protect", "calmmind"])])
        b.sides["p2"].volatiles = {"taunt"}
        self.assertEqual([a.label for a in legal_actions(b, "p2")], ["struggle"])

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


class Values(SensePerfil):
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

    def test_qui_entra_despres_d_un_ko(self):
        """entry_values: cada Pokémon que pot entrar val el que val el torn següent amb ell al camp."""
        b = state([("Primarina", ["moonblast"]), ("Mawile", ["playrough", "suckerpunch"]),
                   ("Garchomp", ["earthquake", "scaleshot"])],
                  [("Heatran", ["magmastorm", "earthpower", "flashcannon"])])
        b.sides["p1"].active.hp, b.sides["p1"].active.fainted = 0.0, True
        ev = entry_values(b, "p1", self.model)
        self.assertTrue(ev.entry)
        self.assertEqual([a.target.species for a in ev.actions], ["Mawile", "Garchomp"])
        self.assertEqual(ev.best(), 1)
        self.assertGreater(ev.values[1], ev.values[0] + 10)
        for i, value in enumerate(ev.values):
            (_, st), = final_states(ev, i, "p1")
            nxt = deepen(next_turn(st, "p1", self.model), "p1", self.model)
            self.assertAlmostEqual(float(nxt.values[nxt.best()]), float(value), places=4)
        # Les opcions d'un torn normal no són una entrada
        self.assertFalse(self._two_turns().entry)

    def _two_turns(self):
        b = state([("Garchomp", ["earthquake", "swordsdance"]), ("Kangaskhan", []), ("Rotom-Wash", [])],
                  [("Gengar", ["shadowball"]), ("Charizard", []), ("Tyranitar", [])])
        return option_values(b, "p1", self.model)

    def test_two_turns(self):
        one = self._two_turns()
        worst = int(np.argmin(one.values))
        ev = deepen(one, "p1", self.model, extra_rows=[worst], margin=0.0)
        self.assertEqual(ev.deep_rows, sorted({int(np.argmax(one.values)), worst}))
        self.assertIn(ev.best(), ev.deep_rows)               # només es comparen les que s'han mirat
        self.assertTrue(((ev.values >= 0) & (ev.values <= 100)).all())
        # Sense marge per a cap altra opció no hi ha res a comparar: es queda com estava
        self.assertIs(deepen(one, "p1", self.model, margin=0.0), one)

    def test_two_turns_looks_at_every_state(self):
        """Mirant-ho tot, cada estat val la mitjana del que diu el model i del que val el torn següent."""
        one = self._two_turns()
        ahead = continuation_values([c[3] for c in one.cells], "p1", self.model)
        for second in (DEEP_WEIGHT, 1.0):
            ev = deepen(one, "p1", self.model, margin=100.0, cover=1.0, second=second)
            self.assertEqual(ev.deep_rows, list(range(len(one.actions))))
            win = np.where(np.isnan(ahead), one.win, (1 - second) * one.win + second * ahead)
            np.testing.assert_allclose(ev.values, settle(one.cells, win, "p1", one.matrix.shape, one.opponent_mix)
                                       @ one.opponent_mix, atol=1e-6)
        # next_turn fa la mateixa avaluació d'un d'aquests estats
        nxt = next_turn(one.cells[0][3], "p1", self.model)
        self.assertAlmostEqual(float(nxt.values.max()), float(ahead[0]), places=6)

    def test_cell_value(self):
        """El valor amb la jugada real del rival es mira del tot, encara que pesés poc a la cerca."""
        one = self._two_turns()
        few = deepen(one, "p1", self.model, margin=100.0, cover=0.01)
        every = deepen(one, "p1", self.model, margin=100.0, cover=1.0)
        for i, j in ((0, 0), (1, len(one.opponent_actions) - 1)):
            self.assertAlmostEqual(cell_value(few, i, j, "p1", self.model), float(every.matrix[i, j]), places=6)
        self.assertEqual(cell_value(one, 0, 0, "p1", self.model), float(one.matrix[0, 0]))    # un sol torn

    def test_final_states(self):
        """Els estats finals d'una opció sumen el seu valor: són els que fa servir l'explicació."""
        one = self._two_turns()
        win = {id(c[3]): w for c, w in zip(one.cells, one.win)}
        for i, value in enumerate(one.values):
            ends = final_states(one, i, "p1")
            self.assertAlmostEqual(sum(p for p, _ in ends), 1.0, places=6)
            self.assertAlmostEqual(sum(p * win[id(st)] for p, st in ends), value, places=3)


class QuiEntra(unittest.TestCase):
    """settle(): qui fa entrar un Pokémon tria el que més li convé, i només amb el que sap."""

    def _cells(self, *cells):
        from types import SimpleNamespace
        return [(i, j, p, SimpleNamespace(tries=t)) for i, j, p, t in cells]

    def test_es_tria_sabent_que_ha_passat(self):
        # Un KO (la meitat de les vegades) i dos Pokémon per entrar: a cada casella, el millor
        cells = self._cells((0, 0, 0.5, ()), (0, 0, 0.5, ((1, "p1", 0, True),)), (0, 0, 0.5, ((1, "p1", 1, True),)))
        kept = []
        W = settle(cells, np.array([80.0, 30.0, 60.0]), "p1", (1, 1), None, kept)
        self.assertAlmostEqual(W[0, 0], 0.5 * 80 + 0.5 * 60)
        self.assertEqual(sorted(kept), [0, 2])
        # Si qui tria és el rival, agafa el que més li convé a ell
        cells = self._cells((0, 0, 0.5, ()), (0, 0, 0.5, ((1, "p2", 0, True),)), (0, 0, 0.5, ((1, "p2", 1, True),)))
        self.assertAlmostEqual(settle(cells, np.array([80.0, 30.0, 60.0]), "p1", (1, 1))[0, 0], 55.0)

    def test_a_cegues_es_tria_una_sola_vegada(self):
        # U-turn abans que es mogui el rival: el Pokémon que entra és el mateix faci el que faci ell
        cells = self._cells((0, 0, 1.0, ((1, "p1", 0, False),)), (0, 0, 1.0, ((1, "p1", 1, False),)),
                            (0, 1, 1.0, ((2, "p1", 0, False),)), (0, 1, 1.0, ((2, "p1", 1, False),)))
        win = np.array([90.0, 50.0, 10.0, 40.0])
        np.testing.assert_allclose(settle(cells, win, "p1", (1, 2), np.array([0.5, 0.5]))[0], [90.0, 10.0])
        np.testing.assert_allclose(settle(cells, win, "p1", (1, 2), np.array([0.2, 0.8]))[0], [50.0, 40.0])


class PerfilAlSimulador(unittest.TestCase):
    """L'ordre i el dany quan no se sap què porta el rival (agent/perfil.py)."""

    def setUp(self):
        from agent import dex, perfil
        self.perfil = perfil
        perfil.use({"especies": {"garchomp": {"habilitats": {"roughskin": 1.0}, "atac": {}, "defensa": {},
                                              "velocitat": [0.6, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0]}}})
        self.b = state([("Garchomp", ["earthquake"])], [("Heatran", ["flashcannon"])])
        # El Heatran, amb el conjunt sencer: 32 punts de velocitat i res més (129)
        self.b.sides["p2"].stats = {"Heatran": dex.set_stats("Heatran", {"spe": 32}, "Serious")}

    def tearDown(self):
        self.perfil.use("producte")

    def test_dos_ordres_si_no_se_sap_la_velocitat(self):
        # Garchomp va a 169 (60%) o a 122 (40%): l'Earthquake debilita el Heatran abans que ataqui, o no
        br = resolve(self.b, move("earthquake"), move("flashcannon"))
        self.assertAlmostEqual(sum(p for p, _ in br), 1.0, places=2)
        untouched = sum(p for p, s in br if s.sides["p1"].active.hp == 1.0)
        self.assertAlmostEqual(untouched, 0.6, delta=0.05)

    def test_un_sol_ordre_si_se_sap(self):
        from agent import dex
        self.b.sides["p1"].stats = {"Garchomp": dex.set_stats("Garchomp", {"spe": 32, "atk": 32}, "Jolly")}
        br = resolve(self.b, move("earthquake"), move("flashcannon"))
        self.assertEqual({s.sides["p1"].active.hp for _, s in br}, {1.0})
        v = view(self.b, "p1", self.b.sides["p1"].active)
        self.assertIsNone(v.speeds)                       # amb el conjunt sencer, el perfil no hi pinta res
        self.assertEqual(v.off_mult, (1.0, 1.0))

    def test_el_dany_es_menys_segur_si_no_se_sap_que_porta(self):
        """El Heatran té un 20% més de PS que el dany previst: si se sap tot, cap tirada el
        debilita; si no, potser l'altre porta més Atac del que sol portar."""
        from agent import dex
        from agent.estimator import damage_fraction

        def ko():
            foe = self.b.sides["p2"].active
            foe.hp = 1.0
            views = [view(self.b, k, self.b.sides[k].active) for k in ("p1", "p2")]
            foe.hp = 1.2 * damage_fraction(*views, "dragonclaw", {})
            return sum(p for p, s in resolve(self.b, move("dragonclaw"), move("willowisp"))
                       if s.sides["p2"].active.fainted)
        self.assertGreater(ko(), 0.05)
        self.b.sides["p1"].stats = {"Garchomp": dex.set_stats("Garchomp", {"spe": 32, "atk": 32}, "Jolly")}
        self.assertLess(ko(), 0.05)                      # només amb un cop crític


class SlowStart(SensePerfil):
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


class Fidelitat(SensePerfil):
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
            self.assertEqual(s.sides["p2"].active.hp, 0.87)      # 7/8, com ho ensenya Showdown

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
        self.assertTrue(all(abs(s.sides["p1"].active.hp - (0.5 - 1 / 6)) < 0.011 for _, s in br))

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


class Pantalles(SensePerfil):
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
        crit = 1 / 24                    # els crítics fan 1,5 vegades el dany i no fan cas de Reflect
        ratio = ((1 - crit) * 0.5 + crit * 1.5) / (1 - crit + crit * 1.5)
        self.assertAlmostEqual(amb, sense * ratio, delta=0.011)      # els PS s'arrodoneixen a l'1%
        from aprenentatge import simulador as sim     # com fins al 20-12: per quatre
        saved = dict(sim.SIM_OPTIONS)
        sim.SIM_OPTIONS.update({"efectes": False, "fidel": False, "pantalles_un_cop": False})
        try:
            twice = expected(resolve(b, move("dragonclaw"), move("swordsdance"), residual=False), lost)
        finally:
            sim.SIM_OPTIONS.clear()
            sim.SIM_OPTIONS.update(saved)
        b.sides["p2"].conditions.pop("reflect")
        self.assertAlmostEqual(twice / sense, 0.25, delta=0.03)


if __name__ == "__main__":
    unittest.main()
