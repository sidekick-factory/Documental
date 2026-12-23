"""Prueba la búsqueda de imágenes con las escenas de un guion, sin armar video. Dice cuántas imágenes reales salieron
por escena, de qué tamaño, y por qué fallaron las otras.

    python canal/probar_imagenes.py <guion.json>
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import imagenes as I  # noqa: E402

g = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
escenas = list(g["apertura"].get("escenas", [])) + [e for c in g["capitulos"] for e in c["escenas"]]
reales, total, grandes, vistas = 0, 0, 0, set()
with tempfile.TemporaryDirectory() as d:
    for e in escenas:
        rs = I.buscar_varias(e["busqueda"], Path(d), e["texto"], 3, vistas)
        buenas = [r for r in rs if not r.get("tarjeta")]
        vistas.update(r["url"] for r in buenas)
        reales += bool(buenas)
        total += len(buenas)
        grandes += sum(1 for r in buenas if r.get("ancho", 0) >= I.ANCHO_BUENO)
        print(("FOTO   " if buenas else "TARJETA"), e["busqueda"], "->", len(buenas), "imágenes",
              [r.get("ancho") for r in buenas], flush=True)
print(f"\n{reales} de {len(escenas)} escenas con imagen real; {total} imágenes en total, {grandes} de {I.ANCHO_BUENO} px o más")
