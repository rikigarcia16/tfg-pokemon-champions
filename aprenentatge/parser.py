"""Lector de repeticions de Pokémon Showdown (individuals, Champions).

Converteix el log d'una repetició en:
  - una fila per torn amb l'estat PÚBLIC al principi del torn (el que veu un espectador),
    les accions que fa cada jugador en aquell torn i qui acaba guanyant la partida;
  - les dades de la partida (jugadors, rànquings, equips, com acaba);
  - el que s'ha revelat de cada Pokémon (moviments, objecte, habilitat), per al model del rival.

No llegeix fitxers ni sap res de noms reals: rep el text del log i retorna diccionaris.
Tot el que és pseudonimització, bots i escriptura és a construir_dataset.py.

Limitacions conegudes (poc freqüents, documentades a les notes):
  - Il·lusió (Zoroark): el Pokémon disfressat es dona per revelat fins al "replace".
  - Els PS són percentatges (el log públic no dona PS exactes).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STATS = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")
STATUSES = ("brn", "par", "psn", "tox", "slp", "frz")
VOLATILES = ("substitute", "leechseed", "confusion", "taunt", "encore", "partiallytrapped")
SIDE_CONDITIONS = ("stealthrock", "spikes", "toxicspikes", "stickyweb",
                   "reflect", "lightscreen", "auroraveil", "tailwind", "safeguard", "mist")
TERRAINS = ("electricterrain", "grassyterrain", "mistyterrain", "psychicterrain")
PSEUDO_WEATHER = ("trickroom", "gravity", "magicroom", "wonderroom")
SLOTS = 3          # BSS: se'n trien 3 dels 6
# Esdeveniments d'atzar d'un torn, per jugador: crítics que fa, atacs que falla i torns que
# perd per atzar (paràlisi total, retrocés, congelació, enamorament, es pega per confusió).
LUCK = ("crits", "fallades", "bloquejat")
LUCK_CANT = ("par", "flinch", "frz", "attract")
PREVIEW = 6


def to_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _effect_id(text: str) -> str:
    """'move: Stealth Rock' -> 'stealthrock'; 'ability: Drought' -> 'drought'."""
    if ":" in text:
        text = text.split(":", 1)[1]
    return to_id(text)


def _species(details: str) -> str:
    """'Charizard-Mega-Y, L50, F' -> 'Charizard-Mega-Y'."""
    return details.split(",")[0].strip()


def _match_preview(species: str, preview: list) -> str:
    """Troba l'espècie de la vista prèvia que correspon a la del combat."""
    sid = to_id(species)
    no_mega = to_id(re.split(r"-Mega\b", species)[0])
    for key in (sid, no_mega):
        for p in preview:
            if to_id(p.rstrip("-*")) == key:
                return p
    base = to_id(species.split("-")[0])
    for p in preview:   # formes: 'Urshifu-*', 'Mimikyu' -> 'Mimikyu-Busted'
        if to_id(p.split("-")[0]) == base:
            return p
    return ""


@dataclass
class Mon:
    species: str
    preview_species: str = ""
    hp: float = 1.0
    status: str = ""
    fainted: bool = False
    mega: bool = False
    item: str = ""            # objecte revelat
    item_lost: bool = False   # l'ha gastat o perdut
    ability: str = ""         # habilitat revelada
    moves: list = field(default_factory=list)


@dataclass
class Side:
    name: str = ""
    rating: int | None = None
    preview: list = field(default_factory=list)       # 6 espècies de la vista prèvia
    mons: list = field(default_factory=list)           # Pokémon revelats, en ordre d'aparició
    by_ident: dict = field(default_factory=dict)       # 'Nom al combat' -> Mon
    active: Mon | None = None
    boosts: dict = field(default_factory=lambda: dict.fromkeys(STATS, 0))
    volatiles: set = field(default_factory=set)
    conditions: dict = field(default_factory=dict)     # condició -> capes
    mega_used: bool = False
    teamsize: int = SLOTS
    action: str = ""                                    # acció del torn en curs
    mega_now: bool = False
    forced_out: bool = False                            # Eject Button / Eject Pack
    luck: dict = field(default_factory=lambda: dict.fromkeys(LUCK, 0))
    last_move: str = ""
    active_new: bool = False                            # l'actiu s'ha revelat en aquesta entrada
    entry_state: tuple = (1.0, "")                       # PS i estat en entrar (per a la Il·lusió)
    moves_before: list = field(default_factory=list)
    moves_this_entry: list = field(default_factory=list)

    def alive(self) -> int:
        return self.teamsize - sum(m.fainted for m in self.mons)

    def hp_total(self) -> float:
        """Suma de PS dels que porta (els no revelats compten sencers)."""
        unseen = max(0, self.teamsize - len(self.mons))
        return sum(0.0 if m.fainted else m.hp for m in self.mons) + unseen


def _parse_hp(text: str) -> tuple[float, str | None]:
    """'57/100 par' -> (0.57, 'par');  '0 fnt' -> (0.0, 'fnt');  '100/100' -> (1.0, None)."""
    parts = text.split()
    status = parts[1] if len(parts) > 1 else None
    if parts[0] == "0":
        return 0.0, status or "fnt"
    num, _, den = parts[0].partition("/")
    den = den.rstrip("gyr")      # barra de color quan no es mostren percentatges exactes
    return (int(num) / int(den) if den else float(num) / 100), status


class Battle:
    """Segueix l'estat públic d'un combat línia a línia."""

    def __init__(self) -> None:
        self.sides = {"p1": Side(), "p2": Side()}
        self.weather = ""
        self.terrain = ""
        self.pseudo: set = set()
        self.turn = 0
        self.started = False
        self.start_time: int | None = None
        self.winner: str | None = None       # 'p1', 'p2' o None (empat / inacabada)
        # normal | forfeit | timer | disconnect | other | tie | incomplete | not_started
        self.ending = "normal"
        self.rows: list = []
        self.upkeep = False
        self.on_turn = None                   # funció opcional cridada a l'inici de cada torn
        self.warnings: list = []

    # ---------------------------------------------------------------- utilitats
    def _side_mon(self, ident: str) -> tuple[Side, Mon | None]:
        """'p1a: Nom' -> (costat, Pokémon). Si no se'l coneix, retorna l'actiu."""
        side = self.sides[ident[:2]]
        name = ident.split(":", 1)[1].strip() if ":" in ident else ""
        return side, side.by_ident.get(name, side.active)

    def _reveal(self, side: Side, name: str, species: str) -> Mon:
        mon = side.by_ident.get(name)
        if mon is None:
            mon = Mon(species=species)
            mon.preview_species = _match_preview(species, side.preview)
            side.mons.append(mon)
            side.by_ident[name] = mon
        else:
            mon.species = species
        return mon

    @staticmethod
    def _source(parts: list[str]) -> str:
        for p in parts:
            if p.startswith("[from]"):
                return p[6:].strip()
        return ""

    def _note_ability_item(self, ident: str, parts: list[str]) -> None:
        """Les etiquetes '[from] ability: X' / '[from] item: Y' revelen informació."""
        src = self._source(parts)
        if not src or ident[:2] not in self.sides:
            return
        of = next((p[4:].strip() for p in parts if p.startswith("[of]")), "")
        owner = of or ident
        _, mon = self._side_mon(owner)
        if mon is None:
            return
        if src.startswith("ability:"):
            mon.ability = mon.ability or src.split(":", 1)[1].strip()
        elif src.startswith("item:"):
            mon.item = mon.item or src.split(":", 1)[1].strip()

    # ---------------------------------------------------------------- foto per torn
    def snapshot(self) -> dict:
        row = {"torn": self.turn, "clima": self.weather, "terreny": self.terrain}
        for p in PSEUDO_WEATHER:
            row[p] = int(p in self.pseudo)
        for key, s in self.sides.items():
            a = s.active
            row[f"{key}_vius"] = s.alive()
            row[f"{key}_revelats"] = len(s.mons)
            row[f"{key}_ps_total"] = round(s.hp_total(), 4)
            row[f"{key}_mega_usada"] = int(s.mega_used)
            row[f"{key}_actiu"] = a.species if a else ""
            row[f"{key}_actiu_ps"] = round(a.hp, 4) if a else 0.0
            row[f"{key}_actiu_estat"] = a.status if a else ""
            for st in STATS:
                row[f"{key}_boost_{st}"] = s.boosts[st]
            for v in VOLATILES:
                row[f"{key}_{v}"] = int(v in s.volatiles)
            for c in SIDE_CONDITIONS:
                row[f"{key}_{c}"] = s.conditions.get(c, 0)
            n_status = sum(1 for m in s.mons if m.status and not m.fainted)
            row[f"{key}_amb_estat"] = n_status
            # Banqueta: espècie i PS dels revelats que no són a camp
            bench = [m for m in s.mons if m is not a]
            for i in range(SLOTS - 1):
                m = bench[i] if i < len(bench) else None
                row[f"{key}_banc{i + 1}"] = m.species if m else ""
                row[f"{key}_banc{i + 1}_ps"] = (0.0 if m.fainted else round(m.hp, 4)) if m else -1.0
                row[f"{key}_banc{i + 1}_estat"] = m.status if m else ""
        return row

    def _close_turn(self) -> None:
        """Afegeix a la fila del torn que s'acaba les accions que s'hi han fet."""
        if self.rows:
            row = self.rows[-1]
            for key, s in self.sides.items():
                row[f"{key}_accio"] = s.action
                row[f"{key}_mega"] = int(s.mega_now)
                for k, v in s.luck.items():
                    row[f"{key}_sort_{k}"] = v
        self.upkeep = False
        for s in self.sides.values():
            s.action = ""
            s.mega_now = False
            s.forced_out = False
            s.luck = dict.fromkeys(LUCK, 0)

    def _set_action(self, side: Side, action: str) -> None:
        if not side.action and self.turn > 0 and not self.upkeep and not side.forced_out:
            side.action = action

    def _h_upkeep(self, a, minor):
        self.upkeep = True

    # ---------------------------------------------------------------- línies
    def feed(self, line: str) -> None:
        if not line.startswith("|"):
            return
        parts = line.split("|")[1:]
        if not parts:
            return
        cmd, args = parts[0], parts[1:]
        handler = getattr(self, "_h_" + cmd.lstrip("-").replace("-", "_"), None)
        if handler is not None:
            try:
                handler(args, minor=cmd.startswith("-"))
            except (IndexError, KeyError, ValueError) as exc:
                self.warnings.append(f"torn {self.turn}: {line[:80]} ({exc.__class__.__name__})")

    # --- capçalera
    def _h_player(self, a, minor):
        if len(a) >= 2 and a[1]:
            s = self.sides[a[0]]
            s.name = a[1]
            if len(a) >= 4 and a[3].strip().isdigit():
                s.rating = int(a[3])

    def _h_poke(self, a, minor):
        self.sides[a[0]].preview.append(_species(a[1]))

    def _h_teamsize(self, a, minor):
        self.sides[a[0]].teamsize = int(a[1])

    def _h_turn(self, a, minor):
        self._close_turn()
        self.turn = int(a[0])
        self.rows.append(self.snapshot())
        if self.on_turn is not None:
            self.on_turn(self)

    def _h_win(self, a, minor):
        self._close_turn()
        name = a[0]
        for key, s in self.sides.items():
            if s.name == name:
                self.winner = key
        if self.winner is None:
            for key, s in self.sides.items():   # alguns logs canvien majúscules o símbols
                if to_id(s.name) == to_id(name):
                    self.winner = key

    def _h_tie(self, a, minor):
        self._close_turn()
        self.ending = "tie"

    def _h_message(self, a, minor):
        text = a[0] if a else ""
        if "forfeited" in text:
            self.ending = "forfeit"
        elif "due to inactivity" in text:
            self.ending = "timer"
        elif "offline too long" in text:
            self.ending = "disconnect"
        elif " lost " in text:
            self.ending = "other"

    _h_raw = None  # els missatges 'raw' no afecten l'estat

    def _h_inactive(self, a, minor):
        if a and "lost due to inactivity" in a[0]:
            self.ending = "timer"

    # --- canvis de Pokémon
    def _switch_in(self, a, drag: bool):
        side = self.sides[a[0][:2]]
        name = a[0].split(":", 1)[1].strip()
        species = _species(a[1])
        baton = side.last_move == "batonpass"
        if not baton:
            side.boosts = dict.fromkeys(STATS, 0)
            side.volatiles = set()
        else:
            side.volatiles &= {"substitute", "leechseed", "confusion"}
        side.volatiles.discard("partiallytrapped")
        if not drag:
            self._set_action(side, "switch:" + to_id(species.split("-Mega")[0]))
        side.active_new = name not in side.by_ident
        mon = self._reveal(side, name, species)
        side.entry_state = (mon.hp, mon.status)
        side.moves_before = list(mon.moves)
        side.moves_this_entry = []
        if len(a) > 2:
            mon.hp, st = _parse_hp(a[2])
            mon.status = "" if st in (None, "fnt") else st
        side.active = mon
        side.last_move = ""

    def _h_switch(self, a, minor):
        self._switch_in(a, drag=False)

    def _h_drag(self, a, minor):
        self._switch_in(a, drag=True)

    def _h_replace(self, a, minor):
        # Il·lusió (Zoroark): el que hi ha a camp era un altre Pokémon. La línia porta el nom
        # real; el disfressat torna a l'estat que tenia abans d'entrar.
        side = self.sides[a[0][:2]]
        name = a[0].split(":", 1)[1].strip()
        fake = side.active
        real = self._reveal(side, name, _species(a[1]))
        if fake is not None and fake is not real:
            real.hp, real.status = fake.hp, fake.status
            real.moves.extend(m for m in side.moves_this_entry if m not in real.moves)
            if side.active_new:          # només l'havíem "vist" disfressat
                side.mons.remove(fake)
                for k in [k for k, v in side.by_ident.items() if v is fake]:
                    del side.by_ident[k]
            else:                        # el de veritat ja era conegut: desfem el que no era seu
                fake.hp, fake.status = side.entry_state
                fake.moves = [m for m in fake.moves if m not in side.moves_this_entry or m in side.moves_before]
        side.active = real

    def _h_detailschange(self, a, minor):
        side, mon = self._side_mon(a[0])
        if mon is not None:
            mon.species = _species(a[1])
            if "-Mega" in mon.species:
                mon.mega = True

    def _h_formechange(self, a, minor):
        pass  # canvis temporals (Aegislash, etc.): no canvien l'espècie del Pokémon

    def _h_mega(self, a, minor):
        side, mon = self._side_mon(a[0])
        side.mega_used = True
        side.mega_now = True
        if mon is not None:
            mon.mega = True
            if len(a) > 2 and a[2]:
                mon.item = a[2]

    def _h_faint(self, a, minor):
        side, mon = self._side_mon(a[0])
        if mon is not None:
            mon.fainted = True
            mon.hp = 0.0
            mon.status = ""

    # --- accions
    def _h_move(self, a, minor):
        side, mon = self._side_mon(a[0])
        move = to_id(a[1])
        from_other = any(p.startswith("[from]") for p in a[2:])
        if not from_other:
            self._set_action(side, "move:" + move)
            side.last_move = move
            if mon is not None and move not in mon.moves and move != "struggle":
                mon.moves.append(move)
            if mon is side.active:
                side.moves_this_entry.append(move)

    def _h_cant(self, a, minor):
        side, _ = self._side_mon(a[0])
        reason = _effect_id(a[1]) if len(a) > 1 else ""
        self._set_action(side, "cant:" + reason)
        if reason in LUCK_CANT:
            side.luck["bloquejat"] += 1

    # --- atzar
    def _other(self, side: Side) -> Side:
        return self.sides["p2"] if side is self.sides["p1"] else self.sides["p1"]

    def _h_crit(self, a, minor):
        target, _ = self._side_mon(a[0])
        self._other(target).luck["crits"] += 1       # el crític el fa el rival de qui el rep

    def _h_miss(self, a, minor):
        attacker, _ = self._side_mon(a[0])
        attacker.luck["fallades"] += 1

    # --- PS i estats
    def _hp_change(self, a, minor):
        side, mon = self._side_mon(a[0])
        if "[from] confusion" in a:
            side.luck["bloquejat"] += 1                # es pega a si mateix
        if mon is None:
            return
        mon.hp, st = _parse_hp(a[1])
        if st == "fnt":
            mon.hp = 0.0
        elif st is not None:
            mon.status = st
        self._note_ability_item(a[0], a)

    _h_damage = _hp_change
    _h_heal = _hp_change
    _h_sethp = _hp_change

    def _h_status(self, a, minor):
        _, mon = self._side_mon(a[0])
        if mon is not None:
            mon.status = a[1]
        self._note_ability_item(a[0], a)

    def _h_curestatus(self, a, minor):
        _, mon = self._side_mon(a[0])
        if mon is not None:
            mon.status = ""

    def _h_cureteam(self, a, minor):
        side = self.sides[a[0][:2]]
        for m in side.mons:
            m.status = ""

    # --- modificadors d'estadístiques
    def _h_boost(self, a, minor, sign=1):
        side, _ = self._side_mon(a[0])
        st = a[1]
        if st in side.boosts:
            side.boosts[st] = max(-6, min(6, side.boosts[st] + sign * int(a[2])))
        self._note_ability_item(a[0], a)

    def _h_unboost(self, a, minor):
        self._h_boost(a, minor, sign=-1)

    def _h_setboost(self, a, minor):
        side, _ = self._side_mon(a[0])
        if a[1] in side.boosts:
            side.boosts[a[1]] = int(a[2])

    def _h_clearboost(self, a, minor):
        side, _ = self._side_mon(a[0])
        side.boosts = dict.fromkeys(STATS, 0)

    def _h_clearallboost(self, a, minor):
        for s in self.sides.values():
            s.boosts = dict.fromkeys(STATS, 0)

    def _h_clearnegativeboost(self, a, minor):
        side, _ = self._side_mon(a[0])
        side.boosts = {k: max(0, v) for k, v in side.boosts.items()}

    def _h_clearpositiveboost(self, a, minor):
        side, _ = self._side_mon(a[0])
        side.boosts = {k: min(0, v) for k, v in side.boosts.items()}

    def _h_invertboost(self, a, minor):
        side, _ = self._side_mon(a[0])
        side.boosts = {k: -v for k, v in side.boosts.items()}

    def _h_copyboost(self, a, minor):
        src, _ = self._side_mon(a[0])
        dst, _ = self._side_mon(a[1])
        dst.boosts = dict(src.boosts)

    def _h_swapboost(self, a, minor):
        s1, _ = self._side_mon(a[0])
        s2, _ = self._side_mon(a[1])
        stats = [x.strip() for x in a[2].split(",")] if len(a) > 2 and a[2] and not a[2].startswith("[") else list(STATS)
        for st in stats:
            if st in s1.boosts:
                s1.boosts[st], s2.boosts[st] = s2.boosts[st], s1.boosts[st]

    # --- efectes volàtils (desapareixen en canviar)
    def _h_start(self, a, minor):  # 'start' sense guió és l'inici del combat
        if not minor:
            self.started = True
            return
        side, _ = self._side_mon(a[0])
        eff = _effect_id(a[1])
        if eff in VOLATILES or eff == "slowstart":   # Slow Start no és una característica del model
            side.volatiles.add(eff)
        self._note_ability_item(a[0], a)

    def _h_end(self, a, minor):
        side, _ = self._side_mon(a[0])
        eff = _effect_id(a[1])
        side.volatiles.discard(eff)
        if "[partiallytrapped]" in a:
            side.volatiles.discard("partiallytrapped")

    def _h_activate(self, a, minor):
        if a and a[0][:2] in self.sides and len(a) > 1:
            if _effect_id(a[1]) in ("infestation", "whirlpool", "firespin", "sandtomb",
                                    "magmastorm", "wrap", "bind", "clamp", "thundercage"):
                side, _ = self._side_mon(a[0])
                side.volatiles.add("partiallytrapped")

    # --- objectes i habilitats
    def _h_item(self, a, minor):
        _, mon = self._side_mon(a[0])
        src = self._source(a)
        if mon is not None and not src.startswith("move:"):   # Trick/Switcheroo: no és el seu
            mon.item = a[1]
            mon.item_lost = False

    def _h_enditem(self, a, minor):
        side, mon = self._side_mon(a[0])
        if to_id(a[1]) in ("ejectbutton", "ejectpack"):
            side.forced_out = True
        if mon is not None:
            mon.item = mon.item or a[1]
            mon.item_lost = True

    def _h_ability(self, a, minor):
        _, mon = self._side_mon(a[0])
        src = self._source(a)
        if mon is not None and not src:   # amb [from] pot ser copiada (Trace, Skill Swap)
            mon.ability = mon.ability or a[1]

    # --- camp
    def _h_weather(self, a, minor):
        w = to_id(a[0])
        self.weather = "" if w == "none" else w
        if self._source(a).startswith("ability:"):
            of = next((p[4:].strip() for p in a if p.startswith("[of]")), "")
            if of:
                _, mon = self._side_mon(of)
                if mon is not None:
                    mon.ability = mon.ability or self._source(a).split(":", 1)[1].strip()

    def _h_fieldstart(self, a, minor):
        eff = _effect_id(a[0])
        of = next((p[4:].strip() for p in a if p.startswith("[of]")), "")
        if of and self._source(a).startswith("ability:"):
            self._note_ability_item(of, a)
        if eff in TERRAINS:
            self.terrain = eff
        else:
            self.pseudo.add(eff)

    def _h_fieldend(self, a, minor):
        eff = _effect_id(a[0])
        if eff == self.terrain:
            self.terrain = ""
        self.pseudo.discard(eff)

    def _h_sidestart(self, a, minor):
        side = self.sides[a[0][:2]]
        eff = _effect_id(a[1])
        layers = side.conditions.get(eff, 0) + 1 if eff in ("spikes", "toxicspikes") else 1
        side.conditions[eff] = layers

    def _h_sideend(self, a, minor):
        side = self.sides[a[0][:2]]
        side.conditions.pop(_effect_id(a[1]), None)

    def _h_swapsideconditions(self, a, minor):
        p1, p2 = self.sides["p1"], self.sides["p2"]
        p1.conditions, p2.conditions = p2.conditions, p1.conditions


def parse_log(log: str, on_turn=None, line_hook=None) -> Battle:
    """Llegeix un log sencer i retorna l'objecte Battle amb les files per torn.

    on_turn(battle), si es dona, es crida a l'inici de cada torn amb l'estat complet
    (serveix per simular des de cada torn: aprenentatge/qualitat.py).
    line_hook(battle, línia), si es dona, es crida amb cada línia ABANS d'aplicar-la a l'estat
    (serveix per seguir els cops: aprenentatge/cops.py)."""
    b = Battle()
    b.on_turn = on_turn
    for line in log.split("\n"):
        if b.start_time is None and line.startswith("|t:|"):
            try:
                b.start_time = int(line[4:])
            except ValueError:
                pass
        if line_hook is not None:
            line_hook(b, line)
        b.feed(line)
    if not b.started:
        b.ending = "not_started"          # s'acaba a la vista prèvia: no hi ha cap torn
    elif b.winner is None and b.ending == "normal":
        b.ending = "incomplete"
    # Comprovació de coherència: si la partida s'acaba "normal", al perdedor no li pot
    # quedar cap Pokémon viu segons l'estat que hem seguit.
    b.coherent = True
    if b.winner is not None and b.ending == "normal":
        loser = b.sides["p2" if b.winner == "p1" else "p1"]
        b.coherent = loser.alive() == 0
    return b


def revealed_sets(b: Battle) -> list[dict]:
    """El que s'ha vist de cada Pokémon: per construir el model del rival."""
    out = []
    for key, s in b.sides.items():
        for m in s.mons:
            out.append({
                "costat": key,
                "especie": m.preview_species or m.species,
                "forma_final": m.species,
                "mega": int(m.mega),
                "moviments": "/".join(m.moves),
                "objecte": m.item,
                "habilitat": m.ability,
                "debilitat": int(m.fainted),
            })
    return out
