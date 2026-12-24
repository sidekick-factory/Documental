"""El guion toma por toma: cada frase de la narración dice qué se ve mientras se escucha.

Una toma:  {"dice": "lo que dice la voz", "ver": "real" | "escena" | "stock" | "cita" | "frase", ...}
    real    foto, retrato, grabado o documento de la época: "busca" (Wikimedia Commons, en inglés o en el idioma del lugar).
            "como": "copia" (copia impresa sobre la mesa) o "pantalla" (a pantalla completa). Sin "como", se decide por
            la forma de la imagen: las altas (retratos, páginas) van como copia.
    escena  momento sin ninguna imagen real (una celda, un hombre escribiendo de noche): "pide" (en inglés, qué se ve) y
            opcional "busca" (foto libre de respaldo, en inglés). Se recrea con IA solo si no hay nada real.
    stock   detalle genérico (una vela, una pluma, el cielo): "busca" en inglés, fotos libres de Pexels o Pixabay.
    cita    palabras reales de la época: "texto" (entre *asteriscos* las que van en dorado) y "autor".
    frase   frase clave en letra grande: "texto" y opcional "busca" (imagen enmarcada al lado).
Todas aceptan "rotulo" (lugar y fecha abajo a la izquierda).
Si la fuente pedida no da nada, la toma usa la siguiente: real -> foto libre -> IA -> tarjeta; escena -> IA -> foto
libre -> real -> tarjeta; stock -> foto libre -> IA -> real -> tarjeta. Nada se inventa como si fuera real.
"""
from __future__ import annotations

import math
import os
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import fuentes as F  # noqa: E402
import imagenes as I  # noqa: E402

TIPOS = ("real", "escena", "stock", "cita", "frase")
SEG_POR_IMAGEN = 6.0      # una toma más larga que esto se parte en dos (o más) imágenes, cada una con su movimiento
MIN_SEG = 1.2


def lista_tomas(bloque: dict) -> list[dict]:
    """Las tomas de la apertura o de un capítulo, con el gancho final como última toma (pura)."""
    out = list(bloque.get("tomas") or [])
    g = bloque.get("gancho")
    if isinstance(g, dict) and g.get("dice"):
        out.append(g)
    return out


def texto(bloque: dict) -> str:
    return " ".join(t["dice"].strip() for t in lista_tomas(bloque) if t.get("dice", "").strip())


def revisar_toma(t: dict) -> str:
    """Qué le falta a una toma (vacío si está bien). Pura."""
    v = t.get("ver")
    if v not in TIPOS:
        return f"«ver» tiene que ser uno de {', '.join(TIPOS)}"
    if not (t.get("dice") or "").strip():
        return "le falta «dice» (lo que se escucha)"
    if v in ("real", "stock") and not t.get("busca"):
        return "le falta «busca»"
    if v == "escena" and not t.get("pide"):
        return "le falta «pide» (qué se ve, en inglés)"
    if v in ("cita", "frase") and not t.get("texto"):
        return "le falta «texto»"
    if v == "cita" and not t.get("autor"):
        return "a la cita le falta «autor»"
    if v == "cita":   # la cita queda en pantalla lo que dura la voz: si la voz no la lee entera, no se alcanza a leer
        import re as _re
        pal = lambda x: [w for w in _re.findall(r"\w+", x.lower()) if len(w) > 2]
        cita, dice = pal(t["texto"]), set(pal(t["dice"]))
        if cita and sum(1 for w in cita if w in dice) < 0.8 * len(cita):
            return "la voz tiene que leer la cita entera (si no, la cita dura un segundo y no se alcanza a leer)"
        if len(pal(t["dice"])) < 9:
            return "la cita dura muy poco: la voz tiene que decir al menos unas 12 palabras con ella (unos 5 segundos)"
    return ""


# ------------------------------------------------------------------ tiempos (pura)
def _letras(s: str) -> int:
    return len(re.findall(r"\w", s or ""))


def cortes(dichos: list[str], palabras: list[tuple[float, float, str]], seg: float) -> list[tuple[float, float]]:
    """Cuándo empieza y termina cada toma en el audio de su bloque, según el tiempo de cada palabra que dio la voz.
    Se alinea por cantidad de letras (robusto a números y signos). La imagen cambia justo antes de la frase nueva."""
    if not dichos:
        return []
    total = sum(_letras(d) for d in dichos) or 1
    acum, objetivos = 0, []
    for d in dichos[:-1]:
        acum += _letras(d)
        objetivos.append(acum / total)
    pal = [p for p in palabras if _letras(p[2])]
    tot_p = sum(_letras(p[2]) for p in pal) or 1
    cum, a = [], 0
    for p in pal:
        a += _letras(p[2])
        cum.append(a / tot_p)
    bordes, j = [], 0
    for o in objetivos:
        if not pal:
            bordes.append(seg * o)
            continue
        while j + 1 < len(cum) and abs(cum[j + 1] - o) <= abs(cum[j] - o):
            j += 1
        fin = pal[j][1]
        sig = pal[j + 1][0] if j + 1 < len(pal) else seg
        bordes.append(max(fin, sig - 0.15))
    out, t0 = [], 0.0
    for b in bordes + [seg]:
        b = min(max(b, t0 + MIN_SEG), seg) if b < seg else seg
        out.append((round(t0, 3), round(b, 3)))
        t0 = b
    return out


def cuantas_imagenes(seg: float) -> int:
    return max(1, math.ceil(seg / SEG_POR_IMAGEN)) if seg > SEG_POR_IMAGEN + 1 else 1


def variantes(pedido: str, n: int) -> list[str]:
    extra = ["", "closer view, different angle", "detail of hands and objects", "wide establishing view"]
    return [(pedido + (", " + extra[k % len(extra)] if extra[k % len(extra)] else "")) for k in range(n)]


# ------------------------------------------------------------------ de dónde sale cada imagen
def _real(busca, carpeta, n, evitar):
    if not busca:
        return []
    rs = I.buscar_varias(busca, carpeta, "", n, evitar)
    return [r for r in rs if not r.get("tarjeta")]


def _stock(busca, carpeta, n, evitar):
    return F.stock(busca, carpeta, n, evitar) if busca else []


def _ia(pide, carpeta, n, estilo):
    out = []
    for k, p in enumerate(variantes(pide, n) if pide else []):
        r = F.ia(p, carpeta / f"ia-{F._hash(p)}.jpg", estilo)
        if r is None:
            break
        out.append(r)
    return out


def resolver(t: dict, n: int, carpeta: Path, evitar: set, estilo_ia: str = "") -> list[dict]:
    """Las imágenes de una toma (hasta n), siguiendo el orden de respaldo de su tipo. Siempre devuelve al menos una:
    si nada sirve, una tarjeta con el rótulo o el comienzo de la frase. Marca cada una con "como"."""
    v = t.get("ver")
    busca, pide, alt = t.get("busca", ""), t.get("pide", ""), t.get("alt", "")
    if v in ("cita",):
        return []
    if v == "frase":
        rs = _real(busca, carpeta, 1, evitar) if busca else []
        return [{**r, "como": "frase"} for r in rs[:1]]
    if v == "stock" and not pide:   # sin banco de fotos, el detalle genérico se recrea (nunca una foto cualquiera de Wikimedia)
        pide = f"{busca}, still life detail, 17th century, no modern objects"
    pasos = {"real": [("real", busca), ("stock", alt), ("ia", pide), ("real", alt)],
             "escena": [("ia", pide), ("stock", busca or alt), ("real", alt)],   # una foto real cualquiera engaña: solo si se dio «alt»
             "stock": [("stock", busca), ("ia", pide), ("real", alt)]}[v]
    if v == "stock" and os.environ.get("IA_SOLO_ESCENAS"):   # ensayo: el cupo del día se guarda para las escenas
        pasos = [x for x in pasos if x[0] != "ia"]
    out = []
    for fuente, q in pasos:
        if len(out) >= n or not q:
            continue
        falta = n - len(out)
        rs = _real(q, carpeta, falta, evitar) if fuente == "real" else \
            _stock(q, carpeta, falta, evitar) if fuente == "stock" else _ia(q, carpeta, falta, estilo_ia)
        for r in rs:
            if r.get("url"):
                evitar.add(r["url"])
            r["fuente"] = fuente
            out.append(r)
    if not out:
        etiqueta = t.get("rotulo") or " ".join((t.get("dice") or "").split()[:10])
        out = [{**I.tarjeta(etiqueta, carpeta / f"t-{F._hash(etiqueta)}.jpg"), "fuente": "tarjeta"}]
    for r in out:
        r["como"] = como(t, r)
    return out


def como(t: dict, r: dict) -> str:
    """Copia impresa o pantalla completa (pura salvo leer el tamaño de la imagen)."""
    if r.get("tarjeta") or r.get("fuente") in ("ia", "stock"):
        return "pantalla"
    if t.get("como") in ("copia", "pantalla"):
        return t["como"]
    try:
        from PIL import Image
        with Image.open(r["archivo"]) as im:
            w, h = im.size
        return "pantalla" if w / h >= 1.3 else "copia"
    except Exception:
        return "copia"
