"""Partides de l'agent contra ell mateix, per tenir més dades que les repeticions.

    python -m vgc.autojoc --partides 20000

De repeticions de VGC només en tenim 3.799, totes de Reg M-C i jugades per pocs comptes. Aquí
els dos costats juguen com la política (a cada torn, una jugada a l'atzar segons com de probable és que
la fes un bon jugador), amb els 30 equips de Reg M-D. La meitat de vegades es canvien d'un a tres
Pokémon per uns d'altres equips, perquè el model no aprengui només aquests equips.

De cada partida en desa qui va guanyar i, de cada decisió, la situació sencera tal com la veia qui decidia
(la foto de vgc/situacio.py). Amb --fora 10 els últims deu equips no hi juguen: així es pot mesurar l'agent
amb equips que el model no ha vist mai. Es queda a l'ordinador, com les repeticions:
aprenentatge/dades/vgc/autojoc_*.jsonl.gz.
"""

from __future__ import annotations

import argparse
import gzip
import json
import multiprocessing as mp
import random
import sys
import time

from vgc.banc import ajustos, equips
from vgc.entrenar import ARREL, DADES

PER_DEFECTE = ("cerca=False", "mostreig=1.0", "previa=barreja")
_EINES: dict = {}


def equip_variat(rng: random.Random, tots: dict, nom: str) -> list[dict]:
    """L'equip, la meitat de vegades amb 1-3 Pokémon canviats per uns d'altres equips (sense repetir
    espècie ni objecte, com demana el format)."""
    e = [dict(m) for m in tots[nom]]
    if rng.random() < 0.5:
        return e
    altres = [m for k, x in tots.items() if k != nom for m in x]
    for i in rng.sample(range(len(e)), rng.randint(1, 3)):
        for _ in range(30):
            m = rng.choice(altres)
            resta = [x for j, x in enumerate(e) if j != i]
            if all(x["especie"].split("-")[0] != m["especie"].split("-")[0] and (x["objecte"] != m["objecte"] or not m["objecte"]) for x in resta):
                e[i] = dict(m)
                break
    rng.shuffle(e)
    return e


def _curta(f: dict) -> dict:
    """La foto sense decimals que no diuen res."""
    mon = lambda x: x and [x[0], round(x[1], 3), *x[2:]]
    return {**f, **{k: {**f[k], "camp": [mon(x) for x in f[k]["camp"]], "banc": [mon(x) for x in f[k]["banc"]]} for k in ("p1", "p2")}}


def _tanda(args) -> list[tuple]:
    """n partides seguides (una tanda per procés i crida): [(número, línia de JSON)]."""
    conf, noms, llavor, n = args
    if _EINES.get("conf") != conf:
        from vgc.arena import Arena, Jugador
        from vgc.cervell import Cervell
        c1 = Cervell(ajustos(list(conf)))
        c2 = Cervell(ajustos(list(conf)), motor=c1.motor, valor=c1.valor, politica=c1.politica)
        _EINES.update(conf=conf, arena=Arena(), j=(Jugador(c1), Jugador(c2)), equips=equips())
    rng = random.Random(llavor)
    tots, (j1, j2) = _EINES["equips"], _EINES["j"]
    out = []
    for k in range(n):
        a, b = rng.sample(noms, 2)
        for i, j in enumerate((j1, j2)):
            j.cervell.rng = random.Random(llavor * 1000 + 2 * k + i)
        r = _EINES["arena"].combat(j1, equip_variat(rng, tots, a), j2, equip_variat(rng, tots, b), llavor * 1000 + k, max_torns=40)
        if not r["guanya"]:
            continue
        num = llavor * 1000 + k
        out.append((num, json.dumps({"id": num, "equips": [a, b], "guanya": r["guanya"], "p1": [_curta(f) for f in j1.cervell.fotos],
                                     "p2": [_curta(f) for f in j2.cervell.fotos]}, separators=(",", ":"))))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--partides", type=int, default=2000)
    ap.add_argument("--processos", type=int, default=12)
    ap.add_argument("--llavor", type=int, default=1)
    ap.add_argument("--nom", default="politica")
    ap.add_argument("--fora", type=int, default=0, help="els últims N equips no hi juguen (per provar l'agent amb equips nous)")
    ap.add_argument("--darrers", type=int, default=0, help="només hi juguen els últims N equips (per mesurar el model)")
    ap.add_argument("--ajustos", nargs="*", default=list(PER_DEFECTE))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    noms = sorted(equips())
    noms = noms[-a.darrers:][:len(noms) - a.fora]
    n = 20
    tasques = [(tuple(a.ajustos), noms, a.llavor * 100_000 + i, n) for i in range((a.partides + n - 1) // n)]
    t, parts = time.time(), []
    with mp.Pool(a.processos) as pool:
        for i, r in enumerate(pool.imap_unordered(_tanda, tasques)):
            parts += r
            if (i + 1) % max(1, len(tasques) // 10) == 0:
                print(f"{(i + 1) * n} partides, {time.time() - t:.0f} s", flush=True)
    DADES.mkdir(parents=True, exist_ok=True)
    path = DADES / f"autojoc_{a.nom}.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="\n") as fh:
        fh.writelines(x + "\n" for _, x in sorted(parts))
    print(f"{len(parts)} partides, {time.time() - t:.0f} s → {path.relative_to(ARREL)}")


if __name__ == "__main__":
    main()
