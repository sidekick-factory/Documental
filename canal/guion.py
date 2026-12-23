"""El guion de un documental y su control de calidad.

    python canal/guion.py pedido "<tema>" > pedido.md     arma el pedido para la IA (Claude con el plan, en la fábrica)
    python canal/guion.py revisar <guion.json>            dice qué no pasa el control (sale con 1 si algo falla)

El guion es un JSON (ver ejemplos/guion-ejemplo.json). La IA lo escribe; este archivo solo lo pide bien y lo revisa.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import tomas as T  # noqa: E402
PALABRAS_SEG = 2.5          # ritmo de la voz del canal de referencia
LARGO_MIN, LARGO_MAX = 18, 34   # minutos del video largo
CAP_MIN, CAP_MAX = 10, 18
SHORTS_MIN, SHORTS_MAX = 3, 5
SHORT_PAL = (80, 140)       # 35 a 55 s de voz
GANCHO_MAX = 12             # palabras del texto en pantalla del Short

PEDIDO = """Escribe el guion de un documental para YouTube en español neutro sobre: {tema}

Sigue el formato de canal/CANAL.md (te lo copio abajo). Responde SOLO con un JSON válido con esta forma:
{{
  "id": "palabras-cortas-sin-acentos",
  "tema": "...",
  "titulo": "lo que hizo + lo que escribió o la paradoja, máx. 95 caracteres",
  "titulos_alt": ["...", "..."],
  "miniatura": {{"persona": "nombre para buscar su retrato real", "versiones": [["LÍNEA BLANCA", "LÍNEA AMARILLA"], ["OTRA", "VERSIÓN"]]}},
  "epoca": "en inglés, lugar y época para las escenas recreadas (ej.: early 17th century southern Germany)",
  "frase_canal": "...",
  "resumen": "un párrafo para la descripción",
  "fuentes": [{{"autor": "...", "obra": "...", "anio": 1931}}],
  "apertura": {{"tomas": [TOMA, ...]}},
  "capitulos": [{{"titulo": "...", "tomas": [TOMA, ...], "gancho": TOMA}}],
  "shorts": [{{"gancho": "texto en pantalla, máx. 12 palabras", "texto": "80 a 140 palabras que se entienden sin ver el largo", "capitulo": 0, "cierre": "La historia completa está en el video del canal."}}]
}}
TOMA = una frase de la narración (o media, 8 a 20 palabras) y lo que se ve mientras se escucha:
  {{"dice": "...", "ver": "real", "busca": "búsqueda exacta en Wikimedia Commons", "rotulo": "Lugar · año (opcional)"}}
  {{"dice": "...", "ver": "escena", "pide": "en inglés, qué se ve exactamente (personas, lugar, luz, objetos)", "busca": "foto libre de respaldo en inglés"}}
  {{"dice": "...", "ver": "stock", "busca": "en inglés, un detalle genérico: candle flame, quill pen, starry sky"}}
  {{"dice": "la voz lee la cita", "ver": "cita", "texto": "la cita con *las palabras clave* entre asteriscos", "autor": "Quién, año"}}
  {{"dice": "...", "ver": "frase", "texto": "FRASE CLAVE CORTA", "busca": "retrato o documento para el marco"}}
Estrategia (la del canal de referencia):
- La apertura arranca en el momento más extremo de la historia, no en el nacimiento. Promete algo que se revela al
  final (una carta, unas palabras, una decisión) y hace una pregunta.
- Cada capítulo abre una pregunta nueva antes de cerrar la anterior; el gancho final empuja al siguiente.
- Las palabras reales de la época van como «cita» (cartas, actas, epitafios), solo si tienen fuente.
- El final vuelve a la escena y a la promesa del principio.
- Imagen real siempre que exista (retratos, documentos, portadas, grabados de ciudades); «stock» para detalles
  genéricos; «escena» solo para momentos sin ninguna imagen real (máximo 120 en todo el guion). Nunca se recrea con IA
  un documento, una cara conocida ni una prueba: eso sería inventar.
Reglas: {cap_min} a {cap_max} capítulos; total {min_pal} a {max_pal} palabras de narración; {s_min} a {s_max} Shorts;
usa solo hechos con fuente y di «se cuenta que» cuando no la haya. Nada inventado sobre personas reales.

--- CANAL.md ---
{canal}
"""


def palabras(t: str) -> int:
    return len(re.findall(r"\w+", t or ""))


def narracion(g: dict) -> list[str]:
    """Los textos que se leen en el video largo, en orden: la apertura y cada capítulo con su gancho."""
    out = [T.texto(g.get("apertura") or {})] + [T.texto(c) for c in g.get("capitulos", [])]
    return [t for t in out if t]


def gancho(c: dict) -> str:
    g = c.get("gancho")
    return (g.get("dice", "") if isinstance(g, dict) else str(g or "")).strip()


IA_MAX = 120   # escenas recreadas con IA por guion (el cupo gratis de un día alcanza para unas 170)


def minutos(g: dict) -> float:
    return round(sum(palabras(t) for t in narracion(g)) / PALABRAS_SEG / 60, 1)


def revisar(g: dict, largo=(LARGO_MIN, LARGO_MAX)) -> list[str]:
    """Lo que no pasa el control, dicho en simple. Lista vacía = aprobado para producir."""
    mal = []
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", str(g.get("id", ""))):
        mal.append("el id tiene que ser corto, en minúsculas y sin acentos")
    t = str(g.get("titulo", ""))
    if not 20 <= len(t) <= 100:
        mal.append(f"el título tiene {len(t)} caracteres (de 20 a 100)")
    mi = g.get("miniatura") or {}
    vers = mi.get("versiones") or ([mi["palabras"]] if mi.get("palabras") else [])
    if not vers or any(not 1 <= len(v) <= 3 or any(len(x) > 18 for x in v) for v in vers):
        mal.append("cada versión de la miniatura lleva de 1 a 3 líneas cortas (hasta 18 letras)")
    fu = [f for f in g.get("fuentes") or [] if f.get("autor") and f.get("obra") and str(f.get("anio", "")).strip()]
    if len(fu) < 3:
        mal.append(f"hay {len(fu)} fuentes completas (autor, obra y año); hacen falta 3 o más")
    ap = g.get("apertura") or {}
    ta = T.texto(ap)
    pa = palabras(ta)
    if not 150 <= pa <= 330:
        mal.append(f"la apertura tiene {pa} palabras (de 150 a 330)")
    if "?" not in ta:
        mal.append("la apertura no le hace una pregunta al que mira")
    if not re.search(r"\b(hoy vas a|vas a conocer|al final)\b", ta, re.I):
        mal.append("la apertura no promete lo que viene («Hoy vas a conocer…», «al final…»)")
    caps = g.get("capitulos") or []
    if not CAP_MIN <= len(caps) <= CAP_MAX:
        mal.append(f"hay {len(caps)} capítulos (de {CAP_MIN} a {CAP_MAX})")
    for i, c in enumerate(caps, 1):
        if not c.get("titulo"):
            mal.append(f"al capítulo {i} le falta el título")
        if i < len(caps) and not gancho(c):
            mal.append(f"el capítulo {i} no cierra con gancho al siguiente")
        if not c.get("tomas"):
            mal.append(f"el capítulo {i} no tiene tomas (qué se ve en cada frase)")
    todas = T.lista_tomas(ap) + [t for c in caps for t in T.lista_tomas(c)]
    for k, t in enumerate(todas, 1):
        falta = T.revisar_toma(t)
        if falta:
            mal.append(f"la toma {k} («{(t.get('dice') or '')[:40]}…») {falta}")
            if len(mal) > 25:
                break
    ia = sum(1 for t in todas if t.get("ver") == "escena")
    if ia > IA_MAX:
        mal.append(f"hay {ia} escenas para recrear con IA (máximo {IA_MAX}: el resto, imágenes reales o fotos libres)")
    m = minutos(g)
    if not largo[0] <= m <= largo[1]:
        mal.append(f"la narración dura unos {m} min (de {largo[0]} a {largo[1]})")
    sh = g.get("shorts") or []
    if not SHORTS_MIN <= len(sh) <= SHORTS_MAX:
        mal.append(f"hay {len(sh)} Shorts (de {SHORTS_MIN} a {SHORTS_MAX})")
    for i, s in enumerate(sh, 1):
        if not 1 <= palabras(s.get("gancho", "")) <= GANCHO_MAX:
            mal.append(f"el gancho del Short {i} tiene que tener de 1 a {GANCHO_MAX} palabras")
        n = palabras(s.get("texto", ""))
        if not SHORT_PAL[0] <= n <= SHORT_PAL[1]:
            mal.append(f"el Short {i} tiene {n} palabras (de {SHORT_PAL[0]} a {SHORT_PAL[1]})")
        if not re.search(r"(video|historia) completa|video del canal|video entero", s.get("cierre", ""), re.I):
            mal.append(f"el Short {i} no lleva al video completo en su cierre")
        if not (isinstance(s.get("capitulo"), int) and 0 <= s["capitulo"] < max(1, len(caps))):
            mal.append(f"el Short {i} no dice de qué capítulo sale")
    return mal


def revisar_muestra(g: dict) -> list[str]:
    """Para una muestra corta: el id y que cada toma de la apertura tenga lo que necesita (pura)."""
    mal = [] if re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", str(g.get("id", ""))) else ["el id tiene que ser corto, en minúsculas y sin acentos"]
    tomas = T.lista_tomas(g.get("apertura") or {})
    if not tomas:
        mal.append("la apertura no tiene tomas")
    for k, t in enumerate(tomas, 1):
        falta = T.revisar_toma(t)
        if falta:
            mal.append(f"la toma {k} {falta}")
    return mal


def descripcion(g: dict, marcas: list[tuple[float, str]], creditos: list[dict], musica: list[dict] | None = None) -> str:
    """Descripción del video largo: frase del canal, resumen, capítulos con minuto, fuentes y créditos de imágenes."""
    def mmss(s):
        s = int(s)
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
    partes = [g.get("frase_canal", "").strip(), "", g.get("resumen", "").strip(), "", "Capítulos:"]
    partes += [f"{mmss(t)} {n}" for t, n in marcas]
    partes += ["", "Fuentes:"] + [f"- {f['autor']}, «{f['obra']}» ({f['anio']})" for f in g.get("fuentes", [])]
    if musica:
        partes += ["", "Música:"] + [f"- {m['titulo']} · {m['autor']} · {m['licencia']}" for m in musica[:8]]
    n_ia = sum(1 for c in creditos if c.get("ia"))
    partes += ["", "Narración con voz sintética."]
    if n_ia:
        partes += [f"Algunas escenas ({n_ia}) son recreaciones hechas con IA (FLUX.1 schnell); los documentos, retratos "
                   "y fotos de época son reales."]
    if any(c.get("banco") for c in creditos):
        partes += ["Fotos libres de Pexels (pexels.com) y Pixabay (pixabay.com)."
                   if any(c.get("banco") == "Pixabay" for c in creditos) else "Fotos libres de Pexels (pexels.com)."]
    creditos = [c for c in creditos if not c.get("ia") and not c.get("tarjeta")]
    if creditos:   # los créditos de imágenes van al final: si no entran todos, se corta la lista y no lo demás
        partes += ["", "Imágenes:"]
        for c in creditos:
            linea = f"- {c['titulo'][:70]} · {c['autor'][:40]} · {c['licencia']}"
            if len("\n".join(partes + [linea])) > 4850:
                partes.append("- y más, de dominio público en Wikimedia Commons o con licencia libre")
                break
            partes.append(linea)
    return "\n".join(partes)[:4900]


def main(a: list[str]) -> int:
    if len(a) >= 2 and a[0] == "pedido":
        print(PEDIDO.format(tema=a[1], cap_min=CAP_MIN, cap_max=CAP_MAX, min_pal=int(LARGO_MIN * 60 * PALABRAS_SEG),
                            max_pal=int(LARGO_MAX * 60 * PALABRAS_SEG), s_min=SHORTS_MIN, s_max=SHORTS_MAX,
                            canal=(AQUI / "CANAL.md").read_text(encoding="utf-8")))
        return 0
    if len(a) >= 2 and a[0] == "revisar":
        g = json.loads(Path(a[1]).read_text(encoding="utf-8"))
        mal = revisar_muestra(g) if "--muestra" in a else revisar(g)
        print(f"{minutos(g)} min de narración")
        for x in mal:
            print("NO PASA:", x)
        print("Pasa el control" if not mal else f"{len(mal)} cosas por arreglar")
        return 1 if mal else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
