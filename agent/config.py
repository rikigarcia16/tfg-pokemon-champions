"""Configuració comuna: el format que juga l'agent.

Reg M-D està vigent del 2-12-2026 al 3-3-2027. És Reg M-C sense prohibicions: hi afegeix
24 Pokémon i 12 objectes (Choice Band, Choice Specs, Assault Vest, megapedres...).

FORMAT_REGMC permet jugar a M-C amb el Showdown actual, però NO reprodueix exactament els
resultats de la prova de concepte: el mod de Champions ha canviat (precisions, Toxic Boost,
habilitats de megues). Per reproduir-los cal tornar a les versions d'aquell moment:
    git checkout v0.1-regmc                (aquest repositori)
    git -C showdown checkout cbdc851       (servidor; es recompila sol en arrencar)
"""

FORMAT = "gen9championsbssregmd"
FORMAT_NAME = "[Gen 9 Champions] BSS Reg M-D"

FORMAT_REGMC = "gen9championsbssregmc"
