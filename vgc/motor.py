"""El motor real de Showdown com a simulador de torns de dobles (vgc/motor.js).

Motor engega un o més processos de node que es queden oberts tot el combat. Cada cas és una
situació (vgc/situacio.py) i una llista de parelles de jugades (la de p1 i la de p2); en torna la
situació en què acaba cada una. Un torn costa uns 3 ms: amb quatre processos, unes 1.200 proves
per segon.
"""

from __future__ import annotations

import atexit
import json
import os
import subprocess
from pathlib import Path

ARREL = Path(__file__).resolve().parent.parent
NODE = next(iter(sorted((ARREL / "tools").glob("node-*/node.exe"))), Path("node"))


class Motor:
    def __init__(self, processos: int = 1):
        self._procs = [subprocess.Popen([str(NODE), str(ARREL / "vgc" / "motor.js")], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding="utf-8", cwd=ARREL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
                       for _ in range(max(1, processos))]
        self._n = 0
        self._on: dict[int, tuple] = {}      # quin procés té desat cada combat de segueix
        self.errors: dict[str, int] = {}
        self.torns = 0                       # torns jugats (per mesurar)
        atexit.register(self.tanca)

    def prova(self, situacio: dict, parells: list[tuple[str, str]], llavors=(0,)) -> dict[int, list[dict]]:
        """{número de la parella: [situació final amb cada llavor]}. Les parelles amb una jugada que el
        motor no accepta no hi surten (self.errors diu per què)."""
        out: dict[int, list[dict]] = {}
        blocs = [list(range(i, len(parells), len(self._procs))) for i in range(len(self._procs))]
        for _, bloc, r in self._reparteix([(p, b, {**situacio, "parells": [parells[k] for k in b], "llavors": list(llavors)})
                                           for p, b in zip(self._procs, blocs) if b]):
            for k, _, s in r["r"]:
                out.setdefault(bloc[k], []).append(s)
            self.torns += len(r["r"])
        return out

    def soles(self, situacio: dict) -> dict:
        """{"p1": [opcions del lloc a, opcions del lloc b], "p2": ..., "ara": foto de la situació}: totes
        les opcions legals de cada Pokémon del camp i, a "s", com queda tot si la fa ell sol. Cada opció
        té el text que entén el motor ("t"), el moviment i l'objectiu o el canvi, la prioritat i la
        velocitat."""
        r = self._demana(situacio, soles=True)
        return {**r["opcions"], "ara": r["ara"]}

    def entrades(self, situacio: dict, quines: list) -> list[dict]:
        """Com queda tot si entren aquests del banc, amb el que fan en entrar (Intimidate, el temps...).
        Cada entrada: ((els del lloc a i b de p1), (ídem de p2)), amb None si en un lloc no hi entra ningú."""
        return self._demana(situacio, entrades=quines)["fotos"]

    def segueix(self, situacio: dict, parells: list[tuple[str, str]]) -> dict[int, dict]:
        """Juga el torn esperat amb cada parella i es guarda on acaba. {número de la parella: les opcions del
        torn següent, com les de soles, i els "mons" de cada costat en l'ordre d'ara: [(quin era, espècie, vida,
        estat)]}. Si el combat s'ha acabat, només "ara"."""
        self._on = {}
        blocs = [list(range(i, len(parells), len(self._procs))) for i in range(len(self._procs))]
        out = {}
        for proc, bloc, r in self._reparteix([(p, b, {**situacio, "segueix": [parells[k] for k in b]}) for p, b in zip(self._procs, blocs) if b]):
            for k, x in r["r"]:
                out[bloc[k]] = x
                self._on[bloc[k]] = (proc, k)
        return out

    def continua(self, parells: dict[int, list[tuple[str, str]]]) -> dict[int, dict[int, dict]]:
        """El segon torn, a partir dels combats de segueix: {quin combat: {número de la parella: situació final}}."""
        per = {}
        for k, ps in parells.items():
            proc, n = self._on[k]
            per.setdefault(id(proc), (proc, [], []))[1].append(k)
            per[id(proc)][2].append([n, ps])
        out: dict = {}
        for _, quins, r in self._reparteix([(proc, ks, {"continua": q}) for proc, ks, q in per.values()]):
            for n, i, f in r["r"]:
                k = next(k for k in quins if self._on[k][1] == n)
                out.setdefault(k, {})[i] = f
            self.torns += len(r["r"])
        return out

    def _reparteix(self, encarrecs: list[tuple]) -> list[tuple]:
        """[(procés, el que vulgui qui crida, resposta)] de cada encàrrec (procés, ídem, cas), tots alhora."""
        enviats = []
        for proc, quins, cas in encarrecs:
            self._n += 1
            proc.stdin.write(json.dumps({**cas, "id": self._n}) + "\n")
            proc.stdin.flush()
            enviats.append((proc, quins, self._n))
        out = []
        for proc, quins, n in enviats:
            linia = proc.stdout.readline()
            if not linia:
                raise RuntimeError("El motor de Showdown s'ha aturat (vgc/motor.js)")
            r = json.loads(linia)
            assert r["id"] == n
            for e, k in r["errors"].items():
                self.errors[e] = self.errors.get(e, 0) + k
            out.append((proc, quins, r))
        return out

    def _demana(self, situacio: dict, **que) -> dict:
        r = self._reparteix([(self._procs[0], None, {**situacio, **que})])[0][2]
        if "opcions" not in r and "fotos" not in r:
            raise ValueError(f"El motor no ha pogut muntar la situació: {r['errors']}")
        return r

    def tanca(self) -> None:
        for p in self._procs:
            if p.poll() is None:
                try:
                    p.stdin.close()
                    p.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    p.kill()
        self._procs = []
