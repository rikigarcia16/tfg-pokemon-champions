"""Taula d'ús del rival: què porta cada espècie segons el que s'ha revelat a les repeticions.

    python -m aprenentatge.us_rival            # només partides d'entrenament (per defecte)
    python -m aprenentatge.us_rival --totes    # totes les partides (per a l'agent en directe)

Escriu agent/data/us_rival.json (dades agregades per espècie, sense cap jugador). La fan
servir l'estimador de dany (habilitats) i el simulador (moviments i megues del rival).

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
import time
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SETS = ROOT / "aprenentatge" / "dades" / "dataset" / "conjunts.parquet"
GAMES = ROOT / "aprenentatge" / "dades" / "dataset" / "partides.parquet"
OUT = ROOT / "agent" / "data" / "us_rival.json"
MIN_SETS = 20            # espècies amb menys conjunts revelats no entren a la taula
PSEUDO_ABILITY = 10      # observacions fictícies repartides entre les habilitats possibles
TOP_MOVES = 16
PSEUDO_PREVIEW = 20      # equips fictícios de la vista prèvia (cap a 1/2 portat, 1/6 primer)
MIN_TEAMS = 50


def build(sets: pd.DataFrame) -> dict:
    from agent import dex

    table = {}
    for species, g in sets.groupby("especie"):
        if len(g) < MIN_SETS:
            continue
        key = species.rstrip("-*")
        moves = Counter(m for s in g["moviments"] for m in s.split("/") if m)
        total = sum(moves.values())
        entry = dex.species(key) or dex.species(key.split("-")[0]) or {}
        possible = [dex.to_id(a) for a in entry.get("abilities", [])]
        seen = Counter(dex.to_id(a) for a in g["habilitat"] if a)
        abilities = {}
        if possible:
            n = sum(seen[a] for a in possible)
            for a in possible:
                abilities[a] = round((seen[a] + PSEUDO_ABILITY / len(possible)) / (n + PSEUDO_ABILITY), 4)
        mega = g[g["mega"] == 1]
        items = Counter(i for i in g["objecte"] if i)
        n_items = sum(items.values())
        table[dex.to_id(key)] = {
            "especie": key,
            "conjunts": int(len(g)),
            "moviments": {m: round(min(1.0, 4 * c / total), 4) for m, c in moves.most_common(TOP_MOVES)} if total else {},
            "habilitats": abilities,
            "mega": round(len(mega) / len(g), 4),
            "formes_mega": {f: round(c / len(mega), 4) for f, c in Counter(mega["forma_final"]).most_common(3)},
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


def main():
    ap = argparse.ArgumentParser(description="Taula d'ús del rival a partir dels conjunts revelats")
    ap.add_argument("--totes", action="store_true", help="fer servir totes les partides, no només les d'entrenament")
    args = ap.parse_args()
    sets = pd.read_parquet(SETS)
    sets = sets[sets["apte"]]
    if not args.totes:
        sets = sets[sets["particio"] == "entrenament"]
    table = build(sets)
    games = pd.read_parquet(GAMES)
    games = games[games["apte"]]
    if not args.totes:
        games = games[games["particio"] == "entrenament"]
    preview = preview_stats(games)
    meta = {"generat": time.strftime("%Y-%m-%d %H:%M"), "particions": "totes" if args.totes else "entrenament",
            "conjunts": int(len(sets)), "especies": len(table), "min_conjunts": MIN_SETS,
            "partides_vista_previa": int(len(games)), "especies_vista_previa": len(preview)}
    OUT.write_text(json.dumps({"meta": meta, "especies": table, "vista_previa": preview},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
