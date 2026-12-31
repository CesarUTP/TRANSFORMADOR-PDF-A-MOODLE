"""
ordenar_documento.py — las preguntas de «Ordenar» en el documento: sus elementos, el lugar escrito junto a ellos y la clave
que los escribe en su orden (3.35).

La IA dice qué es de ordenar y copia los elementos; el orden correcto lo lee el código, del documento:

  `ubicar`          pone los elementos en el orden EN QUE ESTÁN (la IA a veces los devuelve ya ordenados: una clave «3, 1, 4, 2»
                    se leería mal) y anota con qué está rotulado cada uno («a)», «1.») y qué número tiene escrito al lado;
  `clave_escrita`   «Orden correcto: Profase → Metafase → …», o los elementos uno por renglón en la clave del final;
  `poner_lugares`   «(3) Telofase», «Telofase ___3___», la columna «Orden» de una tabla;
  `sin_demostrar`   quita el orden que puso la IA y el documento no dice. Que los elementos ya vengan en un orden que parece
                    correcto no es una marca.

Módulo plano. Trabaja sobre la forma interna ({questions, answer_key}); si algo no se ubica con certeza, no toca nada.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import ordenar
from mark_resolver import _anchors, _lines

logger = logging.getLogger(__name__)

AVISO_UNA_LETRA = "Comprueba el tipo de pregunta: en la clave de tu documento se contesta con una sola letra («{}»)."
AVISO_DUDOSO = "La clave de tu documento («{}») se puede leer de dos maneras: pon los elementos en su orden."
_COMIENZO_DEL_AVISO = AVISO_DUDOSO.split("{")[0]
# Un orden ya resuelto dentro de un renglón de la clave: un carácter privado y las letras («\ue00fbdca»). No tiene números, así
# que quien lee la clave no lo confunde con otra entrada.
RESUELTO = "\ue00f"

_MAX_RENGLONES = 4               # de un elemento largo
_ANTES = re.compile(r"[^\w]{0,12}(?:_{0,14}([a-z]|\d{1,2})_{0,14}(?!\w))?[^\w]{0,12}(?:_{0,14}([a-z]|\d{1,2})_{0,14}(?!\w))?[^\w]{0,12}_{0,14}\W{0,12}")
_DESPUES = re.compile(r"[^\w]{0,12}_{0,14}\s?(\d{1,2})?\s?_{0,14}[^\w]{0,12}")
_COL_ORDEN = re.compile(r"\b(?:orden|posici[oó]n|lugar|secuencia|puesto)\b", re.IGNORECASE)
_ROTULO = re.compile(r"^\W{0,6}(?:\d{1,3}\s?[.):\-–]{1,2}\s{0,4})?(?:(?:el\s)?(?:orden|secuencia)(?:\scorrect[oa])?(?:\s(?:es|de\slos\s\w{1,20}))?|respuestas?(?:\scorrectas?)?|resp\.?|rpta\.?|rta\.?|clave|soluci[oó]n|r)\s{0,3}[:=.]",
                     re.IGNORECASE)
_NUMERO = re.compile(r"^\s{0,12}(?:(?:pregunta|preg\.?|p|q|r|[ií]tem)\s?)?(\d{1,3})\s{0,3}(?:[.):\-–—]{1,2}|\t|(?=\s))\s{0,6}", re.IGNORECASE)
_SOLO_NUMERO = re.compile(r"^\s{0,12}(?:(?:pregunta|preg\.?|p|[ií]tem)\s?)?(\d{1,3})\s{0,3}[.):\-–—]{0,2}\s{0,6}(?:\([^()]{1,40}\)\s{0,3})?[.:]?\s{0,6}$", re.IGNORECASE)


def _plano(texto: Any) -> str:
    return ordenar.normal(re.sub(r"[*`]", "", str(texto or "")))


def _alrededor(renglon: str, texto: str, primero: Optional[int] = None) -> Optional[Tuple[List[str], str]]:
    """([letra o número que va delante…], número que va detrás o "") si el renglón es ese elemento; None si no lo es.
    `primero`: cuánto mide el primer renglón, si se juntaron varios: el elemento tiene que empezar en él. Se prefiere lo que
    deja menos alrededor: en «2) 2», el elemento es el segundo."""
    a, hallado = -1, None
    while len(renglon) <= len(texto) + 120 and (a := renglon.find(texto, a + 1)) >= 0:
        b = a + len(texto)
        if primero is not None and a >= primero:
            break
        # Ni parte de una palabra ni de un número: «2» no está en «12» ni en «0,2».
        if (a and renglon[a - 1].isalnum() or renglon[b:b + 1].isalnum() or re.search(r"\d[.,/:^·×x*]$", renglon[:a]) and texto[:1].isdigit()
                or texto[:1].isdigit() and re.search(r"(?:^|\W)[-−]$", renglon[:a])                       # «-3» no es «3»
                or texto[-1:].isdigit() and re.match(r"[.,/:^·×x*]\d", renglon[b:])):
            continue
        m, n = _ANTES.fullmatch(renglon[:a]), _DESPUES.fullmatch(renglon[b:])
        if m and n:
            hallado = [x for x in m.groups() if x], n.group(1) or ""
            if hallado[0]:
                break
    return hallado


def _columnas(antes: Sequence[Sequence[str]], detras: Sequence[str]) -> Tuple[Optional[List[str]], Optional[List[int]], bool]:
    """(rótulos de los elementos o None, lugar de cada uno o None, ¿hay números que no se entienden?)."""
    n = len(antes)
    completos = {str(k) for k in range(1, n + 1)}
    todas = [list(c) for c in zip(*antes)] if len({len(x) for x in antes}) == 1 else []
    if any(detras):
        todas.append(list(detras))
    disparejo = not todas and any(antes)
    lugares = [c for c in todas if set(c) == completos]
    en_fila = [c for c in lugares if c == [str(k) for k in range(1, n + 1)]]
    letras = [c for c in todas if all(x.isalpha() for x in c) and len(set(c)) == n]
    desordenados = [c for c in lugares if c not in en_fila]
    rotulos = letras[0] if letras else en_fila[0] if en_fila else None
    if len(desordenados) == 1:
        orden = desordenados[0]
    elif not desordenados and letras and len(en_fila) == 1:
        orden = en_fila[0]                                  # «a) Profase (1)», «b) Metafase (2)»: letra y lugar, los dos escritos
    else:
        orden = None
    if rotulos is None and orden is None and not any(antes):
        rotulos = [""] * n
    sobra = disparejo or len(desordenados) > 1 or any(not all(c) or set(c) != completos and any(x.isdigit() for x in c) for c in todas)
    return rotulos, [int(x) for x in orden] if orden else None, sobra


def _en_renglones(lineas: List[str], textos: List[str], desde: int, hasta: int) -> Optional[Tuple[List[int], List[List[str]], List[str]]]:
    """(renglón de cada elemento, lo de delante, lo de detrás), o None si falta alguno o están desperdigados."""
    n = len(textos)
    donde, antes, detras = [0] * n, [[]] * n, [""] * n
    usados: set = set()
    for x in sorted(range(n), key=lambda k: -len(textos[k])):            # primero los largos: «4» no se queda con «3/4»
        t = textos[x]
        hallado = None
        for i in range(desde, hasta):
            if i in usados:
                continue
            junto = ""
            for k in range(i, min(i + _MAX_RENGLONES, hasta)):
                junto = f"{junto} {lineas[k]}".strip()
                hallado = _alrededor(junto, t, len(lineas[i]) if k > i else None)
                if hallado or len(junto) > len(t) + 60:
                    break
            if hallado:
                donde[x], antes[x], detras[x] = i, hallado[0], hallado[1]
                usados.add(i)
                break
        if hallado is None:
            return None
    return (donde, antes, detras) if max(donde) - min(donde) <= _MAX_RENGLONES * len(textos) + 4 else None


def _en_una_tabla(tables, textos: List[str]) -> Optional[Tuple[List[int], List[List[str]], List[str]]]:
    """Lo mismo, con los elementos en una columna de una tabla: el rótulo y el lugar pueden ir en otras celdas de su fila."""
    for tabla in tables or []:
        filas = [[str(c or "").strip() for c in f] for f in tabla if f]
        for j in range(max((len(f) for f in filas), default=0)):
            celdas = [_plano(f[j]) if j < len(f) else "" for f in filas]
            hallados = [next(((i, a) for i, c in enumerate(celdas) if (a := _alrededor(c, t))), None) for t in textos]
            if None in hallados or len({i for i, _a in hallados}) != len(textos):
                continue
            cabeza = filas[0] if 0 not in {i for i, _a in hallados} else []
            otras = [k for k in range(max(map(len, filas))) if k != j]
            sueltas = {k: [re.sub(r"[\s().\]\[_ºª°]", "", filas[i][k]).lower() if k < len(filas[i]) else "" for i, _a in hallados] for k in otras}
            utiles = {k: v for k, v in sueltas.items() if all(re.fullmatch(r"[a-z]|\d{1,2}", x) for x in v)}
            a_medias = any(any(v) and k not in utiles and k < len(cabeza) and _COL_ORDEN.search(cabeza[k]) for k, v in sueltas.items())
            antes = [[*a[0], *(v[x] for v in utiles.values())] for x, (_i, a) in enumerate(hallados)]
            de_orden = [k for k in utiles if k < len(cabeza) and _COL_ORDEN.search(cabeza[k]) and set(utiles[k]) == {str(x) for x in range(1, len(textos) + 1)}]
            detras = utiles[de_orden[0]] if len(de_orden) == 1 else [a[1] for _i, a in hallados]
            if len(de_orden) == 1:
                antes = [[*a[0], *(v[x] for k, v in utiles.items() if k != de_orden[0])] for x, (_i, a) in enumerate(hallados)]
            return [i for i, _a in hallados], antes, ["?"] * len(textos) if a_medias else detras
    return None


def _cambiar_de_lugar(q: Dict[str, Any], entrada: Dict[str, Any], sitio: List[int]) -> None:
    """Los elementos, en el orden en que están en el documento (`sitio[i]`: dónde quedó el que estaba en `i`)."""
    d = q["data"]
    viejas = list(d["items"])
    nuevas = {viejas[i]: ordenar.LETRAS[k] for k, i in enumerate(sorted(range(len(sitio)), key=lambda x: sitio[x]))}
    d["items"] = {nuevas[v]: d["items"][v] for v in sorted(viejas, key=lambda x: nuevas[x])}
    rico = (d.get("rico") or {}).get("items")
    if rico:
        d["rico"]["items"] = {nuevas[k]: v for k, v in rico.items() if k in nuevas}
    if entrada.get("orden"):
        entrada["orden"] = [nuevas[x] for x in entrada["orden"]]
        entrada["answer"] = ordenar.escrito(entrada["orden"])


def poner(entrada: Dict[str, Any], letras: Sequence[str]) -> None:
    entrada["orden"] = list(letras)
    entrada["answer"] = ordenar.escrito(letras)


def _quitar(entrada: Dict[str, Any]) -> None:
    entrada["answer"] = ""
    entrada.pop("orden", None)
    entrada.pop("from_key", None)


def de_ordenar(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [q for q in questions if q.get("type") == "ordering" and len((q.get("data") or {}).get("items") or {}) >= ordenar.MIN_ELEMENTOS]


def _letras(texto: Any) -> str:
    return re.sub(r"[\W_]+", "", _plano(texto))


def ubicar(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]], pages: List[str], tables=None) -> None:
    """Deja en `q["_orden"]` lo que el documento dice de cada pregunta de ordenar: {rotulos, lugares, sobra}."""
    propias = de_ordenar(questions)
    if not propias:
        return
    lineas = _lines(pages, ampliar=True)
    planas = [_plano(ln.plain) for ln in lineas]
    anclas = _anchors(questions, lineas)
    todo = _letras("\n".join(pages)[:600_000])
    for idx, q in enumerate(questions):
        if q not in propias:
            continue
        entrada = answer_key.setdefault(q["num"], {"type": "ordering"})
        textos = [_plano(t) for t in q["data"]["items"].values()]
        if not all(textos) or len(set(textos)) != len(textos):
            continue
        lo = anclas[idx] + 1 if anclas[idx] is not None else 0
        hi = next((a for a in anclas[idx + 1:] if a is not None and a >= lo), len(lineas))
        hallado = _en_renglones(planas, textos, lo, hi) or _en_una_tabla(tables, textos) or _en_renglones(planas, textos, 0, len(lineas))
        if hallado is not None and max(hallado[0]) < len(lineas) and _es_la_clave(lineas, hallado[0]) and lo:
            hallado = None                                    # lo primero que está uno por renglón ya es la respuesta
        if hallado is None:
            hallado = _de_corrido(planas, textos, max(0, lo - 4), min(hi, lo + 6))
        if hallado is None:
            continue
        donde, antes, detras = hallado
        fila = sorted(range(len(textos)), key=lambda i: donde[i])
        if fila != list(range(len(textos))):
            _cambiar_de_lugar(q, entrada, donde)
            textos, antes, detras = [textos[i] for i in fila], [antes[i] for i in fila], [detras[i] for i in fila]
        rotulos, lugares, sobra = _columnas(antes, detras)
        q["_orden"] = {"rotulos": rotulos, "lugares": lugares, "sobra": sobra}
        _releer(q, entrada, rotulos, todo)


def _es_la_clave(lines, donde: List[int]) -> bool:
    """¿El renglón de encima es «Orden correcto:»?"""
    i = min(donde) - 1
    m = _ROTULO.match(lines[i].plain) if i >= 0 else None
    return bool(m) and not lines[i].plain[m.end():].strip()


def _de_corrido(planas: List[str], textos: List[str], desde: int, hasta: int):
    """Los elementos en una misma frase («Ordene: Telofase, Profase, Anafase y Metafase»): solo en qué orden están."""
    junto = " ".join(planas[desde:hasta])
    if len(junto) > 8_000:
        return None
    donde = []
    for t in textos:
        hallados = [m.start() for m in re.finditer(r"(?<!\w)" + re.escape(t) + r"(?!\w)", junto)]
        if not hallados:
            return None
        donde.append(hallados[0])
    return (donde, [[] for _ in textos], [""] * len(textos)) if len(set(donde)) == len(donde) else None


def _releer(q: Dict[str, Any], entrada: Dict[str, Any], rotulos: Optional[List[str]], todo: str) -> None:
    """La clave que copió la IA, leída otra vez con los elementos en su sitio y con SUS rótulos. Si esa clave no está en el
    documento, no es del documento."""
    clave = q["data"].get("_clave_orden")
    if not clave:
        return
    avisos = [a for a in q["data"].pop("avisos_ia", []) if not str(a).startswith(_COMIENZO_DEL_AVISO)]
    lectura = ordenar.Lectura(None)
    if _letras(clave) and _letras(clave) in todo:
        lectura = ordenar.leer_clave(clave, list(q["data"]["items"].values()), rotulos)
    if lectura.orden is not None:
        poner(entrada, [ordenar.LETRAS[i] for i in lectura.orden])
        entrada["from_key"] = True
    else:
        entrada.pop("from_key", None)
        if lectura.dudosa:
            _quitar(entrada)
            avisos.append(AVISO_DUDOSO.format(" ".join(str(clave).split())[:60]))
    if avisos:
        q["data"]["avisos_ia"] = avisos


# ── La clave que escribe los elementos ──────────────────────────────────────

def clave_escrita(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]], lines, anclas, titulo) -> int:
    """Busca, debajo de la pregunta o en la clave del final, los elementos escritos en su orden, y cambia esos renglones por
    uno que no se confunda con otra entrada. `titulo(texto)`: None si el renglón no es el título de la clave."""
    puestas = 0
    propias = de_ordenar(questions)
    if not propias:
        return 0
    planas = [_plano(ln.plain) for ln in lines]
    firmas = [tuple(sorted(map(_plano, q["data"]["items"].values()))) for q in propias]
    ultima = max((a for a in anclas if a is not None), default=-1)
    final = next((i for i in range(ultima + 1, len(lines)) if titulo(lines[i].plain) is not None), len(lines))
    for idx, q in enumerate(questions):
        if q not in propias or anclas[idx] is None:
            continue
        textos = [_plano(t) for t in q["data"]["items"].values()]
        if not all(textos) or len(set(textos)) != len(textos):
            continue
        lo = anclas[idx] + 1
        hi = next((a for a in anclas[idx + 1:] if a is not None and a >= lo), final)
        suyos = _en_renglones(planas, textos, lo, hi)
        if suyos and not _es_la_clave(lines, suyos[0]):                                             # «1. Telofase» es un elemento, no la pregunta 1
            for i in suyos[0]:
                lines[i].plain = re.sub(r"^\s{0,12}[(\[]?\d{1,2}\s?[.)\]:\-]{1,2}\s{0,4}(?=\S)", "", lines[i].plain)
            lo = max(suyos[0]) + 1
        unica = firmas.count(tuple(sorted(textos))) == 1
        lecturas = set()
        for i in [*range(lo, hi), *range(max(final, lo), len(lines))]:
            en_la_clave = i >= final
            hallada = _leer_aqui(lines, planas, i, textos, en_la_clave)
            if hallada is None:
                continue
            orden, usados, numero = hallada
            if numero is None and not unica or numero is not None and not unica and numero != q["num"]:
                continue
            letras = "".join(ordenar.LETRAS[k] for k in orden)
            lecturas.add(letras)
            lines[i].plain = f"{numero}. {RESUELTO}{letras}" if numero is not None else ("" if en_la_clave else f"Respuesta: {RESUELTO}{letras}")
            planas[i] = ""
            for k in range(i + 1, i + usados):
                lines[k].plain, planas[k] = "", ""
        if len(lecturas) == 1:
            entrada = answer_key.setdefault(q["num"], {"type": "ordering"})
            poner(entrada, lecturas.pop())
            entrada["from_key"] = True
            _sin_aviso(q)
            puestas += 1
    return puestas


def _leer_aqui(lines, planas: List[str], i: int, textos: List[str], en_la_clave: bool) -> Optional[Tuple[List[int], int, Optional[int]]]:
    """(orden, renglones que ocupa, número de la pregunta si lo dice) si en el renglón `i` empieza la clave de estos elementos."""
    if not any(t in planas[i] or planas[i] in t for t in textos) and not _ROTULO.match(lines[i].plain) and not _SOLO_NUMERO.match(lines[i].plain):
        return None
    crudo = lines[i].plain
    rotulado = _ROTULO.match(crudo)
    m = _NUMERO.match(crudo)
    if (rotulado or en_la_clave) and set(textos) != {str(k) for k in range(1, len(textos) + 1)}:      # «4, 3, 2, 1»: ¿los elementos o sus lugares?
        enteros = [(crudo[rotulado.end():], int(m.group(1)) if m else None)] if rotulado else [(crudo, None)]
        if m and not rotulado:
            enteros.append((crudo[m.end():], int(m.group(1))))
        for texto, numero in enteros:
            orden = ordenar.por_textos(texto, textos)
            if orden is not None:
                return orden, 1, numero
    # Uno por renglón, con su número delante o sin él, debajo de «Orden correcto:», de «5.» o del título de la clave.
    arriba = i
    numero = None
    if rotulado and not crudo[rotulado.end():].strip():
        numero, arriba = int(m.group(1)) if m else None, i + 1
    elif en_la_clave and _SOLO_NUMERO.match(crudo):
        numero, arriba = int(_SOLO_NUMERO.match(crudo).group(1)), i + 1
    elif not en_la_clave:
        return None
    trozo = lines[arriba:arriba + len(textos)]
    if len(trozo) < len(textos):
        return None
    quien, puestos = [], []
    for ln in trozo:
        suyo = [(k, a) for k, t in enumerate(textos) if (a := _alrededor(_plano(ln.plain), t))]
        if len(suyo) != 1:
            return None
        quien.append(suyo[0][0])
        puestos.append([x for x in [*suyo[0][1][0], suyo[0][1][1]] if x.isdigit()])
    if len(set(quien)) != len(textos) or any(puestos) and [p[:1] for p in puestos] != [[str(k)] for k in range(1, len(textos) + 1)]:
        return None
    return quien, arriba - i + len(textos), numero


def _sin_aviso(q: Dict[str, Any]) -> None:
    avisos = [a for a in q["data"].get("avisos_ia") or [] if not str(a).startswith(_COMIENZO_DEL_AVISO)]
    if avisos:
        q["data"]["avisos_ia"] = avisos
    else:
        q["data"].pop("avisos_ia", None)


def interpretar(q: Dict[str, Any], valor: str) -> Any:
    """El valor de la clave para esta pregunta: las letras en su orden; "" si es suyo pero no se entiende; None si no le sirve."""
    items = (q.get("data") or {}).get("items") or {}
    v = str(valor or "").strip()
    if v.startswith(RESUELTO):
        letras = list(v[1:].strip(" .;,"))
        return tuple(letras) if sorted(letras) == sorted(items) else None
    lectura = ordenar.leer_clave(v, list(items.values()), (q.get("_orden") or {}).get("rotulos"))
    if lectura.orden is not None:
        return tuple(ordenar.LETRAS[i] for i in lectura.orden)
    if lectura.dudosa:
        q["_dudosa"] = v
        return ""
    plano = _plano(v)
    if re.fullmatch(r"\W{0,3}[a-z]\W{0,3}", plano) and plano.strip(" ()[].-") in ordenar.LETRAS[:len(items)]:
        q["_una_letra"] = plano.strip(" ()[].-")              # la IA la tomó por «ordenar», y la clave la contesta con una opción
        return ""
    return "" if len(re.findall(r"\w+", plano)) >= 2 and (re.fullmatch(r"[\W_]*(?:(?:\d{1,2}|[a-z])[\W_]*){2,60}", plano) or any(_plano(t) in plano for t in items.values())) else None


# ── El lugar escrito junto a cada elemento, y lo que nadie escribió ─────────

def poner_lugares(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]]) -> int:
    puestas = 0
    for q in de_ordenar(questions):
        entrada = answer_key.setdefault(q["num"], {"type": "ordering"})
        lugares = (q.get("_orden") or {}).get("lugares")
        if entrada.get("from_key") or not lugares:
            continue
        letras = list(q["data"]["items"])
        poner(entrada, [letras[i] for i in sorted(range(len(letras)), key=lambda k: lugares[k])])
        q["data"]["answer_from_marks"] = True
        _sin_aviso(q)
        puestas += 1
    return puestas


def sin_demostrar(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]], paginas_con_senales: Optional[Sequence[int]] = None) -> int:
    """Quita el orden que puso la IA si los elementos están en el texto y nada dice su lugar. Con un trazo o un ícono en la
    página (`paginas_con_senales`) se conserva: puede ser un número escrito a mano, que la IA sí ve."""
    quitadas = 0
    for q in de_ordenar(questions):
        entrada = answer_key.get(q["num"]) or {}
        d = q["data"]
        if not entrada.get("orden") or entrada.get("from_key") or d.get("answer_from_marks") or not q.get("_orden"):
            continue
        if paginas_con_senales is not None and (not d.get("page") or d["page"] in paginas_con_senales):
            continue
        _quitar(entrada)
        quitadas += 1
    return quitadas


def terminar(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]]) -> None:
    """Dice en «Revisar» la clave que no se pudo usar, y borra lo que solo servía para leer."""
    for q in questions:
        dudosa, letra = q.pop("_dudosa", None), q.pop("_una_letra", None)
        q.pop("_orden", None)
        (q.get("data") or {}).pop("_clave_orden", None)
        if dudosa and q.get("type") == "ordering" and not (answer_key.get(q["num"]) or {}).get("orden"):
            aviso = AVISO_DUDOSO.format(" ".join(dudosa.split())[:60])
            avisos = q["data"].setdefault("avisos_ia", [])
            if not any(str(a).startswith(_COMIENZO_DEL_AVISO) for a in avisos):
                avisos.append(aviso)
        if letra and q.get("type") == "ordering" and not (answer_key.get(q["num"]) or {}).get("orden"):
            q["data"].setdefault("avisos_ia", []).append(AVISO_UNA_LETRA.format(letra))
