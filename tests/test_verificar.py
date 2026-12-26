"""
test_verificar.py — que los controles de subida y publicación detecten lo que tienen que detectar (3.3).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_verificar.py

Sin red ni GitHub: se prueba la lógica de scripts/verificar.py, scripts/verificar_release.py, scripts/publicar.py y los de
publicar y actualizar librerías desde GitHub.
"""

import contextlib
import hashlib
import io
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import actualizar_librerias as librerias  # noqa: E402
import comprobar_avisos  # noqa: E402
import publicar  # noqa: E402
import verificar  # noqa: E402
import verificar_release  # noqa: E402

fallas = []


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


print("1. Versiones")
bien = {"backend/config.py": "3.3", "packaging/windows/installer.iss": "3.3", "version.json": "3.3", "notas": "Correcciones."}
ok(verificar.problemas_de_version(bien) == [] and verificar.problemas_de_version(bien, "v3.3") == [], "una versión coherente pasa")
for cambio, que in (({"version.json": "3.2"}, "version.json atrasado"), ({"packaging/windows/installer.iss": None}, "instalador sin versión"),
                    ({"notas": "x" * 301}, "notas de más de 300"), ({"notas": "dos\nlíneas"}, "notas con salto"),
                    ({"notas": "<b>no</b>"}, "notas con HTML"), ({"notas": ""}, "sin notas")):
    ok(verificar.problemas_de_version({**bien, **cambio}), f"se detecta: {que}")
tres = {k: "3.3.0" for k in ("backend/config.py", "packaging/windows/installer.iss", "version.json")}
ok(verificar.problemas_de_version({**tres, "notas": "n"}), "se detecta el «.0» final")
ok(verificar.problemas_de_version(bien, "v3.4"), "se detecta un tag de otra versión")
ok(verificar.problemas_de_version(verificar.versiones()) == [], "la versión de este repositorio es coherente")

print("2. Archivos y claves")
ok(verificar.problemas_de_archivos(["backend/main.py", "version.json", "samples/golden/a.json"]) == [], "lo normal pasa")
for f in (".env", "backend/.env", "data/exams_history.db", "packaging/windows/clave.dat", "videos/a.mp4", "x/y.sqlite"):
    ok(verificar.problemas_de_archivos([f]), f"no se admite {f}")
raiz = verificar.ROOT
with tempfile.TemporaryDirectory() as carpeta:
    verificar.ROOT = Path(carpeta)
    (verificar.ROOT / "con.py").write_text("K = 'AIza" + "Zq7" * 12 + "'\n", encoding="utf-8")
    (verificar.ROOT / "demo.py").write_text("K = 'AIzaDEMO" + "0" * 31 + "'\n", encoding="utf-8")
    ok(verificar.problemas_de_archivos(["con.py"]), "una clave escrita en un archivo se detecta")
    ok(not verificar.problemas_de_archivos(["demo.py"]), "la inventada para la demo, no")
    ok("Zq7Zq7" not in " ".join(verificar.problemas_de_archivos(["con.py"])), "el aviso no repite la clave")
verificar.ROOT = raiz

print("3. Que nada se escape")
nombres = verificar.pruebas()
ok("test_verificar.py" in nombres and "test_papel.py" in nombres and "test_webview.py" not in nombres,
   f"las baterías se descubren solas ({len(nombres)})")
os.environ.pop("GITHUB_ACTIONS", None)          # los fallos inventados de aquí no deben anotarse en el CI
with contextlib.redirect_stdout(io.StringIO()):
    r = verificar.correr([("bien", lambda: (True, "")), ("rota", lambda: 1 / 0), ("mal", lambda: (False, "FALLA algo"))])
ok([x[1] for x in r] == [True, False, False] and "ZeroDivisionError" in r[1][3], "una comprobación rota no detiene las demás")
resumen = verificar.resumen_markdown(r)
ok("2 comprobación(es) fallan" in resumen and "FALLA algo" in resumen, "el resumen muestra cada fallo")
ci = (ROOT / ".github" / "workflows" / "pruebas.yml").read_text(encoding="utf-8")
ok("python scripts/verificar.py" in ci and "python scripts/probar_app_compilada.py" in ci and f"name: {verificar_release.CONTROL_CI}" in ci,
   "el CI corre la verificación, prueba la app compilada y publica «Todo en verde»")
ok("installer.iss" in ci and "Catedra_Setup.exe" in ci and "/VERYSILENT" in ci, "el CI crea el instalador de Windows, lo instala y lo guarda")

print("4. El release")
with tempfile.TemporaryDirectory() as carpeta:
    d = Path(carpeta)
    ok(verificar_release.huellas_mal(d), "sin SHA256SUMS.txt es un fallo")
    (d / "Catedra.dmg").write_bytes(b"instalador")
    (d / "SHA256SUMS.txt").write_text(f"{verificar_release.sha256(d / 'Catedra.dmg')}  Catedra.dmg\n", encoding="utf-8")
    ok(verificar_release.huellas_mal(d) == [], "huellas que coinciden pasan")
    (d / "Catedra.dmg").write_bytes(b"otro")
    ok(any("NO coincide" in m for m in verificar_release.huellas_mal(d)), "un instalador cambiado se detecta")
    (d / "Catedra_Setup.exe").write_bytes(b"x")
    ok(any("no aparece" in m for m in verificar_release.huellas_mal(d)), "un instalador sin huella se detecta")
    (d / "Catedra.dmg").unlink()
    ok(any("no está en el release" in m for m in verificar_release.huellas_mal(d)), "una huella sin archivo se detecta")
ok(verificar_release.revisar("v3.3; rm -rf /")[0], "un tag raro se rechaza sin ejecutar nada")

# Lo que pasó con la 3.3: el run de un release usa el código de su tag, y main ya había cambiado de carpetas.
version = verificar.versiones()["backend/config.py"]


def github_de_mentira(*orden):
    """Un release correcto cuyo main solo conserva en su sitio version.json."""
    if orden[:2] == ("git", "rev-list"):
        return "abc1234\n"
    if orden[:2] == ("git", "show"):
        revision, ruta = orden[2].split(":", 1)
        if revision == "origin/main" and ruta != "version.json":
            raise RuntimeError(f"main ya no tiene {ruta}")
        return verificar._leer(ruta)
    if orden[:3] == ("gh", "release", "view"):
        return '{"isDraft": false, "assets": [{"name": "Catedra.dmg"}, {"name": "Catedra_Setup.exe"}]}'
    if orden[:3] == ("gh", "release", "download"):
        d = Path(orden[-1])
        sumas = ""
        for nombre in ("Catedra.dmg", "Catedra_Setup.exe"):
            (d / nombre).write_bytes(nombre.encode())
            sumas += f"{verificar_release.sha256(d / nombre)}  {nombre}\n"
        (d / "SHA256SUMS.txt").write_text(sumas, encoding="utf-8")
        return ""
    return "success\n" if "check-runs" in orden[2] else f"v{version}\n"


reales = verificar_release._correr, verificar_release.subprocess
verificar_release._correr = github_de_mentira
verificar_release.subprocess = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(returncode=0))
try:
    resultado = verificar_release.revisar(f"v{version}")
except RuntimeError as exc:
    resultado = ([str(exc)], [])
finally:
    verificar_release._correr, verificar_release.subprocess = reales
ok(resultado == ([], []), f"un release correcto pasa aunque main cambie de carpetas después del tag {resultado[0]}")

print("5. Publicar")
ok(publicar.cambios_sin_commit(" M skills-lock.json\n") == [], "skills-lock.json no cuenta")
ok(publicar.cambios_sin_commit(" M backend/main.py\n M skills-lock.json\n") == [" M backend/main.py"], "un cambio sin commit detiene")
ok(publicar.tag_utilizable("", "abc", False) and publicar.tag_utilizable("abc", "abc", False),
   "un tag libre, o a medias en este commit, se puede publicar")
ok(not publicar.tag_utilizable("abc", "abc", True) and not publicar.tag_utilizable("otro", "abc", False),
   "un tag publicado o de otro commit, no")
juicio = verificar_release.juicio_del_ci

# Los instaladores que se publican son los que GitHub creó y probó con ese commit, enteros y sin cambios.
def _traer(guardados: dict, bajado: bytes = b"instalador", runs: str = "11\n22\n") -> str:
    """Lo que hace publicar.traer_instaladores con un GitHub inventado: '' si los acepta, o por qué se detiene."""
    pedidas = []
    def correr(*orden, **_):
        pedidas.append(orden[2])
        if "/runs?" in orden[2]:
            return runs
        return "".join(f"{n} 7 sha256:{h}\n" for n, h in guardados.items()) if "/runs/22/" in orden[2] else ""
    def bajar(orden, stdout=None, **_):
        stdout.write(bajado)
        return publicar.subprocess.CompletedProcess(orden, 0)
    with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(publicar, "_correr", correr), \
            mock.patch.object(publicar.subprocess, "run", bajar), mock.patch.object(publicar, "DESCARGA", Path(carpeta) / "d"), \
            contextlib.redirect_stdout(io.StringIO()):
        try:
            rutas = publicar.traer_instaladores("abc1234")
        except publicar.Detenido as exc:
            return f"{exc} quedan: {[p.name for p in Path(carpeta).glob('d/*')]}"
        bien = [r.name for r in rutas] == list(publicar.INSTALADORES) and all(r.read_bytes() == bajado for r in rutas)
        return "" if bien and "head_sha=abc1234&event=push&status=success" in pedidas[0] else "otro"


_buena = hashlib.sha256(b"instalador").hexdigest()
_los_dos = {n: _buena for n in publicar.INSTALADORES}
ok(_traer(_los_dos) == "", "publica los dos instaladores que creó GitHub con ese commit")
_mal = _traer(_los_dos, b"otra cosa")
ok("no se descargó bien" in _mal and "quedan: []" in _mal, "si la huella no es la suya se detiene y lo borra")
ok(all("no tiene los dos" in r for r in (_traer({}), _traer({}, runs=""), _traer({"Catedra.dmg": _buena}))),
   "sin los dos instaladores de ese commit se detiene")


def _avanzar(en_github: bool, ancestro: bool = True, rechazado: bool = False, al_dia: bool = False) -> tuple:
    """(motivo o '', órdenes de git) al llevar main a un commit."""
    hechas = []
    def correr(*orden, **_):
        if "rev-parse" in orden:
            return ("abc1234" if al_dia else "0000000") + "\n"
        hechas.append(" ".join(orden))
        if rechazado:
            raise publicar.Detenido("refusing to allow a GitHub App to update workflow")
        return ""
    with mock.patch.object(publicar, "_correr", correr), contextlib.redirect_stdout(io.StringIO()), \
            mock.patch.object(publicar.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0 if ancestro else 1)), \
            mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true" if en_github else ""}):
        try:
            publicar.avanzar_main("abc1234")
            return "", hechas
        except publicar.Detenido as exc:
            return str(exc), hechas


ok(_avanzar(True) == ("", ["git push origin abc1234:refs/heads/main"]), "el botón avanza main a ese commit, sin forzar")
ok(_avanzar(False, al_dia=True) == ("", []), "si main ya está en ese commit, no hay nada que avanzar")
_a_mano = _avanzar(False)
ok("git push origin colaboracion:main" in _a_mano[0] and not _a_mano[1], "a mano no la toca: dice cómo (ese push vuelve a correr las pruebas)")
ok("intégralos" in _avanzar(True, ancestro=False)[0] and not _avanzar(True, ancestro=False)[1], "con cambios en main que no están en la rama, se detiene")
ok("Hazlo desde tu equipo" in _avanzar(True, rechazado=True)[0], "si GitHub no deja avanzarla, dice cómo hacerlo")


def _pedir(pedida: str, ensayo: bool, traer=lambda *a: []) -> tuple:
    """(código, texto) de publicar.main con todo en verde y sin tocar git ni GitHub."""
    hechas, salida = [], io.StringIO()
    with mock.patch.dict(os.environ, {"VERSION_PEDIDA": pedida, "GITHUB_ACTIONS": ""}), contextlib.redirect_stdout(salida), \
            mock.patch.object(publicar, "comprobar_antes", lambda *a: "abc1234"), mock.patch.object(publicar, "traer_instaladores", traer), \
            mock.patch.object(publicar, "avanzar_main", lambda sha: hechas.append(("main", sha))), \
            mock.patch.object(publicar, "notas_con_huellas", lambda *a: Path("notas.md")), \
            mock.patch.object(publicar, "_correr", lambda *o, **k: hechas.append(o) or ""):
        codigo = publicar.main([] if ensayo else ["--publicar"])
    return codigo, salida.getvalue(), hechas


ok(_pedir("9.99", False)[0] == 1 and "Pediste publicar la 9.99" in _pedir("9.99", False)[1] and not _pedir("9.99", False)[2],
   "si la versión escrita no es la del código, no publica nada")
ok(_pedir(f"v{version}", True)[0] == 0 and not _pedir(version, True)[2], "el ensayo no crea ni sube nada")
_orden = [o[:3] for o in _pedir(version, False)[2]]
ok(_orden[0][0] == "main" and _orden[-1] == ("gh", "release", "create"), "con --publicar: main, tag y, al final, el release")


def _sin_instaladores(*_):
    raise publicar.Detenido("faltan")


ok(_pedir(version, False, _sin_instaladores)[0] == 1 and not _pedir(version, False, _sin_instaladores)[2],
   "sin instaladores no avanza main: las apps anunciarían una versión que no se puede descargar")
ok(publicar.notas_de(version).is_file(), f"están las notas de la {version} (packaging/notas/)")
ok(juicio(["success", "success"], "abc1234") == "", "todos los runs en verde: pasa")
for estados in ([], ["success", "in_progress"], ["success", "failure"], ["success", "cancelled"], ["queued"]):
    ok(juicio(estados, "abc1234") != "", f"no se publica con {estados or 'ningún run'}")

print("6. Avisos de terceros y librerías")
gen = "Generado el 2026-12-16 con Python 3.14.6 (darwin).\npillow 13.0.0\n"
ok(comprobar_avisos.diferencias(gen, gen.replace("12-16", "12-26").replace("3.14.6", "3.14.7")) == [], "la fecha y el parche de Python no cuentan")
ok(comprobar_avisos.diferencias(gen, gen.replace("13.0.0", "13.1.0")) == ["-pillow 13.0.0", "+pillow 13.1.0"], "otra versión de una librería sí")

REQ = 'Pillow==13.0.0 ; python_version >= "3.11"\nPillow==12.3.0 ; python_version < "3.11"   # la 13 pide 3.11\nuvicorn[standard]==0.34.2\npywebview==6.2.1\n'
RESUELTO = ("pillow==12.4.0 ; python_full_version < '3.11' \\\n    --hash=sha256:aa\npillow==13.1.0 ; python_full_version >= '3.11' \\\n    --hash=sha256:bb\n"
            "uvicorn==0.54.0 \\\n    --hash=sha256:cc\n    # via -r backend/requirements.txt\nsolo-de-otra==1.0 \\\n    --hash=sha256:dd\n")
try:
    import packaging.markers  # noqa: F401
    resueltas = librerias.pines(RESUELTO)
    ok([(n, v) for n, v, _ in resueltas] == [("pillow", "12.4.0"), ("pillow", "13.1.0"), ("uvicorn", "0.54.0"), ("solo-de-otra", "1.0")], "lee las versiones del lock")
    ok(librerias.con_versiones(REQ, resueltas) == REQ.replace("13.0.0", "13.1.0").replace("12.3.0", "12.4.0").replace("0.34.2", "0.54.0"),
       "a cada renglón, la versión de SU Python; lo demás no cambia, ni una librería sin versión nueva")
    ok(librerias.libres(REQ, {"uvicorn"}) == REQ.replace("==1", ">=1").replace("==6", ">=6"), "la que se deja como está no se suelta; las demás sí")
    tabla = librerias.resumen(librerias.pines(REQ), librerias.con_versiones(REQ, resueltas) and resueltas, {"pillow", "uvicorn"})
    ok("| **uvicorn** | 0.34.2 | 0.54.0 |" in tabla and "| solo-de-otra | — | 1.0 |" in tabla and tabla.index("uvicorn") < tabla.index("solo-de-otra"),
       "la tabla dice qué cambia, primero lo que usa Cátedra")
except ImportError:
    print("  --   librerías: falta el paquete «packaging» en este entorno")

print()
print("TODO OK" if not fallas else f"{len(fallas)} FALLA(S)")
sys.exit(1 if fallas else 0)
