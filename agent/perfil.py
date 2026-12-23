"""Què sol portar cada espècie, deduït del que ha passat a les repeticions (23-12-2026).

L'estimador suposa els mateixos punts per a tots els Pokémon del rival (estimator.SP_ASSUMED), i
la taula d'ús (agent/rival.py) només compta el que s'ensenya. Aquest perfil ho corregeix espècie
per espècie; el calcula aprenentatge/perfil_especie.py a partir de 26.546 partides:

  - Habilitat: amb quina encaixa millor el dany que fa i que rep. Les que s'anuncien en entrar al
    camp (Intimidate, Mold Breaker...) es descarten si el Pokémon ja ha entrat i no han sortit.
  - Dany: quantes vegades més (o menys) mal fa i rep del que preveu l'estimador, a part en físic i
    en especial, i segons si ja se li ha vist l'objecte: si porta Leftovers, no porta Choice Band.
  - Velocitat: amb quina freqüència porta cada repartiment habitual (SPREADS), segons qui s'ha
    mogut primer. No en dona una de sola: el simulador fa la mitjana dels dos ordres.

El que es veu durant el combat ho afina després agent/inferencia.py. Ho fa servir el simulador
(SIM_OPTIONS["perfil"]) per a l'informe; mai per a un Pokémon amb les estadístiques exactes.

Hi ha dues taules. La de "producte" fa servir totes les partides, també les de M-D. La
d'"entrenament", només les d'entrenament: és la que fan servir les validacions, perquè no hagi
vist les partides amb què es mesura.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import dex

DATA = Path(__file__).resolve().parent / "data"
TABLES = {"producte": DATA / "perfil_especie.json", "entrenament": DATA / "perfil_especie_entrenament.json"}

# Repartiments de velocitat: 32 punts amb naturalesa favorable, 32, 16, 0, 0 amb naturalesa
# desfavorable, i els dos primers amb Choice Scarf.
SPREADS = ("max+", "max", "16", "0", "0-", "scarf+", "scarf")
SCARF = np.array([False] * 5 + [True] * 2)
SPREADS_DEFAULT = (0.45, 0.15, 0.05, 0.2, 0.1, 0.025, 0.025)      # si no hi ha taula

# Error típic (desviació del logaritme) del dany previst amb el perfil i el que s'ha après, segons
# quants dels dos Pokémon no són coneguts. Inclou la variació aleatòria de cada cop (0,85 a 1).
DAMAGE_SD = {1: 0.12, 2: 0.16}
ROLLS = np.linspace(0.85, 1.0, 16)

# Moviments amb un multiplicador propi: Body Press fa servir la Defensa de qui ataca, i Foul Play,
# l'Atac de qui el rep.
OWN_STAT_MOVES = ("bodypress", "foulplay")

# Habilitats que Showdown anuncia quan el Pokémon entra al camp.
ANNOUNCED = frozenset((
    "airlock", "asoneglastrier", "asonespectrier", "aurabreak", "beadsofruin", "cloudnine", "comatose",
    "darkaura", "deltastream", "desolateland", "drizzle", "drought", "electricsurge", "fairyaura",
    "grassysurge", "hadronengine", "intimidate", "mistysurge", "moldbreaker", "neutralizinggas",
    "orichalcumpulse", "pressure", "primordialsea", "psychicsurge", "sandstream", "slowstart",
    "snowwarning", "supersweetsyrup", "swordofruin", "tabletsofruin", "teravolt", "turboblaze",
    "unnerve", "vesselofruin"))

_active: str | dict = "producte"
version = 0             # canvia amb cada use(): per als resultats que se'n guarden en altres mòduls


@lru_cache(maxsize=None)
def _read(name: str) -> dict:
    path = TABLES[name]
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def use(table: str | dict) -> None:
    """Quina taula es fa servir: "producte", "entrenament" o una de ja carregada."""
    global _active, version
    _active = table
    version += 1
    _abilities.cache_clear()


def table() -> dict:
    """La taula que es fa servir ara, ja carregada (també per passar-la a un altre procés)."""
    return _active if isinstance(_active, dict) else _read(_active)


def entry(species: str) -> dict | None:
    return table().get("especies", {}).get(dex.to_id(species))


@lru_cache(maxsize=None)
def _abilities(species: str, entered: bool) -> dict[str, float] | None:
    weights = (entry(species) or {}).get("habilitats")
    if weights and entered:
        weights = {a: p for a, p in weights.items() if a not in ANNOUNCED} or weights
    return weights


def ability_weights(species: str, entered: bool = True) -> dict[str, float] | None:
    """Probabilitat de cada habilitat que encara no s'ha vist (None si l'espècie no hi és)."""
    return _abilities(species, entered)


# ------------------------------------------------------------------ velocitat
class Speeds(NamedTuple):
    """Velocitats que pot tenir un Pokémon del rival, amb la probabilitat de cadascuna."""
    values: np.ndarray            # la Choice Scarf ja hi és comptada
    weights: np.ndarray
    median: float                 # la meitat de les vegades és més lent, i l'altra meitat, més ràpid
    species: str
    scarf: bool | None            # porta Choice Scarf? None: no se sap


@lru_cache(maxsize=None)
def spread_speeds(species: str) -> np.ndarray | None:
    """Velocitat de l'espècie amb cada repartiment de SPREADS, amb la Choice Scarf ja comptada."""
    e = dex.species(species)
    if not e:
        return None
    top, half, none = (dex.stat_value(e["baseStats"]["spe"], p, "spe") for p in (32, 16, 0))
    fast = int(top * 1.1)
    return np.array([fast, top, half, none, int(none * 0.9), int(fast * 1.5), int(top * 1.5)], dtype=float)


def speeds(species: str, scarf: bool | None, learned: np.ndarray | None = None) -> Speeds | None:
    """learned: com de compatible és cada repartiment amb el que s'ha vist durant el combat."""
    return _speeds(species, scarf, None if learned is None else learned.tobytes(), version)


@lru_cache(maxsize=20000)
def _speeds(species: str, scarf: bool | None, learned: bytes | None, _version: int) -> Speeds | None:
    values = spread_speeds(species)
    if values is None:
        return None
    w = np.array((entry(species) or {}).get("velocitat") or table().get("velocitat_base") or SPREADS_DEFAULT)
    if scarf is not None:
        w = np.where(SCARF == scarf, w + 1e-4, 0.0)
    if learned is not None:
        w = w * np.frombuffer(learned)
    w = w / w.sum()
    order = np.argsort(values)
    median = float(values[order][np.searchsorted(np.cumsum(w[order]), 0.5)])
    return Speeds(values, w, median, species, scarf)


def set_speeds(view, s: Speeds) -> None:
    """Posa a la vista les velocitats possibles i, com a velocitat de referència, la mediana. Amb la
    Choice Scarf coneguda, View.speed() ja la multiplica: la de referència va sense."""
    view.speeds = s
    view.stats = {**view.stats, "spe": s.median / (1.5 if s.scarf else 1.0)}


# ------------------------------------------------------------------ dany
@lru_cache(maxsize=None)
def _multipliers(species: str, item_seen: bool, _version: int) -> tuple | None:
    """(atac, defensa, Body Press i Foul Play): quantes vegades el dany que preveu l'estimador."""
    e = entry(species)
    if e is None:
        return None
    k = 1 if item_seen else 0
    attack, defence = ({c: math.exp(x[k]) for c, x in e[field].items()} for field in ("atac", "defensa"))
    physical = attack.get("fisic", 1.0)
    return ((physical, attack.get("especial", 1.0)), (defence.get("fisic", 1.0), defence.get("especial", 1.0)),
            {m: attack.get(m, physical) for m in OWN_STAT_MOVES})


def apply_profile(view, species: str, item_seen: bool, entered: bool = True) -> None:
    """Posa a la vista d'un Pokémon del rival el que sol portar la seva espècie (species: la forma
    que té ara, nom o id). item_seen: se sap quin objecte porta, o que ja l'ha perdut."""
    mega = "-Mega" in (dex.species(species) or {}).get("name", species)
    scarf = True if view.item == "choicescarf" else False if item_seen or mega else None
    s = speeds(species, scarf)
    if s is not None:
        set_speeds(view, s)
    m = _multipliers(species, item_seen, version)
    if m is not None:
        view.ability_weights = ability_weights(species, entered) or view.ability_weights
        view.off_mult, view.def_mult, view.move_mult = m


@lru_cache(maxsize=None)
def damage_factors(unknown: int) -> np.ndarray:
    """Valors igual de probables del dany respecte del previst (mitjana 1): la variació aleatòria del
    cop i, si algun dels dos Pokémon no és conegut (unknown: quants), el que el perfil no sap."""
    if not unknown:
        return ROLLS / ROLLS.mean()
    sd = math.sqrt(DAMAGE_SD[unknown] ** 2 - float(np.std(np.log(ROLLS))) ** 2)
    n = 401
    z = np.array([_normal_quantile((i + 0.5) / n) for i in range(n)])
    values = np.sort((ROLLS[:, None] * np.exp(sd * z)[None, :]).ravel())
    out = values.reshape(16, -1).mean(axis=1)
    return out / out.mean()


def _normal_quantile(p: float) -> float:
    from statistics import NormalDist
    return NormalDist().inv_cdf(p)
