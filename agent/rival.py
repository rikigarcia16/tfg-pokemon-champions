"""Què és probable que porti el rival, segons la taula d'ús (agent/data/us_rival*.json).

Les taules es construeixen amb python -m aprenentatge.us_rival a partir de les repeticions
públiques. Si no hi són, o l'espècie no hi surt, les funcions tornen None / llistes buides i
l'agent fa servir els supòsits de sempre (habilitats uniformes, atac STAB suposat).

N'hi ha dues, i use() diu quina es fa servir:
  - "entrenament" (per defecte): només les partides d'entrenament, que són d'abans de M-D. És la de
    les validacions, que es fan amb partides que no ha vist, i la del banc de proves, perquè
    l'agent de referència sigui sempre el mateix.
  - "producte": totes les partides, també les de M-D. És la de l'informe de partida i la dels
    combats contra persones: un de cada cinc Pokémon que es veuen a M-D no surt a l'altra.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import dex

DATA = Path(__file__).resolve().parent / "data"
TABLES = {"entrenament": DATA / "us_rival.json", "producte": DATA / "us_rival_producte.json"}
MIN_MOVE_P = 0.2         # moviments menys probables no es consideren opcions del rival
MIN_MEGA_P = 0.5         # a partir d'aquí se suposa que porta la megapedra


active = "entrenament"
version = 0             # canvia amb cada use(): per als resultats que se'n guarden en altres mòduls


@lru_cache(maxsize=None)
def _read(name: str) -> dict:
    path = TABLES[name]
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def use(name: str) -> None:
    """Quina taula es fa servir: "entrenament" o "producte"."""
    global active, version
    active, version = name, version + (name != active)


def _full() -> dict:
    return _read(active)


def _table() -> dict:
    return _full().get("especies", {})


def preview_rates(species: str) -> tuple[float, float]:
    """(fracció d'equips en què es porta, fracció en què surt primer) de l'espècie a la vista
    prèvia. Sense dades: 1/2 i 1/6 (tria a l'atzar de 3 de 6)."""
    t = _full().get("vista_previa", {})
    e = t.get(dex.to_id(species)) or t.get(dex.to_id(species.split("-")[0]))
    return (e["portat"], e["primer"]) if e else (0.5, 1 / 6)


def usage(species: str) -> dict | None:
    """Entrada de la taula per a l'espècie (o la seva forma base; les megues, la base)."""
    t = _table()
    sid = dex.to_id(species.split("-Mega")[0])
    if sid in t:
        return t[sid]
    entry = dex.species(species)
    base = dex.to_id(entry.get("baseSpecies", "")) if entry else ""
    return t.get(base) or t.get(dex.to_id(species.split("-")[0]))


def ability_weights(species: str) -> dict[str, float] | None:
    u = usage(species)
    return dict(u["habilitats"]) if u and u.get("habilitats") else None


def likely_moves(species: str, known: list[str], slots: int = 4) -> list[str]:
    """Moviments no revelats més probables, fins a completar 'slots' amb els coneguts."""
    u = usage(species)
    if not u:
        return []
    out = []
    for move, p in sorted(u["moviments"].items(), key=lambda kv: -kv[1]):
        if len(known) + len(out) >= slots or p < MIN_MOVE_P:
            break
        if move not in known and dex.move(move):
            out.append(move)
    return out


def likely_mega(species: str) -> str | None:
    """Forma mega que se suposa si l'espècie megaevoluciona sovint (i encara no s'ha vist)."""
    u = usage(species)
    if not u or u["mega"] < MIN_MEGA_P or not u["formes_mega"]:
        return None
    form = max(u["formes_mega"].items(), key=lambda kv: kv[1])[0]
    return form if dex.species(form) else None


def item_rate(species: str, item: str) -> float:
    """Fracció dels objectes revelats de l'espècie que són 'item' (nom de Showdown, p. ex.
    "Focus Sash"). Un objecte només es veu quan fa efecte: és una aproximació de la probabilitat
    que el porti."""
    u = usage(species)
    return float(((u or {}).get("objectes_revelats") or {}).get(item, 0.0))
