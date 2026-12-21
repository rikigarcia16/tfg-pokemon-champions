"""Precisió REAL de les decisions: l'acció triada comparada amb les alternatives.

    python -m aprenentatge.qualitat                 # partides de validació i prova (no vistes)
    python -m aprenentatge.qualitat --max 300       # prova ràpida amb 300 partides

La precisió a l'estil de Lichess copiada tal qual mesura qui guanya i no com es juga
(results/precisio/resultats.md), perquè el canvi de Win% d'un torn barreja les dues decisions
i l'atzar. Aquí, per a cada torn i jugador:
  1. es reconstrueix l'estat complet a l'inici del torn (lector de repeticions)
  2. el simulador calcula la Win% esperada de cada opció contra el que s'espera del rival
     (aprenentatge/simulador.py: matriu d'accions i equilibri de joc de suma zero)
  3. pèrdua = valor de la millor opció − valor de l'opció triada; i la precisió de Lichess
     amb aquestes dues Win% (precisio.move_accuracy)
La sort ja no hi entra: es compara la mateixa situació amb opcions diferents.

Què sap el jugador: els seus moviments, objectes i Pokémon (tots els que es veuen a la
partida, també més tard: ell els coneix), i del rival només el que s'ha vist fins al torn;
la resta del rival la suposa el simulador amb la taula d'ús (agent/data/us_rival.json).
Només es jutgen les decisions amb dues opcions o més i on l'acció feta és entre les opcions.

Validació: igual que per a la versió de Lichess, la precisió ha de pujar amb el rànquing
TAMBÉ quan es fixen el resultat i el rànquing del rival.
Escriu aprenentatge/dades/qualitat/decisions.parquet (privat) i results/qualitat/.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from aprenentatge.parser import Mon, parse_log, to_id
from aprenentatge.precisio import band_by_result, game_accuracy, load_model, move_accuracy
from aprenentatge.simulador import clone, option_values

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "aprenentatge" / "dades"
OUT_PRIVATE = DATA / "qualitat"
RESULTS = ROOT / "results" / "qualitat"
DECISIONS = "decisions.parquet"
FORMATS = ("gen9championsbssregmb", "gen9championsbssregmc", "gen9championsbssregmd")
_MODEL = None
LEARN = False          # --aprendre: el simulador fa servir el que s'aprèn dels cops vistos


def _base(name: str) -> str:
    return to_id(name.split("-Mega")[0])


def apply_teams(b, teams: dict) -> None:
    """Equips complets d'un o dos jugadors ({costat: [conjunts portats]}, com els desa el
    servidor local per als combats de l'agent; aprenentatge/informe.py, server_teams): als
    Pokémon que han sortit hi posa tots els moviments, l'objecte i l'habilitat del conjunt, i els
    que portava i no han sortit s'afegeixen a l'equip (seran a la reserva de cada torn)."""
    for key, sets in teams.items():
        side = b.sides[key]
        used = set()
        for s in sets:
            species = s.get("species") or s.get("name", "")
            free = [m for m in side.mons if id(m) not in used]
            m = next((m for m in free if to_id(species) in (_base(m.species), _base(m.preview_species))), None)
            if m is None:         # canvis de forma durant el combat (Mimikyu-Busted, Palafin-Hero...)
                root = to_id(species.split("-")[0])
                m = next((m for m in free if to_id(m.species.split("-")[0]) == root), None)
            if m is None:
                m = Mon(species=species, preview_species=species)
                side.mons.append(m)
            used.add(id(m))
            known = [to_id(x) for x in s.get("moves", []) if x]
            m.moves = known + [x for x in m.moves if x not in known]
            if not m.item and s.get("item"):
                m.item = s["item"]
            if not m.ability and s.get("ability"):
                m.ability = s["ability"]


def turn_states(log: str, learn: bool = False, teams: dict | None = None):
    """Estat a l'inici de cada torn. Cada Mon guarda dues versions del que se'n sap:
    el que s'ha vist fins ara (moves_now, item_now) i el de tota la partida (el que en sap
    el seu jugador). perspective() tria la que toca per a cada jugador.

    learn=True: cada estat porta també el que s'ha après dels cops vistos fins llavors
    (agent/inferencia.py, atribut calibrador), que el simulador fa servir per corregir el dany.
    teams: equips complets coneguts (apply_teams): el que en sap el seu jugador és tot l'equip."""
    snaps = []
    cal = tracker = None
    if learn:
        from agent.estimator import damage_fraction
        from agent.inferencia import Calibrador, mon_key
        from aprenentatge.cops import HitTracker
        cal = Calibrador()

        def on_hit(h):
            if h.clean:
                pred = damage_fraction(h.att, h.dfn, h.move, h.weather)
                cal.observe(mon_key(h.att_key, h.att_species), mon_key(h.dfn_key, h.dfn_species),
                            h.physical, pred, h.real, h.hp_before)

        tracker = HitTracker(on_hit, own_battle=False)

    def on_turn(b):
        if tracker is not None:
            tracker.close()          # el darrer cop del torn anterior
        c = clone(b)
        c._orig = {key: list(zip(c.sides[key].mons, b.sides[key].mons)) for key in c.sides}
        if cal is not None:
            c.calibrador = copy.deepcopy(cal)
        snaps.append(c)

    final = parse_log(log, on_turn=on_turn, line_hook=None if tracker is None else tracker.before)
    if teams:
        apply_teams(final, teams)
    for c in snaps:
        for key, pairs in c._orig.items():
            for cm, om in pairs:
                cm.moves_now, cm.item_now = list(cm.moves), cm.item
                cm.moves_all, cm.item_all = list(om.moves), cm.item or om.item
                cm.final_all = om.species
                # L'habilitat: amb l'equip complet (teams), la del conjunt, que el jugador sap des
                # del principi encara que no surti mai al registre (Pixilate no s'anuncia mai: sense
                # això, l'Hyper Voice del Sylveon del jugador es calculava de tipus Normal). Sense
                # l'equip, la que s'ha revelat fins a aquest torn, com fins ara.
                cm.ability_now = cm.ability
                cm.ability_all = (cm.ability or om.ability) if teams and key in teams else cm.ability
            seen = {id(om) for _, om in pairs}
            reserve = []
            for om in final.sides[key].mons:          # els que encara no han sortit
                if id(om) not in seen:
                    r = copy.copy(om)
                    r.hp, r.status, r.fainted, r.mega = 1.0, "", False, False
                    r.moves = r.moves_now = r.moves_all = list(om.moves)
                    r.item_now = r.item_all = om.item
                    r.ability_now = r.ability_all = om.ability
                    r.final_all = om.species
                    r.species = om.preview_species.rstrip("-*") or om.species.split("-Mega")[0]
                    reserve.append(r)
            c.sides[key].reserve = reserve
        del c._orig
    return final, snaps


def perspective(st, key: str):
    """L'estat tal com el veu el jugador 'key': de la seva part ho sap tot (moviments,
    objectes, l'habilitat si es coneix l'equip, la mega que farà, els Pokémon que no han sortit);
    del rival, només el que s'ha vist fins a aquest torn (la resta la suposa el simulador amb la
    taula d'ús)."""
    s = clone(st)
    for side_key, side in s.sides.items():
        mine = side_key == key
        for m in side.mons + side.reserve:
            m.moves = list(m.moves_all if mine else m.moves_now)
            m.item = m.item_all if mine else m.item_now
            m.ability = getattr(m, "ability_all" if mine else "ability_now", m.ability)
            m.final_species = m.final_all if mine else ""
    return s


def evaluate_game(gid: str, log: str, model, learn: bool | None = None, detail=None,
                  teams: dict | None = None) -> list[dict]:
    """Cada decisió de la partida comparada amb les alternatives. learn: corregir el dany amb
    els cops vistos fins llavors (per defecte, el que digui --aprendre).

    detail(estat, costat, avaluacio, triada, millor, fila) -> dict: camps que s'afegeixen a
    cada decisió (l'informe de partida hi posa les alternatives i el perquè).
    teams: equips complets coneguts (turn_states)."""
    final, snaps = turn_states(log, learn=LEARN if learn is None else learn, teams=teams)
    out = []
    for st, row in zip(snaps, final.rows):
        for key in ("p1", "p2"):
            accio = row.get(f"{key}_accio", "")
            if not accio or accio.startswith("cant"):
                continue
            pst = perspective(st, key)
            ev = option_values(pst, key, model)
            if ev is None or len(ev.actions) < 2:
                continue
            chosen = next((i for i, a in enumerate(ev.actions)
                           if a.matches(accio, row.get(f"{key}_mega", 0))), None)
            if chosen is None:
                continue
            best = ev.best()
            v_best, v_chosen = float(ev.values[best]), float(ev.values[chosen])
            order = np.argsort(-ev.values)
            item = {
                "id": gid, "torn": int(row["torn"]), "costat": key,
                "opcions": len(ev.actions), "triada": ev.actions[chosen].label,
                "millor": ev.actions[best].label, "valor_millor": round(v_best, 2),
                "valor_triada": round(v_chosen, 2), "perdua": round(v_best - v_chosen, 2),
                "precisio": round(move_accuracy(v_best, v_chosen), 2),
                "posicio": int(np.where(order == chosen)[0][0]) + 1,
                "es_la_millor": chosen == best or abs(v_best - v_chosen) < 1e-9,
            }
            if detail is not None:
                item.update(detail(pst, key, ev, chosen, best, row))
            out.append(item)
    return out


def _init(learn: bool = False):
    global _MODEL, LEARN
    LEARN = learn
    _MODEL = load_model()
    _MODEL[0].set_param({"nthread": 1})   # un fil per procés: XGBoost per defecte els fa servir tots


def _work(item):
    gid, log = item
    try:
        return evaluate_game(gid, log, _MODEL), None
    except Exception as exc:  # noqa: BLE001 - una partida rara no ha d'aturar-ho tot
        return [], f"{gid}: {exc.__class__.__name__}: {exc}"


def load_logs(ids: set) -> dict:
    logs = {}
    for fmt in FORMATS:
        path = DATA / "replays" / f"{fmt}.jsonl.gz"
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                rid = line[8:8 + 60].split('"', 1)[0]
                if rid in ids and rid not in logs:
                    logs[rid] = json.loads(line)["log"]
    return logs


def run(max_games: int | None, workers: int) -> pd.DataFrame:
    g = pd.read_parquet(DATA / "dataset" / "partides.parquet")
    g = g[g["apte"] & g["particio"].isin(["validacio", "prova"])].sort_values("inici")
    if max_games:
        g = g.sample(n=min(max_games, len(g)), random_state=2026)
    logs = load_logs(set(g["id"]))
    items = [(gid, logs[gid]) for gid in g["id"] if gid in logs]
    print(f"  {len(items)} partides, {workers} processos")
    t0, rows, errors = time.time(), [], []
    with ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(LEARN,)) as pool:
        for i, (res, err) in enumerate(pool.map(_work, items, chunksize=8), start=1):
            rows.extend(res)
            if err:
                errors.append(err)
            if i % 250 == 0:
                print(f"  {i}/{len(items)} partides ({time.time() - t0:.0f} s)")
    print(f"  {len(rows)} decisions en {time.time() - t0:.0f} s; {len(errors)} partides amb error")
    for e in errors[:5]:
        print("   ", e)
    d = pd.DataFrame(rows)
    OUT_PRIVATE.mkdir(parents=True, exist_ok=True)
    d.to_parquet(OUT_PRIVATE / DECISIONS, index=False)
    return d, len(errors)


def analyse(d: pd.DataFrame, n_errors: int) -> dict:
    from scipy.stats import spearmanr

    g = pd.read_parquet(DATA / "dataset" / "partides.parquet").set_index("id")
    per = []
    for (gid, side), x in d.groupby(["id", "costat"]):
        info = g.loc[gid]
        opp = "p2" if side == "p1" else "p1"
        per.append({"id": gid, "costat": side, "rating": info[f"rating_{side}"],
                    "rating_rival": info[f"rating_{opp}"], "guanya": info["guanyador"] == side,
                    "bot": bool(info[f"bot_{side}"]), "decisions": len(x),
                    "precisio": game_accuracy(list(x["precisio"]), [1.0] * len(x)),
                    "perdua_mitjana": x["perdua"].mean(), "encerts": x["es_la_millor"].mean(),
                    # com a l'informe de partida: la millor opció o una a menys de mig punt
                    "encerts_05": (x["perdua"] < 0.5).mean()})
    a = pd.DataFrame(per)
    a = a[a["decisions"] >= 3]
    humans = a[~a["bot"]]

    def rho(df, col):
        x = df.dropna(subset=["rating", col])
        r = spearmanr(x["rating"], x[col])
        return {"rho": round(float(r.statistic), 4), "p": float(r.pvalue), "n": int(len(x))}

    def regression(df, col):
        x = df.dropna(subset=["rating", "rating_rival", col])
        X = np.column_stack([np.ones(len(x)), (x["rating"] - 1250) / 100,
                             (x["rating_rival"] - 1250) / 100, x["guanya"].astype(float)])
        yv = x[col].to_numpy(dtype=float)
        beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
        res = yv - X @ beta
        se = np.sqrt(np.diag(res @ res / (len(x) - 4) * np.linalg.inv(X.T @ X)))
        return {"n": int(len(x)), "per_100_rating_propi": [round(float(beta[1]), 3), round(float(1.96 * se[1]), 3)],
                "per_100_rating_rival": [round(float(beta[2]), 3), round(float(1.96 * se[2]), 3)],
                "guanyar": [round(float(beta[3]), 3), round(float(1.96 * se[3]), 3)]}

    bins = [0, 1100, 1200, 1300, 1400, 10_000]
    names = ["<1100", "1100-1199", "1200-1299", "1300-1399", "≥1400"]
    a["franja"] = pd.cut(a["rating"], bins=bins, labels=names, right=False)
    by_band = (a.dropna(subset=["franja"]).groupby("franja", observed=True)
               .agg(n=("precisio", "size"), precisio=("precisio", "mean"), perdua=("perdua_mitjana", "mean"),
                    encerts=("encerts", "mean"), guanya=("guanya", "mean")).round(3))
    res = {
        "generat": time.strftime("%Y-%m-%d %H:%M"),
        "partides": int(d["id"].nunique()), "decisions": int(len(d)), "partides_amb_error": n_errors,
        "jugadors_partida": int(len(a)),
        "opcions_mitjanes": round(float(d["opcions"].mean()), 2),
        "fraccio_millor_opcio": round(float(d["es_la_millor"].mean()), 4),
        "fraccio_millor_opcio_05": round(float((d["perdua"] < 0.5).mean()), 4),
        "perdua_mitjana": round(float(d["perdua"].mean()), 3),
        "spearman": {name: {col: rho(df, col) for col in ("precisio", "perdua_mitjana", "encerts")}
                     for name, df in (("tots", a), ("guanyadors", a[a["guanya"]]),
                                      ("perdedors", a[~a["guanya"]]), ("persones", humans))},
        "regressio": {f"{who}_{col}": regression(df, col) for who, df in (("tots", a), ("persones", humans))
                      for col in ("precisio", "encerts", "perdua_mitjana")},
        "per_franja": by_band.reset_index().to_dict("records"),
        "per_franja_i_resultat": {col: band_by_result(a, col) for col in ("encerts", "precisio")},
        "guanyador_vs_perdedor": a.groupby("guanya")[["precisio", "perdua_mitjana", "encerts"]].mean().round(3)
                                   .reset_index().to_dict("records"),
        "bot_vs_persona": a.groupby("bot")[["precisio", "perdua_mitjana", "encerts", "encerts_05"]].mean().round(3)
                            .reset_index().to_dict("records"),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str),
                                            encoding="utf-8")
    write_markdown(res)
    return res


def write_markdown(r: dict) -> None:
    lich = json.loads((ROOT / "results" / "precisio" / "resultats.json").read_text(encoding="utf-8"))

    def fmt(x):
        return f"{x['rho']:+.3f} (p={x['p']:.1g}, n={x['n']})"

    L = ["# Precisió real de les decisions (acció triada contra les alternatives)", "",
         f"Generat {r['generat']} amb `python -m aprenentatge.qualitat`. {r['partides']} partides de "
         f"validació i prova (no vistes pel model), {r['decisions']} decisions jutjades "
         f"({r['opcions_mitjanes']:.1f} opcions de mitjana), {r['jugadors_partida']} jugadors-partida "
         f"amb 3 decisions o més. Partides amb error del simulador: {r['partides_amb_error']}.", "",
         f"Els jugadors trien l'opció que el simulador considera millor el {r['fraccio_millor_opcio']:.0%} "
         f"de les vegades; pèrdua mitjana {r['perdua_mitjana']:.1f} punts de Win% per decisió.", "",
         "## Validació amb el rànquing, controlant el resultat i el rival", "",
         "Regressió: mètrica ~ rànquing propi + rànquing del rival + ha guanyat (coeficient ± IC 95%).", "",
         "| Mètrica | n | +100 de rànquing propi | Guanyar |", "|---|---|---|---|"]
    for k, v in r["regressio"].items():
        L.append(f"| {k.replace('_', ' ')} | {v['n']} | {v['per_100_rating_propi'][0]:+.3f} ± "
                 f"{v['per_100_rating_propi'][1]:.3f} | {v['guanyar'][0]:+.2f} ± {v['guanyar'][1]:.2f} |")
    lr = lich["regressio"]
    L += ["", "Per comparar, la precisió de Lichess copiada tal qual (results/precisio): "
          f"{lr['tots_precisio']['per_100_rating_propi'][0]:+.2f} ± {lr['tots_precisio']['per_100_rating_propi'][1]:.2f} "
          f"per cada 100 de rànquing i {lr['tots_precisio']['guanyar'][0]:+.1f} per guanyar.", "",
          "## Correlació de Spearman amb el rànquing", "",
          "| Grup | Precisió | Pèrdua mitjana | Encerts |", "|---|---|---|---|"]
    for k, v in r["spearman"].items():
        L.append(f"| {k} | {fmt(v['precisio'])} | {fmt(v['perdua_mitjana'])} | {fmt(v['encerts'])} |")
    L += ["", "## Per franja de rànquing", "",
          "| Franja | Jugadors-partida | Precisió | Pèrdua per decisió | Tria la millor | Guanya |",
          "|---|---|---|---|---|---|"]
    for b in r["per_franja"]:
        L.append(f"| {b['franja']} | {b['n']} | {b['precisio']:.1f} | {b['perdua']:.2f} | "
                 f"{b['encerts']:.0%} | {b['guanya']:.0%} |")
    L += ["", "## Guanyadors i perdedors · bots i persones", "", "| Grup | Precisió | Pèrdua | Encerts |",
          "|---|---|---|---|"]
    for b in r["guanyador_vs_perdedor"]:
        L.append(f"| {'guanyador' if b['guanya'] else 'perdedor'} | {b['precisio']:.1f} | "
                 f"{b['perdua_mitjana']:.2f} | {b['encerts']:.0%} |")
    for b in r["bot_vs_persona"]:
        L.append(f"| {'bot' if b['bot'] else 'persona'} | {b['precisio']:.1f} | "
                 f"{b['perdua_mitjana']:.2f} | {b['encerts']:.0%} |")
    (RESULTS / "resultats.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Precisió real de les decisions")
    ap.add_argument("--max", type=int, default=None, help="nombre màxim de partides (mostra aleatòria)")
    ap.add_argument("--processos", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--aprendre", action="store_true",
                    help="corregir el dany amb els cops vistos (agent/inferencia.py); escriu results/qualitat_apren/")
    ap.add_argument("--nomes-analisi", action="store_true",
                    help="no tornar a simular: refer l'anàlisi amb aprenentatge/dades/qualitat/decisions.parquet")
    args = ap.parse_args()
    global LEARN, RESULTS, DECISIONS
    if args.aprendre:
        LEARN, RESULTS, DECISIONS = True, ROOT / "results" / "qualitat_apren", "decisions_apren.parquet"
    if args.nomes_analisi:
        d = pd.read_parquet(OUT_PRIVATE / DECISIONS)
        prev = json.loads((RESULTS / "resultats.json").read_text(encoding="utf-8"))
        n_err = prev.get("partides_amb_error", 0)
    else:
        d, n_err = run(args.max, args.processos)
    r = analyse(d, n_err)
    print(json.dumps({k: r[k] for k in ("partides", "decisions", "fraccio_millor_opcio", "perdua_mitjana")},
                     ensure_ascii=False))
    print(json.dumps(r["regressio"], indent=1, ensure_ascii=False))
    for b in r["per_franja"]:
        print(b)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
