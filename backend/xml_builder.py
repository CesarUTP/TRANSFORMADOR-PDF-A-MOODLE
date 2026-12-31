"""
xml_builder.py — Converts parsed question data into Moodle XML.

Generates XML that conforms to the Moodle XML Question Format spec:
  - UTF-8 encoding
  - CDATA sections for HTML content
  - Correct tag structure per question type (multichoice, truefalse, matching, cloze)
"""

import html
import logging
import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from config import (
    TYPE_WEIGHTS,
    MULTICHOICE_PENALTY,
    FEEDBACK_CORRECT,
    FEEDBACK_INCORRECT,
    DEFAULT_MATCHING_STEM,
)
from medidas_imagen import atributos
from models import QuestionStats
from texto_rico import a_html, apartar, rico_de
from answer_matching import OPCION_POSICIONAL, RespuestaNoResuelta, find_cloze_brackets, miles_ambiguo, sin_separador_de_miles
from modelo import (
    Clave, Hueco, HuecoClave, Pregunta, PreguntaCloze, PreguntaEssay, PreguntaMatching, PreguntaMultichoice,
    PreguntaNumerical, PreguntaOrdering, PreguntaShortanswer, PreguntaTruefalse, huecos_de_cloze,
    imagenes_compartidas, preguntas_desde_dicts, texto_compartido, va_antes,
)

logger = logging.getLogger(__name__)


def compute_grades(
    questions: List[dict],
    total_points: float,
) -> Dict[str, float]:
    """
    Calculate the grade (defaultgrade) per question type so that
    all questions together sum exactly to `total_points`.

    Formula:
        unit = total_points / Σ(weight_i × count_i)
        grade_type = weight_type × unit
    """
    counts: Dict[str, int] = {t: 0 for t in TYPE_WEIGHTS}
    for q in questions:
        t = q["type"]
        if t in counts:
            counts[t] += 1

    total_weight = sum(TYPE_WEIGHTS[t] * counts[t] for t in TYPE_WEIGHTS)
    if total_weight == 0:
        return {t: 1.0 for t in TYPE_WEIGHTS}

    unit = total_points / total_weight
    return {t: round(TYPE_WEIGHTS[t] * unit, 7) for t in TYPE_WEIGHTS}


# XML 1.0 no admite estos caracteres de control (ni siquiera escapados): un
# \x0c (salto de página, o un \f de un \frac mal escapado que llegó del
# editor) o un \x0b (salto de línea "manual" de Word pegado a mano) rompía
# TODA la exportación con "CData section not finished" — un examen entero
# se perdía por un carácter en una sola pregunta.
# Tampoco admite «medio carácter» (un sustituto suelto, p. ej. un emoji partido al copiar): impedía generar el XML.
_CONTROL_INVALIDO = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_SUSTITUTO = re.compile("[\ud800-\udfff]")


# Escapes de una opción de «Completar» (ver escape_cloze_syntax dentro de _cloze_a_moodle).
_DELIMITADOR_CLOZE = re.compile(r"[\\~#}]")
_ESCAPE_CLOZE = {"\\": "&#92;", "~": "&#126;", "#": "\\#", "}": "\\}"}


def _saltos_de_word(text: str, por: str) -> str:
    """El salto de línea «manual» de Word (\x0b) y el de página (\x0c) separan palabras: borrarlos las pegaba."""
    return text.replace("\x0b", por).replace("\x0c", por)


def _sin_control(text: str) -> str:
    return _CONTROL_INVALIDO.sub("", _saltos_de_word(text, " "))


def quitar_sustitutos(valor):
    """Quita los sustitutos sueltos de los textos de `valor` (listas y diccionarios se limpian en su sitio) y lo
    devuelve. No son caracteres: ni el XML, ni el PDF, ni la base de datos pueden guardarlos."""
    if isinstance(valor, str):
        return _SUSTITUTO.sub("", valor)
    if isinstance(valor, dict):
        for k, v in valor.items():
            valor[k] = quitar_sustitutos(v)
    elif isinstance(valor, list):
        valor[:] = [quitar_sustitutos(v) for v in valor]
    return valor


def _lineas_normales(text: str) -> str:
    """Un solo tipo de salto de línea («\r\n», «\r» y los manuales de Word pasan a «\n»)."""
    return _saltos_de_word(text, "\n").replace("\r\n", "\n").replace("\r", "\n")


def _con_sangria(linea: str) -> str:
    """Los espacios y tabuladores del comienzo como &nbsp; (un tabulador, cuatro): el HTML los juntaría en uno y el
    código perdería la sangría."""
    return re.sub(r"^[ \t]+", lambda m: "&nbsp;" * len(m.group(0).replace("\t", "    ")), linea)


# El comienzo de un espacio de Moodle («{1:SHORTANSWER:…»). Escrito en el texto de «Completar», fuera de los espacios,
# Moodle lo leería como otro espacio.
_SINTAXIS_CLOZE = re.compile(r"\{(?=[0-9]*:[A-Za-z_]+:)")


# La clase del bloque HTML con el enunciado compartido.
CLASE_CONTEXTO = "catedra-enunciado-compartido"


def esc(text: str) -> str:
    """HTML-escape text for safe embedding in XML."""
    return html.escape(_sin_control(str(text)), quote=True)


def cdata(text: str) -> str:
    """Wrap text in a CDATA section (required by Moodle for HTML content)."""
    return f"<![CDATA[{text}]]>"


def cdata_texto_plano(text: str) -> str:
    """Texto PLANO (la respuesta de una respuesta corta) en una sección CDATA, SIN escapes HTML.
    Moodle compara lo que escribe el estudiante con este texto tal cual: «O'Higgins» o «AT&T» con
    escapes (&#x27;, &amp;) quedaban guardados con esas letras y nunca coincidían. Lo único que
    no cabe en un CDATA es «]]>»: se parte en dos secciones."""
    return "<![CDATA[" + _sin_control(str(text)).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def texto_html(text: str) -> str:
    """Enunciado/retroalimentación como HTML: escapa, y convierte los
    saltos de línea del enunciado (código, listas propias) en <br> y los
    espacios de apertura de cada línea en &nbsp; — si no, el HTML los
    colapsa a uno solo y el código pierde la sangría, y antes el enunciado
    entero se veía corrido en un solo renglón (la retroalimentación sí
    convertía el salto de línea, pero el enunciado no)."""
    escapado = esc(_lineas_normales(str(text)))
    return "<br>".join(_con_sangria(ln) for ln in escapado.split("\n"))


def strip_accents(s: str) -> str:
    """Quita tildes y diéresis («pingüino» → «pinguino», «ñ» → «n»): descompone en Unicode y descarta
    las marcas combinadas. Antes solo cubría á é í ó ú ñ y dejaba fuera la «ü»."""
    return unicodedata.normalize("NFC", "".join(
        c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)))


def _pesos_cloze(n_huecos: int, peso_total: Optional[int]) -> List[int]:
    """Pesos enteros (Moodle no admite decimales) de los `n_huecos` huecos de
    una pregunta de completar para que sumen `peso_total` (mínimo 1 por
    hueco). Sin peso_total, todos pesan 1."""
    if not peso_total:
        return [1] * n_huecos
    total = max(n_huecos, int(peso_total))
    base, resto = divmod(total, n_huecos)
    return [base + (1 if i < resto else 0) for i in range(n_huecos)]


def _nota_de(p: Pregunta, grades: Dict[str, float]) -> float:
    """<defaultgrade> de una pregunta: su puntaje propio del editor o, si no
    llegó, el reparto por peso de tipo."""
    puntos = p.puntos_validos
    return puntos if puntos is not None else grades.get(p.tipo, 1.0)


def _plan_puntos(preguntas: List[Pregunta], grades: Dict[str, float]) -> List[float]:
    """<defaultgrade> de cada pregunta: EXACTAMENTE los puntos del editor.

    Antes (hasta la 2.8) se multiplicaban todos los puntos por un factor para
    que los huecos de «Completar» (pesos enteros en Moodle) salieran exactos:
    un examen de 100 puntos con un «Completar» decimal llegaba a Moodle con 700.
    Ahora el editor reparte puntos ENTEROS a «Completar» (mínimo uno por hueco),
    y si aun así llega una con decimales o con menos puntos que huecos, el XML
    no toca nada: se avisa (_avisar_puntos_cloze) de lo que Moodle le dará."""
    return [round(float(_nota_de(p, grades)), 7) for p in preguntas]


def _html_fuera_de_huecos(texto: str, inicio_de_linea: bool) -> str:
    """Trozo de enunciado de un Cloze (fuera de los huecos) como HTML: escapa
    (sin tocar las comillas, como antes), convierte los saltos de línea en <br>
    y los espacios de apertura de cada línea en &nbsp; (misma idea que
    texto_html: si no, el HTML colapsa la sangría del código y el enunciado se
    ve en un solo renglón). `inicio_de_linea`: el trozo empieza al comienzo de
    una línea (no justo después de un hueco)."""
    escapado = _SINTAXIS_CLOZE.sub("&#123;", html.escape(_sin_control(_lineas_normales(texto)), quote=False))
    lineas = [_con_sangria(ln) if (i > 0 or inicio_de_linea) else ln for i, ln in enumerate(escapado.split("\n"))]
    return "<br>".join(lineas)


def convert_cloze_to_moodle(cloze_text: str, q_num: int, answer_key: Dict[int, dict],
                            peso_total: Optional[int] = None, como_html: bool = False) -> str:
    """
    Convert [A: correct_option / option2 / option3] brackets to
    Moodle {1:MULTICHOICE_S:=correct~opt2~opt3} syntax.
    Handles multiple embedded gaps (A, B, C...) dynamically.

    Uses the "_S" (shuffled) variant deliberately: plain MULTICHOICE inside
    a Cloze question ignores the quiz's "shuffle within questions" setting
    and always shows options in the authored order — a well-known Moodle
    behavior (see MDL-10971). MULTICHOICE_S is the variant that actually
    responds to that setting, while still defaulting to unshuffled when the
    teacher leaves shuffling off, so this is a strict improvement with no
    downside for anyone who doesn't want shuffling.

    Si la respuesta de la clave de un hueco no identifica UNA de sus opciones
    (no está, o coincide por igual con varias) lanza RespuestaNoResuelta: no
    se marca la primera opción en su lugar (el validador ya lo rechaza antes;
    esto es la segunda barrera). Con `como_html`, el texto de fuera de los
    huecos sale escapado y con <br>/&nbsp; (lo que va dentro de <questiontext
    format="html">) y los huecos escapados sin tocar sus barras y comillas de escape.
    """

    key_info = answer_key.get(q_num, {})
    clave = Clave.desde_dict(key_info) if isinstance(key_info, dict) else Clave()
    return _cloze_a_moodle(cloze_text, q_num, str(key_info.get("answer", "")), peso_total, como_html,
                           clave.huecos)


def formas_de_escribirla(respuesta: str) -> List[str]:
    """Lo que se acepta en un espacio que se escribe: la respuesta y, si lleva, su forma sin tildes; un decimal, con coma y con
    punto."""
    formas = [respuesta, strip_accents(respuesta)]
    if re.fullmatch(r"[-−]?\d+[.,]\d+", respuesta.strip()):
        formas.append(respuesta.replace(",", "\0").replace(".", ",").replace("\0", "."))
    return list(dict.fromkeys(formas))


def _cloze_a_moodle(cloze_text: str, q_num: int, raw_key_ans: str,
                    peso_total: Optional[int], como_html: bool,
                    estructura: Optional[List[HuecoClave]] = None, rico: Optional[list] = None) -> str:
    """Cuerpo de convert_cloze_to_moodle, con la clave ya como texto.
    `estructura` (clave.huecos): opciones de cada hueco como lista y sus
    correctas por índice; con ella una opción que contiene « / » o « | » sale
    entera. Sin ella se parte el texto como siempre."""

    def escape_cloze_syntax(s: str) -> str:
        """Texto de UNA opción listo para ir dentro de {n:MULTICHOICE_S:…}.

        Verificado en un Moodle real y en question/type/multianswer/
        questiontype.php (Moodle 4.5): una opción termina en «~», «#» o «}» que
        no lleve «\\» delante, y Moodle des-escapa ÚNICAMENTE «\\}» y «\\#» (más
        html_entity_decode del texto). Por eso:
          «}» → «\\}»   «#» → «\\#»   (los únicos escapes con barra que Moodle quita)
          «~» → «&#126;»   «\\» → «&#92;»  (con barra se verían: «\\~», «\\\\»)
          «/», «"» y «{» NO se tocan (escaparlos dejaba una barra visible: «TCP\\/IP»).
        Una opción que termina en «&» (o «&amp;») hace que Moodle no reconozca el
        «~» o «}» que sigue: ese «&» final se escribe «&#38;».
        En HTML el texto va además escapado (&, <, >): se hace aquí, opción por
        opción, y el hueco ya armado no se vuelve a escapar."""
        # Moodle aplica html_entity_decode a la opción: un «&» del texto va siempre
        # como «&amp;» (en HTML, además, «<» y «>»).
        s = html.escape(_sin_control(s), quote=False) if como_html else s.replace("&", "&amp;")
        s = _DELIMITADOR_CLOZE.sub(lambda m: _ESCAPE_CLOZE[m.group(0)], s)
        s = _SINTAXIS_CLOZE.sub("&#123;", s)       # «{1:MC:…» escrito en una opción no abre otro espacio
        if s.endswith("&amp;"):
            s = s[:-5] + "&#38;"
        elif s.endswith("&"):
            s = s[:-1] + "&#38;"
        return s

    # Respuestas por hueco ("A. respuesta A; B. respuesta B"). Un hueco puede
    # tener MÁS DE UNA respuesta correcta, unidas con " | " (así marca el
    # editor de la app un hueco de "seleccionar varias"); un hueco normal es
    # una lista de un elemento. Misma función que usa el validador
    # (modelo.huecos_de_cloze).
    huecos = huecos_de_cloze(cloze_text, raw_key_ans, estructura)

    # Moodle IGNORA el <defaultgrade> de una pregunta de completar: su nota
    # máxima es la suma de los pesos de sus huecos. Por eso los pesos se
    # reparten para que sumen los puntos de la pregunta (peso_total).
    n_huecos = max(1, len(huecos))
    pesos = _pesos_cloze(n_huecos, peso_total)
    usados: List[str] = []

    def render_slot(hueco: Hueco) -> Optional[str]:
        """Texto Moodle para UN espacio, o None si no hay opciones (el
        corchete original se deja tal cual, igual que antes)."""
        letter = hueco.letra.upper()
        options = hueco.opciones
        if not options:
            return None

        # Cuáles opciones son las correctas de este hueco — normalmente una,
        # pero uno de "seleccionar varias" puede marcar más. Cada respuesta de
        # la clave debe identificar UNA opción (Hueco.resolver, la misma
        # función del validador); si no, no se adivina: antes se marcaba la
        # primera opción («Caracas» con Lima/Quito/Bogotá salía «=Lima»).
        correct_indices, fallos = hueco.resolver()
        if fallos:
            target_ans, motivo = fallos[0]
            raise RespuestaNoResuelta(
                f"Pregunta {q_num} (completar): la respuesta '{target_ans[:60]}' del espacio [{letter}] "
                + ("es ambigua: coincide con varias opciones." if motivo == "ambigua"
                   else "no coincide con ninguna de las opciones.")
            )

        if not correct_indices:
            raise RespuestaNoResuelta(
                f"Pregunta {q_num} (completar): el espacio [{letter}] no tiene una respuesta correcta en la clave."
            )

        if len(options) == 1:
            # Un espacio con una sola opción no se elige: el estudiante escribe la respuesta. Moodle distingue tildes en
            # lo escrito, así que va también sin ellas (como en «Respuesta corta»); un «*» sería «cualquier texto».
            pesada = str(pesos[min(len(usados), len(pesos) - 1)])
            usados.append(letter)
            escritas = [escape_cloze_syntax(v).replace("*", "&#92;*") for v in formas_de_escribirla(options[0])]
            return f"{{{pesada}:SHORTANSWER:{'~'.join('=' + v for v in escritas)}}}"

        def render_option(i: int, opt: str) -> str:
            # NO se le quitan las tildes: eso cambia lo que lee el
            # estudiante ("Perú" se mostraba como "Peru"). Es distinto del
            # strip_accents de más abajo (shortanswer), que solo AGREGA una
            # variante sin tilde a la respuesta — nunca reemplaza el texto
            # que ve el estudiante.
            text = escape_cloze_syntax(opt)
            if i in correct_indices:
                return f"={text}"
            # Una opción INCORRECTA cuyo texto empieza por "=" o "%" (el
            # operador "==", "%") se leería como marcador de respuesta
            # correcta / de porcentaje: "%0%" fija explícitamente 0 %
            # (sintaxis %fracción% de la documentación de Moodle).
            return f"%0%{text}" if text[:1] in ("=", "%") else text

        moodle_options = [render_option(i, opt) for i, opt in enumerate(options)]
        # El número antes del tipo ("{N:MULTICHOICE_S:…}") es el PESO de
        # ese hueco en Moodle, no su posición: con A=1, B=2, C=3, D=4 el
        # cuarto hueco valía 4 veces más que el primero. Los huecos pesan
        # igual (o lo más parecido posible: ver _pesos_cloze).
        slot_num = str(pesos[min(len(usados), len(pesos) - 1)])
        usados.append(letter)
        # Un solo "=" -> selección única (MULTICHOICE_S, radio/desplegable).
        # Dos o más -> varias respuestas correctas a la vez (MULTIRESPONSE_S,
        # casillas). Moodle reparte el 100% automáticamente entre las
        # marcadas con "=", no hace falta calcular porcentajes aquí.
        qtype_name = "MULTIRESPONSE_S" if len(correct_indices) > 1 else "MULTICHOICE_S"
        return f"{{{slot_num}:{qtype_name}:{'~'.join(moodle_options)}}}"

    # Reconstruye el texto reemplazando cada espacio por su sintaxis Moodle.
    # No se usa re.sub porque find_cloze_brackets (vía huecos_de_cloze) balancea corchetes
    # internos (ver su docstring) — algo que una sola expresión regular no
    # puede hacer.
    out: List[str] = []
    last = 0
    puestos: List[Tuple[int, int, str]] = []
    for h in huecos:
        replacement = render_slot(h)
        hueco = replacement if replacement is not None else cloze_text[h.inicio:h.fin]
        puestos.append((h.inicio, h.fin, hueco if replacement is not None
                        else _SINTAXIS_CLOZE.sub("&#123;", html.escape(_sin_control(hueco), quote=False))))
        if como_html:
            out.append(_html_fuera_de_huecos(cloze_text[last:h.inicio], last == 0))
            # Un hueco armado ya lleva sus opciones escapadas (escape_cloze_syntax);
            # el corchete original que se deja tal cual sí se escapa aquí.
            out.append(hueco if replacement is not None
                       else _SINTAXIS_CLOZE.sub("&#123;", html.escape(_sin_control(hueco), quote=False)))
        else:
            out.append(cloze_text[last:h.inicio])
            out.append(hueco)
        last = h.fin
    if como_html and rico:
        con_formato = _cloze_con_formato(rico, cloze_text, puestos)
        if con_formato is not None:
            return con_formato
    if como_html:
        out.append(_html_fuera_de_huecos(cloze_text[last:], last == 0))
    else:
        out.append(cloze_text[last:])
    return "".join(out)




def _campo(valor, nombre: str):
    """Un dato que el constructor necesita. Si falta es un KeyError, como
    cuando se leía data["stem"]: nunca se escribe «None» en el XML."""
    if valor is None:
        raise KeyError(nombre)
    return valor


def _con_formato(p: Pregunta, campo: str, texto: str, clave: Optional[str] = None) -> Optional[str]:
    """El HTML de un texto con formato (p.rico), o None si no tiene: entonces se escribe como siempre."""
    doc = rico_de(p.rico, campo, texto, clave)
    return a_html(doc, esc) if doc else None


def _enunciado_html(p: Pregunta, stem: str) -> str:
    return _con_formato(p, "stem", stem) or f"<p>{texto_html(stem)}</p>"


def _retro_html(p: Pregunta, campo: str, texto: str) -> str:
    return _con_formato(p, campo, texto) or "<p>" + texto_html(texto) + "</p>"


def _opcion_xml(p: Pregunta, letra: str, texto: str) -> Tuple[str, str]:
    """(atributo de <answer>, contenido) de una opción. Sin formato y en un renglón, igual que siempre."""
    formateada = _con_formato(p, "options", texto, letra)
    if formateada:
        return ' format="html"', formateada
    if "\n" in str(texto) or "\r" in str(texto):          # el salto «manual» de Word sigue siendo un espacio
        return ' format="html"', texto_html(texto)
    return "", esc(texto)


# Los espacios de «Completar» dentro de un texto con formato se apartan mientras se arma el HTML.
_HUECO_APARTADO = "\ue100{}\ue101"


def _cloze_con_formato(doc, texto: str, huecos: List[Tuple[int, int, str]]) -> Optional[str]:
    """El enunciado de «Completar» con formato. `huecos`: (inicio, fin, lo que va en su lugar, ya en HTML) sobre
    `texto`. None si el formato parte algún espacio por la mitad (entonces sale sin formato)."""
    marcas = [_HUECO_APARTADO.format(i) for i in range(len(huecos))]
    apartado = apartar(doc, [texto[inicio:fin] for inicio, fin, _ in huecos], marcas)
    if apartado is None:
        return None
    salida = a_html(apartado, lambda s: _SINTAXIS_CLOZE.sub("&#123;", html.escape(_sin_control(s), quote=False)))
    for marca, (_, _, puesto) in zip(marcas, huecos):
        salida = salida.replace(marca, puesto)
    return salida


def _questiontext(html_text: str, p: Pregunta, name: str) -> List[str]:
    """<questiontext> con sus imágenes y, si la hay, la retroalimentación
    general. Las imágenes van como las exporta el propio Moodle: <img
    src="@@PLUGINFILE@@/nombre"> en el texto y el archivo en base64 dentro
    de <questiontext> (<file ... encoding="base64">). Sus nombres y
    contenido ya vienen validados (validator.py → imagenes.errores_imagenes).
    La clase «img-fluid» es la que pone el editor de Moodle en las suyas: una
    imagen ancha se ajusta al recuadro de la pregunta (una pequeña no crece). El
    alto no lo ajusta Moodle: de eso se encarga medidas_imagen.atributos."""
    def etiqueta(im) -> str:
        ancho, sitio = atributos(im.b64, im.tam, im.alin)
        return (f'<p{sitio}><img src="@@PLUGINFILE@@/{_campo(im.name, "name")}" alt="{esc("Imagen de " + name)}" '
                f'class="img-fluid"{ancho}></p>')

    def junto(ims, texto: str) -> str:
        return ("".join(etiqueta(im) for im in ims if va_antes(im)) + texto
                + "".join(etiqueta(im) for im in ims if not va_antes(im)))

    imagenes = p.images or []
    html_text = junto([im for im in imagenes if not im.compartida], html_text)
    contexto = texto_compartido(p)
    del_enunciado = imagenes_compartidas(p)
    if contexto or del_enunciado:
        # El enunciado compartido (texto e imágenes) va DENTRO de cada pregunta del grupo: así se entiende aunque
        # Moodle las mezcle o elija al azar. La clase permite recuperarlo al volver a importar el XML (importar_xml.py).
        bloque = ""
        if contexto:
            texto = _retro_html(p, "contexto", contexto)
            if isinstance(p, PreguntaCloze):
                texto = texto.replace("{", "&#123;")     # una «{1:MC:…}» en el texto no es un espacio de completar
            bloque = texto
        bloque = junto(del_enunciado, bloque)
        html_text = f'<div class="{CLASE_CONTEXTO}">{bloque}</div>{html_text}'
    lines = ['    <questiontext format="html">',
             f'      <text>{cdata(html_text)}</text>']
    lines += [f'      <file name="{im.name}" path="/" encoding="base64">{_campo(im.b64, "b64")}</file>'
              for im in imagenes]
    lines.append('    </questiontext>')
    # Retroalimentación OPCIONAL: solo si el docente la dejó (o venía en el
    # documento). Moodle la muestra al estudiante después de responder.
    feedback = (p.feedback or "").strip()
    if feedback:
        lines.append('    <generalfeedback format="html">')
        lines.append(f'      <text>{cdata(_retro_html(p, "feedback", feedback))}</text>')
        lines.append('    </generalfeedback>')
    return lines

# Porcentajes que el importador de Moodle acepta en una respuesta (y sus
# negativos). Verificado en un Moodle real: cualquier otro valor se rechaza con
# «Las calificaciones … no coinciden con las opciones de calificación» y, con
# «Detenerse en error = Sí» (lo normal), NO se importa ninguna pregunta del archivo.
# 100/n solo está en la lista para n de 1 a 10 y 20.
_REPARTO_EXACTO = tuple(range(1, 11)) + (20,)


def _repartir_fraccion(n: int) -> List[float]:
    """Porcentajes (positivos, suman 100) para `n` respuestas que se reparten el
    100 %, todos válidos para Moodle. Para n de 1 a 10 y 20 es 100/n, igual que
    siempre. Para n de 11 a 19 no hay 100/n válido: se reparte con 10 % y 5 %
    (a×10 + b×5 = 100, con a = 20-n y b = 2n-20), los de 10 % primero. Con más de
    20 ninguna combinación suma 100 con valores válidos: se usa 5 % en cada una
    (el archivo se importa; la suma pasa de 100 y Moodle la limita)."""
    if n in _REPARTO_EXACTO:
        return [round(100.0 / n, 5)] * n
    if 11 <= n <= 19:
        return [10.0] * (20 - n) + [5.0] * (2 * n - 20)
    return [5.0] * n


def plural(n, uno: str, varios: str = "") -> str:
    """«1 pregunta», «3 preguntas», «2.5 puntos»: los avisos no usan «(s)»."""
    return f"{n:g} {uno if n == 1 else (varios or uno + 's')}"


def _avisar_reparto_fracciones(stats: QuestionStats, num: int, correctas: int, incorrectas: int,
                               es_unica: bool) -> None:
    """Avisa (sin bloquear) cuando el reparto del 100 % entre las opciones de una
    pregunta de varias respuestas no puede ser 100/n (ver _repartir_fraccion)."""
    if es_unica:
        return
    for cantidad, que in ((correctas, "correctas"), (incorrectas, "incorrectas")):
        if cantidad in _REPARTO_EXACTO or cantidad <= 0:
            continue
        if cantidad <= 19:
            aviso = (f"Pregunta {num}: Moodle no reparte el 100 % en partes iguales entre {cantidad} opciones {que}; "
                     f"unas valen 10 % y 5 % las demás.")
        else:
            aviso = (f"Pregunta {num}: tiene {cantidad} opciones {que}, más de las 20 que Moodle reparte; cada una "
                     f"vale 5 %. Conviene dividirla.")
        stats.avisos.append(aviso)
        logger.warning(aviso)


def _reparto_desigual_cloze(raw_text: str, grade_val: float) -> Optional[List[int]]:
    """Pesos de los huecos de un «Completar» cuando NO son todos iguales (p. ej. 19 puntos en
    3 huecos = 7, 6 y 6: Moodle solo admite pesos enteros, así que los primeros huecos se
    quedan con el punto que sobra). None si se reparten por igual."""
    huecos = max(1, len(find_cloze_brackets(raw_text)))
    if grade_val <= 0 or huecos < 2:
        return None
    pesos = _pesos_cloze(huecos, round(grade_val))
    return pesos if len(set(pesos)) > 1 else None


def _punto_valido(v) -> bool:
    """¿Es un puntaje usable? Un número finito y no negativo (un booleano no es un puntaje)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf")) and v >= 0


def _avisar_puntos_no_validos(stats: QuestionStats, questions: List[dict], preguntas: List[Pregunta],
                              notas: List[float]) -> None:
    """Avisa de las preguntas cuyo puntaje no se pudo usar y recibieron el reparto por tipo en su lugar
    (antes se sustituía en silencio): un valor negativo, que no es un número, infinito, o la falta del
    puntaje en una pregunta cuando las demás sí lo traen (el total del examen ya no es el del docente)."""
    if len(questions) != len(preguntas):
        return
    antes = len(stats.avisos)
    hay_validos = any(_punto_valido(q.get("points")) for q in questions if isinstance(q, dict))
    malos, ausentes = [], []
    for q, p, nota in zip(questions, preguntas, notas):
        if not isinstance(q, dict):
            continue
        v = q.get("points")
        if v is None:
            if hay_validos:
                ausentes.append((p.num, nota))
        elif not _punto_valido(v):
            malos.append((p.num, v, nota))
    if malos:
        detalle = "; ".join(f"la {n}: {str(v)[:20]!r} → {nota:g}" for n, v, nota in malos[:4])
        stats.avisos.append(
            f"{plural(len(malos), 'pregunta')} con un puntaje no válido ({detalle}{'…' if len(malos) > 4 else ''}): se usó "
            f"el reparto por tipo. Revisa los puntos.")
    if ausentes:
        detalle = ", ".join(f"{n}" for n, _ in ausentes[:8])
        stats.avisos.append(
            f"{plural(len(ausentes), 'pregunta')} sin puntaje (la {detalle}{'…' if len(ausentes) > 8 else ''}): se usó "
            f"el reparto por tipo. Revisa los puntos.")
    for a in stats.avisos[antes:]:
        logger.warning(a)


def _avisar_puntos_cloze(stats: QuestionStats, num: int, raw_text: str, grade_val: float) -> None:
    """Avisa (sin bloquear) cuando una pregunta de «Completar» valdrá en
    Moodle distinto que en el editor. Moodle ignora <defaultgrade> y suma los
    pesos ENTEROS de los huecos, con mínimo 1 por hueco (_pesos_cloze): con 0
    puntos vale igual «n huecos», y con menos puntos que huecos también sube.
    No hay forma de expresar un peso 0 (Moodle lo toma como «sin peso» = 1),
    así que se deja el comportamiento y se informa."""
    huecos = max(1, len(find_cloze_brackets(raw_text)))
    en_moodle = sum(_pesos_cloze(huecos, round(grade_val) if grade_val > 0 else None))
    if abs(en_moodle - grade_val) <= 0.06 * grade_val and grade_val > 0:
        return
    aviso = (f"Pregunta {num} (Completar): en Moodle valdrá {plural(en_moodle, 'punto')}, no {plural(grade_val, 'punto')} "
             f"(mínimo 1 punto por espacio; tiene {huecos}). El total cambiará.")
    stats.avisos.append(aviso)
    logger.warning(aviso)


# Moodle usa "/" para separar categoría y subcategoría: un "/" en el nombre
# ("Parcial 1/2 2026") creaba subcategorías sin que el docente lo pidiera. El
# campo de la interfaz es un NOMBRE (sin jerarquía documentada), así que cada
# "/" pasa a "-". Se recortan espacios, se descartan caracteres de control y se
# acota la longitud (Moodle guarda hasta 255).
CATEGORIA_MAX = 200
CATEGORIA_POR_DEFECTO = "mis-preguntas"


def sanear_categoria(categoria: str) -> str:
    nombre = _sin_control(str(categoria or "")).replace("/", "-")
    nombre = " ".join(nombre.split())[:CATEGORIA_MAX].strip()
    return nombre or CATEGORIA_POR_DEFECTO


def build_xml(
    questions: List[dict],
    answer_key: Dict[int, dict],
    category: str = "mis-preguntas",
    grades: Optional[Dict[str, float]] = None,
) -> tuple[str, QuestionStats]:
    """
    Generate the full Moodle XML string from the list of parsed questions.

    The output conforms to the Moodle XML Question Format:
      - <?xml version="1.0" encoding="UTF-8"?> header
      - <quiz> root element
      - Category header as dummy <question type="category">
      - Each question with required tags: <name>, <questiontext>, <defaultgrade>
      - CDATA sections for all HTML content

    Args:
        grades: dict mapping question type → defaultgrade value.
                If None, defaults to 1.0 for all types.
    Returns:
        (xml_string, QuestionStats)
    """
    if grades is None:
        grades = {t: 1.0 for t in TYPE_WEIGHTS}
    stats = QuestionStats()
    miles_dudosos: List[tuple] = []  # numéricas con «1,000»: ¿mil o uno con tres decimales?
    sin_mezclar: List[int] = []      # multichoice con opciones que dependen de su posición
    desiguales: List[tuple] = []     # («Completar» cuyos puntos no se parten por igual entre sus huecos)
    category = sanear_categoria(category)
    # Cada dict pasa al modelo tipado (modelo.py) junto con su entrada de la clave.
    preguntas = preguntas_desde_dicts(questions, answer_key)
    notas_finales = _plan_puntos(preguntas, grades)
    _avisar_puntos_no_validos(stats, questions, preguntas, notas_finales)
    xml_parts: List[str] = []
    xml_parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    xml_parts.append('<quiz>')

    # Category header (spec: dummy question with type="category")
    xml_parts.append('  <question type="category">')
    xml_parts.append(f'    <category><text>$course$/{esc(category)}</text></category>')
    xml_parts.append('  </question>')

    # El banco de preguntas de Moodle no conserva el orden del archivo al
    # importar — a menudo re-lista las preguntas ordenadas alfabéticamente
    # por nombre. Sin relleno de ceros, "P10" y "P11" ordenan alfabéticamente
    # ANTES que "P2" (comportamiento documentado y muy reportado por
    # profesores). Rellenar con ceros según la cantidad de preguntas del
    # examen (P01, P02... P10) hace que el orden alfabético coincida con el
    # numérico sin importar cuántas preguntas tenga el examen.
    name_width = len(str(max((p.num for p in preguntas), default=1)))

    for i, p in enumerate(preguntas):
        num: int = p.num
        correct_answer: str = p.respuesta_texto
        name = f"P{num:0{name_width}d}"

        # Puntaje: el docente puede fijar un valor propio por pregunta desde
        # el editor (ya no todas las preguntas de un tipo valen lo mismo a
        # la fuerza — necesario sobre todo para Ensayo/Respuesta Corta,
        # donde el peso "genérico por tipo" no tiene forma de acertar).
        # Si no llega (payload viejo o pregunta sin tocar), cae al reparto
        # por peso de tipo de siempre — nunca falta un <defaultgrade>.
        # OJO con el `>= 0`: un docente puede poner a propósito un tipo en
        # peso 0 desde "Distribuir puntos" (esas preguntas quedan en 0 pts).
        # Con `> 0` ese 0 se descartaba como "no vino puntaje" y el XML
        # terminaba dándoles el puntaje por peso de tipo — lo contrario de
        # lo que el editor mostraba en pantalla.
        # _nota_de descarta Infinity/NaN (Infinity pasaba "q_points >= 0" y
        # quedaba como <defaultgrade>inf</defaultgrade> en el XML).
        grade_val = notas_finales[i]
        if isinstance(p, PreguntaCloze):     # Moodle ignora su <defaultgrade>: suma los pesos de sus espacios
            espacios = max(1, len(find_cloze_brackets(p.text or "")))
            stats.puntos_total += sum(_pesos_cloze(espacios, round(grade_val) if grade_val > 0 else None))
        else:
            stats.puntos_total += grade_val

        # ── multichoice ──
        # Spec: <answer fraction="100"/"0"> for each choice, <single>, <shuffleanswers>
        if isinstance(p, PreguntaMultichoice):
            stem = _campo(p.stem, "stem")
            options: Dict[str, str] = _campo(p.options, "options")

            # correct_answer puede listar MÁS DE UNA respuesta correcta,
            # separadas por " | " (pregunta de "selecciona todas las que
            # correspondan"). El caso normal de una sola respuesta es
            # simplemente una lista de un elemento, así que el comportamiento
            # de siempre queda intacto.
            # Cada respuesta debe identificar UNA opción (resolver_correctas →
            # resolver_opcion, la misma función del validador: texto igual >
            # letra > texto sin tildes > subcadena única > respuesta cortada
            # única). Si no, no se adivina: antes se marcaba la «A» en
            # silencio, y con la clave «Python» y las opciones «Java / Python 2
            # / Python 3» salía Java.
            correct_letters, fallos = p.resolver_correctas()
            if fallos:
                target, motivo = fallos[0]
                raise RespuestaNoResuelta(
                    f"Pregunta {num} (selección múltiple): la respuesta '{target[:60]}' "
                    + ("es ambigua: coincide con varias opciones." if motivo == "ambigua"
                       else "no coincide con ninguna de las opciones.")
                )

            if not correct_letters:
                raise RespuestaNoResuelta(f"Pregunta {num} (selección múltiple): no hay respuesta correcta en la clave.")

            is_single = len(correct_letters) == 1

            xml_parts.append('  <question type="multichoice">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts.append(f'    <penalty>{MULTICHOICE_PENALTY}</penalty>')
            # «Todas las anteriores», «A y B»…: si Moodle mezcla las opciones, esas dejan de tener sentido
            # (el aviso del editor ya lo decía, pero el XML mezclaba igual). Esa pregunta no se mezcla.
            posicional = any(OPCION_POSICIONAL.search(str(t)) for t in options.values())
            if posicional:
                sin_mezclar.append(num)
            xml_parts.append(f'    <shuffleanswers>{0 if posicional else 1}</shuffleanswers>')
            xml_parts.append(f'    <single>{"true" if is_single else "false"}</single>')
            xml_parts.append('    <answernumbering>abc</answernumbering>')

            # Con varias respuestas correctas, Moodle sólo suma el puntaje
            # total si los fraction positivos de las correctas suman 100 —
            # se reparte parejo entre ellas (2 correctas -> 50% c/u, etc.),
            # igual que ya hacemos para "varias respuestas" en Cloze.
            positivas = [100] if is_single else _repartir_fraccion(len(correct_letters))

            # "Selecciona todas las que correspondan" (is_single=False): las
            # incorrectas necesitan una fracción NEGATIVA, no 0 — con 0, un
            # estudiante que marca TODAS las opciones (correctas e
            # incorrectas) igual suma el 100% de las correctas y se lleva la
            # nota completa sin haber discriminado nada. Es la propia
            # recomendación de Moodle ("Multiple Choice question type"):
            # repartir -100% entre las incorrectas para que marcarlas TODAS
            # cancele exactamente el 100% de las correctas. Con una sola
            # respuesta correcta (radio, is_single=True) esto no aplica: el
            # estudiante solo puede marcar una opción a la vez, así que 0%
            # en las demás ya es el comportamiento estándar y correcto.
            incorrect_count = len(options) - len(correct_letters)
            negativas = [-x for x in _repartir_fraccion(incorrect_count)] if (not is_single and incorrect_count) else []
            _avisar_reparto_fracciones(stats, num, len(correct_letters), incorrect_count, is_single)

            # Iterar dinámicamente sobre las opciones encontradas (no limitado a
            # A-D): una pregunta con opción E o más ya no se descarta en silencio.
            siguiente_pos, siguiente_neg = iter(positivas), iter(negativas)
            for letter in sorted(options.keys()):
                is_correct = letter in correct_letters
                fraction = next(siguiente_pos) if is_correct else next(siguiente_neg, 0)
                feedback = FEEDBACK_CORRECT if is_correct else FEEDBACK_INCORRECT
                formato, contenido = _opcion_xml(p, letter, options[letter])
                xml_parts.append(f'    <answer fraction="{fraction}"{formato}>')
                xml_parts.append(f'      <text>{cdata(contenido)}</text>')
                xml_parts.append(f'      <feedback><text>{cdata(feedback)}</text></feedback>')
                xml_parts.append('    </answer>')

            xml_parts.append('  </question>')
            stats.multichoice += 1

        # ── truefalse ──
        # Spec: exactly 2 <answer> tags (true + false), fraction 100/0
        elif isinstance(p, PreguntaTruefalse):
            stem = _campo(p.stem, "stem")
            is_true = p.es_verdadero()
            if is_true is None:
                raise RespuestaNoResuelta(
                    f"Pregunta {num} (verdadero o falso): la respuesta '{correct_answer[:40]}' no es Verdadero ni Falso."
                )

            xml_parts.append('  <question type="truefalse">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')

            if is_true:
                xml_parts.append('    <answer fraction="100">')
                xml_parts.append('      <text>true</text>')
                xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_CORRECT)}</text></feedback>')
                xml_parts.append('    </answer>')
                xml_parts.append('    <answer fraction="0">')
                xml_parts.append('      <text>false</text>')
                xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_INCORRECT)}</text></feedback>')
                xml_parts.append('    </answer>')
            else:
                xml_parts.append('    <answer fraction="0">')
                xml_parts.append('      <text>true</text>')
                xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_INCORRECT)}</text></feedback>')
                xml_parts.append('    </answer>')
                xml_parts.append('    <answer fraction="100">')
                xml_parts.append('      <text>false</text>')
                xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_CORRECT)}</text></feedback>')
                xml_parts.append('    </answer>')

            xml_parts.append('  </question>')
            stats.truefalse += 1

        # ── matching ──
        # Spec: <subquestion> with <text> + <answer><text>, <shuffleanswers>
        elif isinstance(p, PreguntaMatching):
            col_a: Dict[str, str] = p.col_a or {}
            col_b: Dict[str, str] = p.col_b or {}
            pairs_map: Dict[str, str] = p.parejas

            pairs_ordered: list[tuple[str, str, str]] = []
            letras_usadas: set = set()
            a_keys = sorted(col_a.keys(), key=lambda x: int(x) if str(x).isdigit() else str(x))

            # Cada elemento de la Columna A se une a SU pareja de la Columna B
            # según la clave número→letra (no por posición). La letra se busca
            # sin distinguir mayúsculas (clave_de_columna, la misma función del
            # validador). Si la clave falta o no resuelve, NO se inventa el
            # orden secuencial 1-a, 2-b, 3-c…: antes, ante una clave que no
            # resolvía, el XML salía con parejas equivocadas sin avisar.
            if not pairs_map:
                raise RespuestaNoResuelta(f"Pregunta {num} (emparejamiento): no hay una clave de respuestas 'número-letra'.")
            for a_k in a_keys:
                letter = p.letra_de(a_k)
                a_val = col_a[a_k].strip()
                if letter is None:
                    raise RespuestaNoResuelta(
                        f"Pregunta {num} (emparejamiento): el elemento {a_k} de la Columna A no tiene una "
                        f"pareja válida en la clave (letra '{pairs_map.get(str(a_k), '')}')."
                    )
                b_val = col_b[letter].strip()
                if a_val and b_val:
                    pairs_ordered.append((a_val, b_val, a_k))
                    letras_usadas.add(letter)

            # Distractores: elementos de la Columna B que no son la pareja de
            # NINGÚN elemento de la A (el docente puso más opciones que
            # preguntas a propósito, para que no se adivine por descarte).
            # Antes desaparecían del XML sin avisar. Van como subpregunta
            # con el <text> vacío: es la forma estándar de Moodle para un
            # distractor en "emparejamiento" (spec: "an answer with no
            # matching question").
            for letra in sorted(col_b.keys()):
                b_val = col_b[letra].strip()
                if letra not in letras_usadas and b_val:
                    pairs_ordered.append(("", b_val, ""))

            stem = p.stem
            if not stem:
                stem = DEFAULT_MATCHING_STEM

            xml_parts.append('  <question type="matching">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts.append('    <shuffleanswers>true</shuffleanswers>')

            for col_a_text, col_b_text, a_k in pairs_ordered:
                xml_parts.append('    <subquestion format="html">')
                xml_parts.append(f'      <text>{cdata(_con_formato(p, "col_a", col_a_text, str(a_k)) or texto_html(col_a_text))}</text>')
                xml_parts.append(f'      <answer><text>{cdata(esc(col_b_text))}</text></answer>')
                xml_parts.append('    </subquestion>')

            xml_parts.append('  </question>')
            stats.matching += 1

        # ── cloze ──
        # Spec: questiontext contains {N:TYPE:...} syntax, no separate <answer> tags
        elif isinstance(p, PreguntaCloze):
            raw_text = _campo(p.text, "text")
            doc = rico_de(p.rico, "text", raw_text)
            cloze_text = _cloze_a_moodle(raw_text, num, correct_answer,
                                         round(grade_val) if grade_val > 0 else None, True,
                                         p.respuesta.huecos if p.respuesta is not None else None, doc)
            _avisar_puntos_cloze(stats, num, raw_text, grade_val)
            _desigual = _reparto_desigual_cloze(raw_text, grade_val)
            if _desigual:
                desiguales.append((num, _desigual))

            xml_parts.append('  <question type="cloze">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(cloze_text if doc else f"<p>{cloze_text}</p>", p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts.append('  </question>')
            stats.cloze += 1

        # ── essay ──
        # Spec: sin respuesta real ni grade que calificar — el docente
        # califica manualmente en Moodle.
        elif isinstance(p, PreguntaEssay):
            stem = _campo(p.stem, "stem")

            xml_parts.append('  <question type="essay">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts.append('    <answer fraction="0">')
            xml_parts.append('      <text></text>')
            xml_parts.append('    </answer>')
            # Cato (3.6): la rúbrica del desarrollo va como «Información para el calificador» de Moodle
            # (la ve quien califica, no el estudiante). Sin rúbrica, el XML queda como siempre.
            rubrica = str(p.extra_data.get("info_calificador") or "").strip()
            if rubrica:
                xml_parts.append('    <graderinfo format="html">')
                xml_parts.append(f'      <text>{cdata(_retro_html(p, "info_calificador", rubrica))}</text>')
                xml_parts.append('    </graderinfo>')
            xml_parts.append('  </question>')
            stats.essay += 1

        # ── shortanswer ──
        # Spec: <answer> con el texto esperado; <usecase>0</usecase> para no
        # exigir coincidencia exacta de mayúsculas/minúsculas.
        elif isinstance(p, PreguntaShortanswer):
            stem = _campo(p.stem, "stem")

            xml_parts.append('  <question type="shortanswer">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts.append('    <usecase>0</usecase>')
            # Un "*" es el comodín de shortanswer en Moodle (coincide con
            # cualquier texto): una respuesta que sea literalmente "*" (o lo
            # contenga) debe escaparse a "\*", si no acepta cualquier cosa.
            respuesta_sa = correct_answer.replace('*', '\\*')
            # Texto plano, como lo escribe el propio Moodle al exportar (format="plain_text"): la
            # respuesta va tal cual, sin escapes HTML.
            xml_parts.append('    <answer fraction="100" format="plain_text">')
            xml_parts.append(f'      <text>{cdata_texto_plano(respuesta_sa)}</text>')
            xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_CORRECT)}</text></feedback>')
            xml_parts.append('    </answer>')

            # Moodle NO ignora tildes automáticamente (<usecase> solo afecta
            # mayúsculas/minúsculas) — un estudiante que escriba la misma
            # respuesta sin tilde ("fotosintesis") quedaría marcado como
            # incorrecto frente a "Fotosíntesis". Se agrega la variante sin
            # tildes como segunda respuesta válida, con el mismo puntaje —
            # la forma recomendada por la propia documentación de Moodle
            # para aceptar más de una grafía de la misma respuesta.
            unaccented = strip_accents(respuesta_sa)
            if unaccented != respuesta_sa:
                xml_parts.append('    <answer fraction="100" format="plain_text">')
                xml_parts.append(f'      <text>{cdata_texto_plano(unaccented)}</text>')
                xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_CORRECT)}</text></feedback>')
                xml_parts.append('    </answer>')

            xml_parts.append('  </question>')
            stats.shortanswer += 1

        # ── numerical ──
        # Spec: <answer> con un valor numérico; <tolerance> (0 = coincidencia exacta).
        elif isinstance(p, PreguntaNumerical):
            stem = _campo(p.stem, "stem")

            xml_parts.append('  <question type="numerical">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            # El validador ya acepta "3,5" (coma decimal, común al copiar un
            # documento en español) convirtiéndola a "3.5" para comprobar que
            # es un número — pero aquí se escribía tal cual ("3,5") en el
            # XML, y Moodle no entiende la coma como separador decimal.
            valor_numerico = p.valor_numerico()
            if valor_numerico is None:
                sugerido = sin_separador_de_miles(correct_answer)
                raise RespuestaNoResuelta(
                    f"Pregunta {num} (numérica): la respuesta '{correct_answer[:40]}' no es un número válido."
                    + (f" Parece llevar separador de miles: escríbelo sin él (por ejemplo {sugerido})." if sugerido else "")
                )
            ambiguo = miles_ambiguo(correct_answer)
            if ambiguo:
                miles_dudosos.append((num, correct_answer.strip(), ambiguo))
            xml_parts.append('    <answer fraction="100">')
            xml_parts.append(f'      <text>{esc(valor_numerico)}</text>')
            xml_parts.append('      <tolerance>0</tolerance>')
            xml_parts.append(f'      <feedback><text>{cdata(FEEDBACK_CORRECT)}</text></feedback>')
            xml_parts.append('    </answer>')
            xml_parts.append('  </question>')
            stats.numerical += 1

        # ── ordering ──
        # Como la exporta Moodle (desde la 4.4 viene de fábrica): un <answer> por elemento, en su orden correcto. Cada elemento
        # en su lugar vale su parte. <shownumcorrect> lleva siempre 1: sin él, Moodle no la importa.
        elif isinstance(p, PreguntaOrdering):
            stem = _campo(p.stem, "stem")
            items: Dict[str, str] = _campo(p.items, "items")
            orden = p.en_orden()
            if orden is None:
                raise RespuestaNoResuelta(f"Pregunta {num} (ordenar): la clave no dice el orden de todos los elementos.")
            xml_parts.append('  <question type="ordering">')
            xml_parts.append(f'    <name><text>{esc(name)}</text></name>')
            xml_parts.extend(_questiontext(_enunciado_html(p, stem), p, name))
            xml_parts.append(f'    <defaultgrade>{grade_val}</defaultgrade>')
            xml_parts += ['    <layouttype>VERTICAL</layouttype>', '    <selecttype>ALL</selecttype>', '    <selectcount>0</selectcount>',
                          '    <gradingtype>ABSOLUTE_POSITION</gradingtype>', '    <showgrading>SHOW</showgrading>',
                          '    <numberingstyle>123</numberingstyle>', '    <shownumcorrect>1</shownumcorrect>']
            for lugar, letra in enumerate(orden, start=1):
                texto = items[letra].strip()
                xml_parts.append(f'    <answer fraction="{lugar}" format="html">')
                xml_parts.append(f'      <text>{cdata(_con_formato(p, "items", texto, letra) or texto_html(texto))}</text>')
                xml_parts.append('    </answer>')
            xml_parts.append('  </question>')
            stats.ordering += 1

    if miles_dudosos:
        ejemplos = "; ".join(f"la {n} («{t}» se guardó como {leido}, no como {alterno})" for n, t, (leido, alterno) in miles_dudosos[:3])
        aviso = (f"Número ambiguo en {ejemplos}{'…' if len(miles_dudosos) > 3 else ''}. Si querías el otro, escríbelo sin "
                 f"separador de miles (Moodle compara con tolerancia 0).")
        stats.avisos.append(aviso)
        logger.warning(aviso)

    if sin_mezclar:
        de = "de la" if len(sin_mezclar) == 1 else "de las"
        aviso = (f"En Moodle NO se mezclan las opciones {de} {', '.join(map(str, sin_mezclar[:8]))}"
                 f"{'…' if len(sin_mezclar) > 8 else ''}: alguna depende del orden («todas las anteriores», «A y B»).")
        stats.avisos.append(aviso)
        logger.warning(aviso)

    if desiguales:
        # Un solo aviso para todas: con el reparto automático son la mayoría de las de «Completar».
        # Informativo y sin la lista de pesos (pedido del usuario, 4-dic-2026: «1, 1, 2, 2» confundía).
        nums = [n for n, _ in desiguales]
        cuales = (f"la pregunta {nums[0]}" if len(nums) == 1
                  else f"las preguntas {', '.join(map(str, nums[:8]))}{'…' if len(nums) > 8 else ''}")
        aviso = (f"En {cuales}, de «Completar», no todos los espacios valen lo mismo: Moodle solo admite puntos "
                 f"enteros en cada espacio. El total de la pregunta no cambia.")
        stats.avisos.append(aviso)
        logger.warning(aviso)

    stats.puntos_total = round(stats.puntos_total, 2)
    xml_parts.append('</quiz>')
    return "\n".join(xml_parts), stats
