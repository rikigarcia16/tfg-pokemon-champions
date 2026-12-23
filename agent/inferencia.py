"""Què se sap del rival a mesura que avança el combat: correcció del dany a partir dels cops vistos.

L'estimador suposa uns punts fixos per al rival (estimator.SP_ASSUMED). La validació amb
33.840 cops reals mostra que de mitjana no té biaix, però cada Pokémon concret s'hi pot
allunyar molt: un Garchomp amb Choice Band o un Hippowdon amb tots els punts a defensa.
Cada cop que es veu durant el combat dona una pista:

  r = log(dany real / dany previst)

Si el Pokémon propi és conegut (l'agent sap les seves estadístiques exactes), tota la
diferència és del rival: quan el rival ataca, és el seu multiplicador ofensiu (punts d'atac,
naturalesa, objectes com Choice Band o Life Orb...); quan el rival rep, el defensiu (punts de
PS i defenses, Assault Vest...). Si cap dels dos és conegut (repeticions vistes des de fora),
cadascun es queda la part que no explica el multiplicador actual de l'altre.

El multiplicador és exp(Σr / (n + n0)): la mitjana dels logaritmes, encongida cap a 1 amb n0
observacions prèvies (n0 es tria a aprenentatge/validar_dany.py amb les repeticions). Es
guarda separat per a atacs físics i especials, perquè els punts d'atac i d'atac especial no
tenen res a veure. No s'aprèn dels cops crítics, dels que debiliten (el dany real queda
tallat) ni dels que fan menys d'un 1%.

Velocitat. L'estimador suposa que el rival té la velocitat màxima (32 punts i naturalesa
favorable). Quan els dos Pokémon actius fan un moviment de la mateixa prioritat, el que es
mou primer és el més ràpid (o empaten); amb Trick Room, al revés. Com que l'agent sap la seva
velocitat exacta, cada torn així dona un mínim o un màxim de la del rival (sense comptar el
que ja se'n sap: millores, paràlisi, Tailwind). La velocitat que es fa servir és la més alta
de les habituals que hi caben: la màxima, 32 punts sense naturalesa, 0 punts, 0 punts amb
naturalesa desfavorable i, si és més ràpid que la màxima, les mateixes amb Choice Scarf. Es
guarda per forma (la mega té una altra base) i, per a les espècies que poden tenir una
habilitat de temps (Chlorophyll, Swift Swim...), per temps.

Amb el perfil de l'espècie (agent/perfil.py, des del 23-12-2026) es fa el mateix, però partint del
que sol portar cada Pokémon i no d'uns punts fixos: els multiplicadors s'hi multipliquen, i en
comptes d'una velocitat es guarda com de compatible és cada repartiment habitual amb els ordres
vistos (observe_order). Aquí un torn també dona informació si no se sap la velocitat de cap dels dos.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache

import numpy as np

from . import dex, perfil

PRIOR_N = 1.0          # triat a la validació amb repeticions (results/dany/resultats.md)
MAX_LOG = 1.2          # |r| màxim per observació (×3,3): talla casos estranys (habilitats, objectes no vistos)
ORDER_SLIP = 0.02      # vegades que l'ordre no el decideix la velocitat (Quick Claw, un objecte no vist...)


@lru_cache(maxsize=None)
def mon_key(side: str, species: str) -> str:
    """Clau d'un Pokémon dins d'un combat: el costat i l'espècie sense la forma mega.
    Accepta el nom del protocol ("Charizard-Mega-Y") i l'id de poke-env ("charizardmegay")."""
    sid = re.sub(r"[^a-z0-9]", "", species.lower())
    sid = re.sub(r"mega[xyz]?$", "", sid) if sid not in ("meganium", "yanmega") else sid
    return f"{side}:{sid}"


def speed_key(side: str, species: str) -> str:
    """Clau per a la velocitat: com mon_key però mantenint la forma (la mega té una altra base)."""
    return f"{side}:{re.sub(r'[^a-z0-9]', '', species.lower())}"


WEATHER_SPEED_ABILITIES = ("chlorophyll", "swiftswim", "sandrush", "slushrush")


@lru_cache(maxsize=None)
def _weather_speed_species(species: str) -> bool:
    entry = dex.species(species) or {}
    return any(dex.to_id(a) in WEATHER_SPEED_ABILITIES for a in entry.get("abilities", []))


def weather_key(species: str, weather) -> str:
    """El temps compta només per a les espècies que poden doblar la velocitat amb un temps."""
    if not weather or not _weather_speed_species(species):
        return ""
    w = next(iter(weather))
    return dex.to_id(getattr(w, "name", str(w)))


@lru_cache(maxsize=None)
def typical_speeds(species: str) -> list[int]:
    """Velocitats habituals (sense millores ni objecte): 32 punts amb naturalesa favorable (el
    supòsit de l'estimador), 32 punts, 0 punts i 0 punts amb naturalesa desfavorable."""
    entry = dex.species(species)
    if not entry:
        return []
    base = entry["baseStats"]["spe"]
    top, low = dex.stat_value(base, 32, "spe"), dex.stat_value(base, 0, "spe")
    return sorted({int(top * 1.1), top, low, int(low * 0.9)})


def order_bound(my_speed: float, opp_known_mult: float, opp_first: bool, trick_room: bool):
    """Mínim o màxim de la velocitat del rival (sense el que ja se'n sap) que dona l'ordre d'un
    torn: (mínim, None) si és més ràpid o empaten, (None, màxim) si és més lent o empaten."""
    bound = my_speed / opp_known_mult
    faster = opp_first != trick_room
    return (bound, None) if faster else (None, bound)


def order_likelihood(first, second, trick_room: bool = False) -> np.ndarray:
    """Probabilitat que el primer es mogui abans que el segon per a cada parella de velocitats."""
    a, b = np.asarray(first, float)[:, None], np.asarray(second, float)[None, :]
    p = np.where(np.abs(a - b) < 1e-9, 0.5, (a > b).astype(float))
    return 1 - p if trick_room else p


def order_probability(first: tuple, second: tuple, trick_room: bool = False) -> float:
    """Probabilitat que el primer es mogui abans (cada un, com View.speed_options)."""
    return float(np.asarray(first[1]) @ order_likelihood(first[0], second[0], trick_room) @ np.asarray(second[1]))


def apply(view, cal: "Calibrador | None", key: str, weather=None):
    """Posa a una View del rival el que se n'ha après: els multiplicadors del dany i la
    velocitat (no fa res si no n'hi ha)."""
    if cal is not None:
        view.off_mult = (view.off_mult[0] * cal.offensive(key, True), view.off_mult[1] * cal.offensive(key, False))
        view.def_mult = (view.def_mult[0] * cal.defensive(key, True), view.def_mult[1] * cal.defensive(key, False))
        view.move_mult = {m: f * cal.offensive(key, m) for m, f in view.move_mult.items()}
        if view.speeds is not None:
            if key in cal._spread:
                perfil.set_speeds(view, perfil.speeds(view.speeds.species, view.speeds.scarf, cal._spread[key]))
            return view
        side = key.split(":")[0]
        est = cal.speed_estimate(view.species, speed_key(side, view.species),
                                 weather_key(view.species, weather), view.stats["spe"])
        if est != view.stats["spe"]:
            view.stats = {**view.stats, "spe": est}
    return view


class Calibrador:
    def __init__(self, prior_n: float = PRIOR_N):
        self.prior_n = prior_n
        self.version = 0                      # canvia cada vegada que aprèn alguna cosa
        self._off: dict[tuple, list] = {}     # (clau, físic?) -> [Σr, n]
        self._def: dict[tuple, list] = {}
        self._speed: dict[tuple, list] = {}   # (clau amb forma, temps) -> [mínim, màxim]
        self._spread: dict[str, np.ndarray] = {}   # clau -> compatibilitat de cada perfil.SPREADS
        # Comprovació en directe: qui es mou primer segons el supòsit i segons el que s'ha après.
        self.order_stats = {"torns": 0, "encert_suposit": 0.0, "encert_apres": 0.0,
                            "torns_amb_previ": 0, "encert_suposit_previ": 0.0, "encert_apres_previ": 0.0}

    @staticmethod
    def _factor(table, key) -> float:
        s, n = table.get(key, (0.0, 0))
        return s, n

    def offensive(self, key: str, physical) -> float:
        """physical: cert, fals o un moviment amb multiplicador propi (perfil.OWN_STAT_MOVES)."""
        s, n = self._factor(self._off, (key, physical))
        return math.exp(s / (n + self.prior_n)) if n else 1.0

    def defensive(self, key: str, physical: bool) -> float:
        s, n = self._factor(self._def, (key, physical))
        return math.exp(s / (n + self.prior_n)) if n else 1.0

    def correction(self, att_key: str | None, dfn_key: str | None, physical: bool, own_stat: str = "") -> float:
        """Multiplicador del dany previst d'un cop (None = Pokémon propi, ja conegut)."""
        f = 1.0
        if att_key is not None:
            f *= self.offensive(att_key, own_stat or physical)
        if dfn_key is not None:
            f *= self.defensive(dfn_key, physical)
        return f

    def observe(self, att_key: str | None, dfn_key: str | None, physical: bool,
                predicted: float, real: float, hp_before: float, own_stat: str = "") -> None:
        """Aprèn d'un cop: 'predicted' és el dany de l'estimador SENSE correcció (fracció de PS).
        own_stat: el moviment, si fa servir una altra estadística (perfil.OWN_STAT_MOVES)."""
        if predicted <= 0.01 or real <= 0.01 or real >= hp_before - 1e-9:
            return
        r = max(-MAX_LOG, min(MAX_LOG, math.log(real / predicted)))
        how = own_stat or physical
        if att_key is not None and dfn_key is not None:
            r_att = r - math.log(self.defensive(dfn_key, physical))
            r_dfn = r - math.log(self.offensive(att_key, how))
            self._add(self._off, (att_key, how), r_att)
            self._add(self._def, (dfn_key, physical), r_dfn)
        elif att_key is not None:
            self._add(self._off, (att_key, how), r)
        elif dfn_key is not None:
            self._add(self._def, (dfn_key, physical), r)

    # --- velocitat amb el perfil: quins repartiments encaixen amb els ordres vistos ----------
    def spread_likelihood(self, key: str) -> np.ndarray:
        return self._spread.get(key, np.ones(len(perfil.SPREADS)))

    def observe_order(self, first: tuple, second: tuple, trick_room: bool = False) -> None:
        """Aprèn de qui s'ha mogut primer. Cada un: (clau o None si és propi, velocitats possibles,
        probabilitats sense el que ja s'havia après)."""
        prior = [np.asarray(w, float) * (1.0 if k is None else self.spread_likelihood(k))
                 for k, _, w in (first, second)]
        self.version += 1
        joint = ORDER_SLIP + (1 - 2 * ORDER_SLIP) * order_likelihood(first[1], second[1], trick_room)
        joint = prior[0][:, None] * prior[1][None, :] * joint
        for (key, _, _), before, after in ((first, prior[0], joint.sum(1)), (second, prior[1], joint.sum(0))):
            if key is not None:
                ratio = np.divide(after, before, out=np.zeros_like(after), where=before > 0)
                new = self.spread_likelihood(key) * np.where(before > 0, ratio / max(ratio.max(), 1e-12), 1.0)
                self._spread[key] = np.maximum(new / new.max(), 1e-3)

    # --- velocitat (sense el perfil) -------------------------------------------------------
    def observe_speed(self, key: str, weather: str = "", lo: float | None = None,
                      hi: float | None = None) -> None:
        self.version += 1
        b = self._speed.setdefault((key, weather), [0.0, math.inf])
        new_lo = max(b[0], lo) if lo is not None else b[0]
        new_hi = min(b[1], hi) if hi is not None else b[1]
        if new_lo > new_hi + 1e-9:     # contradictori (objecte o habilitat nous): es queda el darrer
            new_lo, new_hi = (lo, math.inf) if lo is not None else (0.0, hi)
        b[0], b[1] = new_lo, new_hi

    def speed_bounds(self, key: str, weather: str = "") -> tuple[float, float] | None:
        b = self._speed.get((key, weather))
        return (b[0], b[1]) if b else None

    def speed_estimate(self, species: str, key: str, weather: str, assumed: float) -> float:
        """La velocitat més alta de les habituals que hi caben; si cap no hi cap, el supòsit
        dins dels límits."""
        b = self.speed_bounds(key, weather)
        if b is None:
            return assumed
        lo, hi = b
        typical = typical_speeds(species)
        if typical and lo > max(typical) + 1e-9:          # més ràpid que el màxim: Choice Scarf
            typical = [int(t * 1.5) for t in typical]
        fit = [t for t in typical if lo - 1e-9 <= t <= hi + 1e-9]
        if fit:
            return max(fit)
        return min(max(assumed, lo), hi)

    def check_order(self, predicted_assumed: float, predicted_learned: float, observed: bool,
                    had_previous: bool) -> None:
        """predicted_*: 1 si el rival havia d'anar primer, 0 si no, 0,5 si empataven."""
        def score(p):
            return 0.5 if p == 0.5 else float((p == 1.0) == observed)
        s = self.order_stats
        s["torns"] += 1
        s["encert_suposit"] += score(predicted_assumed)
        s["encert_apres"] += score(predicted_learned)
        if had_previous:
            s["torns_amb_previ"] += 1
            s["encert_suposit_previ"] += score(predicted_assumed)
            s["encert_apres_previ"] += score(predicted_learned)

    def _add(self, table, key, r):
        self.version += 1
        s = table.setdefault(key, [0.0, 0])
        s[0] += r
        s[1] += 1

    def summary(self) -> dict:
        """Per a les traces: multiplicadors apresos fins ara."""
        out = {}
        for name, table, fn in (("ofensiu", self._off, self.offensive), ("defensiu", self._def, self.defensive)):
            for (key, phys), (_, n) in table.items():
                how = phys if isinstance(phys, str) else "físic" if phys else "especial"
                out[f"{key} {name} {how}"] = {"factor": round(fn(key, phys), 2), "cops": n}
        for (key, weather), (lo, hi) in self._speed.items():
            out[f"{key} velocitat" + (f" ({weather})" if weather else "")] = {
                "minim": round(lo, 1) if lo > 0 else None, "maxim": round(hi, 1) if hi < math.inf else None}
        return out
