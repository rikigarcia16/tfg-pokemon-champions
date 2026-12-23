"""Estimador de dany per a Champions sota informació parcial.

Els Pokémon propis es descriuen amb les estadístiques exactes del |request| del servidor.
Els del rival s'estimen amb la fórmula de Champions i un supòsit explícit de punts
(SP_ASSUMED), que és la peça que el TFG substituirà per inferència amb dades d'ús.

Habilitats del rival que encara no s'han vist: cada efecte que en depèn (immunitats,
Guts, Toxic Boost, Multiscale) es pondera amb la probabilitat que la tingui, suposant
totes les habilitats possibles igual de probables (View.chance). El dany que surt és una
esperança. És el supòsit que el model del rival, entrenat amb dades d'ús, haurà de substituir.

Reg M-D (afegit el 6-12-2026, després de dues revisions amb dades de 499 partides de M-D):
  - Choice Band, Choice Specs i Assault Vest (×1,5). En el rival només s'apliquen si
    l'objecte s'ha revelat: aquests objectes no s'anuncien en entrar.
  - Air Balloon: immunitat a Terra mentre no es punxa.
  - Facade (×2 amb estat, ignora la cremada), Toxic Boost (×2 a Champions) i Guts (×1,5).
  - Transistor, Dragon's Maw, Fire Mane, Dragonize, Mega Sol i Eelevate.
  - Mold Breaker, Teravolt i Turboblaze ignoren les immunitats i Multiscale del defensor.
  - La forma actual del rival (megues) arriba de l'agent, perquè poke-env no actualitza
    mon.species i les habilitats de les megues de poke-env no són les de Champions.
  - Body Press, Foul Play, Knock Off, Last Respects i Weather Ball, i Slow Start (Atac i
    Velocitat ×0,5 els 5 primers torns al camp).
Efectes del 23-12-2026 (EFFECTS_23_12, per a l'informe; l'agent encara no els fa servir):
  - Potència variable (Low Kick, Gyro Ball, Stored Power, Hex, Avalanche...), dany fix (Night
    Shade, Super Fang, Metal Burst...) i cops crítics, també els segurs (Flower Trick).
  - Psyshock, Sacred Sword, Unaware, Freeze-Dry, Scrappy i Liquid Voice.
  - Camps, i la defensa que donen la sorra (Roca) i la neu (Gel).
  - Blaze, Torrent, Overgrow i Swarm, Sheer Force, Reckless, Analytic, Sniper...
No es modelen: Weakness Policy, Adrenaline Orb ni Mirror Herb.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from poke_env.battle import Effect, Pokemon, Status, Weather

from . import dex, rival

# Supòsit de punts d'estadística del rival. A Champions el màxim és 32 per estadística i 66
# en total; aquest supòsit en suma 128, així que NO és un repartiment legal: és el pitjor cas
# de cada estadística per separat (atac, atac especial i velocitat al màxim). Preferim
# sobreestimar l'amenaça. El model del rival l'haurà de substituir per repartiments reals.
SP_ASSUMED = {"hp": 16, "atk": 32, "def": 8, "spa": 32, "spd": 8, "spe": 32}
SPEED_NATURE_ASSUMED = 1.1
RANDOM_ROLL_MEAN = 0.925
SCREEN_BREAKERS = ("brickbreak", "psychicfangs", "ragingbull")
_SCREEN_CONDITIONS = {"REFLECT": "reflect", "LIGHT_SCREEN": "lightscreen", "AURORA_VEIL": "auroraveil"}


def screens_of(side_conditions) -> frozenset:
    """Pantalles actives a partir de battle.side_conditions de poke-env."""
    return frozenset(_SCREEN_CONDITIONS[c.name] for c in side_conditions if c.name in _SCREEN_CONDITIONS)
UNKNOWN_BP = 60  # moviments de potència variable (Low Kick, Gyro Ball...)
MOVES_SINCE_19_12 = ("lastrespects", "knockoff", "bodypress", "foulplay", "weatherball")
# Habilitats que doblen la velocitat amb un temps (noms de poke-env.Weather).
SPEED_WEATHER = {"chlorophyll": {"SUNNYDAY", "DESOLATELAND"}, "swiftswim": {"RAINDANCE", "PRIMORDIALSEA"},
                 "sandrush": {"SANDSTORM"}, "slushrush": {"SNOWSCAPE", "SNOW", "HAIL"}}
HYPOTHETICAL_STAB_BP = 90

TYPE_ITEMS = {
    "blackbelt": "Fighting", "blackglasses": "Dark", "charcoal": "Fire", "dragonfang": "Dragon",
    "fairyfeather": "Fairy", "hardstone": "Rock", "magnet": "Electric", "metalcoat": "Steel",
    "miracleseed": "Grass", "mysticwater": "Water", "nevermeltice": "Ice", "poisonbarb": "Poison",
    "sharpbeak": "Flying", "silkscarf": "Normal", "silverpowder": "Bug", "softsand": "Ground",
    "spelltag": "Ghost", "twistedspoon": "Psychic",
}
IMMUNITY_ABILITIES = {
    "levitate": "Ground", "eelevate": "Ground", "eartheater": "Ground", "flashfire": "Fire",
    "waterabsorb": "Water", "stormdrain": "Water", "dryskin": "Water", "voltabsorb": "Electric",
    "lightningrod": "Electric", "motordrive": "Electric", "sapsipper": "Grass",
}
ATE_ABILITIES = {"pixilate": "Fairy", "aerilate": "Flying", "refrigerate": "Ice", "galvanize": "Electric",
                 "dragonize": "Dragon"}
# Habilitats que potencien l'atac d'un tipus (showdown/data/abilities.ts, mod champions).
TYPE_BOOST_ABILITIES = {"transistor": ("Electric", 5325 / 4096), "dragonsmaw": ("Dragon", 1.5),
                        "firemane": ("Fire", 1.5)}
# Ignoren les habilitats del defensor (immunitats, Multiscale...).
MOLD_BREAKERS = ("moldbreaker", "teravolt", "turboblaze")
POISONED = (Status.PSN, Status.TOX)

# Habilitats i objectes afegits el 20-12-2026 (l'estimador del 18-12, classic, no els té).
# Multiplicadors de showdown/data/abilities.ts i items.ts; el mod champions no els canvia.
# ABILITIES_20_12 = False els treu (aprenentatge/validar_dany.py el fa servir per comparar).
ABILITIES_20_12 = True
# Ofensives segons una marca del moviment (flags de showdown/data/moves.ts).
FLAG_BOOST_ABILITIES = {"toughclaws": ("contact", 5325 / 4096), "ironfist": ("punch", 4915 / 4096),
                        "strongjaw": ("bite", 1.5), "sharpness": ("slicing", 1.5),
                        "megalauncher": ("pulse", 1.5), "punkrock": ("sound", 5325 / 4096)}
TYPE_BOOST_ABILITIES_20_12 = {"steelworker": ("Steel", 1.5), "rockypayload": ("Rock", 1.5),
                              "waterbubble": ("Water", 2.0)}
# Defensives: tipus (o marca) del moviment que redueixen a la meitat.
HALVING_ABILITIES = {"thickfat": ("Fire", "Ice"), "heatproof": ("Fire",), "waterbubble": ("Fire",),
                     "purifyingsalt": ("Ghost",)}
HALVING_FLAG_ABILITIES = {"fluffy": "contact", "auraguard": "contact", "punkrock": "sound"}
# Efectes afegits el 23-12-2026 per a l'informe de partida (notes/2026-12-23_informe_jugades.txt):
# potència variable, camps, defensa pel temps, moviments que fan servir una altra estadística o
# ignoren millores, dany fix, cops crítics i més habilitats. Comprovats amb el motor real de
# Showdown (aprenentatge/validar_simulador.py). EFFECTS_23_12 = False els treu, i l'estimador del
# 18-12 (classic) no els té mai.
EFFECTS_23_12 = True
PINCH_ABILITIES = {"blaze": "Fire", "torrent": "Water", "overgrow": "Grass", "swarm": "Bug"}
TERRAIN_BOOST = {"electricterrain": "Electric", "grassyterrain": "Grass", "psychicterrain": "Psychic"}
TERRAIN_TYPES = {**TERRAIN_BOOST, "mistyterrain": "Fairy"}
RAGING_BULL_TYPES = {"Combat": "Fighting", "Blaze": "Fire", "Aqua": "Water"}      # formes de Tauros-Paldea
NOT_ATE_MOVES = ("weatherball", "terrainpulse")            # Pixilate i similars no en canvien el tipus
FLAG_IMMUNITIES = {"bulletproof": "bullet", "soundproof": "sound"}
CRIT_MULT = 1.5
# Potència de Fling segons l'objecte que es llança (la resta, 10; les megapedres no es poden llançar).
FLING_POWER = {"ironball": 130, "hardstone": 100, "dragonfang": 70, "poisonbarb": 70, "leek": 60,
               "damprock": 60, "heatrock": 60, "rockyhelmet": 60, "terrainextender": 60, "sharpbeak": 50,
               "icyrock": 40, **dict.fromkeys((
                   "ejectbutton", "spelltag", "adrenalineorb", "bindingband", "blackbelt", "blackglasses",
                   "charcoal", "flameorb", "kingsrock", "lifeorb", "lightball", "lightclay", "magnet",
                   "metalcoat", "metronome", "miracleseed", "mirrorherb", "mysticwater", "nevermeltice",
                   "scopelens", "shellbell", "toxicorb", "twistedspoon"), 30)}
HALF_HP_MOVES = ("superfang", "naturesmadness", "ruination")
OHKO_MOVES = ("fissure", "guillotine", "horndrill", "sheercold")
RETURN_MOVES = {"counter": ("Physical", 2.0), "mirrorcoat": ("Special", 2.0),
                "metalburst": (None, 1.5), "comeuppance": (None, 1.5)}
RESIST_BERRIES = {
    "occaberry": "Fire", "passhoberry": "Water", "wacanberry": "Electric", "rindoberry": "Grass",
    "yacheberry": "Ice", "chopleberry": "Fighting", "kebiaberry": "Poison", "shucaberry": "Ground",
    "cobaberry": "Flying", "payapaberry": "Psychic", "tangaberry": "Bug", "chartiberry": "Rock",
    "kasibberry": "Ghost", "habanberry": "Dragon", "colburberry": "Dark", "babiriberry": "Steel",
    "roseliberry": "Fairy", "chilanberry": "Normal",
}


def resist_berry(item: str | None, move_type: str, eff: float) -> bool:
    """La baia redueix a la meitat aquest cop (supereficaç del seu tipus; Chilan, qualsevol
    atac Normal)."""
    berry_type = RESIST_BERRIES.get(item or "")
    return berry_type == move_type and (eff > 1 or berry_type == "Normal")


def is_mega(species: str) -> bool:
    """Forma mega ("Gengar-Mega", "gengarmega", "Charizard-Mega-Y"...)."""
    sid = dex.to_id(species)
    return sid not in ("meganium", "yanmega") and bool(re.search(r"mega[xyz]?$", sid))


def boost_mult(stage: int) -> float:
    return (2 + stage) / 2 if stage >= 0 else 2 / (2 - stage)


@dataclass
class View:
    """El que l'agent sap (o suposa) d'un Pokémon en un moment del combat."""

    species: str
    types: list[str]
    stats: dict[str, int]
    hp_frac: float
    boosts: dict[str, int] = field(default_factory=dict)
    status: Status | None = None
    item: str | None = None
    ability: str | None = None
    possible_abilities: list[str] = field(default_factory=list)
    moves: list[str] = field(default_factory=list)
    is_opponent: bool = False
    ability_weights: dict[str, float] | None = None   # taula d'ús del rival (agent/rival.py)
    screens: frozenset = frozenset()   # pantalles del seu costat: reflect, lightscreen, auroraveil
    # Correcció apresa durant el combat (agent/inferencia.py): (físic, especial). off_mult
    # multiplica el dany que fa; def_mult, el que rep. 1 si no se n'ha vist cap cop.
    off_mult: tuple = (1.0, 1.0)
    def_mult: tuple = (1.0, 1.0)
    fainted_allies: int = 0            # companys debilitats (Last Respects)
    item_lost: bool = False            # ja no porta objecte (Knock Off no fa més mal)
    tailwind: bool = False             # Tailwind al seu costat (velocitat ×2)
    # Slow Start actiu (Regigigas): Atac i Velocitat ×0,5 els 5 primers torns al camp.
    slow_start: bool = False
    # Del 23-12-2026: camp (electricterrain...), efectes temporals del Pokémon (charge, glaiverush,
    # flashfire...) i cops que ha rebut (Rage Fist).
    terrain: str = ""
    volatiles: frozenset = frozenset()
    hits_taken: int = 0
    # Del 23-12-2026, del perfil de l'espècie (agent/perfil.py): multiplicador propi de Body Press i
    # Foul Play, i velocitats possibles amb la probabilitat de cadascuna (None: només stats["spe"]).
    move_mult: dict = field(default_factory=dict)
    speeds: tuple | None = None
    # L'estimador tal com era el 18-12-2026 (per a l'agent de referència del banc de proves):
    # sense els moviments especials, Tailwind ni les habilitats de velocitat amb el temps.
    classic: bool = False

    @property
    def max_hp(self) -> int:
        return self.stats["hp"]

    def has_ability(self, ability_id: str) -> bool:
        """Segur que la té: s'ha revelat o és l'única possible."""
        if self.ability:
            return self.ability == ability_id
        return self.possible_abilities == [ability_id]

    def chance(self, ability_id: str, ruled_out: tuple[str, ...] = ()) -> float:
        """Probabilitat que tingui l'habilitat: 1 o 0 si se sap; si no, la de la taula d'ús
        (ability_weights) o, si no n'hi ha, uniforme entre les possibles (traient les que ja
        s'han descartat, p. ex. Immunity si està enverinat)."""
        if self.ability:
            return float(self.ability == ability_id)
        candidates = [a for a in self.possible_abilities if a not in ruled_out]
        if self.ability_weights:
            total = sum(self.ability_weights.get(a, 0.0) for a in candidates)
            if total > 0:
                return self.ability_weights.get(ability_id, 0.0) / total if ability_id in candidates else 0.0
        return candidates.count(ability_id) / len(candidates) if candidates else 0.0

    def likely(self, ability_id: str) -> bool:
        """La té segur o, si és del rival i no se sap, és la més probable (≥ 50%)."""
        return self.chance(ability_id) >= 0.5

    @property
    def grounded(self) -> bool:
        """Toca a terra: li afecten els camps, les trampes d'entrada i els atacs de Terra."""
        if self.item == "ironball" or "smackdown" in self.volatiles or "ingrain" in self.volatiles:
            return True
        return not ("Flying" in self.types or self.item == "airballoon" or "magnetrise" in self.volatiles
                    or self.likely("levitate") or self.likely("eelevate"))

    def speed(self, weather: dict | None = None) -> float:
        """Velocitat efectiva: millores, Choice Scarf, paràlisi, Tailwind i les habilitats que
        la doblen amb el temps (Chlorophyll, Swift Swim, Sand Rush, Slush Rush). Trick Room no
        hi entra: inverteix l'ordre, no la velocitat."""
        spe = self.stats["spe"] * boost_mult(self.boosts.get("spe", 0))
        if self.item == "choicescarf":
            spe *= 1.5
        if self.status == Status.PAR:
            spe *= 0.5
        if self.classic:
            return spe
        if self.slow_start:
            spe *= 0.5
        if weather:
            names = {getattr(w, "name", str(w)).upper() for w in weather}
            for ability, kinds in SPEED_WEATHER.items():
                if names & kinds and self.likely(ability):
                    spe *= 2
                    break
        if self.tailwind:
            spe *= 2
        if EFFECTS_23_12:
            if self.item == "ironball":
                spe *= 0.5
            if self.item_lost and self.likely("unburden") and "unburden" in self.volatiles:
                spe *= 2
            if self.terrain == "electricterrain" and self.likely("surgesurfer"):
                spe *= 2
            if self.status not in (None, Status.FNT) and self.likely("quickfeet"):
                spe *= 3.0 if self.status == Status.PAR else 1.5     # la paràlisi no l'alenteix
        return spe

    def speed_options(self, weather: dict | None = None) -> tuple:
        """(velocitats efectives possibles, probabilitat de cadascuna); una de sola si se sap."""
        now = self.speed(weather)
        if self.speeds is None:
            return [now], [1.0]
        s = self.speeds                       # la Choice Scarf ja hi és: del que se'n sap, la resta
        return s.values * (now / self.stats["spe"] / (1.5 if self.item == "choicescarf" else 1.0)), s.weights


def _species_entry(mon: Pokemon, form: str | None = None) -> dict:
    """Entrada del dex de Champions per a la forma actual (form) o, si no n'hi ha, l'espècie."""
    return (form and dex.species(form)) or dex.species(mon.species) or dex.species(mon.base_species) or {
        "types": [t.name.title() for t in mon.types if t is not None],
        "baseStats": mon.base_stats,
        "abilities": [],
    }


def _ability(mon: Pokemon, entry: dict, form: str | None = None) -> str | None:
    """Habilitat coneguda, corregida amb el dex de Champions.

    Quan un Pokémon megaevoluciona, poke-env li posa l'habilitat de la mega segons les seves
    dades, que a Champions poden ser altres (Heatran-Mega: Water Compaction, no Flash Fire;
    Garchomp-Mega-Z: Levitate), o li deixa la que tenia abans (Tatsugiri-Mega). Si la forma
    ha canviat o l'habilitat ve d'un canvi de forma i no és al dex de Champions, es corregeix.
    """
    ability = mon.ability
    allowed = [dex.to_id(a) for a in entry.get("abilities", [])]
    forced = getattr(mon, "forme_change_ability", None)
    changed_form = form is not None and form != mon.species
    if ability and allowed and ability not in allowed and (changed_form or ability == forced):
        ability = allowed[0] if len(allowed) == 1 else None
    return ability


def _known(value: str | None) -> str | None:
    return None if value in (None, "", "unknown_item") else value


def slow_start_active(mon: Pokemon, ability: str | None, possible: list[str] | None = None) -> bool:
    """Slow Start a la meitat de l'Atac i la Velocitat: al camp, fins que Showdown diu que s'acaba
    (|-end|...|Slow Start); al banc i a la vista prèvia es compta com a actiu, perquè torna a
    començar cada vegada que entra (showdown/data/abilities.ts)."""
    if not (ability == "slowstart" or (ability is None and possible == ["slowstart"])):
        return False
    return Effect.SLOW_START in mon.effects if mon.active else True


def at_preview(v: View | None) -> View | None:
    """A la vista prèvia encara no ha entrat cap Pokémon, i Slow Start hi és sempre (poke-env ja
    marca com a actiu el primer de l'equip abans que entri, i slow_start_active no ho veuria)."""
    if v is not None and not v.classic and (v.ability == "slowstart" or (
            v.ability is None and v.possible_abilities == ["slowstart"])):
        v.slow_start = True
    return v


def view_own(mon: Pokemon) -> View:
    # Dels propis, poke-env ja actualitza l'espècie amb els detalls de cada |request|.
    entry = _species_entry(mon)
    stats = {k: v for k, v in (mon.stats or {}).items() if v}
    stats["hp"] = mon.max_hp or dex.stat_value(entry["baseStats"]["hp"], 0, "hp")
    for stat in ("atk", "def", "spa", "spd", "spe"):
        stats.setdefault(stat, dex.stat_value(entry["baseStats"][stat], 0, stat))
    return View(
        species=mon.species,
        types=entry["types"],
        stats=stats,
        hp_frac=mon.current_hp_fraction,
        boosts=dict(mon.boosts),
        status=mon.status,
        item=_known(mon.item),
        item_lost=mon.item == "",
        ability=_ability(mon, entry),
        moves=list(mon.moves),
        slow_start=slow_start_active(mon, _ability(mon, entry)),
    )


def view_own_mega(mon: Pokemon) -> View | None:
    """El Pokémon propi tal com serà quan megaevolucioni, si porta la seva megapedra.

    Les estadístiques exactes són les de la forma base: a la mega, cada estadística (menys
    els PS) puja el mateix que la base de l'espècie (fórmula de Champions: base + punts + 20;
    s'ignora l'efecte de la naturalesa sobre la diferència)."""
    form = dex.mega_species(mon.species, _known(mon.item))
    entry = dex.species(form) if form else None
    if not entry:
        return None
    base = _species_entry(mon)["baseStats"]
    v = view_own(mon)
    for s in ("atk", "def", "spa", "spd", "spe"):
        v.stats[s] += entry["baseStats"][s] - base[s]
    v.species, v.types = entry["name"], entry["types"]
    v.ability = dex.to_id(entry["abilities"][0]) if entry.get("abilities") else v.ability
    v.slow_start = v.slow_start and v.ability == "slowstart"
    return v


def view_opponent(mon: Pokemon, form: str | None = None) -> View:
    entry = _species_entry(mon, form)
    base = entry["baseStats"]
    stats = {s: dex.stat_value(base[s], SP_ASSUMED[s], s) for s in SP_ASSUMED}
    stats["spe"] = int(stats["spe"] * SPEED_NATURE_ASSUMED)
    return View(
        species=form or mon.species,
        types=entry["types"],
        stats=stats,
        hp_frac=mon.current_hp_fraction,
        boosts=dict(mon.boosts),
        status=mon.status,
        item=_known(mon.item),
        item_lost=mon.item == "",
        ability=_ability(mon, entry, form),
        possible_abilities=[dex.to_id(a) for a in entry.get("abilities", [])],
        moves=list(mon.moves),
        is_opponent=True,
        ability_weights=rival.ability_weights(form or mon.species),
        slow_start=slow_start_active(mon, _ability(mon, entry, form),
                                     [dex.to_id(a) for a in entry.get("abilities", [])]),
    )


def _power(att: View, dfn: View, move_id: str, bp: float, weather: dict, ctx: dict) -> float:
    """Potència dels moviments en què depèn de la situació (showdown/data/moves.ts)."""
    statused = dfn.status not in (None, Status.FNT) or dfn.has_ability("comatose")
    if move_id in ("lowkick", "grassknot"):
        kg = dex.weight(dfn.species) * (0.5 if dfn.likely("lightmetal") else 2 if dfn.likely("heavymetal") else 1)
        return next((p for limit, p in ((200, 120), (100, 100), (50, 80), (25, 60), (10, 40)) if kg >= limit), 20)
    if move_id in ("heavyslam", "heatcrash"):
        ratio = dex.weight(att.species) / max(dex.weight(dfn.species), 0.1)
        return next((p for limit, p in ((5, 120), (4, 100), (3, 80), (2, 60)) if ratio >= limit), 40)
    if move_id == "gyroball":
        return min(150, math.floor(25 * dfn.speed(weather) / max(att.speed(weather), 1)) + 1)
    if move_id == "electroball":
        return (40, 60, 80, 120, 150)[min(4, int(att.speed(weather) / max(dfn.speed(weather), 1)))]
    if move_id in ("storedpower", "powertrip"):
        return 20 + 20 * sum(n for n in att.boosts.values() if n > 0)
    if move_id in ("flail", "reversal"):
        r = max(1, math.floor(att.hp_frac * 48))
        return next((p for limit, p in ((2, 200), (5, 150), (10, 100), (17, 80), (33, 40)) if r < limit), 20)
    if move_id in ("eruption", "waterspout", "dragonenergy"):
        return max(1, 150 * att.hp_frac)
    if move_id in ("hardpress", "crushgrip", "wringout"):
        return max(1, (100 if move_id == "hardpress" else 120) * dfn.hp_frac)
    if move_id == "ragefist":
        return min(350, 50 + 50 * att.hits_taken)
    if move_id in ("hex", "infernalparade") and statused:
        return bp * 2
    if move_id in ("venoshock", "barbbarrage") and dfn.status in POISONED:
        return bp * 2
    if move_id == "acrobatics" and (att.item_lost or (att.item is None and not att.is_opponent)):
        return bp * 2
    if move_id == "brine" and dfn.hp_frac <= 0.5:
        return bp * 2
    if move_id in ("avalanche", "revenge") and ctx.get("rebut"):
        return bp * 2
    if move_id == "payback" and ctx.get("mogut"):
        return bp * 2
    if move_id in ("boltbeak", "fishiousrend") and not ctx.get("mogut"):
        return bp * 2
    if move_id == "ficklebeam":
        return bp * 1.3                              # un 30% de les vegades, el doble
    if move_id in ("solarbeam", "solarblade") and weather and not att.has_ability("megasol") \
            and not {getattr(w, "name", "") for w in weather} & {"SUNNYDAY", "DESOLATELAND"}:
        return bp * 0.5
    if move_id == "terrainpulse" and att.terrain and att.grounded:
        return bp * 2
    if move_id == "expandingforce" and att.terrain == "psychicterrain" and att.grounded:
        return bp * 1.5
    if move_id == "psyblade" and att.terrain == "electricterrain":
        return bp * 1.5
    if move_id == "mistyexplosion" and att.terrain == "mistyterrain" and att.grounded:
        return bp * 1.5
    if move_id == "risingvoltage" and dfn.terrain == "electricterrain" and dfn.grounded:
        return bp * 2
    return bp


def move_type_of(att: View, mv: dict, move_id: str, weather: dict | None = None) -> str:
    """Tipus amb què surt un moviment: hi compten el temps (Weather Ball), el camp (Terrain Pulse), la
    forma (Raging Bull) i l'habilitat (Pixilate, Liquid Voice...)."""
    move_type = mv["type"]
    if move_id == "weatherball":
        return _weather_ball(att, weather or {}, move_type, 0)[0]
    if move_id == "terrainpulse":
        return TERRAIN_TYPES.get(att.terrain, move_type) if att.grounded else move_type
    if move_id == "ragingbull":
        move_type = RAGING_BULL_TYPES.get(att.species.rsplit("-", 1)[-1], move_type)
    if "sound" in (mv.get("flags") or []) and att.likely("liquidvoice"):
        return "Water"
    if move_type == "Normal":
        for ability, new_type in ATE_ABILITIES.items():
            if att.has_ability(ability):
                return new_type
    return move_type


def _effectiveness(att: View, dfn: View, move_type: str, move_id: str | None) -> float:
    """Eficàcia del tipus, amb els moviments i habilitats que se la salten."""
    types = dfn.types
    if move_type == "Ground" and dfn.grounded:       # Smack Down, Iron Ball: Terra toca els Volador
        types = [t for t in types if t != "Flying"]
    if move_type in ("Normal", "Fighting") and (att.likely("scrappy") or att.likely("mindseye")):
        types = [t for t in types if t != "Ghost"]
    eff = dex.type_effectiveness(move_type, types)
    if move_id == "freezedry" and "Water" in types:  # molt eficaç contra Aigua, encara que sigui Gel
        eff *= 4
    if move_id == "flyingpress":
        eff *= dex.type_effectiveness("Flying", types)
    return eff


def fixed_damage(att: View, dfn: View, move_id: str, ctx: dict) -> float | None:
    """Dany dels moviments que no fan servir la fórmula, com a fracció dels PS màxims del
    defensor (None si el moviment la fa servir). No compta les immunitats de tipus."""
    if move_id in ("seismictoss", "nightshade"):
        return 50 / dfn.max_hp                       # el nivell: a Champions, sempre 50
    if move_id in HALF_HP_MOVES:
        return dfn.hp_frac / 2
    if move_id in OHKO_MOVES:
        return 0.0 if dfn.likely("sturdy") or (move_id == "sheercold" and "Ice" in dfn.types) else 1.0
    if move_id == "endeavor":
        return max(0.0, dfn.hp_frac - att.hp_frac * att.max_hp / dfn.max_hp)
    if move_id == "finalgambit":
        return att.hp_frac * att.max_hp / dfn.max_hp
    if move_id in RETURN_MOVES:                      # torna el dany rebut aquest torn
        category, factor = RETURN_MOVES[move_id]
        dealt, how = ctx.get("dany_rebut", (0.0, None))
        return factor * dealt * att.max_hp / dfn.max_hp if dealt and category in (None, how) else 0.0
    return None


def _damage(att: View, dfn: View, move_type: str, bp: float, physical: bool,
            weather: dict | None, hits: float = 1, move_id: str | None = None,
            crit: bool = False, ctx: dict | None = None) -> float:
    """Dany esperat com a fracció dels PS màxims del defensor.

    Les habilitats que no se saben del rival es ponderen amb View.chance (supòsit uniforme):
    el resultat és una esperança, no el pitjor cas.
    crit i ctx (el que ha passat aquest torn: rebut, mogut, dany_rebut) només amb EFFECTS_23_12.
    """
    breaks = any(att.has_ability(a) for a in MOLD_BREAKERS)
    new = ABILITIES_20_12 and not att.classic      # habilitats i objectes del 20-12-2026
    fx = EFFECTS_23_12 and not att.classic         # efectes del 23-12-2026
    mv = (dex.move(move_id) or {}) if move_id else {}
    flags = (mv.get("flags") or []) if new else []
    if fx:
        breaks = breaks or bool(mv.get("ignoreAbility"))
        bp = _power(att, dfn, move_id, bp, weather or {}, ctx or {}) if move_id else bp
        if "sound" in flags and att.likely("liquidvoice"):
            move_type = "Water"
        if not breaks and any(flag in flags and dfn.likely(a) for a, flag in FLAG_IMMUNITIES.items()):
            return 0.0
    if new and bp <= 60:           # Technician (abans dels altres canvis de potència)
        bp *= 1 + 0.5 * att.chance("technician")
    if move_type == "Normal" and not (fx and move_id in NOT_ATE_MOVES):
        for ability, new_type in ATE_ABILITIES.items():
            if att.has_ability(ability):
                move_type, bp = new_type, bp * 1.2
    if move_type == "Ground" and dfn.item == "airballoon":
        return 0.0
    not_immune = 1.0
    if not breaks:
        for ability, immune_type in IMMUNITY_ABILITIES.items():
            if move_type == immune_type:
                not_immune -= dfn.chance(ability)
    eff = _effectiveness(att, dfn, move_type, move_id) if fx else dex.type_effectiveness(move_type, dfn.types)
    if eff == 0 or not_immune <= 1e-9:
        return 0.0

    if att.classic and move_id in MOVES_SINCE_19_12:
        move_id = None
    statused = att.status not in (None, Status.FNT)
    if move_id == "facade" and statused and att.status != Status.SLP:
        bp *= 2
    if physical and att.status in POISONED:
        # Toxic Boost a Champions: ×2 (data/mods/champions/abilities.ts). Enverinat, no pot ser Immunity.
        bp *= 1 + att.chance("toxicboost", ruled_out=("immunity",))

    # Moviments amb potència o estadística especials (showdown/data/moves.ts).
    if move_id == "lastrespects":
        bp = 50 + 50 * min(att.fainted_allies, 5)
    elif move_id == "knockoff" and not dfn.item_lost and not is_mega(dfn.species) \
            and not (dfn.item and dex.mega_species(dfn.species, dfn.item)):
        bp *= 1.5                      # ×1,5 si l'objecte es pot treure (les megapedres no)
    a_stat, d_stat = ("atk", "def") if physical else ("spa", "spd")
    owner = att                        # de qui és l'estadística d'atac
    if move_id == "bodypress":         # fa servir la Defensa de qui ataca
        a_stat = "def"
    elif move_id == "foulplay":        # fa servir l'Atac del defensor
        owner, a_stat = dfn, "atk"
    a_stage, d_stage = owner.boosts.get(a_stat, 0), dfn.boosts.get(d_stat, 0)
    if fx:
        if mv.get("defenseStat"):      # Psyshock: atac especial contra la Defensa
            d_stat = mv["defenseStat"]
            d_stage = dfn.boosts.get(d_stat, 0)
        if mv.get("ignoreDefensive") or att.likely("unaware"):
            d_stage = 0                # Sacred Sword, Darkest Lariat; Unaware
        if dfn.likely("unaware") and not breaks:
            a_stage = 0
        if crit:                       # un crític ignora el que perjudica qui ataca
            a_stage, d_stage = max(0, a_stage), min(0, d_stage)
    attack = owner.stats[a_stat] * boost_mult(a_stage)
    if physical and att.slow_start and not att.classic and move_id != "bodypress":
        attack *= 0.5                  # Slow Start: modifica l'Atac (Body Press fa servir la Defensa)
    defense = dfn.stats[d_stat] * boost_mult(d_stage)
    # Objectes que Reg M-D torna a permetre: multipliquen l'estadística per 1,5
    # (showdown/data/items.ts, el mod champions no els modifica).
    if (att.item == "choiceband" and physical) or (att.item == "choicespecs" and not physical):
        attack *= 1.5
    if dfn.item == "assaultvest" and not physical:
        defense *= 1.5
    for ability, (boost_type, factor) in TYPE_BOOST_ABILITIES.items():
        if move_type == boost_type and att.has_ability(ability):
            attack *= factor
    weather = weather or {}
    sunny = (Weather.SUNNYDAY in weather or Weather.DESOLATELAND in weather
             or att.has_ability("megasol"))  # Mega Sol: els seus atacs es fan com amb sol
    if new:
        if physical and move_id not in ("bodypress", "foulplay"):   # Huge Power, Pure Power: Atac ×2
            attack *= 1 + att.chance("hugepower") + att.chance("purepower")
        if not physical and sunny:                    # Solar Power: At. Esp. ×1,5 amb sol
            attack *= 1 + 0.5 * att.chance("solarpower")
        for ability, (boost_type, factor) in TYPE_BOOST_ABILITIES_20_12.items():
            if move_type == boost_type:
                attack *= 1 + (factor - 1) * att.chance(ability)
        if physical and not breaks:                   # Fur Coat: Defensa ×2
            defense *= 1 + dfn.chance("furcoat")
    if fx:
        for ability, boost_type in PINCH_ABILITIES.items():    # Blaze, Torrent...: amb 1/3 dels PS o menys
            if move_type == boost_type and att.hp_frac <= 1 / 3:
                attack *= 1 + 0.5 * att.chance(ability)
        if att.item == "lightball" and att.species.startswith("Pikachu"):
            attack *= 2
        if move_type == "Fire" and "flashfire" in att.volatiles:
            attack *= 1.5
        if physical:
            attack *= 1 + 0.5 * att.chance("hustle")
        if Weather.SANDSTORM in weather and d_stat == "spd" and "Rock" in dfn.types:
            defense *= 1.5
        if Weather.SNOWSCAPE in weather and d_stat == "def" and "Ice" in dfn.types:
            defense *= 1.5
        if d_stat == "def" and dfn.status not in (None, Status.FNT) and not breaks:
            defense *= 1 + 0.5 * dfn.chance("marvelscale")
        # Canvis de potència: camps, Charge, Sheer Force, Reckless, Analytic, Normal Gem...
        if att.grounded and TERRAIN_BOOST.get(att.terrain) == move_type:
            bp *= 5325 / 4096
        if dfn.grounded and ((dfn.terrain == "mistyterrain" and move_type == "Dragon")
                             or (dfn.terrain == "grassyterrain" and move_id in ("earthquake", "bulldoze"))):
            bp *= 0.5
        if move_type == "Electric" and "charge" in att.volatiles:
            bp *= 2
        if mv.get("sheerForce"):
            bp *= 1 + (5325 / 4096 - 1) * att.chance("sheerforce")
        if mv.get("recoil") or mv.get("crash"):
            bp *= 1 + 0.2 * att.chance("reckless")
        if (ctx or {}).get("mogut"):
            bp *= 1 + (5325 / 4096 - 1) * att.chance("analytic")
        if move_type == "Normal" and att.item == "normalgem":
            bp *= 5325 / 4096
        if move_type == "Steel":
            bp *= 1 + 0.5 * att.chance("steelyspirit")
        if move_type == "Fire" and not breaks:
            bp *= 1 + 0.25 * dfn.chance("dryskin")
        if not physical and att.status == Status.BRN:
            bp *= 1 + 0.5 * att.chance("flareboost")
    damage = math.floor(math.floor(22 * bp * attack / defense) / 50) + 2

    mods = RANDOM_ROLL_MEAN * eff * hits * not_immune
    if fx:
        damage -= 0.5 / RANDOM_ROLL_MEAN              # el motor arrodoneix avall després de la variació
        if crit:
            mods *= CRIT_MULT * (1 + 0.5 * att.chance("sniper"))
        if "glaiverush" in dfn.volatiles:            # després de Glaive Rush, rep el doble
            mods *= 2
        if move_id in ("collisioncourse", "electrodrift") and eff > 1:
            mods *= 5461 / 4096
    if move_type in att.types:
        mods *= 2.0 if att.has_ability("adaptability") else 1.5
    elif new:                                         # Protean, Libero: STAB amb tots els moviments
        mods *= 1 + 0.5 * min(1.0, att.chance("protean") + att.chance("libero"))
    if new:
        for ability, (flag, factor) in FLAG_BOOST_ABILITIES.items():
            if flag in flags:
                mods *= 1 + (factor - 1) * att.chance(ability)
        if hits == 1:                                 # Parental Bond: un segon cop al 25%
            mods *= 1 + 0.25 * att.chance("parentalbond")
        if att.fainted_allies:                        # Supreme Overlord: +10% per company caigut
            mods *= 1 + 0.1 * min(att.fainted_allies, 5) * att.chance("supremeoverlord")
        if Weather.SANDSTORM in weather and move_type in ("Rock", "Ground", "Steel"):
            mods *= 1 + (5325 / 4096 - 1) * att.chance("sandforce")
        if move_type == "Fairy":                      # Fairy Aura (de qualsevol dels dos)
            aura = 1 - (1 - att.chance("fairyaura")) * (1 - dfn.chance("fairyaura"))
            mods *= 1 + (5448 / 4096 - 1) * aura
        if eff < 1:                                   # Tinted Lens: els no gaire eficaços ×2
            mods *= 1 + att.chance("tintedlens")
        if not breaks:
            for ability, types in HALVING_ABILITIES.items():
                if move_type in types:
                    mods *= 1 - 0.5 * dfn.chance(ability)
            for ability, flag in HALVING_FLAG_ABILITIES.items():
                if flag in flags:
                    mods *= 1 - 0.5 * dfn.chance(ability)
            if move_type == "Fire":                   # Fluffy: el foc li fa el doble
                mods *= 1 + dfn.chance("fluffy")
            if not physical:
                mods *= 1 - 0.5 * dfn.chance("icescales")
            if eff > 1:                               # Filter, Solid Rock: supereficaços ×0,75
                mods *= 1 - 0.25 * (dfn.chance("filter") + dfn.chance("solidrock"))
        if eff > 1:
            mods *= 1 - 0.25 * dfn.chance("prismarmor")   # Prism Armor no es pot ignorar
        if not dfn.item_lost and resist_berry(dfn.item, move_type, eff):
            mods *= 0.5
    if physical and statused:
        # Guts: ×1,5 i la cremada no redueix el dany; sense Guts, la cremada el redueix a la
        # meitat (Facade no). Amb l'habilitat desconeguda, esperança entre les dues opcions.
        burn = 0.5 if att.status == Status.BRN and move_id != "facade" else 1.0
        p_guts = att.chance("guts")
        mods *= p_guts * 1.5 + (1 - p_guts) * burn
    if sunny:
        mods *= {"Fire": 1.5, "Water": 0.5}.get(move_type, 1.0)
    elif Weather.RAINDANCE in weather or Weather.PRIMORDIALSEA in weather:
        mods *= {"Water": 1.5, "Fire": 0.5}.get(move_type, 1.0)
    if att.item == "lifeorb":
        mods *= 1.3
    if att.item and TYPE_ITEMS.get(att.item) == move_type:
        mods *= 1.2
    if att.item == "expertbelt" and eff > 1:
        mods *= 1.2
    if (att.item == "muscleband" and physical) or (att.item == "wiseglasses" and not physical):
        mods *= 1.1
    if not breaks and dfn.hp_frac >= 1.0:
        mods *= 1 - 0.5 * dfn.chance("multiscale")
    # Pantalles (Showdown, data/moves.ts): ×0,5 en individuals, tret de cops crítics, Infiltrator
    # i els moviments que les trenquen abans de fer mal.
    screen = "reflect" if physical else "lightscreen"
    if (screen in dfn.screens or "auroraveil" in dfn.screens) and move_id not in SCREEN_BREAKERS \
            and not (fx and crit):
        mods *= 1 - 0.5 * (1 - att.chance("infiltrator"))
    i = 0 if physical else 1
    mods *= att.move_mult.get(move_id, att.off_mult[i]) * dfn.def_mult[i]
    return damage * mods / dfn.max_hp


RISING_MOVES = ("tripleaxel", "triplekick")   # el segon cop té el doble de potència i el tercer, el triple


def hits_of(att: View, mv: dict, move_id: str) -> list[tuple[float, tuple]]:
    """Cops d'un moviment de diversos cops: (probabilitat, potència de cada cop respecte del primer).
    Triple Axel fa 20, 40 i 60 de potència; com a Population Bomb, cada cop pot fallar (amb Wide Lens
    o Compound Eyes, menys)."""
    if move_id in (*RISING_MOVES, "populationbomb"):
        if att.likely("skilllink"):
            hit = 1.0
        else:
            hit = min(1.0, 0.9 * (1.1 if att.item == "widelens" else 1.0)
                      * (1.3 if att.likely("compoundeyes") else 1.0))
        weights = (1,) * 10 if move_id == "populationbomb" else (1, 2, 3)
        n = len(weights)
        return [(hit ** (i - 1) * (1 - hit if i < n else 1.0), weights[:i]) for i in range(1, n + 1)]
    n = mv["multihit"] or 1
    if isinstance(n, list):
        if att.likely("skilllink"):
            return [(1.0, (1,) * n[1])]
        return [(0.35, (1,) * 2), (0.35, (1,) * 3), (0.15, (1,) * 4), (0.15, (1,) * 5)]
    return [(1.0, (1,) * n)]


def damage_fraction(att: View, dfn: View, move_id: str, weather: dict | None = None,
                    crit: bool = False, ctx: dict | None = None, one_hit: bool = False, hit: int = 1) -> float:
    """Dany esperat (sense precisió) com a fracció dels PS màxims del defensor.

    one_hit: un sol cop dels moviments de diversos cops, el número hit (hits_of diu quants en poden
    fer)."""
    mv = dex.move(move_id)
    if mv is None or mv["category"] == "Status":
        return 0.0
    move_id = dex.to_id(move_id)
    physical = mv["category"] == "Physical"
    move_type, bp = mv["type"], mv["basePower"] or UNKNOWN_BP
    if move_id == "weatherball" and not att.classic:
        move_type, bp = _weather_ball(att, weather or {}, move_type, bp)
    hits = mv["multihit"] or 1
    if isinstance(hits, list):
        hits = 3
    if EFFECTS_23_12 and not att.classic:
        fixed = fixed_damage(att, dfn, move_id, ctx or {})
        if fixed is not None:
            return fixed if _damage(att, dfn, move_type, 50, physical, weather) > 0 else 0.0
        if move_id in RISING_MOVES:                  # cada cop, a part: el +2 de la fórmula hi surt a tots
            if not one_hit:
                each = [damage_fraction(att, dfn, move_id, weather, crit, ctx, True, i) for i in (1, 2, 3)]
                return sum(p * sum(each[:len(w)]) for p, w in hits_of(att, mv, move_id))
            bp *= hit
        hits = 1 if one_hit else sum(p * sum(w) for p, w in hits_of(att, mv, move_id))
        if move_id in ("terrainpulse", "ragingbull"):
            move_type = move_type_of(att, mv, move_id, weather)
        if move_id == "fling":
            bp = FLING_POWER.get(att.item, 10)
        if mv.get("willCrit") and not dfn.likely("shellarmor") and not dfn.likely("battlearmor"):
            crit = True
        if move_id == "shellsidearm":                # físic o especial, el que faci més mal
            return max(_damage(att, dfn, move_type, bp, ph, weather, hits, move_id=move_id, crit=crit, ctx=ctx)
                       for ph in (True, False))
    return _damage(att, dfn, move_type, bp, physical, weather, hits, move_id=move_id, crit=crit, ctx=ctx)


def _weather_ball(att: View, weather: dict, move_type: str, bp: float) -> tuple[str, float]:
    """Weather Ball: tipus del temps i potència 100 (amb Mega Sol, com amb sol)."""
    if Weather.SUNNYDAY in weather or Weather.DESOLATELAND in weather or att.has_ability("megasol"):
        return "Fire", 100
    if Weather.RAINDANCE in weather or Weather.PRIMORDIALSEA in weather:
        return "Water", 100
    if Weather.SANDSTORM in weather:
        return "Rock", 100
    if Weather.SNOWSCAPE in weather or Weather.HAIL in weather:
        return "Ice", 100
    return move_type, bp


def best_damage(att: View, dfn: View, weather: dict | None = None) -> tuple[float, str]:
    """Millor dany esperat (amb precisió) d'att contra dfn i el moviment que el fa.

    Per al rival, als moviments revelats s'hi afegeix un moviment STAB hipotètic per
    cada tipus: no haver vist un moviment no vol dir que no el tingui.
    """
    best, best_move = 0.0, "cap"
    for move_id in att.moves:
        mv = dex.move(move_id)
        acc = mv["accuracy"] / 100 if mv else 1.0
        dmg = damage_fraction(att, dfn, move_id, weather) * acc
        if dmg > best:
            best, best_move = dmg, move_id
    if att.is_opponent:
        physical = att.stats["atk"] >= att.stats["spa"]
        for stab_type in att.types:
            dmg = _damage(att, dfn, stab_type, HYPOTHETICAL_STAB_BP, physical, weather)
            if dmg > best:
                best, best_move = dmg, f"STAB {stab_type} suposat"
    return best, best_move
