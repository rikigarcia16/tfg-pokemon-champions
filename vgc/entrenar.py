"""Entrena el model de victòria de dobles: la probabilitat de guanyar en cada situació.

    python -m vgc.entrenar --dades      # refà el dataset: repeticions i partides de l'agent contra ell mateix
    python -m vgc.entrenar              # entrena, mesura i desa el model

De cada torn, dues situacions: la que veu cada jugador. Tots dos veuen el mateix menys una cosa: cadascú
sap quins Pokémon porta al seu banc, encara que no hagin sortit, i els del rival no. És el que sap
l'agent quan juga.

Les repeticions es reparteixen per data: el 70% més antic per entrenar, el 15% següent per decidir
quants arbres, i el 15% més nou per mesurar. A l'entrenament s'hi afegeixen partides de l'agent contra ell
mateix (vgc/autojoc.py), que pesen menys. El model també es mesura amb partides d'aquestes, d'equips que no
ha vist mai. Es compara amb una regla que només compta els Pokémon i la vida que queden.
Dataset i model es queden a l'ordinador (aprenentatge/dades i aprenentatge/models, fora de git).
"""

from __future__ import annotations

import argparse
import gzip
import json
import multiprocessing as mp
import sys
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from vgc.caracteristiques import NOMS, monotones, parells
from vgc.conjunts import FORMATS, REPETICIONS, conjunts
from vgc.lector import llegeix_log
from vgc.situacio import foto, que_porta

ARREL = Path(__file__).resolve().parent.parent
DADES = ARREL / "aprenentatge" / "dades" / "vgc"
MODEL = ARREL / "aprenentatge" / "models" / "vgc_victoria.json"
PROVA = MODEL.with_name("vgc_victoria_prova.json")      # sense les partides més noves: per comprovar l'informe amb elles
RESULTATS = ARREL / "results" / "vgc"
LLAVOR = 2026
TALLS = (0.70, 0.85)
AUTOJOC = ("entrena", "entrena_fi")                    # autojoc_<nom>.jsonl.gz que s'afegeixen a l'entrenament...
AUTOJOC_PROVA = "prova"                                 # ...i les d'equips que no hi surten, per mesurar
PES_AUTOJOC = 0.2                                       # el que pesa una situació d'autojoc al costat d'una de les repeticions


# ------------------------------------------------------------------ dades
def mirada(f: dict, clau: str, falten: list[str]) -> dict:
    """La foto pública tal com la veu un jugador: al seu banc hi ha els que porta, encara que no hagin sortit
    (falten: vgc/situacio.py: que_porta)."""
    falten = list(falten)
    banc = [[falten.pop(0), 1.0, ""] if not x[0] and falten else x for x in f[clau]["banc"]]
    return {**f, clau: {**f[clau], "banc": banc}}


def _files(torns: list[tuple[int, dict]], guanya_p1: bool) -> dict:
    """Els números de cada situació, vista per p1 i per p2 (x1, x2)."""
    xs = [parells(f) for _, f in torns]
    return {"x1": np.stack([a for a, _ in xs]), "x2": np.stack([b for _, b in xs]), "torn": np.array([t for t, _ in torns]), "guanya_p1": guanya_p1}


def _partida(linia: str):
    """Una repetició: dues files per torn, la situació que veia cada jugador."""
    d = json.loads(linia)
    portats = {k: que_porta(c, conjunts()) for k, c in llegeix_log(d["log"]).costats.items()}
    torns = []

    def torn(b):
        f = foto(b)
        for k, c in b.costats.items():
            vistos = {m.nom for m in c.mons}
            torns.append((b.torn, mirada(f, k, [e for e, n in portats[k] if n not in vistos])))
    b = llegeix_log(d["log"], en_torn=torn)
    if b.guanyador is None or not torns:
        return None
    return {**_files(torns, b.guanyador == "p1"), "data": b.data or d.get("uploadtime", 0), "final": b.final,
            "ranquing": [c.ranquing or 0 for c in b.costats.values()], "jugadors": [c.nom for c in b.costats.values()]}


def _partida_autojoc(linia: str) -> dict:
    """Una partida de l'autojoc: les situacions ja hi són tal com les veia qui decidia."""
    d = json.loads(linia)
    return {**_files([(f["torn"], f) for k in ("p1", "p2") for f in d[k]], d["guanya"] == "p1"), "equips": [int(x[3:]) for x in d["equips"]]}


def _llegeix(path: Path) -> list[str]:
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return fh.readlines()


def _desa(path: Path, ps: list[dict], **mes) -> None:
    np.savez_compressed(
        path, x1=np.concatenate([p["x1"] for p in ps]), x2=np.concatenate([p["x2"] for p in ps]), noms=np.array(NOMS),
        y=np.concatenate([np.full(len(p["torn"]), p["guanya_p1"]) for p in ps]).astype(np.int8), torn=np.concatenate([p["torn"] for p in ps]),
        partida=np.concatenate([np.full(len(p["torn"]), i) for i, p in enumerate(ps)]), **mes)
    print(f"{len(ps)} partides, {sum(len(p['torn']) for p in ps)} situacions → {path.relative_to(ARREL)}")


def construeix(processos: int = 12) -> None:
    DADES.mkdir(parents=True, exist_ok=True)
    with mp.Pool(processos) as pool:
        linies = [x for f in FORMATS for x in _llegeix(REPETICIONS / f"{f}.jsonl.gz")]
        ps = [p for p in pool.imap(_partida, linies, chunksize=20) if p is not None]
        ps.sort(key=lambda p: p["data"])
        numero = {n: i for i, n in enumerate(sorted({n for p in ps for n in p["jugadors"]}))}   # sense desar cap nom
        _desa(DADES / "victoria.npz", ps, data=np.array([p["data"] for p in ps]), final=np.array([p["final"] for p in ps]),
              ranquing=np.array([p["ranquing"] for p in ps]), jugadors=np.array([[numero[n] for n in p["jugadors"]] for p in ps]))
        for desti, noms in (("autojoc", AUTOJOC), ("autojoc_prova", (AUTOJOC_PROVA,))):
            linies = [x for n in noms for x in _llegeix(DADES / f"autojoc_{n}.jsonl.gz")]
            if linies:
                ps = list(pool.imap(_partida_autojoc, linies, chunksize=20))
                _desa(DADES / f"{desti}.npz", ps, equips=np.array([p["equips"] for p in ps]))


def carrega(nom: str = "victoria") -> dict | None:
    path = DADES / f"{nom}.npz"
    if nom != "victoria" and not path.exists():
        return None
    d = dict(np.load(path))
    assert list(d["noms"]) == NOMS, "Les característiques han canviat: python -m vgc.entrenar --dades"
    if nom == "victoria":
        d["part"] = np.digitize(d["partida"], [int(len(d["data"]) * t) for t in TALLS])       # 0 entrena, 1 valida, 2 prova
    return d


def tall() -> int:
    """Data de la primera partida que els models de prova no han vist (PROVA; ídem el de vgc/politica.py)."""
    with np.load(DADES / "victoria.npz") as d:
        return int(d["data"][int(len(d["data"]) * TALLS[0])])


# ------------------------------------------------------------------ model
def ajusta(x, y, vx=None, vy=None, pes=None, **kw):
    import xgboost as xgb
    para = {} if vx is None else {"early_stopping_rounds": 80}
    m = xgb.XGBClassifier(**{**dict(
        monotone_constraints=monotones(), n_estimators=2500, learning_rate=0.04, max_depth=5, min_child_weight=60,
        subsample=0.7, colsample_bytree=0.5, reg_lambda=5.0, tree_method="hist", objective="binary:logistic",
        eval_metric="logloss", random_state=LLAVOR, n_jobs=-1), **para, **kw})
    m.fit(x, y, sample_weight=pes, eval_set=None if vx is None else [(vx, vy)], verbose=False)
    return m


def dobla(d: dict, q=None) -> tuple[np.ndarray, np.ndarray]:
    """(x, y) de les files q, amb les dues mirades: guanya p1, i guanya p2."""
    q = slice(None) if q is None else q
    return np.concatenate([d["x1"][q], d["x2"][q]]), np.concatenate([d["y"][q], 1 - d["y"][q]])


def amb_autojoc(x, y, auto: dict | None, pes: float) -> tuple:
    """(x, y, pesos) de les repeticions amb les partides de l'autojoc afegides."""
    if auto is None or not pes:
        return x, y, None
    ax, ay = dobla(auto)
    return np.concatenate([x, ax]), np.concatenate([y, ay]), np.concatenate([np.ones(len(y)), np.full(len(ay), pes)])


def simetric(prob, x1, x2) -> np.ndarray:
    """La mateixa situació vista per cadascun ha de donar probabilitats que sumin 1."""
    return (prob(x1) + 1 - prob(x2)) / 2


@lru_cache(maxsize=4)
def _model(path: str):
    import xgboost as xgb
    b = xgb.Booster()
    b.load_model(path)
    b.set_param({"nthread": 1})
    return b


class Valor:
    """El model de victòria, per jugar: probabilitat que guanyi p1 en cada foto."""

    def __init__(self, path: Path = MODEL):
        if not path.exists():
            raise FileNotFoundError(f"Falta {path.relative_to(ARREL)}: python -m vgc.entrenar --dades; python -m vgc.entrenar")
        self._b = _model(str(path))
        self.exclou: tuple = ()            # equips de teams/vgc que no pot conèixer (al banc de proves)

    def __call__(self, fotos: list[dict]) -> np.ndarray:
        import xgboost as xgb
        out = np.full(len(fotos), 0.5)
        x1, x2, quins = [], [], []
        for i, f in enumerate(fotos):
            g = f["guanya"]
            if g:
                out[i] = {"p1": 1.0, "p2": 0.0}.get(g, 0.5)
                continue
            a, b = parells(f, self.exclou)
            x1.append(a)
            x2.append(b)
            quins.append(i)
        if quins:
            p = self._b.predict(xgb.DMatrix(np.stack(x1 + x2)))
            n = len(quins)
            out[quins] = (p[:n] + 1 - p[n:]) / 2
        return out


def entrena(pes: float = PES_AUTOJOC) -> dict:
    from aprenentatge.entrenar_victoria import bootstrap, metrics
    from sklearn.linear_model import LogisticRegression

    d, auto, auto_prova = carrega(), carrega("autojoc"), carrega("autojoc_prova")
    m = [d["part"] == k for k in (0, 1, 2)]
    xt, yt = dobla(d, m[0])
    t = time.time()
    x, y, w = amb_autojoc(xt, yt, auto, pes)
    model = ajusta(x, y, *dobla(d, m[1]), pes=w)
    prob = lambda x: model.predict_proba(x)[:, 1]
    # La regla simple: Pokémon vius i vida que queden, i res més.
    cols = [NOMS.index(c) for c in ("dif_vius", "dif_ps")]
    simple = LogisticRegression(max_iter=1000).fit(xt[:, cols], yt)
    ps = lambda x: simple.predict_proba(x[:, cols])[:, 1]
    r = {"partides": {n: int(len(set(d["partida"][q]))) for n, q in zip(("entrena", "valida", "prova"), m)},
         "autojoc": {"entrena": len(auto["equips"]) if w is not None else 0, "pes": pes, "prova": len(auto_prova["equips"]) if auto_prova else 0},
         "arbres": int(model.best_iteration + 1), "segons": round(time.time() - t, 1)}

    def mesura(e: dict, q) -> dict:
        y, x1, x2 = e["y"][q], e["x1"][q], e["x2"][q]
        preds = {"model": simetric(prob, x1, x2), "vius i vida": simetric(ps, x1, x2)}
        ic = bootstrap(y, preds, e["partida"][q], 200, "vius i vida", np.random.default_rng(LLAVOR))
        out = {"models": {k: metrics(y, p) for k, p in preds.items()}, "millora": ic.pop("diferencies_amb_vius i vida")["model"], "ic95": ic, "fases": {}}
        for nom, a, b in (("torns 1-2", 1, 2), ("torns 3-5", 3, 5), ("torns 6-9", 6, 9), ("torn 10 o més", 10, 99)):
            z = (e["torn"][q] >= a) & (e["torn"][q] <= b)
            out["fases"][nom] = {"n": int(z.sum()), **{k: round(metrics(y[z], p[z])["auc"], 3) for k, p in preds.items()}}
        return out
    r["repeticions"] = mesura(d, m[2])
    if auto_prova:
        r["autojoc_equips_nous"] = mesura(auto_prova, slice(None))
    # El que es fa servir per jugar s'entrena amb totes les partides i els mateixos arbres.
    x, y, w = amb_autojoc(*dobla(d), auto, pes)
    final = ajusta(x, y, pes=w, n_estimators=int(r["arbres"] * 1.1) + 1)
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    final.get_booster().save_model(MODEL)
    model.get_booster()[:r["arbres"]].save_model(PROVA)
    guany = model.get_booster().get_score(importance_type="total_gain")
    total = sum(guany.values())
    r["importancia"] = {NOMS[int(k[1:])]: round(v / total, 3) for k, v in sorted(guany.items(), key=lambda x: -x[1])[:20]}
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dades", action="store_true", help="refà el dataset")
    ap.add_argument("--pes", type=float, default=PES_AUTOJOC, help="el que pesen les partides de l'autojoc (0: sense)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.dades:
        construeix()
        return
    r = entrena(a.pes)
    RESULTATS.mkdir(parents=True, exist_ok=True)
    (RESULTATS / "victoria.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{r['partides']}, autojoc {r['autojoc']}, {r['arbres']} arbres, {r['segons']} s")
    for quines in ("repeticions", "autojoc_equips_nous"):
        if quines not in r:
            continue
        print(quines)
        for k, v in r[quines]["models"].items():
            ic = r[quines]["ic95"][k]["auc"]
            print(f"  {k:12s} AUC {v['auc']:.3f} [{ic[0]:.3f}, {ic[1]:.3f}]  log-loss {v['log_loss']:.3f}  Brier {v['brier']:.3f}  ECE {v['ece']:.3f}")
        print("  diferència d'AUC amb la regla (IC 95%):", [round(x, 3) for x in r[quines]["millora"]["auc"]])
        print("  AUC per fases:", r[quines]["fases"])
    print("el que més pesa:", r["importancia"])


if __name__ == "__main__":
    main()
