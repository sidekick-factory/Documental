"""Imágenes de cada escena: primero de dominio público en Wikimedia Commons (con su crédito); si no hay, una tarjeta
con la frase sobre fondo oscuro. Nunca IA sin tu «sí» (cuesta).

buscar(busqueda, destino, texto_tarjeta) -> {"archivo", "titulo", "autor", "licencia", "url"} | tarjeta
Con IMAGENES=prueba no usa la red: siempre tarjeta.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

API = "https://commons.wikimedia.org/w/api.php"
AGENTE = {"User-Agent": "fabrica-documental/1.1 (https://github.com/sidekick-factory/documental; videos educativos)"}
LIBRES = re.compile(r"public domain|^pd\b|cc0", re.I)   # solo dominio público y CC0: sin condiciones para un video
FUENTE = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"


def es_libre(meta: dict) -> bool:
    lic = (meta.get("LicenseShortName") or {}).get("value", "") + " " + (meta.get("License") or {}).get("value", "")
    return bool(LIBRES.search(lic.strip()))


def limpiar(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "").strip()[:80] or "Autor desconocido"


def tarjeta(texto: str, destino: Path, ancho=1920, alto=1080) -> dict:
    """Fondo sepia oscuro con la frase en el medio (pura, sin red)."""
    img = Image.new("RGB", (ancho, alto), (28, 22, 16))
    d = ImageDraw.Draw(img)
    for y in range(alto):  # degradé suave
        c = int(28 + 22 * (1 - abs(y - alto / 2) / (alto / 2)))
        d.line([(0, y), (ancho, y)], fill=(c, int(c * 0.8), int(c * 0.6)))
    f = ImageFont.truetype(FUENTE, int(alto * 0.055))
    lineas, linea = [], ""
    for p in (texto or "").split():
        prueba = (linea + " " + p).strip()
        if d.textlength(prueba, font=f) > ancho * 0.78 and linea:
            lineas.append(linea)
            linea = p
        else:
            linea = prueba
    if linea:
        lineas.append(linea)
    lineas = lineas[:5]
    alto_l = int(alto * 0.075)
    y = (alto - alto_l * len(lineas)) // 2
    for l in lineas:
        d.text(((ancho - d.textlength(l, font=f)) / 2, y), l, font=f, fill=(236, 224, 200))
        y += alto_l
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, quality=92)
    return {"archivo": str(destino), "titulo": "", "autor": "", "licencia": "", "url": "", "tarjeta": True}


def intentos(busqueda: str) -> list[str]:
    """De la búsqueda más precisa a la más simple: Wikimedia exige todas las palabras, así que se van soltando (pura)."""
    ps = busqueda.split()
    out = [busqueda + " filetype:bitmap", busqueda]
    for n in (3, 2):
        if len(ps) > n:
            out.append(" ".join(ps[:n]) + " filetype:bitmap")
    return list(dict.fromkeys(out))


AJENAS = re.compile(r"\.(djvu|pdf)$|Kepler[- ]?\d|^PIA\d|NASA|[Cc]onfused|[Ff]alsely|[Mm]isidentified|exoplanet|Kepler[- ]?(space|telescope|mission)|\d{4}-\d\d-\d\d", re.I)   # el telescopio Kepler y fotos actuales


def buscar(busqueda: str, destino: Path, texto_tarjeta: str = "") -> dict:
    if os.environ.get("IMAGENES") == "prueba" or not busqueda:
        return tarjeta(texto_tarjeta or busqueda, destino)
    import requests
    import sys
    paginas = []
    for q in intentos(busqueda):
        paginas = []
        for vez in range(3):   # Wikimedia a veces corta por muchas consultas seguidas: se espera y se reintenta
            try:
                r = requests.get(API, headers=AGENTE, timeout=30, params={
                    "action": "query", "format": "json", "generator": "search", "gsrsearch": q,
                    "gsrnamespace": 6, "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 2200})
                j = r.json()
                if r.status_code == 429 or "error" in j:
                    raise RuntimeError(str(r.status_code))
                paginas = sorted((j.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
                break
            except Exception as e:
                print(f"[imagenes] «{q}»: la búsqueda falló ({type(e).__name__} {e}), intento {vez + 1}", file=sys.stderr)
                time.sleep(3 * (vez + 1))
        time.sleep(0.4)
        paginas = [p for p in paginas if not AJENAS.search(p.get("title", "")) and
                   ((p.get("imageinfo") or [{}])[0].get("mime", "image/jpeg") or "").startswith("image/") and
                   not (p.get("imageinfo") or [{}])[0].get("mime", "").endswith(("svg+xml", "gif"))]
        if paginas:
            break
    motivos = []
    for p in paginas:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        if not es_libre(meta):
            motivos.append("licencia " + (meta.get("LicenseShortName") or {}).get("value", "?")[:20])
            continue
        if ii.get("width", 0) < 800:
            motivos.append("chica")
            continue
        try:
            rr = requests.get(ii.get("thumburl") or ii["url"], headers=AGENTE, timeout=60)
            rr.raise_for_status()
            img = Image.open(io.BytesIO(rr.content)).convert("RGB")
        except Exception as e:
            motivos.append(f"bajada {type(e).__name__} {getattr(locals().get('rr'), 'status_code', '')}")
            continue
        img.thumbnail((2400, 2400))
        destino.parent.mkdir(parents=True, exist_ok=True)
        img.save(destino, quality=92)
        return {"archivo": str(destino), "titulo": p.get("title", "").replace("File:", ""),
                "autor": limpiar((meta.get("Artist") or {}).get("value")),
                "licencia": (meta.get("LicenseShortName") or {}).get("value", "Dominio público"),
                "url": ii.get("descriptionurl", "")}
    print(f"[imagenes] «{busqueda}»: {len(paginas)} resultados, ninguno sirvió: {', '.join(motivos[:6]) or 'sin resultados'}", file=sys.stderr)
    return tarjeta(texto_tarjeta or busqueda, destino)


def nombre(busqueda: str) -> str:
    return hashlib.sha1(busqueda.encode()).hexdigest()[:12] + ".jpg"
