"""Taula resum de diverses execucions del banc de proves (agent/banc.py).

Ús:
    python -m agent.resum_banc results/banc_19-12
    python -m agent.resum_banc results/banc_20-12 --control valor_control_2700,valor_control_repeticio_2700

Llegeix el resultats.json de cada subcarpeta i escriu resum.md a la mateixa carpeta: una fila
per execució (agent i opcions), una columna per rival, amb les victòries, la taxa i l'interval
de confiança del 95% per equips (by_teams). Si hi ha un descripcions.json ({carpeta: text}), el
text substitueix l'agent i les opcions (p. ex. per dir amb quina versió del codi es va jugar).
--control: afegeix la diferència amb aquestes execucions (juntes), parell d'equips a parell
d'equips, contra l'agent heurístic. És més fina que comparar les dues taxes, perquè uns equips
guanyen molt més que uns altres.

L'interval es calcula tornant a sortejar els equips, no els combats. Els agents trien sempre igual,
i els combats d'un mateix parell d'equips surten gairebé tots iguals: comptar-los com a
independents (interval de Wilson) dona un interval massa estret, que només val per a aquells equips.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

RIVALS = ["Aleatori", "MaxPotencia", "HeuristicPokeEnv", "AgentHeuristic"]


def label(d: dict) -> str:
    opts = ", ".join(f"{k}={v}" for k, v in sorted(d.get("opcions_agent", {}).items()))
    return d["agent"] + (f" ({opts})" if opts else "")


def by_pair(results: list[dict], rival: str = "AgentHeuristic") -> dict:
    """Taxa de victòries de cada parell (equip de l'agent, equip del rival), sumant execucions."""
    out: dict = {}
    for d in results:
        for r in d["detall"]:
            if r["rival"] == rival:
                won, n = out.get((r["equip_agent"], r["equip_rival"]), (0, 0))
                out[r["equip_agent"], r["equip_rival"]] = (won + r["victories"], n + r["combats"])
    return {pair: won / n for pair, (won, n) in out.items() if n}


def by_teams(pairs: dict, times: int = 4000, seed: int = 2026) -> tuple[float, float, float]:
    """(mitjana, IC 95%) d'un valor per parell d'equips, tornant a sortejar els equips amb reposició: un
    equip que surt dues vegades hi compta doble, amb tots els seus parells, d'agent i de rival."""
    teams = sorted({t for pair in pairs for t in pair})
    index = {t: i for i, t in enumerate(teams)}
    value, known = np.zeros((2, len(teams), len(teams)))
    for (a, b), x in pairs.items():
        value[index[a], index[b]], known[index[a], index[b]] = x, 1.0
    w = np.random.default_rng(seed).multinomial(len(teams), np.full(len(teams), 1 / len(teams)), size=times)
    total, weight = (np.einsum("ni,ij,nj->n", w, m, w) for m in (value, known))
    means = total[weight > 0] / weight[weight > 0]
    return (float(value.sum() / known.sum()), *(float(x) for x in np.percentile(means, (2.5, 97.5))))


def paired_difference(variant: dict, control: dict) -> tuple[float, float, float] | None:
    """Mitjana de les diferències de cada parell d'equips, en punts, i el seu IC 95% (by_teams)."""
    diffs = {pair: 100 * (variant[pair] - control[pair]) for pair in variant if pair in control}
    return by_teams(diffs) if len(diffs) > 1 else None


def main(folder: Path, control: list[str] | None = None) -> None:
    rows = []
    base = by_pair([json.loads((folder / name / "resultats.json").read_text(encoding="utf-8"))
                    for name in control]) if control else {}
    desc_file = folder / "descripcions.json"
    desc = json.loads(desc_file.read_text(encoding="utf-8")) if desc_file.exists() else {}
    note = desc.pop("_nota", "")
    files = sorted(folder.glob("*/resultats.json"), key=lambda p: list(desc).index(p.parent.name)
                   if p.parent.name in desc else len(desc))
    results = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    rivals = RIVALS + sorted({r["rival"] for d in results for r in d["resum"]} - set(RIVALS))
    for f, d in zip(files, results):
        by = {r["rival"]: r for r in d["resum"]}
        cells = []
        for rv in rivals:
            r = by.get(rv)
            if r is None:
                cells.append("–")
                continue
            _, lo, hi = by_teams(by_pair([d], rv))
            cells.append(f"{r['victories']}/{r['combats']} ({r['victories'] / r['combats']:.1%}, "
                         f"{lo:.1%}–{hi:.1%})")
        text = desc.get(f.parent.name, label(d))
        if control:
            dif = None if f.parent.name in control else paired_difference(by_pair([d]), base)
            cells.append(f"{dif[0]:+.1f} ({dif[1]:+.1f} a {dif[2]:+.1f})" if dif else "–")
        rows.append(f"| `{f.parent.name}` | {text} | {d['combats_per_parell']} | " + " | ".join(cells) + " |")
    lines = [f"# Banc de proves: {folder.name}", "",
             "Generat amb `python -m agent.resum_banc`. Cada casella: victòries de l'agent / combats "
             "(taxa, IC 95% tornant a sortejar els equips: què es pot esperar amb uns altres equips).",
             *([note] if note else []),
             *([f"Diferència amb el control ({', '.join(control)}) contra l'agent heurístic: punts, parell "
                "d'equips a parell d'equips (IC 95%)."] if control else []), "",
             "| Carpeta | Agent i opcions | Combats per parell | " + " | ".join(rivals)
             + (" | Diferència amb el control |" if control else " |"),
             "|---|---|---|" + "---|" * (len(rivals) + bool(control))] + rows
    (folder / "resum.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Taula resum del banc de proves")
    ap.add_argument("carpeta", type=Path)
    ap.add_argument("--control", type=lambda s: s.split(","), default=None,
                    help="execucions de control, separades per comes: afegeix la diferència parell a parell")
    args = ap.parse_args()
    main(args.carpeta, args.control)
