"""Dades de Pokémon Champions exportades del mod de Showdown (tools/export_dex.js)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent / "data" / "champions_dex.json"

# Codis de damageTaken de Showdown: 0 neutre, 1 súper eficaç, 2 poc eficaç, 3 immune
_EFFECTIVENESS = {0: 1.0, 1: 2.0, 2: 0.5, 3: 0.0}


@lru_cache(maxsize=50000)
def to_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def species(species_id: str) -> dict | None:
    return _data()["species"].get(to_id(species_id))


def move(move_id: str) -> dict | None:
    return _data()["moves"].get(to_id(move_id))


def type_effectiveness(move_type: str, defender_types: list[str]) -> float:
    chart = _data()["typeChart"]
    mult = 1.0
    for t in defender_types:
        mult *= _EFFECTIVENESS[chart[t].get(move_type, 0)]
    return mult


def weight(name: str) -> float:
    """Pes en kg (Low Kick, Heavy Slam...)."""
    return float((species(name) or species(name.split("-")[0]) or {}).get("weightkg") or 50.0)


def stat_value(base: int, stat_points: int, stat: str, nature_mult: float = 1.0) -> int:
    """Fórmula d'estadístiques de Champions a nivell 50 (data/mods/champions/scripts.ts)."""
    if stat == "hp":
        return base + stat_points + 75
    return int((base + stat_points + 20) * nature_mult)


# Naturaleses que canvien alguna estadística: (la que puja un 10%, la que baixa un 10%).
NATURES = {
    "adamant": ("atk", "spa"), "bold": ("def", "atk"), "brave": ("atk", "spe"), "calm": ("spd", "atk"),
    "careful": ("spd", "spa"), "gentle": ("spd", "def"), "hasty": ("spe", "def"), "impish": ("def", "spa"),
    "jolly": ("spe", "spa"), "lax": ("def", "spd"), "lonely": ("atk", "def"), "mild": ("spa", "def"),
    "modest": ("spa", "atk"), "naive": ("spe", "spd"), "naughty": ("atk", "spd"), "quiet": ("spa", "spe"),
    "rash": ("spa", "spd"), "relaxed": ("def", "spe"), "sassy": ("spd", "spe"), "timid": ("spe", "atk")}


def set_stats(form: str, points: dict, nature: str, base_form: str | None = None) -> dict[str, int] | None:
    """Estadístiques exactes d'un conjunt (punts i naturalesa) quan té la forma 'form'. Els PS són
    sempre els de la forma amb què comença (base_form)."""
    e, first = species(form), species(base_form or form)
    if e is None or first is None:
        return None
    up, down = NATURES.get(to_id(nature or ""), ("", ""))
    out = {s: stat_value(b, int(points.get(s) or 0), s, 1.1 if s == up else 0.9 if s == down else 1.0)
           for s, b in e["baseStats"].items()}
    out["hp"] = stat_value(first["baseStats"]["hp"], int(points.get("hp") or 0), "hp")
    return out


@lru_cache(maxsize=None)
def forms(name: str) -> list[str]:
    """Totes les formes de la mateixa espècie (megues i canvis de forma durant el combat)."""
    e = species(name)
    if e is None:
        return []
    base = e.get("baseSpecies") or e["name"]
    return [x["name"] for x in _data()["species"].values() if (x.get("baseSpecies") or x["name"]) == base]


def mega_species(name: str, item: str | None) -> str | None:
    """Nom de la mega que fa 'name' amb l'objecte 'item' (Charizardite Y → Charizard-Mega-Y).

    Cal que l'objecte sigui una megapedra d'aquesta espècie: acaba en -ite (o -ite X/Y/Z) i
    comença com l'espècie (Dragoninite, Lucarionite Z...)."""
    if not item or "-Mega" in name:
        return None
    item, base = to_id(item), to_id(name)
    stone = item[:-1] if item.endswith(("itex", "itey", "itez")) else item
    if not stone.endswith("ite") or not stone.startswith(base[:4]):
        return None
    for suffix in ([item[-1]] if stone != item else []) + [""]:
        sp = species(base + "mega" + suffix)
        if sp:
            return sp["name"]
    # Formes amb nom propi (Floette-Eternal → Floette-Mega, Meowstic → Meowstic-M-Mega):
    # la mega de la mateixa espècie base; si n'hi ha diverses, la primera.
    root = to_id(name.split("-")[0])
    megas = [sp["name"] for sid, sp in _data()["species"].items()
             if "-Mega" in sp["name"] and to_id(sp["name"].split("-")[0]) == root]
    return megas[0] if megas else None
