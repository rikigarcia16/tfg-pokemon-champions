/**
 * TFG Pokémon Champions: extensió del servidor local per als combats de TFGAgent (individuals) i
 * TFGAgentVGC (dobles).
 *
 * 1. En acabar un combat en què juga TFGAgent, desa els equips i les tries del combat (les dades
 *    que dona el simulador al final: p1team, p2team i inputLog) a logs/tfg/<sala>.json.
 *    L'informe de partida (aprenentatge/informe.py) les fa servir per saber tots els moviments del
 *    jugador i quins Pokémon portava, i no només els que han sortit al combat. Només es desen els
 *    combats de TFGAgent (no els del banc de proves) i no s'envien enlloc.
 *
 * 2. Deixa escriure TFGAgent al xat dels combats, on deixa l'enllaç a l'informe. El servidor només
 *    ho permet als usuaris registrats, i al servidor local no n'hi ha cap. Cada vegada que s'engega
 *    el servidor es crea una clau nova a logs/tfg/agent.clau, que només es pot llegir des d'aquest
 *    ordinador: l'agent l'envia amb /tfgagent i el servidor el tracta com un usuari verificat
 *    (autoconfirmed). Ningú que es connecti des de fora no la pot saber.
 *
 * La font és tools/showdown/tfg-equips.ts del repositori; 1_servidor.bat la copia a
 * showdown/server/chat-plugins/ abans d'engegar el servidor (que la compila en arrencar).
 */

import * as crypto from 'crypto';

const AGENTS = ['tfgagent', 'tfgagentvgc'];
const AGENT_KEY = crypto.randomBytes(24).toString('base64url');

// Monitor encara pot no existir mentre es carreguen les extensions: la clau es desa just després.
setImmediate(() => {
	const file = Monitor.logPath('tfg/agent.clau');
	void file.parentDir().mkdirp().then(() => file.write(AGENT_KEY + '\n'));
});

export const handlers: Chat.Handlers = {
	onBattleEnd(battle, winner, players) {
		const data = battle.logData;
		if (!data || !players.some(p => AGENTS.includes(p))) return;
		const file = Monitor.logPath(`tfg/${battle.roomid}.json`);
		const out = JSON.stringify({
			roomid: battle.roomid, format: battle.format, players, winner,
			p1team: data.p1team, p2team: data.p2team, inputLog: data.inputLog,
		});
		void file.parentDir().mkdirp().then(() => file.write(out));
	},
};

export const commands: Chat.ChatCommands = {
	tfgagent(target, room, user) {
		const given = Buffer.from(target.trim());
		const key = Buffer.from(AGENT_KEY);
		if (!AGENTS.includes(user.id) || given.length !== key.length || !crypto.timingSafeEqual(given, key)) {
			throw new Chat.ErrorMessage('Clau de TFGAgent incorrecta.');
		}
		user.autoconfirmed = user.id;
		this.sendReply('TFGAgent verificat: pot escriure als combats.');
	},
};
