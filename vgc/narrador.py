"""El que passa a cada torn d'un combat de dobles, en frases, i la sort que hi ha hagut.

És el narrador de l'informe d'individuals (aprenentatge/informe.py: Narrator) amb el que canvia a
dobles: un moviment pot tocar tres Pokémon alhora, i cadascun hi perd una vida diferent, es protegeix
o rep un cop crític; i cada jugador fa dos moviments per torn, que cal no barrejar.
"""

from __future__ import annotations

from agent import dex
from agent.dex import to_id
from aprenentatge.informe import SURE_FLINCH, Narrator, mon_ref, other, pct
from aprenentatge.parser import _parse_hp

PROTEGEIX = ("protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap", "burningbulwark",
             "wideguard", "quickguard", "matblock", "craftyshield", "maxguard", "obstruct")


class Narrador(Narrator):
    def __init__(self) -> None:
        super().__init__()
        self.segur: set = set()                 # a qui Fake Out ha tocat aquest torn: que recule no és sort

    def _h_turn(self, a):
        super()._h_turn(a)
        self.segur = set()

    # --- el moviment en curs i a qui toca
    def _h_move(self, a):
        side, species = self._mon(a[0])
        mv = dex.move(a[1]) or {}
        spread = next((x[8:].strip() for x in a[2:] if x.startswith("[spread]")), "")
        self.used[side] = to_id(a[1])
        self.ctx = self._add("moviment", "", side, pokemon=species, moviment=a[1], categoria=mv.get("category", ""),
                             tocats={}, fallat=False, cops=0)
        self.jo = self._ident(a[0])
        # Als moviments d'un sol objectiu, qui és ho diu el log encara que no li facin res. Els que van sobre un
        # mateix o sobre un costat (Protect, Tailwind) no en tenen.
        if len(a) > 2 and a[2][:2] in ("p1", "p2") and not spread and mv.get("target") not in ("self", "allySide", "allyTeam", "foeSide", "all"):
            if self._ident(a[2]) != self.jo and a[2][2:3] in ("a", "b"):
                self._tocat(a[2])

    def _tocat(self, ident: str) -> dict:
        """El que li fa el moviment en curs a un Pokémon."""
        key = self._ident(ident)
        return self.ctx["tocats"].setdefault(key, {
            "qui": self._mon(ident), "dany": 0.0, "eficacia": "", "critic": False, "ko": False, "res": ""})

    # --- vida
    def _h_damage(self, a):
        key = self._ident(a[0])
        src = self._from(a[2:])
        if src or self.ctx is None:
            super()._h_damage(a)
            return
        new, old = _parse_hp(a[1])[0], self.hp.get(key, 1.0)
        self.hp[key] = new
        lost = max(0.0, old - new)
        if key == self.jo:                      # Substitute, Belly Drum... es paguen amb vida pròpia
            self._add("dany", f"{mon_ref(*self._mon(a[0]))} hi gasta un {pct(lost)} de vida", key[0])
            return
        self._tocat(a[0])["dany"] += lost
        if to_id(self.ctx["moviment"]) in SURE_FLINCH:
            self.segur.add(key)

    def _h_faint(self, a):
        side, species = self._mon(a[0])
        t = self.ctx["tocats"].get(self._ident(a[0])) if self.ctx is not None else None
        if t is not None and t["dany"] > 0:
            t["ko"] = True
        self._add("debilitat", f"{mon_ref(side, species)} es debilita", side, pokemon=species, ja_dit=bool(t and t["ko"]))

    def _h_enditem(self, a):
        if "[weaken]" not in a[2:]:             # la baia que afebleix un cop surt dues vegades: ja s'ha dit que se la menja
            super()._h_enditem(a)

    # --- com ha anat el cop
    def _h_crit(self, a):
        if self.ctx is None:
            return
        side, species = self._mon(a[0])
        self._tocat(a[0])["critic"] = True
        self._lucky(other(side), "crític", f"Cop crític de {mon_ref(self.ctx['costat'], self.ctx['pokemon'])} a {mon_ref(side, species)}")

    def _h_supereffective(self, a):
        if self.ctx is not None:
            self._tocat(a[0])["eficacia"] = "molt eficaç"

    def _h_resisted(self, a):
        if self.ctx is not None:
            self._tocat(a[0])["eficacia"] = "poc eficaç"

    def _h_immune(self, a):
        if self.ctx is not None and self._ident(a[0]) != self.jo:
            self._tocat(a[0])["res"] = "no l'afecta"

    def _h_miss(self, a):
        side, species = self._mon(a[0])
        if self.ctx is None:
            return
        rival = other(side)
        if len(a) > 1 and a[1][:2] in ("p1", "p2"):
            self._tocat(a[1])["res"] = "falla"
            rival = a[1][:2] if a[1][:2] != side else rival
        self._lucky(rival, "fallada", f"{mon_ref(side, species)} falla {self.ctx['moviment']}"
                    + (f" contra {mon_ref(*self._mon(a[1]))}" if len(a) > 1 and a[1][:2] in ("p1", "p2") else ""))

    def _h_activate(self, a):
        effect = to_id(a[1].split(":", 1)[-1]) if len(a) > 1 else ""
        if effect in PROTEGEIX and self.ctx is not None:
            self._tocat(a[0])["res"] = "es protegeix"

    def _h_cant(self, a):
        side, name = self._ident(a[0])
        reason = to_id(a[1].split(":", 1)[-1]) if len(a) > 1 else ""
        self.used[other(side)] = "fakeout" if reason == "flinch" and (side, name) in self.segur else ""
        super()._h_cant(a)


def descriu(ev: dict) -> str:
    """"X fa Earthquake: Y −45%, molt eficaç; Z no l'afecta". Amb un sol objectiu: "X fa Fake Out a Y: −12%"."""
    text = f"{mon_ref(ev['costat'], ev['pokemon'])} fa {ev['moviment']}"

    def com(t: dict) -> str:
        if t["res"]:
            return t["res"]
        tags = [f"−{pct(t['dany'])}"] if t["dany"] > 0 else []
        tags += [x for x in (t["eficacia"], "cop crític" if t["critic"] else "", "es debilita" if t["ko"] else "") if x]
        return ", ".join(tags)
    tocats = list(ev["tocats"].values())
    cops = f" ({ev['cops']} cops)" if ev["cops"] > 1 else ""
    if len(tocats) == 1:
        c = com(tocats[0]) or ("no té efecte" if ev["fallat"] else "")
        return f"{text} a {mon_ref(*tocats[0]['qui'])}{cops}" + (f": {c}" if c else "")
    if tocats:
        return f"{text}{cops}: " + "; ".join(f"{mon_ref(*t['qui'])} {com(t)}".rstrip() for t in tocats)
    return text + (": no té efecte" if ev["fallat"] else "")


def narra(linies) -> tuple[dict[int, list[dict]], dict[int, list[dict]]]:
    """(esdeveniments, sort) de cada torn, com informe.narrate. Torn 0: el que passa abans de començar."""
    n = Narrador()
    for linia in linies:
        n.feed(linia.strip("\r"))
    for evs in n.events.values():
        for ev in evs:
            if ev["tipus"] == "moviment":
                ev["text"] = descriu(ev)
                del ev["tocats"]
    return n.events, n.luck
