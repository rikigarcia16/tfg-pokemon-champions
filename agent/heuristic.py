"""Agent heurístic per a Champions individuals (motor v1 de l'avantprojecte).

Per a cada acció legal calcula una puntuació a partir de:
  D  dany esperat (fracció de PS que treu al rival, amb bonus si debilita)
  K  risc de ser debilitat abans d'actuar (ordre de velocitat i amenaça del rival)
  T  avantatge d'enfrontament en els canvis
i tria la més alta. Cada decisió es desa a `self.traces` amb les alternatives i el motiu.

Les funcions de puntuació reben `View`s i no l'objecte Battle, perquè es puguin reutilitzar
per a dobles (avaluant cada parella atacant-objectiu).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from poke_env.battle import AbstractBattle, Battle, Field, SideCondition
from poke_env.player import Player

from . import dex, perfil, rival, vista_previa
from .estimator import (HYPOTHETICAL_STAB_BP, View, _damage, at_preview, best_damage, damage_fraction,
                        screens_of, view_opponent, view_own, view_own_mega)
from .estimator import view_own as _view_own
from .inferencia import Calibrador, apply, mon_key, order_bound, speed_key, weather_key

PROTECT_MOVES = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap",
                 "burningbulwark"}
# Missatges del protocol que diuen la forma actual d'un Pokémon (p. ex. després d'una mega).
FORM_EVENTS = {"switch", "drag", "replace", "detailschange", "-formechange"}
HEAL_MOVES = {"roost", "recover", "slackoff", "softboiled", "moonlight", "synthesis", "morningsun",
              "shoreup", "milkdrink"}
KO_BONUS = 0.6
SWITCH_TEMPO_COST = 0.15

log = logging.getLogger(__name__)


@dataclass
class Candidate:
    label: str
    score: float
    reason: str
    order: object = None


def form_updates(messages: list[list[str]]) -> list[tuple[str, str]]:
    """Formes que anuncien els missatges d'un bloc: [("p2: Gyarados", "gyaradosmega"), ...].

    L'identificador es normalitza com fa poke-env ("p2a: X" -> "p2: X") i la forma és l'id de
    l'espècie del camp de detalls ("Gyarados-Mega, L50, F" -> "gyaradosmega").
    """
    updates = []
    for msg in messages:
        if len(msg) > 3 and msg[1] in FORM_EVENTS and len(msg[2]) > 3:
            ident = msg[2][:2] + msg[2][3:] if msg[2][3] != " " else msg[2]
            updates.append((ident, dex.to_id(msg[3].split(",")[0])))
    return updates


def move_first(me: View, opp: View, priority: int, weather: dict | None = None,
               trick_room: bool = False) -> bool:
    """Si el moviment propi va abans que un atac normal del rival (prioritat 0). Amb Trick
    Room, a la mateixa prioritat va primer el més lent. Un empat compta com que no."""
    if priority != 0:
        return priority > 0
    mine, theirs = me.speed(weather), opp.speed(weather)
    return mine < theirs if trick_room else mine > theirs


# Atacs del rival amb prioritat que no arriben sempre: Fake Out i First Impression només el
# primer torn al camp; Sucker Punch i Thunderclap fallen si el propi no ataca.
FIRST_TURN_ONLY = ("fakeout", "firstimpression")
NEEDS_ATTACK = ("suckerpunch", "thunderclap")


def threat_before(me: View, opp: View, my_priority: int, my_attacks: bool, weather: dict | None = None,
                  trick_room: bool = False, extra_moves=()) -> float:
    """Dany del millor atac del rival que arriba abans que un moviment propi de prioritat
    my_priority: els de més prioritat sempre, els de la mateixa si el rival és més ràpid.
    extra_moves: moviments probables encara no vistos (p. ex. el Sucker Punch d'un Kingambit)."""
    opp_faster = not move_first(me, opp, 0, weather, trick_room)
    best = 0.0
    for move_id in dict.fromkeys(list(opp.moves) + list(extra_moves)):
        mv = dex.move(move_id)
        if mv is None or mv["category"] == "Status" or move_id in FIRST_TURN_ONLY:
            continue
        if move_id in NEEDS_ATTACK and not my_attacks:
            continue
        p = mv["priority"]
        if p > my_priority or (p == my_priority and opp_faster):
            best = max(best, damage_fraction(opp, me, move_id, weather) * mv["accuracy"] / 100)
    if opp.is_opponent and (my_priority < 0 or (my_priority == 0 and opp_faster)):
        physical = opp.stats["atk"] >= opp.stats["spa"]     # l'atac STAB suposat de best_damage
        for stab_type in opp.types:
            best = max(best, _damage(opp, me, stab_type, HYPOTHETICAL_STAB_BP, physical, weather))
    return best


def score_move(me: View, opp: View, move_id: str, weather: dict, opp_threat: float,
               last_move: str | None, trick_room: bool = False, threat_first=None) -> tuple[float, str]:
    """threat_first(prioritat, ataca) → dany del rival que arriba abans; si no se'n dona, com
    fins al 18-12-2026: només si el rival és més ràpid i amb el seu millor atac."""
    mv = dex.move(move_id)
    if mv is None:
        return 0.0, "moviment desconegut"
    if threat_first is None:
        first = move_first(me, opp, mv["priority"], weather, trick_room)
        dies_first = not first and opp_threat >= me.hp_frac
    else:
        dies_first = threat_first(mv["priority"], mv["category"] != "Status") >= me.hp_frac

    if mv["category"] != "Status":
        acc = mv["accuracy"] / 100
        dmg = damage_fraction(me, opp, move_id, weather)
        knocks_out = dmg >= opp.hp_frac
        score = acc * (min(dmg, opp.hp_frac) + (KO_BONUS if knocks_out else 0.0))
        reason = f"treu ~{dmg:.0%} (rival a {opp.hp_frac:.0%})"
        if knocks_out:
            reason += ", debilita"
        if acc < 1:
            reason += f", precisió {acc:.0%}"
        if mv["selfSwitch"]:
            score += 0.05
        if dies_first:
            score *= 0.25
            reason += "; però el rival ens debilita abans (és més ràpid o té prioritat)"
        return score, reason

    boosts = mv["selfBoost"] or (mv["boosts"] if mv["target"] == "self" else None)
    if boosts:
        main = max(boosts, key=boosts.get)
        if me.hp_frac >= 0.6 and opp_threat < 0.45 and me.boosts.get(main, 0) < 2:
            return 0.45, f"millora {main}; el rival només treu ~{opp_threat:.0%}"
        return 0.02, "millora d'estadístiques massa arriscada ara"
    if move_id == "willowisp":
        physical = opp.stats["atk"] > opp.stats["spa"]
        if opp.status is None and "Fire" not in opp.types and physical:
            # Amb Guts, cremar-lo el fa més fort: es pondera amb la probabilitat de no tenir-ne.
            no_guts = 1 - opp.chance("guts")
            if no_guts > 0:
                return 0.45 * no_guts * mv["accuracy"] / 100, "cremar un atacant físic"
            return 0.0, "té Guts: cremar-lo el faria més fort"
        return 0.0, "cremada inútil contra aquest rival"
    if move_id in HEAL_MOVES or mv["heal"]:
        if me.hp_frac < 0.55 and opp_threat < 0.5:
            return 0.5, "recuperar PS amb poc risc"
        return 0.02, "no cal curar-se"
    if move_id in PROTECT_MOVES:
        if last_move in PROTECT_MOVES:
            return 0.0, "protecció consecutiva pot fallar"
        return 0.08 if dies_first else 0.04, "protecció"
    if mv["selfSwitch"]:
        return 0.2, "pivot de suport"
    return 0.05, "moviment d'estat"


def score_switch(candidate: View, opp: View, weather: dict) -> tuple[float, str]:
    incoming, _ = best_damage(opp, candidate, weather)
    outgoing, out_move = best_damage(candidate, opp, weather)
    survives = incoming < candidate.hp_frac * 0.9
    score = 0.5 * (outgoing - incoming) - SWITCH_TEMPO_COST - (0.0 if survives else 1.0)
    reason = f"rep ~{incoming:.0%} en entrar, després treu ~{outgoing:.0%} amb {out_move}"
    return score, reason


def matchup(mine: View, theirs: View) -> float:
    return best_damage(mine, theirs)[0] - best_damage(theirs, mine)[0]


class HeuristicAgent(Player):
    def __init__(self, *args, trace_dir: Path | None = None, learn: bool = True,
                 learn_speed: bool = True, preview: str = "18-12", preview_beta: float = 0.5,
                 preview_kind: str = "duel", preview_priors: bool = True, classic: bool = False,
                 preview_20_12: bool = False, abilities_20_12: bool = False,
                 effects_23_12: bool = False, profile: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        # classic: l'agent tal com era el 18-12-2026 (rival de referència d'agent/banc.py):
        # estimador sense els moviments especials ni la velocitat amb Tailwind, temps o Trick Room.
        self.classic = classic in (True, "1", "True")
        # Vista prèvia: "18-12" (els 3 millors per separat, com fins al 18-12-2026) o
        # "cobertura" (el millor trio; agent/vista_previa.py).
        self.preview, self.preview_beta = preview, float(preview_beta)
        self.preview_kind, self.preview_priors = preview_kind, preview_priors not in (False, "0", "False")
        # preview_20_12: la vista prèvia amb el dany que l'agent faci servir per decidir (habilitats
        # i objectes del 20-12, efectes del 23-12). Per defecte no: es fa com fins al 19-12, perquè
        # amb el dany nou la puntuació tria uns altres trios i al banc de proves juga pitjor
        # (notes/2026-12-20_millores_agent.txt).
        self.preview_20_12 = preview_20_12 in (True, "1", "True")
        # abilities_20_12: decidir amb les habilitats i objectes de l'estimador del 20-12. Per
        # defecte, l'agent heurístic no: les seves regles es van ajustar amb el dany d'abans i no hi
        # guanya res (notes/2026-12-20_millores_agent.txt). L'agent amb el model sí (valor.DECIDE_WITH),
        # com l'informe i les validacions. Afecta tot el procés (estimator.ABILITIES_20_12); l'agent
        # de referència (classic) no el toca.
        if not self.classic:
            from . import estimator
            estimator.ABILITIES_20_12 = abilities_20_12 in (True, "1", "True")
            # effects_23_12: també els efectes del 23-12 (potència variable, camps, crítics...). Igual:
            # per defecte, només l'agent amb el model.
            estimator.EFFECTS_23_12 = effects_23_12 in (True, "1", "True")
        # profile: què sol portar cada espècie (agent/perfil.py) en comptes d'uns punts fixos.
        self.profile = profile in (True, "1", "True") and not self.classic
        # Quin Pokémon ha de megaevolucionar (clau de battle.team), si la vista prèvia ho ha triat.
        self._mega_plan: dict[str, str] = {}
        self.traces: dict[str, list[dict]] = {}
        self.errors = 0
        self._trace_dir = trace_dir
        # Forma actual de cada Pokémon per combat: {battle_tag: {"p2: Gyarados": "gyaradosmega"}}.
        # poke-env no actualitza mon.species quan un Pokémon RIVAL megaevoluciona (dels propis
        # sí, amb els detalls de cada |request|), així que només es fa servir per al rival.
        self._forms: dict[str, dict[str, str]] = {}
        # El que s'aprèn del rival amb els cops vistos i l'ordre dels torns (agent/inferencia.py),
        # per combat. learn_speed: també la velocitat (només si learn).
        self.learn = learn not in (False, "0", "False")
        self.learn_speed = self.learn and learn_speed not in (False, "0", "False")
        self._calibrators: dict[str, Calibrador] = {}
        self._hit_trackers: dict = {}
        # Encert de l'ordre dels torns, sumat de tots els combats (agent/banc.py el desa).
        self.order_stats: dict[str, float] = {}

    # --- Formes del rival (megues) ----------------------------------------------------------
    async def _handle_battle_message(self, split_messages):
        # Es llegeixen ABANS que poke-env processi el bloc, perquè la decisió d'aquest torn
        # ja vegi la forma nova. Si el bloc no n'anuncia cap (p. ex. |deinit| en acabar), no
        # es crea res.
        if split_messages and split_messages[0] and split_messages[0][0].startswith(">battle"):
            tag = split_messages[0][0][1:]
            updates = form_updates(split_messages[1:])
            if updates:
                self._forms.setdefault(tag, {}).update(updates)
            if self.learn:
                self._observe(tag, split_messages[1:])
        await super()._handle_battle_message(split_messages)

    # --- Què porta el rival: aprendre dels cops vistos ------------------------------------
    def _observe(self, tag: str, messages) -> None:
        from aprenentatge.cops import HitTracker
        tracker = self._hit_trackers.get(tag)
        if tracker is None:
            tracker = self._hit_trackers[tag] = HitTracker(
                on_hit=lambda h, tag=tag: self._on_hit(tag, h),
                view_fn=lambda b, key, mon, tag=tag: self._hit_view(tag, b, key, mon),
                on_order=(lambda o, tag=tag: self._on_order(tag, o)) if self.learn_speed else None)
            self._calibrators[tag] = Calibrador()
        for msg in messages:
            if len(msg) > 1 and msg[1] not in ("request", "c", "j", "l", "raw", "html"):
                try:
                    tracker.feed("|".join(msg))
                except Exception:  # noqa: BLE001 - aprendre és opcional: mai no ha d'aturar el combat
                    log.debug("No s'ha pogut llegir %s", msg, exc_info=True)

    def _own_mon(self, tag: str, species: str):
        battle = self.battles.get(tag)
        if battle is None:
            return None
        want = mon_key("", species)
        for pm in battle.team.values():
            if mon_key("", pm.species) == want:
                return pm
        return None

    def _hit_view(self, tag: str, b, key: str, mon):
        """Vista d'un Pokémon en el moment d'un cop: els propis, exactes; els del rival, com els
        veu un espectador (sense correcció: és el que es corregeix)."""
        from aprenentatge.simulador import view
        battle = self.battles.get(tag)
        if battle is not None and key == battle.player_role:
            pm = self._own_mon(tag, mon.species)
            if pm is not None:
                v = _view_own(pm)
                side = b.sides[key]
                v.boosts = dict(side.boosts) if mon is side.active else {}
                v.hp_frac = mon.hp
                v.screens = frozenset(c for c in side.conditions if c in ("reflect", "lightscreen", "auroraveil"))
                v.fainted_allies = sum(m.fainted for m in side.mons)
                v.item_lost = bool(mon.item_lost)
                return v
        return view(b, key, mon)

    def _on_hit(self, tag: str, hit) -> None:
        battle = self.battles.get(tag)
        if battle is None or not hit.clean:
            return
        role = battle.player_role
        pred = damage_fraction(hit.att, hit.dfn, hit.move, hit.weather)
        att_k = None if hit.att_key == role else mon_key(hit.att_key, hit.att_species)
        dfn_k = None if hit.dfn_key == role else mon_key(hit.dfn_key, hit.dfn_species)
        self._calibrators[tag].observe(att_k, dfn_k, hit.physical, pred, hit.real, hit.hp_before,
                                       own_stat=hit.own_stat if self.profile else "")

    def _on_order(self, tag: str, order) -> None:
        """Aprèn la velocitat del rival de l'ordre d'un torn (agent/inferencia.py) i comprova si
        el supòsit i el que ja s'havia après l'encertaven."""
        battle = self.battles.get(tag)
        cal = self._calibrators.get(tag)
        if battle is None or cal is None:
            return
        me = battle.player_role
        opp = "p2" if me == "p1" else "p1"
        mine, theirs = order.views[me], order.views[opp]
        # El torn que l'agent megaevoluciona, poke-env encara té l'espècie i les estadístiques
        # d'abans: la velocitat pròpia no seria la bona.
        if mine.is_opponent or not theirs.is_opponent or dex.to_id(order.species[me]) != dex.to_id(mine.species):
            return
        if theirs.speeds is not None:            # amb el perfil de l'espècie: tots els repartiments
            options = {me: (None, *mine.speed_options(order.weather)),
                       opp: (mon_key(opp, order.species[opp]), *theirs.speed_options(order.weather))}
            cal.observe_order(options[order.first], options[order.second], order.trick_room)
            return
        my_speed = mine.speed(order.weather)
        assumed = theirs.stats["spe"]
        known_mult = theirs.speed(order.weather) / assumed if assumed else 1.0
        key, wkey = speed_key(opp, theirs.species), weather_key(theirs.species, order.weather)
        learned = cal.speed_estimate(theirs.species, key, wkey, assumed)
        opp_first = order.first == opp

        def predicted(raw):          # 1: el rival havia d'anar primer; 0,5: empat
            s = raw * known_mult
            if abs(s - my_speed) < 1e-9:
                return 0.5
            return float((s > my_speed) != order.trick_room)
        cal.check_order(predicted(assumed), predicted(learned), opp_first,
                        cal.speed_bounds(key, wkey) is not None)
        lo, hi = order_bound(my_speed, known_mult, opp_first, order.trick_room)
        cal.observe_speed(key, wkey, lo, hi)

    def _opponent_key(self, battle: AbstractBattle, mon) -> str:
        opp_role = "p2" if battle.player_role == "p1" else "p1"
        return mon_key(opp_role, mon.species)

    def _form(self, battle: AbstractBattle, mon) -> str | None:
        forms = self._forms.get(battle.battle_tag, {})
        for ident, other in battle.opponent_team.items():
            if other is mon:
                return forms.get(ident)
        return None

    # --- Team preview: tria 3 de 6 segons enfrontaments ---------------------------------
    def may_mega(self, battle: AbstractBattle) -> bool:
        """Si la vista prèvia ha triat qui megaevoluciona, només ho fa aquell (o qualsevol, si
        aquell ja està debilitat)."""
        key = self._mega_plan.get(battle.battle_tag)
        if key is None or not battle.can_mega_evolve:
            return bool(battle.can_mega_evolve)
        planned = battle.team.get(key)
        return planned is None or planned.fainted or planned is battle.active_pokemon

    def _mark(self, v):
        """Les vistes de l'agent clàssic fan servir l'estimador del 18-12-2026."""
        if v is not None and self.classic:
            v.classic = True
        return v

    def teampreview(self, battle: AbstractBattle) -> str:
        from . import estimator
        saved = estimator.ABILITIES_20_12, estimator.EFFECTS_23_12
        if not self.preview_20_12:             # la vista prèvia, amb el dany com fins al 19-12
            estimator.ABILITIES_20_12 = estimator.EFFECTS_23_12 = False
        try:
            return self._teampreview(battle)
        finally:
            estimator.ABILITIES_20_12, estimator.EFFECTS_23_12 = saved

    def _teampreview(self, battle: AbstractBattle) -> str:
        team = list(battle.team.values())
        rivals = [at_preview(self._mark(view_opponent(p))) for p in battle.teampreview_opponent_team]
        if not rivals:
            return self.random_teampreview(battle)
        if self.preview != "18-12":
            return self._teampreview_trio(battle, team)
        # Cada Pokémon es puntua amb la forma base i, si porta la seva megapedra, també amb la
        # mega (l'agent megaevoluciona tan bon punt pot). Només un Pokémon per combat pot
        # megaevolucionar: la puntuació mega només compta per al primer que es tria.
        scores = []
        for i, mon in enumerate(team, start=1):
            forms = [(at_preview(self._mark(view_own(mon))), False)]
            mega = at_preview(self._mark(view_own_mega(mon)))
            if mega is not None:
                forms.append((mega, True))
            for view, is_mega in forms:
                scores.append((sum(matchup(view, r) for r in rivals) / len(rivals), i, mon, is_mega))
        scores.sort(key=lambda x: -x[0])
        picked, mega_taken = [], False
        for s, i, mon, is_mega in scores:
            if len(picked) == 3:
                break
            if any(p[1] == i for p in picked) or (is_mega and mega_taken):
                continue
            picked.append((s, i, mon, is_mega))
            mega_taken |= is_mega
        for _, _, mon, _ in picked:
            mon._selected_in_teampreview = True
        rest = [i for i in range(1, len(team) + 1) if i not in {p[1] for p in picked}]
        self._record(battle, {
            "turn": 0,
            "type": "team preview",
            "candidates": [{"action": m.species + (" (mega)" if g else ""), "score": round(s, 3)}
                           for s, _, m, g in scores],
            "chosen": [m.species + (" (mega)" if g else "") for _, _, m, g in picked],
        })
        return "/team " + "".join(str(i) for _, i, _, _ in picked) + "".join(str(i) for i in rest)

    def _teampreview_trio(self, battle: AbstractBattle, team: list) -> str:
        opp = list(battle.teampreview_opponent_team)
        rivals = []
        for p in opp:
            v = at_preview(view_opponent(p))
            v.moves = list(v.moves) or rival.likely_moves(p.species, [])
            rivals.append(v)
        mine = [(at_preview(view_own(m)), at_preview(view_own_mega(m))) for m in team]
        c = vista_previa.choose(mine, rivals, [p.species for p in opp], beta=self.preview_beta,
                                kind=self.preview_kind, priors=self.preview_priors)
        keys = list(battle.team)
        if c.mega is not None and sum(mine[i][1] is not None for i in c.order) > 1:
            self._mega_plan[battle.battle_tag] = keys[c.mega]
        for i in c.order:
            team[i]._selected_in_teampreview = True
        rest = [i for i in range(len(team)) if i not in c.order]

        def name(i, d):
            return team[i].species + (" (mega)" if d == i else "")
        self._record(battle, {
            "turn": 0,
            "type": "team preview",
            "candidates": [{"action": " / ".join(name(i, d) for i in trio), "score": round(s, 3)}
                           for s, trio, d in c.ranking],
            "chosen": [name(i, c.mega) for i in c.order],
        })
        return "/team " + "".join(str(i + 1) for i in c.order + rest)

    # --- Decisió de cada torn -------------------------------------------------------------
    def choose_move(self, battle: AbstractBattle):
        try:
            return self._choose(battle)
        except Exception:  # noqa: BLE001 - una excepció no ha de fer perdre el combat
            self.errors += 1
            log.exception("Error de l'agent al torn %s", battle.turn)
            return self.choose_random_move(battle)

    def _candidates(self, battle: Battle) -> tuple[list[Candidate], str | None]:
        """Opcions puntuades per les regles, de millor a pitjor, i el context del torn."""
        weather = battle.weather
        opp_mon = battle.opponent_active_pokemon
        if opp_mon is None or battle.active_pokemon is None:
            return [], None
        opp = self._mark(view_opponent(opp_mon, self._form(battle, opp_mon)))
        opp.screens = screens_of(battle.opponent_side_conditions)
        opp.fainted_allies = sum(m.fainted for m in battle.opponent_team.values())
        opp.tailwind = SideCondition.TAILWIND in battle.opponent_side_conditions
        fainted_own = sum(m.fainted for m in battle.team.values())
        if self.profile:
            perfil.apply_profile(opp, opp.species, item_seen=bool(opp.item) or opp.item_lost)
        apply(opp, self._calibrators.get(battle.battle_tag), self._opponent_key(battle, opp_mon), weather)
        mine = screens_of(battle.side_conditions)
        own_tailwind = SideCondition.TAILWIND in battle.side_conditions
        trick_room = Field.TRICK_ROOM in battle.fields and not self.classic

        def view_own(mon):       # els propis, amb les pantalles i el Tailwind del seu costat
            v = self._mark(_view_own(mon))
            v.screens = mine
            v.fainted_allies = fainted_own
            v.tailwind = own_tailwind
            return v

        candidates: list[Candidate] = []
        context = None

        if battle.force_switch or not battle.available_moves:
            for mon in battle.available_switches:
                s, why = score_switch(view_own(mon), opp, weather)
                candidates.append(Candidate(f"canvi a {mon.species}", s, why, self.create_order(mon)))
        else:
            me = view_own(battle.active_pokemon)
            opp_threat, threat_move = best_damage(opp, me, weather)
            last = self._last_move(battle)
            mega = self.may_mega(battle)
            threat_first = None
            if not self.classic:
                # Atacs amb prioritat que el rival encara no ha fet servir però sol portar.
                likely = [m for m in rival.likely_moves(opp_mon.species, list(opp.moves))
                          if (dex.move(m) or {}).get("priority", 0) > 0]

                def threat_first(priority, attacks, me=me):
                    return threat_before(me, opp, priority, attacks, weather, trick_room, likely)
            for move in battle.available_moves:
                s, why = score_move(me, opp, move.id, weather, opp_threat, last, trick_room, threat_first)
                label = move.id + (" + mega" if mega else "")
                candidates.append(Candidate(label, s, why, self.create_order(move, mega=mega)))
            best_move_score = max(c.score for c in candidates)
            if threat_first is None:
                dies_first = opp_threat >= me.hp_frac and not move_first(me, opp, 0, weather, trick_room)
            else:
                dies_first = threat_first(0, True) >= me.hp_frac
            if dies_first or best_move_score < 0.25:
                for mon in battle.available_switches:
                    s, why = score_switch(view_own(mon), opp, weather)
                    candidates.append(Candidate(f"canvi a {mon.species}", s, why,
                                                self.create_order(mon)))
            context = (f"{me.species} {me.hp_frac:.0%} vs {opp.species} {opp.hp_frac:.0%}; "
                       f"amenaça rival ~{opp_threat:.0%} ({threat_move})")
        candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates, context

    def _choose(self, battle: Battle):
        candidates, context = self._candidates(battle)
        if not candidates:
            return self.choose_random_move(battle)
        chosen = candidates[0]
        self._record(battle, {
            "turn": battle.turn,
            "type": "canvi forçat" if battle.force_switch else "torn",
            "context": None if battle.force_switch else context,
            "candidates": [{"action": c.label, "score": round(c.score, 3), "reason": c.reason}
                           for c in candidates[:5]],
            "chosen": chosen.label,
        })
        return chosen.order

    def _last_move(self, battle: Battle) -> str | None:
        decisions = self.traces.get(battle.battle_tag, [])
        if not decisions or decisions[-1]["type"] != "torn" or decisions[-1]["turn"] != battle.turn - 1:
            return None
        return decisions[-1]["chosen"].removesuffix(" + mega")

    def _record(self, battle: AbstractBattle, entry: dict) -> None:
        self.traces.setdefault(battle.battle_tag, []).append(entry)

    def _battle_finished_callback(self, battle: AbstractBattle) -> None:
        self._forms.pop(battle.battle_tag, None)
        self._mega_plan.pop(battle.battle_tag, None)
        self._hit_trackers.pop(battle.battle_tag, None)
        cal = self._calibrators.pop(battle.battle_tag, None)
        if cal is not None:
            for k, v in cal.order_stats.items():
                self.order_stats[k] = self.order_stats.get(k, 0) + v
        if cal is not None and self.traces.get(battle.battle_tag):
            self.traces[battle.battle_tag][-1]["apres_del_rival"] = cal.summary()
        if self._trace_dir is None:
            return
        self._trace_dir.mkdir(parents=True, exist_ok=True)
        out = {"battle": battle.battle_tag, "won": battle.won,
               "decisions": self.traces.get(battle.battle_tag, [])}
        (self._trace_dir / f"{battle.battle_tag}.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
