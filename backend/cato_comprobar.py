"""
cato_comprobar.py — ¿es cierta la respuesta marcada? (3.36).

Pedido del docente: Cato no puede entregar marcada una respuesta que no se ha confirmado. Medido con Gemini real (226
preguntas leídas una a una): la comprobación de la 3.35 no avisó de ninguna de las 5 claves falsas. Contestaba con las
opciones delante y repetía el error de quien escribió la pregunta. Aquí se comprueba por dos caminos que no se ven entre sí:

  A. Un experto resuelve SIN ver las opciones y, si se puede, escribe un programa que lo simula. `traza_codigo` lo ejecuta (y
     `pseudocodigo`, el código impreso en la propia pregunta): esa salida es un hecho. Otra lectura dice qué demuestran
     esos hechos y un corrector los compara con la clave.
  B. Un estudiante reclama la nota con una prueba y un profesor decide si el reclamo procede.

`comprobar` no cambia nada: dice, por pregunta, si la clave quedó confirmada o por qué no. Qué hacer lo decide cato_crear
(reescribir, reemplazar o dejar sin marcar) o el editor (avisar). `pedir` hace las llamadas: así sirve a los dos.
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import asistente_ia as cato
import pseudocodigo
import traza_codigo
from en_paralelo import en_paralelo
from ia_cancelacion import ConversionCancelada
from ia_prompts import (FALLO_SCHEMA, JUZGAR_SCHEMA, LEER_SCHEMA, PROMPT_JUZGAR_CLAVE, PROMPT_JUZGAR_RECLAMO, PROMPT_LEER_RESULTADO,
                        PROMPT_RECLAMAR, PROMPT_RESOLVER, RAZONAMIENTO_COMPROBAR, RECLAMAR_SCHEMA, RESOLVER_SCHEMA)

logger = logging.getLogger(__name__)

POR_LOTE = 8                 # más juntas, resuelve peor (medido)
A_LA_VEZ = 8
CAMBIA_DE_PAIS = "depende de la ley o las cifras de cada país, y la pregunta no dice de cuál ni qué regla se aplica"
MAX_SALIDA = 900             # de lo que imprime un programa, lo que lee la IA

# (clave de la llamada, instrucción, texto, esquema, ¿con el material?) → la respuesta ya leída
Pedir = Callable[[str, str, str, dict, bool], Dict[str, Any]]


# ── Cómo se escribe cada pregunta para quien la comprueba ───────────────────

def sin_opciones(q: Dict[str, Any]) -> str:
    """La pregunta sin sus opciones: con ellas delante, quien resuelve se deja llevar por la que «suena bien»."""
    texto = cato.texto_para_comprobar(q)
    if q["type"] != "multichoice":
        return texto
    opciones = "\n".join(f"  {letra}) {t}" for letra, t in (q["data"].get("options") or {}).items())
    return texto[:-len(opciones)].rstrip() if opciones and texto.endswith(opciones) else texto


def clave_escrita(q: Dict[str, Any], clave: Dict[str, Any]) -> str:
    """La respuesta marcada, con sus palabras (no con letras): lo que se afirma que es cierto."""
    data, tipo = q["data"], q["type"]
    if tipo == "multichoice":
        opciones = list((data.get("options") or {}).values())
        idx = [i for i in clave.get("correct_idx") or [] if isinstance(i, int) and 0 <= i < len(opciones)]
        return " | ".join(str(opciones[i]) for i in idx) or str(clave.get("answer") or "")
    if tipo == "matching":
        izq = {str(k).lower(): v for k, v in (data.get("col_a") or {}).items()}
        der = {str(k).lower(): v for k, v in (data.get("col_b") or {}).items()}
        return "; ".join(f"{izq.get(str(k).lower(), k)} → {der.get(str(v).lower(), v)}" for k, v in (clave.get("pairs") or {}).items())
    if tipo == "cloze":
        return "; ".join(f"[{h.get('letra')}]: " + " | ".join(str(h["options"][i]) for i in h.get("correct_idx") or [] if 0 <= i < len(h.get("options") or []))
                         for h in clave.get("huecos") or [])
    if tipo == "ordering":
        items = data.get("items") or {}
        return " < ".join(str(items.get(k, k)) for k in clave.get("orden") or [])
    return str(clave.get("answer") or "")


def _completa(q: Dict[str, Any], clave: Dict[str, Any]) -> str:
    """La pregunta como la ve el estudiante, con las opciones de cada espacio, y debajo la clave."""
    texto = cato.texto_para_comprobar(q, len(clave.get("correct_idx") or []) > 1)
    if q["type"] == "cloze":
        texto += "".join(f"\nOpciones de [{h.get('letra')}]: " + " / ".join(str(x) for x in h.get("options") or []) for h in clave.get("huecos") or [])
    return f"{texto}\nCLAVE: {clave_escrita(q, clave)}"


_CERCA = re.compile(r"^[ \t]{0,8}```[^\n]{0,40}\n(.*?)\n[ \t]{0,8}```", re.M | re.S)


def codigo_de(q: Dict[str, Any]) -> List[str]:
    """El código impreso en la pregunta o en su caso, si hay uno solo."""
    data = q["data"]
    bloques = _CERCA.findall(f"{data.get('contexto') or ''}\n{data.get('text' if q['type'] == 'cloze' else 'stem') or ''}"[:20000])
    return bloques[0].split("\n") if len(bloques) == 1 else []


# ── Ejecutar ────────────────────────────────────────────────────────────────

def _lineas(x: Any) -> List[str]:
    """La IA a veces manda el programa entero en un solo elemento."""
    return [r for y in (x if isinstance(x, list) else []) for r in str(y).split("\n")][:200]


def _ejecutar(programa: List[str]) -> str:
    if not programa:
        return ""
    try:
        r = traza_codigo.seguir("\n".join(programa))
    except Exception:  # noqa: BLE001 — un programa raro solo deja la pregunta sin hechos
        logger.debug("No se pudo seguir un programa de la comprobación", exc_info=True)
        return ""
    return str((r or {}).get("salida") or "").strip()


_UNA_LISTA = re.compile(r"\s{0,8}(\w{1,30})\s?=\s?\[([-\d., ]{5,200})\]\s?")
_REGLAS_DE_LISTA = (("queda EXACTAMENTE IGUAL que como entró", lambda x: x), ("queda EXACTAMENTE AL REVÉS de como entró", lambda x: x[::-1]),
                    ("queda ordenada de menor a mayor", sorted), ("queda ordenada de mayor a menor", lambda x: sorted(x, reverse=True)))


_FUNCION = re.compile(r"\s{0,8}(?:funci[oó]n|def|function|procedimiento|algoritmo|void)\s+(\w{1,40})\s?\(([^()]{0,80})\)", re.I)
_ES_TAMANO = re.compile(r"n|tam\w{0,6}|longitud|largo|len|size|cantidad", re.I)


def _con_datos_propios(codigo: List[str]) -> Tuple[List[str], List[str]]:
    """Una lista de partida para el código que solo recibe una lista (y su tamaño), si la pregunta no trae datos."""
    texto = "\n".join(codigo)
    listas = set(re.findall(r"(?<!\w)([^\W\d]\w{0,30})\[", texto))
    if len(listas) != 1:
        return [], []
    lista = listas.pop()
    antes, f = [f"{lista} = [7, 2, 9, 4, 5]"], _FUNCION.match(codigo[0]) if codigo else None
    if f is None:
        return antes + [f"{x} = 5" for x in ("n", "N") if re.search(rf"(?<!\w){x}(?!\w)", texto)], []
    nombres = [x.strip().split(" ")[-1].strip("[]") for x in f.group(2).split(",") if x.strip()]
    if lista not in nombres or not all(x == lista or _ES_TAMANO.fullmatch(x) for x in nombres):
        return [], []
    return antes + [f"{x} = 5" for x in nombres if x != lista], [f"{f.group(1)}({', '.join(nombres)})"]


def _regla_de_la_lista(codigo: List[str], antes: List[str], despues: List[str]) -> str:
    """Qué le hace SIEMPRE ese código a su lista, probado con cuatro órdenes distintos. La IA, con las cuatro salidas
    delante, todavía decía «una permutación arbitraria» de una lista que quedaba al revés. Si la lista de partida que dio
    la IA no sirve para probar (con tres elementos, varias reglas coinciden), se prueba con una propia."""
    return _probar_reglas(codigo, antes, despues) or _probar_reglas(codigo, *_con_datos_propios(codigo))


def _probar_reglas(codigo: List[str], antes: List[str], despues: List[str]) -> str:
    suyas = [(i, m) for i, m in enumerate(map(_UNA_LISTA.fullmatch, antes)) if m]
    if len(suyas) != 1:
        return ""
    donde, m = suyas[0]
    try:
        valores = [float(x) if "." in x else int(x) for x in m.group(2).split(",")]
    except ValueError:
        return ""
    if not 4 <= len(valores) <= 12 or len(set(valores)) < len(valores):
        return ""
    en_orden = sorted(valores)
    pruebas = [en_orden, en_orden[::-1], en_orden[1::2] + en_orden[::2], en_orden[len(valores) // 2:] + en_orden[:len(valores) // 2]]
    quedan = []
    for p in pruebas:
        r = pseudocodigo.seguir(codigo, antes[:donde] + [f"{m.group(1)} = {p!r}"] + antes[donde + 1:], despues)
        queda = ((r or {}).get("variables") or {}).get(m.group(1))
        if not isinstance(queda, list):
            return ""
        quedan.append(queda)
    for regla, como in _REGLAS_DE_LISTA:
        if all(q == como(p) for p, q in zip(pruebas, quedan)):
            return f"PROBADO con {len(pruebas)} listas de {len(valores)} elementos en distinto orden: `{m.group(1)}` SIEMPRE {regla}."
    return ""


def _el_suyo(q: Dict[str, Any], r: Dict[str, Any]) -> str:
    """Lo que da el código de la pregunta TAL COMO ESTÁ IMPRESO, con sus datos: qué imprime y cómo va quedando."""
    codigo = codigo_de(q)
    if not codigo:
        return ""
    antes, despues = _lineas(r.get("antes")), _lineas(r.get("despues"))
    try:
        da = pseudocodigo.seguir(codigo, antes, despues) or pseudocodigo.seguir(codigo, [], [])
    except Exception:  # noqa: BLE001
        logger.debug("No se pudo seguir el código de una pregunta", exc_info=True)
        return ""
    try:
        regla = _regla_de_la_lista(codigo, antes, despues)
    except Exception:  # noqa: BLE001
        logger.debug("No se pudo probar el código de una pregunta con otras listas", exc_info=True)
        regla = ""
    if not da:
        return "\n" + regla if regla else ""
    lineas = [f"Con {'; '.join(antes)}:"] if antes else []
    if da.get("salida"):
        lineas.append("Imprime: " + str(da["salida"])[:400])
    estado = lambda v: ", ".join(f"{k} = {x!r}" for k, x in list(v.items())[:10])     # noqa: E731
    if da.get("variables"):
        lineas.append("Al terminar: " + estado(da["variables"])[:400])
    for i, v in enumerate((da.get("vueltas") or [])[:6], 1):
        lineas.append(f"Tras la vuelta {i} del ciclo de fuera: " + estado(v)[:200])
    if len(lineas) == bool(antes):                           # se siguió, pero no dejó nada que ver
        lineas = []
    return "\n".join(lineas) + ("\n" + regla if regla else "")


_DE_QUIEN = re.compile(r"\b(?:,? ?(?:ya que|pues|porque|pero) )?(?:el|un) (?:experto|corrector|programa)(?: \w{1,20}){1,3} que ", re.I)


def _para_el_docente(motivo: Any) -> str:
    """El motivo sin hablar de quienes lo comprobaron («el experto señala que…»): el docente no sabe quiénes son."""
    t = cato._texto(motivo, 300)
    t = _DE_QUIEN.sub(lambda m: ", ya que " if re.match(r",? ?(?:ya que|pues|porque|pero)", m.group(0), re.I) and m.start() else "", t)
    t = re.sub(r"(?<! ) +,", ",", t).strip()
    if re.search(r"\bexperto\b|\bcorrector\b", t, re.I):
        return "otra respuesta también se puede defender"
    return t[:1].upper() + t[1:]


# ── Los dos caminos ─────────────────────────────────────────────────────────

def _por_num(datos: Dict[str, Any], grupo: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    validos, salida = {q["num"] for q in grupo}, {}
    for r in datos.get("respuestas") or []:
        n = cato._entero(r.get("orden")) if isinstance(r, dict) else None
        if n in validos:
            salida.setdefault(n, r)
    return salida


def _resolver(pedir: Pedir, clave: str, grupo: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """Camino A: {num: {"veredicto", "motivo", "hecho", "valor"}}."""
    vistas = _por_num(pedir(f"resolver:{clave}", PROMPT_RESOLVER, "PREGUNTAS\n\n" + "\n\n".join(map(sin_opciones, grupo)), RESOLVER_SCHEMA, True), grupo)
    hechos = {}
    for q in grupo:
        r = vistas.get(q["num"])
        if r is None:
            continue
        programa = _lineas(r.get("programa"))
        sale, suyo = _ejecutar(programa) if r.get("comprobable") else "", _el_suyo(q, r)
        if sale or suyo:
            hechos[q["num"]] = "\n".join(x for x in (
                "PROGRAMA:\n" + "\n".join(programa) + "\nSALIDA DEL PROGRAMA:\n" + sale[:MAX_SALIDA] if sale else "",
                "EL CÓDIGO DE LA PREGUNTA, EJECUTADO:\n" + suyo[-1600:] if suyo else "") if x)
    con_hechos = [q for q in grupo if q["num"] in hechos]
    if con_hechos:
        leidas = _por_num(pedir(f"leer:{clave}", PROMPT_LEER_RESULTADO,
                                "PREGUNTAS\n\n" + "\n\n".join(sin_opciones(q) + "\n" + hechos[q["num"]] for q in con_hechos), LEER_SCHEMA, False), con_hechos)
        for n, x in leidas.items():
            dice = str(x.get("respuesta") or "").strip()
            if dice and "NO SIRVE" not in dice[:40].upper():
                probado = hechos[n][hechos[n].rfind("\nPROBADO con "):].strip() if "\nPROBADO con " in hechos[n] else ""
                vistas[n].update(respuesta=f"{probado} {dice} — {x.get('regla') or ''}".strip(" —"), hecho=True, probado=bool(probado), valor=str(x.get("valor") or "").strip())

    def ficha(q: Dict[str, Any]) -> str:
        r = vistas[q["num"]]
        return (_completa(q, claves[q["num"]]) + f"\nEXPERTO{' (COMPROBADO)' if r.get('hecho') else ''}: {cato._texto(r.get('respuesta'), 1500)}"
                + (f"\nEl experto avisa de otra respuesta posible: {cato._texto(r.get('varias'), 500)}" if str(r.get("varias") or "").strip() else ""))
    con_respuesta = [q for q in grupo if str((vistas.get(q["num"]) or {}).get("respuesta") or "").strip()]
    if not con_respuesta:
        return {}
    juicio = _por_num(pedir(f"juzgar:{clave}", PROMPT_JUZGAR_CLAVE, "PREGUNTAS\n\n" + "\n\n".join(map(ficha, con_respuesta)), JUZGAR_SCHEMA, True), con_respuesta)
    return {n: {"veredicto": x.get("veredicto"), "motivo": _para_el_docente(x.get("motivo")), "hecho": bool(vistas[n].get("hecho")),
                "valor": vistas[n].get("valor") or "", "probado": bool(vistas[n].get("probado")), "pais": x.get("cambia_de_pais") is True, "experto": cato._texto(vistas[n].get("respuesta"), 400)} for n, x in juicio.items()}


def _reclamar(pedir: Pedir, clave: str, grupo: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """Camino B: {num: {"procede": bool, "motivo"}}."""
    fichas = {q["num"]: _completa(q, claves[q["num"]]) for q in grupo}
    reclamos = _por_num(pedir(f"reclamar:{clave}", PROMPT_RECLAMAR, "PREGUNTAS\n\n" + "\n\n".join(fichas.values()), RECLAMAR_SCHEMA, True), grupo)
    salida = {n: {"procede": False, "motivo": ""} for n in reclamos}
    dudosas = [q for q in grupo if (reclamos.get(q["num"]) or {}).get("reclamo") is True]
    if dudosas:
        fallos = _por_num(pedir(f"fallo:{clave}", PROMPT_JUZGAR_RECLAMO, "PREGUNTAS\n\n" + "\n\n".join(
            fichas[q["num"]] + "\nRECLAMO: " + cato._texto(reclamos[q["num"]].get("argumento"), 1500) for q in dudosas), FALLO_SCHEMA, True), dudosas)
        for q in dudosas:
            r = fallos.get(q["num"])
            if r is None:
                salida.pop(q["num"])                         # sin el fallo, no se sabe
            elif r.get("fallo") == "procede":
                salida[q["num"]] = {"procede": True, "motivo": _para_el_docente(r.get("motivo"))}
    return salida


def _da_otra_cosa(q: Dict[str, Any], clave: Dict[str, Any], valor: str) -> bool:
    """¿El resultado comprobado es, sin dudas, OTRA de las opciones u otro número? (aunque el corrector lo diera por bueno)."""
    if not valor:
        return False
    if q["type"] == "multichoice":
        opciones = q["data"].get("options") or {}
        suya = cato.letras_de(valor, opciones)
        buenas = {list(opciones)[i] for i in clave.get("correct_idx") or [] if 0 <= i < len(opciones)}
        return len(suya) == 1 and bool(buenas) and not suya & buenas
    if q["type"] in ("numerical", "truefalse"):
        numero = cato._numero(valor) if q["type"] == "numerical" else True
        return numero is not None and not cato.coincide_clave(q, clave, valor)
    return False


def comprobar(pedir: Pedir, nombre: str, preguntas: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """{num: {"estado": "confirmada" | "mal" | "dudosa", "motivo", "hecho"}}. Las que no se pudieron comprobar (falló su
    llamada o la IA se las saltó) no están. `nombre` distingue las llamadas de cada ronda."""
    grupos = [preguntas[i:i + POR_LOTE] for i in range(0, len(preguntas), POR_LOTE)]
    if len(grupos) > 1 and len(grupos[-1]) <= 2:
        grupos[-2:] = [grupos[-2] + grupos[-1]]
    tareas = [(camino, i, g) for i, g in enumerate(grupos) for camino in (_resolver, _reclamar)]

    def hacer(x: Tuple[Any, int, List[Dict[str, Any]]]) -> Optional[Dict[int, Dict[str, Any]]]:
        camino, i, grupo = x
        try:
            return camino(pedir, f"{nombre}{i}", grupo, claves)
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — las demás se comprueban igual
            logger.warning("Cato: no se pudo comprobar un grupo de respuestas: %s", exc)
            return None
    a: Dict[int, Dict[str, Any]] = {}
    b: Dict[int, Dict[str, Any]] = {}
    for (camino, _, _), r in zip(tareas, en_paralelo(hacer, tareas, A_LA_VEZ)):
        (a if camino is _resolver else b).update(r or {})
    salida: Dict[int, Dict[str, Any]] = {}
    for q in preguntas:
        n = q["num"]
        experto, reclamo = a.get(n), b.get(n)
        if experto and experto["hecho"] and _da_otra_cosa(q, claves[n], experto["valor"]):
            salida[n] = {"estado": "mal", "motivo": f"al comprobarla da «{cato._recorte(experto['valor'], 80)}»", "hecho": True}
        elif experto and experto["veredicto"] in ("mal", "dudosa"):
            salida[n] = {"estado": experto["veredicto"], "motivo": experto["motivo"], "hecho": experto["hecho"]}
        elif experto and experto["pais"]:
            salida[n] = {"estado": "dudosa", "motivo": CAMBIA_DE_PAIS, "hecho": False}
        elif reclamo and reclamo["procede"] and not (experto and experto["probado"] and experto["veredicto"] == "bien"):
            salida[n] = {"estado": "dudosa", "motivo": reclamo["motivo"], "hecho": False}
        elif experto and experto["veredicto"] == "bien" and reclamo:
            salida[n] = {"estado": "confirmada", "motivo": "", "hecho": experto["hecho"]}
    return salida
