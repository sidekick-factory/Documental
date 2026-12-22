"""Los números de cada video con YouTube Analytics. Solo lee. Es el «interruptor» que Studio enchufa solo.

    python canal/medir.py <carpeta gh-pages>     deja medidas/retencion.json (lo lee Studio › Crecer)

Si faltan las claves de YouTube (secretos YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_ES), no rompe: escribe
"claves": false y el aviso. Studio lo muestra en «Qué le falta». Las claves las pones tú; este archivo nunca las imprime.
Mismo molde que la fábrica de historias, más «canal» y «dia» por video.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
API = "https://youtubeanalytics.googleapis.com/v2/reports"
DESDE = "2026-12-01"
CLAVES = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_ES")
FUENTES = {"SHORTS": "Shorts", "YT_SEARCH": "Búsqueda", "RELATED_VIDEO": "Sugeridos", "SUBSCRIBER": "Suscriptores",
           "BROWSE": "Inicio", "EXT_URL": "Fuera de YouTube", "PLAYLIST": "Listas", "YT_CHANNEL": "Tu canal",
           "NO_LINK_OTHER": "Directo", "END_SCREEN": "Pantalla final", "NOTIFICATION": "Avisos"}


def hoy() -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")


def subidas() -> list[dict]:
    p = RAIZ / "canal" / "subidas.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.is_file() else []


def faltan_claves(env=os.environ) -> list[str]:
    return [c for c in CLAVES if not str(env.get(c, "")).strip()]


def token() -> str:
    datos = urllib.parse.urlencode({"client_id": os.environ["YT_CLIENT_ID"].strip(), "client_secret": os.environ["YT_CLIENT_SECRET"].strip(),
                                    "refresh_token": os.environ["YT_REFRESH_ES"].strip(), "grant_type": "refresh_token"}).encode()
    return json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", datos, timeout=60))["access_token"]


def informe(tok: str, **q) -> dict:
    q = {"ids": "channel==MINE", "startDate": DESDE, "endDate": hoy(), **q}
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + tok})
    return json.load(urllib.request.urlopen(req, timeout=60))


def filas(resp: dict) -> list[dict]:
    cols = [c["name"] for c in resp.get("columnHeaders", [])]
    return [dict(zip(cols, r)) for r in resp.get("rows", []) or []]


def resumir_fuentes(fs: list[dict]) -> dict:
    tot = sum(float(f.get("views") or 0) for f in fs)
    return {FUENTES.get(f.get("insightTrafficSourceType"), f.get("insightTrafficSourceType") or "Otro"):
            round(100 * float(f.get("views") or 0) / tot, 1) if tot else 0
            for f in sorted(fs, key=lambda f: -float(f.get("views") or 0))}


def medir(env=os.environ) -> dict:
    out = {"fecha": hoy(), "claves": True, "videos": {}, "avisos": []}
    faltan = faltan_claves(env)
    if faltan:
        out["claves"] = False
        out["avisos"].append("faltan las claves de YouTube en los secretos del repositorio: " + ", ".join(faltan))
        return out
    lista = [s for s in subidas() if s.get("ok") and s.get("video")]
    if not lista:
        return out
    try:
        tok = token()
        base = {f["video"]: f for f in filas(informe(
            tok, dimensions="video", metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
            filters="video==" + ",".join(s["video"] for s in lista[:200]), sort="-views", maxResults=200))}
    except urllib.error.HTTPError as e:
        out["avisos"].append("la clave de YouTube no tiene permiso de Analytics (falta «yt-analytics.readonly»)"
                             if e.code in (400, 401, 403) else f"YouTube respondió {e.code}")
        if e.code in (400, 401):
            out["claves"] = False
        return out
    except Exception as e:
        out["avisos"].append(f"no se pudo medir ({type(e).__name__})")
        return out
    for s in lista:
        b = base.get(s["video"])
        if not b:
            continue
        v = {"canal": s.get("canal", ""), "idioma": s.get("idioma", "es"), "titulo": s.get("titulo", ""), "nombre": s.get("nombre", ""),
             "largo": bool(s.get("largo")), "dia": s.get("dia", ""), "vistas": int(b.get("views") or 0),
             "minutos": round(float(b.get("estimatedMinutesWatched") or 0), 1), "seg_medios": round(float(b.get("averageViewDuration") or 0), 1),
             "pct_visto": round(float(b.get("averageViewPercentage") or 0), 1), "subs": int(b.get("subscribersGained") or 0)}
        try:
            v["fuentes"] = resumir_fuentes(filas(informe(tok, dimensions="insightTrafficSourceType", metrics="views", filters="video==" + s["video"])))
            v["curva"] = [[f["elapsedVideoTimeRatio"], f["audienceWatchRatio"]] for f in filas(informe(
                tok, dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio", filters="video==" + s["video"]))]
        except Exception as e:
            v["detalle_error"] = str(e)[:120]
        out["videos"][s["video"]] = v
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    gh = Path(sys.argv[1])
    (gh / "medidas").mkdir(parents=True, exist_ok=True)
    d = medir()
    (gh / "medidas" / "retencion.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(d['videos'])} videos medidos" + ("" if d["claves"] else " · faltan las claves de YouTube"))
