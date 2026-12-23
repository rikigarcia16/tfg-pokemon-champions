"""Dades de combats reals, model de probabilitat de guanyar, simulador i informe de partida."""

import os

# numpy i scipy reserven memòria per a tots els fils del processador encara que no els facin servir: amb 24
# fils, cada procés en reservava 1,6 GB i se n'aprofitaven 0,2. Amb molts processos alhora, Windows es quedava
# sense memòria virtual (WinError 1455). Les operacions d'aquí són petites i amb un fil van igual de ràpid.
# S'ha de dir abans d'importar numpy, i per això és aquí.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
