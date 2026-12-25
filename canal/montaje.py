"""Arma los videos con ffmpeg: el largo (16:9) y los Shorts de enganche (9:16). Solo herramientas gratis.

largo(plan, trabajo, salida)  plan = [{"titulo": capítulo o None, "audio": mp3, "seg": s,
                                       "tomas": [{"toma": {...}, "t0": s, "t1": s, "imagenes": [{"archivo", "como"}]}]}]
short(imagenes, audio, palabras, gancho, cierre, trabajo, salida)
El estilo visual (estilo.py) filma cada toma; el sonido (sonido.py) pone música libre, barridos y papel.
miniatura(retrato, lineas, salida, sub)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

FPS = 30
TARJETA_SEG = 2.5
CIERRE_SEG = 8.0   # al final: el nombre del canal y la música que se apaga despacio (el video no se corta de golpe)
NEGRITA = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
AQUI = Path(__file__).resolve().parent
MUSICA = AQUI.parent / "musica"
sys.path.insert(0, str(AQUI))
import estilo as E  # noqa: E402
import sonido as S  # noqa: E402


def ff(*a: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)


def silencio(seg: float, salida: Path) -> None:
    ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{seg:.3f}", "-c:a", "pcm_s16le", str(salida))


def a_wav(mp3: str, salida: Path) -> None:
    ff("-i", mp3, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(salida))


def unir(lista: list[Path], salida: Path, trabajo: Path, copiar=True) -> None:
    txt = trabajo / (salida.stem + "-lista.txt")
    txt.write_text("".join(f"file '{p.resolve()}'\n" for p in lista), encoding="utf-8")
    ff("-f", "concat", "-safe", "0", "-i", str(txt), *(["-c", "copy"] if copiar else []), str(salida))


def _filmar(trabajo: dict) -> str:
    return E.render(trabajo)


def filmar_todo(trabajos: list[dict]) -> None:
    """Filma todas las tomas en paralelo (todos los núcleos de la máquina)."""
    with Pool(max(1, os.cpu_count() or 2)) as p:
        for k, _ in enumerate(p.imap_unordered(_filmar, trabajos, chunksize=2), 1):
            if k % 50 == 0:
                print(f"[estilo] {k} de {len(trabajos)} tomas", file=sys.stderr, flush=True)


def trabajos_largo(plan: list[dict], trabajo: Path, w: int = 1920, h: int = 1080) -> tuple[list[dict], list, list]:
    """Del plan (bloques con sus tomas y sus imágenes) a la lista de tomas a filmar, con sus cuadros exactos, sus
    transiciones y los sonidos de cada cambio. Pura (no filma nada). Devuelve (trabajos, eventos, marcas)."""
    trabajos, eventos, marcas = [], [], []
    t, cap = 0.0, 0
    def cuadros(a, b):
        return max(1, round(b * FPS) - round(a * FPS))
    for k, b in enumerate(plan):
        if b.get("titulo"):
            cap += 1
            marcas.append((t, b["titulo"]))
            trabajos.append({"tipo": "titulo", "arriba": f"CAPÍTULO {cap}", "texto": b["titulo"], "cuadros": cuadros(t, t + TARJETA_SEG),
                             "entrada": "fundido", "salida_fx": "fundido", "salida": str(trabajo / f"t{k:03d}.mp4"), "w": w, "h": h,
                             "semilla": f"t{k}"})
            eventos += [(max(0.0, t - 0.55), "barrido"), (t + 0.05, "golpe")]
            t += TARJETA_SEG
        elif k == 0:
            marcas.append((0.0, "Introducción"))
        pila, ultima, barridos = [], None, 0
        for m, tm in enumerate(b["tomas"]):
            toma, imgs = tm["toma"], tm["imagenes"]
            t0, t1 = t + tm["t0"], t + tm["t1"]
            if toma.get("ver") == "cita" or not imgs:
                partes = [(None, t0, t1)]
            else:
                paso = (t1 - t0) / len(imgs)
                partes = [(r, t0 + i * paso, t0 + (i + 1) * paso) for i, r in enumerate(imgs)]
            for i, (r, a, z) in enumerate(partes):
                tr = {"cuadros": cuadros(a, z), "w": w, "h": h, "semilla": f"{k}-{m}-{i}",
                      "salida": str(trabajo / f"e{k:03d}-{m:03d}-{i}.mp4"), "rotulo": toma.get("rotulo", "") if i == 0 else ""}
                if toma.get("ver") == "cita":
                    tr.update(tipo="cita", texto=toma["texto"], autor=toma.get("autor", ""), img=ultima, entrada="fundido")
                    pila = []
                elif toma.get("ver") == "frase":
                    tr.update(tipo="frase", texto=toma["texto"], img=r["archivo"] if r else None, entrada="fundido")
                    pila = []
                elif r["como"] == "copia":
                    tr.update(tipo="copia", img=r["archivo"], pila=pila[-2:])
                    pila.append(r["archivo"])
                    eventos.append((a + 0.05, "papel"))
                    ultima = r["archivo"]
                else:
                    tr.update(tipo="pantalla", img=r["archivo"])
                    previo = trabajos[-1] if trabajos else None
                    if previo and previo["tipo"] == "pantalla":
                        barridos += 1
                        if barridos % 2 == 1:   # un barrido cada dos cambios entre imágenes a pantalla completa
                            previo["salida_fx"] = "barrido"
                            tr["entrada"] = "barrido"
                            eventos.append((max(0.0, a - 0.3), "zumbido"))
                    pila = []
                    ultima = r["archivo"]
                trabajos.append(tr)
        t += b["seg"]
    return trabajos, eventos, marcas


def trabajo_cierre(arriba: str, texto: str, trabajo: Path, w: int = 1920, h: int = 1080) -> dict:
    """La toma final: el nombre del canal y su frase, que se van a negro despacio (pura)."""
    return {"tipo": "titulo", "arriba": arriba.upper(), "texto": texto, "cuadros": round(CIERRE_SEG * FPS), "entrada": "fundido",
            "salida_fx": "fundido_largo", "salida": str(trabajo / "cierre.mp4"), "w": w, "h": h, "semilla": "cierre"}


def largo(plan: list[dict], trabajo: Path, salida: Path, cierre: tuple[str, str] | None = None) -> tuple[list[tuple[float, str]], list[dict]]:
    """Arma el video largo. Devuelve las marcas de capítulo [(segundo, título)] y los créditos de la música.
    cierre = (arriba, texto): si se da, el video termina con esa tarjeta y la música se apaga despacio."""
    trabajo.mkdir(parents=True, exist_ok=True)
    trabajos, eventos, marcas = trabajos_largo(plan, trabajo)
    if cierre and (cierre[0] or cierre[1]):
        trabajos.append(trabajo_cierre(cierre[0], cierre[1], trabajo))
    auds, t = [], 0.0
    for k, b in enumerate(plan):
        if b.get("titulo"):
            a = trabajo / f"t{k:03d}.wav"
            silencio(TARJETA_SEG, a)
            auds.append(a)
            t += TARJETA_SEG
        a = trabajo / f"b{k:03d}.wav"
        a_wav(b["audio"], a)
        auds.append(a)
        t += b["seg"]
    if cierre and (cierre[0] or cierre[1]):
        a = trabajo / "cierre.wav"
        silencio(CIERRE_SEG, a)
        auds.append(a)
        t += CIERRE_SEG
    filmar_todo(trabajos)
    mudo, voz = trabajo / "largo-mudo.mp4", trabajo / "largo-voz.wav"
    unir([Path(x["salida"]) for x in trabajos], mudo, trabajo)
    unir(auds, voz, trabajo)
    fondo, creditos = S.musica(trabajo / "musica", t + 2, salida.stem)
    S.mezclar(mudo, voz, salida, fondo, eventos, S.efectos(trabajo / "fx"), apagar_en=t if cierre else None)
    return marcas, creditos


# ------------------------------------------------------------------ Shorts
def _ass_t(s: float) -> str:
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def ass_short(palabras: list[tuple[float, float, str]], gancho: str, cierre: str, seg: float, cierre_seg=3.2) -> str:
    """Subtítulos del Short: gancho arriba los primeros 2,5 s, frases de 3 palabras abajo y el cartel final (pura)."""
    esc = lambda x: x.replace("\\", "").replace("{", "(").replace("}", ")")
    cab = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,DejaVu Sans,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,560,1
Style: Gancho,DejaVu Sans,84,&H0048D6F5,&H0048D6F5,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,260,1
Style: Cierre,DejaVu Sans,70,&H00FFFFFF,&H00FFFFFF,&H00000000,&HC0101010,-1,0,0,0,100,100,0,0,3,26,0,5,90,90,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = [f"Dialogue: 1,{_ass_t(0)},{_ass_t(min(2.5, seg))},Gancho,,0,0,0,,{{\\fad(120,200)}}{esc(gancho.upper())}"]
    fin_subs = max(0.0, seg - cierre_seg)
    for i in range(0, len(palabras), 3):
        grupo = palabras[i:i + 3]
        ini, fin = grupo[0][0], grupo[-1][1]
        if ini >= fin_subs:
            break
        ev.append(f"Dialogue: 0,{_ass_t(ini)},{_ass_t(min(fin, fin_subs))},Sub,,0,0,0,,{esc(' '.join(p for _, _, p in grupo))}")
    ev.append(f"Dialogue: 2,{_ass_t(fin_subs)},{_ass_t(seg)},Cierre,,0,0,0,,{{\\fad(200,0)}}{esc(cierre)}\\N▶ Está en el perfil del canal")
    return cab + "\n".join(ev) + "\n"


def short(imagenes: list[str], audio: str, palabras: list, gancho: str, cierre: str, trabajo: Path, salida: Path,
          fondo: str | None = None) -> float:
    """Un Short 9:16: las imágenes reales de su capítulo como copias impresas que entran y se apilan (una cada 2,4 s),
    la voz, subtítulos, gancho arriba, cartel final, música y un golpe al arrancar. Devuelve su largo."""
    trabajo.mkdir(parents=True, exist_ok=True)
    from voz import duracion
    seg = duracion(audio) + 0.6
    if seg > 59.5:
        raise ValueError(f"el Short dura {seg:.0f} s: tiene que quedar en menos de 60")
    n = max(1, round(seg / 2.4))
    trabajos, pila, eventos = [], [], []
    for i in range(n):
        r = imagenes[i % len(imagenes)]
        a, z = seg * i / n, seg * (i + 1) / n
        trabajos.append({"tipo": "copia", "img": r, "pila": pila[-2:], "cuadros": max(1, round(z * FPS) - round(a * FPS)),
                         "w": 1080, "h": 1920, "semilla": f"{salida.stem}-{i}", "salida": str(trabajo / f"s{i:03d}.mp4")})
        pila.append(r)
        if i:
            eventos.append((a + 0.05, "papel"))
    filmar_todo(trabajos)
    mudo = trabajo / "mudo.mp4"
    unir([Path(x["salida"]) for x in trabajos], mudo, trabajo)
    ass = trabajo / "subs.ass"
    ass.write_text(ass_short(palabras, gancho, cierre, seg), encoding="utf-8")
    con_subs = trabajo / "subs.mp4"
    ff("-i", str(mudo), "-vf", f"ass={ass}:fontsdir={E.LETRAS}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(con_subs))
    voz = trabajo / "voz.wav"
    ff("-i", audio, "-af", "apad=pad_dur=0.6", "-ar", "44100", "-ac", "1", "-t", f"{seg:.3f}", str(voz))
    S.mezclar(con_subs, voz, salida, fondo, [(0.0, "golpe")] + eventos, S.efectos(trabajo / "fx"), nivel_musica=0.26)
    return seg


# ------------------------------------------------------------------ miniatura
def miniatura(retrato: str | None, lineas: list[str], salida: Path, sub: str = "", w=1280, h=720,
              objeto: str | None = None, objeto_centro=(0.5, 0.5), objeto_recorte=None) -> None:
    """Como las del canal de referencia: el retrato real en sepia a la izquierda sobre fondo oscuro, y a la derecha
    2 o 3 líneas enormes en letra condensada: la primera blanca, la última amarilla. Opcional, una línea chica abajo."""
    img = E.mesa(w, h).copy()
    if retrato:
        foto = E.sepia(Image.open(retrato).convert("RGB"))
        foto = ImageEnhance.Contrast(foto).enhance(1.2)
        foto = ImageOps.fit(foto, (int(w * 0.56), h), centering=(0.5, 0.25))
        mascara = Image.new("L", foto.size, 255)
        dm = ImageDraw.Draw(mascara)
        for x in range(foto.width):   # se funde hacia la derecha con el fondo oscuro
            dm.line([(x, 0), (x, h)], fill=int(255 * min(1.0, max(0.0, (foto.width - x) / (foto.width * 0.45))) ** 1.3))
        img.paste(foto, (0, 0), mascara)
    if objeto:
        _objeto_marcado(img, objeto, w, h, objeto_centro, objeto_recorte)
    d = ImageDraw.Draw(img)
    pal = [p.upper() for p in lineas[:3]] or ["?"]
    tam = int(h * (0.24 if len(pal) <= 2 else 0.18))
    ancho = w * 0.52
    def f(t):
        return E.letra(E.CONDENSADA, t, "Bold")
    tam = min([tam] + [int(tam * ancho / max(1, d.textlength(p, font=f(tam)))) for p in pal])
    alto = tam * 1.02
    y = (h - alto * len(pal) - (tam * 0.45 if sub else 0)) / 2 - tam * 0.12
    for i, p in enumerate(pal):
        x = w * 0.965 - d.textlength(p, font=f(tam))
        color = (255, 206, 48) if i == len(pal) - 1 and len(pal) > 1 else (255, 255, 255)
        d.text((x, y), p, font=f(tam), fill=color, stroke_width=max(3, tam // 22), stroke_fill=(0, 0, 0))
        y += alto
    if sub:
        fs = E.letra(E.CONDENSADA, int(tam * 0.3), "Medium")
        d.text((w * 0.965 - d.textlength(sub.upper(), font=fs), y + tam * 0.08), sub.upper(), font=fs, fill=(240, 232, 214),
               stroke_width=2, stroke_fill=(0, 0, 0))
    img.save(salida, quality=93)


def _objeto_marcado(img, objeto: str, w: int, h: int, centro=(0.5, 0.5), recorte=None) -> None:
    """Lo que no encaja, en color y dentro de un círculo rojo sobre el retrato en sepia, con una flecha hacia el texto:
    la rareza que da intriga (por ejemplo, un huevo de chocolate sobre la mesa de la última cena)."""
    diam = int(h * 0.37)
    cx, cy = int(w * 0.125), int(h * 0.735)
    foto = Image.open(objeto).convert("RGB")
    if recorte:   # fracciones x0, y0, x1, y1 de la foto: para acercarse al objeto
        fw, fh = foto.size
        foto = foto.crop((int(recorte[0] * fw), int(recorte[1] * fh), int(recorte[2] * fw), int(recorte[3] * fh)))
    foto = ImageOps.fit(foto, (diam, diam), centering=tuple(centro))
    foto = ImageEnhance.Color(ImageEnhance.Contrast(foto).enhance(1.15)).enhance(1.25)
    circ = Image.new("L", (diam, diam), 0)
    ImageDraw.Draw(circ).ellipse((0, 0, diam - 1, diam - 1), fill=255)
    sombra = Image.new("L", (diam + 40, diam + 40), 0)
    ImageDraw.Draw(sombra).ellipse((20, 26, diam + 20, diam + 26), fill=170)
    img.paste((0, 0, 0), (cx - diam // 2 - 20, cy - diam // 2 - 20), sombra.filter(ImageFilter.GaussianBlur(14)))
    img.paste(foto, (cx - diam // 2, cy - diam // 2), circ)
    d = ImageDraw.Draw(img)
    rojo, grueso = (226, 28, 28), max(9, h // 70)
    d.ellipse((cx - diam // 2 - grueso, cy - diam // 2 - grueso, cx + diam // 2 + grueso, cy + diam // 2 + grueso),
              outline=rojo, width=grueso)
    # flecha desde el lado del texto hasta el borde del círculo
    x0, y0 = int(w * 0.60), int(h * 0.88)
    x1, y1 = cx + diam // 2 + grueso * 2, cy + int(diam * 0.12)
    d.line([(x0, y0), (x1, y1)], fill=rojo, width=grueso + 3)
    import math
    ang = math.atan2(y1 - y0, x1 - x0)
    largo_p = grueso * 4.2
    pts = [(x1, y1), (x1 - largo_p * math.cos(ang - 0.45), y1 - largo_p * math.sin(ang - 0.45)),
           (x1 - largo_p * math.cos(ang + 0.45), y1 - largo_p * math.sin(ang + 0.45))]
    d.polygon(pts, fill=rojo)


def medir(archivo: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                        "-of", "json", str(archivo)], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return {"seg": float(j["format"]["duration"]), "ancho": v["width"], "alto": v["height"],
            "audio": any(s["codec_type"] == "audio" for s in j["streams"])}
