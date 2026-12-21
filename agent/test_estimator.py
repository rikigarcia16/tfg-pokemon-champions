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


class InferenciaDelRival(unittest.TestCase):
    def test_multiplicadors_a_la_vista(self):
        att, dfn = own("garchomp"), opponent("gholdengo", ability="goodasgold")
        base = damage_fraction(att, dfn, "earthquake")
        dfn.def_mult = (0.8, 1.0)
        self.assertAlmostEqual(ratio(damage_fraction(att, dfn, "earthquake"), base), 0.8, places=3)
        self.assertAlmostEqual(ratio(damage_fraction(att, dfn, "earthpower"),
                                     damage_fraction(att, opponent("gholdengo", ability="goodasgold"), "earthpower")),
                               1.0, places=3)

    def test_aprendre_del_rival_quan_el_propi_es_conegut(self):
        from agent.inferencia import Calibrador
        cal = Calibrador(prior_n=1.0)
        cal.observe("p2:garchomp", None, True, predicted=0.40, real=0.60, hp_before=1.0)
        # Un cop amb un 50% més de dany: exp(log 1,5 / 2) ≈ 1,22 (encongit cap a 1)
        self.assertAlmostEqual(cal.offensive("p2:garchomp", True), 1.5 ** 0.5, places=3)
        self.assertEqual(cal.offensive("p2:garchomp", False), 1.0)     # els especials, a part
        self.assertEqual(cal.defensive("p2:garchomp", True), 1.0)

    def test_no_apren_dels_ko(self):
        from agent.inferencia import Calibrador
        cal = Calibrador()
        cal.observe(None, "p2:garchomp", True, predicted=0.40, real=0.30, hp_before=0.30)
        self.assertEqual(cal.defensive("p2:garchomp", True), 1.0)

    def test_clau_de_les_megues(self):
        from agent.inferencia import mon_key
        self.assertEqual(mon_key("p2", "Charizard-Mega-Y"), mon_key("p2", "charizardmegay"))
        self.assertEqual(mon_key("p1", "Garchomp"), "p1:garchomp")
        self.assertEqual(mon_key("p1", "Meganium"), "p1:meganium")


class VistaPrevia(unittest.TestCase):
    def test_duel_compta_cops_i_velocitat(self):
        from .vista_previa import _duel
        self.assertEqual(_duel(1.2, 0.6, True), 1.0)                 # el debilita d'un cop i és més ràpid
        self.assertAlmostEqual(_duel(0.6, 0.6, False), -0.7)        # tots dos en necessiten 2: guanya el ràpid
        self.assertAlmostEqual(_duel(0.6, 0.6, True), 0.7)
        self.assertEqual(_duel(0.0, 0.0, True), 0.0)
        self.assertLess(_duel(0.3, 0.6, True), 0)                   # en necessita 4 contra 2

    def test_tria_el_trio_que_cobreix_el_rival(self):
        from .vista_previa import choose

        def mon(species, *moves):
            v = own(species)
            v.moves = list(moves)
            return v
        mine = [(mon("mimikyu", "playrough"), None), (mon("garchomp", "earthquake"), None),
                (mon("corviknight", "bravebird"), None), (mon("hippowdon", "earthquake"), None),
                (mon("gholdengo", "makeitrain"), None), (mon("basculegion", "wavecrash"), None)]
        theirs = [opponent("heatran", ability="flashfire") for _ in range(6)]
        c = choose(mine, theirs, ["heatran"] * 6, priors=False)
        self.assertEqual(sorted(c.order), [1, 3, 5])
        self.assertIsNone(c.mega)


class MovimentsEspecials(unittest.TestCase):
    def test_body_press_fa_servir_la_defensa(self):
        att, dfn = own("corviknight"), opponent("kingambit", ability="defiant")
        base = damage_fraction(att, dfn, "bodypress")
        att.boosts = {"def": 2}
        self.assertAlmostEqual(ratio(damage_fraction(att, dfn, "bodypress"), base), 2.0, delta=0.1)
        att.boosts = {"atk": 2}
        self.assertAlmostEqual(damage_fraction(att, dfn, "bodypress"), base, places=6)

    def test_foul_play_fa_servir_l_atac_del_rival(self):
        att, dfn = own("hatterene"), opponent("garchomp")
        base = damage_fraction(att, dfn, "foulplay")
        dfn.boosts = {"atk": 2}
        self.assertAlmostEqual(ratio(damage_fraction(att, dfn, "foulplay"), base), 2.0, delta=0.05)

    def test_last_respects_suma_per_cada_debilitat(self):
        att, dfn = own("basculegion"), opponent("garchomp")
        base = damage_fraction(att, dfn, "lastrespects")
        att.fainted_allies = 2
        self.assertAlmostEqual(ratio(damage_fraction(att, dfn, "lastrespects"), base), 3.0, delta=0.15)

    def test_knock_off_nomes_si_hi_ha_objecte(self):
        att, dfn = own("kingambit"), opponent("gengar")
        with_item = damage_fraction(att, dfn, "knockoff")
        dfn.item_lost = True
        self.assertAlmostEqual(ratio(with_item, damage_fraction(att, dfn, "knockoff")), 1.5, delta=0.03)
        mega = dex_opponent("gengarmega")
        for name in ("Gengar-Mega", "gengarmega"):     # com el dona el lector i com el dona poke-env
            mega.species = name
            self.assertLess(damage_fraction(att, mega, "knockoff")
                            / damage_fraction(att, dex_opponent("gengar"), "knockoff"), 1.3)

    def test_weather_ball_canvia_amb_el_temps(self):
        from poke_env.battle import Weather
        att, dfn = own("pelipper"), opponent("garchomp")
        self.assertGreater(damage_fraction(att, dfn, "weatherball", {Weather.RAINDANCE: 0}),
                           3 * damage_fraction(att, dfn, "weatherball"))


class VelocitatDelRival(unittest.TestCase):
    """Velocitat: Tailwind, habilitats de temps, Trick Room i el que es dedueix de l'ordre."""

    def test_tailwind_i_habilitats_de_temps(self):
        from poke_env.battle import Weather
        venu = own("venusaur", ability="chlorophyll")
        base = venu.speed()
        self.assertAlmostEqual(venu.speed({Weather.SUNNYDAY: 0}), 2 * base)
        self.assertAlmostEqual(venu.speed({Weather.RAINDANCE: 0}), base)
        venu.tailwind = True
        self.assertAlmostEqual(venu.speed(), 2 * base)
        # del rival: només si és l'habilitat més probable
        rival = opponent("venusaur")
        rival.ability_weights = {"chlorophyll": 0.9, "overgrow": 0.1}
        self.assertAlmostEqual(rival.speed({Weather.SUNNYDAY: 0}), 2 * rival.speed())
        rival.ability_weights = {"chlorophyll": 0.2, "overgrow": 0.8}
        self.assertAlmostEqual(rival.speed({Weather.SUNNYDAY: 0}), rival.speed())

    def test_trick_room_inverteix_l_ordre(self):
        from agent.heuristic import move_first
        fast, slow = own("garchomp"), own("toxapex")
        self.assertTrue(move_first(fast, slow, 0))
        self.assertFalse(move_first(fast, slow, 0, trick_room=True))
        self.assertTrue(move_first(slow, fast, 0, trick_room=True))
        self.assertTrue(move_first(slow, fast, 1))            # la prioritat no canvia

    def test_velocitat_apresa(self):
        from agent.inferencia import Calibrador, order_bound, speed_key, typical_speeds
        self.assertEqual(typical_speeds("Garchomp"), [109, 122, 154, 169])
        k = speed_key("p2", "Garchomp")
        # va més tard que un Pokémon de 160: la més alta de les habituals que hi cap és 154
        cal = Calibrador()
        lo, hi = order_bound(160, 1.0, opp_first=False, trick_room=False)
        self.assertEqual((lo, hi), (None, 160))
        cal.observe_speed(k, "", lo, hi)
        self.assertEqual(cal.speed_estimate("Garchomp", k, "", 169), 154)
        # va abans que un de 170 (més que el màxim): Choice Scarf
        cal = Calibrador()
        cal.observe_speed(k, "", 170, None)
        self.assertEqual(cal.speed_estimate("Garchomp", k, "", 169), int(169 * 1.5))
        cal.observe_speed(k, "", None, 200)
        self.assertEqual(cal.speed_estimate("Garchomp", k, "", 169), int(122 * 1.5))
        # amb Trick Room, anar primer vol dir ser més lent; amb +1 de velocitat el límit es divideix
        self.assertEqual(order_bound(100, 1.0, opp_first=True, trick_room=True), (None, 100))
        self.assertEqual(order_bound(150, 1.5, opp_first=True, trick_room=False), (100, None))
        # la mega és una altra forma
        self.assertNotEqual(speed_key("p2", "Garchomp-Mega-Z"), k)
        self.assertEqual(speed_key("p2", "Garchomp-Mega-Z"), speed_key("p2", "garchompmegaz"))

    def test_la_vista_fa_servir_la_velocitat_apresa(self):
        from agent.inferencia import Calibrador, apply, mon_key, speed_key
        cal = Calibrador()
        cal.observe_speed(speed_key("p2", "garchomp"), "", None, 160)
        v = apply(opponent("garchomp"), cal, mon_key("p2", "garchomp"))
        self.assertEqual(v.stats["spe"], 154)
        self.assertEqual(opponent("garchomp").stats["spe"], 169)     # sense res après, el supòsit

    def _orders(self, lines):
        from aprenentatge.cops import HitTracker
        got = []
        t = HitTracker(on_hit=lambda h: None, on_order=got.append)
        start = ["|player|p1|A|", "|player|p2|B|", "|poke|p1|Garchomp, L50|", "|poke|p2|Heatran, L50|",
                 "|start", "|switch|p1a: Garchomp|Garchomp, L50|100/100",
                 "|switch|p2a: Heatran|Heatran, L50|100/100", "|turn|1"]
        for line in start + lines:
            t.feed(line)
        return got

    def test_ordre_dels_torns(self):
        got = self._orders(["|move|p1a: Garchomp|Earthquake|p2a: Heatran", "|-damage|p2a: Heatran|10/100",
                            "|move|p2a: Heatran|Flamethrower|p1a: Garchomp", "|-damage|p1a: Garchomp|60/100",
                            "|turn|2"])
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0].first, got[0].second), ("p1", "p2"))
        self.assertFalse(got[0].trick_room)
        # Quick Claw: l'ordre no diu res
        self.assertEqual(self._orders(["|-activate|p2a: Heatran|item: Quick Claw",
                                       "|move|p2a: Heatran|Flamethrower|p1a: Garchomp",
                                       "|move|p1a: Garchomp|Earthquake|p2a: Heatran"]), [])
        # prioritats diferents (Protect +4): tampoc
        self.assertEqual(self._orders(["|move|p2a: Heatran|Protect|p2a: Heatran",
                                       "|move|p1a: Garchomp|Earthquake|p2a: Heatran"]), [])
        # si un dels dos no es mou (canvi), no hi ha ordre
        self.assertEqual(self._orders(["|switch|p2a: Heatran|Heatran, L50|100/100",
                                       "|move|p1a: Garchomp|Earthquake|p2a: Heatran"]), [])

    def test_estimador_classic(self):
        """L'agent de referència del banc fa servir l'estimador del 18-12-2026."""
        from poke_env.battle import Weather
        att, dfn = own("corviknight"), opponent("garchomp")
        att.boosts = {"def": 2}
        new = damage_fraction(att, dfn, "bodypress")
        att.classic = True
        old = damage_fraction(att, dfn, "bodypress")
        self.assertGreater(new, 1.5 * old)                    # abans feia servir l'Atac
        venu = own("venusaur", ability="chlorophyll")
        venu.tailwind, venu.classic = True, True
        self.assertAlmostEqual(venu.speed({Weather.SUNNYDAY: 0}), venu.stats["spe"])

    def test_atacs_amb_prioritat_del_rival(self):
        from agent.heuristic import score_move, threat_before
        me = own("garchomp")
        me.hp_frac = 0.15
        king = opponent("kingambit")
        king.moves = ["suckerpunch", "kowtowcleave"]
        king.types = ["Dark", "Steel"]
        self.assertGreater(me.speed(), king.speed())
        # Garchomp és més ràpid, però el Sucker Punch arriba abans si ataca...
        self.assertGreater(threat_before(me, king, 0, True), 0.15)
        # ...i no si fa un moviment d'estat; amb més prioritat (Protect, +4) tampoc
        king.moves = ["suckerpunch"]
        self.assertEqual(threat_before(me, king, 0, False), 0.0)
        self.assertEqual(threat_before(me, king, 4, True), 0.0)
        s_new, why = score_move(me, king, "earthquake", {}, 0.9, None,
                                threat_first=lambda p, a: threat_before(me, king, p, a))
        s_old, _ = score_move(me, king, "earthquake", {}, 0.9, None)
        self.assertLess(s_new, s_old)
        self.assertIn("prioritat", why)
        # un Sucker Punch probable encara no vist també compta
        king.moves = []
        self.assertGreater(threat_before(me, king, 0, True, extra_moves=["suckerpunch"]), 0.15)


class SlowStart(unittest.TestCase):
    """Slow Start (Regigigas): Atac i Velocitat a la meitat fins que Showdown diu que s'acaba."""

    def test_dany_i_velocitat(self):
        from .estimator import _damage
        gigas, target = own("regigigas"), opponent("garchomp")
        normal = damage_fraction(gigas, target, "knockoff", {})
        punch = damage_fraction(gigas, target, "drainpunch", {})
        speed = gigas.speed()
        gigas.slow_start = True
        self.assertAlmostEqual(ratio(damage_fraction(gigas, target, "knockoff", {}), normal), 0.5, delta=0.04)
        self.assertAlmostEqual(gigas.speed(), speed / 2)
        # els atacs especials i Body Press (fa servir la Defensa) no hi queden afectats
        self.assertAlmostEqual(_damage(gigas, target, "Electric", 90, False, {}),
                               _damage(View(**{**gigas.__dict__, "slow_start": False}), target, "Electric", 90,
                                       False, {}))
        self.assertAlmostEqual(_damage(gigas, target, "Fighting", 80, True, {}, move_id="bodypress"),
                               _damage(View(**{**gigas.__dict__, "slow_start": False}), target, "Fighting", 80,
                                       True, {}, move_id="bodypress"))
        # l'estimador del 18-12 (rival de referència) no el tenia
        gigas.classic = True
        self.assertAlmostEqual(damage_fraction(gigas, target, "drainpunch", {}), punch)
        self.assertAlmostEqual(gigas.speed(), speed)

    def test_quan_es_actiu(self):
        from poke_env.battle import Effect
        from .estimator import slow_start_active
        mon = Pokemon(gen=9, species="regigigas")
        # al banc i a la vista prèvia, actiu (torna a començar en entrar); del rival, si és l'única habilitat
        self.assertTrue(slow_start_active(mon, "slowstart"))
        self.assertTrue(slow_start_active(mon, None, ["slowstart"]))
        self.assertFalse(slow_start_active(mon, None, ["clearbody", "slowstart"]))
        self.assertFalse(slow_start_active(Pokemon(gen=9, species="garchomp"), "roughskin"))
        # al camp, només mentre dura l'efecte
        mon._active = True
        self.assertFalse(slow_start_active(mon, "slowstart"))
        mon.start_effect("ability: Slow Start")
        self.assertIn(Effect.SLOW_START, mon.effects)
        self.assertTrue(slow_start_active(mon, "slowstart"))
        mon.end_effect("Slow Start")
        self.assertFalse(slow_start_active(mon, "slowstart"))
        # a la vista prèvia, sempre (poke-env hi marca com a actiu el primer de l'equip)
        from .estimator import at_preview, view_own
        v = view_own(mon)
        self.assertFalse(v.slow_start)
        self.assertTrue(at_preview(v).slow_start)
        v.slow_start, v.classic = False, True
        self.assertFalse(at_preview(v).slow_start)      # el rival de referència no el tenia


class HabilitatsIObjectes20_12(unittest.TestCase):
    """Habilitats i objectes que canvien el dany, afegits el 20-12-2026. L'estimador del 18-12
    (classic) no els té."""

    def assertRatio(self, a: float, b: float, expected: float, delta: float = 0.04):
        self.assertAlmostEqual(ratio(a, b), expected, delta=delta)

    def test_huge_power_dobla_els_atacs_fisics(self):
        import dataclasses
        rival = opponent("garchomp", ability="roughskin")
        mega = own("mawilemega", ability="hugepower")
        base = own("mawilemega", ability="intimidate")
        self.assertRatio(damage_fraction(mega, rival, "playrough"), damage_fraction(base, rival, "playrough"), 2.0)
        self.assertEqual(damage_fraction(mega, rival, "moonblast"), damage_fraction(base, rival, "moonblast"))
        classic = dataclasses.replace(mega, classic=True)
        self.assertEqual(damage_fraction(classic, rival, "playrough"), damage_fraction(base, rival, "playrough"))

    def test_tough_claws_nomes_amb_contacte(self):
        rival = opponent("heatran", ability="flamebody")
        claws, other = own("garchomp", ability="toughclaws"), own("garchomp", ability="roughskin")
        self.assertRatio(damage_fraction(claws, rival, "dragonclaw"), damage_fraction(other, rival, "dragonclaw"), 1.3)
        self.assertEqual(damage_fraction(claws, rival, "earthquake"), damage_fraction(other, rival, "earthquake"))

    def test_technician_parental_bond_i_protean(self):
        rival = opponent("garchomp", ability="roughskin")
        self.assertRatio(damage_fraction(own("scizor", ability="technician"), rival, "bulletpunch"),
                         damage_fraction(own("scizor", ability="swarm"), rival, "bulletpunch"), 1.5)
        self.assertEqual(damage_fraction(own("scizor", ability="technician"), rival, "uturn"),
                         damage_fraction(own("scizor", ability="swarm"), rival, "uturn"))
        self.assertRatio(damage_fraction(own("kangaskhanmega", ability="parentalbond"), rival, "doubleedge"),
                         damage_fraction(own("kangaskhanmega", ability="scrappy"), rival, "doubleedge"), 1.25)
        self.assertRatio(damage_fraction(own("greninja", ability="protean"), rival, "icebeam"),
                         damage_fraction(own("greninja", ability="torrent"), rival, "icebeam"), 1.5)

    def test_habilitats_defensives_i_mold_breaker(self):
        att = own("charizard", ability="blaze")
        thick, plain = dex_opponent("snorlax", ability="thickfat"), dex_opponent("snorlax", ability="immunity")
        self.assertRatio(damage_fraction(att, thick, "flamethrower"), damage_fraction(att, plain, "flamethrower"), 0.5)
        breaker = own("garchomp", ability="moldbreaker")
        self.assertEqual(damage_fraction(breaker, thick, "fireblast"), damage_fraction(breaker, plain, "fireblast"))
        filt, other = dex_opponent("garchomp", ability="filter"), dex_opponent("garchomp", ability="roughskin")
        self.assertRatio(damage_fraction(own("weavile"), filt, "iciclecrash"),
                         damage_fraction(own("weavile"), other, "iciclecrash"), 0.75)
        fur, nofur = dex_opponent("persian", ability="furcoat"), dex_opponent("persian", ability="limber")
        self.assertRatio(damage_fraction(own("garchomp"), fur, "earthquake"),
                         damage_fraction(own("garchomp"), nofur, "earthquake"), 0.5, delta=0.06)

    def test_baia_que_redueix_el_dany(self):
        att = own("dragonite", ability="multiscale")
        held = dex_opponent("garchomp", ability="roughskin")
        held.item = "habanberry"
        plain = dex_opponent("garchomp", ability="roughskin")
        self.assertRatio(damage_fraction(att, held, "dragonclaw"), damage_fraction(att, plain, "dragonclaw"), 0.5)
        held.item_lost = True
        self.assertEqual(damage_fraction(att, held, "dragonclaw"), damage_fraction(att, plain, "dragonclaw"))
        self.assertEqual(damage_fraction(att, dex_opponent("garchomp", ability="roughskin"), "earthquake"),
                         damage_fraction(att, plain, "earthquake"))


class VistaPreviaAmbElDanyDel19_12(unittest.TestCase):
    def test_la_vista_previa_no_fa_servir_les_habilitats_noves(self):
        from unittest import mock

        from . import estimator
        from .heuristic import HeuristicAgent
        agent = HeuristicAgent.__new__(HeuristicAgent)      # sense connectar-se al servidor
        seen = []

        def fake(self, battle):
            seen.append(estimator.ABILITIES_20_12)
            return "/team 123456"
        with mock.patch.object(HeuristicAgent, "_teampreview", fake):
            agent.preview_20_12 = False
            self.assertEqual(agent.teampreview(None), "/team 123456")
            agent.preview_20_12 = True
            agent.teampreview(None)
        self.assertEqual(seen, [False, True])
        self.assertTrue(estimator.ABILITIES_20_12)          # després es torna a activar


class ConfiguracioPerDecidir(unittest.TestCase):
    """Per decidir, els agents fan servir el dany i el simulador del 19-12 (més les pantalles un
    sol cop); l'informe i les validacions, els del 20-12 (els valors per defecte dels mòduls)."""

    def setUp(self):
        from aprenentatge import simulador
        from . import estimator
        self.saved = estimator.ABILITIES_20_12, dict(simulador.SIM_OPTIONS)

    def tearDown(self):
        from aprenentatge import simulador
        from . import estimator
        estimator.ABILITIES_20_12 = self.saved[0]
        simulador.SIM_OPTIONS.clear()
        simulador.SIM_OPTIONS.update(self.saved[1])

    def test_valors_per_defecte(self):
        from poke_env import AccountConfiguration

        from aprenentatge import simulador
        from . import estimator
        from .heuristic import HeuristicAgent
        from .valor import ValueAgent
        self.assertTrue(estimator.ABILITIES_20_12)                     # mòdul: el del 20-12
        self.assertTrue(simulador.SIM_OPTIONS["fidel"] and simulador.SIM_OPTIONS["rolls"])
        HeuristicAgent(AccountConfiguration("ProvaConfig1", None), start_listening=False)
        self.assertFalse(estimator.ABILITIES_20_12)
        estimator.ABILITIES_20_12 = True
        HeuristicAgent(AccountConfiguration("ProvaConfig2", None), start_listening=False, classic=True)
        self.assertTrue(estimator.ABILITIES_20_12)                     # la referència no el toca
        ValueAgent(AccountConfiguration("ProvaConfig3", None), start_listening=False)
        self.assertFalse(estimator.ABILITIES_20_12)
        self.assertFalse(simulador.SIM_OPTIONS["fidel"] or simulador.SIM_OPTIONS["rolls"])
        self.assertTrue(simulador.SIM_OPTIONS["pantalles_un_cop"])
        ValueAgent(AccountConfiguration("ProvaConfig4", None), start_listening=False,
                   sim_fidel="1", sim_rolls="1", abilities_20_12="1")
        self.assertTrue(estimator.ABILITIES_20_12 and simulador.SIM_OPTIONS["fidel"])
