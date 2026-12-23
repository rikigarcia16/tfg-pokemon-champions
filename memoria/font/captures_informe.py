"""Figures 9 i 10 de la memòria: captures de l'informe de partida.

Genera l'informe anònim d'una partida pública de M-D i en fa dues captures amb Microsoft Edge
sense finestra, pel protocol DevTools (escala 2, mode clar, pàgina de 896 px d'amplada):

- fig_informe_resum.png: capçalera, resum en frases, xifres i gràfica de probabilitat.
- fig_informe_detall.png: un moment clau i una decisió marcada, sobre fons blanc.

Ús (des de l'arrel del projecte):
    .venv\\Scripts\\python.exe memoria\\font\\captures_informe.py
    .venv\\Scripts\\python.exe memoria\\font\\captures_informe.py --partida ID --jugador p1 --moment 2 --decisio decisio-4

L'informe es fa amb `python -m aprenentatge.informe` (mateixa partida, mateixes opcions), de
manera que cal el model de probabilitat de guanyar i la repetició de la partida, local o
baixada de replay.pokemonshowdown.com. --moment és el número del moment clau (el del cercle de
la gràfica) i --decisio, la decisió marcada que es vol mostrar: decisio-N (la del torn N) o entrada-N
(qui ha entrat després del KO del torn N).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "memoria" / "figures"
EDGES = (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
         Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"))
WIDTH = 896

# Resum: s'amaga tot el que hi ha després de la gràfica.
HIDE_SUMMARY = """
section[aria-labelledby="t-moments"], section[aria-labelledby="t-decisions"], #torns,
section[aria-labelledby="t-equips"], section.metode, footer { display: none !important; }
"""


def hide_detail(moment: int, decision: str) -> str:
    """Detall: només el moment clau número `moment` i la decisió `decision` (el seu id). Les seccions
    que els contenen perden la vora i el fons, perquè quedin dues targetes sobre blanc."""
    return f"""
main > header, .titular, .rajoles, section[aria-labelledby="t-grafic"], #torns,
section[aria-labelledby="t-equips"], section.metode, footer,
section[aria-labelledby="t-moments"] > :not(.moments),
section[aria-labelledby="t-decisions"] > :not(#{decision}),
.moments > article:not(:nth-child({moment})) {{ display: none !important; }}
html, body, main {{ background: #fff !important; }}
section.targeta {{ border: none !important; box-shadow: none !important; background: transparent !important;
                  padding: 0 !important; margin: 0 0 24px 0 !important; }}
"""


class CDP:
    """Client mínim del protocol DevTools: envia una ordre i n'espera la resposta."""

    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def call(self, method: str, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def value(self, expression: str, wait: bool = False):
        r = await self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=wait)
        return r["result"].get("value")


async def load(cdp: CDP, url: str) -> None:
    """Obre la pàgina i espera que estigui carregada, amb les fonts."""
    await cdp.call("Page.navigate", url=url)
    for _ in range(200):
        if await cdp.value(f"location.href === {json.dumps(url)} && document.readyState === 'complete'"):
            break
        await asyncio.sleep(0.05)
    else:
        raise RuntimeError(f"la pàgina no s'ha carregat: {url}")
    await cdp.value("document.fonts.ready.then(() => true)", wait=True)


async def shot(cdp: CDP, url: str, css: str, selectors: list[str], out: Path, pad: int = 8) -> None:
    """Aplica el CSS, retalla la unió dels elements de `selectors` (més un marge) i la desa."""
    await load(cdp, url)
    js = ("(() => { const s = document.createElement('style'); s.textContent = %s;"
          " document.head.appendChild(s); document.querySelectorAll('details').forEach(d => d.open = false);"
          " return JSON.stringify(%s.map(q => { const e = document.querySelector(q); if (!e) return null;"
          " const r = e.getBoundingClientRect();"
          " return [r.left + scrollX, r.top + scrollY, r.right + scrollX, r.bottom + scrollY]; })); })()"
          % (json.dumps(css), json.dumps(selectors)))
    boxes = json.loads(await cdp.value(js))
    missing = [q for q, b in zip(selectors, boxes) if not b]
    if missing:
        raise RuntimeError(f"no s'han trobat a l'informe: {missing}")
    x0 = max(0, min(b[0] for b in boxes) - pad)
    y0 = max(0, min(b[1] for b in boxes) - pad)
    x1 = max(b[2] for b in boxes) + pad
    y1 = max(b[3] for b in boxes) + pad
    img = await cdp.call("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                         clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0, "scale": 1})
    out.write_bytes(base64.b64decode(img["data"]))
    print(f"{out.relative_to(ROOT)}: {round(x1 - x0)} × {round(y1 - y0)} px de pàgina")


def free_port() -> int:
    """Un port lliure per a la depuració, perquè no ens connectem mai a un Edge d'una altra execució."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def devtools_targets(port: int) -> tuple[dict, str | None]:
    """La pestanya on es fan les captures i l'adreça de control del navegador sencer."""
    for _ in range(100):
        try:
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
            version = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read())
            return next(t for t in targets if t["type"] == "page"), version.get("webSocketDebuggerUrl")
        except (OSError, StopIteration, ValueError):
            time.sleep(0.2)
    raise RuntimeError("Edge no ha obert el port de depuració")


async def close_edge(proc: subprocess.Popen, browser_ws: str | None) -> None:
    """Tanca Edge per DevTools (Browser.close). Si no plega, n'atura tot l'arbre de processos:
    terminate() només atura el procés principal, i els de les pestanyes es queden un temps."""
    if browser_ws:
        try:
            async with websockets.connect(browser_ws) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
                await asyncio.wait_for(ws.recv(), timeout=5)
        except Exception:  # noqa: BLE001 - el navegador pot tancar la connexió sense respondre
            pass
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)


async def capture(html: Path, moment: int, decision: str, edge: Path) -> None:
    uri = html.resolve().as_uri()
    port = free_port()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        proc = subprocess.Popen([str(edge), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                                 f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                                 "--no-first-run", "about:blank"])
        browser_ws = None
        try:
            page, browser_ws = devtools_targets(port)
            async with websockets.connect(page["webSocketDebuggerUrl"], max_size=2 ** 28) as ws:
                cdp = CDP(ws)
                await cdp.call("Page.enable")
                await cdp.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=1200,
                               deviceScaleFactor=2, mobile=False)
                await cdp.call("Emulation.setEmulatedMedia",
                               features=[{"name": "prefers-color-scheme", "value": "light"}])
                await shot(cdp, uri + "?resum", HIDE_SUMMARY,
                           ["main > header", ".titular", ".rajoles", 'section[aria-labelledby="t-grafic"]'],
                           OUT / "fig_informe_resum.png")
                await shot(cdp, uri + "?detall", hide_detail(moment, decision),
                           [f".moments > article:nth-child({moment})", f"#{decision}"],
                           OUT / "fig_informe_detall.png", pad=6)
        finally:
            await close_edge(proc, browser_ws)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--partida", default="gen9championsbssregmd-2723448562")
    ap.add_argument("--jugador", default="p1")
    ap.add_argument("--moment", type=int, default=2, help="número del moment clau del detall")
    ap.add_argument("--decisio", default="entrada-6", help="decisió marcada del detall: decisio-N o entrada-N (N, el torn)")
    ap.add_argument("--edge", type=Path, default=next((p for p in EDGES if p.exists()), EDGES[0]))
    a = ap.parse_args()
    if not a.edge.exists():
        sys.exit(f"No trobo Microsoft Edge a {a.edge} (passa'n el camí amb --edge).")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "informe.html"
        subprocess.run([sys.executable, "-m", "aprenentatge.informe", a.partida, "--jugador", a.jugador,
                        "--anonim", "--no-obrir", "--sortida", str(html)], cwd=ROOT, check=True)
        asyncio.run(capture(html, a.moment, a.decisio, a.edge))


if __name__ == "__main__":
    main()
