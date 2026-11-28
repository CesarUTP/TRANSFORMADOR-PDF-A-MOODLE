"""
test_empaquetado.py — lo que entra en el instalador (packaging/comun/preparar.py) y que la estructura se respete.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_empaquetado.py

Sin compilar nada: arma la carpeta limpia en una temporal y la mira.
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging" / "comun"))

import generar_avisos_terceros as avisos  # noqa: E402
import preparar  # noqa: E402

fallas = []


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


print("1. La carpeta limpia")
with tempfile.TemporaryDirectory() as temporal:
    destino = Path(temporal) / "preparado"
    (destino / "backend").mkdir(parents=True)
    (destino / "backend" / "viejo.py").write_text("# de una compilación anterior\n", encoding="utf-8")
    preparar.preparar(destino)
    dentro = sorted(p.relative_to(destino).as_posix() for p in destino.rglob("*") if p.is_file())
    ok("launcher.py" in dentro, "lleva el launcher")
    modulos = sorted(p.name for p in (ROOT / "backend").glob("*.py"))
    ok([x.split("/")[1] for x in dentro if x.startswith("backend/") and x.endswith(".py")] == modulos,
       f"lleva TODOS los módulos del backend ({len(modulos)}) y ninguno de una compilación anterior")
    ok(any(x.startswith("backend/fuentes/") and x.endswith(".ttf") for x in dentro), "lleva las fuentes del PDF")
    for necesario in ("frontend/index.html", "frontend/js/app.js", "frontend/css/base.css", "frontend/legal/avisos-terceros.txt"):
        ok(necesario in dentro, f"lleva {necesario}")
    de_mas = [x for x in dentro if "venv" in x or "__pycache__" in x or x.endswith(("pruebas.js", "pruebas.html", ".db", ".log", ".env"))
              or x.endswith("clave.dat")]
    ok(not de_mas, f"no lleva entornos, pruebas, claves ni datos {de_mas[:3]}")
    ok(all((destino / x).read_bytes() == (ROOT / x).read_bytes() for x in dentro), "cada archivo es idéntico al del código")

print("2. Lo prohibido detiene la compilación")
malos = preparar.prohibidos([Path("backend/clave.dat"), Path("frontend/.env.local"), Path("frontend/x.db"), Path("backend/main.py")])
ok([Path(m).as_posix() for m in malos] == ["backend/clave.dat", "frontend/.env.local", "frontend/x.db"],
   "una clave, un .env o una base de datos entre lo copiado se detectan")
for mala in (ROOT, ROOT / "backend", ROOT / "frontend" / "js", ROOT.parent):
    try:
        preparar.preparar(mala)
        ok(False, f"preparar() no debe aceptar {mala}")
    except SystemExit:
        ok(True, f"preparar() se niega a borrar {mala.name or mala}")

print("3. Una sola copia del código")
for sistema in ("macos", "windows"):
    construir = (ROOT / "packaging" / sistema / "build.py").read_text(encoding="utf-8")
    ok("preparar(PREPARADO)" in construir and "preparado/backend" in construir and "preparado/frontend" in construir,
       f"packaging/{sistema}/build.py compila desde la carpeta preparada")
copias = [p for p in (ROOT / "packaging").rglob("*.py") if p.name in ("launcher.py", "config.py", "main.py")
          and "preparado" not in p.parts and "build_venv" not in p.parts and "dist" not in p.parts and "build" not in p.parts]
ok(not copias, f"no hay copias del código dentro de packaging/ {copias[:3]}")
for carpeta, patron in (("scripts", "test_*.py"), ("backend", "test_*.py")):
    ok(not list((ROOT / carpeta).glob(patron)), f"no hay pruebas sueltas en {carpeta}/")

print("4. Avisos de terceros")


class Archivo:
    def __init__(self, base, nombre):
        self.base, self.nombre = base, nombre

    def __str__(self):
        return self.nombre

    def locate(self):
        return self.base / self.nombre


with tempfile.TemporaryDirectory() as temporal:
    base = Path(temporal)
    nombres = ["x-1.dist-info/licenses/LICENSE", "x-1.dist-info/COPYING", "x/licenses/__init__.py",
               "x/licenses/__pycache__/__init__.cpython-314.pyc", "x/otro.txt"]
    for nombre in nombres:
        (base / nombre).parent.mkdir(parents=True, exist_ok=True)
        (base / nombre).write_text("texto de " + nombre, encoding="utf-8")
    paquete = type("Paquete", (), {"files": [Archivo(base, n) for n in nombres]})()
    elegidos = [n for n, _ in avisos._textos(paquete)]
    ok(elegidos == ["licenses/LICENSE", "COPYING"], f"copia las licencias y no el código de una carpeta «licenses» {elegidos}")
legal = (ROOT / "frontend" / "legal" / "avisos-terceros.txt").read_text(encoding="utf-8")
ok(not any(x in legal for x in ("__pycache__", ".pyc", "/Users/", "\x00")),
   "el archivo de avisos no lleva código compilado ni rutas de un equipo")

print()
print("TODO OK" if not fallas else f"{len(fallas)} FALLA(S)")
sys.exit(1 if fallas else 0)
