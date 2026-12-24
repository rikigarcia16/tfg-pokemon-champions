"""Comprova que els torns que juga el motor s'assemblen als de les partides de veritat.

    python -m vgc.validar_motor [--partides 300]

De les partides amb els dos fulls d'equip oberts (se sap tot menys els punts d'estadística), agafa
els torns en què se sap què va fer cada Pokémon, munta la situació com ho fa l'agent
(vgc/situacio.py), juga les mateixes accions amb el motor amb 12 atzars diferents i compara com
queda cada Pokémon amb el que va passar. Serveix per trobar errors en muntar la situació: el que no
quadra gairebé mai és culpa del motor, que és el del joc.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import multiprocessing as mp
import sys

import numpy as np

from agent.dex import to_id
from vgc.conjunts import FORMATS, REPETICIONS, conjunts
from vgc.entrenar import RESULTATS
from vgc.lector import llegeix_log
from vgc.motor import Motor
from vgc.situacio import foto, jugada_feta, situacio

LLAVORS = tuple(range(1, 13))
_MOTOR = None


def tria(accions: list, costat: dict, clau: str) -> str | None:
    """La jugada d'un costat. None si no se sap què volia fer algun dels seus Pokémon."""
    fetes = [jugada_feta(accions, costat, lloc, clau) for lloc in (0, 1) if costat["mons"][lloc]["ps"] > 0]
    return None if None in fetes else ", ".join(fetes)       # els caiguts, el motor els passa tot sol


def casos(linia: str) -> list:
    """[(situació, parella de jugades, foto real del final)] de cada torn que se sap del tot."""
    d = json.loads(linia)
    conj = conjunts()
    out, pendent = [], {}

    def acaba(b, accions):
        if pendent:
            s = pendent.pop("s")
            t1, t2 = (tria(accions[k], s["costats"][k], k) for k in ("p1", "p2"))
            if t1 is not None and t2 is not None:
                pendent["cas"] = (s, (t1, t2), accions)

    def comenca(b):
        if "cas" in pendent:
            s, t, accions = pendent.pop("cas")
            out.append((d["id"], b.torn - 1, s, t, foto(b), {k: [m.nom if m else None for m in c.camp] for k, c in b.costats.items()}))
        pendent.clear()
        if all(c.full for c in b.costats.values()):
            pendent["s"] = situacio(b, "p1", conj)
    b = llegeix_log(d["log"], en_torn=comenca, en_accions=acaba)
    return out if b.coherent else []


def prova(linia: str) -> dict:
    global _MOTOR
    if _MOTOR is None:
        _MOTOR = Motor(1)
    files, refusades = [], collections.Counter()
    for id_, torn, s, t, real, _ in casos(linia):
        abans = dict(_MOTOR.errors)
        r = _MOTOR.prova(s, [t], LLAVORS).get(0)
        if not r:
            for e, n in _MOTOR.errors.items():
                if n > abans.get(e, 0):
                    refusades[e.split(":", 1)[-1].strip()[:80]] += 1
            continue
        for k in ("p1", "p2"):
            per_forma = {}
            for q in r:
                for x in [y for y in q[k]["camp"] if y] + q[k]["banc"]:
                    per_forma.setdefault(to_id(x[0].split("-Mega")[0])[:9], []).append(x[1])
            for x in [y for y in real[k]["camp"] if y] + [y for y in real[k]["banc"] if y[0]]:
                v = per_forma.get(to_id(x[0].split("-Mega")[0])[:9])
                if v and len(v) == len(LLAVORS):
                    files.append((id_, torn, k, x[0], x[1], float(np.mean(v)), min(v), max(v), t))
    return {"files": files, "refusades": refusades}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--partides", type=int, default=300)
    ap.add_argument("--pitjors", type=int, default=0, help="ensenya els pitjors casos")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    linies = []
    for f in FORMATS:
        path = REPETICIONS / f"{f}.jsonl.gz"
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                linies += [x for x in fh if x.count("|showteam|") >= 2]
    linies = linies[::max(1, len(linies) // a.partides)][:a.partides]
    with mp.Pool(12) as pool:
        res = pool.map(prova, linies, chunksize=4)
    files = [f for r in res for f in r["files"]]
    refusades = sum((r["refusades"] for r in res), collections.Counter())
    real, mitja, mi, ma = (np.array([f[i] for f in files]) for i in (4, 5, 6, 7))
    err = np.abs(real - mitja)
    dins = (real >= mi - 0.06) & (real <= ma + 0.06)
    torns = len({(f[0], f[1]) for f in files})
    r = {"partides": len(linies), "torns": torns, "pokemon": len(files), "refusats": sum(refusades.values()),
         "error_mitja": round(float(err.mean()), 4), "mediana": round(float(np.median(err)), 4),
         "error_mes_de_25": round(float((err > 0.25).mean()), 4), "dins_del_ventall": round(float(dins.mean()), 4),
         "ko_igual": round(float(((real <= 0) == (mitja < 0.02)).mean()), 4),
         "biaix": round(float((real - mitja).mean()), 4)}
    RESULTATS.mkdir(parents=True, exist_ok=True)
    (RESULTATS / "validacio_motor.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(r)
    print("jugades que el motor no accepta:", refusades.most_common(12))
    if a.pitjors:
        for i in np.argsort(-np.where(dins, 0, np.maximum(mi - real, real - ma)))[:a.pitjors]:
            f = files[i]
            print(f"{f[0]} torn {f[1]} {f[2]} {f[3]:22s} real {f[4]:.2f}  motor {f[5]:.2f} [{f[6]:.2f}, {f[7]:.2f}]  {f[8]}")


if __name__ == "__main__":
    main()
