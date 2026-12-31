"""
formato_estandar.py — lo que un TXT en el formato de Cátedra trae ENTRE las preguntas (3.35).

El lector local (parser.py) reparte el texto de «Pregunta N:» en «Pregunta N:», y todo lo que queda en medio lo toma como
parte de la pregunta de arriba. Pero el formato (Guía → Formato y «Con otra IA») permite dos cosas ahí:

  · «Justificación: …» debajo de una pregunta: es su retroalimentación. Se pegaba a la última opción o al enunciado, y el
    estudiante podía leer la respuesta.
  · un material para varias preguntas («Lee el siguiente caso y responde las preguntas 8 a 9:»), escrito una vez antes de la
    primera: es su enunciado compartido. Se perdía, o se pegaba a la última opción de la pregunta anterior.

`separar` saca las dos cosas y devuelve el texto sin ellas; `completo` comprueba que no se perdió ninguna palabra. Ante
cualquier duda (un rango que no cuadra, un título de parte, un párrafo suelto tras las opciones) la respuesta es None / False y
el documento va a la IA, como cualquier otro. Módulo plano, sin dependencias de la app.
"""

import collections
import json
import re
import unicodedata
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

ENCABEZADO = re.compile(r"^[^\S\n]*Pregunta[^\S\n]+(\d{1,4})[^\S\n]*:", re.M | re.I)

_JUSTIFICACION = re.compile(r"^[*_]{0,2}(?:justificaci[oó]n|retroalimentaci[oó]n|explicaci[oó]n)[*_]{0,2}:[*_]{0,2}(.*)", re.I)
# «las preguntas 8 a 9», «de la pregunta 8 a la 9», «preguntas 8-9», «preguntas 8 y 9».
_RANGO = re.compile(r"\bpreguntas?[^\S\n]+(?:de[^\S\n]+la[^\S\n]+)?(\d{1,4})[^\S\n]?(a|al|hasta|y|e|-|–|—)[^\S\n]?(?:la[^\S\n]+)?(\d{1,4})\b", re.I)
_OPCION = re.compile(r"^[^\S\n]*[A-Z][.)][^\S\n]+\S")
_ELEMENTO = re.compile(r"^[^\S\n]*(?:[A-Za-z]|\d{1,2})[.)][^\S\n]+\S")
_COLUMNA = re.compile(r"^[^\S\n]*Columna[^\S\n]+[AB]\b|^Elementos[^:\n]{0,80}:[ \t]*$", re.I)
_TITULO = re.compile(
    r"^[^\S\n]*(?:(?:[IVXLC]{1,6}|\d{1,2}|primera|segunda|tercera|cuarta|quinta|sexta)[^\S\n]?[.\-–]?[^\S\n]?(?:parte|secci[oó]n)\b"
    r"|(?:parte|secci[oó]n)[^\S\n]+(?:[IVXLC]{1,6}|\d{1,2}|[A-H])\b)", re.I)

# Lo que puede llevar la línea que solo dice qué preguntas usan el material. Si trae algo más («un tanque pierde 2 litros por
# hora; responda las preguntas 8 a 9»), esa línea tiene datos y no se puede quitar: decide la IA.
_MATERIAL = ("caso|texto|tabla|codigo|grafico|grafica|figura|imagen|situacion|informacion|fragmento|lectura|enunciado|problema|"
             "programa|datos|escenario|material|cuadro|pasaje|parrafo|articulo|poema|dialogo|conversacion|esquema|diagrama|cita|"
             "noticia|relato|experimento|ejemplo|consulta|algoritmo")
_GENERICAS = set(("lee lea leer observa observe analiza analice usa use utiliza utilice considera considere examina examine estudia "
                  "estudie revisa revise responde responda responder contesta conteste contestar resuelve resuelva para el la los las "
                  "un una lo de del en con y a al que se siguiente siguientes este esta estos estas sobre segun acuerdo base partir "
                  "utilizando usando leyendo atentamente cuidadosamente atencion detenidamente luego despues dado dada mostrado "
                  "mostrada continuacion cada corresponden corresponde refieren refiere sirve sirven " + _MATERIAL.replace("|", " ")).split())
_HACE_FALTA_LEER = re.compile(rf"\b(?:siguientes?|este|esta|estos|estas)[^\S\n]+(?:{_MATERIAL}|tablas|casos|textos|graficos|figuras)\b")

MAX_CONTEXTO = 20_000
MAX_JUSTIFICACION = 5_000


class Separado(NamedTuple):
    texto: str                      # el documento sin las justificaciones ni los enunciados compartidos
    justificaciones: Dict[int, str]
    compartidos: Dict[int, str]     # por número de pregunta: el mismo texto en todas las de su grupo


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))


def _rango_generico(linea: str) -> Optional[Tuple[int, int]]:
    """(primera, última) si la línea SOLO dice qué preguntas usan el material que sigue; None si dice algo más."""
    m = _RANGO.search(linea)
    if not m:
        return None
    desde, hasta = int(m.group(1)), int(m.group(3))
    if desde >= hasta or (m.group(2).lower() in "ye" and hasta != desde + 1):
        return None
    resto = re.findall(r"\w+", _sin_tildes(linea[:m.start()] + " " + linea[m.end():]))
    return (desde, hasta) if all(p in _GENERICAS for p in resto) else None


def _separar_compartido(lineas: List[str], siguiente: int, total: int) -> Optional[Tuple[List[str], str, int]]:
    """(líneas que quedan, material, última pregunta que lo usa) de lo que va antes de la pregunta `siguiente`.
    Sin material: ("", siguiente). None = hay una indicación que no se entiende."""
    marcas = [i for i, x in enumerate(lineas) if _RANGO.search(x)]
    if not marcas:
        return lineas, "", siguiente
    if len(marcas) > 1:
        return None
    i = marcas[0]
    rango = _rango_generico(lineas[i])
    material = "\n".join(lineas[i + 1:]).strip("\n")
    if rango is None or rango[0] != siguiente or rango[1] > total or not material.strip() or len(material) > MAX_CONTEXTO:
        return None
    if any(_TITULO.match(x) or _JUSTIFICACION.match(x.strip()) for x in lineas[i + 1:]):
        return None
    return lineas[:i], material, rango[1]


def _separar_justificacion(lineas: List[str]) -> Optional[Tuple[List[str], str]]:
    """(líneas de la pregunta, su justificación). None = la línea está, pero lo que la rodea no se entiende."""
    marcas = [i for i, x in enumerate(lineas) if (m := _JUSTIFICACION.match(x.strip())) and m.group(1).strip(" _.…\t")]
    if not marcas:
        return lineas, ""
    i = marcas[0]
    texto = "\n".join([_JUSTIFICACION.match(lineas[i].strip()).group(1), *lineas[i + 1:]]).strip()
    # Va al final, en un solo párrafo: con opciones, columnas u otro párrafo debajo no se sabe dónde acaba.
    if len(marcas) > 1 or not all(x.strip() for x in texto.split("\n")) or len(texto) > MAX_JUSTIFICACION:
        return None
    if any(_ELEMENTO.match(x) or _COLUMNA.match(x) for x in lineas[i + 1:]) or not "".join(lineas[:i]).strip():
        return None
    return lineas[:i], " ".join(x.strip() for x in texto.split("\n"))


def _cola_suelta(lineas: List[str]) -> bool:
    """¿Queda un párrafo aparte después de las opciones o de la Columna B, o un título de parte? El lector lo pegaría a la
    última opción."""
    if any(_TITULO.match(x) for x in lineas[1:] if x.strip()):
        return True
    ultima = max((i for i, x in enumerate(lineas) if _OPCION.match(x)), default=-1)
    if ultima < 0:
        columna = max((i for i, x in enumerate(lineas) if _COLUMNA.match(x)), default=-1)
        if columna < 0:
            return False
        ultima = max((i for i, x in enumerate(lineas) if i > columna and _ELEMENTO.match(x)), default=columna)
    vacia = False
    for x in lineas[ultima + 1:]:
        if x.strip() and vacia:
            return True
        vacia = vacia or not x.strip()
    return False


def separar(texto: str) -> Optional[Separado]:
    """Saca del documento las justificaciones y los enunciados compartidos. None si algo no se entiende con seguridad."""
    corte = texto.find("RESPUESTAS")
    cuerpo, clave = (texto, "") if corte < 0 else (texto[:corte], texto[corte:])
    marcas = list(ENCABEZADO.finditer(cuerpo))
    if not marcas:
        return None
    total = len(marcas)
    trozos = [cuerpo[:marcas[0].start()]] + [cuerpo[m.end():(marcas[k + 1].start() if k + 1 < total else len(cuerpo))]
                                             for k, m in enumerate(marcas)]
    limpios, justificaciones, compartidos, ocupada = [], {}, {}, 0
    for num, trozo in enumerate(trozos):                    # el 0 es lo que hay antes de la primera pregunta
        lineas = trozo.split("\n")
        partes = _separar_compartido(lineas, num + 1, total)
        if partes is None:
            return None
        lineas, material, ultima = partes
        if material:
            if num + 1 <= ocupada:                          # un material dentro del grupo de otro
                return None
            ocupada = ultima
            compartidos.update({n: material for n in range(num + 1, ultima + 1)})
        if num == 0:
            if _HACE_FALTA_LEER.search(_sin_tildes("\n".join(lineas))):
                return None                                 # «Lee el siguiente texto:» sin decir qué preguntas lo usan
        else:
            con = _separar_justificacion(lineas)
            if con is None:
                return None
            lineas, justificacion = con
            if justificacion:
                justificaciones[num] = justificacion
            if _cola_suelta(lineas):
                return None
        limpios.append("\n".join(lineas).rstrip() + "\n\n")
    salida = limpios[0] if limpios[0].strip() else ""
    for m, trozo in zip(marcas, limpios[1:]):
        salida += m.group(0) + ("" if trozo.startswith("\n") else "\n") + trozo
    return Separado(salida + clave, justificaciones, compartidos)


# ── Que no se pierda nada ───────────────────────────────────────────────────

_ROTULOS = re.compile(r"^[^\S\n]*(?:Columna[^\S\n]+[AB][^:\n]*:|Elementos[^:\n]{0,80}:[ \t]*$|Afirmación:|(?:[A-Za-z]|\d{1,2})[.)][^\S\n])", re.M)


def _palabras(texto: str) -> collections.Counter:
    return collections.Counter(re.findall(r"\w+", texto.lower()))


def completo(limpio: str, preguntas: List[Dict[str, Any]]) -> bool:
    """¿Cada palabra escrita dentro de una pregunta quedó en ella? Es la última red: lo que el lector dejó fuera (una lista a
    medias, un párrafo entre las columnas) no puede desaparecer sin que nadie lo sepa."""
    corte = limpio.find("RESPUESTAS")
    cuerpo = limpio if corte < 0 else limpio[:corte]
    marcas = list(ENCABEZADO.finditer(cuerpo))
    datos = {q.get("num"): q.get("data") or {} for q in preguntas}
    for k, m in enumerate(marcas):
        trozo = cuerpo[m.end():(marcas[k + 1].start() if k + 1 < len(marcas) else len(cuerpo))]
        suyo = {c: v for c, v in datos.get(int(m.group(1)), {}).items() if c in ("stem", "text", "options", "col_a", "col_b", "items")}
        escrito = " ".join(_textos(suyo))
        if _palabras(_ROTULOS.sub("", trozo)) - _palabras(escrito):
            return False
    return True


def _textos(valor: Any) -> List[str]:
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    return [valor] if isinstance(valor, str) else [json.dumps(valor, ensure_ascii=False)]


def poner(preguntas: List[Dict[str, Any]], s: Separado) -> None:
    """Cada justificación y cada enunciado compartido, en su pregunta."""
    for q in preguntas:
        if s.justificaciones.get(q["num"]):
            q["data"]["feedback"] = s.justificaciones[q["num"]]
        if s.compartidos.get(q["num"]):
            q["data"]["contexto"] = s.compartidos[q["num"]]
