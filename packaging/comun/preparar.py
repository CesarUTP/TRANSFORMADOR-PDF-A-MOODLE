"""
preparar.py — reúne en una carpeta limpia EXACTAMENTE lo que va dentro del instalador.

    from preparar import preparar
    carpeta = preparar(destino)           # launcher.py, backend/ y frontend/

Hay una sola copia del código (backend/, frontend/ y launcher.py en la raíz). Los build.py de packaging/macos y
packaging/windows llaman a esto antes de compilar: la carpeta se borra y se rehace cada vez, así el instalador no
puede salir con código viejo ni llevarse por accidente el entorno virtual, una clave, una base de datos o un registro.
Antes (hasta la 3.3) había dos copias completas versionadas, ejecutable/ y ejecutable_mac/, que se sincronizaban.

Viaja: launcher.py; los módulos .py de primer nivel de backend/ (por eso los módulos nuevos van planos), su carpeta
fuentes/ y requirements.txt; y todo frontend/ salvo las páginas de pruebas.
"""

import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SOLO_DESARROLLO = {"pruebas.html", "pruebas.js"}          # del frontend: no viajan
# Jamás dentro de un instalador (la app no lleva claves ni datos de nadie).
PROHIBIDOS = (".env", "clave.dat")
EXTENSIONES_PROHIBIDAS = (".db", ".sqlite", ".log")


def archivos() -> list:
    """Las rutas (relativas a la raíz) de todo lo que la app necesita para correr."""
    lista = [Path("launcher.py"), Path("backend/requirements.txt")]
    lista += [p.relative_to(RAIZ) for p in sorted((RAIZ / "backend").glob("*.py"))]
    lista += [p.relative_to(RAIZ) for p in sorted((RAIZ / "backend" / "fuentes").glob("*"))
              if p.is_file() and not p.name.startswith(".")]
    lista += [p.relative_to(RAIZ) for p in sorted((RAIZ / "frontend").rglob("*"))
              if p.is_file() and not p.name.startswith(".") and p.name not in SOLO_DESARROLLO]
    return lista


def prohibidos(rutas: list) -> list:
    return [str(r) for r in rutas if r.name.startswith(PROHIBIDOS) or r.name.endswith(EXTENSIONES_PROHIBIDAS)]


def preparar(destino: Path) -> Path:
    """Borra `destino` y copia ahí lo que va en el instalador. Se detiene si algo prohibido se coló en la lista."""
    destino = Path(destino).resolve()
    if destino == RAIZ or destino in RAIZ.parents or RAIZ / "backend" in [destino, *destino.parents] \
            or RAIZ / "frontend" in [destino, *destino.parents]:
        raise SystemExit(f"[ERROR] {destino} no puede ser la carpeta de preparación.")
    rutas = archivos()
    mal = prohibidos(rutas)
    if mal:
        raise SystemExit("[ERROR] Estos archivos no deben ir dentro de la app. Bórralos o muévelos y vuelve a compilar:\n   - "
                         + "\n   - ".join(mal))
    shutil.rmtree(destino, ignore_errors=True)
    for ruta in rutas:
        (destino / ruta).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RAIZ / ruta, destino / ruta)
    return destino
