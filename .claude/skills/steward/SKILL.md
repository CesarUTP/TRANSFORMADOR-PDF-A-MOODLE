---
name: steward
description: Reglas de la casa para atender los pull requests de Cátedra
user-invocable: false
disable-model-invocation: true
---

- Antes de subir un arreglo: `PYTHONUTF8=1 backend/venv/bin/python scripts/verificar.py` en verde.
- Hay una sola copia del código: `backend/`, `frontend/` y `launcher.py`. Los instaladores la reúnen al compilar
  (`packaging/comun/preparar.py`); no vuelvas a crear copias. Los módulos nuevos del backend van planos en `backend/`.
- `requirements-build.lock` no se edita a mano: se regenera con `uv pip compile` (ver CLAUDE.md) y se comprueba con
  `scripts/comprobar_dependencias.py`.
- `tests/eval_results/xml_baseline.json` solo se vuelve a fijar (`tests/test_xml_baseline.py --guardar`) si el cambio del
  XML es a propósito, y se explica en el PR. Nunca para poner una prueba en verde.
- No debilites ni borres una prueba para pasar el CI. Si «App compilada» falla, suele faltar algo en `build.py`
  (`--collect-all` o `--hidden-import`), en `packaging/macos` Y en `packaging/windows`.
- No uses Gemini, no toques datos ni claves, no agregues documentos de `samples/`.
- No hagas merge, tags, releases ni cambios de versión: publicar es decisión del autor (el botón «Publicar una versión», `scripts/publicar.py`).
- Los comentarios sobre diseño del producto (qué se muestra, qué se inventa, formatos nuevos) se dejan al autor.
- Mensajes de commit en español.
