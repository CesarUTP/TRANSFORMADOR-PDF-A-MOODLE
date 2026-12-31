"""
revision_ia.py — Cato ayuda con la evaluación que ya está en el editor (3.15, pedido del docente).

  revisar_clave        contesta cada pregunta SIN ver la clave y dice dónde no coincide, dónde otra opción también
                       se puede defender o la pregunta es ambigua (frases de «Revisar»). Desde la 3.36 suma la
                       comprobación con que Cato crea (cato_comprobar.py): nunca quita la respuesta del docente, avisa.
  retroalimentaciones  escribe la retroalimentación de varias preguntas (pocas llamadas para toda la evaluación).
  mejorar_opciones     propone opciones incorrectas más creíbles para UNA pregunta de selección múltiple.
  cambiar_tipo         propone la misma pregunta escrita en otro tipo.
  clasificar_niveles   el nivel de exigencia de cada pregunta (pantalla final: cuánto exige la evaluación).

Todo PROPONE: el editor lo muestra y el docente acepta o rechaza cada cosa; nada cambia la evaluación por sí solo.
Reutiliza la maquinaria de Cato (asistente_ia): las llamadas JSON, la comprobación de respuestas, la forma de sus
preguntas y el adaptador de la conversión.
"""

import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

import asistente_ia as cato
import ayuda_ia
import cato_comprobar
import comparar_respuestas
import formato_documento
import ordenar
from answer_matching import OPCION_POSICIONAL
from en_paralelo import en_paralelo
from ia_cancelacion import ConversionCancelada
from ia_prompts import (COMPROBAR_SCHEMA, CREAR_SCHEMA, MATERIAL_EDITOR, MEJORAR_OPCIONES_SCHEMA, NIVELES_SCHEMA,
                        PROMPT_CAMBIAR_TIPO, PROMPT_COMPROBAR_EVALUACION, PROMPT_MEJORAR_OPCIONES, PROMPT_NIVELES,
                        PROMPT_RETRO_LOTE, RAZONAMIENTO_COMPROBAR, RETRO_LOTE_SCHEMA)
from ia_proveedor import ParteIA, parte_texto
from modelo import SIN_RESPUESTA, Clave, huecos_de_cloze
from schema_adapter import adapt

logger = logging.getLogger(__name__)

COMPROBABLES = cato.COMPROBABLES
LEIDAS = ("multichoice", "truefalse", "shortanswer", "numerical", "ordering")     # las que además contesta otra lectura, con las opciones a la vista
MAX_PREGUNTAS = 200          # más que cualquier evaluación real; frena un cuerpo desmesurado
LOTE_CLAVE = 25              # preguntas por llamada al revisar la clave (medido en Cato: 25 caben de sobra)
LOTE_RETRO = 15
LOTE_NIVELES = 60
MAX_IMAGENES_LOTE = 12       # imágenes por llamada; una pregunta con más que eso va sola

AVISO_OTRA = "Cato contestó «{respuesta}»: revisa la clave"
AVISO_AMBIGUA_MOTIVO = "Puede tener más de una respuesta defendible ({motivo}): revísala"
AVISO_CLAVE_MAL = "La respuesta marcada puede estar mal ({motivo}): revísala"
AVISO_SUGERIDA_DUDOSA = "Al comprobarla no la pude confirmar: {motivo}."
AVISO_SUGERIDA_SIN_COMPROBAR = "No pude comprobarla: verifícala con cuidado."
AVISO_CAMBIO_TIPO = "Cato la pasó a {tipo}: revisa el enunciado y la respuesta"


# ── Lo que llega del editor ─────────────────────────────────────────────

def _s(v: Any, limite: int = 4000) -> str:
    return ayuda_ia._s(v, limite)


def _preguntas(preguntas: Any) -> List[Dict[str, Any]]:
    """Las preguntas del editor ({num, type, data}) con forma válida; las que no la tienen se ignoran."""
    if not isinstance(preguntas, list) or not preguntas:
        raise HTTPException(status_code=422, detail="La evaluación no tiene preguntas.")
    if len(preguntas) > MAX_PREGUNTAS:
        raise HTTPException(status_code=422, detail=f"Cato revisa hasta {MAX_PREGUNTAS} preguntas a la vez.")
    salida, vistos = [], set()
    for q in preguntas:
        if not isinstance(q, dict) or q.get("type") not in ayuda_ia._TIPOS or not isinstance(q.get("data"), dict):
            continue
        num = cato._entero(q.get("num"))
        if num is None or num < 1 or num in vistos:
            continue
        vistos.add(num)
        salida.append({"num": num, "type": q["type"], "data": q["data"]})
    if not salida:
        raise HTTPException(status_code=422, detail="La evaluación no tiene preguntas.")
    return salida


def _respuesta(clave: Any, num: int) -> Dict[str, Any]:
    if not isinstance(clave, dict):
        return {}
    r = clave.get(str(num), clave.get(num))
    return r if isinstance(r, dict) else {}


def _tiene_enunciado(q: Dict[str, Any]) -> bool:
    data = q["data"]
    return bool(_s(data.get("text") if q["type"] == "cloze" else data.get("stem")))


def _opciones(q: Dict[str, Any]) -> Dict[str, str]:
    """Las opciones CON texto de una selección múltiple, por letra y en orden."""
    crudas = q["data"].get("options")
    if not isinstance(crudas, dict):
        return {}
    return {str(k): _s(v, 1500) for k, v in sorted(crudas.items(), key=lambda kv: str(kv[0])) if _s(v, 1500)}


def _letras_correctas(q: Dict[str, Any], r: Dict[str, Any]) -> List[str]:
    """Las letras marcadas como correctas: por posición (correct_idx, la forma del editor, que no se confunde con un
    « | » dentro de una opción) o, si no viene, por el texto de la clave."""
    crudas = q["data"].get("options") if isinstance(q["data"].get("options"), dict) else {}
    todas = sorted(str(k) for k in crudas)
    opciones = _opciones(q)
    idx = r.get("correct_idx")
    if isinstance(idx, list) and idx:
        letras = [todas[i] for i in idx if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(todas)]
        return [L for L in dict.fromkeys(letras) if L in opciones]
    suyas = cato.letras_de(_s(r.get("answer")), opciones)
    return [L for L in opciones if L in suyas]


def _imagenes(q: Dict[str, Any]) -> List[ParteIA]:
    return ayuda_ia._imagenes(q)


def _lotes(items: List[Any], tam: int, imagenes=lambda x: 0) -> Iterable[List[Any]]:
    """Grupos de hasta `tam` elementos y MAX_IMAGENES_LOTE imágenes (un elemento con más imágenes va solo)."""
    lote: List[Any] = []
    n_img = 0
    for x in items:
        k = imagenes(x)
        if lote and (len(lote) >= tam or n_img + k > MAX_IMAGENES_LOTE):
            yield lote
            lote, n_img = [], 0
        lote.append(x)
        n_img += k
    if lote:
        yield lote


def _por_orden(lista: Any, nums: Iterable[int]) -> Dict[int, Dict[str, Any]]:
    """{num: respuesta} SOLO de las preguntas que iban en esa llamada: si la IA numera un grupo desde 1 otra vez, sus
    respuestas no caen sobre las preguntas de otro grupo (se quedan sin comprobar)."""
    validos = set(nums)
    salida = {}
    for r in lista if isinstance(lista, list) else []:
        n = cato._entero(r.get("orden")) if isinstance(r, dict) else None
        if n in validos:
            salida.setdefault(n, r)
    return salida


def _en_lotes(lotes: List[List[Any]], llamar) -> Tuple[Dict[int, Dict[str, Any]], List[List[Any]]]:
    """Llama a `llamar(lote)` con cada lote y junta lo que devuelve ({num: resultado}). Un lote que falla (respuesta
    cortada o mal formada) no tira los demás: se devuelve aparte. Si la IA no está disponible (sin clave, sin cupo,
    saturada) o fallan TODOS, el error llega al editor."""
    juntos: Dict[int, Dict[str, Any]] = {}
    fallidos: List[List[Any]] = []
    ultimo: Optional[Exception] = None
    for lote in lotes:
        try:
            juntos.update(llamar(lote))
        except HTTPException as exc:
            if exc.status_code in (401, 403, 429, 503):
                raise
            ultimo = exc
            fallidos.append(lote)
        except Exception as exc:  # noqa: BLE001 — el resto de la evaluación sigue
            logger.warning("Cato en el editor: falló un grupo de preguntas: %s", exc)
            ultimo = exc
            fallidos.append(lote)
    if lotes and len(fallidos) == len(lotes) and ultimo is not None:
        if isinstance(ultimo, HTTPException):
            raise ultimo
        raise HTTPException(status_code=502, detail="Cato no pudo completar la revisión. Inténtalo de nuevo.")
    return juntos, fallidos


# ── 1 y 3. Revisar la clave (y lo ambiguo) ──────────────────────────────

def _con_marcas(data: Dict[str, Any]) -> Dict[str, Any]:
    """Los enunciados con su código y su tabla escritos como los escribe Cato: sin las marcas, el código impreso en la
    pregunta no se encontraba y no se ejecutaba (medido: así se le pasó una clave falsa)."""
    return {**data, **{c: ayuda_ia._campo(data, c, True) for c in ("contexto", "stem", "text") if isinstance(data.get(c), str)}}


def _para_comprobar(q: Dict[str, Any]) -> Dict[str, Any]:
    """La pregunta como la ve el estudiante: en selección múltiple, sin las opciones vacías."""
    data = _con_marcas(q["data"])
    if q["type"] == "multichoice":
        data["options"] = _opciones(q)
    elif q["type"] == "ordering":
        data["items"] = ayuda_ia._elementos(data)
    return {"num": q["num"], "type": q["type"], "data": data}


def _como_se_ve(q: Dict[str, Any], texto: str) -> str:
    """La respuesta de Cato como la ve el docente: en selección múltiple, con su letra («B. Tres»)."""
    texto = cato._recorte(texto, 160)
    if q["type"] == "multichoice":
        opciones = _opciones(q)
        partes = []
        for p in comparar_respuestas.partes(texto, opciones):
            letra = next(iter(cato.cuales(p, opciones)), None)
            partes.append(f"{letra}. {cato._recorte(opciones[letra], 80)}" if letra else p.strip())
        return " y ".join(partes) or texto
    if q["type"] == "ordering":
        orden = ordenar.respuesta_leida(ayuda_ia._elementos(q["data"]), texto)
        return cato._recorte(" → ".join(ayuda_ia._elementos(q["data"])[k] for k in orden), 160) if orden else texto
    if q["type"] == "truefalse":
        return "Verdadero" if cato._norm(texto)[:1] == "v" else "Falso" if cato._norm(texto)[:1] == "f" else texto
    if q["type"] == "numerical" and re.fullmatch(r"-?\d+\.0+", texto.strip()):
        return texto.strip().split(".")[0]   # «30.0» se lee «30»
    return texto


def juzgar(q: Dict[str, Any], respuesta: str, r: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """El resultado de UNA pregunta: «coincide», «otra» (Cato contestó otra cosa), «defendible» (otra opción también
    se puede defender), «ambigua» o «sin_comprobar», con las frases de «Revisar» que corresponden."""
    if not isinstance(r, dict):
        return {"num": q["num"], "estado": "sin_comprobar", "frases": []}
    q = _para_comprobar(q)
    respuesta_ia = _s(r.get("respuesta"), 600)
    motivo = cato._recorte(_s(r.get("motivo"), 400).rstrip("."), 140)
    nivel = r.get("nivel") if r.get("nivel") in cato.NIVELES else ""
    base = {"num": q["num"], "respuesta_ia": _como_se_ve(q, respuesta_ia) if respuesta_ia else "", "motivo": motivo, "nivel": nivel}
    defendibles = cato.otras_defendibles(q, respuesta, r)
    if defendibles:
        frases = [cato.AVISO_DEFENDIBLE.format(opcion=cato._recorte(o, 60)) for o in defendibles[:2]]
        return {**base, "estado": "defendible", "frases": frases}
    if r.get("ambigua") is True:
        frase = AVISO_AMBIGUA_MOTIVO.format(motivo=motivo[:1].lower() + motivo[1:]) if motivo else cato.AVISO_AMBIGUA
        return {**base, "estado": "ambigua", "frases": [frase]}
    if respuesta_ia and not cato.coincide_clave(q, {"answer": respuesta, "orden": respuesta.split("; ")}, respuesta_ia):
        return {**base, "estado": "otra", "frases": [AVISO_OTRA.format(respuesta=base["respuesta_ia"])]}
    if not respuesta_ia:
        return {"num": q["num"], "estado": "sin_comprobar", "frases": []}
    return {**base, "estado": "coincide", "frases": []}


def _clave_entera(q: Dict[str, Any], r: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(pregunta, clave) de un emparejamiento o un «Completar» con la forma que comprueba Cato; None si le falta algo."""
    if q["type"] == "matching":
        col_a, col_b = ayuda_ia._columnas(q["data"])
        pares = {str(k): str(v).lower() for k, v in (r.get("pairs") if isinstance(r.get("pairs"), dict) else {}).items() if str(k) in col_a}
        letras = {k.lower() for k in col_b}
        if not col_a or set(pares) != set(col_a) or not set(pares.values()) <= letras:
            return None
        return {**q, "data": {**_con_marcas(q["data"]), "col_a": col_a, "col_b": col_b}}, {"type": "matching", "answer": "", "pairs": pares}
    huecos = [{"letra": h.letra.upper(), "options": [str(o) for o in h.opciones], "correct_idx": h.resolver()[0]}
              for h in huecos_de_cloze(str(q["data"].get("text") or ""), str(r.get("answer") or ""), Clave.desde_dict(r).huecos)]
    if not huecos or not all(h["correct_idx"] and str(h["options"][h["correct_idx"][0]]).strip() for h in huecos):
        return None
    return {**q, "data": _con_marcas(q["data"])}, {"type": "cloze", "answer": "", "huecos": huecos}


def _a_fondo(a_comprobar: List[Tuple[Dict[str, Any], Dict[str, Any]]]) -> Dict[int, Dict[str, Any]]:
    """La comprobación con que Cato crea (cato_comprobar), sobre lo que hay en el editor. Las que llevan imágenes, en
    grupos aparte con ellas. Si falla, {}: queda la otra lectura."""
    claves = {q["num"]: k for q, k in a_comprobar}
    sin_img = [q for q, _ in a_comprobar if not _imagenes(q)]
    grupos = ([sin_img] if sin_img else []) + list(_lotes([q for q, _ in a_comprobar if _imagenes(q)], cato_comprobar.POR_LOTE, lambda q: len(_imagenes(q))))

    def comprobar(x: Tuple[int, List[Dict[str, Any]]]) -> Dict[int, Dict[str, Any]]:
        i, grupo = x
        fotos: List[ParteIA] = []
        for q in grupo:
            suyas = _imagenes(q)
            fotos += [parte_texto(f"Imágenes de la PREGUNTA {q['num']}:")] + suyas if suyas else []

        def pedir(_clave: str, prompt: str, texto: str, esquema: dict, _con_material: bool) -> Dict[str, Any]:
            return cato._llamar(prompt, [parte_texto(texto)] + fotos, esquema, 0.0, material=[parte_texto(MATERIAL_EDITOR)], razonamiento=RAZONAMIENTO_COMPROBAR)
        return cato_comprobar.comprobar(pedir, f"editor{i}_", grupo, claves)
    juntas: Dict[int, Dict[str, Any]] = {}
    for r in en_paralelo(comprobar, list(enumerate(grupos)), 2):
        juntas.update(r)
    return juntas


def _frase(j: Dict[str, Any]) -> str:
    """Lo que dijo la comprobación, como se le cuenta al docente dentro de una frase («al comprobarla da «12»»)."""
    motivo = cato._recorte(str(j.get("motivo") or "").rstrip("."), 200) or "no se pudo demostrar"
    return motivo[:1].lower() + motivo[1:]


def con_la_comprobacion(r: Dict[str, Any], j: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """El resultado de una pregunta, con lo que dijo la comprobación a fondo."""
    if not j or r["estado"] in ("defendible", "ambigua"):        # lo más preciso ya está dicho
        return r
    if j["estado"] == "confirmada":
        # Una lectura contestó otra cosa, pero al ejecutarlo da lo que marcó el docente: la equivocada era la lectura.
        return {**r, "estado": "coincide", "frases": []} if r["estado"] == "sin_comprobar" or j["hecho"] else r
    motivo = _frase(j)
    if j["estado"] == "dudosa":
        return {**r, "estado": "ambigua", "motivo": motivo, "frases": [AVISO_AMBIGUA_MOTIVO.format(motivo=motivo)]}
    return {**r, "estado": "otra", "motivo": motivo, "frases": r["frases"] or [AVISO_CLAVE_MAL.format(motivo=motivo)]}


def revisar_clave(preguntas: Any, clave: Any) -> Dict[str, Any]:
    """Cato comprueba la respuesta de cada pregunta sin tomar la del docente por buena. Devuelve
    {resultados: [{num, estado, respuesta_ia, motivo, nivel, frases}], otros_tipos: n} (las de desarrollo)."""
    qs = _preguntas(preguntas)
    resultados: List[Dict[str, Any]] = []
    a_comprobar: List[Tuple[Dict[str, Any], str, bool]] = []
    a_fondo: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    otros = 0
    for q in qs:
        if q["type"] not in COMPROBABLES:
            otros += 1
            continue
        if not _tiene_enunciado(q) or (q["type"] == "multichoice" and len(_opciones(q)) < 2):
            continue
        if q["type"] == "ordering" and len(ayuda_ia._elementos(q["data"])) < len(q["data"].get("items") or {}):
            continue
        r = _respuesta(clave, q["num"])
        if q["type"] not in LEIDAS:
            entera = _clave_entera(q, r)
            if entera:
                a_fondo.append(entera)
            else:
                resultados.append({"num": q["num"], "estado": "sin_clave", "frases": []})
            continue
        if q["type"] == "multichoice":
            letras = _letras_correctas(q, r)
            texto = " | ".join(_opciones(q)[L] for L in letras)
            varias = len(letras) > 1
        elif q["type"] == "ordering":
            orden = ordenar.orden_guardado(ayuda_ia._elementos(q["data"]), r.get("orden"), _s(r.get("answer")))
            texto, varias = ordenar.escrito(orden or []), False
        else:
            texto, varias = _s(r.get("answer"), 600), False
        if not texto or texto == SIN_RESPUESTA:
            resultados.append({"num": q["num"], "estado": "sin_clave", "frases": []})
            continue
        a_comprobar.append((q, texto, varias))
        suya = _para_comprobar(q)
        a_fondo.append((suya, {"type": q["type"], "answer": texto, "orden": texto.split("; "),
                               "correct_idx": [i for i, L in enumerate(suya["data"].get("options") or {}) if L in letras] if q["type"] == "multichoice" else []}))
    if not a_fondo:
        raise HTTPException(status_code=422, detail=(
            "Cato revisa la clave de las preguntas que ya tienen respuesta (todas menos las de desarrollo, que las califica una persona): "
            "esta evaluación no tiene ninguna, por ejemplo una de selección múltiple con su opción marcada."))
    cato._comprobar_clave()

    def llamar(lote):
        partes: List[ParteIA] = []
        for q, _, varias in lote:
            partes.append(parte_texto(cato.texto_para_comprobar(_para_comprobar(q), varias)))
            partes.extend(_imagenes(q))
        datos = cato._llamar(PROMPT_COMPROBAR_EVALUACION, partes, COMPROBAR_SCHEMA, 0.0,
                             material=[parte_texto(MATERIAL_EDITOR)])
        return _por_orden(datos.get("respuestas"), (q["num"] for q, _, _ in lote))

    lotes = list(_lotes(a_comprobar, LOTE_CLAVE, lambda x: len(_imagenes(x[0]))))

    def fondo() -> Dict[int, Dict[str, Any]]:
        try:
            return _a_fondo(a_fondo)
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — queda la otra lectura
            logger.warning("Cato en el editor: falló la comprobación a fondo: %s", exc)
            return {}
    lectura, juicios = en_paralelo(lambda paso: paso(), [lambda: _en_lotes(lotes, llamar), fondo])
    vistas = lectura[0]
    for q, texto, _ in a_comprobar:
        resultados.append(con_la_comprobacion(juzgar(q, texto, vistas.get(q["num"])), juicios.get(q["num"])))
    leidas = {q["num"] for q, _, _ in a_comprobar}
    for q, _ in a_fondo:
        if q["num"] not in leidas:
            resultados.append(con_la_comprobacion({"num": q["num"], "estado": "sin_comprobar", "frases": []}, juicios.get(q["num"])))
    resultados.sort(key=lambda x: x["num"])
    return {"resultados": resultados, "otros_tipos": otros}


# ── «Sugerir respuesta» y «Reescribir en otro tipo», comprobadas ────────

def _comprobar_una(q: Dict[str, Any], clave: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lo que dice la comprobación de UNA pregunta con esa respuesta; None si no se pudo comprobar."""
    try:
        return _a_fondo([(q, clave)]).get(q["num"])
    except ConversionCancelada:
        raise
    except Exception as exc:  # noqa: BLE001 — la propuesta llega igual, sin comprobar
        logger.warning("Cato en el editor: no se pudo comprobar la propuesta: %s", exc)
        return None


def _clave_de_sugerencia(q: Dict[str, Any], sug: Dict[str, Any], respuesta: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(pregunta, clave) con lo que propuso «Sugerir respuesta» en vez de lo que hay marcado."""
    tipo, limpia = q["type"], _para_comprobar(q)
    if tipo == "multichoice":
        opciones = limpia["data"]["options"]
        idx = [i for i, L in enumerate(opciones) if L in sug["letras"]]
        return limpia, {"type": tipo, "answer": " | ".join(list(opciones.values())[i] for i in idx), "correct_idx": idx}
    if tipo == "matching":
        col_a, col_b = ayuda_ia._columnas(q["data"])
        return {**q, "data": {**_con_marcas(q["data"]), "col_a": col_a, "col_b": col_b}}, {"type": tipo, "answer": "", "pairs": dict(sug["pares"])}
    if tipo == "cloze":
        huecos = []
        for h in ayuda_ia._huecos_de(q, respuesta):
            suya = sug["huecos"][h.letra.upper()]
            huecos.append({"letra": h.letra.upper(), "options": [suya] if isinstance(suya, str) else [str(o) for o in h.opciones],
                           "correct_idx": [0 if isinstance(suya, str) else suya]})
        return limpia, {"type": tipo, "answer": "", "huecos": huecos}
    if tipo == "ordering":
        return limpia, {"type": tipo, "answer": "; ".join(sug["orden"]), "orden": list(sug["orden"])}
    return limpia, {"type": tipo, "answer": str(sug["respuesta"])}


def sugerir_respuesta(q: Dict[str, Any], respuesta: Any = None) -> Dict[str, Any]:
    """«Sugerir respuesta» (ayuda_ia) y, encima, la comprobación: si no la confirma, la propuesta llega con su `aviso`."""
    datos = ayuda_ia.sugerir_respuesta(q, respuesta)
    if datos["tipo"] not in COMPROBABLES:
        return datos
    una = {"num": 1, "type": q["type"], "data": q["data"]}
    j = _comprobar_una(*_clave_de_sugerencia(una, datos["sugerencia"], respuesta))
    if j is None:
        return {**datos, "aviso": AVISO_SUGERIDA_SIN_COMPROBAR}
    return datos if j["estado"] == "confirmada" else {**datos, "aviso": AVISO_SUGERIDA_DUDOSA.format(motivo=_frase(j))}


# ── 6. Retroalimentación de varias preguntas ────────────────────────────

def _texto_numerado(q: Dict[str, Any], r: Dict[str, Any]) -> str:
    return ayuda_ia.texto_pregunta(q, r).replace("PREGUNTA (", f"PREGUNTA {q['num']} (", 1)


def _con_su_formato(num: int, texto: str) -> Dict[str, Any]:
    """{num, texto} y, si nombra código entre comillas invertidas, su formato en `rico`."""
    plano, doc = formato_documento.texto_y_rico(texto)
    return {"num": num, "texto": plano, **({"rico": doc} if doc else {})}


def retroalimentaciones(preguntas: Any, clave: Any) -> Dict[str, Any]:
    """La retroalimentación de cada pregunta recibida (el editor manda las que no la tienen). Devuelve
    {retroalimentaciones: [{num, texto}], sin_escribir: [num]}."""
    qs = [q for q in _preguntas(preguntas) if _tiene_enunciado(q)]
    if not qs:
        raise HTTPException(status_code=422, detail="Escribe primero el enunciado de las preguntas.")
    cato._comprobar_clave()

    def llamar(lote):
        partes: List[ParteIA] = []
        for q in lote:
            partes.append(parte_texto(_texto_numerado(q, _respuesta(clave, q["num"]))))
            partes.extend(_imagenes(q))
        datos = cato._llamar(PROMPT_RETRO_LOTE, partes, RETRO_LOTE_SCHEMA, 0.3)
        return _por_orden(datos.get("retroalimentaciones"), (q["num"] for q in lote))

    lotes = list(_lotes(qs, LOTE_RETRO, lambda q: len(_imagenes(q))))
    vistas, _ = _en_lotes(lotes, llamar)
    salida, faltan = [], []
    for q in qs:
        texto = ayuda_ia._limpiar(_s((vistas.get(q["num"]) or {}).get("texto"), 2000))
        texto = re.sub(r"^\s*(?:pregunta\s*)?\d+\s*[.:)\-–]\s*", "", texto, flags=re.I).strip()
        if texto:
            salida.append(_con_su_formato(q["num"], texto))
        else:
            faltan.append(q["num"])
    return {"retroalimentaciones": salida, "sin_escribir": faltan}


# ── 2. Mejorar las opciones incorrectas de UNA selección múltiple ───────

_LETRA_DELANTE = re.compile(r"^\(?[A-Za-z][).:]\s+")


def _desvio(correctas: List[str], incorrectas: List[str]) -> float:
    """Cuánto se aparta el largo de las incorrectas del de las correctas (1 = igual; 2 = el doble o la mitad)."""
    a = max(1.0, sum(len(t) for t in correctas) / len(correctas))
    b = max(1.0, sum(len(t) for t in incorrectas) / len(incorrectas))
    return max(a / b, b / a)


def texto_para_mejorar(q: Dict[str, Any], correctas: List[str], cambiar: List[str], quedan: List[str]) -> str:
    opciones = _opciones(q)
    textos = [opciones[L] for L in correctas]
    n = round(sum(len(t) for t in textos) / len(textos))
    if len(correctas) == 1 and len(cambiar) >= 2:
        largo = f"entre {round(n * 0.85)} y {round(n * 1.2)} caracteres, y al menos una de más de {n}"
    else:
        largo = f"entre {round(n * 0.8)} y {round(n * 1.2)} caracteres"
    escrita = {L: ayuda_ia._campo(q["data"], "options", True, L, 600) for L in opciones}
    lineas = ["PREGUNTA (selección múltiple)"]
    lineas += ayuda_ia._lineas_compartido(q["data"], True)
    lineas.append("Enunciado: " + ayuda_ia._campo(q["data"], "stem", True))
    for L in correctas:
        lineas.append(f"Correcta ({len(opciones[L])} caracteres): {escrita[L]}")
    for L in quedan:
        lineas.append(f"Opción que no cambia: {escrita[L]}")
    lineas.append(f"Incorrectas que hay que mejorar ({len(cambiar)}, en este orden):")
    lineas += [f"- {escrita[L]}" for L in cambiar]
    lineas.append(f"Largo de cada incorrecta nueva: {largo}.")
    return "\n".join(lineas)


def mejorar_opciones(q: Dict[str, Any], respuesta: Any) -> Dict[str, Any]:
    """Propone incorrectas más creíbles para una selección múltiple: {opciones: {letra: texto nuevo}, motivo}. Las que
    dependen de su posición («todas las anteriores») no se tocan. Solo se propone si llegan todas, distintas entre sí,
    distintas de la correcta y sin dejar los largos más desparejos."""
    ayuda_ia._comprobar(q)
    if q.get("type") != "multichoice":
        raise HTTPException(status_code=422, detail="Solo las preguntas de selección múltiple tienen opciones incorrectas que mejorar.")
    q = {"num": 1, "type": "multichoice", "data": q.get("data") or {}}
    r = respuesta if isinstance(respuesta, dict) else {"answer": respuesta}
    opciones = _opciones(q)
    correctas = _letras_correctas(q, r)
    if not correctas:
        raise HTTPException(status_code=422, detail="Marca primero la opción correcta: Cato necesita saber cuál es para mejorar las demás.")
    cambiar = [L for L in opciones if L not in correctas and not OPCION_POSICIONAL.search(opciones[L])]
    quedan = [L for L in opciones if L not in correctas and L not in cambiar]
    if not cambiar:
        raise HTTPException(status_code=422, detail="Esta pregunta no tiene opciones incorrectas que Cato pueda mejorar.")
    cato._comprobar_clave()
    datos = cato._llamar(PROMPT_MEJORAR_OPCIONES, [parte_texto(texto_para_mejorar(q, correctas, cambiar, quedan))] + _imagenes(q),
                         MEJORAR_OPCIONES_SCHEMA, 0.4)
    leidas = [formato_documento.texto_y_rico(_LETRA_DELANTE.sub("", _s(x, 600))) for x in (datos.get("incorrectas") or []) if isinstance(x, str)]
    nuevas = [plano for plano, _ in leidas]
    normas = [cato.huella_opcion(x) for x in nuevas]
    fijas = {cato.huella_opcion(opciones[L]) for L in correctas + quedan}
    if (len(nuevas) != len(cambiar) or not all(x.strip() for x in nuevas) or len(set(normas)) != len(normas) or fijas & set(normas)
            or any(OPCION_POSICIONAL.search(x) for x in nuevas)):
        raise HTTPException(status_code=502, detail="La propuesta de Cato no sirvió (faltaban opciones o repetía alguna). Inténtalo de nuevo.")
    textos_correctas = [opciones[L] for L in correctas]
    if _desvio(textos_correctas, nuevas) > max(_desvio(textos_correctas, [opciones[L] for L in cambiar]), 1.3):
        raise HTTPException(status_code=502, detail="La propuesta de Cato dejaba el largo de las opciones más desparejo. Inténtalo de nuevo.")
    propuesta = {L: t for L, t in zip(cambiar, nuevas, strict=True) if cato.huella_opcion(t) != cato.huella_opcion(opciones[L])}
    rico = {L: doc for L, (_, doc) in zip(cambiar, leidas, strict=True) if doc and L in propuesta}
    return {"opciones": propuesta, "rico": rico, "motivo": cato._recorte(_s(datos.get("motivo"), 400), 200)}


# ── 4. Cambiar el tipo de UNA pregunta ──────────────────────────────────

def cambiar_tipo(q: Dict[str, Any], respuesta: Any, tipo: Any) -> Dict[str, Any]:
    """La misma pregunta escrita en otro tipo, con la forma del editor: {pregunta: {type, data}, respuesta}. El
    enunciado compartido, las imágenes y los puntos los conserva el editor."""
    ayuda_ia._comprobar(q)
    if tipo not in ayuda_ia._TIPOS:
        raise HTTPException(status_code=422, detail="Tipo de pregunta desconocido.")
    if tipo == q.get("type"):
        raise HTTPException(status_code=422, detail="La pregunta ya es de ese tipo.")
    nombre = cato.NOMBRE_TIPO.get(tipo, tipo)
    cato._comprobar_clave()
    texto = ayuda_ia.texto_pregunta(q, respuesta) + f"\n\nTIPO NUEVO: {nombre} ({tipo})"
    datos = cato._llamar(PROMPT_CAMBIAR_TIPO, [parte_texto(texto)] + _imagenes(q), CREAR_SCHEMA, 0.4)
    cato.sanear_preguntas(datos)
    cruda = next((x for x in datos["preguntas"] if x.get("tipo") == tipo), None)
    if cruda is None:
        raise HTTPException(status_code=502, detail=f"Cato no pudo pasarla a {nombre}. Inténtalo de nuevo.")
    if tipo == "ordering" and len(cruda["elementos"]) < 3:
        raise HTTPException(status_code=422, detail="Lo que evalúa esta pregunta no tiene una secuencia con un solo orden: no da para una de ordenar.")
    cruda.update({"orden": 1, "enunciado_compartido": "", "sigue_enunciado_compartido": False})
    cato.armar_partes(cruda)
    try:
        cato.envolver_formulas([cruda])
    except Exception as exc:  # noqa: BLE001 — es un retoque
        logger.warning("Cambiar el tipo: no se pudieron escribir las fórmulas en LaTeX: %s", exc)
    payload = cato.preparar_payload({"preguntas": [cruda]})
    preguntas, claves = adapt(payload)
    if not preguntas or preguntas[0].get("type") != tipo:
        raise HTTPException(status_code=502, detail=f"Cato no pudo pasarla a {nombre}. Inténtalo de nuevo.")
    nueva = preguntas[0]
    data = nueva["data"]
    data.pop("_comparte_imagen", None)   # marca interna del adaptador: la conversión la quita en imagenes.py
    if cruda.get("nivel") in cato.NIVELES:
        data["nivel"] = cruda["nivel"]
    if tipo == "essay":
        rubrica = cato._rubrica(cruda)
        if rubrica:
            data["info_calificador"] = rubrica
    data["avisos_ia"] = [AVISO_CAMBIO_TIPO.format(tipo=nombre)] + cato.avisos_de_estructura(payload["preguntas"][0])
    resultado = cato.operacion_no_cuadra(cruda)
    if resultado is not None:
        data["avisos_ia"].append(cato.AVISO_OPERACION.format(resultado=resultado))
    if tipo in COMPROBABLES and not data["avisos_ia"][1:]:      # con otro aviso ya se sabe que hay que revisarla
        k = claves.get(nueva["num"]) or {}
        j = _comprobar_una({**nueva, "data": {**data, "images": q["data"].get("images") or []}}, k) if cato_comprobar.clave_escrita(nueva, k).strip() else None
        if j is not None and j["estado"] != "confirmada":
            data["avisos_ia"].append((AVISO_CLAVE_MAL if j["estado"] == "mal" else AVISO_AMBIGUA_MOTIVO).format(motivo=_frase(j)))
    # Las tablas, el código y las negritas de la original vuelven como formato, no como marcas a la vista (pasaba en la 3.28).
    formato_documento.aplicar_a_la_ia([nueva], claves)
    return {"pregunta": {"type": nueva["type"], "data": data}, "respuesta": claves.get(nueva["num"]) or {}}


# ── 7. El nivel de exigencia de cada pregunta ───────────────────────────

def clasificar_niveles(preguntas: Any, clave: Any) -> Dict[str, Any]:
    """{niveles: {num: nivel}} de las preguntas con enunciado (sin imágenes: basta el texto y es más barato)."""
    qs = [q for q in _preguntas(preguntas) if _tiene_enunciado(q)]
    if not qs:
        raise HTTPException(status_code=422, detail="Escribe primero el enunciado de las preguntas.")
    cato._comprobar_clave()

    def llamar(lote):
        lista = "\n\n".join(_texto_numerado(q, _respuesta(clave, q["num"])) for q in lote)
        datos = cato._llamar(PROMPT_NIVELES, [parte_texto(lista)], NIVELES_SCHEMA, 0.0)
        return _por_orden(datos.get("preguntas"), (q["num"] for q in lote))

    vistas, _ = _en_lotes(list(_lotes(qs, LOTE_NIVELES)), llamar)
    niveles = {str(n): r["nivel"] for n, r in vistas.items() if r.get("nivel") in cato.NIVELES}
    return {"niveles": niveles}
