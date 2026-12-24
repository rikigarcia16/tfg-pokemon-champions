// Torna a jugar un combat acabat, a partir de les entrades que desa el servidor (inputLog).
//
// Amb la mateixa llavor i les mateixes tries, el motor de Showdown fa el mateix combat. Així l'informe
// (vgc/informe.py) té, de cada decisió, el que veia i podia fer cada jugador en aquell moment, i no només el
// que en queda al registre públic: si un Pokémon cau abans de moure's, també se sap què havia triat.
//
// Entrada (stdin): {"entrades": [">start ...", ...]}. Sortida: {"passos": [...], "guanya", "error"}. Cada pas
// és un moment en què algú ha de triar: "linies" i "peticio" de cada costat, i "tries", el que van triar.
'use strict';
const path = require('path');
const SIM = path.join(__dirname, '..', 'showdown', 'dist', 'sim');
const {Battle, extractChannelMessages} = require(path.join(SIM, 'battle'));

function refa(entrades) {
	const buit = () => ({p1: {linies: [], peticio: null}, p2: {linies: [], peticio: null}, tries: {}});
	const passos = [];
	let battle = null, pas = buit();
	const send = (type, data) => {
		if (Array.isArray(data)) data = data.join('\n');
		if (type === 'update') {
			const vist = extractChannelMessages(data, [1, 2]);
			pas.p1.linies.push(...vist[1]);
			pas.p2.linies.push(...vist[2]);
		} else if (type === 'sideupdate') {
			const [side, linia] = [data.slice(0, 2), data.slice(3)];
			if (linia.startsWith('|request|')) pas[side].peticio = JSON.parse(linia.slice(9));
		}
	};
	// El servidor desa sense objectiu les jugades que no ha triat el jugador (se li ha acabat el temps):
	// només s'accepten com a "default", que les torna a triar igual.
	const tria = (id, text) => {
		if (battle.choose(id, text)) return true;
		const parts = text.split(', ');
		for (let n = parts.length - 1; n >= 0; n--) {
			battle[id].clearChoice();
			if (battle.choose(id, [...parts.slice(0, n), 'default'].join(', '))) return true;
		}
		return false;
	};
	const tanca = () => { passos.push(pas); pas = buit(); };
	for (const entrada of entrades) {
		if (!entrada.startsWith('>')) continue;
		const tall = entrada.indexOf(' ');
		const tipus = entrada.slice(1, tall < 0 ? undefined : tall), text = tall < 0 ? '' : entrada.slice(tall + 1);
		if (tipus === 'start') {
			battle = new Battle({...JSON.parse(text), send});
		} else if (tipus === 'player') {
			battle.setPlayer(text.slice(0, 2), JSON.parse(text.slice(3)));
			battle.sendUpdates();
		} else if (tipus === 'show-openteamsheets') {
			battle.showOpenTeamSheets();
			battle.sendUpdates();
		} else if (tipus === 'p1' || tipus === 'p2') {
			if (text === 'undo' || battle.ended) continue;
			const actual = pas;
			actual.tries[tipus] = text;
			// Quan tots dos han triat, el motor juga: el que en surt ja és del pas següent.
			const falten = battle.sides.filter(s => s.requestState && !s.isChoiceDone() && s.id !== tipus).length;
			if (!falten) tanca();
			if (!tria(tipus, text)) return {passos, error: `${tipus} ${text}: ${battle[tipus].choice.error}`};
			battle.sendUpdates();
		} else if (tipus === 'forcewin' || tipus === 'forcetie') {
			battle.win(tipus === 'forcewin' ? text : null);
			battle.sendUpdates();
		} else if (tipus === 'forcelose') {
			battle.lose(text);
			battle.sendUpdates();
		} else if (tipus === 'tiebreak') {
			battle.tiebreak();
			battle.sendUpdates();
		}
	}
	passos.push(pas);
	return {passos, guanya: battle.winner === battle.p1.name ? 'p1' : battle.winner === battle.p2.name ? 'p2' : '', acabat: battle.ended};
}

let dins = '';
process.stdin.setEncoding('utf8').on('data', x => { dins += x; }).on('end', () => {
	let out;
	try {
		out = refa(JSON.parse(dins).entrades);
	} catch (e) {
		out = {passos: [], error: String(e.stack).slice(0, 800)};
	}
	process.stdout.write(JSON.stringify(out));
});
