"""Compara el simulador d'un torn amb el motor real de Pokémon Showdown.

    python -m aprenentatge.validar_simulador [--casos 6] [--llavors 120] [--processos 8]

El simulador (aprenentatge/simulador.py) és el que diu què passaria amb cada opció, i d'ell
depenen les decisions que marca l'informe. En lloc de refiar-nos de com creiem que funciona cada
moviment, aquí es comprova: es generen situacions realistes (Pokémon, moviments, habilitats i
objectes de la taula d'ús; PS, estats, millores, temps, trampes... a l'atzar), es juga el mateix
torn moltes vegades amb el motor real (tools/motor_torn.js) i es compara amb el que preveu el
simulador, que aquí coneix les estadístiques exactes dels dos bàndols:
  - la probabilitat de guanyar mitjana dels estats en què acaba el torn, segons el model de
    victòria (el que importa per a l'informe: punts de Win% d'error)
  - els PS, les baixes, els estats alterats, les millores i el camp (per trobar la causa)
Cada moviment que es fa servir a les partides surt en --casos situacions, i s'hi afegeixen canvis.
Escriu results/simulador/ (agregat: no hi ha cap dada de cap partida).
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from agent import dex, rival
from aprenentatge.parser import Battle, Mon, to_id

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "simulador"
ENGINE = ROOT / "tools" / "motor_torn.js"
NODE = next(iter(sorted((ROOT / "tools").glob("node-v*/node.exe"))), None) or "node"
STATS = ("atk", "def", "spa", "spd", "spe")
VOLATILES = ("substitute", "leechseed", "confusion", "taunt", "encore", "partiallytrapped", "yawn")
FORMS = ("Aegislash-Blade", "Palafin-Hero", "Mimikyu-Busted")
MIN_USAGE = 12            # conjunts de la taula d'ús que porten el moviment (n'hi ha uns 28.000)
_MODEL = None


# ------------------------------------------------------------------ situacions
def usage_table() -> dict:
    return json.loads(rival.TABLES["entrenament"].read_text(encoding="utf-8"))["especies"]


def move_users(table: dict) -> dict[str, dict[str, float]]:
    """moviment -> {espècie: conjunts que el porten}, dels moviments prou habituals."""
    users: dict[str, dict[str, float]] = {}
    for sid, e in table.items():
        for m, p in e["moviments"].items():
            if dex.move(m):
                users.setdefault(m, {})[sid] = e["conjunts"] * p
    return {m: u for m, u in users.items() if sum(u.values()) >= MIN_USAGE}


def _pick(rng: random.Random, weights: dict):
    keys = list(weights)
    return rng.choices(keys, [max(float(weights[k]), 1e-9) for k in keys])[0]


def random_set(rng: random.Random, table: dict, sid: str, must: str | None = None) -> dict:
    """Un conjunt realista de l'espècie: moviments, habilitat i objecte segons la taula d'ús."""
    e = table[sid]
    moves = [must] if must else []
    pool = {m: p for m, p in e["moviments"].items() if dex.move(m) and m != must}
    while pool and len(moves) < 4:
        m = _pick(rng, pool)
        moves.append(m)
        del pool[m]
    legal = [to_id(a) for a in (dex.species(sid) or {}).get("abilities", [])]
    abilities = {a: p for a, p in (e.get("habilitats") or {}).items() if a in legal} or {legal[0]: 1.0}
    items = dict(e.get("objectes_revelats") or {})
    items[""] = max(0.15, 1 - sum(items.values()))
    base = dex.species(sid)["baseStats"]
    main = "atk" if base["atk"] >= base["spa"] else "spa"
    return {"name": "", "species": e["especie"], "ability": _pick(rng, abilities), "item": to_id(_pick(rng, items)),
            "moves": moves, "nature": "Serious", "level": 50,
            "evs": {"hp": 2, "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 32, main: 32}}


def random_side(rng: random.Random, team: list[dict], plain: bool) -> dict:
    side = {"equip": team, "mons": [{"hp": 1.0}, {"hp": 1.0}], "boosts": {}, "conditions": {}, "volatiles": []}
    for t, name in zip(team, "AB"):
        t["name"] = name
    act = side["mons"][0]
    moves = [m for m in team[0]["moves"] if m not in ("protect", "detect", "fakeout", "firstimpression")]
    side["last_move"] = rng.choice(moves) if moves else ""
    if plain:
        return _tidy(side)
    act["hp"] = rng.choice((1.0, 1.0, 0.8, 0.6, 0.4, 0.2))
    side["mons"][1]["hp"] = rng.choice((1.0, 1.0, 0.7, 0.3))
    types = set((dex.species(team[0]["species"]) or {"types": []})["types"])
    if rng.random() < 0.2:
        options = [s for s, bad in (("brn", {"Fire"}), ("par", {"Electric"}), ("psn", {"Poison", "Steel"}),
                                    ("tox", {"Poison", "Steel"}), ("slp", set()), ("frz", {"Ice"})) if not types & bad]
        act["status"] = rng.choice(options)
        act["passats"] = rng.choice((0, 1)) if act["status"] in ("slp", "frz") else rng.choice((0, 1, 2))
    if rng.random() < 0.25:
        side["boosts"] = {rng.choice(STATS): rng.choice((-2, -1, 1, 2))}
    if rng.random() < 0.15:
        side["conditions"][rng.choice(("stealthrock", "spikes", "toxicspikes", "stickyweb"))] = 1
    if rng.random() < 0.12:
        side["conditions"][rng.choice(("reflect", "lightscreen", "auroraveil", "tailwind"))] = 1
    if rng.random() < 0.05:
        side["volatiles"] = [rng.choice(("substitute", "leechseed", "confusion"))]
    return _tidy(side)


def _tidy(side: dict) -> dict:
    """Treu el que no pot passar en un combat: el motor ho corregiria abans de començar el torn (una
    Sitrus Berry que ja s'hauria gastat, un estat que l'habilitat cura, White Herb amb baixades)."""
    from aprenentatge.torn import STATUS_BERRIES, STATUS_IMMUNE
    for t, m in zip(side["equip"], side["mons"]):
        if t["item"] in ("sitrusberry", "oranberry") and m["hp"] <= 0.5:
            m["hp"] = 0.6
        status = m.get("status", "")
        if status and (status in STATUS_IMMUNE.get(t["ability"], ()) or status in STATUS_BERRIES.get(t["item"], ())):
            m.pop("status"), m.pop("passats")
    if side["equip"][0]["item"] == "whiteherb":
        side["boosts"] = {k: abs(v) for k, v in side["boosts"].items()}
    return side


def choice(rng: random.Random, team: list[dict], table: dict, move: str | None = None) -> str:
    """Tria d'un jugador: el moviment demanat (amb mega si porta la pedra, la meitat de les
    vegades) o, si no se'n demana cap, un dels seus o el canvi."""
    s = team[0]
    if move is None:
        if rng.random() < 0.2:
            return "switch 2"
        move = rng.choice(s["moves"])
    mega = dex.mega_species(s["species"], s["item"]) and rng.random() < 0.5
    return f"move {move}" + (" mega" if mega else "")


def make_cases(per_move: int, seed: int = 2026, only: list[str] | None = None) -> list[dict]:
    rng = random.Random(seed)
    table = usage_table()
    users = move_users(table)
    species = {s: e["conjunts"] for s, e in table.items() if dex.species(s) and s != "ditto"}
    cases = []
    # Last Resort només es pot triar després d'haver fet servir tots els altres moviments.
    targets = [m for m in sorted(users) if (not only or m in only) and m != "lastresort"]
    plan = [m for m in targets for _ in range(per_move)] + ([] if only else [None] * (40 * per_move))
    for i, m in enumerate(plan):
        me = _pick(rng, users[m]) if m else _pick(rng, species)
        names = [me]
        while len(names) < 4:
            s = _pick(rng, species)
            if s not in names:
                names.append(s)
        t1 = [random_set(rng, table, names[0], m), random_set(rng, table, names[1])]
        t2 = [random_set(rng, table, names[2]), random_set(rng, table, names[3])]
        plain = rng.random() < 0.35
        case = {"id": i, "moviment": m or "(canvi)", "p1": random_side(rng, t1, plain),
                "p2": random_side(rng, t2, plain), "temps": "", "terreny": "", "pseudo": []}
        if m in ("fakeout", "firstimpression", "matblock"):
            case["p1"]["entrada"], case["p1"]["last_move"] = True, ""
        if not plain and rng.random() < 0.25:
            case["temps"] = rng.choice(("sunnyday", "raindance", "sandstorm", "snowscape"))
        if not plain and rng.random() < 0.15:
            case["terreny"] = rng.choice(("grassyterrain", "electricterrain", "psychicterrain", "mistyterrain"))
        if not plain and rng.random() < 0.08:
            case["pseudo"] = ["trickroom"]
        for key in ("p1", "p2"):               # la llavor del camp ja s'hauria gastat; amb boira, ningú es confon
            if case["terreny"] and case[key]["equip"][0]["item"] == case["terreny"].replace("terrain", "seed"):
                case[key]["equip"][0]["item"] = ""
            if case["terreny"] == "mistyterrain" and "confusion" in case[key]["volatiles"]:
                case[key]["volatiles"] = []
        case["p1"]["tria"] = choice(rng, t1, table, m) if m else "switch 2"
        case["p2"]["tria"] = choice(rng, t2, table)
        cases.append(case)
    return cases


# ------------------------------------------------------------------ el mateix cas al simulador
def exact_stats(s: dict, species: str | None = None) -> dict:
    base = (dex.species(species or s["species"]) or dex.species(s["species"]))["baseStats"]
    return {k: dex.stat_value(base[k], s["evs"].get(k, 0), k) for k in ("hp", *STATS)}


def to_battle(case: dict) -> Battle:
    b = Battle()
    b.turn, b.started = 1, True
    b.weather, b.terrain, b.pseudo = case["temps"], case["terreny"], set(case["pseudo"])
    for key in ("p1", "p2"):
        spec, side = case[key], b.sides[key]
        side.teamsize = 2
        side.preview = [t["species"] for t in spec["equip"]]
        side.stats = {}
        for t, m in zip(spec["equip"], spec["mons"]):
            mon = Mon(species=t["species"], preview_species=t["species"], hp=m["hp"], status=m.get("status", ""),
                      item=t["item"], item_lost=not t["item"], ability=t["ability"], moves=list(t["moves"]))
            mon.passats = m.get("passats", 0)
            side.mons.append(mon)
            root = to_id(t["species"].split("-")[0])
            forms = {t["species"], dex.mega_species(t["species"], t["item"]) or t["species"]}
            forms |= {f for f in FORMS if to_id(f.split("-")[0]) == root}
            for f in forms:
                side.stats[f] = {**exact_stats(t, f), "hp": exact_stats(t)["hp"]}
        side.active = side.mons[0]
        side.boosts.update(spec["boosts"])
        side.volatiles = set(spec["volatiles"])
        side.conditions = dict(spec["conditions"])
        side.last_move = spec.get("last_move", "")
        side.moves_this_entry = [side.last_move] if side.last_move and not spec.get("entrada") else []
        if not spec.get("entrada") and not side.moves_this_entry:
            side.moves_this_entry = ["-"]
    return b


def engine_state(s: dict, case: dict) -> Battle:
    """Un resultat del motor com a Battle, per puntuar-lo amb el model de victòria."""
    b = Battle()
    b.turn, b.started = 2, True
    b.weather = "" if s["temps"] in ("desolateland", "primordialsea", "deltastream") else s["temps"]
    b.terrain, b.pseudo = s["terreny"], set(s["pseudo"])
    for key in ("p1", "p2"):
        spec, side = s[key], b.sides[key]
        side.teamsize = 2
        side.preview = [t["species"] for t in case[key]["equip"]]
        for m in spec["mons"]:
            side.mons.append(Mon(species=m["especie"], preview_species=m["especie"], hp=m["hp"], status=m["estat"],
                                 fainted=m["hp"] <= 0, mega="-Mega" in m["especie"], item_lost=not m["objecte"]))
        side.active = side.mons["AB".index(spec["actiu"])] if spec["actiu"] else side.mons[0]
        side.boosts.update(spec["boosts"])
        side.volatiles = set(spec["volatils"])
        side.conditions = dict(spec["conditions"])
        side.mega_used = any(m.mega for m in side.mons)
    return b


def parse_choice(b: Battle, key: str, text: str):
    from aprenentatge.simulador import Action
    kind, what, *mega = text.split()
    side = b.sides[key]
    if kind == "switch":
        return Action("switch", to_id(side.mons[1].species), target=side.mons[1])
    return Action("move", what, mega=bool(mega))


def describe(states: list[tuple[float, Battle]]) -> dict[str, float]:
    """Mitjanes ponderades del que es compara: per trobar què falla quan un cas no quadra."""
    out: dict[str, float] = {}

    def add(k, v):
        out[k] = out.get(k, 0.0) + v

    for p, st in states:
        for key, side in st.sides.items():
            for name, m in zip("AB", side.mons):
                add(f"{key}{name}_ps", p * (0.0 if m.fainted else m.hp))
                add(f"{key}{name}_ko", p * m.fainted)
                if m.status and not m.fainted:
                    add(f"{key}{name}_{'psn' if m.status == 'tox' else m.status}", p)
                add(f"{key}{name}_mega", p * ("-Mega" in m.species))
            add(f"{key}_canvi", p * (side.active is not side.mons[0]))
            for s_, n in side.boosts.items():
                add(f"{key}_{s_}", p * n)
            for v in VOLATILES:
                add(f"{key}_{v}", p * (v in side.volatiles))
            for c, n in side.conditions.items():
                add(f"{key}_{c}", p * n)
        if st.weather:
            add(f"temps_{st.weather}", p)
        if st.terrain:
            add(f"terreny_{st.terrain}", p)
        if "trickroom" in st.pseudo:
            add("trickroom", p)
    return out


SCALE = {"ps": 0.04, "ko": 0.10}      # diferències que es donen per bones (soroll de les llavors)


def differences(sim: dict, eng: dict) -> dict[str, float]:
    out = {}
    for k in set(sim) | set(eng):
        d = sim.get(k, 0.0) - eng.get(k, 0.0)
        if abs(d) >= SCALE.get(k.rsplit("_", 1)[-1], 0.15):
            out[k] = round(d, 2)
    return dict(sorted(out.items(), key=lambda kv: -abs(kv[1])))


def _init(options: dict):
    global _MODEL
    from aprenentatge import simulador
    from aprenentatge.precisio import load_model
    simulador.SIM_OPTIONS.update(options)
    _MODEL = load_model()
    _MODEL[0].set_param({"nthread": 1})


def simulate(c: dict, before: bool = False) -> tuple[list, float]:
    """(branques del simulador, Win% mitjana). before: el simulador i l'estimador del 20-12."""
    from agent import estimator
    from aprenentatge import simulador
    if before:
        simulador.SIM_OPTIONS["efectes"] = estimator.EFFECTS_23_12 = False
    try:
        b = to_battle(c)
        out = simulador.resolve(b, parse_choice(b, "p1", c["p1"]["tria"]), parse_choice(b, "p2", c["p2"]["tria"]))
    finally:
        if before:
            simulador.SIM_OPTIONS["efectes"] = estimator.EFFECTS_23_12 = True
    return out, float(sum(p * w for (p, _), w in zip(out, simulador.predict_win_p1([st for _, st in out], _MODEL))))


def run_block(args) -> list[dict]:
    """Un grup de casos: els juga el motor (un procés de Node) i els simula."""
    cases, seeds = args
    from aprenentatge.simulador import predict_win_p1
    text = "\n".join(json.dumps({**c, "llavors": seeds}) for c in cases) + "\n"
    res = subprocess.run([str(NODE), str(ENGINE)], input=text, capture_output=True, text=True, encoding="utf-8")
    out = []
    by_id = {c["id"]: c for c in cases}
    for line in res.stdout.splitlines():
        r = json.loads(line)
        c = by_id[r["id"]]
        row = {"id": c["id"], "moviment": c["moviment"], "cas": c, "error": r["error"]}
        if not r["error"]:
            total = sum(n for n, _ in r["resultats"])
            eng = [(n / total, engine_state(s, c)) for n, s in r["resultats"]]
            try:
                sim, row["w_sim"] = simulate(c)
                we = predict_win_p1([st for _, st in eng], _MODEL)
                row["w_motor"] = float(sum(p * w for (p, _), w in zip(eng, we)))
                row["sd_motor"] = float(np.sqrt(sum(p * (w - row["w_motor"]) ** 2 for (p, _), w in zip(eng, we))))
                row["dif"] = differences(describe(sim), describe(eng))
            except Exception as exc:  # noqa: BLE001 - un cas que peta és una troballa, no un motiu per aturar-se
                row["error"] = f"simulador: {exc.__class__.__name__}: {exc}"
            try:
                row["w_abans"] = simulate(c, before=True)[1]
            except Exception:  # noqa: BLE001 - el d'abans no sabia jugar algunes situacions
                row["w_abans"] = None
        out.append(row)
    if len(out) != len(cases):
        raise RuntimeError(f"El motor ha respost {len(out)} de {len(cases)} casos: {res.stderr[-400:]}")
    return out


def run(cases: list[dict], seeds: int, workers: int, options: dict | None = None) -> pd.DataFrame:
    blocks = [cases[i::workers * 3] for i in range(workers * 3)]
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(options or {},)) as pool:
        rows = [r for block in pool.map(run_block, [(b, seeds) for b in blocks if b]) for r in block]
    return pd.DataFrame(rows).sort_values("id", ignore_index=True)


def summary(e: pd.Series) -> dict:
    """e: Win% del simulador menys la del motor, cas per cas."""
    return {"casos": int(len(e)), "error_absolut": round(float(e.abs().mean()), 2), "biaix": round(float(e.mean()), 2),
            "rmse": round(float((e ** 2).mean() ** 0.5), 2),
            "casos_a_menys_de_2": round(float((e.abs() < 2).mean()), 3),
            "casos_a_mes_de_10": round(float((e.abs() >= 10).mean()), 3)}


def results(d: pd.DataFrame, seeds: int) -> dict:
    ok = d[d["error"].isna()].copy()
    ok["ara"], ok["abans"] = ok["w_sim"] - ok["w_motor"], ok["w_abans"].astype(float) - ok["w_motor"]
    kind = {"Physical": "atacs físics", "Special": "atacs especials", "Status": "moviments d'estat"}
    ok["classe"] = [kind.get((dex.move(m) or {}).get("category"), "canvis de Pokémon") for m in ok["moviment"]]
    # Error mitjà que ja hi hauria només per haver jugat cada situació un nombre finit de vegades.
    noise = ok["sd_motor"].fillna(0) * np.sqrt(2 / np.pi / seeds)
    both = ok[ok["abans"].notna()]
    return {"generat": time.strftime("%Y-%m-%d %H:%M"), "llavors": seeds, "moviments": int(ok["moviment"].nunique()),
            "no_jugables": int(d["error"].notna().sum()), "soroll_del_motor": round(float(noise.mean()), 2),
            "abans": summary(both["abans"]), "ara": summary(ok["ara"]),
            "per_classe": {c: {"abans": summary(x["abans"].dropna()), "ara": summary(x["ara"])}
                           for c, x in ok.groupby("classe")}}


def write_results(r: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")

    def row(name, s):
        return (f"| {name} | {s['casos']} | {s['error_absolut']:.2f} | {s['biaix']:+.2f} | {s['rmse']:.2f} | "
                f"{100 * s['casos_a_menys_de_2']:.1f}% | {100 * s['casos_a_mes_de_10']:.1f}% |")
    head = ["| | Situacions | Error mitjà | Biaix | RMSE | Error de menys de 2 punts | Error de 10 punts o més |",
            "|---|---|---|---|---|---|---|"]
    lines = ["# El simulador d'un torn, comparat amb el motor real de Showdown", "",
             f"Generat amb `python -m aprenentatge.validar_simulador`: {r['ara']['casos']} situacions a l'atzar amb "
             f"els {r['moviments']} moviments més habituals i canvis de Pokémon, cada una jugada {r['llavors']} "
             "vegades amb el motor. Es compara la probabilitat de guanyar mitjana després del torn, en punts de Win%. "
             "Només per haver-les jugat un nombre finit de vegades, l'error mitjà ja seria de "
             f"{r['soroll_del_motor']:.2f}.", "",
             *head, row("Simulador del 20-12", r["abans"]), row("**Simulador del 23-12**", r["ara"]), "",
             "## Per classe d'acció", "", *head]
    for c, x in r["per_classe"].items():
        lines += [row(f"{c}, 20-12", x["abans"]), row(f"{c}, 23-12", x["ara"])]
    (RESULTS / "resultats.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--casos", type=int, default=6, help="situacions per moviment")
    ap.add_argument("--llavors", type=int, default=120, help="vegades que es juga cada situació al motor")
    ap.add_argument("--processos", type=int, default=16)
    ap.add_argument("--llavor", type=int, default=2026, help="llavor de les situacions")
    ap.add_argument("--moviments", help="només aquests, separats per comes (no escriu els resultats)")
    ap.add_argument("--opcio", action="append", default=[], metavar="K=0|1", help="opcions del simulador")
    ap.add_argument("--detall", type=Path, help="desa tots els casos en aquest fitxer (pickle)")
    args = ap.parse_args()
    options = {k: v == "1" for k, v in (o.split("=") for o in args.opcio)}
    cases = make_cases(args.casos, args.llavor, args.moviments.split(",") if args.moviments else None)
    t0 = time.time()
    d = run(cases, args.llavors, args.processos, options)
    print(f"{len(cases)} casos en {time.time() - t0:.0f} s")
    if args.detall:
        d.to_pickle(args.detall)
    r = results(d, args.llavors)
    print(json.dumps(r, ensure_ascii=False))
    if not args.moviments and not options:
        write_results(r)
    ok = d[d["error"].isna()].copy()
    ok["e"] = ok["w_sim"] - ok["w_motor"]
    g = ok.groupby("moviment")["e"].agg(["size", "mean", lambda x: x.abs().mean()])
    g.columns = ["casos", "biaix", "error"]
    print(g.sort_values("error", ascending=False).head(40).round(1).to_string())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
