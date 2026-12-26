"""
verificar.py — TODO lo que tiene que estar bien antes de subir Cátedra, en un solo comando (3.3).

    PYTHONUTF8=1 backend/venv/bin/python scripts/verificar.py             # todo
    PYTHONUTF8=1 backend/venv/bin/python scripts/verificar.py --rapido    # sin las baterías (segundos)
    … scripts/verificar.py --tag v3.3                                     # además: la versión es la de ese tag

Lo usan el CI (.github/workflows/pruebas.yml y librerias.yml), la publicación (scripts/publicar.py) y cualquiera antes
de un push.
Corre cada comprobación aunque otra falle, muestra la salida de las que fallan, termina con un resumen y sale
con 1 si alguna falló. En GitHub Actions deja además una anotación por fallo y una tabla en el resumen del run.

Las baterías se descubren solas (tests/test_*.py, salvo las de MANUALES): una prueba nueva no se puede olvidar.
No usa red, ni Gemini, ni toca los datos o la clave.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANUALES = {"test_webview.py"}          # abre una ventana: se corre a mano
PLAZO_S = 600
# Nunca se versionan (CLAUDE.md): datos, claves y documentos personales de prueba.
PROHIBIDOS = re.compile(r"(^|/)(\.env|clave\.dat|errores\.log|launcher_error\.log|skills-lock\.json\.bak)$"
                        r"|(^|/)data/|\.(db|sqlite)$|^videos/|^\.agents/")
# Una clave de Google AI Studio escrita en un archivo (la app nunca lleva una dentro). Las inventadas para las
# pruebas y la demo lo dicen en la propia clave.
CLAVE_GOOGLE = re.compile(rb"AIza[0-9A-Za-z_\-]{35}")
CLAVE_INVENTADA = re.compile(rb"(?i)demo|falsa|fake|prueba|ejemplo|test")


def pruebas() -> list:
    """Las baterías de Python, en orden alfabético."""
    return sorted(p.name for p in (ROOT / "tests").glob("test_*.py") if p.name not in MANUALES)


def _leer(ruta: str) -> str:
    return (ROOT / ruta).read_text(encoding="utf-8-sig")


INSTALADOR = "packaging/windows/installer.iss"


def _instalador(leer) -> str:
    """El .iss; en los tags hasta la 3.3 estaba en ejecutable/."""
    try:
        return leer(INSTALADOR)
    except (OSError, RuntimeError):
        return leer("ejecutable/installer.iss")


def versiones(leer=_leer) -> dict:
    """La versión en los tres sitios que tienen que decir lo mismo, y las notas del aviso de actualización.
    `leer(ruta)` permite mirar otra revisión (un tag, otra rama) en vez de los archivos de ahora."""
    import json
    config = leer("backend/config.py")
    iss = _instalador(leer).lstrip("\ufeff")
    aviso = json.loads(leer("version.json").lstrip("\ufeff"))
    uno = lambda patron, texto: (re.search(patron, texto, re.M) or [None, None])[1]
    return {"backend/config.py": uno(r'^APP_VERSION[^=\n]*=\s*["\']([^"\']+)', config),
            INSTALADOR: uno(r'^#define\s+MyAppVersion\s+"([^"]+)"', iss),
            "version.json": aviso.get("version"), "notas": aviso.get("notas", "")}


def problemas_de_version(v: dict, tag: str = "") -> list:
    """Lo que está mal en las versiones (lista vacía = coherentes)."""
    notas = v["notas"]
    tres = {k: x for k, x in v.items() if k != "notas"}
    mal = []
    if len(set(tres.values())) != 1 or not all(tres.values()):
        mal.append("La versión no coincide: " + ", ".join(f"{k} = {x}" for k, x in tres.items()))
    version = v["backend/config.py"] or ""
    if not re.fullmatch(r"\d+\.\d+(\.[1-9]\d*)?", version):
        mal.append(f"La versión «{version}» no tiene el formato 1.7 (sin «.0» al final).")
    if not isinstance(notas, str) or not notas.strip():
        mal.append("version.json no tiene «notas».")
    elif len(notas) > 300 or "\n" in notas or "<" in notas:
        mal.append(f"Las notas de version.json deben ser texto plano de una línea y máximo 300 caracteres (tienen {len(notas)}).")
    if tag and tag != f"v{version}":
        mal.append(f"El tag {tag} no es el de la versión {version} (debería ser v{version}).")
    return mal


def archivos_versionados() -> list:
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if r.returncode:
        raise RuntimeError("git ls-files falló: " + r.stderr.decode("utf-8", "replace"))
    return [x for x in r.stdout.decode("utf-8", "replace").split("\0") if x]


def problemas_de_archivos(lista: list) -> list:
    mal = [f"Este archivo no debe estar en el repositorio: {f}" for f in lista if PROHIBIDOS.search(f)]
    for f in lista:
        ruta = ROOT / f
        if (ruta.is_file() and ruta.stat().st_size < 5_000_000
                and any(not CLAVE_INVENTADA.search(c[4:]) for c in CLAVE_GOOGLE.findall(ruta.read_bytes()))):
            mal.append(f"Hay lo que parece una clave de Google dentro de {f}")
    return mal


def _comando(orden: list) -> tuple:
    """(bien, salida) de un comando del repositorio."""
    entorno = {**os.environ, "PYTHONUTF8": "1"}
    try:
        r = subprocess.run(orden, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=PLAZO_S, env=entorno)
    except subprocess.TimeoutExpired:
        return False, f"No terminó en {PLAZO_S} segundos."
    return r.returncode == 0, (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()


def _de_lista(funcion) -> tuple:
    mal = funcion()
    return not mal, "\n".join(mal)


def comprobaciones(rapido: bool, tag: str) -> list:
    """[(nombre, función que devuelve (bien, salida))]."""
    py = sys.executable
    lista = [("Versión igual en los tres sitios" + (f" y en el tag {tag}" if tag else ""),
              lambda: _de_lista(lambda: problemas_de_version(versiones(), tag))),
             ("Sin claves, datos ni archivos prohibidos versionados",
              lambda: _de_lista(lambda: problemas_de_archivos(archivos_versionados()))),
             ("Dependencias fijadas coherentes", lambda: _comando([py, "scripts/comprobar_dependencias.py"]))]
    if rapido:
        return lista
    node = shutil.which("node")
    lista.append(("Interfaz (lógica y sintaxis, en Node)",
                  (lambda: _comando([node, "tests/test_frontend.mjs"])) if node
                  else (lambda: (False, "No hay Node en el PATH: la interfaz quedó SIN verificar."))))
    lista += [(f"tests/{p}", lambda p=p: _comando([py, f"tests/{p}"])) for p in pruebas()]
    return lista


def _lo_que_fallo(salida: str) -> str:
    """Las líneas que explican el fallo (para el resumen); si no se reconocen, las últimas."""
    lineas = salida.splitlines()
    claves = [ln for ln in lineas if re.search(r"FALLA\b|Error\b|Traceback|assert|desactualizado|sobra\b|no coincide|prohibido|clave", ln)
              and not re.match(r"\s*ok\b", ln)]
    # Sin nada reconocible, las últimas líneas SIN los avisos de Python (DeprecationWarning…): el 3-dic-2026 una
    # batería falló y solo se vieron dos líneas de un aviso de Starlette que tapaban lo que de verdad pasó.
    utiles = [ln for ln in lineas if not re.search(r"Warning\b|^\s+from \w|^\s+import \w", ln)]
    return "\n".join((claves or utiles[-8:] or lineas[-8:])[:12])


def _escapar_anotacion(texto: str) -> str:
    return texto.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def correr(lista: list) -> list:
    """Corre cada comprobación y va diciendo cómo salió. Devuelve [(nombre, bien, segundos, salida)]."""
    en_github = os.environ.get("GITHUB_ACTIONS") == "true"
    resultados = []
    for nombre, funcion in lista:
        inicio = time.time()
        try:
            bien, salida = funcion()
        except Exception as exc:  # noqa: BLE001 — una comprobación rota es un fallo, no detiene las demás
            bien, salida = False, f"{type(exc).__name__}: {exc}"
        segundos = time.time() - inicio
        resultados.append((nombre, bien, segundos, salida))
        print(f"{'  ok   ' if bien else '  FALLA'} {nombre}  ({segundos:.0f} s)", flush=True)
        if not bien:
            if en_github:
                print(f"::group::Salida completa: {nombre}")
            print(salida[-6000:])
            if en_github:
                print("::endgroup::")
                print(f"::error title=Falló: {nombre}::{_escapar_anotacion(_lo_que_fallo(salida))}")
    return resultados


def resumen_markdown(resultados: list) -> str:
    fallos = [r for r in resultados if not r[1]]
    titulo = f"### ❌ {len(fallos)} comprobación(es) fallan" if fallos else "### ✅ Todo en verde"
    filas = "\n".join(f"| {'✅' if bien else '❌'} | {nombre} | {s:.0f} s |" for nombre, bien, s, _ in resultados)
    detalle = "".join(f"\n<details open><summary><b>{n}</b></summary>\n\n```\n{_lo_que_fallo(o)}\n```\n</details>\n"
                      for n, _b, _s, o in fallos)
    return f"{titulo} ({sys.platform})\n{detalle}\n| | Comprobación | Tiempo |\n|---|---|---|\n{filas}\n"


def main(argv: list) -> int:
    tag = ""
    if "--tag" in argv:
        i = argv.index("--tag")
        if i + 1 >= len(argv):
            print("Falta el nombre del tag: --tag v3.3")
            return 2
        tag = argv[i + 1]
    resultados = correr(comprobaciones("--rapido" in argv, tag))
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(resumen_markdown(resultados))
    fallos = [n for n, bien, _s, _o in resultados if not bien]
    print()
    if fallos:
        print(f"NO SE PUEDE SUBIR: {len(fallos)} de {len(resultados)} comprobaciones fallan:")
        for n in fallos:
            print(f"  - {n}")
        return 1
    print(f"TODO EN VERDE: {len(resultados)} comprobaciones.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
