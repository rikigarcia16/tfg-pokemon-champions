"""Proves de l'informe de VGC: el narrador de dobles, refer un combat, jutjar les decisions i la pàgina.

    python -m unittest vgc.test_informe

El combat de prova es juga aquí mateix amb el motor (no cal cap repetició ni el servidor). Les proves que
necessiten els models entrenats (aprenentatge/models, fora de git) se salten si no hi són.
"""

from __future__ import annotations

import json
import unittest

import numpy as np
from poke_env.teambuilder import ConstantTeambuilder

from vgc.conjunts import EQUIPS
from vgc.informe import accions, diferencia, equip_portat, explica, frase, noms_locals
from vgc.narrador import narra
from vgc.qualitat import CONFIANCA, Cas, _encaixen, ajusta, amb_la_triada, casos_locals, casos_publics, corregeix, efectes, realista, refa
from vgc.test_vgc import AMB_MODELS, FULLS, INICI

TORN = """|move|p1a: Incineroar|Fake Out|p2b: Sneasler
|-resisted|p2b: Sneasler
|-damage|p2b: Sneasler|85/100
|move|p2a: Charizard|Heat Wave|p1a: Incineroar|[spread] p1a,p1b
|-crit|p1b: Rillaboom
|-supereffective|p1b: Rillaboom
|-resisted|p1a: Incineroar
|-damage|p1a: Incineroar|80/100
|-damage|p1b: Rillaboom|0 fnt
|faint|p1b: Rillaboom
|cant|p2b: Sneasler|flinch
|
|upkeep
|switch|p1b: Garchomp|Garchomp, L50, M|100/100
|turn|2
|-singleturn|p2a: Charizard|Protect
|move|p2a: Charizard|Protect|p2a: Charizard
|move|p1b: Garchomp|Rock Slide|p2a: Charizard|[spread] p2b
|-activate|p2a: Charizard|move: Protect
|-enditem|p2b: Sneasler|Chople Berry|[eat]
|-enditem|p2b: Sneasler|Chople Berry|[weaken]
|-damage|p2b: Sneasler|50/100
|cant|p2b: Sneasler|flinch
|move|p1a: Incineroar|Knock Off|p2b: Sneasler|[miss]
|-miss|p1a: Incineroar|p2b: Sneasler
|
|upkeep
|turn|3"""


class Narrador(unittest.TestCase):
    """El que passa a cada torn, en frases."""

    @classmethod
    def setUpClass(cls):
        cls.esdev, cls.sort = narra((INICI + "\n" + TORN).split("\n"))
        cls.textos = {t: [e["text"] for e in evs] for t, evs in cls.esdev.items()}

    def test_un_moviment_que_toca_dos_pokemon(self):
        """Cada objectiu, amb el que li ha passat a ell: el crític i el KO són només de Rillaboom."""
        t = next(x for x in self.textos[1] if "Heat Wave" in x)
        incineroar, rillaboom = sorted(t.split(": ", 1)[1].split("; "))        # Incineroar va davant
        self.assertIn("−20%, poc eficaç", incineroar)
        self.assertNotIn("crític", incineroar)
        self.assertTrue(all(x in rillaboom for x in ("−100%", "molt eficaç", "cop crític", "es debilita")), rillaboom)

    def test_protect_i_objectiu(self):
        t = next(x for x in self.textos[2] if "Rock Slide" in x)
        self.assertIn("es protegeix", t)
        self.assertIn("−35%", t)

    def test_la_baia_surt_un_cop(self):
        self.assertEqual(sum("Chople Berry" in x for x in self.textos[2]), 1)

    def test_sort(self):
        """El crític, la fallada i recular per Rock Slide són sort; recular per Fake Out, no."""
        quins = {t: sorted((x["a_favor"], x["text"].split(" ")[0]) for x in xs) for t, xs in self.sort.items()}
        self.assertEqual(quins.get(1), [("p2", "Cop")])
        self.assertEqual([k for k, _ in quins[2]], ["p1", "p2"])


class Paraules(unittest.TestCase):
    MEUS, SEUS = ["Incineroar", "Basculegion", "Regirock"], ["Staraptor", "Glimmora"]

    def test_frase(self):
        self.assertEqual(accions("move fakeout 2, switch 3", self.MEUS, self.SEUS),
                         ["Fake Out d'Incineroar a Glimmora", "canviar Basculegion per Regirock"])
        self.assertEqual(frase("move heatwave mega, pass", ["Charizard"], self.SEUS), "Heat Wave de Charizard (mega)")
        self.assertEqual(frase("move protect, move coaching -1", self.MEUS, self.SEUS),
                         "Protect d'Incineroar i Coaching de Basculegion al seu company Incineroar")

    def test_noms_dels_jugadors(self):
        """El servidor desa els noms en minúscules; tal com es van escriure són a les entrades del combat."""
        entrades = [">start {}", '>player p1 {"name":"Júlia R.","team":""}', '>player p2 {"avatar":"2"}', ">p1 team 1234"]
        self.assertEqual(noms_locals({"players": ["juliar", "tfgagentvgc"], "inputLog": entrades}), {"p1": "Júlia R.", "p2": "tfgagentvgc"})

    def test_el_mateix_pokemon_als_dos_costats(self):
        """Si tots dos en porten un d'igual, es diu de qui és l'objectiu."""
        seus = ["Incineroar", "Garchomp"]
        self.assertEqual(frase("move closecombat 1, move wavecrash 2", self.MEUS, seus),
                         "Close Combat d'Incineroar a l'Incineroar rival i Wave Crash de Basculegion a Garchomp")
        self.assertEqual(frase("move flareblitz 1, pass", seus, self.MEUS, rival=True), "Flare Blitz d'Incineroar al teu Incineroar")

    def test_diferencia(self):
        """Quan només canvia el que fa un dels dos, només es parla d'aquest."""
        a, b = diferencia("move fakeout 2, move wavecrash 1", "move protect, move wavecrash 1", self.MEUS, self.SEUS)
        self.assertEqual((a, b), ("Fake Out d'Incineroar a Glimmora", "Protect d'Incineroar"))

    def test_explica(self):
        def efecte(cau_seu=0.0, cau_meu=0.0, tailwind=0.0):
            m = lambda nom, cau: {"nom": nom, "ps": 1.0, "estat0": "", "perd": cau, "cau": cau, "estats": {}}
            return {"jo": {"a": m("Incineroar", cau_meu)}, "rival": {"b": m("Glimmora", cau_seu)}, "tailwind_jo": tailwind, "tailwind_rival": 0.0, "trickroom": 0.0}
        self.assertEqual(explica(efecte(cau_seu=0.1), efecte(cau_seu=0.9)),
                         ["Amb la millor opció, Glimmora del rival queia el 90% de les vegades; amb la teva, el 10% de les vegades."])
        self.assertIn("Incineroar queia sempre; amb la millor opció, mai", explica(efecte(cau_meu=1.0), efecte())[0])
        self.assertIn("Tailwind", explica(efecte(), efecte(tailwind=1.0))[0])
        self.assertIn("No ve del que passa en aquest torn".lower()[3:], explica(efecte(), efecte())[0].lower())


class Jugades(unittest.TestCase):
    OPS = [{"t": "move fakeout 1", "mov": "fakeout"}, {"t": "move fakeout 2", "mov": "fakeout"},
           {"t": "move heatwave", "mov": "heatwave"}, {"t": "move heatwave mega", "mov": "heatwave", "mega": True}, {"t": "switch 3"}]

    def test_quina_opcio_es_va_fer(self):
        self.assertEqual(_encaixen(self.OPS, "move fakeout +2"), [1])
        self.assertEqual(_encaixen(self.OPS, "move fakeout 2", qualsevol=True), [0, 1])        # no se sap a qui anava
        self.assertEqual(_encaixen(self.OPS, "move heatwave mega"), [3])
        self.assertEqual((_encaixen(self.OPS, "switch 4"), _encaixen(self.OPS, None), _encaixen([], "pass")), ([], None, []))

    def test_efectes(self):
        """La vida que perd cada un, si cau i l'estat que li queda, de mitjana."""
        costat = lambda ps, estat="": {"camp": [["Incineroar", ps, estat], None], "banc": [["Regirock", 1.0, ""]], "c": {}}
        ara = {"p1": costat(1.0), "p2": costat(0.5), "tr": 0}
        fotos = [(1.0, {"p1": costat(0.5, "brn"), "p2": costat(0.0), "tr": 5}), (3.0, {"p1": costat(1.0), "p2": costat(0.5), "tr": 5})]
        e = efectes(ara, fotos, "p1")
        self.assertAlmostEqual(e["jo"]["incinero"]["perd"], 0.125)
        self.assertAlmostEqual(e["jo"]["incinero"]["estats"]["brn"], 0.25)
        self.assertAlmostEqual(e["rival"]["incinero"]["cau"], 0.25)
        self.assertEqual((e["trickroom"], e["jo"]["regirock"]["perd"]), (1.0, 0.0))

    def test_punts(self):
        """De la diferència amb la millor es compta la part que es perd de veritat, i els percentatges quadren."""
        d = corregeix({"valor_millor": 0.6, "triada": "x", "valor_triada": 0.45})
        self.assertAlmostEqual(d["pct_millor"] - d["pct_triada"], d["perdua"])
        self.assertAlmostEqual(d["perdua"], 100 * CONFIANCA * float(realista(0.6) - realista(0.45)))
        self.assertTrue(0 < d["precisio"] < 100)
        self.assertNotIn("pct_amb_rival", d)
        self.assertEqual(corregeix({"valor_millor": 0.6, "triada": "x", "valor_triada": 0.6})["precisio"], 100)
        self.assertTrue(0 < float(realista(0.0)) < 0.02 and 0.98 < float(realista(1.0)) < 1)

    def test_jugada_del_rival(self):
        """El que canvia la jugada del rival es mesura contra el que s'esperava d'ell, sense barrejar-hi la correcció."""
        d = {"valor_millor": 0.6, "triada": "x", "valor_triada": 0.45, "un_torn": (0.58, 0.44)}
        igual, pitjor = (corregeix({**d, "valor_amb_rival": v}) for v in (0.44, 0.30))
        self.assertAlmostEqual(igual["pct_amb_rival"], igual["pct_triada"])
        self.assertAlmostEqual(pitjor["pct_amb_rival"], pitjor["pct_triada"] - 100 * float(realista(0.44) - realista(0.30)))

    def test_calibratge(self):
        """Amb partides inventades en què se sap quina part es perd de veritat, ajusta la troba."""
        rng = np.random.default_rng(1)
        ids, millor = np.repeat(np.arange(400), 20), rng.uniform(0.2, 0.9, 8000)
        triada = millor * rng.uniform(0.4, 1, 8000)
        guanya = (rng.random(8000) < amb_la_triada(millor, triada, 0.3, 0.5)).astype(float)
        r, q, perdua = ajusta(millor, triada, guanya, ids)
        for nom, real in (("optimisme", 0.3), ("confianca", 0.5)):
            valor, baix, alt = r[nom]
            self.assertTrue(baix <= real <= alt and alt - baix < 0.4, (nom, r[nom]))
        self.assertTrue((perdua >= 0).all() and (np.abs(q - amb_la_triada(millor, triada, 0.3, 0.5)) < 0.08).all())


class CombatLocal(unittest.TestCase):
    """Un combat jugat aquí, amb el format amb què el desa el servidor."""

    @classmethod
    def setUpClass(cls):
        equips = [(EQUIPS / f"vgc{n}.txt").read_text(encoding="utf-8") for n in ("01", "12")]
        entrades = ['>start {"formatid":"gen9championsvgc2026regmd","seed":"sodium,00112233445566778899aabbccddeeff"}']
        for i, (nom, text) in enumerate(zip(("Anna", "Biel"), equips), 1):
            entrades.append(f">player p{i} " + json.dumps({"name": nom, "team": ConstantTeambuilder(text).yield_team()}))
        entrades += [">p1 team 1, 2, 3, 4", ">p2 team 1, 2, 3, 4"] + [">p1 default", ">p2 default"] * 60
        cls.entrades, cls.equips, cls.fet = entrades, equips, refa(entrades)

    def test_el_mateix_combat_cada_cop(self):
        self.assertNotIn("error", self.fet)
        self.assertTrue(self.fet["acabat"])
        self.assertIn(self.fet["guanya"], ("p1", "p2"))
        sense_hora = lambda f: [[x for x in p[k]["linies"] if not x.startswith("|t:|")] for p in f["passos"] for k in ("p1", "p2")]
        self.assertEqual(sense_hora(self.fet), sense_hora(refa(self.entrades)))

    def test_cadascu_veu_el_que_veia(self):
        """Del rival, la vida en percentatge i cap petició seva."""
        linies = [x for p in self.fet["passos"] for x in p["p1"]["linies"]]
        vides = [x.split("|")[3].split(" ")[0] for x in linies if x.startswith("|-damage|p2")]
        self.assertTrue(vides and all(v == "0" or v.endswith("/100") for v in vides), vides[:5])
        self.assertTrue(all(p["p1"]["peticio"] is None or p["p1"]["peticio"]["side"]["id"] == "p1" for p in self.fet["passos"]))

    def test_error_si_les_tries_no_valen(self):
        self.assertIn("error", refa([]))
        curt = refa(self.entrades[:5] + [">p1 move inventat, move inventat", ">p2 default"])       # sense dir res vàlid: la que tria el joc
        self.assertEqual(curt["passos"][1]["tries"]["p1"], "move inventat, move inventat")
        self.assertGreater(len(curt["passos"][2]["p1"]["linies"]), 3)

    @unittest.skipUnless(AMB_MODELS, "falten els models (python -m vgc.entrenar, python -m vgc.politica)")
    def test_informe_sencer(self):
        """De les entrades del servidor a la pàgina: decisions, moments que sumen i cap dada que falti."""
        from aprenentatge.informe_html import render
        from vgc.informe import construeix
        equip = lambda text: [{"name": m["especie"], "species": m["especie"], "item": m["objecte"], "ability": m["habilitat"], "moves": m["moviments"],
                               "nature": m["natura"], "evs": m["punts"]} for m in __import__("vgc.conjunts", fromlist=["x"]).llegeix_equip(text)]
        r = construeix({"id": "battle-prova-1", "players": ["Anna", "Biel"], "inputLog": self.entrades, "p1team": equip(self.equips[0]),
                        "p2team": equip(self.equips[1])}, "Anna", processos=2)
        self.assertEqual(r["resultat"], "victoria" if self.fet["guanya"] == "p1" else "derrota")
        self.assertTrue(r["decisions"])
        for d in r["decisions"]:
            self.assertAlmostEqual(d["valor_millor"] - d["valor_triada"], d["perdua"], delta=0.11)
            self.assertTrue(any(a["triada"] for a in d["alternatives"]) and any(a["millor"] for a in d["alternatives"]), d)
            self.assertTrue(all(a["valor"] <= d["valor_millor"] + 0.11 for a in d["alternatives"]))
        for m in r["moments"]:
            if m["parts"]:
                self.assertAlmostEqual(sum(m["parts"].values()), m["canvi"], delta=0.3)
        self.assertEqual(r["resum"]["encerts"], sum(d["valoracio"] in ("la millor", "bona") for d in r["decisions"]))     # les que no porten marca
        self.assertEqual([x["portat"] for x in r["equips"]["jo"]], [True] * 4 + [False] * 2)
        html = render(r)
        self.assertIn("a dobles hi ha més de cent combinacions", html.lower())
        self.assertNotIn("Champions BSS", html)          # cap text de l'informe d'individuals


@unittest.skipUnless(AMB_MODELS, "falten els models (python -m vgc.entrenar, python -m vgc.politica)")
class Jutjar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vgc.cervell import Ajustos
        from vgc.qualitat import SEGON, Jutge
        cls.jutge = Jutge(Ajustos(segon=SEGON, processos=2))
        cls.jutge.nou("p1", [])

    @classmethod
    def tearDownClass(cls):
        cls.jutge.motor.tanca()

    def cas(self, torn: str) -> Cas:
        casos, _ = casos_publics(INICI.replace("|start\n", FULLS + "\n|start\n") + "\n" + torn)
        return casos["p1"][-1]

    def test_deixar_escapar_un_ko(self):
        """Amb els dos rivals a punt de caure i cops amb prioritat, protegir-se i canviar val menys que atacar."""
        feble = ("|-fieldstart|move: Grassy Terrain|[from] ability: Grassy Surge|[of] p1b: Rillaboom\n"
                 "|-damage|p2a: Charizard|3/100\n|-damage|p2b: Sneasler|3/100\n|turn|2\n")
        c = self.cas(feble + "|move|p1a: Incineroar|Protect|p1a: Incineroar\n|switch|p1b: Primarina|Primarina, L50, F|100/100\n"
                     "|move|p2a: Charizard|Heat Wave|p1a: Incineroar|[spread] p1b\n|-damage|p1b: Primarina|90/100\n"
                     "|move|p2b: Sneasler|Close Combat|p1b: Primarina\n|-damage|p1b: Primarina|50/100\n|\n|upkeep\n|turn|3")
        self.assertEqual((c.feta, c.rival), (["move protect", "switch 3"], ["move heatwave", "move closecombat 2"]))
        x = self.jutge.jutja(c)
        self.assertEqual(x["triada"], "move protect, switch 3")
        self.assertGreater(x["valor_millor"] - x["valor_triada"], 0.05)
        cauen = [max(m["cau"] for m in x[f"efecte_{q}"]["rival"].values()) for q in ("millor", "triada")]
        self.assertGreater(cauen[0], cauen[1] + 0.2)             # el rival encara es pot protegir
        self.assertTrue(0 <= x["valor_amb_rival"] <= 1)
        self.assertEqual(x["opcions"][0][0], x["millor"])
        self.assertIn(x["triada"], [q for q, _ in x["opcions"]])

    def test_objectiu_dubtos(self):
        """Si el rival fa Follow Me no se sap a qui anava el cop: es jutja la millor de les que encaixen."""
        c = self.cas("|move|p2a: Charizard|Follow Me|p2a: Charizard\n|move|p1a: Incineroar|Knock Off|p2a: Charizard\n"
                     "|-damage|p2a: Charizard|60/100\n|move|p1b: Rillaboom|Grassy Glide|p2a: Charizard\n|-damage|p2a: Charizard|40/100\n|\n|upkeep\n|turn|2")
        self.assertEqual(c.qualsevol, (0, 1))
        x = self.jutge.jutja(c)
        self.assertFalse(x["sabuda"])
        self.assertTrue(x["triada"].startswith("move knockoff") and "grassyglide" in x["triada"])

    def test_moviment_del_rival_que_ningu_esperava(self):
        """El rival fa un moviment que no es coneixia: es posa a la situació per saber què valia la jugada."""
        c = self.cas("|move|p1a: Incineroar|Knock Off|p2a: Charizard\n|-damage|p2a: Charizard|60/100\n"
                     "|move|p1b: Rillaboom|Wood Hammer|p2b: Sneasler\n|-damage|p2b: Sneasler|60/100\n"
                     "|move|p2a: Charizard|Flamethrower|p1b: Rillaboom\n|-damage|p1b: Rillaboom|5/100\n"
                     "|move|p2b: Sneasler|Protect|p2b: Sneasler\n|\n|upkeep\n|turn|2")
        self.assertIn("flamethrower", c.vist["costats"]["p2"]["mons"][0]["moviments"])
        self.assertNotIn("flamethrower", c.s["costats"]["p2"]["mons"][0]["moviments"])
        self.assertIsNotNone(self.jutge.jutja(c)["valor_amb_rival"])


class Casos(unittest.TestCase):
    def test_tries_del_servidor(self):
        """El que va triar surt de les entrades, encara que el Pokémon caigui abans de moure's."""
        class Fals:
            @staticmethod
            def _legal(_):
                return lambda lloc, o: True
        equips = [(EQUIPS / f"vgc{n}.txt").read_text(encoding="utf-8") for n in ("01", "12")]
        entrades = ['>start {"formatid":"gen9championsvgc2026regmd","seed":"sodium,00112233445566778899aabbccddeeff"}']
        for i, (nom, text) in enumerate(zip(("Anna", "Biel"), equips), 1):
            entrades.append(f">player p{i} " + json.dumps({"name": nom, "team": ConstantTeambuilder(text).yield_team()}))
        entrades += [">p1 team 1, 2, 3, 4", ">p2 team 1, 2, 3, 4"] + [">p1 default", ">p2 default"] * 4
        fet = refa(entrades)
        from vgc.conjunts import llegeix_equip
        casos, b = casos_locals(fet["passos"], "p1", equip_portat([{"species": m["especie"], "item": m["objecte"], "ability": m["habilitat"],
                                "moves": m["moviments"], "nature": m["natura"], "evs": m["punts"]} for m in llegeix_equip(equips[0])]), Fals)
        self.assertEqual([c.torn for c in casos], list(range(1, len(casos) + 1)))
        self.assertGreaterEqual(b.torn, 2)
        self.assertTrue(any(casos[0].feta), casos[0].feta)
        self.assertEqual([m["vist"] for m in casos[0].s["costats"]["p1"]["mons"]], [True] * 4)      # del seu equip ho sap tot


if __name__ == "__main__":
    unittest.main()
