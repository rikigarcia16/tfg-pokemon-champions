"""Proves de l'estimador de dany i del seguiment de formes.

Ús:  python -m unittest agent.test_estimator -v
No cal el servidor: només fa servir les dades de agent/data/champions_dex.json i poke-env.
Les ràtios es comproven amb una tolerància petita per l'arrodoniment de la fórmula de dany.
"""

import unittest

from poke_env.battle import Pokemon, Status

from . import dex
from .estimator import View, damage_fraction, view_opponent
from .heuristic import form_updates


def opponent(species: str, ability=None, status=None, item=None) -> View:
    """Rival amb el supòsit de punts de l'estimador, construït com a la partida (view_opponent)."""
    view = view_opponent(Pokemon(gen=9, species=species))
    view.ability, view.status, view.item = ability, status, item
    view.hp_frac = 1.0  # a la partida ve del |switch|; un Pokemon creat aquí encara no en té
    return view


def dex_opponent(species_id: str, ability=None) -> View:
    """Rival construït directament del dex de Champions (formes que poke-env no coneix)."""
    entry = dex.species(species_id)
    stats = {s: dex.stat_value(entry["baseStats"][s], 32 if s in ("atk", "spa", "spe") else 8, s)
             for s in ("hp", "atk", "def", "spa", "spd", "spe")}
    return View(species=species_id, types=entry["types"], stats=stats, hp_frac=1.0, ability=ability,
                possible_abilities=[dex.to_id(a) for a in entry["abilities"]], is_opponent=True)


def own(species: str, item=None, ability=None, status=None) -> View:
    """Pokémon propi amb 32 punts a les estadístiques ofensives (sense naturalesa)."""
    entry = dex.species(species)
    stats = {s: dex.stat_value(entry["baseStats"][s], 32 if s in ("atk", "spa", "spe") else 2, s)
             for s in ("hp", "atk", "def", "spa", "spd", "spe")}
    return View(species=species, types=entry["types"], stats=stats, hp_frac=1.0, item=item,
                status=status, ability=ability or dex.to_id(entry["abilities"][0]))


def ratio(a: float, b: float) -> float:
    return a / b


class ObjectesRegMD(unittest.TestCase):
    def test_choice_band_i_specs_multipliquen_per_1_5(self):
        rival = opponent("heatran", ability="flamebody")
        for item, move in (("choiceband", "earthquake"), ("choicespecs", "dracometeor")):
            r = ratio(damage_fraction(own("garchomp", item=item), rival, move),
                      damage_fraction(own("garchomp"), rival, move))
            self.assertAlmostEqual(r, 1.5, delta=0.03, msg=item)

    def test_choice_band_no_afecta_atacs_especials(self):
        rival = opponent("heatran", ability="flamebody")
        self.assertEqual(damage_fraction(own("garchomp"), rival, "dracometeor"),
                         damage_fraction(own("garchomp", item="choiceband"), rival, "dracometeor"))

    def test_assault_vest_divideix_atacs_especials_per_1_5(self):
        atac = own("gengar")
        r = ratio(damage_fraction(atac, opponent("garchomp"), "shadowball"),
                  damage_fraction(atac, opponent("garchomp", item="assaultvest"), "shadowball"))
        self.assertAlmostEqual(r, 1.5, delta=0.03)

    def test_air_balloon_dona_immunitat_a_terra(self):
        self.assertEqual(damage_fraction(own("garchomp"), opponent("heatran", ability="flamebody",
                                                                      item="airballoon"), "earthquake"), 0.0)
        self.assertGreater(damage_fraction(own("garchomp"), opponent("heatran", ability="flamebody"),
                                           "earthquake"), 1.0)

    def test_air_balloon_tambe_al_pokemon_propi(self):
        propi = own("heatran", item="airballoon", ability="flamebody")
        self.assertEqual(damage_fraction(opponent("garchomp"), propi, "earthquake"), 0.0)


class EstatsIHabilitatsOfensives(unittest.TestCase):
    def test_zangoose_enverinat_facade_per_quatre(self):
        # Enverinat no pot tenir Immunity: Toxic Boost segur (×2) i Facade amb estat (×2).
        defensor = own("garchomp")
        r = ratio(damage_fraction(opponent("zangoose", status=Status.TOX), defensor, "facade"),
                  damage_fraction(opponent("zangoose"), defensor, "facade"))
        self.assertAlmostEqual(r, 4.0, delta=0.15)

    def test_toxic_boost_no_afecta_atacs_especials(self):
        defensor = own("garchomp")
        r = ratio(damage_fraction(opponent("zangoose", status=Status.TOX), defensor, "shadowball"),
                  damage_fraction(opponent("zangoose"), defensor, "shadowball"))
        self.assertAlmostEqual(r, 1.0, delta=0.02)

    def test_guts_conegut_cremat_per_1_5(self):
        defensor = own("garchomp")
        r = ratio(damage_fraction(own("conkeldurr", ability="guts", status=Status.BRN), defensor, "machpunch"),
                  damage_fraction(own("conkeldurr", ability="guts"), defensor, "machpunch"))
        self.assertAlmostEqual(r, 1.5, delta=0.05)

    def test_cremat_sense_guts_fa_la_meitat(self):
        defensor = own("garchomp")
        r = ratio(damage_fraction(own("conkeldurr", ability="ironfist", status=Status.BRN), defensor, "machpunch"),
                  damage_fraction(own("conkeldurr", ability="ironfist"), defensor, "machpunch"))
        self.assertAlmostEqual(r, 0.5, delta=0.03)

    def test_guts_desconegut_es_una_esperanca(self):
        # Rival cremat amb l'habilitat desconeguda: no el pitjor cas (×1,5), sinó la mitjana
        # (amb la probabilitat de la taula d'ús si n'hi ha; si no, uniforme).
        defensor = own("garchomp")
        p = opponent("heracross").chance("guts")
        self.assertTrue(0 < p < 1)
        esperat = p * 1.5 + (1 - p) * 0.5
        r = ratio(damage_fraction(opponent("heracross", status=Status.BRN), defensor, "closecombat"),
                  damage_fraction(opponent("heracross"), defensor, "closecombat"))
        self.assertAlmostEqual(r, esperat, delta=0.04)
        self.assertLess(r, 1.0)

    def test_facade_cremat_sense_guts_dobla_i_ignora_la_cremada(self):
        defensor = own("garchomp")
        r = ratio(damage_fraction(own("conkeldurr", ability="ironfist", status=Status.BRN), defensor, "facade"),
                  damage_fraction(own("conkeldurr", ability="ironfist"), defensor, "facade"))
        self.assertAlmostEqual(r, 2.0, delta=0.08)

    def test_facade_adormit_no_dobla(self):
        defensor = own("garchomp")
        r = ratio(damage_fraction(own("conkeldurr", ability="ironfist", status=Status.SLP), defensor, "facade"),
                  damage_fraction(own("conkeldurr", ability="ironfist"), defensor, "facade"))
        self.assertAlmostEqual(r, 1.0, delta=0.02)

    def test_dragonize_converteix_normal_en_drac(self):
        feraligatr = dex_opponent("feraligatrmega", ability="dragonize")
        self.assertGreater(damage_fraction(feraligatr, own("gengar"), "doubleedge"), 0.0)


class ImmunitatsPerHabilitat(unittest.TestCase):
    def test_heatran_desconegut_compta_mig_flash_fire(self):
        atac = own("charizard")
        desconegut = damage_fraction(atac, opponent("heatran"), "flamethrower")
        flame_body = damage_fraction(atac, opponent("heatran", ability="flamebody"), "flamethrower")
        self.assertAlmostEqual(desconegut, flame_body * 0.5, places=6)
        self.assertEqual(damage_fraction(atac, opponent("heatran", ability="flashfire"), "flamethrower"), 0.0)

    def test_levitate_unica_habilitat(self):
        self.assertEqual(damage_fraction(own("garchomp"), opponent("latios"), "earthquake"), 0.0)

    def test_eelevate_es_immune_a_terra(self):
        self.assertEqual(damage_fraction(own("garchomp"), dex_opponent("eelektrossmega"), "earthquake"), 0.0)

    def test_mold_breaker_ignora_les_immunitats(self):
        excadrill = own("excadrill", ability="moldbreaker")
        self.assertGreater(damage_fraction(excadrill, opponent("rotomwash"), "earthquake"), 0.0)
        self.assertEqual(damage_fraction(excadrill, opponent("heatran"), "flamethrower"),
                         damage_fraction(excadrill, opponent("heatran", ability="flamebody"), "flamethrower"))

    def test_multiscale_desconegut_es_una_esperanca(self):
        atac = own("garchomp")
        possibles = opponent("dragonite").possible_abilities
        p = possibles.count("multiscale") / len(possibles)
        r = ratio(damage_fraction(atac, opponent("dragonite"), "dragonclaw"),
                  damage_fraction(atac, opponent("dragonite", ability="innerfocus"), "dragonclaw"))
        self.assertAlmostEqual(r, 1 - 0.5 * p, places=6)


class FormesIMegues(unittest.TestCase):
    def test_form_updates_llegeix_switch_i_detailschange(self):
        missatges = [
            ["", "switch", "p2a: Gyarados", "Gyarados, L50, F", "100/100"],
            ["", "move", "p2a: Gyarados", "Waterfall", "p1a: Garchomp"],
            ["", "detailschange", "p2a: Gyarados", "Gyarados-Mega, L50, F"],
        ]
        self.assertEqual(form_updates(missatges),
                         [("p2: Gyarados", "gyarados"), ("p2: Gyarados", "gyaradosmega")])

    def test_mega_rival_fa_servir_estadistiques_i_tipus_de_la_mega(self):
        mon = Pokemon(gen=9, species="gyarados")
        mon.forme_change("Gyarados-Mega")
        self.assertEqual(mon.species, "gyarados")  # poke-env no l'actualitza: per això cal la forma
        vista = view_opponent(mon, "gyaradosmega")
        self.assertEqual(vista.types, dex.species("gyaradosmega")["types"])
        self.assertEqual(vista.stats["atk"],
                         dex.stat_value(dex.species("gyaradosmega")["baseStats"]["atk"], 32, "atk"))

    def test_heatran_mega_no_es_immune_al_foc(self):
        mon = Pokemon(gen=9, species="heatran")
        mon.forme_change("Heatran-Mega")
        vista = view_opponent(mon, "heatranmega")
        self.assertNotEqual(vista.ability, "flashfire")
        self.assertGreater(damage_fraction(own("charizard"), vista, "flamethrower"), 0.0)

    def test_garchomp_mega_z_te_levitate(self):
        mon = Pokemon(gen=9, species="garchomp")
        mon.forme_change("Garchomp-Mega-Z")
        vista = view_opponent(mon, "garchompmegaz")
        self.assertEqual(damage_fraction(own("garchomp"), vista, "earthquake"), 0.0)

    def test_tatsugiri_mega_perd_storm_drain(self):
        mon = Pokemon(gen=9, species="tatsugiri")
        mon.ability = "stormdrain"
        mon.forme_change("Tatsugiri-Curly-Mega")
        vista = view_opponent(mon, "tatsugiricurlymega")
        self.assertIn(vista.ability, vista.possible_abilities + [None])
        self.assertGreater(damage_fraction(own("starmie"), vista, "hydropump"), 0.0)


if __name__ == "__main__":
    unittest.main()


class TaulaUs(unittest.TestCase):
    """Habilitats del rival amb la taula d'ús (agent/data/us_rival.json)."""

    def test_pesos_i_descartades(self):
        v = dex_opponent("kingambit")
        v.ability_weights = {"defiant": 0.6, "supremeoverlord": 0.3, "pressure": 0.1}
        self.assertAlmostEqual(v.chance("defiant"), 0.6)
        self.assertAlmostEqual(v.chance("pressure", ruled_out=("defiant",)), 0.25)
        v.ability = "pressure"
        self.assertEqual(v.chance("defiant"), 0.0)

    def test_sense_pesos_uniforme(self):
        v = dex_opponent("kingambit")
        self.assertAlmostEqual(v.chance("defiant"), 1 / len(v.possible_abilities))
        v.ability_weights = {"altra": 1.0}            # pesos que no toquen: uniforme
        self.assertAlmostEqual(v.chance("defiant"), 1 / len(v.possible_abilities))

    def test_la_taula_es_fa_servir(self):
        from agent import rival
        if not rival.usage("garchomp"):
            self.skipTest("cal la taula: python -m aprenentatge.us_rival")
        self.assertIsNotNone(opponent("garchomp").ability_weights)
        self.assertIn("earthquake", rival.likely_moves("Garchomp", []))
        self.assertEqual(rival.likely_moves("Garchomp", ["a", "b", "c", "d"]), [])
        self.assertEqual(rival.likely_mega("Charizard"), "Charizard-Mega-Y")


class Megues(unittest.TestCase):
    def test_megapedra(self):
        self.assertEqual(dex.mega_species("Charizard", "Charizardite Y"), "Charizard-Mega-Y")
        self.assertEqual(dex.mega_species("Garchomp", "Garchompite Z"), "Garchomp-Mega-Z")
        self.assertEqual(dex.mega_species("Floette-Eternal", "Floettite"), "Floette-Mega")
        self.assertIsNone(dex.mega_species("Garchomp", "Leftovers"))
        self.assertIsNone(dex.mega_species("Gengar", "Charizardite Y"))
        self.assertIsNone(dex.mega_species("Charizard-Mega-Y", "Charizardite Y"))

    def test_vista_propia_de_la_mega(self):
        from .estimator import view_own, view_own_mega
        mon = Pokemon(gen=9, species="charizard")
        mon._item = "charizarditey"
        mon._stats = {"hp": 153, "atk": 104, "def": 98, "spa": 161, "spd": 105, "spe": 152}
        mon._max_hp = mon._current_hp = 153
        mega = view_own_mega(mon)
        base = view_own(mon)
        self.assertEqual(mega.species, "Charizard-Mega-Y")
        self.assertEqual(mega.ability, "drought")
        self.assertEqual(mega.stats["spa"], base.stats["spa"] + 50)     # 159 − 109 de base
        self.assertEqual(mega.stats["hp"], base.stats["hp"])
        mon._item = "leftovers"
        self.assertIsNone(view_own_mega(mon))


class Pantalles(unittest.TestCase):
    def setUp(self):
        self.att = own("garchomp")
        self.dfn = opponent("gholdengo", ability="goodasgold")

    def dmg(self, move, screens=(), att=None):
        self.dfn.screens = frozenset(screens)
        return damage_fraction(att or self.att, self.dfn, move)

    def test_reflect_divideix_els_fisics(self):
        self.assertAlmostEqual(ratio(self.dmg("earthquake", ["reflect"]), self.dmg("earthquake")), 0.5, places=3)

    def test_light_screen_no_afecta_els_fisics(self):
        self.assertAlmostEqual(ratio(self.dmg("earthquake", ["lightscreen"]), self.dmg("earthquake")), 1.0, places=3)

    def test_aurora_veil_divideix_els_dos(self):
        self.assertAlmostEqual(ratio(self.dmg("earthpower", ["auroraveil"]), self.dmg("earthpower")), 0.5, places=3)

    def test_brick_break_les_trenca(self):
        self.dfn = opponent("kingambit")      # Gholdengo és Fantasma: immune a Brick Break
        self.assertAlmostEqual(ratio(self.dmg("brickbreak", ["reflect"]), self.dmg("brickbreak")), 1.0, places=3)

    def test_infiltrator_les_ignora(self):
        att = own("crobat", ability="infiltrator")
        self.assertAlmostEqual(ratio(self.dmg("bravebird", ["reflect"], att), self.dmg("bravebird", [], att)), 1.0, places=3)
