"""Combats de VGC entre dos programes, sense servidor: el banc de proves i les partides per aprendre.

El motor de Showdown juga el combat (vgc/arena.js) i a cada jugador li passa el mateix que li
passaria el servidor. Hi poden jugar l'agent (Jugador) i els bots de poke-env (BotPokeEnv).
Amb la mateixa llavor i els mateixos equips, l'atzar del combat és el mateix: es poden comparar dues
versions de l'agent en els mateixos combats.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import subprocess

from vgc.cervell import Cervell
from vgc.motor import ARREL, NODE

FORMAT = "gen9championsvgc2026regmd"


class Jugador:
    """L'agent, amb la interfície de l'arena."""

    def __init__(self, cervell: Cervell, nom: str = "Agent"):
        self.cervell, self.nom, self.exclou = cervell, nom, ()

    def nou(self, clau: str, equip: list[dict]) -> None:
        self.cervell.nou(clau, equip, self.exclou)

    def rep(self, linies: list[str]) -> None:
        for x in linies:
            self.cervell.rep(x)

    def tria(self, peticio: dict) -> str | None:
        return self.cervell.tria(peticio)


class BotPokeEnv:
    """Un dels jugadors de poke-env (RandomPlayer, MaxBasePowerPlayer, SimpleHeuristicsPlayer)."""

    def __init__(self, classe, nom: str | None = None):
        self.nom = nom or classe.__name__
        self.bot = classe(battle_format=FORMAT, start_listening=False, log_level=logging.CRITICAL)
        self._n = 0

    def nou(self, clau: str, equip: list[dict]) -> None:
        from poke_env.battle import DoubleBattle
        self._n += 1
        log = logging.getLogger("poke-env-bot")
        log.setLevel(logging.CRITICAL)
        self.combat = DoubleBattle(battle_tag=f"battle-{FORMAT}-{self._n}", username=self.nom, logger=log, gen=9)

    def rep(self, linies: list[str]) -> None:
        for x in linies:
            p = x.split("|")
            if len(p) < 2 or p[1] in ("t:", "uhtml", "uhtmlchange", "showteam", "raw", "html", "inactive"):
                continue
            if p[1] == "win":
                self.combat.won_by(p[2])
            elif p[1] == "tie":
                self.combat.tied()
            else:
                try:
                    self.combat.parse_message(p)
                except Exception:                       # un missatge que poke-env no entén no atura el combat
                    pass

    def tria(self, peticio: dict) -> str | None:
        self.combat.parse_request(peticio, False)
        if peticio.get("wait"):
            return None
        try:
            if peticio.get("teamPreview"):
                return self.bot.teampreview(self.combat).lstrip("/")
            return self.bot.choose_move(self.combat).message.replace("/choose ", "")
        except Exception:
            return "default"


class Arena:
    def __init__(self):
        self._proc = subprocess.Popen([str(NODE), str(ARREL / "vgc" / "arena.js")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      text=True, encoding="utf-8", cwd=ARREL,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        atexit.register(self.tanca)

    def _demana(self, **que) -> dict:
        self._proc.stdin.write(json.dumps(que) + "\n")
        self._proc.stdin.flush()
        linia = self._proc.stdout.readline()
        if not linia:
            raise RuntimeError("El motor de Showdown s'ha aturat (vgc/arena.js)")
        r = json.loads(linia)
        if "excepcio" in r:
            raise RuntimeError(r["excepcio"])
        return r

    def combat(self, j1, e1: list[dict], j2, e2: list[dict], llavor: int, fulls: bool = False, max_torns: int = 60,
               en_torn=None) -> dict:
        """Un combat sencer. en_torn(torn): opcional, es crida quan tots dos han de triar un torn."""
        noms = {"p1": f"{j1.nom} 1", "p2": f"{j2.nom} 2"}
        jugadors = {"p1": j1, "p2": j2}
        for (k, j), e in zip(jugadors.items(), (e1, e2)):
            if isinstance(j, BotPokeEnv):
                j.nom = noms[k]
            j.nou(k, e)
        llavor_js = "gen5," + f"{(llavor * 2654435761 + 12345) % 2 ** 64:016x}"
        r = self._demana(op="nou", format=FORMAT, seed=llavor_js, p1={"nom": noms["p1"], "equip": e1},
                         p2={"nom": noms["p2"], "equip": e2}, fulls=fulls)
        refusades, log = {"p1": [], "p2": []}, []
        while True:
            for k, j in jugadors.items():
                j.rep(r[k]["linies"])
                if "refusada" in r[k]:
                    refusades[k].append(f"torn {r['torn']}: {r[k]['refusada']} ({r[k]['error']})")
            log += r["p1"]["linies"]
            if r["fi"] or r["torn"] > max_torns:
                break
            if en_torn is not None:
                en_torn(r["torn"])
            tries = {k: j.tria(r[k]["peticio"]) for k, j in jugadors.items() if r[k]["peticio"]}
            r = self._demana(op="tria", **{k: t for k, t in tries.items() if t})
        return {"guanya": r["guanya"], "torns": r["torn"], "refusades": refusades, "log": log, "acabat": r["fi"]}

    def tanca(self) -> None:
        if self._proc.poll() is None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.kill()
