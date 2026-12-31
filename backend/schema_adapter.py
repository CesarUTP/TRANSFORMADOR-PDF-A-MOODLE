"""
schema_adapter.py — JSON estructurado del modelo (RESPONSE_SCHEMA) → la
forma que ya consumen el editor, el validador y xml_builder.

El modo "json" cambia CÓMO el modelo entrega la información, no qué
recibe el resto del sistema: este adaptador produce exactamente el mismo
{questions, answer_key} que antes salía de parser.py, así que el frontend
y la generación del XML no cambian.

    questions:  [{"num", "type", "data": {...}}]
    answer_key: {num: {"type", "answer", ["pairs"]}}

Las convenciones de ese formato (letras A, B... en opciones; " | " para
varias correctas; "1-a; 2-b" en emparejamiento; "[A: x / y]" en cloze con
clave "A. x; B. y"; SIN_RESPUESTA cuando el documento no marca nada) son
las mismas que ya validan validator.py y xml_builder.py.

Esas convenciones son texto con separadores (« | », « / »), y una opción cuyo
propio texto los contiene ("x | y", "10 / 2") no sobrevive a partirse. Por eso
adapt() entrega TAMBIÉN las respuestas por índice, tomadas directamente de la
salida estructurada del modelo (opciones con su bandera "correcta"):
answer_key[n]["correct_idx"] en multichoice y answer_key[n]["huecos"] en cloze
(ver modelo.py, «Respuestas por índice»). El texto unido se sigue generando
tal cual, para compatibilidad, pero ya no es la fuente de verdad.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from patrones import entre_parentesis
from config import TRANSCRIPTION_FAILED_MARKER
from answer_matching import normalizar_numero, split_answers
from clave_documento import numero_con_unidad
import completar_documento
import ordenar
import ordenar_documento
from modelo import SIN_RESPUESTA, Clave, HuecoClave, Pregunta, preguntas_a_dicts

logger = logging.getLogger(__name__)

# Tope de la retroalimentación: el mismo que valida validator.py (5000) al
# generar el XML. El límite anterior (2000) cortaba en silencio una
# justificación larga del documento; ahora solo se corta lo que el validador
# rechazaría de todos modos, y se deja registro.
MAX_FEEDBACK = 5000
_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_TF = {
    "verdadero": "Verdadero", "verdadera": "Verdadero", "cierto": "Verdadero", "cierta": "Verdadero",
    "correcto": "Verdadero", "correcta": "Verdadero", "true": "Verdadero", "v": "Verdadero",
    "c": "Verdadero", "t": "Verdadero",
    "falso": "Falso", "falsa": "Falso", "incorrecto": "Falso", "incorrecta": "Falso",
    "false": "Falso", "f": "Falso",
}
# Marcadores de hueco en el enunciado de un cloze: [A], [ A ], [a]...
_SLOT = re.compile(r"\[\s*([A-Za-z])\s*\]")


# LaTeX dañado por el JSON: si la IA escribe «\frac» sin escapar la barra,
# «\f» llega como salto de página y queda «rac{4}{4}» (visto con Gemini en
# el botón «Escribir con IA»). \f y \b nunca son texto legítimo de un
# examen; \t, \r y \n solo se reparan dentro de \( … \) y seguidos de letra
# (\theta, \rightarrow, \neq…), para no tocar tabulaciones ni saltos reales.
_CTRL_SIEMPRE = {"\x0c": "\\f", "\x08": "\\b"}
_CTRL_FORMULA = re.compile(r"[\t\r\n](?=[A-Za-z])")
_FORMULA = re.compile(entre_parentesis())
# Fuera de \( … \) solo cuando lo que queda es, entero, el resto de una orden de LaTeX (3.36): «2H2 + O2 → 2H2O» llegaba
# con «\rightarrow» partido en un salto de renglón y «ightarrow» (medido: 6 de 16 preguntas de química). Un tabulador o un
# salto delante de una palabra de verdad no se toca.
_ORDENES = {
    "\t": "imes|heta|ext|frac|riangle|an|anh|au|herefore|ilde|extbf|extit|o",
    "\r": "ightarrow|ightleftharpoons|ight|ho|angle|m|ceil|floor",
    "\n": "eq|abla|otin|eg|ightarrow|earrow|ewline|subseteq",
}
_CTRL_SUELTO = re.compile("|".join(rf"{re.escape(c)}(?:{r})(?![A-Za-zÁÉÍÓÚáéíóúñÑ])" for c, r in _ORDENES.items()))
# «\to», «\tan», «\neg», «\rm»… sueltos también son palabras o sus comienzos: fuera de una fórmula, solo si detrás hay LaTeX.
_DUDOSAS = {"o", "an", "au", "m", "eg", "ext", "angle", "ilde"}


def _orden_suelta(m: "re.Match[str]") -> str:
    c, resto = m.group(0)[0], m.group(0)[1:]
    if resto == "ightarrow":
        return "\\rightarrow"                         # «\nightarrow» no existe: es el salto en que se convirtió «\r»
    if resto in _DUDOSAS and not re.match(r"\s?[{\\(\d_^]", m.string[m.end():m.end() + 2]):
        return m.group(0)
    return {"\t": "\\t", "\r": "\\r", "\n": "\\n"}[c] + resto


def _latex(s: str) -> str:
    for c, r in _CTRL_SIEMPRE.items():
        s = s.replace(c, r)
    if "\t" in s or "\r" in s or "\n" in s:
        s = _CTRL_SUELTO.sub(_orden_suelta, s)
    return _FORMULA.sub(lambda m: _CTRL_FORMULA.sub(
        lambda c: {"\t": "\\t", "\r": "\\r", "\n": "\\n"}[c.group(0)], m.group(0)), s)


# Caracteres de control que el XML no admite. Se quitan al leer: si no, un enunciado hecho solo de ellos pasaba
# por escrito y salía vacío en el XML.
_INVISIBLES = re.compile("[\x00-\x08\x0e-\x1f\ufffe\uffff]")


def _text(s: Any) -> str:
    """Enunciado: conserva los saltos de línea (código, listas A./B. propias
    del enunciado), solo limpia espacios sobrantes al final de cada línea."""
    lines = [_INVISIBLES.sub("", ln).rstrip() for ln in _latex(str(s or "")).strip().splitlines()]
    return "\n".join(ln for i, ln in enumerate(lines) if ln or (i and lines[i - 1]))


def _line(s: Any) -> str:
    """Opción/elemento: una sola línea."""
    return " ".join(_INVISIBLES.sub("", " ".join(_latex(str(s or "")).split())).split())


def _fiel(s: Any) -> str:
    """Un texto que viene de un Moodle XML: tal como está, con sus saltos y su sangría (una opción puede ser un programa)
    y sus espacios. Aplastarlo a un renglón perdía los saltos y, con ellos, el formato."""
    return _INVISIBLES.sub("", _latex(str(s or "")).replace("\r\n", "\n").replace("\r", "\n")).strip()


# ── Resolución determinista de la clave ─────────────────────────────────────
# Cuando el documento trae una clave separada ("RESPUESTAS: 1. c"), el
# modelo solo COPIA ese texto en clave_texto y la respuesta se resuelve
# aquí, en código. Motivo (medido en tests/eval.py, s01): aun con la clave
# explícita "c) Saturno" y la instrucción de no corregirla, el modelo
# marcaba "Júpiter" — su propio conocimiento le ganaba a la clave. Copiar
# un texto es una tarea que no invita a "corregir"; interpretarlo, sí.

def _norm(s: Any) -> str:
    return " ".join(str(s or "").lower().split()).strip(" .)")


_QNUM_PREFIX = re.compile(r"^\s*\d{1,3}\s*[.)]\s+(?=\S)")

# Una clave en tabla con columnas «Nº  Tipo  Respuesta correcta» («1   múltiple   La planificación…»): el modelo
# a veces copia la FILA entera en vez de la última columna. Se quita el «número + tipo» del principio (los mismos
# nombres de tipo que lee parser.py). Exige el número delante: una respuesta que empiece por una palabra de tipo
# («Ensayo», «Completar el…») no se toca. Antes, con la fila completa, la opción múltiple no se resolvía por la
# clave del documento y la respuesta corta quedaba como «21 respuestacorta Ruido» con confianza alta.
_TABLA_PREFIX = re.compile(
    r"^\s*\d{1,3}\s+(?:m[úu]ltiple|multichoice|verdadero\s*(?:/\s*)?falso|verdaderofalso|ciertofalso|truefalse|"
    r"emparejamiento|matching|completar|cloze|ensayo|essay|respuesta\s*corta|respuestacorta|shortanswer|"
    r"num[ée]rico|numerical|ordenar|ordering)\b[ \t]*", re.I)


def _sin_prefijo_de_tabla(texto: Any) -> str:
    return _TABLA_PREFIX.sub("", str(texto or "").strip(), count=1)

# Flechas con que un documento escribe «1 → a»: Unicode, ASCII y LaTeX
# («1 $\\rightarrow$ a», típico de lo que sale de un chat de IA). Todas se leen
# como «-» antes de buscar los pares; sin esto una clave en LaTeX no se
# reconocía y la respuesta se contaba como «interpretada por la IA».
_FLECHAS = re.compile(r"(?:\$\s*|(?<![\s$])\s+)?\\(?:long)?(?:right|to|mapsto)(?:arrow)?\b\s*\$?|(?<!-)-+>|(?<!=)=+>|[→⇒⟶–—]")


def _pares_de_clave(clave_texto: Any) -> List[Tuple[str, str]]:
    """«1-b, 2-a» / «1 → b» / «1 $\\rightarrow$ b» → [("1", "b"), ("2", "a")]."""
    texto = _FLECHAS.sub("-", _sin_prefijo_de_tabla(clave_texto))
    return re.findall(r"(?<!\d)(\d+)\s*[-.:]\s*([A-Za-z])\b", texto)


def _clave(q: dict) -> str:
    """clave_texto sin el número de la pregunta que a veces antepone el
    modelo al copiar la línea de la clave ("9. 50" → "50", "1. c" → "c").
    No aplica a emparejamiento, donde "1-b" es parte de la respuesta."""
    raw = _sin_prefijo_de_tabla(q.get("clave_texto"))
    if q.get("tipo") == "matching":
        return raw
    return _QNUM_PREFIX.sub("", raw, count=1)


def _key_letters(clave: str) -> List[str]:
    """ "c" / "b, d" / "C." / "b y d" → ["c"] / ["b", "d"]. [] si la clave
    no es una lista de rótulos sueltos (ej. trae el texto de la opción).
    Solo "y" se trata como conjunción ("b y d" → ["b", "d"]): "e" NO,
    porque también es una letra de opción válida y "b, e" perdía la opción
    e ("b, e" → ["b"], en vez de ["b", "e"])."""
    tokens = re.split(r"\s*(?:,|;|/|\||\by\b|\s)\s*", clave.strip())
    tokens = [t.strip(" .)(") for t in tokens if t.strip(" .)(")]
    if tokens and all(re.fullmatch(r"[A-Za-z]|\d{1,2}", t) for t in tokens):
        return [t.lower() for t in tokens]
    return []


def _resolve_mc_from_key(clave: str, opts: List[dict]) -> List[int]:
    """Índices de las opciones que indica la clave literal; [] si no se
    puede resolver con certeza (entonces se usa lo que marcó el modelo)."""
    clave = (clave or "").strip()
    if not clave or not opts:
        return []
    labels = [_norm(o.get("letra_original")) for o in opts]
    letters = _key_letters(clave)
    if letters:
        idxs = [_index_for_label(L, labels, len(opts)) for L in letters]
        if all(i is not None for i in idxs):
            return idxs
    else:
        # "C. Rusia" / "c) Ambas": rótulo + texto → vale si ambos coinciden.
        m = re.match(r"^\s*([A-Za-z]|\d{1,2})\s*[.)\-:]\s*(\S.*)$", clave)
        if m:
            idx = _index_for_label(m.group(1).lower(), labels, len(opts))
            if idx is not None and _norm(opts[idx].get("texto")) == _norm(m.group(2)):
                return [idx]
    # Clave con el texto de la(s) opción(es), también cuando parece un rótulo y no hay ninguno así: «6», con las
    # opciones «A. 6» y «B. 3» (antes la respuesta salía como deducida por la IA).
    wanted = [_norm(x) for x in split_answers(clave)]
    hits = [i for i, o in enumerate(opts) if _norm(o.get("texto")) in wanted]
    return hits if len(hits) == len(wanted) else []


def _index_for_label(label: str, labels: List[str], n: int):
    if label in labels:
        return labels.index(label)
    # Opciones sin rótulo propio: la letra o el número de la clave es su
    # posición (a=1, "1"=1) — letra_original documenta ambos casos ("a",
    # "B", "1"...), pero antes solo se resolvía por posición una letra; una
    # clave puramente numérica ("2") sin ninguna opción rotulada no
    # resolvía nada y caía en lo que marcó el modelo en vez de en la clave
    # literal del documento.
    if not any(labels):
        if len(label) == 1 and label.isalpha():
            i = ord(label) - ord("a")
            return i if 0 <= i < n else None
        if label.isdigit():
            i = int(label) - 1
            return i if 0 <= i < n else None
    return None


def _multichoice(q: dict) -> Tuple[dict, str, List[int]]:
    """(data, texto de la respuesta, índices correctos base 0 en el mismo orden
    que el texto; [] si no hay respuesta)."""
    opts = [o for o in (q.get("opciones") or []) if str(o.get("texto", "")).strip()][:len(_LETTERS)]
    texto_de = _fiel if q.get("_de_xml") else _line
    options = {_LETTERS[i]: texto_de(o["texto"]) for i, o in enumerate(opts)}
    from_key = _resolve_mc_from_key(_clave(q), opts)
    if from_key:
        idx = list(from_key)
    else:
        idx = [i for i, o in enumerate(opts) if o.get("correcta")]
        if not q.get("respuesta_marcada", True):
            idx = []
        # Todas las opciones marcadas (ej. las 4 en rojo): esa marca no señala
        # una respuesta (lo dice el propio prompt, REGLA 8) — antes el modelo
        # la ignoraba y las 4 salían como correctas (tests/eval x04). Se deja
        # sin respuesta para que el docente decida; una clave explícita
        # ("a, b, c, d") sí se respeta, y se resuelve arriba.
        # En un XML no es una marca dudosa: es lo que el archivo dice (todas son correctas) y se respeta.
        elif len(opts) >= 2 and len(idx) == len(opts) and not q.get("_de_xml"):
            idx = []
    correct = [options[_LETTERS[i]] for i in idx]
    answer = " | ".join(correct) if correct else SIN_RESPUESTA
    return {"stem": _text(q.get("enunciado")), "options": options}, answer, idx


def _truefalse(q: dict) -> Tuple[dict, str]:
    raw = _clave(q) or str(q.get("respuesta_texto") or "").strip()
    if _clave(q):
        q = {**q, "respuesta_marcada": True}
    first = raw.split()[0].strip(".,;:()").lower() if raw else ""
    answer = _TF.get(first, SIN_RESPUESTA) if q.get("respuesta_marcada", True) else SIN_RESPUESTA
    return {"stem": _text(q.get("enunciado"))}, answer


def _matching(q: dict) -> Tuple[dict, str, Dict[str, str]]:
    left = [(_fiel if q.get("_de_xml") else _line)(x) for x in (q.get("items_izquierda") or []) if str(x).strip()]
    right = [_line(x) for x in (q.get("items_derecha") or []) if str(x).strip()]
    col_a = {str(i + 1): t for i, t in enumerate(left)}
    col_b = {_LETTERS[i].lower(): t for i, t in enumerate(right[:len(_LETTERS)])}
    pairs: Dict[str, str] = {}
    # Clave compacta del documento ("1-b, 2-a"): se aplica tal cual, en
    # código, si todos los pares caen dentro de las columnas.
    key_pairs = _pares_de_clave(q.get("clave_texto"))
    if key_pairs and all(1 <= int(n) <= len(left) and ord(L.lower()) - 96 <= len(col_b) for n, L in key_pairs):
        pairs = {str(int(n)): L.lower() for n, L in key_pairs}
    # Sin clave en el documento (respuesta_marcada=false) las parejas que el
    # modelo devuelva las resolvió él con su conocimiento, no las leyó del
    # documento: se descartan (tests/eval x12: 4 de 4 emparejamientos sin clave
    # salían resueltos). La clave compacta y las tablas de marcas siguen valiendo.
    unmarked = q.get("respuesta_marcada", True) is False
    for p in ([] if (pairs or unmarked) else (q.get("parejas") or [])):
        li, ri = p.get("izquierda"), p.get("derecha")
        if isinstance(li, int) and isinstance(ri, int) and 1 <= li <= len(left) and 1 <= ri <= len(col_b):
            pairs[str(li)] = _LETTERS[ri - 1].lower()
    ordered = sorted(pairs.items(), key=lambda kv: int(kv[0]))
    answer = "; ".join(f"{k}-{v}" for k, v in ordered) if ordered else SIN_RESPUESTA
    data = {"stem": _text(q.get("enunciado")), "col_a": col_a, "col_b": col_b}
    if q.get("origen_tabla"):
        data["from_table"] = True
    return data, answer, dict(ordered)


def _elementos(q: dict) -> List[dict]:
    """Los elementos de una pregunta de ordenar, sin los espacios donde el estudiante escribe («( ) Telofase», «___ Profase»)."""
    return [e for e in q.get("elementos") or [] if _HUECO_DELANTE.sub("", str(e.get("texto", ""))).strip()][:ordenar.MAX_ELEMENTOS]


_HUECO_DELANTE = re.compile(r"^\s*(?:\(\s*\)|\[\s*\]|_{2,})\s*(?=\S)")


_PIDE_ORDEN = re.compile(r"\b(?:orden(?:e|en|a|ar|ando)|orden\s(?:correcto|l[oó]gico|cronol[oó]gico|ascendente|descendente)|secuencia|cronol[oó]gic|enumer[ea]|numer[ea]r?)", re.I)
_ES_UNA_SECUENCIA = re.compile(r"(?:[a-z]|\d{1,2})(?:(?:\s?[-–,;>→]\s?|\s)(?:[a-z]|\d{1,2})){2,25}\.?", re.I)
AVISO_TIPO = "Comprueba el tipo de pregunta: {}."


def _su_tipo_de_verdad(q: dict) -> dict:
    """La IA confunde «Ordenar» con sus vecinas. Solo se corrige lo que se demuestra con lo mismo que devolvió: un
    emparejamiento cuya otra columna son los lugares 1…n; una de «ordenar» cuyos elementos son ya secuencias («1-3-2-4»), que
    son opciones; y una de «ordenar» sin elementos, que es de desarrollo. Queda dicho en «Revisar»."""
    tipo = q.get("tipo")
    if q.get("_de_xml"):
        return q
    if tipo == "matching" and _PIDE_ORDEN.search(str(q.get("enunciado") or "")):
        izquierda = [str(x) for x in q.get("items_izquierda") or [] if str(x).strip()]
        lugares = [re.sub(r"\W|[ºª]", "", str(x)) for x in q.get("items_derecha") or [] if str(x).strip()]
        if len(izquierda) >= ordenar.MIN_ELEMENTOS and sorted(lugares) == sorted(str(k) for k in range(1, len(izquierda) + 1)):
            suyo = {p.get("izquierda"): p.get("derecha") for p in q.get("parejas") or [] if isinstance(p, dict)}
            puesto = {i: int(lugares[d - 1]) for i, d in suyo.items() if isinstance(d, int) and 1 <= d <= len(lugares)}
            return {**q, "tipo": "ordering", "elementos": [{"letra_original": "", "texto": t, "lugar": puesto.get(i, 0)}
                                                          for i, t in enumerate(izquierda, 1)]}
    if tipo != "ordering":
        return q
    elementos = _elementos(q)
    textos = [str(e.get("texto") or "") for e in elementos]
    if len(elementos) < ordenar.MIN_ELEMENTOS:
        return {**q, "tipo": "essay", "_aviso_tipo": AVISO_TIPO.format("pide un orden, pero no trae los elementos")}
    if all(_ES_UNA_SECUENCIA.fullmatch(" ".join(t[:200].split())) for t in textos) and len({tuple(sorted(re.findall(r"[a-z]|\d+", t.lower()))) for t in textos}) == 1:
        clave = _clave(q).strip(" .()").lower()
        rotulos = [str(e.get("letra_original") or "").strip(" .)(").lower() or ordenar.LETRAS[i] for i, e in enumerate(elementos)]
        return {**q, "tipo": "multichoice", "opciones": [{"letra_original": r, "texto": t, "correcta": r == clave} for r, t in zip(rotulos, textos)],
                "_aviso_tipo": AVISO_TIPO.format("sus opciones son secuencias")}
    return q


def _orden_de_la_clave(q: dict, textos: List[str]) -> ordenar.Lectura:
    rotulos = [str(e.get("letra_original") or "").strip(" .)(-") for e in _elementos(q)]
    return ordenar.leer_clave(_sin_prefijo_de_tabla(q.get("clave_texto")), textos, rotulos if all(rotulos) else None)


def _textos_de_elementos(q: dict) -> Tuple[List[str], Optional[List[int]]]:
    """Los elementos, sin el espacio para contestar ni el número de su lugar, y ese lugar si lo traían escrito."""
    return ordenar.separar_lugares([_line(_HUECO_DELANTE.sub("", str(e["texto"]))) for e in _elementos(q)])




def _ordering(q: dict) -> Tuple[dict, str, Optional[List[str]]]:
    """(data, texto de la clave, letras en su orden). Los elementos quedan como están en el documento; el orden sale de la
    clave escrita, leída en código, o del lugar que el modelo dice haber visto marcado. Sin eso, sin respuesta: que ya
    estén en un orden que parece correcto no es una marca."""
    de_xml = bool(q.get("_de_xml"))
    elementos = _elementos(q)
    textos, escritos = ([_fiel(e["texto"]) for e in elementos], None) if de_xml else _textos_de_elementos(q)
    items = {ordenar.LETRAS[i]: t for i, t in enumerate(textos)}
    data: Dict[str, Any] = {"stem": _text(q.get("enunciado")), "items": items}
    lectura = ordenar.Lectura(None) if de_xml else _orden_de_la_clave(q, textos)
    orden = lectura.orden
    if str(q.get("clave_texto") or "").strip() and not de_xml:
        data["_clave_orden"] = _sin_prefijo_de_tabla(q["clave_texto"])      # ordenar_documento la vuelve a leer con el documento
    if lectura.dudosa:
        data["avisos_ia"] = [ordenar_documento.AVISO_DUDOSO.format(" ".join(str(q.get("clave_texto")).split())[:60])]
    elif orden is None and (escritos or q.get("respuesta_marcada", True)):
        lugares = escritos or [e.get("lugar") for e in elementos]
        if len(lugares) >= ordenar.MIN_ELEMENTOS and all(isinstance(x, int) for x in lugares) and sorted(lugares) == list(range(1, len(lugares) + 1)):
            orden = sorted(range(len(lugares)), key=lambda i: lugares[i])
    letras = [ordenar.LETRAS[i] for i in orden] if orden else None
    return data, ordenar.escrito(letras) if letras else SIN_RESPUESTA, letras


def _cloze(q: dict) -> Tuple[dict, str, List[HuecoClave]]:
    """(data, texto de la clave, estructura de cada hueco). El enunciado lleva
    «[A: x / y]» y la clave «A. x», como siempre; la estructura trae las
    opciones de cada hueco como LISTA y sus correctas por índice, para que una
    opción como «10 / 2» o «x | y» no se parta."""
    text = _latex(str(q.get("enunciado") or "")).strip()
    huecos = q.get("huecos") or []
    by_letter = {}
    for i, h in enumerate(huecos):
        letter = (str(h.get("marcador") or "").strip()[:1] or _LETTERS[i]).upper()
        by_letter[letter] = h

    key_parts: List[str] = []
    estructura: List[HuecoClave] = []

    def render(m: re.Match) -> str:
        letter = m.group(1).upper()
        h = by_letter.get(letter)
        if not h:
            return m.group(0)
        # El texto de la opción se conserva TAL CUAL (antes, " / " dentro de
        # una opción se compactaba a "/" para no partirla: eso alteraba el
        # contenido del docente). El texto unido con " / " sigue siendo
        # ambiguo si una opción lo contiene, pero la estructura por índice no.
        listadas = [o for o in h.get("opciones") or [] if str(o.get("texto", "")).strip()]
        opts = [_line(o["texto"]) for o in listadas]
        idx = [i for i, o in enumerate(listadas) if o.get("correcta")]
        if idx and q.get("respuesta_marcada", True):
            key_parts.append(f"{letter}. {' | '.join(opts[i] for i in idx)}")
            estructura.append(HuecoClave(letter, opts, idx))
            return f"[{letter}: {' / '.join(opts)}]"
        # Mismo convenio que el formato de texto (REGLA 5): el hueco sin
        # respuesta lleva SIN_RESPUESTA dentro de los corchetes y en la clave.
        key_parts.append(f"{letter}. {SIN_RESPUESTA}")
        estructura.append(HuecoClave(letter, [SIN_RESPUESTA] + opts, []))
        return f"[{letter}: {' / '.join([SIN_RESPUESTA] + opts)}]"

    rendered = _SLOT.sub(render, text)
    answer = "; ".join(key_parts) if key_parts else SIN_RESPUESTA
    return {"text": rendered}, answer, estructura


def _plain(q: dict, qtype: str) -> Tuple[dict, str]:
    stem = _text(q.get("enunciado"))
    if qtype == "essay":
        data = {"stem": stem}
        info = _text(q.get("info_calificador"))
        if info:                        # la rúbrica (Moodle XML importado o Cato): «Información para el calificador»
            data["info_calificador"] = info
        return data, "respuesta abierta, se califica manualmente"
    key = _INVISIBLES.sub("", _clave(q)).strip()
    if key and qtype == "numerical" and not q.get("_de_xml") and normalizar_numero(key) is None:
        return {"stem": stem}, numero_con_unidad(key) or key       # «75 km/h», «x = 4»: con la unidad quedaba fuera
    if key:
        return {"stem": stem}, key
    raw = _INVISIBLES.sub("", str(q.get("respuesta_texto") or "")).strip()
    if not raw or not q.get("respuesta_marcada", True):
        return {"stem": stem}, SIN_RESPUESTA
    return {"stem": stem}, raw


def _desde_clave(q: dict, qtype: str) -> bool:
    """¿La respuesta de esta pregunta se resolvió en código desde una clave
    explícita del documento (clave_texto)?"""
    if qtype == "multichoice":
        opts = [o for o in (q.get("opciones") or []) if str(o.get("texto", "")).strip()][:len(_LETTERS)]
        return bool(_resolve_mc_from_key(_clave(q), opts))
    if qtype == "truefalse":
        raw = _clave(q)
        return bool(raw) and raw.split()[0].strip(".,;:()").lower() in _TF
    if qtype == "matching":
        key_pairs = _pares_de_clave(q.get("clave_texto"))
        left = [x for x in (q.get("items_izquierda") or []) if str(x).strip()]
        right = [x for x in (q.get("items_derecha") or []) if str(x).strip()][:len(_LETTERS)]
        return bool(key_pairs) and all(1 <= int(n) <= len(left) and ord(L.lower()) - 96 <= len(right) for n, L in key_pairs)
    if qtype == "ordering":
        return not q.get("_de_xml") and _orden_de_la_clave(q, _textos_de_elementos(q)[0]).orden is not None
    if qtype == "cloze":
        return bool(q.get("_clave_repartida")) or _cloze_coincide_con_clave(q)
    return False


def _cloze_coincide_con_clave(q: dict) -> bool:
    """«Completar»: el documento trae una clave separada y la opción correcta de
    CADA hueco que devolvió la IA aparece en ella (como palabras completas). Si
    la IA «corrigió» la clave o no hay clave, no se atribuye al documento: la
    respuesta queda como de la IA. Es solo una etiqueta; la respuesta no cambia."""
    clave = _norm(q.get("clave_texto"))
    huecos = q.get("huecos") or []
    if not clave or not huecos:
        return False
    for h in huecos:
        correctas = [_norm(_line(o.get("texto"))) for o in (h.get("opciones") or []) if o.get("correcta")]
        if not correctas:
            return False
        for texto in correctas:
            if not texto or not re.search(r"(?<!\w)" + re.escape(texto) + r"(?!\w)", clave):
                return False
    return True


# Tipo de la tabla «RESPUESTAS» (parser.parse_answer_key) → tipo del modelo.
_TIPO_DE_TABLA = {"multichoice": "multichoice", "truefalse": "truefalse", "matching": "matching", "cloze": "cloze",
                  "essay": "essay", "shortanswer": "shortanswer", "numerical": "numerical", "ordering": "ordering"}


def rellenar_claves_desde_tabla(payload: dict, tabla: dict) -> int:
    """Copia la clave del DOCUMENTO en `clave_texto` de las preguntas donde el modelo la dejó VACÍA. Devuelve cuántas.

    Pasaba así: el documento trae una tabla «RESPUESTAS» (Nº, Tipo, Respuesta correcta) y el prompt le pide al
    modelo copiarla en `clave_texto`, pero a veces la deja vacía en todas y se queda con sus propias marcas. Las
    respuestas pueden ser correctas, pero el código no las puede atribuir al documento y las etiqueta «interpretada
    por la IA»: en un parcial de 38 preguntas, 35 salieron «para revisar» sin necesidad. La tabla la lee parser.py
    en código; aquí se copia lo mismo que debió copiar el modelo, y adapt() la resuelve como siempre (la clave del
    documento manda sobre lo que marcó el modelo).

    Solo si la numeración se puede confiar, de punta a punta: la tabla tiene exactamente las filas 1..N, el modelo
    devolvió exactamente N preguntas y el TIPO de cada fila coincide con el de su pregunta. Si algo no cuadra (el
    modelo omitió o partió una pregunta, o la tabla es de otro examen) no se toca nada: un número desalineado
    pondría la clave de una pregunta en otra. Nunca pisa un `clave_texto` que el modelo sí copió."""
    if not tabla:
        return 0
    preguntas = sorted(payload.get("preguntas") or [], key=lambda q: (q.get("orden") or 0))
    if not preguntas or set(tabla) != set(range(1, len(preguntas) + 1)):
        return 0
    for num, q in enumerate(preguntas, start=1):
        if _TIPO_DE_TABLA.get(str((tabla[num] or {}).get("type"))) != q.get("tipo"):
            return 0
    rellenadas = 0
    for num, q in enumerate(preguntas, start=1):
        respuesta = str((tabla[num] or {}).get("answer") or "").strip()
        if q.get("tipo") == "essay" or not respuesta or str(q.get("clave_texto") or "").strip():
            continue
        q["clave_texto"] = respuesta
        rellenadas += 1
    return rellenadas


MAX_CONTEXTO = 20_000


def _compartidos(raw_qs: List[dict]) -> List[Tuple[str, bool]]:
    """Por cada pregunta, (su enunciado compartido, ¿es la única de su grupo?). El modelo lo escribe UNA vez, en la
    primera pregunta del grupo («enunciado_compartido»), y marca las siguientes («sigue_enunciado_compartido»)."""
    textos: List[str] = []
    vigente = ""
    for i, q in enumerate(raw_qs):
        propio = _text(q.get("enunciado_compartido"))[:MAX_CONTEXTO]
        if propio:
            vigente = propio
        elif q.get("sigue_enunciado_compartido") is not True:
            # Una pregunta que recuperó un reintento no sabe de grupos: no corta el grupo si la que sigue continúa.
            siguiente = next((o for o in raw_qs[i + 1:] if not o.get("_rescatada")), None)
            if not (q.get("_rescatada") and siguiente is not None and siguiente.get("sigue_enunciado_compartido") is True):
                vigente = ""
        textos.append(vigente)
    # «Único de su grupo» vuelve a ser parte del enunciado cuando lo dice la IA; lo que trae un XML se conserva tal cual.
    return [(t, bool(t) and not (i > 0 and textos[i - 1] == t) and not (i + 1 < len(textos) and textos[i + 1] == t)
             and not raw_qs[i].get("_de_xml"))
            for i, t in enumerate(textos)]


def _repite_el_contexto(texto: str, contexto: str) -> bool:
    """¿El enunciado empieza repitiendo el compartido como un bloque aparte? Solo entonces se puede quitar: si la
    frase sigue («Según el texto, ¿qué…?») o solo coinciden las primeras palabras, quitarlo mutilaría la pregunta."""
    resto = texto[len(contexto):]
    if not texto.startswith(contexto) or not resto.strip() or not resto[0].isspace():
        return False
    return resto.lstrip(" \t").startswith("\n") or contexto.endswith((".", ":", "?", "!", "…", "»", "”", '"'))


def _poner_contexto(p: Pregunta, contexto: str, solo: bool, de_xml: bool = False) -> None:
    """Anota el enunciado compartido. Si el modelo lo repitió al principio del enunciado, se quita de allí; y si
    ninguna otra pregunta lo comparte, no es un grupo: vuelve a ser parte del enunciado (no se pierde nada).
    De un XML (`de_xml`) no se quita nada: el compartido ya viene separado."""
    es_cloze = p.tipo == "cloze"
    texto = (p.text if es_cloze else p.stem) or ""
    if not de_xml and _repite_el_contexto(texto, contexto):
        texto = texto[len(contexto):].strip()
    if solo:
        texto = f"{contexto}\n{texto}".strip()
    else:
        p.contexto = contexto
    if es_cloze:
        p.text = texto
    else:
        p.stem = texto


# ── La respuesta de la IA, con la forma que el adaptador espera ─────────────
# La IA responde con un esquema JSON, pero un JSON reparado, un modelo de respaldo o un XML raro pueden traer otra
# forma: «preguntas» nula o un número, una opción que es un texto suelto, «orden» = "Z", NaN… Antes eso era un error
# interno (500) y se perdía la conversión entera (ataque al motor, 4-dic-2026). Lo que ya tiene la forma correcta NO
# se toca (el XML de siempre no cambia); lo que no, se lleva a la forma más prudente: texto vacío, lista vacía,
# «no es la correcta». Nunca inventa una respuesta.

_CAMPOS_TEXTO = ("tipo", "enunciado", "clave_texto", "respuesta_texto", "enunciado_compartido", "retroalimentacion",
                 "info_calificador", "confianza", "letra_original", "texto", "marcador")
_CAMPOS_SI_NO = ("respuesta_marcada", "origen_tabla", "sigue_enunciado_compartido", "comparte_imagen_anterior", "correcta")


def _texto_seguro(v: Any) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, bool) or v is None:
        return ""
    if isinstance(v, (int, float)):
        return str(v) if v == v and v not in (float("inf"), float("-inf")) else ""
    if isinstance(v, list):
        return " ".join(_texto_seguro(x) for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)).strip()
    return ""


def _entero_seguro(v: Any):
    """Un entero, o None si no lo es (NaN, infinito, texto que no es número, verdadero/falso)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v == v and abs(v) < 1e15 else None
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d{1,15}\s*", v):
        return int(v)
    return None


def _limpiar_campos(d: dict) -> dict:
    for k in _CAMPOS_TEXTO:
        if k in d and not isinstance(d[k], str):
            d[k] = _texto_seguro(d[k])
    for k in _CAMPOS_SI_NO:
        if k in d and not isinstance(d[k], bool):
            # Un «sí» que no es verdadero/falso no cuenta: nunca se marca una correcta por un valor raro.
            d[k] = False
    return d


def _opciones_seguras(v: Any) -> list:
    out = []
    for o in v if isinstance(v, list) else []:
        if isinstance(o, dict):
            out.append(_limpiar_campos(o))
        elif isinstance(o, str):
            out.append({"letra_original": "", "texto": o, "correcta": False})
    return out


def con_la_forma(valor: Any, esquema: dict) -> Any:
    """`valor` (el JSON de la IA) con los tipos que pide `esquema`: lo que ya cumple queda igual; un número donde va un
    texto se escribe como texto, y lo que no se entiende queda vacío, en «no» o fuera de su lista. Los campos
    obligatorios que falten se ponen vacíos: así ningún paso posterior tropieza con un dato raro."""
    tipo = esquema.get("type")
    if tipo == "object":
        valor = valor if isinstance(valor, dict) else {}
        propiedades = esquema.get("properties") or {}
        salida = {k: con_la_forma(v, propiedades[k]) if k in propiedades else v for k, v in valor.items()}
        for k in esquema.get("required") or ():
            if k not in salida and k in propiedades:
                salida[k] = con_la_forma(None, propiedades[k])
        return salida
    if tipo == "array":
        de = esquema.get("items") or {}
        lista = valor if isinstance(valor, list) else []
        if de.get("type") == "object":
            lista = [x for x in lista if isinstance(x, dict)]
        elif de.get("type") == "integer":
            lista = [x for x in lista if _entero_seguro(x) is not None]
        return [con_la_forma(x, de) for x in lista]
    if tipo == "string":
        return _texto_seguro(valor)
    if tipo == "integer":
        return _entero_seguro(valor)
    if tipo == "boolean":
        return valor is True
    return valor


def parejas_desde_uno(q: Dict[str, Any]) -> None:
    """Las parejas se piden contando desde 1. Si la IA contó desde 0 (medido en 3 de 3 emparejamientos de una misma
    respuesta), se pasan: tal como llegaban se perdía la primera y todas las demás quedaban corridas."""
    pares = [p for p in q.get("parejas") or [] if isinstance(p, dict)]
    for lado, items in (("izquierda", "items_izquierda"), ("derecha", "items_derecha")):
        n = len(q.get(items) or [])
        valores = [p.get(lado) for p in pares]
        if n and valores and all(isinstance(v, int) for v in valores) and min(valores) == 0 and max(valores) < n:
            for p in pares:
                p[lado] += 1


def sanear_payload(payload: Any) -> dict:
    """La respuesta de la IA con la forma que esperan adapt() y el resto (in situ cuando ya es un dict)."""
    if not isinstance(payload, dict):
        return {"preguntas": []}
    crudas = payload.get("preguntas")
    preguntas = []
    for q in crudas if isinstance(crudas, list) else []:
        if not isinstance(q, dict):
            continue
        _limpiar_campos(q)
        if "orden" in q and not (isinstance(q["orden"], int) and not isinstance(q["orden"], bool)):
            q["orden"] = _entero_seguro(q["orden"])
        if "pagina" in q and not (isinstance(q["pagina"], int) and not isinstance(q["pagina"], bool)):
            q["pagina"] = _entero_seguro(q["pagina"])
        if "opciones" in q and not (isinstance(q["opciones"], list) and all(isinstance(o, dict) for o in q["opciones"])):
            q["opciones"] = _opciones_seguras(q["opciones"])
        elif isinstance(q.get("opciones"), list):
            for o in q["opciones"]:
                _limpiar_campos(o)
        for k in ("items_izquierda", "items_derecha"):
            if k in q and not (isinstance(q[k], list) and all(isinstance(x, str) for x in q[k])):
                q[k] = [_texto_seguro(x) for x in q[k]] if isinstance(q[k], list) else []
        if "elementos" in q:
            q["elementos"] = [e if isinstance(e, dict) else {"texto": _texto_seguro(e)}
                              for e in (q["elementos"] if isinstance(q["elementos"], list) else [])]
            for e in q["elementos"]:
                _limpiar_campos(e)
                e["lugar"] = _entero_seguro(e.get("lugar"))
        if "parejas" in q:
            q["parejas"] = [p for p in (q["parejas"] if isinstance(q["parejas"], list) else [])
                            if isinstance(p, dict) and _entero_seguro(p.get("izquierda")) is not None
                            and _entero_seguro(p.get("derecha")) is not None]
            for p in q["parejas"]:
                p["izquierda"], p["derecha"] = _entero_seguro(p["izquierda"]), _entero_seguro(p["derecha"])
            parejas_desde_uno(q)
        if "huecos" in q:
            huecos = []
            for h in q["huecos"] if isinstance(q["huecos"], list) else []:
                if isinstance(h, dict):
                    _limpiar_campos(h)
                    if "opciones" in h:
                        if not (isinstance(h["opciones"], list) and all(isinstance(o, dict) for o in h["opciones"])):
                            h["opciones"] = _opciones_seguras(h["opciones"])
                        for o in h["opciones"]:
                            _limpiar_campos(o)
                    huecos.append(h)
            q["huecos"] = huecos
        preguntas.append(q)
    payload["preguntas"] = preguntas
    return payload


def adapt(payload: dict) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    """
    Convierte la respuesta del modelo en (questions, answer_key).
    El número de cada pregunta es su posición final (1..N) según "orden",
    igual que la renumeración limpia del formato de texto.
    """
    raw_qs = sorted(sanear_payload(payload)["preguntas"], key=lambda q: (q.get("orden") or 0))
    # Una «c» en un verdadero o falso es «cierto»… salvo que la clave traiga ahí letras de opción («c, a, d»: la de otro examen).
    vf = [q for q in raw_qs if q.get("tipo") == "truefalse"]
    if any(re.fullmatch(r"[abdegh]", _norm(_clave(q))) for q in vf):
        for q in vf:
            q.update(clave_texto="", respuesta_marcada=False)
    preguntas: List[Pregunta] = []
    compartidos = _compartidos(raw_qs)

    for num, q in enumerate(raw_qs, start=1):
        # «Completar» como está en el papel (rayas, «(a) … (b)») y su clave, repartida en los espacios.
        q = _su_tipo_de_verdad(completar_documento.del_payload(q))
        qtype = q.get("tipo")
        if qtype == "cloze" and not q.get("_de_xml"):
            q = completar_documento.con_su_clave(q, str(q.get("clave_texto") or ""), _clave(q))
        pairs = None
        correct_idx = None
        huecos = None
        orden = None
        if qtype == "multichoice":
            data, answer, idx = _multichoice(q)
            correct_idx = idx or None
        elif qtype == "truefalse":
            data, answer = _truefalse(q)
        elif qtype == "matching":
            data, answer, pairs = _matching(q)
        elif qtype == "cloze":
            data, answer, huecos = _cloze(q)
            huecos = huecos or None
        elif qtype == "ordering":
            data, answer, orden = _ordering(q)
        elif qtype in ("essay", "shortanswer", "numerical"):
            data, answer = _plain(q, qtype)
        else:
            # Tipo que el modelo devolvió y el sistema no conoce: la pregunta
            # NO se descarta en silencio. Se conserva con un error, y el modo
            # tolerante (validator.partition_questions) la muestra entre las
            # omitidas con su enunciado para que el docente la revise.
            logger.warning("Pregunta %d con tipo desconocido %r: se conserva como omitida.", num, qtype)
            preguntas.append(Pregunta.desde_dict({
                "num": num, "type": str(qtype or "?"),
                "data": {"stem": _text(q.get("enunciado"))},
                "error": f"El tipo de pregunta «{qtype}» no se reconoce. Revísala y agrégala a mano.",
            }))
            continue
        if q.get("_aviso_tipo"):
            data.setdefault("avisos_ia", []).append(q["_aviso_tipo"])

        # La pregunta pasa por el modelo tipado (modelo.py): los campos que
        # se agregan abajo son atributos, y al final se vuelve al dict de siempre.
        p = Pregunta.desde_dict({"num": num, "type": qtype, "data": data})
        contexto, solo = compartidos[num - 1]
        if contexto:
            _poner_contexto(p, contexto, solo, bool(q.get("_de_xml")))

        # REGLA 11: imagen ilegible y sin respuesta → el validador reconoce
        # este marcador y da el motivo específico ("revisa la imagen a
        # mano") en vez del genérico "no tiene respuesta".
        low_conf = q.get("confianza") == "baja"
        if low_conf and answer == SIN_RESPUESTA:
            if qtype == "cloze":
                p.text = f"{TRANSCRIPTION_FAILED_MARKER} {p.text or ''}".strip()
            else:
                p.stem = f"{TRANSCRIPTION_FAILED_MARKER} {p.stem or ''}".strip()
        elif low_conf:
            p.low_confidence = True

        page = q.get("pagina")
        if isinstance(page, int) and page > 0:
            p.pagina = page

        # Preguntas encadenadas que usan la misma imagen que la anterior,
        # según la IA (que ve las páginas). Marca interna:
        # imagenes.asignar_imagenes la usa y la quita antes de devolver el
        # resultado.
        if isinstance(q.get("comparte_imagen_anterior"), bool):
            p.comparte_imagen = q["comparte_imagen_anterior"]

        # Retroalimentación OPCIONAL: solo si el documento traía una
        # justificación (el modelo la copia; nunca la inventa). Vacía = sin
        # retroalimentación, y el docente puede escribirla en el editor.
        feedback = _text(q.get("retroalimentacion"))
        if feedback:
            if len(feedback) > MAX_FEEDBACK:
                logger.warning("Retroalimentación de la pregunta %d recortada de %d a %d caracteres.",
                               num, len(feedback), MAX_FEEDBACK)
            p.feedback = feedback[:MAX_FEEDBACK]

        # La respuesta salió de una clave explícita del documento (no de una
        # marca ni del modelo): mark_resolver no la sobrescribe con marcas.
        p.respuesta = Clave(tipo=qtype, answer=answer, pairs=pairs,
                            from_key=True if _desde_clave(q, qtype) else None,
                            correct_idx=correct_idx, huecos=huecos, orden=orden)
        preguntas.append(p)

    return preguntas_a_dicts(preguntas)
