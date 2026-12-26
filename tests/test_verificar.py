"""
test_verificar.py — que los controles de subida y publicación detecten lo que tienen que detectar (3.3).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_verificar.py

Sin red ni GitHub: se prueba la lógica de scripts/verificar.py, scripts/verificar_release.py y scripts/publicar.py.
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
gen = "-Generado el 2026-11-27 con Python 3.14.6 (darwin).\n+Generado el 2026-11-28 con Python 3.14.6 (darwin).\n"
ok(publicar.solo_cambia_la_fecha("--- a\n+++ b\n@@ -1 +1 @@\n" + gen), "solo la fecha")
ok(not publicar.solo_cambia_la_fecha("@@ -9 +9 @@\n-pillow 13.0.0\n+pillow 13.1.0\n"), "otra versión de una librería detiene")
ok(not publicar.solo_cambia_la_fecha(gen.replace("3.14.6 (darwin).\n+", "3.14.5 (darwin).\n+")), "otro Python también")
ok(not publicar.solo_cambia_la_fecha("@@ -1,0 +2 @@\n+Paquete nuevo 1.0\n"), "una línea nueva también")
ok(publicar.tag_utilizable("", "abc", False) and publicar.tag_utilizable("abc", "abc", False),
   "un tag libre, o a medias en este commit, se puede publicar")
ok(not publicar.tag_utilizable("abc", "abc", True) and not publicar.tag_utilizable("otro", "abc", False),
   "un tag publicado o de otro commit, no")
juicio = verificar_release.juicio_del_ci

# El instalador de Windows que se publica es el que GitHub creó con ese commit, entero y sin cambios.
def _traer(artefacto: str, bajado: bytes, runs: str = "11\n22\n") -> str:
    """Lo que hace publicar.traer_windows con un GitHub inventado: '' si lo acepta, o por qué se detiene."""
    pedidas = []
    def correr(*orden, **_):
        pedidas.append(orden[2])
        return runs if "/runs?" in orden[2] else (artefacto if "/runs/22/" in orden[2] else "")
    def bajar(orden, stdout=None, **_):
        stdout.write(bajado)
        return publicar.subprocess.CompletedProcess(orden, 0)
    with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(publicar, "_correr", correr), \
            mock.patch.object(publicar.subprocess, "run", bajar), mock.patch.object(publicar, "EXE", Path(carpeta) / "Catedra_Setup.exe"), \
            contextlib.redirect_stdout(io.StringIO()):
        try:
            publicar.traer_windows("abc1234")
        except publicar.Detenido as exc:
            return f"{exc} {publicar.EXE.exists()}"
        return "" if publicar.EXE.read_bytes() == bajado and "head_sha=abc1234&event=push" in pedidas[0] else "otro"


_huella = hashlib.sha256(b"instalador").hexdigest()
ok(_traer(f"7 sha256:{_huella}\n", b"instalador") == "", "publica el instalador que creó GitHub con ese commit")
ok("no se descargó bien" in _traer(f"7 sha256:{_huella}\n", b"otra cosa") and "False" in _traer(f"7 sha256:{_huella}\n", b"otra cosa"),
   "si la huella no es la suya se detiene y lo borra")
ok("no tiene" in _traer("", b"") and "no tiene" in _traer("", b"", runs=""), "sin instalador de ese commit se detiene")
ok(juicio(["success", "success"], "abc1234") == "", "todos los runs en verde: pasa")
for estados in ([], ["success", "in_progress"], ["success", "failure"], ["success", "cancelled"], ["queued"]):
    ok(juicio(estados, "abc1234") != "", f"no se publica con {estados or 'ningún run'}")

print()
print("TODO OK" if not fallas else f"{len(fallas)} FALLA(S)")
sys.exit(1 if fallas else 0)
