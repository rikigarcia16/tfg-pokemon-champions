"""Banc de proves amb els equips del metajoc (teams/meta/, aprenentatge/equips_meta.py).

Ús:  python -m agent.banc [--agent heuristic|valor] [--combats 4] [--rivals Aleatori,...]

Per a cada rival, l'agent juga tots els parells ordenats d'equips diferents (10 equips → 90
parells), amb el mateix nombre de combats per parell. Com que cada equip fa tant d'agent com de
rival, la força dels equips es compensa: contra l'agent heurístic, la referència és el 50%.
Necessita el servidor local (1_servidor.bat). Desa results/banc_<agent>/resultats.json i .md.
No desa repeticions ni traces (serien milers de fitxers).
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import sys
import time
from pathlib import Path

from poke_env import AccountConfiguration

from .config import FORMAT
from .heuristic import HeuristicAgent
from .tournament import AGENTS, BASELINES, wilson

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "teams" / "meta"
RIVALS = list(BASELINES) + ["AgentHeuristic"]


def meta_teams() -> dict[str, str]:
    teams = {p.stem: p.read_text(encoding="utf-8") for p in sorted(META.glob("meta*.txt"))}
    if not teams:
        sys.exit("No hi ha equips a teams/meta/: executa python -m aprenentatge.equips_meta")
    return teams


async def play_rival(rival_name: str, agent: str, teams: dict[str, str], n: int, tag: str,
                     agent_kwargs: dict | None = None) -> list[dict]:
    names = list(teams)
    ours = AGENTS[agent](AccountConfiguration(f"B{agent[:5]}{rival_name[:5]}{tag}", None),
                         battle_format=FORMAT, team=teams[names[0]], max_concurrent_battles=10,
                         **(agent_kwargs or {}))
    rival_cls = HeuristicAgent if rival_name == "AgentHeuristic" else BASELINES[rival_name]
    rival = rival_cls(AccountConfiguration(f"R{rival_name[:9]}{agent[0]}{tag}", None),
                      battle_format=FORMAT, team=teams[names[1]], max_concurrent_battles=10)
    rows = []
    for a, b in itertools.permutations(names, 2):
        ours.update_team(teams[a])
        rival.update_team(teams[b])
        won0, fin0, err0 = ours.n_won_battles, ours.n_finished_battles, ours.errors
        await ours.battle_against(rival, n_battles=n)
        rows.append({"rival": rival_name, "equip_agent": a, "equip_rival": b,
                     "combats": ours.n_finished_battles - fin0, "victories": ours.n_won_battles - won0,
                     "errors_agent": ours.errors - err0})
    return rows


def summarise(rows: list[dict], key: str, value: str) -> dict:
    sel = [r for r in rows if r[key] == value]
    wins, total = sum(r["victories"] for r in sel), sum(r["combats"] for r in sel)
    lo, hi = wilson(wins, total)
    return {"victories": wins, "combats": total, "taxa": wins / total if total else 0.0, "ic95": [lo, hi]}


async def main(agent: str, n: int, rivals: list[str], out: Path, agent_kwargs: dict | None = None) -> None:
    teams = meta_teams()
    tag = str(int(time.time()) % 1000)
    rows = []
    for rv in rivals:
        start = time.perf_counter()
        part = await play_rival(rv, agent, teams, n, tag, agent_kwargs)
        rows += part
        s = summarise(part, "rival", rv)
        print(f"{rv:17} {s['victories']}/{s['combats']} = {s['taxa']:.1%} "
              f"(IC {s['ic95'][0]:.0%}–{s['ic95'][1]:.0%}), errors {sum(r['errors_agent'] for r in part)}, "
              f"{time.perf_counter() - start:.0f} s", flush=True)

    summary = [{"rival": rv, **summarise(rows, "rival", rv)} for rv in rivals]
    per_team = {rv: {t: {"com_agent": summarise([r for r in rows if r["rival"] == rv], "equip_agent", t)["taxa"],
                         "com_rival": 1 - summarise([r for r in rows if r["rival"] == rv], "equip_rival", t)["taxa"]}
                     for t in teams} for rv in rivals}
    out.mkdir(parents=True, exist_ok=True)
    (out / "resultats.json").write_text(json.dumps(
        {"format": FORMAT, "agent": agent, "opcions_agent": agent_kwargs or {}, "equips": list(teams),
         "combats_per_parell": n,
         "resum": summary, "per_equip": per_team, "detall": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Banc de proves amb {len(teams)} equips del metajoc · agent {agent}", "",
             f"{len(teams) * (len(teams) - 1)} parells ordenats d'equips × {n} combats per rival.", "",
             "| Rival | Victòries agent | Taxa | IC 95% |", "| --- | --- | --- | --- |"]
    for s in summary:
        lines.append(f"| {s['rival']} | {s['victories']}/{s['combats']} | {s['taxa']:.1%} | "
                     f"{s['ic95'][0]:.1%}–{s['ic95'][1]:.1%} |")
    lines += ["", "## Victòries de cada equip quan el porta l'agent (contra cada rival)", "",
              "| Equip | " + " | ".join(rivals) + " |", "| --- |" + " --- |" * len(rivals)]
    for t in teams:
        lines.append(f"| {t} | " + " | ".join(f"{per_team[rv][t]['com_agent']:.0%}" for rv in rivals) + " |")
    (out / "resultats.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[4:4 + len(summary) + 2]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Banc de proves amb els equips del metajoc")
    ap.add_argument("--agent", choices=sorted(AGENTS), default="heuristic")
    ap.add_argument("--combats", type=int, default=4, help="combats per parell ordenat d'equips i rival")
    ap.add_argument("--rivals", default=",".join(RIVALS))
    ap.add_argument("--rival-esperat", default=None, choices=["nash", "model", "greedy", "uniform"],
                    help="agent valor: què s'espera que faci el rival (per defecte, nash)")
    ap.add_argument("--moviments-rival", default=None, choices=["usage", "stab"],
                    help="agent valor: moviments no revelats del rival (per defecte, usage)")
    ap.add_argument("--marge", type=float, default=None, help="agent valor: marge sobre l'heurístic")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    kw = {}
    if args.rival_esperat:
        kw["opponent"] = args.rival_esperat
    if args.moviments_rival:
        kw["hypothetical_stab"] = True if args.moviments_rival == "stab" else "usage"
    if args.marge is not None:
        kw["margin"] = args.marge
    suffix = "".join(f"_{k[:3]}{v}" for k, v in kw.items())
    asyncio.run(main(args.agent, args.combats, args.rivals.split(","),
                     args.out or ROOT / "results" / f"banc_{args.agent}{suffix}", kw))
