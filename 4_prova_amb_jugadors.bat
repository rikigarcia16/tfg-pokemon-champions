@echo off
rem Prova amb jugadors: servidor web amb clau d'invitacio, tunel i agent
rem (cal tenir 1_servidor.bat obert). Sense opcions fa servir el tunel de Cloudflare;
rem amb --lan, nomes la xarxa local; amb --local, nomes aquest ordinador (per provar-ho).
rem Vegeu prova_jugadors\protocol.md
chcp 65001 > nul
cd /d "%~dp0"
if "%~1"=="" (set "OPCIONS=--tunel") else (set "OPCIONS=%*")
".venv\Scripts\python.exe" -m agent.prova_jugadors %OPCIONS%
pause
