"""Proves del judici de les decisions. Executar:  python -m unittest aprenentatge.test_qualitat -v

Els logs són els sintètics de test_parser (no cal cap repetició descarregada). Les proves que fan
servir el model de probabilitat de guanyar se salten si no s'ha entrenat
(python -m aprenentatge.entrenar_victoria).
"""

import math
import unittest

import numpy as np
import pandas as pd

from aprenentatge import test_parser
from aprenentatge.parser import Battle, Mon
from aprenentatge.precisio import move_accuracy
from aprenentatge.qualitat import (ATTACK_TRUST, ENTRY_TRUST, LOSS_TRUST, OPTIMISM, _decision, calibrated, chart_check,
                                   evaluate_game, evaluate_split, loss_check, move_class, optimism_check, perspective,
                                   realistic, recalibrate, trust_check, turn_states, usual_moves)
from aprenentatge.simulador import Action, Evaluation, mega_form
from aprenentatge.test_parser import log

BASIC = test_parser.Basic.LOG      # sense importar la classe: unittest en repetiria les proves aquí


def model_or_skip(case):
    try:
        from aprenentatge.precisio import load_model
        return load_model()
    except Exception:  # noqa: BLE001
        case.skipTest("cal entrenar el model: python -m aprenentatge.entrenar_victoria")


# El Primarina entra quan cau el Metagross i cau tot seguit: l'Hippowdon surt l'últim
DOS_KO = log("""
|switch|p1a: Lizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|
|move|p1a: Lizard|Flare Blitz|p2a: Metagross
|-supereffective|p2a: Metagross
|-damage|p2a: Metagross|0 fnt
|faint|p2a: Metagross
|-damage|p1a: Lizard|67/100|[from] Recoil
|
|upkeep
|switch|p2a: Primarina|Primarina, L50, M|100/100
|turn|2
|
|move|p1a: Lizard|Solar Beam|p2a: Primarina
|-supereffective|p2a: Primarina
|-damage|p2a: Primarina|0 fnt
|faint|p2a: Primarina
|
|upkeep
|switch|p2a: Hippo|Hippowdon, L50, F|100/100
|turn|3
|
|-message|Bob forfeited.
|
|win|Alice
""")


class Estats(unittest.TestCase):
    """L'estat de cada torn d'una repetició, tal com el veu cada jugador."""

    def test_turn_states_know_own_moves(self):
        final, snaps = turn_states(BASIC)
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

    def test_canvis_despres_d_un_ko(self):
        final, _ = turn_states(DOS_KO)
        self.assertEqual([f[1:] for f in final.forced], [("p2", 1, "Primarina"), ("p2", 2, "Hippowdon")])
        # L'estat és el de just abans d'entrar: el Metagross ha caigut i el Primarina encara no hi és
        side = perspective(final.forced[0][0], "p2").sides["p2"]
        self.assertTrue(side.active.fainted)
        self.assertEqual([m.species for m in side.mons], ["Metagross"])
        self.assertEqual({m.species for m in side.reserve}, {"Primarina", "Hippowdon"})

    def test_si_cauen_els_dos_actius_no_hi_es(self):
        """Els dos trien alhora, sense saber qui farà entrar l'altre: no es jutja."""
        both = BASIC.replace("|-damage|p1a: Lizard|40/100|[from] Recoil",
                                 "|-damage|p1a: Lizard|0 fnt|[from] Recoil\n|faint|p1a: Lizard")
        both = both.replace("|switch|p2a: Primarina|Primarina, L50, M|100/100",
                            "|switch|p1a: Garchomp|Garchomp, L50, M|100/100\n"
                            "|switch|p2a: Primarina|Primarina, L50, M|100/100")
        self.assertEqual(turn_states(both)[0].forced, [])
        self.assertEqual([f[1:] for f in turn_states(BASIC)[0].forced], [("p2", 2, "Primarina")])

    def test_moviments_habituals(self):
        """Per mirar el torn següent, als Pokémon propis poc vistos se'ls suposa el que solen portar."""
        b = Battle()
        for key in ("p1", "p2"):
            b.sides[key].mons = [Mon(species="Garchomp", moves=["earthquake"]),
                                 Mon(species="Kingambit", moves=["suckerpunch", "ironhead", "swordsdance", "protect"])]
            b.sides[key].active, b.sides[key].reserve = b.sides[key].mons[0], []
        usual_moves(b, "p1")
        garchomp, kingambit = b.sides["p1"].mons
        self.assertEqual((garchomp.moves[0], len(garchomp.moves), len(set(garchomp.moves))), ("earthquake", 4, 4))
        self.assertEqual(kingambit.moves, ["suckerpunch", "ironhead", "swordsdance", "protect"])
        self.assertEqual(b.sides["p2"].mons[0].moves, ["earthquake"])        # els del rival, no


class Decisions(unittest.TestCase):
    def test_evaluate_game(self):
        model = model_or_skip(self)
        d = evaluate_game("prova", BASIC, model, learn=True)
        self.assertTrue(d)
        for x in d:
            self.assertGreaterEqual(x["valor_millor"], x["valor_triada"])
            self.assertTrue(0 <= x["precisio"] <= 100)
            self.assertFalse(x["entrada"])                   # només podia entrar el Primarina
        self.assertIn("swordsdance", {x["triada"] for x in d if x["torn"] == 1 and x["costat"] == "p1"})

    def test_qui_entra_despres_d_un_ko(self):
        d = evaluate_game("prova", DOS_KO, model_or_skip(self), learn=True)
        entries = [x for x in d if x["entrada"]]
        self.assertEqual([(x["torn"], x["costat"], x["triada"], x["opcions"]) for x in entries],
                         [(1, "p2", "canvi a Primarina", 2)])    # al torn 2 només quedava l'Hippowdon
        # Repartida entre dos processos surt exactament el mateix, en el mateix ordre
        key = lambda x: (x["entrada"], x["torn"], x["costat"])      # noqa: E731
        self.assertEqual(evaluate_split("prova", DOS_KO, 2), sorted(d, key=key))

    def test_tots_els_torns_del_jugador_de_l_informe(self):
        """Amb me, surten també els torns que no es poden jutjar, amb el seu valor: la gràfica els necessita."""
        model = model_or_skip(self)
        for me in ("p1", "p2"):
            d = [x for x in evaluate_game("prova", DOS_KO, model, learn=True, me=me) if not x["entrada"]]
            mine = {x["torn"]: x for x in d if x["costat"] == me}
            self.assertEqual(sorted(mine), [1, 2, 3])
            self.assertFalse(mine[3]["jutjada"])             # abandona en Bob: ningú no arriba a triar res
            self.assertNotIn("valor_triada", mine[3])
            self.assertTrue(all(0 <= x["valor_millor"] <= 100 for x in mine.values()))
            self.assertTrue(all(x.get("jutjada", True) for x in d if x["costat"] != me))
        # A en Bob li va molt malament: perd un Pokémon a cada torn
        self.assertGreater(mine[1]["valor_millor"], mine[3]["valor_millor"])


def simulated(value: float) -> float:
    """El que diria el simulador, massa optimista, d'una opció que val 'value' (al revés que realistic)."""
    return 100 / (1 + (100 / value - 1) * math.exp(-OPTIMISM))


class Calibratge(unittest.TestCase):
    """Els valors sense l'optimisme del simulador i, de les diferències, la part que es perd de veritat."""

    @staticmethod
    def evaluation(entry=False, **values):
        """Una avaluació amb aquests moviments ({moviment: valor}; 'canvi' és un canvi de Pokémon)."""
        acts = [Action("switch", "garchomp", target=Mon(species="Garchomp")) if k == "canvi" else Action("move", k)
                for k in values]
        v = np.array(list(values.values()), dtype=float)
        mix = np.array([0.25, 0.75])
        W = np.stack([v + 6, v - 2], axis=1)                     # la mitjana amb mix és v
        return Evaluation(acts, [Action("move", "tackle"), Action("move", "protect")], W, v, np.eye(len(v))[0], mix,
                          float(v.max()), entry=entry)

    def test_optimisme(self):
        for v in (3, 40, 60, 95):
            self.assertAlmostEqual(float(realistic(simulated(v))), v)
            self.assertGreater(simulated(v), v)
        self.assertEqual(realistic([0, 100]).tolist(), [1, 99])          # mentre es juga, res no és segur

    def test_les_diferencies_es_retallen(self):
        ev = self.evaluation(earthquake=60, swordsdance=50, canvi=52, protect=30, rockslide=45)
        t, best = calibrated(ev), float(realistic(60))
        expected = [best] + [best - factor * (best - float(realistic(v))) for v, factor in
                             ((50, ATTACK_TRUST), (52, LOSS_TRUST), (30, ATTACK_TRUST), (45, LOSS_TRUST))]
        np.testing.assert_allclose(t.values, expected)
        self.assertEqual(t.best(), 0)
        np.testing.assert_allclose(t.matrix @ t.opponent_mix, t.values, atol=0.1)
        np.testing.assert_allclose(ev.values, [60, 50, 52, 30, 45])            # l'original no canvia
        # Preparar-se només compta menys si la millor és un atac; i qui entra té el seu factor
        for values, entry, factor in (({"canvi": 60, "swordsdance": 50}, False, LOSS_TRUST),
                                      ({"swordsdance": 60, "protect": 50}, False, LOSS_TRUST),
                                      ({"uturn": 60, "protect": 50}, False, ATTACK_TRUST),
                                      ({"canvi": 60, "earthquake": 50}, True, ENTRY_TRUST)):
            v = calibrated(self.evaluation(entry, **values)).values
            self.assertAlmostEqual(v[0] - v[1], factor * float(realistic(60) - realistic(50)), msg=str(values))

    def test_recalibrar_dona_el_mateix(self):
        """Canviar el calibratge sense tornar a simular surt igual que calcular-lo a cada decisió."""
        for entry in (False, True):
            ev = self.evaluation(entry, earthquake=61.234, swordsdance=48.111, canvi=55.5)
            raw = [_decision("g", 1, "p1", ev, i) for i in range(3)]
            rows = pd.DataFrame([_decision("g", 1, "p1", calibrated(ev), i, ev) for i in range(3)])
            d = recalibrate(pd.DataFrame(raw))
            for col in ("valor_millor", "valor_triada", "perdua", "precisio", "sim_millor", "sim_triada"):
                for a, b in zip(d[col], rows[col]):
                    self.assertAlmostEqual(a, b, delta=0.05, msg=col)
            self.assertEqual(recalibrate(d)["perdua"].tolist(), d["perdua"].tolist())    # no s'aplica dos cops

    def test_d_on_surten_els_factors(self):
        """La millor opció val 70 i el simulador diu que la triada val 20 punts menys; a les partides només
        se'n perd la part de cada factor (més ben dit: guanyen tantes de cada 100 partides com toca)."""
        rows, games = [], {}
        for case, (chosen, entry, loss) in enumerate((
                ("earthquake", False, 0), ("canvi a Garchomp", False, 20 * LOSS_TRUST),
                ("swordsdance", False, 20 * ATTACK_TRUST), ("Garchomp", True, 0), ("Gengar", True, 20 * ENTRY_TRUST))):
            for n in range(100):
                gid = f"{case}-{n}"
                rows.append({"id": gid, "costat": "p1", "torn": 1, "tria_vista": True, "entrada": entry,
                             "triada": chosen, "millor": "Garchomp" if entry else "earthquake",
                             "sim_millor": simulated(70), "sim_triada": simulated(50 if loss else 70)})
                games[gid] = {"guanyador": "p1" if n < round(70 - loss) else "p2", "particio": "validacio",
                              "rating_p1": 1100 + 100 * (n % 2), "rating_p2": 1100}
        d, g = recalibrate(pd.DataFrame(rows)), pd.DataFrame.from_dict(games, orient="index")
        t = trust_check(d, g)
        for kind, factor in (("la resta", LOSS_TRUST), ("preparar-se en lloc d'atacar", ATTACK_TRUST),
                             ("qui entra després d'un KO", ENTRY_TRUST)):
            for games_used in ("M-C (validació)", "totes", "totes, amb el rànquing dels dos fixat"):
                self.assertEqual(t[kind][games_used]["decisions"], 100)
                self.assertAlmostEqual(t[kind][games_used]["factor"][0], factor, places=2, msg=f"{kind}, {games_used}")
        self.assertAlmostEqual(loss_check(d, g)["pendent"][0], 1.0, places=1)     # ja calibrat: es perd el que diu

    def test_d_on_surt_l_optimisme(self):
        """Els valors dels dos jugadors sumen més de 100: en sobra OPTIMISM, també comptant les victòries."""
        rows = [{"id": f"g{n}", "costat": side, "torn": 1, "entrada": False, "sim_millor": simulated(v)}
                for n in range(100) for side, v in (("p1", 60), ("p2", 40))]
        g = pd.DataFrame({"guanyador": {f"g{n}": "p1" if n < 60 else "p2" for n in range(100)}, "particio": "prova"})
        r = optimism_check(pd.DataFrame(rows), g)
        self.assertGreater(r["suma_dels_dos"], 100)
        self.assertAlmostEqual(r["dos jugadors"][0], OPTIMISM, places=3)
        self.assertAlmostEqual(r["resultats, M-D (prova)"][0], OPTIMISM, places=3)
        self.assertNotIn("resultats, M-C (validació)", r)


class PerduaReal(unittest.TestCase):
    """loss_check: si els punts que es marquen es perden de veritat a les partides."""

    def test_mena_de_jugada(self):
        for label, kind in (("canvi a Garchomp", "canvi"), ("earthquake", "atac"), ("earthquake + mega", "atac"),
                            ("uturn", "atac i canvi (U-turn...)"), ("protect", "protecció"), ("recover", "cura"),
                            ("swordsdance", "millora"), ("stealthrock", "trampa"), ("trickroom", "pantalles i camp"),
                            ("substitute", "substitut"), ("willowisp", "estat i altres")):
            self.assertEqual(move_class(label), kind, label)

    @staticmethod
    def games(real_loss: float):
        """400 partides d'una decisió: la meitat perd 20 punts segons el simulador (valia 70 i en tria
        una de 50) i de veritat en perd real_loss; l'altra meitat tria la millor."""
        rows, winners = [], {}
        for n in range(400):
            bad = n % 2 == 1
            wins = (n // 2) % 100 < (70 - real_loss if bad else 70)
            rows.append({"id": f"g{n}", "torn": 1, "costat": "p1", "triada": "earthquake", "millor": "protect",
                         "valor_millor": 70.0, "valor_triada": 50.0 if bad else 70.0, "perdua": 20.0 if bad else 0.0,
                         "tria_vista": True, "entrada": False})
            winners[f"g{n}"] = "p1" if wins else "p2"
        return pd.DataFrame(rows), pd.DataFrame({"guanyador": pd.Series(winners)})

    def test_tot_es_perd_o_nomes_es_soroll(self):
        for real, slope in ((20, 1.0), (0, 0.0), (10, 0.5)):
            c = loss_check(*self.games(real))
            self.assertAlmostEqual(c["pendent"][0], slope, places=2)
            self.assertEqual(c["marques"]["totes"]["decisions"], 200)
            self.assertAlmostEqual(c["marques"]["15 o més"]["diu"], 20.0)
            self.assertAlmostEqual(c["marques"]["15 o més"]["real"][0], real, places=1)
            self.assertEqual(c["marques"]["de 5 a 10 punts"]["decisions"], 0)


class Grafica(unittest.TestCase):
    """chart_check: si el valor de la millor opció prediu qui guanya millor que el model tot sol."""

    def test_encerta_mes_qui_te_rao(self):
        rows, winners = [], {}
        for n in range(400):                      # la meitat es guanyen el 80% de les vegades; l'altra, el 20%
            true = 80.0 if n % 2 else 20.0
            rows.append({"id": f"g{n}", "torn": 1, "costat": "p1", "valor_millor": true, "entrada": False})
            winners[f"g{n}"] = "p1" if (n // 2) % 100 < true else "p2"
        d, g = pd.DataFrame(rows), pd.DataFrame({"guanyador": pd.Series(winners)})
        c = chart_check(d, g, np.full(len(d), 50.0))
        self.assertAlmostEqual(c["log_loss_model"], np.log(2), places=3)
        self.assertLess(c["diferencia"][0] + c["diferencia"][1], 0)
        self.assertEqual([(b["diu"], b["guanya"][0], b["decisions"]) for b in c["calibratge"]],
                         [(20.0, 20.0, 200), (80.0, 80.0, 200)])
        # Els torns sense probabilitat del model i qui entra després d'un KO no hi compten
        d.loc[0, "entrada"] = True
        self.assertEqual(chart_check(d, g, np.where(np.arange(400) == 1, np.nan, 50.0))["decisions"], 398)


if __name__ == "__main__":
    unittest.main()
