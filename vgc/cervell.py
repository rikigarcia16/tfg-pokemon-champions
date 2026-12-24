"""Com decideix l'agent de VGC.

A cada torn, tres peces:
  1. La política (vgc/politica.py) diu quines jugades meves val la pena mirar i què és probable que
     faci el rival.
  2. El motor de Showdown (vgc/motor.js) juga cada parella de jugades de veritat.
  3. El model de victòria (vgc/entrenar.py) diu com de bona és cada situació en què acaba el torn.
Amb això surt una taula de jugades meves contra jugades seves, i es tria la que dona més
probabilitat de guanyar contra el que s'espera del rival: una barreja del que fan els bons
jugadors i del que faria un rival perfecte (equilibri de Nash). També pot mirar com aniria el torn
següent (Ajustos.segon): a l'agent no li fa guanyar més, però l'informe jutja millor (vgc/qualitat.py).

Aquí no hi ha cap connexió: rep les línies del combat i la petició del servidor, i torna el text de
la jugada. El fan servir vgc/agent.py (servidor de Showdown) i vgc/arena.py (combats sense servidor).
"""

from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass, field

import numpy as np

from aprenentatge.simulador import solve_zero_sum
from vgc.conjunts import conjunts
from vgc.entrenar import MODEL, Valor
from vgc.lector import Combat
from vgc.motor import Motor
from vgc.politica import Politica
from vgc.situacio import situacio


@dataclass
class Ajustos:
    """El que es pot canviar de l'agent. Els valors per defecte són els mesurats (results/vgc)."""

    cerca: bool = True             # False: fa la jugada més probable de la política, sense provar res
    meves: int = 24                # jugades meves que es proven
    seves: int = 10                # jugades del rival que es proven
    cobertura: float = 0.92        # o les que sumen aquesta probabilitat, si són menys
    refina: tuple = ((8, 2), (3, 4))   # després: (quantes de les millors, amb quants atzars de veritat)
    segon: tuple = ()              # el torn següent: (de quantes de les millors, contra quantes del rival, opcions de cadascú)
    pes_segon: float = 0.5         # quant compta el que es veu al segon torn
    nash: float = 0.5              # pes del rival perfecte; la resta, el que diu la política
    pes_politica: float = 0.01     # quant compta que un bon jugador també faria aquesta jugada
    relleu: bool = True            # quan en un torn que es prova en cau un, entra el que el model veu millor
    usa_fulls: bool = True         # fa servir el full d'equip obert del rival, si l'ha ensenyat
    previa: str = "valor"          # com tria l'equip: "valor", "atzar" o "barreja" (per a l'autojoc)
    mostreig: float = 0.0          # sense cerca: 0, la jugada més probable; 1, a l'atzar segons la política
    model: str = ""                # un altre model de victòria (aprenentatge/models), per comparar-los
    politica: str = ""             # o una altra política
    processos: int = 1             # processos del motor


@dataclass
class Decisio:
    """El que ha pensat en un torn (per explicar-ho i per mesurar)."""

    torn: int
    triada: str
    ara: float                                     # probabilitat de guanyar abans de triar
    opcions: list = field(default_factory=list)    # [(jugada, probabilitat de guanyar, política)] de millor a pitjor
    rival: list = field(default_factory=list)      # [(jugada, probabilitat)]
    meus: list = field(default_factory=list)       # espècies de cada costat, amb l'ordre de "switch N"
    seus: list = field(default_factory=list)


class Cervell:
    def __init__(self, ajustos: Ajustos | None = None, motor: Motor | None = None, valor: Valor | None = None,
                 politica: Politica | None = None, llavor: int = 0):
        self.a = ajustos or Ajustos()
        self.motor = motor or Motor(self.a.processos)
        self.valor = valor or (Valor(MODEL.with_name(f"{self.a.model}.json")) if self.a.model else Valor())
        # La política es va entrenar amb el model de victòria de sempre: si se'n prova un altre, ella manté el seu.
        self.politica = politica or Politica(Valor() if self.a.model else self.valor,
                                             MODEL.with_name(f"{self.a.politica or 'vgc_politica'}.json"))
        self.rng = random.Random(llavor)
        self.nou("p1", [])

    def nou(self, clau: str, equip: list[dict], exclou: tuple = ()) -> None:
        """Comença un combat: quin costat és i amb quin equip (conjunts com els de vgc/conjunts.py).
        exclou: equips de teams/vgc que no pot conèixer (al banc de proves, el del rival)."""
        self.conj, self.valor.exclou = conjunts(exclou), exclou
        self.jo, self.riv = clau, "p2" if clau == "p1" else "p1"
        self.equip = equip
        self.combat = Combat()
        self.decisions: list[Decisio] = []
        self.avisos: list[str] = []
        self.fotos: list[dict] = []                # la situació abans de cada decisió, com la veu ell

    def rep(self, linia: str) -> None:
        self.combat.llegeix(linia)

    # ------------------------------------------------------------------ què demana el servidor
    def tria(self, peticio: dict) -> str | None:
        """La resposta a una petició ("move fakeout 1, switch 3", "team 3142"). None si no cal fer res."""
        if peticio.get("wait"):
            return None
        try:
            if peticio.get("teamPreview"):
                return self._previa(peticio)
            if peticio.get("forceSwitch"):
                return self._relleu(peticio)
            return self._torn(peticio)
        except (ValueError, KeyError, IndexError, StopIteration, ZeroDivisionError) as e:
            self.avisos.append(f"torn {self.combat.torn}: {type(e).__name__} {e}")
            return "default"

    def _legal(self, peticio: dict):
        """Si una opció del motor es pot fer de debò: el servidor sap coses que nosaltres no."""
        actius, banc = peticio["active"], peticio["side"]["pokemon"]

        def legal(lloc: int, o: dict) -> bool:
            a = actius[lloc] if lloc < len(actius) else None
            if a is None:
                return o["t"] == "pass"
            if "canvi" in o:
                return not a.get("trapped") and not banc[o["canvi"]]["condition"].endswith(" fnt")
            if o.get("mega") and not a.get("canMegaEvo"):
                return False
            return any(m["id"] == o.get("mov") and not m.get("disabled") for m in a["moves"])
        return legal

    # ------------------------------------------------------------------ un torn
    def _torn(self, peticio: dict) -> str:
        s = situacio(self.combat, self.jo, self.conj, peticio, self.equip, self.a.usa_fulls)
        soles = self.motor.soles(s)
        t = self.politica.taula(s, soles)
        meves = self.politica.jugades(t, self.jo, self._legal(peticio))
        if not meves:
            return self._qualsevol(peticio)
        self.fotos.append(soles["ara"])
        ara = t.v0 if self.jo == "p1" else 1 - t.v0
        qui = [[m["especie"] for m in s["costats"][k]["mons"]] for k in (self.jo, self.riv)]
        if not self.a.cerca or len(meves) == 1:
            k = 0
            if self.a.mostreig:
                k = self.rng.choices(range(len(meves)), [p ** (1 / self.a.mostreig) for p, _, _ in meves])[0]
            self.decisions.append(Decisio(self.combat.torn, meves[k][1], ara, [(q, ara, p) for p, q, _ in meves[:5]], [], *qui))
            return meves[k][1]
        seves = self.politica.jugades(t, self.riv)
        if self.a.relleu:
            self._ordena_relleus(s)
        files, columnes = self._candidates(t, meves), self._cobreix(seves, self.a.seves)
        W, meu = self._taula(s, files, columnes)
        mix = self._espera(W, columnes)
        valor = W @ mix
        punts = valor + self.a.pes_politica * np.log(np.maximum([p for p, _, _ in files], 1e-4))
        if self.a.segon:                             # la tria queda entre les que s'han mirat fins al segon torn
            mirades = np.argsort(-punts)[:self.a.segon[0]]
            canvi = self._segon_torn(s, [files[i] for i in mirades], columnes, mix)
            punts -= 1.0
            valor[mirades] = np.clip(valor[mirades] + canvi, 0, 1)
            punts[mirades] += 1.0 + canvi
        ordre = np.argsort(-punts)
        k = ordre[0]
        self.decisions.append(Decisio(self.combat.torn, files[k][1], ara,
                                      [(files[i][1], float(valor[i]), files[i][0]) for i in ordre[:6]],
                                      [(c[1], float(m)) for c, m in sorted(zip(columnes, mix), key=lambda x: -x[1])[:5]], *qui))
        return files[k][1]

    def _espera(self, W: np.ndarray, columnes: list) -> np.ndarray:
        """Com de probable és cada jugada del rival: el que diu la política i el que faria un rival perfecte."""
        q = np.array([p for p, _, _ in columnes])
        q /= q.sum()
        return self.a.nash * solve_zero_sum(-W.T)[0] + (1 - self.a.nash) * q if self.a.nash else q

    def _segon_torn(self, s: dict, files: list, columnes: list, mix: np.ndarray) -> np.ndarray:
        """El que s'ha de sumar al valor de cada jugada (files) pel que passaria al torn següent, contra les més
        probables del rival. Al segon torn els dos costats juguen igual: meitat el que diu la política, meitat
        l'equilibri."""
        _, contra, n = self.a.segon
        on = [(i, j) for i in range(len(files)) for j in np.argsort(-mix)[:contra]]
        parells = [(files[i][1], columnes[j][1]) if self.jo == "p1" else (columnes[j][1], files[i][1]) for i, j in on]
        fins = self.motor.segueix(s, parells)
        plans, fotos, qui = {}, [], []
        for c, r in fins.items():
            fotos.append(r["ara"])
            qui.append((c, None))
            if "mons" not in r:                              # el combat ja s'ha acabat
                continue
            s2 = {**s, "costats": {k: {**s["costats"][k], "mons": [{**s["costats"][k]["mons"][m], "especie": e, "ps": ps, "estat": x}
                                                                  for m, e, ps, x in r["mons"][k]]} for k in ("p1", "p2")}}
            t2 = self.politica.taula(s2, r)
            plans[c] = [self.politica.jugades(t2, k)[:n] for k in ("p1", "p2")]
        combinats = {c: [(a[1], b[1]) for a in ps[0] for b in ps[1]] for c, ps in plans.items() if ps[0] and ps[1]}
        for c, r in self.motor.continua(combinats).items() if combinats else ():
            for i, f in r.items():
                fotos.append(f)
                qui.append((c, i))
        out = np.zeros(len(files))
        if not fotos:
            return out
        v = dict(zip(qui, self.valor(fotos)))
        canvi: dict = {}
        for c in fins:
            i, j = on[c]
            v1 = v2 = v[(c, None)]
            if c in combinats:
                a, b = plans[c]
                M = np.array([[v.get((c, x * len(b) + y), np.nan) for y in range(len(b))] for x in range(len(a))])
                if not np.isnan(M).all():
                    M = np.where(np.isnan(M), np.nanmean(M), M)
                    pa, pb = (np.array([p for p, _, _ in z]) / sum(p for p, _, _ in z) for z in (a, b))
                    v2 = (pa + solve_zero_sum(M)[0]) / 2 @ M @ (pb + solve_zero_sum(-M.T)[0]) / 2
            canvi.setdefault(i, []).append((mix[j], float(v2 - v1) * (1 if self.jo == "p1" else -1)))
        for i, parts in canvi.items():
            out[i] = self.a.pes_segon * sum(w * d for w, d in parts) / max(1e-9, sum(w for w, _ in parts))
        return out

    def _ordena_relleus(self, s: dict) -> None:
        """De cada costat, quin dels del banc entraria si en caigués un: el que deixa la millor situació."""
        cal, quines = [], []
        for i, k in enumerate(("p1", "p2")):
            banc = [n for n, m in enumerate(s["costats"][k]["mons"]) if n >= 2 and m["ps"] > 0]
            if len(banc) < 2:
                continue
            for n in banc:
                for lloc in (0, 1):
                    q = [(None, None), (None, None)]
                    q[i] = (n, None) if lloc == 0 else (None, n)
                    quines.append(tuple(q))
                    cal.append((k, n))
        if not quines:
            return
        v = self.valor(self.motor.entrades(s, quines))
        for k in {k for k, _ in cal}:
            punts: dict = {}
            for (c, n), x in zip(cal, v):
                if c == k:
                    punts[n] = punts.get(n, 0.0) + (x if k == "p1" else 1 - x)
            s["costats"][k]["relleu"] = sorted(punts, key=lambda n: -punts[n]) + [0, 1]

    def _candidates(self, t, meves: list) -> list:
        """Les jugades que es proven: les més probables i, a més, les que més fan pujar la probabilitat de
        guanyar per separat, per si la política no les hi té."""
        out = self._cobreix(meves, self.a.meves)
        ja = {q for _, q, _ in out}
        signe = 1 if self.jo == "p1" else -1

        def guany(j):
            return sum(signe * (t.v.get((self.jo, lloc, i), t.v0) - t.v0) for lloc, i in enumerate(j[2]) if i is not None)
        extres = sorted((m for m in meves if m[1] not in ja), key=lambda m: -guany(m))[:max(2, self.a.meves // 6)]
        return out + extres

    def _cobreix(self, jugades: list, n: int) -> list:
        out, suma = [], 0.0
        for j in jugades[:n]:
            out.append(j)
            suma += j[0]
            if suma >= self.a.cobertura and len(out) >= 4:
                break
        return out

    def _taula(self, s: dict, files: list, columnes: list) -> tuple[np.ndarray, np.ndarray]:
        """Probabilitat de guanyar amb cada parella de jugades. Primer, totes amb el torn "esperat"; les
        millors, a més, amb atzar de veritat (que és on surten els cops que fallen o els crítics)."""
        n, m = len(files), len(columnes)
        suma, vegades = np.zeros((n, m)), np.zeros((n, m))

        def juga(quines: list[int], llavors: tuple):
            parells, on = [], []
            for i in quines:
                for j in range(m):
                    a, b = files[i][1], columnes[j][1]
                    parells.append((a, b) if self.jo == "p1" else (b, a))
                    on.append((i, j))
            r = self.motor.prova(s, parells, llavors)
            fotos = [(k, f) for k, fs in r.items() for f in fs]
            if not fotos:
                return
            v = self.valor([f for _, f in fotos])
            if self.jo == "p2":
                v = 1 - v
            for (k, _), x in zip(fotos, v):
                suma[on[k]] += x
                vegades[on[k]] += 1
        juga(list(range(n)), (0,))
        q = np.array([p for p, _, _ in columnes])
        fetes = 1
        for quantes, atzars in self.a.refina:
            W = self._mitjana(suma, vegades)
            millors = np.argsort(-(W @ q))[:quantes]
            juga(list(millors), tuple(range(fetes, fetes + atzars)))
            fetes += atzars
        return self._mitjana(suma, vegades), vegades

    @staticmethod
    def _mitjana(suma: np.ndarray, vegades: np.ndarray) -> np.ndarray:
        """Les parelles que el motor no ha acceptat valen la mitjana de la seva fila (o de tot)."""
        with np.errstate(invalid="ignore", divide="ignore"):
            W = suma / vegades
            fila = np.nanmean(np.where(vegades > 0, W, np.nan), axis=1, keepdims=True) if (vegades > 0).any(axis=1).all() \
                else np.full((len(W), 1), np.nan)
        W = np.where(vegades > 0, W, fila)
        return np.where(np.isnan(W), np.nanmin(W) if np.isfinite(W).any() else 0.5, W)

    def _qualsevol(self, peticio: dict) -> str:
        return "default"

    # ------------------------------------------------------------------ qui entra quan un cau
    def _relleu(self, peticio: dict) -> str:
        """Prova tots els que poden entrar i es queda amb la situació que el model veu millor."""
        cal = peticio["forceSwitch"]
        banc = [i for i, p in enumerate(peticio["side"]["pokemon"]) if i >= 2 and not p["condition"].endswith(" fnt")]
        llocs = [i for i, f in enumerate(cal) if f]
        if any(p.get("reviving") for p in peticio["side"]["pokemon"]) or not banc:
            return "default" if banc else ", ".join("pass" for _ in cal)
        n = min(len(llocs), len(banc))
        opcions = []
        for qui in itertools.permutations(banc, n):
            for on in itertools.combinations(llocs, n):
                q = [None] * len(cal)
                for i, lloc in zip(qui, on):
                    q[lloc] = i
                opcions.append(tuple(q))
        if len(opcions) == 1:
            return self._text_relleu(opcions[0], cal)
        s = situacio(self.combat, self.jo, self.conj, peticio, self.equip, self.a.usa_fulls)
        # Si al rival també li n'ha caigut algun, hi posarà un altre: els que té (o creiem que té) al banc.
        mons = s["costats"][self.riv]["mons"]
        buits = [i for i in (0, 1) if mons[i]["ps"] <= 0]
        seus = [i for i in range(2, len(mons)) if mons[i]["ps"] > 0]
        rivals = [tuple(dict(zip(buits, q)).get(i) for i in (0, 1)) for q in itertools.permutations(seus, min(len(buits), len(seus)))] or [(None, None)]
        rivals = rivals[:4]
        quines = [(o, r) if self.jo == "p1" else (r, o) for o in opcions for r in rivals]
        v = self.valor(self.motor.entrades(s, quines))
        if self.jo == "p2":
            v = 1 - v
        v = v.reshape(len(opcions), len(rivals)).mean(axis=1)
        return self._text_relleu(opcions[int(np.argmax(v))], cal)

    @staticmethod
    def _text_relleu(q: tuple, cal: list) -> str:
        return ", ".join(f"switch {i + 1}" if i is not None else "pass" for i in q[:len(cal)])

    # ------------------------------------------------------------------ quins quatre i qui surt
    def _previa(self, peticio: dict) -> str:
        n = len(peticio["side"]["pokemon"])
        porta = peticio.get("maxChosenTeamSize") or 4
        previa = self.a.previa if self.a.previa != "barreja" else self.rng.choice(("valor", "taxes"))
        if previa == "taxes" and self.equip:           # com els jugadors: segons quant es porta i surt cadascun
            taxes = [self.conj.taxes(m["especie"]) for m in self.equip]
            tots = sorted(range(n), key=lambda i: self.rng.random() ** (1 / max(taxes[i][1], 0.03)), reverse=True)
            resta = sorted(tots[2:], key=lambda i: self.rng.random() ** (1 / max(taxes[i][0], 0.03)), reverse=True)
            return "team " + "".join(str(i + 1) for i in (tots[:2] + resta)[:porta])
        if previa == "atzar" or not self.equip:
            tots = list(range(1, n + 1))
            self.rng.shuffle(tots)
            return "team " + "".join(map(str, tots[:porta]))
        return "team " + "".join(str(i + 1) for i in self._equip(n, porta))

    def _equip(self, n: int, porta: int) -> tuple:
        """Els quatre que porta i quins dos surten primer: el model de victòria mira totes les parelles
        contra les que és més probable que tregui el rival, i s'hi suma el que solen fer els jugadors."""
        riv = [p.rstrip("-*") for p in self.combat.costats[self.riv].previa]
        full = self.combat.costats[self.riv].full if self.a.usa_fulls else {}
        base = {"torn": 1, "temps": "", "temps_t": 0, "terreny": "", "terreny_t": 0, "tr": 0, "gravity": 0, "guanya": None}

        def camp(e):
            return [e, 1.0, "", [0] * 7, [], 1, 0, 0]
        taxes = [self.conj.taxes(e) for e in riv]
        parelles = sorted(((taxes[i][1] * taxes[j][1], i, j) for i, j in itertools.combinations(range(len(riv)), 2)), reverse=True)[:8]
        meus = [m["especie"] for m in self.equip][:n]
        meves = [self.conj.taxes(e) for e in meus]
        opcions, fotos = [], []
        for primers in itertools.combinations(range(n), 2):
            for resta in itertools.combinations([i for i in range(n) if i not in primers], porta - 2):
                opcions.append(primers + resta)
                for _, i, j in parelles:
                    jo = {"vius": porta, "mega": 0, "c": {}, "camp": [camp(meus[x]) for x in primers],
                          "banc": [[meus[x], 1.0, ""] for x in resta]}
                    ell = {"vius": 4, "mega": 0, "c": {}, "camp": [camp(riv[i]), camp(riv[j])], "banc": [["", 1.0, ""]] * 2}
                    fotos.append({**base, self.jo: jo, self.riv: ell})
        v = self.valor(fotos).reshape(len(opcions), len(parelles))
        if self.jo == "p2":
            v = 1 - v
        w = np.array([p for p, _, _ in parelles])
        punts = v @ (w / w.sum())
        for k, o in enumerate(opcions):
            punts[k] += 0.03 * (sum(math.log(max(meves[i][1], 0.03)) for i in o[:2]) + sum(math.log(max(meves[i][0], 0.05)) for i in o)) / 6
        return opcions[int(np.argmax(punts))]
