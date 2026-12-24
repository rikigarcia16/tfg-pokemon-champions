// Els moviments que pot aprendre cada espècie legal al format de VGC i les seves megapedres, per suposar
// què porta un Pokémon que no hem vist mai (vgc/suposar.py). Escriu vgc/dades/aprenen.json:
//     node vgc/aprenen.js
'use strict';
const fs = require('fs');
const path = require('path');
const {Dex} = require(path.join(__dirname, '..', 'showdown', 'dist', 'sim'));
const {TeamValidator} = require(path.join(__dirname, '..', 'showdown', 'dist', 'sim', 'team-validator'));

const format = Dex.formats.get('gen9championsvgc2026regmd');
const dex = Dex.forFormat(format);
const validator = TeamValidator.get(format);
const out = {};
for (const s of dex.species.all()) {
	if (!s.exists || s.isMega || s.battleOnly || s.nfe && !s.tier) continue;
	const set = {name: s.name, species: s.name, item: '', ability: s.abilities['0'], moves: [], nature: 'Serious', level: 50, evs: {}, ivs: {}};
	const pool = [...dex.species.getMovePool(s.id)].filter(id => {
		const m = dex.moves.get(id);
		return m.exists && !m.isNonstandard;
	});
	if (!pool.length) continue;
	set.moves = [pool.includes('protect') ? 'protect' : pool[0]];
	const errors = validator.validateSet(set, {});
	if (errors && errors.some(e => /banned|does not exist|not (?:available|obtainable)|isn't|tagged/i.test(e))) continue;
	out[s.id] = pool.sort();
}
const pedres = {};
for (const i of dex.items.all()) {
	if (!i.exists || i.isNonstandard || !i.megaStone) continue;
	for (const base of typeof i.megaStone === 'string' ? [i.megaEvolves] : Object.keys(i.megaStone)) {
		const id = dex.species.get(base).id;
		if (out[id]) (pedres[id] = pedres[id] || []).push(i.id);
	}
}
const fitxer = path.join(__dirname, 'dades', 'aprenen.json');
const taula = o => '{\n' + Object.entries(o).sort().map(([k, v]) => `  ${JSON.stringify(k)}: ${JSON.stringify(v.join(' '))}`).join(',\n') + '\n }';
fs.writeFileSync(fitxer, `{\n "especies": ${taula(out)},\n "pedres": ${taula(pedres)}\n}\n`);
console.log(`${Object.keys(out).length} espècies, ${Object.keys(pedres).length} amb megapedra, ${(fs.statSync(fitxer).size / 1024).toFixed(0)} kB`);
