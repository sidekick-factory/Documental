"""Arma los videos con ffmpeg: el largo (16:9) y los Shorts de enganche (9:16). Solo herramientas gratis.

largo(plan, trabajo, salida)  plan = [{"titulo": capítulo o None, "audio": mp3, "seg": s, "escenas": [(imagen, seg)]}]
short(partes, palabras, gancho, cierre, trabajo, salida)
miniatura(imagen, palabras, salida)
"""
from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

FPS = 30
TARJETA_SEG = 2.5
NEGRITA = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
AQUI = Path(__file__).resolve().parent
MUSICA = AQUI.parent / "musica"


def ff(*a: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)


def par(x: float) -> int:
    return int(x) // 2 * 2


def mover(n: int, seg: float) -> tuple[str, str]:
    """Movimiento lento de cámara para la escena n: paneos que alternan (pura)."""
    t = f"t/{max(seg, 0.1):.3f}"
    return [(f"(iw-ow)*{t}", "(ih-oh)/2"), (f"(iw-ow)*(1-{t})", "(ih-oh)/2"),
            ("(iw-ow)/2", f"(ih-oh)*{t}"), ("(iw-ow)/2", f"(ih-oh)*(1-{t})")][n % 4]


def clip_escena(img: str, seg: float, salida: Path, n: int, w=1920, h=1080) -> None:
    W, H = par(w * 1.12), par(h * 1.12)
    x, y = mover(n, seg)
    ff("-loop", "1", "-framerate", str(FPS), "-i", img, "-t", f"{seg:.3f}",
       "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},crop={w}:{h}:x='{x}':y='{y}',"
              f"eq=saturation=0.85:contrast=1.04,vignette=PI/5,format=yuv420p,setsar=1",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-an", str(salida))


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


def clip_tarjeta(arriba: str, titulo: str, salida: Path, w=1920, h=1080, seg=TARJETA_SEG) -> None:
    png = imagen_tarjeta(arriba, titulo, salida.with_suffix(".png"), w, h)
    ff("-loop", "1", "-framerate", str(FPS), "-i", str(png), "-t", f"{seg}",
       "-vf", f"fade=in:0:12,fade=out:st={seg - 0.4}:d=0.4,format=yuv420p,setsar=1",
       "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-an", str(salida))


def silencio(seg: float, salida: Path) -> None:
    ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{seg:.3f}", "-c:a", "pcm_s16le", str(salida))


def a_wav(mp3: str, salida: Path) -> None:
    ff("-i", mp3, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(salida))


def unir(lista: list[Path], salida: Path, trabajo: Path, copiar=True) -> None:
    txt = trabajo / (salida.stem + "-lista.txt")
    txt.write_text("".join(f"file '{p.resolve()}'\n" for p in lista), encoding="utf-8")
    ff("-f", "concat", "-safe", "0", "-i", str(txt), *(["-c", "copy"] if copiar else []), str(salida))


def mezclar(video: Path, voz: Path, salida: Path, musica_vol=0.07) -> None:
    pistas = sorted(MUSICA.glob("*.mp3")) if MUSICA.is_dir() else []
    if pistas:
        m = random.Random(video.name).choice(pistas)
        ff("-i", str(video), "-i", str(voz), "-stream_loop", "-1", "-i", str(m),
           "-filter_complex", f"[2:a]volume={musica_vol}[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0,"
                              "loudnorm=I=-16:TP=-1.5[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(salida))
    else:
        ff("-i", str(video), "-i", str(voz), "-filter_complex", "[1:a]loudnorm=I=-16:TP=-1.5[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(salida))


def largo(plan: list[dict], trabajo: Path, salida: Path) -> list[tuple[float, str]]:
    """Arma el video largo. Devuelve las marcas de capítulo [(segundo, título)] para la descripción."""
    trabajo.mkdir(parents=True, exist_ok=True)
    vids, auds, marcas, t, n = [], [], [], 0.0, 0
    for k, b in enumerate(plan):
        if b.get("titulo"):
            marcas.append((t, b["titulo"]))
            v, a = trabajo / f"t{k:03d}.mp4", trabajo / f"t{k:03d}.wav"
            clip_tarjeta(f"CAPÍTULO {len(marcas) - (0 if plan[0].get('titulo') else 1)}", b["titulo"], v)
            silencio(TARJETA_SEG, a)
            vids.append(v)
            auds.append(a)
            t += TARJETA_SEG
        elif k == 0:
            marcas.append((0.0, "Introducción"))
        a = trabajo / f"b{k:03d}.wav"
        a_wav(b["audio"], a)
        auds.append(a)
        for img, seg in b["escenas"]:
            v = trabajo / f"e{n:04d}.mp4"
            clip_escena(img, seg, v, n)
            vids.append(v)
            n += 1
        t += b["seg"]
    mudo, voz = trabajo / "largo-mudo.mp4", trabajo / "largo-voz.wav"
    unir(vids, mudo, trabajo)
    unir(auds, voz, trabajo)
    mezclar(mudo, voz, salida)
    return marcas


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


def short(imagenes: list[str], audio: str, palabras: list, gancho: str, cierre: str, trabajo: Path, salida: Path) -> float:
    """Arma un Short 9:16 con las imágenes de su capítulo, la voz, subtítulos, gancho y cartel final. Devuelve su largo."""
    trabajo.mkdir(parents=True, exist_ok=True)
    from voz import duracion
    seg = duracion(audio) + 0.6
    if seg > 59.5:
        raise ValueError(f"el Short dura {seg:.0f} s: tiene que quedar en menos de 60")
    tramo = max(3.0, min(7.0, seg / max(1, len(imagenes))))
    clips, t, n = [], 0.0, 0
    while t < seg - 0.01:
        d = min(tramo, seg - t)
        v = trabajo / f"s{n:03d}.mp4"
        clip_escena(imagenes[n % len(imagenes)], d, v, n, 1080, 1920)
        clips.append(v)
        t += d
        n += 1
    mudo = trabajo / "mudo.mp4"
    unir(clips, mudo, trabajo)
    ass = trabajo / "subs.ass"
    ass.write_text(ass_short(palabras, gancho, cierre, seg), encoding="utf-8")
    con_subs = trabajo / "subs.mp4"
    ff("-i", str(mudo), "-vf", f"ass={ass}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(con_subs))
    voz = trabajo / "voz.wav"
    ff("-i", audio, "-af", "apad=pad_dur=0.6", "-ar", "44100", "-ac", "1", "-t", f"{seg:.3f}", str(voz))
    mezclar(con_subs, voz, salida, musica_vol=0.09)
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
