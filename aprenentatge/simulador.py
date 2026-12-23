"""Valor esperat de cada opció d'un torn, mirant-ne un o dos endavant.

Estat: les mateixes classes del lector de repeticions (parser.Battle, Side, Mon). Així un
estat simulat es converteix amb Battle.snapshot() en una fila idèntica a les d'entrenament
i el model de probabilitat de guanyar el pot puntuar directament.

Un torn (resolve; la versió que fa servir l'agent, perquè l'informe fa servir la de torn.py):
  1. canvis (abans que cap moviment; peatges d'entrada: Stealth Rock, Spikes...)
  2. megaevolució si l'acció la demana
  3. moviments per prioritat i velocitat (Tailwind, paràlisi, Trick Room; empat 50/50)
     - no pot moure per son (2/3), paràlisi (1/4) o congelació (4/5): branques
     - precisió: branca d'encert i de fallada
     - dany esperat amb l'estimador de l'agent (agent/estimator.py) més pantalles,
       Substitute, retrocés i drenatge; Protect atura el moviment del rival (seguit: 1/3)
     - baixades pròpies dels atacs (Draco Meteor −2 At. Esp., Close Combat −1/−1...)
     - U-turn, Flip Turn, Parting Shot...: després del moviment el Pokémon canvia pel del
       banc amb millor enfrontament contra l'actiu del rival
     - moviments d'estat: modificadors, curar, estats alterats, trampes d'entrada,
       pantalles, Tailwind, Trick Room, Substitute, Leech Seed, Protect
  4. final del torn: cremada, verí, tempesta de sorra, Leftovers, Leech Seed, Grassy Terrain
  5. qui cau és substituït (el que té més PS dels coneguts; si no, un de la vista prèvia)
Des del 20-12-2026 (SIM_OPTIONS["fidel"] i ["rolls"]; notes/2026-12-20_millores_agent.txt):
  - Fake Out i First Impression només funcionen el primer torn al camp; Fake Out fa retrocedir
  - Sucker Punch i Thunderclap fallen si el rival canvia, fa un moviment d'estat o ja s'ha mogut
  - Focus Sash i Sturdy (amb tots els PS, un cop que debilitaria el deixa a 1 PS), Disguise,
    Intimidate en entrar, les baies que redueixen el dany (es gasten), Sitrus Berry, Rocky
    Helmet, Rough Skin, Iron Barbs i el retrocés de Life Orb
  - variació aleatòria del dany (16 valors del 85% al 100% del màxim) i cops crítics (1/24,
    ×1,5): si un cop pot debilitar o no, dues branques (la del KO i la que no)
  - la forma mega fa servir la seva habilitat (Mawile-Mega: Huge Power, no Intimidate)
Des del 23-12-2026 (SIM_OPTIONS["efectes"]; notes/2026-12-23_informe_jugades.txt), el torn el fa
aprenentatge/torn.py, amb tots els efectes del motor de Showdown: Encore, Yawn, Wish, temps i camps,
efectes secundaris, atacs de dos torns, canvis forçats... I legal_actions només dona les opcions que
el joc deixa triar (Choice, Encore, Taunt, atrapament...). La versió d'aquest fitxer és la que fa
servir l'agent per defecte, perquè és la que s'ha mesurat al banc de proves.

Valor de les opcions (option_values): els dos jugadors trien alhora, així que es construeix
la matriu W[a][b] = Win% del jugador si ell fa a i el rival fa b, i es resol com un joc de
suma zero (equilibri de Nash amb programació lineal). El valor de cada opció és la seva
Win% esperada contra l'estratègia d'equilibri del rival barrejada amb un 25% d'uniforme
(per no confiar del tot que el rival juga perfecte). El jugador no sap què porta el rival
sense revelar: les opcions del rival són el que s'ha vist i els moviments habituals de l'espècie.

Dos torns (deepen): el valor de cada estat és la mitjana del que en diu el model i del que val el
torn següent, a les opcions que competeixen amb la millor. Qui entra després d'un KO (entry_values):
el que val el torn següent amb cada Pokémon al camp. Quan algú ha de triar enmig del torn (relleus,
U-turn), settle agafa la tria que li val més, sabent només el que sabria en aquell moment.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from poke_env.battle import Status, Weather
from scipy.optimize import linprog

from agent import dex, perfil, rival
from agent.estimator import (HYPOTHETICAL_STAB_BP, MOLD_BREAKERS, RANDOM_ROLL_MEAN, SP_ASSUMED,
                             SPEED_NATURE_ASSUMED, View, _damage, best_damage, damage_fraction,
                             resist_berry)
from aprenentatge.caracteristiques import matrices
from aprenentatge.parser import STATS, Battle, Mon, to_id

PROTECT = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap", "burningbulwark"}
HAZARDS = {"stealthrock": 1, "spikes": 3, "toxicspikes": 2, "stickyweb": 1}
SCREENS = {"reflect", "lightscreen", "auroraveil"}
STATUS_ENUM = {"brn": Status.BRN, "par": Status.PAR, "psn": Status.PSN, "tox": Status.TOX,
               "slp": Status.SLP, "frz": Status.FRZ}
WEATHER_ENUM = {"sunnyday": Weather.SUNNYDAY, "raindance": Weather.RAINDANCE,
                "sandstorm": Weather.SANDSTORM, "snowscape": Weather.SNOWSCAPE}
CANT_CHANCE = {"slp": 2 / 3, "par": 0.25, "frz": 0.8}
# Correccions del 19-12-2026 (per poder-les mesurar per separat al banc de proves): baixades
# pròpies dels atacs i canvi després d'U-turn, Flip Turn, Volt Switch...
SIM_OPTIONS = {"self_drops": True, "pivots": True, "classic": False}   # classic: estimador del 18-12
# Correccions del 20-12-2026 (notes/2026-12-20_millores_agent.txt): "fidel" (moviments del primer
# torn, Sucker Punch, Focus Sash i Sturdy, Disguise, Intimidate, baies, Rocky Helmet...) i "rolls"
# (variació aleatòria del dany i cops crítics: branca de KO i branca sense).
SIM_OPTIONS.update({"fidel": True, "rolls": True})
# "objectes": amb "fidel", si els objectes del rival que encara no s'han vist (Focus Sash, Sitrus
# Berry, Rocky Helmet) es tenen en compte amb la seva freqüència a les repeticions.
SIM_OPTIONS["objectes"] = True
# "pantalles_un_cop": Reflect, Light Screen i Aurora Veil divideixen el dany per dos una sola
# vegada. Fins al 20-12 es dividia aquí i a l'estimador (la vista porta les pantalles des del
# 18-12), és a dir, per quatre; "classic" ho manté com era.
SIM_OPTIONS["pantalles_un_cop"] = True
# "efectes" (23-12-2026): el torn complet d'aprenentatge/torn.py i només les opcions legals.
SIM_OPTIONS["efectes"] = True
# "perfil" (23-12-2026, només amb "efectes"): el que sol portar cada espècie (agent/perfil.py) en
# comptes d'uns punts fixos, amb els dos ordres possibles si no se sap qui és més ràpid.
SIM_OPTIONS["perfil"] = True
# Qui entra després d'un KO o d'un U-turn: el que més convé a qui tria, segons el model (settle). Si
# no, el de més vida o el de millor enfrontament. Només amb "efectes".
SIM_OPTIONS["tries"] = True
OPPONENT_UNIFORM_MIX = 0.25
NOT_FOE_TARGETS = ("self", "allySide", "foeSide", "all", "allyTeam", "adjacentAllyOrSelf")
FIRST_TURN_MOVES = {"fakeout", "firstimpression", "matblock"}
SUCKER_MOVES = {"suckerpunch", "thunderclap"}
CRIT_CHANCE = 1 / 24
ROLLS = np.linspace(0.85, 1.0, 16)          # variació aleatòria del dany, sobre el màxim
# Habilitats que no deixen que Intimidate baixi l'Atac (Guard Dog el puja).
INTIMIDATE_IMMUNE = ("clearbody", "whitesmoke", "fullmetalbody", "hypercutter", "innerfocus",
                     "oblivious", "owntempo", "scrappy", "mirrorarmor", "guarddog")


# ------------------------------------------------------------------ accions
@dataclass(frozen=True)
class Action:
    kind: str                 # "move", "stab" (moviment STAB suposat del rival), "switch" o "pass"
    what: str                 # id del moviment, tipus (stab) o espècie (switch)
    mega: bool = False
    target: object = field(default=None, compare=False, hash=False)   # Mon del canvi

    @property
    def label(self) -> str:
        if self.kind == "switch":
            return f"canvi a {self.target.species}"
        if self.kind == "stab":
            return f"atac {self.what} (suposat)"
        if self.kind == "pass":
            return "(no actua)"
        return self.what + (" + mega" if self.mega else "")

    def matches(self, accio: str, mega: bool = False) -> bool:
        """Si correspon a l'acció d'una fila del dataset ('move:x', 'switch:especie')."""
        kind, _, what = accio.partition(":")
        if kind == "move":
            return self.kind == "move" and self.what == what and self.mega == bool(mega)
        if kind == "switch":
            return self.kind == "switch" and to_id(self.target.species.split("-Mega")[0]) == what
        return False


# ------------------------------------------------------------------ estat
def _copy(x):
    """copy.copy per a les classes del lector (sense res especial), unes tres vegades més ràpid."""
    c = object.__new__(type(x))
    c.__dict__.update(x.__dict__)
    return c


def clone(b: Battle) -> Battle:
    """Còpia lleugera (sense les files del lector) per simular sense tocar l'original."""
    nb = Battle.__new__(Battle)
    memo = {}

    def cp(m):
        if id(m) not in memo:
            c = _copy(m)
            c.moves = list(m.moves)
            memo[id(m)] = c
        return memo[id(m)]

    nb.sides = {}
    for key, s in b.sides.items():
        ns = _copy(s)
        ns.mons = [cp(m) for m in s.mons]
        ns.reserve = [cp(m) for m in getattr(s, "reserve", [])]
        ns.active = cp(s.active) if s.active is not None else None
        ns.boosts = dict(s.boosts)
        ns.volatiles = set(s.volatiles)
        ns.conditions = dict(s.conditions)
        ns.durades = dict(s.durades)
        ns.moves_this_entry = list(getattr(s, "moves_this_entry", []))
        ns.by_ident = {}
        ns.stats = getattr(s, "stats", {})
        nb.sides[key] = ns
    nb.weather, nb.terrain, nb.pseudo = b.weather, b.terrain, set(b.pseudo)
    nb.turn, nb.durades = b.turn, dict(b.durades)
    nb.rows, nb.warnings = [], []
    nb.protected = set(getattr(b, "protected", set()))
    nb.calibrador = getattr(b, "calibrador", None)     # el que s'ha après del rival (agent/inferencia.py)
    nb.tries = getattr(b, "tries", None)               # qui ha fet entrar cadascú (aprenentatge/torn.py)
    return nb


def _entry(species: str) -> dict | None:
    return dex.species(species) or dex.species(species.split("-")[0])


def _types(species: str) -> list[str]:
    e = _entry(species)
    return e["types"] if e else []


def _efectes() -> bool:
    """El torn complet del 23-12-2026 (aprenentatge/torn.py); mai amb l'estimador del 18-12."""
    return SIM_OPTIONS["efectes"] and not SIM_OPTIONS["classic"]


def _perfil() -> bool:
    return SIM_OPTIONS["perfil"] and _efectes()


# El que no canvia mentre se simula (estadístiques, habilitats possibles, perfil de l'espècie i el que
# s'ha après del rival) es calcula un sol cop: view() es crida desenes de vegades a cada torn simulat.
_FIXED: dict = {}


def _fixed_view(b: Battle, key: str, mon: Mon, name: str, exact: dict | None, cal) -> tuple[View, bool]:
    """(vista sense el que depèn del moment, si té Slow Start)."""
    entry = _entry(name) or {"types": ["Normal"], "baseStats": dict.fromkeys(
        ("hp", "atk", "def", "spa", "spd", "spe"), 80), "abilities": []}
    if exact:
        stats = dict(exact)
    else:
        base = entry["baseStats"]
        stats = {s: dex.stat_value(base[s], SP_ASSUMED[s], s) for s in SP_ASSUMED}
        stats["spe"] = int(stats["spe"] * SPEED_NATURE_ASSUMED)
        if name != mon.species and _entry(mon.species):               # els PS no canvien amb la forma
            stats["hp"] = dex.stat_value(_entry(mon.species)["baseStats"]["hp"], SP_ASSUMED["hp"], "hp")
    possible = [to_id(a) for a in entry.get("abilities", [])]
    ability = to_id(mon.ability) if mon.ability else None
    if ability and possible and ability not in possible and not SIM_OPTIONS["classic"]:
        # l'habilitat revelada era la d'abans de megaevolucionar (Mawile: Intimidate → Huge Power)
        ability = possible[0] if len(possible) == 1 else None
    v = View(
        species=mon.species, types=entry["types"], stats=stats, hp_frac=1.0,
        item=None if mon.item_lost or not mon.item else to_id(mon.item), item_lost=bool(mon.item_lost),
        ability=ability, possible_abilities=possible, is_opponent=not exact,
        ability_weights=None if exact else rival.ability_weights(mon.species), classic=SIM_OPTIONS["classic"])
    if not exact and _perfil():
        perfil.apply_profile(v, name, item_seen=bool(mon.item) or bool(mon.item_lost))
    if cal is not None:
        from agent.inferencia import apply, mon_key
        apply(v, cal, mon_key(key, mon.species), _weather(b))
    return v, to_id(mon.ability) == "slowstart" if mon.ability else possible == ["slowstart"]


def view(b: Battle, key: str, mon: Mon) -> View:
    side = b.sides[key]
    efectes = _efectes()
    name = (mon.forma or mon.species) if efectes else mon.species     # Aegislash-Blade, Ditto transformat
    exact = side.stats.get(name) if getattr(side, "stats", None) else None
    cal = None if exact else getattr(b, "calibrador", None)
    what = (key, name, mon.species, mon.ability, mon.item, mon.item_lost, id(exact) if exact else 0,
            (id(cal), cal.version, b.weather) if cal is not None else 0, SIM_OPTIONS["classic"], efectes,
            perfil.version if _perfil() else None, rival.version)
    hit = _FIXED.get(what)
    if hit is None:
        if len(_FIXED) > 5000:
            _FIXED.clear()
        # exact i cal s'hi guarden perquè el seu id no es pugui repetir mentre hi siguin
        hit = _FIXED[what] = (*_fixed_view(b, key, mon, name, exact, cal), exact, cal)
    v, has_slow_start = _copy(hit[0]), hit[1]
    active = mon is side.active
    v.hp_frac, v.status, v.moves = mon.hp, STATUS_ENUM.get(mon.status), list(mon.moves)
    v.boosts = dict(side.boosts) if active else {}
    v.fainted_allies = sum(m.fainted for m in side.mons)
    v.slow_start = has_slow_start and (not active or "slowstart" in side.volatiles)
    v.screens = frozenset(c for c in side.conditions if c in ("reflect", "lightscreen", "auroraveil"))
    if efectes:
        v.terrain, v.hits_taken = b.terrain, mon.cops_rebuts
        if active:
            v.volatiles = frozenset(side.volatiles)
            if side.tipus:
                v.types = [t for t in side.tipus if t != "???"]
            if "roost" in side.volatiles:
                v.types = [t for t in v.types if t != "Flying"] or ["Normal"]
    return v


def _weather(b: Battle) -> dict:
    w = WEATHER_ENUM.get(b.weather)
    return {w: 0} if w else {}


def _speed(b: Battle, key: str) -> float:
    side = b.sides[key]
    v = view(b, key, side.active)
    v.tailwind = bool(side.conditions.get("tailwind"))
    s = v.speed(_weather(b))
    if v.classic and v.tailwind:     # l'estimador del 18-12 no el compta, però el simulador sí
        s *= 2
    return -s if "trickroom" in b.pseudo else s


def mega_form(mon: Mon, item: str | None = None, guess: bool = False) -> str | None:
    """Espècie de la mega d'un Pokémon: la que es va veure (repeticions), la que diu la pedra
    o, amb guess (el rival, si no se li coneix l'objecte), la de la taula d'ús."""
    if "-Mega" in mon.species:
        return None
    final = getattr(mon, "final_species", "")
    if "-Mega" in final:
        return final
    if item:
        form = dex.mega_species(mon.species, item)
        if form:
            return form
    if guess and not item and not getattr(mon, "item_lost", False):
        return rival.likely_mega(mon.species)
    return None


def _move_filter(b: Battle, key: str):
    """Què deixa triar el joc: (funció que diu si un moviment es pot triar, si es pot canviar), o
    (None, False) si aquest torn no hi ha cap decisió (recuperar-se d'Hyper Beam)."""
    side, opp = b.sides[key], b.sides[_other(key)]
    act, vol = side.active, side.volatiles
    if "mustrecharge" in vol:
        return None, False
    locked = side.carrega or side.fixat                       # Solar Beam a mig fer, Outrage
    if locked:
        return (lambda m: m == locked), False
    item = "" if act.item_lost else to_id(act.item or "")
    used = side.moves_this_entry
    only = ""
    if "encore" in vol and side.encore_move:
        only = side.encore_move
    elif item.startswith("choice") and used and used[-1] in act.moves:
        only = used[-1]

    def ok(m: str) -> bool:
        mv = dex.move(m)
        flags = mv["flags"] or []
        if only and m != only:
            return False
        if mv["category"] == "Status" and ("taunt" in vol or item == "assaultvest"):
            return False
        return not (("disable" in vol and m == side.disable_move) or ("healblock" in vol and "heal" in flags)
                    or ("throatchop" in vol and "sound" in flags)
                    or (m in FIRST_TURN_MOVES and used) or ("cantusetwice" in flags and used and used[-1] == m))

    foe = opp.active
    types = side.tipus or _types(act.species)
    trapped = "partiallytrapped" in vol or "noretreat" in vol or "ingrain" in vol or "trapped" in vol
    if not trapped and foe is not None and not foe.fainted:
        ability = to_id(foe.ability) if foe.ability else ""
        if not ability:
            possible = [to_id(a) for a in (_entry(foe.species) or {}).get("abilities", [])]
            ability = possible[0] if len(possible) == 1 else ""
        trapped = (ability == "shadowtag" and to_id(act.ability or "") != "shadowtag") or (
            ability == "arenatrap" and "Flying" not in types) or (ability == "magnetpull" and "Steel" in types)
    return ok, not trapped or "Ghost" in types or item == "shedshell"


def legal_actions(b: Battle, key: str, hypothetical_stab: bool | str = False) -> list[Action]:
    """Opcions d'un jugador: moviments coneguts de l'actiu (+ mega si pot) i canvis.
    Amb "efectes", només les que el joc deixa triar (_move_filter).

    Per al rival (hypothetical_stab no és False), moviments que encara no se li han vist:
      "usage"  els més probables segons la taula d'ús fins a tenir-ne 4 (si l'espècie no hi
               és, com True); també la mega si l'espècie megaevoluciona sovint
      True     un atac STAB suposat si no se li coneixen 4 moviments
      "strict" un atac STAB suposat només si no se li coneix cap moviment d'atac"""
    side = b.sides[key]
    act = side.active
    out = []
    ok, can_switch = (lambda m: True), True
    if _efectes() and act is not None and not act.fainted:
        ok, can_switch = _move_filter(b, key)
        if ok is None:
            return [Action("pass", "")]
    if act is not None and not act.fainted:
        moves = [m for m in act.moves if dex.move(m)]
        guess = hypothetical_stab == "usage"
        if guess:
            extra = rival.likely_moves(act.species, moves)
            if extra or rival.usage(act.species):
                moves = moves + extra
            else:
                hypothetical_stab = True
        can_mega = not side.mega_used and mega_form(act, act.item, guess=guess) is not None
        known, moves = moves, [m for m in moves if ok(m)]
        # No pot triar res: Struggle. Amb menys de quatre moviments vistos, en té d'altres que no se saben.
        if len(known) >= 4 and not moves and _efectes():
            out.append(Action("move", "struggle"))
        for m in moves:
            out.append(Action("move", m))
            if can_mega:
                out.append(Action("move", m, mega=True))
        if hypothetical_stab and hypothetical_stab != "usage":
            known_damage = any(dex.move(m)["category"] != "Status" for m in known)
            if (not known_damage) if hypothetical_stab == "strict" else (len(known) < 4 or not known_damage):
                for t in _types(act.species):
                    out.append(Action("stab", t))
    for m in list(side.mons) + list(getattr(side, "reserve", [])) if can_switch else []:
        if m is not act and not m.fainted:
            out.append(Action("switch", to_id(m.species), target=m))
    return out


# ------------------------------------------------------------------ resolució d'un torn
def _faint_check(mon: Mon) -> None:
    if mon.hp <= 1e-9:
        mon.hp, mon.fainted, mon.status = 0.0, True, ""


def _other(key: str) -> str:
    return "p2" if key == "p1" else "p1"


def _switch(b: Battle, key: str, target: Mon) -> None:
    side = b.sides[key]
    if target in getattr(side, "reserve", []):
        side.reserve.remove(target)
        side.mons.append(target)
    side.active = target
    side.boosts = dict.fromkeys(STATS, 0)
    side.volatiles = set()
    side.moves_this_entry = []
    possible = [to_id(a) for a in (_entry(target.species) or {}).get("abilities", [])]
    if (to_id(target.ability) == "slowstart") if target.ability else possible == ["slowstart"]:
        side.volatiles.add("slowstart")      # Slow Start torna a començar en entrar
    types = _types(target.species)
    if side.conditions.get("stealthrock"):
        target.hp -= (dex.type_effectiveness("Rock", types) if types else 1.0) / 8
    layers = side.conditions.get("spikes", 0)
    if layers and "Flying" not in types:
        target.hp -= {1: 1 / 8, 2: 1 / 6, 3: 1 / 4}[min(layers, 3)]
    if side.conditions.get("toxicspikes") and not target.status and "Flying" not in types \
            and not {"Poison", "Steel"} & set(types):
        target.status = "tox" if side.conditions["toxicspikes"] >= 2 else "psn"
    if side.conditions.get("stickyweb") and "Flying" not in types:
        side.boosts["spe"] = -1
    _faint_check(target)


def _entry_ability(b: Battle, key: str) -> None:
    """Intimidate quan entra el Pokémon de 'key': −1 d'Atac a l'actiu del rival, llevat de les
    habilitats que ho impedeixen (Defiant hi suma +2 d'Atac i Competitive +2 d'At. Esp.)."""
    if not _fidel():
        return
    me, opp = b.sides[key].active, b.sides[_other(key)]
    foe = opp.active
    if me is None or me.fainted or foe is None or foe.fainted or not view(b, key, me).likely("intimidate"):
        return
    fv = view(b, _other(key), foe)
    if fv.likely("guarddog"):
        opp.boosts["atk"] = min(6, opp.boosts.get("atk", 0) + 1)
        return
    if any(fv.likely(a) for a in INTIMIDATE_IMMUNE):
        return
    opp.boosts["atk"] = max(-6, opp.boosts.get("atk", 0) - 1)
    if fv.likely("defiant"):
        opp.boosts["atk"] = min(6, opp.boosts["atk"] + 2)
    if fv.likely("competitive"):
        opp.boosts["spa"] = min(6, opp.boosts.get("spa", 0) + 2)


def _status_immune(status: str, types: list[str], move_id: str) -> bool:
    t = set(types)
    return bool((status == "brn" and "Fire" in t) or (status == "par" and "Electric" in t)
                or (status == "par" and move_id == "thunderwave" and "Ground" in t)
                or (status in ("psn", "tox") and t & {"Poison", "Steel"})
                or (move_id in ("spore", "sleeppowder", "stunspore") and "Grass" in t))


def _move_data(b: Battle, key: str, act: Action) -> tuple[dict | None, str | None]:
    if act.kind == "stab":
        v = view(b, key, b.sides[key].active)
        physical = v.stats["atk"] >= v.stats["spa"]
        return {"type": act.what, "category": "Physical" if physical else "Special",
                "basePower": HYPOTHETICAL_STAB_BP, "accuracy": 100, "target": "normal", "recoil": None,
                "drain": None, "boosts": None, "selfBoost": None, "status": None, "heal": None,
                "priority": 0, "selfSwitch": False}, None
    return dex.move(act.what), act.what


def _fidel() -> bool:
    """Correccions del 20-12-2026 (SIM_OPTIONS["fidel"]); mai amb l'estimador del 18-12."""
    return SIM_OPTIONS["fidel"] and not SIM_OPTIONS["classic"]


def _attacks_later(b: Battle, opp_key: str, opp_act: Action | None, first: bool) -> bool:
    """Si el rival farà un atac després d'aquest moviment (Sucker Punch i Thunderclap fallen
    si el rival canvia, fa un moviment d'estat o ja s'ha mogut)."""
    if opp_act is None:
        return True
    if not first or opp_act.kind not in ("move", "stab"):
        return False
    if opp_act.kind == "stab":
        return True
    mv, _ = _move_data(b, opp_key, opp_act)
    return mv is not None and mv["category"] != "Status"


def _item_p(mon: Mon, v: View, item_id: str, item_name: str) -> float:
    """Probabilitat que porti l'objecte: 1 o 0 si se sap (o s'ha gastat); si és del rival i no
    s'ha vist, la fracció d'objectes revelats de l'espècie a la taula d'ús."""
    if mon.item_lost:
        return 0.0
    if mon.item:
        return float(to_id(mon.item) == item_id)
    return rival.item_rate(mon.species, item_name) if v.is_opponent and SIM_OPTIONS["objectes"] else 0.0


def _disguised(mon: Mon) -> bool:
    return to_id(mon.species) == "mimikyu" and (not mon.ability or to_id(mon.ability) == "disguise")


def _outcomes(dmg: float, hp: float) -> list[tuple[float, float]]:
    """Dany d'un cop amb la variació aleatòria i els crítics. L'estimador dona la mitjana
    (×0,925 del màxim); cada cop fa del 85% al 100% del màxim (16 valors igual de probables) i
    un crític (1/24) en fa ×1,5. Dues branques: la del KO i la que no (amb el seu dany mitjà);
    per sota del 2% de probabilitat una branca no es fa."""
    if dmg <= 0 or hp <= 0:
        return [(1.0, dmg)]
    top = dmg / RANDOM_ROLL_MEAN
    vals = np.concatenate([top * ROLLS, 1.5 * top * ROLLS])
    w = np.concatenate([np.full(16, (1 - CRIT_CHANCE) / 16), np.full(16, CRIT_CHANCE / 16)])
    ko = vals >= hp - 1e-9
    p_ko = float(w[ko].sum())
    if p_ko >= 0.98:
        return [(1.0, hp)]
    rest = float((w[~ko] * vals[~ko]).sum() / w[~ko].sum())
    if p_ko <= 0.02:
        return [(1.0, rest)]
    return [(p_ko, hp), (1 - p_ko, rest)]


def _p_survive(mon: Mon, v: View, mv: dict, breaks: bool) -> float:
    """Focus Sash o Sturdy: amb tots els PS, un cop que el debilitaria el deixa a 1 PS (no
    amb els atacs de diversos cops; Mold Breaker ignora Sturdy, no la Focus Sash)."""
    if mv.get("multihit"):
        return 0.0
    p_sash = _item_p(mon, v, "focussash", "Focus Sash")
    p_sturdy = 0.0 if breaks else v.chance("sturdy")
    return 1 - (1 - p_sash) * (1 - p_sturdy)


def _hit(hit: Battle, key: str, act: Action, mv: dict, move_id: str | None) -> list[tuple[float, Battle]]:
    """Un atac que encerta. Branques (probabilitat, estat): amb rolls, la del KO i la que no;
    amb Focus Sash o Sturdy, la que el deixa a 1 PS."""
    opp_key = _other(key)
    hs, ho = hit.sides[key], hit.sides[opp_key]
    me_h, foe_h = hs.active, ho.active
    att, dfn = view(hit, key, me_h), view(hit, opp_key, foe_h)
    physical = mv["category"] == "Physical"
    if act.kind == "stab":
        dmg = _damage(att, dfn, act.what, HYPOTHETICAL_STAB_BP, physical, _weather(hit))
    else:
        dmg = damage_fraction(att, dfn, move_id, _weather(hit))
    twice = SIM_OPTIONS["classic"] or not (_fidel() or SIM_OPTIONS["pantalles_un_cop"])
    if twice and (ho.conditions.get("auroraveil") or (physical and ho.conditions.get("reflect"))
                  or (not physical and ho.conditions.get("lightscreen"))):
        dmg *= 0.5                         # com fins al 20-12: un altre cop, a més de l'estimador
    if "substitute" in ho.volatiles:
        if dmg >= 0.25:
            ho.volatiles.discard("substitute")
        return [(1.0, hit)]
    fidel = _fidel()
    breaks = any(att.has_ability(a) for a in MOLD_BREAKERS)
    if fidel and dmg > 0 and not breaks and _disguised(foe_h):
        foe_h.hp -= 1 / 8                  # Disguise: no rep el cop, perd 1/8 dels PS i es trenca
        foe_h.species = "Mimikyu-Busted"
        _faint_check(foe_h)
        return [(1.0, hit)]
    outcomes = _outcomes(dmg, foe_h.hp) if fidel and SIM_OPTIONS["rolls"] else [(1.0, dmg)]
    survive = _p_survive(foe_h, dfn, mv, breaks) if fidel and foe_h.hp >= 1 - 1e-9 else 0.0
    branches = []
    for q, d in outcomes:
        splits = [(1.0, False)]
        if survive > 0 and d >= foe_h.hp - 1e-9:
            splits = [(survive, True), (1 - survive, False)] if survive < 1 else [(1.0, True)]
        for r, saved in splits:
            if q * r <= 1e-12:
                continue
            st = hit if (len(outcomes) == 1 and len(splits) == 1) else clone(hit)
            _deal(st, key, mv, move_id, d, saved, att, dfn, fidel)
            branches.append((q * r, st))
    return branches


def _deal(st: Battle, key: str, mv: dict, move_id: str | None, d: float, saved: bool,
          att: View, dfn: View, fidel: bool) -> None:
    """Treu d al defensor de st i aplica el que va lligat al cop."""
    opp_key = _other(key)
    me_h, foe_h = st.sides[key].active, st.sides[opp_key].active
    if saved:                              # Focus Sash o Sturdy: es queda amb 1 PS
        d = foe_h.hp - 1 / max(dfn.max_hp, 1)
        if to_id(foe_h.item or "") == "focussash":
            foe_h.item_lost = True
    dealt = max(0.0, min(d, foe_h.hp))
    before = foe_h.hp
    foe_h.hp -= dealt
    ratio = dfn.stats["hp"] / att.stats["hp"] if att.stats.get("hp") else 1.0
    if mv["recoil"]:
        me_h.hp -= dealt * ratio * mv["recoil"][0] / mv["recoil"][1]
    if mv["drain"]:
        me_h.hp = min(1.0, me_h.hp + dealt * ratio * mv["drain"][0] / mv["drain"][1])
    _faint_check(foe_h)
    if fidel and dealt > 0:
        eff = dex.type_effectiveness(mv["type"], dfn.types)
        if foe_h.item and not foe_h.item_lost and resist_berry(to_id(foe_h.item), mv["type"], eff):
            foe_h.item_lost = True         # la baia que redueix el dany s'ha gastat
        if not foe_h.fainted and before > 0.5 >= foe_h.hp:   # Sitrus Berry: +25% en baixar de la meitat
            heal = 0.25 * _item_p(foe_h, dfn, "sitrusberry", "Sitrus Berry")
            if heal:
                foe_h.hp = min(1.0, foe_h.hp + heal)
                if to_id(foe_h.item or "") == "sitrusberry":
                    foe_h.item_lost = True
        guard = 1 - att.chance("magicguard")
        if "contact" in (mv.get("flags") or []):      # Rocky Helmet (1/6), Rough Skin, Iron Barbs (1/8)
            me_h.hp -= guard * (_item_p(foe_h, dfn, "rockyhelmet", "Rocky Helmet") / 6
                                + (dfn.chance("roughskin") + dfn.chance("ironbarbs")) / 8)
        if me_h.item and not me_h.item_lost and to_id(me_h.item) == "lifeorb":
            me_h.hp -= 0.1 * guard         # Life Orb (si se sap que la porta)
    _faint_check(me_h)


def _status_move(hit: Battle, key: str, mv: dict, move_id: str | None, targets_foe: bool) -> None:
    opp_key = _other(key)
    hs, ho = hit.sides[key], hit.sides[opp_key]
    me_h, foe_h = hs.active, ho.active
    boosts = mv["selfBoost"] or (mv["boosts"] if mv["target"] == "self" else None)
    if boosts:
        for st, n in boosts.items():
            hs.boosts[st] = max(-6, min(6, hs.boosts.get(st, 0) + n))
    elif mv["boosts"] and targets_foe and "substitute" not in ho.volatiles:
        for st, n in mv["boosts"].items():
            ho.boosts[st] = max(-6, min(6, ho.boosts.get(st, 0) + n))
    if mv["heal"]:
        me_h.hp = min(1.0, me_h.hp + mv["heal"][0] / mv["heal"][1])
    if mv["status"] and targets_foe and not foe_h.status and "substitute" not in ho.volatiles:
        if not _status_immune(mv["status"], _types(foe_h.species), move_id or ""):
            foe_h.status = mv["status"]
    if move_id in HAZARDS:
        ho.conditions[move_id] = min(HAZARDS[move_id], ho.conditions.get(move_id, 0) + 1)
    elif move_id in SCREENS or move_id == "tailwind":
        hs.conditions[move_id] = 1
    elif move_id == "trickroom":
        hit.pseudo ^= {"trickroom"}
    elif move_id == "substitute" and me_h.hp > 0.25 and "substitute" not in hs.volatiles:
        me_h.hp -= 0.25
        hs.volatiles.add("substitute")
    elif move_id == "leechseed" and "Grass" not in _types(foe_h.species):
        ho.volatiles.add("leechseed")


def _apply_move(b: Battle, key: str, act: Action, opp_act: Action | None = None,
                first: bool = True) -> list[tuple[float, Battle]]:
    """Aplica el moviment de 'key' i retorna les branques (probabilitat, estat).

    opp_act és el que fa el rival aquest torn i first, si 'key' es mou abans que ell: Sucker
    Punch falla si el rival no ataca o ja s'ha mogut, i Fake Out el fa retrocedir."""
    opp_key = _other(key)
    me = b.sides[key].active
    if me is None or me.fainted:
        return [(1.0, b)]
    fidel = _fidel()
    if fidel and "flinch" in b.sides[key].volatiles:   # ha rebut Fake Out: no es mou
        return [(1.0, b)]
    out = []
    cant = CANT_CHANCE.get(me.status, 0.0)
    if cant:
        out.append((cant, b))
        b = clone(b)
    p_act = 1 - cant
    mv, move_id = _move_data(b, key, act)
    if mv is None:
        return out + [(p_act, b)]
    side = b.sides[key]
    previous = side.last_move
    side.last_move = move_id or ""
    if fidel:
        first_action = not side.moves_this_entry
        side.moves_this_entry = list(side.moves_this_entry) + [move_id or act.what]
        if move_id in FIRST_TURN_MOVES and not first_action:
            return out + [(p_act, b)]        # Fake Out, First Impression: només el primer torn
        if move_id in SUCKER_MOVES and not _attacks_later(b, opp_key, opp_act, first):
            return out + [(p_act, b)]
    acc = 1.0 if mv["accuracy"] is True else mv["accuracy"] / 100
    foe = b.sides[opp_key].active
    targets_foe = mv["target"] not in NOT_FOE_TARGETS

    if move_id in PROTECT:
        if previous in PROTECT:          # Protect seguit: només funciona 1 de cada 3 vegades
            out.append((p_act * 2 / 3, b))
            b = clone(b)
            p_act /= 3
        b.protected.add(key)
        return out + [(p_act, b)]
    if targets_foe and (foe is None or foe.fainted or opp_key in b.protected):
        return out + [(p_act, b)]

    hit = clone(b) if acc < 1 else b
    if mv["category"] != "Status":
        branches = _hit(hit, key, act, mv, move_id)
    else:
        _status_move(hit, key, mv, move_id, targets_foe)
        branches = [(1.0, hit)]
    for q, st in branches:
        hs = st.sides[key]
        me_h = hs.active
        if mv["category"] != "Status" and mv["selfBoost"] and not me_h.fainted and SIM_OPTIONS["self_drops"]:
            for s_, n in mv["selfBoost"].items():          # Draco Meteor, Close Combat...
                hs.boosts[s_] = max(-6, min(6, hs.boosts.get(s_, 0) + n))
        if fidel and move_id == "fakeout" and first:
            foe_h = st.sides[opp_key].active
            if foe_h is not None and not foe_h.fainted and not view(st, opp_key, foe_h).likely("innerfocus"):
                st.sides[opp_key].volatiles.add("flinch")
        if mv.get("selfSwitch") is True and not me_h.fainted and SIM_OPTIONS["pivots"]:
            passed = (dict(hs.boosts), {"substitute"} & hs.volatiles) if move_id == "batonpass" else None
            _pivot(st, key)
            if passed is not None and hs.active is not me_h:      # Baton Pass passa les millores
                hs.boosts, hs.volatiles = passed[0], hs.volatiles | passed[1]
        out.append((p_act * acc * q, st))
    if acc < 1:
        out.append((p_act * (1 - acc), b))
    return out


def _pivot(b: Battle, key: str) -> None:
    """Després d'un U-turn (o similar), entra el Pokémon conegut del banc amb millor
    enfrontament (dany que fa − dany que rep) contra l'actiu del rival."""
    side, opp = b.sides[key], b.sides[_other(key)]
    me = side.active
    bench = [m for m in side.mons + getattr(side, "reserve", []) if not m.fainted and m is not me]
    if not bench:
        return
    foe = opp.active
    if foe is None or foe.fainted:
        target = max(bench, key=lambda m: m.hp)
    else:
        fv = view(b, _other(key), foe)

        def score(m):
            mv_ = view(b, key, m)
            return best_damage(mv_, fv)[0] - best_damage(fv, mv_)[0]
        target = max(bench, key=score)
    _switch(b, key, target)
    _entry_ability(b, key)


def _end_of_turn(b: Battle) -> None:
    for key, side in b.sides.items():
        m = side.active
        if m is None or m.fainted:
            continue
        types = set(_types(m.species))
        if m.status == "brn":
            m.hp -= 1 / 16
        elif m.status in ("psn", "tox"):
            m.hp -= 1 / 8
        if b.weather == "sandstorm" and not types & {"Rock", "Ground", "Steel"}:
            m.hp -= 1 / 16
        if "leechseed" in side.volatiles:
            m.hp -= 1 / 8
            foe = b.sides[_other(key)].active
            if foe is not None and not foe.fainted:
                foe.hp = min(1.0, foe.hp + 1 / 8)
        if to_id(m.item or "") == "leftovers" and not m.item_lost:
            m.hp = min(1.0, m.hp + 1 / 16)
        if b.terrain == "grassyterrain":
            m.hp = min(1.0, m.hp + 1 / 16)
        _faint_check(m)


def _bst(species: str) -> int:
    e = _entry(species)
    return sum(e["baseStats"].values()) if e else 0


def _replace_fainted(b: Battle) -> None:
    for key, side in b.sides.items():
        if side.active is not None and not side.active.fainted:
            continue
        options = [m for m in side.mons + getattr(side, "reserve", []) if not m.fainted]
        if options:
            _switch(b, key, max(options, key=lambda m: m.hp))
            _entry_ability(b, key)
        elif side.alive() > 0:   # en queda algun que no s'ha vist: un de la vista prèvia
            seen = {to_id(m.species.split("-Mega")[0]) for m in side.mons}
            pool = [p.rstrip("-*") for p in side.preview
                    if to_id(p.rstrip("-*").split("-Mega")[0]) not in seen]
            pool.sort(key=lambda p: -_bst(p))
            mon = Mon(species=pool[0] if pool else "", preview_species=pool[0] if pool else "")
            side.mons.append(mon)
            _switch(b, key, mon)
            _entry_ability(b, key)


def _priority(b: Battle, key: str, act: Action) -> int:
    mv, _ = _move_data(b, key, act)
    return (mv or {"priority": 0})["priority"]


def resolve(b: Battle, a1: Action, a2: Action, residual: bool = True,
            tries: bool = False) -> list[tuple[float, Battle]]:
    """Totes les branques (probabilitat, estat a l'inici del torn següent) d'un parell d'accions.

    residual=False per als canvis forçats (després d'un KO): no hi ha final de torn.
    tries=True (només amb "efectes"): a part, cada Pokémon que pot entrar; cal settle()."""
    if _efectes():
        from aprenentatge.torn import resolve as resolve_full     # import tardà: torn importa aquest mòdul
        return resolve_full(b, a1, a2, residual, tries)
    start = clone(b)
    acts = {"p1": a1, "p2": a2}
    switched = []
    for key, a in acts.items():
        if a.kind == "switch":
            side = start.sides[key]
            target = next((m for m in side.mons + getattr(side, "reserve", [])
                           if m.species == a.target.species and not m.fainted), None)
            if target is not None:
                _switch(start, key, target)
                switched.append(key)
    for key in switched:                   # les habilitats d'entrada, quan ja han entrat tots dos
        _entry_ability(start, key)
    for key, a in acts.items():
        side = start.sides[key]
        if a.mega and not side.mega_used and side.active is not None:
            form = mega_form(side.active, side.active.item, guess=True)
            if form:
                side.active.species, side.active.mega, side.mega_used = form, True, True
    movers = [k for k, a in acts.items() if a.kind in ("move", "stab")]
    if len(movers) == 2:
        k1, k2 = movers
        key1 = (_priority(start, k1, acts[k1]), _speed(start, k1))
        key2 = (_priority(start, k2, acts[k2]), _speed(start, k2))
        if key1 == key2:
            orders = [(0.5, [k1, k2]), (0.5, [k2, k1])]
        else:
            orders = [(1.0, [k1, k2] if key1 > key2 else [k2, k1])]
    else:
        orders = [(1.0, movers)]

    results = []
    for p_order, order in orders:
        branches = [(p_order, clone(start) if len(orders) > 1 else start)]
        for idx, k in enumerate(order):
            branches = [(p * q, nb) for p, st in branches
                        for q, nb in _apply_move(st, k, acts[k], acts[_other(k)], first=idx == 0)]
        for p, st in branches:
            if residual:
                _end_of_turn(st)
            _replace_fainted(st)
            st.protected = set()
            for s_ in st.sides.values():
                s_.volatiles.discard("flinch")
            st.turn = b.turn + 1
            results.append((p, st))
    return results


# ------------------------------------------------------------------ valors
def predict_win_p1(states: list[Battle], model) -> np.ndarray:
    booster, columns = model
    x1, x2 = matrices([s.snapshot() for s in states], columns)
    p = booster.inplace_predict(np.concatenate([x1, x2]), validate_features=False)
    p1, p2 = p[:len(states)], p[len(states):]
    win = 100 * (p1 + 1 - p2) / 2
    for i, s in enumerate(states):     # si algú s'ha quedat sense Pokémon, ja s'ha acabat
        a1, a2 = s.sides["p1"].alive(), s.sides["p2"].alive()
        if a1 == 0 or a2 == 0:
            win[i] = 50.0 if a1 == a2 else (100.0 if a2 == 0 else 0.0)
    return win


def solve_zero_sum(W: np.ndarray) -> tuple[np.ndarray, float]:
    """Estratègia mixta òptima del jugador de les files (maximitza) i valor del joc."""
    n, m = W.shape
    c = np.zeros(n + 1)
    c[-1] = -1                                         # maximitzar v
    A_ub = np.hstack([-W.T, np.ones((m, 1))])          # v - sum_a p_a W[a,b] <= 0
    res = linprog(c, A_ub=A_ub, b_ub=np.zeros(m), A_eq=np.hstack([np.ones((1, n)), [[0.0]]]),
                  b_eq=[1.0], bounds=[(0, 1)] * n + [(None, None)], method="highs")
    if not res.success:
        return np.full(n, 1 / n), float(W.mean())
    return res.x[:n], float(res.x[-1])


def _settle_cell(states: list[tuple], key: str) -> tuple[float, list, dict]:
    """(Win% d'una casella amb les tries fetes, estats que hi queden, {(qui, opció): [Win%, estats]} de
    les que es fan a cegues). states: (número de l'estat, probabilitat × Win%, camí de tries que queden)."""
    total, kept, nodes, blind = 0.0, [], {}, {}
    for n, v, path in states:
        if path:
            nodes.setdefault(path[0], {}).setdefault(path[1], []).append((n, v, path[2:]))
        else:
            total += v
            kept.append(n)
    for (_, who, known), options in nodes.items():
        done = {o: _settle_cell(rest, key)[:2] for o, rest in options.items()}
        if known:
            v, rest = (max if who == key else min)(done.values(), key=lambda x: x[0])
            total += v
            kept += rest
        else:
            for o, (v, rest) in done.items():
                b = blind.setdefault((who, o), [0.0, []])
                b[0] += v
                b[1] += rest
    return total, kept, blind


def settle(cells: list[tuple], win: np.ndarray, key: str, shape: tuple, mix: np.ndarray | None = None,
           kept: list | None = None) -> np.ndarray:
    """Matriu de Win% de 'key' (files: les seves accions; columnes: les del rival) a partir del que
    val cada estat: cells són (fila, columna, probabilitat, estat) i win, la Win% de cadascun.

    Qui fa entrar un Pokémon sabent què ha fet l'altre (després d'un KO o d'un U-turn més lent)
    agafa el que més li convé a cada cas; qui surt abans que l'altre es mogui fa una sola tria per a
    tota la fila (o la columna, el rival), contra el que s'espera (mix; per defecte, qualsevol
    resposta igual de probable).
    kept: llista on es posen els números dels estats que queden un cop fetes les tries."""
    W = np.zeros(shape)
    kept = [] if kept is None else kept
    choices: dict = {}
    for n, ((i, j, p, st), w) in enumerate(zip(cells, win)):
        if st.tries:
            path = tuple(x for node, who, option, known in st.tries for x in ((node, who, known), option))
            choices.setdefault((i, j), []).append((n, p * w, path))
        else:
            W[i, j] += p * w
            kept.append(n)
    lines: dict = {}
    for (i, j), states in choices.items():
        total, rest, blind = _settle_cell(states, key)
        W[i, j] += total
        kept += rest
        for (who, option), (v, rest) in blind.items():
            mine = who == key
            line = lines.setdefault((mine, i if mine else j), {})
            values, those = line.setdefault(option, (np.zeros(shape[1] if mine else shape[0]), []))
            values[j if mine else i] += v
            those += rest
    for (mine, n), options in lines.items():
        values = np.stack([v for v, _ in options.values()])
        if mine:
            best = int(np.argmax(values @ mix if mix is not None else values.mean(axis=1)))
            W[n] += values[best]
        else:
            best = int(np.argmin(values.mean(axis=1)))
            W[:, n] += values[best]
        kept += list(options.values())[best][1]
    return W


@dataclass
class Evaluation:
    actions: list
    opponent_actions: list
    matrix: np.ndarray                 # Win% del jugador (files: les seves accions)
    values: np.ndarray                 # valor de cada acció contra el rival esperat
    strategy: np.ndarray               # estratègia d'equilibri del jugador
    opponent_mix: np.ndarray           # el que s'espera del rival
    game_value: float
    cells: list = field(default_factory=list, repr=False)     # (fila, columna, probabilitat, estat)
    win: np.ndarray | None = field(default=None, repr=False)  # Win% del jugador a cada estat de cells
    deep_rows: list | None = None      # opcions mirades a dos torns (deepen): només es comparen aquestes
    seen: np.ndarray | None = field(default=None, repr=False)  # quins estats s'han mirat a dos torns
    direct: np.ndarray | None = field(default=None, repr=False)  # deepen: win abans de mirar el segon torn
    entry: bool = False                # qui entra després d'un KO (entry_values), i no l'acció d'un torn

    def best(self) -> int:
        return max(self.deep_rows or range(len(self.actions)), key=lambda i: self.values[i])

    def ranking(self) -> list[tuple[str, float]]:
        order = np.argsort(-self.values)
        return [(self.actions[i].label, round(float(self.values[i]), 1)) for i in order]


def opponent_mix(W: np.ndarray, how: str) -> np.ndarray:
    """El que s'espera que faci el rival (columnes de W, Win% del jugador).

    nash:    estratègia d'equilibri (el rival juga perfecte)
    greedy:  la millor resposta del rival si el jugador triés a l'atzar
    uniform: qualsevol opció igual de probable
    Totes (menys uniform) barrejades amb un 25% d'uniforme."""
    m = W.shape[1]
    if how == "uniform":
        return np.full(m, 1 / m)
    if how == "greedy":
        base = np.zeros(m)
        base[int(np.argmin(W.mean(axis=0)))] = 1.0
    else:
        base, _ = solve_zero_sum(100 - W.T)
    return (1 - OPPONENT_UNIFORM_MIX) * base + OPPONENT_UNIFORM_MIX / m


def _cells(b: Battle, key: str, mine: list, theirs: list, residual: bool = True) -> list[tuple]:
    """(fila, columna, probabilitat, estat) de tot el que pot passar amb cada parell d'accions."""
    out = []
    for i, a in enumerate(mine):
        for j, o in enumerate(theirs):
            pair = (a, o) if key == "p1" else (o, a)
            out += [(i, j, p, st) for p, st in resolve(b, *pair, residual=residual, tries=SIM_OPTIONS["tries"])]
    return out


def predict_win(states: list[Battle], key: str, model) -> np.ndarray:
    """Win% de 'key' a cada estat."""
    win = predict_win_p1(states, model)
    return win if key == "p1" else 100 - win


def _against_expected(b: Battle, key: str, mine: list, theirs: list, cells: list, win: np.ndarray,
                      opponent: str) -> tuple[np.ndarray, np.ndarray]:
    """(matriu de Win% del jugador, el que s'espera del rival)."""
    shape = (len(mine), len(theirs))
    W = settle(cells, win, key, shape)
    if opponent == "model" and len(theirs) > 1:
        from aprenentatge.model_accio import predict_choice    # import tardà: model_accio importa aquest mòdul
        mix = predict_choice(b, _other(key), theirs, 100 - W.T)
    else:
        mix = opponent_mix(W, "nash" if opponent == "model" else opponent)
    if any(st.tries and not st.tries[0][3] for *_, st in cells):     # tries a cegues: contra el que s'espera
        W = settle(cells, win, key, shape, mix)
    return W, mix


def option_values(b: Battle, key: str, model, mine=None, theirs=None,
                  forced: bool = False, opponent: str = "nash",
                  hypothetical_stab: bool | str = "usage", lookahead: bool = False) -> Evaluation | None:
    """Valor (Win% esperada, 0-100) de cada opció del jugador 'key' en l'estat b.

    forced=True: canvi forçat després d'un KO; el rival no actua i no hi ha final de torn.
    lookahead=True (només amb forced): cada estat es valora mirant el torn següent
    (continuation_values), perquè sense cap torn simulat el model no veu si el Pokémon que
    entra té bon enfrontament contra l'actiu del rival."""
    opp_key = _other(key)
    b = clone(b)
    b.sides[opp_key].reserve = []      # el jugador no sap què porta el rival sense revelar
    mine = mine if mine is not None else legal_actions(b, key)
    if forced:
        theirs = [Action("pass", "")]
    theirs = theirs if theirs is not None else legal_actions(b, opp_key, hypothetical_stab=hypothetical_stab)
    if not mine or not theirs:
        return None
    cells = _cells(b, key, mine, theirs, residual=not forced)
    states = [c[3] for c in cells]
    win = predict_win(states, key, model)
    if forced and lookahead:
        ahead = continuation_values(states, key, model, opponent, hypothetical_stab)
        win = np.where(np.isnan(ahead), win, ahead)
    W, mix = _against_expected(b, key, mine, theirs, cells, win, opponent)
    strategy, value = solve_zero_sum(W)
    return Evaluation(mine, theirs, W, W @ mix, strategy, mix, value, cells, win)


# ------------------------------------------------------------------ dos torns
def _next_options(b: Battle, key: str, hypothetical_stab: bool | str = "usage") -> tuple[list, list]:
    """(opcions de 'key', opcions del rival) al segon torn: qui pot megaevolucionar, ho fa."""
    both = legal_actions(b, key), legal_actions(b, _other(key), hypothetical_stab=hypothetical_stab)
    megas = [{a.what for a in actions if a.mega} for actions in both]
    return tuple([a for a in actions if a.mega or a.kind == "switch" or a.what not in m]
                 for actions, m in zip(both, megas))


def _over(st: Battle) -> bool:
    return any(s.alive() == 0 for s in st.sides.values())


def continuation_values(states: list[Battle], key: str, model, opponent: str = "nash",
                        hypothetical_stab: bool | str = "usage") -> np.ndarray:
    """Win% de 'key' a cada estat (inici d'un torn) mirant un torn més: el valor de la seva millor
    opció contra el que s'espera del rival. NaN si la partida s'ha acabat o si algú encara ha de fer
    entrar un Pokémon (llavors es fa servir el model directament)."""
    opp_key = _other(key)
    out, jobs, cells = np.full(len(states), np.nan), [], []
    for n, st in enumerate(states):
        if _over(st) or any(s.active is None or s.active.fainted for s in st.sides.values()):
            continue
        b = clone(st)
        b.sides[opp_key].reserve = []
        mine, theirs = _next_options(b, key, hypothetical_stab)
        if mine and theirs:
            start = len(cells)
            cells += _cells(b, key, mine, theirs)
            jobs.append((n, b, mine, theirs, slice(start, len(cells))))
    if jobs:
        win = predict_win([c[3] for c in cells], key, model)       # tots de cop: és molt més ràpid
        for n, b, mine, theirs, part in jobs:
            W, mix = _against_expected(b, key, mine, theirs, cells[part], win[part], opponent)
            out[n] = (W @ mix).max()
    return out


DEEP_MARGIN = 20.0
DEEP_COVER = 0.85
DEEP_WEIGHT = 0.5


def deepen(ev: Evaluation, key: str, model, extra_rows=(), opponent: str = "nash",
           hypothetical_stab: bool | str = "usage", margin: float = DEEP_MARGIN,
           cover: float = DEEP_COVER, second: float = DEEP_WEIGHT) -> Evaluation:
    """La mateixa avaluació mirant dos torns. Un sol torn jutja malament les jugades que preparen el
    següent (millores, curar-se, U-turn): el que en treus encara no s'ha vist. El valor de cada estat
    passa a ser la mitjana del que en diu el model i del que val el torn següent (continuation_values),
    amb pes 'second' per a aquest. Són dues estimacions de la mateixa cosa que no fallen alhora (la
    segona depèn de tot el que se suposa d'un torn més): la mitjana encerta més el resultat de les
    partides que qualsevol de les dues soles (19.057 decisions; notes/2026-12-23_informe_jugades.txt).

    Es miren les opcions a menys de 'margin' punts de la millor i les d'extra_rows (deep_rows) i, de
    cadascuna, els estats que més pesen fins a cobrir la part 'cover' del que pot passar. La resta
    d'estats de la fila es corregeixen amb la diferència mitjana dels que s'han mirat. Amb aquests
    valors, la pèrdua surt a 1 punt de la de mirar-ho tot (de mitjana quadràtica, 400 decisions) amb
    una quarta part de la feina."""
    rows = sorted({*np.flatnonzero(ev.values >= ev.values.max() - margin).tolist(), *extra_rows})
    if len(rows) < 2:
        return ev
    row = np.array([c[0] for c in ev.cells])
    weight = np.array([ev.opponent_mix[j] * p for _, j, p, _ in ev.cells])
    look = []
    for i in rows:
        order = np.flatnonzero(row == i)
        order = order[np.argsort(-weight[order], kind="stable")]
        covered = np.cumsum(weight[order]) / weight[order].sum()
        look += order[:1 + int(np.searchsorted(covered, cover - 1e-9))].tolist()
    ahead = np.full(len(ev.cells), np.nan)
    ahead[look] = continuation_values([ev.cells[n][3] for n in look], key, model, opponent, hypothetical_stab)
    seen = ~np.isnan(ahead)
    if not seen.any():
        return ev
    ahead = (1 - second) * ev.win + second * ahead
    gain, win = np.where(seen, ahead - ev.win, 0.0), ev.win.copy()
    rest = ~seen & np.array([not _over(c[3]) for c in ev.cells])
    mean = np.average(gain[seen], weights=weight[seen])
    for i in range(len(ev.actions)):
        mine = row == i
        known = mine & seen
        win[mine & rest] += np.average(gain[known], weights=weight[known]) if known.any() else mean
    win = np.where(seen, ahead, np.clip(win, 0, 100))
    W = settle(ev.cells, win, key, ev.matrix.shape, ev.opponent_mix)
    return Evaluation(ev.actions, ev.opponent_actions, W, W @ ev.opponent_mix, ev.strategy, ev.opponent_mix,
                      ev.game_value, ev.cells, win, rows, seen, ev.win)


def cell_value(ev: Evaluation, i: int, j: int, key: str, model, opponent: str = "nash",
               hypothetical_stab: bool | str = "usage", second: float = DEEP_WEIGHT) -> float:
    """Win% de l'opció i contra la jugada j del rival. Si ev ve de deepen, mira a dos torns els estats
    d'aquesta casella que encara no s'havien mirat (els de poc pes només hi són corregits)."""
    rest = [] if ev.seen is None else [n for n, c in enumerate(ev.cells) if c[:2] == (i, j) and not ev.seen[n]]
    if not rest:
        return float(ev.matrix[i, j])
    ahead = continuation_values([ev.cells[n][3] for n in rest], key, model, opponent, hypothetical_stab)
    win = ev.win.copy()
    win[rest] = np.where(np.isnan(ahead), win[rest], (1 - second) * ev.direct[rest] + second * ahead)
    return float(settle(ev.cells, win, key, ev.matrix.shape, ev.opponent_mix)[i, j])


def final_states(ev: Evaluation, i: int, key: str, mix: np.ndarray | None = None) -> list[tuple[float, Battle]]:
    """(probabilitat, estat) de com pot acabar el torn si 'key' fa l'opció i, contra el que s'espera del
    rival i amb les tries de qui entra ja fetes: la mitjana de les seves Win% és ev.values[i]. mix: el pes
    de cada jugada del rival, si no és el que se n'esperava (la que ha fet de veritat, qualitat.rival_mix)."""
    kept: list = []
    settle(ev.cells, ev.win, key, ev.matrix.shape, ev.opponent_mix, kept)
    mix = ev.opponent_mix if mix is None else mix
    return [(mix[j] * p, st) for r, j, p, st in (ev.cells[n] for n in sorted(kept)) if r == i and mix[j] > 0]


def next_turn(st: Battle, key: str, model, opponent: str = "nash",
              hypothetical_stab: bool | str = "usage") -> Evaluation | None:
    """L'avaluació del torn que comença a l'estat st, amb les mateixes opcions que continuation_values.
    None si la partida s'ha acabat o algú encara ha de fer entrar un Pokémon."""
    if _over(st) or any(s.active is None or s.active.fainted for s in st.sides.values()):
        return None
    mine, theirs = _next_options(st, key, hypothetical_stab)
    return option_values(st, key, model, mine=mine, theirs=theirs, opponent=opponent)


def entry_values(b: Battle, key: str, model, opponent: str = "nash",
                 hypothetical_stab: bool | str = "usage", deep: bool = True) -> Evaluation | None:
    """Valor de cada Pokémon que 'key' pot fer entrar després d'un KO (b: l'estat de just abans): el que
    val el torn següent amb ell al camp, si el juga amb la seva millor opció. Amb deep, aquest torn també
    es valora mirant-ne dos (deepen). El model tot sol no hi serveix: fins que no es juga cap torn, no veu
    si el que entra té bon enfrontament contra l'actiu del rival."""
    ev = option_values(b, key, model, forced=True, opponent=opponent, hypothetical_stab=hypothetical_stab)
    if ev is None:
        return None
    win = ev.win.copy()
    for n, (*_, st) in enumerate(ev.cells):
        nxt = next_turn(st, key, model, opponent, hypothetical_stab)
        if nxt is not None:
            nxt = deepen(nxt, key, model, opponent=opponent, hypothetical_stab=hypothetical_stab) if deep else nxt
            win[n] = nxt.values[nxt.best()]
    W = settle(ev.cells, win, key, ev.matrix.shape, ev.opponent_mix)
    values = W @ ev.opponent_mix
    return Evaluation(ev.actions, ev.opponent_actions, W, values, np.eye(len(values))[int(np.argmax(values))],
                      ev.opponent_mix, float(values.max()), ev.cells, win, entry=True)


def option_values_deep(b: Battle, key: str, model, mine=None, opponent: str = "nash",
                       hypothetical_stab: bool | str = "usage", **kw) -> Evaluation | None:
    """option_values mirant dos torns (deepen)."""
    ev = option_values(b, key, model, mine=mine, opponent=opponent, hypothetical_stab=hypothetical_stab)
    return ev if ev is None else deepen(ev, key, model, opponent=opponent, hypothetical_stab=hypothetical_stab, **kw)
