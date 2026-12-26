"""
actualizar_librerias.py — sube las librerías a sus versiones nuevas y rehace el lock (3.33).

    python scripts/actualizar_librerias.py [--resumen aviso.md] [--dejar reportlab,lxml]

Necesita `uv` en el PATH, el paquete `packaging` y red. Lo corre .github/workflows/librerias.yml, que después prueba todo;
a mano, correr luego scripts/verificar.py y tests/pdf_regresion.py (antes y después) con el lock nuevo instalado.
  1. deja libre la versión de cada librería de backend/requirements.txt y requirements-build.in y le pide a uv las más
     nuevas que se entiendan entre sí y sirvan desde Python 3.10;
  2. escribe esas versiones en los mismos renglones (con sus marcadores y comentarios) y rehace requirements-build.lock.
Con --dejar, esas se quedan en su versión (por ejemplo, si la nueva rompe algo que hay que adaptar primero).
Una versión con menos de 7 días no se toma: si trae algo malo, suele descubrirse y retirarse en ese tiempo.
"""

import argparse
import datetime
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVOS = ("backend/requirements.txt", "requirements-build.in")
LOCK = "requirements-build.lock"
PYTHONS = ("3.10", "3.11", "3.12", "3.13", "3.14")
SISTEMAS = ("linux", "darwin", "win32")
DIAS_DE_ESPERA = 7
_PIN = re.compile(r"^(?P<nombre>[A-Za-z0-9_.\-]+)(?P<extras>\[[^\]]*\])?==(?P<version>[^\s;#]+)(?:[ \t]*;[ \t]*(?P<marca>[^#\n\\]+))?", re.M)


def _norm(nombre: str) -> str:
    return re.sub(r"[-_.]+", "-", nombre).lower()


def _vale(marca, python: str, sistema: str) -> bool:
    from packaging.markers import Marker
    return not marca or Marker(marca.strip()).evaluate({"python_version": python, "python_full_version": f"{python}.0", "sys_platform": sistema})


def pines(texto: str) -> list:
    """[(nombre, versión, marcador)] de un requirements o de un lock."""
    return [(_norm(m["nombre"]), m["version"], (m["marca"] or "").strip()) for m in _PIN.finditer(texto)]


def version_para(nombre: str, marca: str, resueltas: list) -> str:
    """La versión que le toca a un renglón: la mayor que sirve en TODOS los Python y sistemas en que se usa ese renglón."""
    from packaging.version import Version
    elegidas = {v for p in PYTHONS for s in SISTEMAS if _vale(marca, p, s)
                for n, v, m in resueltas if n == nombre and _vale(m, p, s)}
    return min(elegidas, key=Version) if elegidas else ""


def libres(texto: str, dejar: set) -> str:
    """El mismo archivo pidiendo «esta versión o una mayor», salvo las que se quedan como están."""
    return _PIN.sub(lambda m: m[0] if _norm(m["nombre"]) in dejar else m[0].replace("==", ">=", 1), texto)


def con_versiones(texto: str, resueltas: list) -> str:
    """El mismo archivo con las versiones nuevas; lo demás de cada renglón (extras, marcador, comentario) no cambia."""
    def nuevo(m):
        v = version_para(_norm(m["nombre"]), (m["marca"] or "").strip(), resueltas) or m["version"]
        return m[0].replace(f"=={m['version']}", f"=={v}", 1)
    return _PIN.sub(nuevo, texto)


def _compilar(carpeta: Path, *extra: str) -> None:
    # Lo que uv anota en la primera línea del lock: el comando de siempre, sin las opciones de aquí.
    comando = "uv pip compile --universal --generate-hashes --python-version 3.10 requirements-build.in -o requirements-build.lock"
    subprocess.run(["uv", "pip", "compile", "--quiet", "--universal", "--generate-hashes", "--python-version", PYTHONS[0],
                    "requirements-build.in", "-o", LOCK, "--custom-compile-command", comando, *extra], cwd=carpeta, check=True)


def resumen(antes: list, despues: list, directas: set) -> str:
    """Los cambios en una tabla: primero las que usa Cátedra directamente."""
    def por_nombre(lista):
        r = {}
        for n, v, _ in lista:
            r.setdefault(n, []).append(v)
        return {n: " / ".join(sorted(set(vs))) for n, vs in r.items()}
    a, d = por_nombre(antes), por_nombre(despues)
    cambian = sorted((n for n in a.keys() | d.keys() if a.get(n) != d.get(n)), key=lambda n: (n not in directas, n))
    filas = [f"| {'**' + n + '**' if n in directas else n} | {a.get(n, '—')} | {d.get(n, '—')} |" for n in cambian]
    return ("Hay versiones nuevas de las librerías de Cátedra (en negrita, las que usa directamente).\n\n"
            "| Librería | Ahora | Nueva |\n|---|---|---|\n" + "\n".join(filas) + "\n\n")


def main(argv: list) -> int:
    opciones = argparse.ArgumentParser(description="Sube las librerías a sus versiones nuevas y rehace el lock.")
    opciones.add_argument("--resumen", metavar="ARCHIVO", type=Path)
    opciones.add_argument("--dejar", metavar="NOMBRES", default="")
    args = opciones.parse_args(argv)
    dejar = {_norm(n) for n in re.split(r"[\s,]+", args.dejar) if n}
    textos = {a: (ROOT / a).read_text(encoding="utf-8") for a in ARCHIVOS}
    lock = (ROOT / LOCK).read_text(encoding="utf-8")
    limite = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=DIAS_DE_ESPERA)).strftime("%Y-%m-%dT00:00:00Z")
    with tempfile.TemporaryDirectory() as t:
        carpeta = Path(t)
        for a, texto in textos.items():
            (carpeta / a).parent.mkdir(exist_ok=True)
            (carpeta / a).write_text(libres(texto, dejar), encoding="utf-8")
        _compilar(carpeta, "--exclude-newer", limite)
        resueltas = pines((carpeta / LOCK).read_text(encoding="utf-8"))
    nuevos = {a: con_versiones(texto, resueltas) for a, texto in textos.items()}
    for a, texto in nuevos.items():
        (ROOT / a).write_text(texto, encoding="utf-8")
    _compilar(ROOT, "--upgrade", "--exclude-newer", limite)
    despues = (ROOT / LOCK).read_text(encoding="utf-8")
    if pines(despues) == pines(lock):
        (ROOT / LOCK).write_text(lock, encoding="utf-8")
        print("Las librerías están al día.")
        return 0
    texto = resumen(pines(lock), pines(despues), {n for t in textos.values() for n, _, _ in pines(t)})
    if dejar:
        texto += f"Se dejaron como están: {', '.join(sorted(dejar))}.\n\n"
    print(texto)
    if args.resumen:
        args.resumen.write_text(texto, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
