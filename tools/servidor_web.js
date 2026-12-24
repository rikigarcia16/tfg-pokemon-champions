#!/usr/bin/env node
/**
 * Servidor web del TFG: una sola adreça per jugar contra l'agent des de qualsevol ordinador.
 *
 *   node tools/servidor_web.js                 http://localhost:8080 (només des d'aquest ordinador)
 *   node tools/servidor_web.js --lan           també des d'altres ordinadors de la mateixa xarxa
 *   node tools/servidor_web.js --clau XXXX     cal entrar amb l'enllaç d'invitació http://.../?clau=XXXX
 *
 * Què serveix:
 *   /                       -> /jugar.html, el client web de Showdown (client/play.pokemonshowdown.com)
 *   /<fitxer del client>    -> els fitxers del client, sense llistar carpetes
 *   /equips                 -> equips de prova (teams/), amb un botó per jugar-hi amb un clic
 *   /equips.json            -> els mateixos equips, per al botó (el client: tools/fer_jugar_html.py)
 *   /informes/<codi>.html   -> l'informe d'una partida (informes/web/), amb una pàgina d'espera
 *                              mentre es fa. El codi és aleatori i només el té el jugador.
 *   /showdown/...           -> el servidor de Showdown (127.0.0.1:8000), també el WebSocket
 * Amb --clau, tot (llevat dels informes) demana la galeta que es dona en entrar amb l'enllaç
 * d'invitació: si l'adreça es fa pública amb un túnel, només hi poden jugar els convidats.
 *
 * Sense dependències: només els mòduls de Node.
 */
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const net = require('net');
const os = require('os');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const CLIENT = path.join(ROOT, 'client', 'play.pokemonshowdown.com');
const REPORTS = path.join(ROOT, 'informes', 'web');
const TEAMS = [path.join(ROOT, 'teams', 'meta'), path.join(ROOT, 'teams')];
const VGC_TEAMS = path.join(ROOT, 'teams', 'vgc');      // dobles: equips.json en diu el títol i d'on surt cadascun
const MODES = {
	bss: {nom: 'Individuals (BSS)', format: 'gen9championsbssregmd', nomFormat: '[Gen 9 Champions] BSS Reg M-D', agent: 'TFGAgent'},
	vgc: {nom: 'Dobles (VGC)', format: 'gen9championsvgc2026regmd', nomFormat: '[Gen 9 Champions] VGC 2026 Reg M-D', agent: 'TFGAgentVGC'},
};

function option(name, fallback) {
	const i = process.argv.indexOf(name);
	return i > 0 && i + 1 < process.argv.length ? process.argv[i + 1] : fallback;
}
const PORT = parseInt(option('--port', '8080'), 10);
const HOST = process.argv.includes('--lan') ? '0.0.0.0' : '127.0.0.1';
const GAME = {host: '127.0.0.1', port: parseInt(option('--joc', '8000'), 10)};
const KEY = option('--clau', process.env.TFG_CLAU || '');
const COOKIE = 'tfg_clau';
const REPORT_RE = /^\/informes\/([A-Za-z0-9_-]{16,64})\.html$/;

const TYPES = {
	'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
	'.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
	'.json': 'application/json; charset=utf-8', '.map': 'application/json; charset=utf-8',
	'.txt': 'text/plain; charset=utf-8', '.png': 'image/png', '.gif': 'image/gif', '.jpg': 'image/jpeg',
	'.jpeg': 'image/jpeg', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.ico': 'image/x-icon',
	'.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.mp3': 'audio/mpeg',
	'.wav': 'audio/wav', '.ogg': 'audio/ogg',
};
const SECURITY = {'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'};

// ------------------------------------------------------------------ accés amb clau
function cookies(req) {
	const out = {};
	for (const part of (req.headers.cookie || '').split(';')) {
		const i = part.indexOf('=');
		if (i > 0) {
			try {
				out[part.slice(0, i).trim()] = decodeURIComponent(part.slice(i + 1).trim());
			} catch {}
		}
	}
	return out;
}

function sameText(a, b) {
	const x = Buffer.from(String(a)), y = Buffer.from(String(b));
	return x.length === y.length && crypto.timingSafeEqual(x, y);
}

function allowed(req) {
	return !KEY || sameText(cookies(req)[COOKIE] || '', KEY);
}

function isHttps(req) {
	return req.headers['x-forwarded-proto'] === 'https';
}

// La IP del jugador: la del túnel (cloudflared, que es connecta des d'aquest ordinador) o la del socket.
function clientIp(req) {
	const ip = (req.socket.remoteAddress || '').replace(/^::ffff:/, '');
	if (ip === '127.0.0.1' || ip === '::1') {
		const cf = req.headers['cf-connecting-ip'];
		if (cf) return String(cf).trim();
		const xff = req.headers['x-forwarded-for'];
		if (xff) return String(xff).split(',').pop().trim();
	}
	return ip;
}

// ------------------------------------------------------------------ respostes
function page(title, body, extraHead = '') {
	return '<!DOCTYPE html><html lang="ca"><head><meta charset="utf-8">' +
		'<meta name="viewport" content="width=device-width,initial-scale=1">' + extraHead +
		`<title>${title}</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:640px;margin:12vh auto;` +
		'padding:0 20px;color:#1f2328;background:#fff}p,li{color:#424a53}pre{background:#f6f8fa;padding:12px;' +
		'border-radius:8px;overflow:auto;font-size:13px}button{font:inherit;padding:4px 12px;cursor:pointer}' +
		'h2{margin-top:32px}a{color:#0969da}@media (prefers-color-scheme:dark){body{background:#0d1117;color:#e6edf3}' +
		'p,li{color:#9198a1}pre{background:#161b22}a{color:#4493f8}}</style></head><body>' + body + '</body></html>';
}

function send(res, status, html, headers = {}) {
	const body = Buffer.from(html, 'utf-8');
	res.writeHead(status, {
		...SECURITY, 'Content-Type': 'text/html; charset=utf-8', 'Content-Length': body.length,
		'Cache-Control': 'no-store', ...headers,
	});
	res.end(body);
}

function forbidden(res) {
	send(res, 403, page('Cal una invitació', '<h1>Cal l\'enllaç d\'invitació</h1>' +
		'<p>Per jugar contra l\'agent, entra amb l\'enllaç que t\'han enviat (porta <code>?clau=</code>).</p>'));
}

function notFound(res) {
	send(res, 404, page('No trobat', '<h1>No s\'ha trobat la pàgina</h1>'));
}

function serveFile(req, res, file, headers = {}) {
	fs.stat(file, (err, st) => {
		if (err || !st.isFile()) return notFound(res);
		const type = TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream';
		res.writeHead(200, {
			...SECURITY, 'Content-Type': type, 'Content-Length': st.size,
			'Cache-Control': type.startsWith('text/html') ? 'no-cache' : 'public, max-age=3600', ...headers,
		});
		if (req.method === 'HEAD') return res.end();
		fs.createReadStream(file).on('error', () => res.destroy()).pipe(res);
	});
}

// Un camí del client dins de CLIENT (mai a fora, ni fitxers ocults); null si no és vàlid.
function clientFile(pathname) {
	let p;
	try {
		p = decodeURIComponent(pathname);
	} catch {
		return null;
	}
	if (/[\0\\:]/.test(p)) return null;
	const file = path.resolve(CLIENT, '.' + path.posix.normalize('/' + p));
	if (!file.startsWith(CLIENT + path.sep)) return null;
	if (path.relative(CLIENT, file).split(path.sep).some(part => part.startsWith('.'))) return null;
	return file;
}

// ------------------------------------------------------------------ informes
function report(req, res, code) {
	const file = path.join(REPORTS, `${code}.html`);
	const headers = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow'};
	if (fs.existsSync(file)) return serveFile(req, res, file, headers);
	const err = path.join(REPORTS, `${code}.err`);
	if (fs.existsSync(err)) {
		// primera línia: "sense-torns" o "error" (agent/play_vs_human.py); la resta no es mostra
		let kind = 'error';
		try {
			kind = fs.readFileSync(err, 'utf-8').split(/\r?\n/)[0].trim();
		} catch {}
		const body = kind === 'sense-torns' ?
			'<h1>No hi ha informe d\'aquesta partida</h1><p>La partida s\'ha acabat abans del primer torn, ' +
			'i no hi ha res a analitzar.</p>' :
			'<h1>No s\'ha pogut fer l\'informe</h1><p>Hi ha hagut un problema en preparar l\'informe ' +
			'd\'aquesta partida. Avisa la persona que t\'ha convidat a la prova.</p>';
		return send(res, 200, page('Informe no disponible', body), headers);
	}
	send(res, 200, page('Preparant l\'informe…', '<h1>Preparant l\'informe de la partida…</h1>' +
		'<p>L\'informe es fa quan acaba la partida i tarda uns segons. Pots deixar aquesta pàgina oberta: ' +
		'es recarrega sola.</p>', '<meta http-equiv="refresh" content="4">'), headers);
}

// ------------------------------------------------------------------ equips de prova
function esc(text) {
	return String(text).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
}

// Els equips d'una carpeta: {id, mode, titol, especies, text}. L'identificador és el nom del fitxer.
function readTeams(dir, mode, titles = {}) {
	let names = [];
	try {
		names = fs.readdirSync(dir).filter(n => n.endsWith('.txt')).sort();
	} catch {}
	return names.map(name => {
		const id = name.slice(0, -4);
		const text = fs.readFileSync(path.join(dir, name), 'utf-8').trim();
		const especies = text.split(/\r?\n\r?\n/).map(b => b.split(/\r?\n/)[0].split(' @ ')[0].trim()).filter(Boolean);
		return {id, mode, titol: titles[id] ? titles[id].titol : '', especies, text};
	});
}

function allTeams() {
	let titles = {};
	try {
		titles = JSON.parse(fs.readFileSync(path.join(VGC_TEAMS, 'equips.json'), 'utf-8')).equips;
	} catch {}
	return [...TEAMS.flatMap(dir => readTeams(dir, 'bss')), ...readTeams(VGC_TEAMS, 'vgc', titles)];
}

function teamBlock(t) {
	const species = t.especies.join(', ');
	return `<h2>${esc(t.titol || species)}</h2>${t.titol ? `<p>${esc(species)}</p>` : ''}` +
		`<p><a class="juga" href="/jugar.html?equip=${encodeURIComponent(t.id)}">Juga amb aquest equip</a> ` +
		`<button type="button" onclick="copia(this)">Copia l'equip</button></p><pre>${esc(t.text)}</pre>`;
}

function teamsPage(res) {
	const teams = allTeams();
	const blocks = mode => teams.filter(t => t.mode === mode).map(teamBlock).join('');
	send(res, 200, page('Equips de prova', '<h1>Equips de prova</h1>' +
		'<p>Clica <b>Juga amb aquest equip</b> i comença una partida contra l\'agent: no cal fer res més.</p>' +
		'<p><a href="#individuals">Individuals (BSS)</a> · <a href="#vgc">Dobles (VGC)</a></p>' +
		'<details><summary>Fer-ho a mà, o canviar l\'equip</summary><p>Copia l\'equip i, al client, ves a ' +
		'<b>Teambuilder</b> / <b>Editor de equipos</b> → <b>New Team</b> / <b>Nuevo equipo</b> → pestanya ' +
		'<b>Import/Export</b> / <b>Importar/Exportar</b>, i enganxa\'l. Al selector de dalt, tria el format (escriu ' +
		'«M-D» per trobar-lo). Després busca l\'agent i repta\'l amb el mateix format:</p><ul>' +
		Object.values(MODES).map(m => `<li>${esc(m.nom)}: <b>${esc(m.nomFormat)}</b>, contra ${esc(m.agent)}.</li>`).join('') +
		'</ul></details>' +
		'<h1 id="individuals">Individuals (BSS)</h1>' + blocks('bss') +
		'<h1 id="vgc">Dobles (VGC)</h1><p>Els 30 equips més fets servir el desembre del 2026, recollits per ' +
		'<a href="https://openvgcengine.dev/">Hibiki (@openvgcengine)</a>.</p>' + blocks('vgc') +
		'<script>function copia(b){navigator.clipboard.writeText(b.parentNode.nextElementSibling.textContent)' +
		'.then(function(){b.textContent="Copiat!";setTimeout(function(){b.textContent="Copia l\'equip"},1500)})}</script>',
	'<style>.juga{display:inline-block;padding:6px 14px;border-radius:8px;background:#1a7f37;color:#fff;font-weight:600;' +
		'text-decoration:none}.juga:hover,.juga:focus-visible{background:#116329}</style>'));
}

function teamsJson(res) {
	send(res, 200, JSON.stringify({modes: MODES, equips: allTeams()}), {'Content-Type': 'application/json; charset=utf-8'});
}

// ------------------------------------------------------------------ servidor del joc
function forwardedHeaders(req) {
	const out = [];
	for (let i = 0; i < req.rawHeaders.length; i += 2) {
		const name = req.rawHeaders[i];
		if (name.toLowerCase() === 'x-forwarded-for') continue;
		out.push([name, req.rawHeaders[i + 1]]);
	}
	out.push(['X-Forwarded-For', clientIp(req)]);
	return out;
}

function proxyHttp(req, res) {
	const headers = {};
	for (const [name, value] of forwardedHeaders(req)) headers[name] = value;
	const up = http.request({host: GAME.host, port: GAME.port, method: req.method, path: req.url, headers}, upRes => {
		res.writeHead(upRes.statusCode, upRes.headers);
		upRes.pipe(res);
	});
	up.on('error', () => {
		if (!res.headersSent) {
			send(res, 502, page('Sense servidor', '<h1>El servidor del joc no respon</h1>' +
				'<p>A l\'ordinador del TFG, s\'engega amb <code>2_jugar_contra_agent.bat</code>.</p>'));
		} else {
			res.destroy();
		}
	});
	req.pipe(up);
}

function proxyUpgrade(req, socket, head) {
	let pathname = '';
	try {
		pathname = new URL(req.url, 'http://local').pathname;
	} catch {}
	if (!pathname.startsWith('/showdown/') || !allowed(req)) {
		socket.end('HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n');
		return;
	}
	const up = net.connect(GAME.port, GAME.host, () => {
		let raw = `${req.method} ${req.url} HTTP/1.1\r\n`;
		for (const [name, value] of forwardedHeaders(req)) raw += `${name}: ${value}\r\n`;
		up.write(raw + '\r\n');
		if (head && head.length) up.write(head);
		socket.pipe(up).pipe(socket);
	});
	const close = () => {
		socket.destroy();
		up.destroy();
	};
	up.on('error', close);
	socket.on('error', close);
	up.on('close', close);
	socket.on('close', close);
}

// ------------------------------------------------------------------ rutes
function enter(req, res, url) {
	if (!sameText(url.searchParams.get('clau') || '', KEY)) return forbidden(res);
	const cookie = `${COOKIE}=${encodeURIComponent(KEY)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000` +
		(isHttps(req) ? '; Secure' : '');
	res.writeHead(302, {...SECURITY, 'Set-Cookie': cookie, 'Location': '/jugar.html', 'Cache-Control': 'no-store'});
	res.end();
}

function handle(req, res) {
	let url;
	try {
		url = new URL(req.url, 'http://local');
	} catch {
		return notFound(res);
	}
	const p = url.pathname;
	if (p.startsWith('/showdown/')) return allowed(req) ? proxyHttp(req, res) : forbidden(res);
	if (req.method !== 'GET' && req.method !== 'HEAD') {
		return send(res, 405, page('No permès', '<h1>Mètode no permès</h1>'), {'Allow': 'GET, HEAD'});
	}
	const m = REPORT_RE.exec(p);
	if (m) return report(req, res, m[1]);
	if (KEY && url.searchParams.has('clau')) return enter(req, res, url);
	if (!allowed(req)) return forbidden(res);
	if (p === '/') {
		res.writeHead(302, {...SECURITY, 'Location': '/jugar.html', 'Cache-Control': 'no-store'});
		return res.end();
	}
	if (p === '/equips' || p === '/equips.html') return teamsPage(res);
	if (p === '/equips.json') return teamsJson(res);
	const file = clientFile(p);
	if (!file) return notFound(res);
	serveFile(req, res, file);
}

function addresses() {
	const out = [`http://localhost:${PORT}/`];
	if (HOST === '0.0.0.0') {
		for (const list of Object.values(os.networkInterfaces())) {
			for (const a of list || []) {
				if (a.family === 'IPv4' && !a.internal) out.push(`http://${a.address}:${PORT}/`);
			}
		}
	}
	return out.map(u => (KEY ? `${u}?clau=${encodeURIComponent(KEY)}` : u));
}

if (require.main === module) {
	if (!fs.existsSync(path.join(CLIENT, 'jugar.html'))) {
		console.error('Falta client/play.pokemonshowdown.com/jugar.html: genera\'l amb python tools/fer_jugar_html.py');
		process.exit(1);
	}
	const server = http.createServer(handle);
	server.on('upgrade', proxyUpgrade);
	server.on('clientError', (err, socket) => socket.destroy());
	server.on('error', err => {
		console.error(err.code === 'EADDRINUSE' ? `El port ${PORT} ja és ocupat: potser el servidor web ja és obert.` :
			`Error del servidor web: ${err.message}`);
		process.exit(1);
	});
	server.listen(PORT, HOST, () => {
		console.log(`Servidor web del TFG a ${HOST}:${PORT} (joc a ${GAME.host}:${GAME.port})`);
		for (const u of addresses()) console.log(`  ${u}`);
	});
}

module.exports = {clientFile, clientIp, cookies, sameText, REPORT_RE};
