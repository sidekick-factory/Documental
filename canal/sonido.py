"""El sonido del documental además de la voz: música de fondo libre y golpes de sonido en los cambios de capítulo.

    efectos(carpeta)                      -> {"barrido": wav, "golpe": wav}   (hechos aquí, sin derechos de nadie)
    musica(carpeta, seg, semilla)         -> (pista de fondo .wav del largo pedido, créditos) o (None, [])
    mezclar(video, voz, salida, fondo, eventos, efectos)   video final con voz + música que baja cuando se habla + golpes

La música sale de grabaciones de dominio público o CC0 de Wikimedia Commons (piano clásico: Satie, Chopin, Debussy,
Beethoven, Bach…), sin condiciones para usarla en un video. Igual puede llegar un reclamo automático de YouTube, por
eso cada video se sube primero en privado. Con MUSICA=no (o sin red) el video sale sin música.
"""
from __future__ import annotations

import math
import os
import random
import re
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

AQUI = Path(__file__).resolve().parent
LOCAL = AQUI.parent / "musica"   # pistas propias (mp3/ogg/wav) que se pongan a mano: tienen prioridad
API = "https://commons.wikimedia.org/w/api.php"
AGENTE = {"User-Agent": "fabrica-documental/1.2 (https://github.com/sidekick-factory/documental; videos educativos)"}
# piezas tranquilas o melancólicas: acompañan una historia sin pisarla (nada alegre de más, nada con voz)
BUSQUEDAS = ["Gymnopédie Satie", "Gnossienne Satie", "Chopin Nocturne", "Chopin Prelude E minor", "Clair de lune Debussy",
             "Beethoven Moonlight Sonata", "Bach Air orchestral suite", "Chopin Prelude Raindrop", "Debussy Rêverie",
             "Satie Gymnopedie piano"]
# pistas sueltas de una orquesta, ensayos, voces o grabaciones de un intérprete con sello: no sirven de fondo
NO_MUSICA = re.compile(r"speech|spoken|voice|vocal|midi|sample|backing|track|bass|stem|karaoke|minus|accompan|"
                       r"rehears|lesson|excerpt|fragment|menuhin|ringtone|\bpart\b", re.I)
RATE = 44100


# ------------------------------------------------------------------ golpes de sonido (síntesis propia)
def _wav(ruta: Path, muestras: list[float], rate=RATE) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    pico = max(1e-6, max(abs(x) for x in muestras))
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(32000 * 0.9 * x / pico)) for x in muestras))
    return ruta


def barrido(seg=1.1, semilla=7) -> list[float]:
    """Un «whoosh»: ruido que sube y baja de brillo y de volumen (pura)."""
    rnd = random.Random(semilla)
    n = int(seg * RATE)
    out, lp, lp2 = [], 0.0, 0.0
    for i in range(n):
        t = i / n
        env = math.sin(math.pi * t) ** 2.2
        corte = 300 + 5200 * math.sin(math.pi * min(1.0, t * 1.15)) ** 3   # el brillo sube y baja
        a = 1 - math.exp(-2 * math.pi * corte / RATE)
        x = rnd.uniform(-1, 1)
        lp += a * (x - lp)
        lp2 += a * (lp - lp2)
        out.append(lp2 * env)
    return out


def golpe(seg=1.8) -> list[float]:
    """Un golpe grave de cine: una nota muy baja que cae y se apaga, con un ataque seco (pura)."""
    n = int(seg * RATE)
    out, fase = [], 0.0
    rnd = random.Random(3)
    for i in range(n):
        t = i / RATE
        f = 38 + 34 * math.exp(-t * 6)
        fase += 2 * math.pi * f / RATE
        cuerpo = math.sin(fase) * math.exp(-t * 2.4)
        ataque = rnd.uniform(-1, 1) * math.exp(-t * 60) * 0.35
        out.append(cuerpo + ataque)
    return out


def papel(seg=0.42, semilla=5) -> list[float]:
    """Una hoja que se desliza sobre la mesa: ruido agudo y suave con algunos crujidos (pura)."""
    rnd = random.Random(semilla)
    n = int(seg * RATE)
    out, lp, hp_prev, x_prev = [], 0.0, 0.0, 0.0
    for i in range(n):
        t = i / n
        env = math.sin(math.pi * min(1.0, t * 1.4)) ** 1.5 * (1 - t) ** 0.6
        x = rnd.uniform(-1, 1) * (3.0 if rnd.random() < 0.004 else 1.0)
        hp = 0.92 * (hp_prev + x - x_prev)   # se quitan los graves: suena a papel, no a viento
        hp_prev, x_prev = hp, x
        lp += 0.5 * (hp - lp)
        out.append(lp * env)
    return out


def efectos(carpeta: Path) -> dict:
    return {"barrido": str(_wav(carpeta / "barrido.wav", barrido())), "golpe": str(_wav(carpeta / "golpe.wav", golpe())),
            "zumbido": str(_wav(carpeta / "zumbido.wav", barrido(0.5, 9))), "papel": str(_wav(carpeta / "papel.wav", papel()))}


VOLUMEN = {"barrido": 0.35, "golpe": 0.35, "zumbido": 0.2, "papel": 0.16}


# ------------------------------------------------------------------ música de fondo
def ff(*a: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)


def dur(ruta: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", ruta],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _buscar_commons(carpeta: Path, cuantas: int, semilla: str) -> list[dict]:
    import requests
    sys.path.insert(0, str(AQUI))
    from imagenes import es_libre, limpiar
    busquedas = BUSQUEDAS[:]
    random.Random(semilla).shuffle(busquedas)
    out = []
    for q in busquedas:
        if len(out) >= cuantas:
            break
        try:
            r = requests.get(API, headers=AGENTE, timeout=30, params={
                "action": "query", "format": "json", "generator": "search", "gsrsearch": q + " filetype:audio",
                "gsrnamespace": 6, "gsrlimit": 8, "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime"})
            paginas = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        except Exception as e:
            print(f"[musica] «{q}»: la búsqueda falló ({type(e).__name__})", file=sys.stderr)
            time.sleep(2)
            continue
        for p in paginas:
            ii = (p.get("imageinfo") or [{}])[0]
            meta = ii.get("extmetadata") or {}
            titulo = p.get("title", "").replace("File:", "")
            if not es_libre(meta) or not (ii.get("mime") or "").startswith(("audio/", "application/ogg")):
                continue
            if ii.get("size", 0) > 80_000_000 or NO_MUSICA.search(titulo):
                continue
            destino = carpeta / f"m{len(out)}{Path(ii['url']).suffix.lower() or '.ogg'}"
            try:
                rr = requests.get(ii["url"], headers=AGENTE, timeout=120)
                rr.raise_for_status()
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(rr.content)
            except Exception as e:
                print(f"[musica] {titulo}: no se pudo bajar ({type(e).__name__})", file=sys.stderr)
                continue
            if dur(str(destino)) < 90:   # muy corta para fondo
                continue
            out.append({"archivo": str(destino), "titulo": titulo, "autor": limpiar((meta.get("Artist") or {}).get("value")),
                        "licencia": (meta.get("LicenseShortName") or {}).get("value", "Dominio público"),
                        "url": ii.get("descriptionurl", "")})
            break   # una por búsqueda: variedad de piezas
        time.sleep(0.5)
    return out


def musica(carpeta: Path, seg: float, semilla: str = "") -> tuple[str | None, list[dict]]:
    """Una pista de fondo del largo pedido: varias piezas una tras otra, con fundidos de 4 s entre ellas."""
    if os.environ.get("MUSICA") == "no":
        return None, []
    carpeta.mkdir(parents=True, exist_ok=True)
    propias = sorted(p for p in LOCAL.glob("*") if p.suffix.lower() in (".mp3", ".ogg", ".wav", ".flac")) if LOCAL.is_dir() else []
    piezas = [{"archivo": str(p), "titulo": p.stem, "autor": "", "licencia": "propia", "url": ""} for p in propias]
    if not piezas:
        try:
            piezas = _buscar_commons(carpeta, 5, semilla)
        except Exception as e:
            print(f"[musica] sin música ({type(e).__name__} {e})", file=sys.stderr)
            piezas = []
    if not piezas:
        return None, []
    # cada pieza a wav estéreo parejo; se encadenan hasta cubrir el largo
    wavs = []
    for k, p in enumerate(piezas):
        w = carpeta / f"p{k}.wav"
        ff("-i", p["archivo"], "-ac", "2", "-ar", str(RATE), "-af", "loudnorm=I=-20:TP=-2", str(w))
        wavs.append((str(w), dur(str(w))))
    orden, total = [], 0.0
    while total < seg + 5:
        for w in wavs:
            orden.append(w[0])
            total += w[1] - 4
            if total >= seg + 5:
                break
    salida = carpeta / "fondo.wav"
    if len(orden) == 1:
        ff("-i", orden[0], "-t", f"{seg:.2f}", str(salida))
    else:
        entradas = sum((["-i", w] for w in orden), [])
        cadena, previo = [], "[0:a]"
        for i in range(1, len(orden)):
            fuera = f"[x{i}]"
            cadena.append(f"{previo}[{i}:a]acrossfade=d=4:c1=tri:c2=tri{fuera}")
            previo = fuera
        ff(*entradas, "-filter_complex", ";".join(cadena), "-map", previo, "-t", f"{seg:.2f}", str(salida))
    return str(salida), piezas


# ------------------------------------------------------------------ la mezcla final
def pista_efectos(eventos: list[tuple[float, str]], fx: dict, salida: Path) -> Path:
    """Una pista mono con cada efecto en su segundo, ya con su volumen (numpy si está; si no, Python puro)."""
    sonidos = {}
    for tipo, ruta in fx.items():
        with wave.open(ruta) as w:
            crudo = w.readframes(w.getnframes())
        sonidos[tipo] = [v / 32768 * VOLUMEN.get(tipo, 0.3) for v in struct.unpack(f"<{len(crudo) // 2}h", crudo)]
    fin = max(int((s + 2.5) * RATE) for s, _ in eventos)
    try:
        import numpy as np
        pista = np.zeros(fin, dtype=np.float32)
        for s, t in eventos:
            x = np.array(sonidos[t], dtype=np.float32)
            i = max(0, int(s * RATE))
            pista[i:i + len(x)] += x[:fin - i]
        datos = (np.clip(pista, -1, 1) * 32767).astype("<i2").tobytes()
    except ImportError:
        pista = [0.0] * fin
        for s, t in eventos:
            i = max(0, int(s * RATE))
            for j, v in enumerate(sonidos[t][:fin - i]):
                pista[i + j] += v
        datos = b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32767)) for v in pista)
    with wave.open(str(salida), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(datos)
    return salida


def mezclar(video: Path, voz: Path, salida: Path, fondo: str | None = None, eventos: list[tuple[float, str]] = (),
            fx: dict | None = None, nivel_musica: float = 0.22, apagar_en: float | None = None) -> None:
    """Voz al frente; la música de fondo baja sola cuando se habla (y sube en las pausas); golpes en los eventos
    [(segundo, "barrido"|"golpe")]. Todo normalizado a -16 LUFS, como YouTube."""
    entradas = ["-i", str(video), "-i", str(voz)]
    filtros = ["[1:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit=2[v][vs]"]
    mezcla = ["[v]"]
    n = 2
    if fondo:
        entradas += ["-i", fondo]
        apagar = f",afade=t=out:st={max(0.0, apagar_en - 6):.2f}:d=6" if apagar_en else ""   # la música se va despacio al final
        filtros.append(f"[{n}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={nivel_musica}{apagar}[m0]")
        filtros.append("[m0][vs]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=600:makeup=1[m]")
        mezcla.append("[m]")
        n += 1
    else:
        filtros[0] = "[1:a]aformat=sample_rates=44100:channel_layouts=stereo[v]"
    if fx and eventos:   # todos los golpes, barridos y papeles en una sola pista (miles de entradas a ffmpeg no escalan)
        pista = Path(next(iter(fx.values()))).parent / f"{salida.stem}-efectos.wav"
        pista_efectos(eventos, fx, pista)
        entradas += ["-i", str(pista)]
        filtros.append(f"[{n}:a]aformat=sample_rates=44100:channel_layouts=stereo[fx]")
        mezcla.append("[fx]")
        n += 1
    filtros.append("".join(mezcla) + f"amix=inputs={len(mezcla)}:duration=first:normalize=0:dropout_transition=0,"
                   "loudnorm=I=-16:TP=-1.5[a]")
    ff(*entradas, "-filter_complex", ";".join(filtros), "-map", "0:v", "-map", "[a]", "-c:v", "copy",
       "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(salida))
