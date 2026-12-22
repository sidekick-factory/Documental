"""Sube una producción aprobada: primero el video largo, después sus Shorts con el enlace al largo. Todo en PRIVADO.

    python canal/subir.py <carpeta de la producción>

Solo lo corre la fábrica cuando marcas «Publicar» en la lista «aprobacion-documental». Necesita las claves de YouTube
(secretos). Anota cada subida en canal/subidas.jsonl, que es lo que mide medir.py.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from medir import faltan_claves, token  # noqa: E402

ENLACE = "{ENLACE_LARGO}"


def poner_enlace(texto: str, video_id: str) -> str:
    """Cambia la marca por el enlace del video largo ya subido (pura)."""
    return texto.replace(ENLACE, f"https://youtu.be/{video_id}")


def subir_video(tok: str, mp4: Path, titulo: str, desc: str) -> str:
    meta = {"snippet": {"title": titulo[:100], "description": desc[:4900], "categoryId": "27",
                        "defaultLanguage": "es", "defaultAudioLanguage": "es"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    datos = mp4.read_bytes()
    ini = urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                                 data=json.dumps(meta).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json; charset=UTF-8",
                                          "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(datos))})
    destino = urllib.request.urlopen(ini, timeout=60).headers["Location"]
    put = urllib.request.Request(destino, data=datos, method="PUT", headers={"Authorization": "Bearer " + tok, "Content-Type": "video/mp4"})
    return json.load(urllib.request.urlopen(put, timeout=1800))["id"]


def poner_miniatura(tok: str, video_id: str, jpg: Path) -> bool:
    try:
        req = urllib.request.Request(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}",
                                     data=jpg.read_bytes(), method="POST", headers={"Authorization": "Bearer " + tok, "Content-Type": "image/jpeg"})
        urllib.request.urlopen(req, timeout=120)
        return True
    except Exception:
        return False   # YouTube solo deja miniaturas propias en canales verificados: se avisa, no se corta


def main(carpeta: Path) -> int:
    if faltan_claves():
        print("Faltan las claves de YouTube (" + ", ".join(faltan_claves()) + "). No se sube nada.")
        return 1
    man = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    if man.get("prueba"):
        print("Es una producción de prueba: no se sube.")
        return 1
    tok = token()
    dia = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")
    reg = AQUI / "subidas.jsonl"
    L = man["largo"]
    vid = subir_video(tok, carpeta / L["archivo"], man["titulo"], L["descripcion"])
    mini = poner_miniatura(tok, vid, carpeta / L["miniatura"])
    lineas = [{"ok": True, "video": vid, "largo": True, "titulo": man["titulo"], "nombre": man["id"], "canal": man["canal"],
               "idioma": man["idioma"], "dia": dia, "miniatura": mini}]
    for s in man["shorts"]:
        sid = subir_video(tok, carpeta / s["archivo"], s["titulo"], poner_enlace(s["descripcion"], vid))
        lineas.append({"ok": True, "video": sid, "largo": False, "titulo": s["titulo"], "nombre": man["id"], "canal": man["canal"],
                       "idioma": man["idioma"], "dia": dia, "lleva_a": vid})
    with reg.open("a", encoding="utf-8") as f:
        for l in lineas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    print(f"Subido en privado: largo {vid} y {len(lineas) - 1} Shorts que llevan a él." + ("" if mini else " La miniatura no se pudo poner (canal sin verificar)."))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])) if len(sys.argv) > 1 else 2)
