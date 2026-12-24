// Juga torns de dobles amb el motor REAL de Showdown, des d'una situació donada.
//
// L'agent de VGC (vgc/agent.py) hi prova les seves jugades contra les del rival: així les regles de
// dobles (cops a dos objectius, Protect, Fake Out, Follow Me, Tailwind, Trick Room, Commander...)
// són exactament les del joc, i no una versió reescrita a mà. El fa servir vgc/motor.py.
//
// Entrada (stdin): un cas per línia, en JSON (vgc/situacio.py en diu el format). Sortida: una línia
// JSON per cas. Les situacions en què acaba una jugada tenen el mateix format que les que llegeix el
// lector (vgc/situacio.py: foto). Un cas demana una d'aquestes coses:
//   - "parells": jugar el torn sencer amb cada parella de jugades (la de p1 i la de p2), un cop per
//     cada una de les "llavors". La 0 és el torn "esperat": tot el que depèn de l'atzar surt com és
//     més probable (dany mitjà, sense crítics, els efectes secundaris de més del 50%...). La resta,
//     atzar de veritat.
//   - "soles": totes les opcions legals de cada Pokémon del camp i què passa si la fa ell sol,
//     sense que ningú més es mogui. És el que mira la política (vgc/politica.py) per triar quines
//     jugades val la pena provar.
//   - "entrades": com queda tot si entren aquests Pokémon del banc ([els del lloc a i b de p1, ídem
//     de p2], null si en aquell lloc no hi entra ningú). Per triar qui surt quan un cau.
//   - "segueix": jugar el torn esperat amb cada parella i donar les opcions ("soles") del torn següent.
//     El procés es guarda on ha quedat cada combat, i amb "continua" s'hi juga el segon torn.
'use strict';
const path = require('path');
const readline = require('readline');
const SIM = path.join(__dirname, '..', 'showdown', 'dist', 'sim');
const {Battle, Pokemon, Side} = require(SIM);
const {BasicEffect} = require(path.join(SIM, 'dex-data'));
const {ModdedDex} = require(path.join(SIM, 'dex'));
const {RuleTable} = require(path.join(SIM, 'dex-formats'));
const {PRNG} = require(path.join(SIM, 'prng'));

const FORMAT = 'gen9championsdoublescustomgame';
const STATS = ['atk', 'def', 'spa', 'spd', 'spe', 'accuracy', 'evasion'];
const TERRENYS = new Set(['electricterrain', 'grassyterrain', 'mistyterrain', 'psychicterrain']);
// Els mateixos efectes que guarda el lector (lector.VOLATILS).
const VOLATILS = ['substitute', 'leechseed', 'confusion', 'taunt', 'encore', 'disable', 'partiallytrapped', 'yawn',
	'curse', 'saltcure', 'charge', 'flashfire', 'focusenergy', 'magnetrise', 'smackdown', 'healblock', 'throatchop',
	'noretreat', 'aquaring', 'ingrain', 'octolock', 'slowstart', 'syrupbomb', 'tarshot', 'protosynthesis',
	'quarkdrive', 'attract', 'torment', 'imprison', 'glaiverush', 'mustrecharge', 'unburden'];

// El motor escriu un registre de tot el que passa, que aquí no es llegeix: sense, un torn va un 30%
// més ràpid.
for (const f of ['add', 'addMove', 'attrLastMove', 'retargetLastMove', 'addSplit', 'sendUpdates', 'hint', 'debug']) {
	Battle.prototype[f] = function () {};
}

// --- Qui reacciona a cada cosa que passa ---------------------------------------------------------
// Cada vegada que passa alguna cosa (un cop, un canvi de vida, triar la velocitat...), Showdown
// pregunta a cada Pokémon, habilitat, objecte, estat i camp si hi té res a dir, i gairebé sempre és que
// no. Aquí es mira un sol cop per efecte i es desa; quan n'hi pot haver algun, es crida la funció de
// Showdown, amb el mateix ordre, i el resultat és el mateix.
const PREFIXOS = ['on', 'onAlly', 'onAny', 'onFoe', 'onSource'];
const [PROPI, COMPANY, QUALSEVOL, RIVAL, FONT] = [0, 1, 2, 3, 4];
const SENSE_PREFIX = new Set(['BeforeTurn', 'Update', 'Weather', 'WeatherChange', 'TerrainChange']);
const ESDEVENIMENTS = new Map();

class Esdeveniment {
	constructor(nom) {
		this.noms = PREFIXOS.map(p => p + nom);
		this.prefixos = !SENSE_PREFIX.has(nom);
		this.entrada = nom === 'SwitchIn';                 // habilitats i objectes hi reaccionen amb onStart
		this.per = {condicio: new Map(), habilitat: new Map(), objecte: new Map(), especie: new Map()};
	}
	// Un bit per cada prefix amb què hi reacciona l'efecte.
	mira(quin, clau, efecte) {
		let m = 0;
		for (const [i, nom] of this.noms.entries()) if (efecte[nom] !== undefined) m |= 1 << i;
		if (this.entrada && efecte.onStart) m |= 1 << PROPI;
		this.per[quin].set(clau, m);
		return m;
	}
	condicio(battle, id) {
		return this.per.condicio.get(id) ?? this.mira('condicio', id, battle.dex.conditions.getByID(id));
	}
	condicions(battle, llista) {
		let m = 0;
		for (const id in llista) m |= this.condicio(battle, id);
		return m;
	}
	pokemon(battle, p) {
		return this.condicio(battle, p.status) | this.condicions(battle, p.volatiles) |
			(this.per.habilitat.get(p.ability) ?? this.mira('habilitat', p.ability, p.getAbility())) |
			(this.per.objecte.get(p.item) ?? this.mira('objecte', p.item, p.getItem())) |
			(this.per.especie.get(p.baseSpecies) ?? this.mira('especie', p.baseSpecies, p.baseSpecies)) |
			this.condicions(battle, p.side.slotConditions[p.position]);
	}
	camp(battle) {
		const f = battle.field;
		return this.condicio(battle, f.weather) | this.condicio(battle, f.terrain) | this.condicions(battle, f.pseudoWeather);
	}
	format(battle) {
		return this.per.especie.get(battle.format) ?? this.mira('especie', battle.format, battle.format);
	}
}

// La mateixa cerca que Battle.findEventHandlers (showdown/sim/battle.ts), saltant-se els que no en tenen cap.
Battle.prototype.findEventHandlers = function (target, eventName, source) {
	const handlers = [];
	if (Array.isArray(target)) {
		for (const [i, pokemon] of target.entries()) {
			for (const handler of this.findEventHandlers(pokemon, eventName, source)) {
				handler.target = pokemon;
				handler.index = i;
				handlers.push(handler);
			}
		}
		return handlers;
	}
	let ev = ESDEVENIMENTS.get(eventName);
	if (!ev) ESDEVENIMENTS.set(eventName, ev = new Esdeveniment(eventName));
	const pokemon = (p, m, quin) => { if (m & (1 << quin)) handlers.push(...this.findPokemonEventHandlers(p, ev.noms[quin])); };
	const costat = (side, m, quin) => { if (m & (1 << quin)) handlers.push(...this.findSideEventHandlers(side, ev.noms[quin])); };
	const totElCostat = target instanceof Side;
	if (target instanceof Pokemon && (target.isActive || source?.isActive)) {
		pokemon(target, ev.pokemon(this, target), PROPI);
		if (ev.prefixos) {
			for (const side of [target.side, target.side.foe]) {
				for (const p of side.active) {
					if (!p || !p.hp) continue;
					const m = ev.pokemon(this, p);
					pokemon(p, m, side === target.side ? COMPANY : RIVAL);
					pokemon(p, m, QUALSEVOL);
				}
			}
		}
		target = target.side;
	}
	if (source && ev.prefixos) pokemon(source, ev.pokemon(this, source), FONT);
	if (target instanceof Side) {
		for (const side of this.sides) {
			const seu = side === target || side === target.allySide;
			if (totElCostat) {
				for (const p of side.active) {
					const m = ev.pokemon(this, p);
					if (seu) pokemon(p, m, PROPI);
					else if (ev.prefixos) pokemon(p, m, RIVAL);
					if (ev.prefixos) pokemon(p, m, QUALSEVOL);
				}
			}
			const m = ev.condicions(this, side.sideConditions);
			if (seu) costat(side, m, PROPI);
			else if (ev.prefixos) costat(side, m, RIVAL);
			if (ev.prefixos) costat(side, m, QUALSEVOL);
		}
	}
	if (ev.camp(this) & (1 << PROPI)) handlers.push(...this.findFieldEventHandlers(this.field, ev.noms[PROPI]));
	if (this.events || ev.format(this) & (1 << PROPI)) handlers.push(...this.findBattleEventHandlers(ev.noms[PROPI]));
	return handlers;
};

// Cada Pokémon es crea amb aquestes dues funcions lligades a ell, i les còpies no se les poden endur.
// Només serveixen per al registre i per a la petició que veu el jugador, que aquí no es fa servir.
Pokemon.prototype.getHealth = Pokemon.prototype.getFullDetails = function () {
	return {side: this.side.id, secret: '', shared: ''};
};
const LLIGADES = new Set(['getHealth', 'getFullDetails']);
Side.prototype.getRequestData = function () { return {name: this.name, id: this.id, pokemon: []}; };
// En acabar el torn, Showdown prepara tot el que cada jugador podria fer al següent. Si només es vol
// saber com queda el torn, no cal.
let NOMES_UN_TORN = false;
const getRequests = Battle.prototype.getRequests;
Battle.prototype.getRequests = function (type) {
	return NOMES_UN_TORN && type === 'move' ? this.sides.map(() => ({active: []})) : getRequests.call(this, type);
};

// --- Copiar un combat ---------------------------------------------------------------------------
// Cada torn que es prova comença amb una còpia del combat. Showdown el pot desar com a text i tornar-lo
// a carregar, però això gasta més temps que jugar el torn. Aquí es mira un sol cop de què està fet
// (prepara) i després cada còpia només crea els objectes i els lliga entre ells. Les dades del joc
// (espècies, moviments, objectes...) no canvien mai i es comparteixen.
class Ref { constructor(n) { this.n = n; } }                // "aquí hi va la peça n"
const compartit = x => x instanceof BasicEffect || x instanceof ModdedDex || x instanceof RuleTable || x instanceof PRNG;
const FORMES = new Map();

// Un constructor per a cada forma d'objecte: així el motor hi treballa tan ràpid com amb els originals.
function forma(proto, claus, refs) {
	if (!FORMES.has(proto)) FORMES.set(proto, new Map());
	const per = FORMES.get(proto), id = `${claus.join()}|${refs.join()}`;
	if (!per.has(id)) {
		const camp = i => `[${JSON.stringify(claus[i])}]`;
		const Crea = new Function('v', claus.map((_, i) => `this${camp(i)} = v[${i}];`).join('\n'));
		Crea.prototype = proto;
		per.set(id, {Crea, lliga: new Function('o', 'v', 'tots', refs.map(i => `o${camp(i)} = tots[v[${i}].n];`).join('\n'))});
	}
	return per.get(id);
}

function prepara(arrel) {
	const on = new Map(), peces = [];
	const mira = x => {                                     // el valor, si es comparteix, o on és la seva peça
		if (x === null || typeof x !== 'object' || (x !== arrel && compartit(x))) return x;
		if (on.has(x)) return on.get(x);
		const r = new Ref(peces.length), peca = {};
		on.set(x, r);
		peces.push(peca);
		if (x instanceof Set) {
			peca.conjunt = [...x];
		} else {
			const llista = Array.isArray(x);
			const claus = Object.keys(x).filter(k => !(x instanceof Pokemon && LLIGADES.has(k)));
			peca.v = llista ? x.map(mira) : claus.map(k => mira(x[k]));
			const refs = peca.v.flatMap((v, i) => (v instanceof Ref ? [i] : []));
			if (llista) peca.refs = refs;
			else Object.assign(peca, forma(Object.getPrototypeOf(x), claus, refs));
		}
		return r;
	};
	mira(arrel);
	return peces;
}

function copia(peces) {
	const tots = peces.map(p => (p.Crea ? new p.Crea(p.v) : p.conjunt ? new Set(p.conjunt) : p.v.slice()));
	for (let i = 0; i < peces.length; i++) {
		const p = peces[i];
		if (p.Crea) p.lliga(tots[i], p.v, tots);
		else if (p.refs) for (const k of p.refs) tots[i][k] = tots[p.v[k].n];
	}
	return tots[0];
}

// Cada vegada que algú fa un moviment, Showdown en copia totes les dades (els efectes les canvien).
const MOVIMENTS = new Map();
ModdedDex.prototype.getActiveMove = function (move) {
	if (move && typeof move.hit === 'number') return move;
	move = this.moves.get(move);
	if (!MOVIMENTS.has(move)) MOVIMENTS.set(move, prepara(move));
	const nou = copia(MOVIMENTS.get(move));
	nou.hit = 0;
	return nou;
};

// Atzar "esperat": de cada tirada, el valor del mig o el que és més probable.
class Esperat {
	constructor() { this.startingSeed = 'gen5,0000000000000001'; }
	getSeed() { return this.startingSeed; }
	setSeed() {}
	clone() { return this; }
	random(from, to) {
		if (from) from = Math.floor(from);
		if (to) to = Math.floor(to);
		if (from === undefined) return 0.5;
		return to ? Math.floor((from + to) / 2) : Math.floor(from / 2);
	}
	randomChance(numerator, denominator) { return numerator * 2 > denominator; }
	sample(items) { return items[Math.floor(items.length / 2)]; }
	shuffle() {}
}
const ESPERAT = new Esperat();

function volatil(battle, p, id, props) {
	const source = p.side.foe.active.find(x => x && !x.fainted) || p;
	p.volatiles[id] = battle.initEffectState({id, name: id, target: p, source, sourceSlot: source.getSlot(),
		...(props.duration ? {} : {duration: undefined}), ...props});
}

// Posa un Pokémon com el veu qui decideix.
function posa(battle, p, m, actiu) {
	p.ability = p.baseAbility = m.habilitat;            // Trace i similars: la que tenia abans d'entrar
	const item = m.objecte_perdut ? '' : m.objecte;
	if (p.item !== item) {
		p.item = item;
		p.itemState = battle.initEffectState({id: item, target: p});
	}
	p.lastItem = m.objecte_perdut ? m.objecte : '';
	p.usedItemThisTurn = p.ateBerry = false;
	if (m.ps <= 0) {
		p.hp = 0;
		p.fainted = true;
		p.status = 'fnt';
		p.side.pokemonLeft--;
		p.side.totalFainted++;
		return;
	}
	p.hp = Math.max(1, Math.min(p.maxhp, Math.round(m.ps * p.maxhp)));
	p.status = m.estat || '';
	p.statusState = battle.initEffectState({id: p.status, target: p});
	if (p.status === 'slp') {
		const passats = m.passats || 0;
		p.statusState.startTime = Math.max(3, passats + 1);
		p.statusState.time = p.statusState.startTime - passats;
	}
	if (p.status === 'frz') p.statusState.time = p.statusState.startTime = Math.max(1, 3 - (m.passats || 0));
	if (p.status === 'tox') p.statusState.stage = m.passats || 0;
	if (!actiu) return;

	for (const s of STATS) p.boosts[s] = (m.boosts && m.boosts[s]) || 0;
	if (m.tipus && m.tipus.length) p.setType(m.tipus, true);
	p.activeMoveActions = m.ha_mogut ? 1 : 0;
	p.activeTurns = m.ha_mogut ? 1 : 0;
	if (m.ultim && battle.dex.moves.get(m.ultim).exists) {
		p.lastMove = battle.dex.getActiveMove(m.ultim);
		p.lastMoveUsed = p.lastMove;
	}
	const comanda = {commanding: p.volatiles['commanding'], commanded: p.volatiles['commanded']};
	p.volatiles = {};
	for (const [k, v] of Object.entries(comanda)) if (v) p.volatiles[k] = v;
	for (const [v, n] of Object.entries(m.volatils || {})) {
		const duration = n > 0 ? n : undefined;
		if (v === 'substitute') volatil(battle, p, v, {hp: Math.max(1, Math.floor(p.maxhp * (m.ps_sub || 0.25)))});
		else if (v === 'encore') { if (m.encore && p.hasMove(m.encore)) volatil(battle, p, v, {duration, move: m.encore}); }
		else if (v === 'disable') { if (m.disable) volatil(battle, p, v, {duration, move: m.disable}); }
		else if (v === 'confusion') volatil(battle, p, v, {time: 3});
		else if (v === 'unburden') { if (p.ability === 'unburden' && !p.item) volatil(battle, p, v, {}); }
		else if (v === 'partiallytrapped') volatil(battle, p, v, {duration, boundDivisor: 8, sourceEffect: battle.dex.moves.get('firespin')});
		else if (v === 'slowstart') { if (p.ability === 'slowstart') volatil(battle, p, v, {duration}); }
		else if (battle.dex.conditions.get(v).exists) volatil(battle, p, v, {duration});
	}
	if (m.perish) volatil(battle, p, 'perishsong', {duration: m.perish});
	if (m.proteccions) volatil(battle, p, 'stall', {duration: 1, counter: Math.min(729, 3 ** m.proteccions)});
	if (p.getItem().isChoice && m.ultim && p.hasMove(m.ultim)) volatil(battle, p, 'choicelock', {move: m.ultim});
}

// El combat en la situació del cas, a punt per triar i per fer-ne còpies.
function munta(cas) {
	NOMES_UN_TORN = false;
	const team = side => cas.costats[side].mons.map((m, i) => ({
		name: `m${i}`, species: m.especie, item: m.objecte || '', ability: m.habilitat || '', moves: m.moviments,
		nature: m.natura || 'Serious', evs: {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...m.punts},
		ivs: {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31}, level: 50, gender: m.sexe || '',
	}));
	const battle = new Battle({formatid: FORMAT, seed: 'gen5,0000000000000001',
		p1: {name: 'p1', team: team('p1')}, p2: {name: 'p2', team: team('p2')}});
	const ordre = side => 'team ' + cas.costats[side].mons.map((_, i) => i + 1).join('');
	battle.choose('p1', ordre('p1'));
	battle.choose('p2', ordre('p2'));

	// Entrar al camp ja ha fet coses (Intimidate, el temps, els camps...): es torna a posar tot com era.
	battle.field.weather = '';
	battle.field.weatherState = battle.initEffectState({id: ''});
	battle.field.terrain = '';
	battle.field.terrainState = battle.initEffectState({id: ''});
	battle.field.pseudoWeather = {};
	for (const side of battle.sides) {
		const c = cas.costats[side.id];
		for (const p of side.pokemon) for (const s of STATS) p.boosts[s] = 0;
		c.mons.forEach((m, i) => posa(battle, side.pokemon[i], m, i < 2));
		side.active.forEach((p, i) => {                 // si Dondozo ha caigut, Tatsugiri ja n'ha sortit i pot jugar
			if (side.active[1 - i].fainted) for (const v of ['commanding', 'commanded']) delete p.volatiles[v];
		});
		side.sideConditions = {};
		for (const [k, n] of Object.entries(c.condicions || {})) {
			if (!battle.dex.conditions.get(k).exists && !battle.dex.moves.get(k).condition) continue;
			const capes = k === 'spikes' || k === 'toxicspikes';
			side.sideConditions[k] = battle.initEffectState({id: k, target: side, source: side.foe.active[0],
				sourceSlot: side.foe.active[0].getSlot(), duration: capes || k === 'stealthrock' || k === 'stickyweb' ? undefined : n,
				...(capes ? {layers: n} : {})});
		}
		if (c.mega_usada) for (const p of side.pokemon) p.canMegaEvo = false;
	}
	const font = battle.p1.active.find(p => !p.fainted) || battle.p1.active[0];
	if (cas.temps && battle.dex.conditions.get(cas.temps).exists) {
		battle.field.weather = cas.temps;
		battle.field.weatherState = battle.initEffectState({id: cas.temps, source: font, sourceSlot: font.getSlot(), duration: cas.torns.temps || 5});
	}
	if (cas.terreny) {
		battle.field.terrain = cas.terreny;
		battle.field.terrainState = battle.initEffectState({id: cas.terreny, source: font, sourceSlot: font.getSlot(), duration: cas.torns.terreny || 5});
	}
	for (const k of ['trickroom', 'gravity', 'magicroom', 'wonderroom']) {
		if (cas.torns[k]) battle.field.pseudoWeather[k] = battle.initEffectState({id: k, source: font, sourceSlot: font.getSlot(), duration: cas.torns[k]});
	}
	battle.turn = Math.max(1, cas.torn || 1);
	// El que el motor torna a calcular a cada torn (battle.endTurn): moviments que no es poden fer i qui
	// no pot sortir del camp.
	for (const side of battle.sides) {
		for (const p of side.active) {
			if (!p || p.fainted) continue;
			for (const slot of p.moveSlots) { slot.disabled = false; slot.disabledSource = ''; }
			battle.runEvent('DisableMove', p);
			for (const slot of p.moveSlots) {
				const move = battle.dex.getActiveMove(slot.id);
				battle.singleEvent('DisableMove', move, null, p);
				if (move.flags['cantusetwice'] && p.lastMove && p.lastMove.id === slot.id) p.disableMove(slot.id);
			}
			p.trapped = p.maybeTrapped = false;
			battle.runEvent('TrapPokemon', p);
			p.updateSpeed();
		}
		side.faintedLastTurn = side.faintedThisTurn = null;
	}
	battle.queue.clear();
	battle.faintQueue = [];
	battle.makeRequest('move');
	battle.log = [];
	battle.inputLog = [];
	return prepara(battle);
}

const torns = (state, id) => (id ? state.duration || 1 : 0);

// La situació en què ha quedat el combat, com la donaria el lector (vgc/situacio.py: foto). Els del
// banc del rival que encara no han sortit només els suposem: no se'n diu l'espècie, com fa el lector.
let AMAGATS = {};
function foto(battle) {
	const f = battle.field;
	const out = {torn: battle.turn, temps: f.weather, temps_t: torns(f.weatherState, f.weather), terreny: f.terrain,
		terreny_t: torns(f.terrainState, f.terrain), tr: f.pseudoWeather.trickroom ? f.pseudoWeather.trickroom.duration : 0,
		gravity: f.pseudoWeather.gravity ? f.pseudoWeather.gravity.duration : 0,
		guanya: battle.ended ? battle.winner || 'empat' : null};
	for (const side of battle.sides) {
		const c = {};
		for (const [k, v] of Object.entries(side.sideConditions)) c[k] = v.layers || v.duration || 1;
		const camp = side.active.map(p => {
			if (!p || p.fainted || !p.hp) return null;
			const stall = p.volatiles['stall'];
			return [p.species.name, p.hp / p.maxhp, p.status, STATS.map(s => p.boosts[s]),
				VOLATILS.filter(v => p.volatiles[v]), p.activeMoveActions ? 0 : 1,
				stall ? Math.round(Math.log(stall.counter) / Math.log(3)) : 0,
				p.volatiles['perishsong'] ? p.volatiles['perishsong'].duration : 0];
		});
		const banc = side.pokemon.filter(p => !side.active.includes(p)).map(p =>
			AMAGATS[side.id].has(p.name) && !p.previouslySwitchedIn ? ['', 1, ''] :
			[p.species.name, p.fainted ? 0 : p.hp / p.maxhp, p.fainted ? '' : p.status]);
		out[side.id] = {vius: side.pokemon.filter(p => !p.fainted).length,
			mega: side.pokemon.some(p => p.species.isMega) ? 1 : 0, c, camp, banc};
	}
	return out;
}

// Qui entra quan un Pokémon cau o surt a mig torn: el primer de l'ordre que dona el cas.
function rellevar(battle, side, ordre) {
	const triats = [];
	for (const p of side.active) {
		if (!p || !p.switchFlag) continue;
		if (p.side.slotConditions[p.position]['revivalblessing']) return battle.choose(side.id, 'default');
		const nou = ordre.map(i => side.pokemon.find(x => x.name === `m${i}`))
			.find(x => x && !x.fainted && !side.active.includes(x) && !triats.includes(x));
		triats.push(nou || null);
	}
	const text = triats.map(x => (x ? `switch ${side.pokemon.indexOf(x) + 1}` : 'pass')).join(', ');
	return battle.choose(side.id, text) || battle.choose(side.id, 'default');
}

// La situació en què acaba el torn. Amb continuara, el combat mateix, a punt per jugar-ne un altre.
function juga(cas, desat, tries, llavor, continuara = false) {
	NOMES_UN_TORN = !continuara;
	const battle = copia(desat);
	battle.prng = llavor ? new PRNG(`gen5,${(llavor * 7919 + 13).toString(16).padStart(16, '0')}`) : ESPERAT;
	if (!battle.choose('p1', tries[0])) return {error: `p1 ${tries[0]}: ${battle.p1.choice.error}`, qui: 0};
	if (!battle.choose('p2', tries[1])) return {error: `p2 ${tries[1]}: ${battle.p2.choice.error}`, qui: 1};
	const torn = battle.turn;
	for (let i = 0; i < 10 && !battle.ended && battle.turn === torn && battle.requestState === 'switch'; i++) {
		for (const side of battle.sides) {
			if (side.requestState === 'switch' && !side.isChoiceDone()) rellevar(battle, side, cas.costats[side.id].relleu || [2, 3, 0, 1]);
		}
	}
	return continuara ? battle : foto(battle);
}

// Moviments que té sentit fer sobre el company, a més dels que només se li poden fer a ell.
const AL_COMPANY = new Set(['healpulse', 'pollenpuff', 'floralhealing', 'decorate', 'skillswap', 'instruct', 'afteryou']);

// Les opcions legals del Pokémon que hi ha al lloc (0 o 1), amb el text que entén battle.choose.
function opcions(battle, side, lloc) {
	const p = side.active[lloc];
	if (!p || p.fainted) return [];
	if (p.volatiles['commanding']) return [{t: 'pass', a: 0}];      // Tatsugiri dins de Dondozo: no fa res
	const out = [];
	const req = p.getMoveRequestData();
	const posa = (id, a, nom = id) => {
		out.push({t: `move ${nom}${a ? ` ${a}` : ''}`, mov: id, a});
		if (req.canMegaEvo) out.push({t: `move ${nom}${a ? ` ${a}` : ''} mega`, mov: id, a, mega: 1});
	};
	for (const [k, m] of req.moves.entries()) {
		if (m.disabled) continue;
		if (!m.target) {                     // l'única que pot fer (Recharge, seguir amb Outrage): només s'accepta pel número
			posa(m.id, 0, String(k + 1));
			continue;
		}
		if (!battle.actions.targetTypeChoices(m.target)) {
			posa(m.id, 0);
			continue;
		}
		for (const a of [1, 2, -1, -2]) {
			const q = battle.validTargetLoc(a, p, m.target) && p.getAtLoc(a);
			if (!q || q.fainted) continue;
			if (a < 0 && !AL_COMPANY.has(m.id) && !m.target.startsWith('adjacentAlly')) continue;
			posa(m.id, a);
		}
	}
	if (!req.trapped) {
		for (let n = 2; n < side.pokemon.length; n++) {
			if (!side.pokemon[n].fainted) out.push({t: `switch ${n + 1}`, canvi: n, a: 0});
		}
	}
	// Tots els objectius han caigut (Helping Hand sense company): almenys n'hi ha d'haver una.
	if (!out.length) out.push({t: `move ${req.moves[0].id}${battle.actions.targetTypeChoices(req.moves[0].target) ? ' 1' : ''}`, mov: req.moves[0].id, a: 1});
	return out;
}

// Què passa si el Pokémon d'aquest lloc fa aquesta opció i ningú més no es mou.
function sola(desat, id, lloc, o) {
	const battle = copia(desat);
	battle.prng = ESPERAT;
	battle.midTurn = true;
	const side = battle[id], p = side.active[lloc];
	// Els altres tenen un atac a la cua (que no arriben a fer): Sucker Punch només va contra qui ataca.
	for (const q of battle.getAllActive()) {
		const atac = q !== p && q.moveSlots.find(x => battle.dex.moves.get(x.id).category !== 'Status');
		if (atac) battle.queue.list.push({choice: 'move', pokemon: q, move: battle.dex.getActiveMove(atac.id), order: 200, priority: 0, speed: 1});
	}
	const accio = o.canvi ? {choice: 'switch', pokemon: p, target: side.pokemon[o.canvi]} :
		{choice: 'move', pokemon: p, moveid: o.mov, targetLoc: o.a, mega: o.mega ? p.canMegaEvo : undefined};
	const cua = battle.queue.resolveAction(accio);
	const ultima = cua[cua.length - 1];
	const r = {...o, pri: o.canvi ? 7 : ultima.priority, vel: ultima.speed};    // els canvis van abans que tot
	for (const a of cua) battle.runAction(a);
	for (let k = 0; k < 4; k++) {
		const i = battle.queue.list.findIndex(a => a.choice === 'runSwitch');
		if (i < 0) break;
		battle.runAction(battle.queue.list.splice(i, 1)[0]);
	}
	r.s = foto(battle);
	return r;
}

function soles(desat) {
	const out = {}, errors = {};
	const battle = copia(desat);
	const ara = foto(battle);
	for (const side of battle.sides) {
		out[side.id] = [0, 1].map(lloc => opcions(battle, side, lloc).map(o => {
			if (o.t === 'pass') return o;
			try {
				return sola(desat, side.id, lloc, o);
			} catch (e) {
				const text = `sola ${o.t}: ${String(e.message).slice(0, 160)}`;
				errors[text] = (errors[text] || 0) + 1;
				return o;
			}
		}));
	}
	return {opcions: out, ara, errors};
}

function entrada(desat, quins) {
	const battle = copia(desat);
	battle.prng = ESPERAT;
	battle.midTurn = true;
	const nous = [];
	for (const [i, side] of battle.sides.entries()) {
		const triats = quins[i].map(n => (n === null ? null : side.pokemon[n]));
		triats.forEach((p, lloc) => { if (p && battle.actions.switchIn(p, lloc)) nous.push(p); });
	}
	battle.queue.clear();
	battle.queue.list = nous.map(p => battle.queue.resolveAction({choice: 'runSwitch', pokemon: p})[0]);
	while (battle.queue.list.length) battle.runAction(battle.queue.list.shift());
	return foto(battle);
}

// Dos torns: es juga el primer (l'esperat) i es guarda on acaba, per poder-ne jugar un altre.
const DESATS = {cas: null, per: new Map()};
function segueix(cas, desat) {
	DESATS.cas = cas;
	DESATS.per.clear();
	const r = [], errors = {};
	const falla = text => { errors[text] = (errors[text] || 0) + 1; };
	for (const [k, tries] of cas.segueix.entries()) {
		try {
			const battle = juga(cas, desat, tries, 0, true);
			if (battle.ended || !(battle instanceof Battle)) {
				if (battle.error) falla(battle.error);
				else r.push([k, {ara: foto(battle)}]);
				continue;
			}
			const fi = prepara(battle);
			DESATS.per.set(k, fi);
			const {opcions: ops, ara, errors: e2} = soles(fi);
			for (const text of Object.keys(e2)) falla(text);
			const mons = {};
			for (const side of battle.sides) mons[side.id] = side.pokemon.map(p => [+p.name.slice(1), p.species.name, p.fainted ? 0 : p.hp / p.maxhp, p.fainted ? '' : p.status]);
			r.push([k, {...ops, ara, mons}]);
		} catch (e) {
			falla(`segueix ${tries.join(' / ')}: ${String(e.message).slice(0, 160)}`);
		}
	}
	return {r, errors};
}

function continua(cas) {
	const r = [], errors = {};
	for (const [k, parells] of cas.continua) {
		for (const [n, tries] of parells.entries()) {
			let s;
			try {
				s = juga(DESATS.cas, DESATS.per.get(k), tries, 0);
			} catch (e) {
				s = {error: `${tries.join(' / ')}: ${String(e.message).slice(0, 160)}`};
			}
			if (s.error) errors[s.error] = (errors[s.error] || 0) + 1;
			else r.push([k, n, s]);
		}
	}
	return {r, errors};
}

function resol(cas) {
	if (cas.continua) return {id: cas.id, ...continua(cas)};
	AMAGATS = {};
	for (const id of ['p1', 'p2']) AMAGATS[id] = new Set(cas.costats[id].mons.flatMap((m, i) => (m.vist === false ? [`m${i}`] : [])));
	const desat = munta(cas);
	if (cas.soles) return {id: cas.id, ...soles(desat)};
	if (cas.segueix) return {id: cas.id, ...segueix(cas, desat)};
	if (cas.entrades) return {id: cas.id, fotos: cas.entrades.map(q => entrada(desat, q)), errors: {}};
	const r = [], errors = {};
	const dolents = [new Set(), new Set()];           // jugades que el motor no accepta
	for (const [k, tries] of cas.parells.entries()) {
		if (dolents[0].has(tries[0]) || dolents[1].has(tries[1])) continue;
		for (const llavor of cas.llavors) {
			let s;
			try {
				s = juga(cas, desat, tries, llavor);
			} catch (e) {
				s = {error: `${tries.join(' / ')}: ${String(e.message).slice(0, 160)}`};
			}
			if (s.error) {
				if (s.qui !== undefined) dolents[s.qui].add(tries[s.qui]);
				errors[s.error] = (errors[s.error] || 0) + 1;
				break;
			}
			r.push([k, llavor, s]);
		}
	}
	return {id: cas.id, r, errors};
}

const rl = readline.createInterface({input: process.stdin});
rl.on('line', line => {
	if (!line.trim()) return;
	const cas = JSON.parse(line);
	let out;
	try {
		out = resol(cas);
	} catch (e) {
		out = {id: cas.id, r: [], errors: {[String(e.stack).slice(0, 600)]: 1}};
	}
	process.stdout.write(JSON.stringify(out) + '\n');
});
