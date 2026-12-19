"""Tria dels 3 Pokémon (de 6) i del que comença, a la vista prèvia.

Es puntuen els 20 trios possibles (i, si n'hi ha, quin del trio megaevoluciona):
  - Per a cada Pokémon del rival compta la millor resposta del trio (cobertura) i la mitjana
    del trio: score = Σ_j w_j · (β · millor_j + (1 − β) · mitjana_j).
  - w_j és la probabilitat que el rival porti el Pokémon j (taula d'ús de les repeticions,
    agent/rival.preview_rates); sense taula, tots pesen igual.
  - Comença el del trio amb millor enfrontament contra els que és probable que el rival posi
    primer (també de la taula d'ús).

L'enfrontament entre dos Pokémon (u contra u) pot ser:
  "dany": dany que fa − dany que rep (el millor moviment de cadascun), com fins al 18-12-2026;
  "duel": qui guanya si els dos ataquen cada torn amb el millor moviment, tenint en compte
          quants cops necessita cadascun i qui és més ràpid. Val entre 0,5 i 1 si guanya
          (més com més PS li queden) i entre −1 i −0,5 si perd.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from . import rival
from .estimator import View, best_damage

INF = 10 ** 6


def damage_matchup(a: View, b: View) -> float:
    return best_damage(a, b)[0] - best_damage(b, a)[0]


def _duel(da: float, db: float, a_first: bool) -> float:
    ka = math.ceil(1 / da - 1e-9) if da > 1e-6 else INF
    kb = math.ceil(1 / db - 1e-9) if db > 1e-6 else INF
    if ka == INF and kb == INF:
        return 0.0
    if ka < kb or (ka == kb and a_first):
        rest = 1 - (ka - 1 if a_first else ka) * db
        return 0.5 + 0.5 * max(0.0, rest)
    rest = 1 - (kb - 1 if not a_first else kb) * da
    return -(0.5 + 0.5 * max(0.0, rest))


def duel(a: View, b: View) -> float:
    da, db = best_damage(a, b)[0], best_damage(b, a)[0]
    sa, sb = a.speed(), b.speed()
    if sa == sb:
        return 0.5 * _duel(da, db, True) + 0.5 * _duel(da, db, False)
    return _duel(da, db, sa > sb)


MATCHUPS = {"dany": damage_matchup, "duel": duel}


@dataclass
class Choice:
    order: list[int]              # índexs (0..5) dels 3 triats; el primer comença
    mega: int | None              # índex del que ha de megaevolucionar (None: cap)
    score: float
    ranking: list[tuple[float, tuple[int, ...], int | None]]   # els millors trios, per a la traça


def choose(mine: list[tuple[View, View | None]], theirs: list[View], their_species: list[str],
           beta: float = 0.5, kind: str = "duel", priors: bool = True) -> Choice:
    """mine: (vista base, vista mega o None) de cada Pokémon propi, en l'ordre de l'equip.
    theirs / their_species: els 6 del rival tal com es veuen a la vista prèvia."""
    f = MATCHUPS[kind]
    if priors:
        rates = [rival.preview_rates(s) for s in their_species]
    else:
        rates = [(0.5, 1 / 6)] * len(theirs)
    w = [r[0] for r in rates]
    q = [r[1] for r in rates]
    sw, sq = sum(w) or 1.0, sum(q) or 1.0
    w = [x / sw for x in w]
    q = [x / sq for x in q]
    base = [[f(v, t) for t in theirs] for v, _ in mine]
    mega = [[f(m, t) for t in theirs] if m is not None else None for _, m in mine]

    def row(i: int, d: int | None) -> list[float]:
        return mega[i] if d == i else base[i]

    ranking = []
    for trio in itertools.combinations(range(len(mine)), 3):
        for d in [None] + [i for i in trio if mega[i] is not None]:
            rows = [row(i, d) for i in trio]
            s = sum(wj * (beta * max(r[j] for r in rows) + (1 - beta) * sum(r[j] for r in rows) / 3)
                    for j, wj in enumerate(w))
            ranking.append((s, trio, d))
    ranking.sort(key=lambda x: -x[0])
    s, trio, d = ranking[0]
    lead = max(trio, key=lambda i: sum(qj * row(i, d)[j] for j, qj in enumerate(q)))
    order = [lead] + [i for i in sorted(trio, key=lambda i: -sum(w[j] * row(i, d)[j] for j in range(len(w))))
                      if i != lead]
    return Choice(order, d, s, ranking[:5])
