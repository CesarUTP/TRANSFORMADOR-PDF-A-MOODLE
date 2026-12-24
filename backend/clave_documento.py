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
from typing import Any, Dict, List, Optional, Tuple

from mark_resolver import _Line, _anchors, _find_anchor, _lines, _norm, etiquetas_en_documento
from modelo import SIN_RESPUESTA

logger = logging.getLogger(__name__)

_TF = {"v": "Verdadero", "verdadero": "Verdadero", "cierto": "Verdadero", "c": "Verdadero",
       "f": "Falso", "falso": "Falso"}

_RESPUESTA_DEBAJO = re.compile(
    r"^\s*(?:respuesta(?:\s+correcta)?|opci[oó]n\s+correcta|resp\.?|rpta?\.?|rta\.?|correcta|ans(?:wer)?|clave|soluci[oó]n|r)"
    r"\s*[:=\-–]\s*(?P<v>\S(?:.*\S)?)\s*$", re.IGNORECASE)
_TITULO_CLAVE = re.compile(
    r"^\s*(?:clave(?:\s+de\s+respuestas?)?|claves?|respuestas(?:\s+correctas)?|hoja\s+de\s+respuestas|solucionario"
    r"|soluci[oó]n(?:es)?|pauta(?:\s+de\s+(?:correcci[oó]n|evaluaci[oó]n))?|respuestario|answer\s*key|answers?"
    r"|tabla\s+de\s+respuestas|plantilla\s+de\s+(?:correcci[oó]n|respuestas))\b(?:\s*:)?\s*(?P<resto>(?:(?!\s).*)?)$",
    re.IGNORECASE)
# «1-B», «1. b», «1) (c)», «1: V», «1 B» (separado solo por espacios: así sale una tabla de un PDF).
_ENTRADA = re.compile(
    r"(?<![\d\w])(?P<n>\d{1,3})\s*(?:[-.):=–]\s*|(?<=\s))(?P<v>\(?[A-Ha-h]\)?(?![\w])|verdadero|falso|cierto|[VFvf](?![\w]))",
    re.IGNORECASE)
_PAR = re.compile(r"(\d{1,2})\s*(?:[-–:=.)]|→|->|=>|⇒)?\s*([A-Za-z])(?![\w])")
# Un renglón de la clave con un valor libre: «12. Evaporación», «Pregunta 30: 90».
_ENTRADA_RENGLON = re.compile(r"^\s*(?:pregunta\s*)?(?P<n>\d{1,3})(?:[ ]*[.):\-–]\s*|[ ]*\t\s*)(?P<v>\S(?:.*\S)?)\s*$",
                              re.IGNORECASE)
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
        v = _valor(valor).strip(" ,;|/")
        # Una letra sola no es la respuesta de una pregunta abierta: la numeración no cuadra.
        return v if (len(v) > 1 or v.isdigit()) and not _ABIERTA.search(v) else None   # «6» sí; «b» no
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


def _solo_valores_cortos(texto: str) -> bool:
    """«1. 5, 2. 7, 3. 25»: tres respuestas o más, seguidas desde la 1, y cada una un número, una letra o V/F (con palabras
    podría ser cualquier frase). Que el número sirva para SU pregunta lo comprueba después quien aplica la clave."""
    entradas = _entradas_de(texto)
    return len(entradas) >= 3 and [n for n, _ in entradas] == list(range(1, len(entradas) + 1)) \
        and all(_NUMERO.fullmatch(_valor(v)) or re.fullmatch(r"[A-Ha-h]", _valor(v)) or _valor(v).lower() in _TF for _, v in entradas)


def _titulo(texto: str) -> Optional[str]:
    """Si el renglón es el título de la clave, lo que trae detrás (quizá la clave misma: «Clave: 1-B, 2-C»)."""
    m = _TITULO_CLAVE.match(texto)
    if not m or len(texto) > 90 or texto.rstrip().endswith("?"):
        return None
    resto = re.sub(r"\([^)]*\)", " ", m.group("resto")).strip(" :.-—–")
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
            if m and (por_num or {}).get(int(m.group("n")), {}).get("type") == "matching" and _PAR.search(m.group("v")):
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
        if q.get("type") != "matching" or m.start() in dentro:
            continue
        cuantas = len(q["data"].get("col_a") or {})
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
        if q.get("type") == "matching":
            cuantas = len(q["data"].get("col_a") or {})
            if m.start() in parejas:
                libre, otra_pareja = parejas[m.start()], cuantas + 1
            elif n <= cuantas:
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


def _contenido_del_examen(por_num) -> set:
    """Textos de las preguntas (enunciados, opciones, columnas del pareo): lo que NO es una clave aunque esté en una tabla."""
    contenido = set()
    for q in por_num.values():
        d = q.get("data") or {}
        for x in [d.get("stem")] + list((d.get("options") or {}).values()) + list((d.get("col_a") or {}).values()) \
                + list((d.get("col_b") or {}).values()):
            n = _norm(x)
            if len(n) >= 4:
                contenido.add(n)
    return contenido


def _entradas_del_final(lines, tables, por_num) -> List[Tuple[int, Any]]:
    """(número, valor ya interpretado para su pregunta, o None si no le sirve) de la clave del final."""
    crudas: List[Tuple[int, str]] = []
    contenido = _contenido_del_examen(por_num)
    for tabla in tables or []:
        filas = [[str(c or "").strip() for c in f] for f in tabla if f]
        if _es_tabla_del_examen(filas, contenido):
            continue                       # la tabla de un pareo del propio examen no es la clave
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


def _del_final(questions, answer_key, lines, tables, pages=None) -> int:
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
_VALOR_ROMANO = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}

_TIPOS = (
    ("multichoice", re.compile(r"selecci[oó]n\s+m[uú]ltiple|opci[oó]n\s+m[uú]ltiple|alternativas|multiple\s+choice"
                               r"|opci[oó]n\s+[uú]nica|m[uú]ltiple", re.IGNORECASE)),
    ("truefalse", re.compile(r"verdadero\s*(?:o|y|/)\s*falso|cierto\s*(?:o|y|/)\s*falso|falso\s*(?:o|y|/)\s*verdadero"
                             r"|true\s*(?:or|/)\s*false|\bv\s*/\s*f\b|\bv\s+o\s+f\b|verdadero|cierto", re.IGNORECASE)),
    ("matching", re.compile(r"pareo|emparejamiento|correspondencia|relaci[oó]n|relacione|asociaci[oó]n|matching"
                            r"|columnas", re.IGNORECASE)),
    ("shortanswer", re.compile(r"respuesta\s+corta|completar|completaci[oó]n|complete|short\s+answer", re.IGNORECASE)),
    ("numerical", re.compile(r"num[eé]rica|problemas?|c[aá]lculos?", re.IGNORECASE)),
)
# Una marca de entrada «N-valor» dentro de un renglón: el número no es parte de otro mayor («3.5») y el separador no
# precede a otro dígito.
_MARCA_ENTRADA = re.compile(r"(?<![\w.,])(\d{1,3})\s*(?:[-–—.):=]|→|->|=>)(?!\d)\s*")
# Con respuestas numéricas («1-756 2-325 3-925»): el guion pegado a un dígito no basta para ver una entrada (podría ser un
# rango o un número negativo), así que solo cuentan cuando los números van SEGUIDOS (1, 2, 3…).
_MARCA_RELAJADA = re.compile(r"(?<![\w.,])(\d{1,3})\s*[-–—:=]\s*")
_NOTA = re.compile(r"\([^()]{3,}\)")
_ENTRADA_PEGADA = re.compile(r"^(?:\s*\d{1,3}\s*[A-Ha-h]\s*[,;]?)+\s*$")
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
    if _ENTRADA_PEGADA.match(t):                                  # «1b 2c 3a»
        return [(int(n), v) for n, v in re.findall(r"(\d{1,3})\s*([A-Ha-h])", t)]
    marcas = list(_MARCA_ENTRADA.finditer(t))
    seguidas: List[Any] = []
    for m in _MARCA_RELAJADA.finditer(t):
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
        if not valor:
            return []                                             # «1-, 2-»: no es una clave
        salida.append((int(m.group(1)), valor))
    return salida


class _Seccion:
    """Una parte de la clave: a qué parte del examen o tipo se refiere (si lo dice) y sus entradas (número, valor)."""

    def __init__(self, ordinal: Optional[int] = None, tipo: Optional[str] = None, pos: int = 0):
        self.ordinal, self.tipo, self.pos = ordinal, tipo, pos
        self.entradas: List[Tuple[int, str]] = []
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


def _es_tabla_del_examen(filas: List[List[str]], contenido: set) -> bool:
    """La tabla de un pareo del propio examen («# | Columna A | Respuesta») no es la clave."""
    if filas and any(_ENCABEZADO_TABLA_EXAMEN.search(c) for c in filas[0]):
        return True
    celdas = [_norm(c) for f in filas for c in f]
    celdas = [c for c in celdas if len(c) >= 4 and not c.isdigit()]
    return sum(1 for c in celdas if c in contenido) >= 2


def _entradas_de_tabla(filas: List[List[str]]) -> List[Tuple[Optional[int], int, str]]:
    """(parte, número, valor) de una tabla de clave: vertical «N | respuesta», con columna «Parte», u horizontal (una fila
    de números y debajo la de respuestas, a veces varias parejas de filas)."""
    filas = [f for f in filas if any(f)]
    if len(filas) < 2:
        return []
    cab = filas[0]
    # Con columna «Parte | N.º | Respuesta».
    if len(cab) >= 3 and _ROTULO_PARTE.match(cab[0].strip(" .:")):
        sal = []
        for f in filas[1:]:
            if len(f) >= 3 and re.fullmatch(r"\d{1,3}\.?", f[1]) and f[2]:
                sal.append((_ordinal(f[0].strip(" .:")), int(f[1].rstrip(".")), f[2]))
        return sal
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
            if all(x for x in nb):
                sal += [(None, int(n.rstrip(".")), v) for n, v in zip(na, nb)]
                i += 2
                continue
        i += 1
    if sal:
        return sal
    # Vertical: «N | valor».
    for f in filas:
        if len(f) >= 2 and re.fullmatch(r"\d{1,3}\.?", f[0]) and any(f[1:]):
            sal.append((None, int(f[0].rstrip(".")), " ".join(c for c in f[1:] if c)))
    return sal if len(sal) >= 2 else []


def _secciones_de_la_clave(lines, tablas, inicio: int, contenido: set,
                           primera: str = "") -> Tuple[List[_Seccion], int]:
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
        for parte, n, v in _entradas_de_tabla(filas):
            if parte is not None and (actual.ordinal != parte):
                nueva(ordinal=parte, pos=j)
            actual.entradas.append((n, v))

    def tablas_hasta(j):
        while pendientes and pendientes[0][0] <= j:
            de_tabla(pendientes.pop(0)[1], j)

    filas_txt: List[List[str]] = []         # una tabla pegada en un TXT: celdas separadas por tabuladores

    def soltar_txt(j):
        if filas_txt:
            de_tabla(list(filas_txt), j)
            filas_txt.clear()

    if primera:
        poner(_entradas_de(primera))
    for j in range(inicio + 1, len(lines)):
        tablas_hasta(j)
        t = lines[j].plain
        if "\t" in t.strip():
            filas_txt.append([c.strip() for c in t.strip().split("\t")])
            continue
        soltar_txt(j)
        if _titulo(t) is not None and any(s.entradas for s in secciones):
            fin = j
            break                                                  # otra clave más abajo (otra versión): no se mezcla
        h = _encabezado_de_parte(t)
        if h:
            ordinal, tipo, resto = h
            nueva(ordinal, tipo, j)
            if ":" in resto:
                poner(_entradas_de(resto.split(":", 1)[1]))
            else:
                poner(_entradas_de(resto.lstrip(" .-–—")))
            continue
        rt = _rotulo_de_tipo(t)
        if rt and (_entradas_de(rt[1]) or not rt[1].strip()):
            nueva(None, rt[0], j)
            poner(_entradas_de(rt[1]))
            continue
        e = _entradas_de(t)
        if e:
            poner(e)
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


def _grupos_del_examen(lines, questions, anclas, key_ini: int, key_fin: int) -> List[Tuple[Optional[int], List[int]]]:
    """Las partes del examen: [(ordinal de su título, [índices de sus preguntas en orden])]. Los títulos son los renglones
    fuera de la clave que abren una parte. Sin títulos, tandas seguidas del mismo tipo."""
    titulos = []
    for j, ln in enumerate(lines):
        if key_ini <= j < key_fin:
            continue
        h = _encabezado_de_parte(ln.plain)
        if h:
            titulos.append((j, h[0]))
    if titulos:
        por_titulo: List[Tuple[Tuple[Optional[int], Optional[int]], List[int]]] = []
        for i, a in enumerate(anclas):
            if a is None or key_ini <= a < key_fin:
                continue
            k = max((n for n, (pos, _o) in enumerate(titulos) if pos <= a), default=None)
            ordinal = titulos[k][1] if k is not None else None
            clave_grupo = (k, ordinal)
            if por_titulo and por_titulo[-1][0] == clave_grupo:
                por_titulo[-1][1].append(i)
            else:
                por_titulo.append((clave_grupo, [i]))
        return [(o, qs) for (_k, o), qs in por_titulo]
    grupos: List[Tuple[Optional[int], List[int]]] = []
    tanda: List[int] = []
    tipo_previo = None
    for i, q in enumerate(questions):
        if anclas[i] is None or key_ini <= anclas[i] < key_fin:
            continue
        if tanda and q.get("type") != tipo_previo:
            grupos.append((None, tanda))
            tanda = []
        tanda.append(i)
        tipo_previo = q.get("type")
    if tanda:
        grupos.append((None, tanda))
    return grupos


def _plan_de_seccion(sec: _Seccion, questions, idx: List[int], impresos) -> Optional[List[Tuple[Dict[str, Any], Any]]]:
    """[(pregunta, valor)] si TODAS las entradas de la sección caben en las preguntas `idx` (su parte); si no, None."""
    qs = [questions[i] for i in idx]
    if not qs:
        return None
    # Un pareo solo en la parte: sus entradas son las parejas «1-D, 2-C…».
    if len(qs) == 1 and qs[0].get("type") == "matching":
        resto = ", ".join(f"{n}-{_NOTA.sub('', v).strip()}" for n, v in sec.entradas)
        v = _interpretar(qs[0], "", resto)
        return [(qs[0], v)] if isinstance(v, dict) else None
    calificables = [q for q in qs if q.get("type") in ("multichoice", "truefalse", "shortanswer", "numerical", "matching")]
    # Los números de la parte: los impresos si están todos y no se repiten; si no, el orden.
    impresos_p = [impresos.get(i) for i in idx]
    if all(n is not None for n in impresos_p) and len(set(impresos_p)) == len(impresos_p):
        por_n = {n: q for n, q in zip(impresos_p, qs)}
    else:
        por_n = {k: q for k, q in enumerate(qs, 1)}
    plan: List[Tuple[Dict[str, Any], Any]] = []
    vistos: Dict[int, Any] = {}
    for n, valor in sec.entradas:
        q = por_n.get(n)
        if q is None:
            return None                                            # un número que esta parte no tiene
        x = _interpretar(q, _valor_corto(q, valor), valor)
        if x is None:
            return None
        if n in vistos and vistos[n] != x:
            return None
        vistos[n] = x
        if x != "":
            plan.append((q, x))
    if len(plan) < 2 and len(calificables) > 1:
        return None
    if len({id(q) for q, _x in plan}) < 0.5 * len(calificables):
        return None
    return plan


def _valor_corto(q: Dict[str, Any], valor: str) -> str:
    """Lo que de verdad contesta la entrada: sin la nota entre paréntesis ni, en verdadero o falso, la explicación."""
    v = _NOTA.sub(" ", valor).strip()
    if q.get("type") == "truefalse":
        m = re.match(r"\(?(verdadero|falso|cierto|[VFvfCc])\)?(?![\w])", v, re.IGNORECASE)
        return m.group(1) if m else v
    return v


def _por_partes(questions, lines, tablas, anclas) -> List[Tuple[Dict[str, Any], Any]]:
    """El plan de respuestas de la clave del final, leída POR PARTES (ver el docstring). [] si no hay o no cuadra."""
    contenido = set()
    for q in questions:
        d = q.get("data") or {}
        for x in [d.get("stem")] + list((d.get("options") or {}).values()) + list((d.get("col_a") or {}).values()) \
                + list((d.get("col_b") or {}).values()):
            n = _norm(x)
            if len(n) >= 4:
                contenido.add(n)
    ultima = max((a for a in anclas if a is not None), default=-1)
    candidatos: List[Tuple[int, str]] = [(j, _titulo(ln.plain)) for j, ln in enumerate(lines) if _titulo(ln.plain) is not None]
    candidatos = [(j, p) for j, p in candidatos if j > -1]
    # Sin título: desde la línea siguiente a la última pregunta (la clave puede ser solo «Parte I: 1-b, …»).
    candidatos.append((ultima, ""))
    mejor: List[Tuple[Dict[str, Any], Any]] = []
    for inicio, primera in candidatos:
        secciones, fin = _secciones_de_la_clave(lines, tablas, inicio, contenido, primera)
        if not secciones or all(not s.rotulada and s is secciones[0] for s in secciones) and len(secciones) == 1:
            continue                                               # una sola sección sin rótulos: la clave corrida (otro camino)
        grupos = _grupos_del_examen(lines, questions, anclas, inicio, fin)
        if not grupos:
            continue
        impresos = _numeros_impresos(lines, questions, anclas, 0)
        usados: set = set()
        plan: List[Tuple[Dict[str, Any], Any]] = []
        buenas = malas = 0
        for k, sec in enumerate(secciones):
            destino = _grupo_de(sec, k, len(secciones), grupos, questions, usados)
            if destino is None:
                malas += 1                                         # habla de una parte que este examen no tiene
                continue
            p = _plan_de_seccion(sec, questions, destino, impresos)
            if p:
                usados.add(tuple(destino))
                plan += p
                buenas += 1
            else:
                malas += 1                                         # sus números o valores no caben en su parte
        # Si la mayoría de las secciones NO encaja con el examen, la clave puede ser de otro: ni las que parecen caber.
        if buenas <= malas:
            continue
        if len(plan) > len(mejor):
            mejor = plan
    return mejor


def _grupo_de(sec: _Seccion, k: int, total: int, grupos, questions, usados: set) -> Optional[List[int]]:
    """El grupo de preguntas del examen al que se refiere la sección de la clave."""
    libres = [(o, qs) for o, qs in grupos if tuple(qs) not in usados]
    if sec.ordinal is not None:
        por_orden = [qs for o, qs in grupos if o == sec.ordinal]
        if len(por_orden) == 1:
            return por_orden[0]
        if not por_orden and sec.ordinal - 1 < len(grupos) and all(o is None for o, _qs in grupos):
            return grupos[sec.ordinal - 1][1]
        return None
    if sec.tipo:
        de_tipo = [qs for o, qs in libres if all(questions[i].get("type") == sec.tipo for i in qs)]
        return de_tipo[0] if de_tipo else None
    if total == len(grupos):                                       # sin rótulos: la k-ésima sección es la k-ésima parte
        return grupos[k][1]
    return None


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
        total = _debajo(questions, answer_key, lines)
        try:
            anclas = _anchors(questions, lines)
            tablas = _tablas_con_posicion(pages, tables)
            for q, valor in _por_partes(questions, lines, tablas, anclas):
                total += 1 if _aplicar(q, answer_key, valor) else 0
        except Exception:  # noqa: BLE001 — la lectura por partes nunca debe tumbar la conversión
            logger.warning("No se pudo leer la clave por partes; se sigue con las demás lecturas.", exc_info=True)
        return total + _del_final(questions, answer_key, lines, tables, pages)
    finally:
        for q in questions:
            q.pop("_rotulos_b", None)
