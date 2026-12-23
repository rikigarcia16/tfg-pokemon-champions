"""Model de probabilitat de guanyar (XGBoost) i comparació amb referències.

    python -m aprenentatge.entrenar_victoria            # tot: referències, XGBoost i experiments
    python -m aprenentatge.entrenar_victoria --rapid    # sense cerca d'hiperparàmetres ni bootstrap

Necessita aprenentatge/dades/dataset/ (python -m aprenentatge.construir_dataset).

Què fa:
  1. Referències: sempre 50%; la "regla" (regressió logística amb diferència de vius i de PS);
     regressió logística amb totes les característiques.
  2. XGBoost amb una cerca petita de profunditat triada per log-loss de VALIDACIÓ (M-C recent)
     i aturada anticipada. La PROVA (M-D) només es mira al final.
  3. Intervals de confiança del 95% per bootstrap per PARTIDES (no per torns: els torns d'una
     partida no són independents), també de la diferència XGBoost - regla.
  4. Experiment dels bots: entrenar amb tot, sense partides amb bot, amb una mostra de tot de
     la mateixa mida que "sense bots" (per separar l'efecte de la mida del de l'origen) i amb
     un límit de partides per compte. S'avalua a prova amb i sense bots.
  5. Experiment del rànquing: quant afegeix saber l'Elo dels jugadors (informació d'abans
     de la partida, que l'agent no té).
Escriu results/model_victoria/ (resultats.json, resultats.md, figures) i
aprenentatge/models/victoria_xgb.json (+ columnes.json).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aprenentatge.caracteristiques import views

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "aprenentatge" / "dades" / "dataset"
RESULTS = ROOT / "results" / "model_victoria"
MODELS = ROOT / "aprenentatge" / "models"
SEED = 2026
PHASES = [("torn 1", 1, 1), ("torns 2-4", 2, 4), ("torns 5-8", 5, 8), ("torn 9+", 9, 10**6)]
RULE_COLS = ["dif_vius", "dif_ps_total"]
ACCOUNT_CAP = 50


# ------------------------------------------------------------------ mètriques
def ece(y, p, bins=10):
    """Error de calibratge esperat: diferència mitjana entre probabilitat i freqüència real."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    total = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            total += m.mean() * abs(p[m].mean() - y[m].mean())
    return total


def metrics(y, p) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {"auc": roc_auc_score(y, p), "log_loss": log_loss(y, p, labels=[0, 1]),
            "brier": brier_score_loss(y, p), "ece": ece(y, p), "n": int(len(y))}


def bootstrap(y, preds: dict, games: np.ndarray, reps: int, ref: str | None, rng) -> dict:
    """IC 95% per partides. Si ref, també de la diferència de cada model amb la referència."""
    uniq, inv = np.unique(games, return_inverse=True)
    groups = [np.flatnonzero(inv == g) for g in range(len(uniq))]
    samples = {k: {"auc": [], "log_loss": [], "brier": []} for k in preds}
    diffs = {k: {"auc": [], "log_loss": [], "brier": []} for k in preds if ref and k != ref}
    for _ in range(reps):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[i] for i in pick])
        yy = y[idx]
        cur = {}
        for k, p in preds.items():
            pp = np.clip(p[idx], 1e-6, 1 - 1e-6)
            cur[k] = {"auc": roc_auc_score(yy, pp), "log_loss": log_loss(yy, pp, labels=[0, 1]),
                      "brier": brier_score_loss(yy, pp)}
            for m in cur[k]:
                samples[k][m].append(cur[k][m])
        for k in diffs:
            for m in diffs[k]:
                diffs[k][m].append(cur[k][m] - cur[ref][m])
    ci = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
    out = {k: {m: ci(v) for m, v in s.items()} for k, s in samples.items()}
    out["diferencies_amb_" + (ref or "")] = {k: {m: ci(v) for m, v in s.items()} for k, s in diffs.items()}
    return out


# ------------------------------------------------------------------ models simètrics
def sym_predict(predict, x1, x2):
    return (predict(x1) + 1 - predict(x2)) / 2


def augmented(x1, x2, y):
    return pd.concat([x1, x2], ignore_index=True), np.concatenate([y, 1 - y])


def fit_logistic(x1, x2, y, cols=None):
    X, Y = augmented(x1 if cols is None else x1[cols], x2 if cols is None else x2[cols], y)
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=1.0))
    model.fit(X, Y)
    sel = (lambda d: d) if cols is None else (lambda d: d[cols])
    return lambda d: model.predict_proba(sel(d))[:, 1]


# Restriccions monòtones: més vida, més Pokémon vius, modificadors positius o pantalles PROPIS
# mai no poden baixar la probabilitat de guanyar, i els del rival mai no la poden pujar (al
# revés per als estats alterats i les trampes d'entrada). Amb la mateixa precisió (AUC de
# prova 0,787 contra 0,786), fa que comparar dos estats que només es diferencien en la vida
# doni sempre el resultat esperat, que és el que necessita el simulador per triar opcions:
# sense restriccions, l'agent amb el model guanyava el 7% contra l'agent heurístic; amb
# restriccions, el 38% (100 combats cadascun, notes/2026-12-16_valor_opcions.txt).
MONOTONE_UP = ("vius", "ps_total", "actiu_ps", "banc_ps", "banc_vius", "boost_atk", "boost_def",
               "boost_spa", "boost_spd", "substitute", "reflect", "lightscreen", "auroraveil", "tailwind")
MONOTONE_DOWN = ("amb_estat", "stealthrock", "spikes", "toxicspikes", "stickyweb", "leechseed",
                 "partiallytrapped")


def monotone(cols) -> tuple:
    c = {}
    for f in MONOTONE_UP:
        c[f"jo_{f}"], c[f"riv_{f}"] = 1, -1
    for f in MONOTONE_DOWN:
        c[f"jo_{f}"], c[f"riv_{f}"] = -1, 1
    for f in ("vius", "ps_total", "actiu_ps", "banc_ps"):
        c[f"dif_{f}"] = 1
    c["dif_amb_estat"] = -1
    return tuple(c.get(k, 0) for k in cols)


def fit_xgb(x1, x2, y, v1=None, v2=None, vy=None, depth=6, verbose=False, weight=None, **kw):
    """v1, v2, vy: les files amb què es decideix quants arbres (sense, els que digui n_estimators).
    weight: pes de cada fila; kw: altres paràmetres de XGBoost (experiments_victoria.py)."""
    X, Y = augmented(x1, x2, y)
    stop = {} if v1 is None else {"early_stopping_rounds": 100}
    model = xgb.XGBClassifier(**{**dict(
        monotone_constraints=monotone(list(X.columns)),
        n_estimators=3000, learning_rate=0.05, max_depth=depth, min_child_weight=10,
        subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0, tree_method="hist",
        objective="binary:logistic", eval_metric="logloss", random_state=SEED, n_jobs=-1), **stop, **kw})
    model.fit(X, Y, sample_weight=None if weight is None else np.concatenate([weight, weight]),
              eval_set=None if v1 is None else [augmented(v1, v2, vy)], verbose=verbose)
    return model, (lambda d: model.predict_proba(d)[:, 1])


# ------------------------------------------------------------------ dades
def load():
    t = pd.read_parquet(DATASET / "torns.parquet")
    g = pd.read_parquet(DATASET / "partides.parquet")
    t = t[t["apte"]].reset_index(drop=True)
    acc = g.set_index("id")[["jugador_p1", "jugador_p2", "inici"]]
    t = t.join(acc, on="id", rsuffix="_partida")
    return t, g[g["apte"]]


def capped_games(g: pd.DataFrame, cap: int) -> set:
    """Partides d'entrenament de manera que cap compte en tingui més de 'cap' (per ordre de data)."""
    count, keep = {}, set()
    for row in g.sort_values("inici").itertuples():
        a, b = row.jugador_p1, row.jugador_p2
        if count.get(a, 0) < cap and count.get(b, 0) < cap:
            keep.add(row.id)
            count[a] = count.get(a, 0) + 1
            count[b] = count.get(b, 0) + 1
    return keep


def phase_metrics(t, y, preds):
    out = {}
    for name, lo, hi in PHASES:
        m = ((t["torn"] >= lo) & (t["torn"] <= hi)).to_numpy()
        out[name] = {k: metrics(y[m], p[m]) for k, p in preds.items()}
    return out


# ------------------------------------------------------------------ figures
def figures(y, preds, t, outdir: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = {"regla": "Regla (vius i PS)", "logistica": "Regressió logística", "xgboost": "XGBoost"}
    colors = {"regla": "#8a8a8a", "logistica": "#e0a325", "xgboost": "#257de0"}

    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], ls="--", color="#bbbbbb", lw=1)
    edges = np.linspace(0, 1, 11)
    for k in ("regla", "xgboost"):
        p = preds[k]
        idx = np.clip(np.digitize(p, edges) - 1, 0, 9)
        xs = [p[idx == b].mean() for b in range(10) if (idx == b).sum() >= 30]
        ys = [y[idx == b].mean() for b in range(10) if (idx == b).sum() >= 30]
        ax.plot(xs, ys, marker="o", color=colors[k], label=names[k])
    ax.set_xlabel("Probabilitat predita que guanyi p1")
    ax.set_ylabel("Freqüència real de victòries de p1")
    ax.set_title("Calibratge a prova (Reg M-D)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(outdir / "calibracio.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    labels = [p[0] for p in PHASES]
    w = 0.26
    for i, k in enumerate(("regla", "logistica", "xgboost")):
        vals = []
        for _, lo, hi in PHASES:
            m = ((t["torn"] >= lo) & (t["torn"] <= hi)).to_numpy()
            vals.append(roc_auc_score(y[m], preds[k][m]) if len(np.unique(y[m])) > 1 else np.nan)
        ax.bar(np.arange(len(labels)) + (i - 1) * w, vals, w, label=names[k], color=colors[k])
    ax.axhline(0.5, color="#bbbbbb", lw=1, ls="--")
    ax.set_xticks(np.arange(len(labels)), labels)
    ax.set_ylim(0.45, 0.9)
    ax.set_ylabel("AUC")
    ax.set_title("Capacitat de predir el guanyador segons el moment de la partida (prova, M-D)")
    ax.title.set_fontsize(10)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper left")
    fig.tight_layout()
    fig.savefig(outdir / "auc_per_fase.png", dpi=160)
    plt.close(fig)


# ------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser(description="Model de probabilitat de guanyar")
    ap.add_argument("--rapid", action="store_true", help="sense cerca, bootstrap curt")
    ap.add_argument("--bootstrap", type=int, default=1000)
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)
    t0 = time.time()

    t, g = load()
    x1, x2 = views(t)
    y = t["guanya_p1"].to_numpy().astype(int)
    part = t["particio"].to_numpy()
    tr, va, te = part == "entrenament", part == "validacio", part == "prova"
    print(f"Torns: entrenament {tr.sum()}, validació {va.sum()}, prova {te.sum()}  ({x1.shape[1]} característiques)")

    def S(mask):
        return x1[mask], x2[mask], y[mask]

    # 1. Referències
    preds_va, preds_te, fitted = {}, {}, {}
    preds_va["constant"] = np.full(va.sum(), 0.5)
    preds_te["constant"] = np.full(te.sum(), 0.5)
    for name, cols in (("regla", RULE_COLS), ("logistica", None)):
        f = fit_logistic(*S(tr), cols=cols)
        fitted[name] = f
        preds_va[name] = sym_predict(f, x1[va], x2[va])
        preds_te[name] = sym_predict(f, x1[te], x2[te])
        print(f"  {name}: validació AUC {roc_auc_score(y[va], preds_va[name]):.4f}  ({time.time() - t0:.0f} s)")

    # 2. XGBoost amb cerca de profunditat per validació
    search = {}
    depths = [6] if args.rapid else [4, 6, 8]
    best = None
    for d in depths:
        model, f = fit_xgb(*S(tr), *S(va), depth=d)
        pv = sym_predict(f, x1[va], x2[va])
        search[d] = {"log_loss_validacio": log_loss(y[va], pv), "auc_validacio": roc_auc_score(y[va], pv),
                     "arbres": int(model.best_iteration) + 1}
        print(f"  xgboost profunditat {d}: {search[d]}  ({time.time() - t0:.0f} s)")
        if best is None or search[d]["log_loss_validacio"] < search[best[0]]["log_loss_validacio"]:
            best = (d, model, f, pv)
    depth, model, f_xgb, pv = best
    preds_va["xgboost"] = pv
    preds_te["xgboost"] = sym_predict(f_xgb, x1[te], x2[te])

    results = {
        "generat": time.strftime("%Y-%m-%d %H:%M"),
        "torns": {"entrenament": int(tr.sum()), "validacio": int(va.sum()), "prova": int(te.sum())},
        "partides": {k: int(t.loc[m, "id"].nunique()) for k, m in
                     (("entrenament", tr), ("validacio", va), ("prova", te))},
        "caracteristiques": int(x1.shape[1]),
        "cerca_profunditat": search,
        "profunditat_triada": depth,
        "validacio": {k: metrics(y[va], p) for k, p in preds_va.items()},
        "prova": {k: metrics(y[te], p) for k, p in preds_te.items()},
        "prova_per_fase": phase_metrics(t[te], y[te], preds_te),
    }
    reps = 200 if args.rapid else args.bootstrap
    results["prova_ic95"] = bootstrap(y[te], {k: v for k, v in preds_te.items() if k != "constant"},
                                      t.loc[te, "id"].to_numpy(), reps, "regla", rng)
    print(f"  bootstrap fet ({time.time() - t0:.0f} s)")

    imp = model.get_booster().get_score(importance_type="total_gain")
    total = sum(imp.values())
    results["importancia"] = {k: round(v / total, 4) for k, v in
                              sorted(imp.items(), key=lambda kv: -kv[1])[:20]}

    # 3. Experiment dels bots (mateixa profunditat; prova separada amb i sense bots)
    bot = t["amb_bot"].to_numpy()
    no_bot_tr = tr & ~bot
    n_target = t.loc[no_bot_tr, "id"].nunique()
    tr_games = t.loc[tr, "id"].unique()
    sample_games = set(rng.choice(tr_games, size=n_target, replace=False))
    cap = capped_games(g[g["particio"] == "entrenament"], ACCOUNT_CAP)
    variants = {
        "tot": tr,
        "sense_bots": no_bot_tr,
        "mostra_mateixa_mida": tr & t["id"].isin(sample_games).to_numpy(),
        f"limit_{ACCOUNT_CAP}_per_compte": tr & t["id"].isin(cap).to_numpy(),
    }
    subsets = {"prova": te, "prova_sense_bots": te & ~bot, "prova_amb_bots": te & bot}
    bots = {"partides_entrenament": {}, "resultats": {}}
    for name, mask in variants.items():
        bots["partides_entrenament"][name] = int(t.loc[mask, "id"].nunique())
        if name == "tot":
            f = f_xgb
        else:
            _, f = fit_xgb(*S(mask), *S(va), depth=depth)
        bots["resultats"][name] = {}
        for sname, smask in subsets.items():
            bots["resultats"][name][sname] = metrics(y[smask], sym_predict(f, x1[smask], x2[smask]))
        print(f"  bots/{name}: {bots['partides_entrenament'][name]} partides, prova AUC "
              f"{bots['resultats'][name]['prova']['auc']:.4f}  ({time.time() - t0:.0f} s)")
    bots["partides_prova"] = {k: int(t.loc[m, "id"].nunique()) for k, m in subsets.items()}
    results["experiment_bots"] = bots

    # 4. Experiment del rànquing (informació d'abans de la partida)
    r1, r2 = views(t, with_rating=True)
    has = (t["rating_p1"].notna() & t["rating_p2"].notna()).to_numpy()
    _, fr = fit_xgb(r1[tr], r2[tr], y[tr], r1[va], r2[va], y[va], depth=depth)
    m = te & has
    results["experiment_rating"] = {
        "torns_prova_amb_rating": int(m.sum()),
        "sense_rating": metrics(y[m], sym_predict(f_xgb, x1[m], x2[m])),
        "amb_rating": metrics(y[m], sym_predict(fr, r1[m], r2[m])),
        "nomes_torn_1_amb_rating": metrics(y[m & (t["torn"] == 1).to_numpy()],
                                           sym_predict(fr, r1[m & (t["torn"] == 1).to_numpy()],
                                                       r2[m & (t["torn"] == 1).to_numpy()])),
    }
    print(f"  rating fet ({time.time() - t0:.0f} s)")

    # 5. Desar
    RESULTS.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    model.save_model(MODELS / "victoria_xgb.json")
    (MODELS / "columnes.json").write_text(json.dumps(list(x1.columns), indent=1), encoding="utf-8")
    figures(y[te], preds_te, t[te], RESULTS)
    (RESULTS / "resultats.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=float),
                                            encoding="utf-8")
    write_markdown(results)
    print(f"Fet en {time.time() - t0:.0f} s. Resultats a {RESULTS.relative_to(ROOT)}")


def write_markdown(r: dict):
    names = {"constant": "Sempre 50%", "regla": "Regla (dif. de vius i PS)",
             "logistica": "Regressió logística (totes)", "xgboost": "XGBoost"}
    ic = r["prova_ic95"]
    L = ["# Model de probabilitat de guanyar", "",
         f"Generat {r['generat']} amb `python -m aprenentatge.entrenar_victoria`.", "",
         f"Partides: entrenament {r['partides']['entrenament']} (M-B i M-C fins al 29-11), "
         f"validació {r['partides']['validacio']} (M-C recent), prova {r['partides']['prova']} (M-D). "
         f"{r['caracteristiques']} característiques; XGBoost de profunditat {r['profunditat_triada']} "
         f"triada per log-loss de validació.", "",
         "## Prova (Reg M-D), per torns", "",
         "| Model | AUC (IC 95%) | Log-loss (IC 95%) | Brier | ECE |", "|---|---|---|---|---|"]
    for k, m in r["prova"].items():
        a = f"{m['auc']:.3f}" + (f" ({ic[k]['auc'][0]:.3f}–{ic[k]['auc'][1]:.3f})" if k in ic else "")
        ll = f"{m['log_loss']:.3f}" + (f" ({ic[k]['log_loss'][0]:.3f}–{ic[k]['log_loss'][1]:.3f})" if k in ic else "")
        L.append(f"| {names[k]} | {a} | {ll} | {m['brier']:.3f} | {m['ece']:.3f} |")
    d = ic.get("diferencies_amb_regla", {})
    if "xgboost" in d:
        L += ["", f"Diferència XGBoost − regla a prova: AUC {d['xgboost']['auc'][0]:+.3f} a "
                  f"{d['xgboost']['auc'][1]:+.3f}; log-loss {d['xgboost']['log_loss'][0]:+.3f} a "
                  f"{d['xgboost']['log_loss'][1]:+.3f} (IC 95% per bootstrap de partides)."]
    L += ["", "## Validació (M-C recent)", "", "| Model | AUC | Log-loss | Brier | ECE |", "|---|---|---|---|---|"]
    for k, m in r["validacio"].items():
        L.append(f"| {names[k]} | {m['auc']:.3f} | {m['log_loss']:.3f} | {m['brier']:.3f} | {m['ece']:.3f} |")
    L += ["", "## AUC a prova segons el moment de la partida", "",
          "| Fase | Torns | Regla | Logística | XGBoost |", "|---|---|---|---|---|"]
    for ph, mm in r["prova_per_fase"].items():
        L.append(f"| {ph} | {mm['xgboost']['n']} | {mm['regla']['auc']:.3f} | "
                 f"{mm['logistica']['auc']:.3f} | {mm['xgboost']['auc']:.3f} |")
    b = r["experiment_bots"]
    L += ["", "## Experiment dels bots (XGBoost, AUC / log-loss)", "",
          f"Partides de prova: totes {b['partides_prova']['prova']}, sense bots "
          f"{b['partides_prova']['prova_sense_bots']}, amb bots {b['partides_prova']['prova_amb_bots']}.", "",
          "| Entrenat amb | Partides | Prova | Prova sense bots | Prova amb bots |", "|---|---|---|---|---|"]
    for k, res in b["resultats"].items():
        cells = " | ".join(f"{res[s]['auc']:.3f} / {res[s]['log_loss']:.3f}"
                           for s in ("prova", "prova_sense_bots", "prova_amb_bots"))
        L.append(f"| {k.replace('_', ' ')} | {b['partides_entrenament'][k]} | {cells} |")
    rr = r["experiment_rating"]
    L += ["", "## Experiment del rànquing", "",
          f"Torns de prova amb rànquing dels dos jugadors: {rr['torns_prova_amb_rating']}. "
          f"AUC sense rànquing {rr['sense_rating']['auc']:.3f}, amb rànquing {rr['amb_rating']['auc']:.3f}; "
          f"només al torn 1 (abans de cap acció) {rr['nomes_torn_1_amb_rating']['auc']:.3f}.",
          "", "## Característiques més importants (guany total)", ""]
    for k, v in list(r["importancia"].items())[:12]:
        L.append(f"- `{k}`: {v:.1%}")
    L += ["", "![Calibratge](calibracio.png)", "", "![AUC per fase](auc_per_fase.png)", ""]
    (RESULTS / "resultats.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
