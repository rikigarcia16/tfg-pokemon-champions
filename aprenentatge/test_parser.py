"""Proves del lector de repeticions. Executar:  python -m unittest aprenentatge.test_parser -v

Els logs són sintètics però amb el format exacte de Showdown (copiat de repeticions reals),
de manera que les proves no depenen de les dades descarregades.
"""

import unittest

from aprenentatge.parser import parse_log, revealed_sets

HEADER = """|j|☆Alice
|j|☆Bob
|t:|1796352286
|gametype|singles
|player|p1|Alice|101|1216
|player|p2|Bob|102|1316
|gen|9
|tier|[Gen 9 Champions] BSS Reg M-D
|rated|
|clearpoke
|poke|p1|Charizard, L50, F|
|poke|p1|Gholdengo, L50|
|poke|p1|Zoroark-Hisui, L50, F|
|poke|p1|Toxapex, L50, M|
|poke|p1|Garchomp, L50, M|
|poke|p1|Urshifu-*, L50, M|
|poke|p2|Metagross, L50|
|poke|p2|Primarina, L50, M|
|poke|p2|Hippowdon, L50, F|
|poke|p2|Dragonite, L50, M|
|poke|p2|Mimikyu, L50, F|
|poke|p2|Archaludon, L50, F|
|teampreview|3
|
|teamsize|p1|3
|teamsize|p2|3
|start
"""


def log(body: str) -> str:
    return HEADER + body.strip("\n") + "\n"


class Basic(unittest.TestCase):
    LOG = log("""
|switch|p1a: Lizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|
|-mega|p2a: Metagross|Metagross|Metagrossite
|detailschange|p2a: Metagross|Metagross-Mega, L50
|move|p2a: Metagross|Iron Head|p1a: Lizard
|-damage|p1a: Lizard|57/100
|move|p1a: Lizard|Swords Dance|p1a: Lizard
|-boost|p1a: Lizard|atk|2
|
|-heal|p1a: Lizard|63/100|[from] item: Leftovers
|upkeep
|turn|2
|
|move|p1a: Lizard|Flare Blitz|p2a: Metagross
|-supereffective|p2a: Metagross
|-damage|p2a: Metagross|0 fnt
|faint|p2a: Metagross
|-damage|p1a: Lizard|40/100|[from] Recoil
|
|upkeep
|switch|p2a: Primarina|Primarina, L50, M|100/100
|turn|3
|
|-message|Bob forfeited.
|
|win|Alice
""")

    def setUp(self):
        self.b = parse_log(self.LOG)

    def test_one_row_per_turn(self):
        self.assertEqual([r["torn"] for r in self.b.rows], [1, 2, 3])

    def test_header(self):
        self.assertEqual(self.b.sides["p1"].rating, 1216)
        self.assertEqual(self.b.sides["p2"].rating, 1316)
        self.assertEqual(self.b.start_time, 1796352286)
        self.assertEqual(len(self.b.sides["p1"].preview), 6)

    def test_snapshot_is_state_at_turn_start(self):
        r1, r2, r3 = self.b.rows
        self.assertEqual(r1["p1_actiu_ps"], 1.0)
        self.assertEqual(r2["p1_actiu_ps"], 0.63)       # després de Leftovers
        self.assertEqual(r2["p1_boost_atk"], 2)
        self.assertEqual(r2["p2_actiu"], "Metagross-Mega")
        self.assertEqual(r2["p2_mega_usada"], 1)
        self.assertEqual(r3["p2_vius"], 2)
        self.assertEqual(r3["p2_actiu"], "Primarina")
        self.assertEqual(r3["p1_ps_total"], 0.4 + 2)     # 2 Pokémon sense revelar = sencers

    def test_actions(self):
        r1, r2, r3 = self.b.rows
        self.assertEqual((r1["p1_accio"], r1["p2_accio"]), ("move:swordsdance", "move:ironhead"))
        self.assertEqual(r1["p2_mega"], 1)
        # El canvi forçat després de debilitar-se no és l'acció del torn 2
        self.assertEqual((r2["p1_accio"], r2["p2_accio"]), ("move:flareblitz", ""))
        self.assertEqual(r3["p1_accio"], "")

    def test_result(self):
        self.assertEqual(self.b.winner, "p1")
        self.assertEqual(self.b.ending, "forfeit")
        self.assertTrue(self.b.coherent)

    def test_nickname_maps_to_preview_and_item(self):
        sets = {s["especie"]: s for s in revealed_sets(self.b)}
        self.assertEqual(sets["Charizard"]["objecte"], "Leftovers")
        self.assertEqual(sets["Charizard"]["moviments"], "swordsdance/flareblitz")
        self.assertEqual(sets["Metagross"]["forma_final"], "Metagross-Mega")
        self.assertEqual(sets["Metagross"]["objecte"], "Metagrossite")
        self.assertEqual(sets["Metagross"]["debilitat"], 1)


class SwitchesAndBoosts(unittest.TestCase):
    def test_boosts_reset_on_switch_but_pass_with_baton_pass(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p1a: Charizard|Swords Dance|p1a: Charizard
|-boost|p1a: Charizard|atk|2
|upkeep
|turn|2
|switch|p1a: Garchomp|Garchomp, L50, M|100/100
|upkeep
|turn|3
|move|p1a: Garchomp|Swords Dance|p1a: Garchomp
|-boost|p1a: Garchomp|atk|2
|-start|p1a: Garchomp|Substitute
|upkeep
|turn|4
|move|p1a: Garchomp|Baton Pass|p1a: Garchomp
|switch|p1a: Charizard|Charizard, L50, F|100/100
|upkeep
|turn|5
"""))
        rows = {r["torn"]: r for r in b.rows}
        self.assertEqual(rows[2]["p1_boost_atk"], 2)
        self.assertEqual(rows[3]["p1_boost_atk"], 0)              # canvi normal
        self.assertEqual(rows[2]["p1_accio"], "switch:garchomp")
        self.assertEqual(rows[4]["p1_substitute"], 1)
        self.assertEqual(rows[5]["p1_boost_atk"], 2)              # relleu
        self.assertEqual(rows[5]["p1_substitute"], 1)
        self.assertEqual(rows[4]["p1_accio"], "move:batonpass")    # no el canvi que ve després

    def test_eject_button_switch_is_not_the_action(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p2a: Metagross|Iron Head|p1a: Charizard
|-damage|p1a: Charizard|70/100
|-enditem|p1a: Charizard|Eject Button
|switch|p1a: Garchomp|Garchomp, L50, M|100/100
|upkeep
|turn|2
"""))
        self.assertEqual(b.rows[0]["p1_accio"], "")
        self.assertEqual(b.rows[1]["p1_actiu"], "Garchomp")

    def test_spikes_stack_screens_do_not(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|-sidestart|p1: Alice|Spikes
|-sidestart|p1: Alice|Spikes
|-sidestart|p2: Bob|Reflect
|-sidestart|p2: Bob|Reflect
|-sidestart|p1: Alice|move: Stealth Rock
|-weather|Sandstorm|[from] ability: Sand Stream|[of] p2a: Metagross
|-fieldstart|move: Trick Room|[of] p1a: Charizard
|upkeep
|turn|2
|-sideend|p2: Bob|Reflect
|-weather|none
|-fieldend|move: Trick Room
|upkeep
|turn|3
"""))
        r2, r3 = b.rows[1], b.rows[2]
        self.assertEqual(r2["p1_spikes"], 2)
        self.assertEqual(r2["p2_reflect"], 1)
        self.assertEqual(r2["p1_stealthrock"], 1)
        self.assertEqual((r2["clima"], r2["trickroom"]), ("sandstorm", 1))
        self.assertEqual((r3["p2_reflect"], r3["clima"], r3["trickroom"]), (0, "", 0))
        self.assertEqual(b.sides["p2"].mons[0].ability, "Sand Stream")


class StatusAndHp(unittest.TestCase):
    def test_status_from_hp_and_colour_bars(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|-damage|p1a: Charizard|50/100g
|-status|p2a: Metagross|par
|-damage|p2a: Metagross|80/100 par
|upkeep
|turn|2
|-curestatus|p2a: Metagross|par
|upkeep
|turn|3
"""))
        self.assertEqual(b.rows[1]["p1_actiu_ps"], 0.5)
        self.assertEqual(b.rows[1]["p2_actiu_estat"], "par")
        self.assertEqual(b.rows[2]["p2_actiu_estat"], "")
        self.assertEqual(b.warnings, [])

    def test_revival_blessing(self):
        """Un Pokémon debilitat que torna amb Revival Blessing deixa d'estar debilitat."""
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p2a: Metagross|Rock Slide|p1a: Charizard
|-damage|p1a: Charizard|0 fnt
|faint|p1a: Charizard
|upkeep
|switch|p1a: Pawmot|Pawmot, L50, M|100/100
|turn|2
|move|p1a: Pawmot|Revival Blessing|p1a: Pawmot
|-heal|p1: Charizard|50/100|[from] move: Revival Blessing
|upkeep
|turn|3
"""))
        self.assertEqual([r["p1_vius"] for r in b.rows], [3, 2, 3])
        revived = next(m for m in b.sides["p1"].mons if m.species == "Charizard")
        self.assertEqual((revived.fainted, revived.hp), (False, 0.5))

    def test_item_and_ability_owner_is_the_of_pokemon(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p1a: Charizard|Flare Blitz|p2a: Metagross
|-damage|p2a: Metagross|20/100
|-damage|p1a: Charizard|84/100|[from] item: Rocky Helmet|[of] p2a: Metagross
|-damage|p1a: Charizard|70/100|[from] item: Life Orb
|upkeep
|turn|2
"""))
        sets = {s["especie"]: s for s in revealed_sets(b)}
        self.assertEqual(sets["Metagross"]["objecte"], "Rocky Helmet")
        self.assertEqual(sets["Charizard"]["objecte"], "Life Orb")


class Abilities(unittest.TestCase):
    """De qui és l'habilitat que ensenya cada missatge."""

    START = """
|switch|p1a: Vaporeon|Vaporeon, L50|50/100
|switch|p2a: Rotom|Rotom-Wash, L50|100/100
|turn|1
"""

    def abilities(self, text):
        b = parse_log(log(self.START + text))
        return tuple(b.sides[k].active.ability for k in ("p1", "p2"))

    def test_qui_es_cura_es_qui_te_l_habilitat(self):
        self.assertEqual(self.abilities("""
|move|p2a: Rotom|Hydro Pump|p1a: Vaporeon
|-heal|p1a: Vaporeon|75/100|[from] ability: Water Absorb|[of] p2a: Rotom
"""), ("Water Absorb", ""))

    def test_el_dany_ensenya_la_de_l_altre(self):
        self.assertEqual(self.abilities("""
|move|p1a: Vaporeon|Quick Attack|p2a: Rotom
|-damage|p1a: Vaporeon|38/100|[from] ability: Rough Skin|[of] p2a: Rotom
"""), ("", "Rough Skin"))

    def test_missatges_que_no_son_ability(self):
        self.assertEqual(self.abilities("""
|move|p1a: Vaporeon|Earthquake|p2a: Rotom
|-immune|p2a: Rotom|[from] ability: Levitate
|-activate|p1a: Vaporeon|ability: Supreme Overlord
"""), ("Supreme Overlord", "Levitate"))

    def test_trace_ensenya_les_dues(self):
        self.assertEqual(self.abilities("""
|-ability|p1a: Vaporeon|Levitate|[from] ability: Trace|[of] p2a: Rotom
"""), ("Trace", "Levitate"))

    def test_reflect_type_copia_els_tipus(self):
        b = parse_log(log(self.START + """
|move|p1a: Vaporeon|Reflect Type|p2a: Rotom
|-start|p1a: Vaporeon|typechange|[from] move: Reflect Type|[of] p2a: Rotom
"""))
        self.assertEqual(b.sides["p1"].tipus, ("Electric", "Water"))


class Illusion(unittest.TestCase):
    def test_zoroark_disguised_as_unseen_pokemon(self):
        # Zoroark entra disfressat de Gholdengo, es descobreix i cau; després entra el Gholdengo real
        b = parse_log(log("""
|switch|p1a: Gholdengo|Gholdengo, L50|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p1a: Gholdengo|Shadow Ball|p2a: Metagross
|-damage|p2a: Metagross|50/100
|move|p2a: Metagross|Iron Head|p1a: Gholdengo
|-damage|p1a: Gholdengo|1/100
|replace|p1a: Zoroark|Zoroark-Hisui, L50, F
|-end|p1a: Zoroark|Illusion
|upkeep
|turn|2
|-damage|p1a: Zoroark|0 fnt
|faint|p1a: Zoroark
|upkeep
|switch|p1a: Gholdengo|Gholdengo, L50|100/100
|turn|3
|-damage|p1a: Gholdengo|0 fnt
|faint|p1a: Gholdengo
|upkeep
|switch|p1a: Charizard|Charizard, L50, F|100/100
|turn|4
|-damage|p1a: Charizard|0 fnt
|faint|p1a: Charizard
|
|win|Bob
"""))
        species = [m.species for m in b.sides["p1"].mons]
        self.assertEqual(species, ["Zoroark-Hisui", "Gholdengo", "Charizard"])
        self.assertEqual(b.rows[1]["p1_actiu"], "Zoroark-Hisui")
        self.assertEqual(b.rows[1]["p1_actiu_ps"], 0.01)
        sets = {s["especie"]: s for s in revealed_sets(b)}
        self.assertEqual(sets["Zoroark-Hisui"]["moviments"], "shadowball")
        self.assertEqual(sets["Gholdengo"]["moviments"], "")
        self.assertTrue(b.coherent)

    def test_zoroark_disguised_as_known_pokemon_restores_it(self):
        b = parse_log(log("""
|switch|p1a: Gholdengo|Gholdengo, L50|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|-damage|p1a: Gholdengo|60/100
|upkeep
|turn|2
|switch|p1a: Charizard|Charizard, L50, F|100/100
|upkeep
|turn|3
|switch|p1a: Gholdengo|Gholdengo, L50|100/100
|-damage|p1a: Gholdengo|30/100
|replace|p1a: Zoroark|Zoroark-Hisui, L50, F
|upkeep
|turn|4
"""))
        mons = {m.species: m for m in b.sides["p1"].mons}
        self.assertEqual(set(mons), {"Gholdengo", "Charizard", "Zoroark-Hisui"})
        self.assertEqual(mons["Gholdengo"].hp, 0.6)       # el mal era del Zoroark
        self.assertEqual(mons["Zoroark-Hisui"].hp, 0.3)


class Endings(unittest.TestCase):
    def test_kinds(self):
        base = """
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
"""
        cases = {
            "|-message|Bob lost due to inactivity.\n|win|Alice": ("timer", "p1"),
            "|-message|Bob lost by being offline too long.\n|win|Alice": ("disconnect", "p1"),
            "|tie": ("tie", None),
            "": ("incomplete", None),
        }
        for tail, (ending, winner) in cases.items():
            with self.subTest(ending=ending):
                b = parse_log(log(base + tail))
                self.assertEqual((b.ending, b.winner), (ending, winner))

    def test_not_started(self):
        b = parse_log(HEADER.replace("|start\n", "") + "|-message|Bob forfeited.\n|win|Alice\n")
        self.assertEqual(b.ending, "not_started")
        self.assertEqual(b.rows, [])

    def test_incoherent_normal_ending_is_flagged(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|win|Alice
"""))
        self.assertFalse(b.coherent)

    def test_winner_name_with_different_case(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|-message|alice forfeited.
|win|BOB
"""))
        self.assertEqual(b.winner, "p2")


class Luck(unittest.TestCase):
    def test_luck_events_go_to_the_right_player_and_turn(self):
        b = parse_log(log("""
|switch|p1a: Charizard|Charizard, L50, F|100/100
|switch|p2a: Metagross|Metagross, L50|100/100
|turn|1
|move|p1a: Charizard|Flare Blitz|p2a: Metagross
|-crit|p2a: Metagross
|-damage|p2a: Metagross|10/100
|move|p2a: Metagross|Stone Edge|p1a: Charizard|[miss]
|-miss|p2a: Metagross|p1a: Charizard
|upkeep
|turn|2
|cant|p2a: Metagross|par
|-activate|p1a: Charizard|confusion
|-damage|p1a: Charizard|80/100|[from] confusion
|upkeep
|turn|3
|cant|p1a: Charizard|slp
|upkeep
|turn|4
"""))
        r = {row["torn"]: row for row in b.rows}
        self.assertEqual((r[1]["p1_sort_crits"], r[1]["p2_sort_fallades"]), (1, 1))
        self.assertEqual((r[1]["p2_sort_crits"], r[1]["p1_sort_fallades"]), (0, 0))
        self.assertEqual((r[2]["p2_sort_bloquejat"], r[2]["p1_sort_bloquejat"]), (1, 1))
        self.assertEqual(r[3]["p1_sort_bloquejat"], 0)        # dormir no és atzar del torn
        self.assertEqual(r[2]["p2_accio"], "cant:par")


if __name__ == "__main__":
    unittest.main()
