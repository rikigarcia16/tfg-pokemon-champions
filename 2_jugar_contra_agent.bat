@echo off
rem Jugar contra l'agent al navegador (cal tenir 1_servidor.bat obert)
chcp 65001 > nul
cd /d "%~dp0"
rem Servidor web del TFG al port 8080: client de Showdown, informes i connexio al joc
start "Servidor web (no tancar)" /min "tools\node-v22.11.0-win-x64\node.exe" tools\servidor_web.js
timeout /t 2 > nul
start "" "http://localhost:8080/"
echo Al navegador: tria un nom, carrega un equip i repta TFGAgent
echo al format [Gen 9 Champions] BSS Reg M-D. Les decisions surten aqui.
echo En acabar cada combat, l'agent deixa al xat l'enllac a l'informe i l'obre aqui.
".venv\Scripts\python.exe" -m agent.play_vs_human --team equip_a --battles 10
pause
