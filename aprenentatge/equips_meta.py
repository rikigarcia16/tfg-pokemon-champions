"""Equips de prova del metajoc d'individuals, presos de les repeticions.

Ús:  python -m aprenentatge.equips_meta [--equips 10] [--min-jugadors 5]
     python -m aprenentatge.equips_meta --equips 40 --carpeta teams/banc     (els del banc de proves)

La previsualització mostra els sis Pokémon de cada jugador, així que els equips són reals:
es trien els que han fet servir més jugadors diferents (persones, no bots): els 3 primers, els
més usats a M-D (el format vigent), i la resta, els més usats a M-C i M-D junts. Dos equips no
poden tenir més de 3 espècies en comú, perquè el banc de proves sigui variat.

Cada conjunt surt del que van revelar aquests mateixos jugadors amb aquest equip:
- moviments: els 4 més vistos; si se'n veuen menys, es completa amb la taula d'ús global;
- habilitat i objecte: els més vistos (l'objecte, sense repetir-ne cap dins l'equip);
- megapedra: si l'espècie megaevoluciona en almenys la meitat de les partides (un equip en pot
  portar més d'una, però en cada combat només en megaevoluciona un).
Els punts d'estadística i la naturalesa no es veuen mai a les repeticions: se'n posa un
repartiment típic segons els moviments i la velocitat base (vegeu sp_and_nature).

Escriu teams/meta/metaNN.txt i teams/meta/equips.json (procedència i què s'ha suposat) i
valida cada equip contra el format amb tools/validate.js. Només surten dades agregades.
teams/meta/ són els 10 primers, per jugar-hi; teams/banc/, els 40 que compleixen la mateixa
norma, per mesurar l'agent (agent/banc.py): amb 10 equips, el resultat depenia massa de quins eren.
"""

from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from agent import dex
from agent.config import FORMAT
from agent.rival import usage

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "aprenentatge" / "dades" / "dataset"
OUT = ROOT / "teams" / "meta"
NODE = ROOT / "tools" / "node-v22.11.0-win-x64" / "node.exe"
FALLBACK_ITEMS = ["Sitrus Berry", "Leftovers", "Focus Sash", "Life Orb", "Lum Berry",
                  "Choice Scarf", "Mental Herb", "White Herb", "Shuca Berry", "Expert Belt"]
MAX_SHARED = 3


def human_teams(regs=("M-C", "M-D")) -> pd.DataFrame:
    g = pd.read_parquet(DATA / "partides.parquet")
    g = g[g["regulacio"].isin(regs)]
    rows = []
    for side in ("p1", "p2"):
        x = g[["id", "regulacio", f"equip_{side}", f"jugador_{side}", f"bot_{side}", f"rating_{side}"]].copy()
        x.columns = ["id", "regulacio", "equip", "jugador", "bot", "rating"]
        x["costat"] = side
        rows.append(x)
    t = pd.concat(rows, ignore_index=True)
    t = t[~t["bot"] & (t["equip"].str.count("/") == 5)].copy()
    t["clau"] = t["equip"].map(lambda s: "/".join(sorted(s.split("/"))))
    return t


def pick_teams(t: pd.DataFrame, n: int, min_players: int, n_md: int = 3) -> list[dict]:
    """Els n_md primers, els més usats a M-D (el format vigent, amb menys partides); la resta,
    els més usats a M-C i M-D junts."""
    chosen = _rank(t[t["regulacio"] == "M-D"], n_md, 3, [])
    return _rank(t, n, min_players, chosen)


def _rank(t: pd.DataFrame, n: int, min_players: int, chosen: list[dict]) -> list[dict]:
    ranked = (t.groupby("clau").agg(jugadors=("jugador", "nunique"), partides=("id", "size"),
                                    rating=("rating", "median"),
                                    regulacions=("regulacio", lambda r: sorted(set(r))))
              .sort_values(["jugadors", "partides"], ascending=False).reset_index())
    chosen = list(chosen)
    for r in ranked.itertuples():
        if r.jugadors < min_players or len(chosen) == n:
            break
        species = set(r.clau.split("/"))
        if any(len(species & set(c["especies"])) > MAX_SHARED or species == set(c["especies"]) for c in chosen):
            continue
        chosen.append({"especies": r.clau.split("/"), "jugadors": int(r.jugadors), "partides": int(r.partides),
                       "rating_mediana": None if pd.isna(r.rating) else float(r.rating),
                       "regulacions": list(r.regulacions)})
    return chosen


def mega_stones() -> dict[str, dict[str, str]]:
    out = subprocess.run([str(NODE), str(ROOT / "tools" / "megapedres.js")], capture_output=True,
                         text=True, cwd=ROOT, check=True).stdout
    return json.loads(out)


def sp_and_nature(species: str, moves: list[str]) -> tuple[str, str, str]:
    """Repartiment típic de 66 punts i naturalesa (supòsit: no es veuen a les repeticions)."""
    data = [dex.move(m) for m in moves]
    base = dex.species(species)["baseStats"]
    # Atacant físic o especial: per la potència dels moviments; en empat, per l'estadística base.
    phys = sum(m["basePower"] or 0 for m in data if m and m["category"] == "Physical")
    spec = sum(m["basePower"] or 0 for m in data if m and m["category"] == "Special")
    physical = phys > spec or (phys == spec and base["atk"] >= base["spa"])
    label = "Atk" if physical else "SpA"
    if base["spe"] >= 90:
        return f"2 HP / 32 {label} / 32 Spe", "Jolly" if physical else "Timid", "ràpid"
    nature = "Adamant" if physical else "Modest"
    if base["spe"] >= 60:
        return f"2 HP / 32 {label} / 32 Spe", nature, "ofensiu"
    return f"32 HP / 32 {label} / 2 Def", nature, "lent i resistent"


def build_set(species: str, rows: pd.DataFrame, used_items: set[str], stones: dict,
              all_rows: pd.DataFrame) -> tuple[str, dict]:
    notes = {"especie": species, "conjunts_vistos": int(len(rows))}
    moves = collections.Counter(m for s in rows["moviments"] for m in s.split("/") if m)
    chosen = [m for m, _ in moves.most_common() if dex.move(m)][:4]
    notes["moviments_vistos"] = len(chosen)
    u = usage(species)
    # Si amb aquest equip se n'han vist menys de 4, es completa amb el que porta l'espècie en
    # qualsevol equip de persones (inclou M-D, que no és a la taula d'ús d'entrenament).
    anywhere = collections.Counter(m for s in all_rows["moviments"] for m in s.split("/") if m)
    for m, _ in anywhere.most_common():
        if len(chosen) == 4:
            break
        if m not in chosen and dex.move(m):
            chosen.append(m)
    if len(chosen) < 4 and u:
        for m, _ in sorted(u["moviments"].items(), key=lambda kv: -kv[1]):
            if len(chosen) == 4:
                break
            if m not in chosen and dex.move(m):
                chosen.append(m)

    abilities = dex.species(species)["abilities"]
    # Només les de la forma base: la que es revela després de megaevolucionar és la de la mega.
    legal = {dex.to_id(a) for a in abilities}
    seen = collections.Counter(a for a in rows["habilitat"] if a and dex.to_id(a) in legal)
    if seen:
        ability, notes["habilitat"] = seen.most_common(1)[0][0], "vista"
    elif u and u.get("habilitats"):
        best = max(u["habilitats"].items(), key=lambda kv: kv[1])[0]
        ability = next((a for a in abilities if dex.to_id(a) == dex.to_id(best)), abilities[0])
        notes["habilitat"] = "taula d'ús"
    else:
        ability, notes["habilitat"] = abilities[0], "primera de l'espècie"

    item, form = None, species
    mega_rate = float(rows["mega"].mean()) if len(rows) else 0.0
    if mega_rate >= 0.5:
        target = rows.loc[rows["mega"] == 1, "forma_final"].mode()
        for stone, m in stones.items():
            if not target.empty and m.get(species) == target.iloc[0] and stone not in used_items:
                item, form = stone, target.iloc[0]
                break
    notes["mega"] = form if item else None
    if not item:
        for it, _ in collections.Counter(o for o in rows["objecte"] if o and o not in stones).most_common():
            if it not in used_items:
                item, notes["objecte"] = it, "vist"
                break
    if not item:
        item = next(i for i in FALLBACK_ITEMS if i not in used_items)
        notes["objecte"] = "suposat"
    used_items.add(item)

    evs, nature, role = sp_and_nature(form, chosen)
    notes["rol_suposat"] = role
    lines = [f"{species} @ {item}", f"Ability: {ability}", "Level: 50", f"EVs: {evs}", f"{nature} Nature"]
    lines += [f"- {dex.move(m)['name']}" for m in chosen]
    return "\n".join(lines), notes


def validate(path: Path) -> tuple[bool, str]:
    r = subprocess.run([str(NODE), str(ROOT / "tools" / "validate.js"), FORMAT, str(path)],
                       capture_output=True, text=True, cwd=ROOT)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def main():
    ap = argparse.ArgumentParser(description="Equips de prova del metajoc d'individuals")
    ap.add_argument("--equips", type=int, default=10)
    ap.add_argument("--min-jugadors", type=int, default=5)
    ap.add_argument("--carpeta", type=Path, default=OUT, help="on s'escriuen (per defecte, teams/meta)")
    args = ap.parse_args()
    out = args.carpeta.resolve()

    t = human_teams()
    sets = pd.read_parquet(DATA / "conjunts.parquet")
    stones = mega_stones()
    human_sets = sets.merge(t[["id", "costat"]], on=["id", "costat"])
    out.mkdir(parents=True, exist_ok=True)
    report = []
    for i, team in enumerate(pick_teams(t, args.equips, args.min_jugadors), 1):
        uses = t[t["clau"] == "/".join(team["especies"])][["id", "costat"]]
        rows = sets.merge(uses, on=["id", "costat"])
        # Ordre de l'equip: el més habitual entre els jugadors (el primer sol ser el líder).
        order = t[t["clau"] == "/".join(team["especies"])]["equip"].mode().iloc[0].split("/")
        used, blocks, notes = set(), [], []
        # Primer les espècies que megaevolucionen més, perquè agafin la seva pedra.
        rate = {s: float(rows.loc[rows["especie"] == s, "mega"].mean() or 0) for s in order}
        for sp in sorted(order, key=lambda s: -rate[s]):
            text, note = build_set(sp, rows[rows["especie"] == sp], used, stones,
                                   human_sets[human_sets["especie"] == sp])
            blocks.append((order.index(sp), text))
            notes.append(note)
        name = f"{out.name}{i:02d}"
        path = out / f"{name}.txt"
        path.write_text("\n\n".join(b for _, b in sorted(blocks)) + "\n", encoding="utf-8")
        ok, msg = validate(path)
        report.append({"nom": name, **team, "legal": ok, "validador": msg.replace(str(ROOT) + "\\", "").replace(str(ROOT), ""), "conjunts": notes})
        print(f"{name}: {'/'.join(order)} · {team['jugadors']} jugadors, {team['partides']} partides · "
              f"{'legal' if ok else 'NO LEGAL: ' + msg}")
    (out / "equips.json").write_text(json.dumps({"format": FORMAT, "equips": report}, indent=2,
                                                ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
