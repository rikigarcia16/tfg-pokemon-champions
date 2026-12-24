"""Lector de combats de dobles (VGC) de Pokémon Showdown.

Segueix l'estat PÚBLIC del combat línia a línia: els quatre Pokémon que hi ha al camp (dos per
jugador), els del banc que ja s'han vist, el temps, els camps, Tailwind, Trick Room... El fan
servir els dos costats del projecte, i per això el model veu en joc el mateix que va veure en
entrenar-se:
  - aprendre: llegeix les repeticions (vgc/entrenar.py i vgc/conjunts.py);
  - jugar: l'agent li passa els missatges del servidor (vgc/agent.py).

És el germà de dobles d'aprenentatge/parser.py, que només sap individuals (un Pokémon per costat);
en comparteix les funcions de text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from aprenentatge.parser import _effect_id, _match_preview, _parse_hp, _species, to_id

STATS = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")
PORTATS = 4                     # VGC: se'n trien 4 dels 6
PROTECCIONS = ("protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap",
               "burningbulwark", "obstruct", "endure", "maxguard")
# Torns que dura cada efecte, comptant el torn en què comença.
DURADES = {"tailwind": 4, "reflect": 5, "lightscreen": 5, "auroraveil": 5, "safeguard": 5, "mist": 5,
           "trickroom": 5, "gravity": 5, "magicroom": 5, "wonderroom": 5,
           "encore": 3, "taunt": 3, "disable": 4, "yawn": 2, "throatchop": 2, "healblock": 2,
           "partiallytrapped": 5, "slowstart": 5}
ALLARGABLES = ("reflect", "lightscreen", "auroraveil", "temps", "terreny")    # 8 torns amb l'objecte que toca
TERRENYS = ("electricterrain", "grassyterrain", "mistyterrain", "psychicterrain")
CAPES = ("spikes", "toxicspikes")
# Efectes d'un Pokémon mentre és al camp que es guarden (els d'un sol torn, com Follow Me, no cal).
VOLATILS = ("substitute", "leechseed", "confusion", "taunt", "encore", "disable", "partiallytrapped", "yawn",
            "curse", "saltcure", "charge", "flashfire", "focusenergy", "magnetrise", "smackdown", "healblock",
            "throatchop", "noretreat", "aquaring", "ingrain", "octolock", "slowstart", "syrupbomb", "tarshot",
            "protosynthesis", "quarkdrive", "attract", "torment", "imprison", "glaiverush", "mustrecharge", "unburden")
ATRAPA = ("infestation", "whirlpool", "firespin", "sandtomb", "magmastorm", "wrap", "bind", "clamp",
          "thundercage", "snaptrap")


@dataclass
class Mon:
    """Un Pokémon tal com el veu un espectador."""

    especie: str                       # forma actual (amb la mega, si ja ha megaevolucionat)
    previa: str = ""                   # espècie de la vista prèvia
    nom: str = ""
    ps: float = 1.0
    estat: str = ""                    # brn, par, psn, tox, slp, frz
    caigut: bool = False
    mega: bool = False
    objecte: str = ""                  # el que s'ha vist que porta (o portava)
    objecte_perdut: bool = False
    habilitat: str = ""
    moviments: list = field(default_factory=list)
    passats: int = 0                   # torns adormit o congelat sense actuar, o de Toxic
    # Mentre és al camp:
    boosts: dict = field(default_factory=lambda: dict.fromkeys(STATS, 0))
    volatils: dict = field(default_factory=dict)      # efecte -> torns que li queden (0: no se sap)
    ha_mogut: bool = False             # ja ha fet algun moviment des que ha entrat (Fake Out falla)
    ultim: str = ""                    # últim moviment que ha fet
    proteccions: int = 0               # Protect seguits que han funcionat
    tipus: tuple = ()                  # si han canviat (Protean, Soak...)
    perish: int = 0
    encore: str = ""                   # moviment que Encore obliga a repetir
    disable: str = ""                  # moviment que Disable no deixa fer
    carrega: str = ""                  # moviment de dos torns a mig fer (Solar Beam)
    ps_sub: float = 0.25

    def surt(self) -> None:
        """Deixa el camp: s'acaba el que només durava mentre hi era."""
        self.boosts = dict.fromkeys(STATS, 0)
        self.volatils = {}
        self.ha_mogut = False
        self.ultim = self.encore = self.disable = self.carrega = ""
        self.proteccions = self.perish = 0
        self.tipus = ()
        if self.estat == "tox":
            self.passats = 0


@dataclass
class Costat:
    nom: str = ""
    ranquing: int | None = None
    previa: list = field(default_factory=list)        # les 6 espècies de la vista prèvia
    mons: list = field(default_factory=list)           # els que s'han vist, en ordre d'aparició
    per_nom: dict = field(default_factory=dict)
    camp: list = field(default_factory=lambda: [None, None])
    condicions: dict = field(default_factory=dict)     # condició -> torns que queden (o capes)
    mega_usada: bool = False
    mida: int = PORTATS
    full: dict = field(default_factory=dict)           # full d'equip obert: id de l'espècie -> conjunt
    accions: list = field(default_factory=list)        # les del torn en curs
    primers: list = field(default_factory=list)        # els dos amb què comença
    caiguts_torn: int = 0                              # quants li n'han caigut aquest torn

    def vius(self) -> int:
        return self.mida - sum(m.caigut for m in self.mons)

    def banc(self) -> list:
        return [m for m in self.mons if all(m is not x for x in self.camp)]

    def per_veure(self) -> int:
        """Quants dels que porta encara no han sortit."""
        return max(0, self.mida - len(self.mons))


def llegeix_full(text: str) -> dict:
    """Full d'equip obert (|showteam|, format empaquetat) → {id de l'espècie: conjunt}."""
    out = {}
    for m in text.split("]"):
        p = m.split("|")
        if len(p) < 6:
            continue
        especie = p[1] or p[0]
        out[to_id(especie)] = {
            "especie": especie, "nom": p[0], "objecte": to_id(p[2]), "habilitat": to_id(p[3]),
            "moviments": [to_id(x) for x in p[4].split(",") if x], "natura": to_id(p[5])}
    return out


class Combat:
    """L'estat públic d'un combat de dobles."""

    def __init__(self) -> None:
        self.costats = {"p1": Costat(), "p2": Costat()}
        self.temps, self.terreny = "", ""
        self.torns: dict = {}                    # "temps", "terreny", "trickroom"... -> torns que queden
        self.torn = 0
        self.comencat = False
        self.data: int | None = None
        self.guanyador: str | None = None
        self.final = "normal"                    # normal, abandonament, temps, incompleta
        self.passat_upkeep = False
        self.avisos: list = []
        self.en_torn = None                      # funció opcional: es crida a l'inici de cada torn
        self.en_accions = None                   # ídem, en acabar cada torn, amb les accions que s'hi han fet

    # --- utilitats
    def _mon(self, ident: str) -> tuple[Costat, Mon | None]:
        """'p1a: Nom' → (costat, Pokémon). El nom mana; si no se'l coneix, el que hi ha al lloc."""
        c = self.costats[ident[:2]]
        nom = ident.split(":", 1)[1].strip() if ":" in ident else ""
        m = c.per_nom.get(nom)
        if m is None and len(ident) > 2 and ident[2] in "ab":
            m = c.camp["ab".index(ident[2])]
        return c, m

    @staticmethod
    def _lloc(ident: str) -> int | None:
        return "ab".index(ident[2]) if len(ident) > 2 and ident[2] in "ab" else None

    @staticmethod
    def _origen(a: list[str]) -> str:
        return next((p[6:].strip() for p in a if p.startswith("[from]")), "")

    @staticmethod
    def _de(a: list[str]) -> str:
        return next((p[4:].strip() for p in a if p.startswith("[of]")), "")

    def _nota_habilitat(self, cmd: str, a: list[str]) -> None:
        """Habilitat que revela un missatge i de quin Pokémon (com aprenentatge/parser.py)."""
        nom = next((p[9:].strip() for p in a[1:] if p.startswith("ability: ")), "")
        amo = a[0]
        if not nom:
            src = self._origen(a)
            if not src.startswith("ability:"):
                return
            nom = src[8:].strip()
            if cmd == "-ability" and nom == "Trace" and self._de(a)[:2] in self.costats:
                _, copiat = self._mon(self._de(a))
                if copiat is not None:
                    copiat.habilitat = copiat.habilitat or a[1]
            elif cmd != "-heal" and not (cmd == "-item" and nom in ("Magician", "Pickpocket")):
                amo = self._de(a) or amo
        if amo[:2] in self.costats:
            _, m = self._mon(amo)
            if m is not None:
                m.habilitat = m.habilitat or nom

    def _nota_objecte(self, ident: str, a: list[str]) -> None:
        src = self._origen(a)
        amo = self._de(a) or ident
        if src.startswith("item:") and amo[:2] in self.costats:
            _, m = self._mon(amo)
            if m is not None:
                m.objecte = m.objecte or src.split(":", 1)[1].strip()

    # --- línies
    def llegeix(self, linia: str) -> None:
        if not linia.startswith("|"):
            return
        p = linia.split("|")[1:]
        cmd, a = p[0], p[1:]
        if not cmd or not a and cmd not in ("start", "upkeep", "tie"):
            return
        if "ability: " in linia and (cmd.startswith("-") or cmd in ("cant", "move")):
            self._nota_habilitat(cmd, a)
        f = getattr(self, "_h_" + cmd.replace("-", "_"), None)
        if f is not None:
            try:
                f(a)
            except (IndexError, KeyError, ValueError) as e:
                self.avisos.append(f"torn {self.torn}: {linia[:90]} ({e.__class__.__name__})")

    # --- capçalera
    def _h_player(self, a):
        if len(a) >= 2 and a[1]:
            c = self.costats[a[0]]
            c.nom = a[1]
            if len(a) > 3 and a[3].isdigit():
                c.ranquing = int(a[3])

    def _h_poke(self, a):
        self.costats[a[0]].previa.append(_species(a[1]))

    def _h_teamsize(self, a):
        self.costats[a[0]].mida = min(PORTATS, int(a[1]))

    def _h_showteam(self, a):
        self.costats[a[0]].full = llegeix_full("|".join(a[1:]))

    def _h_start(self, a):
        self.comencat = True

    def _h_turn(self, a):
        self._tanca_torn()
        self.torn = int(a[0])
        if self.en_torn is not None:
            self.en_torn(self)

    def _tanca_torn(self) -> None:
        if self.torn and self.en_accions is not None:
            self.en_accions(self, {k: list(c.accions) for k, c in self.costats.items()})
        for c in self.costats.values():
            c.accions = []
            c.caiguts_torn = 0
            if not c.primers:
                c.primers = [m for m in c.camp if m is not None]
        self.passat_upkeep = False

    def _h_win(self, a):
        self._tanca_torn()
        self.guanyador = next((k for k, c in self.costats.items() if c.nom == a[0]), None)

    def _h_tie(self, a):
        self._tanca_torn()
        self.final = "empat"

    def _h__message(self, a):
        text = a[0]
        if "forfeited" in text:
            self.final = "abandonament"
        elif "due to inactivity" in text or "offline too long" in text:
            self.final = "temps"

    def _h_inactive(self, a):
        if "lost due to inactivity" in a[0]:
            self.final = "temps"

    def _h_upkeep(self, a):
        """Final de torn: un torn menys per a tot el que dura."""
        self.passat_upkeep = True
        actius = {"temps"} if self.temps else set()
        actius |= {"terreny"} if self.terreny else set()
        for nom in list(self.torns):
            if nom in ("temps", "terreny") and nom not in actius:
                del self.torns[nom]
                continue
            self.torns[nom] -= 1
            if self.torns[nom] <= 0:             # encara dura: duia l'objecte que l'allarga
                self.torns[nom] = 3 if nom in ALLARGABLES else 1
        for c in self.costats.values():
            for nom in c.condicions:
                if nom in DURADES:
                    c.condicions[nom] -= 1
                    if c.condicions[nom] <= 0:
                        c.condicions[nom] = 3 if nom in ALLARGABLES else 1
            for m in c.camp:
                if m is not None:
                    for v, n in m.volatils.items():
                        if n > 1:
                            m.volatils[v] = n - 1

    # --- canvis
    def _accio(self, c: Costat, **k) -> None:
        if self.torn and not self.passat_upkeep:
            rival = self.costats["p2" if c is self.costats["p1"] else "p1"]
            c.accions.append({**k, "rivals_caiguts": rival.caiguts_torn})

    def _entra(self, a, arrossegat: bool) -> None:
        c, lloc = self.costats[a[0][:2]], self._lloc(a[0])
        nom = a[0].split(":", 1)[1].strip()
        especie = _species(a[1])
        surt = c.camp[lloc]
        relleu = {}
        if surt is not None:
            if surt.ultim == "batonpass" and "Baton Pass" in " ".join(a[3:]):
                relleu = {"boosts": dict(surt.boosts),
                          "volatils": {k: v for k, v in surt.volatils.items()
                                       if k in ("substitute", "leechseed", "confusion", "curse", "focusenergy")}}
            if any("Shed Tail" in x for x in a[3:]):
                relleu = {"volatils": {"substitute": 0}}
        voluntari = not arrossegat and self.torn and not self.passat_upkeep \
            and not any(x.startswith("[from]") for x in a[3:]) and surt is not None and not surt.caigut \
            and not getattr(surt, "forcat", False)
        if voluntari:
            self._accio(c, tipus="canvi", lloc=lloc, qui=surt.nom, a=nom, especie=especie)
        if surt is not None:
            surt.surt()
            surt.forcat = False
        m = c.per_nom.get(nom)
        if m is None:
            m = Mon(especie=especie, nom=nom, previa=_match_preview(especie, c.previa))
            c.mons.append(m)
            c.per_nom[nom] = m
        m.especie = especie
        m.surt()
        if len(a) > 2:
            m.ps, st = _parse_hp(a[2])
            m.estat = "" if st in (None, "fnt") else st
        for k, v in relleu.items():
            setattr(m, k, v)
        c.camp[lloc] = m
        if to_id(m.habilitat) == "slowstart" or to_id(especie) == "regigigas":
            m.volatils["slowstart"] = DURADES["slowstart"]

    def _h_switch(self, a):
        self._entra(a, False)

    def _h_drag(self, a):
        self._entra(a, True)

    def _h_replace(self, a):
        """Il·lusió (Zoroark): qui hi ha al camp era un altre Pokémon."""
        c, lloc = self.costats[a[0][:2]], self._lloc(a[0])
        nom, fals = a[0].split(":", 1)[1].strip(), c.camp[lloc]
        m = c.per_nom.get(nom)
        if m is None:
            m = Mon(especie=_species(a[1]), nom=nom, previa=_match_preview(_species(a[1]), c.previa))
            c.per_nom[nom] = m
            c.mons.append(m)
        if fals is not None and fals is not m:
            m.ps, m.estat, m.boosts, m.volatils = fals.ps, fals.estat, fals.boosts, fals.volatils
            m.ha_mogut, m.ultim = fals.ha_mogut, fals.ultim
            fals.surt()
            fals.ps, fals.estat = 1.0, ""
            if c.mida < len(c.mons):
                c.mons.remove(fals)
                c.per_nom = {k: v for k, v in c.per_nom.items() if v is not fals}
        c.camp[lloc] = m

    def _h_swap(self, a):
        """Ally Switch: els dos del mateix costat es canvien el lloc."""
        c, lloc = self.costats[a[0][:2]], self._lloc(a[0])
        nou = int(a[1]) if len(a) > 1 and a[1].isdigit() else 1 - lloc
        if nou in (0, 1) and c.camp[nou] is not None:
            c.camp[lloc], c.camp[nou] = c.camp[nou], c.camp[lloc]

    def _h_detailschange(self, a):
        _, m = self._mon(a[0])
        m.especie, m.tipus = _species(a[1]), ()
        m.mega = m.mega or "-Mega" in m.especie

    def _h__formechange(self, a):
        _, m = self._mon(a[0])
        m.especie = _species(a[1])

    def _h__mega(self, a):
        c, m = self._mon(a[0])
        c.mega_usada = True
        if m is not None:
            m.mega = True
            if len(a) > 2 and a[2]:
                m.objecte = a[2]
            self._accio(c, tipus="mega", lloc=self._lloc(a[0]), qui=m.nom)

    def _h_faint(self, a):
        c, m = self._mon(a[0])
        m.caigut, m.ps, m.estat = True, 0.0, ""
        c.caiguts_torn += 1

    # --- accions
    def _h_move(self, a):
        c, m = self._mon(a[0])
        mov = to_id(a[1])
        if m is None:
            return
        origen = self._origen(a[2:])
        for v in ("glaiverush", "mustrecharge", "charge" if mov != "charge" else ""):
            m.volatils.pop(v, None)
        m.carrega = ""
        if mov not in PROTECCIONS:
            m.proteccions = 0
        if origen and to_id(origen) not in ("lockedmove",):
            return                            # Dancer, Instruct, Copycat...: no és el que ha triat
        m.ha_mogut, m.ultim = True, mov
        if mov not in m.moviments and mov not in ("struggle", "recharge") and not origen:
            m.moviments.append(mov)
        if not origen:
            self._accio(c, tipus="mov", lloc=self._lloc(a[0]), qui=m.nom, mov=mov,
                        objectiu=a[2] if len(a) > 2 and a[2][:2] in self.costats else "")

    def _h_cant(self, a):
        c, m = self._mon(a[0])
        if m is None:
            return
        motiu = _effect_id(a[1]) if len(a) > 1 else ""
        m.ha_mogut, m.proteccions, m.carrega = True, 0, ""
        m.volatils.pop("mustrecharge", None)
        if motiu in ("slp", "frz"):
            m.passats += 1
        self._accio(c, tipus="no_pot", lloc=self._lloc(a[0]), qui=m.nom, motiu=motiu)

    def _h__singleturn(self, a):
        _, m = self._mon(a[0])
        if m is not None and m.ultim in PROTECCIONS and _effect_id(a[1]) in (m.ultim, "protect", "endure"):
            m.proteccions += 1

    def _h__fail(self, a):
        if a[0][:2] in self.costats:
            _, m = self._mon(a[0])
            if m is not None and m.ultim in PROTECCIONS:
                m.proteccions = 0

    def _h__prepare(self, a):
        _, m = self._mon(a[0])
        m.carrega = to_id(a[1])

    def _h__anim(self, a):
        _, m = self._mon(a[0])
        if m is not None:
            m.carrega = ""

    def _h__mustrecharge(self, a):
        _, m = self._mon(a[0])
        m.volatils["mustrecharge"] = 1

    # --- PS i estats
    def _h__damage(self, a):
        _, m = self._mon(a[0])
        m.ps, st = _parse_hp(a[1])
        if st not in (None, "fnt"):
            m.estat = st
        self._nota_objecte(a[0], a[2:])
        if self._origen(a[2:]) in ("psn", "tox") and m.estat == "tox":
            m.passats += 1

    def _h__heal(self, a):
        _, m = self._mon(a[0])
        m.ps, st = _parse_hp(a[1])
        m.estat = st if st not in (None, "fnt") else ""
        if m.caigut and m.ps > 0:                       # Revival Blessing
            m.caigut = False
        self._nota_objecte(a[0], a[2:])

    def _h__sethp(self, a):
        _, m = self._mon(a[0])
        m.ps, _ = _parse_hp(a[1])

    def _h__status(self, a):
        _, m = self._mon(a[0])
        m.estat, m.passats = a[1], 0

    def _h__curestatus(self, a):
        _, m = self._mon(a[0])
        if m is not None:
            m.estat, m.passats = "", 0

    def _h__cureteam(self, a):
        for m in self.costats[a[0][:2]].mons:
            m.estat, m.passats = "", 0

    # --- millores
    def _h__boost(self, a, signe=1):
        _, m = self._mon(a[0])
        m.boosts[a[1]] = max(-6, min(6, m.boosts[a[1]] + signe * int(a[2])))

    def _h__unboost(self, a):
        self._h__boost(a, -1)

    def _h__setboost(self, a):
        _, m = self._mon(a[0])
        m.boosts[a[1]] = int(a[2])

    def _h__clearboost(self, a):
        _, m = self._mon(a[0])
        m.boosts = dict.fromkeys(STATS, 0)

    def _h__clearallboost(self, a):
        for c in self.costats.values():
            for m in c.camp:
                if m is not None:
                    m.boosts = dict.fromkeys(STATS, 0)

    def _h__clearnegativeboost(self, a):
        _, m = self._mon(a[0])
        m.boosts = {k: max(0, v) for k, v in m.boosts.items()}

    def _h__clearpositiveboost(self, a):
        _, m = self._mon(a[0])
        m.boosts = {k: min(0, v) for k, v in m.boosts.items()}

    def _h__invertboost(self, a):
        _, m = self._mon(a[0])
        m.boosts = {k: -v for k, v in m.boosts.items()}

    def _h__copyboost(self, a):
        _, m = self._mon(a[0])
        _, d = self._mon(a[1])
        m.boosts = dict(d.boosts)

    def _h__swapboost(self, a):
        _, m = self._mon(a[0])
        _, d = self._mon(a[1])
        for s in ([x.strip() for x in a[2].split(",")] if len(a) > 2 and not a[2].startswith("[") else STATS):
            m.boosts[s], d.boosts[s] = d.boosts[s], m.boosts[s]

    # --- efectes d'un Pokémon
    def _h__start(self, a):
        _, m = self._mon(a[0])
        ef = _effect_id(a[1])
        if m is None:
            return
        if ef == "typechange" and len(a) > 2 and not a[2].startswith("["):
            m.tipus = tuple(t for t in a[2].split("/") if t)
        elif ef.startswith("perish") and ef[6:].isdigit():
            m.perish = int(ef[6:])
        elif ef.startswith(("protosynthesis", "quarkdrive")):
            m.volatils[ef[:14] if ef.startswith("protosynthesis") else "quarkdrive"] = 0
        elif ef in VOLATILS:
            m.volatils[ef] = DURADES.get(ef, 0)
            if ef == "encore":
                m.encore = m.ultim
            elif ef == "disable" and len(a) > 2:
                m.disable = to_id(a[2])
            elif ef == "substitute":
                m.ps_sub = 0.25

    def _h__end(self, a):
        _, m = self._mon(a[0])
        if m is not None:
            m.volatils.pop(_effect_id(a[1]), None)
            if "[partiallytrapped]" in a:
                m.volatils.pop("partiallytrapped", None)

    def _h__activate(self, a):
        if a[0][:2] not in self.costats or len(a) < 2:
            return
        _, m = self._mon(a[0])
        ef = _effect_id(a[1])
        if m is None:
            return
        if ef in ATRAPA:
            m.volatils["partiallytrapped"] = DURADES["partiallytrapped"]
        elif ef == "substitute" and "[damage]" in a:
            m.ps_sub *= 0.5

    # --- objectes i habilitats
    def _h__item(self, a):
        _, m = self._mon(a[0])
        if m is not None:
            m.objecte, m.objecte_perdut = a[1], False

    def _h__enditem(self, a):
        c, m = self._mon(a[0])
        if m is not None:
            m.objecte, m.objecte_perdut = m.objecte or a[1], True
            m.volatils["unburden"] = 0                  # només compta si té l'habilitat
            if to_id(a[1]) in ("ejectbutton", "ejectpack"):
                m.forcat = True

    def _h__ability(self, a):
        _, m = self._mon(a[0])
        if m is not None and not self._origen(a):
            m.habilitat = m.habilitat or a[1]

    # --- camp
    def _h__weather(self, a):
        w = to_id(a[0])
        if w == "none":
            self.temps = ""
            self.torns.pop("temps", None)
        else:
            if "[upkeep]" not in a:
                self.torns["temps"] = 5
            self.temps = w

    def _h__fieldstart(self, a):
        ef = _effect_id(a[0])
        if ef in TERRENYS:
            self.terreny, self.torns["terreny"] = ef, 5
        elif ef in DURADES:
            self.torns[ef] = DURADES[ef]

    def _h__fieldend(self, a):
        ef = _effect_id(a[0])
        if ef == self.terreny:
            self.terreny = ""
            self.torns.pop("terreny", None)
        else:
            self.torns.pop(ef, None)

    def _h__sidestart(self, a):
        c, ef = self.costats[a[0][:2]], _effect_id(a[1])
        c.condicions[ef] = c.condicions.get(ef, 0) + 1 if ef in CAPES else DURADES.get(ef, 1)

    def _h__sideend(self, a):
        self.costats[a[0][:2]].condicions.pop(_effect_id(a[1]), None)

    def _h__swapsideconditions(self, a):
        p1, p2 = self.costats["p1"], self.costats["p2"]
        p1.condicions, p2.condicions = p2.condicions, p1.condicions


def llegeix_log(log: str, en_torn=None, en_accions=None) -> Combat:
    """Llegeix un log sencer. en_torn(combat) es crida a l'inici de cada torn, i
    en_accions(combat, accions) en acabar-lo, amb el que hi ha fet cada costat."""
    b = Combat()
    b.en_torn, b.en_accions = en_torn, en_accions
    for linia in log.split("\n"):
        if b.data is None and re.match(r"\|t:\|\d+", linia):
            b.data = int(linia[4:])
        b.llegeix(linia)
    if b.guanyador is None and b.final == "normal":
        b.final = "incompleta"
    # Si la partida s'acaba jugant, al que perd no li pot quedar cap Pokémon viu.
    b.coherent = b.guanyador is None or b.final != "normal" \
        or b.costats["p2" if b.guanyador == "p1" else "p1"].vius() == 0
    return b
