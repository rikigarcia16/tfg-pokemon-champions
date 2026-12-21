"""Proves de l'informe de partida. Executar:  python -m unittest aprenentatge.test_informe -v

La partida de prova és un log escrit a mà (no cal cap repetició descarregada). La prova de punta
a punta, que fa servir el model de probabilitat de guanyar, se salta si no s'ha entrenat
(python -m aprenentatge.entrenar_victoria).
"""

import json
import tempfile
import unittest
from pathlib import Path

from aprenentatge import informe
from aprenentatge.informe import (decision_label, explain, mon_ref, narrate, parse_picks, row_action,
                                  server_teams)
from aprenentatge.informe_html import loss_text, plain, render, rich
from aprenentatge.parser import parse_log
from aprenentatge.qualitat import apply_teams

LOG = """|j|☆Ana
|player|p1|Ana|1|
|player|p2|Bernat|2|
|teamsize|p1|3
|teamsize|p2|3
|gen|9
|tier|[Gen 9 Champions] BSS Reg M-D
|poke|p1|Garchomp, L50, M|
|poke|p1|Kingambit, L50, M|
|poke|p1|Dragonite, L50, M|
|poke|p1|Corviknight, L50, F|
|poke|p1|Sylveon, L50, F|
|poke|p1|Volcarona, L50, M|
|poke|p2|Gengar, L50, M|
|poke|p2|Rotom-Wash, L50|
|poke|p2|Incineroar, L50, M|
|poke|p2|Tyranitar, L50, M|
|poke|p2|Primarina, L50, F|
|poke|p2|Metagross, L50|
|teampreview|3
|
|start
|switch|p1a: Garchomp|Garchomp, L50, M|100/100
|switch|p2a: Gengar|Gengar, L50, M|100/100
|turn|1
|
|move|p2a: Gengar|Shadow Ball|p1a: Garchomp
|-damage|p1a: Garchomp|58/100
|move|p1a: Garchomp|Earthquake|p2a: Gengar
|-supereffective|p2a: Gengar
|-crit|p2a: Gengar
|-damage|p2a: Gengar|0 fnt
|faint|p2a: Gengar
|
|upkeep
|switch|p2a: Rotom|Rotom-Wash, L50|100/100
|turn|2
|
|move|p2a: Rotom|Will-O-Wisp|p1a: Garchomp
|-status|p1a: Garchomp|brn
|move|p1a: Garchomp|Dragon Claw|p2a: Rotom|[miss]
|-miss|p1a: Garchomp|p2a: Rotom
|
|-damage|p1a: Garchomp|52/100|[from] brn
|upkeep
|turn|3
|
|switch|p1a: Kingambit|Kingambit, L50, M|100/100
|move|p2a: Rotom|Thunderbolt|p1a: Kingambit
|-damage|p1a: Kingambit|70/100
|-status|p1a: Kingambit|par
|
|upkeep
|turn|4
|
|cant|p1a: Kingambit|par
|move|p2a: Rotom|Hydro Pump|p1a: Kingambit
|-damage|p1a: Kingambit|0 fnt
|faint|p1a: Kingambit
|
|upkeep
|switch|p1a: Dragonite|Dragonite, L50, M|100/100
|turn|5
|
|switch|p2a: Incineroar|Incineroar, L50, M|100/100
|move|p1a: Dragonite|Extreme Speed|p2a: Incineroar
|-damage|p2a: Incineroar|80/100
|
|upkeep
|turn|6
|
|move|p2a: Incineroar|Fake Out|p1a: Dragonite
|-damage|p1a: Dragonite|92/100
|cant|p1a: Dragonite|flinch
|
|upkeep
|turn|7
|
|move|p1a: Dragonite|Extreme Speed|p2a: Incineroar
|-damage|p2a: Incineroar|58/100
|move|p2a: Incineroar|Flare Blitz|p1a: Dragonite
|-damage|p1a: Dragonite|0 fnt
|faint|p1a: Dragonite
|-damage|p2a: Incineroar|45/100|[from] Recoil
|
|upkeep
|switch|p1a: Garchomp|Garchomp, L50, M|52/100 brn
|turn|8
|
|move|p2a: Incineroar|Flare Blitz|p1a: Garchomp
|-damage|p1a: Garchomp|0 fnt
|faint|p1a: Garchomp
|
|win|Bernat
"""


def luck_of(turn: int) -> list[dict]:
    return narrate(LOG)[1].get(turn, [])


class TestNarracio(unittest.TestCase):
    def test_moviment_amb_resultat(self):
        events, _ = narrate(LOG)
        text = next(e["text"] for e in events[1] if e["tipus"] == "moviment" and "Earthquake" in e["text"])
        self.assertEqual(plain(text, "p1"),
                         "Garchomp fa Earthquake a Gengar del rival: −100%, molt eficaç, cop crític, es debilita")

    def test_sobrenom(self):
        events, _ = narrate(LOG)
        self.assertTrue(any("Rotom-Wash" in e["text"] for e in events[2]))

    def test_sort(self):
        self.assertEqual([(x["a_favor"], x["motiu"]) for x in luck_of(1)], [("p1", "crític")])
        # Will-O-Wisp és un moviment d'estat: la cremada no és sort; la fallada de Dragon Claw sí.
        self.assertEqual([(x["a_favor"], x["motiu"]) for x in luck_of(2)], [("p2", "fallada")])
        # La paràlisi de Thunderbolt és un efecte secundari: sort per a qui l'ataca.
        self.assertEqual([(x["a_favor"], x["motiu"]) for x in luck_of(3)], [("p2", "efecte secundari")])
        self.assertEqual([(x["a_favor"], x["motiu"]) for x in luck_of(4)], [("p2", "paràlisi")])
        # El retrocés de Fake Out és segur: no és sort.
        self.assertEqual(luck_of(6), [])

    def test_accio_de_fila(self):
        b = parse_log(LOG)
        self.assertEqual(row_action("switch:kingambit", 0, b.sides["p1"]), "canviar a Kingambit")
        self.assertEqual(row_action("move:earthquake", 0, b.sides["p1"]), "Earthquake")
        self.assertEqual(row_action("move:dracometeor", 1, b.sides["p1"]), "Draco Meteor amb megaevolució")
        self.assertEqual(row_action("cant:par", 0, b.sides["p1"]), "no pot actuar")
        # Un Pokémon del rival que encara no s'havia vist: el nom del Pokédex, no l'identificador.
        self.assertEqual(row_action("switch:mimikyu", 0, b.sides["p1"]), "canviar a Mimikyu")
        self.assertEqual(row_action("switch:floetteeternal", 0, b.sides["p1"]), "canviar a Floette-Eternal")

    def test_causa_del_dany(self):
        cause = informe.Narrator._cause
        self.assertEqual(cause("psn"), "verí")
        self.assertEqual(cause("brn"), "cremada")
        self.assertEqual(cause("Recoil"), "retrocés")
        self.assertEqual(cause("confusion"), "confusió")
        self.assertEqual(cause("Sandstorm"), "tempesta de sorra")
        self.assertEqual(cause("Mimikyu-Busted"), "Disguise")
        self.assertEqual(cause("steelbeam"), "Steel Beam")          # identificador al log -> nom
        self.assertEqual(cause("item: Life Orb"), "Life Orb")
        self.assertEqual(cause("Stealth Rock"), "Stealth Rock")


class TestText(unittest.TestCase):
    def test_elisio(self):
        text = f"Cop crític de {mon_ref('p1', 'Archaludon')} a {mon_ref('p2', 'Toxapex')}"
        self.assertEqual(plain(text, "p2"), "Cop crític d'Archaludon del rival a Toxapex")
        self.assertEqual(plain(f"Cop crític de {mon_ref('p1', 'Garchomp')}", "p1"), "Cop crític de Garchomp")
        self.assertIn('Fake Out d&#x27;<span class="mon jo">Incineroar</span>',
                      rich(f"Fake Out de {mon_ref('p1', 'Incineroar')}", "p1"))

    def test_de(self):
        self.assertEqual(informe.de("Aura Sphere"), "d'Aura Sphere")
        self.assertEqual(informe.de("Heatran"), "d'Heatran")
        self.assertEqual(informe.de("Earthquake"), "d'Earthquake")
        self.assertEqual(informe.de("Garchomp"), "de Garchomp")
        self.assertEqual(informe.de("canviar a Toxapex"), "de canviar a Toxapex")

    def test_valoracio(self):
        self.assertEqual(decision_label(0.0, True), ("la millor", "✓"))
        self.assertEqual(decision_label(0.3, False), ("la millor", "✓"))     # pràcticament igual
        self.assertEqual(decision_label(3.0, False), ("bona", ""))
        self.assertEqual(decision_label(5.0, False), ("imprecisió", "?!"))
        self.assertEqual(decision_label(12.0, False), ("error", "?"))
        self.assertEqual(decision_label(25.0, False), ("errada greu", "??"))

    def test_perdua_truncada(self):
        self.assertEqual(loss_text(4.96, 1), "−4,9")     # no −5,0: no arriba a imprecisió
        self.assertEqual(loss_text(18.0), "−18")
        self.assertEqual(loss_text(0.02, 1), "0")

    def test_resum_i_targeta_diuen_la_mateixa_perdua(self):
        # 17,6 punts: la targeta diu −17 (truncat), i el resum també ha de dir 17, no 18.
        r = minimal_report("Ana")
        r["decisions"][0]["perdua"] = 17.6
        last = informe.headline(r)[-1]
        self.assertIn("(17 punts menys)", last)
        self.assertEqual(loss_text(17.6), "−17")

    @staticmethod
    def effect(**kw):
        base = {"dany_fet": 0.0, "dany_rebut": 0.0, "ko_fet": 0.0, "ko_rebut": 0.0, "estat_rival": 0.0,
                "estat_rival_quin": "", "estat_jo": 0.0, "estat_jo_quin": "", "millores": {}, "trampes": {}}
        base.update(kw)
        return base

    def test_perque(self):
        e = self.effect
        self.assertEqual(explain("Baneful Bunker", "Recover", e(dany_rebut=-0.06), e(dany_rebut=-0.31)),
                         ["Amb Recover acabaves el torn amb un 25% més de vida que amb Baneful Bunker."])
        self.assertEqual(explain("el canvi a Golisopod", "Toxic", e(), e(estat_rival=0.68, estat_rival_quin="tox")),
                         ["Toxic deixava el rival greument enverinat (un 68% de les vegades); el canvi a Golisopod, no."])
        reasons = explain("Protect", "Earthquake", e(), e(ko_fet=0.8, dany_fet=0.6))
        self.assertTrue(reasons[0].startswith("Earthquake tenia un 80% de probabilitat de debilitar"))
        self.assertIn("pujava l'Atac (+2)", explain("Earthquake", "Swords Dance", e(), e(millores={"atk": 2.0}))[0])
        self.assertIn("posava Stealth Rock", explain("Earthquake", "Stealth Rock", e(), e(trampes={"stealthrock": 1.0}))[0])
        self.assertTrue(explain("A", "B", e(), e())[0].startswith("La diferència no ve"))


class TestEquipsDelServidor(unittest.TestCase):
    SETS = [{"species": s, "item": it, "ability": ab, "moves": mv} for s, it, ab, mv in (
        ("Garchomp", "Choice Scarf", "Rough Skin", ["Earthquake", "Dragon Claw", "Rock Slide", "Iron Head"]),
        ("Kingambit", "Black Glasses", "Supreme Overlord", ["Kowtow Cleave", "Iron Head", "Sucker Punch", "Swords Dance"]),
        ("Dragonite", "Leftovers", "Multiscale", ["Extreme Speed", "Dragon Claw", "Fire Punch", "Dragon Dance"]),
        ("Corviknight", "Leftovers", "Pressure", ["Brave Bird", "Roost", "U-turn", "Defog"]),
        ("Sylveon", "Leftovers", "Pixilate", ["Hyper Voice", "Calm Mind", "Protect", "Wish"]),
        ("Volcarona", "Heavy-Duty Boots", "Flame Body", ["Quiver Dance", "Fiery Dance", "Bug Buzz", "Giga Drain"]))]

    def test_tries(self):
        self.assertEqual(parse_picks([">p1 team 2, 1, 5", ">p2 team 341", ">p1 move 1"]),
                         {"p1": [1, 0, 4], "p2": [2, 3, 0]})

    def test_fitxer(self):
        with tempfile.TemporaryDirectory() as d:
            data = {"p1team": self.SETS, "p2team": self.SETS, "inputLog": [">p1 team 4, 1, 2", ">p2 team 1, 2, 3"]}
            Path(d, "battle-x-1.json").write_text(json.dumps(data), encoding="utf-8")
            teams = server_teams("battle-x-1", folder=Path(d))
            self.assertEqual([s["species"] for s in teams["p1"]], ["Corviknight", "Garchomp", "Kingambit"])
            self.assertIsNone(server_teams("battle-x-2", folder=Path(d)))

    def test_equip_complet(self):
        b = parse_log(LOG)
        apply_teams(b, {"p1": [self.SETS[0], self.SETS[3]]})
        g = next(m for m in b.sides["p1"].mons if m.species == "Garchomp")
        self.assertEqual(g.moves[:4], ["earthquake", "dragonclaw", "rockslide", "ironhead"])
        self.assertEqual(g.ability, "Rough Skin")
        # Corviknight no ha sortit: s'hi afegeix (serà a la reserva de cada torn).
        self.assertTrue(any(m.species == "Corviknight" and "roost" in m.moves for m in b.sides["p1"].mons))

    def test_habilitat_de_l_equip(self):
        """El jugador sap l'habilitat dels seus Pokémon des del primer torn, encara que no surti
        mai al registre (Pixilate no s'anuncia: sense això, l'Hyper Voice del Sylveon del jugador
        es calculava de tipus Normal); el rival no la sap, i sense l'equip tampoc no se suposa."""
        from aprenentatge.qualitat import perspective, turn_states
        _, snaps = turn_states(LOG, teams={"p1": [self.SETS[0]]})
        self.assertEqual(perspective(snaps[0], "p1").sides["p1"].active.ability, "Rough Skin")
        self.assertFalse(perspective(snaps[0], "p2").sides["p1"].active.ability)
        _, snaps = turn_states(LOG)
        self.assertFalse(perspective(snaps[0], "p1").sides["p1"].active.ability)

    def test_habilitat_de_la_mega(self):
        """Als equips de l'informe, un Pokémon megaevolucionat surt amb l'habilitat de la mega, no
        amb la del conjunt (la d'abans de megaevolucionar); sense megaevolució, la del conjunt."""
        from aprenentatge.parser import Mon, Side
        sets = [{"species": "Gyarados", "item": "Gyaradosite", "ability": "Intimidate", "moves": []}]
        mega = Side(preview=["Gyarados"], mons=[Mon(species="Gyarados-Mega", preview_species="Gyarados",
                                                     mega=True, ability="Intimidate")])
        self.assertEqual(informe._team_info(mega, sets)[0]["habilitat"], "Mold Breaker")
        plain_side = Side(preview=["Gyarados"], mons=[Mon(species="Gyarados", preview_species="Gyarados")])
        self.assertEqual(informe._team_info(plain_side, sets)[0]["habilitat"], "Intimidate")


def minimal_report(name: str) -> dict:
    """Un informe petit fet a mà, per provar el HTML sense el model."""
    d = {"torn": 1, "costat": "p1", "opcions": 2, "triada": "x", "millor": "y", "valor_millor": 60.0,
         "valor_triada": 40.0, "perdua": 20.0, "precisio": 30.0, "posicio": 2, "es_la_millor": False,
         "valoracio": "errada greu", "simbol": "??", "nom_triada": "Earthquake</script>", "nom_millor": "Protect",
         "alternatives": [{"accio": "Protect", "valor": 60.0, "triada": False, "millor": True},
                          {"accio": "Earthquake</script>", "valor": 40.0, "triada": True, "millor": False}],
         "rival_esperat": [{"accio": "<b>x</b>", "p": 0.9}], "per_que": ["<i>perquè</i>"]}
    turn = {"torn": 1, "win_abans": 50.0, "win_despres": 30.0, "actiu_jo": "Garchomp", "actiu_rival": "Gengar",
            "accio_jo": "Earthquake</script>", "accio_rival": "Shadow Ball", "decisio": d,
            "sort": [{"a_favor": "p2", "motiu": "crític", "text": f"Cop crític de {mon_ref('p2', name)}"}],
            "esdeveniments": [{"tipus": "moviment", "costat": "p2", "text": f"{mon_ref('p2', name)} fa Shadow Ball"}]}
    return {"versio": 1, "generat": "2026-12-19 10:00",
            "partida": {"id": "battle-x-1", "format": "[Gen 9 Champions] BSS Reg M-D", "data": "2026-12-19",
                        "torns": 1, "final": "normal"},
            "jo": "p1", "rival": "p2", "noms": {"jo": name, "rival": name}, "resultat": "derrota",
            "punts": [{"torn": 1, "win": 50.0}, {"torn": 2, "win": 30.0, "final": True}],
            "torns": [turn], "inici": [], "decisions": [d],
            "moments": [{"torn": 1, "win_abans": 50.0, "win_despres": 30.0, "canvi": -20.0, "numero": 1,
                         "parts": {"previst": 0.0, "decisio": -20.0, "resta": 0.0}, "causa": "decisio",
                         "frase": "la teva decisió (<x>)", "sense_alternativa": False}],
            "resum": {"precisio": 30.0, "millor_opcio": 0.0, "jutjades": 1, "encerts": 0, "perdua_mitjana": 20.0,
                      "comptes": {"errada greu": 1, "error": 0, "imprecisió": 0}, "precisio_rival": None,
                      "sort_a_favor": 0, "sort_en_contra": 1, "referencia": {}},
            "equips": {"jo": [], "rival": []}, "titular": [f"Has perdut contra {name}."], "equip_complet": False}


class TestHTML(unittest.TestCase):
    def test_escapa_el_que_ve_del_log(self):
        evil = '<script>alert("x")</script>'
        page = render(minimal_report(evil))
        self.assertNotIn(evil, page)
        self.assertNotIn("<i>perquè</i>", page)
        self.assertNotIn("<b>x</b>", page)
        # Les dades de la gràfica no poden tancar el <script> on van.
        blob = page.split('id="dades-grafic">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", blob)
        self.assertEqual(json.loads(blob)[0]["files"][0][1], "Earthquake</script>")
        self.assertNotIn("\x01", page)

    def test_torn_sense_alternatives(self):
        r = minimal_report("Ana")
        r["moments"][0]["sense_alternativa"] = True
        self.assertIn("No s'ha pogut comparar", render(r).replace("&#x27;", "'"))
        r["equip_complet"] = True
        self.assertIn("No tenies cap altra opció", render(r))

    def test_pagina_sense_recursos_externs(self):
        page = render(minimal_report("Ana")).replace('xmlns="http://www.w3.org/2000/svg"', "")
        for bad in ("http://", "https://", "<link", "src=", "@import", "fetch("):
            self.assertNotIn(bad, page)


class TestPuntaAPunta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not informe.ROOT.joinpath("aprenentatge", "models", "victoria_xgb.json").exists():
            raise unittest.SkipTest("cal el model: python -m aprenentatge.entrenar_victoria")
        cls.report = informe.build_report({"id": "prova", "log": LOG}, jugador="Ana")

    def test_dades(self):
        r = self.report
        self.assertEqual((r["jo"], r["resultat"]), ("p1", "derrota"))
        self.assertEqual(len(r["punts"]), 9)                     # inici dels 8 torns i el final
        self.assertTrue(r["punts"][-1]["final"])
        self.assertTrue(all(0 <= p["win"] <= 100 for p in r["punts"]))
        self.assertEqual((r["resum"]["sort_a_favor"], r["resum"]["sort_en_contra"]), (1, 3))
        self.assertTrue(r["titular"][0].startswith("Has perdut en 8 torns"))
        for m in r["moments"]:
            if m["parts"]:
                self.assertAlmostEqual(sum(m["parts"].values()), m["canvi"], delta=0.35)

    def test_pagina(self):
        page = render(self.report)
        self.assertIn("Derrota", page)
        self.assertIn('id="torn-8"', page)

    def test_anonim(self):
        r = informe.build_report({"id": "prova", "log": LOG}, jugador="p1", anonymous=True)
        page = render(r)
        self.assertNotIn("Bernat", page)
        self.assertNotIn("prova", r["partida"]["id"])
        self.assertNotIn("Ana", page.replace("Analitza", ""))


if __name__ == "__main__":
    unittest.main()
