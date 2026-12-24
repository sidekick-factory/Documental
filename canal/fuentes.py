"""Las otras fuentes de imágenes, además de Wikimedia (imagenes.py). Todas gratis:

    stock(busqueda, carpeta, cuantas, evitar)  fotos libres de Pexels (y de Pixabay si hay clave): velas, plumas,
                                               cielos, manos, libros… lo genérico que no tiene foto histórica.
    ia(pedido, destino, estilo)                una escena recreada con IA (FLUX.1 schnell en Cloudflare Workers AI),
                                               solo para lo que no tiene ninguna imagen real. Cupo gratis por día.

Las claves las pone Stephano como secretos del repositorio (nunca en el código):
    PEXELS_API_KEY, PIXABAY_API_KEY (opcional), CF_ACCOUNT_ID, CF_API_TOKEN
Sin clave, cada fuente devuelve [] / None y la escena usa la siguiente opción. IA_MAX limita las escenas con IA de una
producción (el cupo gratis de Cloudflare alcanza para unas 170 por día).
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image, ImageFilter

AGENTE = {"User-Agent": "fabrica-documental/2.0 (https://github.com/sidekick-factory/documental; videos educativos)"}
MODELO_IA = "@cf/black-forest-labs/flux-1-schnell"
ESTILO_IA = ("sepia-toned vintage photograph, cinematic, dramatic natural light, film grain, realistic, historically "
             "accurate clothing and setting, no text, no letters, no watermark, wide shot with the subject in the middle band")
_ia = {"hechas": 0, "apagada": False, "motivo": ""}


def _hash(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:12]


def _guardar(datos: bytes, destino: Path, lado=2800) -> Path:
    img = Image.open(io.BytesIO(datos)).convert("RGB")
    img.thumbnail((lado, lado))
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, quality=93)
    return destino


# ------------------------------------------------------------------ fotos libres
def _pexels(q: str, n: int) -> list[dict]:
    import requests
    r = requests.get("https://api.pexels.com/v1/search", timeout=30, headers={**AGENTE, "Authorization": os.environ["PEXELS_API_KEY"]},
                     params={"query": q, "per_page": max(n * 3, 8), "orientation": "landscape"})
    r.raise_for_status()
    out = []
    for f in r.json().get("photos", []):
        if f.get("width", 0) < 1600:
            continue
        out.append({"bajar": f["src"]["original"] + "?auto=compress&cs=tinysrgb&w=2600",
                    "titulo": f"Foto de {f.get('photographer', 'autor')} en Pexels", "autor": f.get("photographer", ""),
                    "licencia": "Licencia de Pexels", "url": f.get("url", ""), "banco": "Pexels"})
    return out


def _pixabay(q: str, n: int) -> list[dict]:
    import requests
    r = requests.get("https://pixabay.com/api/", timeout=30, headers=AGENTE,
                     params={"key": os.environ["PIXABAY_API_KEY"], "q": q[:100], "image_type": "photo", "orientation": "horizontal",
                             "min_width": 1600, "safesearch": "true", "per_page": max(n * 3, 8)})
    r.raise_for_status()
    return [{"bajar": h.get("largeImageURL"), "titulo": f"Imagen de {h.get('user', 'autor')} en Pixabay", "autor": h.get("user", ""),
             "licencia": "Licencia de Pixabay", "url": h.get("pageURL", ""), "banco": "Pixabay"} for h in r.json().get("hits", [])]


ESPACIO = re.compile(r"\b(planet|planets|moon|mars|saturn|mercury|earth|comet|eclipse|milky|stars?|solar|sun|orbit|space|galaxy)\b", re.I)
_ov = {"ultima": 0.0}


def _nasa(q: str, n: int) -> list[dict]:
    """Fotos de la NASA (dominio público, sin clave). Solo para cielo y espacio."""
    if not ESPACIO.search(q):
        return []
    import requests
    r = requests.get("https://images-api.nasa.gov/search", timeout=30, headers=AGENTE, params={"q": q, "media_type": "image"})
    r.raise_for_status()
    out = []
    for it in r.json().get("collection", {}).get("items", [])[: n * 4]:
        d = (it.get("data") or [{}])[0]
        href = next((l.get("href") for l in it.get("links", []) if l.get("rel") == "preview"), "")
        if not href:
            continue
        out.append({"bajar": href.replace("~thumb.jpg", "~large.jpg"), "titulo": d.get("title", "Imagen de la NASA"),
                    "autor": "NASA", "licencia": "Dominio público (NASA)", "url": f"https://images.nasa.gov/details/{d.get('nasa_id', '')}",
                    "banco": "NASA", "respaldo": href})
    return out


def _openverse(q: str, n: int) -> list[dict]:
    """Openverse: fotos con licencia CC0 o dominio público, sin clave (pide sin apuro: tiene límite por minuto)."""
    import requests
    for vez in range(4):
        espera = 13 - (time.time() - _ov["ultima"])
        if espera > 0:
            time.sleep(espera)
        _ov["ultima"] = time.time()
        r = requests.get("https://api.openverse.org/v1/images/", timeout=40, headers=AGENTE,
                         params={"q": q, "license": "cc0,pdm", "aspect_ratio": "wide", "size": "large", "mature": "false",
                                 "page_size": max(n * 4, 8)})
        if r.status_code == 429:
            time.sleep(30 * (vez + 1))
            continue
        r.raise_for_status()
        return [{"bajar": h["url"], "titulo": h.get("title") or "Foto libre", "autor": h.get("creator") or "",
                 "licencia": "CC0" if h.get("license") == "cc0" else "Dominio público",
                 "url": h.get("foreign_landing_url") or h["url"], "banco": f"Openverse ({h.get('source', '')})"}
                for h in r.json().get("results", []) if (h.get("width") or 0) >= 1400 and h.get("url")]
    return []


def stock(busqueda: str, carpeta: Path, cuantas: int = 1, evitar: set | None = None) -> list[dict]:
    """Hasta `cuantas` fotos libres para una búsqueda en inglés. [] si no hay clave o no hay resultados."""
    if not busqueda or os.environ.get("IMAGENES") == "prueba":
        return []
    import requests
    m = re.fullmatch(r"pexels:(\d+)", busqueda.strip())
    if m:   # foto de Pexels elegida a mano para esta frase: se baja directo, sin clave
        pid = m.group(1)
        url = f"https://www.pexels.com/photo/{pid}/"
        if evitar is not None and url in evitar:
            return []
        try:
            for ext in ("jpeg", "png", "jpg"):   # algunas fotos están guardadas como png
                rr = requests.get(f"https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.{ext}?auto=compress&cs=tinysrgb&w=2600",
                                  headers=AGENTE, timeout=60)
                if rr.status_code != 404:
                    break
            rr.raise_for_status()
            if evitar is not None:
                evitar.add(url)
            return [{"archivo": str(_guardar(rr.content, carpeta / f"s-pexels-{pid}.jpg")), "titulo": "Foto de Pexels",
                     "autor": "", "licencia": "Licencia de Pexels", "url": url, "banco": "Pexels"}]
        except Exception as e:
            print(f"[stock] Pexels {pid}: no se pudo bajar ({type(e).__name__} {str(e)[:100]})", file=sys.stderr)
            return []
    evitar = evitar if evitar is not None else set()
    candidatas = []
    for clave, f in (("PEXELS_API_KEY", _pexels), ("PIXABAY_API_KEY", _pixabay), ("FOTOS_LIBRES", _nasa), ("FOTOS_LIBRES", _openverse)):
        if (clave and not os.environ.get(clave)) or len(candidatas) >= cuantas:
            continue
        try:
            candidatas += [c for c in f(busqueda, cuantas) if c["url"] not in evitar]
        except Exception as e:
            print(f"[stock] «{busqueda}»: {f.__name__[1:]} falló ({type(e).__name__} {str(e)[:100]})", file=sys.stderr)
    out = []
    for c in candidatas:
        if len(out) >= cuantas:
            break
        try:
            rr = requests.get(c["bajar"], headers=AGENTE, timeout=60)
            if rr.status_code == 404 and c.get("respaldo"):
                rr = requests.get(c["respaldo"].replace("~thumb.jpg", "~medium.jpg"), headers=AGENTE, timeout=60)
            rr.raise_for_status()
            c["archivo"] = str(_guardar(rr.content, carpeta / f"s-{_hash(c['url'])}.jpg"))
        except Exception as e:
            print(f"[stock] no se pudo bajar {c['url']} ({type(e).__name__})", file=sys.stderr)
            continue
        evitar.add(c["url"])
        out.append(c)
    return out


# ------------------------------------------------------------------ escenas recreadas con IA
def ia_disponible() -> bool:
    return bool(os.environ.get("CF_ACCOUNT_ID") and os.environ.get("CF_API_TOKEN")) and not _ia["apagada"] \
        and os.environ.get("IMAGENES") != "prueba" and _ia["hechas"] < int(os.environ.get("IA_MAX", "160"))


def encuadrar(img: Image.Image, ar: float = 16 / 9, ancho: int = 1920) -> Image.Image:
    """La imagen cuadrada de la IA a 16:9: la franja del medio, agrandada con cuidado (pura salvo Pillow)."""
    w, h = img.size
    ch = min(h, round(w / ar))
    y = round((h - ch) * 0.45)
    franja = img.crop((0, y, w, y + ch))
    grande = franja.resize((ancho, round(ancho / ar)), Image.LANCZOS)
    return grande.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def ia(pedido: str, destino: Path, estilo: str = "") -> dict | None:
    """Una escena recreada con IA. None si no hay claves, se acabó el cupo del día o falla (la escena sigue sin IA)."""
    if pedido and destino.is_file() and destino.stat().st_size > 0:   # ya se hizo en una producción anterior (banco-ia)
        return {"archivo": str(destino), "titulo": "Escena recreada con IA", "autor": "FLUX.1 schnell (Cloudflare Workers AI)",
                "licencia": "Apache-2.0", "url": "", "ia": True, "guardada": True}
    if not pedido or not ia_disponible():
        return None
    import requests
    url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}/ai/run/{MODELO_IA}"
    texto = f"{pedido}. {estilo or ''} {ESTILO_IA}".strip()[:2000]
    for vez in range(3):
        try:
            r = requests.post(url, timeout=120, headers={"Authorization": f"Bearer {os.environ['CF_API_TOKEN']}"},
                              json={"prompt": texto, "steps": 4})   # el modelo solo acepta prompt y steps
            if r.status_code in (401, 403):
                _ia.update(apagada=True, motivo="la clave de Cloudflare no sirve o no tiene permiso de Workers AI")
            elif r.status_code == 429 or (r.status_code >= 400 and re.search(r"neuron|daily|quota|limit", r.text, re.I)):
                print(f"[ia] Cloudflare {r.status_code}: {r.text[:300]}", file=sys.stderr)
                if not re.search(r"neuron|daily|allocation|quota", r.text, re.I) and vez < 2:   # límite por minuto: esperar y seguir
                    time.sleep(60 * (vez + 1))
                    continue
                _ia.update(apagada=True, motivo="se terminó el cupo gratis del día de Cloudflare")
            if _ia["apagada"]:
                print(f"[ia] apagada: {_ia['motivo']} ({r.status_code})", file=sys.stderr)
                return None
            if 400 <= r.status_code < 500:   # pedido mal armado: reintentar no sirve; se dice por qué
                print(f"[ia] «{pedido[:60]}»: Cloudflare respondió {r.status_code}: {r.text[:300]}", file=sys.stderr)
                return None
            r.raise_for_status()
            img = Image.open(io.BytesIO(base64.b64decode(r.json()["result"]["image"]))).convert("RGB")
            destino.parent.mkdir(parents=True, exist_ok=True)
            encuadrar(img).save(destino, quality=93)
            _ia["hechas"] += 1
            return {"archivo": str(destino), "titulo": "Escena recreada con IA", "autor": "FLUX.1 schnell (Cloudflare Workers AI)",
                    "licencia": "Apache-2.0", "url": "", "ia": True}
        except Exception as e:
            print(f"[ia] «{pedido[:60]}»: falló ({type(e).__name__} {str(e)[:120]}), intento {vez + 1}", file=sys.stderr)
            time.sleep(4 * (vez + 1))
    return None


def estado_ia() -> dict:
    return dict(_ia)
