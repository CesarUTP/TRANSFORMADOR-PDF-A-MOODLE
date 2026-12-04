"""
generar_og_landing.py — la imagen que se ve al compartir el enlace de la landing (1200 × 630) → docs/landing page/img/og.png

    backend/venv/bin/python "docs/landing page/herramientas/generar_og_landing.py"

Mismo método que scripts/generar_redes.py: HTML con las tipografías y el logo de la marca, fotografiado con Chrome headless.
"""

import base64
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent          # «landing page/»
RAIZ = CARPETA.parent.parent                              # la raíz del proyecto
sys.path.insert(0, str(RAIZ / "scripts"))
from generar_manual_identidad import buscar_chrome, css_fuentes, simbolos_svg  # noqa: E402

IMG = CARPETA / "img"
SALIDA = IMG / "og.png"

HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8"><style>/*FUENTES*/
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1200px;height:630px;overflow:hidden;background:#1e3a5f;font-family:'Hanken Grotesk',sans-serif;color:#fff}
.marca{position:absolute;left:72px;top:64px;display:flex;align-items:center;gap:16px;font:800 34px/1 'Outfit',sans-serif;letter-spacing:-.02em}
.marca svg{width:54px;height:54px;border-radius:12px}
h1{position:absolute;left:72px;top:180px;width:500px;font:800 52px/1.1 'Outfit',sans-serif;letter-spacing:-.02em}
.filete{position:absolute;left:72px;top:432px;width:96px;height:5px;background:#fbbf24}
p{position:absolute;left:72px;top:466px;width:480px;font:500 24px/1.45 'Hanken Grotesk',sans-serif;color:#e2ecf6}
.marco{position:absolute;left:620px;top:96px;width:640px;border:1px solid #4a6a92;border-radius:8px;overflow:hidden;background:#fff}
.marco img{display:block;width:100%}
</style></head><body><!--SIMBOLOS-->
<div class="marca"><svg viewBox="0 0 100 100"><use href="#logo-principal"/></svg>Cátedra</div>
<h1>Gestión de evaluaciones para docentes</h1>
<div class="filete"></div>
<p>Del documento a Moodle y al papel, con el docente al mando.</p>
<div class="marco"><img src="{{IMG}}" alt=""></div>
</body></html>"""


def main() -> None:
    figura = IMG / "pantalla-editor.webp"
    from PIL import Image
    import io
    im = Image.open(figura).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    datos = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    html = HTML.replace("/*FUENTES*/", css_fuentes()).replace("<!--SIMBOLOS-->", simbolos_svg()).replace("{{IMG}}", datos)
    with tempfile.TemporaryDirectory() as tmp:
        archivo = Path(tmp) / "og.html"
        archivo.write_text(html, encoding="utf-8")
        if SALIDA.exists():
            SALIDA.unlink()
        proceso = subprocess.Popen([
            buscar_chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
            "--window-size=1200,630", f"--user-data-dir={tmp}/perfil", "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=4000", f"--screenshot={SALIDA}", archivo.as_uri(),
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        previo, estables, inicio = -1, 0, time.time()
        while time.time() - inicio < 90 and proceso.poll() is None:
            time.sleep(0.5)
            tam = SALIDA.stat().st_size if SALIDA.exists() else 0
            estables = estables + 1 if tam > 5_000 and tam == previo else 0
            previo = tam
            if estables >= 3:
                break
        if proceso.poll() is None:
            proceso.terminate()
            try:
                proceso.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proceso.kill()
    if not SALIDA.exists():
        sys.exit("Chrome no generó la imagen.")
    with Image.open(SALIDA) as r:
        print(f"{SALIDA.relative_to(RAIZ)}  {r.size[0]}×{r.size[1]}  {SALIDA.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
