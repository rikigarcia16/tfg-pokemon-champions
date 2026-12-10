"""Característiques numèriques d'un torn per al model de probabilitat de guanyar.

Entrada: files de torns.parquet (estat públic al principi del torn).
Sortida: una matriu de característiques vista des d'un jugador ("jo") contra l'altre ("rival").

Simetria: la mateixa fila es pot mirar des de p1 o des de p2. Per entrenar es fan servir
les dues vistes (amb l'etiqueta girada), i per predir es fa la mitjana de les dues:
    P(guanya p1) = ( f(vista p1) + 1 - f(vista p2) ) / 2
Així el model no pot aprendre biaixos de costat i la predicció és coherent per construcció
(P(p1) + P(p2) = 1).

Només fa servir informació pública i les dades de Champions (agent/data/champions_dex.json):
tipus i estadístiques base dels Pokémon actius. No fa servir el rànquing dels jugadors
(això és un experiment a part: entrenar_victoria.py --amb-rating).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

DEX_FILE = Path(__file__).resolve().parent.parent / "agent" / "data" / "champions_dex.json"
EFFECTIVENESS = {0: 1.0, 1: 2.0, 2: 0.5, 3: 0.0}
STATS = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")
VOLATILES = ("substitute", "leechseed", "confusion", "taunt", "encore", "partiallytrapped")
CONDITIONS = ("stealthrock", "spikes", "toxicspikes", "stickyweb", "reflect", "lightscreen",
              "auroraveil", "tailwind", "safeguard", "mist")
STATUSES = ("brn", "par", "psn", "tox", "slp", "frz")
WEATHERS = ("sunnyday", "raindance", "sandstorm", "snowscape")
TERRAINS = ("electricterrain", "grassyterrain", "mistyterrain", "psychicterrain")


def _id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@lru_cache(maxsize=1)
def _dex() -> dict:
    return json.loads(DEX_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def species_info(name: str) -> tuple | None:
    """(tipus, estadístiques base) d'una espècie; les formes cosmètiques cauen a la base."""
    if not name:
        return None
    sp = _dex()["species"]
    entry = sp.get(_id(name)) or sp.get(_id(name.split("-")[0]))
    if entry is None:
        return None
    return tuple(entry["types"]), entry["baseStats"]


@lru_cache(maxsize=None)
def stab_effectiveness(attacker: str, defender: str) -> float:
    """Millor multiplicador de tipus d'un atac STAB de l'atacant contra el defensor."""
    a, d = species_info(attacker), species_info(defender)
    if a is None or d is None:
        return np.nan
    chart = _dex()["typeChart"]
    best = 0.0
    for t in a[0]:
        mult = 1.0
        for dt in d[0]:
            mult *= EFFECTIVENESS[chart[dt].get(t, 0)]
        best = max(best, mult)
    return best


def _boost_mult(stage: pd.Series) -> pd.Series:
    s = stage.astype(float)
    return np.where(s >= 0, (2 + s) / 2, 2 / (2 - s))


def _base(col: pd.Series, stat: str) -> pd.Series:
    cache = {}
    out = np.empty(len(col))
    for i, name in enumerate(col.to_numpy()):
        if name not in cache:
            info = species_info(name)
            cache[name] = np.nan if info is None else info[1][stat]
        out[i] = cache[name]
    return pd.Series(out, index=col.index)


def side_view(t: pd.DataFrame, me: str, opp: str) -> pd.DataFrame:
    """Característiques des del punt de vista de 'me' ('p1' o 'p2')."""
    f = {}
    for who, p in (("jo", me), ("riv", opp)):
        f[f"{who}_vius"] = t[f"{p}_vius"]
        f[f"{who}_ps_total"] = t[f"{p}_ps_total"]
        f[f"{who}_revelats"] = t[f"{p}_revelats"]
        f[f"{who}_mega_usada"] = t[f"{p}_mega_usada"]
        f[f"{who}_actiu_ps"] = t[f"{p}_actiu_ps"]
        f[f"{who}_amb_estat"] = t[f"{p}_amb_estat"]
        for st in STATUSES:
            f[f"{who}_actiu_{st}"] = (t[f"{p}_actiu_estat"] == st).astype(np.int8)
        for st in STATS:
            f[f"{who}_boost_{st}"] = t[f"{p}_boost_{st}"]
        for v in VOLATILES:
            f[f"{who}_{v}"] = t[f"{p}_{v}"]
        for c in CONDITIONS:
            f[f"{who}_{c}"] = t[f"{p}_{c}"]
        bench_hp = sum(t[f"{p}_banc{i}_ps"].clip(lower=0) for i in (1, 2))
        f[f"{who}_banc_ps"] = bench_hp
        f[f"{who}_banc_vius"] = sum((t[f"{p}_banc{i}_ps"] > 0).astype(int) for i in (1, 2))
        # Estadístiques base de l'actiu
        for st in ("hp", "atk", "def", "spa", "spd", "spe"):
            f[f"{who}_base_{st}"] = _base(t[f"{p}_actiu"], st)
        atk = f[f"{who}_base_atk"] * _boost_mult(t[f"{p}_boost_atk"])
        spa = f[f"{who}_base_spa"] * _boost_mult(t[f"{p}_boost_spa"])
        f[f"{who}_ofensiu"] = np.maximum(atk, spa)
        spe = f[f"{who}_base_spe"] * _boost_mult(t[f"{p}_boost_spe"])
        spe = spe * np.where(t[f"{p}_actiu_estat"] == "par", 0.5, 1.0)
        spe = spe * np.where(t[f"{p}_tailwind"] > 0, 2.0, 1.0)
        f[f"{who}_velocitat"] = spe
    out = pd.DataFrame(f, index=t.index)

    pairs = list(zip(t[f"{me}_actiu"].to_numpy(), t[f"{opp}_actiu"].to_numpy()))
    out["jo_stab_contra_riv"] = [stab_effectiveness(a, b) for a, b in pairs]
    out["riv_stab_contra_jo"] = [stab_effectiveness(b, a) for a, b in pairs]

    tr = t["trickroom"] > 0
    diff = out["jo_velocitat"] - out["riv_velocitat"]
    out["mes_rapid"] = np.sign(np.where(tr, -diff, diff))      # +1 jo, -1 rival, 0 empat

    for k in ("vius", "ps_total", "actiu_ps", "banc_ps", "revelats", "amb_estat", "ofensiu"):
        out[f"dif_{k}"] = out[f"jo_{k}"] - out[f"riv_{k}"]
    out["dif_boosts_ofensius"] = (t[f"{me}_boost_atk"] + t[f"{me}_boost_spa"]
                                  - t[f"{opp}_boost_atk"] - t[f"{opp}_boost_spa"])

    out["torn"] = t["torn"]
    for w in WEATHERS:
        out[f"clima_{w}"] = (t["clima"] == w).astype(np.int8)
    for tt in TERRAINS:
        out[f"terreny_{tt}"] = (t["terreny"] == tt).astype(np.int8)
    for p in ("trickroom", "gravity", "magicroom", "wonderroom"):
        out[p] = t[p]
    return out.astype(np.float32)


def views(t: pd.DataFrame, with_rating: bool = False):
    """Retorna (X des de p1, X des de p2). Les columnes són idèntiques en les dues vistes."""
    x1, x2 = side_view(t, "p1", "p2"), side_view(t, "p2", "p1")
    if with_rating:
        x1["dif_rating"] = (t["rating_p1"] - t["rating_p2"]).astype(np.float32)
        x2["dif_rating"] = -x1["dif_rating"]
    return x1, x2
