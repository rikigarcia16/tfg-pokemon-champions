"""Taula d'ús del rival: què porta cada espècie segons el que s'ha revelat a les repeticions.

    python -m aprenentatge.us_rival

Escriu dues taules, amb dades agregades per espècie i sense cap jugador (agent/rival.py en tria una):
  - agent/data/us_rival.json: només les partides d'entrenament, totes d'abans de M-D. És la de les
    validacions i la del banc de proves.
  - agent/data/us_rival_producte.json: totes les partides, les de M-D amb pes NEW_FORMAT_WEIGHT. És
    la de l'informe i la dels combats contra persones. M-D va portar Pokémon nous (Heatran, Latios,
    els Regi...) i, amb l'altra taula, no se sabia res d'un de cada cinc rivals.
Les fan servir l'estimador de dany (habilitats) i el simulador (moviments i megues del rival).

També escriu results/us_rival/: a M-D, quants dels moviments que fa servir un Pokémon són entre els
quatre que la taula suposa. Per a cada costat de cada partida, la taula de producte es calcula
sense cap partida d'aquell jugador.

Què es pot saber i què no, a partir de les repeticions:
  - Moviments: el 4% dels Pokémon revelen els 4. La probabilitat que una espècie porti un
    moviment s'estima com 4 × la seva quota entre tots els moviments revelats de l'espècie
    (màxim 1). Biaix: els moviments que es fan servir més es revelen més (sobretot els d'atac).
  - Megues: fiable, la megaevolució sempre es veu. P(mega) = Pokémon que megaevolucionen /
    Pokémon revelats de l'espècie.
  - Habilitats: es revelen en un 34% dels casos, les que s'anuncien soles més. S'estimen
    amb un suavitzat cap a uniforme (PSEUDO_ABILITY observacions repartides a parts iguals).
  - Objectes: només es veuen els que s'anuncien (Leftovers, Sitrus, megapedres, Air
    Balloon...); els Choice gairebé mai. Es desa la quota entre els revelats, només com a
    informació: no es fa servir per decidir.
  - Punts d'estadística: no es veuen mai. El supòsit de punts continua sent el de
    agent/estimator.py (SP_ASSUMED).
  - Vista prèvia (secció "vista_previa"): de cada espècie, la fracció d'equips en què es porta
    (entre els 3 de 6) i en què surt primer. Es compta amb l'ordre en què surten els Pokémon
    (el primer és sempre el que comença, també amb la Il·lusió del Zoroark); per a "portat"
    només compten els costats amb els 3 Pokémon vistos. Suavitzat cap a 1/2 i 1/6.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SETS = ROOT / "aprenentatge" / "dades" / "dataset" / "conjunts.parquet"
GAMES = ROOT / "aprenentatge" / "dades" / "dataset" / "partides.parquet"
RESULTS = ROOT / "results" / "us_rival"
NEW_FORMAT, NEW_FORMAT_WEIGHT = "M-D", 8     # pes de cada conjunt de M-D a la taula de producte
MIN_SETS = 20            # espècies amb menys conjunts revelats no entren a la taula d'entrenament
MIN_SETS_PRODUCT = 3     # a la de producte: val més el que han portat tres jugadors que un atac suposat
PSEUDO_ABILITY = 10      # observacions fictícies repartides entre les habilitats possibles
TOP_MOVES = 16
PSEUDO_PREVIEW = 20      # equips fictícios de la vista prèvia (cap a 1/2 portat, 1/6 primer)
MIN_TEAMS = 50


def _count(values, weights) -> Counter:
    """Compta cada valor amb el pes de la seva fila."""
    out = Counter()
    for v, w in zip(values, weights):
        if v:
            out[v] += w
    return out


def move_rates(moves: Counter) -> dict[str, float]:
    """Probabilitat que l'espècie porti cada moviment, a partir dels que s'han revelat."""
    total = sum(moves.values())
    return {m: round(min(1.0, 4 * c / total), 4) for m, c in moves.most_common(TOP_MOVES)} if total else {}


def build(sets: pd.DataFrame, min_sets: int = MIN_SETS) -> dict:
    """Una entrada per espècie. sets pot portar una columna "pes" (per defecte, tots pesen 1)."""
    from agent import dex

    table = {}
    if "pes" not in sets:
        sets = sets.assign(pes=1)
    for species, g in sets.groupby("especie"):
        if len(g) < min_sets:
            continue
        key, weights = species.rstrip("-*"), g["pes"].tolist()
        moves = Counter()
        for s, w in zip(g["moviments"], weights):
            for m in s.split("/"):
                if m:
                    moves[m] += w
        entry = dex.species(key) or dex.species(key.split("-")[0]) or {}
        possible = [dex.to_id(a) for a in entry.get("abilities", [])]
        seen = _count((dex.to_id(a) for a in g["habilitat"]), weights)
        abilities = {}
        if possible:
            n = sum(seen[a] for a in possible)
            for a in possible:
                abilities[a] = round((seen[a] + PSEUDO_ABILITY / len(possible)) / (n + PSEUDO_ABILITY), 4)
        mega = g[g["mega"] == 1]
        forms, n_mega = _count(mega["forma_final"], mega["pes"]), int(mega["pes"].sum())
        items = _count(g["objecte"], weights)
        n_items = sum(items.values())
        table[dex.to_id(key)] = {
            "especie": key,
            "conjunts": int(len(g)),
            "moviments": move_rates(moves),
            "habilitats": abilities,
            "mega": round(n_mega / sum(weights), 4),
            "formes_mega": {f: round(c / n_mega, 4) for f, c in forms.most_common(3)},
            "objectes_revelats": {i: round(c / n_items, 4) for i, c in items.most_common(6)} if n_items else {},
        }
    return table


def preview_stats(games: pd.DataFrame) -> dict:
    """Quantes vegades es porta i es posa primer cada espècie, per a cada equip on surt."""
    from agent import dex

    team, brought, first, seen = Counter(), Counter(), Counter(), Counter()
    for k in ("p1", "p2"):
        for eq, po in zip(games[f"equip_{k}"], games[f"portats_{k}"].fillna("")):
            six = [s for s in eq.split("/") if s]
            br = [s for s in po.split("/") if s]
            if not br or len(six) != 6:
                continue
            first[br[0]] += 1
            for s in six:
                seen[s] += 1
            if len(br) == 3:
                for s in six:
                    team[s] += 1
                    brought[s] += s in br
    out = {}
    for s in seen:
        if seen[s] < MIN_TEAMS:
            continue
        out[dex.to_id(s)] = {
            "especie": s, "equips": int(seen[s]),
            "portat": round((brought[s] + PSEUDO_PREVIEW / 2) / (team[s] + PSEUDO_PREVIEW), 4),
            "primer": round((first[s] + PSEUDO_PREVIEW / 6) / (seen[s] + PSEUDO_PREVIEW), 4),
        }
    return out


def validate(sets: pd.DataFrame) -> dict:
    """A M-D, quants dels moviments que fa servir un Pokémon són entre els que la taula suposa: amb la
    d'entrenament i amb la de producte, calculada sense les partides del mateix jugador."""
    from agent import dex
    from agent.rival import MIN_MOVE_P

    def tally(d: pd.DataFrame) -> tuple[dict, Counter]:
        moves, n = defaultdict(Counter), Counter()
        for species, ms in zip(d["especie"], d["ms"]):
            moves[species].update(ms)
            n[species] += 1
        return moves, n

    def likely(moves: Counter) -> list[str]:
        return [m for m, p in list(move_rates(moves).items())[:4] if p >= MIN_MOVE_P]

    sets = sets.assign(ms=sets["moviments"].map(lambda s: [m for m in s.split("/") if m and dex.move(m)]))
    new = sets[sets["regulacio"] == NEW_FORMAT]
    train, n_train = tally(sets[sets["particio"] == "entrenament"])
    old, n_old = tally(sets[sets["regulacio"] != NEW_FORMAT])
    all_new, n_new = tally(new)
    hits, total, no_entry = Counter(), Counter(), Counter()
    for _, g in new.groupby("jugador"):
        own, n_own = tally(g)
        for species, ms in zip(g["especie"], g["ms"]):
            guesses = {"entrenament": likely(train[species]) if n_train[species] >= MIN_SETS else None}
            if n_old[species] + n_new[species] - n_own[species] >= MIN_SETS_PRODUCT:
                counts = Counter(old[species])
                for m, c in all_new[species].items():
                    if c > own[species][m]:
                        counts[m] += NEW_FORMAT_WEIGHT * (c - own[species][m])
                guesses["producte"] = likely(counts)
            else:
                guesses["producte"] = None
            kind = "noves" if n_train[species] < MIN_SETS else "la resta"
            for name, guess in guesses.items():
                for k in ("totes", kind):
                    hits[name, k] += sum(m in (guess or []) for m in ms)
                    no_entry[name, k] += guess is None
            for k in ("totes", kind):
                total["moviments", k] += len(ms)
                total["conjunts", k] += 1
    return {k: {"conjunts": total["conjunts", k], "moviments": total["moviments", k],
                **{name: {"encert": hits[name, k] / total["moviments", k],
                          "sense_dades": no_entry[name, k] / total["conjunts", k]}
                   for name in ("entrenament", "producte")}} for k in ("totes", "noves", "la resta")}


def write_results(res: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    names = {"totes": "Totes", "noves": "Les que no surten a la taula d'entrenament (Heatran, Latios, els Regi...)",
             "la resta": "La resta"}
    lines = ["# La taula d'ús a M-D", "",
             "Dels moviments que els Pokémon fan servir a les partides de M-D, quants són entre els quatre que la "
             "taula suposa. La taula de producte es calcula, per a cada jugador, sense les seves partides "
             "(`python -m aprenentatge.us_rival`).", "",
             "| Espècies | Conjunts | Moviments | Taula d'entrenament | Taula de producte | "
             "Sense dades (entrenament) | Sense dades (producte) |", "|---|---|---|---|---|---|---|"]
    for k, r in res.items():
        a, b = r["entrenament"], r["producte"]
        lines.append(f"| {names[k]} | {r['conjunts']} | {r['moviments']} | {a['encert']:.1%} | {b['encert']:.1%} | "
                     f"{a['sense_dades']:.1%} | {b['sense_dades']:.1%} |")
    (RESULTS / "resultats.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[4:]))


def main():
    argparse.ArgumentParser(description="Taules d'ús del rival a partir dels conjunts revelats").parse_args()
    from agent.rival import TABLES

    sets, games = pd.read_parquet(SETS), pd.read_parquet(GAMES)
    sets, games = sets[sets["apte"]], games[games["apte"]]
    weighted = sets.assign(pes=[NEW_FORMAT_WEIGHT if r == NEW_FORMAT else 1 for r in sets["regulacio"]])
    parts = {"entrenament": (*(d[d["particio"] == "entrenament"] for d in (sets, games)), MIN_SETS),
             "producte": (weighted, games, MIN_SETS_PRODUCT)}
    for name, (s, g, min_sets) in parts.items():
        table, preview = build(s, min_sets), preview_stats(g)
        meta = {"generat": time.strftime("%Y-%m-%d %H:%M"), "particions": "totes" if name == "producte" else name,
                "conjunts": int(len(s)), "especies": len(table), "min_conjunts": min_sets,
                "partides_vista_previa": int(len(g)), "especies_vista_previa": len(preview)}
        if name == "producte":
            meta["pes_format_nou"] = {NEW_FORMAT: NEW_FORMAT_WEIGHT}
        path = TABLES[name]
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if old.get("especies") != table or old.get("vista_previa") != preview:      # si és igual, no es toca
            path.write_text(json.dumps({"meta": meta, "especies": table, "vista_previa": preview},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, json.dumps(meta, ensure_ascii=False))
    write_results(validate(sets))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
