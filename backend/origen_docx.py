"""
origen_docx.py — Dónde está cada pregunta en el Word original, y cómo se ve.

«Revisión con el original» para un .docx. Un Word no tiene páginas fijas (depende
de la fuente y de la impresora), así que en vez del recorte de una página se
muestra el recorte del DOCUMENTO: los párrafos, tablas e imágenes de la pregunta,
con las marcas que el docente puso (color, resaltado, subrayado, negrita) para
comparar con la respuesta que propone Cátedra. Todo sale del propio archivo; sin IA.

    ubicar_preguntas(bloques_planos, preguntas) -> {num: [primer_bloque, último_bloque]}
    construir_vista(docx_leido) -> dict    (lo que originales.py guarda en memoria)

Igual que origen_pdf.py, este módulo nunca adivina: una pregunta cuyo enunciado no
se encuentra en el documento (la IA lo reescribió, está en una tabla, o llega en otro
orden) NO aparece en el resultado y la interfaz lo dice. Informativo: nunca cambia
una respuesta.

Es un módulo plano (sin paquetes): packaging/comun/preparar.py solo copia los
backend/*.py de primer nivel.
"""

import base64
import io
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image

from origen_pdf import _ETIQUETA, _norm, _norm_sin_numero, _palabras_pregunta, _texto_ancla

logger = logging.getLogger(__name__)

MAX_BLOQUES = 6000            # más que esto no se guarda una vista (un Word así no es una evaluación)
MAX_TEXTO_BLOQUE = 4000       # un párrafo más largo se corta en la vista (nunca en la conversión)
MAX_IMAGEN_PX = 900           # lado mayor de las imágenes de la vista
CALIDAD_JPEG = 72
MAX_BLOQUES_DE_PREGUNTA = 60  # una pregunta no abarca más que esto
_MIN_ANCLA = 8                # igual que en origen_pdf: un enunciado más corto no sirve de ancla
_ANCLA_LARGA = 60             # cuánto del comienzo del enunciado se cotejó
_MIN_BLOQUE_CORTO = 25        # un párrafo que es solo el comienzo del enunciado debe tener al menos esto
_LARGO_COMPARADO = 400        # de cada párrafo se compara solo el comienzo (un párrafo enorme no frena la ubicación)
_PERTENENCIA = 0.7            # fracción de palabras de un párrafo que son de la pregunta

_MARCA = re.compile(r"⟦(/?)([^⟧]{1,30})⟧")
# Los nombres de marca que escribe extractor_docx (colores, «resaltado», «subrayado», «negrita»).
_MARCAS_VALIDAS = {"rojo", "naranja", "amarillo", "verde", "celeste", "azul", "morado",
                   "resaltado", "subrayado", "negrita"}


# ── Ubicación ──────────────────────────────────────────────────────────────

def _coincide(bloque: str, ancla: str) -> bool:
    """¿Este párrafo (ya normalizado) es donde empieza el enunciado?"""
    if len(bloque) < _MIN_ANCLA:
        return False
    if bloque == ancla:
        return True
    corto = ancla[:_ANCLA_LARGA]
    if bloque.startswith(corto):
        return True       # el párrafo trae el enunciado y más (opciones en el mismo renglón)
    # El enunciado ocupa varios párrafos: este es el primero de ellos.
    return len(bloque) >= _MIN_BLOQUE_CORTO and ancla.startswith(bloque)


def _fin_de_pregunta(planos: Sequence[str], inicio: int, tope: int, vocabulario: set) -> int:
    """Último bloque de la pregunta cuando no hay una siguiente ubicada: sigue mientras
    los párrafos sean de la pregunta (casi todas sus palabras están en ella) o estén vacíos."""
    fin = inicio
    for j in range(inicio + 1, tope):
        texto = planos[j] or ""
        if not texto.strip():
            continue
        palabras = _norm_sin_numero(_ETIQUETA.sub("", texto)).split()
        if not palabras or sum(1 for p in palabras if p in vocabulario) / len(palabras) < _PERTENENCIA:
            break
        fin = j
    return fin


def ubicar_preguntas(planos: Sequence[str], preguntas: Sequence[Dict[str, Any]]) -> Dict[Any, List[int]]:
    """{num: [primer bloque, último bloque]} (índices en `planos`, ambos incluidos)
    de las preguntas que se encuentran en el documento, en el orden en que vienen."""
    if not planos or len(planos) > MAX_BLOQUES:
        return {}
    planos = [(t or "")[:_LARGO_COMPARADO] for t in planos]   # solo cuenta el comienzo de cada párrafo
    normas = [_norm(t) for t in planos]
    anclas: List[Optional[int]] = []
    puntero = 0
    for q in preguntas:
        ancla = _texto_ancla(q)
        hallada: Optional[int] = None
        if len(ancla) >= _MIN_ANCLA:
            for i in range(puntero, len(normas)):
                if _coincide(normas[i], ancla):
                    hallada = i
                    break
        anclas.append(hallada)
        if hallada is not None:
            puntero = hallada + 1
    resultado: Dict[Any, List[int]] = {}
    for k, q in enumerate(preguntas):
        inicio = anclas[k]
        if inicio is None:
            continue
        siguiente = anclas[k + 1] if k + 1 < len(preguntas) else None
        tope = min(len(planos), inicio + MAX_BLOQUES_DE_PREGUNTA)
        if siguiente is not None:
            fin = max(inicio, min(siguiente - 1, tope - 1))
        else:   # la que sigue no se ubicó (o es la última): se cuenta lo que es de ella
            fin = _fin_de_pregunta(planos, inicio, tope, _palabras_pregunta(q))
        while fin > inicio and not (planos[fin] or "").strip():
            fin -= 1
        resultado[q.get("num")] = [inicio, fin]
    return resultado


# ── La vista ───────────────────────────────────────────────────────────────

def _tramos(rico: str) -> List[List[Optional[str]]]:
    """«texto ⟦rojo⟧marcado⟦/rojo⟧» → [[texto, marca|None], …]."""
    salida: List[List[Optional[str]]] = []
    actual: Optional[str] = None
    pos = 0
    for m in _MARCA.finditer(rico):
        if m.start() > pos:
            salida.append([rico[pos:m.start()], actual])
        nombre = m.group(2).strip()
        if m.group(1):
            actual = None
        else:
            actual = nombre if nombre in _MARCAS_VALIDAS else None
        pos = m.end()
    if pos < len(rico):
        salida.append([rico[pos:], actual])
    return [t for t in salida if t[0]]


def _bloque(rico: str) -> List[List[Optional[str]]]:
    return _tramos(rico[:MAX_TEXTO_BLOQUE])


def _data_url(imagen: Image.Image) -> str:
    im = imagen.convert("RGB")
    if max(im.size) > MAX_IMAGEN_PX:
        f = MAX_IMAGEN_PX / max(im.size)
        im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)
    salida = io.BytesIO()
    im.save(salida, format="JPEG", quality=CALIDAD_JPEG)
    return "data:image/jpeg;base64," + base64.b64encode(salida.getvalue()).decode("ascii")


def construir_vista(docx: Any) -> Optional[Dict[str, Any]]:
    """Lo que el servidor guarda en memoria para dibujar el original:
    {"bloques": [{"p": tramos, "i": [n.º de imagen…]} | {"t": filas de tramos, "i": […]}], "imagenes": [data URL…]}.
    None si el documento es demasiado grande para guardarlo."""
    planos = list(getattr(docx, "bloques_planos", None) or [])
    ricos = list(getattr(docx, "bloques_ricos", None) or [])
    if not planos or len(planos) > MAX_BLOQUES or len(planos) != len(ricos):
        return None
    tablas = getattr(docx, "tablas_ricas", None) or {}
    por_bloque: Dict[int, List[int]] = {}
    urls: List[str] = []
    for im in getattr(getattr(docx, "ubicaciones", None), "imagenes", None) or []:
        try:
            urls.append(_data_url(im.imagen))
        except Exception:  # noqa: BLE001 — una imagen que no se puede dibujar no tumba la vista
            continue
        por_bloque.setdefault(int(im.inicio[0]), []).append(len(urls) - 1)
    bloques: List[Dict[str, Any]] = []
    for i, rico in enumerate(ricos):
        if i in tablas:
            b: Dict[str, Any] = {"t": [[_bloque(c) for c in fila] for fila in tablas[i]]}
        else:
            b = {"p": _bloque(rico)}
        if i in por_bloque:
            b["i"] = por_bloque[i]
        bloques.append(b)
    return {"bloques": bloques, "imagenes": urls}


def parsear_bloques(texto: Any) -> Optional[Tuple[int, int]]:
    """[desde, hasta] como entero ≥ 0 con desde ≤ hasta, o None."""
    if not isinstance(texto, (list, tuple)) or len(texto) != 2:
        return None
    a, b = texto
    if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < MAX_BLOQUES for v in (a, b)) or a > b:
        return None
    return a, b
