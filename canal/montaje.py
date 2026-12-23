"""Arma los videos con ffmpeg: el largo (16:9) y los Shorts de enganche (9:16). Solo herramientas gratis.

largo(plan, trabajo, salida)  plan = [{"titulo": capítulo o None, "audio": mp3, "seg": s,
                                       "escenas": [{"imagenes": [rutas], "seg": s, "rotulo": "1577 · el cometa"}]}]
short(imagenes, audio, palabras, gancho, cierre, trabajo, salida)
La cámara (camara.py) hace una toma nueva cada 3 a 4 segundos; el sonido (sonido.py) pone música libre y golpes.
miniatura(imagen, palabras, salida)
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
NEGRITA = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
AQUI = Path(__file__).resolve().parent
MUSICA = AQUI.parent / "musica"
sys.path.insert(0, str(AQUI))
import camara as C  # noqa: E402
import sonido as S  # noqa: E402


def ff(*a: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)


def imagen_tarjeta(arriba: str, titulo: str, salida: Path, w=1920, h=1080) -> Path:
    img = Image.new("RGB", (w, h), (14, 12, 10))
    d = ImageDraw.Draw(img)
    f1, f2 = ImageFont.truetype(NEGRITA, int(h * 0.035)), ImageFont.truetype(SERIF, int(h * 0.07))
    d.text(((w - d.textlength(arriba, font=f1)) / 2, h * 0.38), arriba, font=f1, fill=(214, 168, 72))
    lineas, l = [], ""
    for p in titulo.split():
        if d.textlength((l + " " + p).strip(), font=f2) > w * 0.8 and l:
            lineas.append(l)
            l = p
        else:
            l = (l + " " + p).strip()
    lineas.append(l)
    y = h * 0.46
    for l in lineas[:3]:
        d.text(((w - d.textlength(l, font=f2)) / 2, y), l, font=f2, fill=(240, 232, 214))
        y += h * 0.09
    img.save(salida)
    return salida


def silencio(seg: float, salida: Path) -> None:
    ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{seg:.3f}", "-c:a", "pcm_s16le", str(salida))


def a_wav(mp3: str, salida: Path) -> None:
    ff("-i", mp3, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(salida))


def unir(lista: list[Path], salida: Path, trabajo: Path, copiar=True) -> None:
    txt = trabajo / (salida.stem + "-lista.txt")
    txt.write_text("".join(f"file '{p.resolve()}'\n" for p in lista), encoding="utf-8")
    ff("-f", "concat", "-safe", "0", "-i", str(txt), *(["-c", "copy"] if copiar else []), str(salida))


def _filmar(trabajo_toma: tuple) -> str:
    """Un trabajo de la cámara (en un proceso aparte, para usar todos los núcleos)."""
    toma, ruta, salida, w, h, rotulo, fundido = trabajo_toma
    C.render(toma, C.Fuente(ruta, w / h, w), Path(salida), w, h, rotulo, fundido)
    return salida


def _analizar(arg: tuple) -> tuple[str, dict]:
    ruta, w, h = arg
    return ruta, C.Fuente(ruta, w / h, w).info()


def filmar_todo(trabajos: list[tuple]) -> None:
    rutas = sorted({t[1] for t in trabajos})
    with Pool(max(1, os.cpu_count() or 2)) as p:
        for k, _ in enumerate(p.imap_unordered(_filmar, trabajos, chunksize=2), 1):
            if k % 50 == 0:
                print(f"[camara] {k} de {len(trabajos)} tomas ({len(rutas)} imágenes)", file=sys.stderr, flush=True)


def analizar_todo(rutas: list[str], w: int, h: int) -> dict:
    """Caras, detalles y recorte de cada imagen, una sola vez y en paralelo (queda guardado junto a la imagen)."""
    with Pool(max(1, os.cpu_count() or 2)) as p:
        return dict(p.map(_analizar, [(r, w, h) for r in sorted(set(rutas))]))


def largo(plan: list[dict], trabajo: Path, salida: Path) -> tuple[list[tuple[float, str]], list[dict]]:
    """Arma el video largo. Devuelve las marcas de capítulo [(segundo, título)] y los créditos de la música."""
    trabajo.mkdir(parents=True, exist_ok=True)
    info = analizar_todo([r for b in plan for e in b["escenas"] for r in e["imagenes"]], 1920, 1080)
    for b in plan:
        for e in b["escenas"]:
            for r in e.get("tarjetas", []):
                info[r] = {**info[r], "tarjeta": True}
    vids, auds, marcas, eventos, trabajos, t = [], [], [], [], [], 0.0
    for k, b in enumerate(plan):
        if b.get("titulo"):
            marcas.append((t, b["titulo"]))
            png = imagen_tarjeta(f"CAPÍTULO {len(marcas) - (0 if plan[0].get('titulo') else 1)}", b["titulo"], trabajo / f"t{k:03d}.png")
            v, a = trabajo / f"t{k:03d}.mp4", trabajo / f"t{k:03d}.wav"
            trabajos.append(({"img": 0, "seg": TARJETA_SEG, "tipo": "acercar", "a": (0.5, 0.5, 1.0), "b": (0.5, 0.5, 1.05)},
                             str(png), str(v), 1920, 1080, "", True))
            silencio(TARJETA_SEG, a)
            vids.append(v)
            auds.append(a)
            eventos += [(max(0.0, t - 0.55), "barrido"), (t + 0.05, "golpe")]
            t += TARJETA_SEG
        elif k == 0:
            marcas.append((0.0, "Introducción"))
        a = trabajo / f"b{k:03d}.wav"
        a_wav(b["audio"], a)
        auds.append(a)
        te = t
        for m, e in enumerate(b["escenas"]):
            rutas = e["imagenes"]
            tomas = C.planear(e["seg"], [info[r] for r in rutas], te, f"{k}-{m}")
            for n, toma in enumerate(tomas):
                v = trabajo / f"e{k:03d}-{m:02d}-{n:02d}.mp4"
                trabajos.append((toma, rutas[toma["img"]], str(v), 1920, 1080, e.get("rotulo", "") if n == 0 else "", False))
                vids.append(v)
            te += e["seg"]
        t += b["seg"]
    filmar_todo(trabajos)
    mudo, voz = trabajo / "largo-mudo.mp4", trabajo / "largo-voz.wav"
    unir(vids, mudo, trabajo)
    unir(auds, voz, trabajo)
    fondo, creditos = S.musica(trabajo / "musica", t + 2, salida.stem)
    S.mezclar(mudo, voz, salida, fondo, eventos, S.efectos(trabajo / "fx"))
    return marcas, creditos


def tiempos_escenas(seg: float, escenas: list[dict]) -> list[float]:
    """Cuánto dura cada escena dentro de su bloque: según lo largo de su frase (pura). Nunca menos de 2,5 s."""
    if not escenas:
        return []
    pesos = [max(3, len((e.get("texto") or "").split())) for e in escenas]
    crudo = [seg * p / sum(pesos) for p in pesos]
    while len(crudo) > 1 and min(crudo) < 2.5:   # escenas muy cortas se funden con la vecina
        i = crudo.index(min(crudo))
        x = crudo.pop(i)
        crudo[i - 1 if i > 0 else 0] += x
    return [round(x, 3) for x in crudo]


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
    """Arma un Short 9:16 con las imágenes de su capítulo (una toma nueva cada 2 segundos), la voz, subtítulos, gancho,
    cartel final, música y un golpe al arrancar. Devuelve su largo."""
    trabajo.mkdir(parents=True, exist_ok=True)
    from voz import duracion
    seg = duracion(audio) + 0.6
    if seg > 59.5:
        raise ValueError(f"el Short dura {seg:.0f} s: tiene que quedar en menos de 60")
    info = analizar_todo(imagenes, 1080, 1920)
    for r in imagenes:
        if Path(r).name == "tarjeta.jpg":
            info[r] = {**info[r], "tarjeta": True}
    tomas = C.planear(seg, [info[r] for r in imagenes], 0, salida.stem, base=2.1)
    trabajos, clips = [], []
    for n, toma in enumerate(tomas):
        v = trabajo / f"s{n:03d}.mp4"
        trabajos.append((toma, imagenes[toma["img"]], str(v), 1080, 1920, "", False))
        clips.append(v)
    filmar_todo(trabajos)
    mudo = trabajo / "mudo.mp4"
    unir(clips, mudo, trabajo)
    ass = trabajo / "subs.ass"
    ass.write_text(ass_short(palabras, gancho, cierre, seg), encoding="utf-8")
    con_subs = trabajo / "subs.mp4"
    ff("-i", str(mudo), "-vf", f"ass={ass}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(con_subs))
    voz = trabajo / "voz.wav"
    ff("-i", audio, "-af", "apad=pad_dur=0.6", "-ar", "44100", "-ac", "1", "-t", f"{seg:.3f}", str(voz))
    S.mezclar(con_subs, voz, salida, fondo, [(0.0, "golpe")], S.efectos(trabajo / "fx"), nivel_musica=0.26)
    return seg


# ------------------------------------------------------------------ miniatura
def miniatura(imagen: str, palabras: list[str], salida: Path, w=1280, h=720) -> None:
    """Retrato oscuro y sepia a la izquierda, 2 o 3 palabras enormes a la derecha en blanco y amarillo."""
    base = Image.open(imagen).convert("RGB")
    base = ImageOps.fit(base, (w, h), centering=(0.3, 0.3))
    gris = ImageOps.grayscale(base)
    sepia = ImageOps.colorize(gris, (20, 14, 8), (232, 206, 160))
    sepia = ImageEnhance.Contrast(sepia).enhance(1.25)
    sombra = Image.new("L", (w, h), 0)
    ds = ImageDraw.Draw(sombra)
    for x in range(w):
        ds.line([(x, 0), (x, h)], fill=int(235 * max(0, (x - w * 0.35) / (w * 0.65)) ** 0.8))
    img = Image.composite(Image.new("RGB", (w, h), (8, 6, 4)), sepia, sombra)
    d = ImageDraw.Draw(img)
    pal = [p.upper() for p in palabras[:3]] or ["?"]
    tam = int(h * (0.24 if len(pal) <= 2 else 0.19))
    y = (h - tam * 1.08 * len(pal)) / 2
    for i, p in enumerate(pal):
        f = ImageFont.truetype(NEGRITA, tam)
        while d.textlength(p, font=f) > w * 0.55 and tam > 40:
            tam -= 6
            f = ImageFont.truetype(NEGRITA, tam)
        x = w * 0.97 - d.textlength(p, font=f)
        color = (255, 214, 64) if i == len(pal) - 1 else (255, 255, 255)
        d.text((x, y), p, font=f, fill=color, stroke_width=max(4, tam // 18), stroke_fill=(0, 0, 0))
        y += tam * 1.08
    img.save(salida, quality=92)


def medir(archivo: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                        "-of", "json", str(archivo)], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return {"seg": float(j["format"]["duration"]), "ancho": v["width"], "alto": v["height"],
            "audio": any(s["codec_type"] == "audio" for s in j["streams"])}
