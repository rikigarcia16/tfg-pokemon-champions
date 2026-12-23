"""Revisió de l'informe de partida amb totes les partides de prova (M-D) abans d'ensenyar-lo a
jugadors: que no falli mai, quant tarda i què hi surt.
    python -m aprenentatge.revisar_informes                       (617 partides × 2 jugadors)
    python -m aprenentatge.revisar_informes --max 40 --processos 4
Per a cada partida i cada jugador es fa l'informe anònim (com el de la memòria) i es comprova:
  - que es genera sense errors i quant tarda (un sol fil, com en acabar un combat);
  - que les probabilitats són entre 0 i 100, que les parts de cada moment clau sumen el canvi
    i que la marca de cada decisió correspon a la pèrdua (?! 5, ? 10, ?? 20 punts);
  - que les decisions marcades porten el perquè;
  - que el text no té restes de programació (None, nan, marques internes, identificadors de
    moviments) ni errors de contracció o d'apostrofació ("de el", "a els", "de un"...);
  - quantes decisions jutja i quantes en marca: si en marca massa, el jugador es perd.
Les repeticions públiques només mostren els moviments que s'han fet servir, així que aquí es
jutgen menys decisions que en un combat contra l'agent (on el servidor desa l'equip sencer).
Resultats agregats, sense identificadors ni noms: results/informe_revisio/.
Detall i una mostra d'informes per llegir: aprenentatge/dades/informe_revisio/ (privat).
"""
from __future__ import annotations

import argparse
import gzip
import html
import json
import random
import re
import statistics
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from aprenentatge.informe import MON, build_report, decision_label
from aprenentatge.qualitat import DATA, FORMATS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "informe_revisio"
PRIVATE = DATA / "informe_revisio"
SAMPLE = 12                         # informes de mostra per llegir-los sencers
TOO_MANY_MARKS = 4                  # a partir de quantes decisions marcades costa de llegir

# Restes de programació al text visible.
LEFTOVERS = [(r"\bNone\b", "None"), (r"\b(?:nan|NaN)\b", "nan"), (r"\binf\b", "inf"),
             (r"\bundefined\b", "undefined"), (r"\{[a-z_]+\}", "camp sense omplir"),
             (r"\b(?:True|False)\b", "booleà")]
# Contraccions i apostrofació (el text ja hauria de dir "del", "al", "pel", "d'un", "l'Absol").
STYLE = [(r"\bde el\b", "de el → del"), (r"\ba el\b", "a el → al"), (r"\bper el\b", "per el → pel"),
         (r"\bde els\b", "de els → dels"), (r"\ba els\b", "a els → als"), (r"\bper els\b", "per els → pels"),
         (r"\bde (?:un|una|uns|unes)\b", "de un → d'un"),
         (r"\b(?:de|el|la) [AEIOUaeiouÀÈÉÍÒÓÚàèéíòóú]\w+", "falta apostrofar"),
         (r" [,.;:](?=\s|$)", "espai abans de puntuació"), (r"(?<!\.)\.\.(?!\.)", "punt doble"),
         (r"\(\s|\s\)", "espai dins de parèntesi")]
# "la" davant d'i/u àtones no s'apostrofa; "de un" dins de "de una vegada"... no hi surt.


def visible_text(page: str) -> str:
    """El text que llegeix el jugador: sense scripts, estils ni etiquetes."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    # Les etiquetes de bloc separen paraules; les de línia (span, b, a...) no.
    page = re.sub(r"(?i)</?(?:div|p|li|ul|ol|tr|td|th|table|thead|tbody|h[1-6]|br|section|header|footer|"
                  r"article|details|summary|figure|figcaption|svg|text|nav|main)\b[^>]*>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", "", page)
    return re.sub(r"\s+", " ", html.unescape(page)).strip()


def _ids() -> set[str]:
    """Identificadors de moviments i espècies (en minúscules i sense espais): si n'hi surt algun
    tal qual al text, és que falta traduir-lo al nom que veu el jugador."""
    from agent import dex
    data = dex._data()
    ids = set(data["moves"]) | set(data["species"])
    return {i for i in ids if len(i) >= 6 and i.isalpha()}


_MODEL = None
_IDS: set[str] = set()


def _init() -> None:
    global _MODEL, _IDS
    from agent import perfil
    from aprenentatge.precisio import load_model
    perfil.use("entrenament")             # el perfil que no ha vist aquestes partides (són de prova)
    _MODEL = load_model()
    _MODEL[0].set_param({"nthread": 1})   # un fil per procés, com en acabar un combat
    _IDS = _ids()


def _context(text: str, m: re.Match, width: int = 40) -> str:
    return text[max(0, m.start() - width):m.end() + width]


def check(r: dict, page: str, ids: set[str]) -> dict:
    """Comprovacions d'un informe: problemes (errors de veritat) i avisos (per revisar a mà)."""
    problems, warnings = [], []
    for p in r["punts"]:
        if not 0 <= p["win"] <= 100:
            problems.append(("probabilitat fora de rang", f"{p['win']}"))
    for t in r["torns"]:
        for k in ("win_abans", "win_despres"):
            if t[k] is not None and not 0 <= t[k] <= 100:
                problems.append(("probabilitat fora de rang", f"torn {t['torn']}: {t[k]}"))
    for m in r["moments"]:
        if m["parts"]:
            total = sum(m["parts"].values())
            if abs(total - m["canvi"]) > 0.35:
                problems.append(("les parts no sumen el canvi", f"torn {m['torn']}: {total:.1f} ≠ {m['canvi']:.1f}"))
    for d in r["decisions"]:
        if d["perdua"] < -0.05:
            problems.append(("pèrdua negativa", f"torn {d['torn']}: {d['perdua']}"))
        if decision_label(d["perdua"], d["es_la_millor"]) != (d["valoracio"], d["simbol"]):
            problems.append(("marca incoherent", f"torn {d['torn']}: {d['perdua']} {d['simbol']}"))
        if d["simbol"] in ("?!", "?", "??") and not d.get("per_que"):
            problems.append(("decisió marcada sense perquè", f"torn {d['torn']}"))
    if any(c in page for c in MON.format("", "")):        # \x01 \x02 \x03 sense substituir
        problems.append(("marca interna de Pokémon al text", ""))
    text = visible_text(page)
    for pat, label in LEFTOVERS:
        for m in re.finditer(pat, text):
            problems.append((f"resta de programació: {label}", _context(text, m)))
    for pat, label in STYLE:
        for m in re.finditer(pat, text):
            warnings.append((label, _context(text, m)))
    for m in re.finditer(r"\b[a-z]{6,}\b", text):
        if m.group(0) in ids:
            warnings.append(("identificador sense traduir", _context(text, m)))
    reasons = [x for d in r["decisions"] for x in d.get("per_que", [])]
    marks = Counter(d["simbol"] for d in r["decisions"] if d["simbol"] in ("?!", "?", "??"))
    return {"problemes": problems, "avisos": warnings,
            "torns": r["partida"]["torns"], "final": r["partida"]["final"], "resultat": r["resultat"],
            "jutjades": r["resum"]["jutjades"], "precisio": r["resum"]["precisio"],
            "imprecisions": marks.get("?!", 0), "errors": marks.get("?", 0), "errades_greus": marks.get("??", 0),
            "moments": len(r["moments"]), "causes": [m["causa"] for m in r["moments"]],
            "sense_alternativa": sum(m["sense_alternativa"] for m in r["moments"]),
            "kb": round(len(page.encode("utf-8")) / 1024, 1),
            "frases": r["titular"] + [m["frase"] for m in r["moments"]] + reasons}


def _work(item: tuple) -> dict:
    from aprenentatge.informe_html import render
    gid, rec, side, sample = item
    t0 = time.perf_counter()
    try:
        report = build_report(rec, jugador=side, model=_MODEL, learn=True, anonymous=True)
        page = render(report)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - es compta i es continua
        return {"id": gid, "costat": side, "error": f"{exc.__class__.__name__}: {exc}",
                "traceback": traceback.format_exc(limit=8)}
    secs = time.perf_counter() - t0
    if sample is not None:
        sample.parent.mkdir(parents=True, exist_ok=True)
        sample.write_text(page, encoding="utf-8")
    return {"id": gid, "costat": side, "segons": round(secs, 2), **check(report, page, _IDS)}


def load_records(ids: set) -> dict:
    recs = {}
    for fmt in FORMATS:
        path = DATA / "replays" / f"{fmt}.jsonl.gz"
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                rid = line[8:8 + 60].split('"', 1)[0]
                if rid in ids and rid not in recs:
                    recs[rid] = json.loads(line)
    return recs


def _q(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def summarise(rows: list[dict]) -> dict:
    ok = [r for r in rows if "error" not in r]
    errors = [r for r in rows if "error" in r]
    secs = [r["segons"] for r in ok]
    marks = [r["imprecisions"] + r["errors"] + r["errades_greus"] for r in ok]
    causes = Counter(c for r in ok for c in r["causes"])
    problems = Counter(p for r in ok for p, _ in r["problemes"])
    warnings = Counter(w for r in ok for w, _ in r["avisos"])
    sentences = Counter(s for r in ok for s in r["frases"])
    return {
        "informes": len(rows), "partides": len({r["id"] for r in rows}), "amb_error": len(errors),
        "errors": dict(Counter(r["error"].split(":", 1)[0] for r in errors)),
        "segons": {"mitjana": round(statistics.mean(secs), 2), "mediana": round(statistics.median(secs), 2),
                   "p90": round(_q(secs, 0.9), 2), "p99": round(_q(secs, 0.99), 2), "maxim": round(max(secs), 2)},
        "kb": {"mediana": round(statistics.median(r["kb"] for r in ok), 1), "maxim": max(r["kb"] for r in ok)},
        "torns_mitjana": round(statistics.mean(r["torns"] for r in ok), 1),
        "jutjades": {"mitjana": round(statistics.mean(r["jutjades"] for r in ok), 1),
                     "sense_cap": sum(r["jutjades"] == 0 for r in ok)},
        "marcades": {"mitjana": round(statistics.mean(marks), 2),
                     "distribucio": {str(k): v for k, v in sorted(Counter(min(m, 5) for m in marks).items())},
                     f"amb_{TOO_MANY_MARKS}_o_mes": sum(m >= TOO_MANY_MARKS for m in marks),
                     "imprecisions": sum(r["imprecisions"] for r in ok), "errors": sum(r["errors"] for r in ok),
                     "errades_greus": sum(r["errades_greus"] for r in ok)},
        "moments": {"mitjana": round(statistics.mean(r["moments"] for r in ok), 2),
                    "sense_cap": sum(r["moments"] == 0 for r in ok), "causes": dict(causes.most_common()),
                    "sense_alternativa": sum(r["sense_alternativa"] for r in ok)},
        "precisio_mitjana": round(statistics.mean(r["precisio"] for r in ok if r["jutjades"]), 1),
        "problemes": dict(problems.most_common()), "avisos": dict(warnings.most_common()),
        "frases": {"total": sum(sentences.values()), "diferents": len(sentences)},
    }


def write_private(rows: list[dict]) -> None:
    PRIVATE.mkdir(parents=True, exist_ok=True)
    flat = [{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in r.items()}
            for r in rows]
    pd.DataFrame(flat).to_parquet(PRIVATE / "detall.parquet", index=False)
    with (PRIVATE / "incidencies.txt").open("w", encoding="utf-8") as fh:
        for r in rows:
            if "error" in r:
                fh.write(f"ERROR {r['id']} {r['costat']}: {r['error']}\n{r['traceback']}\n")
        for r in rows:
            for kind, items in (("PROBLEMA", r.get("problemes", [])), ("avís", r.get("avisos", []))):
                for label, ctx in items:
                    fh.write(f"{kind} {r['id']} {r['costat']} · {label} · {ctx}\n")
    sentences = Counter(s for r in rows for s in r.get("frases", []))
    with (PRIVATE / "frases.txt").open("w", encoding="utf-8") as fh:
        for s, n in sentences.most_common():
            fh.write(f"{n:5d}  {s}\n")


def write_markdown(s: dict) -> None:
    m, sec = s["marcades"], s["segons"]
    lines = [
        "# Revisió de l'informe de partida",
        "",
        f"Informe anònim de les {s['partides']} partides de prova (M-D) des del punt de vista de cada jugador:"
        f" {s['informes']} informes. Generat amb `python -m aprenentatge.revisar_informes`.",
        "",
        "| Què | Resultat |",
        "|---|---|",
        f"| Informes amb error | {s['amb_error']} de {s['informes']} |",
        f"| Temps per informe (un fil) | mediana {sec['mediana']} s, 90% per sota de {sec['p90']} s,"
        f" màxim {sec['maxim']} s |",
        f"| Mida de la pàgina | mediana {s['kb']['mediana']} KB, màxim {s['kb']['maxim']} KB |",
        f"| Decisions jutjades per informe | {s['jutjades']['mitjana']} de mitjana"
        f" ({s['jutjades']['sense_cap']} informes sense cap) |",
        f"| Decisions marcades per informe | {m['mitjana']} de mitjana;"
        f" {m[f'amb_{TOO_MANY_MARKS}_o_mes']} informes amb {TOO_MANY_MARKS} o més |",
        f"| Marques | {m['imprecisions']} ?!, {m['errors']} ?, {m['errades_greus']} ?? |",
        f"| Moments clau per informe | {s['moments']['mitjana']} de mitjana ({s['moments']['sense_cap']} sense cap) |",
        f"| Problemes trobats | {sum(s['problemes'].values())} |",
        f"| Avisos de text per revisar | {sum(s['avisos'].values())} |",
        "",
        "Distribució de decisions marcades per informe (5 vol dir 5 o més): "
        + ", ".join(f"{k}: {v}" for k, v in m["distribucio"].items()) + ".",
        "",
        "Causa principal dels moments clau: "
        + ", ".join(f"{k} {v}" for k, v in s["moments"]["causes"].items()) + ".",
    ]
    if s["problemes"]:
        lines += ["", "Problemes:", ""] + [f"- {k}: {v}" for k, v in s["problemes"].items()]
    if s["avisos"]:
        lines += ["", "Avisos:", ""] + [f"- {k}: {v}" for k, v in s["avisos"].items()]
    (OUT / "resum.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Revisió de l'informe de partida amb les partides de prova")
    ap.add_argument("--max", type=int, help="nombre de partides (per defecte, totes les de prova)")
    ap.add_argument("--processos", type=int, default=10)
    args = ap.parse_args()
    g = pd.read_parquet(DATA / "dataset" / "partides.parquet")
    g = g[g["apte"] & (g["particio"] == "prova")].sort_values("inici")
    if args.max:
        g = g.sample(n=min(args.max, len(g)), random_state=2026)
    recs = load_records(set(g["id"]))
    rng = random.Random(2026)
    games = [gid for gid in g["id"] if gid in recs]
    chosen = set(rng.sample(games, min(SAMPLE, len(games))))
    items = []
    for i, gid in enumerate(games):
        for side in ("p1", "p2"):
            sample = (PRIVATE / "mostra" / f"informe_{i:03d}_{side}.html"
                      if gid in chosen and side == ("p1" if i % 2 else "p2") else None)
            items.append((gid, recs[gid], side, sample))
    print(f"  {len(games)} partides, {len(items)} informes, {args.processos} processos")
    t0, rows = time.time(), []
    with ProcessPoolExecutor(max_workers=args.processos, initializer=_init) as pool:
        for i, row in enumerate(pool.map(_work, items, chunksize=2), start=1):
            rows.append(row)
            if i % 100 == 0:
                print(f"  {i}/{len(items)} informes ({time.time() - t0:.0f} s)", flush=True)
    print(f"  fet en {time.time() - t0:.0f} s")
    s = summarise(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_markdown(s)
    write_private(rows)
    print(json.dumps({k: s[k] for k in ("amb_error", "errors", "segons", "jutjades", "marcades", "problemes",
                                        "avisos")}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
