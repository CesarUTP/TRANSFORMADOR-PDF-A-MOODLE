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
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from mark_resolver import _anchors, _find_anchor, _lines, _norm, etiquetas_en_documento
from modelo import SIN_RESPUESTA

_TF = {"v": "Verdadero", "verdadero": "Verdadero", "cierto": "Verdadero", "c": "Verdadero",
       "f": "Falso", "falso": "Falso"}

_RESPUESTA_DEBAJO = re.compile(
    r"^\s*(?:respuesta(?:\s+correcta)?|resp\.?|r|clave|soluci[oó]n)\s*[:=\-–]\s*(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
_TITULO_CLAVE = re.compile(
    r"^\s*(?:clave(?:\s+de\s+respuestas?)?|respuestas(?:\s+correctas)?|hoja\s+de\s+respuestas|solucionario"
    r"|soluci[oó]n(?:es)?)\b(?:\s*:)?\s*(?P<resto>(?:(?!\s).*)?)$", re.IGNORECASE)
# «1-B», «1. b», «1) (c)», «1: V», «1 B» (separado solo por espacios: así sale una tabla de un PDF).
_ENTRADA = re.compile(
    r"(?<![\d\w])(?P<n>\d{1,3})\s*(?:[-.):=–]\s*|(?<=\s))(?P<v>\(?[A-Ha-h]\)?(?![\w])|verdadero|falso|cierto|[VFvf](?![\w]))",
    re.IGNORECASE)
_PAR = re.compile(r"(\d{1,2})\s*(?:[-–:=.)]|→|->|=>|⇒)?\s*([A-Za-z])(?![\w])")
# Un renglón de la clave con un valor libre: «12. Evaporación», «Pregunta 30: 90».
_ENTRADA_RENGLON = re.compile(r"^\s*(?:pregunta\s*)?(?P<n>\d{1,3})\s*[.):\-–]\s*(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
# El renglón de un pareo en la clave: «5. 1-c, 2-a» o, copiado de una tabla, «5<tab>1-c 2-a» (sin signo detrás del 5).
_ENTRADA_PAREO = re.compile(r"^\s*(?:pregunta\s*)?(?P<n>\d{1,3})\s*(?:[.):\-–]\s*|(?<=\s))(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
_ABIERTA = re.compile(r"respuesta\s+abierta|r[uú]brica|se\s+califica", re.IGNORECASE)
_NUMERO = re.compile(r"[-−]?\d+(?:[.,]\d+)?")


def _valor(v: str) -> str:
    return v.strip().strip("()").strip()


def _opcion(q: Dict[str, Any], valor: str) -> Optional[int]:
    """Índice (base 0, en el orden de las letras) de la opción que nombra `valor`: su letra o su texto."""
    opciones: Dict[str, str] = q["data"].get("options") or {}
    orden = sorted(opciones)
    v = _valor(valor)
    m = re.fullmatch(r"([A-Ha-h])(?:\s*[.)\-:]\s*(?P<texto>.+))?", v)
    if m:
        letra = m.group(1).upper()
        if letra in orden:
            texto = m.group("texto")
            if texto and _norm(texto) != _norm(opciones[letra]):
                return None      # «b) Marte» cuando la b es «Júpiter»: no cuadra, no se adivina
            return orden.index(letra)
        return None
    nv = _norm(v)
    iguales = [i for i, L in enumerate(orden) if _norm(opciones[L]) == nv]
    return iguales[0] if len(iguales) == 1 else None


def _opciones(q: Dict[str, Any], valor: str) -> Optional[Tuple[int, ...]]:
    """Una o varias opciones («b», «b) POST / c) DELETE», «B, D»): sus índices, o None si alguna no cuadra."""
    una = _opcion(q, valor)
    if una is not None:
        return (una,)
    partes = [p for p in re.split(r"(?:(?<!\s)\s+)?(?:/|,|;|\||\by\b)\s*", _valor(valor)) if p.strip()]
    if len(partes) < 2:
        return None
    idx = [_opcion(q, p) for p in partes]
    if any(i is None for i in idx) or len(set(idx)) != len(idx):
        return None
    return tuple(sorted(idx))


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
        # La IA ya pudo leer una respuesta (o alternativas): la clave solo llena la que quedó vacía.
        if str(entrada.get("answer") or "").strip() not in ("", SIN_RESPUESTA):
            return False
        entrada["answer"] = valor
    elif q["type"] == "matching":
        entrada["answer"] = "; ".join(f"{k}-{v}" for k, v in valor.items())
        entrada["pairs"] = dict(valor)
    else:
        return False
    entrada["from_key"] = True
    q["data"].pop("answer_from_marks", None)
    return True


def _interpretar(q: Dict[str, Any], valor: str, resto_de_linea: str = "") -> Any:
    """El valor de la clave para esta pregunta (índice, «Verdadero»/«Falso» o parejas), o None si no le sirve."""
    if q["type"] == "multichoice":
        return _opciones(q, valor)
    if q["type"] == "truefalse":
        return _TF.get(_valor(valor).lower().rstrip("."))
    if q["type"] == "shortanswer":
        v = _valor(valor)
        # Una letra sola no es la respuesta de una pregunta abierta: la numeración no cuadra.
        return v if len(v) > 1 and not _ABIERTA.search(v) else None
    if q["type"] == "numerical":
        v = _valor(valor)
        return v.replace("−", "-") if _NUMERO.fullmatch(v) else ""     # «80 km/h» o «treinta y dos»: se deja
    if q["type"] in ("essay", "cloze"):
        return ""                                  # no se usa, pero el renglón es de esa pregunta (no rompe nada)
    if q["type"] == "matching":
        col_a, col_b = q["data"].get("col_a") or {}, q["data"].get("col_b") or {}
        pares = {str(int(n)): L.lower() for n, L in _PAR.findall(resto_de_linea)}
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


def _debajo(questions, answer_key, lines) -> int:
    """«Respuesta: b» entre el enunciado de una pregunta y el de la siguiente."""
    anclas = _anchors(questions, lines)
    aplicadas = 0
    for i, q in enumerate(questions):
        if q.get("type") not in ("multichoice", "truefalse") or anclas[i] is None:
            continue
        lo = anclas[i] + 1
        hi = next((a for a in anclas[i + 1:] if a is not None and a > lo), min(len(lines), lo + 15))
        valores = set()
        for ln in lines[lo:hi]:
            m = _RESPUESTA_DEBAJO.match(ln.plain)
            if m:
                v = _interpretar(q, m.group("v"))
                if v is not None:
                    valores.add(v)
        if len(valores) == 1 and _aplicar(q, answer_key, valores.pop()):
            aplicadas += 1
    return aplicadas


def _solo_entradas(texto: str) -> bool:
    """¿El renglón es SOLO clave («1-B, 2-C; 3. a»)? Un enunciado («3. A partir de…») no lo es."""
    resto = _ENTRADA.sub(" ", texto)
    return bool(_ENTRADA.search(texto)) and len(re.sub(r"[\s,;|/.]+", "", resto)) <= 2


def _titulo(texto: str) -> Optional[str]:
    """Si el renglón es el título de la clave, lo que trae detrás (quizá la clave misma: «Clave: 1-B, 2-C»)."""
    m = _TITULO_CLAVE.match(texto)
    if not m or len(texto) > 90 or texto.rstrip().endswith("?"):
        return None
    resto = re.sub(r"\([^)]*\)", " ", m.group("resto")).strip(" :.-—–")
    if resto and not _solo_entradas(resto):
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
        if primera is None:
            continue
        entradas: List[Tuple[int, str]] = []
        valida = True
        for texto in ([primera] if primera else []) + [x.plain for x in lines[i + 1:]]:
            if _titulo(texto) is not None and entradas:
                break                              # otra clave más abajo: se mide aparte
            m = _ENTRADA_PAREO.match(texto)
            if m and (por_num or {}).get(int(m.group("n")), {}).get("type") == "matching" and _PAR.search(m.group("v")):
                entradas.append((int(m.group("n")), m.group("v")))     # «5. 1-c, 2-a, 3-b»: las parejas de la 5
                continue
            if _solo_entradas(texto):
                entradas += [(int(m.group("n")), m.group("v")) for m in _ENTRADA.finditer(texto)]
                continue
            m = _ENTRADA_RENGLON.match(texto)
            if m:
                if "?" in m.group("v") or "¿" in m.group("v"):
                    valida = False
                    break
                entradas.append((int(m.group("n")), m.group("v")))
        if valida and len(entradas) > len(mejor):
            mejor = entradas
    return mejor


def _entradas_del_final(lines, tables, por_num) -> List[Tuple[int, Any]]:
    """(número, valor ya interpretado para su pregunta, o None si no le sirve) de la clave del final."""
    crudas: List[Tuple[int, str]] = []
    for tabla in tables or []:
        filas = [[str(c or "").strip() for c in f] for f in tabla if f]
        propias = [(int(f[0].rstrip(".")), " ".join(c for c in f[1:] if c)) for f in filas
                   if len(f) >= 2 and re.fullmatch(r"\d{1,3}\.?", f[0]) and any(f[1:])]
        if len(propias) >= 3:
            crudas += propias
    crudas += _renglones_de_la_clave(lines, por_num)
    salida = []
    for n, v in crudas:
        q = por_num.get(n)
        salida.append((n, _interpretar(q, v, v) if q is not None else None))
    return salida


def _del_final(questions, answer_key, lines, tables) -> int:
    por_num = {q["num"]: q for q in questions}
    calificables = [q for q in questions if q.get("type") in ("multichoice", "truefalse", "matching", "shortanswer",
                                                              "numerical")]
    valores: Dict[int, Any] = {}
    for n, x in _entradas_del_final(lines, tables, por_num):
        if x is None:
            return 0                               # la numeración no cuadra con las preguntas: no se toca nada
        if n in valores and valores[n] != x:
            return 0                               # el mismo número con dos valores (partes que reinician)
        valores[n] = x
    utiles = {n: x for n, x in valores.items() if x != ""}
    if len(utiles) < 3 or len(utiles) < 0.5 * len(calificables):
        return 0
    return sum(1 for n, x in utiles.items() if _aplicar(por_num[n], answer_key, x))


def resolver_clave_del_documento(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]],
                                 pages: List[str], tables: Optional[List[List[List[str]]]] = None) -> int:
    """Aplica la clave del documento (ver el docstring del módulo). Devuelve cuántas preguntas resolvió."""
    lines = _lines(pages)
    if not lines:
        return 0
    for q in questions:
        if q.get("type") == "matching" and q["data"].get("col_b"):
            inicio = _find_anchor(lines, q["data"].get("stem") or "", 0) or 0
            q["_rotulos_b"] = etiquetas_en_documento(lines, q["data"]["col_b"], inicio)
    try:
        return _debajo(questions, answer_key, lines) + _del_final(questions, answer_key, lines, tables)
    finally:
        for q in questions:
            q.pop("_rotulos_b", None)
