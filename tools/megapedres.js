// Megapedres del mòdul de Champions en JSON: {"Charizardite Y": {"Charizard": "Charizard-Mega-Y"}, ...}
// Ús: node tools/megapedres.js   (des de l'arrel del projecte; ho fa servir aprenentatge/equips_meta.py)
const path = require('path');
const {Dex} = require(path.join(__dirname, '..', 'showdown', 'dist', 'sim'));

const stones = {};
for (const item of Dex.mod('champions').items.all()) {
	if (item.megaStone) stones[item.name] = item.megaStone;
}
console.log(JSON.stringify(stones));
