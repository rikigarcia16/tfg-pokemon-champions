"""Jugar a VGC contra l'agent, al navegador.

Normalment es llança amb 2_jugar_contra_agent.bat (agent/jugar.py), que també engega l'agent
d'individuals i els dos servidors. A mà, amb els servidors engegats:
    python -m vgc.jugar --equip vgc01 --combats 10
i a http://localhost:8080, clicar «Juga a dobles (VGC)». Amb un equip propi: reptar «TFGAgentVGC» al
format [Gen 9 Champions] VGC 2026 Reg M-D.

A cada torn escriu a la consola què ha pensat: la probabilitat de guanyar, les millors jugades i què
espera del rival. El mateix es desa a traces/ (privat). En acabar, fa l'informe de la partida per al
jugador (vgc/informe.py) i li'n deixa l'enllaç al xat del combat, com a individuals.
Opcions: --equip vgc07 (o "atzar": un de diferent cada vegada que s'engega), --fulls (accepta jugar
amb els fulls d'equip oberts), --rapid (juga la jugada més probable, sense provar res),
--sense-informe, --no-obrir (fa l'informe però no l'obre en aquest ordinador), --url (l'adreça dels
enllaços als informes, si el jugador no és en aquest ordinador), --simultanies (partides alhora).
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys

from poke_env import AccountConfiguration

from agent.play_vs_human import ReportMixin
from vgc.agent import NOM_FORMAT, AgentVGC, diu
from vgc.banc import ajustos
from vgc.conjunts import EQUIPS
from vgc.entrenar import ARREL

NOM = "TFGAgentVGC"


class AgentNarrat(ReportMixin, AgentVGC):
    """L'agent, que explica a la consola què pensa i, en acabar, fa l'informe per al jugador."""

    report_module, report_format = "vgc.informe", NOM_FORMAT

    def __init__(self, *args, informe: bool = True, obre: bool = True, url: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.reports, self.open_reports = informe, obre
        self.base_url = url or self.base_url
        self._init_reports()

    def previa_triada(self, battle, especies: list[str]) -> None:
        print(f"\n[{battle.opponent_username or 'Combat'} · vista prèvia] surten {', '.join(especies[:2])}; al banc, {', '.join(especies[2:])}")

    def ha_decidit(self, battle, d) -> None:
        print(f"\n[{battle.opponent_username or 'Combat'} · torn {d.torn}] probabilitat de guanyar: {100 * d.ara:.0f}%")
        for i, (q, v, p) in enumerate(d.opcions[:4]):
            print(f"  {'->' if q == d.triada else '  '} {100 * v:4.0f}%  {diu(q, d.meus, d.seus)}")
        if d.rival:
            print("     espera del rival: " + " | ".join(f"{diu(q, d.seus, d.meus)} ({100 * p:.0f}%)" for q, p in d.rival[:3]))

    def _battle_finished_callback(self, battle) -> None:
        super()._battle_finished_callback(battle)
        print(f"\n[{battle.opponent_username or 'Combat'} · final] {'guanya l’agent' if battle.won else 'guanya el rival' if battle.lost else 'empat'} en {battle.turn} torns.")


def equip(nom: str) -> tuple[str, str]:
    """(nom, text) d'un equip de teams/vgc; "atzar", un qualsevol."""
    tots = sorted(p.stem for p in EQUIPS.glob("vgc*.txt"))
    nom = random.choice(tots) if nom == "atzar" else nom
    path = EQUIPS / f"{nom}.txt"
    if not path.exists():
        raise SystemExit(f"No hi ha cap equip {nom}: n'hi ha de {tots[0]} a {tots[-1]}, a teams/vgc.")
    return nom, path.read_text(encoding="utf-8")


def crea(nom_equip: str = "vgc01", fulls: bool = False, rapid: bool = False, nom: str = NOM, classe=AgentNarrat, **kwargs) -> AgentVGC:
    quin, text = equip(nom_equip)
    agent = classe(AccountConfiguration(nom, None), equip=text, ajustos=ajustos(["cerca=False"] if rapid else ["processos=4"]),
                   accept_open_team_sheet=fulls, traces=ARREL / "traces", **{"max_concurrent_battles": 3, **kwargs})
    agent.connect()
    print(f"{nom} connectat: juga al format {NOM_FORMAT} amb {quin} ({', '.join(x.split(' @ ')[0] for x in text.split(chr(10)) if ' @ ' in x)}).")
    return agent


async def main(args) -> None:
    try:
        agent = crea(args.equip, args.fulls, args.rapid, informe=not args.sense_informe, obre=not (args.no_obrir or args.url),
                     url=args.url, max_concurrent_battles=args.simultanies)
    except FileNotFoundError as e:               # els models no són al repositori
        raise SystemExit(f"L'agent de dobles no pot jugar. {e}") from None
    await agent.accept_challenges(None, args.combats)
    agent.wait_reports()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description="Jugar a VGC contra l'agent")
    ap.add_argument("--equip", default="vgc01", help="de vgc01 a vgc30 (teams/vgc), o atzar")
    ap.add_argument("--combats", type=int, default=1)
    ap.add_argument("--fulls", action="store_true", help="accepta els fulls d'equip oberts")
    ap.add_argument("--rapid", action="store_true", help="sense provar jugades: juga la més probable")
    ap.add_argument("--sense-informe", action="store_true", help="no fer l'informe de la partida")
    ap.add_argument("--no-obrir", action="store_true", help="fer l'informe però no obrir-lo en aquest ordinador")
    ap.add_argument("--url", help="adreça del servidor web per als enllaços; llavors l'informe no s'obre aquí")
    ap.add_argument("--simultanies", type=int, default=3, help="partides alhora com a màxim")
    try:
        asyncio.run(main(ap.parse_args()))
    except KeyboardInterrupt:
        pass
