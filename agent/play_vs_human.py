"""Jugar contra l'agent: l'agent espera reptes, mostra cada decisió en directe i, en acabar cada
partida, fa l'informe de la partida per al jugador (aprenentatge/informe.py).

L'enllaç a l'informe surt al xat del combat: en començar (amb la salutació, perquè el jugador el
tingui encara que tanqui el combat abans d'hora) i en acabar. Per escriure-hi, l'agent es
verifica amb la clau que l'extensió del servidor (tools/showdown/tfg-equips.ts) deixa a
showdown/logs/tfg/agent.clau: el servidor només deixa xatejar als combats els usuaris
registrats. No va per missatge privat: el servidor no en deixa rebre als jugadors sense registrar.

Normalment es llança amb 2_jugar_contra_agent.bat (amb 1_servidor.bat obert), que també engega
el servidor web (tools/servidor_web.js): el client, els informes i el joc a la mateixa adreça.
A mà:
1. Engegar el servidor del joc:   1_servidor.bat
2. Engegar el servidor web:       tools\\node-v22.11.0-win-x64\\node.exe tools\\servidor_web.js
3. Engegar l'agent:               python -m agent.play_vs_human
4. Obrir http://localhost:8080/, triar un nom i reptar "TFGAgent" al format
   [Gen 9 Champions] BSS Reg M-D amb un equip legal (n'hi ha a http://localhost:8080/equips).

Cada informe es desa a informes/web/<codi>.html amb un codi aleatori: l'enllaç només el té el
jugador. informes/web/index.jsonl diu de quina partida és cada codi (privat, no se serveix).
Si el jugador no és en aquest ordinador (prova amb jugadors, agent/prova_jugadors.py), --url diu
l'adreça pública del servidor web i l'informe no s'obre aquí.

Opcions: --agent heuristic (l'agent de regles; per defecte, el que fa servir el model),
--sense-informe, --no-obrir (fa l'informe però no l'obre al navegador d'aquest ordinador),
--url https://... (adreça del servidor web per als enllaços).
L'informe es fa amb el log del combat tal com l'ha vist l'agent i l'equip complet del jugador,
que desa el servidor local en acabar el combat (tools/showdown/tfg-equips.ts).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

from poke_env import AccountConfiguration
from poke_env.concurrency import POKE_LOOP

from . import rival
from .config import FORMAT, FORMAT_NAME
from .heuristic import HeuristicAgent
from .valor import ValueAgent

ROOT = Path(__file__).resolve().parent.parent
REPLAYS = ROOT / "replays"          # privat (.gitignore): hi surten els noms dels jugadors
REPORTS = ROOT / "informes"         # privat (.gitignore)
WEB_REPORTS = REPORTS / "web"       # els que serveix tools/servidor_web.js, per codi
AGENT_KEY = ROOT / "showdown" / "logs" / "tfg" / "agent.clau"   # la crea el servidor en arrencar
LOCAL_URL = "http://localhost:8080"
GREETING = "Hola! Sóc l'agent del TFG."
LINK_START = "Quan acabi la partida, aquí tindràs l'informe, amb les decisions que podies millorar: {url}"
LINK_END = "Partida acabada! L'informe estarà a punt en uns segons: {url}"


def human_side(battle) -> str:
    return "p2" if battle.player_role == "p1" else "p1"


def save_log(battle) -> Path:
    """El log del combat tal com l'ha vist l'agent, en el format de les repeticions."""
    REPLAYS.mkdir(parents=True, exist_ok=True)
    path = REPLAYS / f"{battle.battle_tag}.log"
    path.write_text("\n".join(battle._build_replay_events()) + "\n", encoding="utf-8")
    return path


def new_code() -> str:
    """Codi de l'informe: 128 bits aleatoris, impossible d'endevinar (22 caràcters d'URL)."""
    return secrets.token_urlsafe(16)


def report_url(base: str, code: str) -> str:
    return f"{base.rstrip('/')}/informes/{code}.html"


def index_report(code: str, battle) -> None:
    """Quina partida és cada codi (per a qui fa la prova; el servidor web no el serveix)."""
    WEB_REPORTS.mkdir(parents=True, exist_ok=True)
    entry = {"codi": code, "partida": battle.battle_tag, "jugador": battle.opponent_username,
             "costat": human_side(battle), "data": time.strftime("%Y-%m-%d %H:%M:%S")}
    with (WEB_REPORTS / "index.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def launch_report(battle, code: str, open_browser: bool = True) -> tuple[Path, subprocess.Popen, threading.Thread]:
    """Fa l'informe per al jugador humà en un procés a part (l'agent pot començar una altra
    partida mentrestant). Si falla, deixa <codi>.err perquè l'enllaç ho digui."""
    log_path = save_log(battle)
    WEB_REPORTS.mkdir(parents=True, exist_ok=True)
    out = WEB_REPORTS / f"{code}.html"
    cmd = [sys.executable, "-m", "aprenentatge.informe", str(log_path), "--jugador", human_side(battle),
           "--format", FORMAT_NAME, "--sortida", str(out), "--esperar-equips", "5"]
    if not open_browser:
        cmd.append("--no-obrir")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")

    def wait() -> None:
        text, _ = proc.communicate()
        if proc.returncode == 0:
            print(f"\n[Informe] Fet: {out.name} ({battle.battle_tag})")
            return
        lines = [x for x in (text or "").strip().splitlines() if x.strip()]
        reason = lines[-1] if lines else "error desconegut"
        # La primera línia diu al servidor web què ha de mostrar: "sense-torns" (s'ha acabat a la
        # vista prèvia, p. ex. el jugador s'ha rendit) o "error"; la resta és per a qui fa la prova.
        kind = "sense-torns" if "no té cap torn" in reason else "error"
        (WEB_REPORTS / f"{code}.err").write_text(f"{kind}\n{reason}\n", encoding="utf-8")
        print(f"\n[Informe] No s'ha pogut fer l'informe de {battle.battle_tag}: {reason}")

    thread = threading.Thread(target=wait, daemon=True)
    thread.start()
    return out, proc, thread


def narrate(entry: dict) -> None:
    """Escriu una decisió de l'agent: amb el valor de cada opció (agent amb el model) o amb la
    puntuació i el motiu de les regles (agent heurístic, o quan el model no pot decidir)."""
    if entry["type"] == "team preview":
        print(f"\n[Vista prèvia] triats: {', '.join(entry['chosen'])}")
        return
    cands = entry.get("candidates") or []
    if cands and "value" in cands[0]:
        print(f"\n[Torn {entry['turn']}] {entry['type']} · probabilitat de guanyar ara: {entry['win_now']:.0f}%")
        for c in cands[:4]:
            mark = "->" if c["action"] == entry["chosen"] else "  "
            print(f"  {mark} {c['action']:<30} {c['value']:5.1f}%")
        rule = entry.get("rule_choice")
        if rule and rule != entry["chosen"]:
            print(f"     les regles deien «{rule}»: el model hi veu prou diferència per canviar-ho")
        expected = entry.get("opponent_expected") or []
        if expected:
            print("     s'espera del rival: " + ", ".join(f"{e['action']} ({round(100 * e['p'])}%)"
                                                     for e in expected))
        return
    print(f"\n[Torn {entry['turn']}] {entry.get('context') or entry['type']}")
    for c in cands[:3]:
        mark = "->" if c["action"] == entry["chosen"] else "  "
        print(f"  {mark} {c['action']:<24} {c['score']:>6.2f}  {c['reason']}")


class ReportMixin:
    """Salutació i enllaç en començar; en acabar, l'informe per al jugador humà i l'enllaç."""
    reports = True
    open_reports = True
    base_url = LOCAL_URL

    def _init_reports(self) -> None:
        self._pending: list[tuple[subprocess.Popen, threading.Thread]] = []
        self._codes: dict[str, str] = {}          # battle_tag -> codi de l'informe
        self._before_leave: dict[str, str] = {}   # battle_tag -> missatge per abans de sortir
        self._verified = False
        # poke-env surt del combat (/leave) just després de _battle_finished_callback, i un missatge
        # enviat després ja no arriba: el missatge final s'envia just abans del /leave.
        original = self._send = self.ps_client.send_message

        async def send_message(message: str, room: str = "", *args, **kwargs):
            if message.startswith("/leave "):
                text = self._before_leave.pop(message[7:].strip(), None)
                if text:
                    await self._verify()
                    await original(text, room=message[7:].strip())
            return await original(message, room, *args, **kwargs)

        self.ps_client.send_message = send_message

    async def _verify(self) -> None:
        """Un cop per connexió: la clau del servidor, perquè deixi escriure l'agent als combats."""
        if self._verified:
            return
        self._verified = True
        try:
            key = AGENT_KEY.read_text(encoding="utf-8").strip()
        except OSError:
            key = ""
        if not key:
            print("\n[Informe] El servidor no té l'extensió del TFG i l'agent no podrà escriure l'enllaç "
                  "al xat. Tanca el servidor i torna a obrir 1_servidor.bat.")
            return
        await self._send(f"/tfgagent {key}")

    def _say(self, battle, text: str) -> None:
        """Missatge al xat del combat, sense esperar (des del bucle de poke-env)."""
        async def go() -> None:
            await self._verify()
            await self.ps_client.send_message(text, room=battle.battle_tag)
        asyncio.run_coroutine_threadsafe(go(), POKE_LOOP)

    def _code(self, battle) -> str:
        """El codi de l'informe d'aquest combat (nou la primera vegada, i a l'índex)."""
        code = self._codes.get(battle.battle_tag)
        if code is None:
            code = self._codes[battle.battle_tag] = new_code()
            index_report(code, battle)
        return code

    def teampreview(self, battle):
        if self.reports and battle.battle_tag not in self._codes:
            url = report_url(self.base_url, self._code(battle))
            self._say(battle, f"{GREETING} {LINK_START.format(url=url)}")
        return super().teampreview(battle)

    def _battle_finished_callback(self, battle) -> None:
        super()._battle_finished_callback(battle)
        if not self.reports:
            return
        try:
            code = self._code(battle)
            self._codes.pop(battle.battle_tag, None)
            _, proc, thread = launch_report(battle, code, self.open_reports)
            self._pending.append((proc, thread))
            url = report_url(self.base_url, code)
            self._before_leave[battle.battle_tag] = LINK_END.format(url=url)
            print(f"\n[Informe] Preparant l'informe de la partida: {url}")
        except Exception as e:  # noqa: BLE001 — l'informe no ha d'aturar l'agent
            print(f"\n[Informe] No s'ha pogut fer l'informe: {e}")

    def wait_reports(self, timeout: float = 120.0) -> None:
        """Espera els informes que s'estan fent (l'últim, en acabar el programa)."""
        end = time.time() + timeout
        for proc, thread in self._pending:
            thread.join(max(0.0, end - time.time()))


class NarratedAgent(ReportMixin, HeuristicAgent):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_reports()

    def _record(self, battle, entry):
        super()._record(battle, entry)
        narrate(entry)


class NarratedValueAgent(ReportMixin, ValueAgent):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_reports()

    def _record(self, battle, entry):
        super()._record(battle, entry)
        narrate(entry)


def make_agent(team: str, kind: str = "valor", report: bool = True, open_report: bool = True,
               base_url: str | None = None, server_configuration=None, max_concurrent_battles: int = 1):
    """L'agent que juga contra persones. Les dades de cada combat van per battle_tag, així que
    pot jugar-ne uns quants alhora (prova amb jugadors)."""
    rival.use("producte")              # què sol portar cada espècie, també amb les partides de M-D
    cls = NarratedValueAgent if kind == "valor" else NarratedAgent
    extra = {"server_configuration": server_configuration} if server_configuration else {}
    agent = cls(
        AccountConfiguration("TFGAgent", None),
        battle_format=FORMAT,
        max_concurrent_battles=max_concurrent_battles,
        team=(ROOT / "teams" / f"{team}.txt").read_text(encoding="utf-8"),
        save_replays=str(REPLAYS),
        trace_dir=ROOT / "traces",
        **extra,
    )
    agent.reports, agent.open_reports = report, open_report
    agent.base_url = base_url or LOCAL_URL
    return agent


async def main(team: str, n: int, kind: str = "valor", report: bool = True, open_report: bool = True,
               base_url: str | None = None) -> None:
    agent = make_agent(team, kind, report, open_report, base_url)
    which = "amb el model" if kind == "valor" else "heurístic"
    if kind == "valor" and agent._model is None:
        which = "amb el model, però sense model entrenat: jugarà com l'heurístic"
    print(f"TFGAgent ({which}) connectat amb {team}. Repta'l al format {FORMAT_NAME}.")
    if report:
        where = "i s'obrirà en aquest ordinador" if open_report else "(no s'obre aquí)"
        print(f"En acabar cada partida, l'agent deixarà al xat l'enllaç a l'informe {where}.")
    await agent.accept_challenges(None, n)
    agent.wait_reports()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description="Jugar contra l'agent")
    parser.add_argument("--team", default="equip_a")
    parser.add_argument("--battles", type=int, default=1)
    parser.add_argument("--agent", choices=("valor", "heuristic"), default="valor",
                        help="valor: l'agent amb el model (per defecte); heuristic: el de regles")
    parser.add_argument("--sense-informe", action="store_true", help="no fer l'informe de la partida")
    parser.add_argument("--no-obrir", action="store_true", help="fer l'informe però no obrir-lo en aquest ordinador")
    parser.add_argument("--url", help="adreça del servidor web per als enllaços (p. ex. la del túnel); "
                                      "llavors l'informe no s'obre en aquest ordinador")
    args = parser.parse_args()
    asyncio.run(main(args.team, args.battles, args.agent, not args.sense_informe,
                     not (args.no_obrir or args.url), args.url))
