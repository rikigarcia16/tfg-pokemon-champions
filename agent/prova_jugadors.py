"""Prova amb jugadors: engega el servidor web amb una clau d'invitació, opcionalment un túnel
perquè s'hi pugui entrar des de fora, i l'agent, que deixa a cada jugador l'enllaç al seu informe.

    python -m agent.prova_jugadors --local      només en aquest ordinador (per provar-ho; també
                                                sense cap opció)
    python -m agent.prova_jugadors --lan        des d'altres ordinadors de la mateixa xarxa
    python -m agent.prova_jugadors --tunel      des de qualsevol lloc, amb un túnel de Cloudflare

Cal tenir obert 1_servidor.bat (el servidor del joc, al port 8000). Normalment es llança amb
4_prova_amb_jugadors.bat, que sense opcions fa servir el túnel; per provar el circuit de la
invitació en aquest ordinador sense cloudflared: 4_prova_amb_jugadors.bat --local.

Seguretat:
- Tot el servidor web (llevat dels informes) demana l'enllaç d'invitació amb la clau, que és
  nova cada vegada: amb el túnel, només hi poden jugar els convidats.
- Cada informe té un codi aleatori: només el té el jugador de la partida.
- El túnel ("quick tunnel" de cloudflared, sense compte) té una adreça nova cada vegada i es
  tanca en acabar. El servidor del joc no s'exposa: només el servidor web, que el fa de pont.
Les partides, els equips i els informes es desen només en aquest ordinador (replays/,
showdown/logs/tfg/, informes/), amb el nom que hagi triat cada jugador: cal el consentiment
informat dels participants (vegeu prova_jugadors/).
"""

from __future__ import annotations

import argparse
import asyncio
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import FORMAT_NAME
from .play_vs_human import WEB_REPORTS, make_agent

ROOT = Path(__file__).resolve().parent.parent
NODE = ROOT / "tools" / "node-v22.11.0-win-x64" / "node.exe"
WEB_SERVER = ROOT / "tools" / "servidor_web.js"
TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_port(port: int, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if port_open(port):
            return True
        time.sleep(0.2)
    return False


def lan_address() -> str | None:
    """L'adreça d'aquest ordinador a la xarxa local (la de sortida cap a internet)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # adreça de documentació: no s'hi envia res
            return s.getsockname()[0]
    except OSError:
        return None


def find_cloudflared() -> str | None:
    local = ROOT / "tools" / "cloudflared" / "cloudflared.exe"
    return str(local) if local.exists() else shutil.which("cloudflared")


def start_web(key: str, lan: bool, port: int) -> subprocess.Popen:
    node = str(NODE) if NODE.exists() else (shutil.which("node") or "node")
    cmd = [node, str(WEB_SERVER), "--clau", key, "--port", str(port)] + (["--lan"] if lan else [])
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if not wait_port(port, 10):
        proc.terminate()
        err = proc.stderr.read() if proc.stderr else ""
        raise SystemExit(f"No s'ha pogut engegar el servidor web al port {port}. {err.strip()}")
    return proc


def start_tunnel(port: int, seconds: float = 60) -> tuple[subprocess.Popen, str]:
    exe = find_cloudflared()
    if not exe:
        raise SystemExit("No trobo cloudflared. Instal·la'l amb:  winget install --id Cloudflare.cloudflared\n"
                         "o deixa'l a tools/cloudflared/cloudflared.exe, i torna-ho a provar.")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"],
                            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace")
    found: list[str] = []

    def read() -> None:                            # cloudflared escriu l'adreça al seu registre
        for line in proc.stderr:
            m = TUNNEL_RE.search(line)
            if m and not found:
                found.append(m.group(0))

    threading.Thread(target=read, daemon=True).start()
    end = time.time() + seconds
    while time.time() < end and not found and proc.poll() is None:
        time.sleep(0.2)
    if not found:
        proc.terminate()
        raise SystemExit("El túnel no ha donat cap adreça (cal connexió a internet). Torna-ho a provar.")
    return proc, found[0]


async def run_agent(base: str, team: str, battles: int, concurrent: int) -> None:
    agent = make_agent(team, "valor", report=True, open_report=False, base_url=base,
                       max_concurrent_battles=concurrent)
    print(f"TFGAgent connectat amb {team}: espera reptes (fins a {concurrent} partides alhora).")
    await agent.accept_challenges(None, battles)
    agent.wait_reports()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description="Prova amb jugadors: servidor web, túnel i agent")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--tunel", action="store_true", help="adreça pública amb un túnel de Cloudflare")
    where.add_argument("--lan", action="store_true", help="accés des de la mateixa xarxa local")
    where.add_argument("--local", action="store_true",
                       help="només en aquest ordinador, per provar-ho (és el que es fa sense cap opció)")
    ap.add_argument("--clau", help="clau d'invitació (per defecte, una de nova)")
    ap.add_argument("--port", type=int, default=8080, help="port del servidor web")
    ap.add_argument("--team", default="equip_a", help="equip de l'agent (teams/<nom>.txt)")
    ap.add_argument("--partides", type=int, default=50, help="quantes partides acceptarà l'agent")
    ap.add_argument("--simultanies", type=int, default=3, help="partides alhora com a màxim")
    args = ap.parse_args()

    if not port_open(8000):
        raise SystemExit("El servidor del joc no respon al port 8000: engega abans 1_servidor.bat.")
    if port_open(args.port):
        raise SystemExit(f"El port {args.port} ja és ocupat (potser hi ha obert 2_jugar_contra_agent.bat).")
    key = args.clau or secrets.token_urlsafe(9)
    children = [start_web(key, args.lan, args.port)]
    try:
        if args.tunel:
            tunnel, base = start_tunnel(args.port)
            children.append(tunnel)
        elif args.lan and lan_address():
            base = f"http://{lan_address()}:{args.port}"
        else:
            base = f"http://localhost:{args.port}"
        invite = f"{base}/?clau={key}"
        WEB_REPORTS.mkdir(parents=True, exist_ok=True)
        (WEB_REPORTS / "convidacio.txt").write_text(invite + "\n", encoding="utf-8")
        print("\n" + "=" * 72)
        print("Enllaç d'invitació per als jugadors (també a informes/web/convidacio.txt):\n")
        print(f"    {invite}\n")
        print(f"Cada jugador tria un nom, carrega un equip ({base}/equips) i repta TFGAgent")
        print(f"al format {FORMAT_NAME}. L'agent li deixa al xat del combat l'enllaç a l'informe.")
        if args.tunel:
            print("L'adreça del túnel canvia cada vegada que s'engega: torna a enviar l'enllaç si cal.")
        print("Per acabar la prova: Ctrl+C.")
        print("=" * 72 + "\n")
        asyncio.run(run_agent(base, args.team, args.partides, args.simultanies))
    except KeyboardInterrupt:
        print("\nProva acabada.")
    finally:
        for proc in children:
            proc.terminate()


if __name__ == "__main__":
    main()
