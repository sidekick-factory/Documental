"""Una producción completa: del guion al video largo, sus Shorts de enganche, la miniatura y los textos.

    python canal/produccion.py <guion.json> <carpeta de salida> [--prueba]

--muestra: solo la apertura (para ver el estilo con poco gasto).
--prueba: sin red (voz en silencio y tarjetas en vez de fotos) y acepta un guion corto. Para probar la cadena.
Deja en la salida: largo.mp4, short-1.mp4…, miniatura.jpg, largo.srt y manifiesto.json (lo que se aprueba y se sube).
Nada se sube desde aquí.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import fuentes as F  # noqa: E402
import guion as G  # noqa: E402
import imagenes as I  # noqa: E402
import montaje as M  # noqa: E402
import tomas as T  # noqa: E402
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


def imagenes_short(imgs_cap: list[list[str]], k: int, carpeta: Path, gancho: str) -> list[str]:
    """Imágenes reales para el Short: las de su capítulo y, si son pocas, las de los capítulos vecinos.
    Si no hay ninguna, una tarjeta vertical con el gancho (nunca una tarjeta horizontal recortada)."""
    k = k if 0 <= k < len(imgs_cap) else 0
    out = list(imgs_cap[k])
    for d in (1, -1, 2, -2):
        if len(out) >= 8:
            break
        if 0 <= k + d < len(imgs_cap):
            out += [r for r in imgs_cap[k + d] if r not in out]
    return out[:24] or [I.tarjeta(gancho, carpeta / "tarjeta.jpg", 1080, 1920)["archivo"]]


def producir(g: dict, sal: Path, prueba=False, muestra=False) -> dict:
    """muestra=True: solo la apertura del guion (alrededor de un minuto), sin Shorts, para ver el estilo antes de gastar
    en un documental entero."""
    mal = G.revisar_muestra(g) if muestra else G.revisar(g, largo=(0, G.LARGO_MAX) if prueba else (G.LARGO_MIN, G.LARGO_MAX))
    if mal:
        raise SystemExit("El guion no pasa el control:\n- " + "\n- ".join(mal))
    if prueba:
        os.environ.setdefault("VOZ_MOTOR", "prueba")
        os.environ.setdefault("IMAGENES", "prueba")
        os.environ.setdefault("MUSICA", "no")
    sal.mkdir(parents=True, exist_ok=True)
    tr = sal / "trabajo"
    bloques = [{"titulo": None, **g["apertura"]}] + ([] if muestra else [{**c} for c in g["capitulos"]])
    creditos, vistos, imgs_cap, plan, t = [], set(), [], [], 0.0
    fuentes_usadas = {"real": 0, "stock": 0, "ia": 0, "tarjeta": 0}
    for k, b in enumerate(bloques):
        lista = T.lista_tomas(b)
        dichos = [x["dice"].strip() for x in lista]
        dicho = V.decir(" ".join(dichos), tr / "voz" / f"b{k:03d}.mp3")
        tiempos = T.cortes(dichos, dicho["palabras"], dicho["seg"])
        tomas_plan, reales = [], []
        for toma, (t0, t1) in zip(lista, tiempos):
            # las escenas con IA van de a una (cuidan el cupo del día); las reales se parten si la frase es larga
            n = T.cuantas_imagenes(t1 - t0) if toma.get("ver") == "real" else 1
            rs = T.resolver(toma, n, tr / "img", vistos, g.get("epoca", ""))
            for r in rs:
                fuentes_usadas[r.get("fuente", "real")] = fuentes_usadas.get(r.get("fuente", "real"), 0) + 1
                if not r.get("tarjeta"):
                    creditos.append(r)
                if r.get("fuente") in ("real", "stock") and r["archivo"] not in reales:
                    reales.append(r["archivo"])
            tomas_plan.append({"toma": toma, "t0": t0, "t1": t1, "imagenes": rs})
        imgs_cap.append(reales)
        if b.get("titulo"):
            t += M.TARJETA_SEG
        plan.append({"titulo": b.get("titulo"), "audio": str(tr / "voz" / f"b{k:03d}.mp3"), "seg": dicho["seg"],
                     "tomas": tomas_plan, "palabras": dicho["palabras"], "inicio": t})
        t += dicho["seg"]
    print(f"[produccion] imágenes: {fuentes_usadas} · IA: {F.estado_ia()}", file=sys.stderr)
    marcas, musica = M.largo(plan, tr / "largo", sal / "largo.mp4",
                            cierre=(g.get("canal_nombre", ""), g.get("frase_canal", "")) if g.get("canal_nombre") else None)
    (sal / "largo.srt").write_text(srt(plan), encoding="utf-8")
    # miniaturas: el retrato real de la persona, en sus versiones (YouTube puede probar cuál funciona mejor)
    mi = g.get("miniatura") or {}
    persona = mi.get("persona", "")
    retrato = None
    if persona:
        r = I.buscar(mi.get("busca") or (persona + " portrait"), tr / "img" / "retrato.jpg", persona)
        retrato = None if r.get("tarjeta") else r["archivo"]
    objeto = None
    if mi.get("objeto"):   # lo que no encaja en la imagen, marcado en rojo (una foto de Pexels "pexels:ID" o un File: real)
        o = mi["objeto"]
        rs = F.stock(o, tr / "img", 1) if o.startswith("pexels:") else [I.buscar(o, tr / "img" / "objeto.jpg", "")]
        objeto = rs[0]["archivo"] if rs and not rs[0].get("tarjeta") else None
    versiones = mi.get("versiones") or [mi.get("palabras") or [g["titulo"][:16]]]
    miniaturas = []
    for i, v in enumerate(versiones[:1 if muestra else 3], 1):
        nombre_m = "miniatura.jpg" if i == 1 else f"miniatura-{i}.jpg"
        M.miniatura(retrato, v, sal / nombre_m, mi.get("sub", ""), objeto=objeto if i == 1 or mi.get("objeto_en_todas") else None,
                    objeto_centro=mi.get("objeto_centro", (0.5, 0.5)), objeto_recorte=mi.get("objeto_recorte"))
        miniaturas.append(nombre_m)
    shorts = []
    musica_fondo = str(tr / "largo" / "musica" / "fondo.wav") if musica else None
    for i, s in enumerate([] if muestra else g["shorts"], 1):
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
    n_ia = sum(1 for c in creditos if c.get("ia"))
    man = {"id": g["id"], "titulo": g["titulo"], "titulos_alt": g.get("titulos_alt", []), "canal": "genios-es", "idioma": "es",
           "largo": {"archivo": "largo.mp4", "seg": round(M.medir(sal / "largo.mp4")["seg"], 1), "subtitulos": "largo.srt",
                     "miniatura": miniaturas[0], "miniaturas": miniaturas,
                     "descripcion": G.descripcion(g, marcas, creditos, musica)},
           "shorts": shorts, "creditos": len(creditos), "imagenes": len([c for c in creditos if not c.get("ia")]),
           "imagenes_ia": n_ia, "contenido_sintetico": n_ia > 0, "fuentes_imagenes": fuentes_usadas,
           "musica": [m["titulo"] for m in musica], "tarjetas": fuentes_usadas.get("tarjeta", 0), "prueba": prueba,
           "muestra": muestra}
    (sal / "manifiesto.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    return man


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    m = producir(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]), "--prueba" in sys.argv,
                 "--muestra" in sys.argv)
    print(f"Listo: largo de {m['largo']['seg'] / 60:.1f} min y {len(m['shorts'])} Shorts en {sys.argv[2]}")
