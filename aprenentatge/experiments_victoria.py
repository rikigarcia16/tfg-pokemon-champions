"""Proves per millorar el model de victòria: altres característiques, altres models i més dades.

    python -m aprenentatge.experiments_victoria                      # results/experiments_victoria/
    python -m aprenentatge.experiments_victoria --nomes xarxa,bosc   # només algunes
    python -m aprenentatge.experiments_victoria --mostra 2000        # prova ràpida amb menys partides

Cada variant s'entrena amb les mateixes partides que el model oficial (entrenar_victoria.py) i es
compara amb ell torn a torn, a la validació (M-C recent) i a la prova (M-D). La diferència de
log-loss es dona amb el seu interval del 95%, comptant cada partida com una sola observació: els
torns d'una partida comparteixen el resultat. La validació també decideix quan s'atura
l'entrenament, com al model oficial; la prova no decideix res.

  enfrontaments   18 característiques més: qui guanya els duels entre els Pokémon que s'han vist,
                  amb el dany de l'estimador (taula de totes les espècies contra totes)
  comptes         el model oficial sabent, en entrenar, com de fort és cada compte. En predir, els dos
                  comptes es donen per iguals: així no aprèn que un Pokémon és bo perquè el porta un
                  jugador bo (un sol compte té el 63% de les partides amb Torkoal i en guanya el 91%)
  mitjana         sis arbres per pas en lloc d'un (boosting amb boscos), més suau
  xarxa           xarxa neuronal (perceptró multicapa)
  bosc            random forest
  recents         el model oficial amb les partides noves: les de validació i, en cinc parts,
                  les de M-D (cada partida es prediu amb un model que no l'ha vist)

El model oficial no fa servir res d'aquest fitxer.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

from agent import dex, perfil, rival
from agent.estimator import _damage, damage_fraction
from aprenentatge.caracteristiques import _boost_mult, views
from aprenentatge.entrenar_victoria import ROOT, SEED, augmented, fit_xgb, load, monotone, sym_predict
from aprenentatge.parser import Battle, Mon
from aprenentatge.precisio import load_model, win_p1
from aprenentatge.simulador import FIRST_TURN_MOVES, view

RESULTS = ROOT / "results" / "experiments_victoria"
MIN_MOVE_P = 0.05          # moviments més rars no compten a la taula d'enfrontaments
UNKNOWN_BP = 80            # espècies sense dades d'ús: un atac STAB d'aquesta potència
FOLDS, RECENT_WEIGHT = 5, 4.0
ACCOUNT_FOLDS, ACCOUNT_C = 10, 1.0      # C: la millor de 0,03, 0,1, 0,3 i 1 a les partides que l'ajust no ha vist
NAMES = {"enfrontaments": "XGBoost amb 18 característiques d'enfrontament",
         "comptes": "XGBoost que descompta la força de cada compte", "mitjana": "XGBoost amb 6 arbres per pas",
         "xarxa": "Xarxa neuronal (128 i 64 neurones)", "bosc": "Random forest (400 arbres)",
         "recents": "XGBoost amb les partides recents"}
_VIEWS: dict = {}


# ------------------------------------------------------------------ taula d'enfrontaments
def _lone_view(species: str):
    """La vista d'un Pokémon del qual només se sap l'espècie."""
    b, mon = Battle(), Mon(species=species, preview_species=species, moves=[])
    b.sides["p1"].mons, b.sides["p1"].active = [mon], mon
    return view(b, "p1", mon)


def _attacks(species: str) -> dict[str, float]:
    """Atacs de la taula d'ús i probabilitat de portar-los. No hi són els que no es poden repetir."""
    out = {}
    for move, p in ((rival.usage(species) or {}).get("moviments") or {}).items():
        mv = dex.move(move)
        if mv and mv["category"] != "Status" and p >= MIN_MOVE_P and not mv.get("selfdestruct") \
                and move not in FIRST_TURN_MOVES:
            out[move] = min(p, 1.0)
    return out


def expected_best(damages: list[tuple[float, float]]) -> float:
    """Esperança del dany del millor atac: [(dany, probabilitat de portar-lo)]."""
    total, none_better = 0.0, 1.0
    for d, p in sorted(damages, reverse=True):
        total += none_better * p * d
        none_better *= 1 - p
    return total


def _attacker_row(args) -> np.ndarray:
    """Millor cop físic i especial d'una espècie a cadascuna de les altres (2 × espècies)."""
    species, names = args
    if not _VIEWS:
        perfil.use("entrenament")
        _VIEWS.update((s, _lone_view(s)) for s in names)
    att, moves = _VIEWS[species], _attacks(species)
    out = np.zeros((2, len(names)), np.float32)
    for j, name in enumerate(names):
        dfn = _VIEWS[name]
        if not moves:
            physical = att.stats["atk"] >= att.stats["spa"]
            out[0 if physical else 1, j] = max(_damage(att, dfn, t, UNKNOWN_BP, physical, {}) for t in att.types)
            continue
        for k, category in enumerate(("Physical", "Special")):
            out[k, j] = expected_best([
                (damage_fraction(att, dfn, m, {}) * _accuracy(m), p) for m, p in moves.items()
                if dex.move(m)["category"] == category])
    return out


def _accuracy(move: str) -> float:
    acc = dex.move(move)["accuracy"]
    return 1.0 if acc is True or acc is None else acc / 100


def matchup_table(t: pd.DataFrame, workers: int) -> tuple[dict, np.ndarray, np.ndarray]:
    """(índex de cada espècie, dany[atacant, 0 físic o 1 especial, defensor], velocitat). L'última
    fila i columna són NaN: les espècies que no hi són."""
    names = sorted(set(pd.unique(t[[f"{p}_{c}" for p in ("p1", "p2") for c in ("actiu", "banc1", "banc2")]]
                                 .to_numpy().ravel())) - {""})
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(_attacker_row, [(s, names) for s in names], chunksize=4))
    n = len(names)
    table = np.full((n + 1, 2, n + 1), np.nan, np.float32)
    table[:n, :, :n] = np.stack(rows)
    perfil.use("entrenament")
    speeds = [perfil.speeds(dex.to_id(s), None) for s in names]
    speed = np.array([s.median if s else np.nan for s in speeds] + [np.nan], np.float32)
    return {s: i for i, s in enumerate(names)}, table, speed


def matchups(t: pd.DataFrame, me: str, opp: str, tables) -> pd.DataFrame:
    """Qui guanya els enfrontaments, amb el dany que es fan les espècies segons l'estimador: els dos
    Pokémon que hi ha al camp (amb les millores, la cremada i les pantalles), i els del banc que
    s'han vist (vius) contra el que hi ha al camp i entre ells. NaN si no n'hi ha cap."""
    index, table, speed = tables
    none = len(index)

    def c(name: str) -> np.ndarray:
        return np.asarray(t[name])

    def species(col: str) -> np.ndarray:
        return np.array([index.get(s, none) for s in c(col)])

    side = {}
    for p in (me, opp):
        status, veil = c(f"{p}_actiu_estat"), c(f"{p}_auroraveil") > 0
        s = {st: _boost_mult(c(f"{p}_boost_{st}")) for st in ("atk", "def", "spa", "spd", "spe")}
        s["atk"] = s["atk"] * np.where(status == "brn", 0.5, 1.0)
        s["spe"] = s["spe"] * np.where(status == "par", 0.5, 1.0) * np.where(c(f"{p}_tailwind") > 0, 2.0, 1.0)
        s["pantalles"] = [np.where((c(f"{p}_{x}") > 0) | veil, 0.5, 1.0) for x in ("reflect", "lightscreen")]
        s["actiu"], s["ps"] = species(f"{p}_actiu"), np.maximum(c(f"{p}_actiu_ps").astype(float), 0.01)
        s["banc"] = [(species(f"{p}_banc{i}"), c(f"{p}_banc{i}_ps").astype(float)) for i in (1, 2)]
        side[p] = s
    one = {st: 1.0 for st in ("atk", "def", "spa", "spd")}

    def damage(a: str, d: str, attacker, defender, a_active: bool, d_active: bool) -> np.ndarray:
        """Millor dany (fracció dels PS màxims) d'un Pokémon del costat 'a' a un del costat 'd'."""
        s, r = side[a] if a_active else one, side[d] if d_active else one
        screens = side[d]["pantalles"]
        return np.fmax(table[attacker, 0, defender] * s["atk"] / r["def"] * screens[0],
                       table[attacker, 1, defender] * s["spa"] / r["spd"] * screens[1])

    mine, foe, f = side[me], side[opp], {}
    f["jo_dany"] = np.minimum(damage(me, opp, mine["actiu"], foe["actiu"], True, True), 3)
    f["riv_dany"] = np.minimum(damage(opp, me, foe["actiu"], mine["actiu"], True, True), 3)
    # Part de la vida que li queda que es treu amb un cop: 1 vol dir que cau.
    mine_ko, foe_ko = f["jo_dany"] / foe["ps"], f["riv_dany"] / mine["ps"]
    f["jo_cops"], f["riv_cops"] = np.minimum(mine_ko, 4), np.minimum(foe_ko, 4)
    ours, theirs = speed[mine["actiu"]] * mine["spe"], speed[foe["actiu"]] * foe["spe"]
    ratio = np.log(np.maximum(ours, 1) / np.maximum(theirs, 1))
    f["vel_ratio"] = np.where(c("trickroom") > 0, -ratio, ratio)
    hits_mine, hits_foe = np.ceil(1 / np.maximum(mine_ko, 0.1)), np.ceil(1 / np.maximum(foe_ko, 0.1))
    f["duel"] = np.clip(hits_foe - hits_mine, -6, 6) + np.where(np.isnan(ratio), 0.0, 0.5 * np.sign(f["vel_ratio"]))
    f["marge_actius"] = _margin(mine_ko, foe_ko)
    for who, p, q in (("jo", me, opp), ("riv", opp, me)):
        gives, takes, fast = [], [], []
        for mon, hp in side[p]["banc"]:
            alive = np.where(hp > 0, 1.0, np.nan)
            gives.append(alive * np.minimum(damage(p, q, mon, side[q]["actiu"], False, True) / side[q]["ps"], 4))
            takes.append(alive * np.minimum(damage(q, p, side[q]["actiu"], mon, True, False) / np.maximum(hp, 0.01), 4))
            fast.append(alive * speed[mon])
        f[f"{who}_banc_dany"], f[f"{who}_banc_vel"] = np.fmax(*gives), np.fmax(*fast)
        f[f"{who}_banc_rep_min"], f[f"{who}_banc_rep_max"] = np.fmin(*takes), np.fmax(*takes)
        f[f"{who}_banc_marge"] = np.fmax(*(_margin(a, b) for a, b in zip(gives, takes)))
    total = count = 0.0
    for a, hp_a in mine["banc"]:
        for b, hp_b in foe["banc"]:
            m = _margin(np.fmax(table[a, 0, b], table[a, 1, b]) / np.maximum(hp_b, 0.01),
                        np.fmax(table[b, 0, a], table[b, 1, a]) / np.maximum(hp_a, 0.01))
            ok = (hp_a > 0) & (hp_b > 0) & ~np.isnan(m)
            total, count = total + np.where(ok, m, 0.0), count + ok
    f["marge_banc"] = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return pd.DataFrame(f, index=t.index).astype(np.float32)


def _margin(gives: np.ndarray, takes: np.ndarray) -> np.ndarray:
    """Avantatge d'un enfrontament: logaritme del que fa entre el que rep (en part de la vida)."""
    return np.log(np.clip(gives, 0.05, 4)) - np.log(np.clip(takes, 0.05, 4))


# ------------------------------------------------------------------ comparació amb l'oficial
def loss(y, p) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -np.where(y == 1, np.log(p), np.log(1 - p))


def compare(y, p, ref, games) -> dict:
    """Mètriques de p i diferència de log-loss amb ref (± IC 95%; negativa: millor que l'oficial)."""
    diff = pd.Series(loss(y, p) - loss(y, ref)).groupby(np.asarray(games)).agg(["sum", "size"])
    mean = diff["sum"].sum() / diff["size"].sum()
    se = np.sqrt(((diff["sum"] - mean * diff["size"]) ** 2).sum()) / diff["size"].sum()
    return {"log_loss": round(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1]), 4),
            "auc": round(roc_auc_score(y, p), 4), "diferencia": [round(float(mean), 4), round(float(1.96 * se), 4)]}


class Data:
    def __init__(self, sample: int | None):
        t, g = load()
        if sample:
            keep = pd.concat([x.sample(min(len(x), sample), random_state=SEED) for _, x in g.groupby("particio")])
            t = t[t["id"].isin(keep["id"])].reset_index(drop=True)
        self.t, self.y, self.part = t, t["guanya_p1"].to_numpy().astype(int), t["particio"].to_numpy()
        self.g, self.notes = g[g["id"].isin(t["id"])], {}
        self.tr, self.va, self.te = (self.part == p for p in ("entrenament", "validacio", "prova"))
        self.model = load_model()
        self.x1, self.x2 = (x[self.model[1]] for x in views(t))
        self.official = win_p1(t, self.model) / 100
        self.trees, self.depth = int(self.model[0].best_iteration) + 1, 8

    def rows(self, mask, x1=None, x2=None):
        return (self.x1 if x1 is None else x1)[mask], (self.x2 if x2 is None else x2)[mask], self.y[mask]


# ------------------------------------------------------------------ variants: prediccions de tots els torns
def matchup_model(d: Data, workers: int) -> np.ndarray:
    tables = matchup_table(d.t, workers)
    x1 = pd.concat([d.x1, matchups(d.t, "p1", "p2", tables)], axis=1)
    x2 = pd.concat([d.x2, matchups(d.t, "p2", "p1", tables)], axis=1)
    _, f = fit_xgb(*d.rows(d.tr, x1, x2), *d.rows(d.va, x1, x2), depth=10, min_child_weight=60, colsample_bytree=0.4,
                   subsample=0.6, reg_lambda=10, learning_rate=0.06)
    return sym_predict(f, x1, x2)


def account_strength(g: pd.DataFrame) -> tuple[pd.Series, float]:
    """(diferència de força entre els dos comptes de cada partida, log-loss de predir-la només amb això).
    Bradley-Terry amb regularització: logit P(guanya p1) = força de p1 − força de p2. La diferència de
    cada partida surt d'un ajust que no l'ha vista, perquè no hi hagi el seu propi resultat."""
    names, codes = np.unique(g[["jugador_p1", "jugador_p2"]].to_numpy().ravel(), return_inverse=True)
    codes, n, y = codes.reshape(-1, 2), len(g), (g["guanyador"] == "p1").to_numpy().astype(int)
    rows = np.arange(n)
    X = csr_matrix((np.r_[np.ones(n), -np.ones(n)], (np.r_[rows, rows], np.r_[codes[:, 0], codes[:, 1]])),
                   shape=(n, len(names)))
    fold, out = np.random.default_rng(SEED).integers(0, ACCOUNT_FOLDS, n), np.zeros(n)
    for k in range(ACCOUNT_FOLDS):
        fit = LogisticRegression(C=ACCOUNT_C, fit_intercept=False, max_iter=2000).fit(X[fold != k], y[fold != k])
        out[fold == k] = X[fold == k] @ fit.coef_[0]
    return pd.Series(out, index=g["id"].to_numpy()), float(log_loss(y, 1 / (1 + np.exp(-out))))


def account_model(d: Data, workers: int) -> np.ndarray:
    strength, alone = account_strength(d.g[d.g["particio"] == "entrenament"])
    d.notes["log_loss_nomes_comptes"] = round(alone, 4)
    diff = d.t["id"].map(strength).fillna(0.0).to_numpy(np.float32)      # 0 a validació i prova
    x1, x2 = d.x1.assign(dif_compte=diff), d.x2.assign(dif_compte=-diff)
    _, f = fit_xgb(*d.rows(d.tr, x1, x2), *d.rows(d.va, x1, x2), depth=d.depth,
                   monotone_constraints=monotone(list(d.x1.columns)) + (1,))
    return sym_predict(f, x1.assign(dif_compte=np.float32(0)), x2.assign(dif_compte=np.float32(0)))


def averaged_model(d: Data, workers: int) -> np.ndarray:
    _, f = fit_xgb(*d.rows(d.tr), *d.rows(d.va), depth=d.depth, num_parallel_tree=6, subsample=0.5,
                   colsample_bytree=1.0, colsample_bynode=0.4, min_child_weight=20, reg_lambda=5, learning_rate=0.08)
    return sym_predict(f, d.x1, d.x2)


def neural_model(d: Data, workers: int, patience: int = 4, max_epochs: int = 40) -> np.ndarray:
    X, Y = augmented(*d.rows(d.tr))
    scale = StandardScaler().fit(X)
    X, x1, x2 = (scale.transform(x).astype(np.float32) for x in (X, d.x1, d.x2))
    net = MLPClassifier((128, 64), alpha=1e-3, batch_size=1024, learning_rate_init=5e-4, random_state=SEED)
    rng, best, best_p, since = np.random.default_rng(SEED), np.inf, None, 0
    for _ in range(max_epochs):
        order = rng.permutation(len(X))
        net.partial_fit(X[order], Y[order], classes=[0, 1])
        p = sym_predict(lambda x: net.predict_proba(x)[:, 1], x1, x2)
        now = loss(d.y[d.va], p[d.va]).mean()
        best, best_p, since = (now, p, 0) if now < best else (best, best_p, since + 1)
        if since >= patience:
            break
    return best_p


def forest_model(d: Data, workers: int) -> np.ndarray:
    X, Y = augmented(*d.rows(d.tr))
    forest = RandomForestClassifier(400, min_samples_leaf=30, max_features=0.3, max_samples=0.5, n_jobs=workers,
                                    random_state=SEED).fit(X, Y)
    return sym_predict(lambda x: forest.predict_proba(x)[:, 1], d.x1, d.x2)


def recent_model(d: Data, workers: int) -> np.ndarray:
    """El model oficial (els mateixos arbres) entrenat també amb la validació i amb quatre cinquenes parts de
    M-D, que pesen més; la cinquena part és la que es prediu. A la validació no es pot comparar: la fa servir."""
    ids = np.array(sorted(d.t.loc[d.te, "id"].unique()))
    fold = dict(zip(np.random.default_rng(SEED).permutation(ids), np.arange(len(ids)) % FOLDS))
    k_of = np.array([fold.get(i, -1) for i in d.t["id"]])
    weight, p = np.where(d.te, RECENT_WEIGHT, 1.0), np.full(len(d.t), np.nan)
    for k in range(FOLDS):
        mask, hold = k_of != k, k_of == k
        _, f = fit_xgb(*d.rows(mask), depth=d.depth, n_estimators=d.trees, weight=weight[mask])
        p[hold] = sym_predict(f, d.x1[hold], d.x2[hold])
    return p


VARIANTS = {"enfrontaments": matchup_model, "comptes": account_model, "mitjana": averaged_model,
            "xarxa": neural_model, "bosc": forest_model, "recents": recent_model}


def write_markdown(r: dict) -> None:
    def row(name, v):
        cells = []
        for part in ("validacio", "prova"):
            m = v.get(part)
            cells += ["–", "–", "–"] if m is None else [
                f"{m['log_loss']:.4f}", f"{m['auc']:.4f}",
                "–" if "diferencia" not in m else f"{m['diferencia'][0]:+.4f} ± {m['diferencia'][1]:.4f}"]
        return f"| {name} | " + " | ".join(cells) + " |"

    L = ["# Proves per millorar el model de victòria", "",
         f"Generat {r['generat']} amb `python -m aprenentatge.experiments_victoria`. Cada variant es compara amb el "
         f"model oficial als mateixos torns: {r['partides']['validacio']} partides de validació (M-C) i "
         f"{r['partides']['prova']} de prova (M-D). Diferència de log-loss ± IC 95% per partides; negativa vol dir "
         "que prediu millor que l'oficial.", "",
         "| Model | Log-loss M-C | AUC M-C | Diferència M-C | Log-loss M-D | AUC M-D | Diferència M-D |",
         "|---|---|---|---|---|---|---|", row("**Oficial (XGBoost)**", r["oficial"])]
    L += [row(NAMES[k], v) for k, v in r["variants"].items()]
    L += ["", "La validació decideix quan s'atura l'entrenament de cada model (també de l'oficial), i la prova no "
          "decideix res. El model amb les partides recents ha vist la validació i només es compara a M-D.", ""]
    alone = r["notes"].get("log_loss_nomes_comptes")
    if alone:
        L += [f"Sabent només quins dos comptes juguen, i res de la partida, la log-loss a l'entrenament és de "
              f"{alone:.4f} (cada partida predita sense haver-la vist; a l'atzar, 0,6931). Per això es prova si el "
              "model aprèn qui juga en lloc de la posició.", ""]
    (RESULTS / "resultats.md").write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Proves per millorar el model de victòria")
    ap.add_argument("--nomes", default=",".join(VARIANTS), help="variants separades per comes")
    ap.add_argument("--mostra", type=int, help="partides de cada partició (prova ràpida; no desa res)")
    ap.add_argument("--processos", type=int, default=16)
    args = ap.parse_args()
    t0 = time.time()
    d = Data(args.mostra)
    print(f"{len(d.t)} torns, model oficial de {d.trees} arbres ({time.time() - t0:.0f} s)", flush=True)
    masks = {"validacio": d.va, "prova": d.te}

    def measure(p):
        return {name: compare(d.y[m], p[m], d.official[m], d.t.loc[m, "id"]) for name, m in masks.items()
                if not np.isnan(p[m]).any()}

    path = RESULTS / "resultats.json"
    before = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not args.mostra else {}
    old = before.get("variants", {})
    res = {"generat": time.strftime("%Y-%m-%d %H:%M"),
           "partides": {k: int(d.t.loc[m, "id"].nunique()) for k, m in masks.items()},
           "oficial": {k: {x: v[x] for x in ("log_loss", "auc")} for k, v in measure(d.official).items()},
           "variants": {}}
    done = {}
    for name in args.nomes.split(","):
        done[name] = measure(VARIANTS[name](d, args.processos))
        print(f"  {name}: {done[name]}  ({time.time() - t0:.0f} s)", flush=True)
    if args.mostra:
        return
    res["variants"] = {k: {**old, **done}[k] for k in VARIANTS if k in {**old, **done}}
    res["notes"] = {**before.get("notes", {}), **d.notes}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown(res)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
