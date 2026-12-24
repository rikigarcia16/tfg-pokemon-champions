"""D'un combat de VGC a una situació completa, que és el que necessiten el motor i la llista de jugades.

El motor de Showdown (vgc/motor.js) només pot jugar un torn si sap tot dels vuit Pokémon. El que es
veu ve del lector (vgc/lector.py); la resta:
  - Costat propi: la petició del servidor i l'equip (objectes, moviments i punts exactes).
  - Costat del rival: el conjunt conegut de l'espècie que millor encaixa amb el que ja ha
    ensenyat (vgc/conjunts.py), i els Pokémon que més se solen portar pels que encara no han sortit.

Una situació és un diccionari amb "temps", "terreny", "torns", "torn" i, per a cada costat, els
"mons" (els dos primers són els que hi ha al camp, llocs a i b), les "condicions" i "mega_usada".
"""

from __future__ import annotations

from agent import dex
from agent.dex import to_id
from vgc.conjunts import Conjunts, conjunts, punts_suposats
from vgc.lector import Combat, Costat, Mon

BUIT = {"ps": 0.0, "estat": "", "passats": 0, "objecte_perdut": False, "boosts": {}, "volatils": {},
        "ha_mogut": False, "ultim": "", "proteccions": 0, "perish": 0, "encore": "", "disable": "", "tipus": [],
        "ps_sub": 0.25, "carrega": ""}


def forma(especie: str) -> str:
    """Nom que entén el motor: les formes que el dex no té (Vivillon-Pokeball) cauen a la base."""
    e = dex.species(especie) or dex.species(especie.split("-")[0])
    return e["name"] if e else especie


def _habilitat(especie: str, habilitat: str) -> str:
    """Una mega té sempre la seva habilitat, no la que tenia abans."""
    e = dex.species(especie)
    if "-Mega" in especie and e and e.get("abilities"):
        return to_id(e["abilities"][0])
    return to_id(habilitat)


def fitxa(m: Mon | None, conjunt: dict, nom: str = "", vist: bool = True) -> dict:
    """Un Pokémon de la situació: el conjunt que porta (o se suposa) i com està ara."""
    especie = forma(m.especie if m is not None else conjunt["especie"])
    out = {**BUIT, "especie": especie, "base": forma(conjunt["especie"]), "nom": nom or (m.nom if m else especie),
           "objecte": conjunt["objecte"], "habilitat": _habilitat(especie, conjunt["habilitat"]),
           "moviments": list(conjunt["moviments"])[:4] or ["struggle"], "natura": conjunt["natura"],
           "punts": dict(conjunt["punts"]) or punts_suposats(conjunt["natura"], conjunt["especie"]), "vist": vist}
    if m is None:
        return {**out, "ps": 1.0}
    out.update(ps=0.0 if m.caigut else m.ps, estat=m.estat, passats=m.passats, objecte_perdut=m.objecte_perdut,
               boosts={k: v for k, v in m.boosts.items() if v}, volatils=dict(m.volatils), ha_mogut=m.ha_mogut,
               ultim=m.ultim, proteccions=m.proteccions, perish=m.perish, encore=m.encore, disable=m.disable,
               tipus=list(m.tipus), ps_sub=m.ps_sub, carrega=m.carrega)
    if m.objecte and not m.objecte_perdut:
        out["objecte"] = to_id(m.objecte)
    return out


def _ordena(c: Costat, fitxes: dict[str, dict], altres: list[dict]) -> list[dict]:
    """Els dos del camp primer, en el seu lloc. Un lloc buit l'ocupa un que ja ha caigut."""
    camp = [fitxes.get(m.nom) if m is not None and not m.caigut else None for m in c.camp]
    resta = [f for f in fitxes.values() if all(f is not x for x in camp)] + altres
    caiguts = [f for f in resta if f["ps"] <= 0]
    for i in (0, 1):
        if camp[i] is None:
            f = caiguts.pop(0) if caiguts else None
            if f is None:                       # no n'hi ha cap: el combat encara no ha començat de debò
                f = resta[0]
            resta = [x for x in resta if x is not f]
            camp[i] = f
    return camp + resta


def costat_public(b: Combat, clau: str, conj: Conjunts, usa_full: bool = True) -> dict:
    """Un costat tal com el pot suposar qui només veu el combat (el del rival)."""
    c = b.costats[clau]
    fitxes = {}
    for m in c.mons:
        full = c.full.get(to_id(m.previa.rstrip("-*"))) or c.full.get(to_id(m.especie.split("-Mega")[0])) if usa_full else None
        conjunt = conj.probable(m.previa.rstrip("-*") or m.especie, moviments=m.moviments, objecte=m.objecte,
                                habilitat="" if m.mega else m.habilitat, full=full)
        fitxes[m.nom] = fitxa(m, conjunt)
    altres = []
    vistos = {to_id(m.previa.rstrip("-*") or m.especie) for m in c.mons}
    falten = sorted((e for e in (p.rstrip("-*") for p in c.previa) if to_id(e) not in vistos),
                    key=lambda e: -conj.taxes(e)[0])
    for e in falten[:c.per_veure()]:
        full = c.full.get(to_id(e)) if usa_full else None
        altres.append(fitxa(None, conj.probable(e, full=full), nom=e, vist=False))
    return {"mons": _ordena(c, fitxes, altres), "condicions": dict(c.condicions), "mega_usada": c.mega_usada}


def _ps(text: str) -> tuple[float, str]:
    parts = text.split()
    if parts[0] == "0":
        return 0.0, ""
    a, _, m = parts[0].partition("/")
    return int(a) / int(m or 100), parts[1] if len(parts) > 1 else ""


def costat_propi(b: Combat, clau: str, peticio: dict, propis: list[dict]) -> dict:
    """El costat de qui decideix: exacte, amb la petició del servidor (|request|) i el seu equip."""
    c = b.costats[clau]
    per_especie = {to_id(x["especie"]): x for x in propis}
    mons = []
    for i, p in enumerate(peticio["side"]["pokemon"]):
        nom = p["ident"].split(":", 1)[1].strip()
        especie = p["details"].split(",")[0].strip()
        base = to_id(especie.split("-Mega")[0])
        conjunt = per_especie.get(base) or per_especie.get(to_id(nom)) or next(
            (x for k, x in per_especie.items() if k[:5] == base[:5]), None)
        if conjunt is None:
            conjunt = {"especie": especie, "objecte": p["item"], "habilitat": p["baseAbility"], "natura": "serious",
                       "moviments": [to_id(x) for x in p["moves"]], "punts": {}}
        m = c.per_nom.get(nom)
        f = fitxa(m, conjunt, nom=nom)
        f["especie"] = forma(especie)
        f["ps"], f["estat"] = _ps(p["condition"])
        f["moviments"] = [to_id(x) for x in p["moves"]][:4] or f["moviments"]
        f["habilitat"] = to_id(p.get("ability") or p["baseAbility"])
        if p["item"]:
            f["objecte"], f["objecte_perdut"] = p["item"], False
        elif f["objecte"]:
            f["objecte_perdut"] = True
        f["comanda"] = bool(p.get("commanding"))
        if i >= 2:                              # al banc no hi ha res del que dura al camp
            f.update({k: BUIT[k] for k in ("boosts", "volatils", "ha_mogut", "ultim", "proteccions", "perish",
                                           "encore", "disable", "tipus", "carrega")})
        mons.append(f)
    return {"mons": mons, "condicions": dict(c.condicions), "mega_usada": c.mega_usada}


def situacio(b: Combat, jo: str, conj: Conjunts | None = None, peticio: dict | None = None,
             propis: list[dict] | None = None, usa_full: bool = True) -> dict:
    """La situació completa. Sense petició, els dos costats es dedueixen del que és públic."""
    conj = conj or conjunts()
    rival = "p2" if jo == "p1" else "p1"
    costats = {rival: costat_public(b, rival, conj, usa_full),
               jo: costat_propi(b, jo, peticio, propis or []) if peticio else costat_public(b, jo, conj, usa_full)}
    return {"torn": b.torn, "temps": b.temps, "terreny": b.terreny, "torns": dict(b.torns),
            "costats": {"p1": costats["p1"], "p2": costats["p2"]}}


def base(m: Mon) -> str:
    """L'espècie amb què un Pokémon surt a la previsualització de l'equip."""
    return m.previa.rstrip("-*") or m.especie


def que_porta(c: Costat, conj: Conjunts) -> list[tuple[str, str]]:
    """[(espècie, nom)] dels Pokémon que portava un jugador, sabent com ha anat tota la partida: els que han
    sortit i, en lloc dels que no s'han vist mai, els que més se solen portar. Dels segons no n'hi ha cap
    marca: que un Pokémon no hagi sortit mai vol dir gairebé segur que el jugador ha guanyat, i un model que
    ho pogués veure faria trampa."""
    vistos = [(base(m), m.nom) for m in c.mons]
    ids = {to_id(e) for e, _ in vistos}
    altres = sorted((e for e in (p.rstrip("-*") for p in c.previa) if to_id(e) not in ids), key=lambda e: -conj.taxes(e)[0])
    return vistos + [(e, e) for e in altres[:c.per_veure()]]


def posa_banc(costat: dict, portats: list[tuple[str, str]], fulls: dict, conj: Conjunts) -> None:
    """A una repetició, el banc del jugador que decideix (portats: que_porta): ell ja sabia qui hi tenia,
    encara que no hagués sortit."""
    mons = costat["mons"]
    coneguts = {m["nom"] for m in mons if m["vist"]}
    falten = [(e, nom) for e, nom in portats if nom not in coneguts]
    for j, m in enumerate(mons):
        if not m["vist"] and falten:
            e, nom = falten.pop(0)
            mons[j] = fitxa(None, conj.probable(e, full=fulls.get(to_id(e))), nom=nom)


AMB_OBJECTIU = ("normal", "any", "adjacentFoe", "adjacentAlly", "adjacentAllyOrSelf")


def jugada_feta(accions: list, costat: dict, lloc: int, clau: str) -> str | None:
    """El que va fer aquest torn el Pokémon d'un lloc, com ho diu el motor ("move fakeout 1", "switch 3").
    None si no se sap: ha caigut o l'han fet recular abans de moure's, dormia..."""
    m = costat["mons"][lloc]
    meves = [a for a in accions if a["qui"] == m["nom"]]
    fet = next((a for a in meves if a["tipus"] in ("mov", "canvi")), None)
    if fet is None or m["ps"] <= 0:
        return None
    if fet["tipus"] == "canvi":
        noms = [x["nom"] for x in costat["mons"]]
        return f"switch {noms.index(fet['a']) + 1}" if fet["a"] in noms else None
    a, obj = "", fet["objectiu"]
    if (dex.move(fet["mov"]) or {}).get("target") in AMB_OBJECTIU:
        if len(obj) < 3 or obj[2] not in "ab":
            return None
        a = f" {'-' if obj[:2] == clau else ''}{1 + 'ab'.index(obj[2])}"
    return f"move {fet['mov']}{a}{' mega' if any(x['tipus'] == 'mega' for x in meves) else ''}"


def foto(b: Combat) -> dict:
    """L'estat públic del combat en el format de vgc/motor.js, per al model (vgc/caracteristiques.py)."""
    out = {"torn": b.torn, "temps": b.temps, "temps_t": b.torns.get("temps", 0) if b.temps else 0,
           "terreny": b.terreny, "terreny_t": b.torns.get("terreny", 0) if b.terreny else 0,
           "tr": b.torns.get("trickroom", 0), "gravity": b.torns.get("gravity", 0), "guanya": b.guanyador}
    for k, c in b.costats.items():
        camp = [None if m is None or m.caigut else
                [m.especie, m.ps, m.estat, [m.boosts[s] for s in ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")],
                 sorted(m.volatils), 0 if m.ha_mogut else 1, m.proteccions, m.perish] for m in c.camp]
        banc = [[m.especie, 0.0 if m.caigut else m.ps, m.estat] for m in c.banc()] + [["", 1.0, ""]] * c.per_veure()
        banc += [[m.especie, 0.0, ""] for m in c.camp if m is not None and m.caigut]
        out[k] = {"vius": c.vius(), "mega": int(c.mega_usada), "c": dict(c.condicions), "camp": camp, "banc": banc}
    return out
