"""
plan_impreso.py — QUÉ lleva el examen en el papel, sin dibujarlo (2.8).

El PDF (`exportar_pdf.py`) y el Word (`exportar_docx.py`) salen del MISMO plan: aquí se decide, una sola vez,
el orden de las preguntas, las letras impresas de las opciones (con su barajado), cada texto de indicación, la
clave, la hoja de respuestas, las fórmulas ya convertidas, los tamaños y las medidas. Los dos dibujantes solo
traducen estos bloques a su formato, así que el contenido de uno y otro coincide por construcción.

    plan = construir_plan(questions, answer_key, total_points, datos)
    plan.secciones      → [Seccion(bloques=[…])]  (examen / hoja de respuestas / clave)
    plan.avisos         → lo que no se pudo escribir en papel (se le dice al docente)

El texto va en un marcado mínimo (el de los párrafos de ReportLab): `<b>`, `<i>`, `<br/>` y
`<font name=… size=… color=…>`; `&amp; &lt; &gt;` escapados. Cada dibujante lo lee a su manera.

Este módulo no dibuja nada, pero SÍ mide texto con las fuentes (la altura de una línea, si cabe o se corta con «…»),
para decidir igual en los dos formatos: por eso registra las fuentes en ReportLab.
"""

import base64
import hashlib
import html
import io
import itertools
import json
import logging
import random
import re
import threading
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image as PILImage
from reportlab.lib.pagesizes import A4, legal, letter
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

import formulas
import latex_texto
import omr
import ordenar
from config import DEFAULT_MATCHING_STEM
from imagenes import MAX_PIXELES_ENTRADA
from modelo import (
    Pregunta, PreguntaCloze, PreguntaEssay, PreguntaMatching, PreguntaMultichoice,
    PreguntaNumerical, PreguntaOrdering, PreguntaShortanswer, PreguntaTruefalse, preguntas_desde_dicts,
    tramos_compartidos, imagenes_compartidas, va_antes,
)
from patrones import entre_corchetes, entre_parentesis
from texto_rico import apartar, coincide, plano as texto_plano, rico_de, tiene_formato, validar
from xml_builder import compute_grades

logger = logging.getLogger(__name__)

CONTENIDOS = ("examen_y_clave", "solo_examen", "solo_clave", "folleto_hoja_clave")
# Los documentos que puede traer cada contenido; se puede pedir uno solo (`DatosExamen.documento`).
DOCUMENTOS_DE = {"examen_y_clave": ("examen", "clave"), "solo_examen": ("examen",), "solo_clave": ("clave",),
                 "folleto_hoja_clave": ("examen", "hoja", "clave")}
# «Modo folleto» (3.2, `plegado`): páginas de media hoja que se imprimen de dos en dos y se doblan por la mitad.
# Sus márgenes son fijos (arriba, abajo, izquierda, derecha, en cm): los del examen son para la hoja entera. Con la
# hoja a lo ancho, el final del papel cae en un LADO, y muchas impresoras de casa no imprimen en ese último tramo (una
# HP DeskJet 2700 deja 1,27 cm; en los otros tres bordes, 0,3 cm): por eso los lados no bajan de 1,3 cm.
MARGENES_PLEGADO = (1.5, 1.5, 1.3, 1.3)
LETRA_PLEGADO_MIN, LETRA_PLEGADO_MAX, LETRA_PLEGADO = 7.0, 12.0, 8.5
PROPORCION_TITULOS_PLEGADO = 1.6        # en modo folleto, los títulos miden como mucho esto por la letra de las preguntas
ALTO_MAXIMO_TITULOS = 0.4               # fracción del alto útil de la página que puede ocupar el encabezado centrado
PAPELES = {"carta": letter, "legal": legal, "a4": A4}      # legal = 21,59 x 35,56 cm
# Márgenes como los de Word (en cm): (arriba, abajo, izquierda, derecha).
MARGENES = {"normal": (2.5, 2.5, 3.0, 3.0), "estrechos": (1.27, 1.27, 1.27, 1.27),
            "moderados": (2.54, 2.54, 1.91, 1.91), "anchos": (2.54, 2.54, 5.08, 5.08)}
LIMITE_CAMPO = 160
LIMITE_INSTRUCCIONES = 1500
MAX_COMPARTIDO = 20_000                 # caracteres de un enunciado compartido
LIMITE_NOMBRE_PARTE, LIMITE_INDICACION_PARTE = 80, 500
LIMITE_VERSION = 20                     # «A», «B»… o un nombre corto
LIMITE_LOGO = 2_000_000                 # caracteres base64 (~1,5 MB) por logo
ROTULOS = {"facilitador": "FACILITADOR", "docente": "DOCENTE", "profesor": "PROFESOR"}

TAM_MIN_RESPUESTA = 6.0                  # la letra más chica de una respuesta escrita sobre su raya (clave)
NOMBRE_PARTE = {"multichoice": "SELECCIÓN MÚLTIPLE", "truefalse": "VERDADERO O FALSO", "matching": "EMPAREJAMIENTO",
                "cloze": "COMPLETAR", "shortanswer": "RESPUESTA CORTA", "numerical": "RESPUESTA NUMÉRICA", "essay": "DESARROLLO",
                "ordering": "ORDENAR"}

# Opciones que dependen de su POSICIÓN («todas las anteriores», «A y B»…): esa pregunta no se mezcla.
from answer_matching import OPCION_POSICIONAL as _POSICIONAL   # la misma regla que usa el XML (answer_matching.py)

_DIR_FUENTES = Path(__file__).resolve().parent / "fuentes"
_FAMILIA = "DejaVu"                       # la fuente de respaldo: tiene casi todos los símbolos
_ESTILOS_FUENTE = {"": 0, "-B": 1, "-I": 2, "-BI": 3}
# Tipos de letra elegibles: clave → (nombre en ReportLab, [normal, negrita, cursiva, negrita cursiva]).
FUENTES = {
    "dejavu": ("DejaVu", ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"]),
    "arial": ("LiberationSans", ["LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"]),
    "times": ("LiberationSerif", ["LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"]),
}
# La letra del código (monoespaciada). JetBrains Mono es la de la app; si no está, la Courier que trae todo lector.
if (_DIR_FUENTES / "JetBrainsMono-Regular.ttf").exists():
    FUENTES["codigo"] = ("JetBrainsMono", ["JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf",
                                          "JetBrainsMono-Italic.ttf", "JetBrainsMono-BoldItalic.ttf"])
MONO = FUENTES["codigo"][0] if "codigo" in FUENTES else "Courier"
ANCHO_MONO = 0.6                           # en una monoespaciada cada carácter mide 0,6 de su tamaño
GRIS_CODIGO = "#f2f2f2"
SIGUE = "  \u21aa "                         # la línea de código que no cupo continúa en la siguiente
TAM_MIN, TAM_MAX = 7.0, 20.0
RENGLONES_MIN, RENGLONES_MAX = 2, 24
GRIS = "#555555"
GRIS_CLARO = "#b8b8b8"
ESCALA_FORMULA = 1.15                      # tamaño de las fórmulas dibujadas respecto a la letra de las preguntas
PASO_BURBUJAS = 19                      # separación de las burbujas de la hoja de respuestas
PASO_CORREGIBLE = 21                    # en la hoja que corrige el celular van más separadas (no confundir una con otra)
ALTO_FILA_CORREGIBLE = 23               # … y sus renglones también (en la hoja de siempre miden 19)
FILAS_POR_BLOQUE = 5                    # hoja corregible: una parte larga va en bloques de tantas filas: se leen mejor y llenan la página
FILAS_POR_PREGUNTA = 10                 # hoja corregible: alto máximo de un emparejamiento o «Completar» antes de seguir en otra columna
# La hoja corregible se autoajusta: `exportar_pdf.preparar_plan` prueba estas medidas (paso entre burbujas, alto del renglón;
# de la más holgada a la más junta) y se queda con la que gasta menos páginas. Cada bloque usa las columnas que le caben.
MEDIDAS_HOJA = ((PASO_CORREGIBLE, ALTO_FILA_CORREGIBLE), (19, 23), (19, 21), (18, 20))
AIRE_COLUMNAS = 14                      # lo menos que separa la última burbuja de una columna de donde empieza la siguiente
COLUMNAS_HOJA = (4, 3, 2)               # tope de columnas a probar: con menos, a veces un bloque se parte mejor entre hojas
BLOQUES_HOJA = (FILAS_POR_BLOQUE, 3)    # renglones por bloque: los cortos solo si así la primera página no se queda sin preguntas
DIAMETRO_BURBUJA = 13.2
# Los números de la hoja de respuestas van alineados por el punto: estos son los huecos hasta lo que sigue.
HUECO_NUMERO = 7                        # del número a su primera burbuja
HUECO_NUMERO_RAYA = 10                  # del número de una pregunta escrita a su primera raya
HUECO_ETIQUETA = 4                      # de «1.» (o «3.») a su raya
PASO_HUECOS = 24                        # alto de cada línea de «Huecos» de la hoja de respuestas
PASO_RENGLONES = 22                     # el alto del recuadro de desarrollo se pide en «renglones» de esta medida
GROSOR_RECUADRO = 0.8                   # el marco del recuadro de desarrollo
LADO_CASILLA = 8.5

# Más variedad en el papel (3.17). Todo lo nuevo se apaga o queda «como siempre» por defecto.
ESTILOS_DISENO = ("clasico", "moderno", "institucional", "compacto")      # cómo se ve el título de cada parte y el encabezado
DENSIDADES = {"compacta": (0.92, 0.7), "normal": (1.0, 1.0), "comoda": (1.1, 1.3)}   # (interlineado, espacios entre bloques)
COLUMNAS_VALIDAS = (1, 2)
FONDOS_RECUADRO = ("blanco", "renglones", "cuadricula", "punteado")
ESTILOS_HOJA = ("burbujas", "rayas", "casillas")                         # cómo contesta el estudiante la hoja de respuestas
PASO_CUADRICULA = 14.17                                                  # 5 mm
LIMITE_PIE = 120
LIMITE_TIEMPO = 40
LIMITE_EXTRA = 120                                                       # «Antes de empezar»: largo de cada línea que escribe el docente
MAX_EXTRA = 6                                                            # y cuántas puede agregar
POSICIONES_PIE = ("izquierda", "centro", "derecha")                  # dónde va el pie de página (datos y número, juntos)
PIE_CAMPOS = ("institucion", "materia", "actividad", "docente", "grupo", "fecha", "version")   # lo que se puede elegir para el pie
MATERIALES = {"calculadora": "Calculadora", "apuntes": "Apuntes o libros", "formulario": "Hoja de fórmulas",
              "celular": "Celular o reloj inteligente"}                   # «Antes de empezar»: cada uno se permite («si») o no («no»)
ESTILOS_CON_RELLENO = frozenset({"enunciado", "opcion", "opcion_lista", "celda", "ayuda", "compartido_titulo", "compartido",
                                 "parte", "parte_indicacion", "clave", "opcion_folleto", "pequeno", "indicacion"})   # los que siguen la densidad
GRIS_BANDA = "#e8e8e8"


@dataclass
class DatosExamen:
    """Lo que el docente escribe antes de exportar (todo opcional)."""
    institucion: str = ""
    facultad: str = ""
    departamento: str = ""
    materia: str = ""
    docente: str = ""
    actividad: str = ""
    grupo: str = ""
    fecha: str = ""
    instrucciones: str = ""
    titulo_respaldo: str = "Evaluación"          # si no hay actividad ni materia (el nombre del archivo)
    version: str = ""                        # «A», «B»…: una de las versiones de un examen (sale en el encabezado y en la clave)
    contenido: str = "examen_y_clave"        # CONTENIDOS
    papel: str = "carta"                     # PAPELES
    margenes: str = "moderados"              # MARGENES
    campos_estudiante: bool = True           # cuadro de Nombre / Cédula / Grupo / Fecha y Calificación
    rotulo_docente: str = "facilitador"      # ROTULOS
    puntos_por_pregunta: bool = True         # False: el examen no dice cuánto vale cada pregunta (solo cada parte y el total)
    puntos_enteros: bool = False             # True: el PDF solo admite puntos enteros (si llega un decimal, se rechaza: nunca se redondea aquí)
    renglones_ensayo: int = 6                # alto del recuadro de cada respuesta de desarrollo, en renglones
    mezclar: bool = True                     # mezclar las opciones y la Columna B: que la clave no forme un patrón
    fuente_titulos: str = "dejavu"           # FUENTES: títulos, encabezados e indicaciones
    tam_titulos: float = 11.0                # tamaño (pt) del encabezado; lo demás de ese grupo es proporcional
    fuente_preguntas: str = "dejavu"         # FUENTES: las preguntas, sus opciones y la clave
    tam_preguntas: float = 10.0              # tamaño (pt) del enunciado; lo demás de ese grupo es proporcional
    partes: bool = True                      # agrupar por tipo: «I PARTE: …» con su indicación y su valor
    logo_izquierdo: str = ""                 # imagen en base64 ("" = sin logo)
    logo_derecho: str = ""
    procedimiento_numerica: bool = False     # un recuadro para el procedimiento en las preguntas numéricas…
    procedimiento_corta: bool = False        # … y en las de respuesta corta
    renglones_procedimiento: int = 4         # alto de ese recuadro, en renglones
    orden_partes: List[str] = field(default_factory=list)       # tipos en el orden pedido; los demás, detrás y como salen
    # {tipo: {"nombre": …, "indicacion": …}}: lo que el docente escribió para una parte ("" = lo automático)
    textos_partes: Dict[str, Dict[str, str]] = field(default_factory=dict)
    cuadro_puntos: bool = False              # un cuadro en la portada con el valor de cada parte y dónde anotar lo obtenido
    saltos_partes: List[str] = field(default_factory=list)      # tipos cuya parte empieza en una página nueva
    tam_imagenes: Dict[str, str] = field(default_factory=dict)  # {"número:posición": "pequena"|"grande"|"completo"}; el resto, mediana
    alin_imagenes: Dict[str, str] = field(default_factory=dict) # {"número:posición": "centro"|"derecha"}; el resto, a la izquierda
    documento: str = ""                      # "" = todos los del contenido; "examen", "hoja" o "clave" = solo ese
    plegado: bool = False                    # modo folleto: páginas de media hoja (el PDF las pone de dos en dos)
    letra_plegado: float = LETRA_PLEGADO     # tamaño de la letra de las preguntas en modo folleto
    estilo: str = "clasico"                  # ESTILOS_DISENO: cómo se ve el título de cada parte y el encabezado
    densidad: str = "normal"                 # DENSIDADES: cuánto aire entre líneas y preguntas
    columnas: int = 1                        # 2: las preguntas cortas (selección múltiple, verdadero/falso, sin imágenes) en dos columnas
    opciones_en_linea: bool = False          # las opciones cortas en una sola línea (o en dos columnas)
    fondo_recuadros: str = "blanco"          # FONDOS_RECUADRO: lo que lleva el recuadro de desarrollo y de procedimiento
    hoja_estilo: str = "burbujas"            # ESTILOS_HOJA: cómo se contesta la hoja de respuestas (solo con hoja aparte)
    pie_texto: str = ""                      # datos del pie (delante del número); admite {materia} {actividad} {docente} {grupo} {fecha} {institucion} {version}
    pie_numero: bool = True                  # «Página X de Y» en el pie
    pie_posicion: str = "derecha"            # POSICIONES_PIE: de todo el pie
    antes_de_empezar: bool = False           # recuadro con el tiempo, lo permitido y casillas para el estudiante
    antes_tiempo: str = ""                   # «90 minutos»
    antes_materiales: Dict[str, str] = field(default_factory=dict)   # {«calculadora»: «si»|«no»}
    antes_extra: List[str] = field(default_factory=list)             # líneas propias del docente en «Antes de empezar» (hasta MAX_EXTRA)
    clave_comentada: bool = False            # la clave lleva la retroalimentación y la rúbrica de cada pregunta
    # Hoja de respuestas que se corrige con la cámara del celular (solo con hoja aparte): marcas en las esquinas, una tira
    # de código y burbujas también para el emparejamiento y «Completar». `hoja_version` va en la tira.
    hoja_corregible: bool = False
    hoja_version: int = 0
    cedula_burbujas: bool = True             # la hoja corregible lleva la cuadrícula de cédula (3.20)
    cifras_numero: int = 0                   # >0: en vez de la cédula, un número de estudiante de tantas cifras
    # (paso entre burbujas, alto del renglón, renglones por bloque, tope de columnas) de la hoja corregible; lo elige
    # `preparar_plan` midiendo
    diseno_hoja: Optional[Tuple[float, float, int, int]] = None
    # Arma la hoja como si todas las preguntas de opción tuvieran una sola correcta (así pudo imprimirse antes de que el
    # docente aceptara una segunda): la indicación de la parte cambia de largo y con ella dónde caen las burbujas.
    indicacion_de_una: bool = False


class PuntosNoEnteros(ValueError):
    """Se pidió un PDF con puntos enteros y alguna pregunta trae decimales (se muestra al docente)."""


def _decimal(x: float) -> bool:
    return abs(x - round(x)) > 1e-6


def revisar_puntos_enteros(preguntas: List[Pregunta], puntos: List[float]) -> None:
    """Con `puntos_enteros`, el servidor NO redondea (el PDF dejaría de coincidir con lo que el docente vio):
    avisa qué preguntas traen decimales y deja que la interfaz las reparta."""
    malas = [(p.num, x) for p, x in zip(preguntas, puntos) if _decimal(x)]
    if not malas:
        return
    detalle = ", ".join(f"{n} ({str(round(x, 2)).replace('.', ',')})" for n, x in malas[:5]) + ("…" if len(malas) > 5 else "")
    raise PuntosNoEnteros(
        f"Con «Puntos enteros» activado, {len(malas)} pregunta{'s' if len(malas) != 1 else ''} del PDF "
        f"tiene{'n' if len(malas) != 1 else ''} puntos con decimales: {detalle}. Reparte los puntos en enteros o desactiva esa opción.")


# ── Fuentes (se registran para MEDIR texto; los dibujantes las usan igual) ───

_COBERTURA: Dict[str, frozenset] = {}
_CANDADO = threading.Lock()


def registrar_fuentes(*claves: str) -> None:
    """Registra DejaVu (siempre, es la de respaldo) y los tipos de letra pedidos; ReportLab guarda las fuentes por
    nombre, así que cada una se registra una sola vez por proceso."""
    with _CANDADO:
        for clave in ("dejavu",) + tuple(claves):
            nombre, archivos = FUENTES[clave]
            if nombre in _COBERTURA:
                continue
            for sufijo, archivo in zip(_ESTILOS_FUENTE, archivos):
                pdfmetrics.registerFont(TTFont(nombre + sufijo, str(_DIR_FUENTES / archivo)))
            pdfmetrics.registerFontFamily(nombre, normal=nombre, bold=nombre + "-B", italic=nombre + "-I", boldItalic=nombre + "-BI")
            _COBERTURA[nombre] = frozenset(pdfmetrics.getFont(nombre).face.charToGlyph)


def familia_para(familia: str, texto: str) -> str:
    """La fuente con la que se puede escribir `texto` entero: la pedida o, si le falta algún carácter, la de respaldo."""
    cubre = _COBERTURA.get(familia)
    return familia if cubre is None or all(ord(c) in cubre for c in texto) else _FAMILIA


def romano(n: int) -> str:
    """El número de una parte: I, II, III… (un examen con enunciados compartidos puede pasar de veinte partes)."""
    salida = ""
    for valor, letra in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        veces, n = divmod(n, valor)
        salida += letra * veces
    return salida


# ── Los bloques del plan ────────────────────────────────────────────────────

@dataclass(frozen=True)
class Estilo:
    """Cómo se escribe un párrafo. `grupo`: «e» (la institución: encabezado, partes, indicaciones) o «p» (el examen:
    enunciados, opciones, clave); cada grupo tiene su tipo de letra y su tamaño. Las medidas van en puntos."""
    grupo: str
    tam: float
    leading: float
    negrita: bool = False
    cursiva: bool = False
    color: Optional[str] = None
    alinear: int = 0                  # 0 izquierda, 1 centro, 2 derecha
    sangria: float = 0.0              # sangría de TODO el párrafo (a la izquierda)
    vineta_sangria: float = 0.0       # dónde empieza la viñeta o el número
    vineta_negrita: bool = False
    vineta_tam: float = 10.0          # el número de una pregunta mide 10 pt aunque el texto sea más grande (como siempre)
    antes: float = 0.0
    despues: float = 0.0
    nombre: str = ""                  # cómo se llama el estilo (el Word lo crea con este nombre, editable)
    fondo: Optional[str] = None       # color de relleno detrás del párrafo (una banda)
    relleno: float = 0.0              # cuánto sobresale ese relleno alrededor del texto


@dataclass
class Parrafo:
    estilo: Estilo
    marcado: str
    vineta: Optional[str] = None      # «3.», «a)», «•»
    alto_de: Optional[str] = None     # ocupa el alto de este otro texto: la clave que se escanea no corre ninguna burbuja


@dataclass
class Espacio:
    alto: float


@dataclass
class Imagen:
    datos: bytes
    formato: str                      # "PNG" o "JPEG"
    ancho: float                      # pt
    alto: float
    alinear: str = "LEFT"


@dataclass
class Sangrado:
    """Lo que va dentro se corre `izquierda` pt a la derecha (las opciones respecto de su número)."""
    hijos: list
    izquierda: float


@dataclass
class Grupo:
    """Bloques que no se separan entre páginas mientras quepan (una pregunta con su título de parte)."""
    hijos: list


@dataclass
class Opcion:
    casilla: str                      # "redonda" (una respuesta) o "cuadrada" (varias)
    marcado: str


@dataclass
class TablaPareo:
    filas: List[Tuple[Parrafo, Parrafo]]     # la primera fila es el encabezado «Columna A | Columna B»


@dataclass
class Tabla:
    """Una tabla que el docente puso en un texto: con bordes y, si la tiene, su fila de títulos."""
    filas: List[List[Parrafo]]
    anchos: List[float]
    encabezado: bool = False
    bordes: str = ""            # "" todos · "horizontales" · "sin"


@dataclass
class TablaHuecos:
    """Un «Completar» en papel: una fila por espacio, con su número y la lista de sus opciones."""
    filas: List[Tuple[Parrafo, List[Parrafo]]]


@dataclass
class Recuadro:
    """El espacio de una respuesta de desarrollo: una celda con marco, de `alto` pt (en blanco o con renglones, cuadrícula o puntos)."""
    alto: float
    fondo: str = "blanco"             # FONDOS_RECUADRO


@dataclass
class Burbujas:
    """Fila de la hoja de respuestas de opción: el número y una burbuja con su letra por opción. Con `marcadas`
    es la clave (esas burbujas van rellenas). `num` 0 = el renglón de abajo de la pregunta anterior."""
    num: int
    letras: List[str]
    redonda: bool
    marcadas: Tuple[str, ...] = ()
    rotulo: str = ""                  # lo que se escribe antes de las burbujas, si no es «n.» (p. ej. «5.2»)
    clave: str = ""                   # hoja corregible: la etiqueta de la fila; al dibujarla se anota dónde quedó cada burbuja


@dataclass
class RejillaBurbujas:
    celdas: List[List[Optional[Burbujas]]]   # filas × columnas, por columnas (la 1.ª columna baja primero)
    columnas: int
    caja: bool = False                       # True: cada opción es una casilla cuadrada pegada a las otras (hoja «casillas»)
    sangria: float = 0.0                     # dónde empieza la primera burbuja (0 = lo usual): así «51.1» y «51.10» quedan a plomo
    paso: float = PASO_BURBUJAS              # de una burbuja a la siguiente
    alto_fila: float = 19                    # de cada renglón


@dataclass
class Filete:
    """Una raya horizontal a todo el ancho (bajo el título de una parte o del encabezado)."""
    grosor: float = 0.8
    color: str = "#000000"
    antes: float = 0.0
    despues: float = 2.0


@dataclass
class Marco:
    """Un recuadro con borde que lleva párrafos y casillas dentro («Antes de empezar»)."""
    hijos: list


@dataclass
class FilaOpciones:
    """Opciones cortas en una sola línea (o en varias columnas): `columnas` opciones por renglón, cada una en una celda
    de `ancho_celda` pt. `casilla` None = sin casilla (el folleto no se contesta en la hoja)."""
    opciones: List["Opcion"]
    columnas: int
    ancho_celda: float
    casilla: Optional[str] = None


@dataclass
class Columnas:
    """Las preguntas de `hijos` (Grupos) corren en `n` columnas de `ancho` pt, como un periódico."""
    hijos: list
    n: int
    ancho: float
    hueco: float


@dataclass
class Huecos:
    """Respuestas que se escriben en la hoja de respuestas, ya repartidas en líneas: «6.  1. ______  2. ______».
    Cada elemento: (x, etiqueta, valor o None, ancho de la etiqueta, largo de la raya, tamaño del valor)."""
    num: int
    lineas: List[List[Tuple[float, str, Optional[str], float, float, float]]]
    tam: float


@dataclass
class LogosCabecera:
    izquierdo: Optional[Imagen]
    centro: List[Parrafo]
    derecho: Optional[Imagen]
    lado: float                       # ancho de cada columna de logo


@dataclass
class CuadroEstudiante:
    filas: List[list]                 # 2 filas × 4 celdas (Parrafo o "")
    anchos: List[float]
    alto_fila: float


@dataclass
class LineaEstudiante:
    """«NOMBRE: ______ GRUPO: ____» en un renglón de margen a margen. Es el encabezado de la hoja corregible con cuadrícula
    de cédula: la cédula se rellena abajo y la fecha va en el pie. Si hay grupo, sale escrito."""
    grupo: str
    tam: float


@dataclass
class TablaPuntos:
    """El cuadro para calificar: «PARTE | I | II | TOTAL», lo que vale cada una y un renglón para anotar."""
    filas: List[list]                 # 3 filas de Parrafo o ""
    anchos: List[float]
    altos: List[float]


@dataclass
class SaltoPagina:
    """Lo que sigue empieza en una página nueva (una parte que el docente quiere en hoja aparte)."""


@dataclass
class FilaDocente:
    """«FACILITADOR: …» y «CALIFICACIÓN: ___/N» en una sola línea, ya ajustadas de tamaño y de largo."""
    izquierda: Optional[Parrafo]
    nota: Optional[Parrafo]
    ancho_izquierda: float
    ancho_nota: float
    hueco: float


@dataclass
class FilaCorregible:
    """Una fila de burbujas de la hoja que se corrige con el celular: una pregunta de opción, un ítem de un
    emparejamiento, un espacio de «Completar» o un lugar de «Ordenar»."""
    etiqueta: str                     # «5» o «5.2»
    letras: List[str]
    correctas: List[str]
    pts: float
    multiple: bool                    # varias correctas: casillas cuadradas en vez de círculos
    huella: str = ""                  # lo que se lee en el papel para esta fila (identifica la impresión: ver omr.id_de_papel)
    pregunta: int = 0                 # el número de la pregunta de la que sale
    q: str = ""                       # la misma fila en el examen completo («7», «7.2»): igual en todas las versiones


@dataclass
class HojaCorregible:
    """Lo que el celular necesita saber de la hoja de respuestas que corrige: sus filas y el código de la tira. La hoja se
    ve como la de siempre (encabezado, logos, partes); `exportar_pdf` anota dónde quedó cada burbuja al dibujarla."""
    filas: List[FilaCorregible]
    papel: str
    examen: int                       # lo que dice la tira: identifica la impresión (se calcula al medirla)
    version: int
    total: float                      # lo que vale lo que se corrige con la cámara
    manual: float                     # lo que se contesta a mano
    cedula: bool = False              # lleva la cuadrícula de cédula
    rejillas: List[List[int]] = field(default_factory=list)   # dónde quedó, por hoja (se llena al medir; ver omr.py)
    escritas: List[Tuple[int, float]] = field(default_factory=list)   # (número, puntos) de lo que se califica a mano
    numero: int = 0                   # cifras del número de estudiante (0 = cédula)


# La cuadrícula de la cédula: sus rótulos y lo que se le pide al estudiante (los dibuja `exportar_pdf`).
TITULO_CEDULA = "CÉDULA"
COLUMNAS_CEDULA = ("Letra", "Provincia", "Tomo", "Asiento")
AYUDA_CEDULA = ("Escriba una cifra en cada casilla y rellene, debajo, la burbuja de esa misma cifra.",
                "Si un número tiene menos cifras que casillas, ponga ceros delante.",
                "Ej.: la cédula 8-123-456 se escribe así:")
EJEMPLO_CEDULA = (("Provincia", "08"), ("Tomo", "0123"), ("Asiento", "000456"))    # se dibuja debajo, en casillas
AYUDA_CEDULA_LETRA = ("Si su cédula lleva PE, E, N, AV o PI, márquelo en la columna «Letra»; si no tiene número de provincia, "
                      "deje esas casillas en blanco. Con cédula provisional, escríbala igual.")
CEDULA_CORTA = ("Repita las 4 últimas", "cifras de su cédula")                            # arriba de las hojas siguientes
CEDULA_CORTA_AYUDA = ("Una cifra por fila.", "Si tiene menos, ponga", "ceros delante.")
# Con número de estudiante en vez de cédula.
TITULO_NUMERO = "NÚMERO DE ESTUDIANTE"
AYUDA_NUMERO = (AYUDA_CEDULA[0], "Si su número tiene menos cifras que casillas, ponga ceros delante.", "Ej.: el número 4567 se escribe así:")
NUMERO_CORTO = ("Repita las 4 últimas", "cifras de su número")


@dataclass
class RejillaCedula:
    """La cuadrícula donde el estudiante escribe y rellena su cédula (primera hoja corregible). `lado` va a su derecha:
    cómo llenarla."""
    lado: List[Any] = field(default_factory=list)
    tras: List[Any] = field(default_factory=list)      # lo que va debajo del ejemplo dibujado
    numero: int = 0                                    # cifras de un número de estudiante, en vez de la cédula


@dataclass
class Seccion:
    id: str                           # "examen", "hoja" o "clave": cada una numera sus páginas (sin encabezado corrido)
    bloques: list = field(default_factory=list)
    omr: bool = False                 # la hoja que corrige el celular: sus páginas llevan marcas y la tira de código
    pie: Optional[str] = None         # datos del pie solo de esta sección (None = los de toda la evaluación)


@dataclass
class Geo:
    papel: Tuple[float, float]
    m_sup: float
    m_inf: float
    m_izq: float
    m_der: float
    ancho: float                      # ancho útil
    sangria: float                    # hueco del número de pregunta


@dataclass
class Plan:
    datos: DatosExamen
    geo: Geo
    estilos: Dict[str, Estilo]
    fuente_e: str                     # nombre en ReportLab de la fuente de los títulos
    fuente_p: str                     # … y de las preguntas
    clave_fuente_e: str               # «dejavu», «arial» o «times» (para quien las nombre de otra forma)
    clave_fuente_p: str
    tam_titulos: float
    tam_preguntas: float
    titulo: str
    meta: Dict[str, str]
    secciones: List[Seccion]
    preguntas: int
    avisos: List[str]
    # [{tipo, nombre, indicacion}] automáticos de las partes del examen (la pantalla los muestra como sugerencia)
    partes_automaticas: List[Dict[str, str]] = field(default_factory=list)
    pie_texto: str = ""               # los datos del pie, ya puestos y ajustado a lo que cabe
    pie_numero: bool = True           # «Página X de Y»
    pie_posicion: str = "derecha"     # POSICIONES_PIE
    sep_opcion: float = 3.0           # aire bajo cada opción (sigue la densidad)
    corregible: Optional[HojaCorregible] = None   # la hoja corregible con el celular, si se armó (el enlace del QR sale de aquí)


# ── Texto: de lo que escribió el docente al marcado de un párrafo ───────────

# Las marcas de un texto con formato (texto_rico.MARCAS) en el marcado del plan.
_ABRE = {"b": "<b>", "i": "<i>", "u": "<u>", "s": "<strike>", "sup": "<super>", "sub": "<sub>", "code": f'<font name="{MONO}">'}
_CIERRA = {"b": "</b>", "i": "</i>", "u": "</u>", "s": "</strike>", "sup": "</super>", "sub": "</sub>", "code": "</font>"}


_MARCA_DE_TRAMO = re.compile(r"qz[AC]\d+[AC]zq")
_FORMULA_PAPEL = re.compile(entre_parentesis("+", grupo=True) + "|" + entre_corchetes("+", grupo=True))

class Texto:
    """Convierte textos del examen en marcado seguro y cuenta lo que no se pudo escribir tal cual (para avisarlo)."""

    def __init__(self, familias: Tuple[str, ...] = (_FAMILIA,), tam_formula: float = 10.0,
                 ancho_formula: float = 400.0) -> None:
        self.tam_formula, self.ancho_formula = tam_formula, ancho_formula   # de las fórmulas que se dibujan
        self.formulas_crudas = 0
        self.sin_glifo = 0
        # Lo que NO tienen todas las fuentes elegidas se escribe con DejaVu (que casi lo tiene todo).
        self.cobertura = [_COBERTURA[f] for f in set(familias) if f != _FAMILIA]

    def plano(self, s: Any) -> str:
        """El texto con las fórmulas convertidas y sin caracteres imposibles de imprimir (SIN escapar)."""
        s, _, crudas = latex_texto.formulas_a_texto(self._normal(s))
        self.formulas_crudas += crudas
        return self._imprimible(s)

    @staticmethod
    def _normal(s: Any) -> str:
        s = unicodedata.normalize("NFC", str(s if s is not None else ""))
        return s.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")

    def _imprimible(self, s: str) -> str:
        out: List[str] = []
        for ch in s:
            if ch == "\n" or ord(ch) in _COBERTURA[_FAMILIA]:
                out.append(ch)
            elif unicodedata.category(ch) in ("Cf", "Cc", "Mn", "Me", "Cs", "Co", "Cn"):
                continue                       # invisibles (ZWJ, selectores de variación, control)
            else:
                out.append("?")
                self.sin_glifo += 1
        return "".join(out)

    def _apartar_formulas(self, s: str, ancho: float) -> Tuple[str, Dict[str, str]]:
        """Saca de `s` las fórmulas que se dibujan, dejando una marca en su lugar. Devuelve el texto y {marca: <img>}."""
        dibujos: Dict[str, str] = {}

        def dibujar(m: "re.Match") -> str:
            en_linea = m.group(1) is not None
            latex = m.group(1) if en_linea else m.group(2)
            # «\\[ … \\]» (fórmula en bloque) no la escribe latex_texto: se dibuja siempre que se pueda.
            if en_linea and not formulas.conviene_dibujar(latex, latex_texto.latex_a_texto(latex)):
                return m.group(0)
            f = formulas.dibujar(latex, round(self.tam_formula, 2), round(ancho, 2))
            if f is None:
                return m.group(0)
            marca = f"qzF{len(dibujos)}Fzq"
            dibujos[marca] = f.etiqueta()
            return marca

        return _FORMULA_PAPEL.sub(dibujar, s), dibujos

    def marcado(self, s: Any, ancho: Optional[float] = None) -> str:
        """`ancho`: lo que puede medir como mucho una fórmula dibujada (en una columna, menos que en la hoja)."""
        s, dibujos = self._apartar_formulas(str(s if s is not None else ""), ancho or self.ancho_formula)
        t = self.plano(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        t = re.sub(r" {2,}", lambda m: "\u00a0" * (len(m.group(0)) - 1) + " ", t)
        t = re.sub(r"(?m)^ ", "\u00a0", t)
        if self.cobertura:
            t = re.sub(r"[^\x00-\x7f]+", lambda m: self._respaldo(m.group(0)), t)
        t = t.replace("\n", "<br/>")
        for marca, imagen in dibujos.items():
            t = t.replace(marca, imagen)
        return t

    def rico(self, tramos: list, ancho: Optional[float] = None) -> str:
        """El marcado de un renglón con formato: cada tramo con sus marcas (negrita, subrayado, código…)."""
        antes = (self.formulas_crudas, self.sin_glifo)
        partes, etiquetas = [], {}
        for k, tramo in enumerate(tramos):
            marcas = tramo.get("m")
            if not marcas:
                partes.append(tramo["x"])
                continue
            abre, cierra = f"qzA{k}Azq", f"qzC{k}Czq"
            partes.append(f"{abre}{tramo['x']}{cierra}")
            etiquetas[abre] = "".join(_ABRE[m] for m in marcas)
            etiquetas[cierra] = "".join(_CIERRA[m] for m in reversed(marcas))
        salida = self.marcado("".join(partes), ancho)
        if _MARCA_DE_TRAMO.findall(salida) != list(etiquetas):
            # Una fórmula se llevó alguna marca («\\[ a **b** \\]», o una barra pegada a «\\(»): se escribe por trozos.
            self.formulas_crudas, self.sin_glifo = antes
            return self._rico_por_trozos(tramos, ancho)
        for marca, etiqueta in etiquetas.items():
            salida = salida.replace(marca, etiqueta)
        return salida

    def _rico_por_trozos(self, tramos: list, ancho: Optional[float]) -> str:
        """Lo mismo que `rico`, tramo a tramo: cada fórmula es UN trozo con el formato de su primera letra y las etiquetas
        nunca quedan cruzadas."""
        texto = "".join(t["x"] for t in tramos)
        cortes, i = [], 0
        for t in tramos:
            cortes.append((i, i + len(t["x"]), tuple(t.get("m") or ())))
            i += len(t["x"])
        formulas_ = [m.span() for m in _FORMULA_PAPEL.finditer(texto)]
        trozos: List[Tuple[int, int, Tuple[str, ...]]] = []
        for a, b, marcas in cortes:
            for ini, fin in formulas_:
                if ini >= b or fin <= a:
                    continue
                if a < ini:
                    trozos.append((a, ini, marcas))
                if a <= ini:
                    trozos.append((ini, fin, tuple(m for m in marcas if m not in ("code", "sup", "sub"))))
                a = min(fin, b)
            if a < b:
                trozos.append((a, b, marcas))
        return "".join("".join(_ABRE[m] for m in marcas) + self.marcado(texto[a:b], ancho) + "".join(_CIERRA[m] for m in reversed(marcas))
                       for a, b, marcas in trozos)

    def codigo(self, texto: str, ancho: float, tam: float) -> str:
        """Un bloque de código: monoespaciada, con su sangría. Una fórmula o un corchete se escriben tal cual; la
        línea que no cabe en `ancho` sigue debajo."""
        caben = max(24, int(ancho / (ANCHO_MONO * tam)) - 1)
        lineas: List[str] = []
        for linea in self._imprimible(self._normal(texto)).split("\n"):
            sangria = min(len(linea) - len(linea.lstrip(" ")), caben // 3)
            while len(linea) > caben:
                corte = linea.rfind(" ", caben // 2, caben)
                corte = corte if corte > 0 else caben
                lineas.append(linea[:corte])
                linea = " " * sangria + SIGUE + linea[corte:].lstrip(" ")
            lineas.append(linea)
        seguro = "<br/>".join((ln or " ").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                              .replace(" ", "\u00a0") for ln in lineas)
        cubre = _COBERTURA.get(MONO)
        ajenos = (lambda ch: ord(ch) not in cubre) if cubre else (lambda ch: ord(ch) > 0xFF)   # Courier: solo Latin-1
        seguro = re.sub(r"[^\x00-\x7f\u00a0]+", lambda m: "".join(
            f'<font name="{_FAMILIA}">{ch}</font>' if ajenos(ch) else ch for ch in m.group(0)), seguro)
        return f'<font name="{MONO}">{seguro}</font>'

    def _respaldo(self, trozo: str) -> str:
        """Los caracteres que la fuente elegida no tiene van con DejaVu, en el mismo párrafo."""
        salida, fuera = [], []
        for ch in trozo:
            if any(ord(ch) not in c for c in self.cobertura):
                fuera.append(ch)
            else:
                if fuera:
                    salida.append(f'<font name="{_FAMILIA}">{"".join(fuera)}</font>')
                    fuera = []
                salida.append(ch)
        if fuera:
            salida.append(f'<font name="{_FAMILIA}">{"".join(fuera)}</font>')
        return "".join(salida)


def pie_desde_campos(campos) -> str:
    """Los datos elegidos para el pie, siempre en el mismo orden y separados por « · » (el docente no escribe llaves)."""
    elegidos = set(campos or ())
    return " · ".join("{%s}" % c for c in PIE_CAMPOS if c in elegidos)


def _campo(s: Any, limite: int) -> str:
    """Un dato de la portada: una línea, sin controles, con tope de largo."""
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or "")).strip()
    return t[:limite]


def _campo_largo(s: Any, limite: int) -> str:
    """Un texto de varias líneas (instrucciones): sin controles raros y con tope de largo."""
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+", " ", str(s or "")).replace("\r\n", "\n").strip()
    return t[:limite]


def _pts(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{s} pt" if s == "1" else f"{s} pts"


# ── Imágenes ────────────────────────────────────────────────────────────────

def imagen_desde_b64(b64: Optional[str], mime: Optional[str], ancho_max: float, alto_max: float,
                     ampliar: bool = False) -> Optional[Imagen]:
    """Una imagen en base64, reescrita con Pillow (PNG o JPEG sin transparencia) para que cualquier formato, paleta
    o canal alfa se imprima igual. None si no se puede leer. `ampliar`: llena la caja aunque la imagen sea más
    pequeña (los logos)."""
    try:
        crudo = base64.b64decode(b64 or "", validate=False)
        with PILImage.open(io.BytesIO(crudo)) as origen:
            ancho_px, alto_px = origen.size
            if ancho_px < 1 or alto_px < 1 or ancho_px * alto_px > MAX_PIXELES_ENTRADA:
                return None
            origen.load()
            if origen.mode in ("RGBA", "LA", "P"):
                rgba = origen.convert("RGBA")
                fondo = PILImage.new("RGB", rgba.size, "white")
                fondo.paste(rgba, mask=rgba.split()[-1])
                listo = fondo
            else:
                listo = origen.convert("RGB")
        salida = io.BytesIO()
        formato = "PNG" if (mime or "").lower().endswith("png") else "JPEG"
        if formato == "PNG":
            listo.save(salida, "PNG")
        else:
            listo.save(salida, "JPEG", quality=88)
    except Exception as exc:  # noqa: BLE001 — quien llama avisa de que falta la imagen
        logger.warning("No se pudo preparar una imagen para el papel: %s", exc)
        return None
    # 96 ppp como medida natural: una captura pequeña no se agranda, una grande se ajusta a la hoja.
    ancho, alto = ancho_px * 0.75, alto_px * 0.75
    k = min(ancho_max / ancho, alto_max / alto)
    if not ampliar:
        k = min(1.0, k)
    return Imagen(datos=salida.getvalue(), formato=formato, ancho=ancho * k, alto=alto * k)


# ── Estilos ─────────────────────────────────────────────────────────────────

def estilos(sangria: float, tam_titulos: float, tam_preguntas: float, densidad: str = "normal", diseno: str = "clasico") -> Dict[str, Estilo]:
    """Dos grupos: lo de la institución (encabezado, partes, indicaciones: tamaño `tam_titulos`) y lo del examen
    (enunciados, opciones, clave: tamaño `tam_preguntas`). Cada estilo mide lo que medía con 11 y 10 pt, en proporción."""
    r, q = tam_titulos / 11.0, tam_preguntas / 10.0
    e = lambda tam, lead, **kw: Estilo("e", tam * r, lead * r, **kw)
    p = lambda tam, lead, **kw: Estilo("p", tam * q, lead * q, **kw)
    base = p(10, 13.5)
    todos = {
        "base": base,
        "enunciado": replace(base, sangria=sangria, vineta_negrita=True, antes=11, despues=3),
        "ayuda": p(8.5, 11, cursiva=True, color=GRIS, despues=3),
        "compartido_titulo": replace(base, negrita=True, antes=14, despues=3),
        "compartido": replace(base, sangria=sangria, despues=2),
        "opcion": base,
        "parte": e(10.5, 14, negrita=True, antes=16, despues=2),
        "aviso_folleto": e(9, 12, negrita=True, alinear=1, color=GRIS),
        "opcion_lista": p(9.5, 12.5, sangria=16, vineta_negrita=True, despues=1.5),
        "celda": p(9.5, 12.5),
        "titulo": e(16, 20, negrita=True, alinear=1, despues=4),
        "institucion": e(10.5, 14, alinear=1, color=GRIS, despues=2),
        "cabecera": e(11, 14.5, negrita=True, alinear=1),
        "rotulo": e(10.5, 14, negrita=True),
        "indicacion": e(10, 13.5, sangria=22, vineta_sangria=8, despues=2),
        "datos": e(9.5, 12.5, alinear=1, color=GRIS, despues=8),
        "valor": e(10, 13),
        "etiqueta": e(9, 12, negrita=True),
        "pequeno": p(9, 12),
        "clave": replace(base, sangria=sangria, vineta_negrita=True, antes=5),
        "opcion_folleto": replace(base, sangria=18, vineta_negrita=True, despues=2),
        "parte_indicacion": e(9, 12, cursiva=True, color=GRIS, despues=3),
    }
    # El estilo de diseño solo cambia el título de cada parte: la banda del «moderno» (sobresale 3 pt: se le suma aire).
    if diseno == "moderno":
        todos["parte"] = replace(todos["parte"], fondo=GRIS_BANDA, relleno=3.0, antes=todos["parte"].antes + 3, despues=todos["parte"].despues + 3)
    elif diseno == "compacto":
        todos["parte"] = replace(todos["parte"], despues=1)
    # La densidad ajusta el aire de lo que es del examen; el encabezado de la primera hoja no se mueve.
    k_lineas, k_aire = DENSIDADES.get(densidad, DENSIDADES["normal"])
    if (k_lineas, k_aire) != (1.0, 1.0):
        for k in ESTILOS_CON_RELLENO:
            v = todos[k]
            todos[k] = replace(v, leading=round(v.leading * k_lineas, 2), antes=round(v.antes * k_aire, 2), despues=round(v.despues * k_aire, 2))
    return {k: replace(v, nombre=k) for k, v in todos.items()}


# ── El plan ─────────────────────────────────────────────────────────────────

class _Armador:
    def __init__(self, preguntas: List[Pregunta], puntos: List[float], datos: DatosExamen):
        self.preguntas, self.puntos, self.datos = preguntas, puntos, datos
        tam = PAPELES.get(datos.papel, letter)
        margenes = MARGENES.get(datos.margenes, MARGENES["moderados"])
        if datos.plegado:
            # La página es la mitad de la hoja puesta a lo ancho: se compone ya a ese tamaño (no se encoge).
            tam, margenes = (tam[1] / 2, tam[0]), MARGENES_PLEGADO
        if self.con_marcas():
            margenes = tuple(max(m, omr.MARGEN / 10) for m in margenes)       # deja libres las marcas y la tira de las esquinas
        arriba, abajo, izquierda, derecha = (x * cm for x in margenes)
        self.ancho = tam[0] - izquierda - derecha
        # Hueco del número de pregunta: «100.» no cabe en lo que cabe «10.».
        self.sangria = 18 + 9 * max(0, len(str(len(preguntas))) - 2)
        self.geo = Geo(papel=(tam[0], tam[1]), m_sup=arriba, m_inf=abajo, m_izq=izquierda, m_der=derecha,
                       ancho=self.ancho, sangria=self.sangria)
        # Tipos de letra y tamaños: lo desconocido o fuera de rango vuelve al de siempre (la ruta ya lo rechaza).
        self.fe = FUENTES.get(datos.fuente_titulos, FUENTES["dejavu"])[0]
        self.fp = FUENTES.get(datos.fuente_preguntas, FUENTES["dejavu"])[0]
        self.H = min(TAM_MAX, max(TAM_MIN, float(datos.tam_titulos))) if datos.tam_titulos == datos.tam_titulos else 11.0
        self.Q = min(TAM_MAX, max(TAM_MIN, float(datos.tam_preguntas))) if datos.tam_preguntas == datos.tam_preguntas else 10.0
        if datos.plegado:
            # Letra propia del folleto; los títulos bajan en la misma proporción que las preguntas, con un tope:
            # en media hoja unos títulos enormes no caben (el cuadro del estudiante quedaba sin ancho y el PDF fallaba).
            letra = datos.letra_plegado if datos.letra_plegado == datos.letra_plegado else LETRA_PLEGADO
            letra = min(LETRA_PLEGADO_MAX, max(LETRA_PLEGADO_MIN, float(letra)))
            self.H, self.Q = max(TAM_MIN, min(self.H * letra / self.Q, letra * PROPORCION_TITULOS_PLEGADO)), letra
        renglones = min(RENGLONES_MAX, max(RENGLONES_MIN, int(datos.renglones_ensayo)))
        self.alto_ensayo = renglones * PASO_RENGLONES
        self.alto_procedimiento = min(RENGLONES_MAX, max(RENGLONES_MIN, int(datos.renglones_procedimiento))) * PASO_RENGLONES
        if datos.plegado:                     # en media hoja un recuadro enorme no cabría en ninguna página
            tope = tam[1] - (arriba + abajo) - 6 * self.Q
            self.alto_ensayo, self.alto_procedimiento = min(self.alto_ensayo, tope), min(self.alto_procedimiento, tope)
        # Lo nuevo de la 3.17: lo desconocido vuelve a lo de siempre (la ruta ya lo rechaza).
        self.diseno = datos.estilo if datos.estilo in ESTILOS_DISENO else "clasico"
        self.densidad = datos.densidad if datos.densidad in DENSIDADES else "normal"
        self.fondo = datos.fondo_recuadros if datos.fondo_recuadros in FONDOS_RECUADRO else "blanco"
        self.hoja_estilo = datos.hoja_estilo if datos.hoja_estilo in ESTILOS_HOJA else "burbujas"
        self.sep_opcion = 3.0 * DENSIDADES[self.densidad][1]
        self.est = estilos(self.sangria, self.H, self.Q, self.densidad, self.diseno)
        # Dos columnas: solo en el examen a hoja entera (en media hoja del folleto ya es angosto).
        self.columnas = datos.columnas if datos.columnas in COLUMNAS_VALIDAS and not datos.plegado else 1
        self.hueco_columnas = 18.0
        self.ancho_columna = (self.ancho - self.hueco_columnas) / 2
        self.ancho_opciones = self.ancho - self.sangria           # lo que mide una opción (cambia dentro de una columna)
        if datos.plegado:                     # el número y la letra de cada opción no quedan más grandes que el texto
            self.est = {k: replace(v, vineta_tam=min(v.vineta_tam, self.Q)) for k, v in self.est.items()}
        # La letra de las fórmulas (STIX) se ve más pequeña que la del texto a igual tamaño: va un poco mayor.
        self.txt = Texto((self.fe, self.fp), tam_formula=self.Q * ESCALA_FORMULA, ancho_formula=self.ancho - self.sangria - 24)
        self.imagenes_fallidas: List[int] = []
        self.logos_fallidos: List[str] = []
        self.compartidos_partidos: List[str] = []   # enunciados compartidos que salieron en más de un bloque
        self.avisos_hoja: List[str] = []             # lo que el docente debe saber de la hoja corregible
        self.corregible: Optional[HojaCorregible] = None
        self._corr_ids: Optional[set] = None         # hoja corregible: las preguntas (por id) que van en burbujas
        self.folleto = False                  # True mientras se arma el folleto: preguntas sin espacio para responder
        actividad, materia = _campo(datos.actividad, LIMITE_CAMPO), _campo(datos.materia, LIMITE_CAMPO)
        self.titulo = " · ".join(x for x in (actividad, materia) if x) or _campo(datos.titulo_respaldo, LIMITE_CAMPO) or "Evaluación"
        self.version = _campo(datos.version, LIMITE_VERSION).upper()

    # ---- piezas comunes ----
    def _p(self, texto: str, estilo: str = "base") -> Parrafo:
        return Parrafo(self.est[estilo], texto)

    def _enunciado(self, n: int, p: Pregunta, texto: str, puntos: float, omitir: frozenset = frozenset()) -> list:
        """El enunciado con sus imágenes. `omitir`: las que ya se imprimieron con el enunciado compartido."""
        def armar(vineta: Optional[str]) -> list:
            doc = rico_de(p.rico, "stem", texto)
            if doc:
                return self._rico(doc, "enunciado", self.ancho_opciones, vineta=vineta, cola=self._pts_de(puntos))
            return [Parrafo(self.est["enunciado"], f"{self.txt.marcado(texto)}{self._pts_de(puntos)}", vineta=vineta)]
        return self._con_imagenes(n, p, omitir, armar)

    def _con_imagenes(self, n: int, p: Pregunta, omitir: frozenset, armar) -> list:
        """`armar(viñeta)` da los bloques del enunciado. Si una imagen va antes, el número de la pregunta sale primero,
        solo: así se ve que la imagen es suya y no de la pregunta anterior."""
        antes, despues = self._imagenes(p, n, omitir, True), self._imagenes(p, n, omitir, False)
        if not antes:
            return armar(f"{n}.") + despues
        texto = armar(None)
        if isinstance(texto[0], Parrafo):
            texto[0] = replace(texto[0], estilo=replace(texto[0].estilo, antes=2.0, nombre="texto"))
        return [Parrafo(self.est["enunciado"], "\u00a0", vineta=f"{n}.")] + antes + texto + despues

    # ---- textos con formato ----
    def _rico(self, doc: list, estilo: str, ancho: float, vineta: Optional[str] = None, prefijo: str = "",
              cola: str = "", huecos: Optional[Dict[str, Tuple[str, str]]] = None) -> list:
        """Los bloques de un texto con formato, escrito como el estilo `estilo` en `ancho` pt (sin contar su sangría).
        El primer párrafo lleva la viñeta (el número de la pregunta), `prefijo` delante y `cola` detrás. `huecos`:
        {marca: (marcado, texto simple)} de los espacios de «Completar»."""
        base = self.est[estilo]
        sigue = replace(base, antes=2.0, nombre="texto")
        huecos = huecos or {}
        salida: list = []
        renglones: List[str] = []

        def con_huecos(marcado: str) -> str:
            for marca, (puesto, _) in huecos.items():
                marcado = marcado.replace(marca, puesto)
            return marcado

        def cerrar() -> None:
            nonlocal prefijo, cola
            if not renglones and not (not salida and (vineta or prefijo or cola)):
                return
            marcado = prefijo + "<br/>".join(renglones) + cola
            salida.append(Parrafo(sigue if salida else base, marcado, vineta=None if salida else vineta))
            renglones.clear()
            prefijo = cola = ""

        for bloque in doc:
            if bloque["t"] == "p":
                renglones.append(con_huecos(self.txt.rico(bloque["c"])))
                continue
            cerrar()
            if bloque["t"] == "codigo":
                tam = round(base.tam * 0.9, 2)
                texto = bloque["x"]
                for marca, (_, simple) in huecos.items():
                    texto = texto.replace(marca, simple)
                codigo = replace(base, tam=tam, leading=round(tam * 1.32, 2), negrita=False, cursiva=False,
                                 sangria=base.sangria + 5, antes=7.0, despues=7.0, fondo=GRIS_CODIGO, relleno=4.0,
                                 nombre="codigo")
                salida.append(Parrafo(codigo, self.txt.codigo(texto, ancho - 10, tam)))
            elif bloque["t"] == "lista":
                item = replace(base, sangria=base.sangria + 15, vineta_sangria=base.sangria + 3, vineta_negrita=False,
                               antes=2.0, despues=1.0, nombre="lista")
                for k, tramos in enumerate(bloque["items"], 1):
                    salida.append(Parrafo(item, con_huecos(self.txt.rico(tramos, ancho - 15)),
                                          vineta=f"{k}." if bloque["num"] else "\u2022"))
            elif bloque["t"] == "tabla":
                salida.append(Sangrado([Espacio(5), self._tabla_de_texto(bloque, base, ancho, con_huecos), Espacio(5)], base.sangria))
        cerrar()
        return salida

    def _tabla_de_texto(self, bloque: dict, base: Estilo, ancho: float, con_huecos) -> Tabla:
        """Las columnas miden lo que pide su texto; si no caben, las anchas se reparten lo que dejan las angostas."""
        celda = replace(base, sangria=0.0, antes=0.0, despues=0.0, alinear=0, nombre="celda_tabla")
        titulo = replace(celda, negrita=True, nombre="titulo_tabla")
        n = max(len(f) for f in bloque["filas"])
        pedidos = [24.0] * n
        for i, fila in enumerate(bloque["filas"]):
            negrita = bool(bloque["enc"]) and i == 0
            for j, tramos in enumerate(fila):
                texto = self.txt.plano("".join(t["x"] for t in tramos))
                pedidos[j] = max(pedidos[j], self._ancho_texto(texto, "p", celda.tam, negrita=negrita) + 14)
        anchos, pendientes, libre = list(pedidos), list(range(n)), ancho
        while pendientes and sum(pedidos[j] for j in pendientes) > libre:
            parte = libre / len(pendientes)
            caben = [j for j in pendientes if pedidos[j] <= parte]
            if not caben:
                total = sum(pedidos[j] for j in pendientes)
                for j in pendientes:
                    anchos[j] = libre * pedidos[j] / total
                break
            for j in caben:
                libre -= pedidos[j]
                pendientes.remove(j)
        # Los ajustes del docente, como en Word: a todo lo ancho o columnas de ancho fijo (si no caben, se reducen).
        if bloque.get("ancho") == "ventana":
            total = sum(anchos)
            anchos = [a * ancho / total for a in anchos]
        elif bloque.get("ancho") == "fijo":
            anchos = [(bloque.get("cols") or [])[j] * cm if j < len(bloque.get("cols") or []) else 3 * cm for j in range(n)]
            total = sum(anchos)
            if total > ancho:
                anchos = [a * ancho / total for a in anchos]
        # Ninguna columna puede quedar más angosta que sus márgenes: el PDF no podría dibujar la tabla.
        minimo = min(26.0, ancho / n)
        angostas = [j for j in range(n) if anchos[j] < minimo]
        if angostas:
            sobra = sum(a - minimo for a in anchos if a > minimo)
            falta = sum(minimo - anchos[j] for j in angostas)
            exceso = max(0.0, sum(anchos) + falta - ancho)          # lo que hay que quitar a las demás
            anchos = [minimo if a <= minimo else a - (a - minimo) * min(1.0, exceso / sobra) for a in anchos]
        alin = bloque.get("alin") or []
        lados = [{"centro": 1, "derecha": 2}.get(alin[j] if j < len(alin) else "", 0) for j in range(n)]
        filas = []
        for i, fila in enumerate(bloque["filas"]):
            estilo = titulo if bloque["enc"] and i == 0 else celda
            filas.append([Parrafo(replace(estilo, alinear=lados[j], nombre=f"{estilo.nombre}_{lados[j]}") if lados[j] else estilo,
                                  con_huecos(self.txt.rico(fila[j] if j < len(fila) else [], anchos[j] - 12)))
                          for j in range(n)])
        return Tabla(filas, anchos, bool(bloque["enc"]), bloque.get("bordes", ""))

    def _linea(self, p: Pregunta, campo: str, clave, texto: str, ancho: Optional[float] = None) -> str:
        """El marcado de una opción (`clave`: su letra en el editor, no la impresa) o de un elemento de la Columna A (su
        número), con su formato si lo tiene. Se busca por la clave: dos opciones pueden decir lo mismo con otro formato."""
        de_campo = (p.rico or {}).get(campo)
        doc = validar(de_campo.get(str(clave))) if isinstance(de_campo, dict) else None
        if not doc or not tiene_formato(doc) or not coincide(doc, texto):
            return self.txt.marcado(texto, ancho)
        tam = round(self.est["base"].tam * 0.9, 2)
        partes = []
        for b in doc:
            if b["t"] == "codigo":
                partes.append(self.txt.codigo(b["x"], ancho or self.ancho_opciones - 30, tam))
            elif b["t"] == "p":
                partes.append(self.txt.rico(b["c"], ancho))
            else:               # una lista o una tabla dentro de una opción (de un XML ajeno): renglón por renglón
                partes.append(self.txt.marcado(texto_plano([b]), ancho).replace("\n", "<br/>"))
        return "<br/>".join(partes)

    def _pts_de(self, puntos: float) -> str:
        """« (2 pts)» al final del enunciado, o nada si el docente pidió ocultar el valor de cada pregunta."""
        if not self.datos.puntos_por_pregunta:
            return ""
        return f" <font size='{self.Q * 0.8:.1f}' color='{GRIS}'>({_pts(puntos)})</font>"

    def _imagen_de_pregunta(self, p: Pregunta, posicion: int, im) -> Optional[Imagen]:
        """La imagen `posicion` de la pregunta `p` al tamaño y en el sitio pedidos: mediana (lo de siempre), pequeña
        (60 % de la mediana), grande (el ancho del texto de la pregunta, ampliando si hace falta, hasta 13 cm de
        alto) o completo (de margen a margen, hasta el 80 % del alto de la página); a la izquierda, al centro o a
        la derecha."""
        ancho = self.ancho - self.sangria
        clave = f"{p.num}:{posicion}"
        pedido = self.datos.tam_imagenes.get(clave, "")
        alto_hoja = self.geo.papel[1] - self.geo.m_sup - self.geo.m_inf
        if pedido == "completo":
            f = imagen_desde_b64(im.b64, im.mime, self.ancho, alto_hoja * 0.8, ampliar=True)
            return None if f is None else replace(f, alinear="CENTER")     # si manda el alto, queda centrada
        if pedido == "grande":
            f = imagen_desde_b64(im.b64, im.mime, ancho, min(13 * cm, alto_hoja * 0.7), ampliar=True)
        else:
            f = imagen_desde_b64(im.b64, im.mime, ancho, 7.5 * cm)
            if f is not None and pedido == "pequena":
                f = replace(f, ancho=f.ancho * 0.6, alto=f.alto * 0.6)
        if f is None:
            return None
        return replace(f, alinear={"centro": "CENTER", "derecha": "RIGHT"}.get(self.datos.alin_imagenes.get(clave, ""), "LEFT"))

    @staticmethod
    def _colocar(f: Imagen, sangria: float = 0) -> list:
        """A la izquierda sigue la sangría del texto que acompaña; centrada o a la derecha se mide sobre la hoja."""
        bloques = [Espacio(3), f, Espacio(3)]
        return [Sangrado(bloques, sangria)] if sangria and f.alinear == "LEFT" else bloques

    def _imagenes(self, p: Pregunta, n: int, omitir: frozenset, antes: bool) -> list:
        """Las que van antes del enunciado, o las que van después."""
        out = []
        for posicion, im in enumerate(p.images or []):
            if va_antes(im) != antes:
                continue
            if im.b64 in omitir:
                continue                          # ya salió con el enunciado compartido
            f = self._imagen_de_pregunta(p, posicion, im)
            if f is None:
                self.imagenes_fallidas.append(n)
            else:
                out += self._colocar(f)
        return out

    # ---- enunciado compartido ----
    @staticmethod
    def _imagenes_comunes(grupo: List[Pregunta]) -> frozenset:
        """Las imágenes del enunciado compartido, que se imprimen una sola vez con él: las marcadas como suyas y las
        que llevan TODAS las preguntas de un grupo de dos o más (el código o la figura de la que se pregunta)."""
        marcadas = {im.b64 for im in imagenes_compartidas(grupo[0]) if im.b64}
        if len(grupo) < 2:
            return frozenset(marcadas)
        comunes = {im.b64 for im in grupo[0].images or [] if im.b64}
        for p in grupo[1:]:
            comunes &= {im.b64 for im in p.images or []}
        return frozenset(marcadas | comunes)

    def _bloque_compartido(self, texto: str, primero: int, ultimo: int, grupo: List[Pregunta], comunes: frozenset) -> list:
        """«Con base en el siguiente enunciado, responda las preguntas 1 a 5», el enunciado y sus imágenes. Los
        números son los IMPRESOS (cambian si se agrupa por tipo o en una versión)."""
        if primero == ultimo:
            cuales = f"la pregunta {primero}"
        else:
            cuales = f"las preguntas {primero} {'y' if ultimo == primero + 1 else 'a'} {ultimo}"
        propias = [(k, im) for k, im in enumerate(grupo[0].images or []) if im.b64 in comunes]
        base = "el siguiente enunciado" if texto else "la siguiente imagen" if len(propias) == 1 else "las siguientes imágenes"
        out: list = [self._p(f"Con base en {base}, responda {cuales}:", "compartido_titulo")]
        def colocar(antes: bool) -> list:
            puestas: list = []
            for k, im in propias:
                if (bool(im.compartida) and va_antes(im)) != antes:
                    continue
                f = self._imagen_de_pregunta(grupo[0], k, im)
                if f is None:
                    self.imagenes_fallidas.append(primero)
                else:
                    puestas += self._colocar(f, self.sangria)
            return puestas

        out += colocar(True)
        doc = rico_de(grupo[0].rico, "contexto", texto) if texto and len(texto) <= MAX_COMPARTIDO else None
        if doc:
            out += self._rico(doc, "compartido", self.ancho - self.sangria)
        elif texto:
            out.append(self._p(self.txt.marcado(_campo_largo(texto, MAX_COMPARTIDO)), "compartido"))
        return out + colocar(False)

    # ---- recuadro del procedimiento ----
    def _con_procedimiento(self, tipo: Optional[str]) -> bool:
        return ((tipo == "numerical" and self.datos.procedimiento_numerica)
                or (tipo == "shortanswer" and self.datos.procedimiento_corta))

    def _procedimiento(self) -> list:
        return [self._p("Procedimiento:", "ayuda"), Recuadro(self.alto_procedimiento, self.fondo)]

    # ---- orden en que se IMPRIMEN las opciones (y por tanto la clave) ----
    def _opciones_impresas(self, p: PreguntaMultichoice) -> List[Tuple[str, str, bool, str]]:
        """[(letra impresa, texto, es correcta, letra en el editor)] en el orden del papel. Con `mezclar` se barajan (siempre igual para la
        misma pregunta) para que la clave no forme un patrón; una pregunta cuyas opciones dependen de su posición
        («todas las anteriores», «A y B») conserva el suyo. Al barajar, las letras se reasignan A, B, C…"""
        correctas = set(p.resolver_correctas()[0])
        items = [(L, p.options[L]) for L in sorted(p.options or {})]
        if self.datos.mezclar and len(items) > 1 and not any(_POSICIONAL.search(str(tx)) for _, tx in items):
            random.Random(f"mc-{p.num}").shuffle(items)
            return [(chr(65 + i) if i < 26 else str(i + 1), tx, L in correctas, L) for i, (L, tx) in enumerate(items)]
        return [(L, tx, L in correctas, L) for L, tx in items]

    def _pareo(self, p: PreguntaMatching):
        """(claves de la Columna A, [(letra impresa, texto)] de la Columna B, {clave de A: letra impresa de su pareja}).
        Con `mezclar` la Columna B se baraja hasta que las respuestas no formen un patrón (1-a, 2-b, 3-c… o al revés,
        o casi todas en su sitio): en el documento original suele ir en el mismo orden que la A."""
        col_a, col_b = p.col_a or {}, p.col_b or {}
        a_claves = sorted(col_a, key=lambda x: int(x) if str(x).isdigit() else str(x))
        b_claves = sorted(col_b)
        parejas = [p.letra_de(k) for k in a_claves]
        orden = list(b_claves)
        if self.datos.mezclar and len(orden) > 1:
            for intento in range(80):
                cand = list(b_claves)
                random.Random(f"mt-{p.num}-{intento}").shuffle(cand)
                seq = [cand.index(L) for L in parejas if L is not None]
                if len(seq) < 3:
                    bueno = cand != b_claves
                else:
                    fijos = sum(1 for i, s in enumerate(seq) if i == s)
                    bueno = seq != sorted(seq) and seq != sorted(seq, reverse=True) and fijos <= len(seq) // 3
                orden = cand
                if bueno:
                    break
            letras = [chr(97 + i) if i < 26 else str(i + 1) for i in range(len(orden))]
        else:
            letras = list(orden)
        impresas = [(letras[i], col_b[L]) for i, L in enumerate(orden)]
        nueva = {L: letras[i] for i, L in enumerate(orden)}
        return a_claves, impresas, {k: nueva.get(L) for k, L in zip(a_claves, parejas)}

    def _orden_impreso(self, p: PreguntaOrdering) -> Tuple[List[Tuple[str, str, str]], List[str]]:
        """([(letra impresa, texto, letra en el editor)] como se le presentan al estudiante, [letra impresa de cada lugar]).
        Nunca salen en el orden correcto, ni con `mezclar` apagado: la pregunta traería su respuesta.
        Por eso, con tres o cuatro elementos, corregir la clave puede cambiar cómo salen: la hoja impresa antes deja de coincidir y
        el celular lo dice (en él se puede corregir la respuesta de esa evaluación)."""
        items, orden = p.items or {}, p.en_orden() or []
        azar = random.Random(f"or-{p.num}") if self.datos.mezclar else None
        impresos = [(self._letra_opcion(i), items[L], L) for i, L in enumerate(ordenar.para_mostrar(sorted(items), orden, azar))]
        letra = {L: impresa for impresa, _tx, L in impresos}
        return impresos, [letra[L] for L in orden]

    def _elementos(self, p: PreguntaOrdering) -> list:
        marcados = [f"<b>{letra})</b> {self._linea(p, 'items', de, texto)}" for letra, texto, de in self._orden_impreso(p)[0]]
        en_fila = self._bloques_opciones(None, marcados)
        if en_fila:
            return en_fila
        return [Parrafo(self.est["opcion_folleto"], self._linea(p, "items", de, texto), vineta=f"{letra})")
                for letra, texto, de in self._orden_impreso(p)[0]]

    def _tabla_pareo(self, p: PreguntaMatching, folleto: bool) -> TablaPareo:
        col_a = p.col_a or {}
        a_claves, b_impresas, _de_a = self._pareo(p)
        columna = (self.ancho - self.sangria) / 2 - 40           # lo que puede medir una fórmula dentro de una columna
        marcar = lambda s: self.txt.marcado(s, columna)
        filas = [(self._p("<b>Columna A</b>", "celda"), self._p("<b>Columna B</b>", "celda"))]
        for i in range(max(len(a_claves), len(b_impresas))):
            if folleto:
                izq = (f"<b>{marcar(a_claves[i])}.</b> {self._linea(p, 'col_a', a_claves[i], col_a[a_claves[i]], columna)}") if i < len(a_claves) else ""
            else:
                izq = (f"<b>______ {marcar(a_claves[i])}.</b> {self._linea(p, 'col_a', a_claves[i], col_a[a_claves[i]], columna)}") if i < len(a_claves) else ""
            der = (f"<b>{marcar(b_impresas[i][0])})</b> {marcar(b_impresas[i][1])}") if i < len(b_impresas) else ""
            filas.append((self._p(izq, "celda"), self._p(der, "celda")))
        return TablaPareo(filas)

    # ---- opciones en una línea y preguntas en columnas ----
    @staticmethod
    def _texto_de(marcado: str) -> str:
        """El texto que se ve de un marcado (sin etiquetas), para medirlo sin contar avisos otra vez."""
        return html.unescape(re.sub(r"<[^>]+>", "", marcado))

    def _columnas_de_opciones(self, marcados: List[str], con_casilla: bool) -> int:
        """Cuántas opciones caben por renglón: todas en una línea, de dos en dos, o una debajo de otra (1)."""
        n = len(marcados)
        if n < 2 or n > 6 or any("<img" in m or "<br/>" in m for m in marcados):
            return 1
        extra = (LADO_CASILLA + 9 + 10) if con_casilla else 18
        necesario = max(self._ancho_texto(self._texto_de(m), "p", self.Q, negrita=False) for m in marcados) + extra
        if necesario <= self.ancho_opciones / n:
            return n
        if n >= 3 and necesario <= self.ancho_opciones / 2:
            return 2
        return 1

    def _bloques_opciones(self, casilla: Optional[str], marcados: List[str]) -> list:
        """Las opciones de una pregunta: una por renglón (como siempre) o, con `opciones_en_linea` y si son cortas, varias
        por renglón. `casilla` None = sin casilla (el folleto)."""
        columnas = self._columnas_de_opciones(marcados, casilla is not None) if self.datos.opciones_en_linea else 1
        if columnas <= 1:
            return [Opcion(casilla, m) for m in marcados] if casilla is not None else []
        return [FilaOpciones([Opcion(casilla or "", m) for m in marcados], columnas, self.ancho_opciones / columnas, casilla)]

    def _es_de_columna(self, p: Pregunta) -> bool:
        """Solo lo corto cabe bien en una columna: selección múltiple y verdadero/falso, sin imágenes."""
        con_tabla = any(isinstance(b, dict) and b.get("t") == "tabla" for doc in (p.rico or {}).values() if isinstance(doc, list) for b in doc)
        return isinstance(p, (PreguntaMultichoice, PreguntaTruefalse)) and not (p.images or []) and not con_tabla

    def _pregunta_en_columna(self, n: int, p: Pregunta, puntos: float, ayudas: bool, omitir: frozenset) -> Grupo:
        """La pregunta armada para una columna: sus fórmulas y opciones miden lo que cabe en ella."""
        formula, opciones = self.txt.ancho_formula, self.ancho_opciones
        self.txt.ancho_formula = self.ancho_columna - self.sangria - 24
        self.ancho_opciones = self.ancho_columna - self.sangria
        try:
            return self.pregunta(n, p, puntos, ayudas, omitir)
        finally:
            self.txt.ancho_formula, self.ancho_opciones = formula, opciones

    # ---- una pregunta del examen (sin respuestas) ----
    def pregunta(self, n: int, p: Pregunta, puntos: float, ayudas: bool = True,
                 omitir: frozenset = frozenset()) -> Grupo:
        """`omitir`: imágenes (base64) que ya se imprimieron con el enunciado compartido."""
        if self.folleto:
            return self._pregunta_folleto(n, p, puntos, ayudas, omitir)
        if isinstance(p, PreguntaMultichoice):
            letras, _ = p.resolver_correctas()
            varias = len(letras) > 1
            dentro: list = []
            if ayudas:
                dentro.append(self._p("Seleccione todas las que correspondan." if varias else "Seleccione una.", "ayuda"))
            dentro += self._bloques_opciones("cuadrada" if varias else "redonda", [
                f"<b>{self.txt.marcado(letra)})</b> {self._linea(p, 'options', de, texto)}" for letra, texto, _ok, de in self._opciones_impresas(p)])
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir) + [Sangrado(dentro, self.sangria)])

        if isinstance(p, PreguntaTruefalse):
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir)
                         + [Sangrado(self._bloques_opciones("redonda", ["Verdadero", "Falso"]), self.sangria)])

        if isinstance(p, PreguntaMatching):
            dentro = ([self._p("Escriba en cada espacio la letra de la Columna B que corresponde.", "ayuda")] if ayudas else [])
            dentro.append(self._tabla_pareo(p, False))
            return Grupo(self._enunciado(n, p, p.stem or DEFAULT_MATCHING_STEM, puntos, omitir)
                         + [Sangrado(dentro, self.sangria)])

        if isinstance(p, PreguntaCloze):
            return self._cloze(n, p, puntos, ayudas, omitir)

        if isinstance(p, PreguntaOrdering):
            dentro = ([self._p("Escriba en cada lugar la letra del elemento que corresponde.", "ayuda")] if ayudas else [])
            lugares = "\u00a0\u00a0\u00a0 ".join(f"<b>{i}.º</b>\u00a0______" for i in range(1, len(p.items or {}) + 1))
            dentro += self._elementos(p) + [Espacio(5), self._p(lugares)]
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir) + [Sangrado(dentro, self.sangria)])

        if isinstance(p, PreguntaEssay):
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir)
                         + [Sangrado([Espacio(4), Recuadro(self.alto_ensayo, self.fondo)], self.sangria)])

        # respuesta corta y numérica: una línea (y, si se pidió, antes un recuadro para el procedimiento)
        dentro = [Espacio(4)]
        if self._con_procedimiento(p.tipo):
            dentro += self._procedimiento() + [Espacio(8)]
        dentro.append(self._p("Respuesta: " + "_" * 38))
        return Grupo(self._enunciado(n, p, p.stem, puntos, omitir) + [Sangrado(dentro, self.sangria)])

    def _pregunta_folleto(self, n: int, p: Pregunta, puntos: float, ayudas: bool, omitir: frozenset = frozenset()) -> Grupo:
        """La pregunta del folleto: solo para leer. No lleva casillas ni rayas (se responde en la hoja de respuestas)."""
        if isinstance(p, PreguntaMultichoice):
            varias = len(p.resolver_correctas()[0]) > 1
            dentro: list = []
            if ayudas:
                dentro.append(self._p("Seleccione todas las que correspondan." if varias else "Seleccione una.", "ayuda"))
            opciones = self._opciones_impresas(p)
            en_fila = self._bloques_opciones(None, [f"<b>{self.txt.marcado(letra)})</b> {self._linea(p, 'options', de, texto)}" for letra, texto, _ok, de in opciones])
            if en_fila and isinstance(en_fila[0], FilaOpciones):
                dentro += en_fila
            else:
                dentro += [Parrafo(self.est["opcion_folleto"], self._linea(p, "options", de, texto), vineta=f"{self.txt.marcado(letra)})")
                           for letra, texto, _ok, de in opciones]
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir) + [Sangrado(dentro, self.sangria)])
        if isinstance(p, PreguntaMatching):
            return Grupo(self._enunciado(n, p, p.stem or DEFAULT_MATCHING_STEM, puntos, omitir)
                         + [Sangrado([self._tabla_pareo(p, True)], self.sangria)])
        if isinstance(p, PreguntaCloze):
            return self._cloze(n, p, puntos, ayudas, omitir)
        if isinstance(p, PreguntaOrdering):
            return Grupo(self._enunciado(n, p, p.stem, puntos, omitir) + [Sangrado(self._elementos(p), self.sangria)])
        # verdadero/falso, respuesta corta, numérica y desarrollo: solo el enunciado
        return Grupo(self._enunciado(n, p, p.stem, puntos, omitir))

    @staticmethod
    def _orden_hueco(p: PreguntaCloze, h) -> List[int]:
        """Posiciones de las opciones de un hueco en el orden en que se IMPRIMEN. Se barajan (siempre igual para
        la misma pregunta) porque en el documento la correcta va primera; la clave usa este mismo orden."""
        orden = list(range(len(h.opciones)))
        azar = random.Random(f"{p.num}-{h.letra}")
        azar.shuffle(orden)
        if len(orden) > 1 and orden[0] == 0:           # nunca en su lugar de origen: ahí va la correcta
            j = azar.randrange(1, len(orden))
            orden[0], orden[j] = orden[j], orden[0]
        return orden

    @staticmethod
    def _letra_opcion(i: int) -> str:
        return "abcdefghijklmnopqrstuvwxyz"[i] if i < 26 else str(i + 1)

    def _cloze(self, n: int, p: PreguntaCloze, puntos: float, ayudas: bool = True, omitir: frozenset = frozenset()) -> Grupo:
        """Un «Completar» en papel, como el cloze de opción múltiple de los exámenes: en el texto cada espacio es
        «(1) ____» y debajo, UNA LISTA POR ESPACIO con sus opciones lettered a), b), c)… (una por línea si son
        largas, en una sola línea si son cortas). El estudiante escribe la letra elegida en el espacio. Un espacio
        con un solo texto posible es de escribir y lleva una raya larga."""
        texto = p.text or ""
        huecos = p.huecos()
        trozos, ultimo = [], 0
        for k, h in enumerate(huecos, 1):
            trozos.append(self.txt.marcado(texto[ultimo:h.inicio]))
            raya = "_" * (10 if len(h.opciones) >= 2 else 22)
            trozos.append(f"<b>({k})</b>\u00a0{raya}")
            ultimo = h.fin
        trozos.append(self.txt.marcado(texto[ultimo:]))
        doc = rico_de(p.rico, "text", texto)
        marcas = [f"qzH{k}Hzq" for k in range(len(huecos))]
        apartado = apartar(doc, [texto[h.inicio:h.fin] for h in huecos], marcas) if doc else None
        if apartado:
            puestos = {}
            for k, (marca, h) in enumerate(zip(marcas, huecos), 1):
                raya = "_" * (10 if len(h.opciones) >= 2 else 22)
                puestos[marca] = (f"<b>({k})</b>\u00a0{raya}", f"({k}) {raya}")

        def armar(vineta: Optional[str]) -> list:
            if apartado:
                return self._rico(apartado, "enunciado", self.ancho_opciones, vineta=vineta, cola=self._pts_de(puntos), huecos=puestos)
            return [Parrafo(self.est["enunciado"], "".join(trozos) + self._pts_de(puntos), vineta=vineta)]
        # Las opciones van en un renglón solo si TODOS los espacios de la pregunta caben así: mezcladas se ven desordenadas.
        estilo = self.est["celda"]
        def linea(h) -> str:
            return "    ".join(f"{self._letra_opcion(k)}) {self.txt.plano(h.opciones[i])}" for k, i in enumerate(self._orden_hueco(p, h)))
        en_linea = all("\n" not in texto_linea and self._ancho_texto(texto_linea, "p", estilo.tam) <= self.ancho - self.sangria - 1.0 * cm
                       for texto_linea in (linea(h) for h in huecos if len(h.opciones) >= 2))
        filas = []
        for k_hueco, h in enumerate(huecos, 1):
            if len(h.opciones) < 2:
                continue
            correctas, _ = h.resolver()
            opciones = [(self._letra_opcion(k), self.txt.marcado(h.opciones[i])) for k, i in enumerate(self._orden_hueco(p, h))]
            if en_linea:
                # espacios que no se juntan: sin ellos las opciones quedarían pegadas
                celda = [self._p("\u00a0\u00a0\u00a0 ".join(f"<b>{le})</b>\u00a0{tx}" for le, tx in opciones), "celda")]
            else:
                celda = [Parrafo(self.est["opcion_lista"], tx, vineta=f"{le})") for le, tx in opciones]
            if len(correctas) > 1:
                celda.append(self._p("Elija todas las que correspondan: escriba todas las letras.", "ayuda"))
            filas.append((self._p(f"<b>{k_hueco}.</b>", "celda"), celda))
        cuerpo: list = []
        if filas:
            dentro: list = []
            if ayudas:
                dentro.append(self._p("Escriba en cada espacio la letra de la opción que lo completa." if all(len(h.opciones) >= 2 for h in huecos)
                                      else "En los espacios con opciones escriba la letra elegida; en los demás, la respuesta.", "ayuda"))
            dentro.append(TablaHuecos(filas))
            cuerpo = [Sangrado(dentro, self.sangria)]
        return Grupo(self._con_imagenes(n, p, omitir, armar) + cuerpo)

    # ---- una entrada de la clave ----
    def entrada_clave(self, n: int, p: Pregunta, puntos: float) -> Grupo:
        t = self.txt
        lineas: list = []
        if isinstance(p, PreguntaMultichoice):
            lineas = [f"<b>{t.marcado(L)})</b> {self._linea(p, 'options', de, tx)}" for L, tx, ok, de in self._opciones_impresas(p) if ok]
        elif isinstance(p, PreguntaTruefalse):
            v = p.es_verdadero()
            lineas = ["<b>Verdadero</b>" if v else "<b>Falso</b>"] if v is not None else []
        elif isinstance(p, PreguntaMatching):
            a_claves, b_impresas, de_a = self._pareo(p)
            textos_b = dict(b_impresas)
            lineas = [f"{t.marcado(k)}. {self._linea(p, 'col_a', k, (p.col_a or {})[k])} → <b>{t.marcado(de_a[k])})</b> {t.marcado(textos_b[de_a[k]])}"
                      for k in a_claves if de_a.get(k)]
        elif isinstance(p, PreguntaCloze):
            for k_hueco, h in enumerate(p.huecos(), 1):
                idx, _ = h.resolver()
                if not idx:
                    continue
                if len(h.opciones) >= 2:
                    pos = {i: k for k, i in enumerate(self._orden_hueco(p, h))}      # el mismo orden que se imprimió
                    dicho = "; ".join(f"<b>{self._letra_opcion(pos[i])})</b> {t.marcado(h.opciones[i])}" for i in sorted(idx, key=pos.get))
                else:
                    dicho = f"<b>{t.marcado(h.opciones[idx[0]])}</b>"
                lineas.append(f"<b>({k_hueco})</b> " + dicho)
        elif isinstance(p, PreguntaOrdering):
            impresos, lugares = self._orden_impreso(p)
            por_letra = {letra: self._linea(p, "items", de, tx) for letra, tx, de in impresos}
            lineas = [f"{i}.º <b>{letra})</b> {por_letra[letra]}" for i, letra in enumerate(lugares, 1)]
            if not any("<br/>" in x or "<img" in x for x in lineas):
                lineas = [" · ".join(lineas)] if lineas else []          # seguidos: así se leen como una secuencia
        elif isinstance(p, PreguntaNumerical):
            v = p.valor_numerico() or p.respuesta_texto.strip()
            lineas = [f"<b>{t.marcado(v)}</b>"] if v and not p.sin_respuesta else []
        elif isinstance(p, PreguntaShortanswer):
            lineas = [f"<b>{t.marcado(p.respuesta_texto.strip())}</b>"] if not p.sin_respuesta else []
        elif isinstance(p, PreguntaEssay):
            lineas = ["<i>Respuesta abierta: se califica a mano.</i>"]
            if (p.feedback or "").strip():
                lineas.append(self._nota(p, "Orientación", "feedback", p.feedback.strip()))
        if not lineas:
            lineas = ["<i>(sin respuesta válida en la clave)</i>"]
        lineas += self._comentarios(p)
        cabecera = self.txt.marcado(self._resumen(p)) + f" <font size='{self.Q * 0.8:.1f}' color='{GRIS}'>({_pts(puntos)})</font>"
        return Grupo([Parrafo(self.est["clave"], cabecera, vineta=f"{n}."),
                      Sangrado(self._notas(lineas), self.sangria)])

    def _nota(self, p: Pregunta, rotulo: str, campo: str, texto: str):
        """«Comentario: …» de la clave: un renglón de marcado o, si el texto tiene formato, sus bloques."""
        doc = rico_de(p.rico, campo, texto)
        if doc:
            return self._rico(doc, "pequeno", self.ancho - self.sangria, prefijo=f"<i>{rotulo}:</i> ")
        return f"<i>{rotulo}:</i> {self.txt.marcado(texto)}"

    def _notas(self, lineas: list) -> list:
        salida: list = []
        for x in lineas:
            salida += x if isinstance(x, list) else [self._p(x, "pequeno")]
        return salida

    def _comentarios(self, p: Pregunta) -> list:
        """Con `clave_comentada`: la retroalimentación y la rúbrica de la pregunta, para quien califica. En el desarrollo la
        retroalimentación ya sale como «Orientación»."""
        if not self.datos.clave_comentada:
            return []
        lineas = []
        if not isinstance(p, PreguntaEssay) and (p.feedback or "").strip():
            lineas.append(self._nota(p, "Comentario", "feedback", p.feedback.strip()))
        rubrica = str((p.extra_data or {}).get("info_calificador") or "").strip()
        if rubrica:
            lineas.append(self._nota(p, "Rúbrica", "info_calificador", rubrica))
        return lineas

    def _comentarios_de_clave(self) -> list:
        """En la clave de la hoja de respuestas (una hoja llena, sin textos): los comentarios de cada pregunta aparte."""
        if not self.datos.clave_comentada:
            return []
        salida: list = []
        n = 0
        for _tipo, grupo in self.partes():
            for p, _pts in grupo:
                n += 1
                lineas = self._comentarios(p)
                if lineas:
                    salida.append(Grupo([Parrafo(self.est["clave"], self.txt.marcado(self._resumen(p)), vineta=f"{n}."),
                                         Sangrado(self._notas(lineas), self.sangria)]))
        if not salida:
            return []
        return [Espacio(10), self._p("COMENTARIOS PARA QUIEN CALIFICA", "rotulo"), Espacio(2)] + salida

    @staticmethod
    def _resumen(p: Pregunta, largo: int = 70) -> str:
        """El comienzo del enunciado, para reconocer la pregunta en la clave."""
        s = " ".join((p.stem or p.text or "").split())
        s = re.sub(r"\[[A-Za-z]: ([^\]/]*)[^\]]*\]", "____", s)
        if len(s) <= largo:
            return s
        corte = largo - 1
        for m in _FORMULA_PAPEL.finditer(s):
            if m.start() < corte < m.end():                    # una fórmula no se corta: entera o fuera
                corte = m.end() if m.start() < largo // 3 else m.start()
        return s if corte >= len(s) else s[:corte].rstrip() + "…"

    # ---- hoja de respuestas (y clave llena) ----
    def _valor_cloze(self, p: PreguntaCloze, h) -> str:
        idx, _ = h.resolver()
        if not idx:
            return ""
        if len(h.opciones) >= 2:
            pos = {i: k for k, i in enumerate(self._orden_hueco(p, h))}      # el mismo orden que se imprimió
            return ", ".join(self._letra_opcion(pos[i]) for i in sorted(idx, key=pos.get))
        return h.opciones[idx[0]]

    def _ancho_texto(self, texto: str, grupo: str, tam: float, negrita: bool = True) -> float:
        nombre = familia_para(self.fe if grupo == "e" else self.fp, texto) + ("-B" if negrita else "")
        return pdfmetrics.stringWidth(texto, nombre, tam)

    def _huecos(self, num: int, items) -> Huecos:
        """Reparte «6.  1. ______  2. ______» en líneas: lo que no cabe en una pasa a la siguiente. `items` =
        [(etiqueta, valor o None, largo de la raya o None = hasta el final de la línea)]."""
        aw, tam = self.ancho, self.Q
        # La raya empieza donde empezaría tras el número más ancho de la evaluación: así la 9 y la 10 quedan a plomo.
        x0 = (self._ancho_texto(f"{len(self.puntos)}.", "p", tam) + HUECO_NUMERO_RAYA) if num else 0.0       # num 0: varias respuestas seguidas, cada una con su número
        rotulos = [e for e, _v, _l in items if e]
        if not num and rotulos:                  # la cuadrícula de «1. ___ 2. ___»: el hueco del número es el mismo en todas
            rotulos.append(f"{len(self.puntos)}.")
        ancho_rotulo = max((self._ancho_texto(e, "p", tam) for e in rotulos), default=0.0) + HUECO_ETIQUETA
        lineas, fila, x = [], [], x0
        for etiqueta, valor, largo in items:
            w_et = ancho_rotulo if etiqueta else 0
            real = largo if largo is not None else max(60.0, aw - x - w_et)
            if fila and x + w_et + real > aw:
                lineas.append(fila)
                fila, x = [], x0
                real = largo if largo is not None else max(60.0, aw - x - w_et)
            tam_v = tam
            if valor:
                while tam_v > TAM_MIN_RESPUESTA and self._ancho_texto(valor, "p", tam_v) > real - 4:
                    tam_v -= 0.5
            fila.append((x, etiqueta, valor, w_et, real, tam_v))
            x += w_et + real + 14
        lineas.append(fila)
        return Huecos(num, lineas, tam)

    def _rayas(self, n: int, items, fijo: bool = False) -> list:
        """Las rayas de una pregunta. Si alguna respuesta de la clave es tan larga que no cabe en la suya ni con la
        letra más chica, esa pregunta se escribe como texto, que pasa de renglón (antes se salía de la hoja)."""
        huecos = self._huecos(n, items)
        caben = all(not valor or self._ancho_texto(valor, "p", tam) <= largo - 4
                    for fila in huecos.lineas for _x, _et, valor, _we, largo, tam in fila)
        if caben:
            return [huecos]
        if fijo:            # la clave que se escanea: las rayas quedan donde en la hoja y lo que no cabe se escribe después
            self._aparte.append((n, "; ".join(f"{e} {v}" if e else v for e, v, _l in items if v)))
            return [self._huecos(n, [(e, None, largo) for e, _v, largo in items])]
        texto = "<br/>".join((f"<b>{self.txt.marcado(etiqueta)}</b>\u00a0 " if etiqueta else "")
                             + f"<b>{self.txt.marcado(valor or '—')}</b>" for etiqueta, valor, _largo in items)
        return [Parrafo(self.est["clave"], texto, vineta=f"{n}." if n else None)]

    def _fila_hoja(self, n: int, p: Pregunta, llena: bool, fijo: bool = False) -> list:
        """Lo que escribe el estudiante para una pregunta que no es de burbujas (con `llena`, la respuesta). Con `fijo`
        (la clave que se escanea) ocupa exactamente lo mismo que en blanco."""
        if isinstance(p, PreguntaMatching):
            a_claves, _b, de_a = self._pareo(p)
            items = [(f"{self.txt.plano(k)}.", (self.txt.plano(de_a.get(k) or "") if llena else None), 1.5 * cm) for k in a_claves]
            return self._rayas(n, items, fijo)
        if isinstance(p, PreguntaCloze):
            items = []
            for k, h in enumerate(p.huecos(), 1):
                con_opciones = len(h.opciones) >= 2
                items.append((f"{k}.", self.txt.plano(self._valor_cloze(p, h)) if llena else None, 1.7 * cm if con_opciones else 5.5 * cm))
            return self._rayas(n, items, fijo)
        if isinstance(p, PreguntaOrdering):
            lugares = self._orden_impreso(p)[1]
            return self._rayas(n, [(f"{i}.º", (lugares[i - 1] if llena and lugares else None), 1.5 * cm) for i in range(1, len(p.items or {}) + 1)], fijo)
        # en la clave no hay recuadro: solo la respuesta
        recuadro = ([Sangrado([Espacio(2)] + self._procedimiento() + [Espacio(6)], self.sangria)]
                    if (not llena or fijo) and self._con_procedimiento(p.tipo) else [])
        if isinstance(p, PreguntaNumerical):
            v = (p.valor_numerico() or p.respuesta_texto.strip()) if llena and not p.sin_respuesta else None
            return self._rayas(n, [("", self.txt.plano(v) if v else None, 5 * cm)], fijo) + recuadro
        if isinstance(p, PreguntaShortanswer):
            v = p.respuesta_texto.strip() if llena and not p.sin_respuesta else None
            return self._rayas(n, [("", self.txt.plano(v) if v else None, None)], fijo) + recuadro
        if isinstance(p, PreguntaEssay):
            if llena and fijo:
                orientacion = (p.feedback or "").strip()
                self._aparte.append((n, "Respuesta abierta: se califica a mano." + (f" Orientación: {orientacion}" if orientacion else "")))
                return self._fila_hoja(n, p, False)
            if llena:
                texto = f"<b>{n}.</b> <i>Respuesta abierta: se califica a mano.</i>"
                if (p.feedback or "").strip():
                    texto += f" <i>Orientación:</i> {self.txt.marcado(p.feedback.strip())}"
                return [self._p(texto, "pequeno"), Espacio(4)]
            return [self._p(f"<b>{n}.</b>", "pequeno"), Espacio(3), Recuadro(self.alto_ensayo, self.fondo), Espacio(4)]
        return [self._p(f"<b>{n}.</b>", "pequeno")]

    def _burbujas(self, n: int, p: Pregunta, llena: bool) -> Burbujas:
        if isinstance(p, PreguntaTruefalse):
            v = p.es_verdadero()
            return Burbujas(n, ["V", "F"], True, tuple([("V" if v else "F")] if llena and v is not None else []))
        opciones = self._opciones_impresas(p)
        correctas = [L for L, _tx, ok, _de in opciones if ok]
        return Burbujas(n, [L for L, _tx, _ok, _de in opciones], len(correctas) <= 1, tuple(correctas if llena else []))

    def hoja_respuestas(self, llena: bool, corregibles: Optional[Dict[int, List[FilaCorregible]]] = None) -> list:
        """La hoja de respuestas por partes: burbujas para opción múltiple y verdadero/falso, rayas para lo demás.
        Con `llena` es la clave (las mismas burbujas rellenas y las respuestas escritas).
        Con `corregibles` ({número de pregunta: sus filas}) es la hoja que corrige el celular: esas preguntas van en
        burbujas (una fila por pregunta, por ítem o por espacio), siempre redondas o cuadradas y sin importar el estilo
        elegido, y lo demás se escribe como siempre, en su parte."""
        salida: list = []
        n = 0
        # Un solo sitio para la primera burbuja en toda la hoja, según el número o rótulo más ancho («105.», «31.1»).
        rotulos = [f"{len(self.puntos)}."] + [f.etiqueta for filas in (corregibles or {}).values() for f in filas if "." in f.etiqueta]
        sangria = max(24.0, max(pdfmetrics.stringWidth(r, self.fp + "-B", 9) for r in rotulos) + HUECO_NUMERO)
        # Las mismas columnas en toda la hoja: las marca la fila con más opciones (así V/F queda a plomo con las demás).
        opciones, k = [0], 0
        for _tipo, grupo in self.partes():
            for p, _pts_ in grupo:
                k += 1
                if corregibles is None and isinstance(p, (PreguntaMultichoice, PreguntaTruefalse)):
                    opciones.append(len(self._burbujas(k, p, llena).letras))
        mas_opciones = max(opciones)
        # En la hoja que corrige el celular cada bloque usa las columnas que le caben (un emparejamiento ancho no obliga a
        # poner todo en una). El teléfono no depende de que coincidan: cada fila lleva su posición en el código QR.
        paso_hoja, alto_hoja, por_bloque, tope_columnas = self.datos.diseno_hoja or (PASO_CORREGIBLE, ALTO_FILA_CORREGIBLE,
                                                                                   FILAS_POR_BLOQUE, COLUMNAS_HOJA[0])

        def columnas_para(letras: int) -> int:
            fila = sangria + (letras - 1) * paso_hoja + DIAMETRO_BURBUJA + AIRE_COLUMNAS     # lo que mide de verdad, con su aire
            return max(1, min(tope_columnas, int(self.ancho // fila)))
        for i, (tipo, grupo) in enumerate(self.partes()):
            titulo = self._titulo_parte(i, tipo, grupo, True, hoja=True) if tipo is not None else []
            corrida: List[Burbujas] = []

            def emitir(piezas: list):
                nonlocal titulo
                salida.append(Grupo(titulo + piezas))
                titulo = []

            def vaciar():
                if not corrida:
                    return
                if self.hoja_estilo == "rayas" and corregibles is None:
                    # una raya por pregunta, varias por renglón: el estudiante escribe la letra
                    emitir(self._rayas(0, [(f"{b.num}.", ", ".join(b.marcadas) if llena else None, 1.8 * cm) for b in corrida]))
                    corrida.clear()
                    return
                tope = max(2, int((self.ancho - 32) // PASO_BURBUJAS)) if corregibles is None else self._tope_letras()
                comun = min(mas_opciones, tope)          # en la hoja corregible es 0: cada bloque mide lo suyo
                if any(len(b.letras) > tope for b in corrida):
                    # Más opciones de las que caben a lo ancho: siguen en otro renglón (sin repetir el número).
                    corrida[:] = [replace(b, num=b.num if k == 0 else 0, letras=b.letras[k:k + tope])
                                  for b in corrida for k in range(0, len(b.letras), tope)]
                if corregibles is not None and any(b.rotulo for b in corrida):
                    # Con ítems («51.3»): cada pregunta va en sus propias columnas; las demás, como siempre.
                    for con_items, tramo in itertools.groupby(list(corrida), key=lambda b: bool(b.rotulo)):
                        if con_items:
                            # Seguidas las preguntas que usan las mismas columnas (p. ej. dos pareos; luego dos «Completar»).
                            preguntas = [list(g) for _, g in itertools.groupby(tramo, key=lambda b: b.clave.split(".")[0])]
                            for cols, juntas in itertools.groupby(preguntas, key=lambda q: columnas_para(max(len(b.letras) for b in q))):
                                for rejilla in self._rejillas_por_pregunta([b for q in juntas for b in q], sangria, cols, paso_hoja, alto_hoja, por_bloque):
                                    emitir([Espacio(2), rejilla, Espacio(4)])
                        else:
                            corrida[:] = list(tramo)
                            en_columnas(comun)
                else:
                    en_columnas(comun)
                corrida.clear()

            def en_columnas(comun: int):
                maximo = max(comun, max(len(b.letras) for b in corrida))
                rotulo = max(28 if corregibles is None else 36, sangria + 4)     # los rótulos «12.3» de la hoja corregible son más anchos
                if corregibles is None:
                    paso, alto_fila = PASO_BURBUJAS, 19
                    cols = max(1, min(4, int(self.ancho // (rotulo + maximo * paso + 8))))
                else:
                    paso, alto_fila, cols = paso_hoja, alto_hoja, columnas_para(maximo)
                # Una parte larga va entera junto con su título; si no cabe en lo que queda de la página salta a la siguiente y
                # deja la anterior casi vacía. En la hoja corregible eso dejaría una página sin burbujas: ahí se parte en bloques.
                tam_bloque = len(corrida) if corregibles is None else cols * por_bloque
                for ini in range(0, len(corrida), tam_bloque):
                    parte = corrida[ini:ini + tam_bloque]
                    filas = -(-len(parte) // cols)
                    celdas = [[parte[c * filas + r] if c * filas + r < len(parte) else None for c in range(cols)] for r in range(filas)]
                    emitir([Espacio(2), RejillaBurbujas(celdas, cols, caja=self.hoja_estilo == "casillas" and corregibles is None,
                                                       paso=paso, alto_fila=alto_fila, sangria=sangria), Espacio(4)])

            for p, _pts_ in grupo:
                n += 1
                if corregibles is not None and n in corregibles:
                    for f in corregibles[n]:
                        sub = "." in f.etiqueta
                        corrida.append(Burbujas(int(f.etiqueta.split(".")[0]), list(f.letras), not f.multiple,
                                                tuple(f.correctas) if llena else (), rotulo=f.etiqueta if sub else "", clave=f.etiqueta))
                elif corregibles is None and isinstance(p, (PreguntaMultichoice, PreguntaTruefalse)):
                    corrida.append(self._burbujas(n, p, llena))
                else:
                    vaciar()
                    emitir(self._fila_hoja(n, p, llena, fijo=corregibles is not None))
            vaciar()
        return salida

    # ---- hoja que se corrige con la cámara del celular ----
    def _rejillas_por_pregunta(self, filas: List[Burbujas], sangria: float, cols: int, paso: float, alto_fila: float,
                              por_bloque: int) -> List[RejillaBurbujas]:
        """Emparejamiento y «Completar»: cada pregunta empieza en una columna y no se corta a la mitad de la página.
        Caben lado a lado mientras ninguna pase de `FILAS_POR_PREGUNTA` de alto."""
        preguntas = [list(g) for _, g in itertools.groupby(filas, key=lambda b: b.clave.split(".")[0])]

        def rejilla(columnas, alto: int) -> RejillaBurbujas:
            celdas = [[columnas[c][r] if c < len(columnas) and r < len(columnas[c]) else None for c in range(cols)] for r in range(alto)]
            return RejillaBurbujas(celdas, cols, sangria=sangria, paso=paso, alto_fila=alto_fila)

        def alto(banda) -> Optional[int]:
            return next((h for h in range(1, FILAS_POR_PREGUNTA + 1) if sum(-(-len(q) // h) for q in banda) <= cols), None)

        if cols == 1:
            # Una debajo de otra: entera si es corta; una larga sigue en trozos, para que la página no quede a medio llenar.
            return [rejilla([t], len(t)) for q in preguntas
                    for t in ([q] if len(q) <= FILAS_POR_PREGUNTA else [q[i:i + por_bloque] for i in range(0, len(q), por_bloque)])]

        bandas: List[List[List[Burbujas]]] = []
        for q in preguntas:
            if bandas and alto(bandas[-1] + [q]) is not None:
                bandas[-1].append(q)
            else:
                bandas.append([q])
        altos = [alto(b) or -(-len(b[0]) // cols) for b in bandas]              # sin `alto`: una sola pregunta muy larga
        if sum(altos) > -(-len(filas) // cols):
            # Quedarían columnas a medio llenar (preguntas de largos muy distintos): juntas, como el resto de la hoja.
            bloques = [filas[i:i + cols * por_bloque] for i in range(0, len(filas), cols * por_bloque)]
            return [rejilla([b[c:c + n] for c in range(0, len(b), n)], n) for b in bloques for n in [-(-len(b) // cols)]]
        return [rejilla([q[i:i + n] for q in banda for i in range(0, len(q), n)], n) for banda, n in zip(bandas, altos)]

    def con_marcas(self) -> bool:
        """¿La hoja de respuestas lleva las marcas de esquina? Solo si se pidió, hay hoja aparte y no es folleto. Las
        páginas del examen no cambian: los márgenes más anchos solo se aplican cuando se imprime la hoja o la clave."""
        d = self.datos
        return bool(d.hoja_corregible and d.contenido == "folleto_hoja_clave" and not d.plegado and d.papel in omr.PAPELES_MM
                    and (not d.documento or d.documento in ("hoja", "clave")))

    def _tope_letras(self) -> int:
        """Cuántas burbujas caben en un renglón de la hoja (con el rótulo «12.3» delante)."""
        return max(2, int((self.ancho - 42) // PASO_CORREGIBLE))

    @staticmethod
    def _partir_puntos(pts: float, k: int) -> List[float]:
        """`pts` entre `k` partes, a centésimas y sumando exacto (lo que sobra va en las primeras)."""
        total = int(round(pts * 100))
        base, resto = divmod(total, k)
        return [(base + (1 if i < resto else 0)) / 100 for i in range(k)]

    def _filas_corregibles_de(self, n: int, p: Pregunta, pts: float) -> Optional[List[FilaCorregible]]:
        """Las filas de burbujas de una pregunta, o None si no se puede corregir con la cámara (respuesta escrita,
        sin respuesta, o más opciones de las que caben)."""
        filas = self._filas_corregibles_sin_revisar(n, p, pts)
        if filas is not None and any(len(L) != 1 for f in filas for L in f.letras + f.correctas):
            return None                  # el enlace guarda una letra por burbuja
        if filas is not None and any(len(f.letras) > self._tope_letras() for f in filas):
            return None                  # más opciones de las que caben en un renglón: se contesta a mano
        return filas

    def _filas_corregibles_sin_revisar(self, n: int, p: Pregunta, pts: float) -> Optional[List[FilaCorregible]]:
        if isinstance(p, PreguntaTruefalse):
            v = p.es_verdadero()
            return None if v is None else [FilaCorregible(str(n), ["V", "F"], ["V" if v else "F"], pts, False, self._huella(p, p.stem))]
        if isinstance(p, PreguntaMultichoice):
            opciones = self._opciones_impresas(p)
            letras = [L for L, _tx, _ok, _de in opciones]
            correctas = [L for L, _tx, ok, _de in opciones if ok]
            if not correctas or not 2 <= len(letras) <= omr.MAX_LETRAS:
                return None
            huella = self._huella(p, p.stem, [[L, tx] for L, tx, _ok, _de in opciones])
            return [FilaCorregible(str(n), letras, correctas, pts, len(correctas) > 1, huella)]
        if isinstance(p, PreguntaMatching):
            a_claves, impresas, de_a = self._pareo(p)
            letras = [L for L, _tx in impresas]
            if not a_claves or not 2 <= len(letras) <= omr.MAX_LETRAS or any(de_a.get(k) is None for k in a_claves):
                return None
            partes = self._partir_puntos(pts, len(a_claves))
            columna_a = p.col_a or {}
            return [FilaCorregible(f"{n}.{i}", letras, [de_a[k]], partes[i - 1], False, self._huella(p, p.stem, columna_a[k], impresas))
                    for i, k in enumerate(a_claves, 1)]
        if isinstance(p, PreguntaCloze):
            huecos = p.huecos()
            if not huecos:
                return None
            partes = self._partir_puntos(pts, len(huecos))
            filas = []
            for i, h in enumerate(huecos, 1):
                idx, _ = h.resolver()
                if len(h.opciones) < 2 or len(h.opciones) > omr.MAX_LETRAS or len(idx) != 1:
                    return None
                filas.append(FilaCorregible(f"{n}.{i}", [self._letra_opcion(k) for k in range(len(h.opciones))],
                                            [self._valor_cloze(p, h)], partes[i - 1], False,
                                            self._huella(p, p.text, [h.opciones[k] for k in self._orden_hueco(p, h)])))
            return filas
        if isinstance(p, PreguntaOrdering):
            impresos, lugares = self._orden_impreso(p)
            letras = [L for L, _tx, _de in impresos]
            if not lugares or not 2 <= len(letras) <= omr.MAX_LETRAS:
                return None
            partes = self._partir_puntos(pts, len(lugares))
            huella = self._huella(p, p.stem, [[L, tx] for L, tx, _de in impresos])
            return [FilaCorregible(f"{n}.{i}", letras, [L], partes[i - 1], False, huella) for i, L in enumerate(lugares, 1)]
        return None

    @staticmethod
    def _huella(p: Pregunta, *impreso: Any) -> str:
        """Un resumen de lo que se lee en el papel para una fila: el texto, las opciones en su orden y las imágenes."""
        imagenes = [hashlib.sha256(str(im.b64 or "").encode("ascii", "replace")).hexdigest() for im in (p.images or [])]
        crudo = json.dumps([impreso, imagenes], ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(crudo.encode("utf-8", "replace")).hexdigest()[:16]

    def filas_corregibles(self) -> Tuple[List[FilaCorregible], List[Tuple[int, Pregunta, float]]]:
        """([filas de burbujas], [(número, pregunta, puntos) de lo que se contesta a mano]) en el orden del papel."""
        filas: List[FilaCorregible] = []
        a_mano: List[Tuple[int, Pregunta, float]] = []
        en_burbujas: set = set()
        n = 0
        for _tipo, grupo in self.partes():
            for p, pts in grupo:
                n += 1
                f = self._filas_corregibles_de(n, p, pts)
                if f is None:
                    a_mano.append((n, p, pts))
                else:
                    en_burbujas.add(id(p))
                    for x in f:
                        x.pregunta = n
                        x.q = f"{p.num}{x.etiqueta[len(str(n)):]}"      # las opciones se barajan por `p.num`: mismas letras
                    filas += f
        self._corr_ids = en_burbujas if filas else None
        return filas, a_mano

    def _hoja_corregible(self, filas: List[FilaCorregible], a_mano: list) -> HojaCorregible:
        d = self.datos
        return HojaCorregible(
            filas=filas, papel=d.papel, examen=0, version=d.hoja_version, cedula=d.cedula_burbujas,
            total=round(sum(f.pts for f in filas), 2), manual=round(sum(pts for _n, _p, pts in a_mano), 2),
            escritas=[(n, pts) for n, _p, pts in a_mano], numero=d.cifras_numero if d.cedula_burbujas else 0)

    # ---- partes del examen ----
    def partes(self) -> List[Tuple[Optional[str], List[Tuple[Pregunta, float]]]]:
        """[(tipo, [(pregunta, puntos)])] en el orden en que se imprimen. Sin `partes`, todo va junto y en el orden
        del editor (tipo None). Con `partes` las preguntas se agrupan por tipo, en el orden en que cada tipo aparece
        por primera vez; pero un enunciado compartido con preguntas de VARIOS tipos no se separa: sale entero, con
        sus propias partes (una por tipo) seguidas, para que el enunciado y sus imágenes salgan una sola vez. Entra
        antes de la primera parte general que empieza después de él."""
        pares = list(zip(self.preguntas, self.puntos))
        if not self.datos.partes:
            return [(None, pares)]
        mixtos = [(a, b) for a, b, _ in tramos_compartidos(self.preguntas) if len({p.tipo for p in self.preguntas[a:b]}) > 1]
        en_mixto = {i for a, b in mixtos for i in range(a, b)}
        orden = list(self.datos.orden_partes)

        def por_tipo(indices) -> List[Tuple[str, List[int]]]:
            grupos: Dict[str, List[int]] = {}
            for i in indices:
                grupos.setdefault(self.preguntas[i].tipo or "", []).append(i)
            # sorted es estable: los tipos que no están en el orden pedido van detrás, como aparecen en el examen
            return sorted(grupos.items(), key=lambda g: orden.index(g[0]) if g[0] in orden else len(orden))

        salida: List[Tuple[str, List[int]]] = []
        pendientes = list(mixtos)
        for tipo, indices in por_tipo(i for i in range(len(pares)) if i not in en_mixto):
            while pendientes and pendientes[0][0] < indices[0]:
                salida += por_tipo(range(*pendientes.pop(0)))
            salida.append((tipo, indices))
        for tramo in pendientes:
            salida += por_tipo(range(*tramo))
        return [(tipo, [pares[i] for i in indices]) for tipo, indices in salida]

    def _texto_propio(self, tipo: Optional[str], cual: str) -> str:
        """El nombre o la indicación que el docente escribió para esa parte ("" = lo automático)."""
        propios = self.datos.textos_partes.get(tipo or "") or {}
        limite = LIMITE_NOMBRE_PARTE if cual == "nombre" else LIMITE_INDICACION_PARTE
        return _campo(propios.get(cual, ""), limite)

    def partes_automaticas(self) -> List[Dict[str, str]]:
        """Lo que diría cada parte si el docente no escribiera nada (para sugerírselo en la pantalla)."""
        folleto, self.folleto = self.folleto, self.datos.contenido == "folleto_hoja_clave"
        # Un tipo puede tener más de una parte (la de un enunciado compartido y la general): se sugiere una vez.
        por_tipo: Dict[str, List[Tuple[Pregunta, float]]] = {}
        for t, g in self.partes():
            if t is not None:
                por_tipo.setdefault(t, []).extend(g)
        out = [{"tipo": t, "nombre": NOMBRE_PARTE.get(t, "PREGUNTAS"), "indicacion": self._indicacion(t, g)}
               for t, g in por_tipo.items()]
        self.folleto = folleto
        return out

    def _indicacion(self, tipo: Optional[str], grupo: List[Tuple[Pregunta, float]]) -> str:
        """Lo que el estudiante debe hacer en una parte, según el tipo (y, en opción múltiple y «Completar»,
        según lo que traigan sus preguntas, que es lo que el papel le muestra). En el folleto remite a la hoja de respuestas."""
        if self.folleto:
            return self._indicacion_folleto(tipo, grupo)
        if tipo == "multichoice":
            varias = [len(q.resolver_correctas()[0]) > 1 for q, _ in grupo if isinstance(q, PreguntaMultichoice)]
            if all(varias):
                return "MARQUE CON UNA X EL CUADRO DE TODAS LAS OPCIONES QUE USTED CONSIDERE CORRECTAS."
            if not any(varias):
                return "MARQUE CON UNA X EL CÍRCULO DE LA OPCIÓN QUE USTED CONSIDERE COMO RESPUESTA CORRECTA."
            return ("MARQUE CON UNA X EL CÍRCULO (UNA SOLA RESPUESTA) O EL CUADRO (TODAS LAS CORRECTAS) "
                    "DE LAS OPCIONES QUE USTED CONSIDERE CORRECTAS.")
        if tipo == "truefalse":
            return "MARQUE CON UNA X EL CÍRCULO DE «VERDADERO» O «FALSO», SEGÚN CORRESPONDA."
        if tipo == "matching":
            return "ESCRIBA EN CADA ESPACIO LA LETRA DE LA COLUMNA B QUE CORRESPONDA A CADA ELEMENTO DE LA COLUMNA A."
        if tipo == "cloze":
            solo_opciones = all(len(h.opciones) >= 2 for q, _ in grupo if isinstance(q, PreguntaCloze) for h in q.huecos())
            return ("ESCRIBA EN CADA ESPACIO LA LETRA DE LA OPCIÓN QUE COMPLETA CORRECTAMENTE EL ENUNCIADO." if solo_opciones else
                    "ESCRIBA EN CADA ESPACIO CON OPCIONES LA LETRA DE LA OPCIÓN QUE COMPLETA CORRECTAMENTE EL ENUNCIADO; "
                    "EN LOS DEMÁS, ESCRIBA LA RESPUESTA.")
        if tipo == "ordering":
            return "ESCRIBA EN CADA LUGAR LA LETRA DEL ELEMENTO QUE CORRESPONDE."
        muestre = " MUESTRE SU PROCEDIMIENTO EN EL RECUADRO." if self._con_procedimiento(tipo) else ""
        if tipo == "shortanswer":
            return "ESCRIBA EN LA LÍNEA LA RESPUESTA CORTA A CADA PREGUNTA." + muestre
        if tipo == "numerical":
            return "ESCRIBA EN LA LÍNEA EL VALOR NUMÉRICO QUE RESPONDE CADA PREGUNTA." + muestre
        if tipo == "essay":
            return "DESARROLLE SU RESPUESTA EN EL ESPACIO PROVISTO."
        return ""

    def _indicacion_folleto(self, tipo: Optional[str], grupo: List[Tuple[Pregunta, float]]) -> str:
        hoja = "EN LA HOJA DE RESPUESTAS"
        if tipo == "multichoice":
            varias = [len(q.resolver_correctas()[0]) > 1 for q, _ in grupo if isinstance(q, PreguntaMultichoice)]
            if all(varias):
                return f"SELECCIONE TODAS LAS OPCIONES QUE USTED CONSIDERE CORRECTAS Y MARQUE SUS LETRAS {hoja}."
            if not any(varias):
                return f"SELECCIONE LA OPCIÓN QUE USTED CONSIDERE COMO RESPUESTA CORRECTA Y MARQUE SU LETRA {hoja}."
            return f"SELECCIONE UNA O VARIAS OPCIONES, SEGÚN INDIQUE CADA PREGUNTA, Y MARQUE SUS LETRAS {hoja}."
        if tipo == "truefalse":
            return f"MARQUE {hoja} «V» SI LA AFIRMACIÓN ES VERDADERA O «F» SI ES FALSA."
        if tipo == "matching":
            return f"ESCRIBA {hoja} LA LETRA DE LA COLUMNA B QUE CORRESPONDA A CADA ELEMENTO DE LA COLUMNA A."
        if tipo == "cloze":
            solo_opciones = all(len(h.opciones) >= 2 for q, _ in grupo if isinstance(q, PreguntaCloze) for h in q.huecos())
            return (f"ESCRIBA {hoja} LA LETRA DE LA OPCIÓN QUE COMPLETA CORRECTAMENTE CADA ESPACIO." if solo_opciones else
                    f"ESCRIBA {hoja} LA LETRA DE LA OPCIÓN QUE COMPLETA CADA ESPACIO CON OPCIONES; EN LOS DEMÁS, ESCRIBA LA RESPUESTA.")
        if tipo == "ordering":
            return f"ORDENE LOS ELEMENTOS Y ESCRIBA {hoja} LA LETRA DEL QUE VA EN CADA LUGAR."
        muestre = " MUESTRE ALLÍ SU PROCEDIMIENTO." if self._con_procedimiento(tipo) else ""
        if tipo == "shortanswer":
            return f"ESCRIBA {hoja} LA RESPUESTA CORTA A CADA PREGUNTA." + muestre
        if tipo == "numerical":
            return f"ESCRIBA {hoja} EL VALOR NUMÉRICO QUE RESPONDE CADA PREGUNTA." + muestre
        if tipo == "essay":
            return "DESARROLLE SU RESPUESTA EN EL ESPACIO DE LA HOJA DE RESPUESTAS."
        return ""

    def _indicacion_hoja(self, tipo: Optional[str], grupo: List[Tuple[Pregunta, float]]) -> str:
        # Con la hoja que corrige el celular, lo que va en burbujas lo dice así, sea cual sea el estilo elegido.
        burbujas = self._corr_ids is not None and bool(grupo) and all(id(q) in self._corr_ids for q, _ in grupo)
        estilo = "burbujas" if burbujas else self.hoja_estilo
        if estilo == "rayas" and tipo in ("multichoice", "truefalse"):
            return ("ESCRIBA EN CADA RAYA LA LETRA DE LA OPCIÓN ESCOGIDA (SI SON VARIAS, TODAS LAS LETRAS)." if tipo == "multichoice"
                    else "ESCRIBA EN CADA RAYA «V» (VERDADERO) O «F» (FALSO).")
        if estilo == "casillas" and tipo in ("multichoice", "truefalse"):
            return "MARQUE CON UNA X LA CASILLA DE LA OPCIÓN ESCOGIDA."
        if tipo == "multichoice":
            varias = [len(q.resolver_correctas()[0]) > 1 for q, _ in grupo if isinstance(q, PreguntaMultichoice)]
            if self.datos.indicacion_de_una:
                varias = [False]
            if all(varias):
                return "RELLENE POR COMPLETO EL CUADRO DE CADA OPCIÓN CORRECTA."
            if not any(varias):
                return "RELLENE POR COMPLETO EL CÍRCULO DE LA OPCIÓN ESCOGIDA."
            return "RELLENE POR COMPLETO EL CÍRCULO (UNA RESPUESTA) O LOS CUADROS (VARIAS) DE LAS OPCIONES ESCOGIDAS."
        if tipo == "truefalse":
            return "RELLENE POR COMPLETO EL CÍRCULO DE «V» (VERDADERO) O «F» (FALSO)."
        if tipo == "matching":
            return ("RELLENE POR COMPLETO LA BURBUJA DE LA LETRA DE LA COLUMNA B EN CADA ÍTEM." if burbujas
                    else "ESCRIBA EN CADA RAYA LA LETRA DE LA COLUMNA B.")
        if tipo == "cloze":
            return ("RELLENE POR COMPLETO LA BURBUJA DE LA OPCIÓN ESCOGIDA EN CADA ESPACIO." if burbujas
                    else "ESCRIBA EN CADA RAYA LA LETRA DE LA OPCIÓN ESCOGIDA (O LA RESPUESTA, EN LOS ESPACIOS SIN OPCIONES).")
        if tipo == "ordering":
            return ("RELLENE POR COMPLETO, EN CADA LUGAR (EL «.1» ES EL PRIMERO), LA BURBUJA DE LA LETRA DEL ELEMENTO QUE VA AHÍ." if burbujas
                    else "ESCRIBA EN CADA RAYA LA LETRA DEL ELEMENTO QUE VA EN ESE LUGAR.")
        muestre = " MUESTRE SU PROCEDIMIENTO EN EL RECUADRO." if self._con_procedimiento(tipo) else ""
        if tipo == "shortanswer":
            return "ESCRIBA LA RESPUESTA EN LA RAYA." + muestre
        if tipo == "numerical":
            return "ESCRIBA EL VALOR NUMÉRICO EN LA RAYA." + muestre
        if tipo == "essay":
            return "DESARROLLE SU RESPUESTA DENTRO DEL RECUADRO."
        return ""

    def _titulo_parte(self, i: int, tipo: Optional[str], grupo, con_indicacion: bool, hoja: bool = False) -> list:
        """El título de una parte como bloques: el párrafo y, según el estilo de diseño, su filete o su indicación aparte."""
        valor = _pts(sum(pts for _, pts in grupo)).upper()
        nombre = self._texto_propio(tipo, "nombre") or NOMBRE_PARTE.get(tipo or "", "PREGUNTAS")
        # La indicación del docente va en el examen o el folleto; la hoja de respuestas explica cómo rellenarla.
        if not con_indicacion:
            ind = ""
        elif hoja:
            ind = self._indicacion_hoja(tipo, grupo)
        else:
            ind = self._texto_propio(tipo, "indicacion") or self._indicacion(tipo, grupo)
        if self.diseno == "compacto":
            # el nombre y el valor en una línea; la indicación debajo, más pequeña
            salida = [self._p(self.txt.marcado(f"{romano(i + 1)} PARTE: {nombre} — VALOR: {valor}"), "parte")]
            if ind:
                salida.append(self._p(self.txt.marcado(ind), "parte_indicacion"))
            return salida
        texto = f"{romano(i + 1)} PARTE: {nombre}" + (f": {ind}" if ind else "") + f" VALOR: {valor}"
        salida = [self._p(self.txt.marcado(texto), "parte")]
        if self.diseno == "institucional":
            salida.append(Filete(0.8, "#000000", 1, 3))
        return salida

    # ---- portada ----
    def _ancho_negrita(self, texto: str, tam: float) -> float:
        return pdfmetrics.stringWidth(texto, self.fe + "-B", tam)

    def _una_linea(self, texto: str, ancho: float, tam: float, alinear: int = 0) -> Parrafo:
        """Un párrafo en negrita de tamaño `tam` que cabe SIEMPRE en una línea de `ancho`: lo que sobre se
        corta con «…» (el texto nunca pasa a otra línea)."""
        plano = self.txt.plano(texto).replace("\n", " ")
        ancho -= 1.5
        if self._ancho_negrita(plano, tam) > ancho:
            while plano and self._ancho_negrita(plano + "…", tam) > ancho:
                plano = plano[:-1]
            plano = plano.rstrip() + "…"
        estilo = replace(self.est["rotulo"], tam=tam, leading=tam + 3, alinear=alinear)
        marcado = plano.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        if self.txt.cobertura:
            marcado = re.sub(r"[^\x00-\x7f]+", lambda m: self.txt._respaldo(m.group(0)), marcado)
        return Parrafo(estilo, marcado)

    def _centro_cabecera(self, lineas: List[str], ancho: float) -> List[Parrafo]:
        """Las líneas centradas del encabezado. Con nombres muy largos y letra grande podían medir más que la página
        (y, junto a los logos, en una tabla que no se parte, el PDF fallaba): entonces la letra se achica."""
        base = self.est["cabecera"]
        tope = (self.geo.papel[1] - self.geo.m_sup - self.geo.m_inf) * ALTO_MAXIMO_TITULOS

        def alto(tam: float) -> float:
            total = 0
            for linea in lineas:
                usado, filas = 0.0, 1
                for palabra in self.txt.plano(linea).split():
                    w = self._ancho_negrita(palabra, tam)
                    hueco = self._ancho_negrita(" ", tam) if usado else 0.0
                    if usado and usado + hueco + w > ancho:
                        filas, usado, hueco = filas + 1, 0.0, 0.0
                    if w > ancho:                        # una palabra sin espacios se parte en varias filas
                        partes = int(w // ancho)
                        filas, w = filas + partes, w - partes * ancho
                    usado += hueco + w
                total += filas * base.leading * tam / base.tam
            return total

        tam = base.tam
        while tam > TAM_MIN and alto(tam) > tope:
            tam = max(TAM_MIN, tam - 0.5)
        estilo = base if tam == base.tam else replace(base, tam=tam, leading=base.leading * tam / base.tam)
        return [Parrafo(estilo, self.txt.marcado(x)) for x in lineas]

    def _logo(self, b64: str, lado: str) -> Optional[Imagen]:
        if not (b64 or "").strip():
            return None
        lado_max = (1.8 if self.datos.plegado else 2.5) * cm
        f = imagen_desde_b64(b64, "image/png", lado_max, lado_max, ampliar=True)
        if f is None:
            self.logos_fallidos.append(lado)
        return f

    def cabecera(self, total: float, clave: bool = False, modo: str = "examen", linea: bool = False) -> list:
        """Encabezado de la primera hoja: logos y título centrado, cuadro del estudiante, docente y
        calificación, indicaciones. En la clave el cuadro dice «CLAVE» y no lleva calificación ni indicaciones."""
        d = self.datos
        folleto, hoja = modo == "folleto", modo == "hoja"
        estudiante = d.campos_estudiante and not folleto       # el folleto no se escribe: sin cuadro de estudiante
        lineas = [_campo(x, LIMITE_CAMPO).upper() for x in (d.institucion, d.facultad, d.departamento, d.materia, d.actividad)]
        lineas = [x for x in lineas if x] or [self.titulo.upper()]
        if self.version:
            lineas.append(f"VERSIÓN {self.version}")
        izq, der = self._logo(d.logo_izquierdo, "izquierdo"), self._logo(d.logo_derecho, "derecho")
        lado = (2.0 if d.plegado else 2.7) * cm
        con_logos = izq is not None or der is not None
        centro = self._centro_cabecera(lineas, self.ancho - (2 * lado + 8 if con_logos else 0))
        items: list = []
        if not con_logos:
            items += centro
        else:
            if izq is not None:
                izq.alinear = "LEFT"
            if der is not None:
                der.alinear = "RIGHT"
            items.append(LogosCabecera(izq, centro, der, lado))
        if self.diseno == "institucional":
            items.append(Filete(1.6, "#000000", 4, 0))
        items.append(Espacio(8))

        docente = _campo(d.docente, LIMITE_CAMPO)
        rotulo = ROTULOS.get(d.rotulo_docente, ROTULOS["facilitador"])
        if estudiante and linea:
            grupo = " ".join(self.txt.plano(self.txt.marcado(_campo(d.grupo, LIMITE_CAMPO))).split())
            items += [LineaEstudiante(grupo, self.H * 10.5 / 11), Espacio(8)]
        elif estudiante:
            w = self.ancho
            # Las etiquetas miden lo que miden (con márgenes anchos no pueden partirse): el resto se reparte entre los espacios.
            e1 = max(self._ancho_negrita(x, self.H * 10.5 / 11) for x in ("NOMBRE:", "GRUPO:")) + 14
            e2 = max(self._ancho_negrita(x, self.H * 10.5 / 11) for x in ("CÉDULA:", "FECHA:")) + 14
            etiqueta = lambda s: self._p(s, "rotulo")
            valor = lambda s, estilo="valor": self._p(self.txt.marcado(s), estilo)
            nombre = self._p("<i>CLAVE</i>", "rotulo") if clave else ""
            filas = [[etiqueta("NOMBRE:"), nombre, etiqueta("CÉDULA:"), ""],
                     [etiqueta("GRUPO:"), valor(_campo(d.grupo, LIMITE_CAMPO)), etiqueta("FECHA:"), valor(_campo(d.fecha, LIMITE_CAMPO))]]
            items += [CuadroEstudiante(filas, [e1, (w - e1 - e2) * 0.56, e2, (w - e1 - e2) * 0.44], max(0.95 * cm, self.H * 2.1)), Espacio(12)]
        # «FACILITADOR: …» y «CALIFICACIÓN: ___/N»: SIEMPRE en una sola línea. La calificación tiene su
        # ancho; el nombre usa el resto y, si es muy largo, se achica la letra (y al final, «…»).
        cuadro = self._cuadro_de_puntos(total) if d.cuadro_puntos and not folleto and not clave else []
        if estudiante and not clave and not cuadro:
            nota = f"CALIFICACIÓN: ________/{_pts(total).rsplit(' ', 1)[0]}"
        elif not estudiante:
            extra = [f"{rot}: {_campo(v, LIMITE_CAMPO)}" for rot, v in (("Grupo", d.grupo), ("Fecha", d.fecha)) if _campo(v, LIMITE_CAMPO)]
            nota = None
        else:
            nota = None
        if estudiante:
            izquierda = f"{rotulo}: {docente}" if docente else ""
        else:
            izquierda = "   ·   ".join(([f"{rotulo}: {docente}"] if docente else []) + extra)
        if izquierda or nota:
            # El nombre y la calificación comparten tamaño de letra: si no caben a 10,5 pt se achican los dos
            # por igual (hasta 7 pt) y, si aun así sobra, se corta el nombre con «…».
            hueco = 12 if nota else 0
            plano_i, plano_n = self.txt.plano(izquierda), self.txt.plano(nota or "")
            tam = self.H * 10.5 / 11
            suma = self._ancho_negrita(plano_i, tam) + self._ancho_negrita(plano_n, tam)
            if suma + hueco > self.ancho - 6:
                tam = max(TAM_MIN, tam * (self.ancho - 6 - hueco) / suma)
            ancho_nota = (self._ancho_negrita(plano_n, tam) + 2) if nota else 0
            ancho_izq = self.ancho - ancho_nota - hueco
            items += [FilaDocente(self._una_linea(izquierda, ancho_izq, tam) if izquierda else None,
                                  self._una_linea(nota, ancho_nota, tam, alinear=2) if nota else None,
                                  ancho_izq + hueco if nota else ancho_izq, ancho_nota, hueco), Espacio(10)]
        if cuadro:
            items += cuadro + [Espacio(10)]

        if folleto:
            items += [self._p("NO ESCRIBA EN ESTA HOJA DE PREGUNTAS: SUS RESPUESTAS VAN EN LA HOJA DE RESPUESTAS.", "aviso_folleto"), Espacio(8)]
        instr = _campo_largo(d.instrucciones, LIMITE_INSTRUCCIONES)
        if instr and not clave and not hoja:
            items.append(self._p("INDICACIONES GENERALES:", "rotulo"))
            items.append(Espacio(4))
            for linea in instr.split("\n"):
                linea = re.sub(r"^\s*[-•*·]\s*", "", linea).strip()
                if linea:
                    items.append(Parrafo(self.est["indicacion"], self.txt.marcado(linea), vineta="•"))
            items.append(Espacio(6))
        return items

    def _cuadro_de_puntos(self, total: float) -> list:
        """«PARTE | I | II | TOTAL», el valor de cada una y un renglón en blanco. Sin partes no hay cuadro. Si las
        partes no caben a lo ancho (un examen con muchos enunciados compartidos), sigue en otro cuadro debajo."""
        partes = [grupo for tipo, grupo in self.partes() if tipo is not None]
        if not partes:
            return []
        numero = lambda x: _pts(x).rsplit(" ", 1)[0]
        rotulos = ["PARTE", "VALOR", "OBTENIDO"]
        ancho_rotulo = max(self._ancho_negrita(x, self.est["etiqueta"].tam) for x in rotulos) + 14
        columnas = len(partes) + 1
        titulos = [romano(i + 1) for i in range(len(partes))] + ["TOTAL"]
        valores = [numero(sum(pts for _, pts in grupo)) for grupo in partes] + [numero(total)]
        centrado = replace(self.est["etiqueta"], alinear=1)
        normal = replace(self.est["valor"], alinear=1)
        necesario = 12 + max([self._ancho_negrita(x, centrado.tam) for x in titulos]
                             + [self._ancho_texto(x, "e", normal.tam, negrita=False) for x in valores])
        por_fila = max(1, min(columnas, int((self.ancho - ancho_rotulo) // necesario)))
        ancho = (self.ancho - ancho_rotulo) / por_fila        # a todo el ancho, como el cuadro del estudiante
        alto = max(0.55 * cm, self.H * 1.55)
        salida: list = []
        for desde in range(0, columnas, por_fila):
            t, v = titulos[desde:desde + por_fila], valores[desde:desde + por_fila]
            filas = [[self._p(rotulos[0], "etiqueta")] + [Parrafo(centrado, x) for x in t],
                     [self._p(rotulos[1], "etiqueta")] + [Parrafo(normal, x) for x in v],
                     [self._p(rotulos[2], "etiqueta")] + [""] * len(t)]
            if salida:
                salida.append(Espacio(6))
            salida.append(TablaPuntos(filas, [ancho_rotulo] + [ancho] * len(t), [alto, alto, alto * 1.45]))
        return salida

    # ---- «Antes de empezar» y el pie ----
    def _antes_de_empezar(self, total: float, folleto: bool) -> list:
        """Un recuadro con el tiempo, lo que se permite y casillas para que el estudiante revise su hoja."""
        d = self.datos
        if not d.antes_de_empezar:
            return []
        sep = "\u00a0\u00a0·\u00a0\u00a0"
        tiempo = _campo(d.antes_tiempo, LIMITE_TIEMPO)
        datos = ([f"<b>Tiempo:</b>\u00a0{self.txt.marcado(tiempo)}"] if tiempo else []) + [
            f"<b>Preguntas:</b>\u00a0{len(self.preguntas)}", f"<b>Valor total:</b>\u00a0{self.txt.marcado(_pts(total))}"]
        hijos: list = [self._p("ANTES DE EMPEZAR", "rotulo"), Espacio(3), self._p(sep.join(datos), "celda")]
        mat = d.antes_materiales if isinstance(d.antes_materiales, dict) else {}
        for valor, rotulo in (("si", "Se permite"), ("no", "No se permite")):
            cuales = [nombre for clave, nombre in MATERIALES.items() if mat.get(clave) == valor]
            if cuales:
                hijos.append(self._p(f"<b>{rotulo}:</b>\u00a0{self.txt.marcado(', '.join(cuales))}", "celda"))
        extras = d.antes_extra if isinstance(d.antes_extra, (list, tuple)) else []
        for linea in [e for e in (_campo(x, LIMITE_EXTRA) for x in extras) if e][:MAX_EXTRA]:
            hijos.append(self._p(f"•\u00a0{self.txt.marcado(linea)}", "celda"))
        if not folleto:
            hijos.append(Espacio(3))
            hijos.append(Opcion("cuadrada", self.txt.marcado(f"Verifiqué que mi hoja tiene {len(self.preguntas)} pregunta{'s' if len(self.preguntas) != 1 else ''}.")))
            if d.campos_estudiante:
                hijos.append(Opcion("cuadrada", self.txt.marcado("Escribí mi nombre y mi cédula.")))
        return [Marco(hijos), Espacio(8)]

    def pie_posicion(self) -> str:
        return self.datos.pie_posicion if self.datos.pie_posicion in POSICIONES_PIE else "derecha"

    def pie(self, con_fecha: bool = False) -> str:
        """El texto del pie: los datos del examen puestos en sus lugares, sin controles y recortado a lo que cabe
        (el mismo texto para el PDF y el Word)."""
        d = self.datos
        crudo = _campo(d.pie_texto, LIMITE_PIE)
        fecha = ""
        if con_fecha and d.fecha.strip() and "{fecha}" not in crudo:     # el encabezado no la lleva: va al final del pie
            fecha = "Fecha: " + " ".join(self.txt.plano(_campo(d.fecha, LIMITE_CAMPO)).split())
        if not crudo and not fecha:
            return ""
        valores = {"materia": d.materia, "actividad": d.actividad, "docente": d.docente, "grupo": d.grupo, "fecha": d.fecha,
                   "institucion": d.institucion, "version": f"Versión {self.version}" if self.version else ""}
        texto = re.sub(r"\{(\w+)\}", lambda m: _campo(valores[m.group(1)], LIMITE_CAMPO) if m.group(1) in valores else m.group(0), crudo)
        texto = " ".join(self.txt.plano(texto).split())
        if "·" in texto:                # un dato que quedó vacío no deja un « · » colgando
            texto = " · ".join(p for p in (s.strip() for s in texto.split("·")) if p)
        ancho = self.ancho - (95 if d.pie_numero else 0)       # el número va en el mismo renglón
        medir = lambda t: pdfmetrics.stringWidth(t, familia_para(self.fe, t), 8)
        cola = " · " + fecha if fecha and texto else fecha
        if medir(texto + cola) > ancho:                        # se recorta lo demás: la fecha no se pierde
            while texto and medir(texto + "…" + cola) > ancho:
                texto = texto[:-1]
            texto = texto.rstrip() + "…"
        return texto + cola

    # ---- el documento ----
    def secciones(self) -> List[Seccion]:
        d = self.datos
        total = sum(self.puntos)
        examen, hoja, clave, notas = Seccion("examen"), Seccion("hoja"), Seccion("clave"), Seccion("notas")
        c = d.contenido

        def partes_del_examen(folleto: bool) -> list:
            salida = []
            n = 0
            self.folleto = folleto
            orden_impreso = self.partes()
            # Los enunciados compartidos se miran sobre el orden IMPRESO, de principio a fin: cada uno sale una vez,
            # delante de su primera pregunta, aunque sus preguntas ocupen varias partes.
            todas = [p for _, grupo in orden_impreso for p, _ in grupo]
            parte_de = [i for i, (_, grupo) in enumerate(orden_impreso) for _ in grupo]
            compartidos: Dict[int, Tuple[list, bool]] = {}     # posición → (su bloque, ¿abarca varias partes?)
            omitir: Dict[int, frozenset] = {}
            siguen: set = set()                                # posiciones que continúan un enunciado ya empezado
            vistos: set = set()
            for a_, b_, texto in tramos_compartidos(todas):
                comunes = self._imagenes_comunes(todas[a_:b_])
                compartidos[a_] = (self._bloque_compartido(texto, a_ + 1, b_, todas[a_:b_], comunes),
                                   parte_de[a_] != parte_de[b_ - 1])
                for k in range(a_, b_):
                    omitir[k] = comunes
                siguen.update(range(a_ + 1, b_))
                if (texto, comunes if not texto else None) in vistos:
                    self.compartidos_partidos.append(texto or "de las imágenes")
                vistos.add((texto, comunes if not texto else None))
            for i, (tipo, grupo) in enumerate(orden_impreso):
                mixto = tipo == "multichoice" and len({len(q.resolver_correctas()[0]) > 1 for q, _ in grupo}) > 1
                titulo = self._titulo_parte(i, tipo, grupo, True) if tipo is not None else []
                en_columnas: list = []                 # las preguntas cortas que esperan para ir en dos columnas

                def volcar_columnas(tipo=tipo):
                    nonlocal titulo
                    if not en_columnas:
                        return
                    bloque = Columnas(list(en_columnas), 2, self.ancho_columna, self.hueco_columnas)
                    if titulo and tipo in d.saltos_partes:
                        salida.append(SaltoPagina())
                    salida.append(Grupo(titulo + [bloque]) if titulo else bloque)
                    titulo = []
                    en_columnas.clear()

                for p, pts in grupo:
                    k, n = n, n + 1
                    if self.columnas == 2 and self._es_de_columna(p) and k not in compartidos and k not in siguen:
                        en_columnas.append(self._pregunta_en_columna(n, p, pts, tipo is None or mixto, omitir.get(k, frozenset())))
                        continue
                    volcar_columnas()
                    q = self.pregunta(n, p, pts, ayudas=(tipo is None or mixto), omitir=omitir.get(k, frozenset()))
                    # El título de la parte y el enunciado compartido viajan DENTRO del bloque de su primera
                    # pregunta: nunca quedan solos al final de una hoja. Un enunciado que abarca varias partes va
                    # delante del título de la primera.
                    bloque, varias = compartidos.get(k, ([], False))
                    delante = bloque + titulo if varias else titulo + bloque
                    if titulo and tipo in d.saltos_partes and k not in siguen:
                        salida.append(SaltoPagina())      # dentro de un enunciado no se salta: se separaría de él
                    salida.append(Grupo(delante + q.hijos) if delante else q)
                    titulo = []
                volcar_columnas()
            self.folleto = False
            return salida

        def clave_compacta() -> list:
            salida = list(self.cabecera(total, clave=True))
            salida += [self._p("CLAVE DE RESPUESTAS", "titulo"),
                       self._p(self.txt.marcado("Documento para el docente: no se entrega a los estudiantes. "
                                                "Las opciones se identifican por su letra y su texto porque Moodle las mezcla."), "datos")]
            n = 0
            for i, (tipo, grupo) in enumerate(self.partes()):
                titulo = self._titulo_parte(i, tipo, grupo, False) if tipo is not None else []
                for p, pts in grupo:
                    n += 1
                    e = self.entrada_clave(n, p, pts)
                    salida.append(Grupo(titulo + e.hijos) if titulo else e)
                    titulo = []
            return salida

        # Solo se arma lo que se va a imprimir (así los avisos hablan de lo que sale).
        pedidos = [x for x in DOCUMENTOS_DE[c] if not d.documento or x == d.documento]
        if c in ("examen_y_clave", "solo_examen") and "examen" in pedidos:
            examen.bloques = self.cabecera(total) + self._antes_de_empezar(total, False) + partes_del_examen(False)
        if c in ("examen_y_clave", "solo_clave") and "clave" in pedidos:
            clave.bloques = clave_compacta()
        if c == "folleto_hoja_clave":
            if "examen" in pedidos:
                examen.bloques = self.cabecera(total, modo="folleto") + self._antes_de_empezar(total, True) + partes_del_examen(True)
            quiere_corregible = d.hoja_corregible and ("hoja" in pedidos or "clave" in pedidos)
            if quiere_corregible and d.plegado:
                self.avisos_hoja.append("La hoja para el celular no se imprime en modo folleto (sus marcas tienen un lugar fijo): "
                                        "sale la hoja de respuestas de siempre.")
                quiere_corregible = False
            filas, a_mano = self.filas_corregibles() if quiere_corregible else ([], [])
            if quiere_corregible and not filas:
                self.avisos_hoja.append("Ninguna pregunta se puede calificar con la cámara (solo opción múltiple, verdadero o falso, "
                                        "emparejamiento, «Completar» con opciones y ordenar): la hoja de respuestas sale como siempre.")
            corregible = bool(filas)
            por_pregunta: Optional[Dict[int, List[FilaCorregible]]] = None
            if corregible:
                self.corregible = self._hoja_corregible(filas, a_mano)
                por_pregunta = {}
                for f in filas:
                    por_pregunta.setdefault(f.pregunta, []).append(f)
                if a_mano:
                    self.avisos_hoja.append(f"{len(a_mano)} pregunta{'s' if len(a_mano) != 1 else ''} se contesta{'n' if len(a_mano) != 1 else ''} "
                                            "a mano (respuesta escrita): salen en la misma hoja, con su raya o su recuadro, y el celular no las califica.")
            def hoja_corregida(llena: bool) -> list:
                """La hoja que lee el celular. La clave es la MISMA hoja rellena (mismo encabezado y mismos altos): así
                lleva las marcas y la tira, cada burbuja cae en el mismo sitio y se puede escanear para comprobarla."""
                instruccion = ("Rellene por completo la burbuja de su respuesta (○ una sola respuesta, □ puede haber varias) y no escriba en la hoja de "
                               "preguntas. No doble ni manche las marcas negras de las orillas.")
                texto = self._p(instruccion, "datos")
                if llena:
                    texto = replace(self._p(self.txt.marcado("Documento para el docente: no se entrega a los estudiantes."), "datos"), alto_de=instruccion)
                encima = [self._p("CLAVE DE RESPUESTAS" if llena else "HOJA DE RESPUESTAS", "titulo"), texto]
                if d.cedula_burbujas:
                    izq = lambda estilo: replace(self.est[estilo], alinear=0)
                    n_cifras = d.cifras_numero
                    lado = [Espacio(20), self._p("Escriba y rellene su número" if n_cifras else "Escriba y rellene su cédula", "rotulo"), Espacio(4)]
                    ayuda = lambda t: Parrafo(replace(izq("datos"), despues=4), t)
                    encima += [Espacio(2), RejillaCedula(lado + [ayuda(t) for t in (AYUDA_NUMERO if n_cifras else AYUDA_CEDULA)],
                                                         [] if n_cifras else [ayuda(AYUDA_CEDULA_LETRA)], n_cifras), Espacio(4)]
                # Con la cédula abajo, arriba bastan el nombre y el grupo.
                return self.cabecera(total, modo="hoja", linea=d.cedula_burbujas) + encima + self.hoja_respuestas(llena, por_pregunta)

            # Con la cédula abajo la fecha pasa al pie (en la hoja y en su clave).
            pie_hoja = self.pie(con_fecha=True) if corregible and d.cedula_burbujas and d.campos_estudiante else None
            if "hoja" in pedidos:
                if corregible:
                    hoja.omr, hoja.pie, hoja.bloques = True, pie_hoja, hoja_corregida(False)
                else:
                    hoja.bloques = (self.cabecera(total, modo="hoja")
                                    + [self._p("HOJA DE RESPUESTAS", "titulo"),
                                       self._p("Escriba aquí sus respuestas; no escriba en la hoja de preguntas.", "datos")]
                                    + self.hoja_respuestas(False))
            if "clave" in pedidos:
                if corregible:
                    self._aparte = []
                    clave.omr, clave.pie, clave.bloques = True, pie_hoja, hoja_corregida(True)
                    # Lo que no cabe en la hoja (respuestas largas, comentarios) va después, en páginas sin marcas.
                    escritas = [self._p(f"<b>{n}.</b> {self.txt.marcado(t)}", "pequeno") for n, t in self._aparte]
                    if escritas:
                        escritas = [self._p("RESPUESTAS QUE SE CALIFICAN A MANO", "rotulo"), Espacio(2)] + escritas
                    notas.bloques = escritas + self._comentarios_de_clave()
                else:
                    clave.bloques = (self.cabecera(total, clave=True, modo="hoja")
                                     + [self._p("CLAVE DE RESPUESTAS", "titulo"),
                                        self._p(self.txt.marcado("Es la hoja de respuestas llena. Documento para el docente: no se entrega a los estudiantes."), "datos")]
                                     + self.hoja_respuestas(True) + self._comentarios_de_clave())
        salida = []
        for x in pedidos:
            salida.append({"examen": examen, "hoja": hoja, "clave": clave}[x])
        if notas.bloques:
            salida.append(notas)
        return salida

    def avisos(self) -> List[str]:
        avisos: List[str] = []
        if self.txt.formulas_crudas:
            n = self.txt.formulas_crudas
            avisos.append(f"{n} fórmula{'s' if n != 1 else ''} qued{'aron' if n != 1 else 'ó'} en LaTeX, entre \\( y \\).")
        if self.txt.sin_glifo:
            n = self.txt.sin_glifo
            avisos.append(f"{n} carácter{'es' if n != 1 else ''} que la fuente no tiene (p. ej. emojis) sale{'n' if n != 1 else ''} "
                          "como «?».")
        avisos += self.avisos_hoja
        for texto in dict.fromkeys(self.compartidos_partidos):
            inicio = " ".join(texto.split())
            inicio = inicio if len(inicio) <= 50 else inicio[:49].rstrip() + "…"
            avisos.append(f"El enunciado compartido «{inicio}» sale más de una vez: pon sus preguntas juntas en el editor.")
        if self.logos_fallidos:
            avisos.append("No se pudo usar el logo " + " ni el ".join(sorted(set(self.logos_fallidos))) + ": se omitió.")
        if self.imagenes_fallidas:
            avisos.append("No se pudo incluir la imagen de la pregunta " + ", ".join(str(n) for n in sorted(set(self.imagenes_fallidas))) + ".")
        return avisos


def construir_plan(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                   total_points: float, datos: DatosExamen) -> Plan:
    """El plan del examen (y su clave). `questions` y `answer_key` son los mismos que recibe
    xml_builder.build_xml: aquí no se valida (lo hace la ruta, igual que para el XML)."""
    if datos.fuente_titulos not in FUENTES or datos.fuente_preguntas not in FUENTES:
        raise ValueError("tipo de letra no válido")
    registrar_fuentes(datos.fuente_titulos, datos.fuente_preguntas, *(["codigo"] if "codigo" in FUENTES else []))
    if datos.contenido not in CONTENIDOS:
        raise ValueError("contenido no válido")
    if datos.documento and datos.documento not in DOCUMENTOS_DE[datos.contenido]:
        raise ValueError("documento no válido para ese contenido")
    preguntas = [p for p in preguntas_desde_dicts(questions, answer_key) if not p.tiene_error]
    if not preguntas:
        raise ValueError("No hay preguntas que exportar.")
    notas = compute_grades(questions, total_points)
    puntos = [p.puntos_validos if p.puntos_validos is not None else notas.get(p.tipo, 1.0) for p in preguntas]
    if datos.puntos_enteros:
        revisar_puntos_enteros(preguntas, puntos)

    a = _Armador(preguntas, puntos, datos)
    secciones = a.secciones()
    meta = {"titulo": a.txt.plano(a.titulo), "autor": a.txt.plano(_campo(datos.docente, 80)),
            "materia": a.txt.plano(_campo(datos.materia, 80))}
    return Plan(datos=datos, geo=a.geo, estilos=a.est, fuente_e=a.fe, fuente_p=a.fp,
                clave_fuente_e=datos.fuente_titulos, clave_fuente_p=datos.fuente_preguntas,
                tam_titulos=a.H, tam_preguntas=a.Q, titulo=a.titulo, meta=meta, secciones=secciones,
                preguntas=len(preguntas), avisos=a.avisos(), corregible=a.corregible,
                partes_automaticas=a.partes_automaticas() if datos.partes else [],
                pie_texto=a.pie(), pie_numero=bool(datos.pie_numero), pie_posicion=a.pie_posicion(), sep_opcion=a.sep_opcion)
