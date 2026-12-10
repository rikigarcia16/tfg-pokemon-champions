"""Proves de les característiques del model. Executar:
    python -m unittest aprenentatge.test_caracteristiques -v

Fan servir files construïdes amb el lector a partir d'un log sintètic, de manera que no
depenen de les dades descarregades.
"""

import unittest

import numpy as np
import pandas as pd

from aprenentatge.caracteristiques import species_info, stab_effectiveness, views
from aprenentatge.parser import parse_log
from aprenentatge.test_parser import log

LOG = log("""
|switch|p1a: Lizard|Charizard, L50, F|100/100
|switch|p2a: Venusaur|Venusaur, L50, F|100/100
|turn|1
|move|p1a: Lizard|Dragon Dance|p1a: Lizard
|-boost|p1a: Lizard|atk|1
|-boost|p1a: Lizard|spe|1
|move|p2a: Venusaur|Sludge Bomb|p1a: Lizard
|-damage|p1a: Lizard|60/100
|-status|p1a: Lizard|par
|upkeep
|turn|2
|-fieldstart|move: Trick Room
|-sidestart|p2: Bob|move: Tailwind
|upkeep
|turn|3
""")


def rows():
    b = parse_log(LOG)
    t = pd.DataFrame(b.rows)
    t["rating_p1"], t["rating_p2"] = 1300, 1200
    return t


class SpeciesData(unittest.TestCase):
    def test_cosmetic_forms_fall_back_to_base(self):
        self.assertIsNotNone(species_info("Florges-Blue"))
        self.assertIsNone(species_info(""))

    def test_stab_effectiveness(self):
        self.assertEqual(stab_effectiveness("Charizard", "Venusaur"), 2.0)
        self.assertEqual(stab_effectiveness("Gengar", "Snorlax"), 1.0)       # Ghost x0, Poison x1
        self.assertEqual(stab_effectiveness("Garchomp", "Corviknight"), 0.5)  # Ground x0, Dragon x0.5
        self.assertTrue(np.isnan(stab_effectiveness("NoExisteix", "Snorlax")))


class Views(unittest.TestCase):
    def setUp(self):
        self.t = rows()
        self.x1, self.x2 = views(self.t, with_rating=True)

    def test_same_columns_both_views(self):
        self.assertEqual(list(self.x1.columns), list(self.x2.columns))

    def test_mirror(self):
        for c in ("vius", "ps_total", "actiu_ps", "velocitat", "base_spe", "boost_atk"):
            np.testing.assert_allclose(self.x1[f"jo_{c}"], self.x2[f"riv_{c}"])
        for c in ("dif_vius", "dif_ps_total", "mes_rapid", "dif_rating", "dif_boosts_ofensius"):
            np.testing.assert_allclose(self.x1[c], -self.x2[c])
        np.testing.assert_allclose(self.x1["jo_stab_contra_riv"], self.x2["riv_stab_contra_jo"])

    def test_speed_with_boost_paralysis_tailwind_and_trick_room(self):
        r2, r3 = self.x1.iloc[1], self.x1.iloc[2]
        # Charizard base 100, +1 (x1.5), paralitzat (x0.5) = 75; Venusaur base 80
        self.assertAlmostEqual(r2["jo_velocitat"], 75.0)
        self.assertEqual(r2["mes_rapid"], -1)
        # Tailwind del rival (80 x2 = 160) i Trick Room: el més lent mou primer -> jo
        self.assertAlmostEqual(r3["riv_velocitat"], 160.0)
        self.assertEqual(r3["trickroom"], 1)
        self.assertEqual(r3["mes_rapid"], 1)

    def test_status_and_hp(self):
        r2 = self.x1.iloc[1]
        self.assertEqual(r2["jo_actiu_par"], 1)
        self.assertAlmostEqual(r2["jo_actiu_ps"], 0.6)
        self.assertAlmostEqual(r2["dif_ps_total"], -0.4, places=5)
        self.assertEqual(r2["jo_stab_contra_riv"], 2.0)

    def test_rating_difference(self):
        self.assertEqual(self.x1["dif_rating"].iloc[0], 100)


if __name__ == "__main__":
    unittest.main()
