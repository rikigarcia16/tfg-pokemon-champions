"""Simulador aproximat d'un torn i valor esperat de cada opció.

Estat: les mateixes classes del lector de repeticions (parser.Battle, Side, Mon). Així un
estat simulat es converteix amb Battle.snapshot() en una fila idèntica a les d'entrenament
i el model de probabilitat de guanyar el pot puntuar directament.

Un torn (resolve):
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
No modela: atacs de dos torns, objectes Choice del rival, cops crítics (van dins de la
mitjana de dany de l'estimador), efectes secundaris amb probabilitat (cremar, retrocedir...).

Valor de les opcions (option_values): els dos jugadors trien alhora, així que es construeix
la matriu W[a][b] = Win% del jugador si ell fa a i el rival fa b, i es resol com un joc de
suma zero (equilibri de Nash amb programació lineal). El valor de cada opció és la seva
Win% esperada contra l'estratègia d'equilibri del rival barrejada amb un 25% d'uniforme
(per no confiar del tot que el rival juga perfecte). El jugador no sap què porta el rival
sense revelar: les opcions del rival només inclouen el que s'ha vist.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import xgboost as xgb
from poke_env.battle import Status, Weather
from scipy.optimize import linprog

from agent import dex, rival
from agent.estimator import (HYPOTHETICAL_STAB_BP, SP_ASSUMED, SPEED_NATURE_ASSUMED, View, _damage,
                             best_damage, damage_fraction)
from aprenentatge.caracteristiques import views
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
OPPONENT_UNIFORM_MIX = 0.25
NOT_FOE_TARGETS = ("self", "allySide", "foeSide", "all", "allyTeam", "adjacentAllyOrSelf")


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
def clone(b: Battle) -> Battle:
    """Còpia lleugera (sense les files del lector) per simular sense tocar l'original."""
    nb = Battle.__new__(Battle)
    memo = {}

    def cp(m):
        if id(m) not in memo:
            c = copy.copy(m)
            c.moves = list(m.moves)
            memo[id(m)] = c
        return memo[id(m)]

    nb.sides = {}
    for key, s in b.sides.items():
        ns = copy.copy(s)
        ns.mons = [cp(m) for m in s.mons]
        ns.reserve = [cp(m) for m in getattr(s, "reserve", [])]
        ns.active = cp(s.active) if s.active is not None else None
        ns.boosts = dict(s.boosts)
        ns.volatiles = set(s.volatiles)
        ns.conditions = dict(s.conditions)
        ns.by_ident = {}
        ns.stats = getattr(s, "stats", {})
        nb.sides[key] = ns
    nb.weather, nb.terrain, nb.pseudo = b.weather, b.terrain, set(b.pseudo)
    nb.turn = b.turn
    nb.rows, nb.warnings = [], []
    nb.protected = set(getattr(b, "protected", set()))
    nb.calibrador = getattr(b, "calibrador", None)     # el que s'ha après del rival (agent/inferencia.py)
    return nb


def _entry(species: str) -> dict | None:
    return dex.species(species) or dex.species(species.split("-")[0])


def _types(species: str) -> list[str]:
    e = _entry(species)
    return e["types"] if e else []


def view(b: Battle, key: str, mon: Mon) -> View:
    side = b.sides[key]
    entry = _entry(mon.species) or {"types": ["Normal"], "baseStats": dict.fromkeys(
        ("hp", "atk", "def", "spa", "spd", "spe"), 80), "abilities": []}
    exact = side.stats.get(mon.species) if getattr(side, "stats", None) else None
    if exact:
        stats = dict(exact)
    else:
        base = entry["baseStats"]
        stats = {s: dex.stat_value(base[s], SP_ASSUMED[s], s) for s in SP_ASSUMED}
        stats["spe"] = int(stats["spe"] * SPEED_NATURE_ASSUMED)
    active = mon is side.active
    possible = [to_id(a) for a in entry.get("abilities", [])]
    has_slow_start = to_id(mon.ability) == "slowstart" if mon.ability else possible == ["slowstart"]
    v = View(
        species=mon.species, types=entry["types"], stats=stats, hp_frac=mon.hp,
        boosts=dict(side.boosts) if active else {}, status=STATUS_ENUM.get(mon.status),
        item=None if mon.item_lost or not mon.item else to_id(mon.item),
        item_lost=bool(mon.item_lost),
        fainted_allies=sum(m.fainted for m in side.mons),
        ability=to_id(mon.ability) if mon.ability else None,
        possible_abilities=possible,
        moves=list(mon.moves), is_opponent=not exact,
        slow_start=has_slow_start and (not active or "slowstart" in side.volatiles),
        ability_weights=None if exact else rival.ability_weights(mon.species),
        screens=frozenset(c for c in side.conditions if c in ("reflect", "lightscreen", "auroraveil")),
        classic=SIM_OPTIONS["classic"])
    cal = getattr(b, "calibrador", None)
    if cal is not None and not exact:
        from agent.inferencia import apply, mon_key
        apply(v, cal, mon_key(key, mon.species), _weather(b))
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


def legal_actions(b: Battle, key: str, hypothetical_stab: bool | str = False) -> list[Action]:
    """Opcions d'un jugador: moviments coneguts de l'actiu (+ mega si pot) i canvis.

    Per al rival (hypothetical_stab no és False), moviments que encara no se li han vist:
      "usage"  els més probables segons la taula d'ús fins a tenir-ne 4 (si l'espècie no hi
               és, com True); també la mega si l'espècie megaevoluciona sovint
      True     un atac STAB suposat si no se li coneixen 4 moviments
      "strict" un atac STAB suposat només si no se li coneix cap moviment d'atac"""
    side = b.sides[key]
    act = side.active
    out = []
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
        for m in moves:
            out.append(Action("move", m))
            if can_mega:
                out.append(Action("move", m, mega=True))
        if hypothetical_stab and hypothetical_stab != "usage":
            known_damage = any(dex.move(m)["category"] != "Status" for m in moves)
            if (not known_damage) if hypothetical_stab == "strict" else (len(moves) < 4 or not known_damage):
                for t in _types(act.species):
                    out.append(Action("stab", t))
    for m in list(side.mons) + list(getattr(side, "reserve", [])):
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


def _apply_move(b: Battle, key: str, act: Action) -> list[tuple[float, Battle]]:
    """Aplica el moviment de 'key' i retorna les branques (probabilitat, estat)."""
    opp_key = _other(key)
    me = b.sides[key].active
    if me is None or me.fainted:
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
    previous = b.sides[key].last_move
    b.sides[key].last_move = move_id or ""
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
    hs, ho = hit.sides[key], hit.sides[opp_key]
    me_h, foe_h = hs.active, ho.active
    if mv["category"] != "Status":
        att, dfn = view(hit, key, me_h), view(hit, opp_key, foe_h)
        physical = mv["category"] == "Physical"
        if act.kind == "stab":
            dmg = _damage(att, dfn, act.what, HYPOTHETICAL_STAB_BP, physical, _weather(hit))
        else:
            dmg = damage_fraction(att, dfn, move_id, _weather(hit))
        if ho.conditions.get("auroraveil") or (physical and ho.conditions.get("reflect")) \
                or (not physical and ho.conditions.get("lightscreen")):
            dmg *= 0.5
        if "substitute" in ho.volatiles:
            if dmg >= 0.25:
                ho.volatiles.discard("substitute")
        else:
            dealt = min(dmg, foe_h.hp)
            foe_h.hp -= dealt
            ratio = dfn.stats["hp"] / att.stats["hp"] if att.stats.get("hp") else 1.0
            if mv["recoil"]:
                me_h.hp -= dealt * ratio * mv["recoil"][0] / mv["recoil"][1]
            if mv["drain"]:
                me_h.hp = min(1.0, me_h.hp + dealt * ratio * mv["drain"][0] / mv["drain"][1])
            _faint_check(foe_h)
            _faint_check(me_h)
        if mv["selfBoost"] and not me_h.fainted and SIM_OPTIONS["self_drops"]:   # Draco Meteor, Close Combat...
            for st, n in mv["selfBoost"].items():
                hs.boosts[st] = max(-6, min(6, hs.boosts.get(st, 0) + n))
    else:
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
    if mv.get("selfSwitch") is True and not me_h.fainted and SIM_OPTIONS["pivots"]:
        passed = (dict(hs.boosts), {"substitute"} & hs.volatiles) if move_id == "batonpass" else None
        _pivot(hit, key)
        if passed is not None and hs.active is not me_h:      # Baton Pass passa les millores
            hs.boosts, hs.volatiles = passed[0], hs.volatiles | passed[1]
    out.append((p_act * acc, hit))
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
        elif side.alive() > 0:   # en queda algun que no s'ha vist: un de la vista prèvia
            seen = {to_id(m.species.split("-Mega")[0]) for m in side.mons}
            pool = [p.rstrip("-*") for p in side.preview
                    if to_id(p.rstrip("-*").split("-Mega")[0]) not in seen]
            pool.sort(key=lambda p: -_bst(p))
            mon = Mon(species=pool[0] if pool else "", preview_species=pool[0] if pool else "")
            side.mons.append(mon)
            _switch(b, key, mon)


def _priority(b: Battle, key: str, act: Action) -> int:
    mv, _ = _move_data(b, key, act)
    return (mv or {"priority": 0})["priority"]


def resolve(b: Battle, a1: Action, a2: Action, residual: bool = True) -> list[tuple[float, Battle]]:
    """Totes les branques (probabilitat, estat a l'inici del torn següent) d'un parell d'accions.

    residual=False per als canvis forçats (després d'un KO): no hi ha final de torn."""
    start = clone(b)
    acts = {"p1": a1, "p2": a2}
    for key, a in acts.items():
        if a.kind == "switch":
            side = start.sides[key]
            target = next((m for m in side.mons + getattr(side, "reserve", [])
                           if m.species == a.target.species and not m.fainted), None)
            if target is not None:
                _switch(start, key, target)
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
        for k in order:
            branches = [(p * q, nb) for p, st in branches for q, nb in _apply_move(st, k, acts[k])]
        for p, st in branches:
            if residual:
                _end_of_turn(st)
            _replace_fainted(st)
            st.protected = set()
            st.turn = b.turn + 1
            results.append((p, st))
    return results


# ------------------------------------------------------------------ valors
def predict_win_p1(states: list[Battle], model) -> np.ndarray:
    booster, columns = model
    rows = pd.DataFrame([s.snapshot() for s in states])
    x1, x2 = views(rows)
    p1 = booster.predict(xgb.DMatrix(x1[columns]))
    p2 = booster.predict(xgb.DMatrix(x2[columns]))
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


@dataclass
class Evaluation:
    actions: list
    opponent_actions: list
    matrix: np.ndarray                 # Win% del jugador (files: les seves accions)
    values: np.ndarray                 # valor de cada acció contra el rival esperat
    strategy: np.ndarray               # estratègia d'equilibri del jugador
    opponent_mix: np.ndarray           # el que s'espera del rival
    game_value: float

    def best(self) -> int:
        return int(np.argmax(self.values))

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


def option_values(b: Battle, key: str, model, mine=None, theirs=None,
                  forced: bool = False, opponent: str = "nash",
                  hypothetical_stab: bool | str = "usage") -> Evaluation | None:
    """Valor (Win% esperada, 0-100) de cada opció del jugador 'key' en l'estat b.

    forced=True: canvi forçat després d'un KO; el rival no actua i no hi ha final de torn."""
    opp_key = _other(key)
    b = clone(b)
    b.sides[opp_key].reserve = []      # el jugador no sap què porta el rival sense revelar
    mine = mine if mine is not None else legal_actions(b, key)
    if forced:
        theirs = [Action("pass", "")]
    theirs = theirs if theirs is not None else legal_actions(b, opp_key, hypothetical_stab=hypothetical_stab)
    if not mine or not theirs:
        return None
    states, index = [], []
    for i, a in enumerate(mine):
        for j, o in enumerate(theirs):
            pair = (a, o) if key == "p1" else (o, a)
            for p, st in resolve(b, *pair, residual=not forced):
                states.append(st)
                index.append((i, j, p))
    win = predict_win_p1(states, model)
    if key == "p2":
        win = 100 - win
    W = np.zeros((len(mine), len(theirs)))
    for (i, j, p), w in zip(index, win):
        W[i, j] += p * w
    strategy, value = solve_zero_sum(W)
    if opponent == "model" and len(theirs) > 1:
        from aprenentatge.model_accio import predict_choice    # import tardà: model_accio importa aquest mòdul
        mix = predict_choice(b, opp_key, theirs, 100 - W.T)
    else:
        mix = opponent_mix(W, "nash" if opponent == "model" else opponent)
    return Evaluation(mine, theirs, W, W @ mix, strategy, mix, value)


# ------------------------------------------------------------------ dos torns
def continuation_value(st: Battle, key: str, model, opponent: str = "nash",
                       hypothetical_stab: bool | str = "usage") -> float | None:
    """Win% de 'key' a l'estat st (inici d'un torn) mirant un torn més: el valor de la seva
    millor opció contra el que s'espera del rival. None si la partida s'ha acabat o algun dels
    dos ha de fer un canvi forçat (llavors es fa servir el model directament)."""
    me, opp = st.sides[key], st.sides[_other(key)]
    if me.alive() == 0 or opp.alive() == 0:
        return None
    if me.active is None or me.active.fainted or opp.active is None or opp.active.fainted:
        return None
    ev = option_values(st, key, model, opponent=opponent, hypothetical_stab=hypothetical_stab)
    return None if ev is None else float(ev.values.max())


def option_values_deep(b: Battle, key: str, model, mine=None, theirs=None, opponent: str = "nash",
                       hypothetical_stab: bool | str = "usage", top_mine: int = 3,
                       top_theirs: int = 3, extra_rows=()) -> Evaluation | None:
    """Com option_values, però les caselles més rellevants de la matriu (les top_mine millors
    opcions pròpies × les top_theirs respostes més probables del rival) es valoren mirant dos
    torns: el valor de cada estat resultant és el del torn següent (continuation_value) en lloc
    del model directament. La resta de caselles es queden amb el valor d'un torn.
    extra_rows: opcions pròpies que també es valoren a dos torns (p. ex. la de les regles).
    Evaluation.deep_rows diu quines files s'han valorat a dos torns: només aquestes són
    comparables entre si."""
    ev = option_values(b, key, model, mine=mine, theirs=theirs, opponent=opponent,
                       hypothetical_stab=hypothetical_stab)
    if ev is None or len(ev.actions) < 2:
        return ev
    opp_key = _other(key)
    base = clone(b)
    base.sides[opp_key].reserve = []
    W = ev.matrix.copy()
    rows = list(dict.fromkeys([*np.argsort(-ev.values)[:top_mine], *extra_rows]))
    cols = np.argsort(-ev.opponent_mix)[:top_theirs]
    for i in rows:
        for j in cols:
            a, o = ev.actions[i], ev.opponent_actions[j]
            pair = (a, o) if key == "p1" else (o, a)
            branches = resolve(base, *pair)
            vals, leaf = [], []
            for p, st in branches:
                v = continuation_value(st, key, model, opponent, hypothetical_stab)
                vals.append(v)
                if v is None:
                    leaf.append(st)
            if leaf:
                w = predict_win_p1(leaf, model)
                w = w if key == "p1" else 100 - w
                it = iter(w)
                vals = [float(next(it)) if v is None else v for v in vals]
            W[i, j] = sum(p * v for (p, _), v in zip(branches, vals))
    out = Evaluation(ev.actions, ev.opponent_actions, W, W @ ev.opponent_mix, ev.strategy,
                     ev.opponent_mix, ev.game_value)
    out.deep_rows = [int(i) for i in rows]
    return out

