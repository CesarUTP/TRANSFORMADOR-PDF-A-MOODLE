---
name: steward
description: Reglas de la casa para atender los pull requests de Cátedra
user-invocable: false
disable-model-invocation: true
---

- Antes de subir un arreglo: `PYTHONUTF8=1 backend/venv/bin/python dev/verificar.py` en verde.
- Nunca edites `ejecutable/` ni `ejecutable_mac/` a mano: cambia el origen y corre `dev/sync_ejecutable.py`; las copias
  van en el mismo commit. Un conflicto en esas carpetas se resuelve resolviendo el origen y sincronizando.
- `requirements-build.lock` no se edita a mano: se regenera con `uv pip compile` (ver CLAUDE.md) y se comprueba con
  `dev/comprobar_dependencias.py`.
- `dev/eval_results/xml_baseline.json` solo se vuelve a fijar (`dev/test_xml_baseline.py --guardar`) si el cambio del
  XML es a propósito, y se explica en el PR. Nunca para poner una prueba en verde.
- No debilites ni borres una prueba para pasar el CI. Si «App compilada» falla, falta algo en `build.py`
  (`--collect-all` o `--hidden-import`) en las DOS carpetas.
- No uses Gemini, no toques datos ni claves, no agregues documentos de `samples/`.
- No hagas merge, tags, releases ni cambios de versión: publicar es decisión del autor (`dev/publicar.py`).
- Los comentarios sobre diseño del producto (qué se muestra, qué se inventa, formatos nuevos) se dejan al autor.
- Mensajes de commit en español.
