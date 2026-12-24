"""Prova amb jugadors: engega el servidor web amb una clau d'invitació, opcionalment un túnel
perquè s'hi pugui entrar des de fora, i els dos agents (individuals i dobles), que deixen a cada
jugador l'enllaç al seu informe.

    python -m agent.prova_jugadors --local      només en aquest ordinador (per provar-ho; també
                                                sense cap opció)
    python -m agent.prova_jugadors --lan        des d'altres ordinadors de la mateixa xarxa
    python -m agent.prova_jugadors --tunel      des de qualsevol lloc, amb un túnel de Cloudflare

Normalment es llança amb 4_prova_amb_jugadors.bat, que sense opcions fa servir el túnel; per provar
el circuit de la invitació en aquest ordinador sense cloudflared: 4_prova_amb_jugadors.bat --local.
El servidor del joc (port 8000) també l'engega, si no hi és.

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
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time

from .jugar import GAME_PORT, ROOT, online, port_open, start_agents, start_game, start_web, stop, supervise, wait_agents
from .play_vs_human import WEB_REPORTS

TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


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


def main() -> None:
    ap = argparse.ArgumentParser(description="Prova amb jugadors: servidors, túnel i agents")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--tunel", action="store_true", help="adreça pública amb un túnel de Cloudflare")
    where.add_argument("--lan", action="store_true", help="accés des de la mateixa xarxa local")
    where.add_argument("--local", action="store_true",
                       help="només en aquest ordinador, per provar-ho (és el que es fa sense cap opció)")
    ap.add_argument("--clau", help="clau d'invitació (per defecte, una de nova)")
    ap.add_argument("--port", type=int, default=8080, help="port del servidor web")
    ap.add_argument("--partides", type=int, default=50, help="quantes partides acceptarà cada agent")
    ap.add_argument("--simultanies", type=int, default=3, help="partides alhora com a màxim, per agent")
    args = ap.parse_args()

    if port_open(args.port):
        raise SystemExit(f"El port {args.port} ja és ocupat (potser hi ha obert 2_jugar_contra_agent.bat).")
    key, children = args.clau or secrets.token_urlsafe(9), {}
    try:
        if not port_open(GAME_PORT):
            print("Engegant el servidor del joc... (el primer cop pot tardar un parell de minuts)")
            children["servidor del joc"] = start_game()
        elif here := online():
            raise SystemExit(f"{' i '.join(sorted(here))} ja juga en una altra finestra. Tanca-la: a la prova, els "
                             "enllaços als informes han de portar l'adreça de la invitació.")
        children["servidor web"] = start_web(args.port, key, args.lan)
        if args.tunel:
            children["túnel"], base = start_tunnel(args.port)
        elif args.lan and lan_address():
            base = f"http://{lan_address()}:{args.port}"
        else:
            base = f"http://localhost:{args.port}"
        print("Engegant els agents... (uns segons)")
        agents = start_agents(("TFGAgent", "TFGAgentVGC"), args.partides, args.simultanies, base)
        children.update(agents)
        wait_agents(agents)
        invite = f"{base}/?clau={key}"
        WEB_REPORTS.mkdir(parents=True, exist_ok=True)
        (WEB_REPORTS / "convidacio.txt").write_text(invite + "\n", encoding="utf-8")
        print("\n" + "=" * 78)
        print("Enllaç d'invitació per als jugadors (també a informes/web/convidacio.txt):\n")
        print(f"    {invite}\n")
        print("Cada jugador l'obre i clica «Juga a individuals» o «Juga a dobles (VGC)». En acabar, l'agent li")
        print("deixa al xat del combat l'enllaç al seu informe.")
        if args.tunel:
            print("L'adreça del túnel canvia cada vegada que s'engega: torna a enviar l'enllaç si cal.")
        print("Per acabar la prova, tanca aquesta finestra.")
        print("=" * 78 + "\n")
        supervise(children)
    except KeyboardInterrupt:
        print("\nProva acabada.")
    finally:
        stop(children.values())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    main()
