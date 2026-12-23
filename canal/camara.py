"""La cámara del documental: cada imagen se convierte en tomas cortas con movimiento, una nueva cada 3 a 4 segundos
(en el primer minuto, cada 3), como en los canales grandes del estilo. Solo herramientas gratis.

    planear(seg, info, t0, semilla, base)  -> lista de tomas (pura)
    Fuente(ruta)                           -> la imagen con sus puntos de interés (caras o detalles)
    render(toma, fuente, salida, w, h, rotulo) -> un mp4 sin sonido

Movimientos: acercar (de la imagen entera a una cara o detalle), alejar, paneo, detalle (zoom fuerte a un punto),
entera (la imagen completa sobre su propio fondo desenfocado, cuando no entra en el cuadro) y profundidad (la figura
recortada se mueve más que el fondo: el efecto 2,5D). OpenCV (caras) y rembg (recorte) son opcionales: si no están,
la cámara usa los detalles con más trazo y no hace el efecto de profundidad.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 30
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
LADO_MAX = 2800          # se trabaja con la imagen a este tamaño como mucho
NITIDEZ = 0.72           # el recorte nunca es más chico que el 72 % del cuadro: más zoom se vería borroso
TOMA_RAPIDA, TOMA = 2.9, 3.6   # segundos por toma: primer minuto y resto
PROFUNDIDAD = os.environ.get("PROFUNDIDAD", "1") != "0"


# ------------------------------------------------------------------ plan (pura)
def duraciones(seg: float, objetivo: float, rnd: random.Random) -> list[float]:
    """Parte seg en tomas de alrededor de `objetivo` segundos, con algo de variación para que no suene a metrónomo."""
    n = max(1, round(seg / objetivo))
    if seg / n < 1.6 and n > 1:
        n = max(1, int(seg / 1.6))
    pesos = [1 + rnd.uniform(-0.18, 0.18) for _ in range(n)]
    s = sum(pesos)
    out = [seg * p / s for p in pesos]
    out[-1] = seg - sum(out[:-1])
    return [round(x, 3) for x in out]


def _foco(info: dict, k: int) -> tuple[float, float]:
    focos = info.get("focos") or [(0.5, 0.42)]
    return focos[k % len(focos)][:2]


def planear(seg: float, info: list[dict], t0: float = 0.0, semilla: str = "", base: float | None = None) -> list[dict]:
    """Tomas para un tramo de `seg` segundos que empieza en el segundo t0 del video, con las imágenes de `info`
    ([{focos, zmax, ancha, recorte}]). Cada toma: {img, seg, tipo, a: (cx, cy, z), b: (cx, cy, z)}. Pura."""
    if not info or seg <= 0:
        return []
    rnd = random.Random(f"{semilla}|{seg:.2f}|{t0:.2f}")
    objetivo = base or (TOMA_RAPIDA if t0 < 60 else TOMA)
    tomas, visitas = [], [0] * len(info)
    for k, d in enumerate(duraciones(seg, objetivo, rnd)):
        i = k % len(info)
        v, im = visitas[i], info[i]
        visitas[i] += 1
        zmax = max(1.0, im.get("zmax", 1.0))
        cx, cy = _foco(im, v)
        if im.get("tarjeta"):   # tarjeta con texto: nunca se recorta, solo un acercamiento muy suave
            tomas.append({"img": i, "seg": d, "tipo": "acercar", "a": (0.5, 0.5, 1.0), "b": (0.5, 0.5, 1.04)})
            continue
        if v == 0 and im.get("ancha"):
            tipo, a, b = "entera", (0.5, 0.5, 1.0), (0.5, 0.5, 1.06)
        elif v == 0 and im.get("recorte") and PROFUNDIDAD:
            tipo, a, b = "profundidad", (cx, cy, 1.0), (cx, cy, min(zmax, 1.06))
        elif v == 0:
            tipo = rnd.choice(["acercar", "paneo"])
            if tipo == "acercar" or zmax < 1.12:
                tipo, a, b = "acercar", (0.5, 0.5, 1.0), (cx, cy, min(zmax, 1.35))
            else:
                z = min(zmax, 1.28)
                if im.get("alta"):   # retrato o página: se recorre de arriba abajo (o al revés)
                    dy = rnd.choice([-1, 1]) * 0.5
                    a, b = (cx, 0.5 - dy, z), (cx, 0.5 + dy, z)
                else:
                    dx = rnd.choice([-1, 1]) * 0.5
                    a, b = (0.5 - dx, cy, z), (0.5 + dx, cy, z)
        elif v % 2 == 1:
            z = min(zmax, 1.65)
            tipo, a, b = "detalle", (cx, cy, z * 0.92), (cx + rnd.uniform(-0.03, 0.03), cy, z)
        else:
            tipo, a, b = "alejar", (cx, cy, min(zmax, 1.55)), (0.5, 0.5, 1.02)
        if zmax < 1.15 and tipo in ("acercar", "detalle", "alejar", "paneo"):
            # imagen chica: un acercamiento corto hacia su punto de interés (apenas se agranda) o, si es alta, un paneo vertical
            if im.get("alta") and v % 2 == 1:
                tipo, a, b = "paneo", (cx, 0.25, 1.0), (cx, 0.75, 1.0)
            else:
                tipo, a, b = "acercar", (0.5, 0.5, 1.0), (cx, cy, 1.15)
        tomas.append({"img": i, "seg": d, "tipo": tipo, "a": a, "b": b})
    return tomas


def suave(t: float) -> float:
    """Movimiento parejo con arranque y frenada apenas suaves (pura)."""
    return 0.75 * t + 0.25 * (0.5 - 0.5 * math.cos(math.pi * t))


def caja(iw: int, ih: int, ar: float, cx: float, cy: float, z: float) -> tuple[float, float, float, float]:
    """Recorte de proporción `ar` con zoom z (1 = lo más grande que entra) centrado en (cx, cy), sin salirse (pura)."""
    cw = min(iw, ih * ar) / max(z, 1.0)
    ch = cw / ar
    x = min(max(cx * iw - cw / 2, 0), iw - cw)
    y = min(max(cy * ih - ch / 2, 0), ih - ch)
    return (x, y, x + cw, y + ch)


# ------------------------------------------------------------------ la imagen y lo que tiene de interesante
def _caras(img: Image.Image) -> list[tuple[float, float, float]]:
    try:
        import cv2
        import numpy as np
    except Exception:
        return []
    chica = img.copy()
    chica.thumbnail((900, 900))
    g = cv2.cvtColor(np.array(chica), cv2.COLOR_RGB2GRAY)
    det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    w, h = chica.size
    out = []
    for (x, y, fw, fh) in det.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(max(24, w // 18), max(24, w // 18))):
        out.append(((x + fw / 2) / w, (y + fh / 2) / h, fw / w))
    return sorted(out, key=lambda c: -c[2])[:3]


def _detalles(img: Image.Image) -> list[tuple[float, float, float]]:
    """Las zonas con más trazo (donde está el dibujo, no el fondo liso): una grilla de 5 x 5 (pura salvo Pillow)."""
    g = img.convert("L").resize((200, 200)).filter(ImageFilter.FIND_EDGES)
    px = g.load()
    celdas = []
    for cy in range(5):
        for cx in range(5):
            s = sum(px[x, y] for x in range(cx * 40, cx * 40 + 40, 2) for y in range(cy * 40, cy * 40 + 40, 2))
            # los bordes suelen ser marco o texto impreso: pesan menos; el centro, más
            borde = 0.6 if cx in (0, 4) or cy in (0, 4) else (1.15 if (cx, cy) == (2, 2) else 1.0)
            celdas.append((s * borde, (cx + 0.5) / 5, (cy + 0.5) / 5))
    celdas.sort(reverse=True)
    return [(x, y, 0.2) for _, x, y in celdas[:3]]


class Fuente:
    """Una imagen lista para filmar: tamaño de trabajo, puntos de interés y, si se puede, la figura recortada."""

    def __init__(self, ruta: str, ar: float = 16 / 9, ancho_salida: int = 1920, recortar: bool = True):
        import json
        img = Image.open(ruta).convert("RGB")
        img.thumbnail((LADO_MAX, LADO_MAX))
        self.img, self.ruta, self.ar = img, ruta, ar
        iw, ih = img.size
        guardado, mpng = Path(ruta + ".camara.json"), Path(ruta + ".mascara.png")
        if guardado.exists():   # ya se analizó (otro proceso o el Short): no se repite el trabajo caro
            d = json.loads(guardado.read_text())
            self.caras, self.focos = d["caras"], [tuple(f) for f in d["focos"]]
        else:
            caras = _caras(img)
            self.caras = bool(caras)
            self.focos = [(round(float(c[0]), 3), round(float(c[1]), 3)) for c in caras + _detalles(img)]
        cubre = min(iw, ih * ar)                     # ancho del recorte más grande posible
        self.zmax = max(1.0, round(cubre / (NITIDEZ * ancho_salida), 2))
        self.ancha = (iw / ih) < ar * 0.72 or (iw / ih) > ar * 1.6   # muy alta o muy ancha: no entra sin cortar mucho
        self.recorte = None
        if mpng.exists():
            self.recorte = Image.open(mpng).convert("L").resize(img.size, Image.BILINEAR)
        elif not guardado.exists() and recortar and PROFUNDIDAD and self.caras and (iw / ih) < 16 / 9 * 1.6:
            self.recorte = _recortar(img)
            if self.recorte is not None:
                self.recorte.resize((max(1, iw // 2), max(1, ih // 2))).save(mpng)
        if not guardado.exists():
            guardado.write_text(json.dumps({"caras": self.caras, "focos": self.focos}))
        if self.ancha:
            self.recorte = None

    def info(self) -> dict:
        iw, ih = self.img.size
        return {"focos": [(round(float(x), 3), round(float(y), 3)) for x, y in self.focos], "zmax": self.zmax,
                "ancha": self.ancha, "alta": iw / ih < self.ar, "recorte": self.recorte is not None}


_SESION = None


def _recortar(img: Image.Image):
    """La figura principal separada del fondo (rembg). None si no se puede o si el recorte no parece una figura."""
    global _SESION
    try:
        import numpy as np
        from rembg import new_session, remove
        if _SESION is None:
            _SESION = new_session(os.environ.get("REMBG_MODELO", "isnet-general-use"))
        chica = img.copy()
        chica.thumbnail((1024, 1024))
        m = remove(chica, session=_SESION, only_mask=True)
        a = np.array(m) > 128
        cubre = a.mean()
        if not 0.1 <= cubre <= 0.7:
            return None
        return m.resize(img.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(2))
    except Exception:
        return None


# ------------------------------------------------------------------ rótulo (fecha o lugar abajo a la izquierda)
def rotulo_img(texto: str, w: int, h: int) -> Image.Image:
    f = ImageFont.truetype(SERIF, max(26, int(h * (0.036 if w > h else 0.026))))
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    tw = d.textlength(texto, font=f)
    pad = int(f.size * 0.6)
    x0, y1 = int(w * 0.05), int(h * (0.88 if w > h else 0.72))
    y0 = y1 - f.size - 2 * pad
    d.rectangle([x0, y0, x0 + tw + 2 * pad + 8, y1], fill=(10, 8, 6, 170))
    d.rectangle([x0, y0, x0 + 6, y1], fill=(214, 168, 72, 255))
    d.text((x0 + pad + 8, y0 + pad * 0.8), texto, font=f, fill=(240, 232, 214, 255))
    return capa


# ------------------------------------------------------------------ filmar una toma
def _mezcla(a, b, e):
    return a + (b - a) * e


def _zoom(za, zb, e):
    return math.exp(_mezcla(math.log(za), math.log(zb), e))


def render(toma: dict, fuente: Fuente, salida: Path, w: int = 1920, h: int = 1080, rotulo: str = "",
           fundido: bool = False) -> None:
    """Filma la toma cuadro por cuadro (Pillow, con recorte de precisión de subpíxel) y la codifica con ffmpeg."""
    n = max(1, round(toma["seg"] * FPS))
    img, ar = fuente.img, w / h
    iw, ih = img.size
    (ax, ay, az), (bx, by, bz) = toma["a"], toma["b"]
    tipo = toma["tipo"]
    fondo = frente = mascara = None
    if tipo == "entera":
        fondo = img.resize((max(16, iw // 8), max(16, ih // 8))).filter(ImageFilter.GaussianBlur(6))
        esc = min(w / iw, h / ih) * 0.94
        frente = img
    elif tipo == "profundidad" and fuente.recorte is not None:
        mascara = fuente.recorte
        hueco = mascara.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(12))
        fondo = Image.composite(img.filter(ImageFilter.GaussianBlur(18)), img, hueco)
    cartel = rotulo_img(rotulo, w, h) if rotulo else None
    vf = "eq=saturation=0.9:contrast=1.05,noise=alls=3:allf=t,vignette=PI/5,format=yuv420p,setsar=1"
    if fundido:
        vf = f"fade=in:0:10,fade=out:st={max(0.0, toma['seg'] - 0.35):.2f}:d=0.35," + vf
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
                          "-i", "-", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-r", str(FPS),
                          "-an", str(salida)], stdin=subprocess.PIPE)
    try:
        for k in range(n):
            e = suave(k / max(1, n - 1))
            if tipo == "entera":
                z = _zoom(az, bz, e)
                cuadro = fondo.resize((w, h), Image.BILINEAR, box=caja(*fondo.size, ar, 0.5, 0.5, 1.0))
                f = frente.resize((max(2, round(iw * esc * z)), max(2, round(ih * esc * z))), Image.BILINEAR)
                cuadro.paste(f, ((w - f.width) // 2, (h - f.height) // 2))
            elif fondo is not None and mascara is not None:   # profundidad: el fondo apenas se mueve, la figura más
                cx, cy = _mezcla(ax, bx, e), _mezcla(ay, by, e)
                c_fondo = caja(iw, ih, ar, cx, cy, _zoom(1.0, 1.035, e))
                c_frente = caja(iw, ih, ar, cx, cy, _zoom(1.0, 1.11, e))
                cuadro = fondo.resize((w, h), Image.BILINEAR, box=c_fondo)
                fig = img.resize((w, h), Image.BILINEAR, box=c_frente)
                m = mascara.resize((w, h), Image.BILINEAR, box=c_frente)
                cuadro.paste(fig, (0, 0), m)
            else:
                cuadro = img.resize((w, h), Image.BILINEAR,
                                    box=caja(iw, ih, ar, _mezcla(ax, bx, e), _mezcla(ay, by, e), _zoom(az, bz, e)))
            if cartel is not None:
                t = k / FPS
                alfa = min(1.0, max(0.0, (t - 0.25) / 0.3)) * min(1.0, max(0.0, (3.2 - t) / 0.3))
                if alfa > 0:
                    capa = cartel if alfa >= 0.99 else Image.blend(Image.new("RGBA", cartel.size, (0, 0, 0, 0)), cartel, alfa)
                    cuadro = Image.alpha_composite(cuadro.convert("RGBA"), capa).convert("RGB")
            p.stdin.write(cuadro.tobytes())
    finally:
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError(f"ffmpeg falló filmando {salida.name}")
