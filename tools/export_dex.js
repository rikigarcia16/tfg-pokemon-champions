// Exporta les dades del mod Champions de Showdown a JSON per a l'agent de Python.
// Ús: node tools/export_dex.js > agent/data/champions_dex.json
const path = require('path');
const {Dex} = require(path.join(__dirname, '..', 'showdown', 'dist', 'sim'));

const dex = Dex.mod('champions');
const species = {};
for (const s of dex.species.all()) {
	if (!s.exists) continue;
	species[s.id] = {
		name: s.name,
		types: s.types,
		baseStats: s.baseStats,
		abilities: Object.values(s.abilities),
		weightkg: s.weightkg,
		baseSpecies: s.baseSpecies === s.name ? undefined : s.baseSpecies,
	};
}
// Efectes d'un moviment més enllà del dany (aprenentatge/torn.py): només els que té.
const id = x => typeof x === 'string' ? x.toLowerCase().replace(/[^a-z0-9]/g, '') : undefined;
function effects(m) {
	const out = {
		alwaysHits: m.accuracy === true || undefined,
		// Sheer Force el potencia: té efectes secundaris, encara que siguin una funció (Direct Claw)
		sheerForce: !!(m.secondaries?.length || m.hasSheerForce || m.hasSheerForceBoost) || undefined,
		volatileStatus: id(m.volatileStatus),
		selfVolatile: id(m.self?.volatileStatus),
		sideCondition: id(m.sideCondition),
		weather: id(m.weather),
		terrain: id(m.terrain),
		pseudoWeather: id(m.pseudoWeather),
		forceSwitch: m.forceSwitch || undefined,
		halfRecoil: m.mindBlownRecoil || undefined,
		crash: m.hasCrashDamage || undefined,
		selfdestruct: m.selfdestruct || undefined,
		willCrit: m.willCrit || undefined,
		critRatio: m.critRatio > 1 ? m.critRatio : undefined,
		breaksProtect: m.breaksProtect || undefined,
		ignoreDefensive: m.ignoreDefensive || undefined,
		ignoreAbility: m.ignoreAbility || undefined,
		defenseStat: m.overrideDefensiveStat,
		fixedDamage: m.damage || undefined,
		sleepUsable: m.sleepUsable || undefined,
	};
	const secondaries = (m.secondaries || []).map(x => {
		const e = {chance: x.chance || 100, status: x.status, boosts: x.boosts,
			volatileStatus: id(x.volatileStatus), selfBoosts: x.self?.boosts};
		return JSON.parse(JSON.stringify(e));
	}).filter(e => Object.keys(e).length > 1);
	if (secondaries.length) out.secondaries = secondaries;
	return JSON.parse(JSON.stringify(out));
}
const moves = {};
for (const m of dex.moves.all()) {
	if (!m.exists) continue;
	moves[m.id] = {
		name: m.name,
		type: m.type,
		category: m.category,
		basePower: m.basePower,
		accuracy: m.accuracy === true ? 100 : m.accuracy,
		priority: m.priority,
		target: m.target,
		flags: Object.keys(m.flags),
		multihit: m.multihit || null,
		drain: m.drain || null,
		recoil: m.recoil || null,
		boosts: m.boosts || null,
		selfBoost: m.selfBoost?.boosts || m.self?.boosts || null,
		status: m.status || null,
		heal: m.heal || null,
		selfSwitch: !!m.selfSwitch,
		...effects(m),
	};
}
const typeChart = {};
for (const t of dex.types.all()) {
	// damageTaken: 0 normal, 1 super eficaç, 2 poc eficaç, 3 immune
	typeChart[t.name] = t.damageTaken;
}
process.stdout.write(JSON.stringify({species, moves, typeChart}));
