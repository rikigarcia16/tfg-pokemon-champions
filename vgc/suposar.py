"""Què deu portar un Pokémon del qual no sabem res.

    node vgc/aprenen.js             # els moviments que pot aprendre cada espècie (vgc/dades/aprenen.json)
    python -m vgc.suposar           # ajusta el model i el prova (vgc/dades/suposar.json)

De les espècies que surten als fulls d'equip o als 30 equips de M-D en sabem els conjunts
(vgc/conjunts.py). De la resta, sense això l'agent es pensava que no tenien cap moviment. Aquí una
regressió logística diu com de probable és cada moviment que l'espècie pot aprendre, segons quantes de
les altres que el poden aprendre el porten, si és del seu tipus i com pega comparat amb els seus altres
atacs. Es prova endevinant els moviments de cada espècie coneguda sense haver-la vist.
"""

from __future__ import annotations

import collections
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

from agent import dex
from agent.dex import to_id

APRENEN = Path(__file__).resolve().parent / "dades" / "aprenen.json"
FITXER = Path(__file__).resolve().parent / "dades" / "suposar.json"
# Atacs amb un cost que la seva potència no diu: fan perdre un torn, fan caure qui els fa...
AMB_COST = {
    "hyperbeam", "gigaimpact", "blastburn", "frenzyplant", "hydrocannon", "meteorassault", "rockwrecker", "roaroftime",
    "eternabeam", "prismaticlaser", "explosion", "selfdestruct", "mistyexplosion", "solarbeam", "solarblade", "skyattack",
    "razorwind", "dive", "dig", "fly", "bounce", "phantomforce", "shadowforce", "skullbash", "meteorbeam", "electroshot",
    "focuspunch", "lastresort", "dreameater", "steelbeam", "mindblown", "finalgambit", "beakblast", "shelltrap",
    "futuresight", "doomdesire", "snore", "sleeptalk", "fling", "synchronoise", "belch", "skydrop", "thrash", "outrage",
    "petaldance", "uproar", "rollout", "iceball", "spitup", "counter", "mirrorcoat", "metalburst", "comeuppance", "bide"}
NOMS = ("taxa", "quantes", "atac", "del seu tipus", "potència", "potència dins del tipus", "prioritat", "amb cost")


@lru_cache(maxsize=1)
def _aprenen() -> dict:
    d = json.loads(APRENEN.read_text(encoding="utf-8"))
    return {"especies": {k: [m for m in v.split() if dex.move(m) and m not in ("sleeptalk", "snore")] for k, v in d["especies"].items()},
            "pedres": {k: v.split() for k, v in d["pedres"].items()}}


def aprenen(especie: str) -> list[str]:
    return _aprenen()["especies"].get(to_id(especie.split("-Mega")[0]), [])


def megapedra(especie: str) -> str:
    """La seva megapedra, si en té: qui porta un Pokémon poc vist que megaevoluciona, sol ser per això."""
    return next(iter(_aprenen()["pedres"].get(to_id(especie.split("-Mega")[0]), [])), "")


def _cop(s: dict, m: str) -> float:
    """Com pega l'atac en mans d'aquesta espècie (sense comptar el rival)."""
    mv = dex.move(m)
    if mv["category"] == "Status":
        return 0.0
    encert = mv["accuracy"] / 100 if isinstance(mv["accuracy"], (int, float)) and mv["accuracy"] is not True else 1.0
    atac = s["baseStats"]["atk" if mv["category"] == "Physical" else "spa"]
    return (mv["basePower"] or 0) * encert * atac * (1.5 if mv["type"] in s["types"] else 1.0) * (0.3 if m in AMB_COST else 1.0)


def _files(especie: str, taxes: dict) -> tuple[list[str], list[list[float]]]:
    s = dex.species(especie)
    noms = aprenen(especie)
    cops = {m: _cop(s, m) for m in noms}
    millor = max(cops.values(), default=0) or 1.0
    per_tipus: dict[str, float] = {}
    for m, x in cops.items():
        t = dex.move(m)["type"]
        per_tipus[t] = max(per_tipus.get(t, 1e-9), x)
    out = []
    for m in noms:
        mv = dex.move(m)
        suma, n = taxes.get(m, (0.0, 0))
        taxa = (suma + 0.06) / (n + 2)
        atac = mv["category"] != "Status"
        out.append([math.log(taxa / (1 - min(taxa, 0.97))), min(n, 20) / 20, float(atac), float(atac and mv["type"] in s["types"]),
                    cops[m] / millor, cops[m] / per_tipus[mv["type"]] if atac else 0.0,
                    float(atac and (mv["priority"] or 0) > 0), float(m in AMB_COST)])
    return noms, out


def _tria(noms: list[str], punts: list[float], vistos=(), n: int = 4) -> list[str]:
    """Els n de més puntuació, sense dos atacs del mateix tipus si n'hi ha d'altres de bons."""
    queden = dict(zip(noms, punts))
    out: list[str] = []

    def posa(m):
        out.append(m)
        queden.pop(m, None)
        mv = dex.move(m)
        if mv["category"] != "Status":
            for z in queden:
                if dex.move(z)["category"] != "Status" and dex.move(z)["type"] == mv["type"]:
                    queden[z] *= 0.15
    for m in vistos:
        if dex.move(m) and m not in out:
            posa(m)
    while len(out) < n and queden:
        posa(max(queden, key=queden.get))
    return out[:n]


@lru_cache(maxsize=1)
def _model() -> dict:
    return json.loads(FITXER.read_text(encoding="utf-8"))


def moviments(especie: str, vistos=(), n: int = 4) -> list[str]:
    """Els n moviments més probables d'una espècie desconeguda; els que se li han vist hi són segur."""
    if not FITXER.exists() or not dex.species(especie):
        return list(vistos)[:n]
    d = _model()
    noms, x = _files(especie, d["taxes"])
    punts = [1 / (1 + math.exp(-(d["terme"] + sum(a * b for a, b in zip(d["pesos"], f))))) for f in x]
    return _tria(noms, punts, vistos, n)


# ------------------------------------------------------------------ ajustar-lo i provar-lo
def ajusta() -> dict:
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from vgc.conjunts import conjunts

    c = conjunts()
    usos: dict[str, dict] = {}
    for sid in _aprenen()["especies"]:
        if not (c.especies.get(sid) or {}).get("conjunts") and sid not in c._md:
            continue
        t = c.tots(dex.species(sid)["name"])
        total, u = sum(w for w, _ in t), collections.Counter()
        for w, q in t:
            for m in q["moviments"]:
                u[m] += w / total
        usos[sid] = u

    def taxes(quines) -> dict:
        out: dict = {}
        for sid in quines:
            for m in aprenen(sid):
                s, n = out.get(m, (0.0, 0))
                out[m] = (s + usos[sid][m], n + 1)
        return out

    def model(quines):
        x, y = [], []
        for sid in quines:                                     # cada espècie, amb les taxes de les altres
            noms, f = _files(sid, taxes([k for k in quines if k != sid]))
            x += f
            y += [usos[sid][m] for m in noms]
        x, y = np.array(x), np.array(y)
        return LogisticRegression(max_iter=2000, C=3).fit(np.r_[x, x], np.r_[np.ones(len(y)), np.zeros(len(y))],
                                                          sample_weight=np.r_[y, 1 - y])
    totes = sorted(usos)
    encerts, simples = [], []
    for k in range(10):
        fora = totes[k::10]
        dins = [s for s in totes if s not in fora]
        mdl, tx = model(dins), taxes(dins)
        for sid in fora:
            noms, f = _files(sid, tx)
            encerts.append(sum(usos[sid][m] for m in _tria(noms, list(mdl.predict_proba(np.array(f))[:, 1]))))
            s = dex.species(sid)
            simples.append(sum(usos[sid][m] for m in _tria(noms, [1e9 if m == "protect" else _cop(s, m) for m in noms])))
    final = model(totes)
    r = {"_nota": "Model per suposar els moviments d'una espècie sense dades (python -m vgc.suposar).",
         "especies": len(totes), "encerts_de_4": round(float(np.mean(encerts)), 2),
         "nomes_potencia": round(float(np.mean(simples)), 2), "noms": list(NOMS),
         "pesos": [round(float(v), 4) for v in final.coef_[0]], "terme": round(float(final.intercept_[0]), 4),
         "taxes": {m: [round(s, 3), n] for m, (s, n) in sorted(taxes(totes).items()) if s > 0}}
    FITXER.write_text(json.dumps(r, ensure_ascii=False).replace(', "taxes"', ',\n "taxes"') + "\n", encoding="utf-8", newline="\n")
    _model.cache_clear()
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = ajusta()
    print(f"{r['especies']} espècies conegudes: dels 4 moviments n'encerta {r['encerts_de_4']} sense haver-la vist "
          f"(només amb la potència i Protect, {r['nomes_potencia']})")
    for e in ("Dondozo", "Tatsugiri", "Regirock", "Latios", "Regice"):
        print(f"  {e}: {', '.join(moviments(e))}; {megapedra(e) or 'sense megapedra'}")
