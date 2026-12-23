"""Una producción completa: del guion al video largo, sus Shorts de enganche, la miniatura y los textos.

    python canal/produccion.py <guion.json> <carpeta de salida> [--prueba]

--prueba: sin red (voz en silencio y tarjetas en vez de fotos) y acepta un guion corto. Para probar la cadena.
Deja en la salida: largo.mp4, short-1.mp4…, miniatura.jpg, largo.srt y manifiesto.json (lo que se aprueba y se sube).
Nada se sube desde aquí.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import guion as G  # noqa: E402
import imagenes as I  # noqa: E402
import montaje as M  # noqa: E402
import voz as V  # noqa: E402

ENLACE = "{ENLACE_LARGO}"   # subir.py lo cambia por el enlace del video largo ya subido


def srt(bloques: list[dict]) -> str:
    """Subtítulos del largo, frases de hasta 8 palabras, con el tiempo de cada bloque sumado (pura)."""
    def t(s):
        ms = int(round(s * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    out, n = [], 1
    for b in bloques:
        ps = b["palabras"]
        for i in range(0, len(ps), 8):
            g = ps[i:i + 8]
            out.append(f"{n}\n{t(b['inicio'] + g[0][0])} --> {t(b['inicio'] + g[-1][1])}\n{' '.join(p for _, _, p in g)}\n")
            n += 1
    return "\n".join(out)


def rotulo(e: dict, m: int) -> str:
    """El cartelito de abajo a la izquierda: la fecha o el lugar de la escena, cuando su frase tiene un año (pura).
    El guion puede darlo con "rotulo"; si no, se usa la frase corta de la escena."""
    if e.get("rotulo"):
        return str(e["rotulo"])[:48]
    texto = (e.get("texto") or "").strip()
    return texto[:48] if re.search(r"\b1\d{3}\b", texto) and len(texto) <= 48 else ""


def imagenes_short(imgs_cap: list[list[str]], k: int, carpeta: Path, gancho: str) -> list[str]:
    """Imágenes reales para el Short: las de su capítulo y, si son pocas, las de los capítulos vecinos.
    Si no hay ninguna, una tarjeta vertical con el gancho (nunca una tarjeta horizontal recortada)."""
    k = k if 0 <= k < len(imgs_cap) else 0
    out = list(imgs_cap[k])
    for d in (1, -1, 2, -2):
        if len(out) >= 6:
            break
        if 0 <= k + d < len(imgs_cap):
            out += [r for r in imgs_cap[k + d] if r not in out]
    return out[:12] or [I.tarjeta(gancho, carpeta / "tarjeta.jpg", 1080, 1920)["archivo"]]


def producir(g: dict, sal: Path, prueba=False) -> dict:
    mal = G.revisar(g, largo=(0, G.LARGO_MAX) if prueba else (G.LARGO_MIN, G.LARGO_MAX))
    if mal:
        raise SystemExit("El guion no pasa el control:\n- " + "\n- ".join(mal))
    if prueba:
        os.environ.setdefault("VOZ_MOTOR", "prueba")
        os.environ.setdefault("IMAGENES", "prueba")
        os.environ.setdefault("MUSICA", "no")
    sal.mkdir(parents=True, exist_ok=True)
    tr = sal / "trabajo"
    caps = g["capitulos"]
    bloques = [{"titulo": None, "texto": g["apertura"]["texto"], "escenas": g["apertura"].get("escenas") or []}]
    bloques += [{"titulo": c["titulo"], "texto": (c["texto"] + " " + c.get("gancho", "")).strip(), "escenas": c["escenas"]} for c in caps]
    creditos, vistos, imgs_cap, plan, t, primera = [], set(), [], [], 0.0, ""
    for k, b in enumerate(bloques):
        dicho = V.decir(b["texto"], tr / "voz" / f"b{k:03d}.mp3")
        escenas = b["escenas"] or [{"busqueda": "", "texto": b["titulo"] or g["titulo"]}]
        segs = M.tiempos_escenas(dicho["seg"], escenas)
        escenas = escenas[:len(segs)]
        rutas_cap, esc_plan = [], []
        for m, (e, seg) in enumerate(zip(escenas, segs)):
            # varias imágenes por escena (más cambios en pantalla); las ya usadas en otra escena no se repiten
            rs = I.buscar_varias(e.get("busqueda", ""), tr / "img", e.get("texto", ""), 3, vistos)
            for r in rs:
                if r.get("url") and r["url"] not in vistos:
                    vistos.add(r["url"])
                    creditos.append(r)
            rutas = [r["archivo"] for r in rs]
            primera = primera or rutas[0]
            rutas_cap += [r["archivo"] for r in rs if not r.get("tarjeta")]
            esc_plan.append({"imagenes": rutas, "seg": seg, "rotulo": rotulo(e, m),
                             "tarjetas": [r["archivo"] for r in rs if r.get("tarjeta")],
                             "frase": e.get("texto") or b["titulo"] or g["titulo"]})
        imgs_cap.append(rutas_cap)
        if b["titulo"]:
            t += M.TARJETA_SEG
        plan.append({"titulo": b["titulo"], "audio": str(tr / "voz" / f"b{k:03d}.mp3"), "seg": dicho["seg"],
                     "escenas": esc_plan, "palabras": dicho["palabras"], "inicio": t})
        t += dicho["seg"]
    marcas, musica = M.largo(plan, tr / "largo", sal / "largo.mp4")
    (sal / "largo.srt").write_text(srt(plan), encoding="utf-8")
    # miniatura: retrato de la persona (si se encuentra) o la primera imagen
    persona = (g.get("miniatura") or {}).get("persona", "")
    foto = I.buscar(persona + " portrait", tr / "img" / "miniatura.jpg", persona) if persona else {"archivo": primera}
    M.miniatura(foto["archivo"], g["miniatura"]["palabras"], sal / "miniatura.jpg")
    shorts = []
    musica_fondo = str(tr / "largo" / "musica" / "fondo.wav") if musica else None
    for i, s in enumerate(g["shorts"], 1):
        texto = f'{s["gancho"]}. {s["texto"]} {s["cierre"]}'
        dicho = V.decir(texto, tr / "voz" / f"short-{i}.mp3")
        imgs = imagenes_short(imgs_cap, 1 + s["capitulo"], tr / f"short-{i}", s["gancho"])
        fondo = None
        if musica_fondo:
            fondo = str(tr / f"short-{i}-fondo.wav")
            M.ff("-ss", f"{60 * i:.0f}", "-i", musica_fondo, "-t", "62", fondo)
        seg = M.short(imgs, str(tr / "voz" / f"short-{i}.mp3"), dicho["palabras"], s["gancho"], s["cierre"],
                      tr / f"short-{i}", sal / f"short-{i}.mp4", fondo)
        shorts.append({"archivo": f"short-{i}.mp4", "seg": round(seg, 1), "titulo": s["gancho"][:90],
                       "descripcion": f'{s["texto"][:300]}\n\nLa historia completa: {ENLACE}\n\n#Shorts'})
    man = {"id": g["id"], "titulo": g["titulo"], "titulos_alt": g.get("titulos_alt", []), "canal": "genios-es", "idioma": "es",
           "largo": {"archivo": "largo.mp4", "seg": round(M.medir(sal / "largo.mp4")["seg"], 1), "subtitulos": "largo.srt",
                     "miniatura": "miniatura.jpg", "descripcion": G.descripcion(g, marcas, creditos, musica)},
           "shorts": shorts, "creditos": len(creditos), "imagenes": len([c for c in creditos if not c.get("tarjeta")]),
           "musica": [m["titulo"] for m in musica], "tarjetas": sum(1 for r in creditos if r.get("tarjeta")), "prueba": prueba}
    (sal / "manifiesto.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    return man


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    m = producir(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]), "--prueba" in sys.argv)
    print(f"Listo: largo de {m['largo']['seg'] / 60:.1f} min y {len(m['shorts'])} Shorts en {sys.argv[2]}")
