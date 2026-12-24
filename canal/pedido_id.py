"""El id corto de un pedido «Nueva historia» (el bloque json que deja Kresko Studio en el issue). Vacío si no hay."""
import json
import re
import sys

b = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r"```json\s*(\{.*?\})\s*```", b, re.S)
try:
    i = str(json.loads(m.group(1)).get("id", "")) if m else ""
except ValueError:
    i = ""
print(i if re.fullmatch(r"[a-z0-9-]{1,80}", i) else "")
