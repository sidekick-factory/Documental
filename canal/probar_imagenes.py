"""Prueba la búsqueda de imágenes con las escenas de un guion, sin armar video. Dice cuántas salieron reales y por qué fallaron las otras.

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
reales = 0
with tempfile.TemporaryDirectory() as d:
    for e in escenas:
        r = I.buscar(e["busqueda"], Path(d) / I.nombre(e["busqueda"]), e["texto"])
        ok = not r.get("tarjeta")
        reales += ok
        print(("FOTO   " if ok else "TARJETA"), e["busqueda"], "->", r.get("titulo", "")[:60], flush=True)
print(f"\n{reales} de {len(escenas)} escenas con imagen real")
