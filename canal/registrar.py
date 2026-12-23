"""Anota una producción en gh-pages/estado/producciones.json, que es lo que Kresko Studio lee para mostrarla:
sus videos, su miniatura, su lista de aprobación y cuánto costó. Mismo molde para cualquier fábrica.

    python canal/registrar.py <carpeta gh-pages> <carpeta de la producción> <etiqueta de la publicación> <n.º de lista> [minutos de máquina]

El gasto se anota tal cual: lo que no se midió queda sin dato (nunca se pone un número inventado).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "sidekick-factory/Documental")


def url(tag: str, archivo: str) -> str:
    return f"https://github.com/{REPO}/releases/download/{tag}/{archivo}"


def gasto(prod: Path) -> dict:
    """Voz gratis (Edge), imágenes libres (Wikimedia) y máquina gratis (GitHub en repositorio público): cero real.
    El guion: lo que informó la IA si lo escribió en la fábrica (ia.json); si se escribió en el chat con tu plan, sin dato."""
    etapas = {"voz": 0.0, "imagenes": 0.0, "maquina": 0.0}
    ia = prod / "ia.json"
    nota = ""
    if ia.is_file():
        try:
            etapas["guion"] = round(sum(float(x.get("total_cost_usd") or 0) for x in json.loads(ia.read_text())), 4)
        except Exception:
            nota = "No se pudo leer cuánto costó el guion."
    else:
        nota = "El guion se escribió en el chat con tu plan de Claude: no tiene costo aparte medido."
    return {"total_usd": round(sum(etapas.values()), 4), "por_etapa": etapas, "nota": nota}


def entrada(man: dict, tag: str, issue: int, minutos: float | None, prod: Path) -> dict:
    L = man["largo"]
    return {"id": man["id"], "tag": tag, "titulo": man["titulo"], "canal": man.get("canal", ""), "idioma": man.get("idioma", "es"),
            "dia": (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d"), "issue": issue,
            "largo": {"url": url(tag, L["archivo"]), "seg": L["seg"], "miniatura": url(tag, L["miniatura"])},
            "shorts": [{"url": url(tag, s["archivo"]), "seg": s["seg"], "titulo": s["titulo"]} for s in man["shorts"]],
            "imagenes_reales": man.get("creditos"), "minutos_maquina": minutos, "gasto": gasto(prod)}


def registrar(gh: Path, prod: Path, tag: str, issue: int, minutos: float | None = None) -> dict:
    man = json.loads((prod / "manifiesto.json").read_text(encoding="utf-8"))
    p = gh / "estado" / "producciones.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    datos = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"producciones": []}
    nueva = entrada(man, tag, issue, minutos, prod)
    datos["producciones"] = [x for x in datos.get("producciones", []) if x.get("tag") != tag] + [nueva]
    datos["actualizado"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    p.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return nueva


if __name__ == "__main__":
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(2)
    e = registrar(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), float(sys.argv[5]) if len(sys.argv) > 5 else None)
    print(f"Anotada {e['tag']}: gasto US$ {e['gasto']['total_usd']}")
