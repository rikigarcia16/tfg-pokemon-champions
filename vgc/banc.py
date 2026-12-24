"""Banc de proves de VGC: l'agent contra altres programes, amb els 30 equips de Reg M-D.

    python -m vgc.banc --rival heuristic --combats 200
    python -m vgc.banc --rival agent --contra cerca=False      # contra una altra versió de l'agent

Cada enfrontament de dos equips es juga dos cops, canviant qui porta cada equip: així un equip bo no
fa semblar bo qui li ha tocat. Els equips i l'atzar surten d'una llavor: dues versions de l'agent
juguen exactament els mateixos enfrontaments i es poden comparar parella a parella.
L'agent no coneix l'equip del rival: al que sap de cada espècie se'n treu l'equip contra què juga.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import multiprocessing as mp
import random
import sys
import time

import numpy as np

from vgc.conjunts import EQUIPS, llegeix_equip
from vgc.entrenar import ARREL

RESULTATS = ARREL / "results" / "vgc"
BOTS = {"atzar": "RandomPlayer", "potencia": "MaxBasePowerPlayer", "heuristic": "SimpleHeuristicsPlayer"}
_EINES: dict = {}


def equips() -> dict[str, list[dict]]:
    return {p.stem: llegeix_equip(p.read_text(encoding="utf-8")) for p in sorted(EQUIPS.glob("vgc*.txt"))}


def ajustos(text: list[str]):
    """["meves=12", "cerca=False"] → Ajustos amb aquests canvis."""
    from vgc.cervell import Ajustos
    camps = {f.name: f for f in dataclasses.fields(Ajustos)}
    canvis = {}
    for x in text:
        k, _, v = x.partition("=")
        assert k in camps, f"No hi ha cap ajust {k}: {', '.join(camps)}"
        canvis[k] = eval(v, {"__builtins__": {}}) if v[:1] in "(0123456789.-TF" else v     # números, True/False i tuples
    return Ajustos(**canvis)


def _prepara(conf: dict) -> dict:
    if _EINES.get("conf") != conf:
        from vgc.arena import Arena, BotPokeEnv, Jugador
        from vgc.cervell import Cervell
        import poke_env.player as pe
        jo = Jugador(Cervell(ajustos(conf["ajustos"])), "Agent")
        if conf["rival"] == "agent":
            altre = Jugador(Cervell(ajustos(conf["contra"]), motor=jo.cervell.motor), "Rival")
        else:
            altre = BotPokeEnv(getattr(pe, BOTS[conf["rival"]]))
        _EINES.update(conf=conf, arena=Arena(), jo=jo, altre=altre, equips=equips())
    return _EINES


def _combat(args) -> dict:
    conf, a, b, llavor, costat = args
    e = _prepara(conf)
    random.seed(llavor * 2 + costat)
    jo, altre = e["jo"], e["altre"]
    jo.exclou = (b,)
    if hasattr(altre, "exclou"):
        altre.exclou = (a,)
    t = time.time()
    # El mateix enfrontament, amb l'agent a p1 o a p2 per no afavorir cap costat.
    if costat == 0:
        r = e["arena"].combat(jo, e["equips"][a], altre, e["equips"][b], llavor, conf["fulls"])
        clau = "p1"
    else:
        r = e["arena"].combat(altre, e["equips"][b], jo, e["equips"][a], llavor, conf["fulls"])
        clau = "p2"
    c = jo.cervell
    return {"a": a, "b": b, "llavor": llavor, "guanya": 1.0 if r["guanya"] == clau else 0.0 if r["guanya"] else 0.5,
            "torns": r["torns"], "segons": round(time.time() - t, 2), "refusades": r["refusades"][clau][:3],
            "avisos": len(c.avisos), "primer_avis": c.avisos[0][:120] if c.avisos else "",
            "decisions": [(d.torn, round(d.ara, 3)) for d in c.decisions], "log": r["log"] if conf.get("log") else None}


def enfrontaments(n: int, llavor: int = 2026, darrers: int = 0) -> list[tuple]:
    """n combats: n/2 parelles d'equips diferents a l'atzar, cadascuna jugada dos cops amb els equips canviats.
    darrers: només amb els últims N equips (els que no han jugat les partides de l'autojoc amb --fora N)."""
    rng = random.Random(llavor)
    noms = sorted(equips())[-darrers:]
    out = []
    for i in range((n + 1) // 2):
        a, b = rng.sample(noms, 2)
        out += [(a, b, 1000 + i, 0), (b, a, 1000 + i, 1)]
    return out[:n]


def interval(files: list[dict], reps: int = 2000) -> tuple[float, float, float]:
    """(% de victòries, IC 95%) tornant a triar les parelles d'enfrontaments."""
    per = {}
    for f in files:
        per.setdefault(f["llavor"], []).append(f["guanya"])
    v = np.array([np.mean(x) for x in per.values()]) * 100
    rng = np.random.default_rng(0)
    m = v[rng.integers(0, len(v), (reps, len(v)))].mean(axis=1)
    return float(v.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def juga(conf: dict, combats: int, processos: int, darrers: int = 0) -> list[dict]:
    tasques = [(conf, *e) for e in enfrontaments(combats, darrers=darrers)]
    with mp.Pool(processos) as pool:
        return list(pool.imap_unordered(_combat, tasques, chunksize=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rival", choices=[*BOTS, "agent"], default="heuristic")
    ap.add_argument("--combats", type=int, default=100)
    ap.add_argument("--processos", type=int, default=12)
    ap.add_argument("--ajustos", nargs="*", default=[], help="canvis a l'agent (cervell.Ajustos): meves=12 nash=0.3")
    ap.add_argument("--contra", nargs="*", default=[], help="els del rival, si és l'agent")
    ap.add_argument("--fulls", action="store_true", help="amb els fulls d'equip oberts")
    ap.add_argument("--darrers", type=int, default=0, help="només amb els últims N equips")
    ap.add_argument("--out", help="nom del fitxer de results/vgc on desar el detall")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    conf = {"rival": a.rival, "ajustos": a.ajustos, "contra": a.contra, "fulls": a.fulls}
    t = time.time()
    files = juga(conf, a.combats, a.processos, a.darrers)
    g, lo, hi = interval(files)
    torns = np.mean([f["torns"] for f in files])
    print(f"{a.rival} {' '.join(a.ajustos) or '(per defecte)'}{' contra ' + ' '.join(a.contra) if a.contra else ''}: {g:.1f}% [{lo:.1f}, {hi:.1f}] "
          f"en {len(files)} combats, {torns:.1f} torns, {np.sum([f['segons'] for f in files]) / sum(max(1, len(f['decisions'])) for f in files):.2f} s per decisió, "
          f"{time.time() - t:.0f} s; refusades {sum(len(f['refusades']) for f in files)} {[x for f in files for x in f['refusades']][:3]}, avisos {sum(f['avisos'] for f in files)} "
          f"{sorted({f['primer_avis'] for f in files if f['primer_avis']})[:3]}")
    if a.out:
        RESULTATS.mkdir(parents=True, exist_ok=True)
        cap = {**conf, "darrers": a.darrers, "combats": len(files), "victories": round(g, 1), "ic95": [round(lo, 1), round(hi, 1)], "torns": round(float(torns), 1)}
        files.sort(key=lambda f: (f["llavor"], f["a"]))
        (RESULTATS / f"{a.out}.json").write_text(
            json.dumps(cap, ensure_ascii=False)[:-1] + ', "detall": [\n' + ",\n".join(json.dumps({k: v for k, v in f.items() if k != "decisions"}) for f in files) + "\n]}\n",
            encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
