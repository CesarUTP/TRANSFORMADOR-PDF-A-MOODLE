"""
extractor_pptx.py — el texto de una presentación de PowerPoint (.pptx), para usarla como material de Cato (3.13).

Pedido del usuario (4-dic-2026): muchos docentes tienen sus clases en diapositivas. Se lee SOLO el texto: el de cada
diapositiva en el orden de la presentación (títulos, cuadros de texto, tablas y grupos) y las notas del orador, que
suelen traer la explicación de la clase. Las diapositivas ocultas no entran (no se presentan). Imágenes, gráficos y
SmartArt no se leen.

Sin dependencias nuevas: un .pptx es un ZIP con XML, como un .docx. Se limita el tamaño descomprimido (un ZIP armado
a propósito puede ocupar gigas al abrirse) y el XML se lee sin entidades externas ni red (mismas reglas que
extractor_docx).
"""

import io
import posixpath
import re
import zipfile
import zlib
from typing import Dict, List, Optional

from lxml import etree

MAX_DESCOMPRIMIDO = 120 * 1024 * 1024   # toda la presentación abierta (las imágenes no se leen)
MAX_XML = 20 * 1024 * 1024              # un solo XML (una diapositiva, sus notas…)
MAX_DIAPOSITIVAS = 1000

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # .ppt antiguo o .pptx con contraseña

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
_NOTAS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
_DANADO = ("La presentación está dañada o protegida con contraseña. Ábrela en PowerPoint, quita la protección y "
           "guárdala de nuevo como .pptx.")


class PptxInvalido(ValueError):
    """Un .pptx que no se puede leer; el mensaje va tal cual a la pantalla."""


def _leer(z: zipfile.ZipFile, nombre: str) -> Optional[bytes]:
    try:
        info = z.getinfo(nombre)
    except KeyError:
        return None
    if info.file_size > MAX_XML:
        raise PptxInvalido("La presentación es demasiado grande para procesarla.")
    return z.read(nombre)


def _xml(z: zipfile.ZipFile, nombre: str):
    datos = _leer(z, nombre)
    return None if datos is None else etree.fromstring(datos, _PARSER)


def _relaciones(z: zipfile.ZipFile, parte: str) -> Dict[str, tuple]:
    """{Id: (tipo, ruta dentro del ZIP)} de las relaciones de `parte` (p. ej. ppt/presentation.xml)."""
    carpeta, archivo = posixpath.split(parte)
    raiz = _xml(z, posixpath.join(carpeta, "_rels", archivo + ".rels"))
    if raiz is None:
        return {}
    rels = {}
    for e in raiz.iter("{%s}Relationship" % NS["rel"]):
        destino = e.get("Target", "")
        if e.get("TargetMode") == "External" or not destino:
            continue
        ruta = destino.lstrip("/") if destino.startswith("/") else posixpath.normpath(posixpath.join(carpeta, destino))
        rels[e.get("Id")] = (e.get("Type", ""), ruta)
    return rels


def _parrafos(raiz) -> List[str]:
    """Cada párrafo de texto (<a:p>) de la diapositiva, en orden; los saltos de línea (<a:br>) se respetan."""
    lineas = []
    for p in raiz.iter("{%s}p" % NS["a"]):
        partes = []
        for e in p.iter("{%s}t" % NS["a"], "{%s}br" % NS["a"]):
            partes.append("\n" if e.tag.endswith("}br") else (e.text or ""))
        texto = re.sub(r"[ \t ]+", " ", "".join(partes)).strip()
        if texto:
            lineas.append(texto)
    return lineas


def _texto_notas(raiz) -> List[str]:
    """El texto de las notas del orador: solo el marcador «body» (no el número de diapositiva ni la miniatura)."""
    lineas = []
    for sp in raiz.iter("{%s}sp" % NS["p"]):
        ph = sp.find(".//{%s}nvPr/{%s}ph" % (NS["p"], NS["p"]))
        if ph is not None and ph.get("type") == "body":
            lineas.extend(_parrafos(sp))
    return lineas


def leer_pptx(raw: bytes) -> str:
    """El texto de la presentación, diapositiva por diapositiva («Diapositiva N»), con sus notas al final de cada una.
    Cualquier archivo roto, cifrado o que no sea un .pptx sale como PptxInvalido con un mensaje claro."""
    if raw[:8] == _OLE:
        raise PptxInvalido("La presentación está protegida con contraseña o es un .ppt antiguo. "
                           "Quita la protección, o ábrela en PowerPoint y guárdala como .pptx.")
    try:
        return _leer_pptx(raw)
    except PptxInvalido:
        raise
    except (zipfile.BadZipFile, etree.XMLSyntaxError, EOFError, zlib.error, NotImplementedError) as exc:
        raise PptxInvalido(_DANADO) from exc
    except RuntimeError as exc:  # zipfile: «File … is encrypted, password required»
        if "encrypted" in str(exc).lower() or "password" in str(exc).lower():
            raise PptxInvalido(_DANADO) from exc
        raise


def _leer_pptx(raw: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise PptxInvalido("El archivo no es una presentación de PowerPoint (.pptx) válida.")
    if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
        raise PptxInvalido("La presentación es demasiado grande para procesarla.")
    presentacion = _xml(z, "ppt/presentation.xml")
    if presentacion is None:
        raise PptxInvalido("El archivo no es una presentación de PowerPoint (.pptx) válida.")

    rels = _relaciones(z, "ppt/presentation.xml")
    # El orden de la presentación es el de <p:sldIdLst>, no el de los nombres de archivo (slide10 < slide2).
    rutas = []
    for sld in presentacion.iter("{%s}sldId" % NS["p"]):
        rel = rels.get(sld.get("{%s}id" % NS["r"]))
        if rel and rel[1] not in rutas:
            rutas.append(rel[1])
    if len(rutas) > MAX_DIAPOSITIVAS:
        raise PptxInvalido(f"La presentación tiene más de {MAX_DIAPOSITIVAS} diapositivas.")

    bloques = []
    numero = 0
    for ruta in rutas:
        diapositiva = _xml(z, ruta)
        if diapositiva is None:
            continue
        numero += 1
        if diapositiva.get("show") in ("0", "false"):
            continue   # oculta: no se presenta
        lineas = _parrafos(diapositiva)
        for tipo, ruta_notas in _relaciones(z, ruta).values():
            if tipo == _NOTAS:
                notas = _xml(z, ruta_notas)
                texto_notas = _texto_notas(notas) if notas is not None else []
                if texto_notas:
                    lineas.append("Notas: " + " ".join(texto_notas))
                break
        if lineas:
            bloques.append(f"Diapositiva {numero}\n" + "\n".join(lineas))
    return "\n\n".join(bloques)
