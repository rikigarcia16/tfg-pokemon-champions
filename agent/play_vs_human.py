"""Jugar contra l'agent al servidor local: l'agent espera reptes, mostra cada decisió en directe
i, en acabar cada partida, obre al navegador l'informe de la partida per al jugador
(aprenentatge/informe.py): la probabilitat de guanyar torn a torn, els moments clau i les
decisions comparades amb les alternatives.

Normalment es llança amb 2_jugar_contra_agent.bat (amb 1_servidor.bat obert), que també
serveix el client web. A mà:
1. Engegar el servidor:   1_servidor.bat
2. Engegar l'agent:       python -m agent.play_vs_human
3. Obrir http://localhost:8080/jugar.html (client local), triar un nom i reptar "TFGAgent"
   al format [Gen 9 Champions] BSS Reg M-D amb un equip legal (p. ex. teams/equip_b.txt).

Opcions: --agent heuristic (l'agent de regles; per defecte, el que fa servir el model),
--sense-informe, --no-obrir (fa l'informe però no obre el navegador).
L'informe es fa amb el log del combat tal com l'ha vist l'agent: dels teus Pokémon, només
compta els moviments que han sortit a la partida.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from poke_env import AccountConfiguration

from .config import FORMAT, FORMAT_NAME
from .heuristic import HeuristicAgent
from .valor import ValueAgent

ROOT = Path(__file__).resolve().parent.parent
REPLAYS = ROOT / "replays"          # privat (.gitignore): hi surten els noms dels jugadors
REPORTS = ROOT / "informes"         # privat (.gitignore)


def human_side(battle) -> str:
    return "p2" if battle.player_role == "p1" else "p1"


def save_log(battle) -> Path:
    """El log del combat tal com l'ha vist l'agent, en el format de les repeticions."""
    REPLAYS.mkdir(parents=True, exist_ok=True)
    path = REPLAYS / f"{battle.battle_tag}.log"
    path.write_text("\n".join(battle._build_replay_events()) + "\n", encoding="utf-8")
    return path


def launch_report(battle, open_browser: bool = True) -> tuple[Path, subprocess.Popen, threading.Thread]:
    """Fa l'informe per al jugador humà en un procés a part (l'agent pot començar una altra
    partida mentrestant) i, quan acaba, diu on és; el mateix procés l'obre al navegador."""
    log_path = save_log(battle)
    out = REPORTS / f"{time.strftime('%Y-%m-%d_%H%M')}_{battle.battle_tag}.html"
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
            print(f"\n[Informe] {out}")
        else:
            lines = [x for x in (text or "").strip().splitlines() if x.strip()]
            print(f"\n[Informe] No s'ha pogut fer l'informe de {battle.battle_tag}: "
                  f"{lines[-1] if lines else 'error desconegut'}")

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
    """En acabar cada partida, l'informe per al jugador humà."""
    reports = True
    open_reports = True

    def _init_reports(self) -> None:
        self._pending: list[tuple[subprocess.Popen, threading.Thread]] = []

    def _battle_finished_callback(self, battle) -> None:
        super()._battle_finished_callback(battle)
        if not self.reports:
            return
        try:
            _, proc, thread = launch_report(battle, self.open_reports)
            self._pending.append((proc, thread))
            print("\n[Informe] Preparant l'informe de la partida...")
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


async def main(team: str, n: int, kind: str = "valor", report: bool = True, open_report: bool = True) -> None:
    cls = NarratedValueAgent if kind == "valor" else NarratedAgent
    agent = cls(
        AccountConfiguration("TFGAgent", None),
        battle_format=FORMAT,
        team=(ROOT / "teams" / f"{team}.txt").read_text(encoding="utf-8"),
        save_replays=str(REPLAYS),
        trace_dir=ROOT / "traces",
    )
    agent.reports, agent.open_reports = report, open_report
    which = "amb el model" if kind == "valor" else "heurístic"
    if kind == "valor" and agent._model is None:
        which = "amb el model, però sense model entrenat: jugarà com l'heurístic"
    print(f"TFGAgent ({which}) connectat amb {team}. Repta'l al format {FORMAT_NAME}.")
    if report:
        print("En acabar cada partida s'obrirà l'informe de la partida al navegador.")
    await agent.accept_challenges(None, n)
    agent.wait_reports()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description="Jugar contra l'agent al servidor local")
    parser.add_argument("--team", default="equip_a")
    parser.add_argument("--battles", type=int, default=1)
    parser.add_argument("--agent", choices=("valor", "heuristic"), default="valor",
                        help="valor: l'agent amb el model (per defecte); heuristic: el de regles")
    parser.add_argument("--sense-informe", action="store_true", help="no fer l'informe de la partida")
    parser.add_argument("--no-obrir", action="store_true", help="fer l'informe però no obrir el navegador")
    args = parser.parse_args()
    asyncio.run(main(args.team, args.battles, args.agent, not args.sense_informe, not args.no_obrir))
