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
    """El autor como texto de una línea: sin HTML, sin saltos y sin la frase repetida que a veces trae Wikimedia (pura)."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()
    t = re.sub(r"^(.{4,}?) ?\1$", r"\1", t)
    return t[:80] or "Autor desconocido"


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
    out = [busqueda]   # (sin «filetype:»: Wikimedia se satura menos; las que no son fotos se descartan después)
    for n in (3, 2):
        if len(ps) > n:
            out.append(" ".join(ps[:n]))
    return list(dict.fromkeys(out))


AJENAS = re.compile(r"\.(djvu|pdf)$|Kepler[- ]?\d|^PIA\d|NASA|[Cc]onfused|[Ff]alsely|[Mm]isidentified|exoplanet|Kepler[- ]?(space|telescope|mission)|\d{4}-\d\d-\d\d", re.I)   # el telescopio Kepler y fotos actuales


ANCHO_BUENO, ANCHO_MIN = 1500, 1000   # desde 1500 px se puede hacer zoom sin que se note; menos de 1000 se ve borroso


def _paginas(busqueda: str) -> tuple[list[dict], int]:
    """Resultados de Wikimedia y en qué intento salieron (0 = la búsqueda completa; más = simplificada, menos fiable)."""
    import requests
    import sys
    paginas, nivel = [], 0
    if busqueda.startswith("File:"):   # un archivo exacto de Commons (retratos y documentos clave: sin sorpresas)
        try:
            j = requests.get(API, headers=AGENTE, timeout=30, params={
                "action": "query", "format": "json", "titles": busqueda, "prop": "imageinfo",
                "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 2600}).json()
            return [p for p in (j.get("query") or {}).get("pages", {}).values() if p.get("imageinfo")], 0
        except Exception as e:
            print(f"[imagenes] «{busqueda}»: no se pudo leer ({type(e).__name__})", file=sys.stderr)
            return [], 0
    for nivel, q in enumerate(intentos(busqueda)):
        paginas = []
        for vez in range(4):   # Wikimedia a veces dice «búsqueda muy ocupada»: se espera cada vez más y se reintenta
            try:
                r = requests.get(API, headers=AGENTE, timeout=30, params={
                    "action": "query", "format": "json", "generator": "search", "gsrsearch": q,
                    "gsrnamespace": 6, "gsrlimit": 15, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 2600})
                j = r.json()
                if r.status_code == 429 or "error" in j:
                    err = j.get("error") or {}
                    raise RuntimeError(f"{r.status_code} {err.get('code', '')} {str(err.get('info', ''))[:120]}")
                paginas = sorted((j.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
                break
            except Exception as e:
                print(f"[imagenes] «{q}»: la búsqueda falló ({type(e).__name__} {e}), intento {vez + 1}", file=sys.stderr)
                time.sleep(6 * (vez + 1) ** 2)
        time.sleep(1.0)
        paginas = [p for p in paginas if not AJENAS.search(p.get("title", "")) and
                   ((p.get("imageinfo") or [{}])[0].get("mime", "image/jpeg") or "").startswith("image/") and
                   not (p.get("imageinfo") or [{}])[0].get("mime", "").endswith(("svg+xml", "gif"))]
        if paginas:
            break
    return paginas, nivel


def elegir(paginas: list[dict], cuantas: int, evitar: set, minimo: int = 800) -> tuple[list[dict], list[str]]:
    """De los resultados, las libres y más grandes primero (pero sin perder el orden de relevancia entre las grandes).
    Las de menos de ANCHO_MIN solo entran si no hay ninguna otra (pura)."""
    libres, motivos = [], []
    for p in paginas:
        ii = (p.get("imageinfo") or [{}])[0]
        if not es_libre(ii.get("extmetadata") or {}):
            motivos.append("licencia " + ((ii.get("extmetadata") or {}).get("LicenseShortName") or {}).get("value", "?")[:20])
            continue
        if ii.get("descriptionurl") in evitar:
            continue
        if ii.get("width", 0) < minimo:
            motivos.append("chica")
            continue
        libres.append(p)
    grandes = [p for p in libres if (p.get("imageinfo") or [{}])[0].get("width", 0) >= ANCHO_BUENO]
    medias = [p for p in libres if ANCHO_MIN <= (p.get("imageinfo") or [{}])[0].get("width", 0) < ANCHO_BUENO]
    chicas = [p for p in libres if (p.get("imageinfo") or [{}])[0].get("width", 0) < ANCHO_MIN]
    elegidas = (grandes + medias)[:cuantas] or chicas[:1]
    return elegidas, motivos


GENERICAS = {"portrait", "woodcut", "holzschnitt", "engraving", "title", "page", "diagram", "model", "century", "16th",
             "17th", "with", "from", "drawings", "drawing", "old", "file", "jpg", "png"}


def relacionada(busqueda: str, titulo: str) -> bool:
    """¿El archivo tiene que ver con lo buscado? Comparte al menos una palabra con significado (pura)."""
    import unicodedata
    def palabras(t):
        t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
        return {w for w in re.findall(r"[a-z]{4,}", t) if w not in GENERICAS}
    q = palabras(busqueda)
    return not q or bool(q & palabras(titulo))


def buscar_varias(busqueda: str, carpeta: Path, texto_tarjeta: str = "", cuantas: int = 3, evitar: set | None = None) -> list[dict]:
    """Hasta `cuantas` imágenes distintas para una escena (más imágenes = más cambios en pantalla). Si no hay ninguna,
    una tarjeta con la frase. Cada una: {"archivo", "titulo", "autor", "licencia", "url", "ancho"}."""
    base = nombre(busqueda + texto_tarjeta)[:-4]
    if os.environ.get("IMAGENES") == "prueba" or not busqueda:
        return [tarjeta(texto_tarjeta or busqueda, carpeta / f"{base}.jpg")]
    import requests
    import sys
    paginas, nivel = _paginas(busqueda)
    exacta = busqueda.startswith("File:")
    if not exacta:   # un resultado que no comparte ninguna palabra con lo buscado es casi siempre otra cosa
        paginas = [p for p in paginas if relacionada(busqueda, p.get("title", ""))]
    # con la búsqueda simplificada los resultados se alejan del tema: solo se toma el primero
    # (un archivo exacto se puede repetir: se eligió a mano, como el retrato de la persona)
    # un archivo exacto elegido a mano entra aunque sea chico (se muestra como copia sobre la mesa, no a pantalla completa)
    elegidas, motivos = elegir(paginas, cuantas if nivel == 0 else 1, set() if exacta else (evitar or set()),
                               minimo=300 if exacta else 800)
    out = []
    for k, p in enumerate(elegidas):
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        try:
            rr = requests.get(ii.get("thumburl") or ii["url"], headers=AGENTE, timeout=60)
            rr.raise_for_status()
            img = Image.open(io.BytesIO(rr.content)).convert("RGB")
        except Exception as e:
            motivos.append(f"bajada {type(e).__name__}")
            continue
        img.thumbnail((2800, 2800))
        destino = carpeta / f"{base}-{k}.jpg"
        destino.parent.mkdir(parents=True, exist_ok=True)
        img.save(destino, quality=93)
        out.append({"archivo": str(destino), "titulo": p.get("title", "").replace("File:", ""),
                    "autor": limpiar((meta.get("Artist") or {}).get("value")),
                    "licencia": (meta.get("LicenseShortName") or {}).get("value", "Dominio público"),
                    "url": ii.get("descriptionurl", ""), "ancho": ii.get("width", 0)})
    if not out:
        print(f"[imagenes] «{busqueda}»: {len(paginas)} resultados, ninguno sirvió: {', '.join(motivos[:6]) or 'sin resultados'}", file=sys.stderr)
        return [tarjeta(texto_tarjeta or busqueda, carpeta / f"{base}.jpg")]
    return out


def buscar(busqueda: str, destino: Path, texto_tarjeta: str = "") -> dict:
    """Una sola imagen (la miniatura y la prueba de imágenes la usan)."""
    r = buscar_varias(busqueda, destino.parent, texto_tarjeta, 1)[0]
    if Path(r["archivo"]) != destino:
        destino.parent.mkdir(parents=True, exist_ok=True)
        Path(r["archivo"]).replace(destino)
        r["archivo"] = str(destino)
    return r


def nombre(busqueda: str) -> str:
    return hashlib.sha1(busqueda.encode()).hexdigest()[:12] + ".jpg"
