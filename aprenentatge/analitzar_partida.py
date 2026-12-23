"""Explica com ha anat una partida torn a torn: probabilitat de guanyar, moments clau i sort.

    python -m aprenentatge.analitzar_partida gen9championsbssregmd-2723448562
    python -m aprenentatge.analitzar_partida https://replay.pokemonshowdown.com/gen9championsbssregmd-2723448562
    python -m aprenentatge.analitzar_partida partida.json        (o un .log amb el text del log)
    python -m aprenentatge.analitzar_partida <id> --json         (sortida en JSON)

Busca la repetició a les dades descarregades i, si no hi és, la demana a
replay.pokemonshowdown.com (només repeticions públiques).

Dues parts:
  - Moments clau: el canvi de probabilitat d'un torn inclou la decisió del jugador, la del
    rival i l'atzar (results/precisio/resultats.md). Diu ON s'ha guanyat o perdut la partida,
    no QUI s'ha equivocat.
  - Decisions: cada acció, i qui entra després d'un KO, comparats amb les alternatives de la mateixa
    situació (aprenentatge/simulador.py, aprenentatge/qualitat.py), mirant dos torns. Aquí la sort no
    hi entra, i sí que es pot parlar de les millors decisions i de les més costoses. El dany es
    corregeix amb el que s'ha vist dels cops anteriors de la partida (agent/inferencia.py);
    --sense-aprendre es queda amb el que cada espècie sol portar.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd

from agent import rival
from aprenentatge.parser import parse_log
from aprenentatge.precisio import analyse_game, game_accuracy, load_model, win_p1
from aprenentatge.qualitat import evaluate_game, evaluate_split

ROOT = Path(__file__).resolve().parent.parent
REPLAYS = ROOT / "aprenentatge" / "dades" / "replays"
REPLAY_URL = "https://replay.pokemonshowdown.com/{}.json"
PROCESSOS = min(6, max(1, (os.cpu_count() or 2) // 3))       # per a una sola partida
PARALLEL_TURNS = 4            # amb menys torns, engegar els processos triga més que fer la feina


def find_replay(arg: str) -> dict:
    path = Path(arg)
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            return json.loads(text)
        return {"id": path.stem, "log": text}
    m = re.search(r"([a-z0-9]+-\d+)(?:-[a-z0-9]+pw)?/?$", arg.strip())
    if not m:
        raise SystemExit(f"No entenc '{arg}': cal un identificador, un enllaç o un fitxer")
    rid = m.group(1)
    fmt = rid.rsplit("-", 1)[0]
    local = REPLAYS / f"{fmt}.jsonl.gz"
    if local.exists():
        with gzip.open(local, "rt", encoding="utf-8") as fh:
            for line in fh:
                if f'"{rid}"' in line[:80]:
                    return json.loads(line)
    req = urllib.request.Request(REPLAY_URL.format(rid), headers={"User-Agent": "tfg-replay-analyser"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def analyse(rec: dict, model=None, learn: bool = True, detail=None, facts=None, teams: dict | None = None,
            choices: dict | None = None, me: str = "", processos: int = 1) -> dict:
    """detail, facts, teams, choices i me: els mateixos que a qualitat.evaluate_game (camps de més per a cada
    decisió; equips complets i tries dels jugadors, si se saben; el jugador de l'informe). Amb me, 'valors'
    té el que se sap de cada torn seu, jutjat o no. processos: entre quants es reparteixen les decisions."""
    b = parse_log(rec["log"])
    if not b.rows:
        raise SystemExit("La partida no té cap torn (es va acabar a la vista prèvia)")
    rows = pd.DataFrame(b.rows)
    for side in ("p1", "p2"):
        for k in ("crits", "fallades", "bloquejat"):
            col = f"{side}_sort_{k}"
            if col not in rows:
                rows[col] = 0
    model = model or load_model()
    win = win_p1(rows, model)
    res = analyse_game(rows, win, b.winner, b.ending)
    kw = dict(learn=learn, detail=detail, facts=facts, teams=teams, choices=choices, me=me)
    if processos > 1 and len(b.rows) >= PARALLEL_TURNS:
        out = evaluate_split(rec.get("id", ""), rec["log"], min(processos, len(b.rows)), **kw)
    else:
        out = evaluate_game(rec.get("id", ""), rec["log"], model, **kw)
    res["decisions"] = [d for d in out if d.get("jutjada", True)]
    res["valors"] = {d["torn"]: d for d in out if d["costat"] == me and not d["entrada"]}
    for side in ("p1", "p2"):
        d = [x for x in res["decisions"] if x["costat"] == side]
        res["resum"][side]["decisions"] = {
            "jutjades": len(d),
            "precisio": round(game_accuracy([x["precisio"] for x in d], [1.0] * len(d)), 1) if d else None,
            "millor_opcio": round(sum(x["es_la_millor"] for x in d) / len(d), 3) if d else None,
            "perdua_mitjana": round(sum(x["perdua"] for x in d) / len(d), 2) if d else None,
        }
    res["partida"] = {"id": rec.get("id", ""), "format": rec.get("format", ""),
                      "p1": b.sides["p1"].name, "p2": b.sides["p2"].name,
                      "rating_p1": b.sides["p1"].rating, "rating_p2": b.sides["p2"].rating,
                      "guanyador": b.winner, "finalitzacio": b.ending}
    return res


def _action(a: str) -> str:
    if not a:
        return "—"
    kind, _, what = a.partition(":")
    return {"move": what, "switch": "→ " + what, "cant": "(no pot: " + what + ")"}.get(kind, a)


def show(res: dict) -> None:
    g = res["partida"]
    names = {"p1": g["p1"] or "p1", "p2": g["p2"] or "p2"}
    end = {"normal": "", "forfeit": " (abandona el rival)", "timer": " (per temps)",
           "disconnect": " (desconnexió)"}.get(g["finalitzacio"], f" ({g['finalitzacio']})")
    print(f"\n{g['format']}  {g['id']}")
    print(f"p1 {names['p1']} ({g['rating_p1'] or '?'})  contra  p2 {names['p2']} ({g['rating_p2'] or '?'})")
    print(f"Guanya: {names.get(g['guanyador'], 'ningú')}{end}\n")
    print(f"{'Torn':>4}  {'Win% p1':>7}  {'canvi':>6}  {'acció p1':<20} {'acció p2':<20} notes")
    for t in res["torns"]:
        delta = t["win_p1_despres"] - t["win_p1"]
        notes = []
        for side in ("p1", "p2"):
            if t[side]["mala_sort"]:
                notes.append(f"mala sort de {names[side]}")
        bar = "#" * int(round(t["win_p1"] / 10))
        print(f"{t['torn']:>4}  {t['win_p1']:>6.1f}%  {delta:>+6.1f}  {_action(t['p1']['accio']):<20} "
              f"{_action(t['p2']['accio']):<20} {', '.join(notes)}  {bar}")

    print("\nMoments clau (els torns que més han canviat la partida):")
    key = sorted(res["torns"], key=lambda t: -abs(t["win_p1_despres"] - t["win_p1"]))[:3]
    for t in sorted(key, key=lambda t: t["torn"]):
        d = t["win_p1_despres"] - t["win_p1"]
        who = "p1" if d > 0 else "p2"
        luck = " Hi ha hagut atzar en contra de l'altre jugador." if t["p2" if who == "p1" else "p1"]["mala_sort"] else ""
        print(f"  Torn {t['torn']}: {names[who]} passa del {t['win_p1'] if who == 'p1' else 100 - t['win_p1']:.0f}% "
              f"al {t['win_p1_despres'] if who == 'p1' else 100 - t['win_p1_despres']:.0f}% "
              f"({_action(t['p1']['accio'])} / {_action(t['p2']['accio'])}).{luck}")

    print("\nDecisions més costoses (cada acció comparada amb les alternatives de la mateixa situació):")
    worst = sorted((d for d in res["decisions"] if d["perdua"] >= 2), key=lambda d: -d["perdua"])[:5]
    if not worst:
        print("  Cap decisió perd més de 2 punts de Win% respecte de la millor opció.")
    for d in sorted(worst, key=lambda d: (d["torn"], d["entrada"])):
        after = " (després del KO)" if d["entrada"] else ""
        print(f"  Torn {d['torn']}{after}, {names[d['costat']]}: {d['triada']} ({d['valor_triada']:.0f}%); "
              f"la millor era {d['millor']} ({d['valor_millor']:.0f}%), -{d['perdua']:.0f} punts")

    print("\nResum per jugador:")
    for side in ("p1", "p2"):
        s = res["resum"][side]
        dec = s["decisions"]
        if dec["jutjades"]:
            print(f"  {names[side]}: precisió de les decisions {dec['precisio']:.0f} "
                  f"({dec['jutjades']} decisions, tria la millor opció el {dec['millor_opcio']:.0%}, "
                  f"perd {dec['perdua_mitjana']:.1f} punts per decisió)")
        acc = "—" if s["precisio"] is None else f"{s['precisio']:.0f}"
        n = s["torns_mala_sort"]
        print(f"      precisió a l'estil de Lichess {acc} (mesura sobretot el resultat), "
              f"{n} {'torn' if n == 1 else 'torns'} amb mala sort")


def main():
    ap = argparse.ArgumentParser(description="Analitza una partida torn a torn")
    ap.add_argument("partida", help="identificador, enllaç de replay.pokemonshowdown.com o fitxer")
    ap.add_argument("--json", action="store_true", help="escriu el resultat en JSON")
    ap.add_argument("--sense-aprendre", action="store_true",
                    help="no corregir el dany amb els cops vistos durant la partida (agent/inferencia.py)")
    args = ap.parse_args()
    # Per stderr, perquè la sortida de --json quedi neta; si no, en uns 10 segons no es veu res.
    print(f"Analitzant la partida {args.partida}... (tarda uns segons)", file=sys.stderr, flush=True)
    rival.use("producte")                 # què sol portar cada espècie, amb totes les partides
    res = analyse(find_replay(args.partida), learn=not args.sense_aprendre, processos=PROCESSOS)
    if args.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        show(res)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
