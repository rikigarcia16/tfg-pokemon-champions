"""Què sol portar cada Pokémon a VGC: objecte, habilitat, moviments, naturalesa i punts.

    python -m vgc.conjunts          # refà vgc/dades/conjunts.json a partir de les repeticions

Dues fonts:
  - Els fulls d'equip oberts de les repeticions (1.746 equips de jugadors amb més de 1.680 punts):
    a VGC els dos jugadors poden acceptar ensenyar-se l'equip, i el log porta tots els conjunts
    sencers menys els punts d'estadística. Són de Reg M-C.
  - Els 30 equips més fets servir a Reg M-D (teams/vgc/), que sí que porten els punts i els
    Pokémon nous de M-D.
De les espècies que no surten a cap de les dues, el que s'ha vist que fan a la resta de partides i, si
no n'hi ha prou, el que solen portar les que s'hi assemblen (vgc/suposar.py).

Pocs comptes juguen moltes partides (un sol, 1.032 de les 3.800, sempre amb els mateixos quatre
equips), i per això es compten comptes i no partides: cada compte, un cop per conjunt.

L'agent ho fa servir per completar el que no sap del rival: dels conjunts coneguts de l'espècie,
el més freqüent que encaixa amb el que ja ha ensenyat (probable). Al banc de proves s'exclou
l'equip contra què es juga (exclou): si no, l'agent sabria exactament què porta.
El fitxer només té recomptes per espècie: cap nom de jugador.
"""

from __future__ import annotations

import collections
import gzip
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

from agent import dex
from agent.dex import to_id
from vgc import suposar

ARREL = Path(__file__).resolve().parent.parent
REPETICIONS = ARREL / "aprenentatge" / "dades" / "replays"
FITXER = Path(__file__).resolve().parent / "dades" / "conjunts.json"
EQUIPS = ARREL / "teams" / "vgc"
FORMATS = ("gen9championsvgc2026regmc", "gen9championsvgc2026regmd")
PES_MC = 6              # tots els fulls de M-C junts compten com 6 equips de M-D, que és el que es juga
CONJUNTS_MAX = 14       # conjunts diferents que es guarden de cada espècie
PER_COMPTE = 20         # partides de cada compte que compten per als moviments vistos i qui es porta
STATS = ("hp", "atk", "def", "spa", "spd", "spe")
_NOMS_EV = {"HP": "hp", "Atk": "atk", "Def": "def", "SpA": "spa", "SpD": "spd", "Spe": "spe"}


# ------------------------------------------------------------------ equips en text
def llegeix_equip(text: str) -> list[dict]:
    """Els conjunts d'un equip en el format de text de Showdown."""
    out = []
    for bloc in re.split(r"\n\s*\n", text.strip()):
        linies = [x.strip() for x in bloc.splitlines() if x.strip()]
        if not linies:
            continue
        cap, _, objecte = linies[0].partition(" @ ")
        cap = re.sub(r"\s*\((M|F)\)\s*$", "", cap).strip()
        sobrenom = re.match(r"(.+) \((.+)\)$", cap)
        c = {"especie": sobrenom.group(2) if sobrenom else cap, "objecte": to_id(objecte), "habilitat": "",
             "natura": "serious", "punts": {}, "moviments": []}
        for x in linies[1:]:
            if x.startswith("- "):
                c["moviments"].append(to_id(x[2:]))
            elif x.startswith("Ability:"):
                c["habilitat"] = to_id(x[8:])
            elif x.endswith("Nature"):
                c["natura"] = to_id(x[:-6])
            elif x.startswith("EVs:"):
                for part in x[4:].split("/"):
                    n, nom = part.split()
                    c["punts"][_NOMS_EV[nom]] = int(n)
        out.append(c)
    return out


def punts_suposats(natura: str, especie: str) -> dict:
    """Repartiment habitual segons la naturalesa, quan no se sap (a Champions, 66 punts en total i
    32 com a màxim en una estadística)."""
    e = dex.species(especie)
    base = e["baseStats"] if e else {"atk": 1, "spa": 0}
    puja, baixa = dex.NATURES.get(natura, ("", ""))
    atac = puja if puja in ("atk", "spa") else {"atk": "spa", "spa": "atk"}.get(
        baixa, "atk" if base["atk"] >= base["spa"] else "spa")
    if puja == "spe":
        return {atac: 32, "spe": 32, "hp": 2}
    if puja in ("atk", "spa"):
        return {atac: 32, "hp": 32, "def": 2} if baixa == "spe" else {atac: 32, "hp": 20, "spe": 14}
    if puja == "def":
        return {"hp": 32, "def": 20, "spd": 14}
    if puja == "spd":
        return {"hp": 32, "spd": 20, "def": 14}
    return {"hp": 32, "def": 17, "spd": 17}


# ------------------------------------------------------------------ de les repeticions
def _clau(c: dict) -> tuple:
    return c["objecte"], c["habilitat"], tuple(sorted(c["moviments"])), c["natura"]


def construeix() -> dict:
    """Compta conjunts, moviments vistos i qui es porta i qui surt primer, a totes les repeticions."""
    from vgc.lector import llegeix_log

    conj = collections.defaultdict(collections.Counter)
    vist = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    previa = collections.defaultdict(lambda: [0, 0, 0])      # espècie: [vegades a la vista prèvia, portat, primer]
    noms: dict[str, str] = {}
    comptes: collections.Counter = collections.Counter()
    ja: set = set()
    partides = fulls = 0
    for f in FORMATS:
        path = REPETICIONS / f"{f}.jsonl.gz"
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for linia in fh:
                b = llegeix_log(json.loads(linia)["log"])
                partides += 1
                for c in b.costats.values():
                    fulls += bool(c.full)
                    for sid, s in c.full.items():
                        noms.setdefault(sid, s["especie"])
                        if (c.nom, sid, _clau(s)) not in ja:
                            ja.add((c.nom, sid, _clau(s)))
                            conj[sid][_clau(s)] += 1
                    comptes[c.nom] += 1
                    if comptes[c.nom] > PER_COMPTE:
                        continue
                    if len(c.mons) == c.mida and len(c.primers) == 2:
                        portats = {to_id(m.previa or m.especie) for m in c.mons}
                        primers = {to_id(m.previa or m.especie) for m in c.primers}
                        for e in c.previa:
                            sid = to_id(e.rstrip("-*"))
                            previa[sid][0] += 1
                            previa[sid][1] += sid in portats
                            previa[sid][2] += sid in primers
                    for m in c.mons:
                        sid = to_id((m.previa or m.especie).split("-Mega")[0].rstrip("-*"))
                        noms.setdefault(sid, (m.previa or m.especie).split("-Mega")[0].rstrip("-*"))
                        v = vist[sid]
                        v["n"][""] += 1
                        v["moviments"].update(m.moviments)
                        if m.objecte:
                            v["objectes"][to_id(m.objecte)] += 1
                        if m.habilitat and not m.mega:
                            v["habilitats"][to_id(m.habilitat)] += 1
    out = {"_nota": "Recomptes de repeticions públiques de VGC (python -m vgc.conjunts). Sense noms de jugadors.",
           "partides": partides, "fulls": fulls, "comptes": len(comptes), "especies": {}}
    for sid in sorted(set(conj) | set(vist)):
        e = {"nom": noms[sid], "n": sum(conj[sid].values()),
             "conjunts": [[n, *map(lambda x: list(x) if isinstance(x, tuple) else x, k)]
                          for k, n in conj[sid].most_common(CONJUNTS_MAX)]}
        v = vist[sid]
        if v["n"][""]:
            n = v["n"][""]
            e["vist"] = {"n": n, "moviments": {k: round(x / n, 3) for k, x in v["moviments"].most_common(10)},
                         "objectes": dict(v["objectes"].most_common(4)),
                         "habilitats": dict(v["habilitats"].most_common(3))}
        if previa[sid][0] >= 20:
            e["portat"], e["primer"] = (round(previa[sid][i] / previa[sid][0], 3) for i in (1, 2))
        out["especies"][sid] = e
    return out


# ------------------------------------------------------------------ consulta
def _base(especie: str) -> str:
    """Id de l'espècie sense la mega ('Charizard-Mega-Y' → 'charizard')."""
    return to_id(re.split(r"-Mega\b", especie)[0])


class Conjunts:
    """Els conjunts coneguts de cada espècie, sense els equips de M-D exclosos."""

    def __init__(self, exclou: tuple = ()):
        dades = json.loads(FITXER.read_text(encoding="utf-8")) if FITXER.exists() else {"especies": {}}
        self.especies = dades["especies"]
        self._md: dict[str, list] = {}
        for path in sorted(EQUIPS.glob("*.txt")):
            if path.stem in exclou:
                continue
            for c in llegeix_equip(path.read_text(encoding="utf-8")):
                self._md.setdefault(to_id(c["especie"]), []).append(c)
        self._memoria: dict = {}

    def taxes(self, especie: str) -> tuple[float, float]:
        """(quantes vegades es porta, quantes surt primer) quan és a l'equip. Sense dades, a l'atzar."""
        e = self.especies.get(_base(especie), {})
        return e.get("portat", 4 / 6), e.get("primer", 2 / 6)

    def tots(self, especie: str) -> list[tuple[float, dict]]:
        """[(pes, conjunt)] de l'espècie, de més a menys freqüent."""
        sid = _base(especie)
        if sid in self._memoria:
            return self._memoria[sid]
        out: dict = {}
        md = self._md.get(sid, [])
        for c in md:
            k = _clau(c)
            out[k] = (out.get(k, (0,))[0] + 1, c)
        entrada = self.especies.get(sid) or {}
        if not entrada.get("conjunts") and not md:     # formes iguals amb un altre nom (Sinistcha-Masterpiece)
            e = dex.species(especie.split("-Mega")[0]) or {}
            base = dex.species(e.get("baseSpecies") or "")
            if base and base is not e and (base["types"], base["baseStats"]) == (e["types"], e["baseStats"]):
                self._memoria[sid] = self.tots(base["name"])
                return self._memoria[sid]
        for n, objecte, habilitat, moviments, natura in entrada.get("conjunts", []):
            c = {"especie": especie.split("-Mega")[0], "objecte": objecte, "habilitat": habilitat,
                 "moviments": list(moviments), "natura": natura, "punts": {}}
            k = _clau(c)
            out[k] = (out.get(k, (0,))[0] + PES_MC * n / entrada["n"], out[k][1] if k in out else c)
        punts = {c["natura"]: c["punts"] for c in md if c["punts"]}
        for _, c in out.values():
            if not c["punts"]:
                c["punts"] = punts.get(c["natura"]) or punts_suposats(c["natura"], c["especie"])
        res = sorted(((float(n), c) for n, c in out.values()), key=lambda x: -x[0]) or [(1.0, self._de_vist(especie))]
        self._memoria[sid] = res
        return res

    def _de_vist(self, especie: str) -> dict:
        """Conjunt d'una espècie sense cap full: el que s'ha vist que fa i, per als moviments que falten,
        els que solen portar les altres que els poden aprendre (vgc/suposar.py)."""
        nom = especie.split("-Mega")[0]
        e, v = dex.species(nom) or {}, self.especies.get(_base(especie), {}).get("vist", {})
        habilitats = v.get("habilitats") or {to_id(a): 1 for a in (e.get("abilities") or [""])[:1]}
        base = e.get("baseStats") or {"atk": 1, "spa": 0, "spe": 0}
        fisic = base["atk"] >= base["spa"]
        natura = ("jolly" if fisic else "timid") if base["spe"] >= 90 else ("adamant" if fisic else "modest")
        return {"especie": nom, "objecte": next(iter(v.get("objectes", {})), "") or suposar.megapedra(nom) or "sitrusberry",
                "habilitat": next(iter(habilitats)), "natura": natura,
                "moviments": suposar.moviments(nom, [m for m in v.get("moviments", {}) if dex.move(m)][:4]),
                "punts": punts_suposats(natura, nom)}

    def compatibles(self, especie: str, moviments=(), objecte: str = "", habilitat: str = "",
                    full: dict | None = None, n: int = 1) -> list[tuple[float, dict]]:
        """Els n conjunts més probables que encaixen amb el que s'ha vist: [(probabilitat, conjunt)].

        Si cap no hi encaixa del tot, el més semblant, amb el que s'ha vist posat a sobre. Amb el
        full d'equip obert, el conjunt és aquell; només se'n suposen els punts."""
        objecte, habilitat = to_id(objecte), to_id(habilitat)
        coneguts = self.tots(especie)
        if full:
            punts = next((c["punts"] for _, c in coneguts if c["natura"] == full["natura"]), None) \
                or punts_suposats(full["natura"], especie)
            return [(1.0, {**full, "punts": punts})]
        visibles = [m for m in moviments if dex.move(m)]

        def encaix(c):
            return (3 * (not objecte or c["objecte"] == objecte) + sum(m in c["moviments"] for m in visibles)
                    + (not habilitat or c["habilitat"] == habilitat))
        millor = max(encaix(c) for _, c in coneguts)
        tria = [(w, c) for w, c in coneguts if encaix(c) == millor][:n]
        total = sum(w for w, _ in tria)
        out = []
        for w, c in tria:
            c = dict(c, moviments=list(c["moviments"]))
            falten = [m for m in visibles if m not in c["moviments"]]
            if falten:                       # els vistos hi són segur; se'n treuen els que no s'han vist
                c["moviments"] = (visibles + [m for m in c["moviments"] if m not in visibles])[:4]
            if objecte:
                c["objecte"] = objecte
            if habilitat:
                c["habilitat"] = habilitat
            out.append((w / total, c))
        return out

    def probable(self, especie: str, **vist) -> dict:
        return self.compatibles(especie, **vist)[0][1]


@lru_cache(maxsize=40)
def conjunts(exclou: tuple = ()) -> Conjunts:
    return Conjunts(exclou)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    d = construeix()
    FITXER.parent.mkdir(exist_ok=True)
    FITXER.write_text("{\n" + ",\n".join(
        f" {json.dumps(k)}: " + (json.dumps(v, ensure_ascii=False) if k != "especies" else
                                 "{\n" + ",\n".join(f"  {json.dumps(s)}: {json.dumps(e, ensure_ascii=False)}"
                                                    for s, e in v.items()) + "\n }")
        for k, v in d.items()) + "\n}\n", encoding="utf-8", newline="\n")
    amb = sum(1 for e in d["especies"].values() if e["n"])
    print(f"{d['partides']} partides de {d['comptes']} comptes, {d['fulls']} fulls oberts, {len(d['especies'])} espècies ({amb} amb algun "
          f"conjunt sencer) → {FITXER.relative_to(ARREL)} ({FITXER.stat().st_size // 1024} kB)")
