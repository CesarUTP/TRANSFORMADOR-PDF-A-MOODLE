"""
completar_documento.py — «Completar» tal como lo escribe un documento: espacios sin opciones y su clave (3.34).

En un examen hecho para imprimir, un «Completar» casi nunca trae opciones: trae rayas, puntos suspensivos o letras —«tiene una
(a) que la rodea y un (b)», «(1) ______», «[____]»— y la respuesta va en la clave. Hasta la 3.33 esas preguntas se omitían («un
espacio necesita dos opciones») o llegaban sin espacios. Aquí, sin IA y sin inventar nada:

  · del_payload(q)       pone [A], [B]… donde el texto trae los espacios como están en el papel;
  · repartir(valor, n)   lee la clave de esa pregunta («a) París; b) Roma», las celdas de una tabla, «París / Roma») en sus n
                         espacios; si no salen EXACTAMENTE n, no se adivina;
  · respuestas(q, entrada, valores)   escribe la respuesta de cada espacio;
  · quitar_inventadas(…) borra las opciones que la IA agregó a un espacio y que el documento no trae.

Un espacio cuya única opción es la correcta es un espacio que el estudiante ESCRIBE (ver xml_builder: SHORTANSWER).
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence

from modelo import SIN_RESPUESTA

LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_ESPACIOS = 20
_MARCADOR = re.compile(r"\[\s{0,3}([A-Za-z])\s{0,3}\]")
# Un espacio en blanco escrito en el papel. Con su letra o su número delante o detrás («(a) ____», «____ (1)»).
_ROTULO = r"(?:\((?:[a-tA-T]|\d{1,2})\)|\[(?:[a-tA-T]|\d{1,2})\])"
_HUECO = r"(?:_{2,}(?:[ ]_{2,}){0,12}|(?:…|\.{3}){2,}\.{0,2}|\.{5,}|(?:-[ ]?){6,}|\[[ _.…]{0,60}\]|\((?:[ ]{3,60}|[_.…]{2,60})\)|\[(?:espacio|blank|hueco|completar)\])"
_CRUDO = re.compile(rf"(?:{_ROTULO}[ ]{{0,2}})?{_HUECO}(?:[ ]?{_ROTULO})?", re.IGNORECASE)
_SOLO_ROTULO = re.compile(r"(?<![\w)])[(\[]([a-tA-T]|\d{1,2})[)\]](?!\w)")
_OPCIONES_DETRAS = re.compile(r"^[ ]?\(([^()\n]{1,200}(?:/|\|)[^()\n]{1,200})\)")
_VACIO = re.compile(r"[\s\-–—_.…*]*|n\s?/\s?a", re.IGNORECASE)
_CODIGO = re.compile(r"[={}<>]|\w\(|\bdef\b|\bprint\b")


def _letras(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).lower()
    return "".join(c for c in s if c.isalnum())


letras = _letras


def sin_tildes(s: str) -> str:
    """En minúsculas y sin tildes, con los mismos caracteres (sirve para volver al texto de antes por su posición)."""
    return "".join((unicodedata.normalize("NFKD", c)[0] if unicodedata.normalize("NFKD", c) else c).lower()[:1] or c for c in s)


def _en_palabras(s: Any) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")).lower() if not unicodedata.combining(c))
    return " " + " ".join(re.findall(r"[^\W_]+", s)) + " "


def espacios(texto: str, con_rotulos: bool = False) -> List[re.Match]:
    """Los espacios en blanco escritos en `texto`. Con `con_rotulos`, si no hay rayas ni puntos, también las letras o los
    números solos «(a) … (b)», pero solo si van seguidos desde el primero y son dos o más."""
    hallados = [m for m in _CRUDO.finditer(texto)]
    if hallados or not con_rotulos:
        return hallados
    sueltos = list(_SOLO_ROTULO.finditer(texto))
    nombres = [m.group(1).lower() for m in sueltos]
    bien = [["abcdefghijklmnopqrst"[k] for k in range(min(20, len(nombres)))], [str(k + 1) for k in range(len(nombres))]]
    return sueltos if len(sueltos) >= 2 and nombres in bien else []


def _de_escribir(texto: str) -> str:
    """El texto sin los renglones para contestar que van al final («¿…? ________»)."""
    lineas = texto.rstrip().split("\n")
    while len(lineas) > 1 and not re.search(r"\w", lineas[-1].replace("_", "")):
        lineas.pop()
    ultima = re.sub(r"([?:.])[ _.…]{3,}$", r"\1", lineas[-1])
    return "\n".join(lineas[:-1] + [ultima])


def del_payload(q: Dict[str, Any]) -> Dict[str, Any]:
    """La pregunta de la IA con sus espacios como [A], [B]… Un «respuesta corta» con dos espacios o más es un «Completar»."""
    tipo = q.get("tipo")
    if tipo not in ("cloze", "shortanswer") or q.get("_de_xml"):
        return q
    texto = str(q.get("enunciado") or "")
    huecos = [h for h in q.get("huecos") or [] if isinstance(h, dict)]
    marcadores = _MARCADOR.findall(texto)
    if tipo == "shortanswer":
        limpio = _de_escribir(texto)
        crudos = espacios(limpio)
        if len(crudos) < 2 or marcadores or _CODIGO.search(limpio) or len(crudos) > MAX_ESPACIOS:
            return q
        texto = limpio
    elif marcadores:
        # Los espacios están, pero la IA los nombró de otra forma («1», «(b)»): en el mismo orden.
        nombres = {(str(h.get("marcador") or "").strip(" ()[]")[:1]).upper() for h in huecos}
        if huecos and len(huecos) == len(marcadores) and nombres != {m.upper() for m in marcadores}:
            return {**q, "huecos": [{**h, "marcador": m.upper()} for h, m in zip(huecos, marcadores)]}
        return q
    else:
        crudos = espacios(texto, con_rotulos=True)
        if not crudos or len(crudos) > MAX_ESPACIOS:
            return q
    nuevo, corte, propios = "", 0, []
    for k, m in enumerate(crudos):
        fin = m.end()
        detras = _OPCIONES_DETRAS.match(texto[fin:fin + 420])
        opciones = [o.strip() for o in re.split(r"[/|]", detras.group(1)) if o.strip()] if detras else []
        if len(opciones) >= 2:
            fin += detras.end()
        nuevo += texto[corte:m.start()] + f"[{LETRAS[k]}]"
        corte = fin
        propios.append({"marcador": LETRAS[k], "opciones": [{"texto": o, "correcta": False} for o in opciones] if len(opciones) >= 2 else []})
    nuevo += texto[corte:]
    if len(huecos) == len(propios):
        propios = [{**h, "marcador": p["marcador"], "opciones": h.get("opciones") or p["opciones"]} for h, p in zip(huecos, propios)]
    salida = {**q, "tipo": "cloze", "enunciado": nuevo, "huecos": propios}
    if tipo == "shortanswer" and not salida.get("clave_texto") and q.get("respuesta_marcada", True):
        valores = repartir(q.get("respuesta_texto"), len(propios))
        if valores:
            salida["huecos"] = [{**h, "opciones": [{"texto": v, "correcta": True}]} for h, v in zip(propios, valores)]
    return salida


def con_su_clave(q: Dict[str, Any], *textos: str) -> Dict[str, Any]:
    """La clave que la IA copió del documento (`clave_texto`), puesta en cada espacio: manda sobre lo que marcó la IA. Si no se
    reparte exactamente, o un espacio con opciones no la trae, la pregunta queda como vino."""
    hs = q.get("huecos") or []
    valores = next((v for t in textos if (v := repartir(t, len(hs)))), None) if hs else None
    if not valores:
        return q
    nuevos = []
    for h, v in zip(hs, valores):
        ops = [o for o in h.get("opciones") or [] if str(o.get("texto") or "").strip()]
        if len(ops) >= 2:
            iguales = [i for i, o in enumerate(ops) if _letras(o["texto"]) == _letras(v)] if _letras(v) else []
            if not iguales and re.fullmatch(r"[a-hA-H]", v) and ord(v.lower()) - 97 < len(ops):
                iguales = [ord(v.lower()) - 97]
            if len(iguales) != 1:
                return q
            ops = [{**o, "correcta": i == iguales[0]} for i, o in enumerate(ops)]
        else:
            ops = [{"texto": v, "correcta": True}]
        nuevos.append({**h, "opciones": ops})
    return {**q, "huecos": nuevos, "respuesta_marcada": True, "_clave_repartida": True}


# ── La clave de un «Completar» ──────────────────────────────────────────────
CELDA = "\x1f"                         # entre las celdas de una fila de la clave
_ROTULO_VALOR = re.compile(r"(?:^|(?<=[\s,;|/\x1f]))[(\[]?(?:espacio[ ])?([a-tA-T]|\d{1,2})(?:[)\]][ ]?[.:\-–]?|[.:=]|[ ]?[-–→](?=[ ]))[ ]{0,3}(?=[^\s,;])", re.IGNORECASE)


def _limpio(v: str) -> str:
    v = re.sub(r"^[\s\-–•*]+", "", str(v or "")).rstrip(" \t\r\n,;|/")
    if v.endswith(".") and v.count(".") == 1:
        v = v[:-1]
    if len(v) > 2 and (v[0], v[-1]) in (("(", ")"), ("«", "»"), ('"', '"'), ("“", "”"), ("'", "'")):
        v = v[1:-1]
    return v.strip()


def _por_rotulos(valor: str, n: int) -> Optional[List[str]]:
    marcas = list(_ROTULO_VALOR.finditer(valor))
    for serie in ("abcdefghijklmnopqrst", [str(k) for k in range(1, 21)]):
        tomadas = []
        for m in marcas:
            if len(tomadas) < len(serie) and m.group(1).lower() == serie[len(tomadas)]:
                tomadas.append(m)
        if len(tomadas) >= max(1, n) and not _limpio(valor[:tomadas[0].start()]):
            cortes = [m.start() for m in tomadas[1:]] + [len(valor)]
            partes = [_limpio(valor[m.end():c].replace(CELDA, " ")) for m, c in zip(tomadas, cortes)]
            return partes if len(partes) == n else None
    return None


_NUMERO_COPIADO = re.compile(r"^\d{1,3}[.):]\s+(?=\w)")


def repartir(valor: Any, n: int) -> Optional[List[str]]:
    """Las `n` respuestas que trae la clave de una pregunta, en orden, o None si no salen exactamente `n`."""
    v = str(valor or "").strip().strip(CELDA)
    if n < 1 or not v or len(v) > 2000 or SIN_RESPUESTA in v:
        return None
    rotulados = _por_rotulos(v, n) or _por_rotulos(re.sub(r"^\d{1,3}[.):]\s+(?=[(\[]?[aA][)\].])", "", v), n)
    if rotulados:
        return rotulados if all(rotulados) else None
    if n > 1 and re.match(r"[(\[]?[aA][)\]]\s", v):
        return None                                    # «a) París; b)»: trae rótulos y falta alguno
    v = _NUMERO_COPIADO.sub("", v)                     # «2. París / Roma»: la IA copió también el número de la pregunta
    if "|" in v and CELDA not in v:                    # la IA copió la fila de la tabla: «7 | París | Roma | —»
        v = v.strip().strip("|").replace("|", CELDA)
    if CELDA in v:
        celdas = [_limpio(c) for c in v.split(CELDA)]
        while len(celdas) > n and _VACIO.fullmatch(celdas[-1]):
            celdas.pop()
        if len(celdas) == n + 1 and celdas[0].isdigit():      # el número de la pregunta, copiado con la fila
            celdas.pop(0)
        if len(celdas) == n:
            return None if any(_VACIO.fullmatch(c) for c in celdas) else celdas
        v = " ".join(c for c in celdas if c)
    if n == 1:
        if "\n" in v:
            return None                                # varios renglones para un solo espacio: no es solo su respuesta
        uno = _limpio(v)
        return [uno] if uno and not _VACIO.fullmatch(uno) else None
    for corte in (r";", r"\n", r"\s/\s", r"/", r"\s[–—-]\s", r",\s+(?:y\s+|e\s+)?|\s+y\s+", r",|\s+[ye]\s+", r",\s+"):
        partes = [_limpio(p) for p in re.split(corte, v)]
        if len(partes) == n and all(p and not _VACIO.fullmatch(p) for p in partes):
            return partes
    return None


def huecos(q: Dict[str, Any], entrada: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[{letra, options, correct_idx}] de un «Completar» ya adaptado (options sin SIN_RESPUESTA)."""
    from modelo import Clave, huecos_de_cloze
    clave = Clave.desde_dict(entrada) if isinstance(entrada, dict) else Clave()
    salida = []
    for h in huecos_de_cloze(str(q["data"].get("text") or ""), clave.texto, clave.huecos):
        ops = [o for o in h.opciones if o.strip().upper() != SIN_RESPUESTA]
        buenas = [i for i, o in enumerate(ops) if o in h.respuestas]
        salida.append({"letra": h.letra.upper(), "options": ops, "correct_idx": buenas, "inicio": h.inicio, "fin": h.fin})
    return salida


def por_el_texto(q: Dict[str, Any], valor: str) -> Optional[List[str]]:
    """La clave que repite la oración ya completa («La capital de Francia es París y la de Italia es Roma»): lo que va entre
    los trozos fijos del enunciado. None si no es la misma oración."""
    from answer_matching import find_cloze_brackets
    texto, v = str(q["data"].get("text") or ""), " ".join(str(valor or "").split())
    marcas = find_cloze_brackets(texto)
    if not marcas or len(v) > 2000 or len(marcas) > MAX_ESPACIOS:
        return None
    trozos, corte = [], 0
    for b in marcas:
        trozos.append(texto[corte:b[0]])
        corte = b[1]
    trozos = [" ".join(t.split()) for t in [*trozos, texto[corte:]]]
    if sum(sum(c.isalnum() for c in t) for t in trozos) < 8:
        return None
    pos, valores = 0, []
    bajo = v.lower()
    for k, t in enumerate(trozos):
        fijo = t.lower().strip(" .:")
        if not fijo:
            if k and k < len(trozos) - 1:
                return None                            # dos espacios seguidos: no se sabe dónde se parte
            if k:
                valores.append(_limpio(v[pos:]))
            continue
        i = bajo.find(fijo, pos)
        if i < 0 or not k and _letras(v[:i]):
            return None
        if k:
            valores.append(_limpio(v[pos:i]))
        pos = i + len(fijo)
    return valores if len(valores) == len(marcas) and all(x and len(x) <= 80 and not _VACIO.fullmatch(x) for x in valores) else None


def cuantos(q: Dict[str, Any]) -> int:
    from answer_matching import find_cloze_brackets
    return len(find_cloze_brackets(str(q["data"].get("text") or "")))


def escribir(q: Dict[str, Any], entrada: Dict[str, Any], hs: Sequence[Dict[str, Any]]) -> None:
    """Pone en la pregunta y en su clave las opciones y las correctas de cada espacio."""
    texto, corte, nuevo, partes, estructura = str(q["data"].get("text") or ""), 0, "", [], []
    for h in hs:
        ops, idx = list(h["options"]), list(h["correct_idx"])
        if not idx:
            ops = [SIN_RESPUESTA] + ops
        nuevo += texto[corte:h["inicio"]] + f"[{h['letra']}: {' / '.join(ops)}]"
        corte = h["fin"]
        partes.append(f"{h['letra']}. {' | '.join(ops[i] for i in idx) if idx else SIN_RESPUESTA}")
        estructura.append({"letra": h["letra"], "options": ops, "correct_idx": idx})
    q["data"]["text"] = nuevo + texto[corte:]
    entrada["answer"] = "; ".join(partes)
    entrada["huecos"] = estructura


def para_el_editor(q: Dict[str, Any], entrada: Dict[str, Any]) -> Dict[str, Any]:
    """La clave de un «Completar» al que le faltan respuestas, para el editor: sin la marca SIN_RESPUESTA en sus espacios y con
    las respuestas que sí tenga."""
    hs = huecos(q, entrada)
    texto, corte, nuevo = str(q["data"].get("text") or ""), 0, ""
    for h in hs:
        nuevo += texto[corte:h["inicio"]] + f"[{h['letra']}: {' / '.join(h['options'])}]"
        corte = h["fin"]
    q["data"]["text"] = nuevo + texto[corte:]
    dichas = [f"{h['letra']}. {' | '.join(h['options'][i] for i in h['correct_idx'])}" for h in hs if h["correct_idx"]]
    return {"type": "cloze", "answer": "; ".join(dichas),
            "huecos": [{"letra": h["letra"], "options": h["options"], "correct_idx": h["correct_idx"]} for h in hs]}


# «Mencione (a) una causa y (b) un efecto»: las letras son lo que se pide, no espacios de una oración.
_PIDE = re.compile(r"^\s{0,9}(?:mencion|defin|indi[cq]|expli[cq]|escrib|nombr|calcul|descri|enumer|list|identifi|compar|di(?:ga|ferenci)|qu[eé]\b|cu[aá]l"
                   r"|resuelv|determin|halle|encuentr|cit[ea]|señal|se[nñ]ale)|\?", re.IGNORECASE)


def como_completar(q: Dict[str, Any], valor: Any) -> Optional[List[Dict[str, Any]]]:
    """Los espacios de una «Respuesta corta» que en realidad es un «Completar» con letras: su enunciado lleva «(a) … (b)» y la
    clave contesta «(a) París; (b) Roma». None si no es el caso."""
    texto = str(q["data"].get("stem") or "")
    marcas = espacios(texto, con_rotulos=True)
    if len(marcas) < 2 or len(marcas) > MAX_ESPACIOS or q["data"].get("rico"):
        return None
    if _PIDE.search(texto):
        valores = _por_rotulos(str(valor or ""), len(marcas)) if not _PIDE.match(texto) else None
    else:
        valores = repartir(valor, len(marcas))
    if not valores or not all(valores):
        return None
    return [{"letra": LETRAS[k], "options": [v], "correct_idx": [0], "inicio": m.start(), "fin": m.end()}
            for k, (m, v) in enumerate(zip(marcas, valores))]


def respuestas(q: Dict[str, Any], entrada: Dict[str, Any], valores: Sequence[str]) -> bool:
    """La respuesta de cada espacio, tal como la dice la clave del documento. Falso si no cabe (otra cantidad de espacios, o
    un espacio con opciones que no trae esa respuesta): no se toca nada."""
    hs = huecos(q, entrada)
    if len(hs) != len(valores) or not hs:
        return False
    for h, v in zip(hs, valores):
        ops = h["options"]
        if len(ops) >= 2:
            iguales = [i for i, o in enumerate(ops) if _letras(o) == _letras(v) and _letras(v)]
            if not iguales and re.fullmatch(r"[a-hA-H]", v) and ord(v.lower()) - 97 < len(ops):
                iguales = [ord(v.lower()) - 97]
            if len(iguales) != 1:
                return False
            h["correct_idx"] = iguales
        else:
            h["options"], h["correct_idx"] = [v], [0]
    escribir(q, entrada, hs)
    return True


_NUMERO_DELANTE = re.compile(r"^\s{0,12}(?:pregunta\s)?\d{1,3}\s?[.):\-]\s{1,4}", re.IGNORECASE)


def reponer_enunciados(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]], renglones: Sequence[str]) -> int:
    """«El agua hierve a **100** grados» (la respuesta escrita en su espacio): la IA a veces corta el enunciado donde empieza la
    respuesta y se pierde el resto. Si el renglón del documento es enunciado + respuesta + algo más, el enunciado vuelve entero,
    con su espacio en blanco."""
    n = 0
    limpios = None
    for q in questions:
        entrada = answer_key.get(q.get("num")) or {}
        d = q.get("data") or {}
        texto, valor = " ".join(str(d.get("stem") or "").split()), " ".join(str(entrada.get("answer") or "").split())
        if q.get("type") not in ("shortanswer", "numerical") or not valor or SIN_RESPUESTA in valor or len(texto.split()) < 3 \
                or re.search(r"[?:_…]\s?$|¿", texto) or d.get("rico"):
            continue
        if limpios is None:
            limpios = [" ".join(_NUMERO_DELANTE.sub("", re.sub(r"⟦/?[^⟦⟧]{0,40}⟧", "", r)).split()) for r in renglones]
        inicio = texto.rstrip(" .") + " "
        for r in limpios:
            if r.startswith(inicio + valor) and re.match(r"[ ,;]\s?\w", resto := r[len(inicio + valor):]):
                d["stem"] = f"{inicio}_____{resto}"
                n += 1
                break
    return n


_COMIENZO = re.compile(r"[^\W\d_][^,;:.?!¿¡()\[\]\d]{3,80},\s?")


def reponer_comienzos(questions: List[Dict[str, Any]], renglones: Sequence[str]) -> int:
    """«5. Según el texto, ¿en qué país está Tikal?»: la IA a veces deja solo «¿En qué país está Tikal?». Si un único renglón
    numerado dice lo mismo con unas palabras y una coma delante, el enunciado vuelve a empezar como en el documento."""
    con_comienzo = []
    for r in renglones:
        limpio = " ".join(re.sub(r"⟦/?[^⟦⟧]{0,40}⟧", "", r).split())
        numerado = _NUMERO_DELANTE.match(limpio)
        m = _COMIENZO.match(limpio, numerado.end()) if numerado else None
        if m and len(m.group().split()) >= 2:
            con_comienzo.append((m.group().strip(), limpio[m.end():].strip()))
    n = 0
    for q in questions if con_comienzo else []:
        d = q.get("data") or {}
        campo = "stem" if d.get("stem") else "text"
        texto = str(d.get(campo) or "")
        plano = " ".join(texto.split()).casefold()
        if d.get("rico") or len(plano) < 15:
            continue
        suyos = {c: resto for c, resto in con_comienzo if len(resto) >= 15 and (
            plano.startswith(resto.casefold()) or resto.casefold().startswith(plano))}
        if len(suyos) == 1:
            (comienzo, resto), = suyos.items()
            igual = len(texto) >= 2 and resto[:2].casefold() == texto[:2].casefold()
            d[campo] = f"{comienzo} {resto[:2] + texto[2:] if igual else texto}"        # con la mayúscula que tenía ahí
            n += 1
    return n


def quitar_inventadas(questions: List[Dict[str, Any]], answer_key: Dict[Any, Dict[str, Any]], documento: str) -> int:
    """Un espacio que en el documento no trae opciones a veces llega de la IA con tres o cuatro inventadas. Las que no están en
    ninguna parte del documento se quitan; si no queda ninguna para elegir, el espacio es de escribir."""
    todo, palabras = _letras(documento), _en_palabras(documento)
    if len(todo) < 200:
        return 0

    def esta_en_el_documento(o: str) -> bool:
        letras = _letras(o)
        return not letras or _en_palabras(o) in palabras or len(letras) >= 8 and letras in todo
    n = 0
    for q in questions:
        entrada = answer_key.get(q.get("num"))
        if q.get("type") != "cloze" or not entrada or not isinstance(q.get("data"), dict):
            continue
        hs = huecos(q, entrada)
        cambia = False
        for h in hs:
            esta = [esta_en_el_documento(o) for o in h["options"]]
            otras = [k for k in range(len(esta)) if k not in h["correct_idx"]]
            ajenas = [k for k in otras if not esta[k]]
            # Una sola que no aparece puede ser una palabra mal leída; dos, o todas, son inventadas (y las demás también).
            if ajenas and (len(ajenas) >= 2 or len(ajenas) == len(otras)):
                h["options"] = [h["options"][k] for k in h["correct_idx"] if esta[k]]
                h["correct_idx"] = list(range(len(h["options"])))
                cambia = True
            elif len(h["options"]) == 1 and not esta[0]:           # ni la respuesta está en el documento: la puso la IA
                h["options"], h["correct_idx"], cambia = [], [], True
        if cambia:
            escribir(q, entrada, hs)
            n += 1
    return n
