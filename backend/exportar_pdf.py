"""
exportar_pdf.py — el examen revisado como PDF imprimible, con su clave (2.1).

Es un documento de APOYO: el docente lo guarda o lo imprime junto al Moodle
XML, que sigue siendo lo que se importa a Moodle. El PDF sale de las MISMAS
preguntas y la MISMA clave que el XML y usa los mismos resolutores del modelo
(modelo.py) para decidir qué es correcto, así que no puede discrepar de él. No
inventa nada: lo que no se pudo escribir en papel (un carácter que la fuente
no tiene, una fórmula que no se convierte a texto, una imagen ilegible) se
deja visible o se avisa.

    resultado = generar_pdf(preguntas, answer_key, total_points, datos)
    resultado.pdf, resultado.paginas, resultado.avisos

Desde la 2.8 este módulo SOLO DIBUJA: qué lleva el examen (orden, letras, clave,
indicaciones, medidas) lo decide `plan_impreso.py`, el mismo plan que usa el Word
(`exportar_docx.py`), así que los dos documentos coinciden por construcción.

Maquetación (ReportLab, Platypus): papel Carta o A4, márgenes de 2 cm, cada
pregunta entera en su página mientras quepa, casillas dibujadas como figuras
(círculo = una respuesta, cuadrado = varias; así se imprimen igual en cualquier
fuente y en blanco y negro), «Página X de Y». La CLAVE va en páginas aparte al
final (o sola): cada respuesta con su letra Y su texto, porque Moodle mezcla
las opciones y la letra sola no basta.
"""

import copy
import hashlib
import io
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple, Union

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, HRFlowable, Image as RLImage, Indenter, KeepTogether, NextPageTemplate,
    PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)
from reportlab.platypus.doctemplate import LayoutError

import omr
import plegado
from plan_impreso import (  # noqa: F401  (varios se usan desde fuera: rutas y pruebas)
    CONTENIDOS, DOCUMENTOS_DE, LETRA_PLEGADO, LETRA_PLEGADO_MAX, LETRA_PLEGADO_MIN, FUENTES, GRIS, GRIS_CLARO, GRIS_CODIGO, GROSOR_RECUADRO, LIMITE_CAMPO, LIMITE_INDICACION_PARTE, LIMITE_INSTRUCCIONES, LIMITE_LOGO, LIMITE_NOMBRE_PARTE, LIMITE_VERSION, NOMBRE_PARTE,
    HUECO_ETIQUETA, HUECO_NUMERO, HUECO_NUMERO_RAYA, MARGENES, PAPELES, PASO_BURBUJAS, PASO_CORREGIBLE, PASO_HUECOS, RENGLONES_MAX, RENGLONES_MIN, ROTULOS, TAM_MAX, TAM_MIN,
    Burbujas, Columnas, CuadroEstudiante, DatosExamen, Espacio, Estilo, FilaDocente, FilaOpciones, Filete, Grupo, Huecos, Imagen,
    LineaEstudiante, LogosCabecera, Marco, Opcion, Parrafo, Plan, PuntosNoEnteros, RejillaBurbujas, RejillaCedula, Recuadro, Sangrado, Seccion, Tabla, TablaHuecos,
    HojaCorregible, SaltoPagina, TablaPareo, TablaPuntos, construir_plan, familia_para, revisar_puntos_enteros,
    CEDULA_CORTA, CEDULA_CORTA_AYUDA, COLUMNAS_CEDULA, TITULO_CEDULA, EJEMPLO_CEDULA, TITULO_NUMERO, NUMERO_CORTO,
    BLOQUES_HOJA, COLUMNAS_HOJA, MEDIDAS_HOJA,
    COLUMNAS_VALIDAS, DENSIDADES, ESTILOS_DISENO, ESTILOS_HOJA, FONDOS_RECUADRO, LIMITE_EXTRA, LIMITE_PIE, LIMITE_TIEMPO, MATERIALES, MAX_EXTRA, PIE_CAMPOS, POSICIONES_PIE, pie_desde_campos, PASO_CUADRICULA, PASO_RENGLONES,
)

_FAMILIA = "DejaVu"
_GRIS = colors.HexColor(GRIS)
ALTO_DE_FILA_QUE_SE_PARTE = 300          # pt
_GRIS_CLARO = colors.HexColor(GRIS_CLARO)


@dataclass
class ResultadoPdf:
    pdf: bytes
    paginas: int
    preguntas: int
    avisos: List[str] = field(default_factory=list)
    partes_automaticas: List[Dict[str, str]] = field(default_factory=list)
    hojas: int = 0                       # solo en modo folleto: hojas de papel (cada una por ambas caras)
    posiciones: Optional[Dict[str, List[int]]] = None   # hoja corregible: dónde quedó cada fila de burbujas (ver `omr.py`)


# ── Figuras ─────────────────────────────────────────────────────────────────

class _Casilla(Flowable):
    """Círculo (una respuesta) o cuadrado (varias), dibujado: no depende de ningún glifo."""

    def __init__(self, redonda: bool, lado: float = 8.5):
        super().__init__()
        self.redonda, self.lado = redonda, lado

    def wrap(self, aw, ah):
        return self.lado, self.lado

    def draw(self):
        c = self.canv
        c.setLineWidth(0.8)
        c.setStrokeColor(colors.black)
        if self.redonda:
            c.circle(self.lado / 2, self.lado / 2, self.lado / 2 - 0.4)
        else:
            c.rect(0.4, 0.4, self.lado - 0.8, self.lado - 0.8)


class _Recuadro(Flowable):
    """La celda en blanco, con marco, donde se escribe una respuesta de desarrollo."""

    def __init__(self, alto: float, fondo: str = "blanco"):
        super().__init__()
        self.alto, self.fondo = alto, fondo

    def wrap(self, aw, ah):
        self.ancho = aw
        return aw, self.alto

    def draw(self):
        c = self.canv
        medio = GROSOR_RECUADRO / 2
        self._fondo(c, medio)
        c.setStrokeColor(colors.black)
        c.setLineWidth(GROSOR_RECUADRO)
        c.rect(medio, medio, self.ancho - GROSOR_RECUADRO, self.alto - GROSOR_RECUADRO)

    def _fondo(self, c, borde: float) -> None:
        """Lo que va dentro del marco (gris claro, para guiar la letra sin estorbar): renglones, cuadrícula o puntos."""
        if self.fondo == "blanco":
            return
        c.saveState()
        c.setStrokeColor(_GRIS_CLARO)
        c.setFillColor(_GRIS_CLARO)
        c.setLineWidth(0.4)
        if self.fondo == "renglones":
            y = PASO_RENGLONES
            while y < self.alto - 1:                       # un renglón por «renglón» pedido: la última raya es el marco
                c.line(borde, y, self.ancho - borde, y)
                y += PASO_RENGLONES
        else:
            x = PASO_CUADRICULA
            ys = [PASO_CUADRICULA * k for k in range(1, int(self.alto // PASO_CUADRICULA) + 1) if PASO_CUADRICULA * k < self.alto - 1]
            while x < self.ancho - 1:
                if self.fondo == "cuadricula":
                    c.line(x, borde, x, self.alto - borde)
                else:
                    for y in ys:
                        c.circle(x, y, 0.55, stroke=0, fill=1)
                x += PASO_CUADRICULA
            if self.fondo == "cuadricula":
                for y in ys:
                    c.line(borde, y, self.ancho - borde, y)
        c.restoreState()


class _Lienzo(canvas.Canvas):
    """Pone «Página X de Y» al final, cuando ya se sabe cuántas páginas hay. Cada sección (el examen o el folleto,
    la hoja de respuestas, la clave) numera las suyas: se imprimen y se reparten por separado."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._estados: List[dict] = []

    def showPage(self):
        self._estados.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        por_seccion: Dict[Any, int] = {}
        for estado in self._estados:
            s = estado.get("_seccion")
            por_seccion[s] = por_seccion.get(s, 0) + 1
        vistas: Dict[Any, int] = {}
        for estado in self._estados:
            self.__dict__.update(estado)
            s = estado.get("_seccion")
            vistas[s] = vistas.get(s, 0) + 1
            fuente = getattr(self, "_fuente_pie", _FAMILIA)
            y = getattr(self, "_pie_y", 1.1 * cm)
            self.setFillColor(_GRIS)
            # Un solo renglón: los datos del docente y el número, donde diga la posición.
            partes = [getattr(self, "_pie_texto", "")]
            if getattr(self, "_pie_numero", True):
                partes.append(f"Página {vistas[s]} de {por_seccion[s]}")
            renglon = " · ".join(p for p in partes if p)
            if renglon:
                self.setFont(familia_para(fuente, renglon), 8)
                izq = getattr(self, "_margen_izq", 2 * cm)
                der = self._pagesize[0] - getattr(self, "_margen_der", 2 * cm)
                posicion = getattr(self, "_pie_posicion", "derecha")
                if posicion == "izquierda":
                    self.drawString(izq, y, renglon)
                elif posicion == "centro":
                    self.drawCentredString((izq + der) / 2, y, renglon)
                else:
                    self.drawRightString(der, y, renglon)
            super().showPage()
        super().save()


class _LienzoDeMedida(_Lienzo):
    """Coloca todo igual que `_Lienzo` pero no pinta ni escribe el archivo: para saber dónde cae cada burbuja y cuántas
    páginas salen. Pintar era lo caro, y `_elegir_diseno` mide la hoja muchas veces (con pintura, cada cambio de página
    de la vista previa tardaba más de medio segundo)."""

    def _nada(self, *args, **kwargs):
        pass

    circle = rect = roundRect = line = lines = grid = drawPath = drawText = _nada
    drawString = drawCentredString = drawRightString = _nada
    drawImage = drawInlineImage = save = _nada
    setFillColor = setStrokeColor = setLineWidth = _nada

    def showPage(self):
        self._startPage()


class _ConAltoDe(Paragraph):
    """Un párrafo que ocupa el alto de otro: en la clave que se escanea nada puede correrse respecto a la hoja."""

    def __init__(self, texto: str, estilo: ParagraphStyle, modelo: Union[str, Paragraph]):
        super().__init__(texto, estilo)
        self._texto = texto
        self._modelo = modelo if isinstance(modelo, Paragraph) else Paragraph(modelo, estilo)

    def wrap(self, aw, ah):
        ancho, alto = super().wrap(aw, ah)
        self.height = max(alto, self._modelo.wrap(aw, ah)[1])
        return ancho, self.height

    def split(self, aw, ah):
        """Se parte donde se parte el otro (la hoja y su clave cambian de página en el mismo sitio); el texto va en el
        primer trozo donde cabe entero."""
        propio = Paragraph(self._texto, self.style).wrap(aw, ah)[1]
        trozos = self._modelo.split(aw, ah)
        if len(trozos) < 2:
            return []
        altos = [t.wrap(aw, ah)[1] for t in trozos]
        donde = next((i for i, alto in enumerate(altos) if propio <= alto), len(trozos) - 1)
        return [_ConAltoDe(self._texto if i == donde else "", self.style, t) for i, t in enumerate(trozos)]


class _LineaEstudiante(Flowable):
    """«NOMBRE: ________ GRUPO: ____»: la raya del nombre usa todo lo que deja el grupo."""

    ALTO = 24

    def __init__(self, grupo: str, tam: float, fam: str):
        super().__init__()
        self.grupo, self.tam, self.fam = grupo, tam, fam

    def wrap(self, aw, ah):
        self.aw = aw
        return aw, self.ALTO

    def draw(self):
        c, tam, y = self.canv, self.tam, 7
        negrita = self.fam + "-B"
        rot_n, rot_g = "NOMBRE:", "GRUPO:"
        ancho_n, ancho_g = (pdfmetrics.stringWidth(t, negrita, tam) for t in (rot_n, rot_g))
        fam_valor = familia_para(self.fam, self.grupo)
        valor = self.grupo
        while valor and pdfmetrics.stringWidth(valor, fam_valor, tam) > self.aw * 0.3:
            valor = valor[:-2].rstrip() + "…" if len(valor) > 1 else ""
        hueco_g = max(pdfmetrics.stringWidth(valor, fam_valor, tam), 70) if valor else 90
        x_g = self.aw - hueco_g - 5 - ancho_g
        c.saveState()
        c.setFillColor(colors.black)
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.7)
        c.setFont(negrita, tam)
        c.drawString(0, y, rot_n)
        c.drawString(x_g, y, rot_g)
        c.line(ancho_n + 5, y - 2, x_g - 14, y - 2)
        if valor:
            c.setFont(fam_valor, tam)
            c.drawString(x_g + ancho_g + 5, y, valor)
        else:
            c.line(x_g + ancho_g + 5, y - 2, self.aw, y - 2)
        c.restoreState()


class _Burbujas(Flowable):
    """Fila de una hoja de respuestas de opción: el número y una burbuja con su letra por opción (círculo = una
    respuesta, cuadro = varias). Con `marcadas` es la clave: esas burbujas van rellenas."""

    PASO = PASO_BURBUJAS

    def __init__(self, num: int, letras: List[str], redonda: bool, marcadas=(), fam: str = _FAMILIA, caja: bool = False,
                 rotulo: str = "", clave: str = "", registro=None, sangria: float = 0.0, paso: float = PASO_BURBUJAS, alto: float = 19):
        super().__init__()
        self.num, self.letras, self.redonda, self.marcadas, self.fam, self.caja = num, list(letras), redonda, set(marcadas), fam, caja
        self.rotulo, self.clave, self.registro = rotulo, clave, registro      # `registro(clave, k, x, y)`: dónde quedó cada burbuja
        self.sangria = sangria                                              # 0 = según su rótulo (24 pt o más)
        self.PASO, self.alto = paso, alto

    def wrap(self, aw, ah):
        self.aw = aw
        return aw, self.alto

    def draw(self):
        c = self.canv
        c.saveState()
        c.translate(0, (self.alto - 19) / 2)        # el dibujo mide 19; en un renglón más alto va al centro
        c.setFont(self.fam + "-B", 9)
        c.setFillColor(colors.black)
        etiqueta = self.rotulo or (f"{self.num}." if self.num else "")
        x = self.sangria or max(24, pdfmetrics.stringWidth(etiqueta, self.fam + "-B", 9) + HUECO_NUMERO)
        c.drawRightString(x - HUECO_NUMERO, 5, etiqueta)          # alineados por el punto: «1.» y «11.» quedan igual de cerca
        r = 6.6
        for k, letra in enumerate(self.letras):
            lleno = letra in self.marcadas
            if self.registro is not None and self.clave:
                self.registro(self.clave, k, *c.absolutePosition(x + r, 9.5))        # el centro de la burbuja, en el papel
            c.setLineWidth(0.8)
            c.setStrokeColor(colors.black)
            c.setFillColor(colors.black if lleno else colors.white)
            if self.caja:
                # casillas pegadas, como una tabla: el estudiante marca una X dentro de la suya
                c.rect(x, 2, self.PASO, 15, stroke=1, fill=1)
                c.setFillColor(colors.white if lleno else _GRIS)
                c.setFont(self.fam, 7.5)
                c.drawCentredString(x + self.PASO / 2, 7, letra)
            elif self.redonda:
                c.circle(x + r, 9.5, r, stroke=1, fill=1)
            else:
                c.rect(x, 9.5 - r, 2 * r, 2 * r, stroke=1, fill=1)
            if not self.caja:
                c.setFillColor(colors.white if lleno else colors.black)
                c.setFont(self.fam, 7)
                c.drawCentredString(x + r, 7.2, letra)
            x += self.PASO
        c.restoreState()


# ── Cuadrícula de la cédula (3.20) ─────────────────────────────────────────
_R = 6.6                                              # radio de las burbujas, como en el resto de la hoja
_HUECO_CAMPOS = 10                                    # separación entre letra, provincia, tomo y asiento


def _burbuja_cedula(c, x: float, y: float, texto: str, fam: str) -> None:
    c.setLineWidth(0.8)
    c.setStrokeColor(colors.black)
    c.setFillColor(colors.white)
    c.circle(x, y, _R, stroke=1, fill=1)
    c.setFillColor(colors.black)
    c.setFont(fam, 5.5 if len(texto) > 1 else 7)
    c.drawCentredString(x, y - (2 if len(texto) > 1 else 2.3), texto)


def _casilla_cedula(c, x: float, y: float, alto: float = 18) -> None:
    """La casilla donde se escribe la cifra, centrada en (x, y)."""
    c.setLineWidth(0.6)
    c.setStrokeColor(colors.black)
    c.rect(x - 7.5, y - alto / 2, 15, alto, stroke=1, fill=0)


class _Cedula(Flowable):
    """La cuadrícula de la primera hoja: una columna de letras y las de provincia, tomo y asiento, cada una con
    su casilla para escribir y sus burbujas de arriba abajo. A su derecha, lo que traiga el plan (cómo llenarla)."""

    ANCHO = (1 + sum(omr.CED_CAMPOS)) * omr.CED_PASO_PT + 3 * _HUECO_CAMPOS
    ALTO = 12 + 10 + 21 + 10 * omr.CED_PASO_PT

    ALTO_EJEMPLO = 34                 # las casillas llenas del ejemplo y sus rótulos

    def __init__(self, lado: list, tras: list, fam: str = _FAMILIA, registro=None, numero: int = 0):
        super().__init__()
        self.lado, self.tras, self.fam, self.registro, self.numero = lado, tras, fam, registro, numero
        if numero:
            self.ANCHO = numero * omr.CED_PASO_PT       # solo las columnas de ese número

    def wrap(self, aw, ah):
        self.aw, ancho = aw, aw - self.ANCHO - 14
        self.debajo = ancho < 170                 # márgenes anchos: al lado no cabe la explicación
        if self.debajo:
            ancho = aw
        self.medidas = [(f, f.wrap(ancho, 10_000)[1]) for f in self.lado]
        self.medidas_tras = [(f, f.wrap(ancho, 10_000)[1]) for f in self.tras]
        texto = self.ALTO_EJEMPLO + sum(h + f.getSpaceBefore() + f.getSpaceAfter() for f, h in self.medidas + self.medidas_tras)
        self.alto = self.ALTO + texto if self.debajo else max(self.ALTO, texto)
        return aw, self.alto

    def draw(self):
        c, fam, paso = self.canv, self.fam, omr.CED_PASO_PT
        arriba = self.alto
        c.setFillColor(colors.black)
        c.setFont(fam + "-B", 9)
        c.drawString(0, arriba - 9, TITULO_NUMERO if self.numero else TITULO_CEDULA)
        y_rotulo, y_casilla, y_primera = arriba - 20, arriba - 33, arriba - 43 - paso / 2
        columnas = []                                 # [(x, [textos de sus burbujas])]
        x = paso / 2
        if self.numero:
            columnas = [(x + i * paso, list("0123456789")) for i in range(self.numero)]
        else:
            letra, *cifras = COLUMNAS_CEDULA
            columnas.append((x, list(omr.CED_LETRAS)))
            c.setFont(fam, 6.5)
            c.drawCentredString(x, y_rotulo, letra)
            x += paso + _HUECO_CAMPOS
            for nombre, cuantas in zip(cifras, omr.CED_CAMPOS):
                c.setFillColor(colors.black)
                c.setFont(fam, 6.5)
                c.drawCentredString(x + (cuantas - 1) * paso / 2, y_rotulo, nombre)
                for _ in range(cuantas):
                    columnas.append((x, list("0123456789")))
                    x += paso
                x += _HUECO_CAMPOS
        for i, (cx, textos) in enumerate(columnas):
            _casilla_cedula(c, cx, y_casilla)
            for k, texto in enumerate(textos):
                cy = y_primera - k * paso
                _burbuja_cedula(c, cx, cy, texto, fam)
                if self.registro is not None:
                    self.registro(2 if self.numero else 1, i, k, *c.absolutePosition(cx, cy))
        y, x0 = (arriba - self.ALTO, 0) if self.debajo else (arriba, self.ANCHO + 14)
        for f, h in self.medidas:
            y -= f.getSpaceBefore() + h
            f.drawOn(c, x0, y)
            y -= f.getSpaceAfter()
        self._ejemplo(x0, y)
        y -= self.ALTO_EJEMPLO
        for f, h in self.medidas_tras:
            y -= f.getSpaceBefore() + h
            f.drawOn(c, x0, y)
            y -= f.getSpaceAfter()

    def _ejemplo(self, x: float, arriba: float) -> None:
        """Las casillas de una cédula de ejemplo ya llenas, con los ceros delante."""
        c, fam = self.canv, self.fam
        c.saveState()
        c.setLineWidth(0.6)
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.black)
        ejemplo = (("Número", "4567".rjust(self.numero, "0")[-self.numero:]),) if self.numero else EJEMPLO_CEDULA
        for rotulo, cifras in ejemplo:
            c.setFont(fam, 6)
            c.drawCentredString(x + len(cifras) * 6.5, arriba - 27, rotulo)
            c.setFont(fam + "-B", 9)
            for cifra in cifras:
                c.rect(x, arriba - 18, 13, 16, stroke=1, fill=0)
                c.drawCentredString(x + 6.5, arriba - 13, cifra)
                x += 13
            x += 7
        c.restoreState()


ALTO_CEDULA_CORTA = omr.CED_ULTIMAS * omr.CED_PASO_PT + 8      # lo que se reserva arriba en las hojas siguientes


def dibujar_cedula_corta(c, x0: float, arriba: float, fam: str, registro=None, numero: int = 0) -> None:
    """Arriba de las hojas siguientes: las 4 últimas cifras de la cédula, una por fila."""
    paso = omr.CED_PASO_PT
    c.saveState()
    c.setFillColor(colors.black)
    y = arriba - paso / 2
    c.setFont(fam + "-B", 9)
    for k, linea in enumerate(NUMERO_CORTO if numero else CEDULA_CORTA):
        c.drawString(x0, y - 3 - 11 * k, linea)
    c.setFont(fam, 7.5)
    for k, linea in enumerate(CEDULA_CORTA_AYUDA):
        c.drawString(x0, y - 26 - 9.5 * k, linea)
    x_casilla = x0 + 120
    for fila in range(omr.CED_ULTIMAS):
        cy = y - fila * paso
        _casilla_cedula(c, x_casilla, cy, 15)           # una sobre otra: más bajas, para que no se toquen
        for k in range(10):
            cx = x_casilla + 18 + k * paso
            _burbuja_cedula(c, cx, cy, str(k), fam)
            if registro is not None:
                registro(0, fila, k, cx, cy)
    c.restoreState()


class _Huecos(Flowable):
    """Respuestas que se escriben, en una hoja de respuestas: «6.  1. ______  2. ______». Con valores es la clave
    (la respuesta escrita sobre la raya). Las líneas ya vienen repartidas por el plan."""

    PASO = PASO_HUECOS

    def __init__(self, h: Huecos, fam: str = _FAMILIA):
        super().__init__()
        self.num, self.filas, self.tam, self.fam = h.num, h.lineas, h.tam, fam

    def wrap(self, aw, ah):
        return aw, len(self.filas) * self.PASO + 2

    def draw(self):
        c = self.canv
        fb = self.fam + "-B"
        alto = len(self.filas) * self.PASO + 2
        for r, fila in enumerate(self.filas):
            y = alto - (r + 1) * self.PASO + 8
            c.setFillColor(colors.black)
            if r == 0 and self.num:
                c.setFont(fb, self.tam)
                c.drawRightString(fila[0][0] - HUECO_NUMERO_RAYA, y, f"{self.num}.")
            for x, etiqueta, valor, w_et, largo, tam_valor in fila:
                if etiqueta:
                    c.setFont(fb, self.tam)
                    c.drawRightString(x + w_et - HUECO_ETIQUETA, y, etiqueta)
                c.setStrokeColor(colors.black)
                c.setLineWidth(0.7)
                c.line(x + w_et, y - 2, x + w_et + largo, y - 2)
                if valor:
                    c.setFont(familia_para(self.fam, valor) + "-B", tam_valor)
                    c.drawCentredString(x + w_et + largo / 2, y, valor)


class _ConFormula(Paragraph):
    """Un párrafo con fórmulas dibujadas. ReportLab pone la primera línea a un tamaño de letra del borde, así que
    una fórmula más alta se saldría por arriba (sobre lo anterior): este párrafo reserva lo que sobresale."""
    sobra = 0.0

    def wrap(self, ancho, alto):
        w, h = super().wrap(ancho, alto)
        lineas = getattr(self.blPara, "lines", None)
        ascenso = getattr(lineas[0], "ascent", 0.0) if self.blPara.kind == 1 and lineas else 0.0
        self.sobra = max(0.0, ascenso - self.style.fontSize)
        return w, h + self.sobra

    def split(self, ancho, alto):
        # ReportLab dibuja cada línea algo más alta de lo que cuenta al partir el párrafo (con letra de 10 pt, 0,15 pt):
        # en un enunciado de varias páginas el final se metía en el margen de abajo. Esa diferencia se reserva.
        pl = getattr(self, "blPara", None)
        de_mas, L = 0.0, self.style.leading
        if pl is not None and pl.kind == 1:
            usado = 0.0
            for ln in pl.lines:
                cuenta = max(L, ln.ascent - ln.descent)
                usado += cuenta
                if usado > alto:
                    break
                de_mas += max(0.0, max(L * 5 / 6, ln.ascent) + max(L / 6, -ln.descent) - cuenta)
        return super().split(ancho, alto - self.sobra - de_mas)


_IMG_ALTO = re.compile(r'<img [^>]*height="([\d.]+)" valign="(-?[\d.]+)"')


def _sobra(marcado: str, tam: float) -> float:
    """Cuánto baja la línea base de un texto por una fórmula más alta que la letra (0 si no tiene)."""
    return max([0.0] + [float(alto) + float(bajo) - tam for alto, bajo in _IMG_ALTO.findall(marcado)])


# ── El plan, dibujado ───────────────────────────────────────────────────────

# ── Hoja de respuestas que se corrige con el celular ───────────────────────
_MM = 72 / 25.4


def dibujar_marcas_y_tira(c, h: HojaCorregible, pagina: int) -> None:
    """Lo fijo de una página de la hoja corregible: las marcas (esquinas y costados) y la tira de código (`omr.py`).
    Van en el margen: el resto de la hoja se dibuja como siempre."""
    W, H = omr.PAPELES_MM[h.papel]
    alto_pt = c._pagesize[1]
    y_pdf = lambda y: alto_pt - y * _MM
    negro = colors.black
    c.saveState()
    c.setFillColor(negro)
    marcas = [(centro, omr.MARCA) for centro in omr.centros_de_marcas(W, H)]
    marcas += [(centro, omr.MARCA_LATERAL) for centro in omr.centros_laterales(W, H)]
    for (x, y), lado in marcas:                                # negro puro: el celular las usa para enderezar la foto
        c.rect((x - lado / 2) * _MM, y_pdf(y) - lado / 2 * _MM, lado * _MM, lado * _MM, stroke=0, fill=1)
    # (pasada de medir: si la hoja pasa del tope de páginas no se imprime, pero no debe fallar al contarlas)
    for k, bit in enumerate(omr.codigo(h.examen, h.version, min(pagina, omr.MAX_HOJAS - 1))):      # celdas negras = 1, contorno gris = 0
        x0 = omr.tira_x0(W) + k * omr.CELDA + (omr.CELDA - omr.CELDA_LADO) / 2
        y0 = y_pdf(omr.TIRA_Y) - omr.CELDA_LADO / 2 * _MM
        if bit:
            c.setFillColor(negro)
            c.rect(x0 * _MM, y0, omr.CELDA_LADO * _MM, omr.CELDA_LADO * _MM, stroke=0, fill=1)
        else:
            c.setStrokeColor(colors.Color(0.7, 0.7, 0.7))
            c.setLineWidth(0.3)
            c.rect(x0 * _MM, y0, omr.CELDA_LADO * _MM, omr.CELDA_LADO * _MM, stroke=1, fill=0)
    c.restoreState()


def hoja_png(plan: Plan, sec: Seccion, px_por_mm: float = 8.0) -> List[bytes]:
    """Cada página de una sección como imagen PNG (el Word lleva así la hoja corregible: las burbujas y las marcas deben
    quedar donde el celular las espera, y el texto de Word las movería). Se dibuja con el mismo código que el PDF."""
    from pdfium_cerrojo import CERROJO
    import pypdfium2 as pdfium
    pdf, _ = _Dibujante(replace(plan, secciones=[sec])).construir()
    salida = []
    with CERROJO:                                      # PDFium no es segura entre hilos (ver pdfium_cerrojo.py)
        doc = pdfium.PdfDocument(pdf)
        try:
            for i in range(len(doc)):
                imagen = doc[i].render(scale=px_por_mm * 25.4 / 72).to_pil().convert("RGB")
                png = io.BytesIO()
                imagen.save(png, format="PNG", optimize=True)
                salida.append(png.getvalue())
        finally:
            doc.close()
    return salida


class _Dibujante:
    def __init__(self, plan: Plan, simple: bool = False):
        self.plan, self.simple = plan, simple
        self.geo = plan.geo
        self.nombres = {"e": plan.fuente_e, "p": plan.fuente_p}
        self._estilos: Dict[Estilo, ParagraphStyle] = {}
        self.ancho = plan.geo.ancho            # lo que mide la línea ahora (dentro de una columna es menos)
        self._en_celda = False                 # dentro de una columna: las preguntas van en celdas de una tabla
        self._anotando = False                 # ¿la sección que se arma es la hoja corregible? (sus burbujas anotan dónde caen)
        self._hoja_actual = 0                  # página (desde 0) de la hoja corregible que se está dibujando
        self.paginas_omr = 0                   # las de la sección más larga con marcas (la hoja y su clave son iguales)
        self._paginas_de: Dict[str, int] = {}  # sección → cuántas van dibujadas
        self._reg: Dict[str, Dict[int, Tuple[int, float, float]]] = {}   # etiqueta → {burbuja: (página, x mm, y mm)}
        self._ced: Dict[Tuple[int, int], Dict[int, Dict[int, Tuple[float, float]]]] = {}   # (página, vertical) → columna → burbuja → (x, y) mm

    # ---- estilos y párrafos ----
    def _estilo(self, e: Estilo) -> ParagraphStyle:
        if e not in self._estilos:
            fam = self.nombres[e.grupo]
            sufijo = "-BI" if e.negrita and e.cursiva else "-B" if e.negrita else "-I" if e.cursiva else ""
            self._estilos[e] = ParagraphStyle(
                f"e{len(self._estilos)}", fontName=fam + sufijo, fontSize=e.tam, leading=e.leading,
                textColor=colors.HexColor(e.color) if e.color else colors.black, alignment=e.alinear,
                leftIndent=e.sangria, bulletIndent=e.vineta_sangria, bulletFontName=fam + ("-B" if e.vineta_negrita else ""),
                bulletFontSize=e.vineta_tam, spaceBefore=e.antes, spaceAfter=e.despues,
                backColor=colors.HexColor(e.fondo) if e.fondo else None, borderPadding=e.relleno)
        return self._estilos[e]

    def _p(self, p: Parrafo) -> Paragraph:
        estilo = self._estilo(p.estilo)
        if p.alto_de is not None:
            return _ConAltoDe(p.marcado, estilo, p.alto_de)
        if "<img " not in p.marcado:
            return Paragraph(p.marcado, estilo, bulletText=p.vineta)
        estilo = ParagraphStyle(estilo.name + "f", parent=estilo, autoLeading="max")   # la línea crece con la fórmula
        return _ConFormula(p.marcado, estilo, bulletText=p.vineta)

    def _celdas(self, bloques: list) -> list:
        return [self._p(b) if isinstance(b, Parrafo) else b for b in bloques]

    # ---- de bloques del plan a flowables ----
    def piezas(self, bloques: list) -> list:
        salida: list = []
        for b in bloques:
            salida += self.pieza(b)
        return salida

    def pieza(self, b: Any) -> list:
        g = self.geo
        if isinstance(b, Parrafo):
            return [self._p(b)]
        if isinstance(b, Espacio):
            return [Spacer(1, b.alto)]
        if isinstance(b, Imagen):
            return [self._imagen(b)]
        if isinstance(b, Sangrado):
            if self._en_celda:
                # el Indenter solo actúa sobre el marco de la página, no dentro de una celda: aquí la sangría es el relleno de una tabla
                t = Table([[self.piezas(b.hijos)]], colWidths=[self.ancho])
                t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), b.izquierda),
                                       ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
                return [t]
            return [Indenter(left=b.izquierda)] + self.piezas(b.hijos) + [Indenter(left=-b.izquierda)]
        if isinstance(b, Grupo):
            if self._en_celda:
                return self.piezas(b.hijos)
            tabla = b.hijos[-1] if b.hijos else None
            if isinstance(tabla, Columnas) and len(tabla.hijos) > tabla.n:
                # El título de una parte solo se ata a su primera fila de preguntas (como en el Word): atado a la parte entera,
                # una parte que no cabía en lo que quedaba de la hoja saltaba completa y la dejaba casi vacía.
                primera, resto = replace(tabla, hijos=tabla.hijos[:tabla.n]), replace(tabla, hijos=tabla.hijos[tabla.n:])
                return [KeepTogether(self.piezas(b.hijos[:-1] + [primera]))] + self.pieza(resto)
            return [KeepTogether(self.piezas(b.hijos))]
        if isinstance(b, SaltoPagina):
            return [PageBreak()]
        if isinstance(b, TablaPuntos):
            tabla = Table([[self._p(c) if isinstance(c, Parrafo) else c for c in fila] for fila in b.filas],
                          colWidths=b.anchos, rowHeights=b.altos)
            tabla.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                       ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                                       ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
            tabla.splitByRow = 0                 # un cuadro no se parte entre dos páginas
            return [tabla]
        if isinstance(b, Opcion):
            return [self._opcion(b)]
        if isinstance(b, Filete):
            return [HRFlowable(width="100%", thickness=b.grosor, color=colors.HexColor(b.color), spaceBefore=b.antes, spaceAfter=b.despues,
                               lineCap="butt")]
        if isinstance(b, Marco):
            return [self._marco(b)]
        if isinstance(b, FilaOpciones):
            return [self._fila_opciones(b)]
        if isinstance(b, Columnas):
            return self._columnas(b)
        if isinstance(b, Tabla):
            tabla = Table([[self._p(c) for c in fila] for fila in b.filas], colWidths=b.anchos, hAlign="LEFT",
                          repeatRows=1 if b.encabezado else 0)
            estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"),
                      ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                      ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
            if not b.bordes:
                estilo.append(("GRID", (0, 0), (-1, -1), 0.6, _GRIS_CLARO))
            elif b.bordes == "horizontales":
                estilo += [("LINEABOVE", (0, 0), (-1, -1), 0.6, _GRIS_CLARO), ("LINEBELOW", (0, -1), (-1, -1), 0.6, _GRIS_CLARO)]
            if b.encabezado:
                estilo.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(GRIS_CODIGO)))
            tabla.setStyle(TableStyle(estilo))
            # Una fila más alta que media página (una celda con muchísimo texto) se reparte entre dos; sin esto,
            # la que no cabe en una hoja impedía dibujar el PDF.
            tabla.wrap(sum(b.anchos), 1_000_000)
            if max(tabla._rowHeights) > ALTO_DE_FILA_QUE_SE_PARTE:
                tabla.splitInRow, tabla.repeatRows = 1, 0
            return [tabla]
        if isinstance(b, TablaPareo):
            mitad = (g.ancho - g.sangria) / 2
            tabla = Table([[self._p(izq), self._p(der)] for izq, der in b.filas], colWidths=[mitad, mitad])
            tabla.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 0), (-1, 0), 0.5, _GRIS_CLARO)]))
            # Si una celda de la fila lleva una fórmula alta, la otra baja igual: las dos quedan en el mismo renglón.
            for i, fila in enumerate(b.filas):
                sobras = [_sobra(p.marcado, p.estilo.tam) for p in fila]
                for j, s in enumerate(sobras):
                    if s < max(sobras):
                        tabla.setStyle(TableStyle([("TOPPADDING", (j, i), (j, i), 3 + max(sobras) - s)]))
            return [tabla]
        if isinstance(b, TablaHuecos):
            tabla = Table([[self._p(num), self._celdas(celda)] for num, celda in b.filas],
                          colWidths=[1.0 * cm, g.ancho - g.sangria - 1.0 * cm])
            tabla.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                       ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 5),
                                       ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LINEBELOW", (0, 0), (-1, -2), 0.4, _GRIS_CLARO)]))
            return [tabla]
        if isinstance(b, Recuadro):
            return [_Recuadro(b.alto, b.fondo)]
        if isinstance(b, RejillaBurbujas):
            fp = self.nombres["p"]
            registro = self._anotar if self._anotando else None
            celdas = [[_Burbujas(x.num, x.letras, x.redonda, x.marcadas, fp, b.caja, x.rotulo, x.clave, registro, b.sangria, b.paso, b.alto_fila) if x is not None else ""
                       for x in fila] for fila in b.celdas]
            tabla = Table(celdas, colWidths=[g.ancho / b.columnas] * b.columnas, hAlign="CENTER")
            tabla.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                       ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
            return [tabla]
        if isinstance(b, Huecos):
            return [_Huecos(b, self.nombres["p"])]
        if isinstance(b, LogosCabecera):
            izq = self._imagen(b.izquierdo) if b.izquierdo else ""
            der = self._imagen(b.derecho) if b.derecho else ""
            tabla = Table([[izq, [self._p(x) for x in b.centro], der]], colWidths=[b.lado, g.ancho - 2 * b.lado, b.lado])
            tabla.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (0, 0), "LEFT"), ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                                       ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                       ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
            return [tabla]
        if isinstance(b, RejillaCedula):
            al_lado = self.ancho - (b.numero * omr.CED_PASO_PT if b.numero else _Cedula.ANCHO) - 14
            ancho, self.ancho = self.ancho, al_lado if al_lado >= 170 else self.ancho
            lado, tras = self.piezas(b.lado), self.piezas(b.tras)
            self.ancho = ancho
            return [_Cedula(lado, tras, self.nombres["p"], self._anotar_cedula if self._anotando else None, b.numero)]
        if isinstance(b, LineaEstudiante):
            return [_LineaEstudiante(b.grupo, b.tam, self.nombres["p"])]
        if isinstance(b, CuadroEstudiante):
            cuadro = Table([[self._p(c) if isinstance(c, Parrafo) else c for c in fila] for fila in b.filas],
                           colWidths=b.anchos, rowHeights=[b.alto_fila] * 2)
            cuadro.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                        ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
            return [cuadro]
        if isinstance(b, FilaDocente):
            celdas = [self._p(b.izquierda) if b.izquierda else ""]
            anchos = [b.ancho_izquierda]
            if b.nota:
                celdas.append(self._p(b.nota))
                anchos = [b.ancho_izquierda, b.ancho_nota]
            fila = Table([celdas], colWidths=anchos)
            fila.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                      ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
            return [fila]
        raise TypeError(f"bloque desconocido: {type(b).__name__}")

    @staticmethod
    def _imagen(im: Imagen) -> RLImage:
        return RLImage(io.BytesIO(im.datos), width=im.ancho, height=im.alto, hAlign=im.alinear)

    def _opcion(self, o: Opcion) -> Any:
        base = self.plan.estilos["base"]
        if self.simple:
            return self._p(Parrafo(base, ("○ " if o.casilla == "redonda" else "□ ") + o.marcado))
        g = self.geo
        t = Table([[_Casilla(redonda=o.casilla == "redonda"), self._p(Parrafo(self.plan.estilos["opcion"], o.marcado))]],
                  colWidths=[18, self.ancho - g.sangria - 18])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (0, 0), 2.5),
                               ("TOPPADDING", (1, 0), (1, 0), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), self.plan.sep_opcion)]))
        sobra = _sobra(o.marcado, self.plan.estilos["opcion"].tam)
        if sobra:                        # con una fórmula alta el texto baja: la casilla baja lo mismo
            t.setStyle(TableStyle([("TOPPADDING", (0, 0), (0, 0), 2.5 + sobra)]))
        return t

    def _columnas(self, b: Columnas) -> list:
        """Preguntas cortas en dos columnas: de dos en dos, de izquierda a derecha. Cada pareja es una fila de una tabla, que
        no se parte entre páginas (así el Word, con tablas, queda igual y sin cambiar de sección)."""
        if self.simple:                          # si algo no cabió, se rehace sin tablas: una pregunta tras otra
            return self.piezas(b.hijos)
        anterior, antes_celda = self.ancho, self._en_celda
        self.ancho, self._en_celda = b.ancho, True
        try:
            celdas = [self.piezas([h]) for h in b.hijos]
        finally:
            self.ancho, self._en_celda = anterior, antes_celda
        filas = []
        for i in range(0, len(celdas), b.n):
            fila = celdas[i:i + b.n]
            fila += [""] * (b.n - len(fila))
            filas.append([fila[0], "", fila[1]])
        t = Table(filas, colWidths=[b.ancho, b.hueco, b.ancho], hAlign="LEFT")
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        return [t]

    def _marco(self, b: Marco) -> Table:
        """«Antes de empezar»: un recuadro con borde; lo de dentro (párrafos y casillas) se dibuja como siempre."""
        dentro = []
        anterior = self.ancho
        self.ancho = anterior - 16 + self.geo.sangria      # las casillas de dentro no llevan sangría: miden el ancho del marco
        try:
            for h in b.hijos:
                dentro += self.pieza(h)
        finally:
            self.ancho = anterior
        t = Table([[dentro]], colWidths=[self.ancho])
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colors.black), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        t.splitByRow = 0                      # no se parte entre dos páginas
        return t

    def _fila_opciones(self, b: FilaOpciones) -> Table:
        """Varias opciones por renglón: cada una en su celda, con su casilla (si lleva) a la izquierda."""
        con_casilla = bool(b.casilla)
        filas, fila = [], []
        for o in b.opciones:
            texto = self._p(Parrafo(self.plan.estilos["opcion"] if con_casilla else self.plan.estilos["opcion_folleto"], o.marcado)) \
                if con_casilla else self._p(Parrafo(self.plan.estilos["base"], o.marcado))
            fila += [_Casilla(redonda=o.casilla == "redonda"), texto] if con_casilla else [texto]
            if len(fila) == b.columnas * (2 if con_casilla else 1):
                filas.append(fila)
                fila = []
        if fila:
            falta = b.columnas * (2 if con_casilla else 1) - len(fila)
            filas.append(fila + [""] * falta)
        anchos = ([18, b.ancho_celda - 18] if con_casilla else [b.ancho_celda]) * b.columnas
        t = Table(filas, colWidths=anchos, hAlign="LEFT")
        estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                  ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), self.plan.sep_opcion)]
        if con_casilla:
            estilo.append(("TOPPADDING", (0, 0), (-1, -1), 0))
            for j in range(0, len(anchos), 2):
                estilo.append(("TOPPADDING", (j, 0), (j, -1), 2.5))
        t.setStyle(TableStyle(estilo))
        return t

    # ---- hoja corregible: dónde quedó cada burbuja ----
    def _anotar(self, clave: str, k: int, x_pt: float, y_pt: float) -> None:
        self._reg.setdefault(clave, {})[k] = (self._hoja_actual, x_pt / _MM, (self.geo.papel[1] - y_pt) / _MM)

    def _anotar_cedula(self, vertical: int, columna: int, k: int, x_pt: float, y_pt: float) -> None:
        grupo = self._ced.setdefault((self._hoja_actual, vertical), {})
        grupo.setdefault(columna, {})[k] = (x_pt / _MM, (self.geo.papel[1] - y_pt) / _MM)

    def rejillas_de_cedula(self) -> List[List[int]]:
        """[[hoja, vertical, paso, x1, y1, x2, y2, …]] de cada hoja: la primera burbuja de cada columna (vertical)
        o fila (horizontal) en décimas de milímetro y el paso en centésimas."""
        salida = []
        for (hoja, vertical), lineas in sorted(self._ced.items()):
            primera = lineas[0]
            ultima = max(primera)
            paso = (primera[ultima][1 if vertical else 0] - primera[0][1 if vertical else 0]) / ultima
            puntos = [round(v * 10) for i in sorted(lineas) for v in lineas[i][0]]
            salida.append([hoja, vertical, round(paso * 100), *puntos])
        return salida

    def posiciones(self, esperadas: Dict[str, int]) -> Dict[str, List[int]]:
        """{etiqueta de la fila: [hoja, x, y, paso]} de cada fila de la hoja corregible: la hoja desde 0, la primera
        burbuja (centro) y y en décimas de milímetro, y el paso entre burbujas en centésimas. `esperadas` = cuántas
        burbujas lleva cada fila; si falta alguna, o una fila se partió entre dos renglones, lanza ValueError."""
        salida: Dict[str, List[int]] = {}
        for clave, n in esperadas.items():
            d = self._reg.get(clave)
            if not d or sorted(d) != list(range(n)):
                raise ValueError(f"la fila {clave} no se dibujó completa")
            hojas = {d[k][0] for k in d}
            ys = [d[k][2] for k in d]
            if len(hojas) != 1 or max(ys) - min(ys) > 0.2:
                raise ValueError(f"la fila {clave} quedó partida")
            xs = [d[k][1] for k in range(n)]
            paso = (xs[-1] - xs[0]) / (n - 1) if n > 1 else PASO_CORREGIBLE / _MM
            if n > 1 and any(abs(xs[k] - (xs[0] + k * paso)) > 0.05 for k in range(n)):
                raise ValueError(f"la fila {clave} no tiene sus burbujas parejas")
            salida[clave] = [hojas.pop(), round(xs[0] * 10), round(sum(ys) / n * 10), round(paso * 100)]
        return salida

    # ---- pie de página y documento ----
    def _al_empezar_pagina(self, sec: Seccion, siguiente: bool = False):
        """Lo que cada página necesita saber para su pie. Las páginas no llevan encabezado, solo el número."""
        g, fe, plan = self.geo, self.plan.fuente_e, self.plan

        marcas = plan.corregible if sec.omr else None

        def preparar(c, doc):
            c._seccion = sec.id                      # para «Página X de Y» dentro de su sección (ver _Lienzo)
            if marcas is not None:                   # la hoja que corrige el celular: marcas y tira en el margen de cada página
                self._hoja_actual = self._paginas_de.get(sec.id, 0)
                dibujar_marcas_y_tira(c, marcas, self._hoja_actual)
                if siguiente and marcas.cedula:      # en las hojas siguientes, las 4 últimas cifras arriba
                    dibujar_cedula_corta(c, g.m_izq, g.papel[1] - g.m_sup, self.nombres["p"], self._anotar_cedula, marcas.numero)
                self._paginas_de[sec.id] = self._hoja_actual + 1
                self.paginas_omr = max(self.paginas_omr, self._hoja_actual + 1)
            c._margen_der = g.m_der                  # el pie va dentro del margen inferior, a la altura que quepa
            c._pie_y = max(0.45 * cm, g.m_inf - 0.8 * cm)
            c._fuente_pie = fe
            c._margen_izq = g.m_izq
            c._pie_texto, c._pie_numero, c._pie_posicion = self.plan.pie_texto if sec.pie is None else sec.pie, self.plan.pie_numero, self.plan.pie_posicion
        return preparar

    def construir(self, solo_medir: bool = False):
        """(PDF, páginas). Con `solo_medir` no hay PDF: quedan las posiciones de las burbujas y la cuenta de páginas."""
        g, plan = self.geo, self.plan
        buf = io.BytesIO()
        doc = BaseDocTemplate(buf, pagesize=g.papel, leftMargin=g.m_izq, rightMargin=g.m_der,
                              topMargin=g.m_sup, bottomMargin=g.m_inf, title=plan.meta["titulo"],
                              author=plan.meta["autor"], subject=plan.meta["materia"], creator="Cátedra")
        marco = lambda menos=0: Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height - menos, id="m", leftPadding=0,
                                      rightPadding=0, topPadding=0, bottomPadding=0)
        plantillas = []
        for s in plan.secciones:
            con_cedula = s.omr and plan.corregible is not None and plan.corregible.cedula
            plantillas.append(PageTemplate(id=s.id, frames=[marco()], onPage=self._al_empezar_pagina(s),
                                           autoNextPageTemplate=f"{s.id}+" if con_cedula else None))
            if con_cedula:
                plantillas.append(PageTemplate(id=f"{s.id}+", frames=[marco(ALTO_CEDULA_CORTA)],
                                               onPage=self._al_empezar_pagina(s, siguiente=True)))
        doc.addPageTemplates(plantillas)
        historia: list = []
        for i, sec in enumerate(plan.secciones):
            if i:
                historia.extend([NextPageTemplate(sec.id), PageBreak()])
            self._anotando = sec.omr
            historia += self.piezas(sec.bloques)
        self._anotando = False
        doc.build(historia, canvasmaker=_LienzoDeMedida if solo_medir else _Lienzo)
        return buf.getvalue(), doc.page


# El acomodo ya elegido, por lo que entra en la hoja: cambiar de documento en la vista previa o pedir el código QR de la
# evaluación que se está viendo no vuelve a medir.
_DISENOS: "OrderedDict[bytes, tuple]" = OrderedDict()
_DISENOS_MAX = 32                       # caben todas las versiones de un examen (tope 12) con varios cambios de ajustes
_DISENOS_CERROJO = threading.Lock()


def _elegir_diseno(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]], total_points: float,
                   datos: DatosExamen):
    """(diseño, páginas, posiciones, rejillas de cédula) de la hoja corregible que mejor aprovecha el papel. Se arma y se
    dibuja SOLO la hoja con cada medida y cada tope de columnas. Gana, en este orden: menos páginas; que la primera no se
    quede sin preguntas; menos páginas con burbujas (una foto menos por estudiante); menos renglones de burbujas (no dejar
    media hoja en blanco al lado de una columna larga); bloques enteros; la medida más holgada; y más columnas. La clave
    usa el mismo diseño (es la misma hoja rellena)."""
    sola = replace(datos, documento="hoja")
    huella = hashlib.sha256(repr((questions, answer_key, total_points, sola)).encode("utf-8", "surrogatepass")).digest()
    with _DISENOS_CERROJO:
        elegido = _DISENOS.get(huella)
        if elegido is not None:
            _DISENOS.move_to_end(huella)
    if elegido is None:
        elegido = _medir_disenos(questions, answer_key, total_points, sola)
        with _DISENOS_CERROJO:
            _DISENOS[huella] = elegido
            while len(_DISENOS) > _DISENOS_MAX:
                _DISENOS.popitem(last=False)
    return copy.deepcopy(elegido)


def _medir_disenos(questions, answer_key, total_points, sola: DatosExamen):
    """Las medidas de `_elegir_diseno`, una por una, sobre `sola` (solo la hoja)."""
    mejor, vistos, fallo = None, set(), None
    for corto, por_bloque in enumerate(BLOQUES_HOJA):
        for nivel, (paso, alto_fila) in enumerate(MEDIDAS_HOJA):
            for menos, tope in enumerate(COLUMNAS_HOJA):
                diseno = (paso, alto_fila, por_bloque, tope)
                prueba = construir_plan(questions, answer_key, total_points, replace(sola, diseno_hoja=diseno))
                sec = next(s for s in prueba.secciones if s.omr)
                firma = tuple((r.columnas, r.paso, r.alto_fila, r.celdas)
                              for g in sec.bloques if isinstance(g, Grupo) for r in g.hijos if isinstance(r, RejillaBurbujas))
                if repr(firma) in vistos:      # el mismo dibujo que otro ya medido
                    continue
                vistos.add(repr(firma))
                medidor = _Dibujante(replace(prueba, secciones=[sec]))
                try:
                    medidor.construir(solo_medir=True)
                    posiciones = medidor.posiciones({f.etiqueta: len(f.letras) for f in prueba.corregible.filas})
                except (LayoutError, ValueError) as exc:
                    fallo = exc
                    continue
                renglones = sum(len(celdas) for _, _, _, celdas in firma)
                marca = (medidor.paginas_omr, all(p[0] != 0 for p in posiciones.values()), len({p[0] for p in posiciones.values()}),
                         renglones, corto, nivel, menos)
                if mejor is None or marca < mejor[0]:
                    mejor = (marca, diseno, medidor.paginas_omr, posiciones, medidor.rejillas_de_cedula())
                if mejor[2] == 1:
                    return mejor[1:]
    if mejor is None:
        raise fallo or ValueError("no hay ningún diseño que quepa")
    return mejor[1:]


def preparar_plan(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]], total_points: float,
                  datos: DatosExamen) -> Tuple[Plan, Optional[Dict[str, List[int]]]]:
    """El plan listo para dibujar y, si lleva la hoja que corrige el celular, dónde quedó cada fila de burbujas.
    Esa hoja se mide con una pasada aparte (solo ella) y de lo medido sale el identificador de su tira: si después de
    imprimir cambia lo que está en el papel (diseño, opciones o su orden), el celular lo nota. Si la hoja no cabe en el tope de
    páginas o alguna fila no se puede dibujar entera, el plan vuelve a la hoja de siempre, con su aviso."""
    plan = construir_plan(questions, answer_key, total_points, datos)
    h = plan.corregible
    if h is None:
        return plan, None
    motivo = ""
    try:
        diseno, paginas, posiciones, rejillas = _elegir_diseno(questions, answer_key, total_points, datos)
        if paginas > omr.MAX_HOJAS:
            motivo = f"La hoja para el celular necesitaría {paginas} páginas y el máximo es {omr.MAX_HOJAS}"
    except (LayoutError, ValueError) as exc:
        motivo = f"La hoja para el celular no se pudo armar ({exc})"
    if motivo:
        plan = construir_plan(questions, answer_key, total_points, replace(datos, hoja_corregible=False))
        plan.avisos.append(f"{motivo}: la hoja de respuestas sale como siempre.")
        return plan, None
    plan = construir_plan(questions, answer_key, total_points, replace(datos, diseno_hoja=diseno))
    h = plan.corregible
    h.rejillas = rejillas
    h.examen = omr.id_de_papel(h.papel, h.filas, posiciones, h.rejillas)
    return plan, posiciones


def generar_pdf(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                total_points: float, datos: DatosExamen) -> ResultadoPdf:
    """El PDF del examen (y su clave). `questions` y `answer_key` son los mismos que recibe
    xml_builder.build_xml: aquí no se valida (lo hace la ruta, igual que para el XML)."""
    plan, posiciones = preparar_plan(questions, answer_key, total_points, datos)
    # Si una pregunta no cabe en una página dentro de una tabla (algo enorme), se rehace sin tablas.
    for simple in (False, True):
        try:
            pdf, paginas = _Dibujante(plan, simple).construir()
            break
        except LayoutError:
            if simple:
                raise
    hojas = 0
    if plan.datos.plegado:
        # Las páginas de media hoja pasan a hojas a lo ancho, en el orden en que quedan al doblarlas.
        pdf, paginas, hojas = plegado.imponer(pdf)
    return ResultadoPdf(pdf=pdf, paginas=paginas, preguntas=plan.preguntas, avisos=plan.avisos,
                        partes_automaticas=plan.partes_automaticas, hojas=hojas, posiciones=posiciones)
