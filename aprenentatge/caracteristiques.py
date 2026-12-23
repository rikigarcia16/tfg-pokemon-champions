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


def _boost_mult(stage: np.ndarray) -> np.ndarray:
    s = stage.astype(float)
    return np.where(s >= 0, (2 + s) / 2, 2 / (2 - np.minimum(s, 0)))


def _base(names: np.ndarray, stat: str) -> np.ndarray:
    cache = {}
    out = np.empty(len(names))
    for i, name in enumerate(names):
        if name not in cache:
            info = species_info(name)
            cache[name] = np.nan if info is None else info[1][stat]
        out[i] = cache[name]
    return out


def side_arrays(t, me: str, opp: str) -> dict[str, np.ndarray]:
    """Característiques des del punt de vista de 'me' ('p1' o 'p2'): columna -> vector.

    t: les files dels torns per columnes (un DataFrame o un diccionari de vectors numpy). Tot es
    calcula amb numpy perquè el simulador puntua milers d'estats: amb pandas, preparar les
    dades era el 85% del temps d'un informe (notes/2026-12-23_informe_jugades.txt)."""
    def c(name: str) -> np.ndarray:
        return np.asarray(t[name])

    f = {}
    for who, p in (("jo", me), ("riv", opp)):
        f[f"{who}_vius"] = c(f"{p}_vius")
        f[f"{who}_ps_total"] = c(f"{p}_ps_total")
        f[f"{who}_revelats"] = c(f"{p}_revelats")
        f[f"{who}_mega_usada"] = c(f"{p}_mega_usada")
        f[f"{who}_actiu_ps"] = c(f"{p}_actiu_ps")
        f[f"{who}_amb_estat"] = c(f"{p}_amb_estat")
        status = c(f"{p}_actiu_estat")
        for st in STATUSES:
            f[f"{who}_actiu_{st}"] = (status == st).astype(np.int8)
        for st in STATS:
            f[f"{who}_boost_{st}"] = c(f"{p}_boost_{st}")
        for v in VOLATILES:
            f[f"{who}_{v}"] = c(f"{p}_{v}")
        for cond in CONDITIONS:
            f[f"{who}_{cond}"] = c(f"{p}_{cond}")
        bench = [c(f"{p}_banc{i}_ps") for i in (1, 2)]
        f[f"{who}_banc_ps"] = sum(np.clip(x, 0, None) for x in bench)
        f[f"{who}_banc_vius"] = sum((x > 0).astype(int) for x in bench)
        # Estadístiques base de l'actiu
        names = c(f"{p}_actiu")
        for st in ("hp", "atk", "def", "spa", "spd", "spe"):
            f[f"{who}_base_{st}"] = _base(names, st)
        atk = f[f"{who}_base_atk"] * _boost_mult(f[f"{who}_boost_atk"])
        spa = f[f"{who}_base_spa"] * _boost_mult(f[f"{who}_boost_spa"])
        f[f"{who}_ofensiu"] = np.maximum(atk, spa)
        spe = f[f"{who}_base_spe"] * _boost_mult(f[f"{who}_boost_spe"])
        spe = spe * np.where(status == "par", 0.5, 1.0)
        f[f"{who}_velocitat"] = spe * np.where(f[f"{who}_tailwind"] > 0, 2.0, 1.0)

    pairs = list(zip(c(f"{me}_actiu"), c(f"{opp}_actiu")))
    f["jo_stab_contra_riv"] = np.array([stab_effectiveness(a, b) for a, b in pairs], dtype=float)
    f["riv_stab_contra_jo"] = np.array([stab_effectiveness(b, a) for a, b in pairs], dtype=float)

    diff = f["jo_velocitat"] - f["riv_velocitat"]
    f["mes_rapid"] = np.sign(np.where(c("trickroom") > 0, -diff, diff))      # +1 jo, -1 rival, 0 empat

    for k in ("vius", "ps_total", "actiu_ps", "banc_ps", "revelats", "amb_estat", "ofensiu"):
        f[f"dif_{k}"] = f[f"jo_{k}"] - f[f"riv_{k}"]
    f["dif_boosts_ofensius"] = (f["jo_boost_atk"] + f["jo_boost_spa"]
                                - f["riv_boost_atk"] - f["riv_boost_spa"])

    f["torn"] = c("torn")
    weather, terrain = c("clima"), c("terreny")
    for w in WEATHERS:
        f[f"clima_{w}"] = (weather == w).astype(np.int8)
    for tt in TERRAINS:
        f[f"terreny_{tt}"] = (terrain == tt).astype(np.int8)
    for p in ("trickroom", "gravity", "magicroom", "wonderroom"):
        f[p] = c(p)
    return f


def side_view(t: pd.DataFrame, me: str, opp: str) -> pd.DataFrame:
    """side_arrays en un DataFrame (per entrenar)."""
    return pd.DataFrame(side_arrays(t, me, opp), index=t.index).astype(np.float32)


def matrices(rows: list[dict], columns: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(X des de p1, X des de p2) d'una llista d'estats (Battle.snapshot()), amb les columnes en
    l'ordre del model. Els mateixos números que views(), sense passar per pandas."""
    t = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    out = []
    for me, opp in (("p1", "p2"), ("p2", "p1")):
        f = side_arrays(t, me, opp)
        out.append(np.stack([f[c].astype(np.float32) for c in columns], axis=1))
    return out[0], out[1]


def views(t: pd.DataFrame, with_rating: bool = False):
    """Retorna (X des de p1, X des de p2). Les columnes són idèntiques en les dues vistes."""
    x1, x2 = side_view(t, "p1", "p2"), side_view(t, "p2", "p1")
    if with_rating:
        x1["dif_rating"] = (t["rating_p1"] - t["rating_p2"]).astype(np.float32)
        x2["dif_rating"] = -x1["dif_rating"]
    return x1, x2
