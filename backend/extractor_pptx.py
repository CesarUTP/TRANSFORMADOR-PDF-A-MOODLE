"""
extractor_pptx.py — el texto de una presentación de PowerPoint (.pptx), para usarla como material de Cato (3.13).

Pedido del usuario (4-dic-2026): muchos docentes tienen sus clases en diapositivas. Se lee SOLO el texto: el de cada
diapositiva en el orden de la presentación (títulos, cuadros de texto, tablas y grupos) y las notas del orador, que
suelen traer la explicación de la clase. Las diapositivas ocultas no entran (no se presentan).

3.26: también el texto de los diagramas SmartArt y los datos de los gráficos (título, series, categorías y valores), que
antes se perdían, y se reconocen las diapositivas que son solo imagen. Las imágenes insertadas se entregan aparte (sin
leerlas: eso lo hace `material_figuras` y solo si el docente lo pide), sin los logos ni lo que se repite en muchas.

Sin dependencias nuevas: un .pptx es un ZIP con XML, como un .docx. Se limita el tamaño descomprimido (un ZIP armado
a propósito puede ocupar gigas al abrirse) y el XML se lee sin entidades externas ni red (mismas reglas que
extractor_docx).
"""

import io
import posixpath
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from lxml import etree

MAX_DESCOMPRIMIDO = 120 * 1024 * 1024   # toda la presentación abierta (las imágenes no se leen)
MAX_XML = 20 * 1024 * 1024              # un solo XML (una diapositiva, sus notas…)
MAX_DIAPOSITIVAS = 1000
MAX_IMAGENES = 40                       # las que se entregan; el resto solo se cuenta
MIN_BYTES_IMAGEN = 6 * 1024             # menos que esto: viñeta o adorno
MAX_BYTES_IMAGEN = 20 * 1024 * 1024
MAX_VECES_IMAGEN = 2                    # una imagen en más diapositivas que esto es un logo o un fondo
MAX_PUNTOS_GRAFICO = 40
MAX_SERIES = 8

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # .ppt antiguo o .pptx con contraseña

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_NOTAS = _REL + "notesSlide"
_DIAGRAMA = _REL + "diagramData"
_GRAFICO = _REL + "chart"
_IMAGEN = _REL + "image"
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


@dataclass
class PptxLeido:
    texto: str
    solo_imagen: int = 0                                   # diapositivas visibles sin texto pero con imagen
    imagenes: List[Tuple[str, bytes]] = field(default_factory=list)   # (rótulo, archivo) de las que se entregan
    imagenes_total: int = 0                                # las que habría que leer (con las que pasan del tope)


def leer_pptx(raw: bytes) -> str:
    """El texto de la presentación (ver `leer_pptx_completo`)."""
    return leer_pptx_completo(raw, con_imagenes=False).texto


def _vals(elem, limite: int = MAX_PUNTOS_GRAFICO) -> List[str]:
    if elem is None:
        return []
    return [(v.text or "").strip() for v in elem.iter("{%s}v" % NS["c"])][:limite]


def _texto_grafico(raiz) -> List[str]:
    """Un gráfico de PowerPoint en palabras: su título y, por serie, cada categoría con su valor."""
    c = NS["c"]
    titulo = raiz.find("{%s}chart/{%s}title" % (c, c))
    nombre = " ".join(_parrafos(titulo)) if titulo is not None else ""
    lineas = [f"Gráfico «{nombre}»" if nombre else "Gráfico"]
    for ser in list(raiz.iter("{%s}ser" % c))[:MAX_SERIES]:
        etiqueta = " ".join(_vals(ser.find("{%s}tx" % c), 1))
        cats = _vals(ser.find("{%s}cat" % c))
        valores = _vals(ser.find("{%s}val" % c))
        if not valores:
            continue
        datos = "; ".join(f"{cats[i]} = {v}" if i < len(cats) and cats[i] else v for i, v in enumerate(valores))
        lineas.append(f"Serie «{etiqueta}»: {datos}" if etiqueta else f"Serie: {datos}")
    return lineas if len(lineas) > 1 or nombre else []


def leer_pptx_completo(raw: bytes, con_imagenes: bool = True) -> PptxLeido:
    """La presentación: su texto diapositiva por diapositiva («Diapositiva N»), con el de sus diagramas SmartArt, el de
    sus gráficos y sus notas al final de cada una, y —con `con_imagenes`— las imágenes insertadas.
    Cualquier archivo roto, cifrado o que no sea un .pptx sale como PptxInvalido con un mensaje claro."""
    if raw[:8] == _OLE:
        raise PptxInvalido("La presentación está protegida con contraseña o es un .ppt antiguo. "
                           "Quita la protección, o ábrela en PowerPoint y guárdala como .pptx.")
    try:
        return _leer_pptx(raw, con_imagenes)
    except PptxInvalido:
        raise
    except (zipfile.BadZipFile, etree.XMLSyntaxError, EOFError, zlib.error, NotImplementedError) as exc:
        raise PptxInvalido(_DANADO) from exc
    except RuntimeError as exc:  # zipfile: «File … is encrypted, password required»
        if "encrypted" in str(exc).lower() or "password" in str(exc).lower():
            raise PptxInvalido(_DANADO) from exc
        raise


def _leer_pptx(raw: bytes, con_imagenes: bool = True) -> PptxLeido:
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
    solo_imagen = 0
    por_imagen: Dict[str, List[int]] = {}        # ruta de la imagen → diapositivas donde sale
    for ruta in rutas:
        diapositiva = _xml(z, ruta)
        if diapositiva is None:
            continue
        numero += 1
        if diapositiva.get("show") in ("0", "false"):
            continue   # oculta: no se presenta
        lineas = _parrafos(diapositiva)
        propio = bool(lineas)
        relaciones = _relaciones(z, ruta)
        for tipo, ruta_rel in relaciones.values():
            if tipo == _DIAGRAMA:
                datos = _xml(z, ruta_rel)
                textos = _parrafos(datos) if datos is not None else []
                if textos:
                    lineas.append("Diagrama: " + " · ".join(textos))
                    propio = True
            elif tipo == _GRAFICO:
                datos = _xml(z, ruta_rel)
                graf = _texto_grafico(datos) if datos is not None else []
                if graf:
                    lineas.extend(graf)
                    propio = True
        imagenes_aqui = []
        for pic in diapositiva.iter("{%s}pic" % NS["p"]):
            blip = pic.find(".//{%s}blip" % NS["a"])
            rel = relaciones.get(blip.get("{%s}embed" % NS["r"])) if blip is not None else None
            if rel and rel[0] == _IMAGEN:
                imagenes_aqui.append(rel[1])
        if not propio and imagenes_aqui:
            solo_imagen += 1
        for ruta_imagen in dict.fromkeys(imagenes_aqui):
            por_imagen.setdefault(ruta_imagen, []).append(numero)
        for tipo, ruta_notas in relaciones.values():
            if tipo == _NOTAS:
                notas = _xml(z, ruta_notas)
                texto_notas = _texto_notas(notas) if notas is not None else []
                if texto_notas:
                    lineas.append("Notas: " + " ".join(texto_notas))
                break
        if lineas:
            bloques.append(f"Diapositiva {numero}\n" + "\n".join(lineas))
    leido = PptxLeido("\n\n".join(bloques), solo_imagen)
    # Las imágenes que pueden ser contenido: ni adornos (muy livianas), ni logos o fondos (repetidos en muchas diapositivas).
    candidatas = []
    for ruta_imagen, lugares in por_imagen.items():
        try:
            tam = z.getinfo(ruta_imagen).file_size
        except KeyError:
            continue
        if MIN_BYTES_IMAGEN <= tam <= MAX_BYTES_IMAGEN and len(lugares) <= MAX_VECES_IMAGEN:
            candidatas.append((lugares[0], ruta_imagen))
    candidatas.sort()
    leido.imagenes_total = len(candidatas)
    if con_imagenes:
        for lugar, ruta_imagen in candidatas[:MAX_IMAGENES]:
            leido.imagenes.append((f"diapositiva {lugar}", z.read(ruta_imagen)))
    return leido
