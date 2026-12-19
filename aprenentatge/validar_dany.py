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
moviments de potència variable. Els cops amb Reflect, Light Screen o Aurora Veil es compten a
part, perquè l'estimador no els té en compte. Els cops que debiliten es fan servir per mesurar
si l'estimador encerta quan un atac debilita.

Escriu results/dany/resultats.md, resultats.json i dispersio.png (dades agregades).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from agent import dex
from agent.estimator import damage_fraction
from aprenentatge.construir_dataset import read_replays
from aprenentatge.parser import Battle, _parse_hp, to_id
from aprenentatge.simulador import _weather, view

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "dany"
FORMATS = ["gen9championsbssregmd", "gen9championsbssregmc", "gen9championsbssregmb"]
SCREENS = {"reflect": "Physical", "lightscreen": "Special", "auroraveil": None}
BLOCKERS = ("Disguise", "Ice Face", "Focus Sash", "Substitute", "Sturdy")
TYPICAL_ATT = {"hp": 2, "atk": 32, "def": 0, "spa": 32, "spd": 0, "spe": 32}
TYPICAL_DEF = {"hp": 2, "atk": 32, "def": 0, "spa": 32, "spd": 0, "spe": 32}


def _with_sp(v, sp: dict):
    base = dex.species(v.species)
    if not base:
        return v
    stats = {s: dex.stat_value(base["baseStats"][s], sp[s], s) for s in sp}
    return dataclasses.replace(v, stats=stats)


class Hit:
    def __init__(self, b: Battle, att_key: str, dfn_key: str, move: str):
        a_side, d_side = b.sides[att_key], b.sides[dfn_key]
        self.att = view(b, att_key, a_side.active)
        self.dfn = view(b, dfn_key, d_side.active)
        self.weather = _weather(b)
        self.move = move
        self.hp_before = d_side.active.hp
        self.dfn_ident_side = dfn_key
        self.screens = [c for c in d_side.conditions if to_id(c) in SCREENS]
        self.crit = self.blocked = False
        self.hp_after: float | None = None
        self.n_damage = 0

    def record(self) -> dict | None:
        if self.hp_after is None or self.crit or self.blocked or self.n_damage != 1:
            return None
        mv = dex.move(self.move)
        if mv["basePower"] in (None, 0) or mv["multihit"]:
            return None
        real = self.hp_before - self.hp_after
        out = {"moviment": self.move, "categoria": mv["category"], "atacant": self.att.species,
               "defensor": self.dfn.species, "ps_abans": self.hp_before, "real": real,
               "debilita": self.hp_after <= 0, "pantalla": bool(self.screens)}
        out["pred_agent"] = damage_fraction(self.att, self.dfn, self.move, self.weather)
        out["pred_tipic"] = damage_fraction(_with_sp(self.att, TYPICAL_ATT), _with_sp(self.dfn, TYPICAL_DEF),
                                            self.move, self.weather)
        return out


def game_hits(log: str) -> list[dict]:
    b = Battle()
    rows, pending = [], None

    def close():
        nonlocal pending
        if pending is not None:
            r = pending.record()
            if r:
                rows.append(r)
        pending = None

    for line in log.split("\n"):
        if not line.startswith("|"):
            continue
        parts = line.split("|")[1:]
        cmd = parts[0] if parts else ""
        if not cmd.startswith("-"):
            close()
        if cmd == "move" and len(parts) >= 4 and not any(p.startswith("[from]") for p in parts[4:]):
            att_key, tgt = parts[1][:2], parts[3]
            mv = dex.move(to_id(parts[2]))
            dfn_key = "p2" if att_key == "p1" else "p1"
            if (mv and mv["category"] != "Status" and tgt[:2] == dfn_key and "[miss]" not in parts
                    and b.sides[att_key].active and b.sides[dfn_key].active):
                try:
                    pending = Hit(b, att_key, dfn_key, mv["name"])
                except Exception:
                    pending = None
        elif pending is not None:
            if cmd == "-crit":
                pending.crit = True
            elif cmd in ("-activate", "-enditem", "-start", "-block", "-immune") and any(x in line for x in BLOCKERS):
                pending.blocked = True
            elif cmd == "-damage" and parts[1][:2] == pending.dfn_ident_side and not any(
                    p.startswith("[from]") for p in parts[3:]):
                pending.hp_after = _parse_hp(parts[2])[0]
                pending.n_damage += 1
        b.feed(line)
    close()
    return rows


def summary(d: pd.DataFrame, col: str) -> dict:
    x = d[~d["debilita"]]
    err = x["real"] - x[col]
    ratio = np.log(np.clip(x["real"], 1e-3, None) / np.clip(x[col], 1e-3, None))
    ko = d[d["real"] > 0]
    pred_ko = ko[col] >= ko["ps_abans"]
    return {"cops": int(len(x)), "error_absolut_mitja": round(float(err.abs().mean()) * 100, 2),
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


def main():
    ap = argparse.ArgumentParser(description="Error de l'estimador de dany amb cops reals")
    ap.add_argument("--max", type=int, default=6000, help="partides com a màxim (mostra aleatòria)")
    args = ap.parse_args()
    games = [r for fmt in FORMATS for r in read_replays(fmt)]
    random.Random(0).shuffle(games)
    games = games[: args.max]
    rows = []
    for i, g in enumerate(games, 1):
        rows += game_hits(g["log"])
        if i % 1000 == 0:
            print(f"  {i}/{len(games)} partides, {len(rows)} cops", flush=True)
    d = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    plot(d)
    res = {"partides": len(games), "cops": int(len(d)),
           "sense_pantalla": {c: summary(d[~d["pantalla"]], c) for c in ("pred_agent", "pred_tipic")},
           "amb_pantalla": {c: summary(d[d["pantalla"]], c) for c in ("pred_agent", "pred_tipic")},
           "per_categoria": {cat: {c: summary(d[(d["categoria"] == cat) & ~d["pantalla"]], c)
                                   for c in ("pred_agent", "pred_tipic")} for cat in ("Physical", "Special")}}
    (OUT / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    L = ["# Error de l'estimador de dany amb cops reals", "",
         f"Generat amb `python -m aprenentatge.validar_dany`: {res['partides']} partides, {res['cops']} cops que toquen.",
         "Error en punts de % de PS (real − previst), sense crítics ni cops que debiliten.", "",
         "| Grup | Supòsit | Cops | Error absolut mitjà | Biaix | Real / previst (mediana) | Dins ±10 punts | Encert de KO | KO previst que no ho és | KO real no previst |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for grp, sub in (("sense pantalles", res["sense_pantalla"]), ("amb pantalles", res["amb_pantalla"]),
                     ("físics", res["per_categoria"]["Physical"]), ("especials", res["per_categoria"]["Special"])):
        for c, lab in (("pred_agent", "agent"), ("pred_tipic", "ofensiu típic")):
            s = sub[c]
            L.append(f"| {grp} | {lab} | {s['cops']} | {s['error_absolut_mitja']} | {s['biaix_mitja']:+} | "
                     f"{s['rati_mediana']} | {s['dins_10_punts']:.0%} | {s['ko_encert']:.0%} | "
                     f"{s['ko_previst_i_no']:.0%} | {s['ko_real_no_previst']:.0%} |")
    (OUT / "resultats.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
