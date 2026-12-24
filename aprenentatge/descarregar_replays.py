"""Descarrega repeticions públiques de Pokémon Champions de replay.pokemonshowdown.com.

Fase 1 · index: recorre search.json de cada format cap enrere (paràmetre `before`) i desa
una línia per repetició (id, data, jugadors, rànquing) a dades/index/<format>.jsonl.
Fase 2 · download: baixa el JSON complet (amb el log del combat) de cada repetició de
l'índex, primer les de rànquing més alt, i l'afegeix a dades/replays/<format>.jsonl.gz.
Fase 3 · stats: resum per format, per franja de rànquing i separant bots.

Es pot aturar (Ctrl+C) i tornar a llançar: continua on ho havia deixat.

Ús:
    python aprenentatge/descarregar_replays.py all
    python aprenentatge/descarregar_replays.py index --formats gen9championsbssregmd
    python aprenentatge/descarregar_replays.py download --min-rating 1300
    python aprenentatge/descarregar_replays.py stats
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://replay.pokemonshowdown.com"
USER_AGENT = "tfg-pokemon-champions-dataset/0.1 (+https://github.com/rikigarcia16/tfg-pokemon-champions)"
DATA = Path(__file__).resolve().parent / "dades"

# Individuals (BSS), el que es baixa si no es diu res. Format principal: Reg M-D (2-12-2026 a 3-3-2027).
# M-D és M-C sense prohibicions, així que les partides de M-C i M-B continuen sent útils.
FORMATS = [
    "gen9championsbssregmd",
    "gen9championsbssregmc",
    "gen9championsbssregmb",
]
# Dobles (VGC), per al mode VGC (vgc/README.md): --formats amb aquests noms.
VGC_FORMATS = [
    "gen9championsvgc2026regmd",
    "gen9championsvgc2026regmdbo3",
    "gen9championsvgc2026regmc",
    "gen9championsvgc2026regmcbo3",
    "gen9championsvgc2026regmb",
    "gen9championsvgc2026regmbbo3",
]

# Noms de compte que delaten un bot (molts juguen al ladder i no són partides "PRO").
BOT_NAME = re.compile(r"bot", re.IGNORECASE)

PAGE_SIZE = 51  # search.json torna 51 resultats quan n'hi ha més


class Throttle:
    """Limita el ritme global de peticions, compartit entre fils."""

    def __init__(self, per_second: float):
        self.interval = 1.0 / per_second
        self.lock = threading.Lock()
        self.next_time = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            if self.next_time > now:
                time.sleep(self.next_time - now)
                now = self.next_time
            self.next_time = now + self.interval


def get_json(url: str, throttle: Throttle, retries: int = 6):
    """GET amb reintents i espera exponencial. Torna None si la repetició no existeix."""
    for attempt in range(retries):
        throttle.wait()
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503, 504, 520, 521, 522, 524):
                raise
            reason = f"HTTP {e.code}"
        except (URLError, TimeoutError, ConnectionError) as e:
            reason = str(e)
        wait = min(2 ** attempt * 2, 120)
        print(f"  ! {reason} a {url} · reintent en {wait}s", file=sys.stderr)
        time.sleep(wait)
    raise RuntimeError(f"No s'ha pogut descarregar {url} després de {retries} intents")


# ---------------------------------------------------------------- fase 1: índex

def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def index_format(fmt: str, throttle: Throttle) -> int:
    """Afegeix a l'índex les repeticions noves i continua cap enrere fins al principi."""
    path = DATA / "index" / f"{fmt}.jsonl"
    state_path = DATA / "index" / f"{fmt}.state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    known = {r["id"]: r["uploadtime"] for r in read_jsonl(path)}
    state = json.loads(state_path.read_text()) if state_path.exists() else {"reached_start": False}
    added = 0

    def sweep(before: int | None, stop_at_known: bool) -> None:
        nonlocal added
        while True:
            params = {"format": fmt}
            if before is not None:
                params["before"] = before
            page = get_json(f"{BASE}/search.json?{urlencode(params)}", throttle) or []
            new = [r for r in page if r["id"] not in known]
            if new:
                with path.open("a", encoding="utf-8") as f:
                    for r in new:
                        row = {
                            "id": r["id"],
                            "uploadtime": r["uploadtime"],
                            "players": r.get("players", []),
                            "rating": r.get("rating") or 0,
                        }
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                        known[r["id"]] = r["uploadtime"]
                added += len(new)
                oldest = min(r["uploadtime"] for r in page)
                print(f"  {fmt}: +{len(new)} (total {len(known)}), fins a {time.strftime('%Y-%m-%d', time.gmtime(oldest))}")
            if len(page) < PAGE_SIZE:
                if not stop_at_known:
                    state["reached_start"] = True
                return
            if stop_at_known and not new:
                return
            oldest = min(r["uploadtime"] for r in page)
            # `before` és exclusiu: +1 recupera els de la mateixa hora; si no n'hi ha de nous, avancem.
            before = oldest + 1 if new else oldest

    print(f"Índex {fmt}: {len(known)} ja coneguts")
    sweep(None, stop_at_known=bool(known))  # les més noves
    if known and not state["reached_start"]:
        sweep(min(known.values()), stop_at_known=False)  # continuar cap enrere
    state_path.write_text(json.dumps(state))
    print(f"Índex {fmt}: {added} noves, {len(known)} en total")
    return added


# ---------------------------------------------------------------- fase 2: descàrrega

def download_format(fmt: str, throttle: Throttle, workers: int, min_rating: int, batch: int = 200) -> int:
    index = read_jsonl(DATA / "index" / f"{fmt}.jsonl")
    out_path = DATA / "replays" / f"{fmt}.jsonl.gz"
    done_path = DATA / "replays" / f"{fmt}.done.txt"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = set(done_path.read_text().split()) if done_path.exists() else set()
    todo = [r for r in index if r["id"] not in done and r["rating"] >= min_rating]
    todo.sort(key=lambda r: -r["rating"])  # primer les de rànquing més alt
    print(f"Descàrrega {fmt}: {len(done)} fetes, {len(todo)} pendents")

    buffer: list[dict] = []
    lock = threading.Lock()
    count = 0

    def flush() -> None:
        # Cada bloc és un membre gzip complet: si s'atura a mitges, el fitxer continua llegible.
        if not buffer:
            return
        with gzip.open(out_path, "at", encoding="utf-8") as f:
            for rep in buffer:
                f.write(json.dumps(rep, ensure_ascii=False) + "\n")
        with done_path.open("a", encoding="utf-8") as f:
            f.write("".join(rep["id"] + "\n" for rep in buffer))
        buffer.clear()

    def fetch(row: dict) -> None:
        nonlocal count
        rep = get_json(f"{BASE}/{row['id']}.json", throttle)
        with lock:
            if rep is None:
                with done_path.open("a", encoding="utf-8") as f:
                    f.write(row["id"] + "\n")
                return
            rep.pop("inputlog", None)
            buffer.append(rep)
            count += 1
            if len(buffer) >= batch:
                flush()
                print(f"  {fmt}: {count}/{len(todo)}")

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(fetch, todo))
    finally:
        with lock:
            flush()
    print(f"Descàrrega {fmt}: {count} noves")
    return count


# ---------------------------------------------------------------- fase 3: estadístiques

def is_bot(players: list[str]) -> bool:
    return any(BOT_NAME.search(p or "") for p in players)


def stats() -> None:
    buckets = [(0, "sense rànquing"), (1000, "1000–1199"), (1200, "1200–1399"), (1400, "1400–1599"), (1600, "1600+")]

    def bucket(rating: int) -> str:
        label = buckets[0][1]
        for low, name in buckets[1:]:
            if rating >= low:
                label = name
        return label

    for fmt in FORMATS + VGC_FORMATS:
        index = read_jsonl(DATA / "index" / f"{fmt}.jsonl")
        if not index:
            continue
        done_path = DATA / "replays" / f"{fmt}.done.txt"
        done = len(done_path.read_text().split()) if done_path.exists() else 0
        first = time.strftime("%Y-%m-%d", time.gmtime(min(r["uploadtime"] for r in index)))
        last = time.strftime("%Y-%m-%d", time.gmtime(max(r["uploadtime"] for r in index)))
        humans = Counter(bucket(r["rating"]) for r in index if not is_bot(r["players"]))
        bots = sum(is_bot(r["players"]) for r in index)
        print(f"\n{fmt}: {len(index)} a l'índex ({first} → {last}), {done} descarregades, {bots} amb algun bot")
        for _, name in buckets:
            print(f"  {name:>15}: {humans.get(name, 0)} sense bots")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("phase", choices=["index", "download", "stats", "all"])
    parser.add_argument("--formats", nargs="+", default=FORMATS)
    parser.add_argument("--workers", type=int, default=4, help="fils de descàrrega")
    parser.add_argument("--rate", type=float, default=3.0, help="peticions per segon, com a màxim")
    parser.add_argument("--min-rating", type=int, default=0, help="només descarregar a partir d'aquest rànquing")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    throttle = Throttle(args.rate)

    if args.phase in ("index", "all"):
        for fmt in args.formats:
            index_format(fmt, throttle)
    if args.phase in ("download", "all"):
        for fmt in args.formats:
            download_format(fmt, throttle, args.workers, args.min_rating)
    if args.phase in ("stats", "all"):
        stats()


if __name__ == "__main__":
    main()
