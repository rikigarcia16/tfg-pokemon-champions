"""Informe d'una partida per al jugador: una pàgina web que s'obre al navegador.

    python -m aprenentatge.informe gen9championsbssregmd-2723448562
    python -m aprenentatge.informe <id o enllaç o fitxer> --jugador p2      (o el nom del jugador)
    python -m aprenentatge.informe <partida> --anonim --sortida informe.html --no-obrir

Després d'una partida contra l'agent (agent/play_vs_human.py) l'informe es fa sol.

Què hi ha, des del punt de vista d'un jugador ("tu"):
  - la probabilitat de guanyar torn a torn: a l'inici de cada torn, el valor de la millor opció del
    jugador (chart_values), que surt del model de victòria mirant els dos torns següents
  - les decisions: cada acció comparada amb les alternatives del mateix torn
    (aprenentatge/qualitat.py), amb la millor opció i el perquè en paraules de jugador:
    quant dany feia i rebia cada opció i amb quina probabilitat debilitava o perdia un Pokémon,
    segons el simulador (aprenentatge/simulador.py), que mira aquell torn i el següent. També es
    jutja quin Pokémon s'ha fet entrar després d'un KO
  - la sort de cada torn (crítics, fallades, paràlisis, retrocessos, efectes secundaris...),
    que no compta per jutjar les decisions
  - els moments clau: els torns que més han canviat la partida, amb el canvi repartit en
    parts que sumen el total:
        canvi = (valor triada − valor millor)                       la teva decisió (≤ 0)
              + (valor amb la jugada real del rival − valor triada) la jugada del rival
              + (Win% del torn següent − valor amb les dues jugades reals)   atzar i altres
              + (valor de qui ha entrat − valor del millor)         si ha caigut un Pokémon teu
    Si la jugada del rival no és entre les que preveu el simulador (un Pokémon o un moviment
    que encara no s'havia vist), les dues últimes van juntes ("resta").
  - un resum de la partida, els equips i com es calcula tot

El HTML el fa aprenentatge/informe_html.py; aquest mòdul només prepara les dades.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import webbrowser
from pathlib import Path

from agent import dex, rival
from aprenentatge.parser import _parse_hp, parse_log, to_id

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "informes"                       # privat: hi surten noms de jugadors (.gitignore)
# Equips dels combats de l'agent, desats pel servidor local (tools/showdown/tfg-equips.ts).
SERVER_TEAMS = ROOT / "showdown" / "logs" / "tfg"
# La mitjana dels jugadors (aprenentatge/qualitat.py). Amb l'equip sencer es comparen més opcions que
# a les repeticions públiques, i la precisió surt més baixa: es compara amb la mitjana feta igual.
REFERENCE = {name: ROOT / "results" / folder / "resultats.json" for name, folder in
             (("aprenent", "qualitat_apren"), ("equip complet", "qualitat_equip"))}

# Valoració d'una decisió per la pèrdua de Win% respecte de la millor opció, amb els llindars de
# Lichess (5, 10 i 15 punts: 0,1, 0,2 i 0,3 en la seva escala de −1 a 1). A les 64.205 decisions de
# validació i prova (results/qualitat_apren), el 9% perden 5 punts o més, el 3% 10 o més i l'1% 15 o
# més: una partida típica té 0-2 decisions marcades per jugador.
DECISION_LABELS = ((15.0, "errada greu", "??"), (10.0, "error", "?"), (5.0, "imprecisió", "?!"))
BEST_TOLERANCE = 0.5                          # a menys de mig punt de la millor, és la millor
KEY_MOMENTS, KEY_MIN_DELTA = 3, 8.0           # moments clau: com a molt 3, de 8 punts o més
KO_SURPRISE, HP_SURPRISE = 0.3, 0.15          # diferència amb el previst que val la pena dir (_surprise)
ENTRY = "fer entrar "                         # nom de la decisió de qui entra després d'un KO
HAZARD_EFFECT = {"toxicspikes": "quedava enverinat", "stickyweb": "perdia Velocitat"}   # la resta: perdre vida

STATUS_NAMES = {"brn": "cremat", "par": "paralitzat", "psn": "enverinat", "tox": "greument enverinat",
                "slp": "adormit", "frz": "congelat"}
STAT_NAMES = {"atk": "Atac", "def": "Defensa", "spa": "Atac Especial", "spd": "Defensa Especial",
              "spe": "Velocitat", "accuracy": "Precisió", "evasion": "Evasió"}
STAT_ARTICLE = {"atk": "l'Atac", "def": "la Defensa", "spa": "l'Atac Especial", "spd": "la Defensa Especial",
                "spe": "la Velocitat", "accuracy": "la Precisió", "evasion": "l'Evasió"}
WEATHER_NAMES = {"sunnyday": "sol intens", "raindance": "pluja", "sandstorm": "tempesta de sorra",
                 "snowscape": "neu", "snow": "neu", "hail": "calamarsa", "desolateland": "sol extrem",
                 "primordialsea": "pluja torrencial", "deltastream": "corrent d'aire misteriós"}
CANT_NAMES = {"par": "està paralitzat", "slp": "dorm", "frz": "està congelat", "flinch": "retrocedeix",
              "attract": "està enamorat", "recharge": "ha de recarregar", "nopp": "no li queden PP",
              "taunt": "està provocat", "disable": "té el moviment anul·lat", "truant": "fa el gandul",
              "focuspunch": "perd la concentració", "imprison": "té el moviment segellat"}
# D'on ve el dany o la curació ([from] del log): els estats i alguns efectes en català; els
# moviments, objectes i habilitats amb el seu nom (com a la resta de l'informe).
CAUSE_NAMES = {"psn": "verí", "tox": "verí", "brn": "cremada", "recoil": "retrocés", "confusion": "confusió",
               "drain": "absorció", "mimikyubusted": "Disguise", "trapped": "atrapat"}
# Estats que el moviment provoca sempre (no és sort), i retrocessos segurs.
SURE_SECONDARY = {"nuzzle", "mortalspin", "zapcannon", "inferno", "dynamicpunch"}
SURE_FLINCH = {"fakeout", "upperhand"}
# Habilitats que provoquen un estat amb probabilitat (sort per a qui les té).
CHANCE_ABILITIES = {"static", "flamebody", "poisonpoint", "effectspore", "poisontouch", "toxicchain"}

MON = "\x01{}\x02{}\x03"            # marca d'un Pokémon dins d'un text: costat i espècie


def mon_ref(side: str, species: str) -> str:
    return MON.format(side, species)


def other(side: str) -> str:
    return "p2" if side == "p1" else "p1"


def pct(x: float) -> str:
    return f"{round(100 * x)}%"


# ------------------------------------------------------------------ narració del combat
class Narrator:
    """Llegeix el log i en fa, per a cada torn, la llista del que ha passat i de la sort.

    Torn 0: el que passa abans del torn 1 (els primers Pokémon). Els textos porten els
    Pokémon marcats (mon_ref) perquè l'informe els pugui pintar com a teus o del rival."""

    def __init__(self) -> None:
        self.turn = 0
        self.events: dict[int, list[dict]] = {0: []}
        self.luck: dict[int, list[dict]] = {0: []}
        self.species: dict[tuple[str, str], str] = {}
        self.hp: dict[tuple[str, str], float] = {}
        self.ctx: dict | None = None            # moviment en curs (per afegir-hi dany, crític...)
        self.used: dict[str, str] = {}          # darrer moviment de cada costat en aquest torn
        self.sides: dict[str, set[str]] = {"p1": set(), "p2": set()}     # pantalles i trampes de cada costat

    # --- ajudes
    @staticmethod
    def _ident(text: str) -> tuple[str, str]:
        side = text[:2]
        name = text.split(": ", 1)[1] if ": " in text else text[3:].strip()
        return side, name

    def _mon(self, text: str) -> tuple[str, str]:
        side, name = self._ident(text)
        return side, self.species.get((side, name), name)

    def _add(self, kind: str, text: str, side: str | None = None, **extra) -> dict:
        ev = {"tipus": kind, "costat": side, "text": text, **extra}
        self.events.setdefault(self.turn, []).append(ev)
        return ev

    def _lucky(self, beneficiary: str, reason: str, text: str) -> None:
        self.luck.setdefault(self.turn, []).append({"a_favor": beneficiary, "motiu": reason, "text": text})

    @staticmethod
    def _cause(src: str) -> str:
        """'[from] item: Life Orb' -> 'Life Orb'; 'psn' -> 'verí'; 'steelbeam' -> 'Steel Beam'."""
        cause = src.split(":", 1)[-1].strip()
        cid = to_id(cause)
        if cid in CAUSE_NAMES:
            return CAUSE_NAMES[cid]
        if cid in WEATHER_NAMES:
            return WEATHER_NAMES[cid]
        found = dex.move(cid)
        return found["name"] if found and cause == cid else cause

    @staticmethod
    def _from(parts: list[str]) -> str:
        for p in parts:
            if p.startswith("[from]"):
                return p[6:].strip()
        return ""

    @staticmethod
    def _of(parts: list[str]) -> str:
        for p in parts:
            if p.startswith("[of]"):
                return p[4:].strip()
        return ""

    # --- línies
    def feed(self, line: str) -> None:
        if not line.startswith("|"):
            return
        parts = line.split("|")[1:]
        if not parts:
            return
        cmd, args = parts[0], parts[1:]
        handler = getattr(self, "_h_" + cmd.lstrip("-").replace("-", "_"), None)
        if handler is not None:
            try:
                handler(args)
            except (IndexError, KeyError, ValueError):
                pass                       # una línia rara no ha d'aturar l'informe

    def _h_turn(self, a):
        self.turn = int(a[0])
        self.events.setdefault(self.turn, [])
        self.luck.setdefault(self.turn, [])
        self.ctx, self.used = None, {}

    def _h_upkeep(self, a):
        self.ctx = None

    def _switch_in(self, a, forced: bool):
        side, name = self._ident(a[0])
        species = a[1].split(",")[0].strip()
        self.species[(side, name)] = species
        self.hp[(side, name)] = _parse_hp(a[2])[0] if len(a) > 2 and a[2] else 1.0
        self.ctx = None
        text = f"{mon_ref(side, species)} entra al camp" + (" (l'hi obliguen)" if forced else "")
        self._add("canvi", text, side)

    def _h_switch(self, a):
        self._switch_in(a, forced=False)

    def _h_drag(self, a):
        self._switch_in(a, forced=True)

    def _h_replace(self, a):                  # Il·lusió (Zoroark) descoberta
        side, name = self._ident(a[0])
        species = a[1].split(",")[0].strip()
        self.species[(side, name)] = species
        self._add("illusio", f"Era una il·lusió: és {mon_ref(side, species)}", side)

    def _h_detailschange(self, a):
        side, name = self._ident(a[0])
        self.species[(side, name)] = a[1].split(",")[0].strip()

    def _h_mega(self, a):
        side, species = self._mon(a[0])
        self._add("mega", f"{mon_ref(side, species)} megaevoluciona", side)

    def _h_move(self, a):
        side, species = self._mon(a[0])
        move = a[1]
        target = a[2] if len(a) > 2 and a[2][:2] in ("p1", "p2") else ""
        tside, tspecies = self._mon(target) if target else ("", "")
        mv = dex.move(move) or {}
        self.used[side] = to_id(move)
        self.ctx = self._add("moviment", "", side, pokemon=species, moviment=move,
                             objectiu=(tside, tspecies) if target and tside != side else None,
                             objectiu_ident=target, categoria=mv.get("category", ""),
                             dany=0.0, eficacia="", critic=False, falla=False, sense_efecte=False,
                             protegit=False, fallat=False, ko=False, cops=0)

    def _h_damage(self, a):
        side, name = self._ident(a[0])
        key = (side, name)
        new = _parse_hp(a[1])[0]
        old = self.hp.get(key, 1.0)
        self.hp[key] = new
        src = self._from(a[2:])
        species = self.species.get(key, name)
        if not src and self.ctx is not None and self.ctx["objectiu_ident"][:2] == side \
                and self._ident(self.ctx["objectiu_ident"])[1] == name:
            self.ctx["dany"] += max(0.0, old - new)
            return
        if src:
            if to_id(src) == "confusion":
                self._lucky(other(side), "confusió",
                            f"{mon_ref(side, species)} es fa mal a si mateix per la confusió")
            self._add("dany", f"{mon_ref(side, species)} perd un {pct(max(0.0, old - new))} "
                              f"({self._cause(src)})", side)

    def _h_heal(self, a):
        side, name = self._ident(a[0])
        key = (side, name)
        new = _parse_hp(a[1])[0]
        old = self.hp.get(key, 1.0)
        self.hp[key] = new
        src = self._from(a[2:])
        cause = f" ({self._cause(src)})" if src else ""
        if new - old >= 0.01:
            self._add("cura", f"{mon_ref(side, self.species.get(key, name))} recupera un {pct(new - old)}{cause}", side)

    def _h_sethp(self, a):
        side, name = self._ident(a[0])
        self.hp[(side, name)] = _parse_hp(a[1])[0]

    def _h_faint(self, a):
        side, species = self._mon(a[0])
        told = self.ctx is not None and self.ctx["objectiu"] == (side, species)
        if told:
            self.ctx["ko"] = True               # el text del moviment ja acaba amb «es debilita»
        self._add("debilitat", f"{mon_ref(side, species)} es debilita", side, pokemon=species, ja_dit=told)

    def _h_crit(self, a):
        side, species = self._mon(a[0])
        if self.ctx is not None:
            self.ctx["critic"] = True
            att = mon_ref(self.ctx["costat"], self.ctx["pokemon"])
            self._lucky(other(side), "crític", f"Cop crític de {att} a {mon_ref(side, species)}")

    def _h_supereffective(self, a):
        if self.ctx is not None:
            self.ctx["eficacia"] = "molt eficaç"

    def _h_resisted(self, a):
        if self.ctx is not None:
            self.ctx["eficacia"] = "poc eficaç"

    def _h_immune(self, a):
        if self.ctx is not None:
            self.ctx["sense_efecte"] = True

    def _h_miss(self, a):
        side, species = self._mon(a[0])
        if self.ctx is not None:
            self.ctx["falla"] = True
            self._lucky(other(side), "fallada", f"{mon_ref(side, species)} falla {self.ctx['moviment']}")

    def _h_fail(self, a):
        if self.ctx is not None:
            self.ctx["fallat"] = True

    def _h_hitcount(self, a):
        if self.ctx is not None:
            self.ctx["cops"] = int(a[1])

    def _h_activate(self, a):
        side, species = self._mon(a[0])
        effect = to_id(a[1].split(":", 1)[-1]) if len(a) > 1 else ""
        if effect in ("protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap",
                      "burningbulwark") and self.ctx is not None:
            self.ctx["protegit"] = True

    def _h_status(self, a):
        side, species = self._mon(a[0])
        status = a[1]
        src = self._from(a[2:])
        name = STATUS_NAMES.get(status, status)
        cause = f" ({self._cause(src)})" if src else ""
        if not src and self.ctx is None and status in ("psn", "tox") and "toxicspikes" in self.sides[side]:
            cause = " (Toxic Spikes)"           # el log no ho diu: l'estat surt just després d'entrar
        self._add("estat", f"{mon_ref(side, species)} queda {name}{cause}", side)
        if src.startswith("ability:") and to_id(src[8:]) in CHANCE_ABILITIES:
            oside, ospecies = self._mon(self._of(a[2:])) if self._of(a[2:]) else (other(side), "")
            self._lucky(oside, "efecte secundari",
                        f"{src[8:].strip()} de {mon_ref(oside, ospecies)} deixa {mon_ref(side, species)} {name}")
        elif not src and self.ctx is not None and self.ctx["costat"] == other(side) \
                and self.ctx["categoria"] in ("Physical", "Special") \
                and to_id(self.ctx["moviment"]) not in SURE_SECONDARY:
            att = mon_ref(self.ctx["costat"], self.ctx["pokemon"])
            self._lucky(other(side), "efecte secundari",
                        f"{self.ctx['moviment']} de {att} deixa {mon_ref(side, species)} {name}")

    def _h_curestatus(self, a):
        side, species = self._mon(a[0])
        if a[1] == "frz" and not self._from(a[2:]):
            self._lucky(side, "descongelació", f"{mon_ref(side, species)} es descongela")

    def _h_start(self, a):
        if not a:
            return                      # '|start' sense guió: comença el combat
        side, species = self._mon(a[0])
        effect = to_id(a[1].split(":", 1)[-1]) if len(a) > 1 else ""
        if effect == "confusion" and not self._from(a[2:]) and self.ctx is not None \
                and self.ctx["costat"] == other(side) and self.ctx["categoria"] in ("Physical", "Special"):
            att = mon_ref(self.ctx["costat"], self.ctx["pokemon"])
            self._lucky(other(side), "efecte secundari",
                        f"{self.ctx['moviment']} de {att} confon {mon_ref(side, species)}")

    def _h_cant(self, a):
        side, species = self._mon(a[0])
        reason = to_id(a[1].split(":", 1)[-1]) if len(a) > 1 else ""
        self.ctx = None
        self._add("no_pot", f"{mon_ref(side, species)} no pot actuar: {CANT_NAMES.get(reason, a[1] if len(a) > 1 else '')}", side)
        if reason == "par":
            self._lucky(other(side), "paràlisi", f"{mon_ref(side, species)} no es pot moure per la paràlisi")
        elif reason == "flinch" and self.used.get(other(side)) not in SURE_FLINCH:
            self._lucky(other(side), "retrocés", f"{mon_ref(side, species)} retrocedeix")
        elif reason == "attract":
            self._lucky(other(side), "enamorament", f"{mon_ref(side, species)} no ataca perquè està enamorat")

    def _boost(self, a, sign: int):
        side, species = self._mon(a[0])
        n = sign * int(a[2]) if len(a) > 2 and a[2] else 0
        if n:
            self._add("estadistica", f"{mon_ref(side, species)}: {STAT_NAMES.get(a[1], a[1])} {n:+d}", side)

    def _h_boost(self, a):
        self._boost(a, 1)

    def _h_unboost(self, a):
        self._boost(a, -1)

    def _h_ability(self, a):
        side, species = self._mon(a[0])
        if len(a) > 1 and not self._from(a[2:]):
            self._add("habilitat", f"{mon_ref(side, species)}: {a[1]}", side)

    def _h_item(self, a):
        side, species = self._mon(a[0])
        self._add("objecte", f"{mon_ref(side, species)} porta {a[1]}", side)

    def _h_enditem(self, a):
        side, species = self._mon(a[0])
        src = self._from(a[2:])
        if "[eat]" in a[2:]:
            text = f"{mon_ref(side, species)} es menja {a[1]}"
        elif src:
            text = f"{mon_ref(side, species)} perd {a[1]} ({self._cause(src)})"
        else:
            text = f"{mon_ref(side, species)} gasta {a[1]}"
        self._add("objecte", text, side)

    def _h_weather(self, a):
        if "[upkeep]" in a[1:]:
            return
        wid = to_id(a[0])
        if wid == "none":
            self._add("clima", "S'acaba el temps especial")
        else:
            self._add("clima", f"Comença: {WEATHER_NAMES.get(wid, a[0])}")

    def _h_fieldstart(self, a):
        self._add("camp", f"Comença {a[0].split(':', 1)[-1].strip()}")

    def _h_fieldend(self, a):
        self._add("camp", f"S'acaba {a[0].split(':', 1)[-1].strip()}")

    def _h_sidestart(self, a):
        effect = a[1].split(":", 1)[-1].strip()
        self.sides[a[0][:2]].add(to_id(effect))
        self._add("costat", effect, a[0][:2], fi=False)

    def _h_sideend(self, a):
        effect = a[1].split(":", 1)[-1].strip()
        self.sides[a[0][:2]].discard(to_id(effect))
        self._add("costat", effect, a[0][:2], fi=True)

    def _h_swapsideconditions(self, a):         # Court Change
        self.sides["p1"], self.sides["p2"] = self.sides["p2"], self.sides["p1"]


def describe_move(ev: dict) -> str:
    """Text d'un moviment amb el resultat: 'X fa Earthquake a Y: −45%, molt eficaç, es debilita'."""
    text = f"{mon_ref(ev['costat'], ev['pokemon'])} fa {ev['moviment']}"
    if ev["objectiu"]:
        text += f" a {mon_ref(*ev['objectiu'])}"
    if ev["protegit"]:
        return text + ": es protegeix"
    if ev["sense_efecte"]:
        return text + ": no l'afecta"
    if ev["falla"]:
        return text + ": falla"
    tags = []
    if ev["dany"] > 0:
        tags.append(f"−{pct(ev['dany'])}")
    if ev["cops"] > 1:
        tags.append(f"{ev['cops']} cops")
    if ev["eficacia"]:
        tags.append(ev["eficacia"])
    if ev["critic"]:
        tags.append("cop crític")
    if ev["ko"]:
        tags.append("es debilita")
    if ev["fallat"] and not tags:
        tags.append("no té efecte")
    return text + (": " + ", ".join(tags) if tags else "")


def narrate(log: str) -> tuple[dict[int, list[dict]], dict[int, list[dict]]]:
    """(esdeveniments, sort) de cada torn. Cada esdeveniment té 'text' (amb mon_ref) i 'costat'."""
    n = Narrator()
    for line in log.split("\n"):
        n.feed(line.strip("\r"))
    for evs in n.events.values():
        for ev in evs:
            if ev["tipus"] == "moviment":
                ev["text"] = describe_move(ev)
                del ev["objectiu_ident"]
    return n.events, n.luck


# ------------------------------------------------------------------ noms de les accions
def move_name(move_id: str) -> str:
    mv = dex.move(move_id)
    return mv["name"] if mv else move_id


def action_name(a, form: str = "ordre") -> str:
    """Nom d'una acció del simulador. form='ordre': 'canviar a X'; 'nom': 'el canvi a X';
    'rival': 'un canvi a X' (per a les jugades que s'esperen del rival)."""
    if a.kind == "switch":
        return {"ordre": "canviar a ", "nom": "el canvi a ", "rival": "un canvi a "}[form] + a.target.species
    if a.kind == "stab":
        return f"un atac de tipus {a.what}"
    if a.kind == "pass":
        return "no fer res"
    return move_name(a.what) + (" amb megaevolució" if a.mega else "")


def row_action(accio: str, mega: int, side) -> str:
    """Acció d'una fila del lector ('move:earthquake', 'switch:corviknight') en paraules."""
    if not accio:
        return ""
    kind, _, what = accio.partition(":")
    if kind == "move":
        return move_name(what) + (" amb megaevolució" if mega else "")
    if kind == "switch":
        species = next((m.species for m in side.mons if to_id(m.species.split("-Mega")[0]) == what), None)
        if species is None:
            found = dex.species(what)
            species = found["name"] if found else what
        return f"canviar a {species.split('-Mega')[0]}"
    if kind == "cant":
        return "no pot actuar"
    return accio


# El que ha triat el jugador no s'ha arribat a fer: [ha intentat moure's i no ha pogut?]
NOT_DONE = {False: "ha caigut abans de moure's", True: "no ha pogut actuar"}


def turn_action(row: dict, key: str, side, choice: tuple | None = None) -> str:
    """El que ha fet un jugador en un torn. choice: (acció, mega) que havia triat, si se sap: es diu
    encara que el Pokémon no l'hagi arribat a fer."""
    accio, mega = row.get(f"{key}_accio", ""), row.get(f"{key}_mega", 0)
    if not (row.get(f"{key}_cau_abans") and not accio) and not accio.startswith("cant"):
        return row_action(accio, mega, side)
    if choice:
        return f"{row_action(*choice, side)} ({NOT_DONE[bool(accio)]})"
    return "no pot actuar" if accio else "cau abans de moure's"


def elides(word: str) -> bool:
    """Si davant de 'word' "de" passa a ser "d'": vocal o h i vocal (també noms anglesos de
    moviments i Pokémon: d'Earthquake, d'Heatran)."""
    s = word.lower()
    return s[:1] in "aeiouàèéíòóú" or (s[:1] == "h" and s[1:2] in "aeiou")


def de(word: str) -> str:
    """'de X' o "d'X"."""
    return f"d'{word}" if elides(word) else f"de {word}"


def per(phrase: str) -> str:
    """'per X' amb la contracció (per el -> pel)."""
    return f"p{phrase}" if phrase.startswith(("el ", "els ")) else f"per {phrase}"


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


# ------------------------------------------------------------------ el perquè d'una decisió
def _team(side) -> list:
    return list(side.mons) + list(getattr(side, "reserve", []))


def _hp(side) -> float:
    return sum(0.0 if m.fainted else m.hp for m in _team(side))


def _kos(side) -> int:
    return sum(1 for m in _team(side) if m.fainted)


def _lost(before, after) -> float:
    """Vida que ha perdut un equip (suma de fraccions). Un Pokémon del rival que encara no s'havia vist
    entra amb tota la vida: no és vida que hagi guanyat l'equip."""
    new = len(_team(after)) - len(_team(before))
    return _hp(before) + new - _hp(after)


def _gains(before, after) -> dict[str, int]:
    """Etapes que guanya cada estadística del Pokémon del camp. Si n'ha entrat un altre, deixar enrere les
    baixades del que ha sortit no és cap millora."""
    a, b = before.active, after.active
    same = a is not None and b is not None and (a.preview_species or a.species) == (b.preview_species or b.species)
    start = {s: n if same else max(n, 0) for s, n in before.boosts.items()}
    return {s: n - start.get(s, 0) for s, n in after.boosts.items() if n > start.get(s, 0)}


LOOK_AHEAD = 0.85          # part del que pot passar que es mira per explicar el torn següent


def outcome(b, key: str, ev, i: int, model=None) -> dict:
    """Què passa de mitjana aquest torn si el jugador fa l'opció i, contra el que s'espera del
    rival (els mateixos estats finals d'on surt el valor de l'opció, simulador.final_states):
      dany_fet, dany_rebut   vida neta que perd el rival i que perds tu (fracció, sumant tot
                             l'equip; és negativa si es cura més del que rep)
      ko_fet, ko_rebut       probabilitat de debilitar un Pokémon del rival / de perdre'n un
      estat_rival, estat_jo  probabilitat que un Pokémon quedi amb un estat nou, i quin
      millores               mitjana d'etapes que guanyes de cada estadística (millores_p: probabilitat de
                             guanyar-ne; Swords Dance no serveix de res si el Pokémon cau o se'n va)
      trampes                probabilitat de posar cada trampa (Stealth Rock...) al camp del rival
    Amb model, també ko_fet_2, ko_rebut_2, dany_fet_2 i dany_rebut_2: el mateix comptant el torn
    següent (two_turns). Si l'opció és qui entra després d'un KO (ev.entry), tot és del torn següent."""
    from aprenentatge.simulador import HAZARDS, clone, final_states
    opp = other(key)
    base = clone(b)
    base.sides[opp].reserve = []          # com a option_values: el que no s'ha vist del rival no hi és
    me0, opp0 = base.sides[key], base.sides[opp]
    ko_me, ko_opp = _kos(me0), _kos(opp0)
    st_me = [m.status for m in _team(base.sides[key])]
    st_opp = [m.status for m in _team(base.sides[opp])]
    traps0 = {h: base.sides[opp].conditions.get(h, 0) for h in HAZARDS}
    acc = {"dany_fet": 0.0, "dany_rebut": 0.0, "ko_fet": 0.0, "ko_rebut": 0.0}
    status = {"estat_rival": {}, "estat_jo": {}}
    boosts, boosted, traps = {}, {}, {}
    ends = final_states(ev, i, key)
    if ev.entry:
        ends, model = two_turns(ends, key, model), None
    for w, st in ends:
        acc["dany_fet"] += w * _lost(opp0, st.sides[opp])
        acc["dany_rebut"] += w * _lost(me0, st.sides[key])
        acc["ko_fet"] += w * (_kos(st.sides[opp]) > ko_opp)
        acc["ko_rebut"] += w * (_kos(st.sides[key]) > ko_me)
        for name, before, side in (("estat_rival", st_opp, st.sides[opp]), ("estat_jo", st_me, st.sides[key])):
            new = next((m.status for m, s0 in zip(_team(side), before)
                        if m.status and not s0 and not m.fainted), None)
            if new:
                status[name][new] = status[name].get(new, 0.0) + w
        for stat, gain in _gains(me0, st.sides[key]).items():
            boosts[stat] = boosts.get(stat, 0.0) + w * gain
            boosted[stat] = boosted.get(stat, 0.0) + w
        for h in HAZARDS:
            if st.sides[opp].conditions.get(h, 0) > traps0[h]:
                traps[h] = traps.get(h, 0.0) + w
    if model is not None:
        after = two_turns(ends, key, model)
        acc["ko_fet_2"] = sum(w * (_kos(s.sides[opp]) > ko_opp) for w, s in after)
        acc["ko_rebut_2"] = sum(w * (_kos(s.sides[key]) > ko_me) for w, s in after)
        acc["dany_fet_2"] = sum(w * _lost(opp0, s.sides[opp]) for w, s in after)
        acc["dany_rebut_2"] = sum(w * _lost(me0, s.sides[key]) for w, s in after)
    out = {k: round(float(v), 3) for k, v in acc.items()}
    for name, dist in status.items():
        out[name] = round(sum(dist.values()), 3)
        out[name + "_quin"] = max(dist, key=dist.get) if dist else ""
    out["millores"] = {k: round(v, 2) for k, v in boosts.items()}
    out["millores_p"] = {k: round(v, 3) for k, v in boosted.items()}
    out["trampes"] = {k: round(v, 3) for k, v in traps.items()}
    return out


def turn_facts(st, key: str, ev, i: int, mix, after) -> dict:
    """Per a cada jugador, el que ha passat en un torn (after: l'estat al final) i el que se n'esperava amb
    les dues jugades que s'han fet de veritat (opció i; mix, la del rival: qualitat.rival_mix): vida neta
    perduda, si ha caigut algun Pokémon i amb quina probabilitat queia. També, qui fa entrar el rival si
    li n'ha caigut un, i qui queda al camp (el teu i el seu)."""
    from aprenentatge.simulador import final_states
    ends = final_states(ev, i, key, mix)
    out = {}
    for name, side in (("jo", key), ("rival", other(key))):
        a, b = st.sides[side], after.sides[side]
        down = {m.preview_species or m.species for m in _team(a) if m.fainted}
        fallen = [m.species for m in _team(b) if m.fainted and (m.preview_species or m.species) not in down]
        out[name] = {"vida": round(_lost(a, b), 3), "caigut": fallen[0] if fallen else "",
                     "vida_prevista": round(float(sum(w * _lost(a, s.sides[side]) for w, s in ends)), 3),
                     "p_caure": round(float(sum(w * (_kos(s.sides[side]) > len(down)) for w, s in ends)), 3)}
    field = [after.sides[side].active for side in (key, other(key))]
    out["queden"] = [m.species for m in field if m is not None and not m.fainted]
    out["entra_rival"] = out["queden"][-1] if out["rival"]["caigut"] and len(out["queden"]) == 2 else ""
    return out


def two_turns(ends: list, key: str, model) -> list[tuple]:
    """(probabilitat, estat) al final del torn següent, si el jugador hi fa la seva millor opció. ends:
    els estats finals d'aquest torn; es miren els que més pesen fins a cobrir la part LOOK_AHEAD."""
    from aprenentatge.simulador import final_states, next_turn
    out, seen = [], 0.0
    for w, st in sorted(ends, key=lambda x: -x[0]):
        if seen >= LOOK_AHEAD:
            break
        seen += w
        nxt = next_turn(st, key, model)
        out += [(w, st)] if nxt is None else [(w * q, s) for q, s in final_states(nxt, nxt.best(), key)]
    return [(w / seen, s) for w, s in out]


def often(x: float) -> str:
    """'un 68% de les vegades', o 'sempre'."""
    return "sempre" if x >= 0.995 else f"un {pct(x)} de les vegades"


def _more(diff: float, limit: float) -> bool:
    """diff arriba al límit, sense que l'error dels decimals (1,0 − 0,8 = 0,1999...) el deixi fora."""
    return diff >= limit - 1e-9


def _hp_reasons(chosen: str, best: str, c: dict, b: dict) -> list[tuple[float, str]]:
    reasons = []
    d = b["dany_fet"] - c["dany_fet"]
    if _more(d, 0.15):
        if min(b["dany_fet"], c["dany_fet"]) >= 0:
            text = (f"{capital(best)} treia de mitjana un {pct(b['dany_fet'])} de vida al rival; "
                    f"{chosen}, un {pct(c['dany_fet'])}.")
        else:
            text = f"Amb {best}, el rival acabava el torn amb un {pct(d)} menys de vida que amb {chosen}."
        reasons.append((d, text))
    d = c["dany_rebut"] - b["dany_rebut"]
    if _more(d, 0.15):
        if min(b["dany_rebut"], c["dany_rebut"]) >= 0:
            text = (f"Amb {best} rebies de mitjana un {pct(b['dany_rebut'])} de dany; "
                    f"amb {chosen}, un {pct(c['dany_rebut'])}.")
        else:
            text = f"Amb {best} acabaves el torn amb un {pct(d)} més de vida que amb {chosen}."
        reasons.append((d, text))
    return reasons


def explain(chosen: str, best: str, c: dict, b: dict, entry: bool = False) -> list[str]:
    """Una o dues frases que expliquen per què la millor opció era millor que la triada.
    chosen/best: noms en forma 'nom' (Earthquake, el canvi a Corviknight); c/b: outcome().
    entry: es compara qui entrava després d'un KO, i no l'acció d'un torn."""
    reasons = []
    d, d2 = b["ko_fet"] - c["ko_fet"], b.get("ko_fet_2", 0.0) - c.get("ko_fet_2", 0.0)
    if _more(d, 0.2):
        reasons.append((d + 1, f"{capital(best)} tenia un {pct(b['ko_fet'])} de probabilitat de debilitar "
                               f"un Pokémon del rival; {chosen}, un {pct(c['ko_fet'])}."))
    elif _more(d2, 0.2):
        reasons.append((d2 + 0.5, f"Comptant també el torn següent, amb {best} tenies un {pct(b['ko_fet_2'])} de "
                                  f"probabilitat de debilitar un Pokémon del rival; amb {chosen}, un "
                                  f"{pct(c['ko_fet_2'])}."))
    d, d2 = c["ko_rebut"] - b["ko_rebut"], c.get("ko_rebut_2", 0.0) - b.get("ko_rebut_2", 0.0)
    if _more(d, 0.2):
        reasons.append((d + 1, f"Amb {chosen} tenies un {pct(c['ko_rebut'])} de probabilitat de perdre "
                               f"un Pokémon; amb {best}, un {pct(b['ko_rebut'])}."))
    elif _more(d2, 0.2):
        reasons.append((d2 + 0.5, f"Comptant també el torn següent, amb {chosen} tenies un {pct(c['ko_rebut_2'])} "
                                  f"de probabilitat de perdre un Pokémon; amb {best}, un {pct(b['ko_rebut_2'])}."))
    reasons += _hp_reasons(chosen, best, c, b)
    d = b.get("estat_rival", 0) - c.get("estat_rival", 0)
    if _more(d, 0.3) and b.get("estat_rival_quin") in STATUS_NAMES:
        tail = "no" if c.get("estat_rival", 0) < 0.05 else f"un {pct(c['estat_rival'])}"
        reasons.append((0.6 * d, f"{capital(best)} deixava el rival {STATUS_NAMES[b['estat_rival_quin']]} "
                                 f"({often(b['estat_rival'])}); {chosen}, {tail}."))
    d = c.get("estat_jo", 0) - b.get("estat_jo", 0)
    if _more(d, 0.3) and c.get("estat_jo_quin") in STATUS_NAMES:
        tail = "no" if b.get("estat_jo", 0) < 0.05 else f"un {pct(b['estat_jo'])}"
        reasons.append((0.6 * d, f"Amb {chosen} et quedaves {STATUS_NAMES[c['estat_jo_quin']]} "
                                 f"({often(c['estat_jo'])}); amb {best}, {tail}."))
    gains = {k: v - c.get("millores", {}).get(k, 0.0) for k, v in b.get("millores", {}).items()}
    if gains:
        stat = max(gains, key=gains.get)
        if _more(gains[stat], 0.9) and stat in STAT_ARTICLE:
            p = b.get("millores_p", {}).get(stat, 1.0)
            tail = "" if p >= 0.995 else f", {often(p)}"
            reasons.append((0.15 * gains[stat], f"{capital(best)} et pujava {STAT_ARTICLE[stat]} "
                                                f"(+{round(b['millores'][stat] / p)}) per als torns següents{tail}."))
    traps = {k: v - c.get("trampes", {}).get(k, 0.0) for k, v in b.get("trampes", {}).items()}
    if traps:
        h = max(traps, key=traps.get)
        if _more(traps[h], 0.5):
            reasons.append((0.3 * traps[h], f"Amb {best}, cada Pokémon que el rival fes entrar "
                                            f"{HAZARD_EFFECT.get(h, 'perdia vida')}."))
    if not reasons and "dany_fet_2" in b:
        d, d2 = b["dany_fet_2"] - c["dany_fet_2"], c["dany_rebut_2"] - b["dany_rebut_2"]
        if _more(d, 0.1):
            reasons.append((d, f"Comptant també el torn següent, amb {best} el rival acabava amb un {pct(d)} menys de "
                               f"vida que amb {chosen}."))
        if _more(d2, 0.1):
            reasons.append((d2, f"Comptant també el torn següent, amb {best} acabaves amb un {pct(d2)} més de vida que "
                                f"amb {chosen}."))
    reasons.sort(key=lambda r: -r[0])
    if not reasons and entry:
        return ["La diferència no ve del que passa al torn següent, sinó de com li va a cadascun contra el Pokémon "
                "del rival a partir de llavors."]
    if not reasons:
        return ["La diferència no ve del que passa en aquests dos torns, sinó de com queda la partida després: "
                "quin Pokémon queda al camp contra el del rival i com li va en els torns següents."]
    return [r[1] for r in reasons[:2]]


def shown_loss(loss: float, digits: int = 0) -> float:
    """Els punts perduts tal com es diuen a tot l'informe: arrodonits, però sense arribar a una marca que
    la decisió no té. 15,9 punts són 16; 14,7 són 14, perquè 15 ja seria una errada greu."""
    v = round(float(loss), digits)
    crosses = any(loss < limit <= v for limit, _, _ in DECISION_LABELS)
    return int(float(loss) * 10 ** digits) / 10 ** digits if crosses else v


def decision_label(loss: float, best: bool) -> tuple[str, str]:
    """(nom, símbol) d'una decisió: errada greu ??, error ?, imprecisió ?!, bona o la millor."""
    for limit, name, symbol in DECISION_LABELS:
        if loss >= limit:
            return name, symbol
    if best or loss < BEST_TOLERANCE:
        return "la millor", "✓"
    return "bona", ""


class Detail:
    """Per a qualitat.evaluate_game(detail=...): de les decisions de 'me' en guarda les alternatives,
    el que s'esperava del rival i el perquè. És una classe, i no una funció dins d'una altra, perquè
    es pugui enviar a un altre procés (qualitat.evaluate_split)."""

    def __init__(self, me: str):
        self.me = me

    def __call__(self, st, key, ev, chosen, best, known, model=None) -> dict:
        if key != self.me:
            return {}
        # Només les opcions mirades a dos torns: les altres quedaven més de 20 punts per sota de la
        # millor ja al primer (simulador.deepen), i el seu valor no s'hi pot comparar.
        order = sorted(ev.deep_rows or range(len(ev.actions)), key=lambda i: -ev.values[i])
        if ev.entry:
            return self.entry(st, key, ev, chosen, best, order, model)
        name, noun = action_name(ev.actions[chosen]), action_name(ev.actions[chosen], "nom")
        if not known:            # s'ha quedat, però no se sap amb quin moviment: compta el millor
            order = [i for i in order if i == chosen or ev.actions[i].kind == "switch"]
            name = f"quedar-te amb {st.sides[key].active.species}"
            noun = f"{st.sides[key].active.species} al camp"
        alts = [{"accio": capital(name if i == chosen else action_name(ev.actions[i])),
                 "valor": round(float(ev.values[i]), 1), "triada": i == chosen, "millor": i == best}
                for i in order if i in order[:5] or i == chosen]
        expected = sorted(zip(ev.opponent_actions, ev.opponent_mix), key=lambda x: -x[1])
        out = {"alternatives": alts,
               "nom_triada": name,                                 # a mitja frase: 'canviar a X'
               "nom_millor": name if best == chosen else action_name(ev.actions[best]),
               "moviment_suposat": "" if known else action_name(ev.actions[chosen]),
               "rival_esperat": [{"accio": action_name(o, "rival"), "p": round(float(p), 2)}
                                 for o, p in expected[:3] if p >= 0.15]}
        if chosen != best and round(float(ev.values[best] - ev.values[chosen]), 2) >= DECISION_LABELS[-1][0]:
            c, b = outcome(st, key, ev, chosen, model), outcome(st, key, ev, best, model)
            out["per_que"] = explain(noun, action_name(ev.actions[best], "nom"), c, b)
            out["efecte_triada"], out["efecte_millor"] = c, b
        return out

    def entry(self, st, key, ev, chosen, best, order, model) -> dict:
        """El mateix per a qui entra després d'un KO: les opcions són els Pokémon que quedaven."""
        names = [a.target.species for a in ev.actions]
        out = {"alternatives": [{"accio": names[i], "valor": round(float(ev.values[i]), 1), "triada": i == chosen,
                                 "millor": i == best} for i in order],
               "nom_triada": ENTRY + names[chosen], "nom_millor": ENTRY + names[best],
               "moviment_suposat": "", "rival_esperat": [], "caigut": st.sides[key].active.species}
        if chosen != best and round(float(ev.values[best] - ev.values[chosen]), 2) >= DECISION_LABELS[-1][0]:
            c, b = outcome(st, key, ev, chosen, model), outcome(st, key, ev, best, model)
            out["per_que"] = explain(names[chosen], names[best], c, b, entry=True)
            out["efecte_triada"], out["efecte_millor"] = c, b
        return out


# ------------------------------------------------------------------ equips desats pel servidor
def parse_picks(input_log: list[str]) -> dict[str, list[int]]:
    """Quins Pokémon ha portat cada jugador (índexs a l'equip, en l'ordre triat) segons les
    línies '>p1 team 2, 1, 3' (o '>p1 team 213') del registre d'entrades del simulador."""
    picks = {}
    for line in input_log:
        m = re.match(r">(p[12]) team (.+)$", line.strip())
        if m:
            raw = m.group(2).replace(" ", "")
            parts = raw.split(",") if "," in raw else list(raw)
            picks[m.group(1)] = [int(x) - 1 for x in parts if x.isdigit()]
    return picks


def parse_choices(input_log: list[str], log: str) -> dict[int, dict[str, tuple[str, bool]]]:
    """Què havia triat cada jugador a l'inici de cada torn, {torn: {costat: (acció, mega)}}, segons el
    registre d'entrades del simulador. Al registre públic del combat només surt el que s'arriba a fer:
    si un Pokémon cau abans de moure's, el moviment que havia triat no s'hi veu.

    Les entrades no diuen de quin torn són. Cada torn comença amb una tria de cada jugador, primer la
    de p1, i després hi ha els canvis obligats (un KO, U-turn...), que al registre públic surten com
    un |switch| més. Els canvis triats a l'inici no hi són: si es fan, ja surten al registre públic."""
    entries = [m.groups() for m in (re.match(r">(p[12]) ((?:move|switch|pass).*)$", x.strip()) for x in input_log) if m]
    switches, turn = {}, 0
    for line in log.split("\n"):
        if line.startswith("|turn|"):
            turn = int(line.split("|")[2])
            switches[turn] = {"p1": 0, "p2": 0}
        elif turn and line.startswith(("|switch|p1", "|switch|p2")):
            switches[turn][line[8:10]] += 1
    out, i = {}, 0
    for turn, seen in switches.items():
        first = entries[i:i + 2]
        if [k for k, _ in first] != ["p1", "p2"]:
            break                                # abandonament, o un registre que no quadra
        i += 2
        out[turn] = {}
        for key, what in first:
            words = what.split()
            if words[0] == "move" and len(words) > 1:
                out[turn][key] = ("move:" + to_id(words[1]), any(w.startswith("mega") for w in words[2:]))
            seen[key] -= words[0] == "switch"
        while i < len(entries) and entries[i][1].startswith("switch") and seen[entries[i][0]] > 0:
            seen[entries[i][0]] -= 1
            i += 1
    return out


def server_battle(battle_id: str, wait: float = 0.0, folder: Path | None = None) -> dict | None:
    """El que el servidor local desa d'un combat de l'agent (tools/showdown/tfg-equips.ts), o None.
    battle_id: l'identificador del combat o el nom d'un fitxer que el porti ("TFGAgent - battle-…").
    wait: segons que s'espera el fitxer (el servidor l'escriu just en acabar el combat)."""
    m = re.search(r"battle-[a-z0-9]+-\d+", battle_id)
    if not m:
        return None
    path = (folder or SERVER_TEAMS) / f"{m.group()}.json"
    end = time.time() + wait
    while not path.exists() and time.time() < end:
        time.sleep(0.25)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def server_teams(data: dict | None) -> dict | None:
    """{costat: [conjunts que ha portat]} d'un combat desat pel servidor (server_battle)."""
    if not data:
        return None
    picks = parse_picks(data.get("inputLog") or [])
    out = {}
    for side in ("p1", "p2"):
        team = data.get(f"{side}team") or []
        idx = [i for i in picks.get(side, range(len(team))) if 0 <= i < len(team)]
        if team:
            out[side] = [team[i] for i in idx]
    return out or None


# ------------------------------------------------------------------ l'informe
def reference(learn: bool = True, full_team: bool = False) -> dict:
    """Mitjana dels jugadors humans a les partides de validació i prova (REFERENCE), calculada igual
    que aquest informe. 'millor_opcio' fa servir la mateixa tolerància que l'informe: la millor
    opció o una a menys de BEST_TOLERANCE punts. Sense aprendre del rival no hi ha amb què comparar."""
    if not learn:
        return {}
    try:
        r = json.loads(REFERENCE["equip complet" if full_team else "aprenent"].read_text(encoding="utf-8"))
        h = next(x for x in r["bot_vs_persona"] if not x["bot"])
        return {"precisio": round(h["precisio"], 1),
                "millor_opcio": round(h.get("encerts_05", h["encerts"]), 3), "partides": r["partides"]}
    except (OSError, KeyError, StopIteration, ValueError):
        return {}


def pick_side(b, jugador: str | None) -> str:
    if jugador in (None, ""):
        return "p1"
    if jugador in ("p1", "p2"):
        return jugador
    for key, s in b.sides.items():
        if to_id(s.name) == to_id(jugador):
            return key
    raise SystemExit(f"A la partida no hi ha cap jugador que es digui '{jugador}' "
                     f"({b.sides['p1'].name} / {b.sides['p2'].name})")


def _team_info(side, sets: list[dict] | None = None) -> list[dict]:
    """Els sis de la vista prèvia. sets: l'equip complet, si se sap (equips del servidor): llavors
    també els moviments, l'objecte i l'habilitat dels que no han sortit, i quins s'han portat."""
    seen = {to_id(m.preview_species or m.species): m for m in side.mons}
    out = []
    for name in side.preview or [m.species for m in side.mons]:
        m = seen.get(to_id(name)) or next((x for x in side.mons if to_id(x.species.split("-")[0])
                                           == to_id(name.split("-")[0])), None)
        s = next((x for x in sets or [] if to_id(x.get("species", "").split("-")[0])
                  == to_id(name.rstrip("-*").split("-")[0])), None)
        entry = dex.species(m.species if m else name) or {}
        moves = [move_name(x) for x in (m.moves if m else [])]
        if s is not None:
            moves = [move_name(to_id(x)) for x in s.get("moves", []) if x]
        ability = (m.ability if m else "") or (s or {}).get("ability", "") or ""
        mega_abilities = list(entry.get("abilities") or []) if m is not None and m.mega else []
        if len(mega_abilities) == 1:      # megaevolucionat: la de la mega (l'equip porta la d'abans)
            ability = mega_abilities[0]
        out.append({"especie": m.species if m else name.rstrip("-*"),
                    "tipus": entry.get("types", []),
                    "ha_sortit": m is not None, "debilitat": bool(m and m.fainted),
                    "portat": None if sets is None else s is not None,
                    "objecte": (m.item if m else "") or (s or {}).get("item", "") or "",
                    "habilitat": ability,
                    "moviments": moves})
    return out


def chart_values(torns: list[dict], values: dict[int, dict], me: str, finished: bool) -> dict[int, tuple]:
    """{torn: (abans, després)}: la probabilitat de guanyar de la gràfica, per al jugador me. A l'inici de cada
    torn és el valor de la seva millor opció, el mateix que surt a la decisió: com que ja mira els torns
    següents, prediu qui guanya força millor que el model tot sol (results/qualitat_apren/resultats.md). Al
    torn que no en té, el model. finished: la partida ha acabat normal i l'últim punt és el resultat."""
    def value(n: int, win_p1: float) -> float:
        return round(values[n]["valor_millor"] if n in values else win_p1 if me == "p1" else 100 - win_p1, 1)

    starts = [value(t["torn"], t["win_p1"]) for t in torns]
    if torns:
        n, win = torns[-1]["torn"] + 1, torns[-1]["win_p1_despres"]
        starts.append((win if me == "p1" else 100 - win) if finished else value(n, win))
    return {t["torn"]: (starts[i], starts[i + 1]) for i, t in enumerate(torns)}


def _moment_parts(t: dict, d: dict | None) -> dict | None:
    """Les parts del canvi d'un torn (sumen win_despres − win_abans). d: el que se sap del torn
    (qualitat.evaluate_game): la decisió o, si només hi havia una opció, el seu valor."""
    if not d or "valor_triada" not in d:
        return None
    entry = t.get("entrada")
    lost = 0.0 if entry is None else entry["valor_triada"] - entry["valor_millor"]      # qui ha entrat després del KO
    parts = {"decisio": round(d["valor_triada"] - t["win_abans"], 1)}        # win_abans és el valor de la millor
    if "valor_amb_rival" in d:
        parts["rival"] = round(d["valor_amb_rival"] - d["valor_triada"], 1)
        parts["atzar"] = round(t["win_despres"] - d["valor_amb_rival"] - lost, 1)
    else:
        parts["resta"] = round(t["win_despres"] - d["valor_triada"] - lost, 1)
    if entry is not None:
        parts["entrada"] = round(lost, 1)
    return parts


def _surprise(f: dict | None, better: bool) -> str:
    """Per què un torn ha anat millor (better) o pitjor del que es podia esperar de les dues jugades que
    s'han fet (turn_facts): algú que cau o que aguanta quan no era segur, o que cau abans de moure's; més o
    menys vida perduda, o el Pokémon que ha fet entrar el rival. '' si no hi ha res de prou clar."""
    if not f:
        return ""
    worse, luckier = ("rival", "jo") if better else ("jo", "rival")        # a qui li ha anat malament i a qui bé
    a, b = f[worse], f[luckier]
    facts = []
    if a["caigut"]:
        odds = f"{'només ' * (a['p_caure'] < 0.5)}queia el {pct(a['p_caure'])} de les vegades" \
            if a["p_caure"] >= 0.01 else "no s'esperava"
        facts.append((1 - a["p_caure"], f"{a['caigut']} ha caigut, i {odds}"))
    if not b["caigut"]:
        who, lost, would = ("no has", "perdies", "perdries") if luckier == "jo" else ("el rival no ha", "perdia", "perdria")
        odds = f"semblava segur que en {would} un" if b["p_caure"] >= 0.995 \
            else f"en {lost} un el {pct(b['p_caure'])} de les vegades"
        facts.append((b["p_caure"], f"{who} perdut cap Pokémon, i {odds}"))
    score, text = max(facts, default=(0.0, ""))
    if score >= KO_SURPRISE:
        return text
    gaps = {worse: a["vida"] - a["vida_prevista"], luckier: b["vida_prevista"] - b["vida"]}
    side = max(gaps, key=gaps.get)
    if side == luckier and gaps[side] >= HP_SURPRISE and a["caigut"] and f.get("abans", {}).get(worse):
        lost = "que perdessis" if side == "jo" else "que el rival perdés"
        return f"{a['caigut']} ha caigut abans de moure's, i s'esperava {lost} un {pct(b['vida_prevista'])} de vida"
    if gaps[side] >= HP_SURPRISE and f[side]["vida"] <= 1:
        return _hp_surprise(side == "jo", f[side]["vida"], f[side]["vida_prevista"], more=side == worse)
    return f"després del KO, el rival ha fet entrar {f['entra_rival']}" if f["entra_rival"] else ""


def _hp_surprise(mine: bool, lost: float, wait: float, more: bool) -> str:
    """'has perdut un 60% de vida, i se n'esperava un 30%': més (more) o menys vida perduda del previst."""
    who, has = ("", "has") if mine else ("el rival ", "ha")
    if lost < -0.01:                                      # en surt amb més vida de la que tenia
        waited = f"s'esperava que en {'perdessis' if mine else 'perdés'} un {pct(wait)}" if wait >= 0.01 \
            else "no se n'esperava tanta"
        return f"{who}{has} recuperat un {pct(-lost)} de vida, i {waited}"
    waited = f"se n'esperava un {pct(wait)}" if wait >= 0.01 else "no se n'esperava gens"
    if lost < 0.01:
        return f"{who}no {has} perdut vida, i {waited}"
    return f"{who}{'' if more else 'només '}{has} perdut un {pct(lost)} de vida, i {waited}"


def _moment_cause(t: dict, parts: dict | None, luck: list[dict], me: str, facts: dict | None = None) -> tuple[str, str]:
    """(causa principal, sintagma) d'un moment clau: 'El moment clau ... sobretot per <sintagma>' (per)."""
    delta = t["win_despres"] - t["win_abans"]
    good = [x for x in luck if x["a_favor"] == me]
    bad = [x for x in luck if x["a_favor"] != me]
    if parts is None:
        if delta < 0 and bad:
            return "atzar", "la mala sort"
        if delta > 0 and good:
            return "atzar", "la sort"
        fallen = [e["pokemon"] for e in t["esdeveniments"]
                  if e["tipus"] == "debilitat" and (e["costat"] == me) == (delta < 0)]
        return "torn", f"la caiguda {de(fallen[0])}" if fallen else "com ha anat el torn"
    same = {k: v for k, v in parts.items() if v * delta > 0}
    main = max(same, key=lambda k: abs(same[k])) if same else max(parts, key=lambda k: abs(parts[k]))
    d = t["decisio"]
    if main == "decisio" and d is None:
        main = "atzar"
    rival = t["accio_rival"].replace("canviar a ", "canvi a ", 1)
    if main == "resta":
        # El rival ha fet una jugada que el simulador no podia preveure (un Pokémon o un moviment
        # que encara no s'havia vist): si no hi ha hagut sort, la causa més probable és aquesta.
        if (delta < 0 and bad) or (delta > 0 and good):
            main = "atzar"
        elif rival:
            main = "rival"
        else:
            main = "atzar"
    if main == "decisio":
        return "decisio", f"la teva decisió ({d['nom_triada']} en lloc {de(d['nom_millor'])})"
    if main == "entrada":
        e = t["entrada"]
        chosen, best = (e[k].removeprefix(ENTRY) for k in ("nom_triada", "nom_millor"))
        return "entrada", f"el Pokémon que has fet entrar després del KO ({chosen} en lloc {de(best)})"
    if main == "rival":
        if t.get("rival_es_queda"):              # se sap que s'ha quedat, però no amb quin moviment
            return "rival", f"la decisió del rival de quedar-se amb {t['actiu_rival']}"
        if delta < 0:
            return "rival", f"la jugada del rival ({rival})"
        return "rival", f"la jugada del rival, que t'ha afavorit ({rival})"
    if (bad if delta < 0 else good):
        return "atzar", "la mala sort" if delta < 0 else "la sort"
    why = _surprise(facts, better=delta > 0)
    if not why and facts and len(facts["queden"]) == 2:       # ha passat el que tocava: el que canvia és com queda
        mine, theirs = facts["queden"]
        theirs = f"l'{theirs}" if elides(theirs) else f"el {theirs}"
        return "atzar", f"com queda la partida després del torn, amb el teu {mine} contra {theirs} del rival"
    return "atzar", f"un torn {'millor' if delta > 0 else 'pitjor'} del previst" + (f": {why}" if why else "")


def build_report(rec: dict, jugador: str | None = None, model=None, learn: bool = True,
                 anonymous: bool = False, teams: dict | None = None, choices: dict | None = None,
                 processos: int = 1) -> dict:
    """Totes les dades de l'informe d'una partida vista pel jugador 'jugador' (p1, p2 o nom).
    teams: equips complets ({costat: conjunts portats}, server_teams); choices: què va triar cadascú
    a cada torn (parse_choices). Només es fan servir els del jugador: del rival, l'informe sap el
    mateix que sabia el jugador durant la partida."""
    from aprenentatge.analitzar_partida import analyse
    from aprenentatge.precisio import load_model
    from aprenentatge.qualitat import stayed_in

    log = rec["log"]
    b = parse_log(log)
    me = pick_side(b, jugador)
    opp = other(me)
    model = model or load_model()
    mine_team = {me: teams[me]} if teams and teams.get(me) else None
    picked = {n: {me: c[me]} for n, c in (choices or {}).items() if me in c}
    res = analyse(rec, model=model, learn=learn, detail=Detail(me), facts=turn_facts, teams=mine_team,
                  choices=picked, me=me, processos=processos)
    events, luck = narrate(log)
    win = chart_values(res["torns"], res["valors"], me, finished=b.ending == "normal" and b.winner is not None)
    mine = {d["torn"]: d for d in res["decisions"] if d["costat"] == me and not d["entrada"]}
    entries = {d["torn"]: d for d in reversed(res["decisions"]) if d["costat"] == me and d["entrada"]}
    rows = {int(r["torn"]): r for r in b.rows}
    turns = []
    for t in res["torns"]:
        n = t["torn"]
        row = rows.get(n, {})
        d = mine.get(n)
        if d is not None:
            d = dict(d)
            d["valoracio"], d["simbol"] = decision_label(d["perdua"], d["es_la_millor"])
            d["no_feta"] = "" if d["feta"] else NOT_DONE[bool(row.get(f"{me}_accio"))]
        e = entries.get(n)
        if e is not None:
            e = dict(e, no_feta="")
            e["valoracio"], e["simbol"] = decision_label(e["perdua"], e["es_la_millor"])
        turns.append({
            "torn": n, "win_abans": win[n][0], "win_despres": win[n][1],
            "actiu_jo": row.get(f"{me}_actiu", ""), "actiu_rival": row.get(f"{opp}_actiu", ""),
            "accio_jo": turn_action(row, me, b.sides[me], picked.get(n, {}).get(me)),
            "accio_rival": turn_action(row, opp, b.sides[opp]), "rival_es_queda": stayed_in(row, opp),
            "decisio": d, "entrada": e, "sort": luck.get(n, []), "esdeveniments": events.get(n, []),
        })
    # Torns amb esdeveniments però sense Win% després (l'últim, si s'abandona o s'acaba el temps).
    covered = {t["torn"] for t in turns}
    extra = []
    for n in sorted(k for k, evs in events.items() if k > 0 and evs and k not in covered):
        row = rows.get(n, {})
        extra.append({"torn": n, "win_abans": None, "win_despres": None,
                      "actiu_jo": row.get(f"{me}_actiu", ""), "actiu_rival": row.get(f"{opp}_actiu", ""),
                      "accio_jo": turn_action(row, me, b.sides[me], picked.get(n, {}).get(me)),
                      "accio_rival": turn_action(row, opp, b.sides[opp]),
                      "decisio": None, "entrada": None, "sort": luck.get(n, []), "esdeveniments": events.get(n, [])})

    # Moments clau: els canvis més grans de la partida (des del punt de vista del jugador).
    moments = []
    for t in sorted(turns, key=lambda t: -abs(t["win_despres"] - t["win_abans"]))[:KEY_MOMENTS]:
        delta = t["win_despres"] - t["win_abans"]
        if abs(delta) < KEY_MIN_DELTA:
            break
        value = res["valors"].get(t["torn"])
        parts = _moment_parts(t, value)
        facts, row = (value or {}).get("fets"), rows.get(t["torn"], {})
        if facts:
            facts["abans"] = {"jo": bool(row.get(f"{me}_cau_abans")), "rival": bool(row.get(f"{opp}_cau_abans"))}
        cause, phrase = _moment_cause(t, parts, t["sort"], me, facts)
        moments.append({"torn": t["torn"], "win_abans": t["win_abans"], "win_despres": t["win_despres"],
                        "canvi": round(delta, 1), "parts": parts, "causa": cause, "frase": phrase,
                        "sense_alternativa": t["decisio"] is None and parts is not None})
    moments.sort(key=lambda m: m["torn"])
    for i, m in enumerate(moments, start=1):
        m["numero"] = i

    decisions = [d for t in turns for d in (t["decisio"], t["entrada"]) if d is not None]
    counts = {name: sum(1 for d in decisions if d["valoracio"] == name) for _, name, _ in DECISION_LABELS}
    side_summary = res["resum"][me]["decisions"]
    rival_summary = res["resum"][opp]["decisions"]
    winner = res["partida"]["guanyador"]
    result = None if winner is None else ("victoria" if winner == me else "derrota")
    if b.ending == "tie":
        result = "empat"

    names = {"jo": b.sides[me].name or me, "rival": b.sides[opp].name or opp}
    if anonymous:            # sense noms ni l'identificador (porta a la repetició pública, amb els noms)
        names = {"jo": "Tu", "rival": "Rival"}
        rec = dict(rec, id="")
    report = {
        "versio": 1,
        "generat": time.strftime("%Y-%m-%d %H:%M"),
        "partida": {"id": rec.get("id", ""), "format": rec.get("format", "") or "[Gen 9 Champions] BSS Reg M-D",
                    "data": time.strftime("%Y-%m-%d", time.localtime(rec["uploadtime"]))
                    if rec.get("uploadtime") else time.strftime("%Y-%m-%d"),
                    "torns": max(rows) if rows else 0, "final": b.ending},
        "jo": me, "rival": opp, "noms": names, "resultat": result,
        # Win% a l'inici de cada torn i, al final, el resultat (o l'inici de l'últim torn si
        # la partida no acaba normal: llavors 'final' és fals).
        "punts": ([{"torn": t["torn"], "win": t["win_abans"]} for t in turns]
                  + ([{"torn": turns[-1]["torn"] + 1, "win": turns[-1]["win_despres"],
                       "final": b.ending == "normal"}] if turns else [])),
        "torns": sorted(turns + extra, key=lambda t: t["torn"]),
        "inici": events.get(0, []),
        "decisions": decisions,
        "moments": moments,
        "resum": {"precisio": side_summary["precisio"], "millor_opcio": side_summary["millor_opcio"],
                  "jutjades": side_summary["jutjades"],
                  "encerts": sum(1 for d in decisions if d["valoracio"] == "la millor"),
                  "perdua_mitjana": side_summary["perdua_mitjana"], "comptes": counts,
                  "precisio_rival": rival_summary["precisio"],
                  "sort_a_favor": sum(1 for t in turns for x in t["sort"] if x["a_favor"] == me),
                  "sort_en_contra": sum(1 for t in turns for x in t["sort"] if x["a_favor"] != me),
                  "referencia": reference(learn, mine_team is not None)},
        "equips": {"jo": _team_info(b.sides[me], (mine_team or {}).get(me)), "rival": _team_info(b.sides[opp])},
        # True: es coneix tot l'equip del jugador (els moviments que no ha fet servir també compten)
        "equip_complet": mine_team is not None,
    }
    report["titular"] = headline(report)
    return report


def headline(r: dict) -> list[str]:
    """Dues o tres frases que resumeixen la partida per al jugador."""
    s, out = r["resum"], []
    n = r["partida"]["torns"]
    end = r["partida"]["final"]
    if r["resultat"] == "victoria":
        out.append("Has guanyat: el rival ha abandonat." if end == "forfeit" else
                   "Has guanyat: el rival s'ha quedat sense temps." if end == "timer" else
                   f"Has guanyat en {n} torns.")
    elif r["resultat"] == "derrota":
        out.append("Has perdut: has abandonat." if end == "forfeit" else
                   "Has perdut: t'has quedat sense temps." if end == "timer" else
                   f"Has perdut en {n} torns.")
    elif r["resultat"] == "empat":
        out.append(f"Empat en {n} torns.")
    if s["jutjades"]:
        ref = s["referencia"].get("precisio")
        ref_txt = f" (la mitjana dels jugadors és de {ref:.0f})" if ref else ""
        encert = r.get("textos", {}).get("encert", "has triat la millor opció")          # a VGC es compta diferent
        out.append(f"La teva precisió ha estat de {s['precisio']:.0f}{ref_txt}: {encert} "
                   f"en {s['encerts']} de les {s['jutjades']} decisions que es poden comparar.")
    want = 1 if r["resultat"] == "victoria" else -1
    key = [m for m in r["moments"] if m["canvi"] * want > 0]
    if key:
        m = max(key, key=lambda m: abs(m["canvi"]))
        out.append(f"El moment clau ha estat el torn {m['torn']} (del {m['win_abans']:.0f}% al "
                   f"{m['win_despres']:.0f}%), sobretot {per(m['frase'])}.")
    worst = max(r["decisions"], key=lambda d: d["perdua"], default=None)
    if worst is not None and worst["perdua"] >= DECISION_LABELS[-1][0]:
        when, best = f"al torn {worst['torn']}", worst.get("curt_millor") or worst["nom_millor"]
        if worst["entrada"]:
            when, best = f"{when}, després del KO", best.removeprefix(ENTRY)
        out.append(f"La decisió que més t'ha costat: {when}, {worst.get('curt_triada') or worst['nom_triada']} en lloc {de(best)} "
                   f"({shown_loss(worst['perdua']):.0f} punts menys).")
    return out


# ------------------------------------------------------------------ fitxer i navegador
def write_report(report: dict, path: Path | None = None) -> Path:
    from aprenentatge.informe_html import render
    if path is None:
        OUT.mkdir(parents=True, exist_ok=True)
        rid = report["partida"]["id"] or "partida"
        path = OUT / f"informe_{rid}_{report['jo']}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(report), encoding="utf-8")
    return path


def main() -> None:
    from aprenentatge.analitzar_partida import PROCESSOS, find_replay
    ap = argparse.ArgumentParser(description="Informe d'una partida per al jugador (pàgina web)")
    ap.add_argument("partida", help="identificador, enllaç de replay.pokemonshowdown.com o fitxer")
    ap.add_argument("--jugador", help="p1, p2 o el nom del jugador (per defecte, p1)")
    ap.add_argument("--sortida", type=Path, help="fitxer HTML (per defecte, informes/)")
    ap.add_argument("--anonim", action="store_true", help="sense els noms dels jugadors")
    ap.add_argument("--no-obrir", action="store_true", help="no obrir el navegador")
    ap.add_argument("--sense-aprendre", action="store_true",
                    help="no corregir el dany amb els cops vistos durant la partida")
    ap.add_argument("--format", help="nom del format, si el fitxer no el porta (logs de l'agent)")
    ap.add_argument("--processos", type=int, default=PROCESSOS,
                    help="entre quants processos es reparteixen els torns (per defecte, %(default)s)")
    ap.add_argument("--esperar-equips", type=float, default=0.0, metavar="SEGONS",
                    help="esperar els equips que desa el servidor local en acabar el combat")
    args = ap.parse_args()
    rival.use("producte")                 # què sol portar cada espècie, amb totes les partides
    print(f"Preparant l'informe de {args.partida}... (tarda uns segons)", file=sys.stderr, flush=True)
    rec = find_replay(args.partida)
    if args.format and not rec.get("format"):
        rec["format"] = args.format
    data = server_battle(rec.get("id", ""), wait=args.esperar_equips) if rec.get("id") else None
    report = build_report(rec, jugador=args.jugador, learn=not args.sense_aprendre, anonymous=args.anonim,
                          teams=server_teams(data),
                          choices=parse_choices(data.get("inputLog") or [], rec["log"]) if data else None,
                          processos=args.processos)
    path = write_report(report, args.sortida)
    print(f"Informe: {path}")
    if not args.no_obrir:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
