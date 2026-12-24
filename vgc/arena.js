// Combats sencers de VGC amb el motor de Showdown, sense servidor ni connexions (vgc/arena.py).
//
// Fa el mateix que el servidor: a cada jugador li passa només el que pot veure (la vida del rival en
// percentatge, res dels seus moviments...) i la petició amb el que pot triar. Una línia JSON per ordre:
//   {"op": "nou", "format", "seed", "p1": {"nom", "equip"}, "p2": ..., "fulls": bool}
//   {"op": "tria", "p1": "move fakeout 1, switch 3", "p2": ...}
// i una de resposta: el que ha vist cadascú, què ha de triar i si s'ha acabat.
'use strict';
const path = require('path');
const readline = require('readline');
const SIM = path.join(__dirname, '..', 'showdown', 'dist', 'sim');
const {Battle, extractChannelMessages} = require(path.join(SIM, 'battle'));

let battle = null, sortida = null;
const buida = () => ({p1: {linies: [], peticio: null, error: ''}, p2: {linies: [], peticio: null, error: ''}, fi: false, guanya: ''});

function send(type, data) {
	if (type === 'update') {
		const vist = extractChannelMessages(Array.isArray(data) ? data.join('\n') : data, [1, 2]);
		sortida.p1.linies.push(...vist[1]);
		sortida.p2.linies.push(...vist[2]);
	} else if (type === 'sideupdate') {
		const [side, line] = [data.slice(0, 2), data.slice(3)];
		if (line.startsWith('|request|')) sortida[side].peticio = JSON.parse(line.slice(9));
		else if (line.startsWith('|error|')) sortida[side].error = line.slice(7);
	}
}

const equip = sets => sets.map(m => ({
	name: m.nom || m.especie, species: m.especie, item: m.objecte, ability: m.habilitat, moves: m.moviments,
	nature: m.natura || 'Serious', evs: {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...m.punts},
	ivs: {hp: 31, atk: 31, def: 31, spa: 31, spd: 31, spe: 31}, level: 50, gender: m.sexe || '',
}));

function resol(o) {
	sortida = buida();
	if (o.op === 'nou') {
		battle = new Battle({formatid: o.format, seed: o.seed, send,
			p1: {name: o.p1.nom, team: equip(o.p1.equip)}, p2: {name: o.p2.nom, team: equip(o.p2.equip)}});
		if (o.fulls) battle.showOpenTeamSheets();
	} else {
		for (const id of ['p1', 'p2']) {
			const side = battle[id];
			if (!o[id] || battle.ended || !side.requestState || side.isChoiceDone()) continue;
			if (!battle.choose(id, o[id])) {
				sortida[id].refusada = o[id];
				battle.choose(id, 'default');
			}
		}
	}
	battle.sendUpdates();
	sortida.fi = battle.ended;
	sortida.torn = battle.turn;
	if (battle.ended) sortida.guanya = battle.winner === battle.p1.name ? 'p1' : battle.winner === battle.p2.name ? 'p2' : '';
	return sortida;
}

readline.createInterface({input: process.stdin}).on('line', line => {
	if (!line.trim()) return;
	let out;
	try {
		out = resol(JSON.parse(line));
	} catch (e) {
		out = {excepcio: String(e.stack).slice(0, 800)};
	}
	process.stdout.write(JSON.stringify(out) + '\n');
});
