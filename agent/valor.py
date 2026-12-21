"""Agent que tria segons el valor esperat de cada opció (model de probabilitat de guanyar).

A cada torn:
  1. L'estat del combat es reconstrueix amb el MATEIX lector que les repeticions
     (aprenentatge/parser.py), alimentat amb els missatges del servidor. Així el model veu
     un estat del mateix tipus que el de les dades d'entrenament.
  2. Del bàndol propi s'afegeix el que l'agent sap i un espectador no: estadístiques exactes,
     moviments, objectes i habilitats, i els Pokémon que encara no han sortit.
  3. El simulador (aprenentatge/simulador.py) calcula la matriu "la meva opció × la del
     rival" → Win%, i el valor de cada opció contra el que s'espera del rival.
  4. Fa el que diuen les regles de l'agent heurístic, llevat que el model vegi una opció
     que valgui almenys MARGIN punts de Win% més: llavors tria aquesta. La traça desa les
     opcions amb el seu valor, la tria de les regles i què s'esperava que fes el rival: és la
     base de les explicacions. Amb margin=0 tria sempre l'opció de més valor.
Opcions provades el 20-12-2026 i desactivades per defecte, perquè al banc de proves no
milloren (notes/2026-12-20_millores_agent.txt):
  - mega_now: si el Pokémon que la vista prèvia ha triat per megaevolucionar és al camp,
    megaevoluciona amb el primer moviment, com fan les regles (el model ho pot endarrerir,
    perquè valora tenir la mega per gastar). −1,3 ± 0,9 punts.
  - forced_lookahead: en un canvi forçat (després d'un KO) cada opció es valora mirant el
    torn següent, en lloc del model directament. −2,6 ± 1,8 punts.
  - forced_rules: en un canvi forçat també es fa el que diuen les regles (el Pokémon amb
    millor enfrontament), llevat que el model en vegi un que valgui MARGIN punts més.
  - sim_fidel, sim_rolls, sim_items i abilities_20_12 (aquesta, de l'agent heurístic): les
    correccions del 20-12 al simulador (moviments del primer torn, Sucker Punch, Focus Sash,
    Sturdy, Disguise, Intimidate, baies, Rocky Helmet; variació del dany i crítics; objectes del
    rival no vistos) i a l'estimador (habilitats i objectes). Fan més precisos el dany i els KO
    previstos, i l'informe de partida les fa servir, però al banc de proves l'agent guanya menys
    amb qualsevol d'elles: el 56,7–57,8% (marge 4, 6 o 8) contra el 59,7% sense. Per això, per
    decidir, estan desactivades per defecte (notes/2026-12-20_millores_agent.txt).
  - sim_screens_once: les pantalles divideixen el dany per dos una sola vegada (fins al 20-12
    es comptaven dues vegades). Activada: és un error, i cap equip del banc de proves en porta.
La vista prèvia (quins 3 Pokémon porta) és la de l'agent heurístic. Si el model no s'ha
entrenat o el simulador falla en un torn, decideix l'agent heurístic.
"""

from __future__ import annotations

import logging

from poke_env.battle import AbstractBattle

from aprenentatge.parser import Battle as Tracker
from aprenentatge.parser import Mon, to_id

from . import dex
from .estimator import view_own
from .heuristic import HeuristicAgent

log = logging.getLogger(__name__)
# Marge i rival esperat per defecte, triats al banc de proves de 10 equips (540 combats per
# valor i rival, results/banc_valor_variants/resum.md): amb l'equilibri de Nash i marge 4,
# 55,7% contra l'agent heurístic (contra si mateix: 49,4%) i 81,3% contra el bot heurístic de
# poke-env (l'agent heurístic: 81,7%). Amb el model d'acció com a rival esperat guanya el
# mateix contra l'agent heurístic, però baixa al 73,9% contra el bot de poke-env amb marge 4.
# El 16-12, amb 2 equips i 60 combats, el marge 15 semblava el millor (notes/2026-12-16_valor_opcions.txt).
MARGIN = 4.0


class ValueAgent(HeuristicAgent):
    # hypothetical_stab="usage": moviments no revelats del rival segons la taula d'ús
    # (agent/rival.py). Fins al 18-12-2026 per defecte era True (un atac STAB suposat), i per
    # això el torneig del 17-12 no feia servir la taula per als moviments del rival.
    def __init__(self, *args, opponent: str = "nash", hypothetical_stab: bool | str = "usage",
                 switch_penalty: float = 0.0, margin: float | None = None, depth: int = 1,
                 sim_self_drops: bool = True, sim_pivots: bool = True, mega_now: bool = False,
                 forced_lookahead: bool = False, forced_rules: bool = False, sim_fidel: bool = False,
                 sim_rolls: bool = False, sim_items: bool = True, sim_screens_once: bool = True,
                 **kwargs):
        super().__init__(*args, **kwargs)
        # Per mesurar les correccions del simulador per separat (afecta tot el procés).
        from aprenentatge import simulador
        simulador.SIM_OPTIONS["self_drops"] = sim_self_drops not in (False, "0", "False")
        simulador.SIM_OPTIONS["pivots"] = sim_pivots not in (False, "0", "False")
        simulador.SIM_OPTIONS["classic"] = self.classic     # també el simulador, com el 18-12
        simulador.SIM_OPTIONS["fidel"] = sim_fidel not in (False, "0", "False")
        simulador.SIM_OPTIONS["rolls"] = sim_rolls not in (False, "0", "False")
        simulador.SIM_OPTIONS["objectes"] = sim_items not in (False, "0", "False")
        simulador.SIM_OPTIONS["pantalles_un_cop"] = sim_screens_once not in (False, "0", "False")
        self.mega_now = mega_now not in (False, "0", "False")
        self.forced_lookahead = forced_lookahead not in (False, "0", "False")
        self.forced_rules = forced_rules not in (False, "0", "False")
        self.opponent, self.hypothetical_stab = opponent, hypothetical_stab
        self.switch_penalty = switch_penalty
        # Amb margin, l'agent fa el que diuen les regles (agent heurístic) i només en canvia
        # quan el model veu una opció que val almenys 'margin' punts de Win% més.
        self.margin = float(margin) if margin is not None else MARGIN
        # depth=2: les millors opcions (i la de les regles) es valoren mirant dos torns
        # (simulador.option_values_deep); és unes 12 vegades més lent.
        self.depth = depth
        self.overrides = 0
        self._trackers: dict[str, Tracker] = {}
        self.fallbacks = 0
        self.decisions = 0
        try:
            from aprenentatge.precisio import load_model
            self._model = load_model()
            self._model[0].set_param({"nthread": 2})   # matrius petites: més fils no ajuden
        except Exception:  # noqa: BLE001
            log.warning("No hi ha model de victòria (python -m aprenentatge.entrenar_victoria): "
                        "l'agent jugarà com l'heurístic")
            self._model = None

    # --- l'estat, amb el lector de repeticions -------------------------------------------
    async def _handle_battle_message(self, split_messages):
        head = split_messages[0][0] if split_messages and split_messages[0] else ""
        if head.startswith(">battle"):
            tracker = self._trackers.setdefault(head[1:], Tracker())
            for msg in split_messages[1:]:
                if len(msg) > 1 and msg[1] not in ("request", "c", "j", "l", "raw", "html"):
                    tracker.feed("|".join(msg))
        await super()._handle_battle_message(split_messages)

    def _state(self, battle: AbstractBattle):
        """Estat del simulador vist des de l'agent, i el Mon de cada Pokémon propi."""
        from aprenentatge.simulador import clone

        tracker = self._trackers.get(battle.battle_tag)
        if tracker is None or not tracker.started:
            return None, None, None
        key = battle.player_role
        st = clone(tracker)
        st.calibrador = self._calibrators.get(battle.battle_tag)     # el que s'ha après del rival
        side = st.sides[key]
        side.stats, side.reserve = {}, []
        by_id = {to_id(m.species): m for m in side.mons}
        own = [battle.active_pokemon] + list(battle.available_switches)
        mons = {}
        for pm in own:
            if pm is None:
                continue
            m = by_id.get(to_id(pm.species))
            if m is None:
                entry = dex.species(pm.species) or {"name": pm.species}
                m = Mon(species=entry["name"], preview_species=entry["name"])
                side.reserve.append(m)
            m.moves = list(pm.moves)
            m.item = pm.item or ""
            m.ability = pm.ability or ""
            m.hp = pm.current_hp_fraction
            m.status = pm.status.name.lower() if pm.status else ""
            side.stats[m.species] = view_own(pm).stats
            mons[id(pm)] = m
        return st, key, mons

    # --- decisió -------------------------------------------------------------------------
    def _choose(self, battle):
        if self._model is None:
            return super()._choose(battle)
        try:
            order = self._choose_by_value(battle)
        except Exception:  # noqa: BLE001 - un error del simulador no ha de fer perdre el combat
            log.exception("Error del simulador al torn %s", battle.turn)
            order = None
        if order is None:
            self.fallbacks += 1
            return super()._choose(battle)
        return order

    def _choose_by_value(self, battle):
        from aprenentatge.simulador import Action, option_values, option_values_deep

        st, key, mons = self._state(battle)
        if st is None or battle.active_pokemon is None:
            return None
        mine, orders = [], []
        if not battle.force_switch:
            mega = self.may_mega(battle)
            for move in battle.available_moves:
                if not (mega and self.mega_now):     # amb mega_now, només les opcions amb mega
                    mine.append(Action("move", move.id))
                    orders.append(self.create_order(move))
                if mega:
                    mine.append(Action("move", move.id, mega=True))
                    orders.append(self.create_order(move, mega=True))
        for pm in battle.available_switches:
            mine.append(Action("switch", to_id(pm.species), target=mons[id(pm)]))
            orders.append(self.create_order(pm))
        if not mine:
            return None
        if len(mine) == 1:
            return orders[0]
        rule = None
        use_rules = self.margin > 0 and (not battle.force_switch or self.forced_rules)
        if use_rules:
            cands, _ = self._candidates(battle)
            if cands:
                msgs = [o.message for o in orders]
                if cands[0].order.message in msgs:
                    rule = msgs.index(cands[0].order.message)
        deep = self.depth >= 2 and not battle.force_switch
        if deep:
            ev = option_values_deep(st, key, self._model, mine=mine, opponent=self.opponent,
                                    hypothetical_stab=self.hypothetical_stab,
                                    extra_rows=[] if rule is None else [rule])
        else:
            ev = option_values(st, key, self._model, mine=mine, forced=bool(battle.force_switch),
                               opponent=self.opponent, hypothetical_stab=self.hypothetical_stab,
                               lookahead=self.forced_lookahead)
        if ev is None:
            return None
        if self.switch_penalty and not battle.force_switch:
            for i, a in enumerate(ev.actions):
                if a.kind == "switch":
                    ev.values[i] -= self.switch_penalty
        rows = getattr(ev, "deep_rows", None) if deep else None
        best = max(rows, key=lambda i: ev.values[i]) if rows else ev.best()
        if use_rules:
            if rule is not None and ev.values[best] - ev.values[rule] < self.margin:
                best = rule
            elif rule is not None and best != rule:
                self.overrides += 1
        self.decisions += 1
        expected = sorted(zip(ev.opponent_actions, ev.opponent_mix), key=lambda x: -x[1])[:3]
        self._record(battle, {
            "turn": battle.turn,
            "type": "canvi forçat" if battle.force_switch else "torn",
            "win_now": round(ev.game_value, 1),
            "candidates": [{"action": a, "value": v} for a, v in ev.ranking()[:6]],
            "opponent_expected": [{"action": a.label, "p": round(float(p), 2)} for a, p in expected],
            "chosen": ev.actions[best].label,
            "rule_choice": None if rule is None else ev.actions[rule].label,
        })
        return orders[best]

    def _battle_finished_callback(self, battle: AbstractBattle) -> None:
        self._trackers.pop(battle.battle_tag, None)
        super()._battle_finished_callback(battle)
