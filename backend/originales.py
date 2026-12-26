"""
originales.py — el PDF (o la vista del Word) que subió el docente, SOLO mientras la app está abierta.

«Revisión con el original» (2.0): el editor muestra, junto a cada pregunta, el
recorte de su página para comparar la respuesta que propone la app con la marca
del documento. Para dibujarlo bajo demanda el servidor conserva el PDF subido:

  - en MEMORIA, nunca en disco: no queda ningún archivo del examen fuera de la
    sesión, ni en data/ ni en carpetas temporales;
  - con tope (los dos últimos documentos y 120 MB en total);
  - se olvida al cerrar la app (es solo memoria) y al guardar otro documento
    más allá del tope (una conversión nueva desplaza a las más viejas);
  - NADA del examen original se guarda en el Historial: al reabrir una
    conversión desde el Historial no hay original que mostrar.

Con un Word (.docx) no hay páginas que dibujar: se guarda su VISTA (párrafos, tablas e
imágenes ya reducidas; ver origen_docx.py) y se sirve como datos, no como imagen.

Es un módulo plano (sin paquetes): packaging/comun/preparar.py solo copia los
backend/*.py de primer nivel.
"""

import io
import logging
import math
import re
import threading
import uuid
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

import pdfplumber
from PIL import Image, ImageDraw

import extractor

logger = logging.getLogger(__name__)

MAX_DOCUMENTOS = 2
MAX_BYTES_TOTAL = 120 * 1024 * 1024
ANCHO_MAX_PX = 2400
DPI_MAX = 300          # con más, un recorte angosto obligaría a dibujar la página entera a un tamaño enorme
ID_VALIDO = re.compile(r"^[0-9a-f]{32}$")

# Márgenes alrededor del recuadro de la pregunta, como fracción de la página.
_MARGEN_X = 0.04
_MARGEN_Y = 0.025
_COLOR_RESALTE = (14, 165, 233)
_VELO = 140            # opacidad (0–255) del velo blanco sobre lo que no es de la pregunta en la página completa

_cerrojo = threading.Lock()
# id → (tipo «pdf» | «docx», dato, peso en bytes): el PDF entero, o la vista del Word.
_docs: "OrderedDict[str, Tuple[str, Any, int]]" = OrderedDict()


class OriginalNoDisponible(LookupError):
    """El original ya no está (la app se reabrió, o lo desplazó otra conversión)."""


def _meter(tipo: str, dato: Any, peso: int) -> Optional[str]:
    ident = uuid.uuid4().hex
    with _cerrojo:
        _docs[ident] = (tipo, dato, peso)
        while len(_docs) > MAX_DOCUMENTOS or sum(v[2] for v in _docs.values()) > MAX_BYTES_TOTAL:
            _docs.popitem(last=False)
        if ident not in _docs:
            return None
    return ident


def guardar(raw: bytes) -> Optional[str]:
    """Guarda el PDF y devuelve su id, o None si no cabe en el tope."""
    if not raw or len(raw) > MAX_BYTES_TOTAL:
        return None
    return _meter("pdf", raw, len(raw))


def guardar_vista(vista: Optional[Dict[str, Any]]) -> Optional[str]:
    """Guarda la vista de un Word (origen_docx.construir_vista) y devuelve su id, o None."""
    if not vista or not vista.get("bloques"):
        return None
    peso = sum(len(u) for u in vista.get("imagenes") or []) + 300 * len(vista["bloques"])
    if peso > MAX_BYTES_TOTAL:
        return None
    return _meter("docx", vista, peso)


def _obtener(ident: str, tipo: str) -> Any:
    if not isinstance(ident, str) or not ID_VALIDO.match(ident):
        raise OriginalNoDisponible(ident)
    with _cerrojo:
        guardado = _docs.get(ident)
        if guardado is not None and guardado[0] == tipo:
            _docs.move_to_end(ident)
        else:
            guardado = None
    if guardado is None:
        raise OriginalNoDisponible(ident)
    return guardado[1]


def obtener(ident: str) -> bytes:
    return _obtener(ident, "pdf")


def olvidar_todo() -> None:
    with _cerrojo:
        _docs.clear()


def hay_originales() -> int:
    with _cerrojo:
        return len(_docs)


def parsear_recuadro(texto: Optional[str]) -> Optional[Tuple[float, float, float, float]]:
    """«x0,y0,x1,y1» (fracciones de la página, origen arriba a la izquierda) → tupla, o None si no vale."""
    if not texto:
        return None
    try:
        x0, y0, x1, y1 = (float(p) for p in texto.split(","))
    except (ValueError, TypeError):
        return None
    if not all(0.0 <= v <= 1.0 for v in (x0, y0, x1, y1)) or x1 - x0 < 0.005 or y1 - y0 < 0.005:
        return None
    return x0, y0, x1, y1


def _png(imagen: Image.Image) -> bytes:
    if imagen.width > ANCHO_MAX_PX:
        alto = max(1, round(imagen.height * ANCHO_MAX_PX / imagen.width))
        imagen = imagen.resize((ANCHO_MAX_PX, alto), Image.LANCZOS)
    salida = io.BytesIO()
    imagen.convert("RGB").save(salida, format="PNG", optimize=False)
    return salida.getvalue()


def _resaltar(imagen: Image.Image, caja_px: Tuple[int, int, int, int], atenuar: bool = False) -> Image.Image:
    """Dibuja el recuadro de la pregunta (relleno suave + borde) sobre la página. Con `atenuar`
    (la página completa) lo que no es de la pregunta se vela en blanco, como en la vista de un
    Word: la pregunta se distingue de un vistazo."""
    base = imagen.convert("RGBA")
    capa = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    if atenuar:
        d.rectangle((0, 0, base.width, base.height), fill=(255, 255, 255, _VELO))
        d.rectangle(caja_px, fill=(0, 0, 0, 0))   # ImageDraw reemplaza el píxel (no mezcla): dentro de la pregunta no hay velo
    d.rectangle(caja_px, fill=_COLOR_RESALTE + (36,))
    grosor = max(2, round(min(base.size) / 300))
    d.rectangle(caja_px, outline=_COLOR_RESALTE + (230,), width=grosor)
    return Image.alpha_composite(base, capa)


def renderizar(ident: str, pagina: int, recuadro: Optional[Tuple[float, float, float, float]] = None,
               vista: str = "recorte", zoom: float = 1.0, ancho: Optional[int] = None) -> bytes:
    """PNG de la página `pagina` (desde 1) del original.

    vista="recorte" con recuadro: solo la zona de la pregunta (con un margen), resaltada.
    vista="pagina" (o recorte sin recuadro): la página completa, con el recuadro
    resaltado si se conoce. Sin recuadro (dos columnas, escaneados, páginas
    giradas) siempre es la página completa. `ancho`: los píxeles que ocupará en la
    pantalla del docente; si hacen falta, se dibuja con más detalle (nunca con menos)."""
    raw = obtener(ident)
    zoom = min(3.0, max(1.0, float(zoom or 1.0)))
    recortar = vista != "pagina" and recuadro is not None
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if not 1 <= pagina <= len(pdf.pages):
            raise IndexError("página fuera del documento")
        page = pdf.pages[pagina - 1]
        try:
            dpi = int((120 if recortar else 85) * zoom)
            if ancho and page.width > 0:
                parte = min(1.0, recuadro[2] - recuadro[0] + 2 * _MARGEN_X) if recortar else 1.0
                dpi = max(dpi, min(DPI_MAX, math.ceil(ancho / (parte * float(page.width) / 72))))
            imagen = extractor._render(page, dpi=dpi)
        finally:
            extractor._liberar(page)
    ancho, alto = imagen.size
    if recuadro:
        x0, y0, x1, y1 = recuadro
        caja = (round(x0 * ancho), round(y0 * alto), round(x1 * ancho), round(y1 * alto))
        imagen = _resaltar(imagen, caja, atenuar=not recortar)
        if recortar:
            cx0, cy0 = max(0, round((x0 - _MARGEN_X) * ancho)), max(0, round((y0 - _MARGEN_Y) * alto))
            cx1, cy1 = min(ancho, round((x1 + _MARGEN_X) * ancho)), min(alto, round((y1 + _MARGEN_Y) * alto))
            imagen = imagen.crop((cx0, cy0, cx1, cy1))
    return _png(imagen)


def vista_docx(ident: str, desde: int, hasta: int, contexto: int = 0) -> Dict[str, Any]:
    """Los bloques del Word de `desde` a `hasta` (ambos incluidos), con `contexto`
    bloques de más a cada lado, y las imágenes que esos bloques usan. «dentro» dice
    qué bloques son los de la pregunta."""
    vista = _obtener(ident, "docx")
    bloques = vista["bloques"]
    if not (0 <= desde <= hasta < len(bloques)):
        raise IndexError("bloques fuera del documento")
    contexto = min(40, max(0, int(contexto or 0)))
    a, b = max(0, desde - contexto), min(len(bloques) - 1, hasta + contexto)
    usadas = sorted({n for blq in bloques[a:b + 1] for n in blq.get("i", ())})
    return {
        "desde": desde, "hasta": hasta, "primero": a, "ultimo": b, "total": len(bloques),
        "bloques": bloques[a:b + 1],
        "imagenes": {str(n): vista["imagenes"][n] for n in usadas if n < len(vista["imagenes"])},
    }
