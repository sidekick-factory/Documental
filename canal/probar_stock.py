"""Ensayo: busca una foto libre para cada detalle genérico del guion y arma una hoja de contactos."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from PIL import Image, ImageDraw
import fuentes as F, tomas as T
g = json.load(open(sys.argv[1])); sal = Path(sys.argv[2]); sal.mkdir(parents=True, exist_ok=True)
ts = T.lista_tomas(g["apertura"]) + [t for c in g["capitulos"] for t in T.lista_tomas(c)]
evitar, filas = set(), []
for t in [t for t in ts if t.get("ver") == "stock"]:
    r = F.stock(t["busca"], sal / "img", 1, evitar)
    print(("OK  " if r else "NADA") + f" «{t['busca']}» -> {r[0]['banco'] + ': ' + r[0]['titulo'][:70] if r else ''}", flush=True)
    filas.append((t["busca"], r[0]["archivo"] if r else None))
W, H = 384, 216
hoja = Image.new("RGB", (W * 6, (H + 22) * ((len(filas) + 5) // 6)), "black"); d = ImageDraw.Draw(hoja)
for i, (b, a) in enumerate(filas):
    x, y = (i % 6) * W, (i // 6) * (H + 22)
    if a:
        im = Image.open(a).convert("RGB"); im = F.encuadrar(im, ancho=W) if im.width / im.height < 1.6 else im.resize((W, H))
        hoja.paste(im.resize((W, H)), (x, y))
    d.text((x + 4, y + H + 4), b[:60], fill="white")
hoja.save(sal / "hoja.jpg", quality=85)
print(f"{sum(1 for _, a in filas if a)} de {len(filas)} con foto")
