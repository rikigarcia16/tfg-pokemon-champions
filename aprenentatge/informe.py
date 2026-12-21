"""Informe d'una partida per al jugador: una pàgina web que s'obre al navegador.

    python -m aprenentatge.informe gen9championsbssregmd-2723734843
    python -m aprenentatge.informe <id o enllaç o fitxer> --jugador p2      (o el nom del jugador)
    python -m aprenentatge.informe <partida> --anonim --sortida informe.html --no-obrir

Després d'una partida contra l'agent (agent/play_vs_human.py) l'informe es fa sol.

Què hi ha, des del punt de vista d'un jugador ("tu"):
  - la probabilitat de guanyar torn a torn (model de victòria, aprenentatge/precisio.py)
  - les decisions: cada acció comparada amb les alternatives del mateix torn
    (aprenentatge/qualitat.py), amb la millor opció i el perquè en paraules de jugador:
    quant dany feia i rebia cada opció i amb quina probabilitat debilitava o perdia un Pokémon,
    segons el simulador d'un torn (aprenentatge/simulador.py)
  - la sort de cada torn (crítics, fallades, paràlisis, retrocessos, efectes secundaris...),
    que no compta per jutjar les decisions
  - els moments clau: els torns que més han canviat la partida, amb el canvi repartit en
    quatre parts que sumen el total:
        canvi = (valor millor − Win% a l'inici)                    el previst (amb la millor opció)
              + (valor triada − valor millor)                       la teva decisió (≤ 0)
              + (valor amb la jugada real del rival − valor triada) la jugada del rival
              + (Win% després − valor amb les dues jugades reals)   atzar i altres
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

from agent import dex
from aprenentatge.parser import _parse_hp, parse_log, to_id
from aprenentatge.precisio import game_accuracy

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "informes"                       # privat: hi surten noms de jugadors (.gitignore)
# Equips dels combats de l'agent, desats pel servidor local (tools/showdown/tfg-equips.ts).
SERVER_TEAMS = ROOT / "showdown" / "logs" / "tfg"
REFERENCE = {False: ROOT / "results" / "qualitat" / "resultats.json",          # sense aprendre del rival
             True: ROOT / "results" / "qualitat_apren" / "resultats.json"}     # aprenent (per defecte)

# Valoració d'una decisió per la pèrdua de Win% respecte de la millor opció. A les 58.974
# decisions de validació i prova (aprenent del rival, com l'informe; simulador del 20-12), el 16%
# perden 5 punts o més, el 8% 10 o més i el 2,3% 20 o més: una partida típica té 0-2 decisions
# marcades per jugador.
DECISION_LABELS = ((20.0, "errada greu", "??"), (10.0, "error", "?"), (5.0, "imprecisió", "?!"))
BEST_TOLERANCE = 0.5                          # a menys de mig punt de la millor, és la millor
KEY_MOMENTS, KEY_MIN_DELTA = 3, 8.0           # moments clau: com a molt 3, de 8 punts o més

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
        if self.ctx is not None and self.ctx["objectiu"] == (side, species):
            self.ctx["ko"] = True
        self._add("debilitat", f"{mon_ref(side, species)} es debilita", side)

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
        self._add("costat", a[1].split(":", 1)[-1].strip(), a[0][:2], fi=False)

    def _h_sideend(self, a):
        self._add("costat", a[1].split(":", 1)[-1].strip(), a[0][:2], fi=True)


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


def elides(word: str) -> bool:
    """Si davant de 'word' "de" passa a ser "d'": vocal o h i vocal (també noms anglesos de
    moviments i Pokémon: d'Earthquake, d'Heatran)."""
    s = word.lower()
    return s[:1] in "aeiouàèéíòóú" or (s[:1] == "h" and s[1:2] in "aeiou")


def de(word: str) -> str:
    """'de X' o "d'X"."""
    return f"d'{word}" if elides(word) else f"de {word}"


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


# ------------------------------------------------------------------ el perquè d'una decisió
def _team(side) -> list:
    return list(side.mons) + list(getattr(side, "reserve", []))


def _hp(side) -> float:
    return sum(0.0 if m.fainted else m.hp for m in _team(side))


def _kos(side) -> int:
    return sum(1 for m in _team(side) if m.fainted)


def outcome(b, key: str, ev, i: int) -> dict:
    """Què passa de mitjana aquest torn si el jugador fa l'opció i, contra el que s'espera del
    rival (la mateixa barreja que fa servir el valor de l'opció):
      dany_fet, dany_rebut   vida neta que perd el rival i que perds tu (fracció, sumant tot
                             l'equip; és negativa si es cura més del que rep)
      ko_fet, ko_rebut       probabilitat de debilitar un Pokémon del rival / de perdre'n un
      estat_rival, estat_jo  probabilitat que un Pokémon quedi amb un estat nou, i quin
      millores               mitjana d'etapes que guanyes de cada estadística
      trampes                probabilitat de posar cada trampa (Stealth Rock...) al camp del rival"""
    from aprenentatge.simulador import HAZARDS, clone, resolve
    opp = other(key)
    base = clone(b)
    base.sides[opp].reserve = []          # com a option_values: el que no s'ha vist del rival no hi és
    hp_me, hp_opp = _hp(base.sides[key]), _hp(base.sides[opp])
    ko_me, ko_opp = _kos(base.sides[key]), _kos(base.sides[opp])
    st_me = [m.status for m in _team(base.sides[key])]
    st_opp = [m.status for m in _team(base.sides[opp])]
    boosts0 = dict(base.sides[key].boosts)
    traps0 = {h: base.sides[opp].conditions.get(h, 0) for h in HAZARDS}
    acc = {"dany_fet": 0.0, "dany_rebut": 0.0, "ko_fet": 0.0, "ko_rebut": 0.0}
    status = {"estat_rival": {}, "estat_jo": {}}
    boosts, traps = {}, {}
    a = ev.actions[i]
    for j, o in enumerate(ev.opponent_actions):
        q = float(ev.opponent_mix[j])
        if q <= 1e-9:
            continue
        pair = (a, o) if key == "p1" else (o, a)
        for p, st in resolve(base, *pair):
            w = q * p
            acc["dany_fet"] += w * (hp_opp - _hp(st.sides[opp]))
            acc["dany_rebut"] += w * (hp_me - _hp(st.sides[key]))
            acc["ko_fet"] += w * (_kos(st.sides[opp]) > ko_opp)
            acc["ko_rebut"] += w * (_kos(st.sides[key]) > ko_me)
            for name, before, side in (("estat_rival", st_opp, st.sides[opp]), ("estat_jo", st_me, st.sides[key])):
                new = next((m.status for m, s0 in zip(_team(side), before)
                            if m.status and not s0 and not m.fainted), None)
                if new:
                    status[name][new] = status[name].get(new, 0.0) + w
            for stat, n in st.sides[key].boosts.items():
                gain = n - boosts0.get(stat, 0)
                if gain > 0:
                    boosts[stat] = boosts.get(stat, 0.0) + w * gain
            for h in HAZARDS:
                if st.sides[opp].conditions.get(h, 0) > traps0[h]:
                    traps[h] = traps.get(h, 0.0) + w
    out = {k: round(v, 3) for k, v in acc.items()}
    for name, dist in status.items():
        out[name] = round(sum(dist.values()), 3)
        out[name + "_quin"] = max(dist, key=dist.get) if dist else ""
    out["millores"] = {k: round(v, 2) for k, v in boosts.items()}
    out["trampes"] = {k: round(v, 3) for k, v in traps.items()}
    return out


def _hp_reasons(chosen: str, best: str, c: dict, b: dict) -> list[tuple[float, str]]:
    reasons = []
    d = b["dany_fet"] - c["dany_fet"]
    if d >= 0.15:
        if min(b["dany_fet"], c["dany_fet"]) >= 0:
            text = (f"{capital(best)} treia de mitjana un {pct(b['dany_fet'])} de vida al rival; "
                    f"{chosen}, un {pct(c['dany_fet'])}.")
        else:
            text = f"Amb {best}, el rival acabava el torn amb un {pct(d)} menys de vida que amb {chosen}."
        reasons.append((d, text))
    d = c["dany_rebut"] - b["dany_rebut"]
    if d >= 0.15:
        if min(b["dany_rebut"], c["dany_rebut"]) >= 0:
            text = (f"Amb {best} rebies de mitjana un {pct(b['dany_rebut'])} de dany; "
                    f"amb {chosen}, un {pct(c['dany_rebut'])}.")
        else:
            text = f"Amb {best} acabaves el torn amb un {pct(d)} més de vida que amb {chosen}."
        reasons.append((d, text))
    return reasons


def explain(chosen: str, best: str, c: dict, b: dict) -> list[str]:
    """Una o dues frases que expliquen per què la millor opció era millor que la triada.
    chosen/best: noms en forma 'nom' (Earthquake, el canvi a Corviknight); c/b: outcome()."""
    reasons = []
    d = b["ko_fet"] - c["ko_fet"]
    if d >= 0.2:
        reasons.append((d + 1, f"{capital(best)} tenia un {pct(b['ko_fet'])} de probabilitat de debilitar "
                               f"un Pokémon del rival; {chosen}, un {pct(c['ko_fet'])}."))
    d = c["ko_rebut"] - b["ko_rebut"]
    if d >= 0.2:
        reasons.append((d + 1, f"Amb {chosen} tenies un {pct(c['ko_rebut'])} de probabilitat de perdre "
                               f"un Pokémon; amb {best}, un {pct(b['ko_rebut'])}."))
    reasons += _hp_reasons(chosen, best, c, b)
    d = b.get("estat_rival", 0) - c.get("estat_rival", 0)
    if d >= 0.3 and b.get("estat_rival_quin") in STATUS_NAMES:
        tail = "no" if c.get("estat_rival", 0) < 0.05 else f"un {pct(c['estat_rival'])}"
        reasons.append((0.6 * d, f"{capital(best)} deixava el rival {STATUS_NAMES[b['estat_rival_quin']]} "
                                 f"(un {pct(b['estat_rival'])} de les vegades); {chosen}, {tail}."))
    d = c.get("estat_jo", 0) - b.get("estat_jo", 0)
    if d >= 0.3 and c.get("estat_jo_quin") in STATUS_NAMES:
        reasons.append((0.6 * d, f"Amb {chosen} et quedaves {STATUS_NAMES[c['estat_jo_quin']]} un "
                                 f"{pct(c['estat_jo'])} de les vegades; amb {best}, un {pct(b.get('estat_jo', 0))}."))
    gains = {k: v - c.get("millores", {}).get(k, 0.0) for k, v in b.get("millores", {}).items()}
    if gains:
        stat = max(gains, key=gains.get)
        if gains[stat] >= 0.9 and stat in STAT_ARTICLE:
            reasons.append((0.15 * gains[stat], f"{capital(best)} et pujava {STAT_ARTICLE[stat]} "
                                                f"(+{round(b['millores'][stat])}) per als torns següents."))
    traps = {k: v - c.get("trampes", {}).get(k, 0.0) for k, v in b.get("trampes", {}).items()}
    if traps:
        h = max(traps, key=traps.get)
        if traps[h] >= 0.5:
            reasons.append((0.3 * traps[h], f"{capital(best)} posava {move_name(h)} al camp del rival, "
                                            f"que li fa mal cada vegada que hi entra un Pokémon."))
    reasons.sort(key=lambda r: -r[0])
    if not reasons:
        return ["La diferència no ve del que passa en aquest torn, sinó de com queda la partida després: "
                "quin Pokémon queda al camp contra el del rival i com li va en els torns següents."]
    return [r[1] for r in reasons[:2]]


def decision_label(loss: float, best: bool) -> tuple[str, str]:
    """(nom, símbol) d'una decisió: errada greu ??, error ?, imprecisió ?!, bona o la millor."""
    for limit, name, symbol in DECISION_LABELS:
        if loss >= limit:
            return name, symbol
    if best or loss < BEST_TOLERANCE:
        return "la millor", "✓"
    return "bona", ""


def make_detail(me: str):
    """Funció per a qualitat.evaluate_game(detail=...): de les decisions de 'me' en guarda les
    alternatives, el que s'esperava del rival, el perquè i el valor amb la jugada real del rival."""

    def detail(st, key, ev, chosen, best, row):
        if key != me:
            return {}
        order = sorted(range(len(ev.actions)), key=lambda i: -ev.values[i])
        alts = [{"accio": capital(action_name(ev.actions[i])), "valor": round(float(ev.values[i]), 1),
                 "triada": i == chosen, "millor": i == best} for i in order[:5]]
        if chosen not in order[:5]:
            alts.append({"accio": capital(action_name(ev.actions[chosen])),
                         "valor": round(float(ev.values[chosen]), 1), "triada": True, "millor": False})
        expected = sorted(zip(ev.opponent_actions, ev.opponent_mix), key=lambda x: -x[1])
        out = {"alternatives": alts,
               "nom_triada": action_name(ev.actions[chosen]),      # a mitja frase: 'canviar a X'
               "nom_millor": action_name(ev.actions[best]),
               "rival_esperat": [{"accio": action_name(o, "rival"), "p": round(float(p), 2)}
                                 for o, p in expected[:3] if p >= 0.15]}
        if chosen != best and round(float(ev.values[best] - ev.values[chosen]), 2) >= DECISION_LABELS[-1][0]:
            c, b = outcome(st, key, ev, chosen), outcome(st, key, ev, best)
            out["per_que"] = explain(action_name(ev.actions[chosen], "nom"),
                                     action_name(ev.actions[best], "nom"), c, b)
            out["efecte_triada"], out["efecte_millor"] = c, b
        opp = other(key)
        accio = row.get(f"{opp}_accio", "")
        j = next((j for j, o in enumerate(ev.opponent_actions)
                  if accio and o.matches(accio, row.get(f"{opp}_mega", 0))), None)
        if j is not None:
            out["valor_amb_rival"] = round(float(ev.matrix[chosen, j]), 2)
        return out

    return detail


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


def server_teams(battle_id: str, wait: float = 0.0, folder: Path | None = None) -> dict | None:
    """{costat: [conjunts que ha portat]} d'un combat de l'agent, si el servidor local l'ha desat.
    wait: segons que s'espera el fitxer (el servidor l'escriu just en acabar el combat)."""
    path = (folder or SERVER_TEAMS) / f"{battle_id}.json"
    end = time.time() + wait
    while not path.exists() and time.time() < end:
        time.sleep(0.25)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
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
def reference(learn: bool = True) -> dict:
    """Mitjana dels jugadors humans a les partides de validació i prova (results/qualitat_apren
    o results/qualitat, calculades igual que aquest informe). 'millor_opcio' fa servir la mateixa
    tolerància que l'informe: la millor opció o una a menys de BEST_TOLERANCE punts."""
    try:
        r = json.loads(REFERENCE[learn].read_text(encoding="utf-8"))
        h = next(x for x in r["bot_vs_persona"] if not x["bot"])
        return {"precisio": round(h["precisio"], 1),
                "millor_opcio": round(h.get("encerts_05", h["encerts"]), 3),
                "partides": r["partides"]}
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


def _single_option_parts(log: str, learn: bool, model, me: str, wanted: list[dict],
                         teams: dict | None = None) -> dict[int, dict]:
    """Per als moments clau sense decisió jutjada perquè només hi havia una opció (un canvi
    obligat, l'únic Pokémon que queda...): el valor d'aquesta opció i el valor amb la jugada real
    del rival, perquè el canvi també es pugui repartir. Retorna {torn: decisió mínima}."""
    from aprenentatge.qualitat import perspective, turn_states
    from aprenentatge.simulador import option_values
    if not wanted:
        return {}
    final, snaps = turn_states(log, learn=learn, teams=teams)
    by_turn = {int(r["torn"]): (st, r) for st, r in zip(snaps, final.rows)}
    out = {}
    for t in wanted:
        st, row = by_turn.get(t["torn"], (None, None))
        accio = (row or {}).get(f"{me}_accio", "")
        if st is None or not accio or accio.startswith("cant"):
            continue
        ev = option_values(perspective(st, me), me, model)
        if ev is None or len(ev.actions) != 1:
            continue
        d = {"valor_triada": float(ev.values[0]), "valor_millor": float(ev.values[0]),
             "nom_triada": action_name(ev.actions[0]), "nom_millor": action_name(ev.actions[0])}
        opp = other(me)
        j = next((j for j, o in enumerate(ev.opponent_actions)
                  if row.get(f"{opp}_accio") and o.matches(row[f"{opp}_accio"], row.get(f"{opp}_mega", 0))), None)
        if j is not None:
            d["valor_amb_rival"] = float(ev.matrix[0, j])
        out[t["torn"]] = d
    return out


def _moment_parts(t: dict, d: dict | None) -> dict | None:
    """Les quatre parts del canvi d'un torn (sumen win_despres − win_abans)."""
    if not d:
        return None
    parts = {"previst": round(d["valor_millor"] - t["win_abans"], 1),
             "decisio": round(d["valor_triada"] - d["valor_millor"], 1)}
    if "valor_amb_rival" in d:
        parts["rival"] = round(d["valor_amb_rival"] - d["valor_triada"], 1)
        parts["atzar"] = round(t["win_despres"] - d["valor_amb_rival"], 1)
    else:
        parts["resta"] = round(t["win_despres"] - d["valor_triada"], 1)
    return parts


def _moment_cause(t: dict, parts: dict | None, luck: list[dict], me: str) -> tuple[str, str]:
    """(causa principal, sintagma) d'un moment clau: 'El moment clau ... sobretot per <sintagma>'."""
    delta = t["win_despres"] - t["win_abans"]
    good = [x for x in luck if x["a_favor"] == me]
    bad = [x for x in luck if x["a_favor"] != me]
    if parts is None:
        if delta < 0 and bad:
            return "atzar", "la mala sort"
        if delta > 0 and good:
            return "atzar", "la sort"
        return "torn", "com ha anat el torn"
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
    if main == "previst":
        return "previst", "una situació que ja t'era " + ("favorable" if delta > 0 else "desfavorable")
    if main == "decisio":
        return "decisio", f"la teva decisió ({d['nom_triada']} en lloc {de(d['nom_millor'])})"
    if main == "rival":
        if delta < 0:
            return "rival", f"la jugada del rival ({rival})"
        return "rival", f"la jugada del rival, que t'ha afavorit ({rival})"
    if delta < 0:
        return "atzar", "la mala sort" if bad else "un torn pitjor del previst"
    return "atzar", "la sort" if good else "un torn millor del previst"


def build_report(rec: dict, jugador: str | None = None, model=None, learn: bool = True,
                 anonymous: bool = False, teams: dict | None = None) -> dict:
    """Totes les dades de l'informe d'una partida vista pel jugador 'jugador' (p1, p2 o nom).
    teams: equips complets ({costat: conjunts portats}, server_teams). Només es fa servir el
    del jugador: del rival, l'informe sap el mateix que sabia el jugador durant la partida."""
    from aprenentatge.analitzar_partida import analyse
    from aprenentatge.precisio import load_model

    log = rec["log"]
    b = parse_log(log)
    me = pick_side(b, jugador)
    opp = other(me)
    model = model or load_model()
    mine_team = {me: teams[me]} if teams and teams.get(me) else None
    res = analyse(rec, model=model, learn=learn, detail=make_detail(me), teams=mine_team)
    events, luck = narrate(log)

    flip = (lambda w: w) if me == "p1" else (lambda w: round(100 - w, 1))
    mine = {d["torn"]: d for d in res["decisions"] if d["costat"] == me}
    rows = {int(r["torn"]): r for r in b.rows}
    turns = []
    for t in res["torns"]:
        n = t["torn"]
        row = rows.get(n, {})
        d = mine.get(n)
        if d is not None:
            d = dict(d)
            d["valoracio"], d["simbol"] = decision_label(d["perdua"], d["es_la_millor"])
        turns.append({
            "torn": n, "win_abans": flip(t["win_p1"]), "win_despres": flip(t["win_p1_despres"]),
            "actiu_jo": row.get(f"{me}_actiu", ""), "actiu_rival": row.get(f"{opp}_actiu", ""),
            "accio_jo": row_action(row.get(f"{me}_accio", ""), row.get(f"{me}_mega", 0), b.sides[me]),
            "accio_rival": row_action(row.get(f"{opp}_accio", ""), row.get(f"{opp}_mega", 0), b.sides[opp]),
            "decisio": d, "sort": luck.get(n, []), "esdeveniments": events.get(n, []),
        })
    # Torns amb esdeveniments però sense Win% després (l'últim, si s'abandona o s'acaba el temps).
    covered = {t["torn"] for t in turns}
    extra = []
    for n in sorted(k for k, evs in events.items() if k > 0 and evs and k not in covered):
        row = rows.get(n, {})
        extra.append({"torn": n, "win_abans": None, "win_despres": None,
                      "actiu_jo": row.get(f"{me}_actiu", ""), "actiu_rival": row.get(f"{opp}_actiu", ""),
                      "accio_jo": row_action(row.get(f"{me}_accio", ""), row.get(f"{me}_mega", 0), b.sides[me]),
                      "accio_rival": row_action(row.get(f"{opp}_accio", ""), row.get(f"{opp}_mega", 0),
                                                b.sides[opp]),
                      "decisio": None, "sort": luck.get(n, []), "esdeveniments": events.get(n, [])})

    # Moments clau: els canvis més grans de la partida (des del punt de vista del jugador).
    moments = []
    big = [t for t in sorted(turns, key=lambda t: -abs(t["win_despres"] - t["win_abans"]))[:KEY_MOMENTS]
           if abs(t["win_despres"] - t["win_abans"]) >= KEY_MIN_DELTA]
    single = _single_option_parts(log, learn, model, me, [t for t in big if t["decisio"] is None], mine_team)
    for t in big:
        delta = t["win_despres"] - t["win_abans"]
        parts = _moment_parts(t, t["decisio"] or single.get(t["torn"]))
        cause, phrase = _moment_cause(t, parts, t["sort"], me)
        moments.append({"torn": t["torn"], "win_abans": t["win_abans"], "win_despres": t["win_despres"],
                        "canvi": round(delta, 1), "parts": parts, "causa": cause, "frase": phrase,
                        "sense_alternativa": t["torn"] in single})
    moments.sort(key=lambda m: m["torn"])
    for i, m in enumerate(moments, start=1):
        m["numero"] = i

    decisions = [t["decisio"] for t in turns if t["decisio"] is not None]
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
                  "referencia": reference(learn)},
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
        out.append(f"La teva precisió ha estat de {s['precisio']:.0f}{ref_txt}: has triat la millor opció "
                   f"en {s['encerts']} de les {s['jutjades']} decisions que es poden comparar.")
    want = 1 if r["resultat"] == "victoria" else -1
    key = [m for m in r["moments"] if m["canvi"] * want > 0]
    if key:
        m = max(key, key=lambda m: abs(m["canvi"]))
        out.append(f"El moment clau ha estat el torn {m['torn']} (del {m['win_abans']:.0f}% al "
                   f"{m['win_despres']:.0f}%), sobretot per {m['frase']}.")
    worst = max(r["decisions"], key=lambda d: d["perdua"], default=None)
    if worst is not None and worst["perdua"] >= DECISION_LABELS[-1][0]:
        # Truncat, com a la targeta de la decisió (informe_html.loss_text): 17,6 punts surt 17 a tot
        # arreu, i no 18 aquí i −17 a la targeta.
        out.append(f"La decisió que més t'ha costat: al torn {worst['torn']}, {worst['nom_triada']} en lloc "
                   f"{de(worst['nom_millor'])} ({int(worst['perdua'])} punts menys).")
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
    from aprenentatge.analitzar_partida import find_replay
    ap = argparse.ArgumentParser(description="Informe d'una partida per al jugador (pàgina web)")
    ap.add_argument("partida", help="identificador, enllaç de replay.pokemonshowdown.com o fitxer")
    ap.add_argument("--jugador", help="p1, p2 o el nom del jugador (per defecte, p1)")
    ap.add_argument("--sortida", type=Path, help="fitxer HTML (per defecte, informes/)")
    ap.add_argument("--anonim", action="store_true", help="sense els noms dels jugadors")
    ap.add_argument("--no-obrir", action="store_true", help="no obrir el navegador")
    ap.add_argument("--sense-aprendre", action="store_true",
                    help="no corregir el dany amb els cops vistos durant la partida")
    ap.add_argument("--format", help="nom del format, si el fitxer no el porta (logs de l'agent)")
    ap.add_argument("--esperar-equips", type=float, default=0.0, metavar="SEGONS",
                    help="esperar els equips que desa el servidor local en acabar el combat")
    args = ap.parse_args()
    print(f"Preparant l'informe de {args.partida}... (tarda uns segons)", file=sys.stderr, flush=True)
    rec = find_replay(args.partida)
    if args.format and not rec.get("format"):
        rec["format"] = args.format
    teams = server_teams(rec.get("id", ""), wait=args.esperar_equips) if rec.get("id") else None
    report = build_report(rec, jugador=args.jugador, learn=not args.sense_aprendre, anonymous=args.anonim,
                          teams=teams)
    path = write_report(report, args.sortida)
    print(f"Informe: {path}")
    if not args.no_obrir:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
