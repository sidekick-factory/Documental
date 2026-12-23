"""Pruebas de la fábrica de documentales, sin red y sin gastar nada.

    python pruebas/probar.py              las rápidas (segundos)
    python pruebas/probar.py --completa   además arma un documental de ejemplo entero con ffmpeg (unos minutos)
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "canal"))
import guion as G  # noqa: E402
import medir  # noqa: E402
import montaje as M  # noqa: E402
import produccion as P  # noqa: E402
import subir  # noqa: E402
import voz as V  # noqa: E402

n = 0


def prueba(nombre):
    def deco(f):
        global n
        f()
        n += 1
        print("  ok ·", nombre)
    return deco


EJ = json.loads((RAIZ / "ejemplos" / "guion-ejemplo.json").read_text(encoding="utf-8"))


@prueba("fabrica.json cumple lo que Studio pide para enchufarla")
def _():
    f = json.loads((RAIZ / "fabrica.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]{1,30}", f["id"]) and f["id"] not in ("gta", "historias")
    assert f["tipo"] in ("clips", "historias", "documental") and f["nombre"] and re.fullmatch(r"[\w-]{2,40}", f["etiqueta"])
    assert f["canales"] and all(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,30}", c["id"]) and c["nombre"] for c in f["canales"])
    r = f["medidas"]["retencion"]
    assert r.endswith(".json") and ".." not in r and not r.startswith("/")


@prueba("el control del guion acepta el ejemplo (sin mirar el largo) y caza lo que falta")
def _():
    assert G.revisar(EJ, largo=(0, 34)) == []
    assert any("dura unos" in x for x in G.revisar(EJ)), "a tamaño real, 3 minutos no alcanzan"
    m = copy.deepcopy(EJ)
    for t in m["apertura"]["tomas"]:
        t["dice"] = t["dice"].replace("?", ".").replace("Hoy vas a conocer", "Conocerás").replace("al final", "luego")
    m["fuentes"] = m["fuentes"][:2]
    m["shorts"][0]["cierre"] = "Sígueme."
    m["capitulos"][2]["gancho"] = None
    mal = " | ".join(G.revisar(m, largo=(0, 34)))
    for esperado in ("pregunta", "promete", "fuentes", "Short 1 no lleva", "capítulo 3 no cierra"):
        assert esperado in mal, (esperado, mal)


@prueba("la descripción lleva capítulos con minuto, fuentes reales y créditos de imágenes")
def _():
    d = G.descripcion(EJ, [(0, "Introducción"), (75.4, "Capítulo 1"), (3725, "Capítulo 2")],
                      [{"titulo": "Retrato.jpg", "autor": "Anónimo", "licencia": "Public domain"}])
    assert "0:00 Introducción" in d and "1:15 Capítulo 1" in d and "1:02:05 Capítulo 2" in d
    assert "Fuente de ejemplo A, «Libro de prueba» (1950)" in d and "Retrato.jpg · Anónimo · Public domain" in d


@prueba("cada toma cambia de imagen justo cuando empieza su frase en la voz")
def _():
    import tomas as T
    pal = [(0.0, 0.4, "Hola"), (0.5, 0.9, "mundo"), (1.6, 2.0, "en"), (2.1, 2.6, "1571"), (2.7, 3.2, "nació"), (4.0, 4.5, "fin")]
    c = T.cortes(["Hola, mundo.", "En 1571 nació.", "Fin."], pal, 5.0)
    assert len(c) == 3 and c[0][0] == 0 and c[-1][1] == 5.0
    assert 1.4 <= c[0][1] <= 1.6 and 3.8 <= c[1][1] <= 4.0, c
    assert all(b > a for a, b in c)
    assert T.cuantas_imagenes(5) == 1 and T.cuantas_imagenes(12.5) == 3


@prueba("el control del guion caza tomas sin lo que necesitan y demasiadas escenas con IA")
def _():
    m = copy.deepcopy(EJ)
    m["capitulos"][0]["tomas"][0] = {"dice": "algo", "ver": "real"}
    m["capitulos"][1]["tomas"][0] = {"dice": "algo", "ver": "foto"}
    mal = " | ".join(G.revisar(m, largo=(0, 34)))
    assert "le falta «busca»" in mal and "«ver» tiene que ser" in mal, mal
    m = copy.deepcopy(EJ)
    m["capitulos"][0]["tomas"] = [{"dice": "x", "ver": "escena", "pide": "y"}] * (G.IA_MAX + 1)
    assert any("escenas para recrear con IA" in x for x in G.revisar(m, largo=(0, 34)))


@prueba("sin fuentes ni claves, cada toma igual tiene imagen (tarjeta) y nunca se inventa una foto real")
def _():
    import tomas as T
    os.environ["IMAGENES"] = "prueba"
    with tempfile.TemporaryDirectory() as d:
        for t in ({"dice": "a b", "ver": "real", "busca": "x"}, {"dice": "c", "ver": "escena", "pide": "y"},
                  {"dice": "d", "ver": "stock", "busca": "candle"}):
            rs = T.resolver(t, 2, Path(d), set())
            assert len(rs) == 1 and rs[0]["tarjeta"] and rs[0]["como"] == "pantalla"
        assert T.resolver({"dice": "e", "ver": "cita", "texto": "t", "autor": "a"}, 1, Path(d), set()) == []
    del os.environ["IMAGENES"]


@prueba("el estilo: citas con palabras en dorado, puntos pegados, y transiciones bien puestas en el plan")
def _():
    import estilo as E
    assert E.partes_cita("no tengo *nada que confesar*.") == [("no", False), ("tengo", False), ("nada", True), ("que", True), ("confesar.", True)]
    img = lambda: {"archivo": "a.jpg", "como": "pantalla"}
    plan = [{"titulo": None, "seg": 10, "tomas": [
                {"toma": {"dice": "a", "ver": "real", "rotulo": "Praga · 1600"}, "t0": 0, "t1": 3, "imagenes": [img()]},
                {"toma": {"dice": "b", "ver": "escena"}, "t0": 3, "t1": 6, "imagenes": [img()]},
                {"toma": {"dice": "c", "ver": "real"}, "t0": 6, "t1": 8, "imagenes": [{"archivo": "c.jpg", "como": "copia"}]},
                {"toma": {"dice": "d", "ver": "cita", "texto": "t", "autor": "x"}, "t0": 8, "t1": 10, "imagenes": []}]},
            {"titulo": "Uno", "seg": 4, "tomas": [{"toma": {"dice": "e", "ver": "stock"}, "t0": 0, "t1": 4,
                                                   "imagenes": [img(), img()]}]}]
    tr, ev, marcas = M.trabajos_largo(plan, Path("/tmp"))
    assert [x["tipo"] for x in tr] == ["pantalla", "pantalla", "copia", "cita", "titulo", "pantalla", "pantalla"]
    assert sum(x["cuadros"] for x in tr) == round((14 + M.TARJETA_SEG) * M.FPS)
    assert tr[0]["rotulo"] == "Praga · 1600" and tr[0].get("salida_fx") == "barrido" and tr[1].get("entrada") == "barrido"
    assert tr[3]["img"] == "c.jpg", "la cita se lee sobre la última imagen, oscurecida"
    assert marcas == [(0.0, "Introducción"), (10, "Uno")] and any(t == "papel" for _, t in ev)


@prueba("el Short lleva gancho arriba, subtítulos de 3 palabras y el cartel que manda al video completo")
def _():
    pal = V.repartir("uno dos tres cuatro cinco seis siete", 7)
    a = M.ass_short(pal, "Nadie leyó esta carta", "La historia completa está en el video del canal.", 12)
    assert "NADIE LEYÓ ESTA CARTA" in a and "uno dos tres" in a and "perfil del canal" in a
    assert a.count("Style: Sub") == 1 and a.count(",Sub,") == 3


@prueba("los Shorts llevan el enlace del largo recién subido")
def _():
    assert subir.poner_enlace("La historia completa: {ENLACE_LARGO}", "abc123") == "La historia completa: https://youtu.be/abc123"


@prueba("sin claves de YouTube, medir no rompe: avisa que faltan (Studio lo muestra)")
def _():
    d = medir.medir({})
    assert d["claves"] is False and d["videos"] == {} and "YT_REFRESH_ES" in d["avisos"][0]
    assert medir.faltan_claves({"YT_CLIENT_ID": "x", "YT_CLIENT_SECRET": "y", "YT_REFRESH_ES": "z"}) == []


@prueba("subtítulos del largo con el tiempo de cada bloque")
def _():
    s = P.srt([{"inicio": 0, "palabras": V.repartir("a b c d e f g h i j", 5)}, {"inicio": 62.5, "palabras": [(0, 1, "fin")]}])
    assert s.startswith("1\n00:00:00,000 -->") and "00:01:02,500 --> 00:01:03,500\nfin" in s


@prueba("cada producción queda anotada para Studio con sus videos, su lista y su gasto real (sin inventar el del guion)")
def _():
    import registrar as R
    with tempfile.TemporaryDirectory() as d:
        prod, gh = Path(d) / "prod", Path(d) / "gh"
        prod.mkdir()
        (prod / "manifiesto.json").write_text(json.dumps({"id": "x", "titulo": "T", "canal": "genios-es", "idioma": "es",
            "largo": {"archivo": "largo.mp4", "seg": 1400, "miniatura": "miniatura.jpg"}, "shorts": [{"archivo": "short-1.mp4", "seg": 48, "titulo": "G"}], "creditos": 39}))
        e = R.registrar(gh, prod, "doc-x-1", 7, 33)
        assert e["largo"]["url"].endswith("/releases/download/doc-x-1/largo.mp4") and e["issue"] == 7 and e["minutos_maquina"] == 33
        assert e["gasto"]["total_usd"] == 0 and "guion" not in e["gasto"]["por_etapa"] and "plan" in e["gasto"]["nota"]
        (prod / "ia.json").write_text(json.dumps([{"total_cost_usd": 0.31}, {"total_cost_usd": 0.05}]))
        e = R.registrar(gh, prod, "doc-x-1", 8)
        datos = json.loads((gh / "estado" / "producciones.json").read_text())
        assert len(datos["producciones"]) == 1, "la misma etiqueta se reemplaza, no se repite"
        assert datos["producciones"][0]["gasto"]["por_etapa"]["guion"] == 0.36 and datos["producciones"][0]["gasto"]["total_usd"] == 0.36


if "--completa" in sys.argv:
    @prueba("arma un documental de ejemplo entero: largo 16:9, Shorts 9:16 de menos de 60 s, miniatura y manifiesto")
    def _():
        with tempfile.TemporaryDirectory() as d:
            sal = Path(d) / "salida"
            man = P.producir(EJ, sal, prueba=True)
            L = M.medir(sal / "largo.mp4")
            assert (L["ancho"], L["alto"]) == (1920, 1080) and L["audio"], L
            esperado = (len(G.narracion(EJ)) and sum(V.duracion(p) for p in sorted((sal / "trabajo" / "voz").glob("b*.mp3")))) + 10 * M.TARJETA_SEG
            assert abs(L["seg"] - esperado) < 2.5, (L["seg"], esperado)
            assert len(man["shorts"]) == 3
            for s in man["shorts"]:
                x = M.medir(sal / s["archivo"])
                assert (x["ancho"], x["alto"]) == (1080, 1920) and x["seg"] < 60 and x["audio"], x
                assert "{ENLACE_LARGO}" in s["descripcion"]
            from PIL import Image
            assert Image.open(sal / "miniatura.jpg").size == (1280, 720) and (sal / "miniatura-2.jpg").exists()
            assert "Capítulos:" in man["largo"]["descripcion"] and "Capítulo de ejemplo 10" in man["largo"]["descripcion"]
            assert (sal / "largo.srt").read_text(encoding="utf-8").count("-->") > 20
            if os.environ.get("GUARDAR_MUESTRA"):
                import shutil
                dest = Path(os.environ["GUARDAR_MUESTRA"])
                dest.mkdir(parents=True, exist_ok=True)
                for f in ["miniatura.jpg", "miniatura-2.jpg", "manifiesto.json", "short-1.mp4"]:
                    shutil.copy(sal / f, dest / f)
                os.system(f"ffmpeg -y -v error -ss 1 -i {sal / 'short-1.mp4'} -frames:v 1 {dest / 'short-1-cuadro.jpg'}")
                os.system(f"ffmpeg -y -v error -ss 80 -i {sal / 'largo.mp4'} -frames:v 1 {dest / 'largo-cuadro.jpg'}")
                os.system(f"ffmpeg -y -v error -ss {L['seg'] - 2:.1f} -i {sal / 'short-1.mp4'} -frames:v 1 {dest / 'short-1-final.jpg'}")

print(f"\n{n} pruebas de la fábrica de documentales pasaron")
