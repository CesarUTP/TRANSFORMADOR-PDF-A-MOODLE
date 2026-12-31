"""
importar_xml.py — importar un Moodle XML ya existente al editor (2.0).

El docente abre en la app un XML de Moodle (uno que descargó de esta app, o que
exportó de su banco de preguntas) y lo revisa/edita como un examen recién
convertido; al final vuelve a generar el XML. La salida sigue siendo SOLO Moodle XML.

No usa IA: lee el XML. Cada pregunta se convierte a la MISMA forma que entrega la IA
(la que consume schema_adapter.adapt), de modo que opciones por índice, huecos de
«Completar», parejas, validación y «preguntas omitidas» funcionan igual que siempre.

Tipos que entiende: opción múltiple (una o varias correctas), verdadero/falso,
emparejamiento, completar (huecos de opción múltiple), respuesta corta, numérica, ordenar y
ensayo. Lo demás (calculadas, arrastrar y soltar, descripciones…) queda entre las
«preguntas no incluidas», con su motivo: NUNCA se inventa ni se descarta en silencio.

Seguridad: el XML es un archivo ajeno. Se lee con lxml sin resolver entidades ni red
(no hay XXE ni «billion laughs»), con tope de preguntas y de imágenes.

Es un módulo plano (sin paquetes): packaging/comun/preparar.py solo copia los
backend/*.py de primer nivel.
"""

import base64
import binascii
import html
import io
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

from fastapi import HTTPException
from lxml import etree
from PIL import Image

import confianza
import imagenes
import ordenar
from answer_matching import find_cloze_brackets
from config import FEEDBACK_CORRECT, FEEDBACK_INCORRECT
from extractor import escribir_exponente
from medidas_imagen import leer_html, recuperar
from patrones import entre_parentesis
from schema_adapter import adapt
from validator import partition_questions
from texto_rico import CON_FORMATO, coincide, desde_html, plano, tiene_formato, validar
from xml_builder import strip_accents, CLASE_CONTEXTO, plural

logger = logging.getLogger(__name__)

MAX_PREGUNTAS = 500
MAX_BYTES_IMAGEN = imagenes.MAX_BYTES_IMAGEN

# Tipos de pregunta que no se pueden editar aquí, con el nombre que ve el docente.
_NO_SOPORTADOS = {
    "description": "un texto informativo (no es una pregunta)",
    "calculated": "calculada", "calculatedsimple": "calculada simple", "calculatedmulti": "calculada de selección múltiple",
    "ddwtos": "arrastrar y soltar sobre texto", "ddmarker": "arrastrar y soltar sobre una imagen",
    "ddimageortext": "arrastrar y soltar sobre una imagen", "gapselect": "seleccionar palabras que faltan",
    "match": "emparejamiento antiguo", "multianswer_unsupported": "completar con respuestas de texto",
}

_FORMATO_TEXTO_PLANO = ("plain_text", "markdown")


# ── Leer el XML con seguridad ───────────────────────────────────────────────
def _raiz(raw: bytes):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
                             remove_comments=True, remove_pis=True)
    try:
        raiz = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as exc:
        logger.info("XML que no se puede leer: %s", exc)
        raise HTTPException(status_code=422, detail=(
            "El archivo XML está dañado o incompleto y no se puede leer. Expórtalo otra vez desde Moodle y vuelve a abrirlo."))
    if raiz.tag != "quiz":
        raise HTTPException(status_code=422, detail=(
            "Este XML no es un archivo de preguntas de Moodle (le falta la etiqueta <quiz>). "
            "Elige uno que hayas exportado de Moodle o generado con esta aplicación."))
    return raiz


def _texto_de(nodo, ruta: str) -> str:
    """Contenido de <ruta><text>…</text></ruta> ('' si no está)."""
    t = nodo.find(f"{ruta}/text") if ruta else nodo.find("text")
    return (t.text or "") if t is not None else ""


def _formato_de(nodo, ruta: str) -> str:
    n = nodo.find(ruta) if ruta else nodo
    return (n.get("format") or "html") if n is not None else "html"


# ── HTML de Moodle → texto del editor ───────────────────────────────────────
_BR = re.compile(r"<br\s*/?>", re.I)
_PARRAFO_FIN_INICIO = re.compile(r"</p\s*>\s*<p\b[^<>]*>", re.I)
_BLOQUE = re.compile(r"</?(?:p|div|li|tr|h[1-6]|pre)\b[^<>]*>", re.I)
_ETIQUETA = re.compile(r"<[^<>]+>")
_PLUGINFILE = re.compile(r"""<img\b[^<>]*?src\s*=\s*["']@@PLUGINFILE@@/([^"'<>]+)["'][^<>]*>""", re.I)
_IMAGEN_AJENA = re.compile(r"""<img\b(?![^<>]*@@PLUGINFILE@@)[^<>]*>""", re.I)   # enlazada o incrustada: no se importa
_EXPONENTE = re.compile(r"<(sup|sub)\b[^<>]*>((?:(?!<\1\b).)*?)</\1\s*>", re.I | re.S)
_CELDA = re.compile(r"</t[dh]\s*>\s*<t[dh]\b[^<>]*>", re.I)
_PREFORMATEADO = re.compile(r"(<pre\b(?:(?!<pre\b).)*?</pre\s*>)", re.I | re.S)
_FORMULA = re.compile(entre_parentesis())


def _formulas_en_una_linea(s: str) -> str:
    """Un tabulador o un salto dentro de \\( … \\) es un espacio: si no, se toma por LaTeX dañado y sale «\\t»."""
    return _FORMULA.sub(lambda m: re.sub(r"(?<![ \t])[ \t]+[\t\r\n]+[ \t]*|[\t\r\n]+[ \t]*", " ", m.group(0)), s)


def html_a_texto(s: str, formato: str = "html") -> str:
    """El texto que escribiría el docente: <br> y párrafos como saltos de línea, sin etiquetas,
    entidades decodificadas (&nbsp; → espacio: la sangría del código vuelve a ser espacios)."""
    s = s or ""
    if formato in _FORMATO_TEXTO_PLANO:
        return _formulas_en_una_linea(s.replace("\r\n", "\n").strip())
    s = _PLUGINFILE.sub("", s)
    # Como lo muestra un navegador: fuera de <pre>, un salto de línea del código HTML es un espacio.
    # (En «moodle_auto_format» no: ahí Moodle sí muestra cada salto de línea.)
    if formato == "html":
        s = "".join(t if i % 2 else re.sub(r"(?<![ \t])[ \t]+\r?\n[ \t]*|\r?\n[ \t]*", " ", t) for i, t in enumerate(_PREFORMATEADO.split(s)))
    # «10<sup>6</sup>» es 10⁶: quitar solo la etiqueta dejaba «106».
    s = _EXPONENTE.sub(lambda m: html.escape(escribir_exponente(html.unescape(_ETIQUETA.sub("", m.group(2))), m.group(1).lower() == "sup"),
                                             quote=False), s)
    s = _CELDA.sub(" | ", s)
    s = re.sub(r"(<br\s*/?>)[ \t]+", r"\1", s, flags=re.I)
    s = _BR.sub("\n", s)
    s = _PARRAFO_FIN_INICIO.sub("\n\n", s)
    s = _BLOQUE.sub("\n", s)
    s = _ETIQUETA.sub("", s)
    s = html.unescape(s).replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    lineas = [ln.rstrip() for ln in s.split("\n")]
    s = "\n".join(lineas)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return _formulas_en_una_linea(s.strip("\n").strip())


# ── Texto con formato (3.28): negrita, código, listas y tablas ──────────────
# Lo que puede traer un XML de Moodle y Cátedra no conserva: se avisa, no se pierde en silencio.
_QUIZA_SE_PIERDE = re.compile(r"color\s*:|<font[\s>]|<a\s|colspan|rowspan|<(?:ul|ol|table)[\s>]", re.I)


def _texto_y_formato(s: str, formato: str, perdidas: Optional[set] = None) -> Tuple[str, Optional[list]]:
    """(texto del editor, documento con formato o None). Sin etiquetas de formato, el texto sale como siempre."""
    s = s or ""
    if formato in _FORMATO_TEXTO_PLANO:
        return html_a_texto(s, formato), None
    con_formato = bool(CON_FORMATO.search(s))
    if not con_formato and not _QUIZA_SE_PIERDE.search(s):
        return html_a_texto(s, formato), None
    doc, fuera = desde_html(_PLUGINFILE.sub("", s))
    if perdidas is not None:
        perdidas.update(fuera)
    if not con_formato:
        return html_a_texto(s, formato), None
    texto = _formulas_en_una_linea(plano(doc).strip())
    return texto, doc if tiene_formato(doc) else None


def _poner_formato(q: Dict[str, Any], docs: Dict[str, list]) -> None:
    """Pone en la pregunta ya adaptada cada documento junto al texto que le corresponde."""
    data = q["data"]
    rico: Dict[str, Any] = {}
    for campo in ("stem", "contexto", "feedback", "info_calificador"):
        doc = next((d for d in docs.get(campo, []) if data.get(campo) and coincide(d, data[campo])), None)
        if doc:
            rico[campo] = doc
    for campo, nombre in (("options", "opciones"), ("col_a", "col_a"), ("items", "elementos")):
        # En el orden del archivo: dos opciones pueden tener el mismo texto y distinto formato.
        for (k, texto), doc in zip((data.get(campo) or {}).items(), docs.get(nombre, [])):
            if doc and coincide(doc, texto):
                rico.setdefault(campo, {})[k] = doc
    if data.get("text"):
        for doc in docs.get("text", []):
            # En el documento los espacios están como «[A]»: se ponen como quedaron en el texto («[A: x / y]»).
            for inicio, fin, letra, _ in find_cloze_brackets(data["text"]):
                _reemplazar(doc, f"[{letra.upper()}]", data["text"][inicio:fin])
            _devolver_corchetes(doc)
            if coincide(doc, data["text"]):
                rico["text"] = doc
    if rico:
        data["rico"] = rico


def _en_un_renglon(texto: str, doc: Optional[list]) -> Tuple[str, Optional[list]]:
    """La columna A es de un solo renglón (así la muestra y la edita el editor): se unen sus líneas y se conserva la
    letra (negrita, código…)."""
    if not doc:
        return " ".join(ln.strip() for ln in texto.split("\n") if ln.strip()), None
    tramos: List[Dict[str, Any]] = []
    for b in doc:
        lineas = ([b["c"]] if b["t"] == "p" else b.get("items") if b["t"] == "lista"
                  else [[{"x": ln.strip(), "m": ["code"]}] for ln in b["x"].split("\n")] if b["t"] == "codigo"
                  else [[t for i, c in enumerate(f) for t in ([{"x": " | "}] if i else []) + c] for f in b["filas"]])
        for linea in lineas:
            if any(t["x"].strip() for t in linea):
                tramos += ([{"x": " "}] if tramos else []) + linea
    junto = validar([{"t": "p", "c": tramos}]) or []
    return plano(junto).strip(), junto if tiene_formato(junto) else None


def _tramos(doc: list):
    for b in doc:
        if b["t"] == "codigo":
            yield b
        elif b["t"] == "p":
            yield from b["c"]
        else:
            yield from (t for c in b.get("items", []) for t in c)
            yield from (t for f in b.get("filas", []) for c in f for t in c)


def _reemplazar(doc: list, marca: str, puesto: str) -> None:
    for t in _tramos(doc):
        if marca in t["x"]:
            t["x"] = t["x"].replace(marca, puesto, 1)
            return


def _devolver_corchetes(doc: list) -> None:
    for t in _tramos(doc):
        t["x"] = t["x"].replace(_APARTADO, "[")


# ── Imágenes de la pregunta ─────────────────────────────────────────────────
def _tipo_imagen(datos: bytes) -> Optional[str]:
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if datos[:3] == b"\xff\xd8\xff":
        return "jpg"
    return None


def _imagenes_de(qn, html_texto: str, num: int, avisos: List[str], del_enunciado: frozenset = frozenset(),
                 propio: Optional[str] = None) -> List[Dict[str, Any]]:
    """Las imágenes de <questiontext> (<file … encoding="base64">) que la pregunta usa, solo PNG y JPEG. Las que
    estaban dentro del enunciado compartido (`del_enunciado`, sus nombres) quedan marcadas como tales. `propio`: lo que
    sigue a ese enunciado; si una imagen va antes o después del texto se mira en cada parte por separado."""
    archivos: Dict[str, bytes] = {}
    for f in qn.findall("questiontext/file"):
        nombre = f.get("name") or ""
        try:
            archivos[nombre] = base64.b64decode("".join((f.text or "").split()), validate=True)
        except (binascii.Error, ValueError):
            avisos.append(f"Pregunta {num}: la imagen «{nombre[:40]}» está dañada y no se importó.")
    usados = [n for n in re.findall(r"@@PLUGINFILE@@/([^\"'>\s]+)", html_texto)]
    orden = [n for n in dict.fromkeys(usados) if n in archivos] or list(archivos)
    propio = html_texto if propio is None else propio
    vistas = {**leer_html(propio), **leer_html(html_texto[:len(html_texto) - len(propio)])}
    salida: List[Dict[str, Any]] = []
    for nombre in orden:
        datos = archivos[nombre]
        ext = _tipo_imagen(datos)
        if ext is None or len(datos) > MAX_BYTES_IMAGEN:
            motivo = "no es PNG ni JPEG" if ext is None else "pesa más de 2 MB"
            avisos.append(f"Pregunta {num}: la imagen «{nombre[:40]}» {motivo} y no se importó.")
            continue
        try:
            with Image.open(io.BytesIO(datos)) as im:
                if im.width * im.height > imagenes.MAX_PIXELES_ENTRADA:
                    avisos.append(f"Pregunta {num}: la imagen «{nombre[:40]}» es demasiado grande y no se importó.")
                    continue
                medida = im.size
                im.verify()
        except Exception:  # noqa: BLE001 — una imagen rara no debe romper la importación
            avisos.append(f"Pregunta {num}: la imagen «{nombre[:40]}» no se pudo leer y no se importó.")
            continue
        if len(salida) >= imagenes.MAX_POR_PREGUNTA:
            avisos.append(f"Pregunta {num}: solo se importaron las primeras {imagenes.MAX_POR_PREGUNTA} imágenes.")
            break
        salida.append({"name": f"pregunta{num}-{len(salida) + 1}.{ext}",
                       "mime": "image/png" if ext == "png" else "image/jpeg",
                       "b64": base64.b64encode(datos).decode("ascii"),
                       **recuperar(*medida, vistas.get(nombre) or vistas.get(unquote(nombre))),
                       **({"compartida": True} if nombre in del_enunciado else {})})
    return salida


# ── «Completar» (multianswer): los huecos {n:MULTICHOICE:=a~b#feedback} ─────
_ABRE_HUECO = r"\{\d*:[A-Za-z_]+:"          # un hueco no sigue más allá de donde empieza otro
_HUECO = re.compile(rf"\{{(\d*):([A-Za-z_]+):((?:(?!{_ABRE_HUECO})[^}}\\]|\\(?!{_ABRE_HUECO}).)*)\}}")


def _delimitador_vale(previo: str) -> bool:
    """Un «~», «#» o «}» solo cuenta si no lo precede «\\» ni un «&» o «&amp;» (así lo lee Moodle)."""
    return not (previo.endswith("\\") or previo.endswith("&") or previo.endswith("&amp;"))


def _partir_hueco(cuerpo: str, retro: Optional[List[bool]] = None) -> List[Tuple[str, bool]]:
    """Cuerpo de un hueco de opciones → [(texto, correcta)]. Quita la retroalimentación (#…),
    las marcas «=» / «%n%» y los escapes («\\}» y «\\#»), y decodifica las entidades.
    Si `retro` es una lista, se le agrega True cuando alguna opción traía retroalimentación."""
    opciones: List[str] = []
    actual = ""
    for ch in cuerpo + "~":
        if ch == "~" and _delimitador_vale(actual):
            opciones.append(actual)
            actual = ""
        else:
            actual += ch
    salida: List[Tuple[str, bool]] = []
    for o in opciones:
        corte = next((i for i, c in enumerate(o) if c == "#" and _delimitador_vale(o[max(0, i - 5):i])), None)
        if corte is not None:
            if retro is not None and o[corte + 1:].strip():
                retro.append(True)
            o = o[:corte]
        correcta = False
        if o.startswith("="):
            correcta, o = True, o[1:]
        else:
            m = re.match(r"^%(-?\d+(?:\.\d+)?)%", o)
            if m:
                correcta, o = float(m.group(1)) > 0, o[m.end():]
        o = html.unescape(o.replace("\\}", "}").replace("\\#", "#"))
        salida.append((o.strip(), correcta))
    return salida


def _es_hueco_de_opciones(etiqueta: str) -> bool:
    e = etiqueta.upper()
    return e.startswith(("MC", "MR", "MULTICHOICE", "MULTIRESPONSE")) and not e.startswith(("MW",))


def _es_hueco_de_escribir(etiqueta: str) -> bool:
    return etiqueta.upper() in ("SHORTANSWER", "SA", "MW")


def _escrita(cuerpo: str, retro: Optional[List[bool]] = None) -> Optional[List[Tuple[str, bool]]]:
    """La respuesta de un espacio que el estudiante escribe. Aquí se edita UNA respuesta (al generar el XML vuelve a salir también
    sin tildes): con otras respuestas aceptadas, crédito parcial o comodines, None (no se importa a medias)."""
    from xml_builder import formas_de_escribirla
    todas = _partir_hueco(cuerpo, retro)
    if not todas or not all(c and t for t, c in todas) or re.search(r"%(?!100%)-?\d", cuerpo):
        return None
    textos = [t.replace("\\*", "\0") for t, _c in todas]
    if any("*" in t for t in textos):
        return None
    primera = textos[0].replace("\0", "*")
    return [(primera, True)] if {t.replace("\0", "*") for t in textos} <= set(formas_de_escribirla(primera)) else None


# Un «b[a]» escrito en el enunciado (un índice en un programa) no es un espacio: su corchete se aparta mientras
# el adaptador pone las opciones en los marcadores [A], [B]…, y luego vuelve.
_CORCHETE_ESCRITO = re.compile(r"\[(?=\s{0,20}[A-Za-z]\s{0,20}\])")
_APARTADO = "\ue102"


def _apartar_corchetes(texto: str) -> str:
    return _CORCHETE_ESCRITO.sub(_APARTADO, texto)


def _cloze_a_payload(html_texto: str, formato: str, retro: Optional[List[bool]] = None,
                     docs: Optional[list] = None) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
    """(enunciado con [A], [B]…, huecos) o None si algún hueco no es de opciones (respuesta corta, numérico)."""
    huecos: List[Dict[str, Any]] = []
    trozos: List[str] = []
    ultimo = 0
    for m in _HUECO.finditer(html_texto):
        if _es_hueco_de_escribir(m.group(2)):
            opciones = _escrita(m.group(3), retro)
        elif _es_hueco_de_opciones(m.group(2)):
            opciones = _partir_hueco(m.group(3), retro)
        else:
            return None
        if not opciones:
            return None
        letra = chr(65 + len(huecos))
        huecos.append({"marcador": letra, "opciones": [{"texto": t, "correcta": c} for t, c in opciones if t != "" or c]})
        trozos.append(_apartar_corchetes(html_texto[ultimo:m.start()]))
        trozos.append(f"[{letra}]")
        ultimo = m.end()
    if not huecos or len(huecos) > 26:
        return None
    trozos.append(_apartar_corchetes(html_texto[ultimo:]))
    # El texto se convierte a texto del editor con los marcadores puestos (no contienen etiquetas).
    texto, doc = _texto_y_formato("".join(trozos), formato)
    if doc and docs is not None:
        docs.append(doc)
    return texto, huecos


# ── Una pregunta del XML → la forma que entrega la IA ───────────────────────
def _fraccion(a) -> float:
    try:
        return float(a.get("fraction", "0"))
    except ValueError:
        return 0.0


def _respuestas(qn) -> List[Tuple[str, float]]:
    return [(html_a_texto(_texto_de(a, ""), a.get("format") or "html"), _fraccion(a)) for a in qn.findall("answer")]


# Moodle da una fracción (% de la nota) a cada respuesta; aquí «correcta» es la de 100 %.
_CIEN = 99.99
_COMODIN = re.compile(r"(?<!\\)\*")            # un «*» sin barra: «cualquier texto» en una respuesta corta


def _numero(texto: Optional[str]) -> Optional[float]:
    try:
        return float((texto or "").strip().replace(",", "."))
    except ValueError:
        return None


def _cita(texto: str) -> str:
    texto = " ".join(texto.split())
    return f"«{texto[:30]}{'…' if len(texto) > 30 else ''}»"


def _avisar_perdidas(qn, num: int, tipo: str, avisos: List[str]) -> None:
    """Avisa de lo que Moodle guarda en la pregunta y el editor NO conserva (al exportar de nuevo
    el XML sale sin eso): crédito parcial, respuestas alternativas, tolerancia numérica y
    retroalimentación propia de cada opción. No avisa de lo que genera esta misma aplicación
    (la variante sin tildes de una respuesta corta; «¡Correcto!» e «Incorrecto.»)."""
    resp = qn.findall("answer")
    if not resp:
        return
    datos = [(html_a_texto(_texto_de(a, ""), a.get("format") or "html"), _fraccion(a), a) for a in resp]

    if tipo == "multichoice":
        unica = (qn.findtext("single") or "true").strip().lower() != "false"
        if unica:
            parciales = [(t, f) for t, f, _ in datos if 0 < f < _CIEN]
            if parciales:
                t, f = parciales[0]
                avisos.append(
                    f"Pregunta {num}: da crédito parcial a {plural(len(parciales), 'opción', 'opciones')} (p. ej. {_cita(t)}: "
                    f"{f:g} %). Aquí solo cuenta la que vale 100 %."
                    + ("" if any(f >= _CIEN for _, f, _ in datos) else " Ninguna vale 100 %: revisa cuál es la correcta."))
        else:
            positivas = {round(f, 1) for _, f, _ in datos if f > 0}
            if len(positivas) > 1 and not positivas <= {10.0, 5.0}:
                avisos.append(
                    f"Pregunta {num}: sus correctas valen distinto "
                    f"({', '.join(f'{x:g} %' for x in sorted(positivas, reverse=True))}); al exportar valdrán por partes iguales.")
    elif tipo in ("shortanswer", "numerical"):
        principal = next((t for t, f, _ in datos if f >= _CIEN and t.strip() and t.strip() != "*"), None)
        propias = {principal.strip().lower(), strip_accents(principal).strip().lower()} if principal is not None else set()
        otras = [t for t, f, _ in datos if f > 0 and t.strip() and t.strip() != "*" and t.strip().lower() not in propias]
        if otras:
            avisos.append(f"Pregunta {num}: Moodle acepta {plural(len(otras), 'respuesta')} más (p. ej. {_cita(otras[0])}); "
                          "solo se importa la principal.")
        if tipo == "numerical":
            tol = [t for t in (_numero(a.findtext("tolerance")) for _, f, a in datos if f > 0) if t]
            if tol:
                avisos.append(f"Pregunta {num}: la tolerancia ±{max(tol):g} no se conserva; la respuesta será exacta.")

    if tipo in ("multichoice", "truefalse", "shortanswer", "numerical"):
        propios = {FEEDBACK_CORRECT.strip(), FEEDBACK_INCORRECT.strip()}
        con_retro = [r for r in (html_a_texto(_texto_de(a, "feedback"), _formato_de(a, "feedback")) for _, _, a in datos)
                     if r.strip() and r.strip() not in propios]
        if con_retro:
            avisos.append(f"Pregunta {num}: la retroalimentación propia de {plural(len(con_retro), 'opción', 'opciones')} "
                          f"({_cita(con_retro[0])}) no se importa.")


def _avisar_ordenar(qn, num: int, avisos: List[str]) -> None:
    """Lo que Moodle guarda en una pregunta de ordenar y aquí no se conserva."""
    def dice(campo: str) -> str:
        return (qn.findtext(campo) or "").strip().upper()
    if dice("gradingtype") not in ("", "ABSOLUTE_POSITION", "0"):
        avisos.append(f"Pregunta {num}: se calificaba de otra forma en Moodle; al exportar, cada elemento en su lugar vale su parte.")
    if dice("selecttype") not in ("", "ALL", "0"):
        avisos.append(f"Pregunta {num}: en Moodle mostraba solo algunos de sus elementos; al exportar los muestra todos.")
    if dice("layouttype") in ("HORIZONTAL", "1"):
        avisos.append(f"Pregunta {num}: sus elementos iban en horizontal; al exportar van uno debajo del otro.")
    if any(a.find("file") is not None or "@@PLUGINFILE@@" in _texto_de(a, "") for a in qn.findall("answer")):
        avisos.append(f"Pregunta {num}: las imágenes dentro de sus elementos no se importan.")


_CONTEXTO = re.compile(r'''^\s*<div\b[^>]*\bclass\s*=\s*["'][^"']*\b''' + CLASE_CONTEXTO
                       + r'''\b[^"']*["'][^>]*>(.*?)</div>''', re.I | re.S)


def _separar_contexto(html_texto: str, docs: Optional[list] = None) -> Tuple[str, str, frozenset]:
    """(enunciado compartido, el resto del HTML, nombres de sus imágenes) de una pregunta que exportó esta
    aplicación; ("", todo, ninguno) si no lo trae."""
    m = _CONTEXTO.match(html_texto)
    if not m:
        return "", html_texto, frozenset()
    texto, doc = _texto_y_formato(m.group(1), "html")
    if doc and docs is not None:
        docs.append(doc)
    return texto, html_texto[m.end():], frozenset(re.findall(r"@@PLUGINFILE@@/([^\"'>\s]+)", m.group(1)))


def _pregunta_a_payload(qn, num: int, avisos: List[str], docs: Optional[Dict[str, list]] = None):
    """(payload, imágenes) o (None, motivo) si el tipo no se puede editar."""
    tipo = qn.get("type") or ""
    fmt = _formato_de(qn, "questiontext")
    completo = _texto_de(qn, "questiontext")
    docs = {} if docs is None else docs
    perdidas: set = set()

    def leer(html_: str, formato: str, campo: str) -> str:
        texto, doc = _texto_y_formato(html_, formato, perdidas)
        if campo == "col_a":
            texto, doc = _en_un_renglon(texto, doc)
        if doc or campo in ("opciones", "col_a", "elementos") and texto.strip():     # estos, uno por cada texto y en su orden
            docs.setdefault(campo, []).append(doc)
        return texto

    contexto, crudo, del_enunciado = _separar_contexto(completo, docs.setdefault("contexto", []))
    enunciado = leer(crudo, fmt, "stem") if tipo not in ("cloze", "multianswer") else ""
    retro_general = leer(_texto_de(qn, "generalfeedback"), _formato_de(qn, "generalfeedback"), "feedback")
    if perdidas:
        avisos.append(f"Pregunta {num}: al abrirla no se conservan {', '.join(sorted(perdidas))}.")
    base: Dict[str, Any] = {
        "orden": num, "enunciado": enunciado, "respuesta_marcada": True, "confianza": "alta",
        "retroalimentacion": retro_general,
        "enunciado_compartido": contexto,
        # Viene de un XML: el enunciado compartido ya está separado y se conserva, aunque sea de una sola pregunta.
        "_de_xml": True,
    }
    imgs = _imagenes_de(qn, completo, num, avisos, del_enunciado, crudo)
    if _IMAGEN_AJENA.search(completo):
        avisos.append(f"Pregunta {num}: una imagen enlazada desde internet o escrita en el texto no se importa; "
                      "agrégala en el editor.")

    if tipo == "multichoice":
        resp = [(leer(_texto_de(a, ""), a.get("format") or "html", "opciones"), _fraccion(a)) for a in qn.findall("answer")]
        if not resp:
            return None, "no tiene respuestas"
        con_texto = sum(1 for t, _ in resp if t.strip())
        if con_texto > 26:      # una letra por opción: antes las que pasaban de la Z desaparecían sin aviso
            return None, f"selección múltiple con {con_texto} opciones (el máximo es 26)"
        unica = (qn.findtext("single") or "true").strip().lower() != "false"
        _avisar_perdidas(qn, num, tipo, avisos)
        # Respuesta única: correcta solo la de 100 %. Varias respuestas: Moodle reparte el 100 % entre
        # las correctas (50 + 50, 33,3 × 3…), así que cuenta toda fracción positiva.
        return {**base, "tipo": "multichoice", "opciones": [
            {"letra_original": "", "texto": t, "correcta": (f >= _CIEN if unica else f > 0)} for t, f in resp]}, imgs
    if tipo == "truefalse":
        resp = _respuestas(qn)
        _avisar_perdidas(qn, num, tipo, avisos)
        verdadera = next((t.strip().lower() for t, f in resp if f >= _CIEN), "")
        valor = {"true": "Verdadero", "verdadero": "Verdadero", "false": "Falso", "falso": "Falso"}.get(verdadera)
        if valor is None:
            return {**base, "tipo": "truefalse", "respuesta_texto": "", "respuesta_marcada": False}, imgs
        return {**base, "tipo": "truefalse", "respuesta_texto": valor}, imgs
    if tipo == "shortanswer":
        _avisar_perdidas(qn, num, tipo, avisos)
        resp = [t for t, f in _respuestas(qn) if f >= _CIEN and t.strip() and t.strip() != "*"]
        if resp and _COMODIN.search(resp[0]):
            avisos.append(f"Pregunta {num}: el comodín «*» de Moodle ({_cita(resp[0])}) se tomará como un asterisco. "
                          "Revisa la respuesta.")
        # «\*» es un asterisco de verdad (así lo escribe xml_builder): vuelve a ser «*».
        resp = [t.replace("\\*", "*") for t in resp]
        return {**base, "tipo": "shortanswer", "respuesta_texto": resp[0] if resp else "",
                "respuesta_marcada": bool(resp)}, imgs
    if tipo == "numerical":
        _avisar_perdidas(qn, num, tipo, avisos)
        resp = [t for t, f in _respuestas(qn) if f >= _CIEN and t.strip()]
        return {**base, "tipo": "numerical", "respuesta_texto": resp[0] if resp else "",
                "respuesta_marcada": bool(resp)}, imgs
    if tipo == "essay":
        # La «Información para el calificador» (la rúbrica de Cato, o la que traiga el XML) se conserva.
        info = leer(_texto_de(qn, "graderinfo"), _formato_de(qn, "graderinfo"), "info_calificador")
        return {**base, "tipo": "essay", **({"info_calificador": info} if info else {})}, imgs
    if tipo == "matching":
        izquierda: List[str] = []
        derecha: List[str] = []
        parejas: List[Dict[str, int]] = []
        for sub in qn.findall("subquestion"):
            izq = leer(_texto_de(sub, ""), sub.get("format") or "html", "col_a")
            der = html_a_texto(_texto_de(sub, "answer"), "html")
            if der and der not in derecha:
                derecha.append(der)
            if izq:
                izquierda.append(izq)
                if der:
                    parejas.append({"izquierda": len(izquierda), "derecha": derecha.index(der) + 1})
        if len(izquierda) < 1 or not derecha:
            return None, "no tiene parejas"
        return {**base, "tipo": "matching", "items_izquierda": izquierda, "items_derecha": derecha, "parejas": parejas}, imgs
    if tipo == "ordering":
        # Moodle toma el orden de cómo están escritos en el archivo, no de su número (comprobado en Moodle 4.5).
        elementos = [t for a in qn.findall("answer") if (t := leer(_texto_de(a, ""), a.get("format") or "html", "elementos")).strip()]
        if len(elementos) > ordenar.MAX_ELEMENTOS:
            return None, f"ordenar con {len(elementos)} elementos (el máximo es {ordenar.MAX_ELEMENTOS})"
        _avisar_ordenar(qn, num, avisos)
        return {**base, "tipo": "ordering", "elementos": [{"letra_original": "", "texto": t, "lugar": i}
                                                              for i, t in enumerate(elementos, start=1)]}, imgs
    if tipo in ("cloze", "multianswer"):  # en el XML se llama «cloze»; «multianswer» es su nombre interno
        retro: List[bool] = []
        convertido = _cloze_a_payload(crudo, fmt, retro, docs.setdefault("text", []))
        if convertido is None:
            return None, ("completar con espacios numéricos o con varias respuestas escritas (aquí se editan los espacios con opciones o con una sola respuesta escrita)")
        texto, huecos = convertido
        if retro:
            avisos.append(f"Pregunta {num}: la retroalimentación propia en sus espacios no se importa.")
        return {**base, "tipo": "cloze", "enunciado": texto, "huecos": huecos}, imgs
    return None, _NO_SOPORTADOS.get(tipo, f"de un tipo que esta aplicación no edita («{tipo or 'desconocido'}»)")


def _categoria(raiz) -> Optional[str]:
    for qn in raiz.findall("question"):
        if qn.get("type") == "category":
            ruta = _texto_de(qn, "category").strip()
            ruta = re.sub(r"^\$[a-z]+\$/", "", ruta)
            ruta = re.sub(r"^top/?", "", ruta)
            ultimo = ruta.rstrip("/").split("/")[-1].strip()
            return ultimo or None
    return None


def _puntos_en_moodle(qn) -> Optional[float]:
    """Lo que vale la pregunta EN MOODLE: en «Completar», la suma de los pesos de sus espacios (Moodle ignora su
    <defaultgrade>); en las demás, <defaultgrade>, que si falta es 1. None si el archivo trae algo que no es un número."""
    if qn.get("type") == "cloze":
        pesos = re.findall(r"\{(\d*):[A-Za-z_]+:", _texto_de(qn, "questiontext"))
        return float(sum(int(p or 1) for p in pesos)) if pesos else None
    crudo = (qn.findtext("defaultgrade") or "").strip()
    try:
        return float(crudo) if crudo else 1.0
    except ValueError:
        return None


def importar_xml(raw: bytes, filename: str = "importado.xml") -> Dict[str, Any]:
    """Moodle XML → el mismo resultado que /api/parse (preguntas, clave y omitidas), más `importado`,
    `categoria` y `puntos_total`. Lanza HTTPException 422 con un mensaje para el docente si no se puede."""
    raiz = _raiz(raw)
    qns = [q for q in raiz.findall("question") if q.get("type") != "category"]
    if not qns:
        raise HTTPException(status_code=422, detail="El XML no trae ninguna pregunta.")
    if len(qns) > MAX_PREGUNTAS:
        raise HTTPException(status_code=422, detail=f"El XML trae {len(qns)} preguntas: el máximo es {MAX_PREGUNTAS}. Divídelo en varios.")

    avisos: List[str] = []
    payloads: List[Dict[str, Any]] = []
    imgs_por_num: Dict[int, List[Dict[str, str]]] = {}
    puntos: Dict[int, float] = {}
    formatos: Dict[int, Dict[str, list]] = {}
    no_incluidas: List[Dict[str, Any]] = []
    for qn in qns:
        num = len(payloads) + 1
        docs: Dict[str, list] = {}
        payload, extra = _pregunta_a_payload(qn, num, avisos, docs)
        if payload is None:
            texto = html_a_texto(_texto_de(qn, "questiontext"), _formato_de(qn, "questiontext"))
            nombre = html_a_texto(_texto_de(qn, "name"), "plain_text")
            no_incluidas.append({
                "num": len(payloads) + len(no_incluidas) + 1, "type": qn.get("type") or "?",
                "preview": (" ".join((texto or nombre).split()))[:160],
                "reasons": [f"Es {extra}: no se puede editar aquí."],
                "recoverable_data": None, "_tras_payload": len(payloads),
            })
            continue
        payloads.append(payload)
        formatos[num] = docs
        if extra:
            imgs_por_num[num] = extra
        g = _puntos_en_moodle(qn)
        if g is not None and math.isfinite(g) and 0 <= g <= 100_000:   # «inf», «nan» o un disparate: sin puntos propios
            puntos[num] = round(g, 7)            # los mismos decimales que escribe xml_builder

    if not payloads:
        raise HTTPException(status_code=422, detail={
            "message": "No se pudo importar ninguna pregunta del XML:",
            "errors": [r for sq in no_incluidas for r in sq["reasons"]]})

    preguntas, clave = adapt({"preguntas": payloads})
    for q in preguntas:
        if isinstance(q["data"].get("text"), str):
            q["data"]["text"] = q["data"]["text"].replace(_APARTADO, "[")
        if q["num"] in imgs_por_num:
            q["data"]["images"] = imgs_por_num[q["num"]]
            if any(im.get("compartida") for im in imgs_por_num[q["num"]]):
                q["data"].setdefault("contexto", "")      # un enunciado compartido que es solo una imagen
        if q["num"] in puntos:
            q["points"] = puntos[q["num"]]
        _poner_formato(q, formatos.get(q["num"], {}))
    validas, omitidas = partition_questions(preguntas, clave)
    # Todo lo que dice el XML es «del documento»: nada lo interpretó una IA.
    confianza.etiquetar(validas, clave, desde_documento={q["num"] for q in validas})
    for q in validas:
        q["data"].pop("low_confidence", None)

    nums_validas = {q["num"] for q in validas}
    # Cada no incluida dice después de cuántas preguntas INCLUIDAS iba (así «Añadir con lo ya
    # extraído» la vuelve a poner en su lugar): las que descartó el validador tienen su número
    # de pregunta; las que no se pudieron convertir, cuántas había antes de ellas.
    resultado_omitidas = []
    for o in omitidas:
        resultado_omitidas.append({**o, "despues_de": sum(1 for n in nums_validas if n < o["num"])})
    for o in no_incluidas:
        tras = o.pop("_tras_payload")
        resultado_omitidas.append({**o, "despues_de": sum(1 for n in nums_validas if n <= tras)})
    resultado_omitidas.sort(key=lambda o: o["despues_de"])
    if not validas:
        raise HTTPException(status_code=422, detail={
            "message": "No se pudo importar ninguna pregunta del XML:",
            "errors": [r for sq in resultado_omitidas for r in sq["reasons"]]})
    puntos_total = round(sum(q.get("points") or 0 for q in validas), 4)
    return {
        "filename": filename,
        "questions": validas,
        "answer_key": {n: info for n, info in clave.items() if n in nums_validas},
        "was_reformatted": False,
        "skipped_questions": resultado_omitidas,
        "completeness_notice": " ".join(avisos) if avisos else None,
        "color_marks_notice": None,
        "escaneado": False,
        "importado": True,
        "categoria": _categoria(raiz),
        "puntos_total": puntos_total or None,
    }
