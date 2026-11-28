"""
probar_app_compilada.py — arranca la aplicación YA COMPILADA para que se compruebe sola (3.3).

    python scripts/probar_app_compilada.py                      # la de packaging/macos/dist o packaging/windows/dist
    python scripts/probar_app_compilada.py /Volumes/Cátedra/Catedra.app/Contents/MacOS/Catedra

Lanza el binario con CATEDRA_AUTOPRUEBA (sin ventana, en una carpeta temporal: ver backend/autoprueba.py), muestra
cada comprobación y sale con 1 si alguna falla, si la app no escribe el informe o si no termina. En GitHub Actions
deja una anotación por fallo. Lo corren el CI (Windows y macOS) y la publicación antes de crear el tag.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREDETERMINADOS = {"darwin": ROOT / "packaging" / "macos" / "dist" / "Catedra.app" / "Contents" / "MacOS" / "Catedra",
                   "win32": ROOT / "packaging" / "windows" / "dist" / "Catedra" / "Catedra.exe"}
PLAZO_S = 300


def _anotar(titulo: str, detalle: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        limpio = detalle.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title=App compilada: {titulo}::{limpio[:1500]}")


def main(argv: list) -> int:
    binario = Path(argv[0]) if argv else PREDETERMINADOS.get(sys.platform)
    if binario is None or not binario.is_file():
        print(f"No hay una aplicación compilada en {binario}.")
        _anotar("no se compiló", str(binario))
        return 1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as carpeta:
        informe = Path(carpeta) / "informe.json"
        entorno = {**os.environ, "CATEDRA_AUTOPRUEBA": str(informe)}
        try:
            codigo = subprocess.run([str(binario)], env=entorno, timeout=PLAZO_S).returncode
        except subprocess.TimeoutExpired:
            print(f"La aplicación no terminó en {PLAZO_S} segundos.")
            _anotar("no terminó", f"{PLAZO_S} segundos sin respuesta")
            return 1
        if not informe.is_file():
            print(f"La aplicación terminó (código {codigo}) sin escribir el informe: no llegó a arrancar.")
            _anotar("no arrancó", f"código {codigo}")
            return 1
        datos = json.loads(informe.read_text(encoding="utf-8"))
    for p in datos.get("pruebas", []):
        print(f"{'  ok   ' if p['ok'] else '  FALLA'} {p['nombre']}")
        if not p["ok"]:
            print(p["detalle"])
            _anotar(p["nombre"], p["detalle"])
    if datos.get("registro"):
        print("\n--- registro de la app ---\n" + datos["registro"])
    bien = bool(datos.get("ok")) and codigo == 0 and bool(datos.get("pruebas"))
    print(f"\nCátedra {datos.get('version')} compilada: " + ("TODO EN VERDE" if bien else f"FALLA (código {codigo})"))
    return 0 if bien else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
