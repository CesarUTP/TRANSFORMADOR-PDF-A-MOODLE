"""
extractor_docx.py — lee un examen en Word (.docx) y lo deja en la MISMA forma
que el lector de PDF (extractor.py), así que el resto del flujo no cambia:

  - texto enriquecido: marcas ⟦rojo⟧…⟦/rojo⟧, ⟦resaltado⟧, ⟦subrayado⟧ y
    ⟦negrita⟧ (las mismas que produce _enriched_page_text) y las tablas como
    bloque [Tabla] | celda | … [/Tabla];
  - texto plano (sin marcas) para la pre-validación y los estimadores;
  - las filas de cada tabla, para resolver cuadros con X en código;
  - las imágenes, cada una con el texto que la precede (para asignarla a su
    pregunta; ver imagenes.py);
  - las ecuaciones de Word (OMML) convertidas a LaTeX entre \\( y \\).

En Word las marcas son datos del documento (el color de un tramo es un
atributo, no un trazo que interpretar), así que se leen con más certeza que
en un PDF. La numeración automática ("1.", "a)") no está en el texto: se
reconstruye desde numbering.xml.

Un .docx es un ZIP con XML dentro: se limita el tamaño descomprimido (un ZIP
armado a propósito puede ocupar gigas al abrirse) y el XML se lee sin
entidades externas ni red.
"""

import io
import logging
import posixpath
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from lxml import etree
from PIL import Image

from extractor import PRIMERA_PREGUNTA, _INICIO_DE_CONTENIDO, _color_name, _is_marker_fill, _render_table, escribir_exponente
from imagenes import ImagenUbicada, Linea, Ubicaciones, cargar_reducida
from patrones import simbolo_de_fuente

logger = logging.getLogger(__name__)

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "v": "urn:schemas-microsoft-com:vml",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}
W = "{%s}" % NS["w"]
M = "{%s}" % NS["m"]
R_ID = "{%s}id" % NS["r"]
R_EMBED = "{%s}embed" % NS["r"]
_NS_GRAFICOS = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
                "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram"}

MAX_DESCOMPRIMIDO = 80 * 1024 * 1024   # todo el .docx abierto
MAX_XML = 30 * 1024 * 1024             # un solo XML (document.xml, estilos…)
MAX_IMAGENES = 30
MAX_COLUMNAS_TABLA = 63  # el máximo de columnas de una tabla en Word
MAX_PIXELES_IMAGEN = 12_000_000  # ver el comentario en imagen()
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)



class DocxInvalido(ValueError):
    pass


@dataclass
class DocxLeido:
    texto_plano: str
    texto_enriquecido: str
    tablas: List[List[List[str]]] = field(default_factory=list)
    # Líneas e imágenes con su n.º de párrafo, para asignar cada imagen a
    # su pregunta después de la IA (ver imagenes.py).
    ubicaciones: Ubicaciones = field(default_factory=Ubicaciones)
    # Para «Revisión con el original»: un bloque por párrafo o tabla, en el orden del
    # documento (los vacíos también: el índice es el mismo de `ubicaciones`). Con las
    # marcas escritas como ⟦rojo⟧…⟦/rojo⟧; de una tabla, sus celdas por filas.
    bloques_ricos: List[str] = field(default_factory=list)
    bloques_planos: List[str] = field(default_factory=list)
    tablas_ricas: Dict[int, List[List[str]]] = field(default_factory=dict)
    # Lo que se ve en Word y no se pudo abrir: imágenes EMF o WMF (ecuaciones antiguas), gráficos y diagramas de Word.
    imagenes_sin_leer: int = 0


# ── Formato de texto: estilos y marcas ─────────────────────────────────────

def _val(el, attr="val") -> Optional[str]:
    return None if el is None else el.get(W + attr)


def _encendido(el) -> bool:
    """<w:b/> o <w:b w:val="true"/> enciende; w:val="0"/"false" apaga."""
    return el is not None and (_val(el) or "true").lower() not in ("0", "false", "off", "none")


# Los colores de acento de la paleta estándar de Office, para un color que solo dice «tema».
_TEMA_OFFICE = {"accent1": "4472C4", "accent2": "ED7D31", "accent4": "FFC000", "accent5": "5B9BD5", "accent6": "70AD47"}


def _fondo_con_tono(sd) -> bool:
    """¿El <w:shd> de un párrafo o una celda tiene un relleno con TONO (una marca) y no gris, blanco o automático?"""
    if sd is None:
        return False
    rgb = _hex_a_rgb(_val(sd, "fill") or "auto")
    return bool(rgb and _is_marker_fill(rgb))


def _props(rpr) -> Dict[str, object]:
    """Propiedades de marca de un <w:rPr> (solo las que aparecen)."""
    out: Dict[str, object] = {}
    if rpr is None:
        return out
    c = rpr.find("w:color", NS)
    if c is not None and _val(c):
        out["color"] = _val(c)
        # Un color solo «de tema» (sin su valor: «auto» + themeColor): el de la paleta estándar de Office.
        if _val(c).lower() == "auto" and _val(c, "themeColor") in _TEMA_OFFICE:
            out["color"] = _TEMA_OFFICE[_val(c, "themeColor")]
    h = rpr.find("w:highlight", NS)
    if h is not None:
        out["resaltado"] = (_val(h) or "none").lower() != "none"
    shd = rpr.find("w:shd", NS)
    if shd is not None:
        # Mismo criterio que el resaltado en PDF (extractor._is_marker_fill):
        # solo un relleno con TONO (amarillo, verde, celeste…) es una marca.
        # El gris de un estilo de código o de un encabezado no lo es.
        rgb = _hex_a_rgb(_val(shd, "fill") or "auto")
        out["sombreado"] = bool(rgb and _is_marker_fill(rgb))
    u = rpr.find("w:u", NS)
    if u is not None:
        out["subrayado"] = (_val(u) or "single").lower() != "none"
    b = rpr.find("w:b", NS)
    if b is not None:
        out["negrita"] = _encendido(b)
    i = rpr.find("w:i", NS)
    if i is not None:
        out["cursiva"] = _encendido(i)
    va = rpr.find("w:vertAlign", NS)
    if va is not None:                      # superíndice o subíndice («10⁶», «H₂O»)
        out["posicion"] = _val(va) or "baseline"
    return out


def _estilos(z: zipfile.ZipFile) -> Dict[str, Dict[str, object]]:
    """styleId → propiedades de marca, resolviendo la herencia (basedOn)."""
    parte = parte_auxiliar(z, "styles")
    if parte is None:
        return {}
    raiz = etree.fromstring(_leer(z, parte), _PARSER)
    crudos: Dict[str, Tuple[Optional[str], Dict[str, object]]] = {}
    for st in raiz.findall("w:style", NS):
        sid = _val(st, "styleId")
        if sid:
            crudos[sid] = (_val(st.find("w:basedOn", NS)), _props(st.find("w:rPr", NS)))
    resueltos: Dict[str, Dict[str, object]] = {}

    def resolver(sid: str) -> Dict[str, object]:
        if sid in resueltos:
            return resueltos[sid]
        # Iterativo, no recursivo: un documento real con miles de estilos
        # encadenados (cada uno "basedOn" el anterior) superaba el límite
        # de recursión de Python con la versión recursiva anterior, y
        # "maximum recursion depth exceeded" tumbaba la extracción entera.
        # Primero se sube la cadena hasta la raíz (o hasta un estilo ya
        # resuelto, o hasta detectar un ciclo), y después se combina de
        # arriba hacia abajo.
        cadena: List[str] = []
        visto = set()
        actual: Optional[str] = sid
        heredado: Dict[str, object] = {}
        while actual and actual not in visto:
            if actual in resueltos:
                heredado = resueltos[actual]
                break
            if actual not in crudos:
                break
            visto.add(actual)
            cadena.append(actual)
            actual = crudos[actual][0]
        for nodo in reversed(cadena):
            heredado = {**heredado, **crudos[nodo][1]}
            resueltos[nodo] = heredado
        return resueltos.get(sid, {})

    for sid in crudos:
        resolver(sid)
    return resueltos


def _hex_a_rgb(hexa: str):
    hexa = hexa.strip().lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", hexa):
        return None
    return tuple(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _marca(props: Dict[str, object]) -> Optional[str]:
    """Una sola marca por tramo, con la misma prioridad que en PDF:
    color > resaltado > subrayado > negrita."""
    rgb = _hex_a_rgb(str(props.get("color") or ""))
    if rgb and max(abs(rgb[0] - rgb[1]), abs(rgb[1] - rgb[2]), abs(rgb[0] - rgb[2])) > 0.15:
        return _color_name(rgb)
    if props.get("resaltado") or props.get("sombreado"):
        return "resaltado"
    if props.get("subrayado"):
        return "subrayado"
    if props.get("negrita"):
        return "negrita"
    if props.get("cursiva"):
        return "cursiva"          # la más débil: solo cuenta si el documento no usa otra (ver mark_resolver)
    return None


# ── Ecuaciones (OMML → LaTeX) ──────────────────────────────────────────────

_SIMBOLOS = {
    "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ", "δ": r"\delta ", "ε": r"\varepsilon ",
    "θ": r"\theta ", "λ": r"\lambda ", "μ": r"\mu ", "π": r"\pi ", "ρ": r"\rho ", "σ": r"\sigma ",
    "τ": r"\tau ", "φ": r"\varphi ", "ω": r"\omega ", "Δ": r"\Delta ", "Σ": r"\Sigma ", "Ω": r"\Omega ",
    "≤": r"\le ", "≥": r"\ge ", "≠": r"\ne ", "±": r"\pm ", "×": r"\times ", "÷": r"\div ", "·": r"\cdot ",
    "∞": r"\infty ", "→": r"\to ", "≈": r"\approx ", "∈": r"\in ", "∉": r"\notin ", "∪": r"\cup ",
    "∩": r"\cap ", "⊂": r"\subset ", "∀": r"\forall ", "∃": r"\exists ", "∂": r"\partial ", "∇": r"\nabla ",
    "−": "-", "√": r"\surd ",
}
_NARY = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∬": r"\iint", "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap"}
_ACENTOS = {"̂": r"\hat", "̄": r"\bar", "̃": r"\tilde", "⃗": r"\vec", "̇": r"\dot", "̈": r"\ddot"}
_FUNCIONES = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim", "max", "min", "arcsin", "arccos", "arctan"}


def _texto_latex(t: str) -> str:
    return "".join(_SIMBOLOS.get(ch, "\\" + ch if ch in "{}%#&$_" else ch) for ch in t)


# w:sym: un carácter de una fuente de símbolos. En Word las casillas y
# palomitas de una respuesta marcada suelen ser Wingdings (F0FC = ✓); el
# código llega como 0xF0xx (área privada) y no dice nada sin su tabla.
def _simbolo(fuente: str, codigo: str) -> str:
    try:
        n = int(codigo, 16)
    except (TypeError, ValueError):
        return ""
    visto = simbolo_de_fuente(fuente, n)
    if visto is not None:
        return visto
    # Otra fuente: un carácter Unicode normal se conserva; un código del área
    # privada de una fuente de símbolos (viñetas, flechas) no se puede leer.
    return chr(n) if 0x20 <= n < 0xF000 else ""


# Lo que Word guarda dentro de las palabras y no se ve: con ellos «fo\u00adtosíntesis» no es «fotosíntesis».
_INVISIBLES = dict.fromkeys(map(ord, "\u00ad\u200b\u200e\u200f\u2060\ufeff"))


def _texto_de_run(texto: str, rpr) -> str:
    """El texto de un <w:t>: sin caracteres invisibles y, si va en una fuente de símbolos, con lo que se ve («þ» → ☑)."""
    texto = texto.translate(_INVISIBLES)
    fuentes = rpr.find("w:rFonts", NS) if rpr is not None else None
    if fuentes is None or not texto.strip():
        return texto
    fuente = _val(fuentes, "ascii") or _val(fuentes, "hAnsi") or ""
    if simbolo_de_fuente(fuente, 0) is None:
        return texto
    return "".join(ch if ch.isspace() else simbolo_de_fuente(fuente, ord(ch)) if ord(ch) < 0x100 or 0xF000 <= ord(ch) < 0xF100
                   else ch for ch in texto)


def _casilla_de_formulario(campo) -> str:
    """La casilla de verificación de los formularios antiguos (<w:ffData><w:checkBox>): ☒ o ☐."""
    caja = campo.find("w:ffData/w:checkBox", NS)
    if caja is None:
        return ""
    puesta = caja.find("w:checked", NS)
    return "☒" if _encendido(puesta if puesta is not None else caja.find("w:default", NS)) else "☐"


def _hijo(el, nombre):
    return el.find(f"m:{nombre}", NS)


def _omml(el) -> str:
    """Convierte un nodo OMML a LaTeX (las construcciones de uso común en
    exámenes; lo desconocido se recorre y queda como texto)."""
    if el is None:
        return ""
    tag = etree.QName(el).localname
    sub = lambda n: _omml(_hijo(el, n))  # noqa: E731
    if tag == "r":
        return "".join(_texto_latex(t.text or "") for t in el.findall("m:t", NS))
    if tag == "f":
        return r"\frac{%s}{%s}" % (sub("num"), sub("den"))
    if tag == "sSup":
        return "{%s}^{%s}" % (sub("e"), sub("sup"))
    if tag == "sSub":
        return "{%s}_{%s}" % (sub("e"), sub("sub"))
    if tag == "sSubSup":
        return "{%s}_{%s}^{%s}" % (sub("e"), sub("sub"), sub("sup"))
    if tag == "rad":
        grado = sub("deg")
        return (r"\sqrt[%s]{%s}" % (grado, sub("e"))) if grado.strip() else r"\sqrt{%s}" % sub("e")
    if tag == "nary":
        chr_el = el.find("m:naryPr/m:chr", NS)
        op = _NARY.get(chr_el.get(M + "val") if chr_el is not None else "∫", r"\int")
        lim = ("_{%s}" % sub("sub") if sub("sub") else "") + ("^{%s}" % sub("sup") if sub("sup") else "")
        return "%s%s{%s}" % (op, lim, sub("e"))
    if tag == "d":
        pr = el.find("m:dPr", NS)
        beg = pr.find("m:begChr", NS) if pr is not None else None
        end = pr.find("m:endChr", NS) if pr is not None else None
        a = beg.get(M + "val") if beg is not None else "("
        b = end.get(M + "val") if end is not None else ")"
        a = {"{": r"\{", "": "."}.get(a, a)
        b = {"}": r"\}", "": "."}.get(b, b)
        return r"\left%s %s \right%s" % (a, ", ".join(_omml(e) for e in el.findall("m:e", NS)), b)
    if tag == "func":
        nombre = sub("fName").strip()
        nombre = "\\" + nombre if nombre in _FUNCIONES else r"\operatorname{%s}" % nombre
        return r"%s{%s}" % (nombre, sub("e"))
    if tag == "acc":
        chr_el = el.find("m:accPr/m:chr", NS)
        return r"%s{%s}" % (_ACENTOS.get(chr_el.get(M + "val") if chr_el is not None else "̂", r"\hat"), sub("e"))
    if tag == "bar":
        return r"\overline{%s}" % sub("e")
    if tag in ("limLow", "limUpp"):
        return "{%s}%s{%s}" % (sub("e"), "_" if tag == "limLow" else "^", sub("lim"))
    if tag == "m":
        filas = [" & ".join(_omml(e) for e in mr.findall("m:e", NS)) for mr in el.findall("m:mr", NS)]
        return r"\begin{matrix} %s \end{matrix}" % r" \\ ".join(filas)
    if tag == "eqArr":
        return r"\begin{aligned} %s \end{aligned}" % r" \\ ".join(_omml(e) for e in el.findall("m:e", NS))
    if tag.endswith("Pr") or tag in ("ctrlPr",):
        return ""
    return "".join(_omml(h) for h in el)


def _ecuacion(el) -> str:
    latex = " ".join(_omml(el).split())
    return f"\\({latex}\\)" if latex else ""


# ── Lectura del documento ──────────────────────────────────────────────────

def _entero_ooxml(el) -> int:
    """El w:val numérico de un elemento (gridSpan, gridBefore), acotado a
    las columnas que Word permite; lo ausente o ilegible es 0."""
    v = _val(el)
    return min(int(v), MAX_COLUMNAS_TABLA) if v and v.isdigit() else 0


def _leer(z: zipfile.ZipFile, nombre: str) -> bytes:
    info = z.getinfo(nombre)
    if info.file_size > MAX_XML:
        raise DocxInvalido("El documento de Word es demasiado grande para procesarlo.")
    datos = z.read(nombre)
    if _STRICT in datos:                 # «Documento Open XML estricto»: lo mismo con otros nombres de espacio
        for estricto, normal in _ESTRICTOS:
            datos = datos.replace(estricto, normal)
    return datos


_STRICT = b"http://purl.oclc.org/ooxml/"
_ESTRICTOS = [(_STRICT + a, b"http://schemas.openxmlformats.org/" + b) for a, b in (
    (b"wordprocessingml/main", b"wordprocessingml/2006/main"), (b"drawingml/main", b"drawingml/2006/main"),
    (b"drawingml/picture", b"drawingml/2006/picture"), (b"officeDocument/math", b"officeDocument/2006/math"),
    (b"drawingml/wordprocessingDrawing", b"drawingml/2006/wordprocessingDrawing"),
    (b"officeDocument/relationships", b"officeDocument/2006/relationships"))]


def _relaciones(z: zipfile.ZipFile, parte: str) -> Dict[str, Tuple[str, str]]:
    """{id: (tipo, ruta dentro del ZIP)} de lo que enlaza una parte del documento («» = el paquete entero)."""
    carpeta, archivo = posixpath.split(parte)
    nombre = posixpath.join(carpeta, "_rels", f"{archivo}.rels")
    if nombre not in z.namelist():
        return {}
    out = {}
    for e in etree.fromstring(_leer(z, nombre), _PARSER).iter("{%s}Relationship" % NS["rel"]):
        destino = e.get("Target", "")
        if (e.get("TargetMode") or "").lower() != "external":
            destino = posixpath.normpath(destino.lstrip("/") if destino.startswith("/") else posixpath.join(carpeta, destino))
        out[e.get("Id")] = ((e.get("Type") or "").rsplit("/", 1)[-1], destino)
    return out


def parte_principal(z: zipfile.ZipFile) -> str:
    """El XML con el texto. Casi siempre word/document.xml, pero quien manda es la relación del paquete (los Word que
    salen de Microsoft 365 en línea traen a veces word/document2.xml)."""
    nombres = set(z.namelist())
    try:
        for tipo, ruta in _relaciones(z, "").values():
            if tipo == "officeDocument" and ruta in nombres and ruta.endswith(".xml"):
                return ruta
    except etree.XMLSyntaxError:
        pass
    if "word/document.xml" in nombres:
        return "word/document.xml"
    raise DocxInvalido("El archivo no es un documento de Word (.docx) válido.")


def parte_auxiliar(z: zipfile.ZipFile, tipo: str) -> Optional[str]:
    """La ruta de «styles» o «numbering» según el documento, o None si no tiene."""
    nombres = set(z.namelist())
    for t, ruta in _relaciones(z, parte_principal(z)).values():
        if t == tipo and ruta in nombres:
            return ruta
    return f"word/{tipo}.xml" if f"word/{tipo}.xml" in nombres else None


def dentro_de(el, etiqueta: str):
    """Las filas de una tabla o las celdas de una fila, también las que van dentro de un control de contenido."""
    for h in el:
        if h.tag == W + etiqueta:
            yield h
        elif h.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins", W + "moveTo"):
            yield from dentro_de(h, etiqueta)


@dataclass
class _Nivel:
    """Un nivel de una lista (<w:lvl>): cómo se cuenta y cómo se escribe."""
    formato: str
    plantilla: str
    inicio: int
    reinicio: Optional[int] = None   # w:lvlRestart (None: tras cualquier nivel superior)
    estilo: Optional[str] = None     # w:pStyle: estilo de párrafo ligado a este nivel


@dataclass
class _Lista:
    """Un <w:num>: la lista que usa un párrafo."""
    clave: str                                  # abstractNum al que cuenta (listas con el mismo continúan)
    niveles: Dict[str, _Nivel]
    inicios: Dict[str, int] = field(default_factory=dict)   # w:startOverride por nivel (reinicia)


def _nivel(lvl) -> _Nivel:
    inicio = _val(lvl.find("w:start", NS))
    reinicio = _val(lvl.find("w:lvlRestart", NS))
    return _Nivel(
        _val(lvl.find("w:numFmt", NS)) or "decimal",
        _val(lvl.find("w:lvlText", NS)) or "",
        int(inicio) if inicio and inicio.isdigit() else 1,
        int(reinicio) if reinicio and reinicio.isdigit() else None,
        _val(lvl.find("w:pStyle", NS)),
    )


def _numpr_estilos(z: zipfile.ZipFile) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """styleId → (numId, ilvl) de la numeración que el ESTILO de párrafo
    declara en styles.xml (p. ej. «List Number»), con herencia basedOn. Solo
    están los estilos que terminan con numId."""
    parte = parte_auxiliar(z, "styles")
    if parte is None:
        return {}
    raiz = etree.fromstring(_leer(z, parte), _PARSER)
    crudos: Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]] = {}
    for st in raiz.findall("w:style", NS):
        sid = _val(st, "styleId")
        if not sid:
            continue
        np_ = st.find("w:pPr/w:numPr", NS)
        crudos[sid] = (_val(st.find("w:basedOn", NS)),
                       _val(np_.find("w:numId", NS)) if np_ is not None else None,
                       _val(np_.find("w:ilvl", NS)) if np_ is not None else None)
    resueltos: Dict[str, Tuple[Optional[str], Optional[str]]] = {}
    for sid in crudos:  # iterativo y con memoria, como _estilos (cadenas largas y ciclos)
        cadena: List[str] = []
        visto = set()
        actual: Optional[str] = sid
        heredado: Tuple[Optional[str], Optional[str]] = (None, None)
        while actual and actual not in visto:
            if actual in resueltos:
                heredado = resueltos[actual]
                break
            if actual not in crudos:
                break
            visto.add(actual)
            cadena.append(actual)
            actual = crudos[actual][0]
        for nodo in reversed(cadena):
            _, nid, lvl = crudos[nodo]
            heredado = (nid if nid is not None else heredado[0], lvl if lvl is not None else heredado[1])
            resueltos[nodo] = heredado
    return {sid: v for sid, v in resueltos.items() if v[0] is not None}


def _numeracion(z: zipfile.ZipFile, estilos_num: Dict[str, Tuple[Optional[str], Optional[str]]]) -> Dict[str, _Lista]:
    """numId → lista, desde numbering.xml: sus niveles (formato, plantilla,
    inicio), el abstractNum que comparte contador con otras listas y los
    reinicios (w:lvlOverride)."""
    parte = parte_auxiliar(z, "numbering")
    if parte is None:
        return {}
    nx = etree.fromstring(_leer(z, parte), _PARSER)
    abstractos: Dict[Optional[str], Tuple[Dict[str, _Nivel], Optional[str]]] = {}
    for a in nx.findall("w:abstractNum", NS):
        abstractos[_val(a, "abstractNumId")] = (
            {_val(lvl, "ilvl"): _nivel(lvl) for lvl in a.findall("w:lvl", NS)},
            _val(a.find("w:numStyleLink", NS)))
    nums = {_val(n, "numId"): n for n in nx.findall("w:num", NS)}

    def abstracto(aid: Optional[str], saltos: int = 0) -> Tuple[Optional[str], Dict[str, _Nivel]]:
        """Un abstractNum sin niveles que apunta a un estilo de lista
        (w:numStyleLink) usa los niveles de la lista de ese estilo."""
        niveles, vinculo = abstractos.get(aid, ({}, None))
        if niveles or not vinculo or saltos >= 3:
            return aid, niveles
        destino = nums.get((estilos_num.get(vinculo) or (None, None))[0])
        if destino is None:
            return aid, niveles
        return abstracto(_val(destino.find("w:abstractNumId", NS)), saltos + 1)

    listas: Dict[str, _Lista] = {}
    for nid, n in nums.items():
        clave, niveles = abstracto(_val(n.find("w:abstractNumId", NS)))
        niveles = dict(niveles)
        inicios: Dict[str, int] = {}
        for ov in n.findall("w:lvlOverride", NS):
            il = _val(ov, "ilvl")
            so = _val(ov.find("w:startOverride", NS))
            if il is not None and so and so.isdigit():
                inicios[il] = int(so)
            lvl = ov.find("w:lvl", NS)
            if il is not None and lvl is not None:
                niveles[il] = _nivel(lvl)
        listas[nid] = _Lista(str(clave), niveles, inicios)
    return listas


def _letras(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


MAX_INICIO_NUMERACION = 9999  # ver el comentario en _numeracion


def _romano(n: int) -> str:
    if n > MAX_INICIO_NUMERACION * 20:  # segunda barrera, por si n creciera por otro camino
        return str(n)
    out = ""
    for v, s in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                 (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out, n = out + s, n - v
    return out


def _formatear(fmt: str, n: int) -> str:
    return {
        "decimal": str(n), "lowerLetter": _letras(n), "upperLetter": _letras(n).upper(),
        "lowerRoman": _romano(n), "upperRoman": _romano(n).upper(),
    }.get(fmt, "" if fmt in ("bullet", "none") else str(n))


_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # Word cifrado o .doc antiguo (no es un ZIP)
_DANADO = "El archivo Word está dañado o protegido con contraseña. Ábrelo en Word, quita la protección y guárdalo de nuevo como .docx."


def leer_docx(raw: bytes) -> DocxLeido:
    """Lee el .docx. Cualquier fallo de lectura por un archivo roto, cifrado
    o mal formado sale como DocxInvalido con un mensaje claro en español (el
    flujo lo muestra tal cual), no como el texto técnico de zipfile o lxml."""
    if raw[:8] == _OLE:
        # Un .docx con contraseña se guarda cifrado dentro de un contenedor
        # OLE, no como ZIP; un .doc antiguo tiene la misma firma.
        raise DocxInvalido("El archivo Word está protegido con contraseña o es un .doc antiguo. "
                           "Quita la protección, o ábrelo en Word y guárdalo como .docx.")
    try:
        return _leer_docx(raw)
    except DocxInvalido:
        raise
    except (zipfile.BadZipFile, etree.XMLSyntaxError, EOFError, zlib.error, NotImplementedError) as exc:
        logger.warning("Word ilegible: %s: %s", type(exc).__name__, exc)
        raise DocxInvalido(_DANADO) from exc
    except RuntimeError as exc:  # zipfile: «File … is encrypted, password required»
        if "encrypted" in str(exc).lower() or "password" in str(exc).lower():
            raise DocxInvalido(_DANADO) from exc
        raise


def _leer_docx(raw: bytes) -> DocxLeido:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise DocxInvalido("El archivo no es un documento de Word (.docx) válido.")
    if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
        raise DocxInvalido("El documento de Word es demasiado grande para procesarlo.")
    principal = parte_principal(z)
    doc = etree.fromstring(_leer(z, principal), _PARSER)
    rels = {rid: ruta for rid, (_tipo, ruta) in _relaciones(z, principal).items()}
    estilos = _estilos(z)
    estilos_num = _numpr_estilos(z)
    numeracion = _numeracion(z, estilos_num)
    # Los contadores van por abstractNum y nivel: dos listas (numId) que
    # comparten abstractNum continúan la cuenta, salvo que una traiga
    # w:startOverride (reinicia al usarse por primera vez).
    contadores: Dict[Tuple[str, str], int] = {}
    usadas: set = set()  # (numId, nivel) ya usados: su startOverride ya se aplicó

    lineas_ricas: List[str] = []
    lineas_planas: List[str] = []
    tablas: List[List[List[str]]] = []
    imagenes: List[ImagenUbicada] = []
    tablas_ricas: Dict[int, List[List[str]]] = {}
    sin_leer: set = set()
    fila_actual: List[Optional[int]] = [None]
    notas = _notas_al_pie(z)

    def imagen(rid: Optional[str], ancho_cm: Optional[float] = None) -> None:
        if not rid or rid not in rels or len(imagenes) >= MAX_IMAGENES:
            return
        ruta = rels[rid]
        try:
            info = z.getinfo(ruta)
            if info.file_size > 20 * 1024 * 1024:
                return
            im = Image.open(io.BytesIO(z.read(ruta)))
            # Image.open() solo lee las dimensiones del encabezado (barato);
            # .load() decodifica los píxeles de verdad. Una imagen de
            # 12000×12000 (144 millones de píxeles, un solo color, cabe en
            # un .docx de 1 KB) se decodifica entera en memoria — Pillow
            # solo AVISA por debajo de 2× su propio límite, no la rechaza,
            # y referenciada varias veces en el documento se vieron más de
            # 2 GB de memoria por un archivo diminuto.
            if im.width * im.height > MAX_PIXELES_IMAGEN:
                return
            # Se guarda reducida (~2 MP): hasta 30 imágenes de 12 MP ocupaban
            # más de 1 GB, y a Moodle llegan a 1000 px de lado de todos modos.
            im = cargar_reducida(im)
        except Exception:  # noqa: BLE001 — EMF/WMF u otro formato que PIL no abre: se omite y se avisa
            sin_leer.add(ruta)
            return
        # El párrafo en curso (aún no agregado a la lista): la imagen está en
        # su mismo renglón, como el "9. [imagen] ¿qué tipo de error es?".
        # En una tabla, el renglón es su fila (una pregunta por fila, con su imagen en otra columna).
        aqui = (len(lineas_planas),) if fila_actual[0] is None else (len(lineas_planas), float(fila_actual[0]))
        imagenes.append(ImagenUbicada(im, aqui, aqui, ancho_cm))

    def prefijo(p) -> str:
        np_ = p.find("w:pPr/w:numPr", NS)
        nid = _val(np_.find("w:numId", NS)) if np_ is not None else None
        lvl = _val(np_.find("w:ilvl", NS)) if np_ is not None else None
        estilo_p = _val(p.find("w:pPr/w:pStyle", NS))
        if nid is None and estilo_p in estilos_num:
            # Sin numeración propia: la del ESTILO del párrafo (p. ej. «Lista
            # con números»). Un numId propio, incluido el 0 («sin lista»), manda.
            nid, lvl_estilo = estilos_num[estilo_p]
            if lvl is None:
                lvl = lvl_estilo
            if lvl is None:  # el nivel que la lista liga a este estilo (w:lvl/w:pStyle)
                lista_e = numeracion.get(nid)
                lvl = next((k for k, v in sorted((lista_e.niveles if lista_e else {}).items())
                            if v.estilo == estilo_p), None)
        if np_ is None and nid is None:
            return ""
        lvl = lvl or "0"
        lista = numeracion.get(nid)
        if not lista or lvl not in lista.niveles:
            return ""
        nivel = lista.niveles[lvl]
        if nivel.formato == "bullet":
            return ""
        if (nid, lvl) not in usadas:
            usadas.add((nid, lvl))
            if lvl in lista.inicios:  # w:startOverride: esta lista reinicia aquí
                contadores[(lista.clave, lvl)] = lista.inicios[lvl] - 1
        actual = contadores.get((lista.clave, lvl), nivel.inicio - 1) + 1
        contadores[(lista.clave, lvl)] = actual
        for (c2, l2) in list(contadores):  # un nivel superior reinicia los inferiores
            if c2 == lista.clave and l2.isdigit() and lvl.isdigit() and int(l2) > int(lvl):
                # w:lvlRestart: 0 = nunca; n = solo tras un nivel de más arriba que el n-ésimo
                reinicio = lista.niveles[l2].reinicio if l2 in lista.niveles else None
                if reinicio is None or (reinicio > 0 and int(lvl) < reinicio):
                    del contadores[(c2, l2)]
        texto = nivel.plantilla
        for k, n_k in sorted(lista.niveles.items()):
            if k.isdigit():
                ini = lista.inicios.get(k, n_k.inicio)
                texto = texto.replace(f"%{int(k) + 1}", _formatear(n_k.formato, contadores.get((lista.clave, k), ini)))
        return (texto + " ") if texto.strip() else ""

    def parrafo(p, profundidad: int = 0, fondo_celda: bool = False) -> Tuple[str, str]:
        """(texto con marcas, texto plano) de un párrafo."""
        estilo_p = _val(p.find("w:pPr/w:pStyle", NS))
        base = estilos.get(estilo_p, {}) if estilo_p else {}
        # El relleno del PÁRRAFO o de su CELDA (sombreado) marca la opción como un resaltado. Solo en un renglón con forma de
        # opción («a) …»): los encabezados con relleno no son una marca de respuesta.
        if fondo_celda or _fondo_con_tono(p.find("w:pPr/w:shd", NS)):
            base = {**base, "_fondo": True}
        tramos: List[Tuple[Optional[str], str]] = []
        # Párrafos de cuadros de texto: (rico, plano) ya armados, que se
        # agregan a continuación del párrafo que los contiene.
        cajas: List[Tuple[str, str]] = []
        pendientes: List[Tuple[Optional[str], str, bool]] = []     # (marca, texto, arriba) de un exponente en curso

        def _volcar_exponentes():
            while pendientes:
                marca, junto, arriba = pendientes.pop(0)
                while pendientes and pendientes[0][0] == marca and pendientes[0][2] == arriba:
                    junto += pendientes.pop(0)[1]
                tramos.append((marca, escribir_exponente(junto, arriba)))

        def hijos_de_run(h):
            """Los hijos de un <w:r>, y el contenido de mc:AlternateContent:
            Word guarda ahí, dos veces, un dibujo o cuadro de texto (Choice
            para Word moderno, Fallback para el antiguo). Solo se lee UNA
            versión: la Choice, o la Fallback si no hay Choice."""
            for x in h:
                if not isinstance(x.tag, str):
                    continue
                if etree.QName(x).namespace == NS["mc"] and etree.QName(x).localname == "AlternateContent":
                    elegido = x.find("mc:Choice", NS)
                    if elegido is None:
                        elegido = x.find("mc:Fallback", NS)
                    if elegido is not None:
                        yield from hijos_de_run(elegido)
                else:
                    yield x

        def recorrer(el):
            for h in el:
                tag = etree.QName(h).localname if isinstance(h.tag, str) else ""
                ns = etree.QName(h).namespace if isinstance(h.tag, str) else ""
                if ns == NS["m"] and tag in ("oMath", "oMathPara"):
                    _volcar_exponentes()
                    tramos.append((None, _ecuacion(h)))
                elif ns == NS["w"] and tag == "r":
                    rpr = h.find("w:rPr", NS)
                    estilo_r = _val(rpr.find("w:rStyle", NS)) if rpr is not None else None
                    props = {**base, **(estilos.get(estilo_r, {}) if estilo_r else {}), **_props(rpr)}
                    texto = []
                    for x in hijos_de_run(h):
                        t = etree.QName(x).localname if isinstance(x.tag, str) else ""
                        if t == "t":
                            texto.append(_texto_de_run(x.text or "", rpr))
                        elif t == "fldChar":
                            texto.append(_casilla_de_formulario(x))
                        elif t == "tab":
                            texto.append(" ")
                        elif t in ("br", "cr"):
                            texto.append("\n")
                        elif t == "noBreakHyphen":
                            texto.append("-")  # "-5" no puede pasar a "5"
                        elif t in ("footnoteReference", "endnoteReference"):
                            nota = notas.get((t[:-9], _val(x, "id") or ""))
                            if nota:
                                cajas.append((f"[Nota al pie: {nota}]",) * 2)
                        elif t == "sym":
                            texto.append(_simbolo(_val(x, "font") or "", _val(x, "char") or ""))
                        elif t in ("drawing", "pict", "object"):
                            # Las imágenes de dentro de un cuadro de texto se
                            # leen con el cuadro (más abajo), no aquí.
                            for b in x.xpath(".//a:blip[not(ancestor::w:txbxContent)]", namespaces=NS):
                                imagen(b.get(R_EMBED), _ancho_cm(b))
                            for g in x.xpath(".//c:chart|.//dgm:relIds", namespaces=_NS_GRAFICOS):
                                sin_leer.add(g.get(R_ID) or g.get(R_ID[:-2] + "dm") or id(g))
                            for d in x.xpath(".//v:imagedata[not(ancestor::w:txbxContent)]", namespaces=NS):
                                imagen(d.get(R_ID))
                            if profundidad < 3:
                                for caja in x.xpath(".//w:txbxContent[not(ancestor::w:txbxContent)]", namespaces=NS):
                                    for pp in caja.findall(".//w:p", NS):
                                        if next(pp.iterancestors(W + "txbxContent")) is not caja:
                                            continue          # un cuadro dentro de otro: lo lee su párrafo
                                        cajas.append(parrafo(pp, profundidad + 1))
                    if texto:
                        escrito = "".join(texto)
                        if props.get("posicion") in ("superscript", "subscript"):
                            # Dos tramos seguidos del mismo exponente se escriben juntos («^(ab)», no «^(a)^(b)»).
                            pendientes.append((_marca(props), escrito, props["posicion"] == "superscript"))
                        else:
                            _volcar_exponentes()
                            tramos.append((_marca(props), escrito))
                elif ns == NS["mc"] and tag == "AlternateContent":
                    elegido = h.find("mc:Choice", NS)
                    if elegido is None:
                        elegido = h.find("mc:Fallback", NS)
                    if elegido is not None:
                        recorrer(elegido)
                elif ns == NS["w"] and tag in ("hyperlink", "ins", "smartTag", "sdt", "sdtContent",
                                               "fldSimple", "customXml", "moveTo"):
                    recorrer(h)

        pre = prefijo(p)  # antes de los cuadros de texto: la numeración va en orden
        recorrer(p)
        _volcar_exponentes()
        if base.get("_fondo") and re.match(r"\s*(?:\(?[A-Za-z]\s*[.)]|\d{1,2}\s*[.)])\s", pre + "".join(t for _m, t in tramos)):
            tramos = [(m or ("resaltado" if t.strip() else None), t) for m, t in tramos]
        rico, plano, actual = [], [], None
        for marca, texto in tramos:
            plano.append(texto)
            if marca != actual:
                if actual:
                    rico.append(f"⟦/{actual}⟧")
                if marca:
                    rico.append(f"⟦{marca}⟧")
                actual = marca
            if marca and "\n" in texto:
                # Cada línea lleva su propia etiqueta cerrada: si el salto
                # suave (Shift+Enter) de una opción coloreada dejara la
                # etiqueta abierta, la marca quedaba repartida entre dos
                # líneas y ninguna la llevaba completa.
                texto = texto.replace("\n", f"⟦/{marca}⟧\n⟦{marca}⟧")
            rico.append(texto)
        if actual:
            rico.append(f"⟦/{actual}⟧")
        rico_s = re.sub(r"⟦([a-záéíóú]+)⟧⟦/\1⟧", "", pre + "".join(rico))
        plano_s = pre + "".join(plano)
        for r_caja, p_caja in cajas:
            if p_caja.strip():
                rico_s += "\n" + r_caja
                plano_s += "\n" + p_caja
        return rico_s, plano_s

    def bloque(contenedor):
        for el in contenedor:
            if not isinstance(el.tag, str):
                continue
            if el.tag == W + "p":
                rico, plano = parrafo(el)
                lineas_ricas.append(rico)
                lineas_planas.append(plano)
            elif el.tag == W + "tbl" and _es_maquetacion(el):
                for tr in dentro_de(el, "tr"):
                    for tc in dentro_de(tr, "tc"):
                        bloque(tc)
            elif el.tag == W + "tbl":
                filas = []
                for n_fila, tr in enumerate(dentro_de(el, "tr")):
                    fila_actual[0] = n_fila
                    # Rejilla lógica: una celda combinada (gridSpan) ocupa sus
                    # columnas, con su texto en la primera y vacías las demás;
                    # las columnas que la fila se salta (gridBefore) quedan
                    # vacías; y lo escrito en una celda que continúa una
                    # combinación vertical (vMerge) no se ve en Word, así que
                    # no cuenta. Así cada marca queda en la columna que se ve.
                    celdas = [("", "")] * _entero_ooxml(tr.find("w:trPr/w:gridBefore", NS))
                    for tc in dentro_de(tr, "tc"):
                        fondo = _fondo_con_tono(tc.find("w:tcPr/w:shd", NS))
                        partes = [parrafo(p, fondo_celda=fondo) for p in tc.xpath(".//w:p[not(ancestor::w:txbxContent)]", namespaces=NS)]
                        celda = (" ".join(r for r, _ in partes), " ".join(pl for _, pl in partes))
                        vm = tc.find("w:tcPr/w:vMerge", NS)
                        if vm is not None and (_val(vm) or "continue").lower() != "restart":
                            celda = ("", "")
                        celdas.append(celda)
                        columnas = max(1, _entero_ooxml(tc.find("w:tcPr/w:gridSpan", NS)))
                        celdas.extend([("", "")] * max(0, min(columnas - 1, MAX_COLUMNAS_TABLA - len(celdas))))
                    filas.append(celdas)
                fila_actual[0] = None
                tablas.append([[pl for _, pl in f] for f in filas])
                tablas_ricas[len(lineas_planas)] = [[r for r, _ in f] for f in filas]
                lineas_ricas.append(_render_table([[r for r, _ in f] for f in filas]))
                lineas_planas.append("\n".join(" | ".join(pl for _, pl in f) for f in filas))
            elif el.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins", W + "moveTo"):
                bloque(el)
            elif el.tag == "{%s}AlternateContent" % NS["mc"]:
                elegido = el.find("mc:Choice", NS)
                bloque(elegido if elegido is not None else el.find("mc:Fallback", NS) if el.find("mc:Fallback", NS) is not None else ())

    cuerpo = doc.find("w:body", NS)
    if cuerpo is None:
        raise DocxInvalido("El documento de Word está vacío.")
    bloque(cuerpo)
    if not any(l.strip() for l in lineas_planas) and cuerpo.find(".//w:altChunk", NS) is not None:
        raise DocxInvalido("Este Word guarda su texto como una página web incrustada. Ábrelo en Word, guárdalo de nuevo "
                           "como .docx y vuelve a subirlo.")

    limpio = lambda ls: "\n".join(l for l in ls if l.strip())  # noqa: E731
    # Una tabla cuenta por filas: así cada imagen queda junto a la pregunta de su fila.
    lineas = []
    for i, t in enumerate(lineas_planas):
        if i in tablas_ricas:
            filas = [" ".join(re.sub(r"⟦/?[^⟧]*⟧", "", c) for c in f if c.strip()) for f in tablas_ricas[i]]
            lineas += [Linea((i, float(k)), f) for k, f in enumerate(filas) if f.strip()]
        elif t.strip():
            lineas.append(Linea((i,), t))
    imagenes = [im for im in imagenes if not _es_membrete(im, lineas)]
    return DocxLeido(limpio(lineas_planas), limpio(lineas_ricas), tablas, Ubicaciones(lineas, imagenes),
                     bloques_ricos=lineas_ricas, bloques_planos=lineas_planas, tablas_ricas=tablas_ricas,
                     imagenes_sin_leer=len(sin_leer))


def _notas_al_pie(z: zipfile.ZipFile) -> Dict[Tuple[str, str], str]:
    """{("footnote" | "endnote", id): texto}. Lo escrito en una nota se perdía sin aviso."""
    notas: Dict[Tuple[str, str], str] = {}
    for clase in ("footnote", "endnote"):
        ruta = parte_auxiliar(z, clase + "s")
        if not ruta:
            continue
        try:
            for n in etree.fromstring(_leer(z, ruta), _PARSER).findall(f"w:{clase}", NS):
                texto = " ".join("".join(t.text or "" for t in n.iter(W + "t")).split())
                if texto and (_val(n, "type") or "normal") == "normal":
                    notas[(clase, _val(n, "id") or "")] = texto[:600]
        except Exception as exc:  # noqa: BLE001 — sin sus notas, el documento se lee igual
            logger.warning("No se pudieron leer las notas del Word: %s", exc)
    return notas


_ROTULO_ESCRITO = re.compile(r"(?:\(?([A-Ha-h])\s?[.)]|(\d{1,3})\s?[.)\-])\s")


def _es_maquetacion(tbl) -> bool:
    """¿La tabla solo acomoda la hoja en columnas? Lo es si en una misma celda hay dos listas de opciones o más (varias
    preguntas completas): se lee celda por celda, como texto normal. En un emparejamiento cada celda tiene UNA lista."""
    for tr in dentro_de(tbl, "tr"):
        for tc in dentro_de(tr, "tc"):
            parrafos = tc.findall("w:p", NS)
            if len(parrafos) < 6:
                continue
            listas, anterior, seguidos = 0, None, 0
            for p in parrafos:
                texto = "".join(t.text or "" for t in p.iter(W + "t"))
                if not texto.strip():
                    continue
                np_ = p.find("w:pPr/w:numPr", NS)
                m = _ROTULO_ESCRITO.match(texto.lstrip())
                clase = None
                if np_ is not None:
                    clase = (_val(np_.find("w:numId", NS)), _val(np_.find("w:ilvl", NS)) or "0")
                elif m:
                    clase = "letra" if m.group(1) else "numero"
                seguidos = seguidos + 1 if clase is not None and clase == anterior else 1
                anterior = clase
                listas += seguidos == 2 and clase is not None
            if listas >= 2:
                return True
    return False


def _ancho_cm(blip) -> Optional[float]:
    """El ancho con que se ve la imagen en la hoja, en EMU (360 000 por cm): el de la propia imagen (pic:spPr) y,
    si no lo trae, el del dibujo (wp:extent). En un grupo («dos logos en una franja») wp:extent es el del grupo."""
    try:
        ext = (blip.xpath("ancestor::*[local-name()='pic'][1]/*[local-name()='spPr']/*[local-name()='xfrm']"
                          "/*[local-name()='ext']")
               or blip.xpath("ancestor::*[local-name()='inline' or local-name()='anchor'][1]/*[local-name()='extent']"))
        return int(ext[0].get("cx")) / 360000 if ext else None
    except (TypeError, ValueError):
        return None


def _es_membrete(im: ImagenUbicada, lineas: List[Linea]) -> bool:
    """El logo de la institución arriba del todo (misma idea que extractor.imagen_de_membrete en un PDF): pequeño
    (hasta 7 cm de ancho), entre los primeros renglones y sin ninguna pregunta ni mención de una imagen encima ni a
    su lado. Un logo no va a la IA, ni a una pregunta, ni hace saltar el aviso de imágenes."""
    if im.ancho_cm is None or im.ancho_cm > 7:
        return False
    encima = [l.texto for l in lineas if l.pos <= im.inicio]
    if len(encima) > 6 or not any(l.pos > im.inicio for l in lineas):
        return False
    if not "".join(encima).strip():
        debajo = next((l.texto for l in lineas if l.pos > im.inicio and l.texto.strip()), "")
        if PRIMERA_PREGUNTA.match(debajo):
            return False                      # la figura de la primera pregunta, puesta encima de ella
    return not _INICIO_DE_CONTENIDO.search("\n".join(encima))


def docx_tiene_imagenes(raw: bytes) -> bool:
    """Para el aviso de «casos especiales»: las imágenes que de verdad llegan a la IA (las del cuerpo, sin el logo
    del membrete). Antes contaba cualquier archivo de word/media/, también el logo del encabezado de página."""
    try:
        return bool(leer_docx(raw).ubicaciones.imagenes)
    except DocxInvalido:
        return False
