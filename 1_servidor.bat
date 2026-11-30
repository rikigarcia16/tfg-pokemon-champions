@echo off
rem Engega el servidor local de Pokemon Showdown al port 8000
rem El Node portable va al PATH perque el servidor crida "node build" quan s'ha de recompilar
set "PATH=%~dp0tools\node-v22.11.0-win-x64;%PATH%"
cd /d "%~dp0showdown"
node pokemon-showdown start --no-security 8000
