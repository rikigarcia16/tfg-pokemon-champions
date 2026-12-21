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
- Les notícies de la portada són les instruccions per jugar contra l'agent.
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

# Els noms dels botons, en anglès i en castellà: el client surt en l'idioma del navegador.
NEWS_NEW = ('<div class="newsentry"><h4>Juga contra l\'agent del TFG</h4>'
            '<p>1. Tria un nom amb el botó de dalt a la dreta (<strong>Choose name</strong> / '
            '<strong>Elegir nombre</strong>).</p>'
            '<p>2. Prepara un equip: <strong>Teambuilder</strong> / <strong>Editor de equipos</strong> &rarr; '
            '<strong>New Team</strong> / <strong>Nuevo equipo</strong> &rarr; pestanya <strong>Import/Export</strong> '
            '/ <strong>Importar/Exportar</strong>, i hi enganxes l\'equip. Al selector de dalt, tria el format '
            '<strong>[Gen 9 Champions] BSS Reg M-D</strong> (escriu «M-D» per trobar-lo). Si no en tens cap, '
            'copia\'n un de la pàgina <a href="/equips" target="_blank">d\'equips de prova</a>.</p>'
            '<p>3. Busca <strong>TFGAgent</strong> (<strong>Find a user</strong> / <strong>Buscar un usuario</strong>), '
            'repta\'l (<strong>Challenge</strong> / <strong>Retar</strong>) i tria el mateix format.</p>'
            '<p>En començar i en acabar la partida, l\'agent et deixa al xat del combat l\'enllaç a l\'informe: '
            'com ha anat la probabilitat de guanyar, els moments clau i quines decisions podies millorar. '
            'Estarà a punt uns segons després d\'acabar.</p></div>')

PATCH = """
\t<script>
\t// TFG: servidor local sense seguretat -> el nom no necessita token del servidor oficial
\tPS.user.changeName = function (name) {
\t\tname = this.validateName(name);
\t\tPS.send('/trn ' + name + ',0,');
\t\tthis.update({success: true});
\t};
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
                     (SERVER_OLD, SERVER_NEW), (NEWS_OLD, NEWS_NEW), ("</body></html>", PATCH)):
        if template.count(old) != 1:
            raise SystemExit(f"El client de prova ha canviat: no hi trobo {old[:60]!r}")
        template = template.replace(old, new, 1)
    return template


if __name__ == "__main__":
    html = build((CLIENT / "testclient-new.html").read_text(encoding="utf-8"))
    (CLIENT / "jugar.html").write_text(html, encoding="utf-8")
    print(f"Generat {CLIENT / 'jugar.html'}")
