"""Qui es mou primer a les repeticions: encert del supòsit de velocitat de l'estimador.

L'estimador suposa que el rival té la velocitat màxima (32 punts i naturalesa favorable,
estimator.SP_ASSUMED). A les repeticions no se sap la velocitat de cap dels dos, i el supòsit
s'aplica als dos. Per a cada torn en què els dos actius fan un moviment de la mateixa prioritat
(aprenentatge/cops.py, Order), es mira si el que havia de ser més ràpid segons el supòsit (amb
les millores, la paràlisi, Tailwind, Trick Room i les habilitats de temps) és el que es mou
primer. Un empat segons el supòsit compta mig encert.

Ús:
    python -m aprenentatge.validar_ordre [--max 6000]

Escriu results/ordre/resultats.json i resultats.md. Les partides són les mateixes de prova que
fa servir aprenentatge/validar_dany.py (mateixa mostra aleatòria, sense les d'ajust). L'informe no
fa servir aquest supòsit sinó el que sol portar cada espècie: es mesura a
aprenentatge/perfil_especie.py.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aprenentatge.cops import HitTracker
from aprenentatge.validar_dany import FORMATS, TUNING_GAMES, fixed_points, read_replays

OUT = Path(__file__).resolve().parents[1] / "results" / "ordre"
CLOSE = 0.10          # «parells ajustats»: les velocitats suposades es diferencien menys d'un 10%


def game_orders(log: str) -> list[dict]:
    out = []

    def on_order(o):
        s = {k: o.views[k].speed(o.weather) for k in ("p1", "p2")}
        a, b = s[o.first], s[o.second]
        if a == b:
            score = 0.5
        else:
            score = float((a > b) != o.trick_room)
        out.append({"encert": score, "empat_suposit": a == b, "trick_room": o.trick_room,
                    "ajustat": abs(a - b) / max(a, b) < CLOSE if max(a, b) else True,
                    "primer": o.species[o.first], "segon": o.species[o.second]})

    tracker = HitTracker(on_hit=lambda h: None, on_order=on_order)
    for line in log.split("\n"):
        tracker.feed(line)
    return out


def rate(rows: list[dict]) -> dict:
    n = len(rows)
    return {"torns": n, "encert": round(sum(r["encert"] for r in rows) / n, 4) if n else None}


def main():
    ap = argparse.ArgumentParser(description="Encert del supòsit de velocitat amb l'ordre real dels torns")
    ap.add_argument("--max", type=int, default=6000, help="partides de prova (mostra aleatòria)")
    args = ap.parse_args()
    fixed_points()
    games = [r for fmt in FORMATS for r in read_replays(fmt)]
    random.Random(0).shuffle(games)
    games = games[TUNING_GAMES:TUNING_GAMES + args.max]
    rows = []
    for g in games:
        try:
            rows += game_orders(g["log"])
        except Exception:  # noqa: BLE001 - una repetició estranya no ha d'aturar la validació
            continue
    groups = {
        "tots": rows,
        "el supòsit dona empat": [r for r in rows if r["empat_suposit"]],
        "velocitats suposades a menys d'un 10%": [r for r in rows if r["ajustat"] and not r["empat_suposit"]],
        "velocitats suposades a més d'un 10%": [r for r in rows if not r["ajustat"]],
        "amb Trick Room": [r for r in rows if r["trick_room"]],
    }
    res = {"partides": len(games), "grups": {k: rate(v) for k, v in groups.items()}}
    # Espècies que van primer contra el supòsit més sovint (les que solen portar menys velocitat
    # del màxim, o Choice Scarf si guanyen quan no tocava)
    surprise = Counter(r["segon"] for r in rows if r["encert"] == 0 and not r["trick_room"])
    res["mes_lents_del_suposit"] = surprise.most_common(15)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    L = ["# Qui es mou primer: encert del supòsit de velocitat", "",
         f"Generat amb `python -m aprenentatge.validar_ordre`: {res['partides']} partides de prova. "
         "Torns en què els dos actius fan un moviment de la mateixa prioritat (sense Quick Claw ni "
         "habilitats que canviïn la prioritat). Els dos amb el supòsit de l'estimador (32 punts i "
         "naturalesa favorable); un empat compta mig encert.", "",
         "| Torns | Nombre | Encert |", "|---|---|---|"]
    for k, v in res["grups"].items():
        L.append(f"| {k} | {v['torns']} | {v['encert']:.1%} |" if v["torns"] else f"| {k} | 0 | – |")
    L += ["", "Espècies que es mouen després quan el supòsit deia que anirien primer (vegades):", ""]
    L += [f"- {sp}: {n}" for sp, n in res["mes_lents_del_suposit"]]
    (OUT / "resultats.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
