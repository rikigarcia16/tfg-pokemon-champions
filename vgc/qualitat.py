"""Com de bones són les decisions d'un jugador a VGC: el que hi ha darrere de l'informe de partida.

    python -m vgc.qualitat               # ho comprova amb repeticions que els models no han vist mai

A cada torn el jugador tria què fan els seus dos Pokémon alhora. Es compara la parella que va triar amb
les altres que tenia sentit fer, amb les mateixes peces que l'agent (vgc/cervell.py): la política diu quines
jugades es miren i què es podia esperar del rival, el motor de Showdown les juga i el model de victòria diu
com queda cada una. Només es fa servir el que el jugador sabia en aquell moment: tot del seu equip i,
del rival, el que s'havia vist.

El que diu el simulador no és exacte, i la millor opció ho és en part perquè l'error li ha anat a favor.
Per això els punts perduts es corregeixen amb partides reals (validacio): CONFIANCA és la part que es perd
de veritat, i OPTIMISME el que sobra al valor de les opcions. Els resultats són a results/vgc/qualitat.json.
"""

from __future__ import annotations

import argparse
import dataclasses
import gzip
import json
import multiprocessing as mp
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

import numpy as np

from agent.dex import to_id
from aprenentatge.precisio import game_accuracy, move_accuracy
from vgc.cervell import Ajustos, Cervell
from vgc.conjunts import FORMATS, REPETICIONS, conjunts
from vgc.entrenar import ARREL, DADES, RESULTATS, tall
from vgc.lector import Combat, llegeix_log
from vgc.motor import NODE
from vgc.politica import REDIRIGEIX
from vgc.situacio import base, fitxa, jugada_feta, posa_banc, que_porta, situacio

SEGON = (3, 4, 3)           # mira també el torn següent (cervell.Ajustos): encerta més que mirar-ne un (validacio)
CONFIANCA = 0.4             # part dels punts que diu el simulador que es perden de veritat (validacio)
OPTIMISME = 0.2             # el que sobra al valor de les opcions, en log-odds (validacio)
SEGUR = 0.99                # mentre es juga, no hi ha res del tot segur
BONA = 5.0                  # una jugada a menys d'aquests punts de la millor és bona, i no es marca: per sota no es perd res que es pugui mesurar
FINALISTES = 3              # les millors opcions que es tornen a jugar, juntament amb la triada...
ATZARS = 8                  # ...amb aquests atzars, els mateixos per a totes


def altre(k: str) -> str:
    return "p2" if k == "p1" else "p1"


@dataclass
class Cas:
    """Un torn en què el jugador havia de triar."""

    torn: int
    s: dict                                      # la situació, amb el que ell sabia (vgc/situacio.py)
    feta: list                                   # el que van fer els seus dos Pokémon, en text del motor; None: no se sap
    rival: list = field(default_factory=lambda: [None, None])     # ídem del rival
    legal: object = None                         # legal(lloc, opció), si es té la petició del servidor
    qualsevol: tuple = ()                        # llocs en què se sap el moviment, però no segur a qui anava
    vist: dict | None = None                     # la situació amb el que el rival ha ensenyat en aquest torn
    fetes: list = field(default_factory=list)    # el que s'ha vist que feien els Pokémon del jugador


# ------------------------------------------------------------------ quines opcions encaixen amb el que es va fer
def _normal(text: str) -> str:
    """"move liquidation +1" → "move liquidation 1", com escriu les opcions el motor."""
    return " ".join(x.lstrip("+") for x in text.strip().split())


def _encaixen(ops: list[dict], feta: str | None, qualsevol: bool = False) -> list[int] | None:
    """Les opcions d'un lloc que poden ser la que es va fer. None: no se sap; []: no n'hi ha cap."""
    if not ops:
        return []
    if feta is None:
        return None
    feta = _normal(feta)
    exacte = [i for i, o in enumerate(ops) if o["t"] == feta]
    if exacte and not qualsevol:
        return exacte
    parts = feta.split()
    if parts[0] != "move":
        return exacte
    mega = parts[-1] == "mega"
    return [i for i, o in enumerate(ops) if o.get("mov") == parts[1] and bool(o.get("mega")) == mega]


class Jutge(Cervell):
    """L'agent, mirant el que va fer un altre en lloc de triar ell."""

    def __init__(self, ajustos: Ajustos | None = None, atzars: int = ATZARS, **kw):
        super().__init__(ajustos or Ajustos(segon=SEGON), **kw)
        self.atzars = atzars

    def jutja(self, cas: Cas) -> dict | None:
        """La jugada triada, la millor i què valen. None si la situació no es pot muntar o no hi ha res a triar.

        "triada" és None si la jugada no és entre les que el simulador preveu (un moviment que no se sabia que
        tenia). Els valors (0-1) són els del simulador, sense corregir."""
        s, jo, riv = cas.s, self.jo, self.riv
        soles = self.motor.soles(s)
        t = self.politica.taula(s, soles)
        meves = self.politica.jugades(t, jo, cas.legal)
        if not meves:
            return None
        qui = {k: [m["especie"] for m in s["costats"][k]["mons"]] for k in ("p1", "p2")}
        ara = t.v0 if jo == "p1" else 1 - t.v0
        out = {"torn": cas.torn, "ara": ara, "opcions_legals": len(meves), "meus": qui[jo], "seus": qui[riv]}

        poden = [_encaixen(soles[jo][i], cas.feta[i], i in cas.qualsevol) for i in (0, 1)]
        def es(j):
            return all(j[2][i] is None or poden[i] is None or j[2][i] in poden[i] for i in (0, 1))
        fetes = [j for j in meves if es(j)] if all(p is None or p or not soles[jo][i] for i, p in enumerate(poden)) else []
        out["sabuda"] = len(fetes) == 1
        files = self._candidates(t, meves)
        ja = {f[1] for f in files}
        files += [j for j in fetes[:4] if j[1] not in ja]

        seves = self.politica.jugades(t, riv)
        columnes = self._cobreix(seves, self.a.seves)
        W, _ = self._taula(s, files, columnes)
        mix = self._espera(W, columnes)
        punts = W @ mix
        noms_fetes = {j[1] for j in fetes}
        index_fetes = [i for i, f in enumerate(files) if f[1] in noms_fetes]
        triada = max(index_fetes, key=lambda i: punts[i], default=None)

        # La triada i les millors es tornen a jugar amb els mateixos atzars, perquè es puguin comparar bé.
        finals = [int(i) for i in np.argsort(-punts)[:FINALISTES]]
        if triada is not None and triada not in finals:
            finals.append(triada)
        fotos = self._juga(s, [files[i] for i in finals], columnes)
        V = np.array([[np.nan if not f else np.mean([v for v, _ in f]) for f in fila] for fila in fotos])
        V = np.where(np.isnan(V), W[finals], V)
        valor = un_torn = V @ mix
        if self.a.segon:                         # i com aniria el torn següent
            valor = np.clip(valor + self._segon_torn(s, [files[i] for i in finals], columnes, mix), 0, 1)
        if len(index_fetes) > 1:                 # no se sap quina: la millor de les que poden ser
            triada = max((i for i in finals if i in index_fetes), key=lambda i: valor[finals.index(i)], default=triada)
        m = int(np.argmax(valor))
        k = finals.index(triada) if triada is not None else None
        out.update(valor_millor=float(valor[m]), millor=files[finals[m]][1],
                   triada=files[triada][1] if triada is not None else None,
                   valor_triada=float(valor[k]) if k is not None else None,
                   un_torn=(float(un_torn.max()), float(un_torn[k])) if k is not None else None)
        tots = {i: min(float(punts[i]), float(valor[m])) for i in range(len(files))} | {i: float(v) for i, v in zip(finals, valor)}
        ordre = sorted(tots, key=lambda i: -tots[i])
        out["opcions"] = [(files[i][1], tots[i]) for i in ordre if i in ordre[:5] or i == triada]
        out["rival_esperat"] = [(columnes[j][1], float(mix[j])) for j in np.argsort(-mix)[:3]]
        for nom, i in (("efecte_millor", m), ("efecte_triada", k)):
            if i is not None:
                out[nom] = efectes(soles["ara"], [(w * mix[j], f) for j, cel in enumerate(fotos[i]) for w, f in _iguals(cel)], jo)
        if k is not None:
            out["valor_amb_rival"] = self._amb_rival(files[triada], seves, soles, cas)
        return out

    def _juga(self, s: dict, files: list, columnes: list) -> list[list[list]]:
        """[[(valor, foto) de cada atzar] per columna] de cada fila."""
        parells, on = [], []
        for i, f in enumerate(files):
            for j, c in enumerate(columnes):
                parells.append((f[1], c[1]) if self.jo == "p1" else (c[1], f[1]))
                on.append((i, j))
        out = [[[] for _ in columnes] for _ in files]
        plans = [(on[k], f) for k, fs in self.motor.prova(s, parells, tuple(range(1, self.atzars + 1))).items() for f in fs]
        if plans:
            for ((i, j), f), v in zip(plans, self.valor([f for _, f in plans])):
                out[i][j].append((float(v if self.jo == "p1" else 1 - v), f))
        return out

    def _amb_rival(self, fila, seves: list, soles: dict, cas: Cas) -> float | None:
        """Què valia la jugada triada contra el que va fer el rival de veritat (None si no se sap)."""
        if all(cas.rival) and cas.vist is not None:
            s, van = cas.vist, [(1.0, ", ".join(cas.rival), None)]
        else:                                    # d'algun no se sap: les que més s'esperaven, de les que encaixen
            poden = [_encaixen(soles[self.riv][i], cas.rival[i]) for i in (0, 1)]
            if all(p is None for p in poden):
                return None
            s, van = cas.s, [j for j in seves if all(j[2][i] is None or poden[i] is None or j[2][i] in poden[i] for i in (0, 1))][:4]
        cel = self._juga(s, [fila], van)[0] if van else []
        parts = [(p, np.mean([v for v, _ in c])) for (p, _, _), c in zip(van, cel) if c]
        return float(sum(p * v for p, v in parts) / sum(p for p, _ in parts)) if parts else None


def _iguals(cel: list) -> list[tuple[float, dict]]:
    return [(1 / len(cel), f) for _, f in cel]


# ------------------------------------------------------------------ què passa amb cada opció
def _ocupant(nom: str) -> str:
    return "".join(c for c in nom.split("-Mega")[0].lower() if c.isalnum())[:8]


def efectes(ara: dict, fotos: list[tuple[float, dict]], jo: str) -> dict:
    """Com acaba el torn de mitjana: de cada Pokémon conegut, la vida que perd, si cau i si queda amb un
    estat nou; i Tailwind i Trick Room. Els noms, com a l'inici del torn."""
    total = sum(w for w, _ in fotos) or 1.0
    out = {"jo": {}, "rival": {}, "tailwind_jo": 0.0, "tailwind_rival": 0.0, "trickroom": 0.0}
    for nom, k in (("jo", jo), ("rival", altre(jo))):
        for x in [*ara[k]["camp"], *ara[k]["banc"]]:
            if x and x[0] and x[1] > 0:
                out[nom][_ocupant(x[0])] = {"nom": x[0], "ps": x[1], "estat0": x[2], "perd": 0.0, "cau": 0.0, "estats": {}}
        for w, f in fotos:
            w /= total
            finals = {_ocupant(x[0]): x for x in [*f[k]["banc"], *f[k]["camp"]] if x and x[0]}
            for clau, m in out[nom].items():
                x = finals.get(clau)
                ps = x[1] if x else 0.0
                m["perd"] += float(w * (m["ps"] - ps))
                m["cau"] += float(w * (ps <= 0))
                if x and ps > 0 and x[2] and not m["estat0"]:
                    m["estats"][x[2]] = m["estats"].get(x[2], 0.0) + w
            out[f"tailwind_{nom}"] += w * bool(f[k]["c"].get("tailwind"))
        out["abans"] = {"tailwind_jo": bool(ara[jo]["c"].get("tailwind")), "tailwind_rival": bool(ara[altre(jo)]["c"].get("tailwind")),
                        "trickroom": bool(ara["tr"])}
    out["trickroom"] = sum(w * bool(f["tr"]) for w, f in fotos) / total
    return out


# ------------------------------------------------------------------ d'on surten els casos
def _tanca(cas: Cas, accions: dict, jo: str) -> None:
    """El que se sap un cop fet el torn: què s'ha vist que feia cadascú. Si el rival ha ensenyat un moviment o
    un Pokémon que no s'esperava, "vist" és la situació amb això corregit."""
    riv, conj = altre(jo), conjunts()
    cas.fetes = [jugada_feta(accions[jo], cas.s["costats"][jo], i, jo) for i in (0, 1)]
    mons = list(cas.s["costats"][riv]["mons"])
    for i in (0, 1):
        for a in accions[riv]:
            if a["qui"] != mons[i]["nom"]:
                continue
            if a["tipus"] == "mov" and a["mov"] not in mons[i]["moviments"]:
                mons[i] = {**mons[i], "moviments": [*mons[i]["moviments"][:3], a["mov"]]}
            if a["tipus"] == "canvi" and all(m["nom"] != a["a"] for m in mons):
                j = next((j for j, m in enumerate(mons) if j >= 2 and not m["vist"]), None)
                if j is not None:
                    mons[j] = fitxa(None, conj.probable(a["especie"]), nom=a["a"], vist=False)
    cas.vist = {**cas.s, "costats": {**cas.s["costats"], riv: {**cas.s["costats"][riv], "mons": mons}}}
    cas.rival = [jugada_feta(accions[riv], {"mons": mons}, i, riv) if mons[i]["ps"] > 0 else "pass" for i in (0, 1)]


def casos_publics(log: str, jo: str | None = None) -> tuple[dict[str, list[Cas]], Combat]:
    """Els torns d'una repetició vistos per cada jugador de qui se sap l'equip (els fulls oberts). Amb jo, els
    d'aquest jugador encara que no se sàpiga: es miren els moviments que ha fet servir en tota la partida i,
    per als que falten, els que solen portar els seus Pokémon."""
    conj, pendent, out, fulls = conjunts(), {}, {"p1": [], "p2": []}, {}
    fi = llegeix_log(log).costats
    portats = {k: que_porta(c, conj) for k, c in fi.items()}
    if jo is not None:
        fulls = {to_id(base(m)): conj.probable(base(m), moviments=m.moviments, objecte=m.objecte, habilitat="" if m.mega else m.habilitat)
                 for m in fi[jo].mons}

    def comenca(b):
        pendent.clear()
        if jo is not None and not b.costats[jo].full:
            b.costats[jo].full = fulls
        for k in ("p1", "p2") if jo is None else (jo,):
            if b.costats[k].full:
                pendent[k] = situacio(b, k, conj)
                posa_banc(pendent[k]["costats"][k], portats[k], b.costats[k].full, conj)

    def acaba(b, accions):
        for k, s in pendent.items():
            cas = Cas(b.torn, s, [None, None])
            _tanca(cas, accions, k)
            cas.feta = [x if s["costats"][k]["mons"][i]["ps"] > 0 else "pass" for i, x in enumerate(cas.fetes)]
            desviat = any(a["tipus"] == "mov" and a["mov"] in REDIRIGEIX for a in accions[altre(k)])
            dubte = []
            for i in (0, 1):
                nom = s["costats"][k]["mons"][i]["nom"]
                caiguts = next((a["rivals_caiguts"] for a in accions[k] if a["qui"] == nom and a["tipus"] == "mov"), 0)
                if desviat or caiguts:           # Follow Me, o l'objectiu ja havia caigut: potser anava a l'altre
                    dubte.append(i)
            cas.qualsevol = tuple(dubte)
            if any(cas.fetes):
                out[k].append(cas)
        pendent.clear()
    return out, llegeix_log(log, en_torn=comenca, en_accions=acaba)


def refa(entrades: list[str]) -> dict:
    """El combat que ha desat el servidor local, tornat a jugar (vgc/refa.js)."""
    r = subprocess.run([str(NODE), str(ARREL / "vgc" / "refa.js")], input=json.dumps({"entrades": entrades}),
                       capture_output=True, text=True, encoding="utf-8", cwd=ARREL)
    if r.returncode or not r.stdout:
        raise RuntimeError(f"No s'ha pogut refer el combat: {r.stderr[:300]}")
    return json.loads(r.stdout)


def casos_locals(passos: list[dict], jo: str, equip: list[dict], jutge: Cervell) -> tuple[list[Cas], Combat]:
    """Els torns d'un combat del servidor local vistos per un jugador: amb la petició que tenia al davant
    (tot el seu equip) i el que va triar de debò, encara que no ho arribés a fer."""
    b, casos = Combat(), []
    obert: list[Cas] = []

    def acaba(_, accions):
        if obert:
            _tanca(obert.pop(), accions, jo)
    b.en_accions = acaba
    for pas in passos:
        for linia in pas[jo]["linies"]:
            b.llegeix(linia)
        peticio = pas[jo]["peticio"]
        if not peticio or not peticio.get("active") or jo not in pas["tries"]:
            continue
        feta = [None if x.strip() == "default" else _normal(x) for x in pas["tries"][jo].split(",")]
        cas = Cas(b.torn, situacio(b, jo, conjunts(), peticio, equip), (feta + [None, None])[:2], legal=jutge._legal(peticio))
        obert[:] = [cas]
        casos.append(cas)
    if obert:                                    # s'ha acabat sense tancar el torn (abandonament)
        casos.remove(obert.pop())
    for cas in casos:                            # si se li va acabar el temps, no va dir l'objectiu (o res): el que va sortir
        for i, x in enumerate(cas.feta):
            if cas.fetes[i] and (x is None or x.startswith("move ") and len(x.split()) == 2 and cas.fetes[i].split()[:2] == x.split()[:2]):
                cas.feta[i] = cas.fetes[i]
    return casos, b


# ------------------------------------------------------------------ el valor corregit
def realista(p, optimisme: float = OPTIMISME):
    """Una probabilitat del simulador sense l'optimisme i mai del tot segura."""
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.clip(p / (p + (1 - p) * np.exp(optimisme)), 1 - SEGUR, SEGUR)


def amb_la_triada(millor, triada, optimisme: float = OPTIMISME, confianca: float = CONFIANCA):
    """La probabilitat de guanyar amb la jugada triada: de la diferència amb la millor, la part que es perd de veritat."""
    m = realista(millor, optimisme)
    return m - confianca * (m - realista(triada, optimisme))


def corregeix(d: dict) -> dict:
    """Afegeix a una decisió els percentatges que es diuen (0-100): "pct_millor", "pct_triada", "perdua", "precisio" i,
    si se sap què va fer el rival, "pct_amb_rival"."""
    millor = d["pct_millor"] = 100 * float(realista(d["valor_millor"]))
    if d.get("triada") is not None:
        teva = 100 * float(amb_la_triada(d["valor_millor"], d["valor_triada"]))
        d.update(pct_triada=teva, perdua=millor - teva, precisio=move_accuracy(millor, teva))
        if d.get("valor_amb_rival") is not None:     # el que hi canvia la jugada del rival (mirant un torn, com ella)
            canvi = 100 * float(realista(d["valor_amb_rival"]) - realista(d["un_torn"][1]))
            d["pct_amb_rival"] = float(np.clip(teva + canvi, 100 * (1 - SEGUR), 100 * SEGUR))
    return d


# ------------------------------------------------------------------ comprovació amb partides reals
_JUTGE = None


def _comenca(conf: dict) -> None:
    """Un jutge amb models que no han vist cap de les partides que es comproven."""
    global _JUTGE
    from vgc import entrenar, politica
    valor = entrenar.Valor(entrenar.PROVA)
    _JUTGE = Jutge(Ajustos(**conf), valor=valor, politica=politica.Politica(valor, politica.PROVA))


def _partida(linia: str) -> list[dict]:
    d = json.loads(linia)
    casos, b = casos_publics(d["log"])
    if b.guanyador is None or b.final != "normal" or not b.coherent:
        return []
    out = []
    for k, cs in casos.items():
        _JUTGE.nou(k, [])
        for c in cs:
            try:
                r = _JUTGE.jutja(c)
            except (ValueError, KeyError, IndexError, StopIteration) as e:
                out.append({"error": f"{type(e).__name__} {e}"[:160]})
                continue
            if r is None or r["triada"] is None or r["opcions_legals"] < 2:
                continue
            out.append({"id": d["id"], "costat": k, "torn": c.torn, "guanya": b.guanyador == k, "sabuda": r["sabuda"] and not c.qualsevol,
                        "jugador": b.costats[k].nom, "ara": r["ara"], "millor": r["valor_millor"],
                        "triada": r["valor_triada"], "un_torn": r["un_torn"], "amb_rival": r.get("valor_amb_rival"), "opcions": r["opcions_legals"],
                        "jugada": r["triada"], "millor_jugada": r["millor"]})
    return out


def _linies() -> list[str]:
    """Les repeticions amb els fulls oberts més noves, que els models de prova no han vist (entrenar.tall)."""
    tot, des_de = [], tall()
    for f in FORMATS:
        path = REPETICIONS / f"{f}.jsonl.gz"
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for x in fh:
                    d = json.loads(x)
                    hora = re.search(r"^\|t:\|(\d+)", d["log"], re.M)
                    data = int(hora.group(1)) if hora else d.get("uploadtime", 0)
                    if "|showteam|" in x and data >= des_de:
                        tot.append((data, x))
    return [x for _, x in sorted(tot)]


def recull(processos: int = 12, n: int = 0, conf: dict | None = None) -> list[dict]:
    linies = _linies()[-n:] if n else _linies()
    t, out = time.time(), []
    with mp.Pool(processos, _comenca, (conf or {},)) as pool:
        for i, r in enumerate(pool.imap_unordered(_partida, linies)):
            out += r
            if (i + 1) % 50 == 0:
                print(f"  {i + 1}/{len(linies)} partides, {len(out)} decisions, {time.time() - t:.0f} s", flush=True)
    return out


def ajusta(millor, triada, guanya, ids) -> tuple[dict, np.ndarray, np.ndarray]:
    """Quins OPTIMISME i CONFIANCA fan més versemblants els resultats de les partides: (el valor i l'interval
    del 95% de cada un, remostrejant partides; la probabilitat de guanyar amb la jugada triada i els punts
    perduts, 0-1, de cada decisió). Les dues llistes es calculen com si les partides fossin noves: per a cada
    desena part, amb els valors que surten de les altres nou."""
    partides, g = np.unique(ids, return_inverse=True)
    graella = [(o, c) for o in np.arange(0, 0.605, 0.01) for c in np.arange(0, 1.005, 0.01)]
    L = np.array([np.bincount(g, log_loss(amb_la_triada(millor, triada, o, c), guanya), len(partides)) for o, c in graella])
    rng = np.random.default_rng(0)
    mostres = np.array(graella)[(L @ rng.multinomial(len(partides), np.full(len(partides), 1 / len(partides)), 2000).T).argmin(0)]
    r = {nom: [round(float(v), 2), *(round(float(x), 2) for x in np.percentile(mostres[:, k], [2.5, 97.5]))]
         for k, (nom, v) in enumerate(zip(("optimisme", "confianca"), graella[int(L.sum(1).argmin())]))}
    part, q, perdua = rng.integers(0, 10, len(partides)), np.zeros(len(g)), np.zeros(len(g))
    for k in range(10):
        o, c = graella[int(L[:, part != k].sum(1).argmin())]
        fora = part[g] == k
        q[fora] = amb_la_triada(millor[fora], triada[fora], o, c)
        perdua[fora] = realista(millor[fora], o) - q[fora]
    return r, q, perdua


def log_loss(q, guanya) -> np.ndarray:
    return -(guanya * np.log(q) + (1 - guanya) * np.log(1 - q))


def validacio(files: list[dict]) -> dict:
    """D'on surten CONFIANCA, OPTIMISME i SEGON, i si el que es marca es perd de veritat."""
    from aprenentatge.qualitat import by_game
    errors = [f["error"] for f in files if "error" in f]
    files = [f for f in files if "error" not in f]
    tots, totes_guanya = np.array([f["id"] for f in files]), np.array([f["guanya"] for f in files], float)
    valor = 100 * realista(np.array([f["millor"] for f in files]))
    r = {"partides": len(set(tots)), "decisions": len(files), "errors": len(errors)}

    # Per ajustar i comprovar els punts perduts, només les decisions en què se sap del cert què va triar.
    segures = [f for f in files if f["sabuda"]]
    ids, guanya = np.array([f["id"] for f in segures]), np.array([f["guanya"] for f in segures], float)
    millor, triada = (np.array([f[c] for f in segures]) for c in ("millor", "triada"))
    calibratge, q, perdua = ajusta(millor, triada, guanya, ids)
    r.update(jugades_sabudes=len(segures), **calibratge)

    # Un torn o dos: com encerta el resultat el valor de la jugada triada (log-loss: com més baix, millor).
    _, q1, _ = ajusta(*(np.array([f["un_torn"][k] for f in segures]) for k in (0, 1)), guanya, ids)
    dif = by_game(ids, log_loss(q, guanya) - log_loss(q1, guanya))
    r["log_loss"] = {"dos_torns": round(float(log_loss(q, guanya).mean()), 4), "un_torn": round(float(log_loss(q1, guanya).mean()), 4),
                     "diferencia": [round(x, 4) for x in dif]}

    # El que es perd de veritat: el valor de la millor menys el resultat, respecte de quan es tria la millor.
    diu = millor - triada
    def perdut(m, base):
        real = 100 * (base - guanya)
        return [round(x, 1) for x in by_game(ids[m], real[m] - real[diu < 0.005].mean())]
    r["trams"] = {}
    for nom, lo, hi in (("menys de 0,5", 0, .005), ("0,5-5", .005, .05), ("5-10", .05, .10), ("10-20", .10, .20), ("20 o més", .20, 1.01)):
        m = (diu >= lo) & (diu < hi)
        if m.sum() > 1:
            r["trams"][nom] = {"decisions": int(m.sum()), "diu_el_simulador": round(100 * float(diu[m].mean()), 1), "perdut": perdut(m, millor)}
    r["marcades"] = {}
    for k in (5, 10, 15):
        m = 100 * perdua >= k
        if m.sum() > 1:
            r["marcades"][f"{k} punts o més"] = {"dels_torns": round(float(m.mean()), 3), "diu": round(100 * float(perdua[m].mean()), 1), "perdut": perdut(m, q + perdua)}

    # La gràfica: de les vegades que diu un percentatge, quantes es guanyen.
    r["grafica"] = {}
    for lo in range(0, 100, 20):
        m = (valor >= lo) & (valor < lo + 20)
        if m.sum() > 1:
            r["grafica"][f"{lo}-{lo + 20}%"] = {"torns": int(m.sum()), "diu": round(float(valor[m].mean()), 1), "guanyades": [round(x, 1) for x in by_game(tots[m], 100 * totes_guanya[m])]}

    # Precisió de cada jugador a cada partida, com a l'informe.
    per: dict = {}
    for f in files:
        d = corregeix({"valor_millor": f["millor"], "triada": f["jugada"], "valor_triada": f["triada"]})
        per.setdefault((f["id"], f["costat"], f["guanya"]), []).append(d)
    prec = [(game_accuracy([d["precisio"] for d in ds], [1.0] * len(ds)), guanya, np.mean([d["perdua"] < BONA for d in ds])) for (_, _, guanya), ds in per.items()]
    r["precisio"] = {nom: round(float(np.mean([p for p, g, _ in prec if g in quins])), 1)
                     for nom, quins in (("tots", (True, False)), ("guanyadors", (True,)), ("perdedors", (False,)))}
    r["bones"] = round(float(np.mean([x for *_, x in prec])), 3)
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--partides", type=int, default=0, help="només les últimes N")
    ap.add_argument("--processos", type=int, default=12)
    ap.add_argument("--nomes-analisi", action="store_true", help="amb les decisions ja desades")
    ap.add_argument("--ajustos", nargs="*", default=[], help="canvis a la cerca (cervell.Ajustos), com a vgc/banc.py")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    path = DADES / "decisions.json.gz"           # privat: hi ha els noms dels jugadors
    if a.nomes_analisi:
        files = json.loads(gzip.decompress(path.read_bytes()))
    else:
        from vgc.banc import ajustos
        files = recull(a.processos, a.partides, dataclasses.asdict(ajustos([f"segon={SEGON}", *a.ajustos])))
        path.write_bytes(gzip.compress(json.dumps(files).encode()))
    r = validacio(files)
    RESULTATS.mkdir(parents=True, exist_ok=True)
    (RESULTATS / "qualitat.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(r, indent=1, ensure_ascii=False))
    for e in [f["error"] for f in files if "error" in f][:5]:
        print("error:", e)


if __name__ == "__main__":
    main()
