"""Proves del servidor web (tools/servidor_web.js), del llançador (agent/jugar.py) i del lliurament de
l'informe al jugador.

    python -m unittest agent.test_servidor_web

Les proves del servidor web només necessiten Node (tools/node-v22.11.0-win-x64). Les que passen
pel servidor del joc (WebSocket i una partida sencera contra cada agent) necessiten 1_servidor.bat
obert: sense, se salten. Les partides senceres fan servir els noms TFGAgent i TFGAgentVGC: cal que no
hi hagi cap altre agent connectat (tanca 2_jugar_contra_agent.bat).
"""

from __future__ import annotations

import asyncio
import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import sys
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
        """La pàgina i la llista que fan servir els botons «Juga a individuals» i «Juga a dobles (VGC)»."""
        with WebServer(KEY) as web:
            self.assertEqual(web.get("/equips")[0], 403)               # també demanen la clau
            self.assertEqual(web.get("/equips.json")[0], 403)
            data = json.loads(web.get("/equips.json", cookie=True)[2])
            self.assertEqual({k: m["agent"] for k, m in data["modes"].items()}, {"bss": "TFGAgent", "vgc": "TFGAgentVGC"})
            teams = data["equips"]
            for mode, at_least in (("bss", 10), ("vgc", 30)):
                self.assertGreaterEqual(sum(t["mode"] == mode for t in teams), at_least)
            for t in teams:
                self.assertEqual((len(t["especies"]), t["text"].count("Ability: ")), (6, 6), t["id"])
            self.assertEqual(len({t["id"] for t in teams}), len(teams))
            status, _, body = web.get("/equips", cookie=True)
            self.assertEqual(status, 200)
            self.assertEqual(body.count("Copia l'equip</button>"), len(teams))
            for t in teams:
                self.assertIn(f'href="/jugar.html?equip={t["id"]}"', body)


class TestLlancador(unittest.TestCase):
    """agent/jugar.py: engegar-ho tot amb un doble clic i aturar-ho en acabar."""

    def test_servidor_que_no_arrenca(self):
        """Si un servidor peta, no s'espera més i es diu què ha escrit."""
        from agent import jugar
        port = free_port()
        self.addCleanup(lambda: (jugar.LOGS / f"servidor_{port}.txt").unlink(missing_ok=True))
        begin = time.time()
        with self.assertRaises(SystemExit) as ctx:
            jugar.start("la prova", [sys.executable, "-c", "print('el motiu del problema')"], port, 60)
        self.assertIn(f"No s'ha pogut engegar la prova al port {port}", str(ctx.exception))
        self.assertIn("el motiu del problema", str(ctx.exception))
        self.assertLess(time.time() - begin, 30)

    def test_atura_tambe_els_fills(self):
        """L'agent de VGC té processos propis (el motor): aturar-lo els ha d'aturar tots."""
        from agent import jugar
        code = ("import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
                "print(p.pid, flush=True); time.sleep(60)")
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        pid = int(proc.stdout.readline())
        jugar.stop([proc])
        self.assertIsNotNone(proc.wait(10))
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace").stdout
            self.assertNotIn(str(pid), out)

    @unittest.skipUnless(game_up(), "cal 1_servidor.bat obert")
    def test_qui_es_al_joc(self):
        from poke_env import AccountConfiguration
        from poke_env.concurrency import POKE_LOOP
        from poke_env.player import RandomPlayer

        from agent import jugar
        name = f"Prova{secrets.token_hex(4)}"
        p = RandomPlayer(AccountConfiguration(name, None))
        self.addCleanup(lambda: asyncio.run_coroutine_threadsafe(p.ps_client.stop_listening(), POKE_LOOP).result(10))
        end = time.time() + 30
        while time.time() < end and not p.ps_client.logged_in.is_set():
            time.sleep(0.05)
        self.assertEqual(jugar.online((name, "NingúAmbAquestNom")), {name})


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


@unittest.skipUnless(game_up(), "cal 1_servidor.bat obert")
class TestAmbPersones(unittest.TestCase):
    """Que cap jugador es quedi esperant un combat que no avança (HumanMixin, dels dos agents)."""

    def players(self, n: int, **kwargs) -> tuple[list, list]:
        """Un amfitrió com l'agent (però que juga a l'atzar) i n jugadors, ja connectats."""
        from poke_env import AccountConfiguration
        from poke_env.concurrency import POKE_LOOP
        from poke_env.player import RandomPlayer

        from agent.play_vs_human import HumanMixin

        rooms: list[list[str]] = []

        class Amfitrio(HumanMixin, RandomPlayer):
            start_seconds, away_seconds = 2.0, 0.5

            async def _handle_battle_message(self, split_messages):
                rooms.extend(split_messages)
                await super()._handle_battle_message(split_messages)

        name = lambda: AccountConfiguration(f"Prova{secrets.token_hex(4)}", None)  # noqa: E731
        people = [cls(name(), battle_format="gen9randombattle", **(kwargs if cls is Amfitrio else {}))
                  for cls in [Amfitrio] + [RandomPlayer] * n]
        people[0].connect()
        for p in people:
            self.addCleanup(lambda p=p: asyncio.run_coroutine_threadsafe(p.ps_client.stop_listening(), POKE_LOOP).result(10))
        end = time.time() + 30
        while time.time() < end and not all(p.ps_client.logged_in.is_set() for p in people):
            time.sleep(0.05)
        return people, rooms

    def test_repte_quan_ja_en_juga_una(self):
        """Amb lloc per a una sola partida, el segon combat no s'obre fins que s'acaba el primer."""
        (host, a, b), rooms = self.players(2, max_concurrent_battles=1)

        async def play() -> None:
            await asyncio.gather(host.accept_challenges(None, 2), a.send_challenges(host.username, 1), b.send_challenges(host.username, 1))
        asyncio.run(asyncio.wait_for(play(), 120))
        self.assertEqual((host.n_finished_battles, a.n_finished_battles, b.n_finished_battles), (2, 1, 1))
        lines = [m[1] for m in rooms if len(m) > 1 and m[1] in ("init", "win", "tie")]
        self.assertEqual([x == "init" for x in lines], [True, False, True, False], lines)

    def test_repte_retirat(self):
        """Si un jugador retira el repte abans que l'agent l'accepti, l'agent segueix acceptant els altres."""
        from poke_env.concurrency import POKE_LOOP
        (host, a, b), _ = self.players(2)
        send = lambda p, text: asyncio.run_coroutine_threadsafe(p.ps_client.send_message(text), POKE_LOOP).result(10)  # noqa: E731
        send(a, f"/challenge {host.username}, gen9randombattle")
        time.sleep(1)
        send(a, f"/cancelchallenge {host.username}")

        async def play() -> None:
            await asyncio.gather(host.accept_challenges(None, 1), b.send_challenges(host.username, 1))
        asyncio.run(asyncio.wait_for(play(), 60))
        self.assertEqual((host.n_finished_battles, a.n_finished_battles, b.n_finished_battles), (1, 0, 1))

    def test_jugador_que_marxa(self):
        """Si el jugador tanca la pàgina a mig combat, l'agent posa el temporitzador; si torna, el treu."""
        from poke_env.concurrency import POKE_LOOP
        (host, a), rooms = self.players(1)
        run = lambda c: asyncio.run_coroutine_threadsafe(c, POKE_LOOP).result(10)  # noqa: E731

        async def quiet(battle, maybe_default_order=False):       # el jugador no contesta: el combat no s'acaba
            return None
        a._handle_battle_request = quiet

        def wait(text: str) -> bool:
            end = time.time() + 15
            while time.time() < end and not any(text in "|".join(m) for m in rooms):
                time.sleep(0.05)
            return any(text in "|".join(m) for m in rooms)
        pending = asyncio.run_coroutine_threadsafe(host._accept_challenges(None, 1, None), POKE_LOOP)
        run(a.ps_client.challenge(host.username, "gen9randombattle", None))
        self.assertTrue(wait("|init|"))
        tag = next(iter(host.battles))
        run(a.ps_client.send_message(f"/leave {tag}"))
        self.assertTrue(wait("Battle timer is ON"), rooms[-5:])
        run(a.ps_client.send_message(f"/join {tag}"))
        self.assertTrue(wait("Battle timer is now OFF"), rooms[-5:])
        run(a.ps_client.send_message("/forfeit", room=tag))
        pending.result(15)
        self.assertEqual(host.n_finished_battles, 1)


@unittest.skipUnless(NODE.exists() and game_up(), "cal el Node de tools/ i 1_servidor.bat obert")
class TestInformeAlJugador(unittest.TestCase):
    """Una partida sencera com la d'un jugador de la prova: el jugador es connecta pel servidor
    web, l'agent el saluda, en acabar li deixa l'enllaç i l'enllaç acaba donant l'informe."""

    def test_individuals(self):
        from agent.config import FORMAT
        from agent.play_vs_human import make_agent
        self.whole_game(lambda base: make_agent("equip_a", "valor", report=True, open_report=False, base_url=base),
                        FORMAT, "meta/meta03.txt")

    def test_dobles(self):
        from vgc.arena import FORMAT
        from vgc.jugar import crea
        self.whole_game(lambda base: crea("vgc01", obre=False, url=base), FORMAT, "vgc/vgc06.txt")

    def whole_game(self, make, battle_format: str, team: str) -> None:
        from poke_env import AccountConfiguration, ServerConfiguration
        from poke_env.concurrency import POKE_LOOP
        from poke_env.player import RandomPlayer

        from agent.play_vs_human import GREETING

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
                    if len(m) > 3 and m[1] in ("c", "c:", "chat") and agent.username in "|".join(m[2:4]):
                        chat.append("|".join(m[2:]))
                await super()._handle_battle_message(split_messages)

        with WebServer() as web:
            base = f"http://127.0.0.1:{web.port}"
            agent = make(base)
            human = Jugador(
                AccountConfiguration(f"ProvaJug{secrets.token_hex(3)}", None),
                server_configuration=ServerConfiguration(f"ws://127.0.0.1:{web.port}/showdown/websocket",
                                                         "https://play.pokemonshowdown.com/action.php?"),
                battle_format=battle_format, team=(ROOT / "teams" / team).read_text(encoding="utf-8"),
            )

            async def play() -> None:
                await asyncio.gather(agent.accept_challenges(None, 1), human.send_challenges(agent.username, 1))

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
