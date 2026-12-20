"""Genera les figures de la memòria a memoria/figures/.

Ús: .venv\\Scripts\\python.exe memoria/font/figures.py
Les dades surten dels fitxers del projecte (results/, aprenentatge/dades/index/), no s'escriuen a mà.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "memoria" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "Times New Roman",
    "font.size": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})
INK = "#222222"
QUIET = "#666666"
EDGE = "#444444"
ACCENT = "#1f5fa8"
FILL = "#e8eef7"
FILL2 = "#f3f3f3"


# ------------------------------------------------------------------ helpers de diagrama

def box(ax, x, y, w, h, title, lines=(), fill="white", edge=EDGE, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                linewidth=1.1, edgecolor=edge, facecolor=fill))
    ty = y + h - 0.28
    ax.text(x + w / 2, ty, title, ha="center", va="center", fontsize=11.5,
            fontweight="bold" if bold else "normal", color=INK)
    for i, line in enumerate(lines):
        ax.text(x + w / 2, ty - 0.32 * (i + 1) - 0.05, line, ha="center", va="center", fontsize=9.5, color=QUIET)


def arrow(ax, x1, y1, x2, y2, label=None, dy=0.12, both=False, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="<|-|>" if both else style,
                                 mutation_scale=11, linewidth=1.0, color=EDGE, linestyle=ls))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + dy, label, ha="center", va="bottom", fontsize=9, color=QUIET)


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


# ------------------------------------------------------------------ 1. Vision Board

def vision_board():
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(ROOT / "memoria" / "Product-Vision-Board-TFG.pdf"))
    pdf[0].render(scale=2.2).to_pil().save(OUT / "fig_vision_board.png")


# ------------------------------------------------------------------ 2. Arquitectura

def arquitectura():
    fig, ax = canvas(10, 6.2)
    # Màquina local
    ax.add_patch(FancyBboxPatch((0.2, 0.25), 9.6, 5.7, boxstyle="round,pad=0.02,rounding_size=0.12",
                                linewidth=1, edgecolor=QUIET, facecolor="none", linestyle="--"))
    ax.text(0.45, 5.7, "Ordinador local (Windows)", fontsize=10, color=QUIET, va="center")

    box(ax, 0.5, 3.85, 2.25, 1.45, "Servidor web", ["client i informes", "pont al joc · 8080"])
    box(ax, 3.85, 3.85, 2.3, 1.45, "Servidor Showdown", ["Node.js 22 portable", "mod Champions · 8000"], fill=FILL)
    box(ax, 7.25, 3.85, 2.25, 1.45, "Agent (Python)", ["HeuristicAgent", "poke-env 0.16.1"], fill=FILL)
    box(ax, 0.5, 1.95, 2.25, 1.3, "Avaluació", ["tournament.py", "IC 95% de Wilson"])
    box(ax, 3.85, 1.95, 2.3, 1.3, "Dades Champions", ["export_dex.js", "champions_dex.json"])
    box(ax, 7.25, 1.95, 2.25, 1.3, "Estimador de dany", ["View · damage_fraction", "best_damage"])
    box(ax, 0.5, 0.45, 9.0, 1.05, "Fitxers", ["traces/ · replays/ · informes/ · results/ · aprenentatge/dades/ (repeticions)"], fill=FILL2)

    arrow(ax, 2.75, 4.45, 3.85, 4.45, "WebSocket", dy=0.08, both=True)
    arrow(ax, 6.15, 4.45, 7.25, 4.45, "WebSocket", dy=0.08, both=True)
    arrow(ax, 8.375, 3.85, 8.375, 3.25)
    arrow(ax, 5.0, 3.85, 5.0, 3.25)
    ax.text(5.1, 3.55, "exporta el mod", fontsize=8.5, color=QUIET, va="center")
    arrow(ax, 6.15, 2.6, 7.25, 2.6, "JSON", dy=0.08)
    arrow(ax, 2.6, 3.25, 3.95, 3.85)
    ax.text(2.95, 3.72, "combats", fontsize=8.5, color=QUIET, va="center", ha="right")
    arrow(ax, 1.625, 1.95, 1.625, 1.5)
    arrow(ax, 8.375, 1.95, 8.375, 1.5)

    # Font de dades externa
    ax.text(5.0, 6.05, "replay.pokemonshowdown.com  →  descarregar_replays.py  →  aprenentatge/dades/",
            ha="center", fontsize=9.5, color=ACCENT)
    fig.savefig(OUT / "fig_arquitectura.png")
    plt.close(fig)


# ------------------------------------------------------------------ 3. Seqüència d'un torn

def sequencia():
    fig, ax = canvas(10, 6.4)
    actors = [("Servidor\nShowdown", 1.0), ("poke-env\n(Player)", 3.4), ("HeuristicAgent", 5.8), ("Estimador", 8.4)]
    top = 5.9
    for name, x in actors:
        ax.add_patch(FancyBboxPatch((x - 0.85, top - 0.25), 1.7, 0.65, boxstyle="round,pad=0.02,rounding_size=0.06",
                                    linewidth=1.1, edgecolor=EDGE, facecolor=FILL))
        ax.text(x, top + 0.07, name, ha="center", va="center", fontsize=10, fontweight="bold", color=INK)
        ax.plot([x, x], [0.3, top - 0.25], color=QUIET, linewidth=0.8, linestyle="--")

    steps = [
        (1.0, 3.4, "|request| amb l'estat del torn", 5.15),
        (3.4, 5.8, "choose_move(battle)", 4.6),
        (5.8, 8.4, "view_own / view_opponent", 4.05),
        (8.4, 5.8, "estadístiques estimades", 3.6),
        (5.8, 8.4, "best_damage(rival → nosaltres)", 3.1),
        (5.8, 8.4, "damage_fraction per acció", 2.6),
        (5.8, 3.4, "ordre amb millor puntuació", 1.5),
        (3.4, 1.0, "/choose move N | switch N", 0.95),
    ]
    for x1, x2, label, y in steps:
        dashed = x2 < x1 and label.startswith("estad")
        arrow(ax, x1, y, x2, y, label, dy=0.06, ls="--" if dashed else "-")
    ax.add_patch(FancyBboxPatch((5.95, 1.85), 1.65, 0.55, boxstyle="round,pad=0.02,rounding_size=0.05",
                                linewidth=1, edgecolor=ACCENT, facecolor="white"))
    ax.text(6.775, 2.12, "puntua i ordena;\ndesa la traça", ha="center", va="center", fontsize=8.8, color=ACCENT)
    fig.savefig(OUT / "fig_sequencia_torn.png")
    plt.close(fig)


# ------------------------------------------------------------------ 4. Procés de dades

def pipeline():
    fig, ax = canvas(10, 3.6)
    y, h, w = 1.6, 1.35, 1.75
    xs = [0.2, 2.15, 4.1, 6.05, 8.0]
    items = [
        ("search.json", ["cerca per format", "51 per pàgina, before="], "white"),
        ("Índex", ["id, data, jugadors,", "rànquing (.jsonl)"], FILL),
        ("Descàrrega", ["/<id>.json amb el log", "primer rànquing alt"], "white"),
        ("Repeticions", ["jsonl.gz per format", "blocs gzip complets"], FILL),
        ("Classificació", ["rànquing per format", "sense bots → PRO"], "white"),
    ]
    for x, (t, lines, fill) in zip(xs, items):
        box(ax, x, y, w, h, t, lines, fill=fill)
    for a, b in zip(xs, xs[1:]):
        arrow(ax, a + w, y + h / 2, b, y + h / 2)
    ax.text(5.0, 0.95, "Previst: parser de logs → estadístiques d'ús i model del rival → dades d'entrenament",
            ha="center", fontsize=10, color=ACCENT)
    ax.text(5.0, 0.45, "3 peticions/s com a màxim, reintents amb espera exponencial, es pot aturar i reprendre",
            ha="center", fontsize=9.5, color=QUIET)
    fig.savefig(OUT / "fig_pipeline_dades.png")
    plt.close(fig)


# ------------------------------------------------------------------ 5. Resultats del torneig

def resultats():
    data = json.loads((ROOT / "results" / "resultats.json").read_text(encoding="utf-8"))["resum"]
    names = {"Aleatori": "Aleatori", "MaxPotencia": "Màxima potència", "HeuristicPokeEnv": "Heurístic de poke-env"}
    fig, ax = plt.subplots(figsize=(7, 2.8))
    for i, r in enumerate(data):
        lo, hi = r["ic95"]
        ax.plot([lo * 100, hi * 100], [i, i], color=EDGE, linewidth=1.4)
        ax.plot([lo * 100, lo * 100], [i - 0.12, i + 0.12], color=EDGE, linewidth=1.4)
        ax.plot([hi * 100, hi * 100], [i - 0.12, i + 0.12], color=EDGE, linewidth=1.4)
        ax.plot(r["taxa"] * 100, i, "o", color=ACCENT, markersize=7)
        ax.text(hi * 100 + 1.2, i, f"{r['taxa']:.0%}  ({lo:.0%}–{hi:.0%})", va="center", fontsize=10)
    ax.axvline(50, color=QUIET, linestyle=":", linewidth=1)
    ax.set_yticks(range(len(data)), [names[r["rival"]] for r in data])
    ax.set_xlim(40, 112)
    ax.set_xticks(range(40, 101, 10))
    ax.set_xlabel("Percentatge de victòries de l'agent (100 combats per rival, IC 95% de Wilson)")
    ax.invert_yaxis()
    fig.savefig(OUT / "fig_resultats_torneig.png")
    plt.close(fig)


# ------------------------------------------------------------------ 6. Dataset per rànquing

def dataset():
    bot = re.compile(r"bot", re.IGNORECASE)
    formats = [
        ("gen9championsbssregmd", "BSS Reg M-D"),
        ("gen9championsbssregmc", "BSS Reg M-C"),
        ("gen9championsbssregmb", "BSS Reg M-B"),
        ("gen9championsvgc2026regmc", "VGC Reg M-C"),
        ("gen9championsvgc2026regmcbo3", "VGC Reg M-C Bo3"),
        ("gen9championsvgc2026regmb", "VGC Reg M-B"),
        ("gen9championsvgc2026regmbbo3", "VGC Reg M-B Bo3"),
    ]
    edges = [(0, 1, "sense rànquing"), (1, 1200, "<1200"), (1200, 1400, "1200–1399"), (1400, 1600, "1400–1599"),
             (1600, 10_000, "≥1600")]
    colors = ["#d9d9d9", "#c6d6ea", "#8fb0d6", "#4f81bd", "#1f4e8c"]
    rows = []
    for fid, label in formats:
        path = ROOT / "aprenentatge" / "dades" / "index" / f"{fid}.jsonl"
        if not path.exists():
            continue
        counts = [0] * len(edges)
        bots = 0
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            if any(bot.search(p or "") for p in r["players"]):
                bots += 1
                continue
            rating = r["rating"] or 0
            for k, (lo, hi, _) in enumerate(edges):
                if lo <= rating < hi:
                    counts[k] += 1
                    break
        rows.append((label, counts, bots))
    fig, ax = plt.subplots(figsize=(8, 3.8))
    for i, (label, counts, bots) in enumerate(rows):
        left = 0
        for k, c in enumerate(counts):
            ax.barh(i, c / 1000, left=left, color=colors[k], edgecolor="white", linewidth=0.6,
                    label=edges[k][2] if i == 0 else None)
            left += c / 1000
        ax.barh(i, bots / 1000, left=left, color="white", edgecolor=QUIET, hatch="///", linewidth=0.6,
                label="amb algun bot" if i == 0 else None)
        total = sum(counts) + bots
        ax.text(left + bots / 1000 + 3, i, f"{total:,}".replace(",", "."), va="center", fontsize=9.5)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlabel("Milers de repeticions públiques (BSS fins al 6-12-2026; VGC fins a l'1-12-2026)")
    ax.legend(ncol=3, fontsize=8.5, frameon=False, loc="lower right")
    fig.savefig(OUT / "fig_dataset_rankings.png")
    plt.close(fig)


# ------------------------------------------------------------------ 7. Model de victòria: calibratge

def calibracio():
    """Calibratge del model a la prova (M-D): la figura la genera aprenentatge.entrenar_victoria."""
    import shutil
    shutil.copyfile(ROOT / "results" / "model_victoria" / "calibracio.png", OUT / "fig_calibracio.png")


# ------------------------------------------------------------------ 8. Precisió: Lichess i real

BANDS = ["<1100", "1100-1199", "1200-1299", "1300-1399", "≥1400"]


def _band_lines(ax, rows, title, ylabel, scale=1.0):
    for won, color, lab in ((True, ACCENT, "Guanyadors"), (False, QUIET, "Perdedors")):
        pts = {r["franja"]: r for r in rows if r["guanya"] == won}
        xs = [i for i, b in enumerate(BANDS) if b in pts]
        ys = [pts[BANDS[i]]["mitjana"] * scale for i in xs]
        es = [1.96 * (pts[BANDS[i]]["error_tipic"] or 0) * scale for i in xs]
        ax.errorbar(xs, ys, yerr=es, marker="o", capsize=3, color=color, label=lab, linewidth=1.4)
    ax.set_xticks(range(len(BANDS)), BANDS, fontsize=8.5)
    ax.set_xlabel("Rànquing del jugador")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11)


def precisio():
    lich = json.loads((ROOT / "results" / "precisio" / "resultats.json").read_text(encoding="utf-8"))
    real = json.loads((ROOT / "results" / "qualitat" / "resultats.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.5))
    _band_lines(axes[0], lich["per_franja_i_resultat"], "Precisió a l'estil de Lichess", "Precisió (0–100)")
    _band_lines(axes[1], real["per_franja_i_resultat"]["encerts"], "Comparant amb les alternatives",
                "% de decisions que són la millor opció", scale=100)
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "fig_precisio_rating.png")
    plt.close(fig)


# ------------------------------------------------------------------ 9. Torneig a M-D: agent heurístic i agent amb el model

def torneig_md():
    heur = {r["rival"]: r for r in json.loads((ROOT / "results" / "regmd" / "resultats.json").read_text(encoding="utf-8"))["resum"]}
    val = {r["rival"]: r for r in json.loads((ROOT / "results" / "regmd_valor" / "resultats.json").read_text(encoding="utf-8"))["resum"]}
    mirror = json.loads((ROOT / "results" / "regmd" / "mirall.json").read_text(encoding="utf-8"))["resum"][0]
    heur[mirror["rival"]] = mirror   # heurístic contra si mateix
    names = {"Aleatori": "Aleatori", "MaxPotencia": "Màxima potència", "HeuristicPokeEnv": "Heurístic de poke-env",
             "AgentHeuristic": "Agent heurístic (aquest TFG)"}
    rivals = [r for r in names if r in val]
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    for i, rv in enumerate(rivals):
        for dy, data, color, lab in ((-0.15, heur, QUIET, "Agent heurístic"), (0.15, val, ACCENT, "Agent amb el model")):
            if rv not in data:
                continue
            r = data[rv]
            lo, hi = r["ic95"]
            ax.plot([lo * 100, hi * 100], [i + dy, i + dy], color=color, linewidth=1.3)
            ax.plot(r["taxa"] * 100, i + dy, "o", color=color, markersize=6, label=lab if i == 0 else None)
            ax.text(hi * 100 + 1.2, i + dy, f"{r['taxa']:.0%}", va="center", fontsize=9)
    ax.axvline(50, color=QUIET, linestyle=":", linewidth=1)
    ax.set_yticks(range(len(rivals)), [names[r] for r in rivals])
    ax.set_xlim(30, 108)
    ax.set_xlabel("Percentatge de victòries (100 combats per rival, IC 95% de Wilson)")
    ax.invert_yaxis()
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.savefig(OUT / "fig_torneig_md.png")
    plt.close(fig)


if __name__ == "__main__":
    vision_board()
    arquitectura()
    sequencia()
    pipeline()
    resultats()
    dataset()
    calibracio()
    precisio()
    torneig_md()
    print("figures a", OUT)
