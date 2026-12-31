"""
clave_documento.py — La clave de respuestas que trae el PROPIO documento, leída en código.

Formas que reconoce (ataque al motor, 5-dic-2026: con una IA que no copia la clave, ninguna se usaba):
  - debajo de cada pregunta: «Respuesta: b», «Resp.: Verdadero», «R: (c)»;
  - al final: una tabla «Pregunta | Respuesta» con filas «1 | B», o un apartado «Clave» / «Respuestas» /
    «Solucionario» («CLAVE OFICIAL — USO DEL DOCENTE», «Clave (preguntas 2 en adelante)») con «1-B, 2-C» en una
    línea o un renglón por pregunta: «1. b», «2. Evaporación», «3. 1-b, 2-d», «4. b) POST / c) DELETE», «5. 15».
    Los renglones que no son entradas (secciones, encabezados de página) se saltan.

La clave del documento manda sobre lo que marcó la IA (como en schema_adapter con `clave_texto`): las preguntas que
se resuelven así quedan con `from_key`. Para no poner la clave de una pregunta en otra, la clave del final solo se
usa si su numeración cuadra con las preguntas: cada número existe, el valor sirve para el tipo de esa pregunta (una
letra que existe entre sus opciones, V/F para verdadero o falso, parejas para un emparejamiento), ningún número se
repite con otro valor y cubre al menos 3 preguntas y la mitad de las que se califican solas. Con partes que
reinician la numeración («I parte: 1-5», «II parte: 1-5») los números chocan y no se toca nada.

3.27 (15-dic-2026, caso del usuario: «Parte I: 1-b, 2-b… / Parte II: 1-D… / Parte III: 1-C, 2-F (explicación)…»): la clave
POR PARTES. Cada sección de la clave se rotula con su parte («Parte I», «II PARTE», «Sección A», «BLOQUE 2») o con su tipo
(«Selección múltiple: …», «Cierto o falso: …») y sus números son los de ESA parte: se ubican con los títulos de parte del
examen y el número impreso de cada pregunta. También sin rótulos si la numeración vuelve a empezar en 1. Las tablas
(verticales, horizontales —una fila de números y otra de respuestas— o con una columna «Parte») valen igual, las notas entre
paréntesis («2-F (el uracilo…)») se ignoran, y la tabla de un pareo del propio examen ya no se toma por la clave. Cada
sección se valida por separado (todas sus entradas tienen que caber en su parte): la que no cuadra se deja sin tocar.

3.31 (24-dic-2026): toda la clave en UN renglón aunque mezcle letras, números, palabras y las parejas de un emparejamiento
(«1-b, 2-60, 3-V, 5: 1-b 2-c 3-a, 6-precipitación, 7-d»), también si se salta alguna pregunta, si el renglón se cortó en
dos o si va pegada al título (`_corrida`). Solo vale si cada respuesta le sirve a SU pregunta.
"""

import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import completar_documento
import ordenar_documento
from answer_matching import numero_en_palabras
from mark_resolver import _Line, _anchors, _find_anchor, _lines, _norm, etiquetas_en_documento
from modelo import SIN_RESPUESTA

logger = logging.getLogger(__name__)

_TF = {**{x: "Verdadero" for x in ("v", "verdadero", "verdadera", "cierto", "cierta", "c", "correcto", "correcta", "true", "t",
                                   "sí", "si", "✓", "✔", "✅", "☑")},
       **{x: "Falso" for x in ("f", "falso", "falsa", "incorrecto", "incorrecta", "false", "i", "no", "✗", "✘", "✖", "❌")}}
_PALABRA_VF = re.compile(r"\(?(verdader[oa]|fals[oa]|ciert[oa]|(?:in)?correct[oa]|true|false|[VFvfCcTtIi✓✔✅☑✗✘✖❌])\)?(?![\w])", re.IGNORECASE)

_RESPUESTA_DEBAJO = re.compile(
    r"^\s*(?:respuestas?(?:\s+(?:correctas?|esperadas?|modelo))?|(?:la\s)?opci[oó]n\s+correcta|alternativa\s+correcta|resp\.?|rpta?\.?|rta\.?|correcta|ans(?:wer)?|clave|soluci[oó]n|correct\s+answer|r)"
    r"\s*(?:[:=\-–]|→|->|=>|➜|➡)\s*(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
_ORDEN_DEBAJO = re.compile(r"^\s{0,12}(?:el\s|la\s)?(?:orden|secuencia)(?:\s(?:correct[oa]|l[oó]gic[oa]))?(?:\ses)?(?:\s{0,3}[:=]|(?<=\ses))\s{0,6}(?P<v>\S.{0,2000})$", re.IGNORECASE)
_SOLO_ROTULO_RESPUESTA = re.compile(r"^\s{0,12}respuestas?(?:\s+correctas?)?\s{0,3}:\s{0,9}$", re.IGNORECASE)
_CALIFICABLES = ("multichoice", "truefalse", "matching", "cloze", "shortanswer", "numerical", "ordering")
_CON_PAREJAS = ("matching", "ordering")            # su respuesta puede ser «1-c, 2-a, 3-b»: esos números no son de otras preguntas
_TITULO_CLAVE = re.compile(
    r"^\s*(?:clave(?:\s+de\s+respuestas?)?|claves?|respuestas(?:\s+correctas)?|hoja\s+de\s+respuestas|solucionario"
    r"|(?:ciert|verdader|fals)[oa]s(?=\s{0,3}[:=]\s{0,3}\d)"
    r"|correcci[oó]n(?=\s{0,3}(?:\(|:|$|del?\s(?:la\s)?(?:examen|cuestionario|quiz|parcial|prueba|evaluaci[oó]n)))"
    r"|soluci[oó]n(?:es)?|pauta(?:\s+de\s+(?:correcci[oó]n|evaluaci[oó]n))?|respuestario|answer\s*key|answers?"
    r"|gu[ií]a\s+de\s+(?:respuestas?|correcci[oó]n|calificaci[oó]n)|gabarito|clave\s+del?\s+(?:docente|profesor|correcci[oó]n)"
    r"|tabla\s+de\s+respuestas|plantilla\s+de\s+(?:correcci[oó]n|respuestas))\b(?:\s*:)?\s*(?P<resto>(?:(?!\s).*)?)$",
    re.IGNORECASE)
# «1-B», «1. b», «1) (c)», «1: V», «1 B» (separado solo por espacios: así sale una tabla de un PDF).
_ENTRADA = re.compile(
    r"(?<![\d\w])(?P<n>\d{1,3})\s*(?:[-.):=–]\s*|(?<=\s))(?P<v>\(?[A-Ha-h]\)?(?![\w])|verdadero|falso|cierto|[VFvf](?![\w]))",
    re.IGNORECASE)
_PAR = re.compile(r"(\d{1,2})\s*(?:[-–:=.)]|→|->|=>|⇒)?\s*([A-Za-z])(?![\w])")
# Un renglón de la clave con un valor libre: «12. Evaporación», «Pregunta 30: 90».
_ENTRADA_RENGLON = re.compile(r"^\s*(?:(?:pregunta|p|q|r|[ií]tem|question)\s?)?(?P<n>\d{1,3})(?:[ ]*(?:\.-|[.):\-–])\s*|[ ]*\t\s*)(?P<v>\S(?:.*\S)?)\s*$",
                              re.IGNORECASE)
# El renglón de un pareo en la clave: «5. 1-c, 2-a» o, copiado de una tabla, «5<tab>1-c 2-a» (sin signo detrás del 5).
_ENTRADA_PAREO = re.compile(r"^\s*(?:pregunta\s*)?(?P<n>\d{1,3})\s*(?:[.):\-–]\s*|(?<=\s))(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
_ABIERTA = re.compile(r"respuesta\s+abierta|r[uú]brica|se\s+califica", re.IGNORECASE)
_NUMERO = re.compile(r"[-−]?\d+(?:[.,]\d+)?")
_NUMERO_CON_UNIDAD = re.compile(r"(?:[=≈~]\s?)?(?:\$\s?)?(?P<n>[-−]?\d+(?:[.,]\d+)?)(?:\s?[^\W\d_°%$][^\d+*=^]{0,30}|\s?[°%$€][^\d+*=^]{0,12})?")


_ENTRE = ("[]", "«»", '""', "“”", "‘’", "''", "``")


def _valor(v: str) -> str:
    v = v.strip()
    while len(v) > 2 and (v[0] == "(" and v[-1] == ")" and "(" not in v[1:-1] or v[0] + v[-1] in _ENTRE and len(v) <= 40):
        v = v[1:-1].strip()
    return v[:-1] if len(v) == 2 and v[1] == ")" else v


# Lo que decora un título o una respuesta en lo que escribe el chat de una IA: «✅ Clave», «📝 I. …», «1️⃣».
_ADORNO = re.compile(r"^[\s\u200d\ufe0f\u2190-\u21ff\u2300-\u23ff\u25a0-\u27bf\u2900-\u2bff\U0001f000-\U0001faff]+")
_ADORNO_FINAL = re.compile(r"[\u200d\ufe0f\u2600-\u27bf\U0001f000-\U0001faff]+\s{0,9}$")
_TECLA = re.compile(r"(\d)\ufe0f?\u20e3")


_CIRCULO = re.compile(r"[\u2460-\u2473]")


def _sin_adornos(t: str) -> str:
    """El renglón sin los emojis ni las viñetas de los bordes («✅ Clave de respuestas» → «Clave de respuestas»)."""
    if "\u20e3" in t:                                             # «1️⃣ ✅ b) Júpiter»
        t = _TECLA.sub(r"\1.", t)
        t = re.sub(r"^(\s{0,9}\d\.)\s{0,3}[\u2705\u2714\u2611]\ufe0f?\s{0,3}(?=\(?[A-Ha-h][.)])", r"\1 ", t)
    if _CIRCULO.search(t):                                        # «①b ②a»
        t = _CIRCULO.sub(lambda m: f" {ord(m.group()) - 0x245f}. ", t).lstrip()
    sin = _ADORNO.sub("", re.sub(r"^\s{0,4}>\s?(?=\S)", "", t))
    corto = _ADORNO_FINAL.sub("", sin).rstrip() if "\t" not in sin else sin      # en una fila de tabla, un «✓» al final contesta
    return corto if re.search(r"\w", corto) and not re.search(r"[.)\-:]$", corto) else sin if re.search(r"\w", sin) else t


_PORQUE = re.compile(r"(?:porque|ya\s+que|pues|debido|dado\s+que|puesto\s+que|es\s+la\s+correcta)\b", re.IGNORECASE)
_LA_OPCION = re.compile(r"^(?:la\s+)?(?:respuesta|opci[oó]n|letra|inciso|literal|alternativa)\s+(?:correcta\s+es\s+)?(?:la\s+)?(?=\(?[A-Ha-h]\b)", re.IGNORECASE)


def _del_mismo(texto: str, opcion: str) -> bool:
    """¿El texto de la clave es el de esa opción, aunque venga recortado o con una explicación detrás?"""
    if texto == opcion:
        return True
    corto, largo = sorted((re.sub(r"[^\w%+*=<>/]+", " ", x).strip() for x in (texto, opcion)), key=len)
    if len(corto) >= 3 and (" " + largo + " ").startswith(" " + corto + " "):
        return True
    a, b = set(re.findall(r"\w{3,}", texto)), set(re.findall(r"\w{3,}", opcion))
    return len(a) >= 3 and len(b) >= 3 and len(a & b) >= 0.6 * max(len(a), len(b))


def _opcion(q: Dict[str, Any], valor: str, exacta: bool = False) -> Optional[int]:
    """Índice (base 0, en el orden de las letras) de la opción que nombra `valor`: su letra, su texto o las dos cosas. Con
    `exacta`, el texto tiene que ser el de la opción, sin recortes ni explicaciones."""
    opciones: Dict[str, str] = q["data"].get("options") or {}
    orden = sorted(opciones)
    textos = [_norm(opciones[L]) for L in orden]
    v = _LA_OPCION.sub("", _valor(valor))
    nv = _norm(v)
    m = re.fullmatch(r"\(?([A-Ha-h])\)?[.)]?", v)
    if m:
        return orden.index(m.group(1).upper()) if m.group(1).upper() in orden else None
    iguales = [i for i, t in enumerate(textos) if t and t == nv]
    if iguales:
        return iguales[0] if len(iguales) == 1 else None      # el texto exacto de una opción («A favor»)
    m = re.fullmatch(r"\(?([A-Ha-h])(?P<signo>\)?\s*(?:[.)\-:–—=]|→)|\))?\s*(?P<texto>\S.*)", v)
    if m and (m.group("signo") or v[len(m.group(1)):len(m.group(1)) + 1].isspace()):
        letra = m.group(1).upper()
        texto = _norm(_valor(m.group("texto")))
        if letra in orden:
            suya = orden.index(letra)
            if texto in textos and texto != textos[suya]:
                return None                                    # «b) Marte» cuando la b es «Júpiter»: no cuadra, no se adivina
            if exacta:
                return suya if texto == textos[suya] else None
            if _del_mismo(texto, textos[suya]) or m.group("signo") and _PORQUE.match(m.group("texto")):
                return suya
            dichas = [i for i, t in enumerate(textos) if len(t) >= 4 and f" {t} " in f" {_norm(re.sub(r'[^\w%]+', ' ', texto))} "]
            if m.group("signo") and dichas == [suya]:
                return suya                                    # «d. El nitrógeno es el 78 %»
            if m.group("signo"):
                return None
        elif m.group("signo"):
            return None
    if exacta:
        return None
    # El texto de la opción y detrás una explicación («Júpiter, porque es…»): la más larga que calce.
    calzan = [i for i, t in enumerate(textos) if len(t) >= 3 and re.match(re.escape(t) + r"\s*[.,;:(\-–—]", nv)]
    calzan.sort(key=lambda i: -len(textos[i]))
    return calzan[0] if calzan and (len(calzan) == 1 or len(textos[calzan[0]]) > len(textos[calzan[1]])) else None


def _opciones(q: Dict[str, Any], valor: str) -> Optional[Tuple[int, ...]]:
    """Una o varias opciones («b», «b) POST / c) DELETE», «B, D»): sus índices, o None si alguna no cuadra."""
    una = _opcion(q, valor, exacta=True)
    if una is not None:
        return (una,)
    partes = [p for p in re.split(r"(?:(?<!\s)\s+)?(?:/|,|;|\||\by\b)\s*", _valor(valor)) if p.strip()]
    idx = [_opcion(q, p, exacta=True) for p in partes]
    if len(partes) >= 2 and all(i is not None for i in idx) and len(set(idx)) == len(idx):
        return tuple(sorted(idx))
    una = _opcion(q, valor)
    return None if una is None else (una,)


def _aplicar(q: Dict[str, Any], answer_key: Dict[Any, Dict[str, Any]], valor: Any) -> bool:
    entrada = answer_key.setdefault(q["num"], {"type": q["type"]})
    if entrada.get("from_key"):
        return False
    if q["type"] == "multichoice":
        opciones = q["data"].get("options") or {}
        orden = sorted(opciones)
        entrada["answer"] = " | ".join(opciones[orden[i]] for i in valor)
        entrada["correct_idx"] = list(valor)
    elif q["type"] == "truefalse":
        entrada["answer"] = valor
    elif q["type"] in ("shortanswer", "numerical"):
        if q["type"] == "shortanswer":
            partes = completar_documento.como_completar(q, valor)
            if partes:                             # «(a) París; (b) Roma» de «La capital de Francia es (a) y la de Italia, (b)»
                q["type"], entrada["type"] = "cloze", "cloze"
                q["data"]["text"] = q["data"].pop("stem")
                completar_documento.escribir(q, entrada, partes)
                entrada["from_key"] = True
                return True
        # La clave manda. Si dice lo mismo que ya leyó la IA (con una nota, o como una de sus alternativas), queda lo leído.
        valor = valor.replace(completar_documento.CELDA, " ")
        previa = _norm(entrada.get("answer"))
        if q["type"] == "numerical" and not _NUMERO.fullmatch(previa):
            previa = ""                            # «x = 4»: en una numérica solo vale el número
        if not previa or previa == _norm(SIN_RESPUESTA) or _norm(_NOTA.sub(" ", str(entrada["answer"]))) == _norm(valor) or not (f" {previa} " in f" {_norm(valor)} " or f" {_norm(valor)} " in f" {previa} "):
            entrada["answer"] = valor
    elif q["type"] == "matching":
        entrada["answer"] = "; ".join(f"{k}-{v}" for k, v in valor.items())
        entrada["pairs"] = dict(valor)
    elif q["type"] == "ordering":
        ordenar_documento.poner(entrada, valor)
    elif q["type"] == "cloze":
        if not completar_documento.respuestas(q, entrada, valor):
            return False
    else:
        return False
    entrada["from_key"] = True
    q["data"].pop("answer_from_marks", None)
    return True


_PAR_AL_REVES = re.compile(r"(?<![\w])([A-Za-z])\s{0,3}(?:[-–:=.)]|→|->|=>|⇒)\s{0,3}(\d{1,2})(?![\w])")


# Lo que detrás del número no es una unidad: lo multiplica («3 millones», «2π»), lo parte («3 cuartos») o es una incógnita («2x»).
_NO_ES_UNIDAD = re.compile(r"(?:mil(?:es)?|millar(?:es)?|(?:mi|bi|tri)ll[oó]n(?:es)?|decenas?|docenas?|centenas?|cientos?|pares|medi[oa]s?|tercios?|cuart[oa]s?|quint[oa]s?"
                           r"|sext[oa]s?|s[eé]ptim[oa]s?|octav[oa]s?|noven[oa]s?|d[eé]cim[oa]s?|cent[eé]sim[oa]s?|mil[eé]sim[oa]s?|ra[ií]z|ra[ií]ces|sqrt|elevado|por(?!\s{1,3}ciento)|y|o|e|x|z|pi)\b|π|√", re.IGNORECASE)
_OTRA_IGUALDAD = re.compile(r"(?:[,;]|\s[yoe])\s{0,3}[^\W\d_]\w{0,8}\s?=")


def numero_con_unidad(valor: str) -> Optional[str]:
    """«75 km/h», «x = 4», «v = d / t = 150 / 2 = 75 km/h», «25 %» → el número; None si no es eso («treinta y dos»)."""
    v = _valor(valor).rstrip(".")
    if len(v) > 200 or _OTRA_IGUALDAD.search(v):
        return None                                    # «x = 4, y = 3»: son dos respuestas
    if "=" in v and v.count("=") <= 8 and re.search(r"\d", v.rsplit("=", 1)[1]):
        v = v.rsplit("=", 1)[1].strip()
    m = _NUMERO_CON_UNIDAD.fullmatch(v) if len(v) <= 80 else None
    if not m or _NO_ES_UNIDAD.match(v[m.end("n"):].lstrip()):
        return None
    return m.group("n").replace("−", "-")


def _interpretar(q: Dict[str, Any], valor: str, resto_de_linea: str = "") -> Any:
    """El valor de la clave para esta pregunta (índice, «Verdadero»/«Falso» o parejas), o None si no le sirve."""
    if q["type"] == "multichoice":
        return _opciones(q, valor.split("\n", 1)[0])               # debajo, por qué no son las otras
    if q["type"] == "truefalse":
        v = _valor(valor).lower().rstrip(".")
        m = _PALABRA_VF.match(v)
        return _TF.get(v) or (_TF.get(m.group(1).lower()) if m and re.match(r"\s*(?:$|[.,;:(\-–—|\x1f])", v[m.end():]) else None)
    if q["type"] == "shortanswer":
        celdas = [c for c in valor.split(completar_documento.CELDA) if re.search(r"\w", c)]
        v = _valor(completar_documento.CELDA.join(celdas) if len(celdas) > 1 else celdas[0] if celdas else valor).strip(" ,;|/")
        v = re.sub(r"^(?:espacio|blanco)\s\d{1,2}\s?[:.)=]\s{0,3}", "", v, flags=re.IGNORECASE)
        # Una letra sola no es la respuesta de una pregunta abierta: la numeración no cuadra.
        return v if (len(v) > 1 or v.isdigit()) and not _ABIERTA.search(v) else None   # «6» sí; «b» no
    if q["type"] == "numerical":
        if re.search(r"\bp(?:un)?to?s?\b", valor, re.IGNORECASE):
            return None                                                # «1. 5 puntos»: lo que vale, no lo que se contesta
        return numero_con_unidad(valor) or numero_en_palabras(_valor(valor)) or ""
    if q["type"] == "cloze":
        # Las respuestas de sus espacios, si salen exactamente las que tiene; si no, el renglón es suyo y no se usa.
        return tuple(completar_documento.por_el_texto(q, valor) or completar_documento.repartir(valor, completar_documento.cuantos(q)) or ()) or ""
    if q["type"] == "ordering":
        dichos = [x for v in dict.fromkeys((resto_de_linea, valor)) if v
                  and (x := ordenar_documento.interpretar(q, v.replace(completar_documento.CELDA, " "))) is not None]
        return next((x for x in dichos if x != ""), dichos[0] if dichos else None)
    if q["type"] == "essay":
        return ""                                  # no se usa, pero el renglón es de esa pregunta (no rompe nada)
    if q["type"] == "matching":
        col_a, col_b = q["data"].get("col_a") or {}, q["data"].get("col_b") or {}
        pares = {str(int(n)): L.lower() for n, L in _PAR.findall(resto_de_linea)}
        alreves = q.get("_rotulos_al_reves")
        if alreves and not pares and (hallados := _PAR_AL_REVES.findall(resto_de_linea)):
            # «A-3, B-1»: la columna A lleva letras y la B números.
            pares = {alreves[0].get(L.upper(), "?"): alreves[1].get(int(n), "?") for L, n in hallados}
            return dict(sorted(pares.items())) if set(pares) == set(col_a) and "?" not in pares.values() \
                and len(set(pares.values())) == len(pares) == len(hallados) else ""
        # La letra de la clave es la que el docente le puso al ítem en el documento: si se encuentran, se traduce
        # a la letra interna (la IA pudo ordenar la columna B de otra forma).
        rotulos = q.get("_rotulos_b")
        if rotulos:
            pares = {n: rotulos.get(L.upper(), "?") for n, L in pares.items()}
        if pares and set(pares) == set(col_a) and all(L in col_b for L in pares.values()) \
                and len(set(pares.values())) == len(pares):
            return dict(sorted(pares.items(), key=lambda kv: int(kv[0])))
        # Parejas que no se pudieron leer («1fic», o de más o de menos): esta no se usa, pero el renglón sí es de un
        # emparejamiento (no indica que la numeración esté corrida).
        return "" if re.search(r"\d", resto_de_linea) else None
    return None


_LETRA_Y_VALOR = re.compile(r"^\s{0,12}[(\[]?[a-tA-T]\s?[)\].:]\s{0,4}\S")
_SUBRENGLON = re.compile(r"^\s{0,12}[(\[]?(?P<l>[a-tA-T]|\d{1,2})\s?[)\].:]\s{0,4}(?P<v>\S.*)$")
_EN_BLANCO = re.compile(r"_{3,}|…{2,}|\.{5,}")


def _tantas_como_preguntas(lines, desde: int, hasta: int, preguntas: int) -> bool:
    n = 0
    while desde + n < hasta and (m := _SUBRENGLON.match(lines[desde + n].plain)) and m.group("l") == str(n + 1):
        n += 1
    return n >= preguntas


_RESPUESTA_AL_FINAL = re.compile(r"(?<=\S)\s{1,3}\*{0,2}[(\[]\s{0,2}(?:respuesta(?:\scorrecta)?|resp\.?|rpta\.?|rta\.?|clave|answer|r)\s{0,2}[:=]\s{0,2}"
                                 r"(?P<v>[^()\[\]\n]{1,120}\)?)[)\]]\*{0,2}\s{0,2}\.?\s{0,2}$", re.IGNORECASE)


def _debajo(questions, answer_key, lines) -> int:
    """«Respuesta: b» entre el enunciado de una pregunta y el de la siguiente."""
    anclas = _anchors(questions, lines)
    aplicadas = 0
    saltadas = {}
    for i, _n, j, _s in reversed(_numeros_perdidos(lines, questions, anclas, _numeros_impresos(lines, questions, anclas, 0), [])):
        saltadas[i] = j                            # donde empieza la pregunta que la IA se saltó
    for i, q in enumerate(questions):
        if q.get("type") not in _CALIFICABLES or anclas[i] is None:
            continue
        lo = anclas[i] + 1
        hi = next((a for a in anclas[i + 1:] if a is not None and a >= lo), min(len(lines), lo + 25))
        valores, donde = [], []
        # Si a la pregunta que sigue no se le encontró el renglón, su respuesta quedaría en este tramo: hasta su número.
        siguiente_perdida = i + 1 < len(questions) and anclas[i + 1] is None
        for j in range(lo - 1, hi):
            texto = lines[j].plain
            if j < lo and not _RESPUESTA_AL_FINAL.search(texto):
                continue
            if texto[:1] in "([" and texto[1:2] in "RrCc" and texto.rstrip()[-1:] in ")]":
                texto = texto.strip()[1:-1]                    # «(Respuesta: b)»
            if siguiente_perdida and q.get("type") != "matching" and _NUM_AL_INICIO.match(texto):
                break
            if _titulo(texto) is not None and not _RESPUESTA_DEBAJO.match(texto):
                m = _SOLO_ROTULO_RESPUESTA.match(texto)
                if not m or q.get("type") not in ("cloze", "matching"):
                    if m:
                        continue
                    break                          # empieza la clave del final
            m = _RESPUESTA_AL_FINAL.search(texto)
            if m:
                x = _interpretar(q, _valor_corto(q, m.group("v")), m.group("v"))
                if x not in (None, "") and x not in valores:
                    valores.append(x)
                    donde.append(j)
                continue
            m = _RESPUESTA_DEBAJO.match(texto) or _SOLO_ROTULO_RESPUESTA.match(texto) or q["type"] == "ordering" and _ORDEN_DEBAJO.match(texto)
            if not m:
                continue
            v = m.groupdict().get("v") or ""
            if q.get("type") in ("cloze", "matching"):
                # «Respuestas:» y debajo «a) París», «b) Roma» o «1-B», «2-C».
                k = j + 1
                if not v and q["type"] == "cloze" and len(questions) > 1 and _tantas_como_preguntas(lines, k, hi, len(questions)):
                    break                          # «Respuestas:» y debajo «1. París», «2. mercurio»: es la clave de todas
                hijo = _SUBRENGLON if not v and not siguiente_perdida else _LETRA_Y_VALOR
                while k < hi and (hijo.match(lines[k].plain) or q["type"] == "matching" and _PAR.match(lines[k].plain)):
                    v, k = f"{v}\n{lines[k].plain.strip()}" if v else lines[k].plain.strip(), k + 1
            if not v or _EN_BLANCO.search(v):
                continue                           # «Respuesta: ______»: el renglón para contestar
            x = _interpretar(q, _valor_corto(q, v), v)
            if x not in (None, "") and x not in valores:
                valores.append(x)
                donde.append(j)
        if len(valores) > 1 and i in saltadas:
            valores = [x for x, j in zip(valores, donde) if j < saltadas[i]]
        if len(valores) == 1 and _aplicar(q, answer_key, valores[0]):
            aplicadas += 1
            campo = "text" if q["type"] == "cloze" else "stem"
            if isinstance(q["data"].get(campo), str):              # el estudiante la vería en el enunciado
                q["data"][campo] = _RESPUESTA_AL_FINAL.sub("", q["data"][campo]).rstrip()
    return aplicadas


def _solo_entradas(texto: str) -> bool:
    """¿El renglón es SOLO clave («1-B, 2-C; 3. a»)? Un enunciado («3. A partir de…») no lo es."""
    resto = re.sub(r"(?<=\s)y(?=\s)", " ", _ENTRADA.sub(" ", texto))
    return bool(_ENTRADA.search(texto)) and not re.search(r"[^\W_]", resto) and len(re.sub(r"[\s,;|/.]+", "", resto)) <= 2


def _solo_valores_cortos(texto: str) -> bool:
    """«1. 5, 2. 7, 3. 25»: tres respuestas o más, seguidas desde la 1, y cada una un número, una letra o V/F (con palabras
    podría ser cualquier frase). Que el número sirva para SU pregunta lo comprueba después quien aplica la clave."""
    entradas = _entradas_de(texto)
    return len(entradas) >= 3 and [n for n, _ in entradas] == list(range(1, len(entradas) + 1)) \
        and all(_NUMERO.fullmatch(_valor(v)) or re.fullmatch(r"[A-Ha-h]", _valor(v)) or _valor(v).lower() in _TF for _, v in entradas)


def es_despedida(texto: str) -> bool:
    """«¿Quieres que lo convierta a Word?»: el chat hablando, no una pregunta del examen."""
    return bool(_DESPEDIDA.match(texto))


_DE_LA_PARTE = re.compile(r"^(?:de\s(?:la\s)?|del\s|[:\-–—]\s?)?(?P<p>(?:parte|secci[oó]n|bloque)\s(?:[IVX]{1,5}|[A-F]|\d{1,2})(?![\w]).*)$", re.IGNORECASE)
_VF_POR_LISTAS = re.compile(r"^\s{0,9}(?:respuestas\s)?(?P<v>ciertas|verdaderas|falsas|ciertos|verdaderos|falsos|true|false)\s{0,3}[:=]\s{0,3}"
                            r"(?P<n>\d{1,3}(?:\s{0,3}(?:,|;|\by\b|\band\b)\s{0,3}\d{1,3}){0,99})\s{0,3}\.?\s{0,9}$", re.IGNORECASE)
# «B A D», «B, A, D, V»: las respuestas seguidas, sin número. Solo valen si son tantas como preguntas.
_SOLO_LETRAS = re.compile(r"\s{0,9}\(?[A-HVF]\)?(?:\s{0,3}[,;|\-–/ ]\s{0,3}\(?[A-HVF]\)?){2,150}\s{0,3}\.?\s{0,9}", re.IGNORECASE)
# El chat se despide después de la clave («Si quieres, puedo: 1. Agregar más preguntas»): ya no es clave.
_DESPEDIDA = re.compile(r"^\s{0,9}(?:si\s(?:quieres|deseas|prefieres|necesitas|lo\sdeseas)|¿?\s?(?:quieres|deseas|te\sgustar[ií]a|prefieres|necesitas)\b|puedo\s|tambi[eé]n\spuedo"
                        r"|av[ií]same|d[eé]jame\ssaber|espero\sque|would\syou\slike|if\syou(?:'d|’d|\swould)?\s(?:like|want)|let\sme\sknow|i\scan\salso|do\syou\swant)", re.IGNORECASE)


def _titulo(texto: str) -> Optional[str]:
    """Si el renglón es el título de la clave, lo que trae detrás (quizá la clave misma: «Clave: 1-B, 2-C»)."""
    m = _TITULO_CLAVE.match(texto)
    if not m or len(texto) > 90 or texto.rstrip().endswith("?"):
        return None
    resto = re.sub(r"\([^)]*\)", " ", m.group("resto")).strip(" :.-—–")
    parte = _DE_LA_PARTE.match(resto)
    if parte:
        return parte.group("p")                    # «Respuestas de la parte 1: 1-b, 2-a»: lo lee quien arma las secciones
    if _VF_POR_LISTAS.match(texto):
        return texto.strip()                       # «Verdaderas: 1, 3»
    if _SOLO_LETRAS.fullmatch(resto):
        return resto                               # «RESPUESTAS: B A D»
    if resto and not _solo_entradas(resto) and not _solo_valores_cortos(resto):
        # «CLAVE OFICIAL — USO EXCLUSIVO DEL DOCENTE»: un título con más palabras, pero sin instrucciones («:»)
        # ni nada que parezca una pregunta.
        if ":" in m.group("resto") or len(resto) > 60:
            return None
        return ""
    return resto


def _renglones_de_la_clave(lines, por_num=None) -> List[Tuple[int, str]]:
    """(número, valor) de la clave del final. Tras un título, cada renglón «N. valor» (o varios «1-B, 2-C» en uno);
    los demás (secciones, encabezados de página) se saltan. Si un «valor» es una pregunta («¿…?»), lo de debajo del
    título no era una clave («Respuestas cortas: conteste…» y luego las preguntas). Con varios títulos, el que trae
    más entradas."""
    mejor: List[Tuple[int, str]] = []
    for i, ln in enumerate(lines):
        primera = _titulo(ln.plain)
        if not primera:
            corrida = _corrida_tras_el_titulo(lines, i, por_num or {})
            primera = primera if corrida is None else corrida
        if primera is None:
            continue
        entradas: List[Tuple[int, str]] = []
        valida = True
        textos = ([primera] if primera else []) + [x.plain for x in lines[i + 1:]]
        k = -1
        while k + 1 < len(textos):
            k += 1
            texto = textos[k]
            if _titulo(texto) is not None and entradas:
                break                              # otra clave más abajo: se mide aparte
            seguidas, usados = _corrida_de_renglones(textos, k, por_num or {})
            if seguidas:
                entradas += seguidas
                k += usados - 1
                continue
            m = _ENTRADA_PAREO.match(texto)
            if m and (por_num or {}).get(int(m.group("n")), {}).get("type") in _CON_PAREJAS and _PAR.search(m.group("v")):
                entradas.append((int(m.group("n")), m.group("v")))     # «5. 1-c, 2-a, 3-b»: las parejas de la 5
                continue
            if _solo_entradas(texto):
                entradas += [(int(m.group("n")), m.group("v")) for m in _ENTRADA.finditer(texto)]
                continue
            varias = _entradas_de(texto)                  # «4-462, 5-870, 6-972»: varias respuestas en un renglón
            if len(varias) >= 2 and all(b[0] == a[0] + 1 for a, b in zip(varias, varias[1:])):
                entradas += varias
                continue
            m = _ENTRADA_RENGLON.match(texto)
            if m:
                if "?" in m.group("v") or "¿" in m.group("v"):
                    valida = False
                    break
                if _sigue_otra(int(m.group("n")), m.group("v")) and _tipo_en(por_num, m) == "shortanswer":
                    valida = False                 # «1. lluvia, 2. b, 3. …» que no cuadró: no es la respuesta de la 1
                    break
                entradas.append((int(m.group("n")), m.group("v")))
        if valida and len(entradas) > len(mejor):
            mejor = entradas
    return mejor


def _tipo_en(por_num, m) -> Optional[str]:
    return (por_num or {}).get(int(m.group("n")), {}).get("type")


def _sigue_otra(n: int, valor: str) -> bool:
    """¿Dentro del valor de la pregunta `n` empieza la siguiente («lluvia, 2-b»)?"""
    return any(int(m.group(1)) == n + 1 and m.start() > 0 for m in _MARCA_CORRIDA.finditer(valor[:_MAX_CORRIDA]))


# ── Toda la clave en un renglón (3.31) ───────────────────────────────────────────────────────────────────────────
# El número de una entrada y su signo. Detrás puede venir otro dígito («4-60», «7-1-b 2-c»): qué número es de verdad el
# de una pregunta lo decide `_corrida`, que sabe cuántas hay y de qué tipo son.
_MARCA_CORRIDA = re.compile(r"(?<![\w.])(\d{1,3})\s{0,3}(?:[-–—.):=]|→|->|=>)\s{0,3}")
_PAR_SEGUIDO = re.compile(r"[\s,;|/()\[\]]{0,6}(\d{1,2})\s{0,3}(?:[-–:=.)]|→|->|=>|⇒)?\s{0,3}([A-Za-z])(?![\w])")
_MAX_CORRIDA = 4_000            # caracteres de un renglón que se mira como clave corrida
_MAX_CORTES = 4                 # en cuántos renglones pudo quedar partida


def _cuantas_parejas(q: Dict[str, Any]) -> int:
    return len(q["data"].get("items" if q["type"] == "ordering" else "col_a") or {})


def _leer_parejas(t: str, desde: int, cuantas: int) -> Tuple[int, int]:
    """(dónde terminan, cuántas) de las parejas «1-b 2-c 3-a» que empiezan en `desde`, en orden y como mucho `cuantas`."""
    pos, halladas = desde, 0
    while halladas < cuantas:
        m = _PAR_SEGUIDO.match(t, pos)
        if not m or int(m.group(1)) != halladas + 1:
            break
        pos, halladas = m.end(), halladas + 1
    while pos < len(t) and t[pos] in ")] ":
        pos += 1
    return pos, halladas


def _corrida(texto: str, por_num: Dict[int, Dict[str, Any]]) -> List[Tuple[int, str]]:
    """[(número, valor)] si TODO el renglón es clave de este examen: los números van de menor a mayor, son de preguntas que
    existen y cada valor le sirve a la suya. Si algo no cuadra, [] (lo leen, o no, las reglas de siempre)."""
    if not por_num or len(texto) > _MAX_CORRIDA or "¿" in texto or "?" in texto:
        return []
    # Una nota entre paréntesis («2-F (es falsa porque…)») se borra sin mover lo demás; «(1-b, 2-c)» son parejas.
    t = _NOTA.sub(lambda m: m.group() if _leer_parejas(m.group(), 1, 2)[1] == 2 else " " * len(m.group()), texto)
    marcas = list(_MARCA_CORRIDA.finditer(t))
    if len(marcas) < 2 or re.sub(r"[\s,;|:.\-–—]+", "", t[:marcas[0].start()]):
        return []
    # Las parejas de cada emparejamiento, para no confundir sus números con los de las preguntas: {marca: dónde acaban}.
    parejas: Dict[int, int] = {}
    # Un número pegado al signo de otro («8-4.1», «7-1-b») o con decimales («son 4.1») tampoco es el de una pregunta.
    dentro = {m.start() for i, m in enumerate(marcas)
              if i and m.start() == marcas[i - 1].end() or m.group().endswith(".") and t[m.end():m.end() + 1].isdigit()}
    for m in marcas:
        q = por_num.get(int(m.group(1))) or {}
        if q.get("type") not in _CON_PAREJAS or m.start() in dentro:
            continue
        cuantas = _cuantas_parejas(q)
        fin, halladas = _leer_parejas(t, m.end(), cuantas)
        dentro |= {x.start() for x in marcas if m.end() <= x.start() < fin}
        if halladas == cuantas:
            parejas[m.start()] = fin
    lugares: Dict[int, List[int]] = {}
    for m in marcas:
        if m.start() not in dentro:
            lugares.setdefault(int(m.group(1)), []).append(m.start())
    tomadas: List[Tuple[int, int, int]] = []         # (número, dónde empieza su marca, dónde empieza su valor)
    libre = 0                                        # antes de aquí, un número es parte del valor
    otra_pareja: Optional[int] = None                # el número que tendría una pareja más de la pregunta anterior
    for m in marcas:
        n = int(m.group(1))
        if m.start() < libre or m.start() in dentro:
            continue
        if tomadas:
            siguiente = tomadas[-1][0] + 1
            if n < siguiente or n > siguiente and any(x > m.start() for x in lugares.get(siguiente, ())):
                continue                             # un número dentro de la respuesta: la siguiente viene más adelante
            if n != siguiente and t[m.start() - 1] == "," and t[m.start() - 2].isdigit():
                continue                             # los decimales de «12,5»
            if n == otra_pareja and _PAR_SEGUIDO.match(t, m.start()):
                # «3: 1-b 2-c 3-a 4-d, 4-V»: ¿la «4» es una pareja que la IA perdió o la pregunta 4? No se adivina.
                hasta = min((x for x in lugares.get(n + 1, ()) if x > m.start()), default=len(t))
                if n != siguiente or sum(1 for x in lugares.get(n, ()) if m.start() <= x < hasta) > 1:
                    return []
        q = por_num.get(n)
        if q is None:
            return []
        tomadas.append((n, m.start(), m.end()))
        libre, otra_pareja = m.end() + 1, None
        if q.get("type") in _CON_PAREJAS:
            cuantas = _cuantas_parejas(q)
            if m.start() in parejas:
                libre, otra_pareja = parejas[m.start()], cuantas + 1
            elif n <= cuantas and q["type"] == "matching":
                return []                            # no se sabe dónde acaban sus parejas y empieza la siguiente
    if len(tomadas) < 2:
        return []
    salida = []
    for k, (n, _ini, desde) in enumerate(tomadas):
        q = por_num[n]
        valor = t[desde:tomadas[k + 1][1] if k + 1 < len(tomadas) else len(t)].strip(" \t\n,;|/")
        if valor.endswith(".") and valor.count(".") == 1:
            valor = valor[:-1].rstrip()
        if q.get("type") != "matching":
            valor = _valor_corto(q, valor)
        if not valor:
            return []
        if _interpretar(q, valor, valor) is None:
            if q.get("type") != "matching":
                return []
            continue                                 # «5-BCA»: no se entienden sus parejas, pero las demás sí valen
        salida.append((n, valor))
    return salida


def _corrida_de_renglones(textos: List[str], k: int, por_num: Dict[int, Dict[str, Any]]) -> Tuple[List[Tuple[int, str]], int]:
    """(entradas, cuántos renglones ocupan) de la clave corrida que empieza en `textos[k]`, aunque el PDF o el TXT la
    hayan cortado en varios renglones («…, 7: 1-b 2-c» / «3-a, 8-lluvia»)."""
    if len(textos[k]) > _MAX_CORRIDA or len(_MARCA_CORRIDA.findall(textos[k])) < 2:
        return [], 0
    junto = textos[k]
    mejor: List[Tuple[int, str]] = []
    usados = 0
    for n in range(1, _MAX_CORTES + 1):
        entradas = _corrida(junto, por_num)
        if len(entradas) > len(mejor) or entradas and _a_medias(mejor, por_num) and not _a_medias(entradas, por_num):
            mejor, usados = entradas, n
        siguiente = textos[k + n] if k + n < len(textos) else ""
        # Ya está entera si lo que sigue es otro renglón de la clave («7-V, 8-F») y a la última no le falta nada.
        if not siguiente or len(junto) > _MAX_CORRIDA \
                or mejor and not _a_medias(mejor, por_num) and siguiente.lstrip()[:1].isdigit():
            break
        junto += " " + siguiente
    return mejor, usados


def _a_medias(entradas: List[Tuple[int, str]], por_num: Dict[int, Dict[str, Any]]) -> bool:
    """¿La última es un emparejamiento al que le faltan parejas? El renglón se cortó ahí."""
    if not entradas:
        return False
    q = por_num[entradas[-1][0]]
    return q.get("type") == "matching" and not isinstance(_interpretar(q, "", entradas[-1][1]), dict)


def _corrida_tras_el_titulo(lines, i: int, por_num: Dict[int, Dict[str, Any]]) -> Optional[str]:
    """«Clave: 1-b, 2-60, 3-lluvia…»: lo que sigue al título, si es una clave corrida de este examen (3 entradas o más)."""
    texto = lines[i].plain
    if len(texto) > _MAX_CORRIDA:
        return None
    m = _TITULO_CLAVE.match(texto)
    resto = m.group("resto").strip(" :.-—–") if m else ""
    if not resto[:1].isdigit():
        return None
    entradas, _usados = _corrida_de_renglones([resto] + [x.plain for x in lines[i + 1:i + _MAX_CORTES]], 0, por_num)
    return resto if len(entradas) >= 3 else None


def renglones_con_la_clave(textos: List[str], preguntas: set) -> set:
    """Los índices de los renglones que son la clave de respuestas del documento (o su título), para no tomarlos por
    preguntas que la IA se saltó (imagenes.candidatas_omitidas_numeradas). `preguntas`: los renglones donde empieza una
    pregunta que sí llegó. Un apartado de preguntas («Respuestas cortas») también parece un título: solo es la clave si
    sus números son los de preguntas que ya están o si sus renglones son respuestas sueltas («1. b», «2. F»)."""
    numeros = {int(m.group(1)) for i in preguntas if (m := _NUM_AL_INICIO.match(textos[i]))}
    clave: set = set()
    for i, t in enumerate(textos):
        if i not in preguntas and _parece_corrida(t):
            clave.add(i)
    for i, t in enumerate(textos):
        if i in preguntas or _titulo(t) is None:
            continue
        renglones: List[Tuple[int, int, str]] = []
        for j in range(i + 1, len(textos)):
            if j in preguntas or _titulo(textos[j]) is not None:
                break
            m = _ENTRADA_RENGLON.match(textos[j])
            if m:
                renglones.append((j, int(m.group("n")), m.group("v")))
        if not renglones or any("?" in v or "¿" in v for _j, _n, v in renglones):
            continue
        cortas = sum(1 for _j, _n, v in renglones if _es_valor_suelto(v))
        conocidos = sum(1 for _j, n, _v in renglones if n in numeros)
        if 2 * cortas >= len(renglones) or len(renglones) >= 2 and 2 * conocidos >= len(renglones):
            clave.add(i)
            clave |= {j for j, _n, _v in renglones}
    return clave


def _es_valor_suelto(v: str) -> bool:
    """«b», «(c)», «V», «Falso», «60», o el resto de una clave corrida («b, 2-c, 3-a»)."""
    x = _valor(v).rstrip(".")
    return bool(re.fullmatch(r"[A-Ha-h]", x) or x.lower() in _TF or _NUMERO.fullmatch(x)) or _parece_corrida("0-" + v)


def _parece_corrida(texto: str) -> bool:
    """«1-b, 2-c, 3-lluvia»: tres entradas o más, las primeras seguidas y todas cortas. No es una pregunta."""
    if len(texto) > _MAX_CORRIDA or "?" in texto or "¿" in texto:
        return False
    marcas = list(_MARCA_CORRIDA.finditer(texto))
    if len(marcas) < 3 or texto[:marcas[0].start()].strip() or int(marcas[1].group(1)) != int(marcas[0].group(1)) + 1:
        return False
    cortes = [m.start() for m in marcas[1:]] + [len(texto)]
    return all(fin - m.end() <= 40 for m, fin in zip(marcas, cortes))


def _contenido_del_examen(por_num) -> Dict[str, set]:
    """Textos de las preguntas → de dónde salen: lo que NO es una clave aunque esté en una tabla."""
    contenido: Dict[str, set] = {}

    def poner(x, origen):
        n = _norm(x)
        if len(n) >= 4:
            contenido.setdefault(n, set()).add(origen)
    for num, q in por_num.items():
        d = q.get("data") or {}
        poner(d.get("stem"), ("enunciado", num))
        for x in (d.get("options") or {}).values():
            poner(x, ("opcion", num))
        for x in [*(d.get("col_a") or {}).values(), *(d.get("col_b") or {}).values()]:
            poner(x, ("pareo", num))
    contenido["\0ordenar"] = {1 for q in por_num.values() if q.get("type") == "ordering"}
    contenido["\0enunciados"] = {x for q in por_num.values() if q.get("type") not in ("cloze", "matching")
                                 and len(x := completar_documento.letras(str((q.get("data") or {}).get("stem") or ""))) >= 12}
    return contenido


def _entradas_del_final(lines, tables, por_num) -> List[Tuple[int, Any]]:
    """(número, valor ya interpretado para su pregunta, o None si no le sirve) de la clave del final."""
    crudas: List[Tuple[int, str]] = []
    contenido = _contenido_del_examen(por_num)
    for tabla in tables or []:
        filas = [[str(c or "").strip() for c in f] for f in tabla if f]
        if _es_tabla_del_examen(filas, contenido):
            continue                       # la tabla de un pareo del propio examen no es la clave
        propias = [(n, v) for parte, n, v in _filas_verticales(_desdoblar(filas)) if parte is None]
        if len(propias) >= 3:
            crudas += propias
    crudas += _renglones_de_la_clave(lines, por_num)
    salida = []
    for n, v in crudas:
        q = por_num.get(n)
        salida.append((n, _interpretar(q, v, v) if q is not None else None))
    return salida


def _del_final(questions, answer_key, lines, tables, pages=None) -> int:
    por_num = {q["num"]: q for q in questions}
    impresos = _numeros_impresos(lines, questions, _anchors(questions, lines), 0)
    if len(set(impresos.values())) == len(questions) and None not in impresos.values() \
            and any(impresos[i] != q["num"] for i, q in enumerate(questions)) and 1 in impresos.values():
        # La IA se saltó alguna: la clave habla del número impreso, no del lugar en que quedó.
        por_num = {impresos[i]: q for i, q in enumerate(questions)}
    calificables = [q for q in questions if q.get("type") in _CALIFICABLES]
    valores: Dict[int, Any] = {}
    for n, x in _entradas_del_final(lines, tables, por_num):
        if x is None:
            return 0                               # la numeración no cuadra con las preguntas: no se toca nada
        if n in valores and valores[n] != x:
            return 0                               # el mismo número con dos valores (partes que reinician)
        valores[n] = x
    utiles = {n: x for n, x in valores.items() if x != ""}
    # Un orden que no se entiende («b, d, d, a») es de su pregunta: no cuenta en contra de las demás.
    calificables = [q for q in calificables if not (q["type"] == "ordering" and not q.get("_una_letra") and any(por_num.get(n) is q for n, x in valores.items() if x == ""))]
    if len(utiles) < min(3, len(calificables)) or len(utiles) < 2 or len(utiles) < 0.5 * len(calificables):
        return 0
    return sum(1 for n, x in utiles.items() if _aplicar(por_num[n], answer_key, x))


# ── La clave POR PARTES (3.27) ───────────────────────────────────────────────────────────────────────────────────
_ORDINALES = {"primera": 1, "segunda": 2, "tercera": 3, "cuarta": 4, "quinta": 5, "sexta": 6, "septima": 7,
              "séptima": 7, "octava": 8}
_ID_PARTE = (r"(?:(?-i:[IVX]{1,5}|[A-F]|\d{1,2})|primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava)")
# «Parte I. Selección múltiple», «Sección A: …», «BLOQUE 2», «Part 1», «Parte 3 - Cierto o falso».
_PARTE_PALABRA = re.compile(r"^\s*(?:parte|secci[oó]n|bloque|part|section)\s+(?P<id>" + _ID_PARTE + r")(?![\w])(?P<resto>.*)$",
                            re.IGNORECASE)
# «I PARTE: …», «II Parte», «Primera parte», «1ª parte».
_PARTE_DETRAS = re.compile(r"^\s*(?P<id>(?:(?-i:[IVX]{1,5}|\d{1,2})|primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava))"
                           r"(?:\s*(?:ª|º|a|era|da|ra|er))?\s+(?:parte|secci[oó]n|bloque)(?![\w])(?P<resto>.*)$", re.IGNORECASE)
# «I. Selección múltiple» (número romano y el nombre del tipo, sin la palabra «parte»).
_ROMANO_TIPO = re.compile(r"^\s*(?P<id>(?-i:[IVX]{1,4}))\s*[.):\-–—]\s+(?P<resto>\S.*)$")
# Lo que un título de parte dice además de su nombre: «(10 puntos)», «— 5 ítems, 2 pts c/u».
_SOBRE_LA_PARTE = re.compile(r"\b(?:puntos?|pts?|p|preguntas?|[ií]tems?|c/?u|cada\suna?|valor|vale|total|de|en|points?|questions?|min(?:utos)?)\b", re.IGNORECASE)
_VALOR_ROMANO = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}

_TIPOS = (
    ("cloze", re.compile(r"complet[ae]|complete|completaci[oó]n|llen[ae]\s+(?:los\s+)?(?:espacios|blancos)|rellen|espacios\s+en\s+blanco|fill\s+in"
                         r"|frases?\s+incompletas?", re.IGNORECASE)),
    ("multichoice", re.compile(r"selecci[oó]n\s+(?:m[uú]ltiple|[uú]nica|simple)|opci[oó]n(?:es)?\s+m[uú]ltiples?|alternativas|multiple[\s-]+choice"
                               r"|opci[oó]n\s+[uú]nica|m[uú]ltiple|escoja|elecci[oó]n", re.IGNORECASE)),
    ("truefalse", re.compile(r"verdadero\s*(?:o|y|/|-)\s*falso|cierto\s*(?:o|y|/|-)\s*falso|falso\s*(?:o|y|/)\s*(?:verdadero|cierto)"
                             r"|true\s*(?:or|/)\s*false|\bv\s*/\s*f\b|\bv\s+o\s+f\b|correcto\s+o\s+incorrecto|verdadero|cierto", re.IGNORECASE)),
    ("ordering", re.compile(r"orden(?:amiento|ar|e|en|aci[oó]n)\b|ordena\b|secuencia(?:s|r|ci[oó]n)?\b|cronol[oó]gic|ordering|sequenc", re.IGNORECASE)),
    ("matching", re.compile(r"pareo|parear|aparea|emparej|correspondencia|relaci[oó]n|relacione|asociaci[oó]n|asocie|matching|match\s+the"
                            r"|columnas", re.IGNORECASE)),
    ("numerical", re.compile(r"num[eé]rica|problemas?|c[aá]lculos?|ejercicios?|numerical", re.IGNORECASE)),
    ("essay", re.compile(r"desarrollo|ensayo|abiertas?|essay|an[aá]lisis|argument", re.IGNORECASE)),
    ("shortanswer", re.compile(r"respuestas?\s+(?:cortas?|breves?)|preguntas\s+(?:cortas|breves)|short\s+answer|identificaci[oó]n", re.IGNORECASE)),
)
# Una parte sin número romano ni la palabra «parte»: el renglón entero es el nombre del tipo («Cierto o falso», «3. Selección
# múltiple (10 puntos)», «B) Pareo: 5 puntos»).
_NOMBRE_DE_PARTE = re.compile(
    r"^\s{0,9}(?:(?P<id>\d{1,2}|[A-H])\s?[.)]\s{1,4})?(?:preguntas?\s(?:de\s)?|[ií]tems?\s(?:de\s)?|ejercicios?\sde\s)?(?P<n>"
    r"selecci[oó]n\s(?:m[uú]ltiple|[uú]nica|simple)|opci[oó]n\s(?:m[uú]ltiple|[uú]nica)|opciones\sm[uú]ltiples|multiple[\s-]choice(?:\squestions)?"
    r"|(?:verdadero|cierto)\s?(?:o|y|/|-)\s?falso|falso\s?(?:o|y|/|-)\s?(?:verdadero|cierto)|true\s?(?:or|/|-)\s?false|v\s?/\s?f"
    r"|correcto\so\sincorrecto"
    r"|pareo|apareamiento|emparejamiento|relaci[oó]n\sde\scolumnas|relacionar\scolumnas|t[eé]rminos\spareados|correspondencia|matching"
    r"|completar|completaci[oó]n|completar\s(?:los\s)?espacios(?:\sen\sblanco)?|complete\s(?:los\s)?espacios(?:\sen\sblanco)?|espacios\sen\sblanco"
    r"|completar\s(?:las\s)?(?:oraciones|frases)|fill\sin\sthe\sblanks?"
    r"|ordenar|ordenamiento|ordenaci[oó]n|ordenar\s(?:elementos|pasos|secuencias?)|secuencias?|ordering"
    r"|respuestas?\s(?:cortas?|breves?|num[eé]ricas?)|cortas|breves|short\sanswer|identificaci[oó]n|num[eé]ricas?|problemas|c[aá]lculos"
    r"|desarrollo|ensayo|abiertas|respuesta\sabierta|essay)"
    r"(?P<resto>\s{0,4}(?:$|[(\[:.\-–—].*))$", re.IGNORECASE)
# Una marca de entrada «N-valor» dentro de un renglón: el número no es parte de otro mayor («3.5») y el separador no
# precede a otro dígito.
_MARCA_ENTRADA = re.compile(r"(?<![\w.,])(\d{1,3})\s*(?:[-–—.):=]|→|->|=>)(?!\d)\s*")
# Con respuestas numéricas («1-756 2-325 3-925»): el guion pegado a un dígito no basta para ver una entrada (podría ser un
# rango o un número negativo), así que solo cuentan cuando los números van SEGUIDOS (1, 2, 3…).
_MARCA_RELAJADA = re.compile(r"(?<![\w.,])(\d{1,3})\s*[-–—:=]\s*")
_ROTULO_DE_ENTRADA = re.compile(r"(?<!\w)(?:pregunta|preg\.?|[pqr]|n\.?[º°]|[ií]tem|question|respuesta)\s?(?=\d{1,3}\s?[.:)=\-–→])", re.IGNORECASE)
_PUNTO_Y_GUION = re.compile(r"(?<![\w.,])(\d{1,3})\s?(?:\.\s?[-–]|\)\s?[-–]|[-–]\s?\))\s?(?=[^\d\s])")
_RANGO = re.compile(r"^\s{0,9}(?:preguntas?\s|[ií]tems?\s)?(?:de\s(?:la\s)?)?(?P<a>\d{1,3})\s?(?:[-–—]|al?(?:\sla)?)\s?(?P<b>\d{1,3})\s?[:=)]\s{0,4}"
                    r"(?P<v>\(?[A-HVF]\)?(?:\s{0,3}[,;|\-–/ ]\s{0,3}\(?[A-HVF]\)?){1,150})\s{0,3}\.?\s{0,9}$", re.IGNORECASE)
_NOTA = re.compile(r"\([^()]{3,}\)")
_ENTRADA_PEGADA = re.compile(r"^\s{0,9}(?:\d{1,3}\s{0,3}[A-HVFa-hvf](?:\s{0,3}[,;|]|\s{1,3}y(?=\s))?\s{0,4}){1,200}$")
_NUM_AL_INICIO = re.compile(r"^\s*(?:(?:pregunta|preg\.?|p|q|n[º°o]\.?)\s*)?(\d{1,3})\s*[.)\-:–]\s*\S", re.IGNORECASE)
_ROTULO_NUMERO = re.compile(r"^(?:pregunta|preg\.?|n[º°o]\.?|n\.?\s*[º°o]|n[uú]mero|#|[ií]tem|item|reactivo|ejercicio|no\.?)$",
                            re.IGNORECASE)
_ROTULO_RESPUESTA = re.compile(r"^(?:respuesta|respuestas|resp\.?|rpta\.?|clave|correcta|answer)$", re.IGNORECASE)
_ROTULO_PARTE = re.compile(r"^(?:parte|secci[oó]n|bloque|part|section)$", re.IGNORECASE)
_ENCABEZADO_TABLA_EXAMEN = re.compile(r"columna\s*[ab]|t[eé]rmino|concepto|premisa|enunciado|afirmaci[oó]n", re.IGNORECASE)


def _ordinal(ident: str) -> Optional[int]:
    t = ident.strip()
    if t.isdigit():
        return int(t)
    if t in _VALOR_ROMANO:
        return _VALOR_ROMANO[t]
    if len(t) == 1 and "A" <= t <= "F":
        return ord(t) - 64
    return _ORDINALES.get(t.lower())


def _tipo_de(texto: str) -> Optional[str]:
    for tipo, patron in _TIPOS:
        if patron.search(texto):
            return tipo
    return None


def _encabezado_de_parte(texto: str) -> Optional[Tuple[Optional[int], Optional[str], str]]:
    """(ordinal de la parte, tipo que nombra, lo que sigue al rótulo) si el renglón abre una parte; si no, None.
    «Parte I. Selección múltiple (10 puntos)», «II PARTE: …», «Sección B», «I. Pareo». Un enunciado no lo es: el rótulo va
    al principio, no hay «?», y lo que sigue empieza con puntuación o mayúscula («Parte A de la figura» no)."""
    t = texto.strip()
    if not t or t.endswith("?") or "¿" in t[:3]:
        return None
    for patron in (_PARTE_PALABRA, _PARTE_DETRAS):
        m = patron.match(t)
        if m:
            if len(t) > 220 and not _entradas_de(m.group("resto").lstrip(" .:-–—")):
                return None                    # un título no llega a tanto; una clave con sus notas sí
            resto = m.group("resto")
            r = resto.lstrip()
            if r and r[0] not in ".:)-–—(|[" and not r[0].isupper():
                return None
            return _ordinal(m.group("id")), _tipo_de(resto) if not _entradas_de(resto.lstrip(" .:-–—")) else None, resto
    m = _NOMBRE_DE_PARTE.match(t) if len(t) <= 120 else None
    if m and not re.search(r"[^\W\d_]", _SOBRE_LA_PARTE.sub(" ", _NOTA.sub(" ", m.group("resto")))) and not re.match(r"\s*[:.\-–—]\s*\(?[A-Ha-hVF]\)?\s*$", m.group("resto")):
        return (_ordinal(m.group("id").upper()) if m.group("id") else None), _tipo_de(m.group("n")), m.group("resto")
    m = _ROMANO_TIPO.match(t)
    if m and _tipo_de(m.group("resto")) and not _entradas_de(m.group("resto")):
        return _ordinal(m.group("id")), _tipo_de(m.group("resto")), m.group("resto")
    return None


def _rotulo_de_tipo(texto: str) -> Optional[Tuple[str, str]]:
    """«Selección múltiple: 1-b, 2-c» o «Cierto o falso» solo (en la clave): (tipo, lo que sigue)."""
    t = texto.strip()
    m = re.match(r"^(?P<r>[^:\n]{3,45}?)\s*(?:[:\-–—])\s*(?P<resto>.*)$", t)
    cabeza, resto = (m.group("r"), m.group("resto")) if m else (t, "")
    if len(cabeza) > 45 or re.search(r"\d", cabeza):
        return None
    tipo = _tipo_de(cabeza)
    return (tipo, resto) if tipo else None


def _entradas_de(texto: str) -> List[Tuple[int, str]]:
    """Las entradas «N-valor» de un renglón (cada valor llega hasta la siguiente), o [] si el renglón no es de clave: lo
    que haya ANTES de la primera entrada tiene que ser nada (o puntuación). Las notas entre paréntesis se ignoran."""
    t = _NOTA.sub(" ", texto)
    m = _RANGO.match(t)
    if m:                                                         # «Preguntas 1-3: B, A, D»
        letras, a, b = re.findall(r"[A-Za-z]", m.group("v")), int(m.group("a")), int(m.group("b"))
        return list(zip(range(a, b + 1), letras)) if len(letras) == b - a + 1 else []
    if t.lstrip()[:1] == "{" and '"' in t:
        t = re.sub(r"[{}\"]", " ", t)                             # {"1": "b", "2": "a"}
    if t[:12].lstrip(" -•*·")[:1].isalpha():
        t = _ROTULO_DE_ENTRADA.sub("", t)                         # «P1: b», «Pregunta 1: b, Pregunta 2: c»
    t = _PUNTO_Y_GUION.sub(r"\1. ", t)                            # «1.- b»
    if _ENTRADA_PEGADA.match(t):                                  # «1b 2c 3a»
        return [(int(n), v) for n, v in re.findall(r"(\d{1,3})\s*([A-HVFa-hvf])", t)]
    marcas = list(_MARCA_ENTRADA.finditer(t))
    if "spacio" in t or "lanco" in t:                             # «1. Espacio 1: París; Espacio 2: Roma»
        marcas = [m for m in marcas if not re.search(r"(?:espacio|blanco)\s$", t[max(0, m.start() - 9):m.start()], re.IGNORECASE)]
    if marcas and "=" not in marcas[0].group():
        marcas = [m for m in marcas if "=" not in m.group()]      # «1. v = 150 / 2 = 75»: el «2 =» es de la cuenta
    seguidas: List[Any] = []
    for m in _MARCA_RELAJADA.finditer(t) if "spacio" not in t else ():
        if not seguidas or int(m.group(1)) == int(seguidas[-1].group(1)) + 1:
            seguidas.append(m)
    # Los valores de entre medias son cortos («756», «3.5 m»): una frase con «2-3» dentro no es una clave.
    seguidas = [m for i, m in enumerate(seguidas)
                if i + 1 == len(seguidas) or seguidas[i + 1].start() - m.end() <= 24]
    if len(seguidas) >= 2 and len(seguidas) > len(marcas) and seguidas[0].start() <= (marcas[0].start() if marcas else 10 ** 6):
        marcas = seguidas
    if not marcas or re.sub(r"[\s,;|:.\-–—]+", "", t[:marcas[0].start()]):
        return []
    salida = []
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(t)
        valor = t[m.end():fin].strip(" \t,;|")
        if not valor.strip("(["):
            return []                                             # «1-, 2-»: no es una clave
        salida.append((int(m.group(1)), valor))
    return salida


class _Seccion:
    """Una parte de la clave: a qué parte del examen o tipo se refiere (si lo dice) y sus entradas (número, valor)."""

    def __init__(self, ordinal: Optional[int] = None, tipo: Optional[str] = None, pos: int = 0):
        self.ordinal, self.tipo, self.pos = ordinal, tipo, pos
        self.titulo = ""
        self.entradas: List[Tuple[int, str]] = []
        self.exacta = False                    # respuestas sin número: tienen que ser tantas como preguntas
        self.sin_numero = False                # «Parte II: b, d, a, c»: solo es de una pregunta de ordenar, si es la única de su parte
        self.rotulada = ordinal is not None or tipo is not None


def _tablas_con_posicion(pages: List[str], tables) -> List[Tuple[int, List[List[str]]]]:
    """(línea siguiente, filas) de cada tabla del documento en su sitio. Mismo conteo de líneas que `_lines`."""
    salida: List[Tuple[int, List[List[str]]]] = []
    n, hay_marcado = 0, False
    for page in pages:
        filas: Optional[List[List[str]]] = None
        for raw in page.splitlines():
            if raw.startswith("[Tabla]"):
                filas, hay_marcado = [], True
            elif filas is not None and raw.startswith("[/Tabla]"):
                salida.append((n, filas))
                filas = None
            elif filas is not None:
                celdas = [_Line(c).plain.strip() for c in raw.strip().strip("|").split("|")]
                if any(celdas):
                    filas.append(celdas)
            elif raw.strip():
                n += 1
    if not hay_marcado and tables:                                # sin marcado en el texto: al final, como último recurso
        salida = [(n, [[str(c or "").strip() for c in f] for f in t if f]) for t in tables if t]
    return salida


def _es_tabla_del_examen(filas: List[List[str]], contenido: Dict[str, set]) -> bool:
    """La tabla de un pareo del propio examen («# | Columna A | Respuesta») o la de las opciones de una pregunta no es la clave.
    Una clave sí puede llevar el texto de la opción correcta de cada pregunta, y hasta su enunciado."""
    if filas and any(_ENCABEZADO_TABLA_EXAMEN.search(c) for c in filas[0]):
        return True
    celdas = [_norm(c) for f in filas for c in f]
    celdas = [c for c in celdas if len(c) >= 4 and not c.isdigit()]
    dice_respuesta = bool(filas) and any(_COL_RESPUESTA.search(c) for c in filas[0])
    pareo, enunciados, opciones = 0, 0, Counter()
    for c in celdas:
        for de, num in contenido.get(c, ()):
            pareo += de == "pareo"
            enunciados += de == "enunciado"
            if de == "opcion":
                opciones[num] += 1
    return pareo >= 2 or enunciados >= 2 and not dice_respuesta or any(v >= 2 and 2 * v >= len(celdas) for v in opciones.values())


_CELDA_MARCADA = re.compile(r"\(?\[?\s?(?:[xX*●•■⬤◉✓✔✅☑☒✗✘✖❌]\ufe0f?)\s?\]?\)?")
_COLUMNA_DE_MARCAR = re.compile(r"\(?[A-H]\)?|\(?[VF]\)?|verdader[oa]|fals[oa]|ciert[oa]|true|false", re.IGNORECASE)


def _valor_de_fila(cab: List[str], f: List[str], cols: List[int]) -> str:
    """Lo que contesta una fila. En una tabla para marcar («N.º | Verdadero | Falso», «N.º | A | B | C») la respuesta es el
    nombre de la columna que lleva la marca; con ninguna o con varias, no se sabe."""
    marcar = [i for i in cols if i < len(cab) and _COLUMNA_DE_MARCAR.fullmatch(cab[i].strip(" .:"))]
    if len(marcar) >= 2:
        con_algo = [i for i in marcar if i < len(f) and f[i].strip(" -–—☐□")]
        if all(_CELDA_MARCADA.fullmatch(f[i].strip()) for i in con_algo):
            return cab[con_algo[0]].strip(" .:") if len(con_algo) == 1 else ""
    return _celdas_de_la_clave([f[i] for i in cols if i < len(f)])


def _celdas_de_la_clave(celdas: List[str]) -> str:
    """Lo que contesta una fila «7 | evaporación | condensación | —»: sus celdas, separadas por una señal que solo entiende
    «Completar» (para los demás tipos es un espacio)."""
    llenas = [c for c in celdas if c]
    return completar_documento.CELDA.join(llenas)


def _desdoblar(filas: List[List[str]]) -> List[List[str]]:
    """«N.º | Resp. | N.º | Resp.»: dos (o más) tablas lado a lado, puestas una debajo de otra."""
    cab = [c.strip().lower() for c in filas[0]] if filas else []
    for k in range(2, len(cab) // 2 + 1):
        if len(cab) % k == 0 and cab == cab[:k] * (len(cab) // k) and all(cab[:k]) and len(set(cab[:k])) == k and not cab[0].isdigit():
            return [filas[0][:k]] + [f[i:i + k] for i in range(0, len(cab), k) for f in filas[1:] if any(f[i:i + k])]
    return filas


def _entradas_de_tabla(filas: List[List[str]]) -> List[Tuple[Optional[int], int, str]]:
    """(parte, número, valor) de una tabla de clave: vertical «N | respuesta», con columna «Parte», u horizontal (una fila
    de números y debajo la de respuestas, a veces varias parejas de filas)."""
    filas = _desdoblar([f for f in filas if any(f)])
    if len(filas) < 2:
        return []
    # Con columna «Parte | N.º | Respuesta» o «Tipo | N.º | Respuesta».
    con_parte = _filas_con_parte(filas)
    if con_parte:
        return con_parte
    por_columnas = _columnas_por_parte(filas)
    if por_columnas:
        return por_columnas
    # Horizontal: una fila de números (con rótulo o sin él) y otra de valores.
    sal = []
    i = 0
    while i + 1 < len(filas):
        a, b = filas[i], filas[i + 1]
        na = a[1:] if a and not a[0].strip().isdigit() else a
        nb = b[1:] if b and (_ROTULO_RESPUESTA.match(b[0].strip(" .:")) or not b[0].strip().isdigit()) else b
        if len(na) >= 2 and len(na) == len(nb) and all(re.fullmatch(r"\d{1,3}\.?", c) for c in na) \
                and (not a[0].strip() or _ROTULO_NUMERO.match(a[0].strip(" .:")) or a[0].strip().isdigit()
                     or len(a) == len(na)):
            # Números seguidos: si no, son filas verticales de números («12 | 180» y debajo «13 | 132»).
            seguidos = [int(c.rstrip(".")) for c in na]
            if all(x for x in nb) and all(y == x + 1 for x, y in zip(seguidos, seguidos[1:])):
                sal += [(None, int(n.rstrip(".")), v) for n, v in zip(na, nb)]
                i += 2
                continue
        i += 1
    if sal:
        return sal
    # Vertical: «N | valor»; una fila puede ser una parte entera («Pareo | 1-B, 2-D, 3-E»).
    for parte, n, v in _filas_verticales(filas):
        sal.append((parte, n, v))
    return sal if len(sal) >= 2 else []


_NUM_CELDA = re.compile(r"(?:pregunta|[ií]tem|p|n\.?[ºo°]?)?\s?(\d{1,3})\s?[.):]?", re.IGNORECASE)
_COL_RESPUESTA = re.compile(r"(?:letra|opci[oó]n|clave|respuestas?|soluci[oó]n|correct[ao]|answer|resultado)\b", re.IGNORECASE)
# Lo que acompaña a la respuesta en la tabla de la clave y no se contesta.
_COL_AJENA = re.compile(r"justific|explic|punt|valor|tipo|enunciado|pregunta|comentario|retroalim|observa|tema|nivel|p[aá]gina|fuente|motivo|raz[oó]n"
                        r"|criterio|referencia|competencia|bloom|dificultad|points|explanation|question|rationale|type|sustent|argument", re.IGNORECASE)


def _num_de_celda(c: str) -> Optional[int]:
    m = _NUM_CELDA.fullmatch(c.strip(" *"))
    return int(m.group(1)) if m else None


def _columnas_de_la_respuesta(cab: List[str], desde: int) -> List[int]:
    """Las columnas de una tabla de clave que son la respuesta, según su cabecera: «N.º | Respuesta | Justificación» → [1].
    Sin una cabecera que lo diga, todas las que siguen al número."""
    todas = list(range(desde, len(cab)))
    if _num_de_celda(cab[desde - 1]) is not None:
        return todas
    dice = [i for i in todas if _COL_RESPUESTA.search(cab[i]) and not re.match(r"\s*(?:justific|explic)", cab[i], re.IGNORECASE)]
    if dice:
        return [i for i in todas if i >= dice[0] and not (_COL_AJENA.search(cab[i]) and i not in dice)]
    return [i for i in todas if not _COL_AJENA.search(cab[i])] or todas


def _columnas_por_parte(filas: List[List[str]]) -> List[Tuple[Any, int, str]]:
    """«I | II | III» y debajo, en cada columna, las respuestas de esa parte («1. b | 1. V | 1. c»)."""
    partes = []
    for c in filas[0]:
        h = _encabezado_de_parte(c)
        o = _ordinal(c.strip(" .:")) if not c.strip(" .:").isdigit() else None
        partes.append(o or (h[0] or h[1] if h else None) or (_tipo_de(c) if len(c) <= 40 else None))
    if len(partes) < 2 or any(p is None for p in partes) or len(set(partes)) != len(partes):
        return []
    sal = []
    for k, parte in enumerate(partes):
        for f in filas[1:]:
            c = f[k] if k < len(f) else ""
            if not c or _EN_BLANCO.search(c):
                continue
            e = _entradas_de(c)
            if not e:
                return []
            sal += [(parte, n, v) for n, v in e]
    return sal


def _filas_con_parte(filas: List[List[str]]) -> List[Tuple[Any, int, str]]:
    """«Parte | N.º | Respuesta»: (parte, número, valor). La parte es un ordinal o el nombre de un tipo; una celda de parte
    vacía (combinada) sigue la de arriba."""
    cab = filas[0]
    if len(cab) < 3 or not (_ROTULO_PARTE.match(cab[0].strip(" .:")) or re.match(r"\s*(?:tipo|secci[oó]n|type)", cab[0], re.IGNORECASE)):
        return []
    cols = _columnas_de_la_respuesta(cab, 2)
    sal, parte = [], None
    for f in filas[1:]:
        if len(f) < 3 or _num_de_celda(f[1]) is None:
            continue
        if f[0]:
            h = _encabezado_de_parte(f[0])
            parte = _ordinal(f[0].strip(" .:")) or (h[0] if h else None) or _tipo_de(f[0])
        valor = _valor_de_fila(cab, f, cols)
        if parte is not None and valor:
            sal.append((parte, _num_de_celda(f[1]), valor))
    return sal


def _filas_verticales(filas: List[List[str]]) -> List[Tuple[Any, int, str]]:
    """(tipo de la parte o None, número, valor) de las filas «N | valor» y de las que traen una parte entera."""
    cols = _columnas_de_la_respuesta(filas[0], 1) if filas and len(filas[0]) >= 2 else []
    sal: List[Tuple[Any, int, str]] = []
    for f in filas:
        if len(f) < 2:
            continue
        n = _num_de_celda(f[0])
        if n is not None:
            valor = _valor_de_fila(filas[0], f, cols)
            if valor:
                sal.append((None, n, valor))
            continue
        h = _encabezado_de_parte(f[0])
        parte = (h[0] if h else None) or (h[1] if h else None) or _tipo_de(f[0])
        if parte:
            sal += [(parte, k, v) for k, v in _entradas_de(" ".join(c for c in f[1:] if c))]
    return sal


_ES_ABIERTA = re.compile(r"^\s{0,12}\d{1,3}\s?[.):\-–]{1,2}\s{0,4}(?:pregunta\s|respuestas?\s)?(?:abierta|libre|variable|desarrollo|ensayo)", re.IGNORECASE)
_SECCION_CORTA = re.compile(r"^\s{0,9}(?P<id>[IVX]{1,5}|[A-H])\s?[.):\-–—]{1,2}\s{0,4}(?P<resto>\d.*)$")
_SOLO_NUMERO = re.compile(r"^\s{0,12}(?:pregunta\s)?(\d{1,3})\s?[.):]?\s{0,9}$", re.IGNORECASE)


def _sin_el_enunciado(t: str, contenido: Dict[str, set]) -> str:
    """Un renglón de la clave que repite la pregunta («1. ¿Qué órgano…? → a) El corazón», «2. (F) La Luna…»): solo su número
    y lo que contesta."""
    m = _ENTRADA_RENGLON.match(t)
    if not m or len(t) > 1200:
        return t
    v = m.group("v")
    letras = [(i, c) for i, c in enumerate(completar_documento.sin_tildes(v)) if c.isalnum()]
    junto = "".join(c for _i, c in letras)
    for e in contenido.get("\0enunciados", ()):
        k = junto.find(e)
        if k < 0 or k and k > 12:
            continue
        antes = v[:letras[k][0]].strip(" .:-–—()[]*¿¡")
        fin = letras[k + len(e) - 1][0] + 1
        detras = re.sub(r"^[\s?!.:;,)\]»\"]*(?:→|->|=>|[-–—=:])?\s*", "", v[fin:])
        queda = detras or antes
        return f"{m.group('n')}. {queda}" if queda else t
    return t


def _continua(sec: "_Seccion", texto: str) -> bool:
    """¿El renglón «b) núcleo» sigue a la entrada de arriba («7.» o «7. a) membrana»)?"""
    m = _SUBRENGLON.match(texto)
    if not m or not sec.entradas or not m.group("l").isalpha():
        return False
    v = sec.entradas[-1][1]
    letra = m.group("l").lower()
    if not v:
        return letra == "a"
    previas = [x.group("l").lower() for r in v.split("\n") if (x := _SUBRENGLON.match(r))]
    return bool(previas) and ord(letra) == ord(previas[-1]) + 1


def _secciones_de_la_clave(lines, tablas, inicio: int, contenido: Dict[str, set],
                           primera: str = "", preguntas: frozenset = frozenset()) -> Tuple[List[_Seccion], int]:
    """Lee la clave desde la línea `inicio` (el título o, sin título, la línea tras la última pregunta): sus secciones y la
    línea donde termina (la primera que ya es una pregunta, o el final del documento)."""
    actual = _Seccion(pos=inicio)
    secciones = [actual]
    pendientes = [t for t in tablas if t[0] >= inicio]
    fin = len(lines)

    def nueva(ordinal=None, tipo=None, pos=0):
        nonlocal actual
        if not actual.entradas and not actual.rotulada:
            actual.ordinal, actual.tipo, actual.pos, actual.rotulada = ordinal, tipo, pos, True
        else:
            actual = _Seccion(ordinal, tipo, pos)
            secciones.append(actual)

    def poner(entradas):
        # Sin rótulos, un número que vuelve a empezar (1 tras haber llegado a 2 o más) abre otra parte.
        if not actual.rotulada and actual.entradas and entradas and entradas[0][0] <= 1 < max(n for n, _v in actual.entradas):
            nueva(pos=actual.pos)
        actual.entradas.extend(entradas)

    def de_tabla(filas, j):
        if _es_tabla_del_examen(filas, contenido):
            return
        previa = None
        for parte, n, v in _entradas_de_tabla(filas):
            if parte != previa and (parte is not None or previa is not None):
                if isinstance(parte, int):
                    if actual.ordinal != parte:
                        nueva(ordinal=parte, pos=j)
                elif parte:
                    nueva(tipo=parte, pos=j)
                else:                                              # tras «Pareo | 1-B, 2-D», las filas sueltas son de otra parte
                    nueva(pos=j)
                    actual.rotulada = False
            previa = parte
            actual.entradas.append((n, v))

    def tablas_hasta(j):
        while pendientes and pendientes[0][0] <= j:
            de_tabla(pendientes.pop(0)[1], j)

    filas_txt: List[List[str]] = []         # una tabla pegada en un TXT: celdas separadas por tabuladores

    def soltar_txt(j):
        if filas_txt:
            de_tabla(list(filas_txt), j)
            filas_txt.clear()

    for j in range(inicio if primera else inicio + 1, len(lines)):
        tablas_hasta(j)
        t = primera if j == inicio else lines[j].plain
        if j in preguntas and j != inicio:
            soltar_txt(j)
            fin = j                                                # ya empezó una pregunta del examen
            for s in reversed(secciones[1:]):
                if s.entradas:
                    break
                fin = s.pos                                        # el título de la parte que empieza es del examen
            break
        if "\t" in t.strip():
            filas_txt.append([c.strip() for c in t.strip().split("\t")])
            continue
        soltar_txt(j)
        m = _VF_POR_LISTAS.match(t)
        if m:                                                      # «Verdaderas: 1, 3» y «Falsas: 2»
            if actual.tipo != "truefalse":
                nueva(None, "truefalse", j)
            v = "F" if m.group("v")[0] in "fF" else "V"
            actual.entradas.extend((int(n), v) for n in re.findall(r"\d+", m.group("n")))
            continue
        if _SOLO_LETRAS.fullmatch(t) and not actual.entradas:
            actual.entradas.extend(enumerate(re.findall(r"[A-Za-z]", t), 1))
            actual.exacta = True
            continue
        if j != inicio and _DESPEDIDA.match(t) and any(s.entradas for s in secciones):
            fin = j
            break
        t = _sin_el_enunciado(t, contenido)
        if j != inicio and _titulo(t) is not None and any(s.entradas for s in secciones):
            fin = j
            break                                                  # otra clave más abajo (otra versión): no se mezcla
        h = _encabezado_de_parte(t)
        if h and _ES_ABIERTA.match(t):
            h = None                                               # «9. Respuesta abierta» contesta la 9: no abre otra parte
        if h:
            ordinal, tipo, resto = h
            nueva(ordinal, tipo, j)
            actual.titulo = _norm(t)
            if ":" in resto:
                poner(_entradas_de(resto.split(":", 1)[1]))
            else:
                poner(_entradas_de(resto.lstrip(" .-–—")))
            dice = resto.split(":", 1)[1].strip() if ":" in resto else ""
            if dice and not actual.entradas and contenido.get("\0ordenar"):
                actual.entradas.append((1, dice))
                actual.sin_numero = True
            continue
        rt = _rotulo_de_tipo(t)
        if rt and (_entradas_de(rt[1]) or not rt[1].strip()):
            nueva(None, rt[0], j)
            poner(_entradas_de(rt[1]))
            continue
        e = _entradas_de(t)
        if e and not (sub := _continua(actual, t)):
            poner(e)
            continue
        if not e:
            sub = _continua(actual, t)
        if sub:
            n, v = actual.entradas[-1]
            actual.entradas[-1] = (n, f"{v}\n{t.strip()}" if v else t.strip())
            continue
        m = _SECCION_CORTA.match(t)
        if m and len(e := _entradas_de(m.group("resto"))) >= 2:    # «II. 1-V, 2-F»
            nueva(_ordinal(m.group("id")), None, j)
            poner(e)
            continue
        m = _RESPUESTA_DEBAJO.match(t)
        if m and actual.entradas and not actual.entradas[-1][1]:   # «Pregunta 1» y debajo «Respuesta: b»
            actual.entradas[-1] = (actual.entradas[-1][0], m.group("v"))
            continue
        m = _SOLO_NUMERO.match(t)
        if m:
            poner([(int(m.group(1)), "")])                         # «7.» y debajo «a) membrana», «b) núcleo»
            continue
        m = _ENTRADA_RENGLON.match(t)
        if m:
            if "?" in m.group("v") or "¿" in m.group("v"):
                fin = j
                break                                              # ya son las preguntas
            poner([(int(m.group("n")), m.group("v"))])
    else:
        soltar_txt(len(lines))
        tablas_hasta(len(lines))
    for sec in secciones:
        sec.entradas = [(n, v) for n, v in sec.entradas if v]
    return [s for s in secciones if s.entradas], fin


def _numeros_impresos(lines, questions, anclas, desde: int) -> Dict[int, Optional[int]]:
    """{índice de pregunta: el número que lleva impreso en el documento («3. …»), o None}."""
    sal: Dict[int, Optional[int]] = {}
    previa = desde
    for i, q in enumerate(questions):
        a = anclas[i]
        sal[i] = None
        if a is None:
            continue
        for j in range(a, max(previa, a - 4) - 1, -1):
            m = _NUM_AL_INICIO.match(lines[j].plain)
            if m:
                sal[i] = int(m.group(1))
                break
        previa = a + 1
    return sal


class _Grupo:
    """Una parte del examen: el ordinal y el tipo que dice su título, el título (sin signos) y los índices de sus preguntas."""

    def __init__(self, ordinal=None, tipo=None, titulo="", idx=None):
        self.ordinal, self.tipo, self.titulo, self.idx = ordinal, tipo, titulo, idx or []


def _grupos_del_examen(lines, questions, anclas, clave: List[Tuple[int, int]]) -> List[_Grupo]:
    """Las partes del examen en orden. Los títulos son los renglones fuera de la clave que abren una parte. Sin títulos,
    tandas seguidas del mismo tipo. Una pregunta que no se ubicó va con sus vecinas."""
    en_clave = lambda j: any(a <= j < b for a, b in clave)  # noqa: E731
    lugares: List[Optional[int]] = [a if a is not None and not en_clave(a) else None for a in anclas]
    for i, a in enumerate(lugares):
        if a is None and i and lugares[i - 1] is not None:
            sig = next((x for x in lugares[i + 1:] if x is not None), None)
            if sig is not None and questions[i].get("type") != questions[i - 1].get("type"):
                # Entre dos partes: con la primera pregunta ubicada de su mismo tipo que la siga.
                j = next((k for k in range(i + 1, len(lugares)) if lugares[k] is not None), None)
                lugares[i] = lugares[j] if j is not None and questions[j].get("type") == questions[i].get("type") else lugares[i - 1]
            else:
                lugares[i] = lugares[i - 1]
    titulos = []
    for j, ln in enumerate(lines):
        if en_clave(j) or j in anclas:
            continue
        h = _encabezado_de_parte(ln.plain)
        if h:
            titulos.append((j, h[0], h[1], _norm(ln.plain)))
    grupos: List[_Grupo] = []
    if titulos:
        previo: Any = object()
        for i, a in enumerate(lugares):
            if a is None:
                continue
            k = max((n for n, t in enumerate(titulos) if t[0] <= a), default=None)
            if k != previo:
                grupos.append(_Grupo(*(titulos[k][1:] if k is not None else (None, None, ""))))
                previo = k
            grupos[-1].idx.append(i)
        return grupos
    for i, q in enumerate(questions):
        if lugares[i] is None:
            continue
        if not grupos or questions[grupos[-1].idx[-1]].get("type") != q.get("type"):
            grupos.append(_Grupo())
        grupos[-1].idx.append(i)
    return grupos


def _por_numero(questions, idx: List[int], impresos) -> Dict[int, Dict[str, Any]]:
    """{número en la clave: pregunta} de unas preguntas: el número que llevan impreso en el documento (el pareo puede no llevar);
    si alguna no lo muestra o se repiten, su posición."""
    con_numero = [(impresos.get(i), questions[i]) for i in idx]
    numerados = {n: q for n, q in con_numero if n is not None}
    sin = [q for n, q in con_numero if n is None]
    if numerados and len(numerados) + len(sin) == len(idx) and all(q.get("type") == "matching" for q in sin):
        return numerados
    # A alguna no se le vio el número, pero las de sus lados dicen cuál es (4, ¿?, 6).
    if len(numerados) >= max(2, 0.6 * len(idx)) and len(numerados) + len(sin) == len(idx):
        propias = [(n, q) for n, q in con_numero if q.get("type") != "matching" or n is not None]
        base = {n - k for k, (n, _q) in enumerate(propias) if n is not None}
        if len(base) == 1:
            b = base.pop()
            return {b + k: q for k, (_n, q) in enumerate(propias)}
        return numerados
    return {k: questions[i] for k, i in enumerate(idx, 1)}


def _cuantas_malas_se_toleran(buenas: int) -> int:
    """Una entrada que no se entiende no invalida las otras, si son muchas más las que sí («3. (ver la figura)»)."""
    return buenas // 4


def _numeros_perdidos(lines, questions, anclas, impresos, clave: List[Tuple[int, int]]) -> List[Tuple[int, int, int, Optional[int]]]:
    """[(índice de la pregunta de delante, número, línea, índice de la que sigue)] de los renglones «7. …» del examen que están justo donde falta un número
    entre las preguntas: una que la IA se saltó. Su respuesta en la clave no es señal de que la clave sea de otro examen."""
    sal = []
    lugares = [(anclas[i], i) for i in range(len(questions)) if anclas[i] is not None and impresos.get(i) is not None]
    for k, (a, i) in enumerate([(-1, -1)] + lugares):
        n = impresos[i] if i >= 0 else 0
        b, sig = lugares[k] if k < len(lugares) else (min((x for x, _y in clave if x > a), default=len(lines)), None)
        tope = impresos[sig] if sig is not None else None
        for j in range(a + 1, b):
            m = _NUM_AL_INICIO.match(lines[j].plain)
            v = int(m.group(1)) if m else 0
            # La que sigue en la cuenta, o la 1 de una parte que vuelve a empezar.
            if v and v != tope and (v == n + 1 or v == 1 and tope and tope > 1) and not any(x <= j < y for x, y in clave):
                n = v
                sal.append((i, n, j, sig))
    return sal


def _plan_de_seccion(sec: _Seccion, questions, idx: List[int], impresos, todo: bool = False, perdidas: frozenset = frozenset()) -> Optional[List[Tuple[Dict[str, Any], Any]]]:
    """[(pregunta, valor)] si las entradas de la sección caben en las preguntas `idx` (su parte); si no, None. Con `todo`, `idx` es el
    examen entero y la sección puede hablar solo de un tramo."""
    qs = [questions[i] for i in idx]
    if not qs:
        return None
    # Un pareo solo en la parte: sus entradas son las parejas «1-D, 2-C…».
    if len(qs) == 1 and qs[0].get("type") in _CON_PAREJAS:
        cuantas = _cuantas_parejas(qs[0])
        if sec.sin_numero:
            v = _interpretar(qs[0], sec.entradas[0][1], sec.entradas[0][1])
            return [(qs[0], v)] if v and isinstance(v, tuple) else None
        # «3. Pareo: 1-D, 2-C»: el número de la pregunta y dentro sus parejas.
        if len(sec.entradas) == 1 and len(_PAR.findall(sec.entradas[0][1])) >= cuantas:
            resto = sec.entradas[0][1]
        else:
            resto = ", ".join(f"{n}-{_letra_de_pareja(v)}" for n, v in sec.entradas)
        v = _interpretar(qs[0], "", resto)
        if qs[0]["type"] == "ordering" and len(sec.entradas) == 1:
            v = _interpretar(qs[0], sec.entradas[0][1], sec.entradas[0][1]) or v
        return [(qs[0], v)] if v and isinstance(v, (dict, tuple)) else None
    if sec.sin_numero:
        return []
    calificables = [q for q in qs if q.get("type") in _CALIFICABLES]
    por_n = _por_numero(questions, idx, impresos)
    if not any(n in por_n for n, _v in sec.entradas):              # la clave cuenta desde 1 y el examen siguió la numeración
        por_n = {k: q for k, q in enumerate(qs, 1)}
    plan: Dict[int, Tuple[Dict[str, Any], Any]] = {}
    neutras = malas = 0
    vistos: Dict[int, Any] = {}
    for n, valor in sec.entradas:
        q = por_n.get(n)
        if q is None and n in perdidas:
            continue                                               # la respuesta de una pregunta que la IA se saltó
        x = _interpretar(q, _valor_corto(q, valor), valor) if q is not None else None
        if n in vistos and vistos[n] != x:
            return None
        vistos[n] = x
        if x is None:
            malas += 1
        elif x == "":
            neutras += 1
        else:
            plan[n] = (q, x)
    if malas > _cuantas_malas_se_toleran(len(plan) + neutras):
        return None
    if not plan:
        return []
    if len(plan) < 2 and len(calificables) > 1 and len(sec.entradas) < 2:
        return None
    if todo:                                                       # solo cuenta el tramo del que habla
        de = [n for n, _v in sec.entradas]
        calificables = [q for n, q in por_n.items() if min(de) <= n <= max(de) and q.get("type") in _CALIFICABLES]
    if len({id(q) for q, _x in plan.values()}) + neutras < 0.5 * len(calificables):
        return None
    return list(plan.values())


def _letra_de_pareja(v: str) -> str:
    """«D», «D (tejidos)» o «D. Conjunto de células» → «D»: la letra con la que se empareja."""
    v = _NOTA.sub("", v).replace(completar_documento.CELDA, " ").strip()
    m = re.match(r"\(?([A-Za-z])\)?(?=$|\s|[.,;:)\-–—])", v)
    return m.group(1) if m else v


def _valor_corto(q: Dict[str, Any], valor: str) -> str:
    """Lo que de verdad contesta la entrada: sin la nota entre paréntesis ni, en verdadero o falso, la explicación."""
    v = _NOTA.sub(" ", valor).strip()
    if q.get("type") == "cloze":
        return valor                               # «(1) París (2) Roma»: el paréntesis puede ser el rótulo o parte de la respuesta
    if q.get("type") == "truefalse":
        m = _PALABRA_VF.match(v)
        return m.group(1) if m else v
    return v


def _por_partes(questions, lines, tablas, anclas) -> List[Tuple[Dict[str, Any], Any]]:
    """El plan de respuestas de la clave, leída POR PARTES (ver el docstring). [] si no hay o no cuadra. Con varias claves en el
    documento (una al final de cada parte), se juntan las que hablan de preguntas distintas."""
    contenido = _contenido_del_examen({i: q for i, q in enumerate(questions)})
    ultima = max((a for a in anclas if a is not None), default=-1)
    lugares = frozenset(a for a in anclas if a is not None)
    candidatos: List[Tuple[int, str]] = [(j, t) for j, ln in enumerate(lines) if j not in lugares and (t := _titulo(ln.plain)) is not None]
    # Sin título: desde la línea siguiente a la última pregunta (la clave puede ser solo «Parte I: 1-b, …»).
    candidatos.append((ultima, ""))
    leidas = []
    for inicio, primera in candidatos:
        secciones, fin = _secciones_de_la_clave(lines, tablas, inicio, contenido, primera, lugares)
        if secciones:
            leidas.append((inicio, fin, secciones))
    impresos = _numeros_impresos(lines, questions, anclas, 0)
    huecos = _numeros_perdidos(lines, questions, anclas, impresos, [(a, b) for a, b, _s in leidas if a != ultima])

    def perdidas(idx):
        return frozenset(n for i, n, _j, sig in huecos if i in idx or sig in idx)
    planes: List[List[Tuple[Dict[str, Any], Any]]] = []
    for inicio, fin, secciones in leidas:
        if len(secciones) == 1 and (not secciones[0].rotulada or secciones[0].exacta):
            suelta = inicio == ultima and not secciones[0].exacta
            p = _toda_la_clave(secciones[0], questions, impresos, perdidas(range(len(questions))), suelta)
            if p:
                planes.append(p)
            continue
        grupos = _grupos_del_examen(lines, questions, anclas, [(a + (a == ultima), b) for a, b, _s in leidas if a != ultima or a == inicio])
        if not grupos:
            continue
        secciones = _partir_pareos(secciones, questions)
        usados: set = set()
        en_total = sum(len(g.idx) for g in grupos)
        plan: List[Tuple[Dict[str, Any], Any]] = []
        buenas = malas = 0                                         # cuentan las entradas, no las secciones
        for k, sec in enumerate(secciones):
            destino, p = None, None
            for idx in _grupos_de(sec, k, len(secciones), grupos, questions, usados):
                p = _plan_de_seccion(sec, questions, idx, impresos, todo=len(grupos) > 1 and len(idx) == en_total,
                                     perdidas=perdidas(idx))
                if p is not None:
                    destino = idx
                    break
            if p is None:
                malas += len(sec.entradas)                         # habla de una parte que este examen no tiene, o no cabe en ella
                continue
            usados.add(tuple(destino))
            plan += p
            buenas += len(sec.entradas)
        # Si la mayoría de la clave NO encaja con el examen, puede ser de otro: ni las partes que parecen caber.
        if buenas <= malas:
            continue
        if not any(sec.rotulada for sec in secciones) and len(plan) < 0.5 * sum(q.get("type") in _CALIFICABLES for q in questions):
            continue
        planes.append(plan)
    planes.sort(key=len, reverse=True)
    juntas: Dict[int, Tuple[Dict[str, Any], Any]] = {}
    for plan in planes:
        if not any(id(q) in juntas for q, _x in plan):
            juntas.update({id(q): (q, x) for q, x in plan})
    return list(juntas.values())


def _toda_la_clave(sec: _Seccion, questions, impresos, perdidas: frozenset, suelta: bool) -> Optional[List[Tuple[Dict[str, Any], Any]]]:
    """Una clave de una sola lista, sin partes: vale si contesta TODAS las preguntas que se califican y ninguna entrada
    desentona; a medias, solo si las que contesta (más de la mitad) llevan ese mismo número impreso. `suelta`: no tiene título
    («1. b», «2. a» y «3. d» tras la última pregunta): solo si son tres letras o más y no falta ninguna."""
    if suelta and (len(sec.entradas) < 3 or not all(re.fullmatch(r"\(?[A-HVFa-hvf]\)?\.?|verdadero|falso", v.strip(), re.IGNORECASE) for _n, v in sec.entradas)):
        return None
    idx = list(range(len(questions)))
    calificables = [q for q in questions if q.get("type") in _CALIFICABLES]
    if sec.exacta:
        if len(sec.entradas) == len(questions) + len(perdidas) and None not in impresos.values():
            cuantas = len(sec.entradas)                            # están todas, contando las que la IA se saltó
        else:
            impresos = {}
            solo_pareo = len(questions) == 1 and questions[0].get("type") == "matching"
            cuantas = len(questions[0]["data"].get("col_a") or {}) if solo_pareo else len(questions)
        if len(sec.entradas) != cuantas or len(calificables) != len(questions):
            return None
    p = _plan_de_seccion(sec, questions, idx, impresos, perdidas=perdidas)
    resueltas = {id(q) for q, _x in p or []}
    if len(resueltas) >= len(calificables) > 0:
        return p
    de_numero = {n: questions[i] for i, n in impresos.items() if n is not None}
    numeradas = {id(q) for q in de_numero.values()}
    # Cada renglón de la clave tiene que haber servido, o ser de una abierta, de una numérica que se contesta con palabras o de una
    # que la IA se saltó.
    todas = all((id(de_numero[n]) in resueltas or de_numero[n].get("type") in ("essay", "numerical")) if n in de_numero else n in perdidas
                for n, _v in sec.entradas)
    if not suelta and not sec.exacta and len(resueltas) >= 2 and 2 * len(resueltas) > len(calificables) and resueltas <= numeradas and todas:
        return p
    return None


def _partir_pareos(secciones: List[_Seccion], questions) -> List[_Seccion]:
    """«Pareo: 1-B, 2-D, 3-A» y, en el renglón siguiente, «4. b», «5. V»: lo que sigue ya no es del pareo."""
    cuantas = [len(q["data"].get("col_a") or {}) for q in questions if q.get("type") == "matching"]
    salida: List[_Seccion] = []
    for sec in secciones:
        salida.append(sec)
        if sec.tipo != "matching" or not cuantas:
            continue
        k = 0
        while k < len(sec.entradas) and sec.entradas[k][0] == k + 1 and re.fullmatch(r"[A-Za-z]", _letra_de_pareja(sec.entradas[k][1])):
            k += 1
        k = max((c for c in cuantas if c <= k), default=len(sec.entradas))
        if k < len(sec.entradas):
            resto = _Seccion(None, None, sec.pos)
            resto.entradas = sec.entradas[k:]
            sec.entradas = sec.entradas[:k]
            salida.append(resto)
    return salida


def _grupos_de(sec: _Seccion, k: int, total: int, grupos: List[_Grupo], questions, usados: set) -> List[List[int]]:
    """Los grupos de preguntas a los que puede referirse la sección de la clave, del más seguro al menos."""
    libres = [g for g in grupos if tuple(g.idx) not in usados]
    es_del_tipo = lambda g: all(questions[i].get("type") == sec.tipo for i in g.idx)  # noqa: E731
    salida: List[List[int]] = []

    def agregar(gs):
        if len(gs) == 1 and gs[0].idx not in salida:
            salida.append(gs[0].idx)

    if sec.titulo:
        agregar([g for g in libres if g.titulo == sec.titulo])     # el mismo título, palabra por palabra
    if sec.ordinal is not None:
        por_orden = [g for g in libres if g.ordinal == sec.ordinal]
        if sec.tipo and any(es_del_tipo(g) for g in por_orden):
            por_orden = [g for g in por_orden if es_del_tipo(g)]
        agregar(por_orden)
        if not por_orden and sec.ordinal - 1 < len(grupos) and all(g.ordinal is None for g in grupos):
            agregar([g for g in grupos[sec.ordinal - 1:sec.ordinal] if g in libres])
    if sec.tipo and (sec.ordinal is None or not salida):
        de_tipo = [g for g in libres if es_del_tipo(g) or g.tipo == sec.tipo]
        salida += [g.idx for g in de_tipo[:1] if g.idx not in salida]
    if not sec.rotulada:
        if total == len(grupos):                                   # sin rótulos: la k-ésima sección es la k-ésima parte
            agregar([g for g in grupos[k:k + 1] if g in libres])
        # O todo el examen, con números que no se repiten («Pareo: …» y luego «6. b», «7. V»).
        salida.append([i for g in grupos for i in g.idx])
    return salida


_CON_LETRA = re.compile(r"^\s{0,12}[(\[]?([A-Za-z])\s?[)\].:\-]{1,2}\s{0,4}(\S.*)$")
_CON_NUMERO = re.compile(r"^\s{0,12}[(\[]?(\d{1,2})\s?[)\].:\-]{1,2}\s{0,4}(\S.*)$")


def _rotulos_al_reves(q, lines, tables) -> Optional[Tuple[Dict[str, str], Dict[int, str]]]:
    """({letra de la columna A: su clave interna}, {número de la columna B: la suya}) si el documento rotula las columnas al
    revés de lo habitual («A. Célula», «3. Unidad básica…»). None si no se encuentran todas."""
    trozos = [x for ln in lines for x in (ln.plain.split("\t") if "\t" in ln.plain else [ln.plain])] + [str(c or "") for t in tables or [] for f in t or [] for c in f or []]
    def buscar(col, patron, leer):
        sal = {}
        for clave, texto in col.items():
            n = _norm(texto)
            vistos = {leer(m.group(1)) for t in trozos if (m := patron.match(t)) and _norm(m.group(2)) == n}
            if len(vistos) != 1:
                return None
            sal[vistos.pop()] = clave
        return sal if len(sal) == len(col) else None
    a = buscar(q["data"].get("col_a") or {}, _CON_LETRA, str.upper)
    b = buscar(q["data"].get("col_b") or {}, _CON_NUMERO, int) if a else None
    return (a, b) if a and b else None


_FLECHA = re.compile(r"\s{0,4}(?:→|->|=>|⇒|➜|➡|:|=|\s[-–—]\s)\s{0,4}")


def _pareos_por_texto(questions, answer_key, lines, tablas) -> int:
    """La clave de un emparejamiento escrita con palabras, bajo el título de la clave: «Célula → Unidad básica de la vida»,
    «Tejido: a», o una tabla «Término | Definición correcta». Solo si salen todas las parejas."""
    pareos = [q for q in questions if q.get("type") == "matching"]
    titulo = next((j for j, ln in enumerate(lines) if _titulo(ln.plain) is not None and (not pareos or j)), None)
    if not pareos or titulo is None:
        return 0
    ultima = max((a for a in _anchors(questions, lines) if a is not None), default=-1)
    filas = [[p.strip(" *\ufe0f") for p in (ln.plain.strip().split("\t") if "\t" in ln.plain.strip() else _FLECHA.split(ln.plain, 1))] for ln in lines[titulo + 1:]]
    for pos, tabla in tablas:
        if pos > max(titulo, ultima):
            filas += [f if _num_de_celda(f[0]) is None else f[1:] for f in tabla if len(f) >= 2]
    total = 0
    for q in pareos:
        if q.get("_rotulos_al_reves"):
            for ln in lines[titulo:]:
                x = _interpretar(q, "", ln.plain)
                if isinstance(x, dict):
                    total += 1 if _aplicar(q, answer_key, x) else 0
                    break
        col_a, col_b = q["data"].get("col_a") or {}, q["data"].get("col_b") or {}
        por_a = {_norm(v): k for k, v in col_a.items()}
        por_b = {_norm(v): k for k, v in col_b.items()}
        rotulos = q.get("_rotulos_b") or {}
        pares: Dict[str, str] = {}
        for f in filas:
            if len(f) < 2 or not f[0] or not f[1]:
                continue
            a = por_a.get(_norm(re.sub(r"^\s{0,9}(?:\d{1,2}|[A-Za-z])\s?[.)]\s{1,4}", "", f[0])))
            if a is None:
                continue
            derecha = f[1].strip(" .;")
            b = por_b.get(_norm(derecha)) or por_b.get(_norm(re.sub(r"^\s{0,9}[(\[]?(?:\d{1,2}|[A-Za-z])\s?[.)\]]\s{1,4}", "", derecha)))
            m = re.fullmatch(r"\(?([A-Za-z])\)?", derecha)
            if b is None and m:
                b = rotulos.get(m.group(1).upper())
            if b is None or pares.get(a, b) != b:
                pares = {}
                break
            pares[a] = b
        if set(pares) == set(col_a) and len(set(pares.values())) == len(pares) and len(pares) >= 2:
            total += 1 if _aplicar(q, answer_key, dict(sorted(pares.items(), key=lambda kv: int(kv[0])))) else 0
    return total


def _por_enunciado(questions, answer_key, lines, tablas) -> int:
    """La tabla «Pregunta | Respuesta» que repite el enunciado en vez del número. Solo si todas sus filas se reconocen."""
    por_texto: Dict[str, List[Dict[str, Any]]] = {}
    for q in questions:
        if q.get("type") in _CALIFICABLES and q["type"] not in ("matching", "cloze"):
            por_texto.setdefault(_norm(q["data"].get("stem")), []).append(q)
    total = 0
    de_txt: List[List[List[str]]] = []
    for ln in lines:
        if "\t" in ln.plain.strip():
            celdas = [c.strip() for c in ln.plain.strip().split("\t")]
            de_txt[-1].append(celdas) if de_txt and de_txt[-1] else de_txt.append([celdas])
        elif de_txt and de_txt[-1]:
            de_txt.append([])
    for filas in [t for _p, t in tablas] + de_txt:
        if len(filas) < 3 or not any(_COL_RESPUESTA.search(c) for c in filas[0]):
            continue
        plan = []
        for f in filas[1:]:
            k = next((k for k, c in enumerate(f[:-1]) if len(por_texto.get(_norm(re.sub(r"^\s{0,9}\d{1,3}\s?[.)]\s{0,4}", "", c)), ())) == 1), None)
            if k is None:
                continue                                           # una pregunta que la IA se saltó o reescribió
            q = por_texto[_norm(re.sub(r"^\s{0,9}\d{1,3}\s?[.)]\s{0,4}", "", f[k]))][0]
            valor = _valor_de_fila(filas[0], f, _columnas_de_la_respuesta(filas[0], k + 1))
            x = _interpretar(q, _valor_corto(q, valor), valor) if valor and not _EN_BLANCO.search(valor) else None
            if x in (None, ""):
                plan = []
                break
            plan.append((q, x))
        if len({id(q) for q, _x in plan}) == len(plan) >= 2:
            total += sum(1 for q, x in plan if _aplicar(q, answer_key, x))
    return total


AVISO_NO_CUADRA = "Comprueba la respuesta: la clave de tu documento trae más respuestas que preguntas."


def _trae_de_mas(lines, questions, anclas) -> bool:
    """¿La clave del final numera más respuestas que preguntas hay («1. b … 7. c» para tres), o son más letras seguidas?"""
    ultima = max((a for a in anclas if a is not None), default=None)
    if ultima is None:
        return False
    for j in range(ultima + 1, len(lines)):
        resto = _titulo(lines[j].plain)
        if resto is None:
            continue
        if resto and _SOLO_LETRAS.fullmatch(resto):
            return len(re.findall(r"[A-Za-z]", resto)) > len(questions)
        numeros = [int(m.group("n")) for ln in lines[j + 1:j + 400] if (m := _ENTRADA_RENGLON.match(ln.plain)) and _es_valor_suelto(m.group("v"))]
        return numeros == list(range(1, len(numeros) + 1)) and len(numeros) > len(questions)
    return False


AVISO_DOS_LECTURAS = "Comprueba la respuesta con la clave de tu documento: al leerla dos veces no dio lo mismo."


def _dicen_lo_mismo(antes: Dict[str, Any], ahora: Dict[str, Any]) -> bool:
    if antes.get("correct_idx") is not None and ahora.get("correct_idx") is not None:
        return sorted(antes["correct_idx"]) == sorted(ahora["correct_idx"])
    if antes.get("pairs") and ahora.get("pairs"):
        return antes["pairs"] == ahora["pairs"]
    a, b = _norm(antes.get("answer")), _norm(ahora.get("answer"))
    if re.sub(r"^\d{1,3}\s?[.):\-]\s?", "", a) == b:
        return True                    # la IA copió también el número: «2. París / Roma»
    return a == b or completar_documento.letras(a) == completar_documento.letras(b)


def resolver_clave_del_documento(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]],
                                 pages: List[str], tables: Optional[List[List[List[str]]]] = None) -> int:
    """Aplica la clave del documento (ver el docstring del módulo). Devuelve cuántas preguntas resolvió."""
    lines = _lines(pages)
    if not lines:
        return 0
    for ln in lines:
        ln.plain = _sin_adornos(ln.plain)
    # Lo que la IA copió de la clave puede ser de la pregunta de al lado: se compara con lo que se lee aquí, que manda.
    copiadas = {n: dict(e) for n, e in answer_key.items() if isinstance(e, dict) and e.get("from_key")}
    for n in copiadas:
        answer_key[n].pop("from_key")
    for q in questions:
        if q.get("type") == "matching" and q["data"].get("col_b"):
            inicio = _find_anchor(lines, q["data"].get("stem") or "", 0) or 0
            q["_rotulos_b"] = etiquetas_en_documento(lines, q["data"]["col_b"], inicio)
            if all(r.isdigit() for r in q["_rotulos_b"] or {}):
                q["_rotulos_al_reves"] = _rotulos_al_reves(q, lines, tables)
    try:
        con_tablas = _tablas_con_posicion(pages, tables)
        en_orden = ordenar_documento.clave_escrita(questions, answer_key, lines, _anchors(questions, lines), _titulo)
        total = en_orden + _debajo(questions, answer_key, lines) + _pareos_por_texto(questions, answer_key, lines, con_tablas) \
            + _por_enunciado(questions, answer_key, lines, con_tablas)
        try:
            anclas = _anchors(questions, lines)
            tablas = _tablas_con_posicion(pages, tables)
            for q, valor in _por_partes(questions, lines, tablas, anclas):
                total += 1 if _aplicar(q, answer_key, valor) else 0
        except Exception:  # noqa: BLE001 — la lectura por partes nunca debe tumbar la conversión
            logger.warning("No se pudo leer la clave por partes; se sigue con las demás lecturas.", exc_info=True)
        total += _del_final(questions, answer_key, lines, tables, pages)
        if copiadas and not total and _trae_de_mas(lines, questions, _anchors(questions, lines)):
            for q in questions:
                if q["num"] in copiadas:           # la leyó solo la IA, y la numeración no es la de este examen
                    q["data"].setdefault("avisos_ia", []).append(AVISO_NO_CUADRA)
        return total
    finally:
        for q in questions:
            antes, ahora = copiadas.get(q["num"]), answer_key.get(q["num"])
            if antes and not ahora.get("from_key"):
                ahora["from_key"] = True
            elif antes and not _dicen_lo_mismo(antes, ahora):
                avisos = q["data"].setdefault("avisos_ia", [])
                if AVISO_DOS_LECTURAS not in avisos:
                    avisos.append(AVISO_DOS_LECTURAS)
        for q in questions:
            q.pop("_rotulos_b", None)
            q.pop("_rotulos_al_reves", None)
