"""
material_figuras.py — las imágenes y los diagramas del material de Cato (3.26).

Hasta la 3.25, de un material solo se leía el texto: un esquema, una infografía o un diagrama no llegaban a Cato, y de un
PDF a medias (unas páginas con texto y otras en imagen) las de imagen se perdían SIN aviso. Aquí se eligen, sin IA, las
imágenes que pueden ser contenido y se dejan listas (reducidas y codificadas) para mandarlas con el material cuando el
docente lo pida. Nada de esto usa la IA ni la clave: leer el archivo solo las separa.

Qué se separa:
  · PDF con texto: la página casi sin texto que trae una imagen o un dibujo, y la que trae una imagen grande (≥ 15 % de la
    hoja). Se dibuja la PÁGINA entera (así llega también el texto que la rodea). El membrete de la primera hoja y las
    viñetas no cuentan (mismas reglas de `extractor.imagenes_utiles`).
  · Word: las imágenes del documento (ya sin el membrete), sin las diminutas ni las repetidas.
  · PowerPoint: las imágenes insertadas (`extractor_pptx`), sin los logos ni lo que se repite en varias diapositivas.
Un PDF escaneado (sin texto) no pasa por aquí: ya se manda entero como imágenes.

Cada imagen se reduce (lado mayor 1 568 px) y se guarda en WebP con pérdida leve: una página de PDF a 200 ppp en WebP sin
pérdida pesa megas y de nada sirve para leer un diagrama.
"""

import base64
import hashlib
import io
import logging
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import pdfplumber
from PIL import Image

from extractor import _liberar, _render, imagenes_utiles
from ia_proveedor import ParteIA, parte_imagen_b64

logger = logging.getLogger(__name__)

MAX_FIGURAS = 20                  # por evaluación (entre todos los archivos)
LADO_MAXIMO = 1568                # px; más no mejora la lectura y sí el costo
CALIDAD_WEBP = 80
PPP_PAGINA = 130                  # una página carta a 130 ppp mide ~1100 × 1430 px
PALABRAS_DE_PAGINA_CON_IMAGEN = 25   # menos palabras que esto y con una imagen o un dibujo: la página «es» la imagen
FRACCION_IMAGEN_GRANDE = 0.15
TRAZOS_DE_UN_DIBUJO = 10          # líneas, curvas y rectángulos: lo que tiene un esquema hecho con vectores
MAX_PIXELES_IMAGEN = 12_000_000     # igual que extractor_docx: más píxeles que esto no se decodifica
LADO_MINIMO = 90                  # px; menos que esto es una viñeta


@dataclass(frozen=True)
class Figura:
    rotulo: str                   # «página 7», «diapositiva 3», «imagen 2 del documento»
    parte: ParteIA                # la imagen ya codificada

    @property
    def tamano(self) -> int:
        return len(self.parte.datos_b64 or "")


def codificar(img: Image.Image) -> ParteIA:
    """Una imagen reducida y en WebP (con fondo blanco donde era transparente)."""
    img.load()
    if img.mode in ("RGBA", "LA", "P"):
        base = img.convert("RGBA")
        fondo = Image.new("RGB", base.size, (255, 255, 255))
        fondo.paste(base, mask=base.getchannel("A"))
        img = fondo
    elif img.mode != "RGB":
        img = img.convert("RGB")
    else:
        img = img.copy()
    img.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    buf = io.BytesIO()
    img.save(buf, format="webp", quality=CALIDAD_WEBP, method=4)
    return parte_imagen_b64("image/webp", base64.b64encode(buf.getvalue()).decode())


def figuras_de_pdf(raw: bytes, textos: Sequence[str]) -> Tuple[List[Figura], int]:
    """Las páginas de un PDF CON texto que son (o traen) una imagen o un diagrama. `textos`: el de cada página.
    Devuelve (las que se guardan —hasta MAX_FIGURAS—, cuántas había)."""
    figuras: List[Figura] = []
    total = 0
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for n, page in enumerate(pdf.pages):
            try:
                palabras = len((textos[n] if n < len(textos) else "").split())
                utiles = imagenes_utiles(page, n)
                area = float(page.width) * float(page.height)
                grande = bool(area) and any(float(im["width"]) * float(im["height"]) >= FRACCION_IMAGEN_GRANDE * area for im in utiles)
                if palabras < PALABRAS_DE_PAGINA_CON_IMAGEN:     # (los trazos solo se cuentan donde hacen falta: es lo más lento)
                    candidata = bool(utiles) or (len(page.lines) + len(page.curves) + len(page.rects)) >= TRAZOS_DE_UN_DIBUJO
                else:
                    candidata = grande
                if not candidata:
                    continue
                total += 1
                if len(figuras) < MAX_FIGURAS:
                    figuras.append(Figura(f"página {n + 1}", codificar(_render(page, PPP_PAGINA))))
            except Exception as exc:  # noqa: BLE001 — una página rara no debe perder el material entero
                logger.warning("No se pudo revisar la página %d en busca de imágenes: %s", n + 1, exc)
            finally:
                _liberar(page)
    return figuras, total


def _firma(img: Image.Image) -> str:
    """Una huella barata para reconocer la misma imagen repetida."""
    return hashlib.sha1(img.convert("L").resize((16, 16)).tobytes()).hexdigest()


def figuras_de_docx(imagenes: Sequence) -> Tuple[List[Figura], int]:
    """Las imágenes de un Word (`DocxLeido.ubicaciones.imagenes`, que ya no trae el membrete)."""
    figuras: List[Figura] = []
    vistas = set()
    total = 0
    for ubicada in imagenes:
        try:
            img = ubicada.imagen
            if min(img.size) < LADO_MINIMO:
                continue
            firma = _firma(img)
            if firma in vistas:
                continue
            vistas.add(firma)
            total += 1
            if len(figuras) < MAX_FIGURAS:
                figuras.append(Figura(f"imagen {total} del documento", codificar(img)))
        except Exception as exc:  # noqa: BLE001
            logger.warning("No se pudo leer una imagen del Word: %s", exc)
    return figuras, total


def figuras_de_pptx(imagenes: Sequence[Tuple[str, bytes]], total_candidatas: int) -> Tuple[List[Figura], int]:
    """Las imágenes de una presentación (`PptxLeido.imagenes`: rótulo y archivo). Las que PIL no abre (EMF, WMF, SVG)
    cuentan como imágenes que no se pueden leer: salen en `total`, no entre las figuras."""
    figuras: List[Figura] = []
    for rotulo, datos in imagenes:
        if len(figuras) >= MAX_FIGURAS:
            break
        try:
            with Image.open(io.BytesIO(datos)) as img:
                if min(img.size) < LADO_MINIMO:
                    continue
                # Una imagen de decenas de millones de píxeles cabe en pocos KB (un solo color): decodificarla
                # entera ocuparía cientos de MB. Igual que en Word, esa no se lee.
                if img.width * img.height > MAX_PIXELES_IMAGEN:
                    continue
                figuras.append(Figura(rotulo, codificar(img)))
        except Exception as exc:  # noqa: BLE001
            logger.info("Una imagen de la presentación no se puede leer (%s): se salta.", type(exc).__name__)
    return figuras, max(total_candidatas, len(figuras))


def aviso_de_imagenes(formato: str, total: int, solo_imagen: int = 0) -> Optional[str]:
    """Lo que se le dice al docente de lo que NO se leyó (ver `leer_material`). None si no hay nada que decir."""
    if total <= 0:
        return None
    if formato == "pdf":
        return (f"{total} páginas son solo imagen o traen diagramas: no las leí." if total != 1
                else "1 página es solo imagen o trae un diagrama: no la leí.")
    if formato == "pptx" and solo_imagen:
        return (f"{solo_imagen} diapositivas son solo imagen: no las leí." if solo_imagen != 1
                else "1 diapositiva es solo imagen: no la leí.")
    return f"Tiene {total} imágenes que no leí." if total != 1 else "Tiene 1 imagen que no leí."
