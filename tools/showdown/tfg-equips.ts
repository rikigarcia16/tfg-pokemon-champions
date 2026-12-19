/**
 * TFG Pokémon Champions: en acabar un combat en què juga TFGAgent, desa els equips i les tries
 * del combat (les dades que dona el simulador al final: p1team, p2team i inputLog) a
 * logs/tfg/<sala>.json, al servidor local.
 *
 * L'informe de partida (aprenentatge/informe.py) les fa servir per saber tots els moviments del
 * jugador i quins Pokémon portava, i no només els que han sortit al combat. Només es desen els
 * combats de TFGAgent (no els del banc de proves) i no s'envien enlloc.
 *
 * La font és tools/showdown/tfg-equips.ts del repositori; 1_servidor.bat la copia a
 * showdown/server/chat-plugins/ abans d'engegar el servidor (que la compila en arrencar).
 */

const AGENT = 'tfgagent';

export const handlers: Chat.Handlers = {
	onBattleEnd(battle, winner, players) {
		const data = battle.logData;
		if (!data || !players.includes(AGENT as ID)) return;
		const file = Monitor.logPath(`tfg/${battle.roomid}.json`);
		const out = JSON.stringify({
			roomid: battle.roomid, format: battle.format, players, winner,
			p1team: data.p1team, p2team: data.p2team, inputLog: data.inputLog,
		});
		void file.parentDir().mkdirp().then(() => file.write(out));
	},
};
