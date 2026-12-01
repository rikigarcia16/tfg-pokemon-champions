"""Converteix pàgines de memoria/Memoria-TFG.pdf a PNG per revisar-les.

Ús: .venv\\Scripts\\python.exe memoria/font/previsualitzar.py 1 2 5      (pàgines, des d'1)
    .venv\\Scripts\\python.exe memoria/font/previsualitzar.py all
"""

import sys
from pathlib import Path

import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[2]
pdf = pdfium.PdfDocument(str(ROOT / "memoria" / "Memoria-TFG.pdf"))
out = ROOT / "memoria" / "previsualitzacio"
out.mkdir(exist_ok=True)
pages = range(1, len(pdf) + 1) if sys.argv[1:] == ["all"] else [int(a) for a in sys.argv[1:]]
print(len(pdf), "pàgines")
for n in pages:
    pdf[n - 1].render(scale=1.1).to_pil().save(out / f"p{n:02d}.png")
print("imatges a", out)
