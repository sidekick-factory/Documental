"""La voz del canal. Gratis por defecto (Edge TTS); tu voz clonada (Cartesia) se enchufa después, con tu «sí».

decir(texto, mp3) -> {"seg": duración, "palabras": [(inicio, fin, palabra), ...]}
Con VOZ_MOTOR=prueba no usa la red: deja silencio del largo que tendría la frase (para las pruebas).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
from pathlib import Path

VOZ = os.environ.get("VOZ", "es-MX-JorgeNeural")     # calma y neutra; es-AR-TomasNeural si se prefiere rioplatense
RITMO = os.environ.get("VOZ_RITMO", "-6%")             # un poco más lenta, como el canal de referencia
PALABRAS_SEG = 2.5


def duracion(archivo: str | Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(archivo)],
                       capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def repartir(texto: str, seg: float) -> list[tuple[float, float, str]]:
    """Si la voz no da el tiempo de cada palabra, se reparte parejo según el largo de cada una (pura)."""
    ps = re.findall(r"\S+", texto or "")
    if not ps:
        return []
    pesos = [len(p) + 2 for p in ps]
    tot = sum(pesos)
    out, t = [], 0.0
    for p, w in zip(ps, pesos):
        d = seg * w / tot
        out.append((round(t, 3), round(t + d, 3), p))
        t += d
    return out


def _prueba(texto: str, mp3: Path) -> dict:
    seg = max(1.0, len(re.findall(r"\w+", texto)) / PALABRAS_SEG)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{seg:.2f}",
                    "-c:a", "libmp3lame", "-q:a", "6", str(mp3)], check=True)
    return {"seg": duracion(mp3), "palabras": repartir(texto, seg)}


async def _edge(texto: str, mp3: Path) -> list[tuple[float, float, str]]:
    import edge_tts  # se instala en la fábrica (pip install edge-tts)
    try:
        com = edge_tts.Communicate(texto, VOZ, rate=RITMO, boundary="WordBoundary")
    except TypeError:  # versiones viejas: ya daban palabra por palabra
        com = edge_tts.Communicate(texto, VOZ, rate=RITMO)
    palabras = []
    with open(mp3, "wb") as f:
        async for c in com.stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":
                ini = c["offset"] / 1e7
                palabras.append((round(ini, 3), round(ini + c["duration"] / 1e7, 3), c["text"]))
    return palabras


def decir(texto: str, mp3: str | Path) -> dict:
    mp3 = Path(mp3)
    mp3.parent.mkdir(parents=True, exist_ok=True)
    motor = os.environ.get("VOZ_MOTOR", "edge")
    if motor == "prueba":
        return _prueba(texto, mp3)
    if motor != "edge":
        raise SystemExit(f"Motor de voz «{motor}» todavía no está enchufado (la voz clonada espera tu «sí»).")
    palabras = asyncio.run(_edge(texto, mp3))
    seg = duracion(mp3)
    return {"seg": seg, "palabras": palabras or repartir(texto, seg)}
