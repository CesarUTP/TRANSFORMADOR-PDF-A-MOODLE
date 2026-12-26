"""
comprobar_avisos.py — ¿los avisos de terceros del repositorio son los que entraron en la app? (3.33)

    python scripts/comprobar_avisos.py          # después de compilar en macOS

Cada compilación genera los suyos (packaging/comun/generar_avisos_terceros.py) y ESOS van en el instalador, así que
siempre dicen lo que lleva. La copia del repositorio (frontend/legal/) es la que se ve al usar el código: si cambió algo
más que la fecha o el parche de Python, avisa para que se ponga al día. No detiene nada: sale siempre con 0.
"""

import difflib
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AVISOS = Path("frontend") / "legal" / "avisos-terceros.txt"
# La fecha de «Generado el…» y el parche de Python («3.14.6»): cambian con cada máquina, no con lo que lleva la app.
_VARIABLE = re.compile(r"(?<=^Generado el )\d{4}-\d{2}-\d{2}|(?<=Python 3\.\d\d)\.\d+")


def diferencias(versionado: str, generado: str) -> list:
    """Las líneas que cambian de verdad entre los dos avisos, con «-» (sobra) o «+» (falta)."""
    antes, despues = ([_VARIABLE.sub("·", ln) for ln in t.splitlines()] for t in (versionado, generado))
    return [ln for ln in difflib.unified_diff(antes, despues, lineterm="", n=0) if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]


def main() -> int:
    generado = ROOT / "packaging" / "macos" / "preparado" / AVISOS
    cambios = diferencias((ROOT / AVISOS).read_text(encoding="utf-8"), generado.read_text(encoding="utf-8"))
    if not cambios:
        print("Los avisos de terceros están al día.")
        return 0
    texto = f"{AVISOS} no está al día ({len(cambios)} líneas): cópialo de la app compilada (Contents/Resources/{AVISOS})."
    print(("::warning title=Avisos de terceros::" if os.environ.get("GITHUB_ACTIONS") == "true" else "") + texto)
    print("\n".join(cambios[:20]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
