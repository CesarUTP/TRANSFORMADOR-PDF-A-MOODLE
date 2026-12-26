"""
probar_app_compilada.py — arranca la aplicación YA COMPILADA para que se compruebe sola (3.3).

    python scripts/probar_app_compilada.py                      # la de packaging/macos/dist o packaging/windows/dist
    python scripts/probar_app_compilada.py packaging/macos/dist/Catedra.dmg    # la app DE DENTRO del instalador

Lanza el binario con CATEDRA_AUTOPRUEBA (sin ventana, en una carpeta temporal: ver backend/autoprueba.py), muestra
cada comprobación y sale con 1 si alguna falla, si la app no escribe el informe o si no termina. En GitHub Actions
deja una anotación por fallo. Lo corre el CI con la app recién compilada y con la que sale de cada instalador.

En Windows la lanza además con CATEDRA_AUTOPRUEBA_VENTANA: abre la ventana de verdad y mide la densidad, el ícono y
que la interfaz crezca (26-dic-2026). En macOS no: compartiría los datos de WebKit con la app instalada.
"""

import contextlib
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


@contextlib.contextmanager
def _montado(dmg: Path):
    """La app de un .dmg, montado solo para leer; antes se comprueba que su firma siga entera."""
    with tempfile.TemporaryDirectory() as punto:
        subprocess.run(["hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-mountpoint", punto], check=True, stdout=subprocess.DEVNULL)
        try:
            app = Path(punto) / "Catedra.app"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
            yield app / "Contents" / "MacOS" / "Catedra"
        finally:
            subprocess.run(["hdiutil", "detach", punto, "-force"], stdout=subprocess.DEVNULL)


def main(argv: list) -> int:
    if argv and argv[0].endswith(".dmg"):
        with _montado(Path(argv[0])) as binario:
            return main([str(binario)])
    binario = Path(argv[0]) if argv else PREDETERMINADOS.get(sys.platform)
    if binario is None or not binario.is_file():
        print(f"No hay una aplicación compilada en {binario}.")
        _anotar("no se compiló", str(binario))
        return 1
    modos = [{}] + ([{"CATEDRA_AUTOPRUEBA_VENTANA": "1"}] if sys.platform == "win32" else [])
    return max([_probar(binario, modo) for modo in modos])


def _probar(binario: Path, modo: dict) -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as carpeta:
        informe = Path(carpeta) / "informe.json"
        entorno = {**os.environ, "CATEDRA_AUTOPRUEBA": str(informe), **modo}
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
    print(f"\nCátedra {datos.get('version')} compilada{', con ventana' if modo else ''}: " + ("TODO EN VERDE" if bien else f"FALLA (código {codigo})"))
    return 0 if bien else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
