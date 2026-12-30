"""
test_landing.py — la página institucional y la de descargas (docs/landing page/), sin red ni navegador.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_landing.py

1. descargar.html dice lo mismo que versiones.json (lo escribe herramientas/generar_descargas.py).
2. Cada enlace interno, imagen y ancla existe, y cada imagen declara su tamaño real (si no, la página salta al cargar).
3. Los espacios salen de la escala --e-* y las reglas de estilo que ya costaron un error se cumplen.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

from PIL import Image

PAGINA = Path(__file__).resolve().parents[1] / "docs" / "landing page"
fallas = 0


def comprobar(bien, texto, detalle=""):
    global fallas
    fallas += not bien
    print(f"  {'ok   ' if bien else 'FALLA'} {texto}{'' if bien else f' — {detalle}'}")


# ── 1. Descargas ─────────────────────────────────────────────────────────
spec = importlib.util.spec_from_file_location("generar_descargas", PAGINA / "herramientas" / "generar_descargas.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
versiones = json.loads((PAGINA / "versiones.json").read_text(encoding="utf-8"))
html = {n: (PAGINA / n).read_text(encoding="utf-8") for n in ("index.html", "descargar.html")}
comprobar(g.pagina(versiones, html["descargar.html"]) == html["descargar.html"], "descargar.html está al día con versiones.json", "corre generar_descargas.py")
orden = [tuple(map(int, v["version"].split("."))) for v in versiones]
comprobar(orden == sorted(set(orden), reverse=True), "las versiones van de la más nueva a la más antigua", orden)
comprobar(all(re.fullmatch(r"[0-9a-f]{64}", v[s]["sha256"]) and v[s]["bytes"] > 1e6 for v in versiones for s in ("mac", "win") if v[s]), "cada instalador lleva su huella y su tamaño")

# ── 2. Enlaces, anclas e imágenes ────────────────────────────────────────
ids = {n: set(re.findall(r'\bid="([^"]+)"', t)) for n, t in html.items()}
for nombre, texto in html.items():
    rotos = []
    for ref in re.findall(r'(?:href|src|srcset)="([^"]+)"', texto):
        if re.match(r"(https?|data|mailto):", ref):
            continue
        ruta, _, ancla = ref.partition("#")
        ruta = unquote(ruta.split("?")[0])
        destino = PAGINA / ruta if ruta not in ("", "./") else PAGINA / (nombre if not ruta else "index.html")
        if not destino.exists() or (ancla and destino.name in ids and ancla not in ids[destino.name]):
            rotos.append(ref)
    comprobar(not rotos, f"{nombre}: enlaces internos", rotos)
    malas = [(a, b, c) for a, b, c in re.findall(r'(?:src|srcset)="(img/[^"]+\.webp)"[^>]*?width="(\d+)" height="(\d+)"', texto) if Image.open(PAGINA / a).size != (int(b), int(c))]
    comprobar(not malas, f"{nombre}: las imágenes declaran su tamaño real", malas)
    sin = [i for i in re.findall(r"<img [^>]*>", texto) if "alt=" not in i]
    comprobar(not sin, f"{nombre}: toda imagen lleva alt", sin)
usadas = " ".join(html.values())
sobran = [p.name for p in (PAGINA / "img").glob("*.webp") if p.name not in usadas]
comprobar(not sobran, "no hay capturas sin usar", sobran)

# ── 3. Estilos ───────────────────────────────────────────────────────────
css = re.sub(r"/\*.*?\*/", "", (PAGINA / "estilos.css").read_text(encoding="utf-8"), flags=re.S)
sueltos = []
for prop, valor in re.findall(r"(?<![\w-])(gap|(?:margin|padding)(?:-\w+)?):\s*([^;}]+)", css):
    resto = re.sub(r"calc\(-1 \* var\(--margen\)\)|var\(--(?:e-\d+|margen|columnas|seccion)\)|\bauto\b|\b0\b|\b1px\b|-1px", "", valor)
    if resto.strip():
        sueltos.append(f"{prop}: {valor}")
comprobar(not sueltos, "gap, margin y padding salen de la escala --e-*", sueltos)
comprobar(all("color:" not in b.replace("background-color", "") for b in re.findall(r"::selection\s*\{([^}]*)\}", css)), "::selection no cambia el color de la letra")
comprobar("gradient(" not in css and "box-shadow" not in css, "sin degradados ni sombras (manual de identidad)")

print("TODO OK" if not fallas else f"{fallas} fallas")
sys.exit(bool(fallas))
