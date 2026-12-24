"""Genera client/play.pokemonshowdown.com/jugar.html a partir del client de prova.

Canvis respecte del client de prova (testclient-new.html):
- El servidor del joc és la mateixa adreça que la pàgina: tools/servidor_web.js serveix el
  client i passa /showdown al servidor local, així que funciona igual a http://localhost:8080,
  des d'un altre ordinador de la xarxa o per un túnel https (llavors la connexió és wss://).
  Amb ?~~host:port encara es pot triar un altre servidor.
- El client de prova obté el nom d'usuari del servidor d'inicis de sessió oficial, cosa que
  falla en local. Amb `--no-security`, el servidor local accepta un nom sense token, així que
  aquesta pàgina envia `/trn` directament i no demana res al servidor oficial. Tampoc no li
  demana la sessió (upkeep) ni els equips desats al compte (getteams, cada vegada que el servidor
  envia |updateuser|): les consultes al servidor oficial es neutralitzen just després de definir-se
  (PSLoginServer, a js/client-connection.js), abans que arribi cap missatge del servidor. Abans
  sortien igualment, i el navegador les bloquejava per CORS (errors a la consola). Per la mateixa
  raó no es carrega config/testclient-key.js, la clau del client de prova del servidor oficial.
- No carrega la configuració remota de play.pokemonshowdown.com, que hi afegeix publicitat i
  scripts de seguiment de tercers (Playwire, DoubleClick, Google): fa servir la configuració
  local que el client ja porta per funcionar sense connexió. Els gràfics i les dades del
  Pokédex sí que es continuen baixant de play.pokemonshowdown.com.
- Les notícies de la portada són per jugar contra l'agent: dos botons que comencen una partida
  (individuals o dobles) amb un clic. Posen un nom si no n'hi ha, desen un equip de prova a l'editor
  d'equips i repten l'agent. Els de la pàgina /equips fan el mateix amb un equip concret, obrint
  /jugar.html?equip=vgc01. Si l'agent no hi és, ho diuen.
- Qui recarrega la pàgina a mitja partida hi torna sol. Per a això recorda el nom en aquest navegador (el
  client oficial ho fa amb la sessió del servidor d'inicis de sessió, que aquí no es fa servir) i no obre
  cap combat fins que han arribat les dades i els gràfics que el client de prova baixa a part: si no, petava
  («BattleScene is not defined»).
Cal tornar-la a generar si es recompila el client:  python tools/fer_jugar_html.py
"""

from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent / "client" / "play.pokemonshowdown.com"

REMOTE_CONFIG_OLD = '\t<script src="https://play.pokemonshowdown.com/config/config.js"></script>\n'
REMOTE_CONFIG_NEW = '\t<!-- TFG: sense la configuració remota (porta publicitat); la local és la de sota -->\n'

KEY_OLD = '\t<script src="../config/testclient-key.js"></script>\n'
KEY_NEW = '\t<!-- TFG: sense la clau del client de prova del servidor oficial (no s\'hi connecta) -->\n'

CONNECTION_OLD = '\t<script src="js/client-connection.js"></script>\n'
CONNECTION_NEW = CONNECTION_OLD + """\t<script>
\t// TFG: el servidor local no fa servir el servidor oficial d'inicis de sessió. Totes les consultes
\t// (la sessió, els equips desats al compte...) tornen buides sense sortir de l'ordinador. Va just
\t// després de definir-se PSLoginServer, abans que arribi cap missatge del servidor del joc.
\tPSLoginServer.rawQuery = function () { return Promise.resolve(null); };
\t</script>
"""

REMOTE_DATA_OLD = """\t\tfunction loadRemoteData(src) {
\t\t\tvar scriptEl = document.createElement('script');
"""
REMOTE_DATA_NEW = """\t\t// TFG: quants d'aquests fitxers falten (dades i gràfics dels combats), per no obrir cap combat abans.
\t\tvar tfgPendents = 0;
\t\t// Si s'ha recarregat la pàgina en un combat, s'aparta de l'adreça: s'hi torna quan tot és a punt.
\t\tvar tfgSala = (/^#(battle-[\\w-]+)$/.exec(location.hash) || [])[1];
\t\tif (tfgSala) history.replaceState(null, '', location.pathname + location.search);
\t\tfunction loadRemoteData(src) {
\t\t\tvar scriptEl = document.createElement('script');
\t\t\ttfgPendents++;
\t\t\tscriptEl.onload = scriptEl.onerror = function () { tfgPendents--; };
"""

SERVER_OLD = """\t\t(function() {
\t\t\tif (location.search !== '') {
\t\t\t\tvar m = /\\?~~(([^:\\/]*)(:[0-9]*)?)/.exec(location.search);
\t\t\t\tif (m) {
\t\t\t\t\tConfig.defaultserver = {
\t\t\t\t\t\tid: m[1],
\t\t\t\t\t\thost: m[2],
\t\t\t\t\t\tport: (m[3] && parseInt(m[3].substr(1))) || 8000
\t\t\t\t\t};
\t\t\t\t} else {
\t\t\t\t\talert('Unrecognised query string syntax: ' + location.search);
\t\t\t\t}
\t\t\t}
\t\t})();"""

SERVER_NEW = """\t\t// TFG: el servidor del joc és la mateixa adreça que la pàgina (tools/servidor_web.js);
\t\t// ?~~host:port en tria un altre.
\t\t(function() {
\t\t\tvar https = location.protocol === 'https:';
\t\t\tvar port = parseInt(location.port, 10) || (https ? 443 : 80);
\t\t\tvar m = /\\?~~(([^:\\/]*)(:[0-9]*)?)/.exec(location.search);
\t\t\tif (m) {
\t\t\t\tConfig.defaultserver = {id: m[1], host: m[2], port: (m[3] && parseInt(m[3].substr(1))) || 8000};
\t\t\t} else {
\t\t\t\tConfig.defaultserver = {id: 'tfg', host: location.hostname, port: port};
\t\t\t\t// el client fa servir https/wss quan el servidor té httpport
\t\t\t\tif (https) Config.defaultserver.httpport = port;
\t\t\t}
\t\t})();"""

NEWS_OLD = ('<div class="newsentry"><h4>Test client</h4><p>Welcome to the test client! You can test client changes '
            'here!</p><p>&mdash;<strong>Zarel</strong> <small class="date">on Sep 25, 2015</small></p></div>')

# Els noms dels botons del client, en anglès i en castellà: surt en l'idioma del navegador.
NEWS_NEW = ('<div class="newsentry"><h4>Juga contra l\'agent del TFG</h4>'
            '<p><button class="button big" style="margin:3px 4px 3px 0" onclick="tfgJuga(\'bss\')">'
            '<strong>Juga a individuals</strong></button> '
            '<button class="button big" style="margin:3px 0" onclick="tfgJuga(\'vgc\')">'
            '<strong>Juga a dobles (VGC)</strong></button></p>'
            '<p>La partida comença amb un clic: et posa un nom i un equip a l\'atzar. Per triar l\'equip, mira '
            '<a href="/equips" target="_blank">els de prova</a> i clica <strong>Juga amb aquest equip</strong>.</p>'
            '<p>En acabar, l\'agent et deixa al xat del combat l\'enllaç a l\'<strong>informe</strong>: com ha anat la '
            'probabilitat de guanyar, els moments clau i quines decisions podies millorar.</p>'
            '<details><summary>Jugar amb un equip teu</summary>'
            '<p>1. Tria un nom a dalt a la dreta (<strong>Choose name</strong> / <strong>Elegir nombre</strong>).</p>'
            '<p>2. <strong>Teambuilder</strong> / <strong>Editor de equipos</strong> &rarr; <strong>New Team</strong> / '
            '<strong>Nuevo equipo</strong> &rarr; pestanya <strong>Import/Export</strong> / '
            '<strong>Importar/Exportar</strong>, i hi enganxes l\'equip. Al selector de dalt, tria el format (escriu '
            '«M-D» per trobar-lo): <strong>[Gen 9 Champions] BSS Reg M-D</strong> per a individuals o '
            '<strong>[Gen 9 Champions] VGC 2026 Reg M-D</strong> per a dobles.</p>'
            '<p>3. Busca <strong>TFGAgent</strong> (individuals) o <strong>TFGAgentVGC</strong> (dobles) amb '
            '<strong>Find a user</strong> / <strong>Buscar un usuario</strong>, repta\'l (<strong>Challenge</strong> / '
            '<strong>Retar</strong>) i tria el mateix format.</p></details></div>')

# El client plega les notícies a les finestres estretes, i les instruccions no es veien.
NEWS_PANEL_OLD = '\t<script src="js/panel-mainmenu.js"></script>\n'
NEWS_PANEL_NEW = NEWS_PANEL_OLD + """\t<script>
\t// TFG: les instruccions per jugar sempre surten obertes (el client les plega a les finestres estretes)
\tNewsPanel.prototype.startNewsMinimized = function () {};
\t</script>
"""

PATCH = """
\t<script>
\tfunction tfgEspera(condicio, ms) {
\t\tvar final = Date.now() + ms;
\t\treturn new Promise(function (resolve) {
\t\t\t(function mira() {
\t\t\t\tvar valor = condicio();
\t\t\t\tif (valor || Date.now() > final) return resolve(valor);
\t\t\t\tsetTimeout(mira, 100);
\t\t\t})();
\t\t});
\t}
\t// TFG: servidor local sense seguretat -> el nom no necessita token del servidor oficial. Es recorda en
\t// aquesta pestanya i, per a les noves, en aquest navegador.
\tPS.user.changeName = function (name) {
\t\tname = this.validateName(name);
\t\tPS.send('/trn ' + name + ',0,');
\t\tthis.update({success: true});
\t\ttfgEspera(function () { return PS.user.named && PS.user.userid === toID(name); }, 5000).then(function (fet) {
\t\t\tif (!fet) return;
\t\t\ttry {
\t\t\t\tsessionStorage.setItem('tfg_nom', name);
\t\t\t\tlocalStorage.setItem('tfg_nom', name);
\t\t\t} catch (e) {}
\t\t});
\t};
\tfunction tfgConnectat() {
\t\treturn tfgEspera(function () { return PS.connection && PS.connection.connected && PS.user.name; }, 10000);
\t}
\t// Si algú amb aquest nom és al servidor ara mateix (null: el servidor no ha respost).
\tasync function tfgHiEs(nom) {
\t\tvar id = toID(nom);
\t\tdelete PS.mainmenu.userdetailsCache[id];
\t\tPS.send('/cmd userdetails ' + id);
\t\tvar dades = await tfgEspera(function () { return PS.mainmenu.userdetailsCache[id]; }, 5000);
\t\treturn dades ? !!dades.rooms : null;
\t}
\t// Si ja han arribat les dades i els gràfics dels combats.
\tfunction tfgBaixat() {
\t\treturn tfgEspera(function () { return !tfgPendents && window.BattleScene; }, 20000);
\t}
\t// En obrir o recarregar la pàgina: el nom de l'última vegada, si no és obert en una altra pestanya, i la
\t// partida que hagués quedat a mitges.
\tvar tfgTornar = (async function () {
\t\tvar nom = null;
\t\ttry { nom = sessionStorage.getItem('tfg_nom') || localStorage.getItem('tfg_nom'); } catch (e) {}
\t\tif (!await tfgConnectat()) return;
\t\tif (nom && !PS.user.named && await tfgHiEs(nom) === false) {
\t\t\tPS.user.changeName(nom);
\t\t\tawait tfgEspera(function () { return PS.user.named; }, 5000);
\t\t}
\t\tvar partida = tfgSala || PS.user.named && await tfgEspera(function () {
\t\t\treturn Object.keys(PS.mainmenu.search.games || {})[0];
\t\t}, 1500);
\t\tif (partida && await tfgBaixat()) PS.join(partida);
\t})().catch(function () {});
\t// La sessió (upkeep) ja no es demana al servidor oficial (vegeu just després de
\t// client-connection.js): aquí només es redibuixa la barra, que si no es queda a "Connecting...".
\tvar tfgQuery = PSLoginServer.query;
\tPSLoginServer.query = function (act) {
\t\tif (act !== 'upkeep') return tfgQuery.apply(this, arguments);
\t\treturn Promise.resolve(null).then(function (res) {
\t\t\tsetTimeout(function () { PS.update(); }, 0);  // si no, la barra es queda a "Connecting..."
\t\t\treturn res;
\t\t});
\t};
\t// Començar una partida amb un clic: quin = 'bss' o 'vgc' (un equip a l'atzar) o el nom d'un equip de /equips.
\tvar tfgOcupat = false;
\tasync function tfgComenca(quin) {
\t\tvar dades = await (await fetch('/equips.json')).json();
\t\tvar equips = dades.equips.filter(function (x) { return x.id === quin || x.mode === quin; });
\t\tif (!equips.length) return 'No hi ha cap equip que es digui «' + quin + '».';
\t\tvar equip = equips[Math.floor(Math.random() * equips.length)], mode = dades.modes[equip.mode];
\t\tvar agentDe = 'L\\'agent de ' + mode.nom.charAt(0).toLowerCase() + mode.nom.slice(1);
\t\tvar engega = ' A l\\'ordinador del TFG, s\\'engega amb 2_jugar_contra_agent.bat.';
\t\tif (!await tfgConnectat()) return 'El servidor del joc no respon.' + engega;
\t\tawait tfgTornar;
\t\tif (!await tfgBaixat()) return 'No s\\'han pogut baixar els gràfics dels combats: cal connexió a internet.';
\t\tif (!PS.user.named) {
\t\t\tvar nom;
\t\t\tdo nom = 'Jugador' + (100 + Math.floor(Math.random() * 900)); while (await tfgHiEs(nom));
\t\t\tPS.user.changeName(nom);
\t\t\tif (!await tfgEspera(function () { return PS.user.named; }, 5000)) {
\t\t\t\treturn 'Tria un nom amb el botó de dalt a la dreta i torna-ho a provar.';
\t\t\t}
\t\t}
\t\tif (!await tfgHiEs(mode.agent)) return agentDe + ' ara no està connectat.' + engega;
\t\t// l'equip queda a l'editor, per si el jugador el vol mirar o canviar
\t\tvar packedTeam = Teams.pack(Teams.import(equip.text));
\t\tif (!PS.teams.list.some(function (t) { return t.format === mode.format && t.packedTeam === packedTeam; })) {
\t\t\tPS.teams.push({
\t\t\t\tname: equip.id + ' - ' + equip.especies.slice(0, 2).join(' i '), format: mode.format, folder: '',
\t\t\t\tpackedTeam: packedTeam, iconCache: null, key: '', isBox: false,
\t\t\t});
\t\t\tPS.teams.save();
\t\t}
\t\tvar abans = Object.keys(PS.rooms), finestres = PS.popups.length;
\t\tPS.send('/utm ' + packedTeam);
\t\tPS.send('/challenge ' + mode.agent + ', ' + mode.format);
\t\tvar comenca = await tfgEspera(function () {
\t\t\treturn PS.popups.length > finestres || Object.keys(PS.rooms).some(function (id) {
\t\t\t\treturn id.indexOf('battle-') === 0 && abans.indexOf(id) < 0;
\t\t\t});
\t\t}, 15000);
\t\treturn comenca ? '' : agentDe + ' ja juga totes les partides que pot alhora. La teva començarà sola quan n\\'acabi una.';
\t}
\tfunction tfgJuga(quin) {
\t\tif (tfgOcupat) return;
\t\ttfgOcupat = true;
\t\ttfgComenca(quin).catch(function (error) {
\t\t\treturn 'No s\\'ha pogut començar la partida: ' + error.message;
\t\t}).then(function (avis) {
\t\t\ttfgOcupat = false;
\t\t\tif (avis) PS.alert(avis);
\t\t});
\t}
\t// al mòbil, la portada s'obre amb els botons a la vista i no amb el menú
\tsetTimeout(function () { if (PSView.narrowMode) PSView.jumpToRoom(); }, 300);
\t// els botons de la pàgina d'equips obren /jugar.html?equip=...; en recarregar no es torna a reptar
\t(function () {
\t\tvar m = /[?&]equip=([\\w-]+)/.exec(location.search);
\t\tif (!m) return;
\t\thistory.replaceState(null, '', location.pathname);
\t\ttfgJuga(m[1]);
\t})();
\t// per si de cas: al cap d'un moment, que surti el botó per triar nom
\tsetTimeout(function () {
\t\tif (PS.user.initializing) {
\t\t\tPS.user.initializing = false;
\t\t\tPS.user.update(null);
\t\t}
\t\tPS.update();
\t}, 1500);
\t</script>
</body></html>"""


def build(template: str) -> str:
    for old, new in ((REMOTE_CONFIG_OLD, REMOTE_CONFIG_NEW), (KEY_OLD, KEY_NEW), (CONNECTION_OLD, CONNECTION_NEW),
                     (NEWS_PANEL_OLD, NEWS_PANEL_NEW), (REMOTE_DATA_OLD, REMOTE_DATA_NEW), (SERVER_OLD, SERVER_NEW), (NEWS_OLD, NEWS_NEW), ("</body></html>", PATCH)):
        if template.count(old) != 1:
            raise SystemExit(f"El client de prova ha canviat: no hi trobo {old[:60]!r}")
        template = template.replace(old, new, 1)
    return template


if __name__ == "__main__":
    html = build((CLIENT / "testclient-new.html").read_text(encoding="utf-8"))
    (CLIENT / "jugar.html").write_text(html, encoding="utf-8")
    print(f"Generat {CLIENT / 'jugar.html'}")
