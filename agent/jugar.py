"""Jugar contra els dos agents amb un doble clic: 2_jugar_contra_agent.bat.

Engega el que falti i, quan tot és a punt, obre el navegador:
1. el servidor del joc (port 8000), com 1_servidor.bat;
2. el servidor web (port 8080): el joc, els equips de prova i els informes;
3. els dos agents, TFGAgent (individuals) i TFGAgentVGC (dobles), cadascun en un procés.
El que ja estigui engegat es fa servir tal com està. Tot el que engega comparteix una sola finestra, on
surten les decisions dels agents: en tancar-la (o amb Ctrl+C), s'atura.

    python -m agent.jugar [--no-obrir]

La prova amb jugadors (agent/prova_jugadors.py) engega el mateix, amb una clau d'invitació i un túnel.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
NODE = ROOT / "tools" / "node-v22.11.0-win-x64" / "node.exe"
SHOWDOWN = ROOT / "showdown"
EXTENSION = ROOT / "tools" / "showdown" / "tfg-equips.ts"
WEB_SERVER = ROOT / "tools" / "servidor_web.js"
LOGS = ROOT / "traces"                     # el que escriuen els dos servidors (privat)
GAME_PORT, WEB_PORT = 8000, 8080
# El nom de cada agent al joc, i l'ordre que l'engega (falta el nombre de partides).
AGENTS = {"TFGAgent": ["agent.play_vs_human", "--team", "equip_a", "--battles"],
          "TFGAgentVGC": ["vgc.jugar", "--equip", "atzar", "--combats"]}


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_port(port: int, seconds: float, proc: subprocess.Popen | None = None) -> bool:
    """Espera que algú escolti al port; si el procés que ho havia de fer s'acaba, no espera més."""
    end = time.time() + seconds
    while time.time() < end and (proc is None or proc.poll() is None):
        if port_open(port):
            return True
        time.sleep(0.2)
    return False


def start(what: str, cmd: list[str], port: int, seconds: float, **kwargs) -> subprocess.Popen:
    """Engega un servidor i espera que respongui. El que escriu va a traces/."""
    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"servidor_{port}.txt"
    with log.open("w", encoding="utf-8") as fh:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, **kwargs)
    if not wait_port(port, seconds, proc):
        stop([proc])
        last = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-8:]
        raise SystemExit("\n".join([f"No s'ha pogut engegar {what} al port {port}.", *last]))
    return proc


def node() -> str:
    return str(NODE) if NODE.exists() else (shutil.which("node") or "node")


def start_game() -> subprocess.Popen:
    """El servidor del joc, com 1_servidor.bat: hi copia l'extensió del TFG i, si cal, es compila."""
    shutil.copy2(EXTENSION, SHOWDOWN / "server" / "chat-plugins" / EXTENSION.name)
    env = dict(os.environ, PATH=f"{NODE.parent}{os.pathsep}{os.environ.get('PATH', '')}")   # crida "node build"
    return start("el servidor del joc", [node(), "pokemon-showdown", "start", "--no-security", str(GAME_PORT)],
                 GAME_PORT, 600, cwd=SHOWDOWN, env=env)


def start_web(port: int = WEB_PORT, key: str = "", lan: bool = False) -> subprocess.Popen:
    cmd = [node(), str(WEB_SERVER), "--port", str(port)] + (["--clau", key] if key else []) + (["--lan"] if lan else [])
    return start("el servidor web", cmd, port, 10, cwd=ROOT)


def ask_online(names) -> set[str]:
    found: dict[str, bool] = {}
    with connect(f"ws://127.0.0.1:{GAME_PORT}/showdown/websocket", open_timeout=5, close_timeout=1) as ws:
        for name in names:
            ws.send(f"|/cmd userdetails {name}")
        while len(found) < len(names):
            for line in str(ws.recv(timeout=5)).split("\n"):
                if line.startswith("|queryresponse|userdetails|"):
                    data = json.loads(line.split("|", 3)[3])
                    found[data["id"]] = data["rooms"] is not False          # {}: hi és, però a cap sala
    return {name for name in names if found[name]}


def online(names=tuple(AGENTS), seconds: float = 60) -> set[str]:
    """Quins d'aquests usuaris són ara al servidor del joc. Acabat d'engegar, el servidor ja té el port obert
    però encara triga uns segons a respondre: s'hi insisteix."""
    end = time.time() + seconds
    while True:
        try:
            return ask_online(names)
        except (OSError, WebSocketException) as e:
            if time.time() > end:
                raise SystemExit(f"Al port {GAME_PORT} no hi respon cap servidor del joc ({type(e).__name__}). "
                                 "Si hi ha un altre programa que el fa servir, tanca'l.") from e
            time.sleep(0.5)


def start_agents(names, battles: int, concurrent: int = 3, base_url: str = "") -> dict[str, subprocess.Popen]:
    """Els agents, cadascun en un procés que escriu a la mateixa finestra. base_url: l'adreça dels enllaços
    als informes, si els jugadors no són en aquest ordinador."""
    extra = ["--simultanies", str(concurrent)] + (["--url", base_url] if base_url else [])
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return {name: subprocess.Popen([sys.executable, "-m", *AGENTS[name], str(battles), *extra], cwd=ROOT, env=env)
            for name in names}


def wait_agents(agents: dict[str, subprocess.Popen], seconds: float = 120) -> None:
    """Espera que els agents entrin al joc: carregar els models tarda uns segons. Si algun no pot, ho diu."""
    end = time.time() + seconds
    while agents and time.time() < end:
        here = online()
        if all(name in here or proc.poll() is not None for name, proc in agents.items()):
            break
        time.sleep(0.5)
    failed = [name for name, proc in agents.items() if proc.poll() is not None]
    if failed:
        print(f"\nNo s'ha pogut engegar {' ni '.join(failed)}: el motiu és aquí sobre.")
    if len(failed) == len(AGENTS):
        raise SystemExit("Sense agents no es pot jugar.")


def supervise(running: dict[str, subprocess.Popen]) -> None:
    """Fins que s'aturi tot (normalment, fins que es tanca la finestra). Si s'atura una cosa sola, ho diu."""
    running = dict(running)
    while running:
        for name, proc in list(running.items()):
            if proc.poll() is not None:
                print(f"\n[{name}] S'ha aturat.")
                del running[name]
        time.sleep(0.5)


def stop(procs) -> None:
    """Atura aquests processos i els que han engegat ells (els del càlcul de l'agent de VGC, els del servidor)."""
    for proc in procs:
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
            else:
                proc.terminate()


def main() -> None:
    ap = argparse.ArgumentParser(description="Jugar contra els dos agents: ho engega tot i obre el navegador")
    ap.add_argument("--no-obrir", action="store_true", help="no obrir el navegador")
    ap.add_argument("--port", type=int, default=WEB_PORT, help="port del servidor web")
    args = ap.parse_args()
    url, children = f"http://localhost:{args.port}/", {}
    try:
        if not port_open(GAME_PORT):
            print("Engegant el servidor del joc... (el primer cop pot tardar un parell de minuts)")
            children["servidor del joc"] = start_game()
        if not port_open(args.port):
            children["servidor web"] = start_web(args.port)
        missing = [name for name in AGENTS if name not in online()]
        if missing:
            print("Engegant els agents... (uns segons)")
        agents = start_agents(missing, 1000, base_url="" if args.port == WEB_PORT else url)
        children.update(agents)
        wait_agents(agents)
        print("\n" + "=" * 78)
        print(f"A punt! Al navegador ({url}), clica «Juga a individuals» o «Juga a dobles (VGC)».")
        if children:
            print("Les decisions dels agents surten aquí. Per acabar, tanca aquesta finestra.")
        else:
            print("Ja estava tot engegat en una altra finestra.")
        print("=" * 78)
        if not args.no_obrir:
            webbrowser.open(url)
        supervise(children)
    except KeyboardInterrupt:
        pass
    finally:
        stop(children.values())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
