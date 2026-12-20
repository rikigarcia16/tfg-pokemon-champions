"""Proves del servidor web (tools/servidor_web.js) i del lliurament de l'informe al jugador.

    python -m unittest agent.test_servidor_web

Les proves del servidor web només necessiten Node (tools/node-v22.11.0-win-x64). Les que passen
pel servidor del joc (WebSocket i una partida sencera contra l'agent) necessiten 1_servidor.bat
obert: sense, se salten. La partida sencera fa servir el nom TFGAgent: cal que no hi hagi cap
altre agent connectat (tanca 2_jugar_contra_agent.bat).
"""

from __future__ import annotations

import asyncio
import http.client
import json
import re
import secrets
import socket
import subprocess
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = ROOT / "tools" / "node-v22.11.0-win-x64" / "node.exe"
SERVER = ROOT / "tools" / "servidor_web.js"
REPORTS = ROOT / "informes" / "web"
KEY = "clau-de-prova-123"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def game_up() -> bool:
    try:
        socket.create_connection(("127.0.0.1", 8000), 0.5).close()
        return True
    except OSError:
        return False


class WebServer:
    """El servidor web en un port lliure, durant una prova."""

    def __init__(self, key: str | None = None):
        self.key, self.port, self.proc = key, free_port(), None

    def __enter__(self) -> "WebServer":
        cmd = [str(NODE), str(SERVER), "--port", str(self.port)] + (["--clau", self.key] if self.key else [])
        self.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 10
        while time.time() < end:
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return self
            except OSError:
                time.sleep(0.1)
        self.proc.terminate()
        raise RuntimeError("El servidor web no ha arrencat")

    def __exit__(self, *exc) -> None:
        self.proc.terminate()
        self.proc.wait(5)

    def get(self, path: str, cookie: bool = False, method: str = "GET") -> tuple[int, dict, str]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": f"tfg_clau={self.key}"} if cookie and self.key else {}
        conn.request(method, path, headers=headers)
        res = conn.getresponse()
        body = res.read().decode("utf-8", "replace")
        conn.close()
        return res.status, {k.lower(): v for k, v in res.getheaders()}, body


@unittest.skipUnless(NODE.exists(), "cal el Node de tools/")
class TestServidorWeb(unittest.TestCase):
    def test_clau_d_invitacio(self):
        with WebServer(KEY) as web:
            self.assertEqual(web.get("/")[0], 403)
            self.assertEqual(web.get("/jugar.html")[0], 403)
            self.assertEqual(web.get("/?clau=dolenta")[0], 403)
            status, headers, _ = web.get(f"/?clau={KEY}")
            self.assertEqual(status, 302)
            self.assertEqual(headers["location"], "/jugar.html")
            self.assertIn(f"tfg_clau={KEY}", headers["set-cookie"])
            self.assertIn("HttpOnly", headers["set-cookie"])
            self.assertNotIn("Secure", headers["set-cookie"])          # http: sense Secure
            status, headers, body = web.get("/jugar.html", cookie=True)
            self.assertEqual(status, 200)
            self.assertIn("TFG: el servidor del joc", body)
            self.assertEqual(headers["referrer-policy"], "no-referrer")
            status, headers, _ = web.get("/js/client-core.js", cookie=True)
            self.assertEqual(status, 200)
            self.assertTrue(headers["content-type"].startswith("text/javascript"))

    def test_sense_clau_tot_obert(self):
        with WebServer() as web:
            self.assertEqual(web.get("/")[0], 302)
            self.assertEqual(web.get("/jugar.html")[0], 200)

    def test_camins_fora_del_client(self):
        with WebServer() as web:
            for path in ("/../README.md", "/..%2F..%2FREADME.md", "/%2e%2e/%2e%2e/README.md", "/.gitignore",
                         "/js/../../../README.md", "/data/", "/informes/index.jsonl", "/informes/web/index.jsonl"):
                self.assertEqual(web.get(path)[0], 404, path)
            self.assertEqual(web.get("/jugar.html", method="POST")[0], 405)

    def test_informe_per_codi(self):
        code = secrets.token_urlsafe(16)
        REPORTS.mkdir(parents=True, exist_ok=True)
        html, err = REPORTS / f"{code}.html", REPORTS / f"{code}.err"
        try:
            with WebServer(KEY) as web:          # els informes no demanen la clau: el codi ja és secret
                status, headers, body = web.get(f"/informes/{code}.html")
                self.assertEqual(status, 200)
                self.assertIn("Preparant l'informe", body)
                self.assertIn('http-equiv="refresh"', body)
                self.assertEqual(headers["cache-control"], "no-store")
                err.write_text("error\nTraceback intern\n", encoding="utf-8")
                body = web.get(f"/informes/{code}.html")[2]
                self.assertIn("No s'ha pogut fer l'informe", body)
                self.assertNotIn("Traceback", body)                  # el detall no es mostra
                err.write_text("sense-torns\nLa partida no té cap torn\n", encoding="utf-8")
                self.assertIn("abans del primer torn", web.get(f"/informes/{code}.html")[2])
                html.write_text("<!DOCTYPE html><title>Informe de prova</title>", encoding="utf-8")
                status, headers, body = web.get(f"/informes/{code}.html")
                self.assertIn("Informe de prova", body)
                self.assertIn("noindex", headers["x-robots-tag"])
                self.assertEqual(web.get("/informes/curt.html")[0], 403)      # no és un codi
        finally:
            html.unlink(missing_ok=True)
            err.unlink(missing_ok=True)

    def test_equips_de_prova(self):
        with WebServer(KEY) as web:
            status, _, body = web.get("/equips", cookie=True)
            self.assertEqual(status, 200)
            self.assertIn("Copia l'equip", body)
            self.assertGreaterEqual(body.count("<pre>"), 10)


class TestInformeQueFalla(unittest.TestCase):
    """Una partida que s'acaba a la vista prèvia (el jugador es rendeix): no hi ha res a analitzar,
    i el fitxer .err ho diu perquè la pàgina no parli d'un error."""

    def test_sense_torns(self):
        from agent.play_vs_human import REPLAYS, launch_report, new_code

        class Combat:
            battle_tag = "battle-gen9championsbssregmd-provasensetorns"
            player_role = "p1"
            opponent_username = "Prova"

            def _build_replay_events(self):
                return ["|player|p1|TFGAgent|", "|player|p2|Prova|", "|teamsize|p1|6", "|teamsize|p2|6",
                        "|gen|9", "|tier|[Gen 9 Champions] BSS Reg M-D", "|poke|p1|Garchomp, L50, M|",
                        "|poke|p2|Gholdengo, L50|", "|teampreview|3", "|", "|win|TFGAgent"]

        code = new_code()
        try:
            out, proc, thread = launch_report(Combat(), code, open_browser=False)
            thread.join(120)
            err = REPORTS / f"{code}.err"
            self.assertFalse(out.exists())
            self.assertTrue(err.exists())
            self.assertEqual(err.read_text(encoding="utf-8").splitlines()[0], "sense-torns")
        finally:
            for f in (REPORTS / f"{code}.err", REPORTS / f"{code}.html", REPLAYS / f"{Combat.battle_tag}.log"):
                f.unlink(missing_ok=True)


@unittest.skipUnless(NODE.exists() and game_up(), "cal el Node de tools/ i 1_servidor.bat obert")
class TestPontAlJoc(unittest.TestCase):
    def test_websocket_amb_i_sense_clau(self):
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidStatus

        async def challstr(port: int, cookie: bool) -> str:
            headers = {"Cookie": f"tfg_clau={KEY}"} if cookie else {}
            async with connect(f"ws://127.0.0.1:{port}/showdown/websocket", additional_headers=headers,
                               open_timeout=10) as ws:
                for _ in range(20):
                    msg = await asyncio.wait_for(ws.recv(), 10)
                    if "|challstr|" in msg:
                        return msg
            return ""

        with WebServer(KEY) as web:
            self.assertIn("|challstr|", asyncio.run(challstr(web.port, cookie=True)))
            with self.assertRaises(InvalidStatus) as ctx:
                asyncio.run(challstr(web.port, cookie=False))
            self.assertEqual(ctx.exception.response.status_code, 403)


@unittest.skipUnless(NODE.exists() and game_up(), "cal el Node de tools/ i 1_servidor.bat obert")
class TestInformeAlJugador(unittest.TestCase):
    """Una partida sencera com la d'un jugador de la prova: el jugador es connecta pel servidor
    web, l'agent el saluda, en acabar li deixa l'enllaç i l'enllaç acaba donant l'informe."""

    def test_partida_sencera(self):
        from poke_env import AccountConfiguration, ServerConfiguration
        from poke_env.player import RandomPlayer

        from poke_env.concurrency import POKE_LOOP

        from agent.config import FORMAT
        from agent.play_vs_human import GREETING, make_agent

        chat: list[str] = []

        class Jugador(RandomPlayer):
            """Un jugador que, com el del navegador, es queda al combat quan acaba."""

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                send = self.ps_client.send_message

                async def no_leave(message: str, room: str = "", *a, **k):
                    if not message.startswith("/leave "):
                        return await send(message, room, *a, **k)
                self.ps_client.send_message = no_leave

            async def _handle_battle_message(self, split_messages):
                for m in split_messages:
                    if len(m) > 3 and m[1] in ("c", "c:", "chat") and "TFGAgent" in "|".join(m[2:4]):
                        chat.append("|".join(m[2:]))
                await super()._handle_battle_message(split_messages)

        with WebServer() as web:
            base = f"http://127.0.0.1:{web.port}"
            agent = make_agent("equip_a", "valor", report=True, open_report=False, base_url=base)
            human = Jugador(
                AccountConfiguration(f"ProvaJug{secrets.token_hex(3)}", None),
                server_configuration=ServerConfiguration(f"ws://127.0.0.1:{web.port}/showdown/websocket",
                                                         "https://play.pokemonshowdown.com/action.php?"),
                battle_format=FORMAT, team=(ROOT / "teams" / "meta" / "meta03.txt").read_text(encoding="utf-8"),
            )

            async def play() -> None:
                await asyncio.gather(agent.accept_challenges(None, 1), human.send_challenges("TFGAgent", 1))

            # el repte només arriba si l'agent ja hi és: si no, el servidor el descarta
            end = time.time() + 60
            while time.time() < end and not (agent.ps_client.logged_in.is_set() and human.ps_client.logged_in.is_set()):
                time.sleep(0.1)
            self.assertTrue(agent.ps_client.logged_in.is_set(), "l'agent no ha pogut entrar al servidor")
            asyncio.run(asyncio.wait_for(play(), 300))
            end = time.time() + 15
            while time.time() < end and sum("/informes/" in c for c in chat) < 2:
                time.sleep(0.2)
            links = [c for c in chat if "/informes/" in c]
            self.assertEqual(len(links), 2, chat)              # en començar i en acabar
            self.assertIn(GREETING, links[0])
            self.assertIn("Partida acabada", links[1])
            pattern = re.escape(base) + r"(/informes/([A-Za-z0-9_-]{22})\.html)"
            m = re.search(pattern, links[0])
            self.assertIsNotNone(m, links[0])
            self.assertEqual(re.search(pattern, links[1]).group(2), m.group(2))   # el mateix informe
            path, code = m.group(1), m.group(2)
            try:
                end, body = time.time() + 90, ""
                while time.time() < end:
                    body = web.get(path)[2]
                    if "Preparant l'informe" not in body:
                        break
                    time.sleep(1)
                self.assertIn("Informe de la partida", body)
                self.assertNotIn("No s'ha pogut fer l'informe", body)
                index = [json.loads(x) for x in (REPORTS / "index.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertTrue(any(e["codi"] == code for e in index))
            finally:
                for player in (human, agent):
                    asyncio.run_coroutine_threadsafe(player.ps_client.stop_listening(), POKE_LOOP).result(10)
                agent.wait_reports(30)
                (REPORTS / f"{code}.html").unlink(missing_ok=True)
                index = REPORTS / "index.jsonl"          # treure la partida de prova de l'índex
                lines = index.read_text(encoding="utf-8").splitlines(keepends=True)
                index.write_text("".join(x for x in lines if code not in x), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
