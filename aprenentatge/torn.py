"""Un torn amb els efectes del motor real de Showdown: el simulador de l'informe de partida.

simulador.resolve() crida aquest mòdul quan SIM_OPTIONS["efectes"] és cert. La versió anterior
(simulador.py) només feia el dany, els estats i poques coses més, i per això l'informe jutjava
malament justament els moviments amb efectes que no hi eren: Encore, Yawn, Wish, Synthesis,
Metal Burst, Steel Beam... (notes/2026-12-23_informe_jugades.txt). Aquí cada regla està copiada
del codi de Showdown (sim/battle-actions.ts, data/moves.ts, data/abilities.ts, data/conditions.ts
i els canvis de data/mods/champions) i comprovada jugant el mateix torn amb el motor real:
python -m aprenentatge.validar_simulador.

Un torn:
  1. canvis: Regenerator i Natural Cure en sortir; en entrar, trampes i habilitats d'entrada
     (Intimidate, temps, camps)
  2. megaevolucions, amb l'habilitat de la mega
  3. moviments, per prioritat (Prankster, Gale Wings, Grassy Glide...) i velocitat:
     - si es pot moure: son, congelació, paràlisi, confusió, retrocés, Taunt, Disable, descans
     - si el moviment surt: Protect, immunitats, precisió, Substitute
     - dany amb la variació aleatòria, els crítics i el nombre de cops
     - efectes del moviment (també els que tenen probabilitat), de les habilitats i dels objectes
     - canvis a mig torn: U-turn, Dragon Tail, Emergency Exit, Eject Button...
  4. final del torn, en l'ordre del motor: temps, Wish, Grassy Terrain, Leftovers, Leech Seed,
     verí, cremada, maledicció, atrapament, Yawn, Perish Song, Speed Boost...
  5. qui ha caigut és substituït

Quan hi ha atzar es fan branques (probabilitat, estat); les de menys de MIN_P no es fan. De les
habilitats i objectes del rival que no se saben, es compta amb els que té el 50% de les vegades
o més segons la taula d'ús (agent/rival.py).

No modela: Transform, Illusion, moviments que en criden d'altres (Sleep Talk, Copycat), Attract,
Quick Claw i alguns objectes i habilitats que gairebé no surten a les partides.
"""

from __future__ import annotations

import itertools
import math
from functools import lru_cache

import numpy as np

from agent import dex, perfil, rival
from agent.estimator import (ATE_ABILITIES, HALF_HP_MOVES, HYPOTHETICAL_STAB_BP, MOLD_BREAKERS, OHKO_MOVES,
                             RANDOM_ROLL_MEAN, RISING_MOVES, SP_ASSUMED, _damage, best_damage, boost_mult,
                             damage_fraction, fixed_damage, hits_of, move_type_of, resist_berry)
from agent.inferencia import order_probability
from aprenentatge.parser import STATS, Battle, Mon, to_id
from aprenentatge.simulador import (Action, HAZARDS, INTIMIDATE_IMMUNE, NOT_FOE_TARGETS, SUCKER_MOVES,
                                    _attacks_later, _bst, _disguised, _entry, _item_p, _move_data, _other,
                                    _perfil, _types, _weather, clone, mega_form, view)

MIN_ORDER_P = 0.04         # un ordre del torn menys probable no es juga
MIN_P = 0.02
PROTECT_MOVES = ("protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap",
                 "burningbulwark", "obstruct", "maxguard", "endure")
FIRST_TURN_MOVES = ("fakeout", "firstimpression", "matblock")
LOCKING_MOVES = ("outrage", "petaldance", "thrash", "ragingfury")
SUN, RAIN, SAND, SNOW = "sunnyday", "raindance", "sandstorm", "snowscape"
WEATHER_ABILITIES = {"drought": SUN, "drizzle": RAIN, "sandstream": SAND, "snowwarning": SNOW,
                     "orichalcumpulse": SUN}
TERRAIN_ABILITIES = {"grassysurge": "grassyterrain", "electricsurge": "electricterrain",
                     "psychicsurge": "psychicterrain", "mistysurge": "mistyterrain",
                     "hadronengine": "electricterrain"}
TERRAIN_SEEDS = {"grassyseed": ("grassyterrain", "def"), "electricseed": ("electricterrain", "def"),
                 "psychicseed": ("psychicterrain", "spd"), "mistyseed": ("mistyterrain", "spd")}
STATUS_BERRIES = {"lumberry": ("brn", "par", "psn", "tox", "slp", "frz"), "chestoberry": ("slp",),
                  "cheriberry": ("par",), "pechaberry": ("psn", "tox"), "rawstberry": ("brn",),
                  "aspearberry": ("frz",)}
STATUS_IMMUNE = {"immunity": ("psn", "tox"), "pastelveil": ("psn", "tox"), "limber": ("par",),
                 "insomnia": ("slp",), "vitalspirit": ("slp",), "sweetveil": ("slp",), "waterveil": ("brn",),
                 "waterbubble": ("brn",), "thermalexchange": ("brn",), "magmaarmor": ("frz",),
                 "comatose": ("brn", "par", "psn", "tox", "slp", "frz"),
                 "purifyingsalt": ("brn", "par", "psn", "tox", "slp", "frz")}
# Habilitats que absorbeixen un tipus: PS que recupera, millora que dona o efecte que queda.
ABSORB = {"voltabsorb": ("Electric", 0.25, None), "waterabsorb": ("Water", 0.25, None),
          "dryskin": ("Water", 0.25, None), "eartheater": ("Ground", 0.25, None),
          "motordrive": ("Electric", 0, {"spe": 1}), "lightningrod": ("Electric", 0, {"spa": 1}),
          "stormdrain": ("Water", 0, {"spa": 1}), "sapsipper": ("Grass", 0, {"atk": 1}),
          "flashfire": ("Fire", 0, "flashfire")}
# Habilitats del defensor que un Mold Breaker ignora (les que surten en aquest mòdul).
BREAKABLE = {*ABSORB, *STATUS_IMMUNE, "goodasgold", "magicbounce", "bulletproof", "soundproof", "overcoat",
             "clearbody", "whitesmoke", "hypercutter", "bigpecks", "keeneye", "mirrorarmor", "contrary",
             "flowerveil", "leafguard", "aromaveil", "oblivious", "owntempo", "innerfocus", "shielddust",
             "sturdy", "suctioncups", "guarddog", "armortail", "queenlymajesty", "dazzling", "sandveil",
             "snowcloak", "tangledfeet", "battlearmor", "shellarmor", "levitate", "stickyhold", "unaware", "damp"}
CONTACT_STATUS = {"flamebody": "brn", "static": "par", "poisonpoint": "psn"}
ONE_TURN = ("flinch", "roost", "endure", "encorat", "helpinghand", "beakblast", "pujat", "acabat_entrar")
SAND_IMMUNE = ("sandforce", "sandrush", "sandveil", "overcoat")
DELAYED = ("futuresight", "doomdesire")


# ------------------------------------------------------------------ què se sap de cada Pokémon
def _likely_ability(species: str, known: str) -> str:
    return _guess_ability(species, known, perfil.version if _perfil() else None, rival.version)


@lru_cache(maxsize=None)
def _guess_ability(species: str, known: str, profile: int | None, usage: int = 0) -> str:
    """profile: la versió del perfil que es fa servir (None: la taula d'ús, amb la versió usage)."""
    possible = [to_id(a) for a in (_entry(species) or {}).get("abilities", [])]
    if known and (known in possible or not possible):
        return known
    if len(possible) == 1:
        return possible[0]
    if known:                              # la que tenia abans de megaevolucionar
        return ""
    weights = (perfil.ability_weights(species) if profile is not None else None) \
        or rival.ability_weights(species) or {a: 1.0 for a in possible}
    total = sum(weights.get(a, 0.0) for a in possible)
    best = max(possible, key=lambda a: weights.get(a, 0.0), default="")
    return best if total > 0 and weights.get(best, 0.0) / total >= 0.5 else ""


def ability(m: Mon | None) -> str:
    """Habilitat del Pokémon: la que se sap o la que té el 50% de les vegades o més."""
    return "" if m is None else _likely_ability(m.species, to_id(m.ability) if m.ability else "")


def item(m: Mon) -> str:
    return "" if m.item_lost or not m.item else to_id(m.item)


def types_of(st: Battle, key: str) -> list[str]:
    """Tipus de l'actiu ara mateix (Protean, Soak, Roost... els canvien)."""
    side = st.sides[key]
    types = [t for t in side.tipus if t != "???"] if side.tipus else _types(side.active.forma or side.active.species)
    if "roost" in side.volatiles:
        types = [t for t in types if t != "Flying"] or ["Normal"]
    return types


def grounded(st: Battle, key: str) -> bool:
    side = st.sides[key]
    it = item(side.active)
    if it == "ironball" or "gravity" in st.pseudo or side.volatiles & {"smackdown", "ingrain"}:
        return True
    return not ("Flying" in types_of(st, key) or it == "airballoon" or "magnetrise" in side.volatiles
                or ability(side.active) in ("levitate", "eelevate"))


def weather_of(st: Battle) -> str:
    if any(ability(s.active) in ("cloudnine", "airlock") for s in st.sides.values()
           if s.active and not s.active.fainted):
        return ""
    return st.weather


def move_type(st: Battle, key: str, mv: dict, move_id: str | None) -> str:
    """Tipus amb què surt el moviment de 'key' (Weather Ball, Raging Bull, Pixilate, Liquid Voice...)."""
    ab = ability(st.sides[key].active)
    if move_id and (move_id in ("weatherball", "terrainpulse", "ragingbull") or ab == "liquidvoice"
                    or (ab in ATE_ABILITIES and mv["type"] == "Normal")):
        return move_type_of(view(st, key, st.sides[key].active), mv, move_id, _weather(st))
    return mv["type"]


@lru_cache(maxsize=None)
def _usual_hp(species: str) -> int:
    base = (_entry(species) or {}).get("baseStats", {}).get("hp", 80)
    return dex.stat_value(base, SP_ASSUMED["hp"], "hp")


def _max_hp(st: Battle, key: str) -> int:
    """PS màxims de l'actiu: els exactes, si se saben, o els que se suposen al rival."""
    side = st.sides[key]
    exact = getattr(side, "stats", {}).get(side.active.species)
    return exact["hp"] if exact else _usual_hp(side.active.species)


def _points(st: Battle, key: str, frac: float) -> float:
    """frac dels PS màxims, en punts sencers arrodonits avall, com fa el motor."""
    hp = _max_hp(st, key)
    return max(1, int(frac * hp + 1e-6)) / hp


def _half(st: Battle, key: str, hp: float = 1.0) -> float:
    """La meitat de hp, arrodonida avall a punts sencers si se saben els PS màxims: amb un nombre
    senar, Belly Drum o Super Fang deixen una mica més de la meitat i la Sitrus Berry no salta."""
    side = st.sides[key]
    exact = getattr(side, "stats", {}).get(side.active.species)
    return int(round(hp * exact["hp"]) // 2) / exact["hp"] if exact else hp / 2


# ------------------------------------------------------------------ branques
def _split(st: Battle, p: float, effect) -> list[tuple[float, Battle]]:
    """Branques amb i sense un efecte de probabilitat p (effect modifica l'estat que rep)."""
    if p <= MIN_P:
        return [(1.0, st)]
    if p >= 1 - MIN_P:
        effect(st)
        return [(1.0, st)]
    other = clone(st)
    effect(other)
    return [(p, other), (1 - p, st)]


def _then(branches, fn) -> list[tuple[float, Battle]]:
    return [(p * q, nb) for p, st in branches for q, nb in fn(st)]


# ------------------------------------------------------------------ PS, estats i millores
def _check(st: Battle, key: str) -> None:
    """Després de perdre PS: si ha caigut; si no, Sitrus Berry i similars."""
    m = st.sides[key].active
    if m.hp <= 1e-9:
        m.hp, m.fainted, m.status, m.passats = 0.0, True, "", 0
        return
    if m.hp <= 0.5 and item(m) in ("sitrusberry", "oranberry"):
        foe = st.sides[_other(key)].active
        if ability(foe) == "unnerve" and not foe.fainted:
            return
        _heal(st, key, 0.25 if item(m) == "sitrusberry" else 10 / _max_hp(st, key))
        _use_item(st, key)


def _use_item(st: Battle, key: str) -> None:
    side = st.sides[key]
    berry = item(side.active).endswith("berry")
    side.active.item_lost = True
    if ability(side.active) == "unburden":
        side.volatiles.add("unburden")
    if berry and ability(side.active) == "cheekpouch":
        _heal(st, key, 1 / 3)


def _lose(st: Battle, key: str, frac: float, direct: bool = False) -> None:
    """PS que perd l'actiu sense que sigui un cop (Magic Guard ho evita, si no és directe)."""
    m = st.sides[key].active
    if m is None or m.fainted or frac <= 0 or (not direct and ability(m) == "magicguard"):
        return
    m.hp -= _points(st, key, frac)
    _check(st, key)


def _heal(st: Battle, key: str, frac: float) -> None:
    side = st.sides[key]
    if side.active is not None and not side.active.fainted and frac > 0 and "healblock" not in side.volatiles:
        side.active.hp = min(1.0, side.active.hp + _points(st, key, frac))


def _boost(st: Battle, key: str, boosts: dict, by_foe: bool = False, breaks: bool = False) -> bool:
    """Canvia les millores de l'actiu de 'key'. by_foe: ho fa el rival (Clear Body ho pot evitar
    i Defiant hi respon). Retorna si n'ha canviat alguna."""
    side = st.sides[key]
    m = side.active
    if m is None or m.fainted or not boosts:
        return False
    ab = ability(m)
    if breaks and ab in BREAKABLE:
        ab = ""
    changes = {s: -n for s, n in boosts.items()} if ab == "contrary" else dict(boosts)
    if by_foe:
        blocked = {s: n for s, n in changes.items() if n < 0 and (
            ab in ("clearbody", "whitesmoke", "fullmetalbody", "mirrorarmor") or (ab == "hypercutter" and s == "atk")
            or (ab == "bigpecks" and s == "def") or (ab in ("keeneye", "illuminate") and s == "accuracy")
            or (ab == "flowerveil" and "Grass" in types_of(st, key)) or "mist" in side.conditions)}
        changes = {s: n for s, n in changes.items() if s not in blocked}
        if blocked and ab == "mirrorarmor":
            _boost(st, _other(key), blocked)
    changed, lowered = False, 0
    for s, n in changes.items():
        old = side.boosts.get(s, 0)
        side.boosts[s] = max(-6, min(6, old + n))
        changed = changed or side.boosts[s] != old
        lowered += side.boosts[s] < old
        if side.boosts[s] > old:
            side.volatiles.add("pujat")
    if lowered and by_foe and ab in ("defiant", "competitive"):      # +2 per cada estadística que baixa
        stat = "atk" if ab == "defiant" else "spa"
        side.boosts[stat] = min(6, side.boosts[stat] + 2 * lowered)
    if lowered and item(m) == "whiteherb":
        side.boosts = {s: max(0, n) for s, n in side.boosts.items()}
        _use_item(st, key)
    return changed


def _can_have_status(st: Battle, key: str, status: str, by: str | None, breaks: bool, move_id: str) -> bool:
    side = st.sides[key]
    m = side.active
    if m is None or m.fainted or m.status:
        return False
    types = set(types_of(st, key))
    corrosive = by is not None and ability(st.sides[by].active) == "corrosion"
    if (status == "brn" and "Fire" in types) or (status == "par" and "Electric" in types) \
            or (status == "frz" and ("Ice" in types or weather_of(st) == SUN)) \
            or (status in ("psn", "tox") and types & {"Poison", "Steel"} and not corrosive):
        return False
    ab = ability(m)
    if not (breaks and ab in BREAKABLE):
        if status in STATUS_IMMUNE.get(ab, ()) or (ab == "leafguard" and weather_of(st) == SUN) \
                or (ab == "flowerveil" and "Grass" in types and by is not None):
            return False
    if grounded(st, key) and (st.terrain == "mistyterrain" or (st.terrain == "electricterrain" and status == "slp")):
        return False
    return not (by is not None and side.conditions.get("safeguard") and ability(st.sides[by].active) != "infiltrator")


def _set_status(st: Battle, key: str, status: str, by: str | None = None, breaks: bool = False,
                move_id: str = "") -> bool:
    if not _can_have_status(st, key, status, by, breaks, move_id):
        return False
    m = st.sides[key].active
    m.status, m.passats, m.descans = status, 0, move_id == "rest"
    if by is not None and ability(m) == "synchronize" and status in ("brn", "par", "psn", "tox"):
        _set_status(st, by, status)
    _cure_berry(st, key)
    return True


def _cure_berry(st: Battle, key: str) -> None:
    m = st.sides[key].active
    if m.status and m.status in STATUS_BERRIES.get(item(m), ()):
        m.status, m.passats = "", 0
        _use_item(st, key)


def _add_volatile(st: Battle, key: str, vol: str, by: str, breaks: bool = False, move_id: str = "") -> bool:
    """Posa un efecte temporal a l'actiu de 'key'. Retorna si s'ha pogut."""
    side = st.sides[key]
    m = side.active
    if m is None or m.fainted:
        return False
    ab = ability(m)
    if breaks and ab in BREAKABLE:
        ab = ""
    safe = side.conditions.get("safeguard") and by != key
    if vol == "flinch":
        if ab != "innerfocus":
            side.volatiles.add("flinch")
        return True
    if vol in side.volatiles:
        return False
    if vol == "confusion" and (ab == "owntempo" or safe or (st.terrain == "mistyterrain" and grounded(st, key))):
        return False
    if vol in ("taunt", "encore", "disable") and (ab == "aromaveil" or (vol == "taunt" and ab == "oblivious")):
        return False
    if vol == "yawn" and (m.status or safe or not _can_have_status(st, key, "slp", None, breaks, "yawn")):
        return False
    if vol == "leechseed" and "Grass" in types_of(st, key):
        return False
    if vol in ("encore", "disable"):
        mv = dex.move(side.last_move) if side.last_move else None
        if mv is None or (vol == "encore" and "failencore" in (mv["flags"] or [])):
            return False
        if vol == "encore":
            side.encore_move = side.last_move
        else:
            side.disable_move = side.last_move
    if item(m) == "mentalherb" and vol in ("taunt", "encore", "disable"):
        _use_item(st, key)
        return True
    side.volatiles.add(vol)
    late = 0 if side.pendent else 1            # si el rival ja s'ha mogut, dura un torn més
    turns = {"encore": 3 + late, "taunt": 3 + late, "disable": 4 + late, "yawn": 2, "throatchop": 2,
             "healblock": 2, "partiallytrapped": 5, "charge": 0}.get(vol, 0)
    if turns:
        side.durades[vol] = turns
    if vol == "confusion":
        side.confusio = 0
        if item(m) in ("persimberry", "lumberry"):
            side.volatiles.discard("confusion")
            _use_item(st, key)
    return True


# ------------------------------------------------------------------ canvis
def _set_weather(st: Battle, weather: str, by: Mon | None = None) -> None:
    if weather and st.weather != weather:
        st.weather = weather
        rocks = {SUN: "heatrock", RAIN: "damprock", SAND: "smoothrock", SNOW: "icyrock"}
        st.durades["clima"] = 8 if by is not None and item(by) == rocks.get(weather) else 5


def _set_terrain(st: Battle, terrain: str, by: Mon | None = None) -> None:
    if st.terrain == terrain:
        return
    st.terrain = terrain
    if terrain:
        st.durades["terreny"] = 8 if by is not None and item(by) == "terrainextender" else 5
        for key in st.sides:
            _seed(st, key)
    else:
        st.durades.pop("terreny", None)


def _seed(st: Battle, key: str) -> None:
    m = st.sides[key].active
    if m is not None and not m.fainted and st.terrain and TERRAIN_SEEDS.get(item(m), ("",))[0] == st.terrain:
        _boost(st, key, {TERRAIN_SEEDS[item(m)][1]: 1})
        _use_item(st, key)


def _leave(st: Battle, key: str) -> None:
    m = st.sides[key].active
    if m is None or m.fainted:
        return
    ab = ability(m)
    if ab == "regenerator":
        m.hp = min(1.0, m.hp + 1 / 3)
    elif ab == "naturalcure":
        m.status, m.passats = "", 0
    elif ab == "zerotohero" and m.species == "Palafin":
        m.species = "Palafin-Hero"
    if m.status == "tox":
        m.passats = 0
    m.forma = ""


def enter(st: Battle, key: str, target: Mon, passed: tuple | None = None) -> None:
    """Surt l'actiu de 'key' i entra target (de st): trampes d'entrada i efectes pendents. Les
    habilitats d'entrada, amb entry_ability, quan ja han entrat tots."""
    _leave(st, key)
    side = st.sides[key]
    if any(target is r for r in getattr(side, "reserve", [])):
        side.reserve = [r for r in side.reserve if r is not target]
        side.mons.append(target)
    side.active = target
    side.boosts = dict.fromkeys(STATS, 0)
    side.volatiles = {"acabat_entrar"}
    side.durades = {k: v for k, v in side.durades.items() if k in side.conditions}
    side.moves_this_entry, side.last_move, side.tipus = [], "", ()
    side.encore_move = side.disable_move = side.carrega = side.fixat = ""
    side.perish = side.confusio = side.repeticions = 0
    side.pendent = False
    if target.status == "tox":
        target.passats = 0
    if passed is not None:                     # Baton Pass i Shed Tail
        side.boosts, side.volatiles = dict(passed[0]), set(passed[1]) | {"acabat_entrar"}
    if side.cura and (target.hp < 1 or target.status):         # Healing Wish, abans de les trampes
        target.hp, target.status, target.passats, side.cura = 1.0, "", 0, False
    ab = ability(target)
    if ab == "slowstart":
        side.volatiles.add("slowstart")
        side.durades["slowstart"] = 5
    types, ground = _types(target.species), grounded(st, key)
    if side.conditions.get("stealthrock"):
        _lose(st, key, (dex.type_effectiveness("Rock", types) if types else 1.0) / 8)
    layers = side.conditions.get("spikes", 0)
    if layers and ground and not target.fainted:
        _lose(st, key, {1: 1 / 8, 2: 1 / 6, 3: 1 / 4}[min(layers, 3)])
    if target.fainted:
        return
    if side.conditions.get("toxicspikes") and ground:
        if "Poison" in types:
            side.conditions.pop("toxicspikes")
        else:
            _set_status(st, key, "tox" if side.conditions["toxicspikes"] >= 2 else "psn")
    if side.conditions.get("stickyweb") and ground:
        _boost(st, key, {"spe": -1}, by_foe=True)
    _seed(st, key)


def entry_ability(st: Battle, key: str) -> None:
    """L'habilitat que s'activa en entrar al camp o en megaevolucionar."""
    side, opp = st.sides[key], st.sides[_other(key)]
    me, foe = side.active, opp.active
    if me is None or me.fainted:
        return
    ab = ability(me)
    if ab == "trace" and foe is not None and not foe.fainted:       # la copia: aquí compten les d'entrada
        ab = ability(foe)
    if ab in WEATHER_ABILITIES:
        _set_weather(st, WEATHER_ABILITIES[ab], me)
    elif ab in TERRAIN_ABILITIES:
        _set_terrain(st, TERRAIN_ABILITIES[ab], me)
    elif ab == "screencleaner":
        for s in (side, opp):
            for c in ("reflect", "lightscreen", "auroraveil"):
                s.conditions.pop(c, None)
    if foe is None or foe.fainted:
        return
    if ab == "intimidate" and "substitute" not in opp.volatiles:
        foe_ab = ability(foe)
        if foe_ab == "guarddog":
            _boost(st, _other(key), {"atk": 1})
        elif foe_ab not in INTIMIDATE_IMMUNE or foe_ab == "mirrorarmor":
            _boost(st, _other(key), {"atk": -1}, by_foe=True)
            if foe_ab == "rattled":
                _boost(st, _other(key), {"spe": 1})
    elif ab == "download":
        fv = view(st, _other(key), foe)
        d, s = (fv.stats[x] * boost_mult(fv.boosts.get(x, 0)) for x in ("def", "spd"))
        _boost(st, key, {"spa" if d >= s else "atk": 1})
    elif ab == "supersweetsyrup" and not me.moves:
        _boost(st, _other(key), {"evasion": -1}, by_foe=True)


def _bench(st: Battle, key: str) -> list[Mon]:
    side = st.sides[key]
    return [m for m in side.mons + getattr(side, "reserve", []) if not m.fainted and m is not side.active]


def unseen(st: Battle, key: str) -> Mon | None:
    """Un Pokémon del rival que encara no s'ha vist, si en queda algun: de la vista prèvia, el de
    més estadístiques dels que no han sortit."""
    side = st.sides[key]
    if side.teamsize <= len(side.mons) + len(getattr(side, "reserve", [])):
        return None
    seen = {to_id(m.species.split("-Mega")[0]) for m in side.mons}
    pool = [p.rstrip("-*") for p in side.preview if to_id(p.rstrip("-*").split("-Mega")[0]) not in seen]
    pool.sort(key=lambda p: -_bst(p))
    name = pool[0] if pool else ""
    return Mon(species=name, preview_species=name)


def best_switch(st: Battle, key: str, options: list[Mon]) -> Mon:
    """El Pokémon del banc amb millor enfrontament (dany que fa − dany que rep) contra l'actiu
    del rival: el que se suposa que tria qui ha de canviar."""
    foe = st.sides[_other(key)].active
    if len(options) == 1:
        return options[0]
    if foe is None or foe.fainted:
        return max(options, key=lambda m: m.hp)
    fv = view(st, _other(key), foe)

    def score(m):
        mv_ = view(st, key, m)
        return best_damage(mv_, fv)[0] - best_damage(fv, mv_)[0]
    return max(options, key=score)


def _pivot(st: Battle, key: str, passed: tuple | None = None) -> None:
    """U-turn i similars: qui l'ha fet canvia pel Pokémon conegut del banc que va millor."""
    options = _bench(st, key)
    if not options:
        guess = unseen(st, key)
        if guess is None:
            return
        options = [guess]
        st.sides[key].mons.append(guess)
    come_in(st, key, best_switch(st, key, options), passed)


# Qui fa entrar un Pokémon tria el que més li convé, i amb quin és ho diu el model de victòria, no
# una regla. Amb Battle.tries (una tupla; None: es fa servir la regla), el torn segueix amb cada
# opció per separat i cada estat final porta el camí de tries que hi ha dut: (node, qui tria, opció,
# si ja sap què ha fet l'altre). simulador.settle es queda amb la millor de cada node.
_NODES = itertools.count()


def _fork(st: Battle, key: str, known: bool, passed: tuple | None = None) -> list[Battle]:
    """Un estat per a cada Pokémon del banc que 'key' pot fer entrar."""
    node, out = next(_NODES), []
    for i in range(len(_bench(st, key))):
        ns = clone(st)
        ns.tries = st.tries + ((node, key, i, known),)
        come_in(ns, key, _bench(ns, key)[i], passed)
        out.append(ns)
    return out


def _pivot_branches(st: Battle, key: str, passed: tuple | None = None) -> list[tuple[float, Battle]]:
    """_pivot, amb una branca per a cada tria. Si l'altre encara s'ha de moure, es tria a cegues."""
    if st.tries is None or len(_bench(st, key)) < 2:
        _pivot(st, key, passed)
        return [(1.0, st)]
    return [(1.0, ns) for ns in _fork(st, key, not st.sides[_other(key)].pendent, passed)]


def _replacements(st: Battle) -> list[Battle]:
    """replace_fainted, amb un estat per a cada tria (si han caigut tots dos, amb la regla)."""
    down = [k for k, s in st.sides.items() if s.active is None or s.active.fainted]
    if st.tries is None or len(down) != 1 or len(_bench(st, down[0])) < 2:
        replace_fainted(st)
        return [st]
    return _fork(st, down[0], known=True)


def come_in(st: Battle, key: str, target: Mon, passed: tuple | None = None) -> None:
    """Entra target amb tot el que hi va lligat. Emergency Exit també salta amb les trampes."""
    before = target.hp
    enter(st, key, target, passed)
    entry_ability(st, key)
    if st.sides[key].active is target:
        _exits(st, key, before)


def _can_leave(st: Battle, key: str) -> bool:
    return bool(_bench(st, key)) or unseen(st, key) is not None


def _exits(st: Battle, key: str, before: float) -> bool:
    """Emergency Exit i Wimp Out: si l'actiu ha baixat de la meitat dels PS, canvia. Diu si ho fa."""
    m = st.sides[key].active
    if m.fainted or not (before > 0.5 >= m.hp) or ability(m) not in ("emergencyexit", "wimpout") \
            or not _can_leave(st, key):
        return False
    _pivot(st, key)
    return True


def _force_out(st: Battle, key: str) -> list[tuple[float, Battle]]:
    """Dragon Tail, Roar, Red Card: entra un Pokémon del banc a l'atzar."""
    side = st.sides[key]
    if side.active.fainted or "ingrain" in side.volatiles or ability(side.active) in ("suctioncups", "guarddog"):
        return [(1.0, st)]
    options = _bench(st, key)
    guess = unseen(st, key)
    n = len(options) + (1 if guess is not None else 0)
    if n == 0:
        return [(1.0, st)]
    out = []
    for i in range(n):
        nb = clone(st) if i < n - 1 else st
        if i < len(options):
            target = _bench(nb, key)[i]
        else:
            target = guess
            nb.sides[key].mons.append(guess)
        come_in(nb, key, target)
        out.append((1 / n, nb))
    return out


# ------------------------------------------------------------------ poder-se moure
def _confusion_damage(st: Battle, key: str) -> float:
    v = view(st, key, st.sides[key].active)
    a = v.stats["atk"] * boost_mult(v.boosts.get("atk", 0))
    d = v.stats["def"] * boost_mult(v.boosts.get("def", 0))
    return (int(int(22 * 40 * a / d) / 50) + 2) * RANDOM_ROLL_MEAN / v.max_hp


def can_act(st: Battle, key: str, mv: dict, move_id: str | None) -> tuple[list, tuple | None]:
    """(branques en què perd el torn, (probabilitat, estat) de la branca en què es mou)."""
    side = st.sides[key]
    m = side.active
    lost: list = []
    p = 1.0
    if "mustrecharge" in side.volatiles:
        side.volatiles.discard("mustrecharge")
        return [(1.0, st)], None

    def stop(q: float, effect=None):
        """Amb probabilitat q perd el torn (effect hi modifica l'estat)."""
        nonlocal p, st, side, m
        if q <= 0:
            return False
        other = st if q >= 1 else clone(st)
        if effect is not None:
            effect(other)
        lost.append((p * q, other))
        p *= 1 - q
        return q >= 1

    def slept(s):
        s.sides[key].active.passats += 1

    if m.status == "slp" and not mv.get("sleepUsable"):
        n = m.passats * (2 if ability(m) == "earlybird" else 1)
        if stop((1.0 if n < 2 else 0.0) if m.descans else {0: 1.0, 1: 2 / 3}.get(n, 0.0), slept):
            return lost, None
        m.status, m.passats, m.descans = "", 0, False
    if m.status == "frz":
        if "defrost" not in (mv.get("flags") or []) and stop(0.75 if m.passats < 2 else 0.0, slept):
            return lost, None
        m.status, m.passats = "", 0
    if "flinch" in side.volatiles:
        if ability(m) == "steadfast":
            _boost(st, key, {"spe": 1})
        stop(1.0)
        return lost, None
    flags = mv.get("flags") or []
    if ("disable" in side.volatiles and move_id == side.disable_move) \
            or ("taunt" in side.volatiles and mv["category"] == "Status") \
            or ("throatchop" in side.volatiles and "sound" in flags) \
            or ("healblock" in side.volatiles and "heal" in flags):
        stop(1.0)
        return lost, None
    if "confusion" in side.volatiles:
        side.confusio += 1
        ends = {1: 0.0, 2: 1 / 4, 3: 1 / 3, 4: 1 / 2}.get(side.confusio, 1.0)
        hurt = _confusion_damage(st, key)
        stop((1 - ends) * 0.33, lambda s: _lose(s, key, hurt, direct=True))
        if ends >= 1:
            side.volatiles.discard("confusion")
    if m.status == "par":
        stop(1 / 8)
    return lost, (p, st)


# ------------------------------------------------------------------ moviments
def priority(st: Battle, key: str, mv: dict, move_id: str | None) -> float:
    me = st.sides[key].active
    ab, prio = ability(me), mv["priority"]
    if ab == "prankster" and mv["category"] == "Status":
        prio += 1
    elif ab == "galewings" and mv["type"] == "Flying" and me.hp >= 1:
        prio += 1
    elif ab == "triage" and "heal" in (mv.get("flags") or []):
        prio += 3
    if move_id == "grassyglide" and st.terrain == "grassyterrain" and grounded(st, key):
        prio += 1
    if ab == "stall":
        prio -= 0.1
    return prio


def speed(st: Battle, key: str) -> float:
    """Velocitat efectiva de l'actiu (la que se sap o la mediana), negativa amb Trick Room."""
    v = _view_now(st, key)
    s = v.speed(_weather(st) if weather_of(st) else {})
    return -s if "trickroom" in st.pseudo else s


def _view_now(st: Battle, key: str):
    side = st.sides[key]
    v = view(st, key, side.active)
    v.tailwind = bool(side.conditions.get("tailwind"))
    return v


def _speed_options(st: Battle, key: str) -> tuple:
    """Velocitats efectives que pot tenir l'actiu, amb la probabilitat de cadascuna."""
    return _view_now(st, key).speed_options(_weather(st) if weather_of(st) else {})


def _accuracy(st: Battle, key: str, mv: dict, move_id: str | None, breaks: bool) -> float:
    opp = _other(key)
    me, foe = st.sides[key].active, st.sides[opp].active
    ab, foe_ab = ability(me), ability(foe)
    if breaks and foe_ab in BREAKABLE:
        foe_ab = ""
    weather = weather_of(st)
    if mv.get("alwaysHits") or "noguard" in (ab, foe_ab) or "glaiverush" in st.sides[opp].volatiles \
            or (move_id == "toxic" and "Poison" in types_of(st, key)) \
            or (weather == RAIN and move_id in ("thunder", "hurricane", "bleakwindstorm", "wildboltstorm",
                                                "sandsearstorm")) \
            or (weather == SNOW and move_id == "blizzard"):
        return 1.0
    if move_id in OHKO_MOVES:
        return 0.2 if move_id == "sheercold" and "Ice" not in types_of(st, key) else 0.3
    acc = mv["accuracy"] / 100
    if weather == SUN and move_id in ("thunder", "hurricane"):
        acc = 0.5
    up = st.sides[key].boosts.get("accuracy", 0) if foe_ab != "unaware" else 0
    evasion = st.sides[opp].boosts.get("evasion", 0)
    if mv.get("ignoreDefensive") or ab in ("unaware", "keeneye", "illuminate"):
        evasion = 0
    stage = max(-6, min(6, up - evasion))
    acc *= (3 + stage) / 3 if stage >= 0 else 3 / (3 - stage)
    acc *= 1.3 if ab == "compoundeyes" else 0.8 if ab == "hustle" and mv["category"] == "Physical" else 1.0
    if (foe_ab == "snowcloak" and weather == SNOW) or (foe_ab == "sandveil" and weather == SAND):
        acc *= 0.8
    if foe_ab == "tangledfeet" and "confusion" in st.sides[opp].volatiles:
        acc *= 0.5
    acc *= 1.1 if item(me) == "widelens" else 1.2 if item(me) == "zoomlens" and not st.sides[opp].pendent else 1.0
    acc *= 0.9 if item(foe) == "brightpowder" else 1.0
    return min(1.0, acc)


def _fails(st: Battle, key: str, mv: dict, move_id: str, opp_act: Action | None, first: bool,
           first_action: bool) -> bool:
    """Si el moviment falla abans de res perquè no se'n compleix la condició."""
    side, foe_side = st.sides[key], st.sides[_other(key)]
    me, foe = side.active, foe_side.active
    if move_id in FIRST_TURN_MOVES:
        return not first_action
    if move_id in SUCKER_MOVES:
        return not (foe_side.pendent and _attacks_later(st, _other(key), opp_act, first))
    if move_id == "poltergeist":
        return foe is None or foe.item_lost
    if move_id == "steelroller":
        return not st.terrain
    if move_id == "auroraveil":
        return weather_of(st) != SNOW
    if move_id in ("doubleshock", "burnup"):
        return ("Electric" if move_id == "doubleshock" else "Fire") not in types_of(st, key)
    if move_id == "dreameater":
        return foe is None or foe.status != "slp"
    if move_id == "focuspunch":
        return bool(side.rebut[0])
    if move_id == "fling":
        return me.item_lost or not me.item
    if move_id == "snore" or move_id == "sleeptalk":
        return me.status != "slp"
    if mv.get("selfdestruct") == "always":
        return any(ability(s.active) == "damp" for s in st.sides.values() if s.active and not s.active.fainted)
    return False


def use_move(st: Battle, key: str, act: Action, opp_act: Action | None, first: bool) -> list[tuple[float, Battle]]:
    """Fa el moviment de 'key'. Branques (probabilitat, estat)."""
    side = st.sides[key]
    if side.active is None or side.active.fainted or not side.pendent:
        return [(1.0, st)]
    side.pendent = False
    if "encorat" in side.volatiles and act.kind == "move":     # Encore abans que es mogués: el repeteix
        act = Action("move", side.encore_move)
    mv, move_id = _move_data(st, key, act)
    if mv is None:
        return [(1.0, st)]
    lost, acting = can_act(st, key, mv, move_id)
    for _, nb in lost:
        s = nb.sides[key]
        s.repeticions, s.carrega, s.fixat = 0, "", ""
    if acting is None:
        return lost
    p, st = acting
    return lost + [(p * q, nb) for q, nb in _perform(st, key, act, mv, move_id or "", opp_act, first)]


def _perform(st: Battle, key: str, act: Action, mv: dict, move_id: str, opp_act: Action | None,
             first: bool) -> list[tuple[float, Battle]]:
    side, me = st.sides[key], st.sides[key].active
    repeated = side.last_move == move_id
    first_action = not side.moves_this_entry
    side.last_move = move_id
    side.moves_this_entry = list(side.moves_this_entry) + [move_id or act.what]
    bond = "destinybond" in side.volatiles
    side.volatiles -= {"destinybond", "glaiverush"}
    if bond and move_id == "destinybond":
        return [(1.0, st)]
    if move_id and _fails(st, key, mv, move_id, opp_act, first, first_action):
        side.repeticions, side.fixat = 0, ""
        return [(1.0, st)]
    flags = mv.get("flags") or []
    ab = ability(me)
    if move_id in PROTECT_MOVES:
        chance = 1 / 3 ** side.repeticions

        def shield(s):
            s.sides[key].repeticions += 1
            s.sides[key].escut = move_id
            if move_id == "endure":
                s.sides[key].volatiles.add("endure")
            if ability(s.sides[key].active) == "stancechange":
                s.sides[key].active.forma = ""

        out = _split(st, chance if first else 0.0, shield)
        for _, nb in out:
            if nb.sides[key].escut != move_id:
                nb.sides[key].repeticions = 0
        return out
    side.repeticions = 0

    if "charge" in flags:                      # moviments de dos torns
        if side.carrega == move_id:
            side.carrega = ""
            side.volatiles.discard("invulnerable")
        else:
            boost = {"electroshot": {"spa": 1}, "meteorbeam": {"spa": 1}, "skullbash": {"def": 1}}.get(move_id)
            _boost(st, key, boost or {})
            sunny = weather_of(st) == SUN or ab == "megasol"
            now = (move_id in ("solarbeam", "solarblade") and sunny) or (
                move_id == "electroshot" and weather_of(st) == RAIN)
            if not now and item(me) == "powerherb":
                _use_item(st, key)
                now = True
            if not now:
                side.carrega = move_id
                if move_id in ("phantomforce", "shadowforce", "fly", "dig", "dive", "bounce", "skydrop"):
                    side.volatiles.add("invulnerable")
                return [(1.0, st)]
    if ab in ("protean", "libero") and "protean" not in side.volatiles and act.kind == "move":
        new_type = move_type(st, key, mv, move_id)
        if types_of(st, key) != [new_type]:
            side.tipus = (new_type,)
            side.volatiles.add("protean")
    if ab == "stancechange" and mv["category"] != "Status" and me.species.startswith("Aegislash"):
        me.forma = "Aegislash-Blade"

    on_foe = mv["target"] not in NOT_FOE_TARGETS and not (move_id == "curse" and "Ghost" not in types_of(st, key))
    out = _on_foe(st, key, act, mv, move_id, first, repeated) if on_foe else _on_self(st, key, mv, move_id)
    for _, nb in out:                          # el que passa sempre, encerti o no
        if mv.get("selfdestruct") == "always":
            m = _actor(nb, key, me)
            m.hp, m.fainted, m.status = 0.0, True, ""
    return out


def _actor(st: Battle, key: str, me: Mon) -> Mon:
    """El Pokémon que ha fet el moviment, en una branca (pot haver canviat)."""
    a = st.sides[key].active
    if a.preview_species == me.preview_species:
        return a
    return next((m for m in st.sides[key].mons if m.preview_species == me.preview_species), a)


def _blocked(st: Battle, key: str, mv: dict, move_id: str, breaks: bool, prio: float) -> bool:
    """Si una habilitat, un camp o un tipus del rival para el moviment (i què hi guanya)."""
    opp = _other(key)
    foe_side = st.sides[opp]
    foe = foe_side.active
    flags = mv.get("flags") or []
    ab = ability(foe)
    if breaks and ab in BREAKABLE:
        ab = ""
    types = types_of(st, opp)
    if prio > 0.1 and ((st.terrain == "psychicterrain" and grounded(st, opp))
                       or ab in ("armortail", "queenlymajesty", "dazzling")):
        return True
    status = mv["category"] == "Status"
    if status and (ab == "goodasgold" or (ability(st.sides[key].active) == "prankster" and "Dark" in types)):
        return True
    if "powder" in flags and ("Grass" in types or ab == "overcoat"):
        return True
    if (ab == "bulletproof" and "bullet" in flags) or (ab == "soundproof" and "sound" in flags):
        return True
    if ab in ABSORB and (not status or move_id == "thunderwave") \
            and ABSORB[ab][0] == move_type(st, key, mv, move_id):
        heal, bonus = ABSORB[ab][1], ABSORB[ab][2]
        if heal:
            _heal(st, opp, heal)
        elif isinstance(bonus, dict):
            _boost(st, opp, bonus)
        else:
            foe_side.volatiles.add(bonus)
        return True
    if move_id == "thunderwave" and "Ground" in types:
        return True
    if move_id in ("roar", "whirlwind") and ab in ("suctioncups", "guarddog"):
        return True
    return False


def _on_foe(st: Battle, key: str, act: Action, mv: dict, move_id: str, first: bool,
            repeated: bool) -> list[tuple[float, Battle]]:
    """Moviments contra el rival: el que els pot parar, la precisió i el que fan."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    flags = mv.get("flags") or []
    status = mv["category"] == "Status"
    if foe is None or foe.fainted:
        side.fixat = ""
        return [(1.0, st)]
    breaks = ability(me) in MOLD_BREAKERS or bool(mv.get("ignoreAbility"))
    if move_id in DELAYED:
        if not foe_side.futur:
            d = damage_fraction(view(st, key, me), view(st, opp, foe), move_id, _weather(st))
            foe_side.futur = (3, d * view(st, opp, foe).max_hp)
        return [(1.0, st)]

    def missed(s):
        """Fallar, topar amb Protect o que no l'afecti: High Jump Kick i Steel Beam perden la
        meitat dels PS."""
        if mv.get("crash") or mv.get("halfRecoil"):
            before = s.sides[key].active.hp
            _lose(s, key, 0.5)
            _exits(s, key, before)
        s.sides[key].fixat = ""

    contact = "contact" in flags and ability(me) != "longreach"
    shield = foe_side.escut
    if shield and shield != "endure" and "protect" in flags and not mv.get("breaksProtect") \
            and not (contact and ability(me) in ("unseenfist", "piercingdrill")) \
            and not (status and shield in ("kingsshield", "silktrap", "obstruct", "burningbulwark")):
        if contact:
            if shield == "spikyshield":
                _lose(st, key, 1 / 8)
            elif shield == "banefulbunker":
                _set_status(st, key, "psn", by=opp)
            elif shield == "burningbulwark":
                _set_status(st, key, "brn", by=opp)
            elif shield in ("kingsshield", "silktrap", "obstruct"):
                _boost(st, key, {"kingsshield": {"atk": -1}, "silktrap": {"spe": -1}, "obstruct": {"def": -2}}[shield],
                       by_foe=True)
        missed(st)
        return [(1.0, st)]
    if "invulnerable" in foe_side.volatiles and "noguard" not in (ability(me), ability(foe)) \
            and not (foe_side.carrega == "dig" and move_id == "earthquake"):
        missed(st)
        return [(1.0, st)]
    if "reflectable" in flags and ability(foe) == "magicbounce" and not breaks:
        _status(st, opp, mv, move_id, False)
        return [(1.0, st)]
    prio = priority(st, key, mv, move_id)
    if _blocked(st, key, mv, move_id, breaks, prio):
        missed(st)
        return [(1.0, st)]
    if not status:
        att, dfn = view(st, key, me), view(st, opp, foe)
        if act.kind == "stab":
            immune = dex.type_effectiveness(act.what, dfn.types) == 0
        else:
            immune = damage_fraction(att, dfn, move_id, _weather(st), ctx=_context(st, key, first)) <= 0
        if immune:
            missed(st)
            return [(1.0, st)]
    acc = _accuracy(st, key, mv, move_id, breaks)
    miss: list = []
    if acc < 1:
        other = clone(st)
        missed(other)
        miss = [(1 - acc, other)]
    if status:
        if "substitute" in foe_side.volatiles and "bypasssub" not in flags and ability(me) != "infiltrator":
            hit = [(1.0, st)]
        else:
            hit = _status(st, key, mv, move_id, breaks)
    else:
        hit = _attack(st, key, act, mv, move_id, first, breaks)
    return [(acc * q, nb) for q, nb in hit] + miss


def _context(st: Battle, key: str, first: bool) -> dict:
    """El que ha passat aquest torn i canvia el dany (Avalanche, Payback, Metal Burst, Analytic)."""
    side = st.sides[key]
    return {"rebut": side.rebut[0] > 0, "mogut": not first, "dany_rebut": side.rebut}


def _crit_chance(st: Battle, key: str, mv: dict, move_id: str, breaks: bool) -> float:
    opp = _other(key)
    me, foe = st.sides[key].active, st.sides[opp].active
    foe_ab = "" if breaks and ability(foe) in BREAKABLE else ability(foe)
    if foe_ab in ("battlearmor", "shellarmor"):
        return 0.0
    if mv.get("willCrit") or (ability(me) == "merciless" and foe.status in ("psn", "tox")):
        return 1.0
    stage = (mv.get("critRatio") or 1) - 1
    stage += 2 if "focusenergy" in st.sides[key].volatiles else 0
    stage += 1 if ability(me) == "superluck" else 0
    stage += 1 if item(me) in ("scopelens", "razorclaw") else 0
    stage += 2 if item(me) == "leek" and "fetchd" in to_id(me.species) else 0
    return (1 / 24, 1 / 8, 1 / 2, 1.0)[min(stage, 3)]


def _distribution(st: Battle, key: str, act: Action, mv: dict, move_id: str, first: bool,
                  breaks: bool) -> tuple[list, list, list]:
    """Dany total possible del moviment: (valors, probabilitats, potència relativa de cada cop)."""
    opp = _other(key)
    att, dfn = view(st, key, st.sides[key].active), view(st, opp, st.sides[opp].active)
    weather, ctx = _weather(st) if weather_of(st) else {}, _context(st, key, first)
    if act.kind == "stab":
        physical = mv["category"] == "Physical"
        normal = _damage(att, dfn, act.what, HYPOTHETICAL_STAB_BP, physical, weather)
        crit = _damage(att, dfn, act.what, HYPOTHETICAL_STAB_BP, physical, weather, crit=True)
        hits = [(1.0, (1,))]
    else:
        normal = damage_fraction(att, dfn, move_id, weather, ctx=ctx, one_hit=True)
        crit = damage_fraction(att, dfn, move_id, weather, crit=True, ctx=ctx, one_hit=True)
        hits = hits_of(att, mv, move_id)
        if move_id in RISING_MOVES and normal > 0:
            each = [damage_fraction(att, dfn, move_id, weather, ctx=ctx, one_hit=True, hit=i) / normal
                    for i in (1, 2, 3)]
            hits = [(p, tuple(each[:len(w)])) for p, w in hits]
        if move_id == "ficklebeam":            # un 30% de les vegades, el doble (l'estimador en fa la mitjana)
            hits = [(0.7, (1 / 1.3,)), (0.3, (2 / 1.3,))]
        cost = _touch_cost(st, key, mv) if len(hits[-1][1]) > 1 else 0.0
        if cost > 0:                           # Triple Axel contra Rough Skin: es pot quedar a mitges
            most = max(1, math.ceil(st.sides[key].active.hp / cost - 1e-9))
            hits = [(p, w[:most]) for p, w in hits]
    if act.kind != "stab" and fixed_damage(att, dfn, move_id, ctx) is not None:
        return [_half(st, opp, dfn.hp_frac) if move_id in HALF_HP_MOVES else normal], [1.0], [(1,)]
    # El dany pot sortir més alt o més baix del previst: per l'atzar del cop i, si no se saben les
    # estadístiques d'algun dels dos, perquè pot no portar el que sol portar la seva espècie.
    factors = perfil.damage_factors((att.is_opponent + dfn.is_opponent) if _perfil() else 0)
    p_crit = _crit_chance(st, key, mv, move_id, breaks)
    # Stamina i Weak Armor canvien la Defensa a cada cop: els següents en fan menys o més.
    foe_ab = "" if breaks and ability(st.sides[opp].active) in BREAKABLE else ability(st.sides[opp].active)
    step = {"stamina": 1, "weakarmor": -1}.get(foe_ab, 0) if mv["category"] == "Physical" else 0
    stage = dfn.boosts.get("def", 0)
    vals, probs, series = [], [], []
    for p_hits, weights in hits:
        units = sum(w * (boost_mult(stage) / boost_mult(max(-6, min(6, stage + step * i))) if step else 1)
                    for i, w in enumerate(weights))
        for p_c, d in ((1 - p_crit, normal), (p_crit, crit)):
            if p_hits * p_c <= 0:
                continue
            vals.extend(d * units * factors)
            probs.extend([p_hits * p_c / len(factors)] * len(factors))
            series.extend([weights] * len(factors))
    return vals, probs, series


def _touch_cost(st: Battle, key: str, mv: dict) -> float:
    """PS que perd qui ataca cada cop que toca el rival (Rocky Helmet, Rough Skin); si no se sap què
    porta el rival, en mitjana."""
    me = st.sides[key].active
    if "contact" not in (mv.get("flags") or []) or ability(me) in ("longreach", "magicguard"):
        return 0.0
    foe = st.sides[_other(key)].active
    v = view(st, _other(key), foe)
    return _item_p(foe, v, "rockyhelmet", "Rocky Helmet") / 6 + (v.chance("roughskin") + v.chance("ironbarbs")) / 8


def _hits_needed(hp: float, val: float, weights: tuple) -> int:
    """Quants cops calen perquè el rival, amb hp, caigui, si entre tots fan val."""
    done, total = 0.0, sum(weights)
    for i, w in enumerate(weights, 1):
        done += val * w / total
        if done >= hp - 1e-9:
            return i
    return len(weights)


def _attack(st: Battle, key: str, act: Action, mv: dict, move_id: str, first: bool,
            breaks: bool) -> list[tuple[float, Battle]]:
    """Un atac que encerta: el dany, amb una branca per al KO i una per a la resta."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    if move_id == "shellsidearm":              # surt com a físic, i toca, si així fa més mal
        att, dfn = view(st, key, me), view(st, opp, foe)
        as_physical, as_special = (_damage(att, dfn, mv["type"], mv["basePower"], ph, _weather(st))
                                   for ph in (True, False))
        if as_physical > as_special:
            mv = {**mv, "category": "Physical", "flags": [*(mv.get("flags") or []), "contact"]}
    if move_id in ("brickbreak", "psychicfangs", "ragingbull"):
        for c in ("reflect", "lightscreen", "auroraveil"):
            foe_side.conditions.pop(c, None)
    vals, probs, series = _distribution(st, key, act, mv, move_id, first, breaks)
    vals, probs, counts = np.array(vals), np.array(probs), np.array([len(w) for w in series], dtype=float)
    multi = counts.max() > 1
    if "substitute" in foe_side.volatiles and "bypasssub" not in (mv.get("flags") or []) \
            and "sound" not in (mv.get("flags") or []) and ability(me) != "infiltrator":
        hp = foe_side.sub_ps
        broken = vals >= hp - 1e-9
        p_break = float(probs[broken].sum())

        def shatter(s):
            s.sides[opp].volatiles.discard("substitute")
        mean = float((probs * vals)[~broken].sum() / max(probs[~broken].sum(), 1e-9))
        out = _split(st, p_break, shatter)
        for _, nb in out:
            if "substitute" in nb.sides[opp].volatiles:
                nb.sides[opp].sub_ps = max(0.01, hp - mean)
        if multi and p_break > 0.5:            # els cops que queden, un cop trencat, sí que fan mal
            rest = max(0.0, float((probs * vals).sum()) - hp)
            out = _then(out, lambda s: _deal(s, key, mv, move_id, rest, 1, False, breaks, first)
                        if "substitute" not in s.sides[opp].volatiles and rest > 0 else [(1.0, s)])
        dealt = min(float((probs * vals).sum()), hp)
        for sec in mv.get("secondaries") or []:
            if sec.get("selfBoosts") and ability(me) != "sheerforce":
                out = _then(out, lambda s, sec=sec: _secondary(s, key, sec, first, breaks))
        if mv["drain"]:
            for _, nb in out:
                _heal(nb, key, dealt * _max_hp(nb, opp) / _max_hp(nb, key) * mv["drain"][0] / mv["drain"][1])
        return _then(out, lambda s: _self_effects(s, key, mv, move_id, dealt, me, True, first))
    if not breaks and _disguised(foe):         # Disguise: el primer cop no fa mal i en trenca la disfressa
        foe.species = "Mimikyu-Busted"
        foe.hp -= 1 / 8
        _check(st, opp)
        if not multi or foe.fainted:
            return _deal(st, key, mv, move_id, 0.0, 1, False, breaks, first)
        vals, counts = vals * (1 - 1 / counts), counts - 1
        series = [w[1:] for w in series]
    full = foe.hp >= 1 - 1e-9
    ko = vals >= foe.hp - 1e-9
    p_ko = float(probs[ko].sum())
    out = []
    if p_ko > MIN_P:
        q = p_ko if p_ko < 1 - MIN_P else 1.0
        dfn = view(st, opp, foe)
        saved = 0.0
        if "endure" in foe_side.volatiles:
            saved = 1.0
        elif full and not multi:
            p_sash = _item_p(foe, dfn, "focussash", "Focus Sash")
            saved = 1 - (1 - p_sash) * (1 - (0.0 if breaks else dfn.chance("sturdy")))
        n = 1.0 if not multi else sum(probs[i] * _hits_needed(foe.hp, vals[i], series[i])
                                      for i in np.flatnonzero(ko)) / p_ko
        if saved > MIN_P:
            nb = clone(st) if saved < 1 or q < 1 else st
            out += [(q * saved * r, x) for r, x in
                    _deal(nb, key, mv, move_id, foe.hp, n, True, breaks, first)]
        if saved < 1 - MIN_P:
            nb = clone(st) if q < 1 else st
            out += [(q * (1 - saved if saved > MIN_P else 1.0) * r, x) for r, x in
                    _deal(nb, key, mv, move_id, foe.hp, n, False, breaks, first)]
    else:
        q = 0.0
    if q < 1:
        p_rest = float(probs[~ko].sum())
        parts = _regions(vals, probs, ~ko, _cuts(st, opp))
        for i, mask in enumerate(parts):
            p = float(probs[mask].sum())
            d, n = float((probs * vals)[mask].sum() / p), float((probs * counts)[mask].sum() / p)
            nb = clone(st) if i < len(parts) - 1 else st
            out += [((1 - q) * p / p_rest * r, x)
                    for r, x in _deal(nb, key, mv, move_id, d, n, False, breaks, first)]
    return out


HALF_HP_ABILITIES = ("emergencyexit", "wimpout", "berserk", "angershell")


def _cuts(st: Battle, key: str) -> list[float]:
    """Danys a partir dels quals canvia el que li passarà a l'actiu de 'key': baixar de la meitat dels
    PS (Sitrus Berry, Emergency Exit...) o quedar-se amb menys del que perdrà fins al final del torn."""
    side = st.sides[key]
    m = side.active
    ab, it = ability(m), item(m)
    cuts = []
    if m.hp > 0.5 and (it in ("sitrusberry", "oranberry") or ab in HALF_HP_ABILITIES):
        cuts.append(m.hp - 0.5)
    if ab != "magicguard":
        vol = side.volatiles
        types = set(types_of(st, key))
        loss = {"brn": 1 / 16, "psn": 1 / 8, "tox": (m.passats + 1) / 16}.get(m.status, 0.0)
        if ab == "poisonheal" and m.status in ("psn", "tox"):
            loss = 0.0
        loss += (1 / 8 if "leechseed" in vol else 0) + (1 / 4 if "curse" in vol else 0) \
            + (1 / 8 if "partiallytrapped" in vol else 0) \
            + ((1 / 8 if types & {"Water", "Steel"} else 1 / 16) if "saltcure" in vol else 0)
        if weather_of(st) == SAND and not types & {"Rock", "Ground", "Steel"} and ab not in SAND_IMMUNE:
            loss += 1 / 16
        loss -= (1 / 16 if it == "leftovers" else 0) + (
            1 / 16 if st.terrain == "grassyterrain" and grounded(st, key) else 0)
        orb = 0.1 if it == "lifeorb" and side.pendent else 0.0    # encara ha d'atacar
        for x in {loss, max(loss, 0.0) + orb}:
            if x > 0 and m.hp > x:
                cuts.append(m.hp - x)
    return sorted(cuts)


def _regions(vals, probs, keep, cuts: list[float]) -> list:
    """Parteix els danys possibles (els de keep) pels talls; les parts massa improbables es queden
    amb la veïna."""
    masks = []
    low = -1.0
    for c in [*cuts, float("inf")]:
        mask = keep & (vals > low) & (vals <= c) if c != float("inf") else keep & (vals > low)
        low = c
        if probs[mask].sum() <= 0:
            continue
        if masks and (probs[mask].sum() < MIN_P or probs[masks[-1]].sum() < MIN_P):
            masks[-1] = masks[-1] | mask
        else:
            masks.append(mask)
    return masks


def _deal(st: Battle, key: str, mv: dict, move_id: str, d: float, n_hits: float, saved: bool,
          breaks: bool, first: bool) -> list[tuple[float, Battle]]:
    """Treu d (fracció dels PS) al rival i aplica tot el que va lligat al cop."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    att, dfn = view(st, key, me), view(st, opp, foe)
    flags = mv.get("flags") or []
    foe_ab = "" if breaks and ability(foe) in BREAKABLE else ability(foe)
    if saved:                                  # Focus Sash, Sturdy, Endure: es queda amb 1 PS
        d = foe.hp - 1 / max(dfn.max_hp, 1)
        if item(foe) == "focussash" and foe_ab != "sturdy":
            _use_item(st, opp)
    dealt = max(0.0, min(d, foe.hp))
    before = foe.hp
    foe.hp -= dealt
    foe.cops_rebuts += max(1, round(n_hits))
    hp_ratio = dfn.max_hp / max(att.max_hp, 1)
    foe_side.rebut = (dealt, mv["category"])
    if foe.hp <= 1e-9:
        foe.hp, foe.fainted, foe.status, foe.passats = 0.0, True, "", 0
    if mv["drain"]:
        gain = dealt * hp_ratio * mv["drain"][0] / mv["drain"][1]
        if foe_ab == "liquidooze":
            _lose(st, key, gain)
        else:
            _heal(st, key, gain)
    # Baies: la que redueix el dany s'ha gastat; Sitrus, en baixar de la meitat
    kind = move_type(st, key, mv, move_id)
    eff = dex.type_effectiveness(kind, dfn.types)
    if resist_berry(item(foe), kind, eff):
        _use_item(st, opp)
    if not foe.fainted:
        if item(foe) == "airballoon":
            _use_item(st, opp)
        if item(foe) == "weaknesspolicy" and eff > 1:
            _boost(st, opp, {"atk": 2, "spa": 2})
            _use_item(st, opp)
        if foe.status == "frz" and (kind == "Fire" or "defrost" in flags):
            foe.status, foe.passats = "", 0
        if foe.status == "brn" and move_id == "sparklingaria" and foe_ab != "shielddust":
            foe.status = ""
    unknown = not foe.item and not foe.item_lost
    sheer = ability(me) == "sheerforce" and bool(mv.get("sheerForce"))
    if not (sheer and move_id in ("stoneaxe", "ceaselessedge")):
        _after_hit(st, key, mv, move_id, foe_ab)
    if not foe.fainted:                        # les baies, després de Knock Off
        if item(foe) in ("sitrusberry", "oranberry"):
            _check(st, opp)
        elif unknown and not foe.item_lost and before > 0.5 >= foe.hp:
            foe.hp = min(1.0, foe.hp + 0.25 * _item_p(foe, dfn, "sitrusberry", "Sitrus Berry"))
    if kind == "Electric":
        side.volatiles.discard("charge")
    if kind == "Normal" and item(me) == "normalgem":
        _use_item(st, key)
    branches = [(1.0, st)]
    # Efectes secundaris (Sheer Force els treu)
    if not sheer:
        for sec in SECONDARIES.get(move_id) or mv.get("secondaries") or []:
            branches = _then(branches, lambda s, sec=sec: _secondary(s, key, sec, first, breaks))
    # Habilitats de qui rep el cop
    if "contact" in flags and ability(me) != "longreach":
        branches = _then(branches, lambda s: _contact(s, key, mv, n_hits))
    branches = _then(branches, lambda s: _hit_ability(s, key, mv, move_id, foe_ab, dealt, n_hits, before))
    return _then(branches, lambda s: _self_effects(s, key, mv, move_id, dealt, me, False, first))


# Efectes secundaris que a Showdown són una funció i no surten a champions_dex.json.
SECONDARIES = {"direclaw": [{"chance": 30, "un_de": ("psn", "par", "slp")}],
               "triattack": [{"chance": 20, "un_de": ("brn", "par", "frz")}],
               "throatchop": [{"chance": 100, "volatileStatus": "throatchop"}],
               "spiritshackle": [{"chance": 100, "volatileStatus": "trapped"}],
               # només si el rival ha pujat alguna estadística aquest torn
               "alluringvoice": [{"chance": 100, "volatileStatus": "confusion", "si": "pujat"}],
               "burningjealousy": [{"chance": 100, "status": "brn", "si": "pujat"}]}


def _secondary(st: Battle, key: str, sec: dict, first: bool, breaks: bool) -> list[tuple[float, Battle]]:
    opp = _other(key)
    foe = st.sides[opp].active
    p = min(1.0, sec["chance"] / 100 * (2 if ability(st.sides[key].active) == "serenegrace" else 1))
    if sec.get("selfBoosts"):                  # també si el rival ha caigut (Torch Song)
        return _split(st, p, lambda s: _boost(s, key, sec["selfBoosts"]))
    if foe.fainted or (ability(foe) == "shielddust" and not breaks) \
            or (sec.get("si") and sec["si"] not in st.sides[opp].volatiles):
        return [(1.0, st)]
    if sec.get("un_de"):
        return _one_of(st, opp, p, sec["un_de"], key, breaks)
    if sec.get("status"):
        if not _can_have_status(st, opp, sec["status"], key, breaks, ""):
            return [(1.0, st)]
        return _split(st, p, lambda s: _set_status(s, opp, sec["status"], by=key, breaks=breaks))
    if sec.get("volatileStatus"):
        vol = sec["volatileStatus"]
        if (vol == "flinch" and (not first or not st.sides[opp].pendent)) or vol == "sparklingaria":
            return [(1.0, st)]
        return _split(st, p, lambda s: _add_volatile(s, opp, vol, key, breaks))
    if sec.get("boosts"):
        return _split(st, p, lambda s: _boost(s, opp, sec["boosts"], by_foe=True, breaks=breaks))
    return [(1.0, st)]


def _one_of(st: Battle, key: str, p: float, options: tuple, by: str, breaks: bool) -> list[tuple[float, Battle]]:
    """Amb probabilitat p, un dels estats d'options, a l'atzar, a l'actiu de 'key'."""
    out, rest = [], 1.0
    for status in options:
        if _can_have_status(st, key, status, by, breaks, ""):
            nb = clone(st)
            _set_status(nb, key, status, by=by, breaks=breaks)
            out.append((p / len(options), nb))
            rest -= p / len(options)
    return out + [(rest, st)]


def _after_hit(st: Battle, key: str, mv: dict, move_id: str, foe_ab: str) -> None:
    """Efectes propis d'alguns atacs quan encerten."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    removable = foe.item and not foe.item_lost and not dex.mega_species(foe.species, foe.item) \
        and "-Mega" not in foe.species and foe_ab != "stickyhold"
    if move_id == "knockoff":
        if removable and not me.fainted:
            foe.item_lost = True
            if ability(foe) == "unburden":
                foe_side.volatiles.add("unburden")
    elif move_id in ("bugbite", "pluck", "incinerate") and removable and item(foe).endswith("berry"):
        if item(foe) == "sitrusberry" and move_id != "incinerate":
            _heal(st, key, 0.25)
        foe.item_lost = True
    elif move_id in ("rapidspin", "mortalspin"):
        for c in HAZARDS:
            side.conditions.pop(c, None)
        side.volatiles -= {"leechseed", "partiallytrapped"}
    elif move_id in ("ceaselessedge", "stoneaxe"):
        _hazard(st, opp, "spikes" if move_id == "ceaselessedge" else "stealthrock")
    elif move_id in ("icespinner", "steelroller"):
        _set_terrain(st, "")
    elif move_id == "clearsmog" and not foe.fainted:
        foe_side.boosts = dict.fromkeys(STATS, 0)
    elif move_id in ("burnup", "doubleshock"):
        gone = "Fire" if move_id == "burnup" else "Electric"
        side.tipus = tuple(t for t in types_of(st, key) if t != gone) or ("???",)
    elif move_id == "fellstinger" and foe.fainted:
        _boost(st, key, {"atk": 3})
    vol = mv.get("volatileStatus")
    if vol and not foe.fainted:
        _add_volatile(st, opp, vol, key)


def _contact(st: Battle, key: str, mv: dict, n_hits: float) -> list[tuple[float, Battle]]:
    """El que passa per tocar el rival, a cada cop (Rocky Helmet, Rough Skin, Flame Body, Poison
    Touch...)."""
    opp = _other(key)
    me, foe = st.sides[key].active, st.sides[opp].active
    if me.fainted:
        return [(1.0, st)]
    ab = ability(foe)
    n_hits = max(1.0, n_hits)
    hurt = _touch_cost(st, key, mv) * n_hits
    if ab == "aftermath" and foe.fainted and ability(me) != "damp":
        hurt += 1 / 4
    _lose(st, key, hurt)
    if me.fainted:
        return [(1.0, st)]
    if ab in ("gooey", "tanglinghair"):
        _boost(st, key, {"spe": -max(1, round(n_hits))}, by_foe=True)
    if "beakblast" in st.sides[opp].volatiles and st.sides[opp].pendent:
        _set_status(st, key, "brn", by=opp)
    out = [(1.0, st)]
    some = 1 - 0.7 ** n_hits                   # un 30% a cada cop
    if ab in CONTACT_STATUS and _can_have_status(st, key, CONTACT_STATUS[ab], opp, False, ""):
        out = _split(st, some, lambda s: _set_status(s, key, CONTACT_STATUS[ab], by=opp))
    elif ab == "effectspore" and "Grass" not in types_of(st, key) and ability(me) != "overcoat":
        out = _one_of(st, key, some, ("slp", "par", "psn"), opp, False)
    if ability(me) == "poisontouch" and not foe.fainted and ab != "shielddust":
        out = _then(out, lambda s: _split(s, some, lambda x: _set_status(x, opp, "psn", by=key))
                    if _can_have_status(s, opp, "psn", key, False, "") else [(1.0, s)])
    return out


def _hit_ability(st: Battle, key: str, mv: dict, move_id: str, ab: str, dealt: float, n_hits: float,
                 before: float) -> list[tuple[float, Battle]]:
    """Habilitats del rival que responen a rebre un cop."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    physical, kind = mv["category"] == "Physical", move_type(st, key, mv, move_id)
    n = max(1, round(n_hits))
    if dealt <= 0:
        return [(1.0, st)]
    if ab == "toxicdebris" and physical:
        _hazard(st, key, "toxicspikes")
    elif ab == "innardsout" and foe.fainted:
        _lose(st, key, dealt * _max_hp(st, opp) / _max_hp(st, key))
    elif ab == "spicyspray":
        _set_status(st, key, "brn", by=opp)
    elif ab == "seedsower":
        _set_terrain(st, "grassyterrain", foe)
    elif ab == "sandspit":
        _set_weather(st, SAND, foe)
    if foe.fainted:
        return [(1.0, st)]
    if ab == "stamina":
        _boost(st, opp, {"def": n})
    elif ab == "weakarmor" and physical:
        _boost(st, opp, {"def": -n, "spe": 2 * n})
    elif ab in ("justified", "rattled", "thermalexchange", "watercompaction", "steamengine"):
        kinds, bonus = {"justified": (("Dark",), {"atk": n}), "rattled": (("Dark", "Bug", "Ghost"), {"spe": n}),
                        "thermalexchange": (("Fire",), {"atk": n}), "watercompaction": (("Water",), {"def": 2 * n}),
                        "steamengine": (("Fire", "Water"), {"spe": 6})}[ab]
        if kind in kinds:
            _boost(st, opp, bonus)
    elif ab == "electromorphosis":
        foe_side.volatiles.add("charge")
    elif ab == "cottondown":
        _boost(st, key, {"spe": -1}, by_foe=True)
    elif ab == "berserk" and before > 0.5 >= foe.hp:
        _boost(st, opp, {"spa": 1})
    elif ab == "angershell" and before > 0.5 >= foe.hp:
        _boost(st, opp, {"atk": 1, "spa": 1, "spe": 1, "def": -1, "spd": -1})
    elif ab == "cursedbody" and not me.fainted and "disable" not in side.volatiles:
        def curse_body(s):
            if _add_volatile(s, key, "disable", opp) and "disable" in s.sides[key].durades:
                s.sides[key].durades["disable"] = 4
        return _split(st, 0.3, curse_body)
    return [(1.0, st)]


def _hazard(st: Battle, key: str, name: str) -> None:
    c = st.sides[key].conditions
    c[name] = min(HAZARDS[name], c.get(name, 0) + 1)


def _self_effects(st: Battle, key: str, mv: dict, move_id: str, dealt: float, me0: Mon, on_sub: bool,
                  first: bool) -> list[tuple[float, Battle]]:
    """El que li passa a qui ha atacat, i els canvis de Pokémon a mig torn."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    fainted, before = foe.fainted, me.hp
    if not me.fainted:
        if dealt > 0 and ability(me) not in ("rockhead", "magicguard"):
            ratio = _max_hp(st, opp) / max(_max_hp(st, key), 1)
            if mv["recoil"]:
                _lose(st, key, dealt * ratio * mv["recoil"][0] / mv["recoil"][1])
            elif move_id == "chloroblast" or (mv.get("halfRecoil") and not on_sub):
                _lose(st, key, 0.5)
            elif move_id == "struggle":
                _lose(st, key, 0.25, direct=True)
    if fainted and "destinybond" in foe_side.volatiles and not me.fainted:
        me.hp, me.fainted, me.status = 0.0, True, ""
    if fainted and not me.fainted:
        ab = ability(me)
        if ab in ("moxie", "chillingneigh"):
            _boost(st, key, {"atk": 1})
        elif ab == "grimneigh":
            _boost(st, key, {"spa": 1})
        elif ab in ("beastboost", "eelevate"):
            stats = view(st, key, me).stats
            _boost(st, key, {max(("atk", "def", "spa", "spd", "spe"), key=lambda s: stats[s]): 1})
    out = [(1.0, st)]
    if move_id in LOCKING_MOVES and not me.fainted:
        out = _lock(st, key, move_id)
    result = []
    for p, nb in out:
        s, f = nb.sides[key], nb.sides[opp]
        a, d = s.active, f.active
        dragged = card = False
        if not fainted and not on_sub:
            if mv.get("forceSwitch"):
                dragged = True
            elif item(d) == "ejectbutton" and _can_leave(nb, opp):
                d.item_lost = True
                _pivot(nb, opp)
            elif item(d) == "redcard" and not a.fainted and _can_leave(nb, key):
                d.item_lost, card = True, True
            elif dealt > 0:
                _exits(nb, opp, d.hp + dealt)
        if not a.fainted:                      # després: millores i baixades pròpies, Life Orb
            if mv["selfBoost"] and mv["category"] != "Status":
                _boost(nb, key, mv["selfBoost"])
            if not card:
                if item(a) == "lifeorb" and not (ability(a) == "sheerforce" and mv.get("sheerForce")):
                    _lose(nb, key, 0.1)
                elif item(a) == "shellbell" and dealt > 0:
                    _heal(nb, key, dealt * _max_hp(nb, opp) / max(_max_hp(nb, key), 1) / 8)
            if mv.get("selfVolatile") in ("mustrecharge", "glaiverush"):
                s.volatiles.add(mv["selfVolatile"])
        if not a.fainted and mv.get("selfdestruct") == "ifHit":
            a.hp, a.fainted, a.status = 0.0, True, ""
        parts = [(1.0, nb)]
        if dragged:
            parts = _force_out(nb, opp)
        elif card:
            parts = _force_out(nb, key)
        elif not a.fainted:                    # a Champions, encara que el rival també hagi sortit
            if mv.get("selfSwitch"):
                parts = _pivot_branches(nb, key)
            else:
                _exits(nb, key, before)
        result += [(p * q, x) for q, x in parts]
    return result


def _lock(st: Battle, key: str, move_id: str) -> list[tuple[float, Battle]]:
    """Outrage i similars: 2 o 3 torns seguits i, en acabar, confusió."""
    side = st.sides[key]
    used = 0
    for m in reversed(side.moves_this_entry):
        if m != move_id:
            break
        used += 1

    def end(s):
        s.sides[key].fixat = ""
        _add_volatile(s, key, "confusion", key)
    if used <= 1 or not side.fixat:
        side.fixat = move_id
        return [(1.0, st)]
    return _split(st, 0.5 if used == 2 else 1.0, end)


# ------------------------------------------------------------------ moviments d'estat
def _on_self(st: Battle, key: str, mv: dict, move_id: str) -> list[tuple[float, Battle]]:
    opp = _other(key)
    foe = st.sides[opp].active
    if mv["target"] == "foeSide" and "reflectable" in (mv.get("flags") or []) and foe is not None \
            and not foe.fainted and ability(foe) == "magicbounce" \
            and ability(st.sides[key].active) not in MOLD_BREAKERS:
        key = opp                              # les trampes tornen al costat de qui les ha posat
    return _status(st, key, mv, move_id, False)


def _status(st: Battle, key: str, mv: dict, move_id: str, breaks: bool) -> list[tuple[float, Battle]]:
    """Moviments d'estat: primer els que tenen regles pròpies i després els camps generals."""
    opp = _other(key)
    side, foe_side = st.sides[key], st.sides[opp]
    me, foe = side.active, foe_side.active
    targets_foe = mv["target"] not in NOT_FOE_TARGETS
    special = SPECIAL.get(move_id)
    if special is not None:
        out = special(st, key)
        return out if isinstance(out, list) else [(1.0, st)]
    boosts = mv["selfBoost"] or (mv["boosts"] if not targets_foe else None)
    if boosts:
        if move_id == "growth" and weather_of(st) == SUN:
            boosts = {s: 2 * n for s, n in boosts.items()}
        _boost(st, key, boosts)
    elif mv["boosts"] and foe is not None and not foe.fainted:
        _boost(st, opp, mv["boosts"], by_foe=True, breaks=breaks)
    if mv["heal"]:
        if targets_foe:
            _heal(st, opp, mv["heal"][0] / mv["heal"][1])
        else:
            _heal(st, key, mv["heal"][0] / mv["heal"][1])
    if mv["status"] and targets_foe:
        if not (move_id == "thunderwave" and dex.type_effectiveness("Electric", types_of(st, opp)) == 0):
            _set_status(st, opp, mv["status"], by=key, breaks=breaks, move_id=move_id)
    cond = mv.get("sideCondition")
    if cond:
        if cond in HAZARDS:
            _hazard(st, opp, cond)
        elif cond not in side.conditions:
            side.conditions[cond] = 1
            side.durades[cond] = 4 if cond == "tailwind" else (
                8 if item(me) == "lightclay" and cond in ("reflect", "lightscreen", "auroraveil") else 5)
    if mv.get("weather"):
        _set_weather(st, "snowscape" if mv["weather"] == "snow" else mv["weather"], me)
    if mv.get("terrain"):
        _set_terrain(st, mv["terrain"], me)
    pseudo = mv.get("pseudoWeather")
    if pseudo:
        if pseudo in st.pseudo:
            st.pseudo.discard(pseudo)
            st.durades.pop(pseudo, None)
        else:
            st.pseudo.add(pseudo)
            st.durades[pseudo] = 5
    vol = mv.get("volatileStatus")
    if vol:
        target = opp if targets_foe else key
        ok = _add_volatile(st, target, vol, key, breaks, move_id)
        if ok and vol == "encore" and foe_side.pendent and "encore" in foe_side.volatiles:
            foe_side.volatiles.add("encorat")
    if mv.get("selfdestruct") == "ifHit":
        me.hp, me.fainted, me.status = 0.0, True, ""
    if mv.get("forceSwitch"):
        return _force_out(st, opp)
    if mv.get("selfSwitch"):
        passed = (side.boosts, side.volatiles & {"substitute", "leechseed", "confusion", "focusenergy", "curse",
                                                 "aquaring", "ingrain"}) \
            if move_id == "batonpass" else None
        return _pivot_branches(st, key, passed)
    return [(1.0, st)]


def _heal_weather(st, key):
    w = weather_of(st)
    _heal(st, key, 0.5 if not w else 2 / 3 if w == SUN else 0.25)


def _rest(st, key):
    m = st.sides[key].active
    if m.hp >= 1 or m.status == "slp" or ability(m) in ("insomnia", "vitalspirit", "sweetveil", "purifyingsalt") \
            or (grounded(st, key) and st.terrain in ("electricterrain", "mistyterrain")):
        return
    m.status, m.passats, m.descans, m.hp = "slp", 0, True, 1.0
    _cure_berry(st, key)


def _roost(st, key):
    if st.sides[key].active.hp < 1:
        _heal(st, key, 0.5)
        st.sides[key].volatiles.add("roost")


def _strength_sap(st, key):
    opp = _other(key)
    v = view(st, opp, st.sides[opp].active)
    if v.boosts.get("atk", 0) <= -6:
        return
    amount = v.stats["atk"] * boost_mult(v.boosts.get("atk", 0)) / _max_hp(st, key)
    _boost(st, opp, {"atk": -1}, by_foe=True)
    _heal(st, key, amount)


def _pain_split(st, key):
    opp = _other(key)
    hp = {k: _max_hp(st, k) for k in (key, opp)}
    mean = sum(st.sides[k].active.hp * hp[k] for k in hp) / 2
    for k in hp:
        st.sides[k].active.hp = min(1.0, mean / hp[k])
        _check(st, k)


def _wish(st, key):
    if not st.sides[key].desig[0]:
        st.sides[key].desig = (_max_hp(st, key) / 2, 2)


def _healing_wish(st, key):
    if _can_leave(st, key):
        m = st.sides[key].active
        m.hp, m.fainted, m.status, st.sides[key].cura = 0.0, True, "", True


def _revival(st, key):
    side = st.sides[key]
    down = [m for m in side.mons if m.fainted]
    if down:
        m = max(down, key=lambda x: _bst(x.species))
        m.hp, m.fainted = 0.5, False


def _shed_tail(st, key):
    side = st.sides[key]
    m = side.active
    if m.hp > 0.5 and "substitute" not in side.volatiles and _can_leave(st, key):
        m.hp -= 0.5
        _check(st, key)
        side.sub_ps = 0.25
        return _pivot_branches(st, key, (dict.fromkeys(STATS, 0), {"substitute"}))
    return None


def _substitute(st, key):
    side = st.sides[key]
    if side.active.hp > 0.25 and "substitute" not in side.volatiles:
        side.active.hp -= 0.25
        side.volatiles.add("substitute")
        side.volatiles.discard("partiallytrapped")
        side.sub_ps = 0.25
        _check(st, key)


def _pay_boost(cost: float, boosts: dict):
    def move(st, key):
        side = st.sides[key]
        if side.active.hp > cost and not (len(boosts) == 1 and side.boosts["atk"] >= 6):
            side.active.hp -= _half(st, key) if cost == 0.5 else cost
            _boost(st, key, boosts)
            _check(st, key)
    return move


def _no_retreat(st, key):
    side = st.sides[key]
    if "noretreat" not in side.volatiles:
        side.volatiles |= {"noretreat", "trapped"}
        _boost(st, key, {"atk": 1, "def": 1, "spa": 1, "spd": 1, "spe": 1})


def _parting_shot(st, key):
    """Baixa l'Atac i l'Atac Especial del rival i, si n'ha baixat algun, canvia."""
    opp = _other(key)
    breaks = ability(st.sides[key].active) in MOLD_BREAKERS
    if _boost(st, opp, {"atk": -1, "spa": -1}, by_foe=True, breaks=breaks) \
            or ability(st.sides[opp].active) == "mirrorarmor":
        return _pivot_branches(st, key)
    return None


def _curse(st, key):
    opp = _other(key)
    if "Ghost" not in types_of(st, key):
        _boost(st, key, {"spe": -1, "atk": 1, "def": 1})
    elif "curse" not in st.sides[opp].volatiles:
        st.sides[opp].volatiles.add("curse")
        _lose(st, key, 0.5, direct=True)


def _haze(st, key):
    for s in st.sides.values():
        s.boosts = dict.fromkeys(STATS, 0)


def _tidy_up(st, key):
    for s in st.sides.values():
        s.volatiles.discard("substitute")
        for c in HAZARDS:
            s.conditions.pop(c, None)
    _boost(st, key, {"atk": 1, "spe": 1})


def _defog(st, key):
    opp = st.sides[_other(key)]
    if "substitute" not in opp.volatiles:
        _boost(st, _other(key), {"evasion": -1}, by_foe=True)
    for c in ("reflect", "lightscreen", "auroraveil", "safeguard", "mist"):
        opp.conditions.pop(c, None)
    for s in st.sides.values():
        for c in HAZARDS:
            s.conditions.pop(c, None)
    _set_terrain(st, "")


def _court_change(st, key):
    a, b = st.sides.values()
    a.conditions, b.conditions = b.conditions, a.conditions


def _soak(st, key):
    st.sides[_other(key)].tipus = ("Water",)


def _trick(st, key):
    a, b = st.sides[key].active, st.sides[_other(key)].active
    if ability(b) == "stickyhold" or any("-Mega" in m.species or dex.mega_species(m.species, m.item) for m in (a, b)):
        return
    (a.item, a.item_lost), (b.item, b.item_lost) = (b.item, b.item_lost), (a.item, a.item_lost)


def _perish_song(st, key):
    for s in st.sides.values():
        if s.active and not s.active.fainted and not s.perish and ability(s.active) != "soundproof":
            s.perish = 4


def _destiny_bond(st, key):
    st.sides[key].volatiles.add("destinybond")


def _stockpile(st, key):
    side = st.sides[key]
    if sum(m == "stockpile" for m in side.moves_this_entry) <= 3:
        _boost(st, key, {"def": 1, "spd": 1})


def _cure_team(st, key):
    for m in st.sides[key].mons + list(getattr(st.sides[key], "reserve", [])):
        m.status, m.passats = "", 0


def _swagger(boost: dict):
    def move(st, key):
        opp = _other(key)
        _boost(st, opp, boost)
        _add_volatile(st, opp, "confusion", key)
    return move


def _chilly_reception(st, key):
    _set_weather(st, SNOW, st.sides[key].active)
    return _pivot_branches(st, key)


def _acupressure(st, key):
    out = []
    for i, s in enumerate(STATS):
        nb = clone(st) if i < len(STATS) - 1 else st
        _boost(nb, key, {s: 2})
        out.append((1 / len(STATS), nb))
    return out


def _nothing(st, key):
    pass


SPECIAL = {
    "synthesis": _heal_weather, "moonlight": _heal_weather, "morningsun": _heal_weather,
    "shoreup": lambda st, key: _heal(st, key, 2 / 3 if weather_of(st) == SAND else 0.5),
    "rest": _rest, "roost": _roost, "strengthsap": _strength_sap, "painsplit": _pain_split, "wish": _wish,
    "healingwish": _healing_wish, "lunardance": _healing_wish, "revivalblessing": _revival,
    "shedtail": _shed_tail, "substitute": _substitute, "bellydrum": _pay_boost(0.5, {"atk": 12}),
    "clangoroussoul": _pay_boost(0.33, {"atk": 1, "def": 1, "spa": 1, "spd": 1, "spe": 1}),
    "filletaway": _pay_boost(0.5, {"atk": 2, "spa": 2, "spe": 2}), "noretreat": _no_retreat, "curse": _curse,
    "haze": _haze, "tidyup": _tidy_up, "defog": _defog, "courtchange": _court_change, "soak": _soak,
    "trick": _trick, "switcheroo": _trick, "perishsong": _perish_song, "destinybond": _destiny_bond,
    "healbell": _cure_team, "aromatherapy": _cure_team, "swagger": _swagger({"atk": 2}),
    "stockpile": _stockpile, "flatter": _swagger({"spa": 1}), "chillyreception": _chilly_reception,
    "acupressure": _acupressure, "partingshot": _parting_shot,
    "attract": _nothing, "spite": _nothing, "sleeptalk": _nothing, "copycat": _nothing, "metronome": _nothing,
    "splash": _nothing, "celebrate": _nothing, "transform": _nothing,
}


# ------------------------------------------------------------------ final del torn
def end_of_turn(st: Battle) -> list[tuple[float, Battle]]:
    """El que passa al final del torn, en l'ordre del motor (onResidualOrder)."""
    for k, s in st.sides.items():
        m = s.active
        if m is not None and not m.fainted and m.status and ability(m) == "shedskin":
            return _then(_split(st, 0.33, lambda x, k=k: _cure(x, k)), _end_of_turn)
    return _end_of_turn(st)


def _end_of_turn(st: Battle) -> list[tuple[float, Battle]]:
    keys = sorted(st.sides, key=lambda k: -abs(speed(st, k)) if st.sides[k].active and not st.sides[k].active.fainted
                  else 0)

    def alive():
        return [k for k in keys if st.sides[k].active is not None and not st.sides[k].active.fainted]

    active0 = {k: (st.sides[k].active, st.sides[k].active.hp) for k in alive()}

    # 1. Temps: s'acaba o fa el seu efecte
    if st.weather and _tick(st.durades, "clima"):
        st.weather = ""
    w = weather_of(st)
    for k in alive() if w else ():
        m = st.sides[k].active
        ab = ability(m)
        if w == SAND and not set(types_of(st, k)) & {"Rock", "Ground", "Steel"} \
                and ab not in SAND_IMMUNE:
            _lose(st, k, 1 / 16)
        elif w == SUN and ab in ("solarpower", "dryskin"):
            _lose(st, k, 1 / 8)
        elif (w == RAIN and ab in ("raindish", "dryskin")) or (w == SNOW and ab == "icebody"):
            _heal(st, k, 1 / 8 if ab == "dryskin" else 1 / 16)
    # 3. Future Sight
    for k in keys:
        s = st.sides[k]
        if s.futur:
            turns, amount = s.futur
            s.futur = (turns - 1, amount) if turns > 1 else ()
            if turns <= 1 and s.active is not None and not s.active.fainted:
                if isinstance(amount, str):    # del registre només se'n sap qui el va fer
                    v = view(st, k, s.active)
                    amount = damage_fraction(view(st, _other(k), Mon(species=amount)), v, "futuresight") * v.max_hp
                _lose(st, k, amount / _max_hp(st, k), direct=True)
    # 4. Wish
    for k in keys:
        s = st.sides[k]
        if s.desig[0]:
            amount, turns = s.desig
            s.desig = (amount, turns - 1) if turns > 1 else (0.0, 0)
            if turns <= 1 and s.active is not None and not s.active.fainted:
                if isinstance(amount, str):    # del registre: l'espècie de qui l'ha fet
                    amount = view(st, k, Mon(species=amount)).max_hp / 2
                _heal(st, k, amount / _max_hp(st, k))
    # 5. Grassy Terrain, Hydration, Leftovers
    for k in alive():
        m = st.sides[k].active
        if st.terrain == "grassyterrain" and grounded(st, k):
            _heal(st, k, 1 / 16)
        if m.status and ability(m) == "hydration" and w == RAIN:
            m.status, m.passats = "", 0
        if item(m) == "leftovers":
            _heal(st, k, 1 / 16)
    for k in alive():
        if "aquaring" in st.sides[k].volatiles:
            _heal(st, k, 1 / 16)
        if "ingrain" in st.sides[k].volatiles:
            _heal(st, k, 1 / 16)
    # 8. Leech Seed
    for k in alive():
        foe = st.sides[_other(k)].active
        m = st.sides[k].active
        if "leechseed" in st.sides[k].volatiles and foe is not None and not foe.fainted and ability(m) != "magicguard":
            hp = _max_hp(st, k)
            lost = min(m.hp, 1 / 8) * hp
            _lose(st, k, 1 / 8)
            if ability(m) == "liquidooze":
                _lose(st, _other(k), lost / _max_hp(st, _other(k)))
            else:
                _heal(st, _other(k), lost / _max_hp(st, _other(k)))
    # 9-10. Verí i cremada
    for k in alive():
        m = st.sides[k].active
        if m.status in ("psn", "tox"):
            if m.status == "tox":
                m.passats = min(15, m.passats + 1)
            if ability(m) == "poisonheal":
                _heal(st, k, 1 / 8)
            else:
                _lose(st, k, 1 / 8 if m.status == "psn" else m.passats * _points(st, k, 1 / 16))
    for k in alive():
        m = st.sides[k].active
        if m.status == "brn":
            _lose(st, k, 1 / 32 if ability(m) == "heatproof" else 1 / 16)
    # 11-14. Malson, maledicció, atrapament, Salt Cure, Octolock
    for k in alive():
        s = st.sides[k]
        if "nightmare" in s.volatiles and s.active.status == "slp":
            _lose(st, k, 1 / 4)
        if "curse" in s.volatiles:
            _lose(st, k, 1 / 4)
        if "partiallytrapped" in s.volatiles and not s.active.fainted:
            foe = st.sides[_other(k)].active
            if foe is None or foe.fainted or _tick(s.durades, "partiallytrapped"):
                s.volatiles.discard("partiallytrapped")
            else:
                _lose(st, k, 1 / 8)
        if "saltcure" in s.volatiles and not s.active.fainted:
            _lose(st, k, 1 / 8 if set(types_of(st, k)) & {"Water", "Steel"} else 1 / 16)
        if "octolock" in s.volatiles and not s.active.fainted:
            _boost(st, k, {"def": -1, "spd": -1}, by_foe=True)
    # 15-24. Taunt, Encore, Disable, Yawn, Perish Song
    for k in keys:
        s = st.sides[k]
        for vol in ("taunt", "encore", "disable", "healblock", "throatchop"):
            if vol in s.volatiles and _tick(s.durades, vol):
                s.volatiles.discard(vol)
        if "yawn" in s.volatiles and _tick(s.durades, "yawn"):
            s.volatiles.discard("yawn")
            _set_status(st, k, "slp")
        if s.perish and s.active is not None and not s.active.fainted:
            s.perish -= 1
            if s.perish == 0:
                s.active.hp, s.active.fainted, s.active.status = 0.0, True, ""
        if "slowstart" in s.volatiles and "acabat_entrar" not in s.volatiles and _tick(s.durades, "slowstart"):
            s.volatiles.discard("slowstart")
    # 26-27. Condicions del costat i del camp que s'acaben
    for s in st.sides.values():
        for c in ("reflect", "lightscreen", "auroraveil", "tailwind", "safeguard", "mist"):
            if c in s.conditions and _tick(s.durades, c):
                s.conditions.pop(c)
    for p in list(st.pseudo):
        if _tick(st.durades, p):
            st.pseudo.discard(p)
    if st.terrain and _tick(st.durades, "terreny"):
        st.terrain = ""
    # 28. Habilitats i objectes
    out = [(1.0, st)]
    for k in alive():
        if st.sides[k].active is active0[k][0] and _exits(st, k, active0[k][1]):
            continue
        m = st.sides[k].active
        ab = ability(m)
        if ab == "speedboost" and "acabat_entrar" not in st.sides[k].volatiles:
            _boost(st, k, {"spe": 1})
        elif ab == "moody":
            out = _then(out, lambda s, k=k: _moody(s, k))
        if not m.status and item(m) in ("flameorb", "toxicorb"):
            for _, nb in out:
                _set_status(nb, k, "brn" if item(m) == "flameorb" else "tox")
    return out


def _cure(st: Battle, key: str) -> None:
    st.sides[key].active.status, st.sides[key].active.passats = "", 0


def _moody(st: Battle, key: str) -> list[tuple[float, Battle]]:
    """+2 a una estadística i −1 a una altra, a l'atzar: cinc dels vint casos."""
    stats = ("atk", "def", "spa", "spd", "spe")
    out = []
    for i, s in enumerate(stats):
        nb = clone(st) if i < 4 else st
        _boost(nb, key, {s: 2, stats[(i + 2) % 5]: -1})
        out.append((0.2, nb))
    return out


def _tick(durations: dict, name: str) -> bool:
    """Passa un torn d'un efecte amb durada; True si s'acaba. Si no se sap quant li queda, dura."""
    if name not in durations:
        return False
    durations[name] -= 1
    if durations[name] <= 0:
        del durations[name]
        return True
    return False


# ------------------------------------------------------------------ el torn sencer
def replace_fainted(st: Battle) -> None:
    entered = []
    for key, side in st.sides.items():
        if side.active is not None and not side.active.fainted:
            continue
        options = _bench(st, key)
        guess = None if options else unseen(st, key)
        if guess is not None:
            side.mons.append(guess)
            options = [guess]
        if options:
            target = max(options, key=lambda m: m.hp)
            entered.append((key, target, target.hp))
            enter(st, key, target)
    entered.sort(key=lambda x: -_raw_speed(st, x[0]))
    for key, _, _ in entered:
        entry_ability(st, key)
    for key, target, before in entered:
        if st.sides[key].active is target:
            _exits(st, key, before)


def _all_mons(st: Battle):
    return [m for s in st.sides.values() for m in s.mons + getattr(s, "reserve", []) if not m.fainted]


def _read_hp(st: Battle) -> None:
    """Showdown ensenya els PS en percentatges sencers, arrodonits avall: un 87% vol dir entre 87 i 88,
    i aquí es compta amb el mig."""
    for m in _all_mons(st):
        if 0 < m.hp < 1 and abs(100 * m.hp - round(100 * m.hp)) < 1e-6:
            m.hp += 0.005


def _show_hp(st: Battle) -> None:
    """Torna als percentatges sencers, que és com el model de victòria ha vist les partides."""
    for m in _all_mons(st):
        if m.hp < 1:
            m.hp = max(1, int(100 * m.hp + 1e-6)) / 100


def resolve(b: Battle, a1: Action, a2: Action, residual: bool = True,
            tries: bool = False) -> list[tuple[float, Battle]]:
    """Com simulador.resolve, amb tots els efectes. tries: una branca per a cada Pokémon que pot
    entrar després d'un KO o d'un U-turn (_fork); llavors les probabilitats sumen 1 dins de cada
    combinació de tries, no en total."""
    start = clone(b)
    start.tries = () if tries else None
    _read_hp(start)
    acts = {"p1": a1, "p2": a2}
    for key, a in acts.items():
        s = start.sides[key]
        s.pendent = a.kind in ("move", "stab")
        if a.what == "beakblast":
            s.volatiles.add("beakblast")
        s.rebut, s.escut = (0.0, None), ""
    order = sorted(acts, key=lambda k: -_raw_speed(start, k))
    for key in order:
        a = acts[key]
        if a.kind == "switch":
            side = start.sides[key]
            target = next((m for m in side.mons + getattr(side, "reserve", [])
                           if m.species == a.target.species and not m.fainted), None)
            if target is not None:             # l'habilitat, de seguida: si el rival més lent també
                come_in(start, key, target)    # canvia, Intimidate el rep qui surt
    for key in order:
        side = start.sides[key]
        if acts[key].mega and not side.mega_used and side.active is not None and not side.active.fainted:
            form = mega_form(side.active, side.active.item, guess=True)
            if form:
                side.active.species, side.active.mega, side.mega_used, side.tipus = form, True, True, ()
                entry_ability(start, key)
    movers = [k for k in acts if start.sides[k].pendent]
    orders = [(1.0, movers)]
    if len(movers) == 2:
        rank = {}
        for k in movers:
            mv, move_id = _move_data(start, k, acts[k])
            rank[k] = priority(start, k, mv, move_id) if mv else 0
        k1, k2 = movers
        if rank[k1] != rank[k2]:
            first = float(rank[k1] > rank[k2])
        else:                              # la mateixa prioritat: la velocitat, que pot no saber-se
            first = order_probability(*(_speed_options(start, k) for k in movers), "trickroom" in start.pseudo)
        orders = [(p, seq) for p, seq in ((first, [k1, k2]), (1 - first, [k2, k1])) if p > MIN_ORDER_P]
        orders = [(p / sum(q for q, _ in orders), seq) for p, seq in orders]
    results = []
    for p_order, seq in orders:
        branches = [(p_order, clone(start) if len(orders) > 1 else start)]
        for idx, k in enumerate(seq):
            branches = _then(branches, lambda s, k=k, idx=idx: use_move(s, k, acts[k], acts[_other(k)], first=idx == 0))
        if residual:
            branches = _then(branches, end_of_turn)
        for p, st in [(p, ns) for p, st in branches for ns in _replacements(st)]:
            for s in st.sides.values():
                s.volatiles = {v for v in s.volatiles if v not in ONE_TURN}
                s.escut, s.rebut, s.pendent = "", (0.0, None), False
            _show_hp(st)
            st.turn = b.turn + 1
            results.append((p, st))
    return results


def _raw_speed(st: Battle, key: str) -> float:
    return speed(st, key) if st.sides[key].active is not None else 0.0
