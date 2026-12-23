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
from aprenentatge.informe import (decision_label, explain, mon_ref, narrate, parse_choices, parse_picks, per,
                                  row_action, server_battle, server_teams, turn_action)
from aprenentatge.informe_html import loss_text, plain, render, rich, shown_events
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


# Quan cau el Primarina, l'Ana fa entrar el Mawile davant d'un Heatran, i el Garchomp era molt millor
LOG_KO = """|player|p1|Ana|1|
|player|p2|Bernat|2|
|teamsize|p1|3
|teamsize|p2|3
|gen|9
|tier|[Gen 9 Champions] BSS Reg M-D
|poke|p1|Primarina, L50, F|
|poke|p1|Mawile, L50, F|
|poke|p1|Garchomp, L50, M|
|poke|p2|Heatran, L50, M|
|poke|p2|Rotom-Wash, L50|
|poke|p2|Gengar, L50, M|
|teampreview|3
|
|start
|switch|p1a: Primarina|Primarina, L50, F|100/100
|switch|p2a: Heatran|Heatran, L50, M|100/100
|turn|1
|
|move|p2a: Heatran|Flash Cannon|p1a: Primarina
|-supereffective|p1a: Primarina
|-damage|p1a: Primarina|0 fnt
|faint|p1a: Primarina
|
|upkeep
|switch|p1a: Mawile|Mawile, L50, F|100/100
|turn|2
|
|move|p2a: Heatran|Magma Storm|p1a: Mawile
|-supereffective|p1a: Mawile
|-damage|p1a: Mawile|0 fnt
|faint|p1a: Mawile
|
|upkeep
|switch|p1a: Garchomp|Garchomp, L50, M|100/100
|turn|3
|
|move|p1a: Garchomp|Earthquake|p2a: Heatran
|-supereffective|p2a: Heatran
|-damage|p2a: Heatran|0 fnt
|faint|p2a: Heatran
|
|upkeep
|switch|p2a: Rotom|Rotom-Wash, L50|100/100
|turn|4
|
|-message|Ana forfeited.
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

    def test_el_ko_no_es_repeteix(self):
        """El text del cop ja diu «es debilita»: el KO surt a la llista només si ve d'una altra cosa."""
        events, _ = narrate(LOG)
        self.assertTrue(next(e for e in events[1] if e["tipus"] == "debilitat")["ja_dit"])
        shown = shown_events({"esdeveniments": events[1]})
        self.assertEqual(sum("es debilita" in e["text"] for e in shown), 1)
        log = LOG.replace("|-damage|p1a: Garchomp|52/100|[from] brn",
                          "|-damage|p1a: Garchomp|0 fnt|[from] brn\n|faint|p1a: Garchomp")
        shown = shown_events({"esdeveniments": narrate(log)[0][2]})
        self.assertEqual([plain(e["text"], "p1") for e in shown if "debilita" in e["text"]], ["Garchomp es debilita"])

    def test_enverinat_en_entrar(self):
        """El log no diu que el verí ve de les Toxic Spikes: es dedueix perquè surt just en entrar."""
        poison = "|switch|p2a: Rotom|Rotom-Wash, L50|100/100"
        log = LOG.replace(poison, poison + "\n|-status|p2a: Rotom|psn")
        text = lambda log: next(plain(e["text"], "p1") for e in narrate(log)[0][1] if e["tipus"] == "estat")  # noqa: E731
        self.assertEqual(text(log), "Rotom-Wash del rival queda enverinat")
        trap = "|turn|1\n|-sidestart|p2: Bernat|move: Toxic Spikes"
        self.assertEqual(text(log.replace("|turn|1", trap, 1)), "Rotom-Wash del rival queda enverinat (Toxic Spikes)")
        gone = trap + "\n|-sideend|p2: Bernat|Toxic Spikes|[from] move: Rapid Spin"
        self.assertEqual(text(log.replace("|turn|1", gone, 1)), "Rotom-Wash del rival queda enverinat")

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

    def test_per(self):
        self.assertEqual([per(x) for x in ("el Pokémon", "els crítics", "la sort", "elecció")],
                         ["pel Pokémon", "pels crítics", "per la sort", "per elecció"])

    def test_valoracio(self):
        self.assertEqual(decision_label(0.0, True), ("la millor", "✓"))
        self.assertEqual(decision_label(0.3, False), ("la millor", "✓"))     # pràcticament igual
        self.assertEqual(decision_label(3.0, False), ("bona", ""))
        self.assertEqual(decision_label(5.0, False), ("imprecisió", "?!"))
        self.assertEqual(decision_label(10.0, False), ("error", "?"))
        self.assertEqual(decision_label(14.9, False), ("error", "?"))
        self.assertEqual(decision_label(15.0, False), ("errada greu", "??"))

    def test_perdua(self):
        self.assertEqual(loss_text(4.96, 1), "−4,9")     # no −5,0: no arriba a imprecisió
        self.assertEqual(loss_text(14.7), "−14")         # no −15: no arriba a errada greu
        self.assertEqual(loss_text(15.9), "−16")
        self.assertEqual(loss_text(18.0), "−18")
        self.assertEqual(loss_text(0.02, 1), "0")

    def test_resum_i_targeta_diuen_la_mateixa_perdua(self):
        for perdua, punts in ((17.6, 18), (14.7, 14)):
            r = minimal_report("Ana")
            r["decisions"][0]["perdua"] = perdua
            self.assertIn(f"({punts} punts menys)", informe.headline(r)[-1])
            self.assertEqual(loss_text(perdua), f"−{punts}")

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
        # quan passa sempre no es diu «un 100% de les vegades», i quan no passa mai, «no»
        self.assertEqual(explain("Greninja", "Heatran", e(estat_jo=1.0, estat_jo_quin="psn"), e(), entry=True),
                         ["Amb Greninja et quedaves enverinat (sempre); amb Heatran, no."])
        self.assertEqual(explain("Surf", "Roost", e(estat_jo=0.7, estat_jo_quin="brn"),
                                 e(estat_jo=0.2, estat_jo_quin="brn")),
                         ["Amb Surf et quedaves cremat (un 70% de les vegades); amb Roost, un 20%."])
        reasons = explain("Protect", "Earthquake", e(), e(ko_fet=0.8, dany_fet=0.6))
        self.assertTrue(reasons[0].startswith("Earthquake tenia un 80% de probabilitat de debilitar"))
        self.assertEqual(explain("Earthquake", "Swords Dance", e(), e(millores={"atk": 2.0})),
                         ["Swords Dance et pujava l'Atac (+2) per als torns següents."])
        # si el Pokémon pot caure o marxar, la millora és la de debò (+2) i no la mitjana (+1)
        self.assertEqual(explain("Leech Life", "Swords Dance", e(), e(millores={"atk": 1.0}, millores_p={"atk": 0.5})),
                         ["Swords Dance et pujava l'Atac (+2) per als torns següents, un 50% de les vegades."])
        for trap, name, effect in (("stealthrock", "Stealth Rock", "perdia vida"),
                                   ("toxicspikes", "Toxic Spikes", "quedava enverinat")):
            self.assertEqual(explain("Earthquake", name, e(), e(trampes={trap: 1.0})),
                             [f"Amb {name}, cada Pokémon que el rival fes entrar {effect}."])
        self.assertTrue(explain("A", "B", e(), e())[0].startswith("La diferència no ve"))
        # 1,0 − 0,8 dona 0,1999... amb decimals: també arriba als 20 punts que calen per dir-ho
        reasons = explain("Surf", "Ice Beam", e(ko_fet=0.8), e(ko_fet=1.0))
        self.assertTrue(reasons[0].startswith("Ice Beam tenia un 100% de probabilitat"))

    def test_perque_de_qui_entra(self):
        e = self.effect
        self.assertEqual(explain("Heatran", "Gengar", e(ko_rebut=0.8), e(), entry=True),
                         ["Amb Heatran tenies un 80% de probabilitat de perdre un Pokémon; amb Gengar, un 0%."])
        self.assertIn("contra el Pokémon del rival", explain("Heatran", "Gengar", e(), e(), entry=True)[0])

    def test_vida_perduda_quan_entra_un_pokemon_no_vist(self):
        """Un Pokémon del rival que encara no s'havia vist entra sencer: l'equip no ha guanyat vida."""
        from types import SimpleNamespace
        mon = lambda hp: SimpleNamespace(hp=hp, fainted=hp == 0)      # noqa: E731
        before = SimpleNamespace(mons=[mon(0.55)])
        self.assertAlmostEqual(informe._lost(before, SimpleNamespace(mons=[mon(0), mon(1.0)])), 0.55)
        self.assertAlmostEqual(informe._lost(before, SimpleNamespace(mons=[mon(0.3)])), 0.25)

    def test_canviar_no_es_una_millora(self):
        """Qui surt amb −2 d'Atac Especial el deixa enrere, però el que entra no en guanya 2."""
        from types import SimpleNamespace

        def side(species, **boosts):
            mon = SimpleNamespace(species=species, preview_species=species.replace("-Mega", ""))
            return SimpleNamespace(active=mon, boosts=boosts)
        before = side("Garchomp", atk=1, spa=-2)
        self.assertEqual(informe._gains(before, side("Golisopod", spa=0)), {})
        self.assertEqual(informe._gains(before, side("Zacian", atk=1)), {})                  # ja en tenia un
        self.assertEqual(informe._gains(before, side("Garchomp-Mega", atk=3, spa=-2)), {"atk": 2})
        self.assertEqual(informe._gains(side("Garchomp"), side("Zacian", atk=1)), {"atk": 1})

    def test_perque_al_torn_seguent(self):
        """Una jugada de preparació s'explica pel que dona al torn següent."""
        e = self.effect
        c, b = e(ko_fet=0.1, ko_fet_2=0.35, ko_rebut_2=0.5), e(ko_fet_2=0.9, ko_rebut_2=0.45, millores={"atk": 2.0})
        reasons = explain("Earthquake", "Swords Dance", c, b)
        self.assertEqual(reasons[0], "Comptant també el torn següent, amb Swords Dance tenies un 90% de probabilitat "
                                     "de debilitar un Pokémon del rival; amb Earthquake, un 35%.")
        self.assertIn("pujava l'Atac (+2)", reasons[1])
        # Si ja es veu al primer torn, no es repeteix; i la vida només es diu si no hi ha res més
        once = explain("A", "B", e(ko_fet=0.0, ko_fet_2=0.1), e(ko_fet=0.6, ko_fet_2=0.8))
        self.assertEqual(len(once), 1)
        self.assertNotIn("següent", once[0])
        hp = explain("A", "B", e(dany_fet_2=0.3, dany_rebut_2=0.5), e(dany_fet_2=0.55, dany_rebut_2=0.5))
        self.assertEqual(hp, ["Comptant també el torn següent, amb B el rival acabava amb un 25% menys de vida "
                              "que amb A."])


class TestQueHaPassat(unittest.TestCase):
    """Un torn millor o pitjor del previst: es diu què ha passat i què se n'esperava."""

    @staticmethod
    def facts(entra="", **sides):
        base = {"vida": 0.3, "vida_prevista": 0.3, "caigut": "", "p_caure": 0.0}
        return {side: base | sides.get(side, {}) for side in ("jo", "rival")} \
            | {"entra_rival": entra, "queden": ["Garchomp", "Gengar"]}

    def test_frases(self):
        f = self.facts
        for facts, better, text in (
                (f(jo={"caigut": "Garchomp", "p_caure": 0.2}), False,
                 "Garchomp ha caigut, i només queia el 20% de les vegades"),
                (f(jo={"caigut": "Garchomp", "p_caure": 0.0}), False, "Garchomp ha caigut, i no s'esperava"),
                (f(rival={"caigut": "Gengar", "p_caure": 0.64}), True,
                 "Gengar ha caigut, i queia el 64% de les vegades"),
                (f(rival={"p_caure": 0.85}), False,
                 "el rival no ha perdut cap Pokémon, i en perdia un el 85% de les vegades"),
                (f(jo={"p_caure": 0.6}), True, "no has perdut cap Pokémon, i en perdies un el 60% de les vegades"),
                # si no ha passat, no podia ser segur: el simulador no ho sap tot del rival
                (f(jo={"p_caure": 1.0}), True, "no has perdut cap Pokémon, i semblava segur que en perdries un"),
                (f(rival={"p_caure": 0.997}), False,
                 "el rival no ha perdut cap Pokémon, i semblava segur que en perdria un"),
                (f(jo={"vida": 0.62, "vida_prevista": 0.3}), False,
                 "has perdut un 62% de vida, i se n'esperava un 30%"),
                (f(rival={"vida": 0.05, "vida_prevista": 0.4}), False,
                 "el rival només ha perdut un 5% de vida, i se n'esperava un 40%"),
                (f(jo={"vida": 0.0, "vida_prevista": 0.4}), True, "no has perdut vida, i se n'esperava un 40%"),
                (f(rival={"vida": 0.25, "vida_prevista": -0.06}), True,
                 "el rival ha perdut un 25% de vida, i no se n'esperava gens"),
                (f(rival={"vida": -0.17, "vida_prevista": 0.06}), False,
                 "el rival ha recuperat un 17% de vida, i s'esperava que en perdés un 6%"),
                (f(jo={"vida": -0.5, "vida_prevista": -0.25}), True,
                 "has recuperat un 50% de vida, i no se n'esperava tanta"),
                (f(jo={"caigut": "Gengar", "p_caure": 0.9}, rival={"vida": 0, "vida_prevista": 0.4})
                 | {"abans": {"jo": True}}, False,
                 "Gengar ha caigut abans de moure's, i s'esperava que el rival perdés un 40% de vida"),
                (f(rival={"caigut": "Gengar", "p_caure": 0.9}, jo={"vida": 0, "vida_prevista": 0.4})
                 | {"abans": {"rival": True}}, True,
                 "Gengar ha caigut abans de moure's, i s'esperava que perdessis un 40% de vida"),
                (f("Gengar", rival={"caigut": "Heatran", "p_caure": 0.9}), True,
                 "després del KO, el rival ha fet entrar Gengar")):
            self.assertEqual(informe._surprise(facts, better), text)

    def test_si_no_es_clar_no_diu_res(self):
        self.assertEqual(informe._surprise(None, True), "")
        self.assertEqual(informe._surprise(self.facts(), True), "")
        # El que ha passat va en contra del canvi: no l'explica
        self.assertEqual(informe._surprise(self.facts(jo={"vida": 0.8, "vida_prevista": 0.3}), True), "")
        self.assertEqual(informe._surprise(self.facts(jo={"caigut": "Garchomp", "p_caure": 0.1}), True), "")

    def test_moment_sense_repartiment(self):
        """Quan no es pot repartir el canvi (no se sap què podia fer el jugador), es diu qui ha caigut."""
        down = [{"tipus": "debilitat", "costat": "p1", "pokemon": "Archaludon", "text": ""}]
        t = {"win_abans": 60.0, "win_despres": 40.0, "decisio": None, "esdeveniments": down}
        self.assertEqual(informe._moment_cause(t, None, [], "p1"), ("torn", "la caiguda d'Archaludon"))
        self.assertEqual(informe._moment_cause(t, None, [], "p2"), ("torn", "com ha anat el torn"))

    def test_moment(self):
        t = {"win_abans": 60.0, "win_despres": 40.0, "decisio": None, "entrada": None, "accio_rival": "Protect"}
        parts = {"decisio": 0.0, "rival": 1.0, "atzar": -21.0}
        facts = self.facts(jo={"vida": 0.7, "vida_prevista": 0.4})
        self.assertEqual(informe._moment_cause(t, parts, [], "p1", facts), (
            "atzar", "un torn pitjor del previst: has perdut un 70% de vida, i se n'esperava un 40%"))
        self.assertEqual(informe._moment_cause(t, parts, [], "p1"), ("atzar", "un torn pitjor del previst"))
        self.assertEqual(informe._moment_cause(t, parts, [{"a_favor": "p2"}], "p1", facts), ("atzar", "la mala sort"))
        self.assertEqual(informe._moment_cause(t, parts, [], "p1", self.facts()), (
            "atzar", "com queda la partida després del torn, amb el teu Garchomp contra el Gengar del rival"))
        self.assertIn("contra l'Archaludon del rival", informe._moment_cause(
            t, parts, [], "p1", self.facts() | {"queden": ["Garchomp", "Archaludon"]})[1])

    def test_d_una_partida(self):
        """El que diu cada torn de la partida de prova quadra amb el que hi passa."""
        from aprenentatge.qualitat import evaluate_game
        from aprenentatge.test_qualitat import DOS_KO, model_or_skip
        model = model_or_skip(self)
        seen = {d["torn"]: d["fets"] for d in evaluate_game("prova", DOS_KO, model, learn=True, me="p1",
                                                            facts=informe.turn_facts) if "fets" in d}
        self.assertTrue(seen)
        for f in seen.values():
            for side in ("jo", "rival"):
                self.assertTrue(-1.0 <= f[side]["vida_prevista"] <= 2.0 and 0 <= f[side]["p_caure"] <= 1 + 1e-9)
        fallen = [f["rival"]["caigut"] for f in seen.values() if f["rival"]["caigut"]]
        self.assertTrue(fallen)


class TestGrafica(unittest.TestCase):
    TORNS = [{"torn": 1, "win_p1": 50.0, "win_p1_despres": 60.0}, {"torn": 2, "win_p1": 60.0, "win_p1_despres": 45.0}]

    def test_valor_de_la_millor_opcio(self):
        """La gràfica és el valor de la millor opció; el model, només on no n'hi ha cap."""
        values = {1: {"valor_millor": 57.04}, 3: {"valor_millor": 30.0}}
        self.assertEqual(informe.chart_values(self.TORNS, values, "p1", finished=False), {1: (57.0, 60.0), 2: (60.0, 30.0)})
        self.assertEqual(informe.chart_values(self.TORNS, {}, "p2", finished=False), {1: (50.0, 40.0), 2: (40.0, 55.0)})

    def test_acaba_amb_el_resultat(self):
        end = [self.TORNS[0], {"torn": 2, "win_p1": 60.0, "win_p1_despres": 0.0}]
        self.assertEqual(informe.chart_values(end, {}, "p1", finished=True)[2], (60.0, 0.0))
        self.assertEqual(informe.chart_values(end, {}, "p2", finished=True)[2], (40.0, 100.0))
        self.assertEqual(informe.chart_values([], {}, "p1", finished=False), {})

    def test_parts_d_un_moment(self):
        """Les parts sumen el canvi, i la decisió és el que s'ha perdut respecte de la millor opció."""
        t = {"win_abans": 57.0, "win_despres": 40.0, "entrada": None}
        d = {"valor_millor": 57.04, "valor_triada": 50.0, "valor_amb_rival": 44.0}
        self.assertEqual(informe._moment_parts(t, d), {"decisio": -7.0, "rival": -6.0, "atzar": -4.0})
        self.assertEqual(informe._moment_parts(t, {"valor_millor": 57.0, "valor_triada": 57.0}),
                         {"decisio": 0.0, "resta": -17.0})
        self.assertIsNone(informe._moment_parts(t, {"valor_millor": 57.0}))      # no se sap què va triar
        self.assertIsNone(informe._moment_parts(t, None))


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

    TRIES = """>p1 team 1, 2, 3
>p2 team 1, 2, 3
>chat ☆Ana|hola
>p1 move earthquake
>p2 move shadowball
>p2 switch 2
>p1 move dragonclaw mega
>p2 move willowisp
>p1 switch 2
>p2 move thunderbolt
>p1 move ironhead
>p2 move hydropump
>p1 switch 3
>p1 move extremespeed
>p2 switch 3
>p1 move dragondance
>p2 move fakeout
>p1 move extremespeed
>p2 move flareblitz
>p1 switch 3
>p1 move earthquake
>p2 move flareblitz""".split("\n")

    def test_tries_de_cada_torn(self):
        """Les entrades no diuen el torn: els canvis obligats (torns 1, 4 i 7) no s'han de prendre per
        la tria del torn següent, i els triats a l'inici (torns 3 i 5) no són canvis de més."""
        c = parse_choices(self.TRIES, LOG)
        self.assertEqual(c[1], {"p1": ("move:earthquake", False), "p2": ("move:shadowball", False)})
        self.assertEqual(c[2]["p1"], ("move:dragonclaw", True))
        self.assertEqual(c[3], {"p2": ("move:thunderbolt", False)})
        self.assertEqual(c[4]["p1"], ("move:ironhead", False))          # paralitzat: al registre no surt
        self.assertEqual(c[5], {"p1": ("move:extremespeed", False)})
        self.assertEqual(c[8]["p1"], ("move:earthquake", False))        # cau abans de moure's
        # Un registre tallat (un abandonament) deixa sense tries els torns que falten, i prou.
        self.assertEqual(sorted(parse_choices(self.TRIES[:10], LOG)), [1, 2, 3])
        self.assertEqual(parse_choices([], LOG), {})

    def test_qui_no_arriba_a_moure_s(self):
        from aprenentatge.qualitat import stayed_in
        b = parse_log(LOG)
        self.assertEqual([r["torn"] for r in b.rows if stayed_in(r, "p1")], [4, 6, 8])
        self.assertEqual([r["torn"] for r in b.rows if stayed_in(r, "p2")], [])     # Gengar cau després
        side, last = b.sides["p1"], b.rows[-1]
        self.assertEqual(turn_action(last, "p1", side), "cau abans de moure's")
        self.assertEqual(turn_action(last, "p1", side, ("move:earthquake", 0)),
                         "Earthquake (ha caigut abans de moure's)")
        self.assertEqual(turn_action(b.rows[3], "p1", side), "no pot actuar")
        self.assertEqual(turn_action(b.rows[3], "p1", side, ("move:ironhead", 0)), "Iron Head (no ha pogut actuar)")
        self.assertEqual(turn_action(b.rows[4], "p2", b.sides["p2"]), "canviar a Incineroar")

    def test_fitxer(self):
        with tempfile.TemporaryDirectory() as d:
            data = {"p1team": self.SETS, "p2team": self.SETS, "inputLog": [">p1 team 4, 1, 2", ">p2 team 1, 2, 3"]}
            Path(d, "battle-x-1.json").write_text(json.dumps(data), encoding="utf-8")
            teams = server_teams(server_battle("battle-x-1", folder=Path(d)))
            self.assertEqual([s["species"] for s in teams["p1"]], ["Corviknight", "Garchomp", "Kingambit"])
            # També amb el nom del fitxer de la repetició (replays/TFGAgent - battle-x-1.html)
            self.assertIsNotNone(server_battle("TFGAgent - battle-x-1", folder=Path(d)))
            self.assertIsNone(server_battle("battle-x-2", folder=Path(d)))
            self.assertIsNone(server_teams(None))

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
         "valor_triada": 40.0, "perdua": 20.0, "precisio": 30.0, "posicio": 2, "es_la_millor": False, "entrada": False,
         "valoracio": "errada greu", "simbol": "??", "nom_triada": "Earthquake</script>", "nom_millor": "Protect",
         "alternatives": [{"accio": "Protect", "valor": 60.0, "triada": False, "millor": True},
                          {"accio": "Earthquake</script>", "valor": 40.0, "triada": True, "millor": False}],
         "rival_esperat": [{"accio": "<b>x</b>", "p": 0.9}], "per_que": ["<i>perquè</i>"]}
    turn = {"torn": 1, "win_abans": 50.0, "win_despres": 30.0, "actiu_jo": "Garchomp", "actiu_rival": "Gengar",
            "accio_jo": "Earthquake</script>", "accio_rival": "Shadow Ball", "decisio": d, "entrada": None,
            "sort": [{"a_favor": "p2", "motiu": "crític", "text": f"Cop crític de {mon_ref('p2', name)}"}],
            "esdeveniments": [{"tipus": "moviment", "costat": "p2", "text": f"{mon_ref('p2', name)} fa Shadow Ball"}]}
    return {"versio": 1, "generat": "2026-12-19 10:00",
            "partida": {"id": "battle-x-1", "format": "[Gen 9 Champions] BSS Reg M-D", "data": "2026-12-19",
                        "torns": 1, "final": "normal"},
            "jo": "p1", "rival": "p2", "noms": {"jo": name, "rival": name}, "resultat": "derrota",
            "punts": [{"torn": 1, "win": 50.0}, {"torn": 2, "win": 30.0, "final": True}],
            "torns": [turn], "inici": [], "decisions": [d],
            "moments": [{"torn": 1, "win_abans": 50.0, "win_despres": 30.0, "canvi": -20.0, "numero": 1,
                         "parts": {"decisio": -20.0, "resta": 0.0}, "causa": "decisio",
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
        # El punt de cada torn és el mateix número que surt a la decisió, el de la millor opció
        chart = {p["torn"]: p["win"] for p in r["punts"]}
        for d in r["decisions"]:
            if not d["entrada"]:
                self.assertAlmostEqual(chart[d["torn"]], d["valor_millor"], delta=0.051)
        self.assertEqual((r["resum"]["sort_a_favor"], r["resum"]["sort_en_contra"]), (1, 3))
        self.assertTrue(r["titular"][0].startswith("Has perdut en 8 torns"))
        for m in r["moments"]:
            if m["parts"]:
                self.assertAlmostEqual(sum(m["parts"].values()), m["canvi"], delta=0.35)

    def test_pagina(self):
        page = render(self.report)
        self.assertIn("Derrota", page)
        self.assertIn('id="torn-8"', page)

    def test_decisions_que_no_s_arriben_a_fer(self):
        """Sense les tries del servidor, d'un Pokémon que cau abans de moure's només es jutja si s'havia
        de quedar; amb les tries, el moviment exacte."""
        torns = {d["torn"]: d for d in self.report["decisions"] if not d["entrada"]}
        self.assertFalse(torns[4]["tria_vista"])
        self.assertEqual(torns[4]["nom_triada"], "quedar-te amb Kingambit")
        self.assertTrue(torns[4]["moviment_suposat"])
        self.assertEqual(sum(a["triada"] for a in torns[4]["alternatives"]), 1)
        self.assertNotIn(8, torns)                   # l'últim Pokémon: quedar-se era l'única opció
        choices = parse_choices(TestEquipsDelServidor.TRIES, LOG)
        teams = {"p1": TestEquipsDelServidor.SETS[:3]}
        r = informe.build_report({"id": "prova", "log": LOG}, jugador="p1", teams=teams, choices=choices)
        torns = {d["torn"]: d for d in r["decisions"] if not d["entrada"]}
        self.assertTrue(torns[4]["tria_vista"])
        self.assertEqual((torns[4]["nom_triada"], torns[4]["no_feta"]), ("Iron Head", "no ha pogut actuar"))
        self.assertEqual((torns[8]["nom_triada"], torns[8]["no_feta"]), ("Earthquake", "ha caigut abans de moure's"))
        self.assertIn("Earthquake (ha caigut abans de moure&#x27;s)", render(r))

    def test_qui_entra_despres_d_un_ko(self):
        r = informe.build_report({"id": "prova", "log": LOG_KO}, jugador="Ana")
        torn = r["torns"][0]
        d = torn["entrada"]
        self.assertEqual((d["nom_triada"], d["nom_millor"], d["caigut"]),
                         ("fer entrar Mawile", "fer entrar Garchomp", "Primarina"))
        self.assertIn(d["simbol"], ("?", "??"))
        self.assertTrue(d["per_que"])
        self.assertFalse(torn["decisio"]["entrada"])                 # l'acció del torn hi continua sent
        self.assertIsNone(r["torns"][1]["entrada"])                  # al torn 2 només quedava el Garchomp
        m = next(m for m in r["moments"] if m["torn"] == 1)
        self.assertAlmostEqual(m["parts"]["entrada"], -d["perdua"], delta=0.06)
        self.assertAlmostEqual(sum(m["parts"].values()), m["canvi"], delta=0.35)
        self.assertIn("al torn 1, després del KO, fer entrar Mawile en lloc de Garchomp "
                      f"({int(d['perdua'])} punts menys)", r["titular"][-1])
        page = render(r)
        for text in ('id="entrada-1"', 'href="#entrada-1"', "després de perdre Primarina", "Qui has fet entrar"):
            self.assertIn(text, page)

    def test_anonim(self):
        r = informe.build_report({"id": "prova", "log": LOG}, jugador="p1", anonymous=True)
        page = render(r)
        self.assertNotIn("Bernat", page)
        self.assertNotIn("prova", r["partida"]["id"])
        self.assertNotIn("Ana", page.replace("Analitza", ""))


if __name__ == "__main__":
    unittest.main()
