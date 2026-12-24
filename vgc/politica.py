"""La política: quines jugades faria un bon jugador en una situació de dobles.

    python -m vgc.politica --dades      # refà el dataset (el motor prova cada opció de cada torn)
    python -m vgc.politica              # entrena, mesura i desa el model

A dobles cada Pokémon té una dotzena d'opcions i cada jugador més d'un centenar de parelles
d'opcions: provar-les totes contra totes les del rival és impossible. La política diu quines val la
pena mirar i què és probable que faci el rival.

És un model de tria (logit condicional amb XGBoost): puntua cada opció legal d'un Pokémon i les
puntuacions es converteixen en probabilitats que sumen 1. Ha après de les partides amb els fulls
d'equip oberts, on se sap què podia fer cada jugador, i no només què va fer. Les dues opcions d'un
jugador es decideixen juntes: la segona es puntua sabent la primera (P(a)·P(b|a)).

Què mira de cada opció ho calcula el motor de Showdown jugant-la tota sola (vgc/motor.js: soles):
dany, qui cau, estats, millores i quant canvia la probabilitat de guanyar segons el model de
victòria. No hi ha cap regla escrita per a cap moviment concret.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import multiprocessing as mp
import sys
import time
from pathlib import Path

import numpy as np

from agent import dex
from agent.dex import to_id
from vgc.caracteristiques import _mal
from vgc.conjunts import FORMATS, REPETICIONS, conjunts
from vgc import entrenar
from vgc.entrenar import DADES, LLAVOR, MODEL, RESULTATS, Valor
from vgc.lector import PROTECCIONS, llegeix_log
from vgc.motor import Motor
from vgc.situacio import jugada_feta, posa_banc, que_porta, situacio

FITXER = MODEL.with_name("vgc_politica.json")          # al costat, <nom>_us.json: cada quant es fa servir cada moviment
PROVA = MODEL.with_name("vgc_politica_prova.json")     # sense les partides més noves (entrenar.tall), com entrenar.PROVA
REDIRIGEIX = ("followme", "ragepowder")
CANVI_PROPI = ("uturn", "voltswitch", "flipturn", "partingshot", "batonpass", "shedtail", "chillyreception", "teleport")
MAX_COMPTE = 400            # decisions d'un sol compte que pesen del tot (n'hi ha dos que en tenen milers)

# El que es mira d'una opció tota sola...
OPCIO = ("atac", "estat", "protegeix", "canvi", "mega", "area", "dv", "mal_max", "mal_total", "mal_rel", "ko",
         "mal_company", "ko_company", "propi", "estats", "b_nostres", "b_seus", "efectes", "prioritat", "abans",
         "res", "surt", "redirigeix", "fakeout", "us_mov", "us_esp",
         "obj_perill", "obj_ps", "obj_protegit", "obj_nou",
         "entra_ps", "entra_rep", "entra_fa", "entra_primer")
# ...del Pokémon que la fa i de la situació...
QUI = ("rep", "rep_max", "mort", "mort_abans", "rep_company", "mort_company", "ps", "amb_estat", "b_mes", "b_menys",
       "protegits", "nou", "opcions", "torn", "vius", "vius_riv", "trickroom", "tailwind", "tailwind_riv", "ara", "sol")
# ...i del que fa el company, quan ja se sap.
COMPANY = ("c_atac", "c_estat", "c_protegeix", "c_canvi", "c_dv", "c_prioritat", "c_ko", "c_mateix", "c_junts_ko",
           "c_ja_cau", "c_redirigeix", "c_fakeout", "c_ajuda", "c_mal_a_mi", "c_mega", "c_mateix_mov")
NOMS = OPCIO + QUI + COMPANY


# ------------------------------------------------------------------ com és cada opció
def _ocupant(x) -> str:
    return to_id(x[0].split("-Mega")[0])[:8] if x else ""


def _ps(ara, despres) -> float:
    """Vida que ha perdut (o guanyat, en negatiu) qui hi ha en un lloc. Si n'ha entrat un altre, res."""
    if not ara:
        return 0.0
    if not despres:
        return ara[1]
    return ara[1] - despres[1] if _ocupant(ara) == _ocupant(despres) else 0.0


def usos(path: Path = FITXER) -> dict:
    us = path.with_name(f"{path.stem}_us.json")
    return json.loads(us.read_text(encoding="utf-8")) if us.exists() else {"mov": {}, "esp": {}, "canvi": 0.12}


def _desa(booster, us: dict, path: Path) -> None:
    booster.save_model(path)
    path.with_name(f"{path.stem}_us.json").write_text(json.dumps(us, indent=0), encoding="utf-8")


def _logit(p: float) -> float:
    p = min(0.98, max(0.005, p))
    return math.log(p / (1 - p))


class Taula:
    """Les opcions dels quatre Pokémon del camp, amb tot el que mira la política."""

    def __init__(self, s: dict, soles: dict, valor: Valor, us: dict):
        self.s, self.soles, self.us, self.exclou = s, soles, us, valor.exclou
        self.ara = ara = soles["ara"]
        totes = [(k, lloc, i) for k in ("p1", "p2") for lloc in (0, 1) for i, o in enumerate(soles[k][lloc]) if "s" in o]
        fotos = [ara] + [soles[k][lloc][i]["s"] for k, lloc, i in totes]
        v = valor(fotos)
        self.v0 = float(v[0])                       # probabilitat que guanyi p1 ara mateix
        self.v = {q: float(x) for q, x in zip(totes, v[1:])}
        self.mal = {k: [[self._mal_de(k, lloc, i) for i in range(len(soles[k][lloc]))] for lloc in (0, 1)] for k in ("p1", "p2")}
        self._perill = {k: self._perills(k) for k in ("p1", "p2")}
        self._files: dict = {}

    def _mal_de(self, k: str, lloc: int, i: int) -> tuple:
        """Vida que treu l'opció: ((als dos del seu costat), (als dos rivals))."""
        o = self.soles[k][lloc][i]
        if "s" not in o:
            return (0.0, 0.0), (0.0, 0.0)
        r = "p2" if k == "p1" else "p1"
        meus = [_ps(a, b) for a, b in zip(self.ara[k]["camp"], o["s"][k]["camp"])]
        if o.get("canvi"):
            meus[lloc] = 0.0
        return tuple(meus), tuple(_ps(a, b) for a, b in zip(self.ara[r]["camp"], o["s"][r]["camp"]))

    def _perills(self, k: str) -> list:
        """De cada Pokémon del costat k: [(vida que li pot treure cada rival, si pot ser abans que es mogui)]."""
        r = "p2" if k == "p1" else "p1"
        out = []
        for lloc in (0, 1):
            meva = max((o.get("vel", 0) for o in self.soles[k][lloc] if not o.get("canvi")), default=0)
            files = []
            for j in (0, 1):
                millor = (0.0, False)
                for i, o in enumerate(self.soles[r][j]):
                    m = self.mal[r][j][i][1][lloc]
                    if m > millor[0]:
                        millor = (m, o.get("pri", 0) > 0 or o.get("vel", 0) > meva)
                files.append(millor)
            out.append(files)
        return out

    def _opcio(self, k: str, lloc: int, i: int) -> list[float]:
        o, ara = self.soles[k][lloc][i], self.ara
        r = "p2" if k == "p1" else "p1"
        out = dict.fromkeys(OPCIO, 0.0)
        jo = ara[k]["camp"][lloc]
        mon = self.s["costats"][k]["mons"][lloc]
        out["mega"] = float(bool(o.get("mega")))
        out["prioritat"] = o.get("pri", 0)
        for n in ("obj_perill", "obj_ps", "obj_protegit", "obj_nou", "entra_ps", "entra_rep", "entra_fa", "entra_primer"):
            out[n] = math.nan
        if "s" in o:
            v = self.v[(k, lloc, i)]
            out["dv"] = (v - self.v0) if k == "p1" else (self.v0 - v)
        if "canvi" in o:
            entra = self.s["costats"][k]["mons"][o["canvi"]]
            fitxa = [entra["especie"], entra["ps"], entra["estat"], [0] * 7, (), 1, 0, 0]
            rivals = [x for x in ara[r]["camp"] if x]
            args = (ara["temps"], ara["terreny"], self.exclou)
            out.update(canvi=1.0, us_mov=_logit(self.us["canvi"]), us_esp=_logit(self.us["canvi"]), entra_ps=entra["ps"],
                       entra_rep=sum(min(1.5, _mal(x, fitxa, ara[k]["c"], *args)[0] / max(entra["ps"], 0.01)) for x in rivals),
                       entra_fa=max((min(1.0, _mal(fitxa, x, ara[r]["c"], *args)[0] / x[1]) for x in rivals), default=0.0),
                       entra_primer=conjunts(self.exclou).taxes(entra["base"])[1])
            return list(out.values())
        mv = dex.move(o.get("mov") or "struggle") or {"category": "Status", "target": "self"}
        m = o.get("mov", "")
        tipus = "protegeix" if m in PROTECCIONS else "estat" if mv["category"] == "Status" else "atac"
        out[tipus] = 1.0
        meus, seus = self.mal[k][lloc][i]
        camp_r = ara[r]["camp"]
        cauen = [bool(x) and d >= x[1] - 1e-6 for x, d in zip(camp_r, seus)]
        out.update(area=float(mv["target"] in ("allAdjacentFoes", "allAdjacent")), mal_max=max(seus), mal_total=sum(seus),
                   mal_rel=max((d / x[1] for x, d in zip(camp_r, seus) if x), default=0.0), ko=float(sum(cauen)),
                   surt=float(m in CANVI_PROPI), redirigeix=float(m in REDIRIGEIX), fakeout=float(m == "fakeout"))
        if "s" in o:
            f1, company = o["s"], 1 - lloc
            out["propi"] = -meus[lloc]
            out["mal_company"] = meus[company]
            out["ko_company"] = float(bool(ara[k]["camp"][company]) and meus[company] >= ara[k]["camp"][company][1] - 1e-6)
            b = {"meu": 0.0, "seu": 0.0}
            for c, q in ((k, "meu"), (r, "seu")):
                for a, d in zip(ara[c]["camp"], f1[c]["camp"]):
                    if a and d and _ocupant(a) == _ocupant(d):
                        b[q] += sum(d[3]) - sum(a[3])
                        out["efectes"] += len(set(d[4]) - set(a[4])) * (1 if q == "seu" else 0.5)
                        if q == "seu":
                            out["estats"] += bool(d[2]) and not a[2]
            out["b_nostres"], out["b_seus"] = b["meu"], b["seu"]
            igual = f1[k]["camp"] == ara[k]["camp"] and f1[r]["camp"] == ara[r]["camp"] and f1[k]["c"] == ara[k]["c"] \
                and f1[r]["c"] == ara[r]["c"] and all(f1[x] == ara[x] for x in ("temps", "terreny", "tr"))
            out["res"] = float(igual or (max(seus) <= 0 and tipus == "atac"))
        vel = o.get("vel", 0)
        rivals = [max((x.get("vel", 0) for x in self.soles[r][j] if "canvi" not in x), default=0) for j in (0, 1) if camp_r[j]]
        out["abans"] = sum(out["prioritat"] > 0 or vel > w for w in rivals) / max(1, len(rivals))
        out["us_mov"] = _logit(self.us["mov"].get(m, 0.15))
        out["us_esp"] = _logit(self.us["esp"].get(f"{to_id(mon['base'])}:{m}", self.us["mov"].get(m, 0.15)))
        j = o["a"] - 1 if o.get("a", 0) > 0 else int(np.argmax(seus)) if max(seus) > 0 else -1
        if j >= 0 and camp_r[j]:
            x = camp_r[j]
            out["obj_perill"] = sum(self._perill[k][q][j][0] for q in (0, 1))
            out["obj_ps"], out["obj_protegit"], out["obj_nou"] = x[1], x[6], x[5]
        return list(out.values())

    def _qui(self, k: str, lloc: int) -> list[float]:
        ara, r, company = self.ara, "p2" if k == "p1" else "p1", 1 - lloc
        x, c = ara[k]["camp"][lloc], ara[k]["camp"][company]
        meu, seu = self._perill[k][lloc], self._perill[k][company]
        ps, pc = x[1] if x else 1.0, c[1] if c else 1.0
        b = x[3] if x else [0] * 7
        return [min(3.0, sum(m for m, _ in meu) / ps), min(2.0, max(m for m, _ in meu) / ps),
                float(any(m >= ps for m, _ in meu)), float(any(m >= ps and abans for m, abans in meu)),
                min(3.0, sum(m for m, _ in seu) / pc) if c else math.nan, float(any(m >= pc for m, _ in seu)) if c else math.nan,
                ps, float(bool(x and x[2])), sum(v for v in b[:5] if v > 0), sum(v for v in b[:5] if v < 0),
                x[6] if x else 0, x[5] if x else 0, len(self.soles[k][lloc]), min(ara["torn"], 15),
                ara[k]["vius"], ara[r]["vius"], ara["tr"], ara[k]["c"].get("tailwind", 0), ara[r]["c"].get("tailwind", 0),
                self.v0 if k == "p1" else 1 - self.v0, float(c is None)]

    def files(self, k: str, lloc: int) -> np.ndarray:
        """Una fila per opció del lloc, sense saber què fa el company."""
        if (k, lloc) not in self._files:
            qui = self._qui(k, lloc)
            nan = [math.nan] * len(COMPANY)
            self._files[(k, lloc)] = np.array([self._opcio(k, lloc, i) + qui + nan for i in range(len(self.soles[k][lloc]))],
                                              dtype=np.float32).reshape(-1, len(NOMS))
        return self._files[(k, lloc)]

    def files_amb(self, k: str, lloc: int, quines: list[int] | None = None) -> np.ndarray:
        """Files del lloc sabent què fa el company: per cada opció seva (de quines), totes les d'aquí."""
        a, b = self.files(k, lloc), self.files(k, 1 - lloc)
        quines = range(len(b)) if quines is None else quines
        ops, altres = self.soles[k][lloc], self.soles[k][1 - lloc]
        r = "p2" if k == "p1" else "p1"
        ps = [x[1] if x else 9.0 for x in self.ara[r]["camp"]]
        c = {n: i for i, n in enumerate(OPCIO)}
        i0 = len(OPCIO) + len(QUI)
        out = np.repeat(a[None], len(quines), axis=0)
        for q, j in enumerate(quines):
            o2, f2 = altres[j], b[j]
            mal2 = self.mal[k][1 - lloc][j]
            comuns = [f2[c["atac"]], f2[c["estat"]], f2[c["protegeix"]], f2[c["canvi"]], f2[c["dv"]], f2[c["prioritat"]], f2[c["ko"]]]
            for i, o in enumerate(ops):
                mal = self.mal[k][lloc][i][1]
                t = o["a"] - 1 if o.get("a", 0) > 0 else int(np.argmax(mal)) if max(mal) > 0 else -1
                sobre = mal2[1][t] if t >= 0 else 0.0
                abans = (o2.get("pri", 0), o2.get("vel", 0)) > (o.get("pri", 0), o.get("vel", 0))
                out[q, i, i0:] = comuns + [
                    float(o.get("a", 0) > 0 and o.get("a") == o2.get("a")),
                    float(t >= 0 and mal[t] > 0 and mal[t] < ps[t] <= mal[t] + sobre),
                    float(t >= 0 and mal[t] > 0 and sobre >= ps[t] and abans),
                    f2[c["redirigeix"]], f2[c["fakeout"]], float(o2.get("mov") in ("helpinghand", "coaching", "dragoncheer")),
                    mal2[0][lloc], f2[c["mega"]], float(bool(o.get("mov")) and o.get("mov") == o2.get("mov"))]
        return out.reshape(-1, len(NOMS))


def compatibles(a: dict, b: dict) -> bool:
    """Dues opcions que un jugador pot triar alhora: només una mega i no entra dos cops el mateix."""
    return not (a.get("mega") and b.get("mega")) and not ("canvi" in a and a.get("canvi") == b.get("canvi"))


# ------------------------------------------------------------------ jugar
def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


class Politica:
    def __init__(self, valor: Valor | None = None, path: Path = FITXER):
        import xgboost as xgb
        if not path.exists():
            raise FileNotFoundError(f"Falta {path.name}: python -m vgc.politica --dades; python -m vgc.politica")
        self.valor = valor or Valor()
        self._b = xgb.Booster()
        self._b.load_model(path)
        self._b.set_param({"nthread": 1})
        self.us = usos(path)

    def _punts(self, x: np.ndarray) -> np.ndarray:
        import xgboost as xgb
        return self._b.predict(xgb.DMatrix(x), output_margin=True)

    def taula(self, s: dict, soles: dict) -> Taula:
        return Taula(s, soles, self.valor, self.us)

    def jugades(self, t: Taula, k: str, legals=None) -> list[tuple[float, str, tuple]]:
        """[(probabilitat, text per al motor, (opció del lloc a, opció del lloc b))] de més a menys
        probable. legals(lloc, opció): si es pot fer de debò (l'agent hi mira la petició del servidor)."""
        ops = [[i for i, o in enumerate(t.soles[k][lloc]) if legals is None or legals(lloc, o)] for lloc in (0, 1)]
        if not ops[0] and not ops[1]:
            return []
        if not ops[0] or not ops[1]:                # només en queda un al camp (si és al segon lloc, el primer passa)
            lloc = 0 if ops[0] else 1
            p = _softmax(self._punts(t.files(k, lloc)[ops[lloc]]))
            out = [(float(q), "pass, " * lloc + t.soles[k][lloc][i]["t"], (i, None) if lloc == 0 else (None, i)) for q, i in zip(p, ops[lloc])]
            return sorted(out, key=lambda x: -x[0])
        na, nb = len(t.soles[k][0]), len(t.soles[k][1])
        blocs = [t.files(k, 0)[ops[0]], t.files(k, 1)[ops[1]], t.files_amb(k, 1, ops[0]).reshape(len(ops[0]), nb, -1)[:, ops[1]].reshape(-1, len(NOMS)),
                 t.files_amb(k, 0, ops[1]).reshape(len(ops[1]), na, -1)[:, ops[0]].reshape(-1, len(NOMS))]
        punts = np.split(self._punts(np.concatenate(blocs)), np.cumsum([len(x) for x in blocs])[:-1])
        pa, pb = _softmax(punts[0]), _softmax(punts[1])
        ba = np.array([_softmax(f) for f in punts[2].reshape(len(ops[0]), len(ops[1]))])         # P(b | a)
        ab = np.array([_softmax(f) for f in punts[3].reshape(len(ops[1]), len(ops[0]))])         # P(a | b)
        junts = (pa[:, None] * ba + (pb[:, None] * ab).T) / 2
        out = []
        for x, i in enumerate(ops[0]):
            for y, j in enumerate(ops[1]):
                a, b = t.soles[k][0][i], t.soles[k][1][j]
                if compatibles(a, b):
                    out.append((float(junts[x, y]), f"{a['t']}, {b['t']}", (i, j)))
        total = sum(p for p, _, _ in out) or 1.0
        return sorted(((p / total, q, ij) for p, q, ij in out), key=lambda x: -x[0])


# ------------------------------------------------------------------ dades
_EINES = None


def _partida(linia: str):
    """Les decisions d'una partida amb els fulls oberts. De cada costat i torn, amb el que sabia aquell
    jugador: les files de cada lloc (sense i sabent el que va fer el company) i quina opció va triar."""
    global _EINES
    if _EINES is None:                       # el model de victòria que no ha vist les partides més noves
        _EINES = (Motor(1), Valor(entrenar.PROVA))
    motor, valor = _EINES
    d = json.loads(linia)
    conj, neutre = conjunts(), {"mov": {}, "esp": {}, "canvi": 0.12}
    portats = {k: que_porta(c, conj) for k, c in llegeix_log(d["log"]).costats.items()}
    pendent, out = {}, []

    def comenca(b):
        pendent.clear()
        for k, c in b.costats.items():
            if c.full:
                pendent[k] = s = situacio(b, k, conj)
                posa_banc(s["costats"][k], portats[k], c.full, conj)

    def acaba(b, accions):
        for k, s in pendent.items():
            fetes = {k: [jugada_feta(accions[k], s["costats"][k], lloc, k) for lloc in (0, 1)]}
            if not any(fetes[k]):
                continue
            try:
                t = Taula(s, motor.soles(s), valor, neutre)
            except ValueError:
                continue
            r = "p2" if k == "p1" else "p1"
            desviat = any(a["tipus"] == "mov" and a["mov"] in REDIRIGEIX for a in accions[r])
            triades = [None, None]
            for lloc in (0, 1):
                ops, fet = t.soles[k][lloc], fetes[k][lloc]
                i = next((i for i, o in enumerate(ops) if o["t"] == fet), None)
                if i is None or len(ops) < 2:
                    continue
                y = np.zeros(len(ops), np.float32)
                y[i] = 1.0
                nom = s["costats"][k]["mons"][lloc]["nom"]
                caiguts = next((a["rivals_caiguts"] for a in accions[k] if a["qui"] == nom and a["tipus"] == "mov"), 0)
                if ops[i].get("a", 0) > 0 and "mov" in ops[i]:
                    if desviat:                          # Follow Me: no se sap a qui anava
                        continue
                    if caiguts:                          # l'objectiu potser havia caigut i el cop ha anat a l'altre
                        altre = next((j for j, o in enumerate(ops) if o.get("mov") == ops[i]["mov"]
                                      and o.get("mega") == ops[i].get("mega") and o["a"] == 3 - ops[i]["a"]), None)
                        if altre is not None:
                            y[i] = y[altre] = 0.5
                triades[lloc] = (i, y)
            for lloc in (0, 1):
                if triades[lloc] is None:
                    continue
                i, y = triades[lloc]
                ops = t.soles[k][lloc]
                files = [t.files(k, lloc)]
                if triades[1 - lloc] is not None:
                    files.append(t.files_amb(k, lloc, [triades[1 - lloc][0]]))
                base = to_id(s["costats"][k]["mons"][lloc]["base"])
                out.append({"x": files, "y": y, "torn": b.torn, "compte": b.costats[k].nom,
                            "claus": [f"{base}:{o['mov']}" if o.get("mov") else "canvi" for o in ops]})
        pendent.clear()
    b = llegeix_log(d["log"], en_torn=comenca, en_accions=acaba)
    return (b.data or 0, out) if b.coherent and out else None


def construeix(processos: int = 12) -> None:
    linies = []
    for f in FORMATS:
        path = REPETICIONS / f"{f}.jsonl.gz"
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                linies += [x for x in fh if "|showteam|" in x]
    with mp.Pool(processos) as pool:
        ps = [p for p in pool.imap_unordered(_partida, linies, chunksize=8) if p is not None]
    ps.sort(key=lambda p: p[0])
    comptes = {n: i for i, n in enumerate(sorted({e["compte"] for _, ds in ps for e in ds}))}
    x, y, grup, partida, compte, claus, sabent, torn = [], [], [], [], [], [], [], []
    g = 0
    for i, (_, ds) in enumerate(ps):
        for e in ds:
            for q, f in enumerate(e["x"]):
                n = len(f)
                x.append(f)
                y.append(e["y"])
                grup += [g] * n
                partida += [i] * n
                compte += [comptes[e["compte"]]] * n
                claus += e["claus"]
                sabent += [q] * n
                torn += [e["torn"]] * n
                g += 1
    DADES.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(DADES / "politica.npz", x=np.concatenate(x), y=np.concatenate(y), grup=np.array(grup, np.int32),
                        partida=np.array(partida, np.int32), compte=np.array(compte, np.int32), claus=np.array(claus),
                        sabent=np.array(sabent, np.int8), torn=np.array(torn, np.int16), noms=np.array(NOMS),
                        data=np.array([d for d, _ in ps]))
    print(f"{len(ps)} partides, {g} tries, {len(grup)} opcions → {(DADES / 'politica.npz').name}")


# ------------------------------------------------------------------ entrenament
def taxes_us(d: dict, q: np.ndarray, pes: np.ndarray) -> dict:
    """Cada quant es tria cada moviment quan es pot triar: en general i de cada espècie."""
    q = q & (d["sabent"] == 0)
    mov, esp = collections.defaultdict(lambda: [0.0, 0.0]), collections.defaultdict(lambda: [0.0, 0.0])
    vist = {}
    for g, clau, y, w in zip(d["grup"][q], d["claus"][q], d["y"][q], pes[q]):
        m = clau.split(":")[-1]
        for t, k in ((mov, m), (esp, clau)):           # les opcions del mateix moviment compten juntes
            if (g, k, id(t)) not in vist:
                vist[(g, k, id(t))] = True
                t[k][0] += w
            t[k][1] += w * y
    tot = sum(v[1] for v in mov.values()) / sum(v[0] for v in mov.values())
    gen = {m: (v[1] + 4 * tot) / (v[0] + 4) for m, v in mov.items()}
    return {"mov": {m: round(v, 4) for m, v in gen.items() if m != "canvi"}, "canvi": round(gen.get("canvi", 0.12), 4),
            "esp": {k: round((v[1] + 8 * gen[k.split(":")[-1]]) / (v[0] + 8), 4) for k, v in esp.items() if k != "canvi"}}


def posa_usos(d: dict, us: dict) -> np.ndarray:
    x = d["x"].copy()
    i, j = NOMS.index("us_mov"), NOMS.index("us_esp")
    m = np.array([us["canvi"] if c == "canvi" else us["mov"].get(c.split(":")[1], 0.15) for c in d["claus"]])
    e = np.array([us["canvi"] if c == "canvi" else us["esp"].get(c, us["mov"].get(c.split(":")[1], 0.15)) for c in d["claus"]])
    lg = lambda p: np.log(np.clip(p, 0.005, 0.98) / (1 - np.clip(p, 0.005, 0.98)))
    x[:, i], x[:, j] = lg(m), lg(e)
    return x


def usos_a_part(d: dict, q: np.ndarray, pes: np.ndarray, plecs: int = 8) -> np.ndarray:
    """Les files q amb els usos comptats sense la seva partida. Amb la partida a dins, el que s'hi va triar
    sembla més habitual del que és, i el model se'n refia massa quan juga algú que no ha vist mai."""
    x = d["x"].copy()
    fila = np.random.default_rng(LLAVOR).permutation(d["partida"].max() + 1)[d["partida"]] % plecs
    for f in range(plecs):
        m = q & (fila == f)
        if m.any():
            x[m] = posa_usos({k: d[k][m] for k in ("x", "claus")}, taxes_us(d, q & (fila != f), pes))
    return x[q]


def _inicis(g: np.ndarray) -> np.ndarray:
    return np.flatnonzero(np.r_[True, g[1:] != g[:-1]])


def _prob(punts: np.ndarray, g: np.ndarray, ini: np.ndarray) -> np.ndarray:
    """De puntuacions a probabilitats que sumen 1 dins de cada tria (g: de quina tria és cada fila)."""
    n = np.diff(np.r_[ini, len(g)])
    e = np.exp(punts - np.repeat(np.maximum.reduceat(punts, ini), n))
    return e / np.repeat(np.add.reduceat(e, ini), n)


def _log_loss(punts, y, grup, pes) -> float:
    ini = _inicis(grup)
    return float(-(pes * y * np.log(np.maximum(_prob(punts, grup, ini), 1e-9))).sum() / pes[ini].sum())


def ajusta(x, y, grup, pes, arbres: int = 300, **kw):
    """XGBoost amb la funció de pèrdua d'un logit condicional: dins de cada tria, les probabilitats sumen 1."""
    import xgboost as xgb
    ini = _inicis(grup)

    def objectiu(punts, _):
        p = _prob(punts, grup, ini)
        return (p - y) * pes, np.maximum(p * (1 - p), 1e-4) * pes
    params = {"learning_rate": 0.08, "max_depth": 5, "min_child_weight": 8, "subsample": 0.8, "colsample_bytree": 0.5,
              "reg_lambda": 3.0, "tree_method": "hist", "seed": LLAVOR, "base_score": 0.0, "disable_default_eval_metric": 1, **kw}
    return xgb.train(params, xgb.DMatrix(x, label=y), arbres, obj=objectiu)


def mesures(punts: np.ndarray, y: np.ndarray, grup: np.ndarray, pes: np.ndarray) -> dict:
    ini = _inicis(grup)
    r = collections.Counter()
    for a, b in zip(ini, np.r_[ini[1:], len(grup)]):
        p, yy, w = _softmax(punts[a:b]), y[a:b], pes[a]
        ordre = np.argsort(-p)
        r["pes"] += w
        r["ll"] -= w * float((yy * np.log(np.maximum(p, 1e-9))).sum())
        r["primera"] += w * float(yy[ordre[0]] > 0)
        r["tres"] += w * float(yy[ordre[:3]].max() > 0)
        r["atzar"] += w * math.log(b - a)
    noms = {"ll": "log_loss", "atzar": "log_loss_atzar", "primera": "encerta", "tres": "entre_les_tres"}
    return {"n": len(ini), **{nom: round(float(r[k] / r["pes"]), 3) for k, nom in noms.items()}}


def _compara(d: dict, q: np.ndarray, x: np.ndarray, punts: np.ndarray, pes: np.ndarray) -> dict:
    """La política i, al costat, només l'ús de cada moviment. x, punts i pes: de les files q."""
    out, k = {}, NOMS.index("us_esp")
    for nom, s in (("sense saber el company", d["sabent"][q] == 0), ("sabent el company", d["sabent"][q] == 1)):
        y, g = d["y"][q][s], d["grup"][q][s]
        out[nom] = {"politica": mesures(punts[s], y, g, pes[s]), "només l'ús": mesures(x[s][:, k].astype(float), y, g, pes[s])}
    return out


def jugadors_nous(d: dict, pes: np.ndarray, per_compte: np.ndarray, plecs: int = 5, mides=range(50, 601, 50)) -> tuple[int, dict]:
    """Quants arbres convenen, i com va, amb jugadors que el model no ha vist mai: s'aprèn amb uns comptes i
    es prova amb els altres. Pocs comptes juguen moltes partides, i triant la mida amb partides més noves
    dels mateixos jugadors sortia un model massa gran, fet als seus costums."""
    import xgboost as xgb
    plec, carrega = {}, [0] * plecs
    for c, k in collections.Counter(d["compte"].tolist()).most_common():
        plec[c] = carrega.index(min(carrega))
        carrega[plec[c]] += k
    fila = np.array([plec[c] for c in d["compte"].tolist()])
    punts = np.zeros((len(mides), len(fila)), np.float32)
    x = np.zeros_like(d["x"])
    for f in range(plecs):
        a, p = fila != f, fila == f
        x[p] = posa_usos({k: d[k][p] for k in ("x", "claus")}, taxes_us(d, a, pes))
        m = ajusta(usos_a_part(d, a, pes), d["y"][a], d["grup"][a], pes[a], arbres=max(mides))
        dm = xgb.DMatrix(x[p])
        for i, n in enumerate(mides):
            punts[i, p] = m.predict(dm, output_margin=True, iteration_range=(0, n))
    ll = [_log_loss(z, d["y"], d["grup"], per_compte) for z in punts]
    i = int(np.argmin(ll))
    tot = np.ones(len(fila), bool)
    return mides[i], {**_compara(d, tot, x, punts[i], per_compte), "log_loss per arbres": {str(n): round(v, 4) for n, v in zip(mides, ll)}}


def entrena() -> dict:
    d = dict(np.load(DADES / "politica.npz"))
    assert tuple(d["noms"]) == NOMS, "Les característiques han canviat: python -m vgc.politica --dades"
    tries = collections.Counter(d["compte"][d["sabent"] == 0].tolist())
    files = {k: v / 12 for k, v in tries.items()}                      # una dotzena d'opcions per tria
    limit = lambda k: np.array([min(1.0, k / files[c]) if files[c] else 1.0 for c in d["compte"].tolist()])
    pes = limit(MAX_COMPTE)
    t = time.time()
    arbres, nous = jugadors_nous(d, pes, limit(100))                   # a la prova, que cap compte no domini
    import xgboost as xgb
    # Amb partides més noves, dels mateixos jugadors i d'altres.
    p = d["data"][d["partida"]] >= entrenar.tall()
    a = ~p
    us = taxes_us(d, a, pes)
    m = ajusta(usos_a_part(d, a, pes), d["y"][a], d["grup"][a], pes[a], arbres=arbres)
    x = posa_usos({k: d[k][p] for k in ("x", "claus")}, us)
    r = {"partides": {"entrena": len(set(d["partida"][a].tolist())), "prova": len(set(d["partida"][p].tolist()))},
         "tries": int(d["grup"].max() + 1), "comptes": len(files), "arbres": arbres, "jugadors nous": nous,
         "partides més noves": _compara(d, p, x, m.predict(xgb.DMatrix(x), output_margin=True), pes[p])}
    guany = m.get_score(importance_type="total_gain")
    total = sum(guany.values())
    r["importancia"] = {NOMS[int(f[1:])]: round(g / total, 3) for f, g in sorted(guany.items(), key=lambda z: -z[1])[:20]}
    _desa(m, us, PROVA)
    # Per jugar, amb totes les partides.
    tot = np.ones(len(a), bool)
    _desa(ajusta(usos_a_part(d, tot, pes), d["y"], d["grup"], pes, arbres=arbres), taxes_us(d, tot, pes), FITXER)
    r["segons"] = round(time.time() - t, 1)
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dades", action="store_true", help="refà el dataset a partir de les repeticions")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.dades:
        construeix()
        return
    r = entrena()
    RESULTATS.mkdir(parents=True, exist_ok=True)
    (RESULTATS / "politica.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for k, v in r.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
