@echo off
rem Engega el servidor local de Pokemon Showdown al port 8000
rem El Node portable va al PATH perque el servidor crida "node build" quan s'ha de recompilar
set "PATH=%~dp0tools\node-v22.11.0-win-x64;%PATH%"
rem Extensio del TFG: desa els equips dels combats de TFGAgent per a l'informe de partida
copy /y "%~dp0tools\showdown\tfg-equips.ts" "%~dp0showdown\server\chat-plugins\tfg-equips.ts" > nul
cd /d "%~dp0showdown"
node pokemon-showdown start --no-security 8000
