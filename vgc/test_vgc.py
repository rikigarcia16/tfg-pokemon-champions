"""Proves del mode VGC (dobles).

    python -m unittest vgc.test_vgc

Les que necessiten els models entrenats (aprenentatge/models, fora de git) se salten si no hi són.
"""

from __future__ import annotations

import random
import unittest

import numpy as np

from agent import dex
from vgc import suposar
from vgc.agent import Ordre, diu
from vgc.autojoc import equip_variat
from vgc.banc import ajustos, enfrontaments, equips, interval
from vgc.caracteristiques import NOMS, monotones, parells
from vgc.conjunts import Conjunts, conjunts, llegeix_equip
from vgc.entrenar import MODEL, mirada
from vgc.lector import Combat, llegeix_log
from vgc.motor import Motor
from vgc.politica import FITXER, compatibles
from vgc.situacio import foto, jugada_feta, posa_banc, que_porta, situacio

AMB_MODELS = MODEL.exists() and FITXER.exists()
INICI = """|player|p1|Anna|
|player|p2|Biel|
|teamsize|p1|4
|teamsize|p2|4
|poke|p1|Incineroar, L50, M|
|poke|p1|Rillaboom, L50, M|
|poke|p1|Garchomp, L50, M|
|poke|p1|Primarina, L50, F|
|poke|p1|Gholdengo, L50|
|poke|p1|Whimsicott, L50, F|
|poke|p2|Charizard, L50, M|
|poke|p2|Sneasler, L50, M|
|poke|p2|Basculegion, L50, M|
|poke|p2|Kingambit, L50, M|
|poke|p2|Heatran, L50, M|
|poke|p2|Farigiraf, L50, M|
|start
|switch|p1a: Incineroar|Incineroar, L50, M|100/100
|switch|p1b: Rillaboom|Rillaboom, L50, M|100/100
|switch|p2a: Charizard|Charizard, L50, M|100/100
|switch|p2b: Sneasler|Sneasler, L50, M|100/100
|turn|1"""
# Amb els fulls oberts se sap què porta tothom: així les proves del motor no depenen de cap suposició.
FULLS = """|showteam|p1|Incineroar||sitrusberry|Intimidate|fakeout,knockoff,flareblitz,protect|Careful||M|||50|]\
Rillaboom||assaultvest|GrassySurge|grassyglide,woodhammer,uturn,highhorsepower|Adamant||M|||50|]\
Garchomp||lifeorb|RoughSkin|earthquake,dragonclaw,rockslide,protect|Jolly||M|||50|]\
Primarina||throatspray|LiquidVoice|hypervoice,moonblast,haze,protect|Modest||F|||50|
|showteam|p2|Charizard||charizarditey|Blaze|heatwave,solarbeam,weatherball,protect|Modest||M|||50|]\
Sneasler||focussash|PoisonTouch|closecombat,direclaw,fakeout,protect|Jolly||M|||50|]\
Basculegion||mysticwater|Adaptability|wavecrash,lastrespects,aquajet,protect|Adamant||M|||50|]\
Kingambit||blackglasses|Pressure|kowtowcleave,suckerpunch,ironhead,protect|Adamant||M|||50|"""


def combat(mes: str = "", inici: str = INICI) -> Combat:
    b = Combat()
    for x in (inici + ("\n" + mes if mes else "")).split("\n"):
        b.llegeix(x.strip())
    return b


class Lector(unittest.TestCase):
    """L'estat públic d'un combat de dobles, línia a línia."""

    def test_camp_i_banc(self):
        b = combat()
        self.assertEqual([m.especie for m in b.costats["p2"].camp], ["Charizard", "Sneasler"])
        self.assertEqual((b.costats["p2"].vius(), b.costats["p2"].per_veure(), b.torn), (4, 2, 1))

    def test_canvi_esborra_boosts_i_mou_de_lloc(self):
        b = combat("|-boost|p1a: Incineroar|atk|2\n|-start|p1a: Incineroar|confusion\n"
                   "|switch|p1a: Garchomp|Garchomp, L50, M|100/100\n|switch|p1a: Incineroar|Incineroar, L50, M|80/100")
        m = b.costats["p1"].camp[0]
        self.assertEqual((m.nom, m.ps, m.boosts["atk"], m.volatils), ("Incineroar", 0.8, 0, {}))
        self.assertEqual([x.nom for x in b.costats["p1"].banc()], ["Garchomp"])

    def test_durades(self):
        """Tailwind dura quatre torns comptant el de començar; Trick Room, cinc, i un segon cop el treu."""
        b = combat("|-sidestart|p2: Biel|move: Tailwind\n|-fieldstart|move: Trick Room|[of] p1a: Incineroar\n|upkeep\n|turn|2")
        self.assertEqual((b.costats["p2"].condicions["tailwind"], b.torns["trickroom"]), (3, 4))
        b.llegeix("|-fieldend|move: Trick Room")
        self.assertNotIn("trickroom", b.torns)

    def test_mega(self):
        b = combat("|detailschange|p2a: Charizard|Charizard-Mega-Y, L50, M\n|-mega|p2a: Charizard|Charizard|Charizardite Y")
        c = b.costats["p2"]
        self.assertTrue(c.mega_usada)
        self.assertEqual(c.camp[0].especie, "Charizard-Mega-Y")

    def test_objecte_gastat(self):
        b = combat("|-enditem|p1b: Rillaboom|Sitrus Berry|[eat]")
        m = b.costats["p1"].camp[1]
        self.assertTrue(m.objecte_perdut and m.objecte == "Sitrus Berry")

    def test_full_obert(self):
        b = combat("|showteam|p2|Charizard||charizarditey|Blaze|heatwave,solarbeam,weatherball,protect|Modest||M|||50|")
        self.assertEqual(b.costats["p2"].full["charizard"]["moviments"], ["heatwave", "solarbeam", "weatherball", "protect"])

    def test_accions_del_torn(self):
        """El que ha fet cadascú, tal com ho diu el motor: per aprendre la política."""
        vistes = {}

        def acaba(b, accions):
            s = situacio(b, "p1", conjunts())
            vistes.update({k: [jugada_feta(accions[k], s["costats"][k], lloc, k) for lloc in (0, 1)] for k in accions})
        llegeix_log(INICI + "\n|move|p1a: Incineroar|Fake Out|p2b: Sneasler\n|move|p1b: Rillaboom|Grassy Glide|p2a: Charizard\n"
                    "|move|p2a: Charizard|Heat Wave|p1a: Incineroar|[spread] p1a,p1b\n|cant|p2b: Sneasler|flinch\n|upkeep\n|turn|2", en_accions=acaba)
        self.assertEqual(vistes["p1"], ["move fakeout 2", "move grassyglide 1"])
        self.assertEqual(vistes["p2"], ["move heatwave", None])      # Sneasler ha reculat: no se sap què volia fer


class Conjunts_(unittest.TestCase):
    """El que se suposa que porta el rival."""

    def test_equips_llegits(self):
        e = equips()
        self.assertEqual(len(e), 30)
        for nom, mons in e.items():
            self.assertEqual(len(mons), 6, nom)
            for m in mons:
                self.assertEqual(len(m["moviments"]), 4, (nom, m["especie"]))
                self.assertTrue(all(dex.move(x) for x in m["moviments"]), (nom, m["especie"]))

    def test_exclou_l_equip_del_rival(self):
        """Al banc de proves, l'agent no pot saber els conjunts exactes de l'equip contra què juga."""
        unic = llegeix_equip((__import__("vgc.conjunts", fromlist=["EQUIPS"]).EQUIPS / "vgc28.txt").read_text(encoding="utf-8"))
        dondozo = next(m for m in unic if m["especie"] == "Dondozo")
        amb, sense = Conjunts().tots("Dondozo"), Conjunts(("vgc28",)).tots("Dondozo")
        self.assertEqual(set(amb[0][1]["moviments"]), set(dondozo["moviments"]))
        self.assertNotEqual(set(sense[0][1]["moviments"]), set(dondozo["moviments"]))
        self.assertEqual(len(sense[0][1]["moviments"]), 4)

    def test_encaixa_amb_el_que_s_ha_vist(self):
        c = conjunts().probable("Incineroar", moviments=["knockoff", "taunt"], objecte="Assault Vest")
        self.assertTrue({"knockoff", "taunt"} <= set(c["moviments"]))
        self.assertEqual((c["objecte"], len(c["moviments"])), ("assaultvest", 4))

    def test_especie_mai_vista(self):
        """Els moviments d'una espècie sense dades els ha de poder aprendre, i els vistos hi han de ser."""
        for especie in ("Regirock", "Latias", "Dondozo", "Tatsugiri"):
            m = suposar.moviments(especie, ["protect"])
            self.assertEqual((len(m), len(set(m)), "protect" in m), (4, 4, True), especie)
            self.assertTrue(set(m) <= set(suposar.aprenen(especie)), especie)
            self.assertNotIn("sleeptalk", m)


class Situacions(unittest.TestCase):
    def test_no_mira_el_que_no_s_ha_vist(self):
        """Els del banc del rival que no han sortit surten marcats, i el model els veu amagats."""
        b = combat()
        s = situacio(b, "p1", conjunts())
        self.assertEqual([m["vist"] for m in s["costats"]["p2"]["mons"]], [True, True, False, False])
        self.assertEqual(foto(b)["p2"]["banc"], [["", 1.0, ""]] * 2)

    def test_no_es_nota_qui_no_surt_mai(self):
        """Al banc de qui decideix hi ha quatre Pokémon, i no s'hi veu quin no sortirà en tota la partida: qui no
        l'ha de treure gairebé sempre és que guanya, i el model faria trampa."""
        fi = combat("|switch|p1a: Garchomp|Garchomp, L50, M|100/100")
        porta = que_porta(fi.costats["p1"], conjunts())
        self.assertEqual([e for e, _ in porta[:3]], ["Incineroar", "Rillaboom", "Garchomp"])
        self.assertEqual((len(porta), len({e for e, _ in porta})), (4, 4))
        s = situacio(combat(), "p1", conjunts())
        posa_banc(s["costats"]["p1"], porta, {}, conjunts())
        self.assertEqual([(m["nom"], m["vist"]) for m in s["costats"]["p1"]["mons"]], [(n, True) for _, n in porta])
        f = mirada(foto(combat()), "p1", [e for e, _ in porta[2:]])
        self.assertEqual([x[0] for x in f["p1"]["banc"]], [e for e, _ in porta[2:]])
        x1, i = parells(f)[0], [NOMS.index(f"{q}_amagats") for q in ("jo", "riv")]
        self.assertEqual(x1[i].tolist(), [0, 2])

    def test_dues_mirades(self):
        """La situació vista per p2 són els mateixos números amb «jo» i «riv» canviats, i l'ordre dels llocs no importa."""
        f = foto(combat("|-boost|p1b: Rillaboom|atk|1\n|-damage|p2a: Charizard|40/100\n|-sidestart|p2: Biel|move: Tailwind"))
        girada = {**f, "p1": f["p2"], "p2": f["p1"]}
        x1, x2 = parells(f)
        y1, y2 = parells(girada)
        np.testing.assert_allclose(x1, y2, atol=1e-5)
        np.testing.assert_allclose(x2, y1, atol=1e-5)
        altre = {**f, "p1": {**f["p1"], "camp": f["p1"]["camp"][::-1]}, "p2": {**f["p2"], "camp": f["p2"]["camp"][::-1]}}
        np.testing.assert_allclose(parells(altre)[0], x1, atol=1e-5)

    def test_monotonia_completa(self):
        self.assertEqual(len(monotones()), len(NOMS))
        self.assertEqual(len(parells(foto(combat()))[0]), len(NOMS))


class ElMotor(unittest.TestCase):
    """Els torns que juga el motor de Showdown per a l'agent."""

    @classmethod
    def setUpClass(cls):
        cls.motor = Motor(1)
        cls.s = situacio(combat(FULLS), "p1", conjunts())
        cls.soles = cls.motor.soles(cls.s)

    @classmethod
    def tearDownClass(cls):
        cls.motor.tanca()

    def torn(self, p1: str, p2: str, llavors=(0,), s=None) -> list[dict]:
        r = self.motor.prova(s or self.s, [(p1, p2)], llavors)
        self.assertIn(0, r, (p1, p2, self.motor.errors))
        return r[0]

    @staticmethod
    def ps(f: dict, clau: str, especie: str) -> float:
        c = f[clau]
        return next((x[1] for x in [y for y in c["camp"] if y] + c["banc"] if x[0].startswith(especie)), 0.0)

    def test_fake_out_fa_recular(self):
        colpejat = self.torn("move fakeout 2, move uturn 1", "move protect, move closecombat 1")[0]
        lliure = self.torn("move knockoff 1, move uturn 1", "move protect, move closecombat 1")[0]
        self.assertGreater(self.ps(colpejat, "p1", "Incineroar"), self.ps(lliure, "p1", "Incineroar"))
        self.assertLess(self.ps(colpejat, "p2", "Sneasler"), 1.0)

    def test_protect_i_objectiu(self):
        """Protect para el cop, i cada moviment va a l'objectiu que se li diu."""
        f = self.torn("move knockoff 1, move highhorsepower 2", "move protect, move closecombat 1")[0]
        self.assertEqual(self.ps(f, "p2", "Charizard"), 1.0)
        self.assertLess(self.ps(f, "p2", "Sneasler"), 1.0)

    def test_toca_els_dos(self):
        """Heat Wave fa mal als dos rivals alhora, també al que acaba d'entrar."""
        f = self.torn("move knockoff 2, switch 3", "move heatwave, move protect")[0]
        self.assertTrue(all(0 < x[1] < 1 for x in f["p1"]["camp"]), f["p1"]["camp"])

    def test_mateixa_llavor_mateix_resultat(self):
        p = ("move knockoff 2, move woodhammer 1", "move heatwave, move closecombat 1")
        self.assertEqual(self.torn(*p, llavors=(3, 4)), self.torn(*p, llavors=(3, 4)))

    def test_jugada_impossible(self):
        """Una jugada que el servidor no acceptaria no surt al resultat."""
        self.assertEqual(self.motor.prova(self.s, [("move earthquake, move uturn 1", "move protect, move protect")]), {})

    def test_opcions_legals(self):
        """La llista d'opcions de cada Pokémon: tots els objectius, els canvis i la mega de qui en porta la pedra."""
        textos = {o["t"] for o in self.soles["p1"][0]}
        self.assertTrue({"move fakeout 1", "move fakeout 2", "switch 3", "switch 4"} <= textos)
        self.assertTrue(any(o.get("mega") for o in self.soles["p2"][0]))        # Charizard
        self.assertFalse(any(o.get("mega") for o in self.soles["p1"][0]))       # Incineroar

    def test_el_que_encara_es_amagat_segueix_amagat(self):
        f = self.torn("move fakeout 2, move uturn 1", "move protect, move closecombat 1")[0]
        self.assertEqual([x[0] for x in f["p2"]["banc"]], ["", ""])

    def test_entrades(self):
        """En entrar un Pokémon es fa el que toca: aquí Intimidate abaixa l'atac dels dos rivals."""
        b = combat(FULLS + "\n|switch|p1a: Garchomp|Garchomp, L50, M|100/100\n|faint|p1a: Garchomp\n|upkeep")
        s = situacio(b, "p1", conjunts())
        quin = next(i for i, m in enumerate(s["costats"]["p1"]["mons"]) if m["especie"] == "Incineroar")
        f = self.motor.entrades(s, [((quin, None), (None, None))])[0]
        self.assertEqual([x[3][0] for x in f["p2"]["camp"]], [-1, -1])
        self.assertEqual(f["p1"]["camp"][0][0], "Incineroar")

    def test_obligat_a_recarregar(self):
        """Després d'un Hyper Beam només pot recarregar, i el servidor ho vol pel número."""
        b = combat("|-mustrecharge|p1a: Incineroar")
        o = self.motor.soles(situacio(b, "p1", conjunts()))["p1"][0]
        self.assertEqual([x["t"] for x in o], ["move 1"])

    def test_tatsugiri_surt_de_dondozo(self):
        """Dins de Dondozo, Tatsugiri no fa res; si Dondozo cau, torna a poder jugar."""
        inici = ("|gametype|doubles\n|teamsize|p1|4\n|teamsize|p2|4\n|poke|p1|Dondozo, L50|\n|poke|p1|Tatsugiri, L50|\n|poke|p2|Rillaboom, L50|\n"
                 "|poke|p2|Incineroar, L50|\n|start\n|switch|p1a: Tatsugiri|Tatsugiri, L50, M|100/100\n|switch|p1b: Dondozo|Dondozo, L50, M|100/100\n"
                 "|switch|p2a: Rillaboom|Rillaboom, L50, M|100/100\n|switch|p2b: Incineroar|Incineroar, L50, M|100/100\n|turn|1")
        for mes, juga in (("", False), ("|faint|p1b: Dondozo\n|turn|2", True)):
            o = self.motor.soles(situacio(combat(mes, inici), "p1", conjunts()))["p1"]
            self.assertEqual([x["t"] for x in o[0]] != ["pass"], juga)

    def test_segon_torn(self):
        """segueix acaba el primer torn igual que prova, i continua hi juga un segon torn amb les opcions que dona."""
        parella = ("move fakeout 1, move grassyglide 2", "move heatwave, move protect")
        primer = self.torn(*parella)[0]
        r = self.motor.segueix(self.s, [parella, ("move knockoff 2, move woodhammer 2", "move heatwave, move closecombat 1")])
        self.assertEqual(set(r), {0, 1}, self.motor.errors)
        self.assertEqual(r[0]["ara"], primer)
        self.assertEqual([m[0] for m in r[0]["mons"]["p1"]], [0, 1, 2, 3])
        tries = tuple(", ".join(ops[0]["t"] for ops in r[0][k] if ops) for k in ("p1", "p2"))
        f = self.motor.continua({0: [tries, tries]})[0]
        self.assertEqual((set(f), f[0]["torn"]), ({0, 1}, primer["torn"] + 1), self.motor.errors)
        self.assertEqual(f[0], f[1])


@unittest.skipUnless(AMB_MODELS, "falten els models (python -m vgc.entrenar, python -m vgc.politica)")
class Agent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vgc.arena import Arena, Jugador
        from vgc.cervell import Ajustos, Cervell
        cls.motor = Motor(1)
        cls.rapid = Cervell(Ajustos(cerca=False), cls.motor)
        cls.rival = Cervell(Ajustos(cerca=False), cls.motor, politica=None)
        cls.arena, cls.Jugador, cls.Ajustos, cls.Cervell = Arena(), Jugador, Ajustos, Cervell

    @classmethod
    def tearDownClass(cls):
        cls.motor.tanca()
        cls.arena.tanca()

    def test_valor_simetric(self):
        """La mateixa situació vista des de l'altre costat val el que falta fins a 1, i ferir un rival fa pujar la nostra."""
        sencer, f = foto(combat()), foto(combat("|-damage|p2a: Charizard|40/100"))
        abans, p, q = self.rapid.valor([sencer, f, {**f, "p1": f["p2"], "p2": f["p1"]}])
        self.assertAlmostEqual(float(p + q), 1.0, places=2)
        self.assertGreater(p, abans + 0.02)

    def test_politica(self):
        """Probabilitats que sumen 1, i mai dues megues ni el mateix Pokémon entrant dos cops."""
        s = situacio(combat(), "p1", conjunts())
        t = self.rapid.politica.taula(s, self.motor.soles(s))
        for k in ("p1", "p2"):
            j = self.rapid.politica.jugades(t, k)
            self.assertAlmostEqual(sum(p for p, _, _ in j), 1.0, places=5)
            self.assertTrue(all(q.count("mega") <= 1 for _, q, _ in j))
            self.assertFalse(any(a == b and a.startswith("switch") for a, b in (q.split(", ") for _, q, _ in j)))
        self.assertFalse(compatibles({"mega": 1}, {"mega": 1}))

    def test_un_de_sol(self):
        """Quan només queda el del segon lloc, la jugada diu que el primer passa: el motor l'accepta i se sap qui la fa."""
        s = situacio(combat("|-damage|p2a: Charizard|0 fnt\n|faint|p2a: Charizard"), "p1", conjunts())
        for m in s["costats"]["p2"]["mons"][2:]:
            m["ps"] = 0.0
        j = self.rapid.politica.jugades(self.rapid.politica.taula(s, self.motor.soles(s)), "p2")
        self.assertTrue(j and all(q.startswith("pass, ") and ij[0] is None for _, q, ij in j), j[:3])
        mons = [m["especie"] for m in s["costats"]["p2"]["mons"]]
        self.assertTrue(diu(j[0][1], mons, ["x", "y"]).startswith(mons[1]))
        nostra = self.rapid.politica.jugades(self.rapid.politica.taula(s, self.motor.soles(s)), "p1")[0][1]
        self.assertEqual(len(self.motor.prova(s, [(nostra, q) for _, q, _ in j])), len(j), self.motor.errors)

    def test_combat_sencer(self):
        """Dos agents juguen un combat fins al final sense cap jugada refusada ni cap error."""
        e = equips()
        for i, (a, b) in enumerate((("vgc04", "vgc11"), ("vgc20", "vgc28"))):
            r = self.arena.combat(self.Jugador(self.rapid), e[a], self.Jugador(self.rival), e[b], i)
            self.assertTrue(r["acabat"], (a, b))
            self.assertEqual(r["refusades"], {"p1": [], "p2": []}, (a, b))
            self.assertEqual(self.rapid.avisos + self.rival.avisos, [], (a, b))

    def test_remata(self):
        """Amb el rival a punt de caure, l'agent amb cerca el tomba en lloc de canviar."""
        from vgc.arena import BotPokeEnv
        import poke_env.player as pe
        vist = {}

        def mira(torn):
            d = [x for x in c.decisions if x.torn == torn - 1]
            if d:
                vist[torn - 1] = d[0]
        c = self.Cervell(self.Ajustos(meves=8, seves=4, refina=()), self.motor, self.rapid.valor, self.rapid.politica)
        e = equips()
        r = self.arena.combat(self.Jugador(c), e["vgc01"], BotPokeEnv(pe.RandomPlayer), e["vgc12"], 5, en_torn=mira)
        self.assertEqual((r["guanya"], c.avisos), ("p1", []))
        for d in vist.values():
            self.assertTrue(all(0 <= v <= 1 for _, v, _ in d.opcions))
            self.assertIn(d.triada, [q for q, _, _ in d.opcions])

    def test_amb_error_no_s_atura(self):
        self.rapid.nou("p1", [])
        self.assertEqual(self.rapid.tria({"active": [{}], "side": {"pokemon": [], "id": "p1"}}), "default")
        self.assertIsNone(self.rapid.tria({"wait": True}))


class Banc(unittest.TestCase):
    def test_enfrontaments_amb_els_equips_canviats(self):
        e = enfrontaments(20)
        self.assertEqual(len(e), 20)
        for (a, b, l1, c1), (c, d, l2, c2) in zip(e[::2], e[1::2]):
            self.assertEqual((a, b, l1, c1, c2), (d, c, l2, 0, 1))

    def test_interval(self):
        files = [{"llavor": i // 2, "guanya": float(i % 2)} for i in range(40)]
        self.assertEqual(interval(files), (50.0, 50.0, 50.0))        # cada parella, un i un: cap incertesa

    def test_ajustos(self):
        a = ajustos(["meves=12", "cerca=False", "refina=((4,2),)", "previa=atzar"])
        self.assertEqual((a.meves, a.cerca, a.refina, a.previa), (12, False, ((4, 2),), "atzar"))
        self.assertRaises(AssertionError, ajustos, ["inventat=3"])

    def test_equip_variat(self):
        """Els equips de l'autojoc no repeteixen ni espècie ni objecte."""
        tots, rng = equips(), random.Random(0)
        for _ in range(60):
            e = equip_variat(rng, tots, "vgc05")
            self.assertEqual(len({m["especie"].split("-")[0] for m in e}), 6)
            objectes = [m["objecte"] for m in e if m["objecte"]]
            self.assertEqual(len(objectes), len(set(objectes)))


class Text(unittest.TestCase):
    def test_diu(self):
        meus, seus = ["Incineroar", "Basculegion", "Regirock"], ["Staraptor", "Glimmora"]
        self.assertEqual(diu("move fakeout 2, switch 3", meus, seus), "Incineroar: Fake Out a Glimmora; entra Regirock per Basculegion")
        self.assertEqual(diu("move protect, move coaching -1", meus, seus), "Incineroar: Protect; Basculegion: Coaching a Incineroar")
        self.assertEqual(diu("move heatwave mega", ["Charizard"], seus), "Charizard (mega): Heat Wave")
        self.assertEqual(diu("pass, move 1", meus, seus), "Basculegion: segueix el que feia")

    def test_ordre(self):
        self.assertEqual((Ordre("switch 3, pass").message, Ordre("").message), ("/choose switch 3, pass", ""))


if __name__ == "__main__":
    unittest.main()
