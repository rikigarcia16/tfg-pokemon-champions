"""Precisió REAL de les decisions: l'acció triada comparada amb les alternatives.

    python -m aprenentatge.qualitat                 # partides de validació i prova (no vistes)
    python -m aprenentatge.qualitat --max 300       # prova ràpida amb 300 partides

La precisió a l'estil de Lichess copiada tal qual mesura qui guanya i no com es juga
(results/precisio/resultats.md), perquè el canvi de Win% d'un torn barreja les dues decisions
i l'atzar. Aquí, per a cada torn i jugador:
  1. es reconstrueix l'estat complet a l'inici del torn (lector de repeticions)
  2. el simulador calcula la Win% esperada de cada opció contra el que s'espera del rival
     (aprenentatge/simulador.py: matriu d'accions i equilibri de joc de suma zero), mirant dos torns
     (TORNS): amb un de sol, les jugades que preparen el següent surten pitjor del que són
  3. els valors es calibren amb partides reals (calibrated): el simulador és optimista i exagera les
     diferències entre opcions
  4. pèrdua = valor de la millor opció − valor de l'opció triada; i la precisió de Lichess
     amb aquestes dues Win% (precisio.move_accuracy)
La sort ja no hi entra: es compara la mateixa situació amb opcions diferents.

Què sap el jugador: els seus moviments, objectes i Pokémon (tots els que es veuen a la
partida, també més tard: ell els coneix), i del rival només el que s'ha vist fins al torn;
la resta del rival la suposa el simulador amb la taula d'ús (agent/data/us_rival.json).
Només es jutgen les decisions amb dues opcions o més i on l'acció feta és entre les opcions. Si el
Pokémon cau abans de moure's o no pot actuar, el registre no diu quin moviment havia triat: llavors
es jutja si s'havia de quedar (amb el millor moviment que tenia) o canviar (chosen_option).

Validació, de tres maneres:
  - igual que per a la versió de Lichess, la precisió ha de pujar amb el rànquing TAMBÉ quan es
    fixen el resultat i el rànquing del rival
  - els punts que es marquen s'han de perdre de veritat: qui tria una opció que val 10 punts menys
    que la millor ha de guanyar un 10% menys del que valia la millor (loss_check)
  - el valor de la millor opció, que és la gràfica de l'informe, ha de predir qui guanya (chart_check)
Escriu aprenentatge/dades/qualitat/ (privat) i, segons les opcions, results/qualitat_apren/ (--aprendre, el de
l'informe), results/qualitat_equip/ (--equip-complet) o results/qualitat/ (sense aprendre del rival).
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import gzip
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from agent import dex, perfil, rival
from agent.estimator import damage_fraction
from agent.inferencia import Calibrador, mon_key
from aprenentatge.cops import HitTracker
from aprenentatge.parser import Mon, parse_log, to_id
from aprenentatge.precisio import band_by_result, game_accuracy, load_model, move_accuracy, win_p1
from aprenentatge.simulador import (SIM_OPTIONS, _perfil, cell_value, clone, deepen, entry_values, legal_actions,
                                    option_values, view)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "aprenentatge" / "dades"
OUT_PRIVATE = DATA / "qualitat"
RESULTS = ROOT / "results" / "qualitat"
DECISIONS = "decisions.parquet"
FORMATS = ("gen9championsbssregmb", "gen9championsbssregmc", "gen9championsbssregmd")
_MODEL = None
LEARN = False          # --aprendre: el simulador fa servir el que s'aprèn dels cops vistos
TORNS = 2              # quants torns mira el simulador per valorar cada opció (--torns)
FULL_TEAM = False      # --equip-complet: suposar també els moviments que al jugador no se li han vist

# Calibratge del que diu el simulador, mesurat amb partides reals (results/qualitat_apren/resultats.md):
#   - El valor d'una opció surt massa alt, perquè és el màxim d'unes quantes estimacions i perquè suposa
#     que el rival de vegades juga a l'atzar: els valors dels dos jugadors d'un mateix torn haurien de
#     sumar 100 i en sumen 108. Se'n resta el que sobra, en log-odds (optimism_check).
#   - Les diferències entre opcions surten massa grans: la millor ho és, en part, per l'error que li ha
#     tocat. Només compta la part que es perd de veritat (trust_check).
#   - I encara menys si el jugador no ataca (Swords Dance, Recover, un estat, Protect...) i la millor és
#     un atac: el que en treu es cobra més enllà de dos torns i depèn de coses que ell sap i el simulador no.
#     També quan tria qui entra després d'un KO, que només es valora amb el torn següent.
#   - Mentre es juga no hi ha res del tot segur: quan en diu més d'un 99%, es guanyen el 98% de les partides.
OPTIMISM = 0.2
SURE = 99.0
LOSS_TRUST = 0.7
ATTACK_TRUST = 0.3
ENTRY_TRUST = 0.4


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


def exact_stats(sets: list[dict]) -> dict:
    """{forma: estadístiques} dels conjunts d'un equip que se sap sencer (punts i naturalesa), per a
    totes les formes que pot tenir cada Pokémon durant el combat (la mega, Mimikyu-Busted...)."""
    out = {}
    for s in sets:
        name = s.get("species") or s.get("name", "")
        for form in dex.forms(name) if s.get("evs") else []:
            stats = dex.set_stats(form, s["evs"], s.get("nature", ""), base_form=name)
            if stats:
                out[form] = stats
    return out


def turn_states(log: str, learn: bool = False, teams: dict | None = None):
    """Estat a l'inici de cada torn. Cada Mon guarda dues versions del que se'n sap:
    el que s'ha vist fins ara (moves_now, item_now) i el de tota la partida (el que en sap
    el seu jugador). perspective() tria la que toca per a cada jugador.

    learn=True: cada estat porta també el que s'ha après dels cops i de l'ordre dels torns vistos
    fins llavors (agent/inferencia.py, atribut calibrador), que el simulador fa servir per corregir
    el dany i la velocitat.
    teams: equips complets coneguts (apply_teams): el que en sap el seu jugador és tot l'equip, amb
    les estadístiques exactes.

    final.forced: els canvis després d'un KO, [(estat just abans que entri, costat, torn, espècie que
    entra)]. No hi són els dels torns en què han caigut els dos actius: es tria alhora, sense saber
    qui farà entrar l'altre."""
    snaps, forced = [], []
    cal = tracker = None
    exact = {key: exact_stats(sets) for key, sets in (teams or {}).items()} if _perfil() else {}
    if learn:
        cal = Calibrador()

        def view_fn(b, key, mon):
            b.sides[key].stats = exact.get(key, {})
            return view(b, key, mon)

        def learn_key(v, key, species):      # None: un Pokémon del qual ja se sap tot
            return mon_key(key, species) if v.is_opponent else None

        def on_hit(h):
            if h.clean:
                pred = damage_fraction(h.att, h.dfn, h.move, h.weather)
                cal.observe(learn_key(h.att, h.att_key, h.att_species), learn_key(h.dfn, h.dfn_key, h.dfn_species),
                            h.physical, pred, h.real, h.hp_before, own_stat=h.own_stat if _perfil() else "")

        def on_order(o):
            cal.observe_order(*((learn_key(o.views[k], k, o.species[k]), *o.views[k].speed_options(o.weather))
                                for k in (o.first, o.second)), o.trick_room)

        tracker = HitTracker(on_hit, view_fn=view_fn, own_battle=False, on_order=on_order if _perfil() else None)

    both_down = set()                # torns en què han caigut els dos actius

    def snapshot(b):
        if tracker is not None:
            tracker.close()          # el darrer cop, abans de guardar el que se n'ha après
        for key, stats in exact.items():
            b.sides[key].stats = stats
        c = clone(b)
        c._orig = {key: list(zip(c.sides[key].mons, b.sides[key].mons)) for key in c.sides}
        if cal is not None:
            c.calibrador = copy.deepcopy(cal)
        return c

    def on_line(b, line):
        if line.startswith("|switch|"):
            key = line[8:10]
            down = [k for k, s in b.sides.items() if s.active is not None and s.active.fainted]
            if len(down) == 2:
                both_down.add(b.turn)
            elif key in down and b.turn not in both_down:
                forced.append((snapshot(b), key, b.turn, line.split("|")[3].split(",")[0]))
        if tracker is not None:
            tracker.before(b, line)

    final = parse_log(log, on_turn=lambda b: snaps.append(snapshot(b)), line_hook=on_line)
    final.forced = forced
    if teams:
        apply_teams(final, teams)
    for c in snaps + [f[0] for f in forced]:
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
        if not mine:
            side.stats = {}
        for m in side.mons + side.reserve:
            m.moves = list(m.moves_all if mine else m.moves_now)
            m.item = m.item_all if mine else m.item_now
            m.ability = getattr(m, "ability_all" if mine else "ability_now", m.ability)
            m.final_species = m.final_all if mine else ""
    return s


def usual_moves(st, key: str) -> None:
    """Als Pokémon de 'key' que no se'ls han vist els quatre moviments, hi afegeix els que l'espècie sol
    portar (com ja es fa amb els del rival). Sense això, un Pokémon que no ha arribat a atacar no tindria
    res a fer al torn següent i entrar-hi semblaria sempre una mala idea."""
    side = st.sides[key]
    for m in side.mons + side.reserve:
        known = [mv for mv in m.moves if dex.move(mv)]
        if len(known) < 4:
            m.moves = list(m.moves) + rival.likely_moves(m.species, known)


def stayed_in(row: dict, key: str) -> bool:
    """El Pokémon de 'key' s'ha quedat al camp, però el registre no diu quin moviment havia triat:
    ha caigut abans de moure's o no ha pogut actuar (adormit, paralitzat, espantat...)."""
    accio = row.get(f"{key}_accio", "")
    return accio.startswith("cant") if accio else bool(row.get(f"{key}_cau_abans"))


def possible_actions(pst, key: str, row: dict) -> list:
    """Opcions d'un jugador que no se sap què ha triat: s'ha quedat al camp, però sense que es vegi amb quin
    moviment, o la partida s'ha acabat abans. Si no se li coneixen els quatre, s'hi afegeixen els que
    l'espècie sol portar: quedar-se val el que valgui el millor. No es recomanen mai: si el millor és un
    d'aquests, quedar-se era la bona decisió."""
    known = legal_actions(pst, key)
    mega = bool(row.get(f"{key}_mega", 0))
    return known + [a for a in legal_actions(pst, key, hypothetical_stab="usage")
                    if a.kind == "move" and a.mega == mega and a not in known]


def hidden_moves(actions, mega) -> list[int]:
    """Les opcions compatibles amb haver-se quedat al camp: els moviments (amb la mega, si s'ha vist)."""
    return [i for i, a in enumerate(actions) if a.kind in ("move", "stab") and a.mega == bool(mega)]


def chosen_option(ev, row: dict, key: str, stayed: bool, choice: tuple | None = None) -> tuple[int | None, bool]:
    """(opció que ha triat el jugador, si se sap exactament quina era).
    choice: (acció, mega) que va triar segons el servidor local, encara que no l'arribés a fer.
    Sense choice, si s'ha quedat al camp i no se sap amb quin moviment, compta com el millor que
    tenia: es jutja si s'havia de quedar, i la pèrdua és la mínima que pot haver tingut."""
    accio, mega = choice or (row.get(f"{key}_accio", ""), row.get(f"{key}_mega", 0))
    exact = next((i for i, a in enumerate(ev.actions) if a.matches(accio, mega)), None)
    if exact is not None or not stayed:
        return exact, True
    moves = hidden_moves(ev.actions, row.get(f"{key}_mega", 0))
    if not moves or len(moves) == len(ev.actions):       # només es podia quedar: no hi ha res a jutjar
        return None, False
    seen = [i for i in moves if ev.deep_rows and i in ev.deep_rows]      # només es comparen els mirats
    return max(seen or moves, key=lambda i: ev.values[i]), False


def rival_mix(ev, row: dict, key: str, stayed: bool) -> np.ndarray | None:
    """La jugada que ha fet de veritat el rival de 'key', com a pes de cada columna d'ev: tot a la seva. Si
    només se sap que s'ha quedat (stayed), els seus moviments segons el que se n'esperava. None si el
    simulador no preveia la jugada: un Pokémon o un moviment que encara no s'havia vist."""
    opp = "p2" if key == "p1" else "p1"
    accio, mega = row.get(f"{opp}_accio", ""), row.get(f"{opp}_mega", 0)
    those = [j for j, o in enumerate(ev.opponent_actions) if accio and o.matches(accio, mega)][:1] \
        or (hidden_moves(ev.opponent_actions, mega) if stayed else [])
    if not those:
        return None
    mix, w = np.zeros(len(ev.opponent_actions)), ev.opponent_mix[those]
    mix[those] = w / w.sum() if w.sum() > 1e-6 else 1 / len(those)
    return mix


def value_against(ev, i: int, row: dict, key: str, stayed: bool, model=None) -> float | None:
    """Valor de l'opció i de 'key' amb la jugada que el rival ha fet de veritat (rival_mix). model: per
    mirar aquesta jugada del tot (simulador.cell_value), encara que pesés poc."""
    mix = rival_mix(ev, row, key, stayed)
    if mix is None:
        return None
    if model is not None and mix.max() == 1:
        return cell_value(ev, i, int(np.argmax(mix)), key, model)
    return float(ev.matrix[i] @ mix)


def prepares(chosen: str, best: str) -> bool:
    """La jugada triada no ataca i la millor és un atac (Action.label de totes dues)."""
    attacks = ("atac", "atac i canvi (U-turn...)")
    return move_class(best) in attacks and move_class(chosen) not in (*attacks, "canvi")


def loss_factor(chosen: str, best: str, entry: bool = False) -> float:
    """Quina part de la diferència que diu el simulador es compta (entry: qui entra després d'un KO)."""
    return ENTRY_TRUST if entry else ATTACK_TRUST if prepares(chosen, best) else LOSS_TRUST


def realistic(win):
    """La Win% (0-100) d'una opció sense l'optimisme del simulador (OPTIMISM), entre l'1 i el 99% (SURE)."""
    p = np.asarray(win, dtype=float) / 100
    return np.clip(100 * p / (p + (1 - p) * np.exp(OPTIMISM)), 100 - SURE, SURE)


def calibrated(ev):
    """L'avaluació amb què es jutgen les decisions: els valors sense l'optimisme i, de la diferència de
    cada opció amb la millor, només la part que es perd de veritat (loss_factor). La millor no canvia."""
    best = ev.best()
    values, matrix = realistic(ev.values), realistic(ev.matrix)
    factor = np.array([loss_factor(a.label, ev.actions[best].label, ev.entry) for a in ev.actions])
    shift = (1 - factor) * np.maximum(values[best] - values, 0)
    return dataclasses.replace(ev, values=values + shift, matrix=matrix + shift[:, None])


def _decision(gid: str, turn: int, key: str, ev, chosen: int, raw=None) -> dict:
    """ev: l'avaluació calibrada; raw: la del simulador, que es desa per poder canviar el calibratge
    sense tornar a simular res (recalibrate)."""
    raw = raw or ev
    best = ev.best()
    v_best, v_chosen = float(ev.values[best]), float(ev.values[chosen])
    return {
        "id": gid, "torn": turn, "costat": key,
        "opcions": len(ev.actions), "triada": ev.actions[chosen].label,
        "millor": ev.actions[best].label, "valor_millor": round(v_best, 2),
        "valor_triada": round(v_chosen, 2), "perdua": round(v_best - v_chosen, 2),
        "precisio": round(move_accuracy(v_best, v_chosen), 2),
        "posicio": int(np.where(np.argsort(-ev.values) == chosen)[0][0]) + 1,
        "es_la_millor": chosen == best or abs(v_best - v_chosen) < 1e-9,
        "feta": True, "tria_vista": True, "entrada": ev.entry,
        "sim_millor": round(float(raw.values[best]), 2), "sim_triada": round(float(raw.values[chosen]), 2),
    }


def _unjudged(gid: str, row: dict, key: str, ev, model, stayed: bool, opponent_stayed: bool,
              facts=None, st=None, after=None) -> dict:
    """Un torn sense res a comparar: només hi havia una opció (o quedar-se amb algun dels moviments, stayed),
    o no se sap què ha triat el jugador. En surt el valor a l'inici del torn i, si no podia triar, també
    amb la jugada real del rival i el que ha passat (_told)."""
    ev = deepen(ev, key, model) if TORNS > 1 and len(ev.actions) > 1 else ev
    best = ev.best()
    value = round(float(realistic(ev.values[best])), 2)
    out = {"id": gid, "torn": int(row["torn"]), "costat": key, "entrada": False, "jutjada": False,
           "valor_millor": value}
    if len(ev.actions) > 1 and not (stayed and all(a.kind != "switch" for a in ev.actions)):
        return out
    real = value_against(ev, best, row, key, opponent_stayed, model)
    return out | {"valor_triada": value} | _told(facts, st, key, ev, best, row, opponent_stayed, after) \
        | ({} if real is None else {"valor_amb_rival": round(float(realistic(real)), 2)})


def _told(facts, st, key: str, ev, i: int, row: dict, stayed: bool, after) -> dict:
    """El camp 'fets' d'un torn (evaluate_game, facts), si el simulador preveia la jugada del rival."""
    mix = None if facts is None else rival_mix(ev, row, key, stayed)
    return {} if mix is None else {"fets": facts(st, key, ev, i, mix, after)}


def evaluate_game(gid: str, log: str, model, learn: bool | None = None, detail=None, facts=None,
                  teams: dict | None = None, choices: dict | None = None, me: str = "",
                  part: tuple[int, int] = (0, 1)) -> list[dict]:
    """Cada decisió de la partida comparada amb les alternatives: l'acció de cada torn i, després
    d'un KO, qui entra (entrada). learn: corregir el dany amb els cops vistos fins llavors (per
    defecte, el que digui --aprendre).

    detail(estat, costat, avaluacio, triada, millor, tria_vista, model) -> dict: camps que s'afegeixen
    a cada decisió (l'informe de partida hi posa les alternatives i el perquè).
    facts(estat, costat, avaluacio, triada, jugada del rival (rival_mix), estat al final) -> dict: a cada torn
    de me on el simulador preveia la jugada del rival, el que ha passat i el que se n'esperava ('fets').
    teams: equips complets coneguts (turn_states).
    choices: {torn: {costat: (acció, mega)}}, el que va triar cada jugador (informe.parse_choices).
    me: el jugador de l'informe (cap, a les validacions). Del seu costat surten tots els torns, també els
    que no es poden jutjar (_unjudged), perquè la gràfica els necessita; i el valor amb la jugada que el
    rival ha fet de veritat es mira del tot (simulador.cell_value), encara que fos poc esperada.
    part: (n, de quants): només els torns n, n + de quants... (evaluate_split)."""
    final, snaps = turn_states(log, learn=LEARN if learn is None else learn, teams=teams)
    out = []
    for st, row, after in list(zip(snaps, final.rows, [*snaps[1:], final]))[part[0]::part[1]]:
        stayed = {k: stayed_in(row, k) for k in ("p1", "p2")}
        picked = (choices or {}).get(int(row["torn"]), {})
        for key in ("p1", "p2"):
            acted = bool(row.get(f"{key}_accio") or stayed[key] or picked.get(key))
            if not acted and key != me:
                continue
            pst = perspective(st, key)
            guess = (stayed[key] or not acted) and not picked.get(key)
            mine = possible_actions(pst, key, row) if guess else legal_actions(pst, key)
            usual_moves(pst, key)              # els que no s'han vist: només al torn següent (deepen)
            ev = option_values(pst, key, model, mine=None if FULL_TEAM else mine)
            if ev is None:
                continue
            opponent_stayed = stayed["p2" if key == "p1" else "p1"]
            chosen, known = None, False
            if acted and len(ev.actions) > 1:
                chosen, known = chosen_option(ev, row, key, stayed[key], picked.get(key))
            if chosen is None:
                if key == me:
                    out.append(_unjudged(gid, row, key, ev, model, stayed[key], opponent_stayed, facts, pst, after))
                continue
            if TORNS > 1:
                ev = deepen(ev, key, model, extra_rows=[chosen])
                chosen, known = chosen_option(ev, row, key, stayed[key], picked.get(key))
            raw, ev = ev, calibrated(ev)
            item = _decision(gid, int(row["torn"]), key, ev, chosen, raw)
            item.update(feta=not stayed[key], tria_vista=known)
            real = value_against(raw, chosen, row, key, opponent_stayed, model if key == me else None)
            if real is not None:           # el valor amb la jugada que el rival ha fet de veritat
                shift = ev.values[chosen] - realistic(raw.values[chosen])
                item["valor_amb_rival"] = round(float(realistic(real) + shift), 2)
            if key == me:
                item.update(_told(facts, pst, key, raw, chosen, row, opponent_stayed, after))
            if detail is not None:
                item.update(detail(pst, key, ev, chosen, ev.best(), known, model))
            out.append(item)
    for st, key, turn, species in final.forced[part[0]::part[1]]:
        pst = perspective(st, key)
        usual_moves(pst, key)
        ev = entry_values(pst, key, model, deep=TORNS > 1)
        if ev is None or len(ev.actions) < 2:
            continue
        chosen = next((i for i, a in enumerate(ev.actions) if _base(a.target.species) == _base(species)), None)
        if chosen is not None:
            raw, ev = ev, calibrated(ev)
            item = _decision(gid, turn, key, ev, chosen, raw)
            if detail is not None:
                item.update(detail(pst, key, ev, chosen, ev.best(), True, model))
            out.append(item)
    return out


def _init(learn: bool = False, turns: int = TORNS, table: str | dict = "entrenament", options: dict | None = None,
          full_team: bool = False, usage: str = "entrenament"):
    global _MODEL, LEARN, TORNS, FULL_TEAM
    LEARN, TORNS, FULL_TEAM = learn, turns, full_team
    SIM_OPTIONS.update(options or {})
    perfil.use(table)                     # per defecte, les taules que no han vist les partides amb què es valida
    rival.use(usage)
    _MODEL = load_model()
    _MODEL[0].set_param({"nthread": 1})   # un fil per procés: XGBoost per defecte els fa servir tots


def _work(item):
    gid, log = item
    try:
        return evaluate_game(gid, log, _MODEL), None
    except Exception as exc:  # noqa: BLE001 - una partida rara no ha d'aturar-ho tot
        return [], f"{gid}: {exc.__class__.__name__}: {exc}"


def _work_part(kw: dict) -> list[dict]:
    return evaluate_game(model=_MODEL, **kw)


def evaluate_split(gid: str, log: str, workers: int, learn: bool = True, **kw) -> list[dict]:
    """evaluate_game amb els torns repartits entre uns quants processos: és el que més triga de
    l'informe, i el jugador l'espera en acabar la partida. detail s'ha de poder enviar a un altre procés."""
    args = [dict(gid=gid, log=log, learn=learn, part=(n, workers), **kw) for n in range(workers)]
    with ProcessPoolExecutor(workers, initializer=_init,
                             initargs=(learn, TORNS, perfil.table(), dict(SIM_OPTIONS), False, rival.active)) as pool:
        out = [d for part in pool.map(_work_part, args) for d in part]
    return sorted(out, key=lambda d: (d["entrada"], d["torn"], d["costat"]))       # com evaluate_game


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
    with ProcessPoolExecutor(max_workers=workers, initializer=_init,
                             initargs=(LEARN, TORNS, "entrenament", None, FULL_TEAM)) as pool:
        for i, (res, err) in enumerate(pool.map(_work, items, chunksize=2), start=1):
            rows.extend(res)
            if err:
                errors.append(err)
            if i % 250 == 0:
                print(f"  {i}/{len(items)} partides ({time.time() - t0:.0f} s)", flush=True)
    print(f"  {len(rows)} decisions en {time.time() - t0:.0f} s; {len(errors)} partides amb error")
    for e in errors[:5]:
        print("   ", e)
    d = pd.DataFrame(rows)
    OUT_PRIVATE.mkdir(parents=True, exist_ok=True)
    d.to_parquet(OUT_PRIVATE / DECISIONS, index=False)
    return d, len(errors)


PROTECT_MOVES = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap", "burningbulwark",
                 "endure"}
HEAL_MOVES = {"rest", "wish", "leechseed", "strengthsap", "painsplit"}
FIELD_MOVES = {"reflect", "lightscreen", "auroraveil", "tailwind", "trickroom"}
TRAP_MOVES = {"stealthrock", "spikes", "toxicspikes", "stickyweb"}


def move_class(label: str) -> str:
    """Quina mena de jugada és una opció (Action.label): per veure quines es jutgen pitjor."""
    if label.startswith("canvi"):
        return "canvi"
    mid = label.split(" ")[0]
    mv = dex.move(mid) or {}
    if mv.get("category") != "Status":
        return "atac i canvi (U-turn...)" if mv.get("selfSwitch") else "atac"
    if mid in PROTECT_MOVES:
        return "protecció"
    if mv.get("heal") or mid in HEAL_MOVES:
        return "cura"
    if mv.get("boosts") and mv.get("target") == "self":
        return "millora"
    if mid in TRAP_MOVES:
        return "trampa"
    return "pantalles i camp" if mid in FIELD_MOVES else "substitut" if mid == "substitute" else "estat i altres"


def recalibrate(d: pd.DataFrame) -> pd.DataFrame:
    """Les decisions amb el calibratge d'ara, a partir dels valors que en va dir el simulador: per
    canviar-lo no cal tornar a simular res."""
    if "sim_millor" not in d:                       # decisions desades abans que hi hagués cap calibratge
        d = d.assign(sim_millor=d["valor_millor"], sim_triada=d["valor_triada"])
    if "entrada" not in d:
        d = d.assign(entrada=False)
    best, chosen = realistic(d["sim_millor"]), realistic(d["sim_triada"])
    factor = np.array([loss_factor(a, b, e) for a, b, e in zip(d["triada"], d["millor"], d["entrada"])])
    value = (best - factor * (best - chosen)).round(2)
    best = best.round(2)
    return d.assign(valor_millor=best, valor_triada=value, perdua=(best - value).round(2),
                    precisio=[round(move_accuracy(b, v), 2) for b, v in zip(best, value)])


def by_game(ids, values) -> list[float]:
    """[mitjana, ± IC 95%] comptant cada partida com una sola observació."""
    s = pd.Series(np.asarray(values, dtype=float), index=np.asarray(ids)).groupby(level=0).agg(["sum", "size"])
    mean = s["sum"].sum() / s["size"].sum()
    return [float(mean), float(1.96 * np.sqrt(((s["sum"] - mean * s["size"]) ** 2).sum()) / s["size"].sum())]


def least_squares(columns: list, y, ids) -> tuple[np.ndarray, np.ndarray]:
    """(coeficients, ± IC 95%) de mínims quadrats, comptant cada partida com una sola observació."""
    X, y = np.column_stack(columns).astype(float), np.asarray(y, dtype=float)
    inv = np.linalg.pinv(X.T @ X)
    beta = inv @ (X.T @ y)
    s = pd.DataFrame(X * (y - X @ beta)[:, None]).groupby(np.asarray(ids)).sum().to_numpy()
    return beta, 1.96 * np.sqrt(np.diag(inv @ (s.T @ s) @ inv))


def real_loss(d: pd.DataFrame, g: pd.DataFrame) -> pd.Series:
    """El que s'ha perdut de veritat a cada decisió, amb molt de soroll: el que valia la millor opció menys
    el resultat de la partida (0 o 100), respecte del que surt a qui sí que tria la millor. Qui entra
    després d'un KO es compara a part."""
    gap = d["valor_millor"] - 100.0 * (d["id"].map(g["guanyador"]) == d["costat"])
    return gap - d["entrada"].map(gap[d["perdua"] < 0.5].groupby(d["entrada"]).mean())


def optimism_check(d: pd.DataFrame, g: pd.DataFrame) -> dict:
    """D'on surt OPTIMISM: quant sobra al valor de la millor opció (log-odds, ± IC 95% per partides), de dues
    maneres independents.
      dos jugadors: els valors de tots dos en un mateix torn haurien de sumar 100; no mira qui guanya
      resultats: el que s'ha de restar perquè es guanyin tantes partides com diu el valor"""
    d = d[~d["entrada"]]
    p = np.clip(d["sim_millor"] / 100, 0.005, 0.995)
    d = d.assign(x=np.log(p / (1 - p)), y=(d["id"].map(g["guanyador"]) == d["costat"]).astype(float))
    both = d[d["costat"] == "p1"].merge(d[d["costat"] == "p2"], on=["id", "torn"])

    def fit(x):
        c = 0.0
        for _ in range(20):                                    # Newton: suma(y) = suma(sigmoide(x − c))
            q = 1 / (1 + np.exp(-(x["x"] - c)))
            c += (q - x["y"]).sum() / (q * (1 - q)).sum()
        s = (x["y"] - q).groupby(x["id"]).sum()
        return [float(c), float(1.96 * np.sqrt((s ** 2).sum()) / (q * (1 - q)).sum())]

    out = {"fet_servir": OPTIMISM, "suma_dels_dos": None}
    if len(both):
        out["suma_dels_dos"] = round(float((both["sim_millor_x"] + both["sim_millor_y"]).mean()), 1)
        out["dos jugadors"] = by_game(both["id"], (both["x_x"] + both["x_y"]) / 2)
    for name, part in (("M-C (validació)", "validacio"), ("M-D (prova)", "prova")):
        x = d[d["id"].map(g["particio"]) == part]
        if len(x):
            out[f"resultats, {name}"] = fit(x)
    return {k: [round(v, 3) for v in x] if isinstance(x, list) else x for k, x in out.items()}


def trust_check(d: pd.DataFrame, g: pd.DataFrame) -> dict:
    """D'on surten LOSS_TRUST, ATTACK_TRUST i ENTRY_TRUST: quina part de la diferència entre la millor opció
    i la triada es perd de veritat (pendent de real_loss contra la diferència, sense terme constant; ± IC
    95%). L'última fila fixa el rànquing dels dos jugadors: qui tria pitjor també sol jugar pitjor la resta
    de la partida, i això no és culpa de la decisió."""
    kinds = {"la resta": LOSS_TRUST, "preparar-se en lloc d'atacar": ATTACK_TRUST,
             "qui entra després d'un KO": ENTRY_TRUST}
    rest, prep, entry = kinds
    d = d[d["tria_vista"]]
    d = d.assign(dif=realistic(d["sim_millor"]) - realistic(d["sim_triada"]), part=d["id"].map(g["particio"]),
                 mena=np.where(d["entrada"], entry, [prep if prepares(a, b) else rest
                                                     for a, b in zip(d["triada"], d["millor"])]))
    out = {kind: {"fet_servir": factor} for kind, factor in kinds.items()}

    def add(kind, name, n, beta, ci):
        out[kind][name] = {"decisions": int(n), "factor": [round(float(beta), 3), round(float(ci), 3)]}

    for name, parts in (("M-C (validació)", ("validacio",)), ("M-D (prova)", ("prova",)),
                        ("totes", ("validacio", "prova"))):
        x = d[d["part"].isin(parts)]
        if not len(x):
            continue
        x = x.assign(real=real_loss(x, g))
        for kind, z in x[x["dif"] > 0].groupby("mena"):
            add(kind, name, len(z), *(v[0] for v in least_squares([z["dif"]], z["real"], z["id"])))
    p1 = d["costat"] == "p1"
    own, other = (d["id"].map(g[f"rating_{side}"]) for side in ("p1", "p2"))
    x = d.assign(real=real_loss(d, g), own=own.where(p1, other), other=other.where(p1, own))
    x = x.dropna(subset=["own", "other"])
    if len(x):
        terms = [x["dif"] * (x["mena"] == kind) for kind in kinds]
        beta, ci = least_squares([*terms, np.ones(len(x)), x["entrada"], x["own"] / 100, x["other"] / 100],
                                 x["real"], x["id"])
        for i, kind in enumerate(kinds):
            if terms[i].any():
                add(kind, "totes, amb el rànquing dels dos fixat", (terms[i] > 0).sum(), beta[i], ci[i])
    return out


def loss_check(d: pd.DataFrame, g: pd.DataFrame) -> dict:
    """Els punts que es marquen, es perden de veritat? Compara la pèrdua que diu l'informe amb real_loss:
      pendent: perdut de veritat = a + b·pèrdua; b = 1 si es perd tot el que es marca, 0 si només és soroll
      marques: per franja, els punts que diu que es perden i els que s'han perdut de veritat
    Els errors (± IC 95%) compten cada partida com una sola observació: les decisions d'una mateixa
    partida comparteixen el resultat."""
    d = d[d["tria_vista"]].copy() if "tria_vista" in d else d.copy()
    if "entrada" not in d:
        d["entrada"] = False
    d["real"] = real_loss(d, g)
    d["classe"] = np.where(d["entrada"], "qui entra després d'un KO", d["triada"].map(move_class))

    def slope(x):
        beta, ci = least_squares([np.ones(len(x)), x["perdua"]], x["real"], x["id"])
        return [round(float(beta[1]), 3), round(float(ci[1]), 3)]

    def marks(x):
        if not len(x):
            return {"decisions": 0}
        return {"decisions": int(len(x)), "diu": round(float(x["perdua"].mean()), 1),
                "real": [round(v, 1) for v in by_game(x["id"], x["real"])]}

    p = np.clip(d["valor_triada"] / 100, 0.005, 0.995)
    won = d["id"].map(g["guanyador"]) == d["costat"]
    loss = d["perdua"]
    return {
        "decisions": int(len(d)), "pendent": slope(d),
        "log_loss_triada": round(float(-np.where(won, np.log(p), np.log(1 - p)).mean()), 4),
        "fraccio_marcada": round(float((loss >= 5).mean()), 4),
        "marques": {name: marks(d[(loss >= lo) & (loss < hi)]) for name, lo, hi in
                    (("de 5 a 10 punts", 5, 10), ("de 10 a 15", 10, 15), ("15 o més", 15, 1000), ("totes", 5, 1000))},
        "per_classe": {c: {"totes": int(len(x)), "pendent": slope(x), "marques": marks(x[x["perdua"] >= 5])}
                       for c, x in sorted(d.groupby("classe"), key=lambda kv: -len(kv[1])) if len(x) >= 200},
    }


def model_at_start(d: pd.DataFrame) -> np.ndarray:
    """Win% que diu el model tot sol a l'inici del torn de cada decisió, per a qui decideix."""
    t = pd.read_parquet(DATA / "dataset" / "torns.parquet")
    t = t[t["id"].isin(set(d["id"]))].reset_index(drop=True)
    t["win"] = win_p1(t, load_model())
    win = t.set_index(["id", "torn"])["win"].reindex(pd.MultiIndex.from_frame(d[["id", "torn"]])).to_numpy()
    return np.where(d["costat"] == "p1", win, 100 - win)


def chart_check(d: pd.DataFrame, g: pd.DataFrame, model: np.ndarray) -> dict:
    """La gràfica de l'informe és el valor de la millor opció del jugador, que ja mira els torns següents.
    Prediu qui guanya millor que el model tot sol (model: model_at_start(d))? Log-loss de cadascun, la
    diferència (± IC 95% per partides) i el calibratge: quan diu X%, quantes d'aquestes partides es guanyen."""
    keep = ~d["entrada"].to_numpy(bool) & ~np.isnan(model)
    d, model = d[keep], model[keep]
    won = (d["id"].map(g["guanyador"]) == d["costat"]).to_numpy(float)
    value = d["valor_millor"].to_numpy(float)

    def log_loss(p):
        p = np.clip(p / 100, 0.005, 0.995)
        return -(won * np.log(p) + (1 - won) * np.log(1 - p))

    a, b = log_loss(value), log_loss(model)
    bins = np.clip(value // 10, 0, 9).astype(int)
    return {"decisions": int(len(d)), "log_loss": round(float(a.mean()), 4),
            "log_loss_model": round(float(b.mean()), 4), "diferencia": [round(x, 4) for x in by_game(d["id"], a - b)],
            "calibratge": [{"diu": round(float(value[m].mean()), 1), "decisions": int(m.sum()),
                            "guanya": [round(100 * x, 1) for x in by_game(d["id"][m], won[m])]}
                           for k in range(10) for m in [bins == k] if m.any()]}


def analyse(d: pd.DataFrame, n_errors: int) -> dict:
    from scipy.stats import spearmanr

    g = pd.read_parquet(DATA / "dataset" / "partides.parquet").set_index("id")
    d = recalibrate(d)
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
        "perdua_real": {name: loss_check(x, g) for name, parts in (("totes", ("validacio", "prova")),
                                                                   ("M-C (validació)", ("validacio",)),
                                                                   ("M-D (prova)", ("prova",)))
                        for x in [d[d["id"].map(g["particio"]).isin(parts)]] if len(x)},
        "optimisme": optimism_check(d, g), "confianca": trust_check(d, g),
        "grafica": {name: chart_check(d[m], g, model[m]) for model in [model_at_start(d)]
                    for name, parts in (("totes", ("validacio", "prova")), ("M-C (validació)", ("validacio",)),
                                        ("M-D (prova)", ("prova",)))
                    for m in [d["id"].map(g["particio"]).isin(parts).to_numpy()] if m.any()},
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "resultats.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str),
                                            encoding="utf-8")
    write_markdown(res)
    return res


def _loss_tables(checks: dict) -> list[str]:
    def cells(m):
        return (f"{m['decisions']} | {m['diu']:.1f} | {m['real'][0]:.1f} ± {m['real'][1]:.1f}" if m["decisions"]
                else "0 | – | –")

    L = ["## Els punts que es marquen, es perden de veritat?", "",
         "Perdut de veritat: quant pitjor acaben les partides del que valia la millor opció, respecte de quan sí que "
         "es tria la millor (± IC 95%; cada partida compta com una sola observació). Pendent 1: tot el que es marca es "
         "perd; 0: només és soroll.", "",
         "| Partides | Decisions | Pendent | Decisions marcades | Diu que es perden | S'han perdut |",
         "|---|---|---|---|---|---|"]
    for name, c in checks.items():
        L.append(f"| {name} | {c['decisions']} | {c['pendent'][0]:.2f} ± {c['pendent'][1]:.2f} | "
                 f"{cells(c['marques']['totes'])} |")
    c = checks["totes"]
    L += ["", "| Marca | Decisions | Diu que es perden | S'han perdut |", "|---|---|---|---|"]
    L += [f"| {name} | {cells(m)} |" for name, m in c["marques"].items()]
    L += ["", "| Jugada triada | Decisions | Pendent | Marcades | Diu que es perden | S'han perdut |",
          "|---|---|---|---|---|---|"]
    L += [f"| {name} | {m['totes']} | {m['pendent'][0]:.2f} ± {m['pendent'][1]:.2f} | {cells(m['marques'])} |"
          for name, m in c["per_classe"].items()]
    return L + [""]


def _calibration_tables(opt: dict, trust: dict) -> list[str]:
    L = ["## Calibratge del simulador", "",
         f"El valor d'una opció surt massa alt: els valors dels dos jugadors en un mateix torn sumen "
         f"{opt['suma_dels_dos']} de mitjana, en lloc de 100. Se'n resten {opt['fet_servir']} en log-odds (± IC 95%).",
         "", "| Com s'ha mesurat | Què hi sobra |", "|---|---|"]
    L += [f"| {name} | {x[0]:.2f} ± {x[1]:.2f} |" for name, x in opt.items() if isinstance(x, list)]
    L += ["", "Les diferències entre opcions surten massa grans: només es compta la part que es perd de veritat, menys "
          "encara quan la jugada triada no ataca (una millora, una curació, un estat, Protect...) i la millor és un "
          "atac, i en triar qui entra després d'un KO. Amb el rànquing dels dos jugadors fixat surt igual: no és que "
          "qui tria pitjor també jugui pitjor la resta de la partida.", "",
          "| Decisions | Partides | Nombre | Part que es perd de veritat | Es fa servir |", "|---|---|---|---|---|"]
    for kind, parts in trust.items():
        L += [f"| {kind} | {p} | {x['decisions']} | {x['factor'][0]:.2f} ± {x['factor'][1]:.2f} | "
              f"{parts['fet_servir']} |" for p, x in parts.items() if isinstance(x, dict)]
    return L + [""]


def _chart_table(checks: dict) -> list[str]:
    L = ["## La gràfica de l'informe", "",
         "A la gràfica, la probabilitat de guanyar a l'inici de cada torn és el valor de la millor opció del jugador, "
         "que ja mira els torns següents. Log-loss (més baix, millor) contra el model tot sol, que només mira com "
         "està la partida (± IC 95%; cada partida compta com una sola observació).", "",
         "| Partides | Decisions | Millor opció | Model tot sol | Diferència |", "|---|---|---|---|---|"]
    L += [f"| {name} | {c['decisions']} | {c['log_loss']:.4f} | {c['log_loss_model']:.4f} | "
          f"{c['diferencia'][0]:+.4f} ± {c['diferencia'][1]:.4f} |" for name, c in checks.items()]
    L += ["", "| Diu (mitjana) | Es guanyen de veritat | Decisions |", "|---|---|---|"]
    L += [f"| {b['diu']:.0f}% | {b['guanya'][0]:.0f}% ± {b['guanya'][1]:.0f} | {b['decisions']} |"
          for b in checks["totes"]["calibratge"]]
    return L + [""]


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
    lr = lich["regressio"]["tots_precisio"]
    L += ["", "Per comparar, la precisió de Lichess copiada tal qual (results/precisio): "
          f"{lr['per_100_rating_propi'][0]:+.2f} ± {lr['per_100_rating_propi'][1]:.2f} per cada 100 de rànquing i "
          f"{lr['guanyar'][0]:+.1f} per guanyar.", ""]
    L += (_loss_tables(r["perdua_real"]) + _calibration_tables(r["optimisme"], r["confianca"])
          + _chart_table(r["grafica"]))
    L += ["## Correlació de Spearman amb el rànquing", "",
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
    global LEARN, RESULTS, DECISIONS, TORNS, FULL_TEAM
    ap = argparse.ArgumentParser(description="Precisió real de les decisions")
    ap.add_argument("--max", type=int, default=None, help="nombre màxim de partides (mostra aleatòria)")
    ap.add_argument("--processos", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--aprendre", action="store_true",
                    help="corregir el dany amb els cops vistos (agent/inferencia.py); escriu results/qualitat_apren/")
    ap.add_argument("--equip-complet", action="store_true",
                    help="suposar també els moviments que al jugador no se li han vist: la mitjana amb què es "
                         "compara un informe fet amb l'equip sencer (implica --aprendre); results/qualitat_equip/")
    ap.add_argument("--torns", type=int, choices=(1, 2), default=TORNS,
                    help="quants torns mira el simulador per valorar cada opció (per defecte, %(default)s)")
    ap.add_argument("--nomes-analisi", action="store_true",
                    help="no tornar a simular: refer l'anàlisi amb aprenentatge/dades/qualitat/decisions.parquet")
    args = ap.parse_args()
    TORNS = args.torns
    if args.equip_complet:
        LEARN, FULL_TEAM = True, True
        RESULTS, DECISIONS = ROOT / "results" / "qualitat_equip", "decisions_equip.parquet"
    elif args.aprendre:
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
