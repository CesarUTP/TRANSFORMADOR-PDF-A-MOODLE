"""
preparar_imagenes.py — de las capturas en PNG a las imágenes de la landing: recorta a lo que explica el texto y guarda WebP.

    <venv con pillow>/bin/python "docs/landing page/herramientas/preparar_imagenes.py" <carpeta con los PNG> 3.34

En la carpeta van juntas las salidas de capturas_landing.py (sin opciones, --cato, --imagen, --telefono y --telefono-editor)
y las de scripts/capturas_manual_usuario.py con CAPTURAS_LIMPIAS (original_word, materias y corregir). Las que empiezan por
«tel-» se tomaron con la ventana en su ancho mínimo: son las que se ven en un teléfono. Cada imagen lleva su .json de origen.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

ORIGEN, VERSION = Path(sys.argv[1]), sys.argv[2]
IMG = Path(__file__).resolve().parents[1] / "img"

CATO = (228, 136, 2284, 1600)
TEL = (116, 0, 1000, 1240)                # sin la franja que la aplicación le guarda a Cato a la izquierda
RADIO_VENTANA = 58                       # --radius-xl (28 px) al doble de densidad
# imagen de la landing: (captura, recorte o None, ancho final)
IMAGENES = {
    "pantalla-cato-material": ("24-cato-material", CATO, 1600),
    "pantalla-cato-temas": ("25-cato-temas", CATO, 1600),
    "pantalla-cato-como": ("26-cato-como", CATO, 1600),
    "pantalla-cato-propuesta": ("27-cato-propuesta", CATO, 1600),
    "pantalla-original-word": ("07b-original-word", None, 1380),
    "pantalla-editor": ("editor-tabla", (150, 152, 1818, 1592), 1668),
    "pantalla-imagen": ("imagen", (150, 152, 1818, 1592), 1668),
    "pantalla-formula": ("formula", None, 1240),
    "pantalla-hoja": ("30-hoja-corregible", None, 900),
    "pantalla-telefono": ("32-corregir-telefono", None, 780),
    "pantalla-materias": ("13-mis-materias", (140, 120, 1780, 920), 1640),
    "papel-preguntas": ("papel-examen-1", None, 1000),
    "papel-hoja": ("papel-hoja-1", None, 1000),
    "papel-clave": ("papel-clave-1", None, 1000),
    "tel-cato-material": ("tel-24-cato-material", TEL, 1000),
    "tel-cato-temas": ("tel-25-cato-temas", TEL, 1000),
    "tel-cato-como": ("tel-26-cato-como", TEL, 1000),
    "tel-cato-propuesta": ("tel-27-cato-propuesta", TEL, 1000),
    "tel-original-word": ("tel-07b-original-word", None, 1000),
    "tel-editor": ("tel-editor-p6", (0, 130, 1000, 1300), 1000),
    "tel-imagen": ("tel-imagen", (0, 124, 1000, 1380), 1000),
    "tel-materias": ("tel-13-mis-materias", (116, 0, 1000, 1190), 1000),
}

hoy = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
for nombre, (captura, recorte, ancho) in IMAGENES.items():
    ruta = ORIGEN / f"{captura}.png"
    if not ruta.exists():
        print("  falta:", ruta.name)
        continue
    im = Image.open(ruta).convert("RGB")
    if captura.endswith(("original-word", "formula")):         # una ventana de la app: fuera de sus esquinas redondas, blanco
        dentro = Image.new("L", im.size, 0)
        ImageDraw.Draw(dentro).rounded_rectangle((4, 4, im.width - 5, im.height - 5), radius=RADIO_VENTANA, fill=255)
        im = Image.composite(im, Image.new("RGB", im.size, (255, 255, 255)), dentro)
    if recorte:
        im = im.crop(recorte)
    if im.width > ancho:
        im = im.resize((ancho, round(im.height * ancho / im.width)), Image.LANCZOS)
    destino = IMG / f"{nombre}.webp"
    im.save(destino, quality=84, method=6)
    destino.with_suffix(".webp.json").write_text(json.dumps({
        "prompt": f"ORIGIN (not generated): real screenshot or printed page of the Cátedra {VERSION} desktop app running the demonstration "
                  "server (scripts/servidor_demo_manual.py: invented data, fake API key, temp folder), taken with docs/landing "
                  "page/herramientas/capturas_landing.py or scripts/capturas_manual_usuario.py. Data shown is synthetic.",
        "createdAt": hoy}, ensure_ascii=False))
    print(f"  {nombre}.webp {im.width}x{im.height} {destino.stat().st_size // 1024} KB")
