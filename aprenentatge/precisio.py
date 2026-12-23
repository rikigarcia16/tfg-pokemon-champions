"""Precisió de les decisions a l'estil de Lichess, amb el model de probabilitat de guanyar.

Idea (https://lichess.org/page/accuracy): no es puntua si una jugada és "bona", sinó quanta
probabilitat de guanyar es PERD amb cada decisió.

  Win%       probabilitat de guanyar (0-100) a l'inici de cada torn, segons el model XGBoost.
  Precisió   d'un torn, a partir de la Win% abans i després (fórmula i constants del codi de
             Lichess, lila/modules/analyse/AccuracyPercent.scala, inclòs el +1 d'incertesa):
                 si no baixa: 100
                 si no: 103,1668·e^(−0,043544·(abans − després)) − 3,1669 + 1, entre 0 i 100
  De partida la mitjana de (a) la mitjana ponderada per volatilitat (desviació típica de la
             Win% en finestres lliscants, entre 0,5 i 12) i (b) la mitjana harmònica, com fa
             Lichess (gameAccuracy). Mida de finestra: (punts − 1) / 10, entre 2 i 8.

Adaptacions a Pokémon (decisions del TFG, no de Lichess):
  - Els dos jugadors decideixen alhora a cada torn: cada torn té una precisió per a cada un.
  - L'ATZAR: si un jugador perd Win% en un torn en què ha tingut mala sort (crític del rival,
    un atac que li falla, paràlisi total, retrocés, congelació, es pega per confusió), aquell
    torn es marca i es calcula també la precisió SENSE aquests torns.
  - El final: després de l'últim torn la Win% és 100 o 0 si la partida acaba normalment. Si
    acaba per abandonament o temps, l'últim tram no compta (no és una decisió de joc).
  - Mitjana harmònica: les precisions de 0 es compten com a 1 (si no, una sola jugada de 0
    faria 0 tota la partida). La desviació típica és la poblacional. Són tries pròpies: el
    codi d'aquestes dues funcions de Lichess no s'ha pogut comprovar.
  - Classificació d'una pèrdua de Win%: imprecisió ≥ 10, error ≥ 20, errada greu ≥ 30 punts.
    Són el doble que a Lichess (5, 10 i 15 punts: 0,1, 0,2 i 0,3 en la seva escala de −1 a 1;
    lila, Advice.scala), perquè un torn de Pokémon inclou la jugada del rival i l'atzar. L'informe
    compara opcions d'un mateix torn i fa servir els de Lichess (informe.DECISION_LABELS).

Ús com a mòdul: analyse_game(files_dun_combat, model). Avaluació sobre el dataset:
    python -m aprenentatge.precisio
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from aprenentatge.caracteristiques import views

ROOT = Path(__file__).resolve().parent.parent
MODEL_FILE = ROOT / "aprenentatge" / "models" / "victoria_xgb.json"
COLUMNS_FILE = ROOT / "aprenentatge" / "models" / "columnes.json"
DATASET = ROOT / "aprenentatge" / "dades" / "dataset"
RESULTS = ROOT / "results" / "precisio"

THRESHOLDS = ((30, "errada greu"), (20, "error"), (10, "imprecisió"))
LUCK_COLS = ("crits", "fallades", "bloquejat")


# ------------------------------------------------------------------ fórmules
def move_accuracy(before: float, after: float) -> float:
    """Precisió d'una decisió a partir de la Win% (0-100) del jugador abans i després."""
    if after >= before:
        return 100.0
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * (before - after)) - 3.166924740191411
    return min(100.0, max(0.0, raw + 1))


def label(loss: float) -> str:
    for limit, name in THRESHOLDS:
        if loss >= limit:
            return name
    return ""


def window_weights(win: list[float]) -> list[float]:
    """Pes de cada tram (n-1 trams per a n punts): desviació típica de la finestra, 0,5-12."""
    n = len(win)
    size = min(max((n - 1) // 10, 2), 8)
    size = min(size, n)
    windows = [win[:size]] * max(size - 2, 0) + [win[i:i + size] for i in range(n - size + 1)]
    return [min(max(float(np.std(w)), 0.5), 12.0) for w in windows[: n - 1]]


def game_accuracy(accs: list[float], weights: list[float]) -> float | None:
    if not accs:
        return None
    weighted = sum(a * w for a, w in zip(accs, weights)) / sum(weights)
    harmonic = len(accs) / sum(1 / max(a, 1.0) for a in accs)
    return (weighted + harmonic) / 2


# ------------------------------------------------------------------ model
def load_model():
    if not MODEL_FILE.exists():
        raise SystemExit("No hi ha el model: python -m aprenentatge.entrenar_victoria")
    booster = xgb.Booster()
    booster.load_model(MODEL_FILE)
    columns = json.loads(COLUMNS_FILE.read_text(encoding="utf-8"))
    return booster, columns


def win_p1(t: pd.DataFrame, model) -> np.ndarray:
    """Win% de p1 (0-100) a l'inici de cada torn, simètrica."""
    booster, columns = model
    x1, x2 = views(t)
    p1 = booster.predict(xgb.DMatrix(x1[columns]))
    p2 = booster.predict(xgb.DMatrix(x2[columns]))
    return 100 * (p1 + 1 - p2) / 2


# ------------------------------------------------------------------ anàlisi d'una partida
def analyse_game(rows: pd.DataFrame, win: np.ndarray, winner: str | None, ending: str) -> dict:
    """rows: files d'una partida ordenades per torn; win: Win% de p1 a cada fila."""
    points = list(map(float, win))
    if ending == "normal" and winner in ("p1", "p2"):
        points.append(100.0 if winner == "p1" else 0.0)
    weights = window_weights(points)
    turns = []
    per_side = {s: {"acc": [], "w": [], "acc_ns": [], "w_ns": []} for s in ("p1", "p2")}
    recs = rows.to_dict("records")
    for i in range(len(points) - 1):
        r = recs[i]
        item = {"torn": int(r["torn"]), "win_p1": round(points[i], 1), "win_p1_despres": round(points[i + 1], 1)}
        for side, opp in (("p1", "p2"), ("p2", "p1")):
            before = points[i] if side == "p1" else 100 - points[i]
            after = points[i + 1] if side == "p1" else 100 - points[i + 1]
            loss = max(0.0, before - after)
            acc = move_accuracy(before, after)
            bad_luck = (r.get(f"{opp}_sort_crits", 0) + r.get(f"{side}_sort_fallades", 0)
                        + r.get(f"{side}_sort_bloquejat", 0))
            unlucky = loss > 0 and bad_luck > 0
            item[side] = {"accio": r.get(f"{side}_accio", ""), "perdua": round(loss, 1),
                          "precisio": round(acc, 1), "valoracio": label(loss),
                          "mala_sort": bool(unlucky)}
            d = per_side[side]
            d["acc"].append(acc)
            d["w"].append(weights[i])
            if not unlucky:
                d["acc_ns"].append(acc)
                d["w_ns"].append(weights[i])
        turns.append(item)
    summary = {}
    for side, d in per_side.items():
        labels = [t[side]["valoracio"] for t in turns]
        summary[side] = {
            "precisio": game_accuracy(d["acc"], d["w"]),
            "precisio_sense_sort": game_accuracy(d["acc_ns"], d["w_ns"]),
            "perdua_mitjana": float(np.mean([t[side]["perdua"] for t in turns])) if turns else None,
            "torns": len(turns),
            "torns_mala_sort": sum(t[side]["mala_sort"] for t in turns),
            "imprecisions": labels.count("imprecisió"),
            "errors": labels.count("error"),
            "errades_greus": labels.count("errada greu"),
        }
    return {"torns": turns, "resum": summary}


# ------------------------------------------------------------------ avaluació sobre el dataset

def band_by_result(a: pd.DataFrame, col: str) -> list[dict]:
    """Mitjana (i error típic) de 'col' per franja de rànquing, separant guanyadors i perdedors."""
    out = []
    for (band, won), x in a.dropna(subset=["franja"]).groupby(["franja", "guanya"], observed=True):
        out.append({"franja": str(band), "guanya": bool(won), "n": int(len(x)),
                    "mitjana": round(float(x[col].mean()), 4),
                    "error_tipic": round(float(x[col].std() / np.sqrt(len(x))), 4) if len(x) > 1 else None})
    return out

def evaluate(splits=("validacio", "prova")) -> dict:
    """Precisió de totes les partides que el model NO ha vist en entrenar, i validació."""
    from scipy.stats import spearmanr

    t0 = time.time()
    model = load_model()
    t = pd.read_parquet(DATASET / "torns.parquet")
    g = pd.read_parquet(DATASET / "partides.parquet").set_index("id")
    t = t[t["apte"] & t["particio"].isin(splits)].sort_values(["id", "torn"]).reset_index(drop=True)
    t["win_p1"] = win_p1(t, model)

    out = []
    for gid, rows in t.groupby("id", sort=False):
        info = g.loc[gid]
        res = analyse_game(rows, rows["win_p1"].to_numpy(), info["guanyador"], info["finalitzacio"])
        for side in ("p1", "p2"):
            s = res["resum"][side]
            if s["precisio"] is None:
                continue
            opp = "p2" if side == "p1" else "p1"
            out.append({"id": gid, "costat": side, "regulacio": info["regulacio"],
                        "rating": info[f"rating_{side}"], "rating_rival": info[f"rating_{opp}"],
                        "guanya": info["guanyador"] == side,
                        "bot": bool(info[f"bot_{side}"]), "finalitzacio": info["finalitzacio"],
                        **s})
    a = pd.DataFrame(out)
    print(f"  {a['id'].nunique()} partides analitzades en {time.time() - t0:.0f} s")

    def rho(df, col):
        d = df.dropna(subset=["rating", col])
        if len(d) < 30:
            return None
        r = spearmanr(d["rating"], d[col])
        return {"rho": round(float(r.statistic), 4), "p": float(r.pvalue), "n": int(len(d))}

    humans = a[~a["bot"]]
    validation = {}
    for name, df in (("tots", a), ("guanyadors", a[a["guanya"]]), ("perdedors", a[~a["guanya"]]),
                     ("persones", humans), ("persones_guanyadors", humans[humans["guanya"]]),
                     ("persones_perdedors", humans[~humans["guanya"]])):
        validation[name] = {"precisio": rho(df, "precisio"), "precisio_sense_sort": rho(df, "precisio_sense_sort"),
                            "errades_greus": rho(df, "errades_greus")}

    bins = [0, 1100, 1200, 1300, 1400, 10_000]
    names = ["<1100", "1100-1199", "1200-1299", "1300-1399", "≥1400"]
    a["franja"] = pd.cut(a["rating"], bins=bins, labels=names, right=False)
    by_band = (a.dropna(subset=["franja"]).groupby("franja", observed=True)
               .agg(n=("precisio", "size"), precisio=("precisio", "mean"),
                    precisio_sense_sort=("precisio_sense_sort", "mean"),
                    errades_greus=("errades_greus", "mean"), guanya=("guanya", "mean")).round(3))

    def grp(col):
        return a.groupby(col).agg(n=("precisio", "size"), precisio=("precisio", "mean"),
                                  precisio_sense_sort=("precisio_sense_sort", "mean"),
                                  errades_greus=("errades_greus", "mean")).round(2)

    luck_turns = a["torns_mala_sort"].sum() / a["torns"].sum()

    def regression(df, col):
        """precisió ~ rànquing propi + rànquing del rival + ha guanyat (MQO, IC 95%)."""
        d = df.dropna(subset=["rating", "rating_rival", col])
        X = np.column_stack([np.ones(len(d)), (d["rating"] - 1250) / 100,
                             (d["rating_rival"] - 1250) / 100, d["guanya"].astype(float)])
        yv = d[col].to_numpy(dtype=float)
        beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
        res = yv - X @ beta
        se = np.sqrt(np.diag(res @ res / (len(d) - 4) * np.linalg.inv(X.T @ X)))
        names_ = ("constant", "per_100_rating_propi", "per_100_rating_rival", "guanyar")
        return {"n": int(len(d)), **{k: [round(float(b), 3), round(float(1.96 * e), 3)]
                                     for k, b, e in zip(names_, beta, se)}}

    regressions = {f"{who}_{col}": regression(df, col)
                   for who, df in (("tots", a), ("persones", humans))
                   for col in ("precisio", "precisio_sense_sort")}
    results = {
        "generat": time.strftime("%Y-%m-%d %H:%M"),
        "particions": list(splits),
        "partides": int(a["id"].nunique()),
        "jugadors_partida": int(len(a)),
        "precisio_mitjana": round(float(a["precisio"].mean()), 2),
        "precisio_sense_sort_mitjana": round(float(a["precisio_sense_sort"].mean()), 2),
        "fraccio_torns_mala_sort": round(float(luck_turns), 4),
        "spearman_rating": validation,
        "regressio": regressions,
        "per_franja_rating": by_band.reset_index().to_dict("records"),
        "per_franja_i_resultat": band_by_result(a, "precisio"),
        "guanyador_vs_perdedor": grp("guanya").reset_index().to_dict("records"),
        "bot_vs_persona": grp("bot").reset_index().to_dict("records"),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str),
                                            encoding="utf-8")
    figure(a, names)
    write_markdown(results)
    return results


def figure(a: pd.DataFrame, names: list[str]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, (title, df) in zip(axes, (("Guanyadors", a[a["guanya"]]), ("Perdedors", a[~a["guanya"]]))):
        d = df.dropna(subset=["franja"]).groupby("franja", observed=True)
        for col, color, lab in (("precisio", "#8a8a8a", "Precisió"),
                                ("precisio_sense_sort", "#257de0", "Sense torns de mala sort")):
            m = d[col].mean()
            se = d[col].std() / np.sqrt(d[col].size())
            ax.errorbar(range(len(m)), m.values, yerr=1.96 * se.values, marker="o", capsize=3,
                        color=color, label=lab)
        ax.set_xticks(range(len(names)), names, fontsize=8)
        ax.set_title(title)
        ax.set_xlabel("Rànquing del jugador")
    axes[0].set_ylabel("Precisió mitjana de partida")
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("Precisió segons el rànquing (partides no vistes pel model, IC 95%)", fontsize=10)
    fig.tight_layout()
    fig.savefig(RESULTS / "precisio_per_rating.png", dpi=160)
    plt.close(fig)


def write_markdown(r: dict) -> None:
    def fmt(x):
        return "—" if x is None else f"{x['rho']:+.3f} (p={x['p']:.1g}, n={x['n']})"

    L = ["# Precisió de les decisions (a l'estil de Lichess)", "",
         f"Generat {r['generat']} amb `python -m aprenentatge.precisio`. Partides que el model no ha "
         f"vist en entrenar ({', '.join(r['particions'])}): {r['partides']} "
         f"({r['jugadors_partida']} jugadors-partida).", "",
         f"Precisió mitjana {r['precisio_mitjana']:.1f}; sense els torns de mala sort "
         f"{r['precisio_sense_sort_mitjana']:.1f}. Torns d'un jugador amb pèrdua i mala sort: "
         f"{r['fraccio_torns_mala_sort']:.1%}.", "",
         "## Validació: correlació de Spearman amb el rànquing", "",
         "Si la precisió mesura com de bé es juga, els jugadors amb més rànquing n'han de tenir més. "
         "Es mira també dins de guanyadors i de perdedors per separat, perquè guanyar ja fa pujar "
         "la precisió.", "",
         "| Grup | Precisió | Sense mala sort | Errades greus |", "|---|---|---|---|"]
    for k, v in r["spearman_rating"].items():
        L.append(f"| {k.replace('_', ' ')} | {fmt(v['precisio'])} | {fmt(v['precisio_sense_sort'])} | "
                 f"{fmt(v['errades_greus'])} |")
    L += ["", "## Controlant el resultat i el rival (regressió lineal)", "",
          "Precisió ~ rànquing propi + rànquing del rival + ha guanyat. Coeficient ± IC 95%.", "",
          "| Model | n | +100 de rànquing propi | +100 de rànquing del rival | Guanyar |",
          "|---|---|---|---|---|"]
    for k, v in r["regressio"].items():
        L.append(f"| {k.replace('_', ' ')} | {v['n']} | {v['per_100_rating_propi'][0]:+.2f} ± "
                 f"{v['per_100_rating_propi'][1]:.2f} | {v['per_100_rating_rival'][0]:+.2f} ± "
                 f"{v['per_100_rating_rival'][1]:.2f} | {v['guanyar'][0]:+.1f} |")
    reg = r["regressio"]["persones_precisio"]
    L += ["", "**Conclusió.** La precisió calculada com a Lichess puja amb el rànquing només perquè "
          "els jugadors amb més rànquing guanyen més: amb el resultat i el rival fixats, el rànquing "
          f"propi hi té un efecte nul ({reg['per_100_rating_propi'][0]:+.2f} ± "
          f"{reg['per_100_rating_propi'][1]:.2f} punts per cada 100 de rànquing, entre persones), "
          f"mentre que guanyar en suma {reg['guanyar'][0]:.0f}. A escacs cada jugada és d'un sol jugador "
          "i no hi ha atzar; a Pokémon el canvi de Win% d'un torn barreja la decisió pròpia, la del "
          "rival i la sort, i no es pot atribuir a cap dels dos. Per puntuar decisions cal comparar "
          "l'acció triada amb les alternatives en el mateix estat (valor esperat de cada opció). "
          "La Win% torn a torn sí que és vàlida per explicar com ha anat una partida (el model està "
          "ben calibrat): és el que fa `python -m aprenentatge.analitzar_partida`."]
    L += ["", "## Per franja de rànquing", "",
          "| Franja | Jugadors-partida | Precisió | Sense mala sort | Errades greus/partida | Guanya |",
          "|---|---|---|---|---|---|"]
    for b in r["per_franja_rating"]:
        L.append(f"| {b['franja']} | {b['n']} | {b['precisio']:.1f} | {b['precisio_sense_sort']:.1f} | "
                 f"{b['errades_greus']:.2f} | {b['guanya']:.0%} |")
    L += ["", "## Guanyadors i perdedors · bots i persones", "",
          "| Grup | n | Precisió | Sense mala sort | Errades greus/partida |", "|---|---|---|---|---|"]
    for b in r["guanyador_vs_perdedor"]:
        L.append(f"| {'guanyador' if b['guanya'] else 'perdedor'} | {b['n']} | {b['precisio']:.1f} | "
                 f"{b['precisio_sense_sort']:.1f} | {b['errades_greus']:.2f} |")
    for b in r["bot_vs_persona"]:
        L.append(f"| {'bot' if b['bot'] else 'persona'} | {b['n']} | {b['precisio']:.1f} | "
                 f"{b['precisio_sense_sort']:.1f} | {b['errades_greus']:.2f} |")
    L += ["", "![Precisió per rànquing](precisio_per_rating.png)", ""]
    (RESULTS / "resultats.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = evaluate()
    print(json.dumps({k: res[k] for k in ("partides", "precisio_mitjana", "precisio_sense_sort_mitjana",
                                          "fraccio_torns_mala_sort")}, indent=2, ensure_ascii=False))
    print(json.dumps(res["spearman_rating"], indent=1, ensure_ascii=False))
    for b in res["per_franja_rating"]:
        print(b)
