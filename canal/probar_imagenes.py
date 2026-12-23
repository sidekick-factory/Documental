"""Prueba de dónde sale la imagen de cada toma de un guion, sin armar video: real (Wikimedia), foto libre (Pexels o
Pixabay), escena con IA (Cloudflare) o tarjeta. Dice qué falló. Con SIN_IA=1 no gasta cupo de IA (las escenas se
cuentan como pendientes).

    python canal/probar_imagenes.py <guion.json>
"""
import collections
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fuentes as F  # noqa: E402
import tomas as T  # noqa: E402

g = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
todas = T.lista_tomas(g["apertura"]) + [t for c in g.get("capitulos", []) for t in T.lista_tomas(c)]
if os.environ.get("SIN_IA") not in (None, "", "0"):
    os.environ.pop("CF_ACCOUNT_ID", None)
print(f"Claves: Pexels {'sí' if os.environ.get('PEXELS_API_KEY') else 'no'} · Pixabay {'sí' if os.environ.get('PIXABAY_API_KEY') else 'no'}"
      f" · Cloudflare {'sí' if F.ia_disponible() else 'no'}", flush=True)
cuenta, vistas = collections.Counter(), set()
with tempfile.TemporaryDirectory() as d:
    for k, t in enumerate(todas, 1):
        if t["ver"] == "cita" or (os.environ.get("SOLO_REALES") and t["ver"] not in ("real", "frase")):
            cuenta[t["ver"]] += 1
            continue
        rs = T.resolver(t, 1, Path(d), vistas, g.get("epoca", ""))
        de = rs[0].get("fuente", "real") if rs else "sin imagen"
        cuenta[f"{t['ver']}->{de}"] += 1
        print(f"{k:3d} {t['ver']:6s} -> {de:8s} {rs[0].get('como', '') if rs else '':8s} {(t.get('busca') or t.get('pide') or '')[:50]:50s} = {(rs[0].get('titulo') or '')[:70] if rs else ''}", flush=True)
print("\n" + "\n".join(f"{k}: {v}" for k, v in sorted(cuenta.items())))
print("IA:", F.estado_ia())
