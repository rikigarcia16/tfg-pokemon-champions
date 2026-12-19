"""Taula resum de diverses execucions del banc de proves (agent/banc.py).

Ús:
    python -m agent.resum_banc results/banc_19-12

Llegeix el resultats.json de cada subcarpeta i escriu resum.md a la mateixa carpeta: una fila
per execució (agent i opcions), una columna per rival, amb les victòries, la taxa i l'interval
de confiança del 95% (Wilson). Si hi ha un descripcions.json ({carpeta: text}), el text
substitueix l'agent i les opcions (p. ex. per dir amb quina versió del codi es va jugar).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .tournament import wilson

RIVALS = ["Aleatori", "MaxPotencia", "HeuristicPokeEnv", "AgentHeuristic"]


def label(d: dict) -> str:
    opts = ", ".join(f"{k}={v}" for k, v in sorted(d.get("opcions_agent", {}).items()))
    return d["agent"] + (f" ({opts})" if opts else "")


def main(folder: Path) -> None:
    rows = []
    desc_file = folder / "descripcions.json"
    desc = json.loads(desc_file.read_text(encoding="utf-8")) if desc_file.exists() else {}
    note = desc.pop("_nota", "")
    for f in sorted(folder.glob("*/resultats.json"), key=lambda p: list(desc).index(p.parent.name)
                    if p.parent.name in desc else len(desc)):
        d = json.loads(f.read_text(encoding="utf-8"))
        by = {r["rival"]: r for r in d["resum"]}
        cells = []
        for rv in RIVALS:
            r = by.get(rv)
            if r is None:
                cells.append("–")
                continue
            lo, hi = wilson(r["victories"], r["combats"])
            cells.append(f"{r['victories']}/{r['combats']} ({r['victories'] / r['combats']:.1%}, "
                         f"{lo:.1%}–{hi:.1%})")
        text = desc.get(f.parent.name, label(d))
        rows.append(f"| `{f.parent.name}` | {text} | {d['combats_per_parell']} | " + " | ".join(cells) + " |")
    lines = [f"# Banc de proves: {folder.name}", "",
             "Generat amb `python -m agent.resum_banc`. Cada casella: victòries de l'agent / combats "
             "(taxa, IC 95% de Wilson). Combats per parell × 90 parells d'equips = combats per rival.",
             *([note] if note else []), "",
             "| Carpeta | Agent i opcions | Combats per parell | " + " | ".join(RIVALS) + " |",
             "|---|---|---|" + "---|" * len(RIVALS)] + rows
    (folder / "resum.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]))
