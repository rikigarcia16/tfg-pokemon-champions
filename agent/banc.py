"""Banc de proves amb els equips del metajoc (teams/banc/, aprenentatge/equips_meta.py).

Ús:  python -m agent.banc [--agent heuristic|valor] [--combats 2] [--rivals Aleatori,...]

Per a cada rival, l'agent juga tots els parells ordenats d'equips diferents (40 equips → 1.560
parells), amb el mateix nombre de combats per parell. Com que cada equip fa tant d'agent com de
rival, la força dels equips es compensa: contra l'agent heurístic, la referència és el 50%.

Molts equips i pocs combats per parell: els agents trien sempre igual, i els combats d'un mateix
parell surten gairebé tots iguals. Fins al 23-12-2026 eren 10 equips (teams/meta/) i 30 combats per
parell, i el resultat depenia més de quins equips eren que de l'agent. L'interval de confiança
torna a sortejar els equips (resum_banc.by_teams): diu què es pot esperar amb uns altres.

AgentHeuristic és la referència: l'agent heurístic del 18-12-2026, que no canvia mai. Amb
--rivals HeuristicActual el rival és l'agent heurístic d'ara: serveix per comprovar que l'agent
no guanya només perquè la referència té errors que ja estan corregits.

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
from .resum_banc import by_pair, by_teams
from .tournament import AGENTS, BASELINES, wilson

ROOT = Path(__file__).resolve().parent.parent
TEAMS = ROOT / "teams" / "banc"
RIVALS = list(BASELINES) + ["AgentHeuristic"]      # els de sempre; HeuristicActual, només si es demana


def load_teams(folder: Path = TEAMS) -> dict[str, str]:
    teams = {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.txt"))}
    if len(teams) < 2:
        sys.exit(f"No hi ha prou equips a {folder}: vegeu python -m aprenentatge.equips_meta --help")
    return teams


async def play_rival(rival_name: str, agent: str, teams: dict[str, str], n: int, tag: str,
                     agent_kwargs: dict | None = None, shard: int = 0, shards: int = 1) -> list[dict]:
    names = list(teams)
    code = rival_name[:2] + rival_name[-3:]      # els noms de Showdown tenen 18 caràcters com a màxim
    ours = AGENTS[agent](AccountConfiguration(f"B{agent[:5]}{code}{tag}", None),
                         battle_format=FORMAT, team=teams[names[0]], max_concurrent_battles=10,
                         **(agent_kwargs or {}))
    # L'agent heurístic de referència és el del 18-12-2026: no aprèn del rival durant el combat
    # (agent/inferencia.py), fa la vista prèvia d'abans i l'estimador d'abans (classic). Així els
    # resultats es poden comparar amb els d'abans.
    rival_cls = BASELINES.get(rival_name, HeuristicAgent)
    extra = {"learn": False, "preview": "18-12", "classic": True} if rival_name == "AgentHeuristic" else {}
    rival = rival_cls(AccountConfiguration(f"R{code}{agent[0]}{tag}", None),
                      battle_format=FORMAT, team=teams[names[1]], max_concurrent_battles=10, **extra)
    rows = []
    for k, (a, b) in enumerate(itertools.permutations(names, 2)):
        if k % shards != shard:
            continue
        ours.update_team(teams[a])
        rival.update_team(teams[b])
        won0, fin0, err0 = ours.n_won_battles, ours.n_finished_battles, ours.errors
        order0 = dict(getattr(ours, "order_stats", {}))
        counts0 = {k: getattr(ours, k) for k in ("decisions", "overrides", "fallbacks") if hasattr(ours, k)}
        await ours.battle_against(rival, n_battles=n)
        rows.append({"rival": rival_name, "equip_agent": a, "equip_rival": b,
                     "combats": ours.n_finished_battles - fin0, "victories": ours.n_won_battles - won0,
                     "errors_agent": ours.errors - err0})
        order = getattr(ours, "order_stats", {})
        if order:     # encert de l'ordre dels torns (agent/inferencia.py)
            rows[-1]["ordre"] = {k: v - order0.get(k, 0) for k, v in order.items()}
        if counts0:   # agent amb el model: decisions i quantes en canvia respecte de les regles
            rows[-1]["decisions"] = {k: getattr(ours, k) - v for k, v in counts0.items()}
    return rows


def summarise(rows: list[dict], key: str, value: str) -> dict:
    sel = [r for r in rows if r[key] == value]
    wins, total = sum(r["victories"] for r in sel), sum(r["combats"] for r in sel)
    lo, hi = wilson(wins, total)
    return {"victories": wins, "combats": total, "taxa": wins / total if total else 0.0, "ic95": [lo, hi]}


def to_json(d: dict) -> str:
    """El JSON dels resultats, amb una línia per parell d'equips al detall: amb 40 equips i un camp per línia,
    cada execució en feia 33.000 o més."""
    rows = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in d["detall"])
    return json.dumps({**d, "detall": []}, indent=1, ensure_ascii=False).replace(
        '"detall": []', '"detall": [\n' + rows + "\n ]") + "\n"


def _shard(args) -> list[dict]:
    rv, agent, teams, n, tag, kw, shard, shards = args
    return asyncio.run(play_rival(rv, agent, teams, n, f"{tag}{shard}", kw, shard, shards))


async def main(agent: str, n: int, rivals: list[str], out: Path, agent_kwargs: dict | None = None,
               processes: int = 1, folder: Path = TEAMS) -> None:
    """processes > 1: els parells d'equips es reparteixen entre processos (cadascun amb els seus
    jugadors), per a agents lents com el que mira dos torns."""
    teams = load_teams(folder)
    tag = str(int(time.time()) % 1000)
    rows = []
    for rv in rivals:
        start = time.perf_counter()
        if processes > 1:
            from concurrent.futures import ProcessPoolExecutor
            jobs = [(rv, agent, teams, n, tag, agent_kwargs, i, processes) for i in range(processes)]
            with ProcessPoolExecutor(max_workers=processes) as pool:
                part = [r for res in pool.map(_shard, jobs) for r in res]
        else:
            part = await play_rival(rv, agent, teams, n, tag, agent_kwargs)
        rows += part
        s = summarise(part, "rival", rv)
        _, lo, hi = by_teams(by_pair([{"detall": part}], rv))
        print(f"{rv:17} {s['victories']}/{s['combats']} = {s['taxa']:.1%} (IC per equips {lo:.1%}–{hi:.1%}), "
              f"errors {sum(r['errors_agent'] for r in part)}, {time.perf_counter() - start:.0f} s", flush=True)

    summary = [{"rival": rv, **summarise(rows, "rival", rv),
                "ic95_equips": list(by_teams(by_pair([{"detall": rows}], rv))[1:])} for rv in rivals]
    for s in summary:      # agent amb el model: fracció de decisions que canvia respecte de les regles
        dec = [r["decisions"] for r in rows if r["rival"] == s["rival"] and "decisions" in r]
        if dec:
            tot = {k: sum(d[k] for d in dec) for k in dec[0]}
            s["decisions"] = {**tot, "fraccio_canviades": tot["overrides"] / max(tot["decisions"], 1)}
    for s in summary:      # qui es mou primer: encert del supòsit i del que s'aprèn durant el combat
        order = [r["ordre"] for r in rows if r["rival"] == s["rival"] and "ordre" in r]
        if order:
            tot = {k: sum(o.get(k, 0) for o in order) for k in order[0]}
            s["ordre"] = {**tot, **{f"taxa_{k}": tot[k] / tot[n] for k, n in (
                ("encert_suposit", "torns"), ("encert_apres", "torns"),
                ("encert_suposit_previ", "torns_amb_previ"), ("encert_apres_previ", "torns_amb_previ")) if tot.get(n)}}
    per_team = {rv: {t: {"com_agent": summarise([r for r in rows if r["rival"] == rv], "equip_agent", t)["taxa"],
                         "com_rival": 1 - summarise([r for r in rows if r["rival"] == rv], "equip_rival", t)["taxa"]}
                     for t in teams} for rv in rivals}
    out.mkdir(parents=True, exist_ok=True)
    (out / "resultats.json").write_text(to_json(
        {"format": FORMAT, "agent": agent, "opcions_agent": agent_kwargs or {}, "equips": list(teams),
         "combats_per_parell": n, "resum": summary, "per_equip": per_team, "detall": rows}), encoding="utf-8")
    lines = [f"# Banc de proves amb {len(teams)} equips del metajoc · agent {agent}", "",
             f"{len(teams) * (len(teams) - 1)} parells ordenats d'equips × {n} combats per rival.", "",
             "IC 95%: tornant a sortejar els equips (què es pot esperar amb uns altres equips).", "",
             "| Rival | Victòries agent | Taxa | IC 95% |", "| --- | --- | --- | --- |"]
    for s in summary:
        lines.append(f"| {s['rival']} | {s['victories']}/{s['combats']} | {s['taxa']:.1%} | "
                     f"{s['ic95_equips'][0]:.1%}–{s['ic95_equips'][1]:.1%} |")
    if any("ordre" in s for s in summary):
        lines += ["", "## Qui es mou primer (torns amb la mateixa prioritat)", "",
                  "Encert de la predicció abans de veure el torn: amb el supòsit de velocitat màxima i amb el "
                  "que l'agent ja havia après del mateix Pokémon.", "",
                  "| Rival | Torns | Supòsit | Après | Torns amb un previ | Supòsit | Après |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for s in summary:
            o = s.get("ordre")
            if o:
                lines.append(f"| {s['rival']} | {o['torns']:.0f} | {o.get('taxa_encert_suposit', 0):.1%} | "
                             f"{o.get('taxa_encert_apres', 0):.1%} | {o['torns_amb_previ']:.0f} | "
                             f"{o.get('taxa_encert_suposit_previ', 0):.1%} | "
                             f"{o.get('taxa_encert_apres_previ', 0):.1%} |")
    if any("decisions" in s for s in summary):
        lines += ["", "## Decisions de l'agent amb el model", "",
                  "Quantes decisions canvia respecte de les regles de l'agent heurístic (el model hi veu una opció "
                  "que val més que el marge) i quantes vegades no es pot fer servir el simulador.", "",
                  "| Rival | Decisions | Canviades | Sense simulador |", "| --- | --- | --- | --- |"]
        for s in summary:
            d = s.get("decisions")
            if d:
                lines.append(f"| {s['rival']} | {d['decisions']} | {d['overrides']} ({d['fraccio_canviades']:.1%}) | "
                             f"{d.get('fallbacks', 0)} |")
    lines += ["", "## Victòries de cada equip quan el porta l'agent (contra cada rival)", "",
              "| Equip | " + " | ".join(rivals) + " |", "| --- |" + " --- |" * len(rivals)]
    for t in teams:
        lines.append(f"| {t} | " + " | ".join(f"{per_team[rv][t]['com_agent']:.0%}" for rv in rivals) + " |")
    (out / "resultats.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[6:6 + len(summary) + 2]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Banc de proves amb els equips del metajoc")
    ap.add_argument("--agent", choices=sorted(AGENTS), default="heuristic")
    ap.add_argument("--combats", type=int, default=2, help="combats per parell ordenat d'equips i rival")
    ap.add_argument("--equips", type=Path, default=TEAMS, help="carpeta dels equips (per defecte, teams/banc)")
    ap.add_argument("--rivals", default=",".join(RIVALS))
    ap.add_argument("--rival-esperat", default=None, choices=["nash", "model", "greedy", "uniform"],
                    help="agent valor: què s'espera que faci el rival (per defecte, nash)")
    ap.add_argument("--moviments-rival", default=None, choices=["usage", "stab"],
                    help="agent valor: moviments no revelats del rival (per defecte, usage)")
    ap.add_argument("--marge", type=float, default=None, help="agent valor: marge sobre l'heurístic")
    ap.add_argument("--sense-aprendre", action="store_true",
                    help="l'agent no aprèn del rival durant el combat (com fins al 18-12-2026)")
    ap.add_argument("--profunditat", type=int, default=None, choices=[1, 2],
                    help="agent valor: torns que mira endavant (per defecte, 2; amb 1 va unes 6 vegades més ràpid)")
    ap.add_argument("--processos", type=int, default=1, help="processos en paral·lel (parells d'equips repartits)")
    ap.add_argument("--opcio", action="append", default=[], metavar="CLAU=VALOR",
                    help="altres opcions de l'agent, p. ex. --opcio preview=cobertura --opcio preview_beta=0.5")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    kw = {}
    if args.rival_esperat:
        kw["opponent"] = args.rival_esperat
    if args.moviments_rival:
        kw["hypothetical_stab"] = True if args.moviments_rival == "stab" else "usage"
    if args.marge is not None:
        kw["margin"] = args.marge
    if args.sense_aprendre:
        kw["learn"] = False
    if args.profunditat:
        kw["depth"] = args.profunditat
    for opt in args.opcio:
        k, _, v = opt.partition("=")
        kw[k] = v
    suffix = "".join(f"_{k[:3]}{v}" for k, v in kw.items())
    asyncio.run(main(args.agent, args.combats, args.rivals.split(","),
                     args.out or ROOT / "results" / f"banc_{args.agent}{suffix}", kw, args.processos, args.equips))
