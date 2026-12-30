"""
medidas_imagen.py — con qué tamaño y en qué sitio se ve una imagen en Moodle (3.34).

Medido en Moodle 4.5: una pregunta tiene 623 px de ancho útil en cualquier computadora. Moodle ajusta el ancho de una
imagen (clase «img-fluid»), pero no su alto: una vertical de 600 × 1000 ocupaba más que la pantalla de una laptop. Cada
tamaño es una caja en la que la imagen cabe entera; nunca se agranda, porque saldría borrosa.

La misma cuenta está en frontend/js/editor/imagen-logica.js; las dos leen tests/casos_imagenes.json.
"""

import base64
import binascii
import io
import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

from PIL import Image

ANCHO_MOODLE = 623                       # px útiles de una pregunta en una computadora
CAJAS = {"pequena": (300, 225), "mediana": (450, 338), "": (600, 450)}   # "" = Grande, lo predeterminado
COMPLETA = "completa"                    # sin límite de alto: para una imagen con letra pequeña
TAMANOS = ("pequena", "mediana", COMPLETA)
POSICIONES = {"centro": "center", "derecha": "right"}                    # lo demás, a la izquierda


def ancho_en_moodle(ancho: int, alto: int, tam: Any = "") -> int:
    """Los píxeles de ancho con que se muestra una imagen de `ancho` × `alto`: la mayor medida que cabe en su caja."""
    if tam == COMPLETA:
        return ancho
    caja_ancho, caja_alto = CAJAS.get(tam if isinstance(tam, str) else "", CAJAS[""])
    return max(1, min(ancho, caja_ancho, (2 * caja_alto * ancho + alto) // (2 * alto)))


def medidas(b64: Any) -> Optional[Tuple[int, int]]:
    """(ancho, alto) de una imagen en base64, o None si no se puede leer."""
    try:
        with Image.open(io.BytesIO(base64.b64decode(b64))) as im:
            return im.size if im.width > 0 and im.height > 0 else None
    except (TypeError, ValueError, OSError, binascii.Error, Image.DecompressionBombError):
        return None


def atributos(b64: Any, tam: Any, alin: Any) -> Tuple[str, str]:
    """(atributos del <img>, atributos de su <p>), con un espacio delante; vacíos si la imagen sale tal cual."""
    ancho = ""
    m = medidas(b64)
    if m:
        px = ancho_en_moodle(*m, tam)
        # «Completa» se escribe con su propio ancho: se ve igual y, al reabrir el XML, se sabe que se eligió.
        if px < m[0] or (tam == COMPLETA and ancho_en_moodle(*m) < m[0]):
            ancho = f' width="{px}"'
    donde = POSICIONES.get(alin) if isinstance(alin, str) else None
    return ancho, f' style="text-align: {donde};"' if donde else ""


def tamano_de(ancho: int, alto: int, puesto: Optional[float]) -> str:
    """El tamaño que corresponde a un ancho escrito en un XML (el nuestro, o el que alguien puso en Moodle): el más
    parecido. Sin ancho, el predeterminado."""
    if not puesto or puesto <= 0:
        return ""
    candidatos = [("", ancho_en_moodle(ancho, alto)), (COMPLETA, ancho)] + [
        (t, ancho_en_moodle(ancho, alto, t)) for t in ("mediana", "pequena")]
    return min(candidatos, key=lambda c: abs(c[1] - puesto))[0]    # si empatan, el primero: el predeterminado


_MEDIDA = re.compile(r"(\d{1,5}(?:\.\d{1,4})?)\s{0,3}(px|%)?")
_SIN_CIERRE = frozenset("area base br col embed hr img input link meta source track wbr".split())


def _estilo(attrs: Dict[str, Optional[str]]) -> Dict[str, str]:
    pares = (p.partition(":") for p in (attrs.get("style") or "")[:2000].split(";"))
    return {k.strip().lower(): v.replace("!important", "").strip().lower() for k, _, v in pares if v}


def _px(valor: str) -> Optional[float]:
    m = _MEDIDA.fullmatch(valor.strip().lower())
    if not m:
        return None
    n = float(m.group(1))
    return n * ANCHO_MOODLE / 100 if m.group(2) == "%" else n


class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.abiertas: List[Tuple[str, str]] = []             # (etiqueta, alineación que hereda lo de dentro)
        self.vistas: Dict[str, Tuple[Optional[float], str]] = {}
        self.primeras: set = set()                            # las que salen antes de que empiece el texto
        self.con_texto = False

    def handle_data(self, data: str) -> None:
        self.con_texto = self.con_texto or bool(data.strip())

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = dict(attrs)
        est = _estilo(a)
        clases = set((a.get("class") or "").split())
        heredada = self.abiertas[-1][1] if self.abiertas else ""
        propia = est.get("text-align") or (a.get("align") or "").strip().lower() or next(
            (d for c, d in (("text-center", "center"), ("text-right", "right"), ("text-left", "left")) if c in clases), heredada)
        if tag not in _SIN_CIERRE:
            if len(self.abiertas) < 500:
                self.abiertas.append((tag, propia))
            return
        if tag != "img":
            return
        nombre = re.search(r"@@PLUGINFILE@@/([^?#]+)", a.get("src") or "")
        if not nombre:
            return
        donde = heredada
        izquierda, derecha = est.get("margin-left"), est.get("margin-right")
        partes = (est.get("margin") or "").split()
        if len(partes) > 1:
            derecha, izquierda = derecha or partes[1], izquierda or partes[-1 if len(partes) == 4 else 1]
        elif partes:
            derecha, izquierda = derecha or partes[0], izquierda or partes[0]
        if "right" in (est.get("float"), (a.get("align") or "").lower()) or clases & {"float-right", "float-end"}:
            donde = "right"
        elif "mx-auto" in clases or (izquierda == derecha == "auto"):
            donde = "center"
        puesto = _px(est.get("width") or "") or _px(a.get("width") or "")
        archivo = unquote(nombre.group(1))
        if archivo not in self.vistas and not self.con_texto:
            self.primeras.add(archivo)
        self.vistas.setdefault(archivo, (puesto, donde))

    def handle_endtag(self, tag: str) -> None:
        for k in range(len(self.abiertas) - 1, max(-1, len(self.abiertas) - 30), -1):
            if self.abiertas[k][0] == tag:
                del self.abiertas[k:]
                return


def leer_html(texto: str) -> Dict[str, Tuple[Optional[float], str, bool]]:
    """{nombre del archivo: (ancho en px o None, alineación CSS, si va antes del texto)} de cada imagen de un enunciado
    de Moodle. Si no hay texto, ninguna va antes de nada."""
    lector = _Lector()
    try:
        lector.feed(texto)
        lector.close()
    except (AssertionError, ValueError):                       # HTML imposible: salen como estén
        pass
    return {n: (*v, lector.con_texto and n in lector.primeras) for n, v in lector.vistas.items()}


def recuperar(ancho: int, alto: int, visto: Optional[Tuple[Optional[float], str, bool]]) -> Dict[str, str]:
    """Lo que se guarda en la imagen: `tam`, `alin` y `lugar`, solo si no son los predeterminados."""
    puesto, donde, antes = visto or (None, "", False)
    tam = tamano_de(ancho, alto, puesto)
    alin = {"center": "centro", "right": "derecha"}.get(donde, "")
    return {**({"tam": tam} if tam else {}), **({"alin": alin} if alin else {}), **({"lugar": "antes"} if antes else {})}
