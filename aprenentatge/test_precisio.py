"""Proves de la precisió a l'estil de Lichess. Executar:
    python -m unittest aprenentatge.test_precisio -v
No necessiten el model entrenat: les Win% es donen a mà.
"""

import math
import unittest

import pandas as pd

from aprenentatge.precisio import analyse_game, game_accuracy, label, move_accuracy, window_weights


def rows(n, **luck):
    data = []
    for i in range(n):
        r = {"torn": i + 1, "p1_accio": "move:x", "p2_accio": "move:y"}
        for side in ("p1", "p2"):
            for k in ("crits", "fallades", "bloquejat"):
                r[f"{side}_sort_{k}"] = luck.get(f"{side}_{k}_{i + 1}", 0)
        data.append(r)
    return pd.DataFrame(data)


class Formulas(unittest.TestCase):
    def test_no_loss_is_100(self):
        self.assertEqual(move_accuracy(50, 50), 100)
        self.assertEqual(move_accuracy(40, 70), 100)

    def test_lichess_constants_with_uncertainty_bonus(self):
        expected = 103.1668100711649 * math.exp(-0.04354415386753951 * 10) - 3.166924740191411 + 1
        self.assertAlmostEqual(move_accuracy(60, 50), expected)
        self.assertAlmostEqual(move_accuracy(60, 50), 64.57, places=1)

    def test_clamped(self):
        self.assertEqual(move_accuracy(100, 0), 0)
        self.assertLessEqual(move_accuracy(50, 49.99), 100)

    def test_labels(self):
        self.assertEqual([label(x) for x in (5, 10, 20, 30)], ["", "imprecisió", "error", "errada greu"])

    def test_window_weights_one_per_transition_and_clamped(self):
        w = window_weights([50, 50, 50, 90, 10])
        self.assertEqual(len(w), 4)
        self.assertEqual(w[0], 0.5)            # finestra sense volatilitat -> mínim
        self.assertEqual(max(w), 12.0)         # molta volatilitat -> màxim
        self.assertEqual(len(window_weights([50] * 40)), 39)

    def test_game_accuracy_mixes_weighted_and_harmonic(self):
        self.assertAlmostEqual(game_accuracy([100, 100], [1, 1]), 100)
        # amb un 0, la mitjana harmònica compta 1 (si no, tota la partida faria 0)
        acc = game_accuracy([100, 0], [1, 1])
        self.assertAlmostEqual(acc, (50 + 2 / (1 / 100 + 1)) / 2)
        self.assertIsNone(game_accuracy([], []))


class Game(unittest.TestCase):
    def test_normal_end_adds_final_point(self):
        res = analyse_game(rows(3), [50, 60, 80], "p1", "normal")
        self.assertEqual(len(res["torns"]), 3)
        self.assertEqual(res["torns"][-1]["win_p1_despres"], 100)
        self.assertEqual(res["resum"]["p1"]["precisio"], 100)       # mai perd Win%
        self.assertLess(res["resum"]["p2"]["precisio"], 100)

    def test_forfeit_last_stretch_does_not_count(self):
        res = analyse_game(rows(3), [50, 60, 80], "p1", "forfeit")
        self.assertEqual(len(res["torns"]), 2)

    def test_both_players_get_a_value_each_turn(self):
        res = analyse_game(rows(2), [50, 30], "p2", "normal")
        t1 = res["torns"][0]
        self.assertEqual((t1["p1"]["perdua"], t1["p2"]["perdua"]), (20, 0))
        self.assertEqual(t1["p1"]["valoracio"], "error")

    def test_bad_luck_turns_are_marked_and_excluded(self):
        # Torn 1: p1 perd 40 punts perquè el rival fa un crític
        res = analyse_game(rows(2, p2_crits_1=1), [60, 20], "p2", "normal")
        self.assertTrue(res["torns"][0]["p1"]["mala_sort"])
        self.assertFalse(res["torns"][0]["p2"]["mala_sort"])        # p2 no perd res
        s = res["resum"]["p1"]
        self.assertEqual(s["torns_mala_sort"], 1)
        self.assertGreater(s["precisio_sense_sort"], s["precisio"])

    def test_own_miss_is_bad_luck_for_self(self):
        res = analyse_game(rows(2, p1_fallades_1=1), [60, 40], "p2", "normal")
        self.assertTrue(res["torns"][0]["p1"]["mala_sort"])


if __name__ == "__main__":
    unittest.main()
