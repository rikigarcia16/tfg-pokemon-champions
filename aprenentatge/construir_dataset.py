"""Construeix el dataset d'entrenament a partir de les repeticions descarregades.

    python -m aprenentatge.construir_dataset            # totes les regulacions d'individuals
    python -m aprenentatge.construir_dataset --bot-pic 12

Escriu a aprenentatge/dades/dataset/ (no es versiona: hi ha pseudònims i dades de partides):
  partides.parquet   una fila per partida: regulació, data, jugadors pseudonimitzats, rànquings,
                     guanyador, com acaba, equips, marques de bot i partició
  torns.parquet      una fila per torn: estat públic a l'inici del torn, accions i resultat
  conjunts.parquet   el que s'ha revelat de cada Pokémon (moviments, objecte, habilitat)
  resum.json         xifres del dataset
I una còpia del resum, sense cap dada personal, a results/dataset/resum.md.

Decisions (explicades a notes/2026-12-10_parser_i_dataset.txt):
  - Pseudonimització: HMAC-SHA256 del nom amb una clau aleatòria local (dades/.clau_pseudonims).
    Sense la clau no es pot tornar al nom; amb la mateixa clau, el mateix jugador té sempre el
    mateix pseudònim (cal per limitar partides per compte i per detectar bots).
  - Bots: es marquen, no s'eliminen. 'bot_nom' si el nom conté "bot"; 'bot_ritme' si el compte
    ha començat N partides públiques o més en una hora (per defecte 12; una partida dura uns 7 min).
  - Partició per data, mai per torns: entrenament = M-B i el 85% més antic de M-C; validació =
    el 15% més recent de M-C; prova = M-D (el format vigent).
"""

from __future__ import annotations

import argparse
import bisect
import gzip
import hashlib
import hmac
import json
import secrets
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from aprenentatge.parser import parse_log, revealed_sets, to_id

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "aprenentatge" / "dades"
REPLAYS = DATA / "replays"
OUT = DATA / "dataset"
KEY_FILE = DATA / ".clau_pseudonims"
PUBLIC_SUMMARY = ROOT / "results" / "dataset" / "resum.md"

FORMATS = {
    "gen9championsbssregmb": "M-B",
    "gen9championsbssregmc": "M-C",
    "gen9championsbssregmd": "M-D",
}
VALIDATION_FRACTION = 0.15


def pseudonymiser():
    if not KEY_FILE.exists():
        KEY_FILE.write_text(secrets.token_hex(32), encoding="ascii")
    key = bytes.fromhex(KEY_FILE.read_text(encoding="ascii").strip())

    def pseudo(name: str) -> str:
        return "j_" + hmac.new(key, to_id(name).encode(), hashlib.sha256).hexdigest()[:12]

    return pseudo


def read_replays(fmt: str):
    path = REPLAYS / f"{fmt}.jsonl.gz"
    if not path.exists():
        print(f"  (no hi ha {path.name}, se salta)")
        return
    seen = set()
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec["id"] in seen:
                continue
            seen.add(rec["id"])
            yield rec


def peak_per_hour(times: list[int]) -> int:
    """Màxim de partides començades dins d'una mateixa finestra de 60 minuts."""
    times = sorted(times)
    best = 0
    for i, t in enumerate(times):
        best = max(best, bisect.bisect_right(times, t + 3600) - i)
    return best


def build(bot_peak: int) -> dict:
    pseudo = pseudonymiser()
    games, turns, sets = [], [], []
    t0 = time.time()
    for fmt, reg in FORMATS.items():
        n = 0
        for rec in read_replays(fmt):
            b = parse_log(rec["log"])
            start = b.start_time or rec.get("uploadtime")
            players = {k: s.name or (rec["players"][i] if i < len(rec["players"]) else "")
                       for i, (k, s) in enumerate(b.sides.items())}
            game = {
                "id": rec["id"],
                "regulacio": reg,
                "inici": start,
                "jugador_p1": pseudo(players["p1"]),
                "jugador_p2": pseudo(players["p2"]),
                "rating_p1": b.sides["p1"].rating,
                "rating_p2": b.sides["p2"].rating,
                "guanyador": b.winner or "",
                "finalitzacio": b.ending,
                "coherent": b.coherent,
                "torns": len(b.rows),
                "mida_equip": b.sides["p1"].teamsize if b.started else 0,
                "equip_p1": "/".join(b.sides["p1"].preview),
                "equip_p2": "/".join(b.sides["p2"].preview),
                "portats_p1": "/".join(m.preview_species or m.species for m in b.sides["p1"].mons),
                "portats_p2": "/".join(m.preview_species or m.species for m in b.sides["p2"].mons),
                "bot_nom_p1": "bot" in to_id(players["p1"]),
                "bot_nom_p2": "bot" in to_id(players["p2"]),
                "avisos_parser": len(b.warnings),
            }
            games.append(game)
            win = {"p1": 1, "p2": 0}.get(b.winner)
            for row in b.rows:
                row = {"id": rec["id"], **row, "guanya_p1": win}
                turns.append(row)
            for s in revealed_sets(b):
                s = {"id": rec["id"], **s,
                     "jugador": game[f"jugador_{s['costat']}"],
                     "rating": game[f"rating_{s['costat']}"]}
                sets.append(s)
            n += 1
        print(f"  {reg}: {n} partides llegides")
    print(f"  lectura feta en {time.time() - t0:.0f} s")

    # --- bots pel ritme de joc (per compte, amb totes les regulacions juntes; en segons UNIX)
    times = defaultdict(list)
    for game in games:
        for side in ("p1", "p2"):
            times[game[f"jugador_{side}"]].append(int(game["inici"]))

    g = pd.DataFrame(games)
    g["inici"] = pd.to_datetime(g["inici"], unit="s", utc=True)
    peak = {pl: peak_per_hour(ts) for pl, ts in times.items()}
    count = {pl: len(ts) for pl, ts in times.items()}
    for side in ("p1", "p2"):
        g[f"partides_compte_{side}"] = g[f"jugador_{side}"].map(count)
        g[f"pic_hora_{side}"] = g[f"jugador_{side}"].map(peak)
        g[f"bot_ritme_{side}"] = g[f"pic_hora_{side}"] >= bot_peak
        g[f"bot_{side}"] = g[f"bot_nom_{side}"] | g[f"bot_ritme_{side}"]
    g["amb_bot"] = g["bot_p1"] | g["bot_p2"]

    # --- partició per data
    g["particio"] = "entrenament"
    g.loc[g["regulacio"] == "M-D", "particio"] = "prova"
    mc = g["regulacio"] == "M-C"
    cut = g.loc[mc, "inici"].quantile(1 - VALIDATION_FRACTION)
    g.loc[mc & (g["inici"] > cut), "particio"] = "validacio"

    # --- apte per entrenar: 3 contra 3, amb guanyador, coherent i amb algun torn
    g["apte"] = ((g["mida_equip"] == 3) & g["guanyador"].isin(["p1", "p2"])
                 & g["coherent"] & (g["torns"] > 0))

    t = pd.DataFrame(turns)
    meta = g.set_index("id")[["regulacio", "inici", "particio", "apte", "amb_bot",
                              "rating_p1", "rating_p2", "finalitzacio", "torns"]]
    meta = meta.rename(columns={"torns": "torns_partida"})
    t = t.join(meta, on="id")
    c = pd.DataFrame(sets).join(meta[["regulacio", "inici", "particio", "apte", "amb_bot"]], on="id")

    OUT.mkdir(parents=True, exist_ok=True)
    g.to_parquet(OUT / "partides.parquet", index=False)
    t.to_parquet(OUT / "torns.parquet", index=False)
    c.to_parquet(OUT / "conjunts.parquet", index=False)

    summary = summarise(g, t, c, bot_peak, cut)
    (OUT / "resum.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str),
                                    encoding="utf-8")
    write_public_summary(summary)
    return summary


def summarise(g, t, c, bot_peak, cut) -> dict:
    ok = g[g["apte"]]
    tok = t[t["apte"]]
    accounts = pd.concat([
        g[["jugador_p1", "bot_nom_p1", "bot_ritme_p1"]].set_axis(["j", "nom", "ritme"], axis=1),
        g[["jugador_p2", "bot_nom_p2", "bot_ritme_p2"]].set_axis(["j", "nom", "ritme"], axis=1),
    ]).groupby("j").max()
    return {
        "generat": time.strftime("%Y-%m-%d %H:%M"),
        "partides": len(g),
        "per_regulacio": g["regulacio"].value_counts().to_dict(),
        "finalitzacio": g["finalitzacio"].value_counts().to_dict(),
        "mida_equip": {str(k): v for k, v in g["mida_equip"].value_counts().to_dict().items()},
        "incoherents": int((~g["coherent"]).sum()),
        "avisos_parser": int(g["avisos_parser"].sum()),
        "aptes": len(ok),
        "aptes_per_particio": ok["particio"].value_counts().to_dict(),
        "torns_aptes": len(tok),
        "torns_aptes_per_particio": tok["particio"].value_counts().to_dict(),
        "torns_per_partida_mediana": float(ok["torns"].median()),
        "guanya_p1_aptes": round(float((ok["guanyador"] == "p1").mean()), 4),
        "tall_validacio_mc": str(cut),
        "bots": {
            "llindar_pic_hora": bot_peak,
            "comptes": int(len(accounts)),
            "comptes_bot_nom": int(accounts["nom"].sum()),
            "comptes_bot_ritme": int(accounts["ritme"].sum()),
            "comptes_bot_ritme_sense_nom": int((accounts["ritme"] & ~accounts["nom"]).sum()),
            "partides_amb_bot": int(g["amb_bot"].sum()),
            "partides_aptes_amb_bot": int(ok["amb_bot"].sum()),
            "per_regulacio_pct_amb_bot": (g.groupby("regulacio")["amb_bot"].mean() * 100).round(1).to_dict(),
        },
        "rating": {
            reg: {q: float(v) for q, v in
                  pd.concat([d["rating_p1"], d["rating_p2"]]).dropna().quantile([.5, .9, .99]).items()}
            for reg, d in ok.groupby("regulacio")
        },
        "conjunts_revelats": len(c),
        "especies_diferents": int(c["especie"].nunique()),
    }


def write_public_summary(s: dict) -> None:
    PUBLIC_SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    b = s["bots"]
    lines = [
        "# Resum del dataset de torns",
        "",
        f"Generat {s['generat']} amb `python -m aprenentatge.construir_dataset`. "
        "No conté noms de jugadors ni identificadors de partides.",
        "",
        "| | Valor |",
        "|---|---|",
        f"| Partides llegides | {s['partides']} |",
        f"| Per regulació | {', '.join(f'{k}: {v}' for k, v in sorted(s['per_regulacio'].items()))} |",
        f"| Com acaben | {', '.join(f'{k}: {v}' for k, v in s['finalitzacio'].items())} |",
        f"| Mida d'equip | {', '.join(f'{k}: {v}' for k, v in s['mida_equip'].items())} |",
        f"| Incoherents (estat final ≠ resultat) | {s['incoherents']} |",
        f"| Avisos del parser | {s['avisos_parser']} |",
        f"| Partides aptes (3v3, amb guanyador, coherents) | {s['aptes']} |",
        f"| Aptes per partició | {', '.join(f'{k}: {v}' for k, v in s['aptes_per_particio'].items())} |",
        f"| Torns aptes | {s['torns_aptes']} |",
        f"| Torns per partició | {', '.join(f'{k}: {v}' for k, v in s['torns_aptes_per_particio'].items())} |",
        f"| Mediana de torns per partida | {s['torns_per_partida_mediana']:.0f} |",
        f"| Guanya p1 (aptes) | {s['guanya_p1_aptes']:.1%} |",
        f"| Tall de validació a M-C | {s['tall_validacio_mc'][:16]} |",
        f"| Comptes | {b['comptes']} |",
        f"| Comptes bot pel nom / pel ritme (≥{b['llindar_pic_hora']} partides en 1 h) / pel ritme sense nom | "
        f"{b['comptes_bot_nom']} / {b['comptes_bot_ritme']} / {b['comptes_bot_ritme_sense_nom']} |",
        f"| Partides amb algun bot | {b['partides_amb_bot']} "
        f"({', '.join(f'{k}: {v}%' for k, v in sorted(b['per_regulacio_pct_amb_bot'].items()))}) |",
        f"| Conjunts revelats / espècies | {s['conjunts_revelats']} / {s['especies_diferents']} |",
        "",
        "Rànquing dels jugadors a les partides aptes (percentils 50 / 90 / 99):",
        "",
    ]
    for reg, q in sorted(s["rating"].items()):
        lines.append(f"- {reg}: {' / '.join(f'{v:.0f}' for v in q.values())}")
    PUBLIC_SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bot-pic", type=int, default=12,
                    help="partides començades en 1 hora a partir de les quals un compte es marca com a bot")
    args = ap.parse_args()
    s = build(args.bot_pic)
    print(json.dumps({k: s[k] for k in ("partides", "aptes", "torns_aptes", "incoherents", "bots")},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
