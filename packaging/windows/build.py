"""
build.py — Construye Catedra.exe con PyInstaller (Windows).

No se corre a mano: lo invoca build_windows.bat después de crear el
entorno virtual de compilación (build_venv) e instalar las dependencias.
"""
import subprocess
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))


# Lo que va dentro se reúne en una carpeta limpia (packaging/comun/preparar.py): hay una sola copia del código, y
# si hay una clave, una base de datos o un registro entre lo que se copiaría, se detiene la compilación.
RAIZ = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(RAIZ, "packaging", "comun"))
from preparar import preparar  # noqa: E402

PREPARADO = os.path.join(HERE, "preparado")
preparar(PREPARADO)
VENV_PYINSTALLER = os.path.join(HERE, "build_venv", "Scripts", "pyinstaller.exe")

cmd = [
    VENV_PYINSTALLER,
    os.path.join("preparado", "launcher.py"),
    "--onedir",
    "--noconsole",
    "--name", "Catedra",
    "--noconfirm",
    # ── Icono del ejecutable ─────────────────────────────────────────────
    "--icon", "assets/Icon.ico",
    # ── Datos a incluir ─────────────────────────────────────────────────
    "--add-data", "preparado/frontend;frontend",
    "--add-data", "preparado/backend;backend",
    "--add-data", "assets/Icon.ico;.",
    # ── Rutas de busqueda de modulos ────────────────────────────────────
    "--paths", os.path.join("preparado", "backend"),
    # ── Paquetes con imports dinamicos (FastAPI / Uvicorn / Starlette) ──
    "--collect-all", "fastapi",
    "--collect-all", "uvicorn",
    "--collect-all", "starlette",
    "--collect-all", "anyio",
    "--collect-all", "pdfplumber",
    "--collect-all", "pdfminer",
    "--collect-all", "lxml",
    "--collect-all", "python_multipart",
    # ── Llamada a Gemini: API REST directa con requests (formatter.py), sin
    # el SDK de Google. Como backend/ va como datos, requests y su cadena
    # (certificados HTTPS incluidos) hay que declararlos a mano: antes
    # entraban de rebote con google.generativeai ──────────────────────────
    "--collect-all", "requests",
    "--collect-all", "urllib3",
    "--collect-all", "certifi",
    "--collect-all", "charset_normalizer",
    "--collect-all", "idna",
    # API de Gemini: clave.dat cifrado (backend/credenciales.py).
    "--collect-all", "cryptography",
    # ── PyWebView y su backend para Windows (Edge Chromium) ─────────────
    "--collect-all", "webview",
    "--hidden-import", "webview.platforms.winforms",
    "--hidden-import", "clr",
    "--hidden-import", "System.Windows.Forms",
    # ── Hidden imports de FastAPI / Uvicorn ──────────────────────────────
    "--hidden-import", "uvicorn.protocols.http.auto",
    "--hidden-import", "uvicorn.protocols.http.h11_impl",
    "--hidden-import", "uvicorn.protocols.websockets.auto",
    "--hidden-import", "uvicorn.lifespan.on",
    "--hidden-import", "uvicorn.logging",
    "--hidden-import", "anyio._backends._asyncio",
    "--hidden-import", "anyio._backends._trio",
    "--hidden-import", "multipart",
    "--hidden-import", "email.mime.text",
    "--hidden-import", "email.mime.multipart",
    # ── database.py usa sqlite3; al vivir en backend/ (agregado como datos,
    # no como código analizado por PyInstaller) su import nunca se detecta
    # automáticamente y hay que declararlo a mano ──────────────────────────
    "--hidden-import", "sqlite3",
    # seguridad.py y extractor.py (backend/ va como datos: sus imports no se detectan)
    "--hidden-import", "hmac",
    "--hidden-import", "secrets",
    "--hidden-import", "bisect",
    # extractor_docx.py e imagenes.py (Word, imágenes de las preguntas)
    "--hidden-import", "zipfile",
    "--hidden-import", "dataclasses",
    # ── extractor.py renderiza páginas de PDF como imagen (PIL/Pillow vía
    # pypdfium2, para que Gemini pueda leer código en capturas de pantalla
    # y respuestas marcadas solo por color) — mismo problema que sqlite3:
    # al vivir en backend/ como datos, no se detecta solo ──────────────────
    "--collect-all", "PIL",
    "--hidden-import", "pypdfium2",
    # ── exportar_pdf.py (PDF imprimible del examen): reportlab y su detector
    # de codificaciones; backend/ va como datos, así que tampoco se detectan
    # solos los módulos estándar que solo usa el código de backend/ ─────────
    "--collect-all", "reportlab",
    # ── exportar_docx.py (examen en Word, 2.8): python-docx lleva su plantilla en blanco como dato ──
    "--collect-all", "docx",
    # Fórmulas dibujadas (backend/formulas.py): ziamath y latex2mathml leen fuentes y tablas propias.
    "--collect-all", "ziamath",
    "--collect-all", "ziafont",
    "--collect-all", "latex2mathml",
    "--collect-all", "chardet",
    "--hidden-import", "random",
    "--hidden-import", "unicodedata",
    "--hidden-import", "base64",
]

print("Construyendo Catedra.exe ...")
print("(Esto puede tardar 3-5 minutos)\n")

# Avisos de terceros («Acerca de»): con ESTE Python, que es el que se
# empaqueta, para que la lista coincida con lo que va dentro de la app.
subprocess.run([sys.executable, os.path.join(RAIZ, "packaging", "comun", "generar_avisos_terceros.py"),
                os.path.join(PREPARADO, "frontend", "legal", "avisos-terceros.txt")], cwd=HERE, check=True)

result = subprocess.run(cmd, cwd=HERE)

if result.returncode == 0:
    print("\n[OK] Build exitoso.")
    print("  El ejecutable esta en: dist\\Catedra\\")
else:
    print("\n[ERROR] Build fallido. Revisa los mensajes de arriba.")
    sys.exit(1)
