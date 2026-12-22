# Fábrica de documentales

Documentales largos (22 a 34 min) sobre lo que los genios escribieron en secreto, con 3 a 5 Shorts de enganche por cada
uno que llevan al video largo. Formato y reglas: `canal/CANAL.md`.

- **Producir:** Actions › «Producir documental» › tema. Claude (tu plan) escribe el guion, se revisa, se arma todo y queda
  una lista «aprobacion-documental». No publica.
- **Publicar:** marcas «Publicar» en la lista. Sube en privado el largo y después los Shorts con su enlace.
- **Medir:** dos veces al día deja `medidas/retencion.json` en gh-pages. Kresko Studio la enchufa sola (por `fabrica.json`).
- **Secretos que pones tú:** `CLAUDE_CODE_OAUTH_TOKEN`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_ES`.
- **Pruebas:** `python pruebas/probar.py` (rápidas) y `--completa` (arma un documental de ejemplo entero).
