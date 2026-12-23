"""Cops d'atac d'un combat a partir dels missatges del protocol de Showdown.

El fan servir la validació de l'estimador de dany (aprenentatge/validar_dany.py), amb les
repeticions, i els agents en directe (agent/heuristic.py), per aprendre durant el combat què
porta el rival (agent/inferencia.py).

Un cop és un |move| d'atac contra el Pokémon actiu rival, sense [from] ni [miss], seguit del
primer |-damage| del defensor sense [from]. Per a cada cop es guarden les vistes de l'atacant
i del defensor (agent/estimator.View) de just abans del moviment, la vida del defensor abans i
després, i si ha estat crític, bloquejat (Disguise, Ice Face, Focus Sash, Substitute, Sturdy)
o un cop múltiple. Només és "net" (Hit.clean) si se'n pot treure el dany real d'un sol cop.

També detecta l'ordre de cada torn (Order): si els dos Pokémon actius fan un moviment de la
mateixa prioritat, el primer és el més ràpid (o empaten; amb Trick Room, el més lent). Es
descarten els torns amb Quick Claw, Quick Draw o Custap Berry, els moviments que una habilitat
pot avançar (Prankster, Gale Wings, Triage) o endarrerir (Stall, Mycelium Might), Grassy Glide
i els torns en què un dels dos ja no és el Pokémon de l'inici del torn.
"""

from __future__ import annotations

from typing import Callable

from agent import dex
from agent.perfil import OWN_STAT_MOVES
from aprenentatge.parser import Battle, _parse_hp, to_id

BLOCKERS = ("Disguise", "Ice Face", "Focus Sash", "Substitute", "Sturdy")
SCREENS = ("reflect", "lightscreen", "auroraveil")
ORDER_BREAKERS = ("Quick Claw", "Quick Draw", "Custap Berry")
# Habilitats que canvien la prioritat d'alguns moviments: si el Pokémon la pot tenir, no se
# sap la prioritat i el torn no compta.
PRIORITY_ABILITIES = {
    "prankster": lambda mv: mv["category"] == "Status",
    "galewings": lambda mv: mv["type"] == "Flying",
    "triage": lambda mv: "heal" in (mv["flags"] or []) or bool(mv["drain"]) or bool(mv["heal"]),
    "myceliummight": lambda mv: mv["category"] == "Status",
    "stall": lambda mv: True,
}


def priority(mon, move_id: str) -> int | None:
    """Prioritat d'un moviment, o None si una habilitat possible la podria canviar."""
    mv = dex.move(move_id)
    if mv is None or move_id == "grassyglide":
        return None
    if mon.ability:
        abilities = [to_id(mon.ability)]
    else:
        abilities = [to_id(a) for a in (dex.species(mon.species) or {}).get("abilities", [])]
    if any(a in PRIORITY_ABILITIES and PRIORITY_ABILITIES[a](mv) for a in abilities):
        return None
    return mv["priority"]


class Order:
    """Ordre d'un torn: first es va moure abans que second amb la mateixa prioritat. views són
    les vistes dels dos actius a l'inici del torn (amb Tailwind), weather el temps."""

    def __init__(self, first: str, second: str, views: dict, weather: dict, trick_room: bool,
                 species: dict, moves: dict):
        self.first, self.second = first, second
        self.views, self.weather, self.trick_room = views, weather, trick_room
        self.species, self.moves = species, moves


class Hit:
    def __init__(self, b: Battle, att_key: str, dfn_key: str, move: str, view_fn: Callable):
        from aprenentatge.simulador import _weather
        a_side, d_side = b.sides[att_key], b.sides[dfn_key]
        self.att_key, self.dfn_key = att_key, dfn_key
        self.att_mon, self.dfn_mon = a_side.active, d_side.active
        self.att_species, self.dfn_species = a_side.active.species, d_side.active.species
        self.att = view_fn(b, att_key, a_side.active)
        self.dfn = view_fn(b, dfn_key, d_side.active)
        self.weather = _weather(b)
        self.move = move
        self.hp_before = d_side.active.hp
        self.screens = [c for c in d_side.conditions if to_id(c) in SCREENS]
        self.crit = self.blocked = False
        self.hp_after: float | None = None
        self.n_damage = 0

    @property
    def clean(self) -> bool:
        if self.hp_after is None or self.crit or self.blocked or self.n_damage != 1:
            return False
        mv = dex.move(self.move)
        return bool(mv and mv["basePower"] not in (None, 0) and not mv["multihit"])

    @property
    def real(self) -> float:
        return self.hp_before - (self.hp_after or 0.0)

    @property
    def physical(self) -> bool:
        return dex.move(self.move)["category"] == "Physical"

    @property
    def own_stat(self) -> str:
        """El moviment, si fa servir una altra estadística (Body Press, Foul Play); si no, ""."""
        move_id = to_id(self.move)
        return move_id if move_id in OWN_STAT_MOVES else ""


class HitTracker:
    """Alimentat línia a línia; crida on_hit(hit) quan un cop s'acaba (sigui net o no).

    battle: el lector d'estat que ja es fa servir (s'alimenta aquí si own_battle és cert).
    view_fn(b, key, mon) → View: per defecte, simulador.view (el que veu un espectador)."""

    def __init__(self, on_hit: Callable, battle: Battle | None = None, view_fn: Callable | None = None,
                 own_battle: bool = True, on_order: Callable | None = None):
        if view_fn is None:
            from aprenentatge.simulador import view as view_fn
        self.on_hit, self.view_fn, self.on_order = on_hit, view_fn, on_order
        self.b = battle if battle is not None else Battle()
        self.own_battle = own_battle
        self.pending: Hit | None = None
        self._new_turn()

    def _new_turn(self) -> None:
        self._snap = None          # actius, vistes i camp a l'inici del torn (primer |move|)
        self._movers: dict = {}    # costat -> moviment (None: no compta), en ordre
        self._broken = False       # Quick Claw o similar: l'ordre no diu res de la velocitat

    def _order_move(self, b: Battle, parts: list[str]) -> None:
        from aprenentatge.simulador import _weather
        side = parts[1][:2]
        if side in self._movers or side not in b.sides:
            return
        if self._snap is None:
            if not all(b.sides[k].active for k in ("p1", "p2")):
                self._broken = True
                return
            views = {}
            for k in ("p1", "p2"):
                s = b.sides[k]
                try:
                    v = self.view_fn(b, k, s.active)
                except Exception:  # noqa: BLE001 - una espècie o forma rara no ha d'aturar res
                    self._broken = True
                    return
                v.tailwind = bool(s.conditions.get("tailwind"))
                views[k] = v
            self._snap = {"views": views, "weather": _weather(b), "trick_room": "trickroom" in b.pseudo,
                          "mons": {k: b.sides[k].active for k in ("p1", "p2")}}
        mon = b.sides[side].active
        move_id = to_id(parts[2])
        same = mon is self._snap["mons"][side]
        self._movers[side] = move_id if same and priority(mon, move_id) is not None else None
        if len(self._movers) == 2 and not self._broken and None not in self._movers.values():
            first, second = list(self._movers)
            if priority(self._snap["mons"][first], self._movers[first]) == priority(mon, move_id):
                snap = self._snap
                self.on_order(Order(first, second, snap["views"], snap["weather"], snap["trick_room"],
                                    {k: m.species for k, m in snap["mons"].items()}, dict(self._movers)))

    def close(self) -> None:
        if self.pending is not None:
            hit, self.pending = self.pending, None
            self.on_hit(hit)

    def feed(self, line: str) -> None:
        self.before(self.b, line)
        if self.own_battle and line.startswith("|"):
            self.b.feed(line)

    def before(self, b: Battle, line: str) -> None:
        """Processa una línia amb l'estat b d'abans d'aplicar-la, sense aplicar-la
        (per fer-lo servir com a parser.parse_log(line_hook=...))."""
        self.b = b
        if not line.startswith("|"):
            return
        parts = line.split("|")[1:]
        cmd = parts[0] if parts else ""
        if not cmd.startswith("-"):
            self.close()
        b = self.b
        if cmd == "turn":
            self._new_turn()
        elif cmd in ("-activate", "-enditem", "-item") and any(x in line for x in ORDER_BREAKERS):
            self._broken = True
        if (cmd == "move" and self.on_order is not None and len(parts) >= 3
                and all(not p.startswith("[from]") or p == "[from]lockedmove" for p in parts[3:])):
            try:
                self._order_move(b, parts)
            except Exception:  # noqa: BLE001 - l'ordre és opcional: mai no ha d'aturar res
                self._broken = True
        if cmd == "move" and len(parts) >= 4 and not any(p.startswith("[from]") for p in parts[4:]):
            att_key, tgt = parts[1][:2], parts[3]
            mv = dex.move(to_id(parts[2]))
            dfn_key = "p2" if att_key == "p1" else "p1"
            if (mv and mv["category"] != "Status" and tgt[:2] == dfn_key and "[miss]" not in parts
                    and att_key in b.sides and b.sides[att_key].active and b.sides[dfn_key].active):
                try:
                    self.pending = Hit(b, att_key, dfn_key, mv["name"], self.view_fn)
                except Exception:  # noqa: BLE001 - una espècie o forma rara no ha d'aturar res
                    self.pending = None
        elif self.pending is not None:
            p = self.pending
            if cmd == "-crit":
                p.crit = True
            elif cmd in ("-activate", "-enditem", "-start", "-block", "-immune") and any(x in line for x in BLOCKERS):
                p.blocked = True
            elif cmd == "-damage" and parts[1][:2] == p.dfn_key and not any(q.startswith("[from]") for q in parts[3:]):
                p.hp_after = _parse_hp(parts[2])[0]
                p.n_damage += 1
