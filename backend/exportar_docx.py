"""
exportar_docx.py — el examen revisado como Word EDITABLE, con su clave (2.8).

Sale del MISMO plan que el PDF (`plan_impreso.py`): las mismas preguntas, el mismo orden y barajado, las mismas
letras impresas, la misma clave, las mismas indicaciones, fórmulas, fuentes y medidas. Aquí solo se traducen esos
bloques a Word: estilos de párrafo con nombre («Cátedra enunciado»…) que el docente puede cambiar, tablas reales,
numeración «Página X de Y» con campos de Word y un encabezado por sección.

    resultado = generar_docx(preguntas, answer_key, total_points, datos)
    resultado.docx, resultado.preguntas, resultado.avisos

Es un documento de APOYO como el PDF: lo que se importa a Moodle sigue siendo solo el XML.

Tipos de letra: Arial y Times New Roman se escriben con su nombre (el PDF usa Liberation Sans y Liberation Serif, que
miden lo mismo: las líneas se parten en los mismos sitios). DejaVu Sans no viene con Word: se INCRUSTA en el archivo
(Word de escritorio la respeta; Word web y Google Docs la sustituyen). Casillas y burbujas son imágenes pequeñas.

No hay forma de abrir el .docx en Word desde aquí: la prueba lee el archivo de vuelta (tests/test_exportar_docx.py).
"""

import base64
import html
import io
import re
import uuid
import zipfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from lxml import etree
from PIL import Image as PILImage, ImageDraw, ImageFont
from reportlab.pdfbase import pdfmetrics

from plan_impreso import (
    HUECO_ETIQUETA, HUECO_NUMERO, HUECO_NUMERO_RAYA,
    FUENTES, GRIS, GRIS_CLARO, GRIS_CODIGO, LADO_CASILLA, PASO_BURBUJAS, PASO_CUADRICULA, PASO_HUECOS, PASO_RENGLONES, Burbujas, Columnas,
    CuadroEstudiante, DatosExamen, Espacio, Estilo, FilaDocente, FilaOpciones, Filete, Grupo, Huecos, Imagen, LogosCabecera, Marco,
    Opcion, Parrafo, Plan, RejillaBurbujas, Recuadro, SaltoPagina, Sangrado, Seccion, Tabla, TablaHuecos, TablaPareo, TablaPuntos,
    _DIR_FUENTES, GROSOR_RECUADRO,
)

# Cómo se llama cada tipo de letra en Word. DejaVu no viene con Word: se incrusta.
NOMBRE_WORD = {"dejavu": "DejaVu Sans", "arial": "Arial", "times": "Times New Roman"}
_RL_A_WORD = {"DejaVu": "DejaVu Sans", "LiberationSans": "Arial", "LiberationSerif": "Times New Roman",
              "JetBrainsMono": "JetBrains Mono", "Courier": "Courier New"}
_INCRUSTADAS = {"DejaVu Sans": "dejavu", **({"JetBrains Mono": "codigo"} if "codigo" in FUENTES else {})}
_ALINEAR = {0: WD_ALIGN_PARAGRAPH.LEFT, 1: WD_ALIGN_PARAGRAPH.CENTER, 2: WD_ALIGN_PARAGRAPH.RIGHT}
IDIOMA = "es-PA"


@dataclass
class ResultadoDocx:
    docx: bytes
    preguntas: int
    avisos: List[str] = field(default_factory=list)


# ── Leer el marcado del plan ────────────────────────────────────────────────

@dataclass
class Trozo:
    texto: Optional[str]              # None = salto de línea
    negrita: bool = False
    cursiva: bool = False
    fuente: Optional[str] = None      # nombre en ReportLab («DejaVu»…) si el trozo va con otra fuente
    tam: Optional[float] = None
    color: Optional[str] = None
    imagen: Optional[Tuple[bytes, float, float, float]] = None   # una fórmula dibujada: (PNG, ancho, alto, valign)
    subrayado: bool = False
    tachado: bool = False
    posicion: str = ""                # "sup" o "sub"


_FORMULA = "\ufffc"                      # el carácter que representa un objeto dentro del texto
_ETIQUETA = re.compile(r"<(/?)([a-zA-Z]+)([^>]*)>")
_ATRIBUTO = re.compile(r"""(\w+)\s*=\s*(?:'([^']*)'|"([^"]*)")""")
_BLANCOS = re.compile(r"[ \t\r\n\x0b\x0c]+")        # el espacio de no separación ( ) NO se colapsa, como en ReportLab


def leer_marcado(marcado: str) -> List[Trozo]:
    """El marcado de un párrafo del plan (`<b>`, `<i>`, `<u>`, `<strike>`, `<super>`, `<sub>`, `<br/>`,
    `<font name size color>`) como trozos de texto.
    Los blancos se juntan en uno y los de los extremos se quitan, igual que hace ReportLab al armar el PDF."""
    pila: List[Tuple[bool, bool, Optional[str], Optional[float], Optional[str]]] = [(False, False, None, None, None)]
    extras: List[str] = []            # u, strike, super y sub abiertos
    crudos: List[Trozo] = []
    pos = 0

    def texto(t: str):
        if t:
            n, c, f, tam, col = pila[-1]
            posicion = "sup" if "super" in extras else "sub" if "sub" in extras else ""
            crudos.append(Trozo(html.unescape(t), n, c, f, tam, col, None, "u" in extras, "strike" in extras, posicion))

    for m in _ETIQUETA.finditer(marcado):
        texto(marcado[pos:m.start()])
        pos = m.end()
        cierre, nombre, resto = m.group(1) == "/", m.group(2).lower(), m.group(3)
        if nombre == "br":
            crudos.append(Trozo(None))
        elif nombre == "img":
            a = {x.group(1).lower(): x.group(2) if x.group(2) is not None else x.group(3) for x in _ATRIBUTO.finditer(resto)}
            datos = base64.b64decode(a["src"].split(",", 1)[1])
            crudos.append(Trozo(_FORMULA, imagen=(datos, float(a["width"]), float(a["height"]), float(a["valign"]))))
        elif nombre in ("u", "strike", "super", "sub"):
            if not cierre:
                extras.append(nombre)
            elif nombre in extras:
                extras.remove(nombre)
        elif nombre in ("b", "i", "font"):
            if cierre:
                if len(pila) > 1:
                    pila.pop()
                continue
            n, c, f, tam, col = pila[-1]
            if nombre == "b":
                n = True
            elif nombre == "i":
                c = True
            else:
                for atr in _ATRIBUTO.finditer(resto):
                    clave, valor = atr.group(1).lower(), atr.group(2) if atr.group(2) is not None else atr.group(3)
                    if clave == "name":
                        f = valor
                    elif clave == "size":
                        tam = float(valor)
                    elif clave == "color":
                        col = valor
            pila.append((n, c, f, tam, col))
    texto(marcado[pos:])

    salida: List[Trozo] = []
    ultimo_blanco = True
    for t in crudos:
        if t.texto is None:
            salida.append(t)
            ultimo_blanco = True
            continue
        txt = _BLANCOS.sub(" ", t.texto)
        if ultimo_blanco and txt.startswith(" "):
            txt = txt[1:]
        if not txt:
            continue
        ultimo_blanco = txt.endswith(" ")
        salida.append(replace(t, texto=txt))
    for k in range(len(salida) - 1, -1, -1):
        if salida[k].texto is None:
            break
        recortado = salida[k].texto.rstrip(" ")
        salida[k] = replace(salida[k], texto=recortado)
        if recortado:
            break
    return [t for t in salida if t.texto != ""]


# ── Imágenes de casillas y burbujas ─────────────────────────────────────────

_PX = 12                                 # píxeles por punto: se ven nítidas al ampliar o imprimir
_CACHE_IMG: Dict[tuple, bytes] = {}


def _png(im: PILImage.Image) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def imagen_casilla(redonda: bool) -> bytes:
    """El círculo (una respuesta) o cuadrado (varias) de una opción."""
    clave = ("casilla", redonda)
    if clave not in _CACHE_IMG:
        lado = round(LADO_CASILLA * _PX)
        im = PILImage.new("RGBA", (lado, lado), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        g = round(0.8 * _PX)
        caja = (g // 2, g // 2, lado - 1 - g // 2, lado - 1 - g // 2)
        (d.ellipse if redonda else d.rectangle)(caja, outline=(0, 0, 0, 255), width=g)
        _CACHE_IMG[clave] = _png(im)
    return _CACHE_IMG[clave]


def imagen_burbuja(letra: str, redonda: bool, lleno: bool, archivo_fuente: str) -> bytes:
    """Una burbuja de la hoja de respuestas con su letra (rellena en la clave)."""
    clave = ("burbuja", letra, redonda, lleno, archivo_fuente)
    if clave not in _CACHE_IMG:
        lado = round(13.2 * _PX)
        im = PILImage.new("RGBA", (lado, lado), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        g = round(0.8 * _PX)
        caja = (g // 2, g // 2, lado - 1 - g // 2, lado - 1 - g // 2)
        relleno = (0, 0, 0, 255) if lleno else (255, 255, 255, 255)
        (d.ellipse if redonda else d.rectangle)(caja, outline=(0, 0, 0, 255), width=g, fill=relleno)
        fuente = ImageFont.truetype(str(_DIR_FUENTES / archivo_fuente), round(7 * _PX))
        d.text((lado / 2, lado / 2), letra, font=fuente, fill=(255, 255, 255, 255) if lleno else (0, 0, 0, 255), anchor="mm")
        _CACHE_IMG[clave] = _png(im)
    return _CACHE_IMG[clave]


def imagen_celda(letra: str, lleno: bool, archivo_fuente: str) -> bytes:
    """Una casilla de la hoja de respuestas en estilo «casillas»: un rectángulo con su letra (negro con la letra blanca en la clave)."""
    clave = ("celda", letra, lleno, archivo_fuente)
    if clave not in _CACHE_IMG:
        ancho, alto = round(PASO_BURBUJAS * _PX), round(15 * _PX)
        im = PILImage.new("RGBA", (ancho, alto), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        g = round(0.8 * _PX)
        d.rectangle((g // 2, g // 2, ancho - 1 - g // 2, alto - 1 - g // 2), outline=(0, 0, 0, 255), width=g,
                    fill=(0, 0, 0, 255) if lleno else (255, 255, 255, 255))
        fuente = ImageFont.truetype(str(_DIR_FUENTES / archivo_fuente), round(7.5 * _PX))
        d.text((ancho / 2, alto / 2), letra, font=fuente, fill=(255, 255, 255, 255) if lleno else (85, 85, 85, 255), anchor="mm")
        _CACHE_IMG[clave] = _png(im)
    return _CACHE_IMG[clave]


def imagen_fondo(fondo: str, ancho: float, alto: float) -> bytes:
    """El fondo de un recuadro (renglones, cuadrícula o puntos) en gris claro y transparente, a la medida de la celda (pt)."""
    clave = ("fondo", fondo, round(ancho), round(alto))
    if clave not in _CACHE_IMG:
        w, h = max(1, round(ancho * _PX / 3)), max(1, round(alto * _PX / 3))       # 4 px por punto bastan para una raya fina
        k = _PX / 3
        im = PILImage.new("RGBA", (w, h), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        gris = tuple(int(GRIS_CLARO[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
        if fondo == "renglones":
            y = PASO_RENGLONES
            while y < alto - 1:
                d.line((0, h - y * k, w, h - y * k), fill=gris, width=max(1, round(0.4 * k)))
                y += PASO_RENGLONES
        else:
            xs = [PASO_CUADRICULA * i for i in range(1, int(ancho // PASO_CUADRICULA) + 1) if PASO_CUADRICULA * i < ancho - 1]
            ys = [PASO_CUADRICULA * i for i in range(1, int(alto // PASO_CUADRICULA) + 1) if PASO_CUADRICULA * i < alto - 1]
            if fondo == "cuadricula":
                for x in xs:
                    d.line((x * k, 0, x * k, h), fill=gris, width=max(1, round(0.4 * k)))
                for y in ys:
                    d.line((0, h - y * k, w, h - y * k), fill=gris, width=max(1, round(0.4 * k)))
            else:
                r = max(1, round(0.55 * k))
                for x in xs:
                    for y in ys:
                        d.ellipse((x * k - r, h - y * k - r, x * k + r, h - y * k + r), fill=gris)
        _CACHE_IMG[clave] = _png(im)
    return _CACHE_IMG[clave]


# ── Utilidades de XML de Word ───────────────────────────────────────────────

_ORDEN_TBLPR = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize", "tblW", "jc",
                "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook"]
_ORDEN_TCPR = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar", "textDirection",
               "tcFitText", "vAlign", "hideMark"]
_ORDEN_PPR = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr", "suppressLineNumbers",
              "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE",
              "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
              "suppressOverlap", "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle",
              "rPr", "sectPr", "pPrChange"]


def _ordenar(el, orden: List[str]) -> None:
    """Deja los hijos de `el` en el orden que pide el esquema de Word (si no, Word puede rechazar el archivo)."""
    def clave(h):
        nombre = etree.QName(h).localname
        return orden.index(nombre) if nombre in orden else len(orden)
    hijos = sorted(list(el), key=clave)
    for h in hijos:
        el.remove(h)
    for h in hijos:
        el.append(h)


def _twips(pt: float) -> str:
    return str(round(pt * 20))


def _hijo(el, nombre: str, **atributos):
    previo = el.find(qn(nombre))
    if previo is not None:
        el.remove(previo)
    nuevo = OxmlElement(nombre)
    for k, v in atributos.items():
        nuevo.set(qn("w:" + k), str(v))
    el.append(nuevo)
    return nuevo


def _fuente_rpr(rpr, nombre: str) -> None:
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for k in ("ascii", "hAnsi", "cs", "eastAsia"):
        rf.set(qn("w:" + k), nombre)
    for k in ("asciiTheme", "hAnsiTheme", "cstheme", "eastAsiaTheme"):
        if rf.get(qn("w:" + k)) is not None:
            del rf.attrib[qn("w:" + k)]


# ── El documento ────────────────────────────────────────────────────────────

class _Docx:
    def __init__(self, plan: Plan):
        self.plan, self.geo = plan, plan.geo
        self.doc = Document()
        self.word_e = NOMBRE_WORD[plan.clave_fuente_e]
        self.word_p = NOMBRE_WORD[plan.clave_fuente_p]
        self.usos: Set[Tuple[str, bool, bool]] = set()          # (fuente, negrita, cursiva) de las incrustables que se usan
        self._estilos: Dict[Estilo, str] = {}
        self._nombres: Set[str] = set()
        self._salto = False                  # el próximo párrafo del cuerpo empieza en una página nueva
        self.cont = 0.0                                          # sangría que dan los bloques `Sangrado` en curso
        self.prev_despues = 0.0                                  # «espacio después» del párrafo anterior (se funde con el «antes»)
        self._ultimo: Optional[Tuple[str, Any, float]] = None    # ("p", párrafo, su espacio después) o ("t", tabla, 0)
        self._grupo: Optional[list] = None                       # elementos del `Grupo` en curso
        self._en_columna = False                                 # dentro de una celda de «dos columnas»: la sangría sí cuenta
        self._preparar_documento()

    # ---- el documento en blanco ----
    def _preparar_documento(self) -> None:
        d = self.doc
        normal = d.styles["Normal"]
        self._fuente_estilo(normal, self.word_p, False, False)
        normal.font.size = Pt(self.plan.tam_preguntas)
        pf = normal.paragraph_format
        pf.space_before, pf.space_after = Pt(0), Pt(0)
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
        pf.widow_control = False
        # Valores de partida de la plantilla de python-docx: idioma español y nada de espacios extra entre párrafos.
        defaults = d.styles.element.find(qn("w:docDefaults"))
        rpr = defaults.find(qn("w:rPrDefault")).find(qn("w:rPr"))
        lang = rpr.find(qn("w:lang"))
        if lang is not None:
            lang.set(qn("w:val"), IDIOMA)
            lang.set(qn("w:eastAsia"), IDIOMA)
        sp = defaults.find(qn("w:pPrDefault")).find(qn("w:pPr")).find(qn("w:spacing"))
        if sp is not None:
            sp.set(qn("w:after"), "0")
            sp.set(qn("w:line"), "240")
        # Modo de compatibilidad de Word actual (sin esto Word muestra «Modo de compatibilidad»).
        for cs in d.settings.element.iter(qn("w:compatSetting")):
            if cs.get(qn("w:name")) == "compatibilityMode":
                cs.set(qn("w:val"), "15")
        cp = d.core_properties
        # Word no admite más de 255 caracteres en estos datos del archivo (una actividad y una materia largas fallaban).
        cp.title, cp.author, cp.subject = (self.plan.meta[k][:255] for k in ("titulo", "autor", "materia"))
        cp.last_modified_by, cp.comments, cp.keywords = "Cátedra", "", ""
        cp.created = cp.modified = datetime.now(timezone.utc).replace(tzinfo=None)

    def _fuente_estilo(self, estilo, nombre_word: str, negrita: bool, cursiva: bool) -> None:
        estilo.font.name = nombre_word
        _fuente_rpr(estilo.element.get_or_add_rPr(), nombre_word)
        self._usar(nombre_word, negrita, cursiva)

    def _usar(self, nombre_word: str, negrita: bool, cursiva: bool) -> None:
        if nombre_word in _INCRUSTADAS:
            self.usos.add((nombre_word, negrita, cursiva))

    # ---- estilos de párrafo ----
    def _estilo(self, e: Estilo) -> str:
        if e in self._estilos:
            return self._estilos[e]
        base = f"Cátedra {e.nombre or 'texto'}"
        nombre, n = base, 1
        while nombre in self._nombres:
            n += 1
            nombre = f"{base} {n}"
        self._nombres.add(nombre)
        st = self.doc.styles.add_style(nombre, WD_STYLE_TYPE.PARAGRAPH)
        st.base_style = self.doc.styles["Normal"]
        st.quick_style = True
        self._fuente_estilo(st, self.word_e if e.grupo == "e" else self.word_p, e.negrita, e.cursiva)
        st.font.size = Pt(e.tam)
        if e.negrita:
            st.font.bold = True
        if e.cursiva:
            st.font.italic = True
        if e.color:
            st.font.color.rgb = RGBColor.from_string(e.color.lstrip("#").upper())
        pf = st.paragraph_format
        pf.alignment = _ALINEAR[e.alinear]
        pf.left_indent = Pt(e.sangria)
        pf.space_before, pf.space_after = Pt(e.antes), Pt(e.despues)
        pf.line_spacing = Pt(e.leading)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.widow_control = False
        if e.fondo:
            # una banda de color detrás del párrafo: sombreado y un borde del mismo color que la agranda `relleno` pt a cada lado
            ppr = st.element.get_or_add_pPr()
            color = e.fondo.lstrip("#").upper()
            marco = OxmlElement("w:pBdr")
            for lado in ("top", "left", "bottom", "right"):
                el = OxmlElement("w:" + lado)
                for k, v in (("val", "single"), ("sz", "4"), ("space", str(min(31, round(e.relleno)))), ("color", color)):
                    el.set(qn("w:" + k), v)
                marco.append(el)
            ppr.append(marco)
            sombra = OxmlElement("w:shd")
            for k, v in (("val", "clear"), ("color", "auto"), ("fill", color)):
                sombra.set(qn("w:" + k), v)
            ppr.append(sombra)
            _ordenar(ppr, _ORDEN_PPR)
        self._estilos[e] = nombre
        return nombre

    def _fuente_de(self, e: Estilo) -> str:
        return self.word_e if e.grupo == "e" else self.word_p

    # ---- contenedores (el cuerpo o una celda) ----
    @staticmethod
    def _sin_usar(celda) -> bool:
        """La celda sigue con el párrafo vacío que Word le pone al crearla."""
        ps = celda.paragraphs
        return len(ps) == 1 and not ps[0].runs and not ps[0].text

    def _nuevo(self, destino) -> Any:
        """Un párrafo nuevo en el cuerpo o en una celda (la primera vez, el que la celda ya trae vacío)."""
        if destino is self.doc:
            return self.doc.add_paragraph()
        if self._sin_usar(destino):
            return destino.paragraphs[0]
        return destino.add_paragraph()

    # ---- texto ----
    def _run(self, par, texto: str, e: Estilo, t: Optional[Trozo] = None, negrita: Optional[bool] = None,
             tam: Optional[float] = None):
        r = par.add_run(texto)
        neg = e.negrita or bool(t and t.negrita) or bool(negrita)
        cur = e.cursiva or bool(t and t.cursiva)
        if (t and t.negrita and not e.negrita) or negrita:
            r.bold = True
        if t and t.cursiva and not e.cursiva:
            r.italic = True
        fuente = self._fuente_de(e)
        if t and t.fuente:
            fuente = _RL_A_WORD.get(t.fuente, fuente)
            _fuente_rpr(r._r.get_or_add_rPr(), fuente)
        if (t and t.tam) or tam:
            r.font.size = Pt(tam or t.tam)
        if t and t.color:
            r.font.color.rgb = RGBColor.from_string(t.color.lstrip("#").upper())
        if t and t.subrayado:
            r.underline = True
        if t and t.tachado:
            r.font.strike = True
        if t and t.posicion == "sup":
            r.font.superscript = True
        elif t and t.posicion == "sub":
            r.font.subscript = True
        self._usar(fuente, neg, cur)
        return r

    def _contenido(self, par, marcado: str, e: Estilo) -> None:
        for t in leer_marcado(marcado):
            if t.texto is None:
                par.add_run().add_break()
            elif t.imagen:
                datos, ancho, alto, bajo = t.imagen
                r = par.add_run()
                self._foto(r, datos, ancho, alto)
                r._r.get_or_add_rPr().append(self._posicion(round(bajo * 2)))
                # Con el interlineado «exacto» Word recortaría la fórmula: aquí la línea puede crecer.
                par.paragraph_format.line_spacing = Pt(e.leading)
                par.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
            else:
                self._run(par, t.texto, e, t)

    def _formato(self, par, e: Estilo, vineta: bool, antes: Optional[float] = None, cont: Optional[float] = None) -> None:
        """`cont`: la sangría del bloque en curso (en una celda no se aplica: la tabla ya lleva la suya)."""
        c = self.cont if cont is None else cont
        pf = par.paragraph_format
        if vineta:
            pf.left_indent = Pt(e.sangria + c)
            pf.first_line_indent = Pt(-(e.sangria - e.vineta_sangria))
        elif c:
            pf.left_indent = Pt(e.sangria + c)
        if antes is not None and abs(antes - e.antes) > 1e-9:
            pf.space_before = Pt(antes)
        pf.keep_together = True

    def _parrafo(self, p: Parrafo, destino=None) -> Any:
        """Un párrafo del plan. En el cuerpo, el «espacio antes» se funde con el «después» del anterior (como en el PDF)."""
        destino = destino or self.doc
        e = p.estilo
        par = self._nuevo(destino)
        par.style = self.doc.styles[self._estilo(e)]
        en_cuerpo = destino is self.doc
        if en_cuerpo and self._salto:
            par.paragraph_format.page_break_before = True
            self._salto = False
        antes = max(e.antes - self.prev_despues, 0.0) if en_cuerpo else None
        self._formato(par, e, p.vineta is not None, antes, self.cont if (en_cuerpo or self._en_columna) else 0.0)
        if p.vineta is not None:
            self._run(par, p.vineta, e, negrita=e.vineta_negrita, tam=e.vineta_tam)
            par.add_run("\t")
        self._contenido(par, p.marcado, e)
        if en_cuerpo:
            self.prev_despues = e.despues
            self._registrar("p", par, e.despues)
        return par

    def _registrar(self, tipo: str, objeto: Any, despues: float = 0.0) -> None:
        self._ultimo = (tipo, objeto, despues)
        if self._grupo is not None:
            self._grupo.append((tipo, objeto))

    @staticmethod
    def _foto(run, datos: bytes, ancho: float, alto: float) -> None:
        """Una imagen en línea. Sin distancias explícitas, LibreOffice le pone 9 pt de aire a cada lado y Word 0."""
        run.add_picture(io.BytesIO(datos), width=Pt(ancho), height=Pt(alto))
        for inline in run._r.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}inline"):
            for a in ("distT", "distB", "distL", "distR"):
                inline.set(a, "0")

    # ---- bloques ----
    def bloques(self, bloques: list) -> None:
        for b in bloques:
            self.bloque(b)

    def bloque(self, b: Any) -> None:
        if isinstance(b, Parrafo):
            self._parrafo(b)
        elif isinstance(b, Espacio):
            self._espacio(b.alto)
        elif isinstance(b, Imagen):
            self._imagen_suelta(b)
        elif isinstance(b, Sangrado):
            self.cont += b.izquierda
            self.bloques(b.hijos)
            self.cont -= b.izquierda
        elif isinstance(b, Grupo):
            self._grupo_en_curso(b)
        elif isinstance(b, SaltoPagina):
            self._salto = True               # lo lleva el siguiente párrafo (el título de la parte)
            self.prev_despues = 0.0
        elif isinstance(b, TablaPuntos):
            self._tabla_puntos(b)
        elif isinstance(b, Opcion):
            self._opcion(b)
        elif isinstance(b, Tabla):
            self._tabla_texto(b)
        elif isinstance(b, TablaPareo):
            self._tabla_pareo(b)
        elif isinstance(b, TablaHuecos):
            self._tabla_huecos(b)
        elif isinstance(b, Recuadro):
            self._recuadro(b)
        elif isinstance(b, RejillaBurbujas):
            self._rejilla(b)
        elif isinstance(b, Huecos):
            self._huecos(b)
        elif isinstance(b, LogosCabecera):
            self._logos(b)
        elif isinstance(b, CuadroEstudiante):
            self._cuadro(b)
        elif isinstance(b, FilaDocente):
            self._fila_docente(b)
        elif isinstance(b, Filete):
            self._filete(b)
        elif isinstance(b, Marco):
            self._marco(b)
        elif isinstance(b, FilaOpciones):
            self._fila_opciones(b)
        elif isinstance(b, Columnas):
            self._columnas(b)
        else:
            raise TypeError(f"bloque desconocido: {type(b).__name__}")

    def _grupo_en_curso(self, g: Grupo) -> None:
        """Lo de un grupo no se separa entre páginas mientras quepa: cada párrafo (y fila) se une con el siguiente."""
        previo, self._grupo = self._grupo, []
        self.bloques(g.hijos)
        elementos, self._grupo = self._grupo, previo
        for i, (tipo, obj) in enumerate(elementos):
            ultimo = i == len(elementos) - 1
            if tipo == "p":
                obj.paragraph_format.keep_with_next = not ultimo
            elif tipo == "t1":
                continue
            else:
                filas = obj.rows
                for j, fila in enumerate(filas):
                    for celda in fila.cells:
                        for par in celda.paragraphs:
                            par.paragraph_format.keep_with_next = not (ultimo and j == len(filas) - 1)
                            par.paragraph_format.keep_together = True
        if previo is not None:
            previo.extend(elementos)

    def _espacio(self, alto: float) -> None:
        """Un espacio vertical: se suma al «después» del párrafo anterior o, si no hay (o es una tabla), es un párrafo vacío."""
        if self._ultimo and self._ultimo[0] == "p":
            _tipo, par, despues = self._ultimo
            par.paragraph_format.space_after = Pt(despues + alto)
            self._ultimo = ("p", par, despues + alto)
        else:
            par = self.doc.add_paragraph()
            self._formato_vacio(par, alto)
            self._registrar("p", par, 0.0)
        self.prev_despues = 0.0

    def _formato_vacio(self, par, alto: float) -> None:
        pf = par.paragraph_format
        pf.space_before, pf.space_after = Pt(0), Pt(0)
        pf.line_spacing = Pt(alto)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        r = par.add_run()
        r.font.size = Pt(1)

    def _imagen_suelta(self, im: Imagen, destino=None) -> Any:
        destino = destino or self.doc
        par = self._nuevo(destino)
        pf = par.paragraph_format
        pf.space_before, pf.space_after = Pt(0), Pt(0)
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
        pf.alignment = {"RIGHT": WD_ALIGN_PARAGRAPH.RIGHT, "CENTER": WD_ALIGN_PARAGRAPH.CENTER}.get(im.alinear, WD_ALIGN_PARAGRAPH.LEFT)
        if self.cont and destino is self.doc:
            pf.left_indent = Pt(self.cont)
        pf.keep_together = True
        self._foto(par.add_run(), im.datos, im.ancho, im.alto)
        if destino is self.doc:
            self.prev_despues = 0.0
            self._registrar("p", par, 0.0)
        return par

    def _opcion(self, o: Opcion, destino=None) -> None:
        """Una opción: su casilla (imagen) y el texto con sangría francesa, como la tabla del PDF."""
        e = self.plan.estilos["opcion"]
        if destino is None:
            par = self.doc.add_paragraph(style=self._estilo(e))
        else:
            par = self._nuevo(destino)
            par.style = self.doc.styles[self._estilo(e)]
        self._formato(par, e, False)
        pf = par.paragraph_format
        pf.left_indent = Pt(e.sangria + self.cont + 18)
        pf.first_line_indent = Pt(-18)
        pf.space_before = Pt(0)
        pf.space_after = Pt(self.plan.sep_opcion)
        im = par.add_run()
        self._foto(im, imagen_casilla(o.casilla == "redonda"), LADO_CASILLA, LADO_CASILLA)
        im._r.get_or_add_rPr().append(self._posicion(-2))
        par.add_run("\t")
        self._contenido(par, o.marcado, e)
        if destino is None:
            self.prev_despues = 0.0          # en el PDF es el relleno de la fila: lo que sigue conserva todo su «espacio antes»
            self._registrar("p", par, self.plan.sep_opcion)

    def _fila_opciones(self, b: FilaOpciones, destino=None) -> None:
        """Varias opciones por renglón: cada una empieza en su tabulador (casilla, un tabulador y el texto)."""
        e = self.plan.estilos["opcion" if b.casilla else "opcion_folleto"]
        c = self.cont + e.sangria
        for i in range(0, len(b.opciones), b.columnas):
            fila = b.opciones[i:i + b.columnas]
            if destino is None:
                par = self.doc.add_paragraph(style=self._estilo(e))
            else:
                par = self._nuevo(destino)
                par.style = self.doc.styles[self._estilo(e)]
            pf = par.paragraph_format
            pf.left_indent, pf.first_line_indent = Pt(c), Pt(0)
            pf.space_before, pf.space_after = Pt(0), Pt(self.plan.sep_opcion)
            pf.keep_together = True
            for k, o in enumerate(fila):
                x = c + k * b.ancho_celda
                if k:
                    par.add_run("\t")                           # al siguiente tabulador: el inicio de la celda
                if b.casilla:
                    im = par.add_run()
                    self._foto(im, imagen_casilla(o.casilla == "redonda"), LADO_CASILLA, LADO_CASILLA)
                    im._r.get_or_add_rPr().append(self._posicion(-2))
                    par.add_run("\t")
                    pf.tab_stops.add_tab_stop(Pt(x + 18), WD_TAB_ALIGNMENT.LEFT)
                self._contenido(par, o.marcado, e)
                if k + 1 < len(fila):
                    pf.tab_stops.add_tab_stop(Pt(x + b.ancho_celda), WD_TAB_ALIGNMENT.LEFT)
            if destino is None:
                self.prev_despues = 0.0
                self._registrar("p", par, self.plan.sep_opcion)

    def _filete(self, b: Filete) -> None:
        """Una raya horizontal de ancho completo: un párrafo de 1 pt con borde inferior."""
        par = self.doc.add_paragraph()
        self._formato_vacio(par, 1)
        pf = par.paragraph_format
        pf.space_before, pf.space_after = Pt(max(b.antes - self.prev_despues, 0.0)), Pt(b.despues)
        borde = OxmlElement("w:pBdr")
        abajo = OxmlElement("w:bottom")
        for k, v in (("val", "single"), ("sz", str(max(2, round(b.grosor * 8)))), ("space", "0"), ("color", b.color.lstrip("#").upper())):
            abajo.set(qn("w:" + k), v)
        borde.append(abajo)
        par._p.get_or_add_pPr().append(borde)
        _ordenar(par._p.get_or_add_pPr(), _ORDEN_PPR)
        self.prev_despues = b.despues
        self._registrar("p", par, b.despues)

    def _en_celda(self, celda, bloques: list) -> None:
        """Lo que cabe dentro de una celda (el recuadro «Antes de empezar» y las preguntas en columnas)."""
        for b in bloques:
            if isinstance(b, Parrafo):
                self._parrafo(b, celda)
            elif isinstance(b, Espacio):
                if not self._sin_usar(celda):
                    ultimo = celda.paragraphs[-1].paragraph_format
                    ultimo.space_after = Pt((ultimo.space_after.pt if ultimo.space_after is not None else 0) + b.alto)
            elif isinstance(b, Sangrado):
                self.cont += b.izquierda
                try:
                    self._en_celda(celda, b.hijos)
                finally:
                    self.cont -= b.izquierda
            elif isinstance(b, Grupo):
                self._en_celda(celda, b.hijos)
            elif isinstance(b, Opcion):
                self._opcion(b, celda)
            elif isinstance(b, FilaOpciones):
                self._fila_opciones(b, celda)
            else:
                raise TypeError(f"bloque no admitido en una celda: {type(b).__name__}")

    def _marco(self, m: Marco) -> None:
        """«Antes de empezar»: una tabla de una celda con borde, como el recuadro del PDF."""
        t = self._tabla([self.geo.ancho - self.cont], indent=self.cont, margen=(6, 8, 6, 8))
        celda = t.rows[0].cells[0]
        raya = (0.8, "#000000")
        self._borde(celda, top=raya, left=raya, bottom=raya, right=raya)
        anterior, self.cont = self.cont, 0.0
        try:
            self._en_celda(celda, m.hijos)
        finally:
            self.cont = anterior
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _columnas(self, b: Columnas) -> None:
        """Preguntas cortas en dos columnas: una tabla sin bordes (columna, hueco, columna) con una pregunta por celda.
        Las filas no se parten entre páginas; el pie de página sigue siendo «Página X de Y» de toda la sección."""
        filas = (len(b.hijos) + b.n - 1) // b.n
        t = self._tabla([b.ancho, b.hueco, b.ancho], filas, indent=self.cont, margen=(0, 0, 5, 0))
        self._en_columna = True
        try:
            for i, h in enumerate(b.hijos):
                celda = t.rows[i // b.n].cells[(i % b.n) * 2]
                self._vertical(celda, "top")
                self._en_celda(celda, [h])
        finally:
            self._en_columna = False
        self._registrar("t1", t)             # solo se ata al título que lo precede: una tabla larga no debe viajar entera
        self.prev_despues = 0.0

    @staticmethod
    def _posicion(medios_puntos: int):
        el = OxmlElement("w:position")
        el.set(qn("w:val"), str(medios_puntos))
        return el

    def _recuadro(self, r: Recuadro) -> None:
        """La celda en blanco, con marco, de una respuesta de desarrollo (una tabla de una sola celda)."""
        t = self._tabla([self.geo.ancho - self.cont], indent=self.cont)
        fila = t.rows[0]
        fila.height, fila.height_rule = Pt(r.alto), WD_ROW_HEIGHT_RULE.EXACTLY
        marco = (GROSOR_RECUADRO, "#000000")
        self._borde(fila.cells[0], top=marco, left=marco, bottom=marco, right=marco)
        if r.fondo == "blanco":
            self._vacio(fila.cells[0])
        else:
            # la guía de fondo es una imagen transparente del tamaño de la celda, en su único párrafo
            par = fila.cells[0].paragraphs[0]
            pf = par.paragraph_format
            pf.space_before, pf.space_after = Pt(0), Pt(0)
            pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
            ancho, alto = self.geo.ancho - self.cont - 2 * GROSOR_RECUADRO - 1, r.alto - 2 * GROSOR_RECUADRO - 3
            self._foto(par.add_run(), imagen_fondo(r.fondo, ancho, alto), ancho, alto)
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _vacio(self, celda) -> None:
        par = celda.paragraphs[0]
        self._formato_vacio(par, 1)

    # ---- tablas ----
    def _tabla(self, anchos: List[float], filas: int = 1, indent: float = 0.0, margen: Tuple[float, float, float, float] = (0, 0, 0, 0)):
        """Una tabla de ancho fijo y sin bordes. `margen` = (arriba, derecha, abajo, izquierda) de cada celda, en pt."""
        if self._ultimo and self._ultimo[0] in ("t", "t1"):
            sep = self.doc.add_paragraph()                  # dos tablas pegadas se funden en una: se separan
            self._formato_vacio(sep, 1)
        t = self.doc.add_table(rows=filas, cols=len(anchos))
        t.autofit = False
        pr = t._tbl.tblPr
        _hijo(pr, "w:tblW", w=_twips(sum(anchos)), type="dxa")
        _hijo(pr, "w:tblInd", w=_twips(indent), type="dxa")
        mar = _hijo(pr, "w:tblCellMar")
        for lado, v in zip(("top", "left", "bottom", "right"), (margen[0], margen[3], margen[2], margen[1])):
            e = OxmlElement("w:" + lado)
            e.set(qn("w:w"), _twips(v))
            e.set(qn("w:type"), "dxa")
            mar.append(e)
        _ordenar(pr, _ORDEN_TBLPR)
        for i, w in enumerate(anchos):
            t.columns[i].width = Pt(w)
            for fila in t.rows:
                fila.cells[i].width = Pt(w)
        for fila in t.rows:
            trpr = fila._tr.get_or_add_trPr()
            if trpr.find(qn("w:cantSplit")) is None:
                trpr.insert(0, OxmlElement("w:cantSplit"))
        self._ultimo = ("t", t, 0.0)
        return t

    @staticmethod
    def _borde(celda, **lados) -> None:
        """Bordes de una celda: lado=(grosor en pt, color «#rrggbb») con lado en top/left/bottom/right."""
        pr = celda._tc.get_or_add_tcPr()
        b = pr.find(qn("w:tcBorders"))
        if b is None:
            b = OxmlElement("w:tcBorders")
            pr.append(b)
        for lado in ("top", "left", "bottom", "right"):
            if lado in lados:
                grosor, color = lados[lado]
                e = OxmlElement("w:" + lado)
                e.set(qn("w:val"), "single")
                e.set(qn("w:sz"), str(max(2, round(grosor * 8))))
                e.set(qn("w:space"), "0")
                e.set(qn("w:color"), color.lstrip("#").upper())
                b.append(e)
        _ordenar(b, ["top", "left", "start", "bottom", "right", "end", "insideH", "insideV"])
        _ordenar(pr, _ORDEN_TCPR)

    @staticmethod
    def _vertical(celda, donde: str) -> None:
        pr = celda._tc.get_or_add_tcPr()
        v = pr.find(qn("w:vAlign"))
        if v is None:
            v = OxmlElement("w:vAlign")
            pr.append(v)
        v.set(qn("w:val"), donde)
        _ordenar(pr, _ORDEN_TCPR)

    def _tabla_texto(self, b: Tabla) -> None:
        t = self._tabla(b.anchos, len(b.filas), indent=self.cont, margen=(2, 5, 3, 5))
        raya = (0.6, GRIS_CLARO)
        for i, fila in enumerate(b.filas):
            for j, p in enumerate(fila):
                celda = t.rows[i].cells[j]
                self._parrafo(p, celda)
                self._vertical(celda, "top")
                if not b.bordes:
                    self._borde(celda, top=raya, left=raya, bottom=raya, right=raya)
                elif b.bordes == "horizontales":
                    self._borde(celda, top=raya, bottom=raya)
                if b.encabezado and i == 0:
                    sombra = OxmlElement("w:shd")
                    for k, v in (("val", "clear"), ("color", "auto"), ("fill", GRIS_CODIGO.lstrip("#").upper())):
                        sombra.set(qn("w:" + k), v)
                    pr = celda._tc.get_or_add_tcPr()
                    pr.append(sombra)
                    _ordenar(pr, _ORDEN_TCPR)
        if b.encabezado:
            t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))      # se repite en la página siguiente
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _tabla_pareo(self, b: TablaPareo) -> None:
        mitad = (self.geo.ancho - self.geo.sangria) / 2
        t = self._tabla([mitad, mitad], len(b.filas), indent=self.cont, margen=(3, 6, 4, 0))
        for i, (izq, der) in enumerate(b.filas):
            for j, p in enumerate((izq, der)):
                self._parrafo(p, t.rows[i].cells[j])
                self._vertical(t.rows[i].cells[j], "top")
                if i == 0:
                    self._borde(t.rows[i].cells[j], bottom=(0.5, GRIS_CLARO))
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _tabla_huecos(self, b: TablaHuecos) -> None:
        g = self.geo
        t = self._tabla([28.35, g.ancho - g.sangria - 28.35], len(b.filas), indent=self.cont, margen=(5, 0, 5, 0))
        for i, (num, celda) in enumerate(b.filas):
            self._parrafo(num, t.rows[i].cells[0])
            for p in celda:
                self._parrafo(p, t.rows[i].cells[1])
            for c in t.rows[i].cells:
                self._vertical(c, "top")
                if i < len(b.filas) - 1:
                    self._borde(c, bottom=(0.4, GRIS_CLARO))
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _rejilla(self, b: RejillaBurbujas) -> None:
        g = self.geo
        t = self._tabla([g.ancho / b.columnas] * b.columnas, len(b.celdas), margen=(1, 8, 1, 0))
        fe = FUENTES[self.plan.clave_fuente_p][1][0]
        e = Estilo("p", 9, 19, negrita=True, nombre="burbujas")
        for i, fila in enumerate(b.celdas):
            for j, bur in enumerate(fila):
                celda = t.rows[i].cells[j]
                if bur is None:
                    self._vacio(celda)
                    continue
                par = self._nuevo(celda)
                par.style = self.doc.styles[self._estilo(e)]
                par.paragraph_format.keep_together = True
                etiqueta = f"{bur.num}." if bur.num else ""
                x0 = b.sangria or max(24.0, pdfmetrics.stringWidth(etiqueta, self.plan.fuente_p + "-B", 9) + HUECO_NUMERO)
                if etiqueta:                   # alineados por el punto, como en el PDF
                    par.paragraph_format.tab_stops.add_tab_stop(Pt(x0 - HUECO_NUMERO), WD_TAB_ALIGNMENT.RIGHT)
                    etiqueta = "\t" + etiqueta
                if b.caja:
                    # casillas pegadas: un solo tabulador, sin separación entre una y otra
                    par.paragraph_format.tab_stops.add_tab_stop(Pt(x0), WD_TAB_ALIGNMENT.LEFT)
                    self._run(par, etiqueta, e)
                    par.add_run("\t")
                    for letra in bur.letras:
                        r = par.add_run()
                        self._foto(r, imagen_celda(letra, letra in bur.marcadas, fe), PASO_BURBUJAS, 15)
                        r._r.get_or_add_rPr().append(self._posicion(-4))
                    continue
                for k in range(len(bur.letras)):
                    par.paragraph_format.tab_stops.add_tab_stop(Pt(x0 + k * PASO_BURBUJAS), WD_TAB_ALIGNMENT.LEFT)
                self._run(par, etiqueta, e)
                for letra in bur.letras:
                    par.add_run("\t")
                    r = par.add_run()
                    self._foto(r, imagen_burbuja(letra, bur.redonda, letra in bur.marcadas, fe), 13.2, 13.2)
                    r._r.get_or_add_rPr().append(self._posicion(-4))
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _huecos(self, h: Huecos) -> None:
        """«6.  1. ______  2. ______»: cada línea es un párrafo con tabuladores; la raya es el relleno del tabulador."""
        e = Estilo("p", h.tam, PASO_HUECOS, negrita=True, nombre="respuestas")
        for r, fila in enumerate(h.lineas):
            par = self.doc.add_paragraph(style=self._estilo(e))
            pf = par.paragraph_format
            pf.keep_together = True
            if self.cont:
                pf.left_indent = Pt(self.cont)
            if r == 0 and h.num:
                pf.tab_stops.add_tab_stop(Pt(fila[0][0] - HUECO_NUMERO_RAYA), WD_TAB_ALIGNMENT.RIGHT)
                self._run(par, f"\t{h.num}.", e)
            for x, etiqueta, valor, w_et, largo, tam_v in fila:
                fin = x + w_et + largo
                if etiqueta:
                    pf.tab_stops.add_tab_stop(Pt(x + w_et - HUECO_ETIQUETA), WD_TAB_ALIGNMENT.RIGHT)
                else:
                    pf.tab_stops.add_tab_stop(Pt(x), WD_TAB_ALIGNMENT.LEFT)
                par.add_run("\t")
                if etiqueta:
                    self._run(par, etiqueta, e)
                    pf.tab_stops.add_tab_stop(Pt(x + w_et), WD_TAB_ALIGNMENT.LEFT)
                    par.add_run("\t")
                if valor:
                    pf.tab_stops.add_tab_stop(Pt(x + w_et + largo / 2), WD_TAB_ALIGNMENT.CENTER, WD_TAB_LEADER.LINES)
                    par.add_run("\t")
                    r_valor = self._run(par, valor, e, tam=tam_v)
                    r_valor.underline = True
                pf.tab_stops.add_tab_stop(Pt(fin), WD_TAB_ALIGNMENT.LEFT, WD_TAB_LEADER.LINES)
                par.add_run("\t")
            self.prev_despues = 0.0
            self._registrar("p", par, 0.0)

    # ---- encabezado de la primera hoja ----
    def _logos(self, b: LogosCabecera) -> None:
        g = self.geo
        t = self._tabla([b.lado, g.ancho - 2 * b.lado, b.lado])
        izq, centro, der = t.rows[0].cells
        for celda in (izq, centro, der):
            self._vertical(celda, "center")
        if b.izquierdo:
            self._imagen_suelta(b.izquierdo, izq)
        for p in b.centro:
            self._parrafo(p, centro)
        if b.derecho:
            self._imagen_suelta(b.derecho, der)
        for celda in (izq, der):
            if self._sin_usar(celda):
                self._vacio(celda)
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _cuadro(self, b: CuadroEstudiante) -> None:
        t = self._tabla(b.anchos, 2, margen=(0, 0, 0, 6))
        for i, fila in enumerate(b.filas):
            t.rows[i].height, t.rows[i].height_rule = Pt(b.alto_fila), WD_ROW_HEIGHT_RULE.EXACTLY
            for j, c in enumerate(fila):
                celda = t.rows[i].cells[j]
                self._vertical(celda, "center")
                self._borde(celda, top=(0.8, "#000000"), left=(0.8, "#000000"), bottom=(0.8, "#000000"), right=(0.8, "#000000"))
                if isinstance(c, Parrafo):
                    self._parrafo(c, celda)
                else:
                    self._vacio(celda)
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _tabla_puntos(self, b: TablaPuntos) -> None:
        t = self._tabla(b.anchos, len(b.filas), margen=(0, 4, 0, 4))
        raya = (0.8, "#000000")
        for i, fila in enumerate(b.filas):
            t.rows[i].height, t.rows[i].height_rule = Pt(b.altos[i]), WD_ROW_HEIGHT_RULE.EXACTLY
            for j, c in enumerate(fila):
                celda = t.rows[i].cells[j]
                self._vertical(celda, "center")
                self._borde(celda, top=raya, left=raya, bottom=raya, right=raya)
                if isinstance(c, Parrafo):
                    self._parrafo(c, celda)
                else:
                    self._vacio(celda)
                if i < len(b.filas) - 1:                       # un cuadro no se parte entre dos páginas
                    celda.paragraphs[0].paragraph_format.keep_with_next = True
        self._registrar("t", t)
        self.prev_despues = 0.0

    def _fila_docente(self, b: FilaDocente) -> None:
        anchos = [b.ancho_izquierda] + ([b.ancho_nota] if b.nota else [])
        t = self._tabla(anchos)
        for j, p in enumerate([b.izquierda, b.nota][:len(anchos)]):
            celda = t.rows[0].cells[j]
            self._vertical(celda, "bottom")
            if p is not None:
                self._parrafo(p, celda)
            else:
                self._vacio(celda)
        self._registrar("t", t)
        self.prev_despues = 0.0

    # ---- secciones, encabezados y pies ----
    def _campo(self, par, instruccion: str, e: Estilo, valor: str = "1") -> None:
        def run(hijo):
            r = par.add_run()
            r._r.append(hijo)
            return r
        c = OxmlElement("w:fldChar")
        c.set(qn("w:fldCharType"), "begin")
        run(c)
        t = OxmlElement("w:instrText")
        t.set(qn("xml:space"), "preserve")
        t.text = f" {instruccion} "
        run(t)
        c = OxmlElement("w:fldChar")
        c.set(qn("w:fldCharType"), "separate")
        run(c)
        par.add_run(valor)
        c = OxmlElement("w:fldChar")
        c.set(qn("w:fldCharType"), "end")
        run(c)

    def _pie(self, parte) -> None:
        """Un solo renglón, como en el PDF: los datos del docente y «Página X de Y», donde diga la posición."""
        texto, numero = self.plan.pie_texto, self.plan.pie_numero
        alinear = {"izquierda": 0, "centro": 1, "derecha": 2}[self.plan.pie_posicion]
        e = Estilo("e", 8, 10, color=GRIS, alinear=alinear, nombre="pie")
        parte.is_linked_to_previous = False
        par = parte.paragraphs[0]
        par.style = self.doc.styles[self._estilo(e)]
        if texto:
            self._run(par, texto + (" · " if numero else ""), e)
        if numero:
            self._run(par, "Página ", e)
            self._campo(par, "PAGE", e)
            self._run(par, " de ", e)
            self._campo(par, "SECTIONPAGES", e)

    def _seccion(self, s: Seccion, primera: bool):
        g = self.geo
        sec = self.doc.sections[0] if primera else self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.page_width, sec.page_height = Pt(g.papel[0]), Pt(g.papel[1])
        sec.left_margin, sec.right_margin = Pt(g.m_izq), Pt(g.m_der)
        sec.top_margin, sec.bottom_margin = Pt(g.m_sup), Pt(g.m_inf)
        sec.footer_distance = Pt(max(8.0, max(0.45 * 28.3465, g.m_inf - 0.8 * 28.3465) - 2))
        # Cada sección numera sus páginas desde 1 («Página X de Y» propio).
        pr = sec._sectPr
        for viejo in pr.findall(qn("w:pgNumType")):
            pr.remove(viejo)
        num = OxmlElement("w:pgNumType")
        num.set(qn("w:start"), "1")
        pr.find(qn("w:pgMar")).addnext(num)
        self._pie(sec.footer)                # solo el número de página: las páginas no llevan encabezado
        return sec

    def _seccion_omr(self, s: Seccion, primera: bool) -> None:
        """La hoja corregible con el celular: cada página es UNA imagen del tamaño del papel (las marcas de las esquinas y las
        burbujas tienen posiciones que el texto de Word no debe mover). Sin márgenes ni pie; el diseño es el del PDF."""
        import exportar_pdf                              # aquí y no arriba: exportar_pdf no debe depender del Word
        g = self.geo
        sec = self.doc.sections[0] if primera else self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.page_width, sec.page_height = Pt(g.papel[0]), Pt(g.papel[1])
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Pt(0)
        sec.footer_distance = sec.header_distance = Pt(0)
        sec.footer.is_linked_to_previous = False
        for k, png in enumerate(exportar_pdf.hoja_png(self.plan, s)):
            par = self.doc.add_paragraph()
            par.style = self.doc.styles["Normal"]
            pf = par.paragraph_format
            pf.space_before = pf.space_after = Pt(0)
            pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
            pf.page_break_before = k > 0
            self._foto(par.add_run(), png, g.papel[0], g.papel[1] - 3)

    def construir(self) -> bytes:
        for i, s in enumerate(self.plan.secciones):
            if s.omr:
                self._seccion_omr(s, i == 0)
                self._ultimo = None
                self.prev_despues = 0.0
                continue
            self._seccion(s, i == 0)
            self._ultimo = None
            self.prev_despues = 0.0
            self.bloques(s.bloques)
        buf = io.BytesIO()
        self.doc.save(buf)
        return _rematar(buf.getvalue(), self.usos)


# ── Retoques al archivo ya guardado (fuentes incrustadas, miniatura) ────────

_NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL_FUENTE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font"
_REL_MINIATURA = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
_TIPO_FUENTE = "application/vnd.openxmlformats-officedocument.obfuscatedFont"
_ESTILOS_ARCHIVO = {(False, False): 0, (True, False): 1, (False, True): 2, (True, True): 3}
_ETIQ_INCRUSTAR = {(False, False): "embedRegular", (True, False): "embedBold", (False, True): "embedItalic", (True, True): "embedBoldItalic"}
# settings.xml: lo que va antes de <w:embedTrueTypeFonts/> según el esquema
_ANTES_EMBED = ["writeProtection", "view", "zoom", "removePersonalInformation", "removeDateAndTime", "doNotDisplayPageBoundaries",
                "displayBackgroundShape", "printPostScriptOverText", "printFractionalCharacterWidth", "printFormsData"]


def ofuscar_fuente(datos: bytes, clave: str) -> bytes:
    """Ofusca una fuente para incrustarla en un .docx (ECMA-376, 17.8.1): los primeros 32 bytes se combinan con la
    clave (un GUID) leída al revés. La operación es su propia inversa."""
    llave = bytes.fromhex(clave.strip("{}").replace("-", ""))[::-1]
    sal = bytearray(datos)
    for i in range(min(32, len(sal))):
        sal[i] ^= llave[i % 16]
    return bytes(sal)


def _rematar(docx: bytes, usos: Set[Tuple[str, bool, bool]]) -> bytes:
    entrada = zipfile.ZipFile(io.BytesIO(docx))
    archivos = {n: entrada.read(n) for n in entrada.namelist()}
    orden = [n for n in entrada.namelist()]
    # La plantilla trae una miniatura de un documento en blanco: se quita.
    archivos.pop("docProps/thumbnail.jpeg", None)
    if "_rels/.rels" in archivos:
        rels = etree.fromstring(archivos["_rels/.rels"])
        for r in list(rels):
            if r.get("Type") == _REL_MINIATURA:
                rels.remove(r)
        archivos["_rels/.rels"] = etree.tostring(rels, xml_declaration=True, encoding="UTF-8", standalone=True)
    nuevos: List[str] = []
    incrustar = {(f, b, i) for f, b, i in usos if f in _INCRUSTADAS}
    if incrustar:
        tabla = etree.fromstring(archivos["word/fontTable.xml"])
        rels = etree.Element("Relationships", nsmap={None: "http://schemas.openxmlformats.org/package/2006/relationships"})
        por_fuente: Dict[str, list] = {}
        for f, b, i in sorted(incrustar):
            por_fuente.setdefault(f, []).append((b, i))
        n = 0
        for nombre, variantes in por_fuente.items():
            archivos_ttf = FUENTES[_INCRUSTADAS[nombre]][1]
            for viejo in [x for x in tabla if x.get(f"{{{_NS_W}}}name") == nombre]:
                tabla.remove(viejo)
            fuente = etree.SubElement(tabla, f"{{{_NS_W}}}font", {f"{{{_NS_W}}}name": nombre})
            etree.SubElement(fuente, f"{{{_NS_W}}}charset", {f"{{{_NS_W}}}val": "00"})
            fija = _INCRUSTADAS[nombre] == "codigo"
            etree.SubElement(fuente, f"{{{_NS_W}}}family", {f"{{{_NS_W}}}val": "modern" if fija else "swiss"})
            etree.SubElement(fuente, f"{{{_NS_W}}}pitch", {f"{{{_NS_W}}}val": "fixed" if fija else "variable"})
            for b, i in sorted(variantes, key=lambda v: _ESTILOS_ARCHIVO[v]):
                n += 1
                clave = "{" + str(uuid.uuid4()).upper() + "}"
                ruta = f"word/fonts/font{n}.odttf"
                archivos[ruta] = ofuscar_fuente((_DIR_FUENTES / archivos_ttf[_ESTILOS_ARCHIVO[(b, i)]]).read_bytes(), clave)
                nuevos.append(ruta)
                etree.SubElement(rels, "Relationship", {"Id": f"rId{n}", "Type": _REL_FUENTE, "Target": f"fonts/font{n}.odttf"})
                etree.SubElement(fuente, f"{{{_NS_W}}}{_ETIQ_INCRUSTAR[(b, i)]}",
                                 {f"{{{_NS_R}}}id": f"rId{n}", f"{{{_NS_W}}}fontKey": clave})
        archivos["word/fontTable.xml"] = etree.tostring(tabla, xml_declaration=True, encoding="UTF-8", standalone=True)
        archivos["word/_rels/fontTable.xml.rels"] = etree.tostring(rels, xml_declaration=True, encoding="UTF-8", standalone=True)
        nuevos.append("word/_rels/fontTable.xml.rels")
        tipos = etree.fromstring(archivos["[Content_Types].xml"])
        ns_t = tipos.nsmap[None]
        if not any(d.get("Extension") == "odttf" for d in tipos):
            tipos.insert(0, etree.Element(f"{{{ns_t}}}Default", Extension="odttf", ContentType=_TIPO_FUENTE))
        archivos["[Content_Types].xml"] = etree.tostring(tipos, xml_declaration=True, encoding="UTF-8", standalone=True)
        ajustes = etree.fromstring(archivos["word/settings.xml"])
        if ajustes.find(f"{{{_NS_W}}}embedTrueTypeFonts") is None:
            lugar = 0
            for k, hijo in enumerate(ajustes):
                if etree.QName(hijo).localname in _ANTES_EMBED:
                    lugar = k + 1
            ajustes.insert(lugar, etree.Element(f"{{{_NS_W}}}embedTrueTypeFonts"))
        archivos["word/settings.xml"] = etree.tostring(ajustes, xml_declaration=True, encoding="UTF-8", standalone=True)
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for n in [x for x in orden if x in archivos] + [x for x in nuevos if x not in orden]:
            z.writestr(n, archivos[n])
    return salida.getvalue()


def generar_docx(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                 total_points: float, datos: DatosExamen) -> ResultadoDocx:
    """El Word del examen (y su clave). Mismas preguntas y mismos argumentos que `exportar_pdf.generar_pdf`.
    El «modo folleto» (`datos.plegado`) es solo del PDF: Word para Mac no imprimía bien el libro plegado (recortaba
    la página), así que el Word sale siempre normal."""
    import exportar_pdf                                  # aquí y no arriba: exportar_pdf no debe depender del Word
    plan, _posiciones = exportar_pdf.preparar_plan(questions, answer_key, total_points, replace(datos, plegado=False))
    return ResultadoDocx(docx=_Docx(plan).construir(), preguntas=plan.preguntas, avisos=plan.avisos)
