"""Informe d'una partida de VGC per al jugador: una pàgina web, com la d'individuals.

    python -m vgc.informe battle-gen9championsvgc2026regmd-229465 --jugador p1     # jugada al servidor local
    python -m vgc.informe https://replay.pokemonshowdown.com/... --jugador p2      # repetició pública

Després d'una partida contra l'agent (vgc/jugar.py) l'informe es fa sol.

És la mateixa pàgina que a individuals (aprenentatge/informe_html.py): la probabilitat de guanyar torn a
torn, els moments clau, cada decisió comparada amb les alternatives i el perquè, la sort i els equips. El
que canvia és d'on surt tot: les decisions les jutja vgc/qualitat.py, amb el motor de Showdown i els models
de dobles, i cada decisió són dues accions alhora.

El canvi de cada moment clau es reparteix així (les parts sumen el total):
    canvi = (la teva jugada − la millor)                           la teva decisió (≤ 0)
          + (la teva jugada contra la que va fer el rival − la teva jugada)    la jugada del rival
          + (el torn següent − això)                                          com ha anat el torn: la sort i la resta
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import webbrowser
from pathlib import Path

from agent import dex
from agent.dex import to_id
from aprenentatge.informe import (DECISION_LABELS, KEY_MIN_DELTA, KEY_MOMENTS, OUT, SERVER_TEAMS, STATUS_NAMES, capital, de,
                                  decision_label, elides, headline, move_name, parse_picks, pct)
from aprenentatge.precisio import game_accuracy
from vgc.agent import NOM_FORMAT
from vgc.cervell import Ajustos
from vgc.entrenar import RESULTATS
from vgc.narrador import narra
from vgc.qualitat import BONA, CONFIANCA, SEGON, Jutge, altre, amb_la_triada, casos_locals, casos_publics, corregeix, realista, refa

SENSE_FER = {True: "ha caigut abans de moure's", False: "no ha pogut actuar"}


# ------------------------------------------------------------------ una jugada en paraules
def accions(jugada: str | None, meus: list[str], seus: list[str], rival: bool = False) -> list[str]:
    """El que fa cada Pokémon: ["Fake Out d'Incineroar a Staraptor", "canviar Basculegion per Regirock"].
    rival: la jugada és del rival (meus i seus, vistos des d'ell)."""
    def objectiu(nom):                           # si tots dos en porten un d'igual, es diu de qui és
        if nom not in meus:
            return f" a {nom}"
        return f" al teu {nom}" if rival else f" a l'{nom} rival" if elides(nom) else f" al {nom} rival"
    out = []
    for lloc, x in enumerate((jugada or "").split(", ")):
        p = x.split()
        if not p or p[0] in ("pass", "default") or lloc >= len(meus):
            continue
        if p[0] == "switch":
            out.append(f"canviar {meus[lloc]} per {meus[int(p[1]) - 1]}")
            continue
        obj = next((int(q) for q in p[2:] if q.lstrip("+-").isdigit()), 0)
        on = objectiu(seus[obj - 1]) if 0 < obj <= len(seus) else f" al seu company {meus[-obj - 1]}" if obj < 0 else ""
        nom = "seguir el que feia" if p[1].isdigit() else move_name(p[1])
        out.append(f"{nom} {de(meus[lloc])}{' (mega)' if p[-1] == 'mega' else ''}{on}")
    return out


def frase(jugada: str | None, meus: list[str], seus: list[str], rival: bool = False) -> str:
    return " i ".join(accions(jugada, meus, seus, rival)) or "no fer res"


def diferencia(a: str, b: str, meus: list[str], seus: list[str]) -> tuple[str, str]:
    """Les dues jugades en paraules, només amb el que no tenen en comú."""
    xs, ys = a.split(", "), b.split(", ")
    if len(xs) != len(ys):
        return frase(a, meus, seus), frase(b, meus, seus)
    iguals = [x == y for x, y in zip(xs, ys)]
    if all(iguals):
        return frase(a, meus, seus), frase(b, meus, seus)
    treu = lambda zs: ", ".join("pass" if igual else z for z, igual in zip(zs, iguals))
    return frase(treu(xs), meus, seus), frase(treu(ys), meus, seus)


# ------------------------------------------------------------------ per què
def cops(p: float) -> str:
    return "sempre" if p >= 0.995 else "mai" if p < 0.005 else f"el {pct(p)} de les vegades"


def explica(teva: dict, millor: dict) -> list[str]:
    """Una o dues frases que diuen què tenia de bo la millor opció (qualitat.efectes de totes dues)."""
    raons: list[tuple[float, str, str]] = []                 # (pes, de què parla, frase)
    for clau, b in millor["rival"].items():
        a, nom = teva["rival"].get(clau), b["nom"]
        if a is None:
            continue
        if b["cau"] - a["cau"] >= 0.2:
            raons.append((1 + b["cau"] - a["cau"], clau, f"Amb la millor opció, {nom} del rival queia {cops(b['cau'])}; amb la teva, {cops(a['cau'])}."))
        elif b["perd"] - a["perd"] >= 0.15:
            raons.append((b["perd"] - a["perd"], clau, f"La millor opció treia de mitjana un {pct(max(0, b['perd']))} de vida a {nom} del rival; "
                          f"la teva, un {pct(max(0, a['perd']))}."))
        nou = {e: p - a["estats"].get(e, 0) for e, p in b["estats"].items()}
        e = max(nou, key=nou.get, default=None)
        if e and nou[e] >= 0.3 and e in STATUS_NAMES:
            raons.append((0.7 * nou[e], clau, f"Amb la millor opció, {nom} del rival quedava {STATUS_NAMES[e]} {cops(b['estats'][e])}; "
                          f"amb la teva, {cops(a['estats'].get(e, 0))}."))
    for clau, a in teva["jo"].items():
        b, nom = millor["jo"].get(clau), a["nom"]
        if b is None:
            continue
        if a["cau"] - b["cau"] >= 0.2:
            raons.append((1 + a["cau"] - b["cau"], "jo " + clau, f"Amb la teva jugada, {nom} queia {cops(a['cau'])}; amb la millor opció, {cops(b['cau'])}."))
        elif a["perd"] - b["perd"] >= 0.15:
            raons.append((a["perd"] - b["perd"], "jo " + clau, f"Amb la teva jugada, {nom} perdia de mitjana un {pct(max(0, a['perd']))} de vida; "
                          f"amb la millor opció, un {pct(max(0, b['perd']))}."))
        nou = {e: p - b["estats"].get(e, 0) for e, p in a["estats"].items()}
        e = max(nou, key=nou.get, default=None)
        if e and nou[e] >= 0.3 and e in STATUS_NAMES:
            raons.append((0.7 * nou[e], "jo " + clau, f"Amb la teva jugada, {nom} quedava {STATUS_NAMES[e]} {cops(a['estats'][e])}; "
                          f"amb la millor opció, {cops(b['estats'].get(e, 0))}."))
    if millor["tailwind_jo"] - teva["tailwind_jo"] >= 0.5:
        raons.append((0.6, "tailwind", "La millor opció posava Tailwind al teu costat, que dobla la Velocitat dels teus Pokémon els torns següents."))
    if teva["tailwind_rival"] - millor["tailwind_rival"] >= 0.5:
        raons.append((0.6, "tailwind", "La millor opció evitava que el rival posés Tailwind, que dobla la Velocitat dels seus Pokémon."))
    d = millor["trickroom"] - teva["trickroom"]
    if abs(d) >= 0.5:
        raons.append((0.6, "trickroom", "Amb la millor opció quedava Trick Room, que fa moure primer els Pokémon més lents." if d > 0 else
                      "Amb la millor opció no quedava Trick Room, que fa moure primer els Pokémon més lents."))
    if not raons:
        return ["La diferència no ve del que passa en aquest torn, sinó de com queda la partida després: quins Pokémon queden al "
                "camp i com els va en els torns següents."]
    out, dits = [], set()
    for _, clau, text in sorted(raons, key=lambda x: -x[0]):
        if clau not in dits:
            out.append(text)
            dits.add(clau)
    return out[:2]


# ------------------------------------------------------------------ d'on surt la partida
def llegeix(arg: str, espera: float = 0.0) -> dict:
    """Un combat que ha desat el servidor local (identificador o fitxer .json amb les entrades) o una
    repetició (identificador, enllaç o fitxer)."""
    path = Path(arg)
    m = re.search(r"battle-[a-z0-9]+-\d+", path.name)
    local = path if path.suffix == ".json" and path.exists() else SERVER_TEAMS / f"{m.group()}.json" if m else None
    if local is not None:
        final = time.time() + espera
        while not local.exists() and time.time() < final:
            time.sleep(0.25)
        if local.exists():
            d = json.loads(local.read_text(encoding="utf-8"))
            if d.get("inputLog"):
                return {**d, "id": local.stem, "data": time.strftime("%Y-%m-%d", time.localtime(local.stat().st_mtime))}
    from aprenentatge.analitzar_partida import find_replay
    d = find_replay(arg)
    return {**d, "data": time.strftime("%Y-%m-%d", time.localtime(d["uploadtime"])) if d.get("uploadtime") else ""}


def equip_portat(equip: list[dict]) -> list[dict]:
    """L'equip que ha desat el servidor, en el format de vgc/conjunts.py."""
    return [{"especie": m.get("species") or m.get("name", ""), "nom": m.get("name", ""), "objecte": to_id(m.get("item") or ""),
             "habilitat": to_id(m.get("ability") or ""), "moviments": [to_id(x) for x in m.get("moves", [])],
             "natura": to_id(m.get("nature") or "serious"), "punts": m.get("evs") or {}} for m in equip]


def noms_locals(font: dict) -> dict[str, str]:
    """Els noms dels jugadors tal com els van escriure (el servidor els desa en minúscules)."""
    out = {f"p{i + 1}": n for i, n in enumerate(font.get("players", ["p1", "p2"]))}
    for x in font["inputLog"]:
        m = re.match(r">player (p[12]) (\{.*)", x)
        if m:
            out[m.group(1)] = json.loads(m.group(2)).get("name") or out[m.group(1)]
    return out


def quin_costat(b, jugador: str | None) -> str:
    if jugador in (None, "", "p1", "p2"):
        return jugador or "p1"
    k = next((k for k, c in b.items() if to_id(c) == to_id(jugador)), None)
    if k is None:
        raise SystemExit(f"A la partida no hi ha cap jugador que es digui '{jugador}' ({b['p1']} / {b['p2']})")
    return k


def _equips(b, jo: str, sencer: list[dict] | None, portats: list[int]) -> dict:
    """Els sis de cada costat. Del jugador, tot el que portava; del rival, el que s'ha vist."""
    out = {}
    for nom, k in (("jo", jo), ("rival", altre(jo))):
        c, llista = b.costats[k], []
        for previa in c.previa:
            base = to_id(previa.rstrip("-*"))
            m = next((x for x in c.mons if to_id(x.previa.rstrip("-*") or x.especie) == base), None)
            i = next((i for i, x in enumerate(sencer or []) if to_id(x["species"]) == base or to_id(x["species"].split("-")[0]) == to_id(previa.split("-")[0].rstrip("*"))),
                     None) if nom == "jo" else None
            meu = sencer[i] if i is not None else {}
            especie = m.especie if m else previa.rstrip("-*")
            fitxa = dex.species(especie) or dex.species(previa.rstrip("-*")) or {}
            habilitat = (m.habilitat if m else "") or meu.get("ability", "")
            if m is not None and m.mega and len(fitxa.get("abilities", [])) == 1:
                habilitat = fitxa["abilities"][0]
            full = c.full.get(base)
            llista.append({"especie": especie, "tipus": fitxa.get("types", []), "ha_sortit": m is not None, "debilitat": bool(m and m.caigut),
                           "portat": (i in portats) if meu else None,
                           "objecte": (m.objecte if m else "") or meu.get("item", ""), "habilitat": habilitat,
                           "moviments": list(meu["moves"]) if meu else [move_name(x) for x in (full["moviments"] if full else m.moviments if m else [])]})
        out[nom] = llista
    return out


# ------------------------------------------------------------------ l'informe
def referencia() -> dict:
    """La mitjana dels jugadors en partides reals, mesurada igual que l'informe (vgc/qualitat.py)."""
    try:
        r = json.loads((RESULTATS / "qualitat.json").read_text(encoding="utf-8"))
        return {"precisio": r["precisio"]["tots"], "millor_opcio": r["bones"], "partides": r["partides"]}
    except (OSError, KeyError, ValueError):
        return {}


def _decisio(x: dict, cas) -> dict:
    """Una decisió jutjada (Jutge.jutja), amb els noms i els camps que espera la pàgina."""
    corregeix(x)
    meus, seus, riv = x["meus"], x["seus"], x["perdua"]
    valoracio, simbol = decision_label(riv, x["triada"] == x["millor"])
    curt_triada, curt_millor = diferencia(x["triada"], x["millor"], meus, seus)
    sense = []
    for i, feta in enumerate(cas.fetes):
        volia = cas.feta[i]
        if feta is None and volia and volia.startswith("move"):
            sense.append(meus[i])
    out = {"torn": x["torn"], "entrada": False, "nom_triada": frase(x["triada"], meus, seus), "nom_millor": frase(x["millor"], meus, seus),
           "curt_triada": curt_triada, "curt_millor": curt_millor, "valor_triada": round(x["pct_triada"], 1), "valor_millor": round(x["pct_millor"], 1),
           "perdua": round(x["perdua"], 2), "precisio": x["precisio"], "es_la_millor": x["triada"] == x["millor"], "valoracio": valoracio, "simbol": simbol,
           "no_feta": "", "tria_vista": True, "moviment_suposat": "", "volia": sense,
           "alternatives": [{"accio": capital(frase(q, meus, seus)), "valor": round(100 * float(amb_la_triada(x["valor_millor"], v)), 1), "triada": q == x["triada"], "millor": q == x["millor"]} for q, v in x["opcions"]],
           "rival_esperat": [{"accio": frase(q, seus, meus, rival=True), "p": round(p, 2)} for q, p in x["rival_esperat"] if p >= 0.15]}
    if x["perdua"] >= DECISION_LABELS[-1][0]:
        out["per_que"] = explica(x["efecte_triada"], x["efecte_millor"])
    if "pct_amb_rival" in x:
        out["valor_amb_rival"] = round(x["pct_amb_rival"], 1)
    return out


def _causa(t: dict, parts: dict | None, jo: str) -> tuple[str, str]:
    """(causa, sintagma) d'un moment clau: "Sobretot per <sintagma>"."""
    delta = t["win_despres"] - t["win_abans"]
    d = t["decisio"]

    def torn():
        if any((x["a_favor"] == jo) == (delta > 0) for x in t["sort"]):
            return "atzar", "la sort" if delta > 0 else "la mala sort"
        noms = [e["pokemon"] for e in t["esdeveniments"] if e["tipus"] == "debilitat" and (e["costat"] == jo) == (delta < 0)]
        return ("torn", f"la caiguda {de(noms[0])}" + (f" i {de(noms[1])}" if len(noms) > 1 else "")) if noms else ("torn", "com ha anat el torn")
    if not parts:
        return torn()
    iguals = {k: v for k, v in parts.items() if v * delta > 0} or parts
    causa = max(iguals, key=lambda k: abs(iguals[k]))
    if causa == "decisio" and d is not None:
        return "decisio", f"la teva decisió ({d['curt_triada']} en lloc {de(d['curt_millor'])})"
    if causa == "rival" and t["accio_rival"]:
        return "rival", ("la jugada del rival" if delta < 0 else "la jugada del rival, que t'ha afavorit") + f" ({t['accio_rival']})"
    return torn()


def construeix(font: dict, jugador: str | None = None, anonim: bool = False, processos: int = 4) -> dict:
    """Totes les dades de l'informe (les que pinta aprenentatge/informe_html.py)."""
    jutge = Jutge(Ajustos(segon=SEGON, processos=processos))
    sencer, portats = None, []
    if font.get("inputLog"):                     # del servidor local: se sap tot el que va triar el jugador
        noms = noms_locals(font)
        jo = quin_costat(noms, jugador)
        sencer = font[f"{jo}team"]
        portats = parse_picks(font["inputLog"]).get(jo, [])
        equip = equip_portat(sencer)
        jutge.nou(jo, equip)
        fet = refa(font["inputLog"])
        casos, b = casos_locals(fet["passos"], jo, equip, jutge)
        linies = [x for pas in fet["passos"] for x in pas[jo]["linies"]]
    else:
        linies = font["log"].split("\n")
        noms = {}
        for x in linies:
            p = x.split("|")
            if len(p) > 3 and p[1] == "player" and p[3]:
                noms.setdefault(p[2], p[3])
        jo = quin_costat(noms, jugador)
        jutge.nou(jo, [])
        casos, b = casos_publics(font["log"], jo)
        casos = casos[jo]
    if not b.torn:
        raise SystemExit("La partida no té cap torn (es va acabar a la vista prèvia)")
    riv, esdev, sorts = altre(jo), *narra(linies)
    normal = b.final == "normal" and b.guanyador is not None

    # Cada torn: què ha fet cadascú, la decisió i la probabilitat de guanyar amb la millor opció.
    decisions, valors, fets = {}, {}, {}
    for cas in casos:
        try:
            x = jutge.jutja(cas)
        except (ValueError, KeyError, IndexError, StopIteration):
            continue
        if x is None:
            continue
        valors[cas.torn] = round(100 * float(realista(x["valor_millor"])), 1)
        meus, seus = x["meus"], [m["especie"] for m in cas.vist["costats"][riv]["mons"]]
        rival = ", ".join(r or "pass" for r in cas.rival)
        fets[cas.torn] = {"jo": frase(", ".join(r or "pass" for r in (cas.feta if sencer else cas.fetes)), meus, seus), "rival": frase(rival, seus, meus, rival=True)
                          if any(r and r != "pass" for r in cas.rival) else ""}
        if x["triada"] is not None and x["opcions_legals"] > 1 and (x["sabuda"] or cas.qualsevol or all(cas.fetes)):
            d = _decisio(x, cas)
            caiguts = {e["pokemon"] for e in esdev.get(cas.torn, []) if e["tipus"] == "debilitat" and e["costat"] == jo}
            quins = [f"{n} {SENSE_FER[any(n.split('-Mega')[0] == c.split('-Mega')[0] for c in caiguts)]}" for n in d.pop("volia")]
            d["no_feta"] = " i ".join(quins)
            decisions[cas.torn] = d
    if not valors:
        raise SystemExit("No s'ha pogut jutjar cap torn d'aquesta partida")

    jugats = sorted(valors)
    seguent = {t: valors[n] for t, n in zip(jugats, jugats[1:])}
    if normal:
        seguent[jugats[-1]] = 100.0 if b.guanyador == jo else 0.0
    torns = []
    for n in sorted(k for k in set(valors) | set(esdev) if k > 0):
        d = decisions.get(n)
        torns.append({"torn": n, "win_abans": valors[n] if n in seguent else None, "win_despres": seguent.get(n),
                      "actiu_jo": "", "actiu_rival": "", "accio_jo": fets.get(n, {}).get("jo", ""), "accio_rival": fets.get(n, {}).get("rival", ""),
                      "decisio": d, "entrada": None, "sort": sorts.get(n, []), "esdeveniments": esdev.get(n, [])})

    moments = []
    for t in sorted((t for t in torns if t["win_abans"] is not None), key=lambda t: -abs(t["win_despres"] - t["win_abans"]))[:KEY_MOMENTS]:
        delta, d = t["win_despres"] - t["win_abans"], t["decisio"]
        if abs(delta) < KEY_MIN_DELTA:
            break
        parts = None
        if d is not None:
            parts = {"decisio": round(d["valor_triada"] - d["valor_millor"], 1)}
            if "valor_amb_rival" in d:
                parts.update(rival=round(d["valor_amb_rival"] - d["valor_triada"], 1), atzar=round(t["win_despres"] - d["valor_amb_rival"], 1))
            else:
                parts["resta"] = round(t["win_despres"] - d["valor_triada"], 1)
        causa, text = _causa(t, parts, jo)
        moments.append({"torn": t["torn"], "win_abans": t["win_abans"], "win_despres": t["win_despres"], "canvi": round(delta, 1),
                        "parts": parts, "causa": causa, "frase": text, "sense_alternativa": False})
    moments.sort(key=lambda m: m["torn"])
    for i, m in enumerate(moments, 1):
        m["numero"] = i

    ds = [decisions[n] for n in sorted(decisions)]
    prec = [d["precisio"] for d in ds]
    comptes = {nom: sum(d["valoracio"] == nom for d in ds) for _, nom, _ in DECISION_LABELS}
    final = {"normal": "normal", "abandonament": "forfeit", "temps": "timer", "empat": "tie"}.get(b.final, b.final)
    quins = {"jo": noms.get(jo, jo), "rival": noms.get(riv, riv)} if not anonim else {"jo": "Tu", "rival": "Rival"}
    r = {"versio": 1, "generat": time.strftime("%Y-%m-%d %H:%M"),
         "partida": {"id": "" if anonim else font.get("id", ""), "format": NOM_FORMAT if sencer else font.get("format", NOM_FORMAT),
                     "data": font.get("data") or time.strftime("%Y-%m-%d"), "torns": b.torn, "final": final},
         "jo": jo, "rival": riv, "noms": quins,
         "resultat": "empat" if b.final == "empat" else None if b.guanyador is None else "victoria" if b.guanyador == jo else "derrota",
         "punts": [{"torn": n, "win": valors[n]} for n in jugats] + ([{"torn": jugats[-1] + 1, "win": seguent[jugats[-1]], "final": True}] if normal else []),
         "torns": torns, "inici": esdev.get(0, []), "decisions": ds, "moments": moments,
         "resum": {"precisio": game_accuracy(prec, [1.0] * len(prec)), "millor_opcio": None, "jutjades": len(ds),
                   "encerts": sum(d["perdua"] < BONA for d in ds), "comptes": comptes, "precisio_rival": None,
                   "sort_a_favor": sum(x["a_favor"] == jo for t in torns for x in t["sort"]),
                   "sort_en_contra": sum(x["a_favor"] != jo for t in torns for x in t["sort"]), "referencia": referencia()},
         "equips": _equips(b, jo, sencer, portats), "equip_complet": sencer is not None, "textos": textos(sencer is not None)}
    r["titular"] = headline(r)
    return r


def textos(sencer: bool) -> dict:
    """El que la pàgina diu diferent que a individuals."""
    n = referencia().get("partides")
    mitjana = f" La mitjana dels jugadors surt de {n} repeticions públiques de rànquing alt." if n else ""
    return {
        "encerts": "Bones jugades", "encert": "has triat una bona jugada",
        "decisions": "A cada torn, el que han fet els teus dos Pokémon, comparat amb les altres combinacions que tenien sentit i contra el que "
                     "s'esperava del rival. La sort no hi compta: es jutja la jugada, no el resultat. Marques: ?! imprecisió (5 punts de "
                     "probabilitat menys que la millor opció, o més), ? error (10 o més) i ?? errada greu (15 o més), com a Lichess.",
        "equips": "Els sis de la vista prèvia. " + ("Del teu equip, tot el que portaves; del rival, el que s'ha vist a la partida." if sencer else
                                                  "De cada Pokémon, el que s'ha vist a la partida."),
        "metode": [
            ("Probabilitat de guanyar", "És el que val la teva millor opció a l'inici de cada torn. Surt de jugar el torn amb el motor de Pokémon "
             "Showdown i d'un model entrenat amb partides reals de VGC, que diu qui va guanyant segons els Pokémon que queden, la vida, el dany que es "
             "poden fer, la Velocitat, els estats i el camp."),
            ("Decisions", "A dobles hi ha més de cent combinacions per torn. Un altre model, que ha après de partides reals de rànquing alt, diu quines "
             "val la pena mirar i què és probable que faci el rival. El motor de Showdown juga cadascuna de les teves contra les del rival, unes quantes "
             "vegades amb atzar diferent, i segueix un torn més les que semblen millors. Llavors es comparen les probabilitats de guanyar. Del rival "
             "només es fa servir el que s'havia vist fins llavors; la resta se suposa amb el que solen portar els seus Pokémon."),
            ("Precisió", "De 0 a 100, a partir de la diferència entre la teva jugada i la millor de cada torn (la mateixa fórmula que fa servir "
             "Lichess als escacs). 100 vol dir que has triat sempre la millor. «Bones jugades» compta les que no porten cap marca, a menys de "
             f"{BONA:.0f} punts de la millor: a dobles hi ha moltes combinacions que valen gairebé igual.{mitjana}"),
            ("Sort", "Cops crítics, fallades, paràlisis, retrocessos, efectes secundaris, confusió i descongelacions. No compta per jutjar les "
             "decisions, però sí per entendre per què ha canviat la partida."),
            ("Limitacions", f"El simulador exagera les diferències entre jugades: els punts perduts que veus són només el {CONFIANCA:.0%} del que ell diu, "
             "que és el que es perd de veritat a les partides reals. No es jutja quins quatre Pokémon portes ni a qui fas entrar quan un cau. És una "
             "estimació: fes-la servir per trobar què revisar, no com un veredicte."),
        ]}


def main() -> None:
    from aprenentatge.informe_html import render
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("partida", help="combat del servidor local (identificador o fitxer), o repetició (identificador, enllaç o fitxer)")
    ap.add_argument("--jugador", help="p1, p2 o el nom del jugador (per defecte, p1)")
    ap.add_argument("--sortida", type=Path, help="fitxer HTML (per defecte, informes/)")
    ap.add_argument("--anonim", action="store_true", help="sense els noms dels jugadors")
    ap.add_argument("--no-obrir", action="store_true", help="no obrir el navegador")
    ap.add_argument("--processos", type=int, default=4, help="processos del motor")
    ap.add_argument("--format", help=argparse.SUPPRESS)          # el posa agent/play_vs_human.py; aquí ja se sap
    ap.add_argument("--esperar-equips", type=float, default=0.0, metavar="SEGONS", help="esperar que el servidor local desi el combat")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    r = construeix(llegeix(a.partida, a.esperar_equips), a.jugador, a.anonim, a.processos)
    path = a.sortida or OUT / f"informe_{r['partida']['id'] or 'vgc'}_{r['jo']}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(r), encoding="utf-8")
    print(f"Informe: {path}")
    if not a.no_obrir:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    main()
