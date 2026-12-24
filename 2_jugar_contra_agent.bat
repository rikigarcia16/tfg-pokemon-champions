@echo off
rem Jugar contra l'agent al navegador, a individuals o a dobles (VGC). Engega tot el que cal (el
rem servidor del joc, el servidor web i els dos agents) i obre la pagina. Per acabar, tanca la finestra.
title TFG Pokemon - tanca aquesta finestra per acabar
chcp 65001 > nul
cd /d "%~dp0"
".venv\Scripts\python.exe" -m agent.jugar %*
pause
