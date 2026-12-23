"""Error de l'estimador de dany, mesurat amb els cops reals de les repeticions.

Ús:  python -m aprenentatge.validar_dany [--max 5000]

Per a cada atac que toca el Pokémon rival, es compara la vida que li treu de veritat (el log
d'espectador la dona en percentatge) amb el dany que prediu l'estimador de l'agent amb el que
se sabia en aquell moment: espècies, millores, estat, clima i objecte i habilitat revelats.
Les estadístiques dels dos Pokémon no es veuen mai, així que es proven dos supòsits de punts:
- «agent»: el de l'estimador per al rival (SP_ASSUMED: 16 PS, 32 a atac, 32 a atac especial,
  8 a cada defensa), que és el que fa servir l'agent;
- «ofensiu típic»: atacant amb 32 a l'estadística d'atac i defensor amb 2 PS i 0 a les
  defenses, que és el repartiment més habitual dels equips del metajoc.

Es descarten els cops crítics, els que deixen el defensor a 0 (el dany real queda tallat),
els multicop, els que van a un substitut o els para Disguise, Ice Face o Focus Sash, i els
moviments de potència variable (aprenentatge/cops.py). Els cops amb Reflect, Light Screen o
Aurora Veil es compten a part. Els cops que debiliten es fan servir per mesurar si
l'estimador encerta quan un atac debilita.

També es mesura la correcció amb el que s'ha vist abans en el mateix combat
(agent/inferencia.py): el valor de n0 es tria amb les primeres 1.500 partides de la mostra i
el resultat es dona amb les següents.

Aquí es mesuren les fórmules, amb els mateixos punts per a tothom: el que sol portar cada espècie
(agent/perfil.py), que fa servir l'informe, es mesura a aprenentatge/perfil_especie.py.

Escriu results/dany/resultats.md, resultats.json i dispersio.png (dades agregades).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import agent.estimator as estimator
from agent import dex
from agent.estimator import RANDOM_ROLL_MEAN, _damage, damage_fraction
from agent.inferencia import Calibrador, mon_key
from aprenentatge import simulador
from aprenentatge.construir_dataset import read_replays
from aprenentatge.cops import Hit, HitTracker

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "dany"
FORMATS = ["gen9championsbssregmd", "gen9championsbssregmc", "gen9championsbssregmb"]
TYPICAL_ATT = {"hp": 2, "atk": 32, "def": 0, "spa": 32, "spd": 0, "spe": 32}
TYPICAL_DEF = {"hp": 2, "atk": 32, "def": 0, "spa": 32, "spd": 0, "spe": 32}
# Moviments amb potència o estadística especials que l'estimador té en compte des del 19-12-2026.
# Per a aquests es guarda també la predicció d'abans (com un atac normal del seu tipus).
SPECIAL_MOVES = ("bodypress", "foulplay", "knockoff", "lastrespects", "weatherball")


def _with_sp(v, sp: dict):
    base = dex.species(v.species)
    if not base:
        return v
    stats = {s: dex.stat_value(base["baseStats"][s], sp[s], s) for s in sp}
    return dataclasses.replace(v, stats=stats)


PRIOR_GRID = (0.5, 1.0, 2.0, 4.0)


def hit_record(h: Hit, calibrators: dict) -> dict | None:
    """Fila d'un cop net: dany real, previst amb els dos supòsits i previst amb la correcció
    del que s'ha vist abans en aquest combat (agent/inferencia.py) per a cada n0. Primer es
    prediu i després s'aprèn d'aquest cop."""
    if not h.clean:
        return None
    mv = dex.move(h.move)
    real = h.real
    out = {"moviment": h.move, "categoria": mv["category"], "atacant": h.att.species,
           "defensor": h.dfn.species, "ps_abans": h.hp_before, "real": real,
           "debilita": h.hp_after <= 0, "pantalla": bool(h.screens)}
    out["pred_agent"] = damage_fraction(h.att, h.dfn, h.move, h.weather)
    try:
        estimator.EFFECTS_23_12 = False        # l'estimador sense els efectes del 23-12
        out["pred_20_12"] = damage_fraction(h.att, h.dfn, h.move, h.weather)
        estimator.ABILITIES_20_12 = False      # ni les habilitats i objectes del 20-12
        out["pred_19_12"] = damage_fraction(h.att, h.dfn, h.move, h.weather)
    finally:
        estimator.ABILITIES_20_12 = estimator.EFFECTS_23_12 = True
    if dex.to_id(h.move) in SPECIAL_MOVES:
        hits = mv["multihit"] or 1
        out["pred_abans"] = _damage(h.att, h.dfn, mv["type"], mv["basePower"], mv["category"] == "Physical",
                                    h.weather, hits, move_id=None)
    out["pred_tipic"] = damage_fraction(_with_sp(h.att, TYPICAL_ATT), _with_sp(h.dfn, TYPICAL_DEF),
                                        h.move, h.weather)
    ak, dk, phys = mon_key(h.att_key, h.att_species), mon_key(h.dfn_key, h.dfn_species), h.physical
    out["vistos_abans"] = 0
    for n0, cal in calibrators.items():
        out["vistos_abans"] = max(out["vistos_abans"], cal._off.get((ak, phys), [0, 0])[1]
                                  + cal._def.get((dk, phys), [0, 0])[1])
        out[f"pred_inf_{n0:g}"] = out["pred_agent"] * cal.correction(ak, dk, phys)
        cal.observe(ak, dk, phys, out["pred_agent"], real, h.hp_before)
    return out


def game_hits(log: str) -> list[dict]:
    rows = []
    calibrators = {n0: Calibrador(n0) for n0 in PRIOR_GRID}

    def on_hit(h):
        r = hit_record(h, calibrators)
        if r:
            rows.append(r)

    tracker = HitTracker(on_hit)
    for line in log.split("\n"):
        tracker.feed(line)
    tracker.close()
    return rows


ROLLS = np.linspace(0.85, 1.0, 16)      # variació aleatòria del dany, sobre el màxim


def p_ko_rolls(pred: pd.Series, hp: pd.Series) -> np.ndarray:
    """Probabilitat de KO amb la variació aleatòria del dany (sense crítics, que aquí no hi
    són): la fracció dels 16 valors, del 85% al 100% del màxim, que arriben als PS que tenia.
    És el que fa el simulador des del 20-12-2026 (aprenentatge/simulador.py, _outcomes)."""
    top = pred.to_numpy()[:, None] / RANDOM_ROLL_MEAN * ROLLS[None, :]
    return (top >= hp.to_numpy()[:, None] - 1e-9).mean(axis=1)


def summary(d: pd.DataFrame, col: str) -> dict:
    x = d[~d["debilita"]]
    err = x["real"] - x[col]
    ratio = np.log(np.clip(x["real"], 1e-3, None) / np.clip(x[col], 1e-3, None))
    ko = d[d["real"] > 0]
    pred_ko = ko[col] >= ko["ps_abans"]
    real_ko = ko["debilita"].to_numpy(dtype=float)
    brier_det = float(((pred_ko.to_numpy(dtype=float) - real_ko) ** 2).mean()) if len(ko) else float("nan")
    brier_rolls = float(((p_ko_rolls(ko[col], ko["ps_abans"]) - real_ko) ** 2).mean()) if len(ko) else float("nan")
    return {"cops": int(len(x)), "error_absolut_mitja": round(float(err.abs().mean()) * 100, 2),
            "brier_ko_determinista": round(brier_det, 4), "brier_ko_rolls": round(brier_rolls, 4),
            "biaix_mitja": round(float(err.mean()) * 100, 2),
            "rati_mediana": round(float(np.exp(ratio.median())), 3),
            "dins_10_punts": round(float((err.abs() <= 0.10).mean()), 3),
            "ko_cops": int(len(ko)),
            "ko_encert": round(float((pred_ko == ko["debilita"]).mean()), 3),
            "ko_previst_i_no": round(float((pred_ko & ~ko["debilita"]).sum() / max(1, pred_ko.sum())), 3),
            "ko_real_no_previst": round(float((~pred_ko & ko["debilita"]).sum() / max(1, ko["debilita"].sum())), 3)}


def plot(d: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    x = d[~d["debilita"] & ~d["pantalla"]]
    fig, axes = plt.subplots(1, 2, figsize=(9, 4), sharey=True)
    for ax, (col, title) in zip(axes, (("pred_agent", "Supòsit de l'agent"), ("pred_tipic", "Repartiment ofensiu típic"))):
        h = ax.hist2d(np.clip(x[col], 0, 1) * 100, x["real"] * 100, bins=50, range=[[0, 100], [0, 100]],
                      cmap="Blues", cmin=1)
        ax.plot([0, 100], [0, 100], color="#444", linestyle="--", linewidth=1)
        ax.set_title(title)
        ax.set_xlabel("Dany previst (% dels PS)")
    axes[0].set_ylabel("Dany real (% dels PS)")
    fig.tight_layout()
    fig.savefig(OUT / "dispersio.png", dpi=150)
    plt.close(fig)


TUNING_GAMES = 1500


def fixed_points() -> None:
    """Els mateixos punts per a tothom, sense el perfil de cada espècie."""
    simulador.SIM_OPTIONS["perfil"] = False


def run(games, workers: int) -> pd.DataFrame:
    with ProcessPoolExecutor(workers, initializer=fixed_points) as pool:
        return pd.DataFrame([r for rows in pool.map(game_hits, [g["log"] for g in games], chunksize=40) for r in rows])


def compare(d: pd.DataFrame, before: str, after: str) -> dict:
    """Els cops on canvia la predicció, i tots, amb l'estimador d'abans i amb el d'ara."""
    d = d[~d["pantalla"]]
    changed = d[(d[after] / d[before].clip(lower=1e-9) - 1).abs() > 0.03]       # més que l'arrodoniment
    return {"cops_afectats": int(len(changed)), "fraccio_afectats": round(len(changed) / max(1, len(d)), 3),
            "abans": summary(changed, before), "ara": summary(changed, after),
            "tots_abans": summary(d, before), "tots_ara": summary(d, after)}


def compare_table(r: dict, names: tuple[str, str]) -> list[str]:
    out = ["| Cops | Estimador | Error absolut mitjà | Biaix | Dins ±10 punts | Encert de KO "
           "| Brier del KO (sí/no) | Brier del KO (amb rolls) |", "|---|---|---|---|---|---|---|---|"]
    for grp, a, n in (("on canvia", r["abans"], r["ara"]), ("tots", r["tots_abans"], r["tots_ara"])):
        for lab, s in zip(names, (a, n)):
            out.append(f"| {grp} | {lab} | {s['error_absolut_mitja']} | {s['biaix_mitja']:+} | "
                       f"{s['dins_10_punts']:.0%} | {s['ko_encert']:.0%} | {s['brier_ko_determinista']} | "
                       f"{s['brier_ko_rolls']} |")
    return out


def main():
    ap = argparse.ArgumentParser(description="Error de l'estimador de dany amb cops reals")
    ap.add_argument("--max", type=int, default=6000, help="partides de prova (mostra aleatòria)")
    ap.add_argument("--processos", type=int, default=12)
    args = ap.parse_args()
    games = [r for fmt in FORMATS for r in read_replays(fmt)]
    random.Random(0).shuffle(games)
    # Les primeres partides de la mostra serveixen per triar n0; la resta, per mesurar.
    tune = run(games[:TUNING_GAMES], args.processos)
    t = tune[~tune["pantalla"] & (tune["vistos_abans"] > 0)]
    tuning = {f"{n0:g}": summary(t, f"pred_inf_{n0:g}")["error_absolut_mitja"] for n0 in PRIOR_GRID}
    best = min(tuning, key=tuning.get)
    print(f"  ajust de n0 ({TUNING_GAMES} partides): {tuning} → {best}")
    games = games[TUNING_GAMES:TUNING_GAMES + args.max]
    d = run(games, args.processos)
    d["pred_inf"] = d[f"pred_inf_{best}"]
    OUT.mkdir(parents=True, exist_ok=True)
    plot(d)
    cols = ("pred_agent", "pred_tipic", "pred_inf")
    groups = {"sense pantalles": d[~d["pantalla"]], "amb pantalles": d[d["pantalla"]],
              "sense pantalles, amb cops previs": d[~d["pantalla"] & (d["vistos_abans"] > 0)],
              "físics": d[(d["categoria"] == "Physical") & ~d["pantalla"]],
              "especials": d[(d["categoria"] == "Special") & ~d["pantalla"]]}
    res = {"partides": len(games), "cops": int(len(d)), "partides_ajust": TUNING_GAMES,
           "ajust_n0_error_absolut": tuning, "n0": float(best),
           "grups": {g: {c: summary(x, c) for c in cols} for g, x in groups.items()}}
    res["habilitats_20_12"] = compare(d, "pred_19_12", "pred_20_12")
    res["efectes_23_12"] = compare(d, "pred_20_12", "pred_agent")
    special = d[d["moviment"].map(dex.to_id).isin(SPECIAL_MOVES) & ~d["pantalla"]] if "pred_abans" in d else d.iloc[:0]
    res["moviments_especials"] = {
        m: {"abans": summary(x, "pred_abans"), "ara": summary(x, "pred_agent")}
        for m, x in special.groupby(special["moviment"].map(dex.to_id)) if len(x) >= 20}
    (OUT / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    L = ["# Error de l'estimador de dany amb cops reals", "",
         f"Generat amb `python -m aprenentatge.validar_dany`: {res['partides']} partides de prova, "
         f"{res['cops']} cops que toquen (n0 = {best} triat amb {TUNING_GAMES} partides més).",
         "Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.",
         "«Agent + inferència»: el supòsit de l'agent corregit amb els cops vistos abans en el mateix combat",
         "(agent/inferencia.py). «Amb cops previs»: l'atacant o el defensor ja havien participat en un cop net.", "",
         "| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for grp, sub in res["grups"].items():
        for c, lab in (("pred_agent", "agent"), ("pred_tipic", "ofensiu típic"), ("pred_inf", "agent + inferència")):
            s = sub[c]
            L.append(f"| {grp} | {lab} | {s['cops']} | {s['error_absolut_mitja']} | {s['biaix_mitja']:+} | "
                     f"{s['rati_mediana']} | {s['dins_10_punts']:.0%} | {s['ko_encert']:.0%} | "
                     f"{s['ko_previst_i_no']:.0%} | {s['ko_real_no_previst']:.0%} |")
    h20 = res["habilitats_20_12"]
    L += ["", "## Habilitats i objectes afegits el 20-12-2026", "",
          "Huge Power, Tough Claws, Parental Bond, Protean, Solar Power, Technician, Fur Coat, Thick Fat,",
          "Fluffy, Filter, Aura Guard, les baies que redueixen el dany i unes quantes més. Primer, només els cops",
          f"on canvia la predicció ({h20['cops_afectats']}, el {h20['fraccio_afectats']:.0%} dels cops sense pantalles);",
          "després, tots els cops sense pantalles.", "", *compare_table(h20, ("19-12", "20-12"))]
    h23 = res["efectes_23_12"]
    L += ["", "## Efectes afegits el 23-12-2026", "",
          "Camps, moviments de potència variable, Blaze, Torrent i semblants, Sheer Force, Hustle, la neu, la",
          f"sorra... La predicció canvia en {h23['cops_afectats']} cops, el {h23['fraccio_afectats']:.0%}. Els moviments que",
          "fan un dany fix o que no es coneixia no hi són: els cops nets els descarten (aprenentatge/cops.py).", "",
          *compare_table(h23, ("20-12", "23-12"))]
    L += ["", "«Brier del KO»: error quadràtic mitjà de la probabilitat de KO prevista (0 és perfecte). «Sí/no»: KO si",
          "el dany mitjà arriba als PS, com feia el simulador fins al 19-12; «amb rolls»: la fracció dels 16 valors de",
          "dany que hi arriben, com fa ara."]
    if res["moviments_especials"]:
        L += ["", "## Moviments amb potència o estadística especials", "",
              "Abans del 19-12-2026 l'estimador els calculava com un atac normal del seu tipus "
              "(Body Press amb l'Atac, Knock Off sense el ×1,5, Last Respects a 50, Weather Ball Normal).", "",
              "| Moviment | Cops | Error absolut mitjà abans | Error absolut mitjà ara | Biaix abans | Biaix ara | Encert de KO abans | Encert de KO ara |",
              "|---|---|---|---|---|---|---|---|"]
        for m, r in res["moviments_especials"].items():
            a, n = r["abans"], r["ara"]
            L.append(f"| {m} | {n['cops']} | {a['error_absolut_mitja']} | {n['error_absolut_mitja']} | "
                     f"{a['biaix_mitja']:+} | {n['biaix_mitja']:+} | {a['ko_encert']:.0%} | {n['ko_encert']:.0%} |")
    (OUT / "resultats.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
