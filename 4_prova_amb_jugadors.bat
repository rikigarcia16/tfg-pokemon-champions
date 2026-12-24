@echo off
rem Prova amb jugadors: engega tot el que cal (els servidors, amb clau d'invitacio, el tunel i els
rem dos agents) i escriu l'enllac per als jugadors. Sense opcions fa servir el tunel de Cloudflare;
rem amb --lan, nomes la xarxa local; amb --local, nomes aquest ordinador (per provar-ho).
rem Vegeu prova_jugadors\protocol.md
title TFG Pokemon - prova amb jugadors (tanca aquesta finestra per acabar)
chcp 65001 > nul
cd /d "%~dp0"
if "%~1"=="" (set "OPCIONS=--tunel") else (set "OPCIONS=%*")
".venv\Scripts\python.exe" -m agent.prova_jugadors %OPCIONS%
pause
