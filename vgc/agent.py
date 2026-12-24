"""L'agent de VGC en un servidor de Showdown, amb poke-env.

Qui decideix és vgc/cervell.py. Aquí només hi ha la connexió: es passen al cervell les línies del
combat, se li demana una jugada quan el servidor en vol una i s'envia tal qual ("/choose move
fakeout 1, switch 3"). El lector de combats de poke-env no s'hi fa servir per decidir.

Pensar pot tardar uns segons i es fa en un fil a part: mentrestant l'agent segueix connectat i pot
jugar més d'un combat (les decisions fan cua, perquè comparteixen el motor i els models).
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from poke_env.player import Player
from poke_env.player.battle_order import BattleOrder

from agent import dex
from vgc.arena import FORMAT
from vgc.cervell import Ajustos, Cervell, Decisio
from vgc.conjunts import llegeix_equip
from vgc.entrenar import Valor
from vgc.motor import Motor
from vgc.politica import Politica

NOM_FORMAT = "[Gen 9 Champions] VGC 2026 Reg M-D"
ESPERA_FULLS = 45.0            # segons que espera que el rival digui si vol fulls oberts
NO_LLEGIR = ("request", "c", "c:", "j", "l", "raw", "html", "uhtml", "uhtmlchange")


class Ordre(BattleOrder):
    """El text d'una jugada, tal com l'espera el servidor."""

    def __init__(self, text: str):
        self.text = text

    @property
    def message(self) -> str:
        return f"/choose {self.text}" if self.text else ""


def diu(jugada: str, meus: list[str], seus: list[str]) -> str:
    """Una jugada en paraules: "move fakeout 2, switch 3" → "Incineroar: Fake Out a Staraptor; entra
    Regirock per Basculegion". meus i seus: les espècies de cada costat, amb els dos del camp primer."""
    out = []
    for lloc, x in enumerate(jugada.split(", ")):
        p = x.split()
        if not p or p[0] in ("pass", "default") or lloc >= len(meus):
            continue
        if p[0] == "switch":
            out.append(f"entra {meus[int(p[1]) - 1]} per {meus[lloc]}")
            continue
        mv = dex.move(p[1]) if not p[1].isdigit() else None
        obj = next((int(q) for q in p[2:] if q.lstrip("-").isdigit()), 0)
        on = f" a {seus[obj - 1]}" if 0 < obj <= len(seus) else f" a {meus[-obj - 1]}" if obj < 0 else ""
        out.append(f"{meus[lloc]}{' (mega)' if p[-1] == 'mega' else ''}: {mv['name'] if mv else 'segueix el que feia'}{on}")
    return "; ".join(out) or "res"


class AgentVGC(Player):
    def __init__(self, *args, equip: str, ajustos: Ajustos | None = None, traces: Path | None = None, **kwargs):
        """equip: el text de l'equip (format de Showdown). traces: carpeta on desar què ha pensat a cada torn."""
        kwargs.setdefault("battle_format", FORMAT)
        super().__init__(*args, team=equip, **kwargs)
        self.ajustos, self.traces = ajustos or Ajustos(), traces
        self.equip = llegeix_equip(equip)
        self._motor, self._valor = Motor(self.ajustos.processos), Valor()
        self._politica = Politica(self._valor)
        self._pensant = asyncio.Lock()
        self._cervells: dict[str, Cervell] = {}
        self._pendents: dict[str, list[str]] = {}      # línies que han arribat abans de saber quin costat és
        self._pany: dict[str, asyncio.Lock] = {}
        self._contestada: dict[str, int] = {}          # última petició contestada de cada combat
        self._previa_feta: set[str] = set()
        self.refusades: list[str] = []
        self.segons: list[float] = []                  # el que ha tardat cada decisió

    # ------------------------------------------------------------------ el que passa al combat
    async def _handle_battle_message(self, split_messages):
        cap = split_messages[0][0] if split_messages and split_messages[0] else ""
        if cap.startswith(">battle"):
            tag = cap[1:]
            async with self._pany.setdefault(tag, asyncio.Lock()):
                linies = ["|".join(m) for m in split_messages[1:] if len(m) > 1 and m[1] not in NO_LLEGIR]
                if tag in self._cervells:
                    for x in linies:
                        self._cervells[tag].rep(x)
                else:
                    self._pendents.setdefault(tag, []).extend(linies)
            for m in split_messages[1:]:
                if len(m) > 2 and m[1] == "error":
                    self.refusades.append(f"{tag}: {'|'.join(m[2:])}")
                if len(m) > 2 and m[1] == "request" and m[2] and self.accept_open_team_sheet and '"teamPreview":true' in m[2]:
                    asyncio.get_running_loop().create_task(self._no_esperis_mes(tag))
        await super()._handle_battle_message(split_messages)

    async def _no_esperis_mes(self, tag: str) -> None:
        """Amb fulls oberts, poke-env espera que el rival digui sí o no. Si no diu res, l'agent tria igualment."""
        await asyncio.sleep(ESPERA_FULLS)
        battle = self._battles.get(tag)
        if battle is not None and battle.teampreview and tag not in self._previa_feta and not battle.finished:
            await self._handle_battle_request(battle)

    def _cervell(self, tag: str, clau: str) -> Cervell:
        if tag not in self._cervells:
            c = Cervell(self.ajustos, self._motor, self._valor, self._politica, llavor=len(self._cervells))
            c.nou(clau, self.equip)
            for x in self._pendents.pop(tag, []):
                c.rep(x)
            self._cervells[tag] = c
        return self._cervells[tag]

    # ------------------------------------------------------------------ decidir
    async def _tria(self, battle) -> str:
        tag, peticio = battle.battle_tag, battle.last_request
        if not peticio or peticio.get("wait"):
            return ""
        if self._contestada.get(tag) == peticio.get("rqid", -1):
            return "default"                       # el servidor no ha acceptat la jugada: que la triï ell
        async with self._pany.setdefault(tag, asyncio.Lock()):
            c = self._cervell(tag, peticio["side"]["id"])
            async with self._pensant:
                t = time.time()
                abans = len(c.decisions)
                text = await asyncio.to_thread(c.tria, peticio)
                self.segons.append(time.time() - t)
        self._contestada[tag] = peticio.get("rqid", -1)
        if battle.finished:
            return ""
        if peticio.get("teamPreview"):
            self.previa_triada(battle, [self.equip[int(x) - 1]["especie"] for x in (text or "").split(" ")[-1] if x.isdigit()])
        elif len(c.decisions) > abans:
            self.ha_decidit(battle, c.decisions[-1])
        return text or ""

    async def _tria_equip(self, battle) -> str:
        if battle.battle_tag in self._previa_feta:
            return ""
        self._previa_feta.add(battle.battle_tag)
        text = await self._tria(battle)
        return f"/choose {text}" if text else ""

    def teampreview(self, battle):
        return self._tria_equip(battle)

    def choose_move(self, battle):
        async def tria():
            return Ordre(await self._tria(battle))
        return tria()

    # ------------------------------------------------------------------ explicar-ho (vgc/jugar.py ho escriu a la consola)
    def previa_triada(self, battle, especies: list[str]) -> None:
        pass

    def ha_decidit(self, battle, d: Decisio) -> None:
        pass

    def _battle_finished_callback(self, battle) -> None:
        super()._battle_finished_callback(battle)
        c = self._cervells.pop(battle.battle_tag, None)
        for d in (self._pany, self._contestada, self._pendents):
            d.pop(battle.battle_tag, None)
        self._previa_feta.discard(battle.battle_tag)
        if c is None or self.traces is None:
            return
        self.traces.mkdir(parents=True, exist_ok=True)
        torns = [{"torn": d.torn, "jugada": diu(d.triada, d.meus, d.seus), "guanyar": round(100 * d.ara, 1),
                  "opcions": [{"jugada": diu(q, d.meus, d.seus), "guanyar": round(100 * v, 1), "politica": round(100 * p, 1)} for q, v, p in d.opcions],
                  "rival": [{"jugada": diu(q, d.seus, d.meus), "prob": round(100 * p, 1)} for q, p in d.rival]} for d in c.decisions]
        (self.traces / f"{battle.battle_tag}.json").write_text(json.dumps(
            {"combat": battle.battle_tag, "guanya": bool(battle.won), "torns": torns, "avisos": c.avisos}, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8", newline="\n")
