"""Model del que fa un jugador: entre les seves opcions, quina tria.

    python -m aprenentatge.model_accio extreure [--partides 5000] [--processos 10]
    python -m aprenentatge.model_accio entrenar

A cada torn, el simulador dona les opcions d'un jugador (moviments i canvis) i la matriu de
Win% contra les respostes del rival. Per a cada opció es calculen característiques (el seu
valor, el pes a l'equilibri de Nash, el dany i si debilita, la prioritat, si és Protect o
repeteix el moviment, la vida del Pokémon al qual canvia...) i un XGBoost aprèn la
probabilitat que sigui la triada. Les probabilitats d'una decisió es normalitzen perquè
sumin 1 (equivalent a un logit condicional).

Serveix per substituir la suposició actual sobre el rival (75% Nash + 25% a l'atzar) per
el que fan de veritat els jugadors, i per explicar què és probable que faci el rival.

Dades: les decisions de partides d'entrenament (extreure); prova amb les de validació i prova.
Escriu aprenentatge/dades/accio/*.parquet (privat), aprenentatge/models/accio.json i
results/model_accio/ (agregat).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from agent import dex
from agent.estimator import best_damage, damage_fraction
from aprenentatge.precisio import load_model
from aprenentatge.qualitat import load_logs, perspective, turn_states
from aprenentatge.simulador import (HAZARDS, PROTECT, _weather, opponent_mix, option_values,
                                    solve_zero_sum, view)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "aprenentatge" / "dades"
PRIVATE = DATA / "accio"
MODELS = ROOT / "aprenentatge" / "models"
RESULTS = ROOT / "results" / "model_accio"
_MODEL = None

FEATURES = ["valor", "dif_millor", "posicio", "nash", "pitjor", "millor_cas", "mitjana",
            "es_canvi", "es_mega", "es_suposat", "fisic", "especial", "estat", "potencia", "precisio",
            "prioritat", "es_protect", "repeteix", "protect_seguit", "millora", "cura", "pivota",
            "trampa", "dany", "debilita", "eficacia", "canvi_ps", "canvi_dany", "canvi_amenaca",
            "ps_propi", "ps_rival", "vius_propis", "vius_rival", "torn", "opcions", "amenaca"]


def features_from_matrix(b, key: str, actions: list, W: np.ndarray) -> list[dict]:
    """Característiques de cada opció de 'key' (files de W: la seva Win% contra cada resposta)."""
    opp_key = "p2" if key == "p1" else "p1"
    side, opp = b.sides[key], b.sides[opp_key]
    mix = opponent_mix(W, "nash")
    values = W @ mix
    strategy, _ = solve_zero_sum(W)
    order = np.argsort(-values)
    rank = np.empty(len(values), dtype=int)
    rank[order] = np.arange(len(values))
    weather = _weather(b)
    me_v = view(b, key, side.active) if side.active and not side.active.fainted else None
    opp_v = view(b, opp_key, opp.active) if opp.active and not opp.active.fainted else None
    threat = best_damage(opp_v, me_v, weather)[0] if me_v and opp_v else 0.0
    group = {"ps_propi": side.active.hp if side.active else 0.0, "ps_rival": opp.active.hp if opp.active else 0.0,
             "vius_propis": side.alive(), "vius_rival": opp.alive(), "torn": b.turn, "opcions": len(actions),
             "amenaca": min(threat, 2.0)}
    last = side.last_move
    out = []
    for i, a in enumerate(actions):
        f = dict.fromkeys(FEATURES, 0.0)
        f.update(group)
        f.update(valor=values[i], dif_millor=values[i] - values.max(), posicio=rank[i], nash=strategy[i],
                 pitjor=W[i].min(), millor_cas=W[i].max(), mitjana=W[i].mean(),
                 es_canvi=a.kind == "switch", es_mega=a.mega, es_suposat=a.kind == "stab")
        if a.kind == "move":
            mv = dex.move(a.what) or {}
            cat = mv.get("category")
            f.update(fisic=cat == "Physical", especial=cat == "Special", estat=cat == "Status",
                     potencia=mv.get("basePower") or 0,
                     precisio=100 if mv.get("accuracy") is True else (mv.get("accuracy") or 100),
                     prioritat=mv.get("priority") or 0, es_protect=a.what in PROTECT,
                     repeteix=a.what == last, protect_seguit=a.what in PROTECT and last in PROTECT,
                     millora=bool(mv.get("selfBoost") or (cat == "Status" and mv.get("boosts") and mv.get("target") == "self")),
                     cura=bool(mv.get("heal")), pivota=bool(mv.get("selfSwitch")), trampa=a.what in HAZARDS)
            if me_v and opp_v and cat != "Status":
                d = damage_fraction(me_v, opp_v, a.what, weather)
                f.update(dany=min(d, 2.0), debilita=d >= opp_v.hp_frac,
                         eficacia=dex.type_effectiveness(mv["type"], opp_v.types))
        elif a.kind == "switch" and a.target is not None:
            tv = view(b, key, a.target)
            f["canvi_ps"] = a.target.hp
            if opp_v:
                f["canvi_dany"] = min(best_damage(tv, opp_v, weather)[0], 2.0)
                f["canvi_amenaca"] = min(best_damage(opp_v, tv, weather)[0], 2.0)
        out.append({k: float(v) for k, v in f.items()})
    return out


_ACTION_MODEL = None


def load_action_model():
    """Model entrenat (aprenentatge/models/accio.json), carregat una sola vegada per procés."""
    global _ACTION_MODEL
    if _ACTION_MODEL is None:
        import xgboost as xgb
        booster = xgb.Booster()
        booster.load_model(MODELS / "accio.json")
        booster.set_param({"nthread": 1})
        cols = json.loads((MODELS / "accio_columnes.json").read_text(encoding="utf-8"))
        _ACTION_MODEL = (booster, cols)
    return _ACTION_MODEL


def predict_choice(b, key: str, actions: list, W: np.ndarray) -> np.ndarray:
    """Probabilitat que 'key' triï cada una de les seves opcions (W: la seva Win%)."""
    import xgboost as xgb
    booster, cols = load_action_model()
    feats = pd.DataFrame(features_from_matrix(b, key, actions, W))[cols]
    logit = booster.predict(xgb.DMatrix(feats), output_margin=True).astype(np.float64)
    e = np.exp(logit - logit.max())
    return e / e.sum()


def extract_game(gid: str, log: str, model) -> list[dict]:
    final, snaps = turn_states(log)
    rows = []
    for st, row in zip(snaps, final.rows):
        for key in ("p1", "p2"):
            accio = row.get(f"{key}_accio", "")
            if not accio or accio.startswith("cant"):
                continue
            b = perspective(st, key)
            ev = option_values(b, key, model)
            if ev is None or len(ev.actions) < 2:
                continue
            chosen = [a.matches(accio, row.get(f"{key}_mega", 0)) for a in ev.actions]
            if sum(chosen) != 1:
                continue
            for i, f in enumerate(features_from_matrix(b, key, ev.actions, ev.matrix)):
                rows.append({"id": gid, "torn": int(row["torn"]), "costat": key, "opcio": i,
                             "triada": chosen[i], **f})
    return rows


def _init():
    global _MODEL
    _MODEL = load_model()
    _MODEL[0].set_param({"nthread": 1})


def _work(item):
    gid, log = item
    try:
        return extract_game(gid, log, _MODEL), None
    except Exception as exc:  # noqa: BLE001
        return [], f"{gid}: {exc.__class__.__name__}: {exc}"


def extract(n_train: int, n_test: int, workers: int) -> None:
    g = pd.read_parquet(DATA / "dataset" / "partides.parquet")
    g = g[g["apte"]]
    parts = {"entrenament": g[g["particio"] == "entrenament"].sample(n=n_train, random_state=7),
             "prova": g[g["particio"].isin(["validacio", "prova"])].sample(n=n_test, random_state=7)}
    PRIVATE.mkdir(parents=True, exist_ok=True)
    for name, sel in parts.items():
        logs = load_logs(set(sel["id"]))
        items = [(gid, logs[gid]) for gid in sel["id"] if gid in logs]
        t0, rows, errors = time.time(), [], 0
        with ProcessPoolExecutor(max_workers=workers, initializer=_init) as pool:
            for i, (res, err) in enumerate(pool.map(_work, items, chunksize=8), start=1):
                rows.extend(res)
                errors += bool(err)
                if i % 500 == 0:
                    print(f"  {name}: {i}/{len(items)} partides ({time.time() - t0:.0f} s)", flush=True)
        d = pd.DataFrame(rows)
        d.to_parquet(PRIVATE / f"{name}.parquet", index=False)
        print(f"  {name}: {d.groupby(['id', 'torn', 'costat']).ngroups} decisions, {len(d)} opcions, "
              f"{errors} partides amb error, {time.time() - t0:.0f} s", flush=True)


def group_probs(scores: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Normalitza dins de cada decisió (softmax dels logits)."""
    s = pd.Series(scores)
    m = s.groupby(groups).transform("max")
    e = np.exp(s - m)
    return (e / e.groupby(groups).transform("sum")).to_numpy()


def metrics(d: pd.DataFrame, p: np.ndarray) -> dict:
    d = d.assign(p=p)
    chosen = d[d["triada"] == 1]
    top = d.loc[d.groupby("grup")["p"].idxmax()]
    return {"decisions": int(d["grup"].nunique()), "encert_top1": round(float(top["triada"].mean()), 4),
            "log_versemblanca": round(float(-np.log(np.clip(chosen["p"], 1e-6, None)).mean()), 4),
            "p_triada_mitjana": round(float(chosen["p"].mean()), 4)}


def train() -> None:
    import xgboost as xgb
    tr = pd.read_parquet(PRIVATE / "entrenament.parquet")
    te = pd.read_parquet(PRIVATE / "prova.parquet")
    g = pd.read_parquet(DATA / "dataset" / "partides.parquet").set_index("id")
    for d in (tr, te):
        d["grup"] = d["id"] + "|" + d["torn"].astype(str) + "|" + d["costat"]
        d["bot"] = [bool(g.at[i, f"bot_{c}"]) for i, c in zip(d["id"], d["costat"])]
    # Validació per triar el nombre d'arbres: un 10% de les partides d'entrenament.
    ids = tr["id"].unique()
    rng = np.random.default_rng(0)
    val_ids = set(rng.choice(ids, size=len(ids) // 10, replace=False))
    fit, val = tr[~tr["id"].isin(val_ids)], tr[tr["id"].isin(val_ids)]
    clf = xgb.XGBClassifier(n_estimators=2000, learning_rate=0.05, max_depth=6, min_child_weight=5,
                            subsample=0.8, colsample_bytree=0.8, objective="binary:logistic",
                            eval_metric="logloss", early_stopping_rounds=50, n_jobs=os.cpu_count())
    clf.fit(fit[FEATURES], fit["triada"], eval_set=[(val[FEATURES], val["triada"])], verbose=False)
    MODELS.mkdir(parents=True, exist_ok=True)
    clf.save_model(MODELS / "accio.json")
    (MODELS / "accio_columnes.json").write_text(json.dumps(FEATURES), encoding="utf-8")

    # Referència: softmax(valor / T) amb T triada a l'entrenament.
    best_t, best_ll = None, np.inf
    for t in (1, 2, 3, 5, 8, 12, 20, 40):
        ll = metrics(tr, group_probs(tr["valor"].to_numpy() / t, tr["grup"].to_numpy()))["log_versemblanca"]
        if ll < best_ll:
            best_t, best_ll = t, ll

    def evaluate(d):
        grp = d["grup"].to_numpy()
        n = d.groupby("grup")["opcio"].transform("size").to_numpy()
        logit = clf.predict(d[FEATURES], output_margin=True)
        nash = 0.75 * d["nash"].to_numpy() + 0.25 / n
        greedy = group_probs(np.where(d["posicio"] == 0, 50.0, 0.0), grp)
        return {"A l'atzar": metrics(d, 1.0 / n),
                "Millor valor (sempre la millor opció)": metrics(d, 0.97 * greedy + 0.03 / n),
                "75% Nash + 25% a l'atzar (suposit actual)": metrics(d, nash),
                f"Softmax del valor (T={best_t})": metrics(d, group_probs(d["valor"].to_numpy() / best_t, grp)),
                "XGBoost": metrics(d, group_probs(logit, grp))}

    res = {"decisions_entrenament": int(tr["grup"].nunique()), "arbres": int(clf.best_iteration + 1),
           "prova": evaluate(te), "prova_persones": evaluate(te[~te["bot"]]), "prova_bots": evaluate(te[te["bot"]])}
    imp = clf.get_booster().get_score(importance_type="gain")
    tot = sum(imp.values())
    res["importancia"] = {k: round(v / tot, 4) for k, v in sorted(imp.items(), key=lambda kv: -kv[1])[:12]}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    L = ["# Model del que fa un jugador", "",
         f"Generat amb `python -m aprenentatge.model_accio entrenar`. Entrenament: {res['decisions_entrenament']} "
         f"decisions; {res['arbres']} arbres. Prova: partides de validació i prova (no vistes).", ""]
    for name, key in (("Totes les decisions", "prova"), ("Persones", "prova_persones"), ("Bots", "prova_bots")):
        L += [f"## {name}", "", "| Model | Decisions | Encert (opció més probable) | −log p de la triada | p mitjana de la triada |",
              "|---|---|---|---|---|"]
        for m, r in res[key].items():
            L.append(f"| {m} | {r['decisions']} | {r['encert_top1']:.1%} | {r['log_versemblanca']:.3f} | {r['p_triada_mitjana']:.3f} |")
        L.append("")
    L += ["## Característiques més importants (guany)", ""] + [f"- `{k}`: {v:.1%}" for k, v in res["importancia"].items()]
    (RESULTS / "resultats.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Model del que fa un jugador")
    ap.add_argument("pas", choices=["extreure", "entrenar"])
    ap.add_argument("--partides", type=int, default=5000, help="partides d'entrenament per extreure")
    ap.add_argument("--prova", type=int, default=1500, help="partides de validació i prova per extreure")
    ap.add_argument("--processos", type=int, default=max(1, (os.cpu_count() or 2) - 4))
    args = ap.parse_args()
    if args.pas == "extreure":
        extract(args.partides, args.prova, args.processos)
    else:
        train()
