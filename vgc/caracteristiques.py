"""De la situació d'un combat de dobles als números que veu el model de victòria.

Hi entren les fotos (vgc/situacio.py: foto) de les repeticions, per entrenar-lo, i les dels torns
que prova el motor de Showdown, per jugar: és la mateixa funció, i per això el model veu en joc el
mateix que va veure en entrenar-se.

Dos jugadors, dues mirades: vector(foto, "p1") i vector(foto, "p2") són els mateixos números amb
"jo" i "riv" canviats. L'ordre dels dos llocs del camp no importa mai.

El dany entre dos Pokémon és el dels conjunts que solen portar (vgc/conjunts.py) amb l'estimador
de l'agent d'individuals: es calcula un cop per parella d'espècies i es desa. exclou són els equips
de teams/vgc que no es poden tenir en compte: al banc de proves, el del rival.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from poke_env.battle import Weather

from agent import dex
from agent.estimator import View, damage_fraction
from vgc.conjunts import conjunts
from vgc.situacio import _habilitat, forma

AREA = ("allAdjacentFoes", "allAdjacent")        # a dobles, si toquen dos objectius, el 75% del dany
TEMPS = {"sunnyday": Weather.SUNNYDAY, "desolateland": Weather.DESOLATELAND, "raindance": Weather.RAINDANCE,
         "primordialsea": Weather.PRIMORDIALSEA, "sandstorm": Weather.SANDSTORM, "snowscape": Weather.SNOWSCAPE,
         "snow": Weather.SNOWSCAPE, "hail": Weather.HAIL, "deltastream": Weather.DELTASTREAM}
PANTALLA = 2 / 3                                 # Reflect i Light Screen a dobles
UN_SOL_COP = ("fakeout", "firstimpression", "explosion", "selfdestruct", "mistyexplosion", "memento",
              "finalgambit", "fissure", "guillotine", "horndrill", "sheercold")
LENTS = ("hyperbeam", "gigaimpact", "meteorbeam", "electroshot", "solarbeam", "solarblade", "skyattack", "phantomforce",
         "fly", "dig", "dive", "bounce", "shadowforce", "focuspunch", "meteorassault", "blastburn", "frenzyplant",
         "hydrocannon", "rockwrecker", "roaroftime", "prismaticlaser", "eternabeam")
TRABAT = ("encore", "taunt", "disable", "torment", "imprison", "healblock", "throatchop")
DEGOTEIG = ("leechseed", "saltcure", "curse", "partiallytrapped", "syrupbomb")


def mult(n: int) -> float:
    return (2 + n) / 2 if n >= 0 else 2 / (2 - n)


# ------------------------------------------------------------------ conjunts típics
@lru_cache(maxsize=None)
def _tipics(especie: str, exclou: tuple = ()) -> tuple:
    """((pes, conjunt), ...): els tres conjunts més habituals. D'una mega, els que en porten la pedra."""
    nom = forma(especie)
    tots = conjunts(exclou).tots(nom)
    if "-Mega" in nom:
        tots = [(w, c) for w, c in tots if dex.mega_species(c["especie"], c["objecte"]) == nom] or tots
    tots = tots[:3]
    total = sum(w for w, _ in tots)
    return tuple((w / total, c) for w, c in tots)


@lru_cache(maxsize=None)
def _vistes(especie: str, terreny: str, exclou: tuple = ()) -> tuple:
    nom = forma(especie)
    e = dex.species(nom)
    out = []
    for w, c in _tipics(especie, exclou):
        stats = dex.set_stats(nom, c["punts"], c["natura"], c["especie"]) if e else None
        if stats is None:
            continue
        out.append((w, View(species=nom, types=list(e["types"]), stats=stats, hp_frac=1.0, item=c["objecte"] or None,
                            ability=_habilitat(nom, c["habilitat"]), moves=c["moviments"], terrain=terreny)))
    return tuple(out)


@lru_cache(maxsize=None)
def velocitats(especie: str, exclou: tuple = ()) -> tuple:
    """((pes, velocitat), ...) amb la Choice Scarf ja comptada."""
    return tuple((w, v.stats["spe"] * (1.5 if v.item == "choicescarf" else 1.0)) for w, v in _vistes(especie, "", exclou)) \
        or ((1.0, 100.0),)


@lru_cache(maxsize=None)
def cops(att: str, dfn: str, temps: str, terreny: str, exclou: tuple = ()) -> tuple:
    """El millor cop d'att contra dfn, en fraccions de la vida màxima i comptant la precisió:
    (físic, especial, físic que toca els dos rivals, ídem especial, amb prioritat físic, ídem especial)."""
    out = [0.0] * 6
    rivals = _vistes(dfn, terreny, exclou)
    if not att or not rivals:
        return tuple(out)
    d = rivals[0][1]
    clima = {TEMPS[temps]: 1} if temps in TEMPS else {}
    for w, a in _vistes(att, terreny, exclou):
        millor = [0.0] * 6
        for m in a.moves:
            mv = dex.move(m)
            if mv is None or mv["category"] == "Status" or m in UN_SOL_COP:
                continue
            f = damage_fraction(a, d, m, clima)
            precisio = mv["accuracy"]
            f *= 1.0 if precisio is True or not precisio else min(1.0, precisio / 100)
            if m in LENTS:
                f *= 0.6
            k = 0 if mv["category"] == "Physical" else 1
            if mv["target"] in AREA:
                f *= 0.75
                millor[2 + k] = max(millor[2 + k], f)
            millor[k] = max(millor[k], f)
            if mv["priority"] > 0 or (m == "grassyglide" and terreny == "grassyterrain"):
                millor[4 + k] = max(millor[4 + k], f)
        out = [x + w * y for x, y in zip(out, millor)]
    return tuple(out)


@lru_cache(maxsize=None)
def fa_fake_out(especie: str, exclou: tuple = ()) -> float:
    return sum(w for w, c in _tipics(especie, exclou) if "fakeout" in c["moviments"])


@lru_cache(maxsize=None)
def pot_mega(especie: str, exclou: tuple = ()) -> float:
    return sum(w for w, c in _tipics(especie, exclou) if dex.mega_species(c["especie"], c["objecte"])) if especie else 0.0


# ------------------------------------------------------------------ un costat
COSTAT = ("vius", "ps", "camp", "ps_camp", "ps_min", "mega_viva", "mega_per_fer", "adormits", "paralitzats", "cremats",
          "enverinats", "b_def", "b_vel", "tailwind", "pantalla_f", "pantalla_e", "fakeout", "protegits", "substitut",
          "perish", "trabats", "degoteig", "trampes", "b_atac", "amagats")
PARELLA = ("dany", "ko", "ko_entre_dos", "ko_abans", "prioritat", "banc_dany", "banc_rep")
COMUNES = ("torn", "vel", "vel_base", "trickroom", "cursa")
NOMS = [f"{q}_{c}" for c in COSTAT + PARELLA for q in ("jo", "riv", "dif")] + list(COMUNES)


def _costat(c: dict, exclou: tuple) -> list[float]:
    camp = [x for x in c["camp"] if x]
    banc = [x for x in c["banc"] if x[1] > 0]
    tots = camp + banc
    cond = c["c"]
    ps_camp = sum(x[1] for x in camp)
    n = dict.fromkeys(("slp", "par", "brn", "psn"), 0.0)
    for x in tots:
        e = {"frz": "slp", "tox": "psn"}.get(x[2], x[2])
        if e in n:
            n[e] += 1
    volatils = [v for x in camp for v in x[4]]
    aurora = cond.get("auroraveil", 0)
    return [c["vius"], ps_camp + sum(x[1] for x in banc), len(camp), ps_camp, min((x[1] for x in camp), default=0.0),
            float(any("-Mega" in x[0] for x in tots)),
            0.0 if c["mega"] else min(1.0, sum(pot_mega(x[0], exclou) for x in tots if x[0])),
            n["slp"], n["par"], n["brn"], n["psn"],
            sum(x[3][1] + x[3][3] for x in camp) / 2, sum(x[3][4] for x in camp),
            cond.get("tailwind", 0), max(cond.get("reflect", 0), aurora), max(cond.get("lightscreen", 0), aurora),
            sum(fa_fake_out(x[0], exclou) for x in camp if x[5]), sum(min(2, x[6]) for x in camp),
            sum(v == "substitute" for v in volatils), sum(4 - x[7] for x in camp if x[7]),
            sum(v in TRABAT for v in volatils), sum(v in DEGOTEIG for v in volatils) + 0.5 * sum(v in ("confusion", "yawn") for v in volatils),
            cond.get("spikes", 0) + cond.get("stealthrock", 0) + cond.get("toxicspikes", 0) + cond.get("stickyweb", 0),
            sum(max(x[3][0], x[3][2]) for x in camp), sum(not x[0] for x in banc)]


def _mal(att: list, dfn: list, cond: dict, temps: str, terreny: str, exclou: tuple = ()) -> tuple[float, float, float]:
    """(millor cop, millor cop que toca els dos, millor cop amb prioritat) d'un Pokémon del camp a un altre."""
    f, e, fa, ea, fp, ep = cops(att[0], dfn[0], temps, terreny, exclou)
    a, d = att[3], dfn[3]
    aurora = "auroraveil" in cond
    kf = mult(a[0]) / mult(d[1]) * (0.5 if att[2] == "brn" else 1.0) * (PANTALLA if aurora or "reflect" in cond else 1.0)
    ke = mult(a[2]) / mult(d[3]) * (PANTALLA if aurora or "lightscreen" in cond else 1.0)
    viu = 0.3 if att[2] in ("slp", "frz") else 0.88 if att[2] == "par" else 1.0
    if "substitute" in dfn[4]:
        viu *= 0.6
    return max(f * kf, e * ke) * viu, max(fa * kf, ea * ke) * viu, max(fp * kf, ep * ke) * viu


def _abans(a: list, ta: bool, b: list, tb: bool, tr: bool, base: bool = False, exclou: tuple = ()) -> float:
    """Probabilitat que a es mogui abans que b."""
    ka = (0.5 if a[2] == "par" else 1.0) * mult(a[3][4]) * (2 if ta and not base else 1)
    kb = (0.5 if b[2] == "par" else 1.0) * mult(b[3][4]) * (2 if tb and not base else 1)
    p = 0.0
    for wa, va in velocitats(a[0], exclou):
        for wb, vb in velocitats(b[0], exclou):
            x, y = va * ka, vb * kb
            p += wa * wb * (0.5 if x == y else float(x > y))
    return 1 - p if tr and not base else p


def _atac(jo: dict, riv: dict, foto: dict, tr: bool, ex: tuple) -> tuple[list[float], float, float]:
    """El que pot fer el costat jo aquest torn, i qui es mou abans (amb els efectes i sense)."""
    temps, terreny = foto["temps"], foto["terreny"]
    meus, seus = [x for x in jo["camp"] if x], [x for x in riv["camp"] if x]
    ps = [y[1] for y in seus]
    mal = [[_mal(x, y, riv["c"], temps, terreny, ex) for y in seus] for x in meus]
    ta, tb = "tailwind" in jo["c"], "tailwind" in riv["c"]
    dany = sum(max(max((min(m[0], h) for m, h in zip(fila, ps)), default=0.0),
                   sum(min(m[1], h) for m, h in zip(fila, ps))) for fila in mal)
    ko = ko2 = abans = pri = 0.0
    for j, h in enumerate(ps):
        col = [fila[j] for fila in mal]
        ko += any(m[0] >= h for m in col)
        ko2 += sum(m[0] for m in col) >= h
        abans += max((_abans(meus[i], ta, seus[j], tb, tr, exclou=ex) if m[2] < h else 1.0 for i, m in enumerate(col) if m[0] >= h),
                     default=0.0)
        pri += max((min(1.0, m[2] / h) for m in col), default=0.0)
    banc = [x for x in jo["banc"] if x[1] > 0 and x[0]]
    bd = br = math.nan
    if banc and seus:
        neutre = [0] * 7
        fitxes = [[x[0], x[1], x[2], neutre, (), 1, 0, 0] for x in banc]
        bd = sum(max(min(1.0, _mal(x, y, riv["c"], temps, terreny, ex)[0]) for y in seus) for x in fitxes) / len(fitxes)
        br = sum(max(min(1.0, _mal(y, x, jo["c"], temps, terreny, ex)[0] / x[1]) for y in seus) for x in fitxes) / len(fitxes)
    parells = [(x, y) for x in meus for y in seus]
    v = sum(_abans(x, ta, y, tb, tr, exclou=ex) for x, y in parells) / len(parells) if parells else 0.5
    vb = sum(_abans(x, ta, y, tb, tr, True, ex) for x, y in parells) / len(parells) if parells else 0.5
    return [min(dany, sum(ps)), ko, ko2, abans, pri, bd, br], v, vb


def parells(foto: dict, exclou: tuple = ()) -> tuple[np.ndarray, np.ndarray]:
    """Els vectors de la situació vista per p1 i per p2."""
    a, b = foto["p1"], foto["p2"]
    tr = bool(foto["tr"])
    ca, cb = _costat(a, exclou), _costat(b, exclou)
    pa, v, vb = _atac(a, b, foto, tr, exclou)
    pb, _, _ = _atac(b, a, foto, tr, exclou)
    fa, fb = ca + pa, cb + pb
    # Torns que aguantaria cadascú si tots dos piquessin sempre igual.
    cursa = math.log((fa[1] + 0.05) / (pb[0] + 0.08)) - math.log((fb[1] + 0.05) / (pa[0] + 0.08))
    t = min(foto["torn"], 20)
    x1, x2 = [], []
    for p, q in zip(fa, fb):
        x1 += (p, q, p - q)
        x2 += (q, p, q - p)
    x1 += (t, v, vb, foto["tr"], cursa)
    x2 += (t, 1 - v, 1 - vb, foto["tr"], -cursa)
    return np.array(x1, dtype=np.float32), np.array(x2, dtype=np.float32)


# Més d'això no pot anar mai pitjor (1) o millor (-1). Ajuda el model, que té poques partides, i fa
# que comparar dues situacions que només es diferencien en la vida doni sempre el que toca.
_MES = ("vius", "ps", "camp", "ps_camp", "ps_min", "b_atac", "b_def", "b_vel", "tailwind", "pantalla_f", "pantalla_e", "substitut",
        "dany", "ko", "ko_entre_dos", "ko_abans", "prioritat", "banc_dany")
_MENYS = ("adormits", "paralitzats", "cremats", "enverinats", "perish", "trabats", "degoteig", "trampes", "banc_rep")


def monotones() -> tuple:
    c = {}
    for signe, noms in ((1, _MES), (-1, _MENYS)):
        for f in noms:
            c[f"jo_{f}"], c[f"riv_{f}"], c[f"dif_{f}"] = signe, -signe, signe
    c["cursa"] = 1
    return tuple(c.get(k, 0) for k in NOMS)
