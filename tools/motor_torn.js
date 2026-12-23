// Juga un torn moltes vegades amb el motor real de Showdown, des d'una situació donada, i
// retorna els estats en què pot acabar. Serveix per comprovar el simulador de l'informe:
// python -m aprenentatge.validar_simulador
//
// Entrada (stdin): un cas per línia, en JSON. Sortida: una línia JSON per cas, amb la llista
// [vegades, estat] dels resultats (l'estat públic a l'inici del torn següent).
const path = require('path');
const readline = require('readline');
const SIM = path.join(__dirname, '..', 'showdown', 'dist', 'sim');
const {Battle} = require(SIM);
const {State} = require(path.join(SIM, 'state'));
const {PRNG} = require(path.join(SIM, 'prng'));

const FORMAT = 'gen9championscustomgame';

function prepare(side, spec, battle) {
	side.pokemon.forEach((p, i) => {
		const m = spec.mons[i];
		// Com a les partides: un 70% vol dir entre 70 i 71, i aquí es fa servir el mig.
		p.hp = m.hp <= 0 ? 0 : m.hp >= 1 ? p.maxhp : Math.max(1, Math.round((m.hp + 0.005) * p.maxhp));
		if (m.status) {
			p.status = m.status;
			p.statusState = battle.initEffectState({id: m.status, target: p});
			// Son i congelació: els torns que li queden, segons els que ja ha passat sense actuar.
			if (m.status === 'slp') {
				p.statusState.startTime = battle.sample([2, 3, 3]);
				while (p.statusState.startTime <= (m.passats || 0)) p.statusState.startTime++;
				p.statusState.time = p.statusState.startTime - (m.passats || 0);
			}
			if (m.status === 'frz') p.statusState.time = p.statusState.startTime = 3 - (m.passats || 0);
			if (m.status === 'tox') p.statusState.stage = m.passats || 0;
		}
	});
	const active = side.active[0];
	Object.assign(active.boosts, {atk: 0, def: 0, spa: 0, spd: 0, spe: 0, accuracy: 0, evasion: 0}, spec.boosts);
	if (!spec.entrada) {
		active.activeMoveActions = 1;
		active.activeTurns = 1;
	}
	if (spec.last_move) {
		active.lastMove = battle.dex.getActiveMove(spec.last_move);
		active.lastMoveUsed = active.lastMove;
	}
	// L'entrada inicial pot haver gastat l'objecte (White Herb amb l'Intimidate del rival).
	side.pokemon.forEach((p, i) => {
		const item = spec.equip[i].item;
		if (p.item !== item) {
			p.item = item;
			p.itemState = battle.initEffectState({id: item, target: p});
			p.usedItemThisTurn = p.ateBerry = false;
			p.lastItem = '';
		}
	});
	for (const v of spec.volatiles || []) {
		if (v === 'substitute') {
			active.addVolatile('substitute');
			active.volatiles['substitute'].hp = Math.floor(active.maxhp / 4);
		} else {
			active.addVolatile(v, side.foe.active[0]);
		}
	}
	for (const c in side.sideConditions) side.removeSideCondition(c);
	for (const [c, n] of Object.entries(spec.conditions || {})) {
		for (let i = 0; i < n; i++) side.addSideCondition(c, side.foe.active[0]);
	}
}

function state(battle) {
	const out = {temps: battle.field.weather, terreny: battle.field.terrain,
		pseudo: Object.keys(battle.field.pseudoWeather), guanya: battle.ended ? battle.winner : null};
	for (const side of battle.sides) {
		const a = side.active[0];
		const conditions = {};
		for (const [k, v] of Object.entries(side.sideConditions)) conditions[k] = v.layers || 1;
		out[side.id] = {
			mons: [...side.pokemon].sort((x, y) => x.name < y.name ? -1 : 1).map(p => ({
				especie: p.details.split(',')[0], hp: Math.floor(100 * p.hp / p.maxhp) / 100 || (p.hp ? 0.01 : 0),
				estat: p.hp ? p.status : '', objecte: p.item,
			})),
			actiu: a ? a.name : '', boosts: a ? a.boosts : {}, volatils: a ? Object.keys(a.volatiles).sort() : [], conditions,
		};
	}
	return out;
}

// El combat acabat de començar, desat: carregar-lo és el triple de ràpid que crear-ne un de nou.
function start(cas) {
	const battle = new Battle({formatid: FORMAT, seed: 'gen5,0000000000000001',
		p1: {name: 'p1', team: cas.p1.equip}, p2: {name: 'p2', team: cas.p2.equip}});
	battle.choose('p1', 'team 12');
	battle.choose('p2', 'team 12');
	return JSON.stringify(State.serializeBattle(battle));
}

function play(cas, saved, seed) {
	const battle = State.deserializeBattle(saved);
	battle.prng = new PRNG(`gen5,${seed.toString(16).padStart(16, '0')}`);
	battle.field.clearWeather();
	battle.field.clearTerrain();
	if (cas.temps) battle.field.setWeather(cas.temps, battle.p1.active[0]);
	if (cas.terreny) battle.field.setTerrain(cas.terreny, battle.p1.active[0]);
	for (const p of cas.pseudo || []) battle.field.addPseudoWeather(p, battle.p1.active[0]);
	prepare(battle.p1, cas.p1, battle);
	prepare(battle.p2, cas.p2, battle);
	battle.makeRequest('move');
	for (const id of ['p1', 'p2']) {
		if (!battle.choose(id, cas[id].tria)) return {error: `${id} ${cas[id].tria}: ${battle[id].choice.error}`};
	}
	// Canvis a mig torn o després d'un KO: entra l'altre Pokémon.
	for (let i = 0; i < 8 && !battle.ended && battle.turn === 1; i++) {
		if (battle.requestState !== 'switch') break;
		for (const side of battle.sides) {
			if (side.requestState === 'switch' && !battle.choose(side.id, 'switch 2')) battle.choose(side.id, 'pass');
		}
	}
	return state(battle);
}

const rl = readline.createInterface({input: process.stdin});
rl.on('line', line => {
	if (!line.trim()) return;
	const cas = JSON.parse(line);
	const seen = new Map();
	let error = null, saved = null;
	for (let i = 0; i < cas.llavors && !error; i++) {
		try {
			saved = saved || start(cas);
			const s = play(cas, saved, cas.id * 100003 + i * 7919 + 1);
			if (s.error) error = s.error;
			else seen.set(JSON.stringify(s), (seen.get(JSON.stringify(s)) || 0) + 1);
		} catch (e) {
			error = String(e.message).slice(0, 200);
		}
	}
	process.stdout.write(JSON.stringify({id: cas.id, error,
		resultats: error ? [] : [...seen].map(([s, n]) => [n, JSON.parse(s)])}) + '\n');
});
