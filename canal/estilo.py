"""El estilo visual del canal, tomado del canal de referencia: un solo tono sepia, una imagen por frase con UN solo
movimiento lento (nunca se vuelve a la misma imagen), fotos y documentos reales como copias impresas que entran
deslizándose sobre una mesa oscura y se apilan, citas reales con palabras resaltadas en dorado, frases clave en letra
grande con una imagen enmarcada, barridos con desenfoque entre escenas y el rótulo de lugar y fecha abajo a la izquierda.

    render(trabajo)  -> filma una toma a mp4 (sin sonido). `trabajo` es un dict puro (se manda a otro proceso):
        {"tipo": "pantalla"|"copia"|"cita"|"frase"|"titulo", "img": ruta, "pila": [rutas de copias anteriores],
         "cuadros": n, "w": 1920, "h": 1080, "salida": ruta, "semilla": "...", "rotulo": "...",
         "texto": "...", "autor": "...", "arriba": "...", "entrada": "barrido"|"fundido"|"", "salida_fx": "barrido"|""}
Solo Pillow y ffmpeg: gratis y en cualquier máquina.
"""
from __future__ import annotations

import math
import random
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FPS = 30
AQUI = Path(__file__).resolve().parent
LETRAS = AQUI.parent / "fuentes"
CONDENSADA = str(LETRAS / "Oswald.ttf")       # títulos y frases clave (libre, OFL)
SERIF = str(LETRAS / "Lora.ttf")              # citas (libre, OFL)
RESPALDO = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
DORADO = (214, 168, 72)
CREMA = (240, 230, 210)
LADO_MAX = 2800
ENTRADA_SEG = 0.5        # lo que tarda una copia impresa en deslizarse hasta su lugar
BARRIDO_CUADROS = 7      # cuadros del barrido de salida y de entrada (0,23 s cada uno)


def letra(ruta: str, tam: int, peso: str = "") -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(ruta, tam)
        if peso:
            try:
                f.set_variation_by_name(peso)
            except Exception:
                pass
        return f
    except OSError:
        return ImageFont.truetype(RESPALDO, tam)


# ------------------------------------------------------------------ tono y materiales
def sepia(img: Image.Image) -> Image.Image:
    """Todo el video en el mismo tono: blanco y negro con contraste parejo, teñido de sepia (pura salvo Pillow)."""
    g = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1)
    return ImageOps.colorize(g, black=(14, 10, 7), white=(242, 226, 192), mid=(126, 96, 64))


@lru_cache(maxsize=4)
def mesa(w: int, h: int) -> Image.Image:
    """La mesa oscura donde se apoyan las copias: textura de papel viejo, una cuadrícula apenas visible y viñeta."""
    rnd = random.Random(11)
    ruido = Image.effect_noise((max(8, w // 3), max(8, h // 3)), 22).resize((w, h), Image.BICUBIC)
    base = ImageOps.colorize(ruido, black=(14, 11, 8), white=(46, 37, 27))
    d = ImageDraw.Draw(base, "RGBA")
    paso = h // 9
    for x in range(paso // 2, w, paso):
        d.line([(x, 0), (x, h)], fill=(255, 235, 200, 9), width=1)
    for y in range(paso // 2, h, paso):
        d.line([(0, y), (w, y)], fill=(255, 235, 200, 9), width=1)
    for _ in range(int(w * h / 9000)):   # motas de polvo
        x, y = rnd.randrange(w), rnd.randrange(h)
        d.point((x, y), fill=(255, 240, 210, rnd.randrange(10, 40)))
    return Image.composite(base, Image.new("RGB", (w, h), (6, 5, 4)), vineta(w, h))


@lru_cache(maxsize=4)
def vineta(w: int, h: int) -> Image.Image:
    chica = Image.new("L", (64, 36), 0)
    px = chica.load()
    for y in range(36):
        for x in range(64):
            dx, dy = (x - 31.5) / 32, (y - 17.5) / 18
            px[x, y] = int(255 * max(0.0, min(1.0, 1.25 - 0.75 * (dx * dx + dy * dy))))
    return chica.resize((w, h), Image.BICUBIC)


def abrir(ruta: str) -> Image.Image:
    img = Image.open(ruta).convert("RGB")
    img.thumbnail((LADO_MAX, LADO_MAX))
    return sepia(img)


def copia(img: Image.Image, w: int, h: int, angulo: float) -> Image.Image:
    """La imagen como copia impresa: borde de papel claro, sombra suave y apenas girada. RGBA (pura salvo Pillow)."""
    vertical = h > w
    caja = (w * 0.86, h * 0.52) if vertical else (w * 0.66, h * 0.8)
    esc = min(caja[0] / img.width, caja[1] / img.height)
    foto = img.resize((max(2, round(img.width * esc)), max(2, round(img.height * esc))), Image.LANCZOS)
    b = max(8, round(min(foto.size) * 0.028))
    papel = Image.new("RGB", (foto.width + 2 * b, foto.height + 2 * b), (232, 220, 196))
    papel.paste(foto, (b, b))
    m = max(30, b * 4)
    hoja = Image.new("RGBA", (papel.width + 2 * m, papel.height + 2 * m), (0, 0, 0, 0))
    sombra = Image.new("L", hoja.size, 0)
    ImageDraw.Draw(sombra).rectangle([m + b // 2, m + b, m + papel.width + b // 2, m + papel.height + b], fill=170)
    hoja.putalpha(sombra.filter(ImageFilter.GaussianBlur(m // 3)))
    hoja.paste(papel, (m, m))
    return hoja.rotate(angulo, resample=Image.BICUBIC, expand=True)


def borroso_h(img: Image.Image, fuerza: float) -> Image.Image:
    """Desenfoque de movimiento horizontal barato: se achica a lo ancho y se vuelve a estirar (pura salvo Pillow)."""
    if fuerza <= 0.02:
        return img
    w, h = img.size
    k = max(2, int(w / (1 + 40 * fuerza)))
    return img.resize((k, h), Image.BILINEAR).resize((w, h), Image.BILINEAR)


def suave(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


def sale(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def recorte(iw: int, ih: int, ar: float, cx: float, cy: float, z: float) -> tuple[float, float, float, float]:
    cw = min(iw, ih * ar) / max(z, 1.0)
    ch = cw / ar
    x = min(max(cx * iw - cw / 2, 0), iw - cw)
    y = min(max(cy * ih - ch / 2, 0), ih - ch)
    return (x, y, x + cw, y + ch)


# ------------------------------------------------------------------ plan de cada toma (pura)
def movimiento(iw: int, ih: int, w: int, h: int, semilla: str) -> tuple[tuple, tuple]:
    """Un solo movimiento lento por imagen: acercarse (casi siempre), alejarse o recorrerla, según su forma.
    Devuelve (cx, cy, z) de inicio y de fin. Pura."""
    rnd = random.Random(semilla)
    ar_img, ar = iw / ih, w / h
    zmax = max(1.0, min(iw, ih * ar) / (0.8 * w))   # más zoom que esto se vería borroso
    z = min(1.09, zmax)
    if ar_img > ar * 1.35:   # muy ancha (vista de ciudad): se recorre de lado a lado
        lado = rnd.choice([-1, 1])
        return (0.5 - 0.5 * lado, 0.5, 1.0), (0.5 + 0.5 * lado, 0.5, 1.0)
    cx, cy = 0.5 + rnd.uniform(-0.06, 0.06), 0.45 + rnd.uniform(-0.05, 0.05)
    if rnd.random() < 0.22:
        return (cx, cy, z), (0.5, 0.5, 1.0)
    return (0.5, 0.5, 1.0), (cx, cy, z)


def lugar_copia(w: int, h: int, sw: int, sh: int, semilla: str, vertical: bool) -> tuple[int, int, int]:
    """Dónde queda la copia y desde qué lado entra (-1 izquierda, 1 derecha, 2 abajo). Pura."""
    rnd = random.Random(semilla)
    cx = w / 2 + rnd.uniform(-0.05, 0.05) * w
    cy = h * (0.42 if vertical else 0.5) + rnd.uniform(-0.03, 0.03) * h
    return int(cx - sw / 2), int(cy - sh / 2), rnd.choice([-1, 1, 2])


def partes_cita(texto: str) -> list[tuple[str, bool]]:
    """"Aunque me *arranquen las venas*" -> [("Aunque", False), ("me", False), ("arranquen", True), ...] (pura)."""
    out, dorado = [], False
    for trozo in re.split(r"(\*)", texto):
        if trozo == "*":
            dorado = not dorado
            continue
        for p in trozo.split():
            if out and not re.search(r"\w", p):   # un punto o una coma suelta va pegada a la palabra anterior
                out[-1] = (out[-1][0] + p, out[-1][1])
            else:
                out.append((p, dorado))
    return out


def renglones(palabras: list[tuple[str, bool]], ancho: float, medir) -> list[list[tuple[str, bool]]]:
    out, linea = [], []
    for p in palabras:
        prueba = " ".join(x for x, _ in linea + [p])
        if linea and medir(prueba) > ancho:
            out.append(linea)
            linea = [p]
        else:
            linea.append(p)
    if linea:
        out.append(linea)
    return out


# ------------------------------------------------------------------ cuadros fijos de texto
def cuadro_cita(fondo: Image.Image | None, texto: str, autor: str, w: int, h: int) -> Image.Image:
    base = (fondo.copy() if fondo is not None else mesa(w, h).copy()).convert("RGB")
    base = Image.blend(base.filter(ImageFilter.GaussianBlur(10)), Image.new("RGB", (w, h), (8, 6, 4)), 0.72)
    d = ImageDraw.Draw(base)
    tam = int(h * (0.066 if w > h else 0.042))
    f = letra(SERIF, tam, "Medium")
    pal = partes_cita(texto)
    lineas = renglones(pal, w * (0.68 if w > h else 0.8), lambda s: d.textlength(s, font=f))
    while len(lineas) > 6 and tam > 24:
        tam -= 4
        f = letra(SERIF, tam, "Medium")
        lineas = renglones(pal, w * 0.72, lambda s: d.textlength(s, font=f))
    alto = tam * 1.42
    y = (h - alto * len(lineas)) / 2 - tam * 0.4
    comillas = letra(SERIF, int(tam * 2.6), "Bold")
    x_izq = (w - max(d.textlength(" ".join(x for x, _ in l), font=f) for l in lineas)) / 2
    d.text((x_izq - tam * 1.1, y - tam * 1.2), "“", font=comillas, fill=DORADO)
    esp = d.textlength(" ", font=f)
    for l in lineas:
        x = (w - d.textlength(" ".join(p for p, _ in l), font=f)) / 2
        for p, oro in l:
            d.text((x, y), p, font=f, fill=DORADO if oro else CREMA)
            x += d.textlength(p, font=f) + esp
        y += alto
    if autor:
        fa = letra(CONDENSADA, int(tam * 0.62), "Regular")
        a = "— " + autor.upper()
        d.text(((w - d.textlength(a, font=fa)) / 2, y + tam * 0.6), a, font=fa, fill=(196, 182, 156))
    return base


def cuadro_frase(img: Image.Image | None, texto: str, w: int, h: int) -> tuple[Image.Image, Image.Image | None, tuple]:
    """Frase clave en mayúsculas a la izquierda con una raya dorada; la imagen enmarcada en dorado a la derecha.
    Devuelve (fondo con texto, imagen enmarcada o None, posición)."""
    base = mesa(w, h).copy()
    d = ImageDraw.Draw(base)
    vertical = h > w
    tam = int(h * (0.088 if not vertical else 0.05))
    f = letra(CONDENSADA, tam, "Bold")
    ancho_txt = w * (0.42 if (img is not None and not vertical) else 0.8)
    lineas = renglones([(p, False) for p in texto.upper().split()], ancho_txt, lambda s: d.textlength(s, font=f))
    while len(lineas) > 4 and tam > 30:
        tam -= 6
        f = letra(CONDENSADA, tam, "Bold")
        lineas = renglones([(p, False) for p in texto.upper().split()], ancho_txt, lambda s: d.textlength(s, font=f))
    x0 = w * 0.07
    alto = tam * 1.12
    y = (h * (0.5 if not vertical else 0.3)) - alto * len(lineas) / 2
    d.rectangle([x0, y - tam * 0.45, x0 + w * 0.07, y - tam * 0.45 + max(4, h // 200)], fill=DORADO)
    for l in lineas:
        d.text((x0, y), " ".join(p for p, _ in l), font=f, fill=CREMA)
        y += alto
    if img is None:
        return base, None, (0, 0)
    caja = (w * 0.4, h * 0.64) if not vertical else (w * 0.8, h * 0.42)
    esc = min(caja[0] / img.width, caja[1] / img.height)
    foto = img.resize((max(2, round(img.width * esc)), max(2, round(img.height * esc))), Image.LANCZOS)
    g = max(3, h // 300)
    marco = Image.new("RGB", (foto.width + 4 * g, foto.height + 4 * g), DORADO)
    marco.paste(Image.new("RGB", (foto.width + 2 * g, foto.height + 2 * g), (20, 16, 12)), (g, g))
    marco.paste(foto, (2 * g, 2 * g))
    pos = (int(w * 0.72 - marco.width / 2), int(h * 0.5 - marco.height / 2)) if not vertical else \
        (int(w / 2 - marco.width / 2), int(h * 0.68 - marco.height / 2))
    return base, marco, pos


def cuadro_titulo(arriba: str, titulo: str, w: int, h: int) -> Image.Image:
    base = mesa(w, h).copy()
    d = ImageDraw.Draw(base)
    f1 = letra(CONDENSADA, int(h * 0.034), "Medium")
    f2 = letra(CONDENSADA, int(h * (0.1 if w > h else 0.06)), "Bold")
    d.text(((w - d.textlength(arriba, font=f1)) / 2, h * 0.36), arriba, font=f1, fill=DORADO)
    lineas = renglones([(p, False) for p in titulo.upper().split()], w * 0.8, lambda s: d.textlength(s, font=f2))
    y = h * 0.43
    for l in lineas[:3]:
        s = " ".join(p for p, _ in l)
        d.text(((w - d.textlength(s, font=f2)) / 2, y), s, font=f2, fill=CREMA)
        y += f2.size * 1.1
    y += f2.size * 0.25
    d.rectangle([w / 2 - w * 0.035, y, w / 2 + w * 0.035, y + max(3, h // 260)], fill=DORADO)
    return base


def rotulo_capa(texto: str, w: int, h: int) -> Image.Image:
    """Lugar y fecha abajo a la izquierda, con la barra dorada (como en el canal de referencia)."""
    f = letra(CONDENSADA, max(26, int(h * (0.04 if w > h else 0.028))), "Medium")
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    tw = d.textlength(texto.upper(), font=f)
    pad = int(f.size * 0.55)
    x0, y1 = int(w * 0.05), int(h * (0.9 if w > h else 0.74))
    y0 = y1 - f.size - 2 * pad
    d.rectangle([x0, y0, x0 + tw + 2 * pad + 8, y1], fill=(10, 8, 6, 175))
    d.rectangle([x0, y0, x0 + 6, y1], fill=DORADO + (255,))
    d.text((x0 + pad + 8, y0 + pad * 0.7), texto.upper(), font=f, fill=CREMA + (255,))
    return capa


# ------------------------------------------------------------------ filmar
def _efectos_borde(cuadro: Image.Image, k: int, n: int, tr: dict, w: int) -> Image.Image:
    """Barrido de entrada/salida (la imagen se va de lado, borrosa) y fundidos cortos."""
    if tr.get("entrada") == "barrido" and k < BARRIDO_CUADROS:
        e = 1 - k / BARRIDO_CUADROS
        cuadro = borroso_h(cuadro, e).transform(cuadro.size, Image.AFFINE, (1, 0, -w * 0.28 * e ** 2, 0, 1, 0), Image.BILINEAR)
    if tr.get("salida_fx") == "barrido" and k >= n - BARRIDO_CUADROS:
        e = (k - (n - BARRIDO_CUADROS) + 1) / BARRIDO_CUADROS
        cuadro = borroso_h(cuadro, e).transform(cuadro.size, Image.AFFINE, (1, 0, w * 0.28 * e ** 2, 0, 1, 0), Image.BILINEAR)
    if tr.get("entrada") == "fundido" and k < 9:
        cuadro = Image.blend(Image.new("RGB", cuadro.size, (0, 0, 0)), cuadro, k / 9)
    if tr.get("salida_fx") == "fundido" and k >= n - 9:
        cuadro = Image.blend(Image.new("RGB", cuadro.size, (0, 0, 0)), cuadro, (n - 1 - k) / 9)
    largo = min(n, 75)   # el cierre del video se va a negro despacio (2,5 s), no de golpe
    if tr.get("salida_fx") == "fundido_largo" and k >= n - largo:
        cuadro = Image.blend(Image.new("RGB", cuadro.size, (0, 0, 0)), cuadro, max(0.0, (n - 1 - k) / largo))
    return cuadro


def render(tr: dict) -> str:
    w, h, n = tr["w"], tr["h"], max(1, int(tr["cuadros"]))
    tipo, semilla, ar = tr["tipo"], tr.get("semilla", ""), w / h
    rnd = random.Random(semilla)
    cartel = rotulo_capa(tr["rotulo"], w, h) if tr.get("rotulo") else None
    vf = "noise=alls=4:allf=t,vignette=PI/5.5,format=yuv420p,setsar=1"
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
                          "-i", "-", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
                          "-an", tr["salida"]], stdin=subprocess.PIPE)
    try:
        if tipo == "pantalla":
            img = abrir(tr["img"])
            iw, ih = img.size
            a, b = movimiento(iw, ih, w, h, semilla)

            def cuadro_k(k):
                e = suave(k / max(1, n - 1)) * 0.85 + 0.15 * k / max(1, n - 1)
                z = math.exp(math.log(a[2]) + (math.log(b[2]) - math.log(a[2])) * e)
                return img.resize((w, h), Image.BILINEAR, box=recorte(iw, ih, ar, a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e, z))
        elif tipo == "copia":
            vertical = h > w
            fondo = mesa(w, h).copy()
            for i, ruta in enumerate(tr.get("pila", [])[-2:]):   # las copias anteriores quedan debajo, más oscuras
                s = copia(abrir(ruta), w, h, random.Random(ruta).uniform(-4, 4))
                x, y, _ = lugar_copia(w, h, s.width, s.height, ruta, vertical)
                fondo.paste(s, (x, y), s)
            if tr.get("pila"):
                fondo = Image.blend(fondo, Image.new("RGB", (w, h), (6, 5, 4)), 0.45)
            hoja = copia(abrir(tr["img"]), w, h, rnd.uniform(-3.5, 3.5))
            x1, y1, lado = lugar_copia(w, h, hoja.width, hoja.height, tr["img"], vertical)
            borrosa = borroso_h(hoja, 0.7) if lado != 2 else hoja
            quieto = fondo.copy()
            quieto.paste(hoja, (x1, y1), hoja)
            ne = max(1, round(ENTRADA_SEG * FPS))
            foco = ((x1 + hoja.width / 2) / w, (y1 + hoja.height / 2) / h)

            def cuadro_k(k):
                z = 1.0 + 0.055 * suave(k / max(1, n - 1))
                if k < ne:
                    e = sale((k + 1) / ne)
                    if lado == 2:
                        x, y = x1, int(y1 + (1 - e) * h * 0.9)
                    else:
                        x, y = int(x1 + lado * (1 - e) * w * 0.85), y1
                    c = fondo.copy()
                    s = borrosa if (e < 0.7 and lado != 2) else hoja
                    c.paste(s, (x, y), s)
                else:
                    c = quieto
                return c.resize((w, h), Image.BILINEAR, box=recorte(w, h, ar, foco[0], foco[1], z))
        elif tipo == "cita":
            fondo_img = None
            if tr.get("img"):
                im = abrir(tr["img"])
                fondo_img = im.resize((w, h), Image.BILINEAR, box=recorte(im.width, im.height, ar, 0.5, 0.5, 1.0))
            quieto = cuadro_cita(fondo_img, tr.get("texto", ""), tr.get("autor", ""), w, h)

            def cuadro_k(k):
                z = 1.0 + 0.04 * suave(k / max(1, n - 1))
                return quieto.resize((w, h), Image.BILINEAR, box=recorte(w, h, ar, 0.5, 0.5, z))
        elif tipo == "frase":
            im = abrir(tr["img"]) if tr.get("img") else None
            base, marco, pos = cuadro_frase(im, tr.get("texto", ""), w, h)
            quieto = base.copy()
            if marco is not None:
                quieto.paste(marco, pos)

            def cuadro_k(k):
                z = 1.0 + 0.035 * suave(k / max(1, n - 1))
                return quieto.resize((w, h), Image.BILINEAR, box=recorte(w, h, ar, 0.5, 0.5, z))
        elif tipo == "titulo":
            quieto = cuadro_titulo(tr.get("arriba", ""), tr.get("texto", ""), w, h)

            def cuadro_k(k):
                z = 1.0 + 0.05 * suave(k / max(1, n - 1))
                return quieto.resize((w, h), Image.BILINEAR, box=recorte(w, h, ar, 0.5, 0.5, z))
        else:
            raise ValueError(f"tipo de toma desconocido: {tipo}")
        for k in range(n):
            c = _efectos_borde(cuadro_k(k), k, n, tr, w)
            if cartel is not None:
                t = k / FPS
                alfa = min(1.0, max(0.0, (t - 0.35) / 0.3)) * min(1.0, max(0.0, (3.6 - t) / 0.3))
                if alfa > 0:
                    capa = cartel if alfa >= 0.99 else Image.blend(Image.new("RGBA", cartel.size, (0, 0, 0, 0)), cartel, alfa)
                    c = Image.alpha_composite(c.convert("RGBA"), capa).convert("RGB")
            p.stdin.write(c.tobytes())
    finally:
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError(f"ffmpeg falló filmando {Path(tr['salida']).name}")
    return tr["salida"]
