"""Perfil de cada espècie: què sol portar, deduït del dany i de l'ordre dels torns reals (23-12-2026).

    python -m aprenentatge.perfil_especie                 # ajusta, avalua i escriu les taules
    python -m aprenentatge.perfil_especie --nomes-avaluar # només l'avaluació de les taules que hi ha

Escriu agent/data/perfil_especie.json (totes les partides: la fa servir l'informe),
agent/data/perfil_especie_entrenament.json (només les d'entrenament: la fan servir les validacions)
i results/perfil/. Són dades agregades per espècie, sense cap jugador. Les llegeix agent/perfil.py.

Com s'ajusta. A les repeticions no es veuen ni els punts, ni la naturalesa, ni gairebé cap habilitat
o objecte. Però cada cop deixa un rastre: el dany real dividit pel que preveu l'estimador amb els
seus punts fixos. Per a cada cop,

    log(real / previst) = habilitat de qui ataca + habilitat de qui rep
                          + desviació de l'espècie que ataca + desviació de la que rep + soroll

  - Habilitats (algorisme EM). Si l'habilitat no s'ha vist, cada una de les possibles es pondera amb
    com de bé explica els cops d'aquell Pokémon i amb la seva freqüència; després es recalculen les
    freqüències, i així fins que no canvien. El que no surt també és informació: Intimidate s'anuncia
    en entrar, i un Garchomp que rep un cop de contacte sense tornar mal no té Rough Skin (silent).
  - Desviacions. La mitjana del que falta per explicar, per a cada espècie i categoria (físic o
    especial), encongida cap a 0 si hi ha pocs cops. A part si l'objecte es coneix o no, perquè si
    porta Leftovers no porta Choice Band. Dels cops que debiliten només se sap que feien com a mínim
    els PS que quedaven (dada censurada): s'hi posa el valor esperat per sobre d'aquest mínim.
  - Velocitat (EM). Cada espècie porta un dels repartiments de perfil.SPREADS amb una probabilitat;
    s'ajusta amb qui es mou primer quan els dos fan moviments de la mateixa prioritat.

Avaluació, amb el mateix codi que fa servir l'informe i amb partides que l'ajust no ha vist: error
del dany, si un cop debilita o no (Brier i log-loss) i qui es mou primer. Per a M-D, que és el
format d'ara i del qual hi ha poques partides, també amb validació creuada: hi ajuda fer servir les
altres partides de M-D?
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from agent import dex, perfil
from agent.estimator import damage_fraction, fixed_damage
from agent.inferencia import Calibrador, mon_key, order_probability
from aprenentatge import simulador
from aprenentatge.cops import HitTracker
from aprenentatge.parser import to_id
from aprenentatge.qualitat import load_logs

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "aprenentatge" / "dades" / "dataset" / "partides.parquet"
RESULTS = ROOT / "results" / "perfil"
NEW_FORMAT = "gen9championsbssregmd"
NEW_FORMAT_WEIGHT = 8        # pes de cada partida de M-D a la taula de "producte" (validació creuada)
FOLDS = 4                    # parts de la validació creuada amb les partides de M-D
SIGMA = 0.15                 # soroll del logaritme del dany a l'ajust
PRIOR_HITS = 12              # cops ficticis amb desviació 0 de cada espècie
PRIOR_ITEM = 20              # i cap a la desviació de l'espècie, quan es separa per l'objecte
PRIOR_ABILITY = 3            # Pokémon ficticis repartits entre les habilitats possibles
PRIOR_ORDERS = 8             # ordres ficticis amb els repartiments mitjans
MIN_HITS, MIN_ORDERS = 8, 8  # amb menys, l'espècie no surt a la taula
ITERATIONS = 12
MAX_ABILITIES = 4

INTIMIDATE_REACTIONS = {"innerfocus", "oblivious", "owntempo", "scrappy", "clearbody", "whitesmoke", "hypercutter",
                        "fullmetalbody", "mirrorarmor", "guarddog", "rattled", "defiant", "competitive"}
ON_CONTACT = {"roughskin", "ironbarbs", "mummy", "wanderingspirit"}
ON_CONTACT_ALIVE = {"gooey", "tanglinghair"}
ON_DAMAGE = {"stamina", "cottondown", "electromorphosis"}
ON_TYPE = {"Dark": {"justified", "rattled"}, "Bug": {"rattled"}, "Ghost": {"rattled"},
           "Water": {"watercompaction", "steamengine"}, "Fire": {"steamengine", "thermalexchange"}}
ON_KO = {"moxie", "beastboost", "chillingneigh", "grimneigh"}


# ------------------------------------------------------------------ lectura de les partides
def _with_ability(v, ability: str):
    return dataclasses.replace(v, ability=ability, ability_weights=None)


def _possible(species: str) -> list[str]:
    return [to_id(a) for a in (dex.species(species) or {}).get("abilities", [])]


def silent(h) -> set[str]:
    """Habilitats del defensor que aquest cop hauria ensenyat."""
    mv = dex.move(h.move) or {}
    out = set()
    if "contact" in (mv.get("flags") or []) and h.att.item != "protectivepads":
        out |= ON_CONTACT | (ON_CONTACT_ALIVE if h.hp_after else set())
    if h.hp_after:
        out |= ON_DAMAGE | ON_TYPE.get(mv.get("type"), set()) | ({"weakarmor"} if h.physical else set())
    return out


def read_game(item):
    """(cops, ordres, Pokémon) d'una partida, amb el dany que l'estimador preveu per a cada
    habilitat possible, sense el perfil."""
    gid, log = item
    hits, orders, seen = [], [], {}

    def mon_of(mon, side: str) -> dict:
        """Un Pokémon de la partida, amb la forma que té ara."""
        return seen.setdefault((id(mon), mon.species), {"mon": mon, "side": side, "species": mon.species, "no": set()})

    def on_hit(h):
        a, d = mon_of(h.att_mon, h.att_key), mon_of(h.dfn_mon, h.dfn_key)
        if h.hp_after is not None and not h.blocked:
            d["no"] |= silent(h)
            if h.hp_after <= 0 and h.att.boosts.get("atk", 0) < 6:
                a["no"] |= ON_KO
        if not h.clean or h.real <= 0 or h.screens or fixed_damage(h.att, h.dfn, to_id(h.move), {}) is not None:
            return
        att, dfn = _with_ability(h.att, "cap"), _with_ability(h.dfn, "cap")
        base = damage_fraction(att, dfn, h.move, h.weather)
        if base <= 0.01:
            return
        ratio = {
            "a": {x: damage_fraction(_with_ability(h.att, x), dfn, h.move, h.weather) / base
                  for x in _possible(h.att.species)},
            "d": {x: damage_fraction(att, _with_ability(h.dfn, x), h.move, h.weather) / base
                  for x in _possible(h.dfn.species)}}
        hits.append((a, d, h.own_stat or ("fisic" if h.physical else "especial"), "fisic" if h.physical else "especial",
                     bool(h.att.item or h.att.item_lost), bool(h.dfn.item or h.dfn.item_lost),
                     h.real, h.hp_before, h.hp_after <= 0, base, ratio["a"], ratio["d"]))

    def on_order(o):
        row = [o.trick_room]
        for k in (o.first, o.second):
            v = o.views[k]
            mult = {x: _with_ability(v, x).speed(o.weather) / v.stats["spe"] for x in _possible(v.species) or ["cap"]}
            row += [v.species, v.ability or "", v.item or "", bool(v.item_lost), mult]
        orders.append(tuple(row))

    tracker = HitTracker(on_hit, on_order=on_order)
    b = tracker.b
    scared, moved, before = None, None, {}
    try:
        for line in log.split("\n"):
            if not line.startswith("|-") and (scared or moved):          # ja han sortit tots els missatges
                for mon, no in (scared, moved):
                    if mon is not None:
                        mon["no"] |= no
                scared = moved = None
            tracker.feed(line)
            parts = line.split("|")
            if len(parts) < 3 or parts[2][:2] not in b.sides:
                if line.startswith("|turn|"):
                    for k, s in b.sides.items():       # Speed Boost: hauria sortit al final del torn
                        if s.active is not None:
                            if before.get(k) is s.active and s.boosts.get("spe", 0) < 6:
                                mon_of(s.active, k)["no"].add("speedboost")
                            before[k] = s.active
                continue
            side = parts[2][:2]
            other = "p2" if side == "p1" else "p1"
            if parts[1] == "-ability" and parts[3] == "Intimidate" and b.sides[other].active is not None \
                    and "substitute" not in b.sides[other].volatiles:
                scared = (mon_of(b.sides[other].active, other), INTIMIDATE_REACTIONS)
                moved = moved or (None, set())
            elif parts[1] == "move" and b.sides[side].active is not None:
                moved = (mon_of(b.sides[side].active, side), {"protean", "libero"})
                scared = scared or (None, set())
        tracker.close()
    except Exception as exc:  # noqa: BLE001 - una partida rara no ha d'aturar-ho tot
        return [], [], [], f"{gid}: {exc!r}"
    mons = []
    for i, m in enumerate(seen.values()):
        m["i"] = i
        possible = _possible(m["species"])
        known = to_id(m["mon"].ability or "")
        mons.append((gid, m["species"], known if known in possible else "", tuple(sorted(m["no"] & set(possible)))))
    return [(gid, h[0]["i"], h[1]["i"], *h[2:]) for h in hits], [(gid, *o) for o in orders], mons, None


HIT = ["id", "att", "dfn", "atac", "defensa", "att_obj", "dfn_obj", "real", "ps", "ko", "previst", "f_att", "f_dfn"]
ORDER = ["id", "trick_room"] + [f"{x}{i}" for i in (1, 2)
                                for x in ("especie", "habilitat", "objecte", "perdut", "mult")]
MON = ["id", "especie", "habilitat", "no"]


def read_games(ids: list[str], workers: int) -> dict[str, pd.DataFrame]:
    logs = load_logs(set(ids))
    hits, orders, mons, errors = [], [], [], []
    with ProcessPoolExecutor(workers, initializer=_init, initargs=({},)) as pool:
        for h, o, m, err in pool.map(read_game, list(logs.items()), chunksize=40):
            start = len(mons)
            hits += [(x[0], x[1] + start, x[2] + start, *x[3:]) for x in h]
            orders += o
            mons += m
            if err:
                errors.append(err)
    print(f"  {len(logs)} partides: {len(hits)} cops, {len(orders)} ordres, {len(mons)} Pokémon, {len(errors)} errors",
          *errors[:3])
    return {"cops": pd.DataFrame(hits, columns=HIT), "ordres": pd.DataFrame(orders, columns=ORDER),
            "pokemon": pd.DataFrame(mons, columns=MON)}


def subset(data: dict, ids: set) -> dict:
    """Les dades d'unes partides (els cops apunten a la fila del seu Pokémon)."""
    mons = data["pokemon"][data["pokemon"]["id"].isin(ids)]
    hits = data["cops"][data["cops"]["id"].isin(ids)].copy()
    row = pd.Series(np.arange(len(mons)), index=mons.index)
    hits["att"], hits["dfn"] = row[hits["att"]].to_numpy(), row[hits["dfn"]].to_numpy()
    return {"cops": hits.reset_index(drop=True), "ordres": data["ordres"][data["ordres"]["id"].isin(ids)],
            "pokemon": mons.reset_index(drop=True)}


# ------------------------------------------------------------------ dany i habilitats
def fit_damage(data: dict, weights: pd.Series | None = None) -> dict:
    """Freqüència de cada habilitat i desviació del dany de cada espècie. weights: pes de cada partida."""
    hits, mons = data["cops"], data["pokemon"]
    y = np.clip(np.log(hits["real"].to_numpy(float) / hits["previst"].to_numpy(float)), -1.5, 1.5)
    ko = hits["ko"].to_numpy(bool)
    w_hit = np.ones(len(hits)) if weights is None else hits["id"].map(weights).to_numpy(float)
    w_mon = np.ones(len(mons)) if weights is None else mons["id"].map(weights).to_numpy(float)

    # Habilitats candidates de cada Pokémon: la que s'ha vist o les que no s'han pogut descartar.
    index: dict[tuple, int] = {}
    cand = np.full((len(mons), MAX_ABILITIES), -1)
    names: list[list[str]] = []
    for i, (species, known, no) in enumerate(zip(mons["especie"], mons["habilitat"], mons["no"])):
        possible = _possible(species) or [""]         # "": una forma que no és a la dex
        options = [known] if known else [a for a in possible if a not in perfil.ANNOUNCED and a not in no] or possible
        names.append(options[:MAX_ABILITIES])
        for j, a in enumerate(names[-1]):
            cand[i, j] = index.setdefault((species, a), len(index))
        for a in possible:
            index.setdefault((species, a), len(index))
    keys = list(index)
    of_species = pd.factorize(pd.Index([s for s, _ in keys]))[0]
    n_options = np.bincount(of_species)[of_species]
    freq = 1.0 / n_options

    def factors(column: str, who: str) -> np.ndarray:
        """log(factor) del dany de cada cop amb cada candidata."""
        out = np.full((len(hits), MAX_ABILITIES), np.nan)
        for n, (i, f) in enumerate(zip(hits[who], hits[column])):
            for j, a in enumerate(names[i]):
                out[n, j] = math.log(max(f.get(a, 1.0), 1e-3))
        return out

    roles = {"att": factors("f_att", "att"), "dfn": factors("f_dfn", "dfn")}
    row = {r: hits[r].to_numpy() for r in roles}

    # Desviacions: grups d'espècie i categoria, i els mateixos separats per si se sap l'objecte.
    species = mons["especie"].to_numpy()
    general, separate = {}, {}
    for r, cat, seen in (("att", "atac", "att_obj"), ("dfn", "defensa", "dfn_obj")):
        g = pd.MultiIndex.from_arrays([species[row[r]], hits[cat]])
        s = pd.MultiIndex.from_arrays([species[row[r]], hits[cat], hits[seen]])
        general[r], separate[r] = pd.factorize(g), pd.factorize(s)
    parent = {r: pd.Series(general[r][0]).groupby(separate[r][0]).first().to_numpy() for r in roles}
    dev = {r: np.zeros(len(separate[r][1])) for r in roles}
    dev_general = {r: np.zeros(len(general[r][1])) for r in roles}

    def expected(r: str, post: np.ndarray) -> np.ndarray:
        """log del factor d'habilitat mitjà de cada cop."""
        return np.log(np.nansum(post[row[r]] * np.exp(roles[r]), axis=1))

    def posterior(loglik: np.ndarray) -> np.ndarray:
        p = np.where(cand >= 0, freq[cand] * np.exp(np.clip(loglik - loglik.max(1, keepdims=True), -8, 0)), 0.0)
        return p / p.sum(1, keepdims=True)

    post = posterior(np.zeros_like(cand, dtype=float))
    for _ in range(ITERATIONS):
        ability = {r: expected(r, post) for r in roles}
        offset = sum(dev[r][separate[r][0]] for r in roles)
        loglik = np.zeros_like(cand, dtype=float)
        for r, other in (("att", "dfn"), ("dfn", "att")):
            z = (y[:, None] - (offset + ability[other])[:, None] - roles[r]) / SIGMA
            ll = np.where(ko[:, None], norm.logsf(np.clip(z, None, 5)), np.maximum(-0.5 * z * z, -5.0))
            np.add.at(loglik, row[r], np.nan_to_num(ll))
        post = posterior(np.where(cand >= 0, loglik, -np.inf))
        count = np.zeros(len(keys))
        np.add.at(count, cand[cand >= 0], (post * w_mon[:, None])[cand >= 0])
        freq = (count + PRIOR_ABILITY / n_options) / (np.bincount(of_species, count)[of_species] + PRIOR_ABILITY)
        ability = {r: expected(r, post) for r in roles}
        for _ in range(3):
            mu = sum(dev[r][separate[r][0]] + ability[r] for r in roles)
            z = np.clip((y - mu) / SIGMA, -6, 5)
            full = np.where(ko, mu + SIGMA * np.exp(norm.logpdf(z) - norm.logsf(z)), y)
            full = np.clip(full, mu - 0.6, mu + 0.6)
            for r, other in (("att", "dfn"), ("dfn", "att")):
                rest = (full - ability["att"] - ability["dfn"] - dev[other][separate[other][0]]) * w_hit
                g, s = general[r][0], separate[r][0]
                dev_general[r] = np.bincount(g, rest) / (np.bincount(g, w_hit) + PRIOR_HITS)
                dev[r] = ((np.bincount(s, rest) + PRIOR_ITEM * dev_general[r][parent[r]])
                          / (np.bincount(s, w_hit) + PRIOR_ITEM))

    table: dict[str, dict] = {}
    for (name, a), p in zip(keys, freq):
        e = table.setdefault(name, {"habilitats": {}, "atac": {}, "defensa": {}})
        if a:
            e["habilitats"][a] = round(float(p), 4)
    for r, field in (("att", "atac"), ("dfn", "defensa")):
        for (name, cat), g in zip(general[r][1], dev_general[r]):
            table[name][field][cat] = [round(float(g), 4)] * 2
        for (name, cat, seen), d in zip(separate[r][1], dev[r]):
            table[name][field][cat][int(seen)] = round(float(d), 4)
    n = np.bincount(np.concatenate([row["att"], row["dfn"]]), minlength=len(mons))
    for name, k in pd.Series(n).groupby(species).sum().items():
        table[name]["cops"] = int(k)
    return table


# ------------------------------------------------------------------ velocitat
def fit_speed(orders: pd.DataFrame, table: dict, weights: pd.Series | None = None) -> tuple[dict, list]:
    """Freqüència de cada repartiment de velocitat: (per espècie, la mitjana de totes)."""
    ok = [perfil.spread_speeds(a) is not None and perfil.spread_speeds(b) is not None
          for a, b in zip(orders["especie1"], orders["especie2"])]
    orders = orders[ok]
    speeds, allowed, species = [], [], []
    for i in (1, 2):
        value, keep = [], []
        for name, ability, item, lost, mult in zip(*(orders[f"{c}{i}"] for c in
                                                     ("especie", "habilitat", "objecte", "perdut", "mult"))):
            if ability not in mult:                          # la més probable, si en té la meitat o més
                usual = {a: p for a, p in (table.get(name) or {}).get("habilitats", {}).items() if a in mult}
                best = max(usual, key=usual.get, default="")
                ability = best if usual.get(best, 0) >= 0.5 else min(mult, key=mult.get)
            scarf = item == "choicescarf"
            value.append(perfil.spread_speeds(name) * mult[ability] / (1.5 if scarf else 1.0))
            keep.append(perfil.SCARF if scarf else ~perfil.SCARF if (item or lost or "-Mega" in name)
                        else np.ones(len(perfil.SPREADS), dtype=bool))
        speeds.append(np.array(value))
        allowed.append(np.array(keep))
        species.append(orders[f"especie{i}"].to_numpy())
    codes, names = pd.factorize(np.concatenate(species))
    first, second = codes[:len(orders)], codes[len(orders):]
    trick = orders["trick_room"].to_numpy(bool)
    a, b = speeds[0][:, :, None], speeds[1][:, None, :]
    likely = np.where(np.abs(a - b) < 1e-9, 0.5, (a > b).astype(float))
    likely = 0.02 + 0.96 * np.where(trick[:, None, None], 1 - likely, likely)
    likely = likely * allowed[0][:, :, None] * allowed[1][:, None, :]
    w = np.ones(len(orders)) if weights is None else orders["id"].map(weights).to_numpy(float)
    base = np.array(perfil.SPREADS_DEFAULT)
    freq = np.tile(base, (len(names), 1))
    for _ in range(40):
        joint = freq[first][:, :, None] * freq[second][:, None, :] * likely
        joint *= (w / joint.sum((1, 2)))[:, None, None]
        count = np.zeros_like(freq)
        np.add.at(count, first, joint.sum(2))
        np.add.at(count, second, joint.sum(1))
        total = count.sum(1, keepdims=True)
        base = (freq * np.minimum(total, 200)).sum(0)             # la mitjana de les espècies
        base /= base.sum()
        freq = (count + PRIOR_ORDERS * base) / (total + PRIOR_ORDERS)
    n = np.bincount(np.concatenate([first, second]), minlength=len(names))
    return ({name: {"velocitat": [round(float(x), 4) for x in f], "ordres": int(k)}
             for name, f, k in zip(names, freq, n)}, [round(float(x), 4) for x in base])


def build(data: dict, weights: pd.Series | None = None, note: str = "") -> dict:
    damage = fit_damage(data, weights)
    speed, base = fit_speed(data["ordres"], damage, weights)
    table = {}
    for name in sorted(set(damage) | set(speed)):
        d, s = damage.get(name, {}), speed.get(name, {})
        e = {"especie": name, "cops": d.get("cops", 0), "ordres": s.get("ordres", 0)}
        if e["cops"] < MIN_HITS and e["ordres"] < MIN_ORDERS and not d.get("habilitats"):
            continue
        e.update({"habilitats": d.get("habilitats", {}), "atac": d.get("atac", {}), "defensa": d.get("defensa", {})})
        if e["ordres"] >= MIN_ORDERS:
            e["velocitat"] = s["velocitat"]
        table[to_id(name)] = e
    return {"meta": {"generat": time.strftime("%Y-%m-%d %H:%M"), "partides": note, "cops": int(len(data["cops"])),
                     "ordres": int(len(data["ordres"])), "especies": len(table)},
            "velocitat_base": base, "especies": table}


# ------------------------------------------------------------------ avaluació
_tables: dict = {}


def _init(tables) -> None:
    """Cada procés: les taules que farà servir, per nom."""
    _tables.update(tables or {})
    _set_table(None)


def _set_table(name) -> None:
    """None: sense perfil, l'estimador amb els punts fixos."""
    simulador.SIM_OPTIONS["perfil"] = name is not None
    if name is not None and perfil.table() is not _tables.get(name, name):
        perfil.use(_tables.get(name, name))


def check_game(item):
    """Dany i ordre previstos i reals de cada cop i cada torn, sense i amb el que s'aprèn durant el
    combat (files: què es prova, partida, tipus, i per a cada una de les dues maneres, la predicció)."""
    what, table_name, gid, log = item
    _set_table(table_name)
    cal, out = Calibrador(), []
    with_profile = simulador.SIM_OPTIONS["perfil"]

    def on_hit(h):
        if not h.clean or h.real <= 0 or fixed_damage(h.att, h.dfn, to_id(h.move), {}) is not None:
            return
        pred = damage_fraction(h.att, h.dfn, h.move, h.weather)
        if pred <= 0.01:
            return
        a, d = mon_key(h.att_key, h.att_species), mon_key(h.dfn_key, h.dfn_species)
        own = h.own_stat if with_profile else ""
        learned = pred * cal.correction(a, d, h.physical, own)
        factors = perfil.damage_factors(2 if with_profile else 0)
        ko = [float((p * factors >= h.hp_before - 1e-9).mean()) for p in (pred, learned)]
        out.append(("cop", gid, h.real, h.hp_before, h.hp_after <= 0, pred, learned, *ko))
        cal.observe(a, d, h.physical, pred, h.real, h.hp_before, own_stat=own)

    def on_order(o):
        if not with_profile:                  # el supòsit: el més ràpid, sempre primer
            s = [o.views[k].speed_options(o.weather) for k in (o.first, o.second)]
            p = order_probability(*s, o.trick_room)
            out.append(("ordre", gid, None, None, None, p, p, None, None))
            return
        both = []
        for k in (o.first, o.second):
            values, weights = o.views[k].speed_options(o.weather)
            both.append((mon_key(k, o.species[k]), values, weights))
        now = []
        for k, values, weights in both:
            w = weights * cal.spread_likelihood(k)
            now.append((values, w / w.sum()))
        out.append(("ordre", gid, None, None, None, order_probability(*(x[1:] for x in both), o.trick_room),
                    order_probability(*now, o.trick_room), None, None))
        cal.observe_order(*both, o.trick_room)

    try:
        tracker = HitTracker(on_hit, on_order=on_order)
        for line in log.split("\n"):
            tracker.feed(line)
        tracker.close()
    except Exception:  # noqa: BLE001
        return []
    return [(what, *row) for row in out]


CHECK = ["que", "tipus", "id", "real", "ps", "ko", "fix", "apres", "ko_fix", "ko_apres"]


def check(jobs: list[tuple], tables: dict, workers: int) -> pd.DataFrame:
    """jobs: (què es prova, nom de la taula o None, partida, log)."""
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(tables,)) as pool:
        rows = [r for part in pool.map(check_game, jobs, chunksize=20) for r in part]
    return pd.DataFrame(rows, columns=CHECK)


def scores(d: pd.DataFrame, how: str) -> dict:
    """how: "fix" (sense aprendre) o "apres"."""
    h, o = d[d["tipus"] == "cop"], d[d["tipus"] == "ordre"]
    alive = h[~h["ko"].astype(bool)]
    err = (alive["real"] - alive[how]).astype(float)
    y, p = h["ko"].astype(float), h[f"ko_{how}"].astype(float).clip(0.001, 0.999)
    q = o[how].astype(float)
    slip = q.clip(0.02, 0.98)
    right = np.where((q - 0.5).abs() < 1e-6, 0.5, q > 0.5)
    return {"cops": int(len(h)), "error_dany": round(100 * float(err.abs().mean()), 2),
            "biaix_dany": round(100 * float(err.mean()), 2),
            "ko_brier": round(float(((h[f"ko_{how}"].astype(float) - y) ** 2).mean()), 4),
            "ko_logloss": round(float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()), 4),
            "ordres": int(len(o)), "ordre_encert": round(float(right.mean()), 4),
            "ordre_brier": round(float(((1 - q) ** 2).mean()), 4),
            "ordre_logloss": round(float(-np.log(slip).mean()), 4)}


def fit_all(data: dict, games: pd.DataFrame) -> tuple[dict, dict]:
    """(taules, de quina part és cada partida de M-D). Les dues taules que es guarden i quatre més
    per a la validació creuada: cada una, amb les partides de M-D de les altres tres parts."""
    new = sorted(games.loc[games["format"] == NEW_FORMAT, "id"])
    part = dict(zip(new, np.random.default_rng(3).integers(0, FOLDS, len(new))))
    everything, train = set(games["id"]), set(games.loc[games["particio"] == "entrenament", "id"])
    jobs = {"entrenament": (train, f"{len(train)} d'entrenament"),
            "producte": (everything, f"{len(everything)}: totes, les de M-D amb pes {NEW_FORMAT_WEIGHT}")}
    jobs |= {f"creuada{k}": (everything - {g for g in new if part[g] == k}, "") for k in range(FOLDS)}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "dades.pkl"          # els processos el llegeixen: passar-les a cada un és més lent
        pd.to_pickle(data, path)
        with ProcessPoolExecutor(len(jobs)) as pool:
            futures = {name: pool.submit(_fit_one, path, ids, note) for name, (ids, note) in jobs.items()}
            return {name: f.result() for name, f in futures.items()}, part


def _fit_one(path: Path, ids: set, note: str) -> dict:
    data = subset(pd.read_pickle(path), ids)
    weights = pd.Series({g: float(NEW_FORMAT_WEIGHT if g.startswith(NEW_FORMAT) else 1) for g in ids})
    return build(data, weights, note)


def evaluate(games: pd.DataFrame, tables: dict, part: dict, workers: int) -> dict:
    logs = load_logs(set(games.loc[games["particio"].isin(["validacio", "prova"]), "id"]))
    jobs, sizes = [], {}
    for name in ("validacio", "prova"):
        ids = [g for g in games.loc[games["particio"] == name, "id"] if g in logs]
        sizes[name] = len(ids)
        jobs += [((name, "suposit"), None, g, logs[g]) for g in ids]
        jobs += [((name, "perfil"), "entrenament", g, logs[g]) for g in ids]
        if name == "prova" and part:
            jobs += [((name, "perfil_md"), f"creuada{part[g]}", g, logs[g]) for g in ids]
    d = check(jobs, tables, workers)
    out = {}
    for (name, what), x in d.groupby("que"):
        r = out.setdefault(name, {"partides": sizes[name]})
        if what != "perfil_md":
            r[what] = scores(x, "fix")
        r["perfil_md" if what == "perfil_md" else f"{what}_apres"] = scores(x, "apres")
    return out


ROWS = (("suposit", "Punts fixos per a tothom"), ("suposit_apres", "Punts fixos + aprendre durant el combat"),
        ("perfil", "Perfil de l'espècie"), ("perfil_apres", "Perfil + aprendre durant el combat"),
        ("perfil_md", "Perfil també amb partides de M-D (validació creuada) + aprendre"))


def write_results(res: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    names = {"validacio": "Validació (M-C)", "prova": "Prova (M-D, un format nou)"}
    lines = ["# Perfil de cada espècie: què sol portar el rival", "",
             "Generat amb `python -m aprenentatge.perfil_especie`. Partides que l'ajust no ha vist. Error del dany en "
             "punts de PS; KO i ordre: com més baixos el Brier i la log-loss, millor.", ""]
    for part, title in names.items():
        r = res["avaluacio"][part]
        s = r["suposit"]
        lines += [f"## {title}: {r['partides']} partides, {s['cops']} cops i {s['ordres']} ordres", "",
                  "| | Error del dany | Biaix | KO: Brier | KO: log-loss | Ordre: encert | Ordre: log-loss |",
                  "|---|---|---|---|---|---|---|"]
        for key, label in ROWS:
            s = r.get(key)
            if s:
                lines.append(f"| {label} | {s['error_dany']:.2f} | {s['biaix_dany']:+.2f} | {s['ko_brier']:.4f} | "
                             f"{s['ko_logloss']:.4f} | {100 * s['ordre_encert']:.1f}% | {s['ordre_logloss']:.3f} |")
        lines.append("")
    (RESULTS / "resultats.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--processos", type=int, default=16)
    ap.add_argument("--nomes-avaluar", action="store_true", help="no tornis a ajustar les taules")
    args = ap.parse_args()
    games = pd.read_parquet(GAMES)
    games = games[games["apte"]]
    games = games.assign(format=games["id"].str.rsplit("-", n=1).str[0])
    t0 = time.time()
    tables, part = {}, {}
    if not args.nomes_avaluar:
        tables, part = fit_all(read_games(list(games["id"]), args.processos), games)
        for name, path in perfil.TABLES.items():
            path.write_text(json.dumps(tables[name], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  taula de {name}: {tables[name]['meta']}")
        print(f"  {time.time() - t0:.0f} s")
    res = {"generat": time.strftime("%Y-%m-%d %H:%M"), "avaluacio": evaluate(games, tables, part, args.processos)}
    write_results(res)
    print((RESULTS / "resultats.md").read_text(encoding="utf-8"))
    print(f"  {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
