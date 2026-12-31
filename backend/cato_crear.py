"""
cato_crear.py — de la propuesta aprobada a las preguntas del editor (3.30).

  1. Escribe por tandas cortas, varias a la vez, con TODO lo que pide cada línea a su lado.
  2. El código compara cada pregunta con su línea (tipo, recurso, reglas, forma, cuenta) y repite SOLO las que fallan.
  3. Quita las pistas que delatan la correcta, pone las tildes que falten y las fórmulas en LaTeX.
  4. Otra lectura las contesta sin ver la clave. Las que no cuadran, tienen dos respuestas defendibles o quedaron más
     fáciles de lo pedido se escriben otra vez, y la nueva se queda SOLO si pasa la misma comprobación.
Lo que siga sin cuadrar llega al editor con su frase en «Revisar». Si una llamada falla, la evaluación llega sin ese paso.
"""

import copy
import logging
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException

import asistente_ia as cato
import calculo_seguro
import cato_plan
import formato_documento
from asistente_ia import COMPROBABLES, NOMBRE_RECURSO, NOMBRE_TIPO, TIPOS, _delimitado, _entero, _norm, _texto
from en_paralelo import en_paralelo
from ia_cancelacion import ConversionCancelada, comprobar_cancelacion
from ia_prompts import (COMPROBAR_SCHEMA, CREAR_SCHEMA, EQUILIBRAR_SCHEMA, PROMPT_COMPROBAR_EVALUACION, PROMPT_CREAR_EVALUACION,
                        PROMPT_EQUILIBRAR_OPCIONES, PROMPT_TILDES, TILDES_SCHEMA)
from ia_proveedor import ParteIA, parte_texto
from ia_seleccion import contador_de_progreso
from modelo import SIN_RESPUESTA
from schema_adapter import adapt
from validator import partition_questions

logger = logging.getLogger(__name__)

POR_TANDA = 8              # más juntas, la IA pierde detalle (medido: 8 en 6–8 s); los casos no se parten
POR_COMPROBACION = 20
MAX_REHACER = 16


def _en_tandas(lineas: List[Dict[str, Any]], tope: int = POR_TANDA) -> List[List[Dict[str, Any]]]:
    tandas: List[List[Dict[str, Any]]] = [[]]
    i = 0
    while i < len(lineas):
        j = i + 1
        while lineas[i]["caso"] and j < len(lineas) and lineas[j]["caso"] == lineas[i]["caso"]:
            j += 1
        if tandas[-1] and len(tandas[-1]) + j - i > tope:
            tandas.append([])
        tandas[-1] += lineas[i:j]
        i = j
    # Una última tanda de una o dos preguntas se reparte mejor con la anterior.
    if len(tandas) > 1 and len(tandas[-1]) <= 2 and len(tandas[-2]) + len(tandas[-1]) <= tope + 2:
        ultima = tandas.pop()
        tandas[-1] += ultima
    return tandas


class _Trabajo:
    """Lo que comparten los pasos de UNA evaluación: el encargo, el material, el caché y a quién avisar."""

    def __init__(self, enc: Dict[str, Any], material: List[ParteIA], progress=None, cache: Optional[Dict[str, Any]] = None):
        self.enc, self.material, self.progress = enc, material, progress
        self.cache = cache if cache is not None else {}
        self.cache_mat = cato.CacheDelMaterial(material)

    def avisar(self, mensaje: str, clave: str = "review", **mas: Any) -> None:
        cato._emitir(self.progress, type="stage", key=clave, message=mensaje, **mas)

    def pedir(self, clave: str, prompt: str, texto: str, esquema: dict, temperatura: float, con_material: bool = True, on_texto=None) -> dict:
        """Una llamada; si el proceso se reintenta por un fallo posterior, no se vuelve a hacer (ia_cache)."""
        if clave not in self.cache:
            extra = {"material": self.material, "cache": self.cache_mat} if con_material else {}
            self.cache[clave] = cato._llamar(prompt, [parte_texto(texto)], esquema, temperatura, on_texto=on_texto,
                                             on_retry=cato._al_reintentar(self.progress), **extra)
        return copy.deepcopy(self.cache[clave])

    def opcional(self, que: str, hacer: Callable[[], Any]) -> Any:
        """Un paso que mejora la evaluación pero sin el que igual llega."""
        try:
            return hacer()
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cato: no se pudo %s: %s", que, exc)
            return None
        finally:
            comprobar_cancelacion()


# ── 1. Escribir ─────────────────────────────────────────────────────────────

def _texto_tanda(tanda: List[Dict[str, Any]], todas: List[Dict[str, Any]], enc: Dict[str, Any], arreglos: Dict[int, str]) -> str:
    ordenes = {ln["orden"] for ln in tanda}
    otras = [ln["idea"] for ln in todas if ln["orden"] not in ordenes and ln["idea"]]
    lineas = [cato_plan.texto_linea(ln, enc) + (f"\n{arreglos[ln['orden']]}" if ln["orden"] in arreglos else "") for ln in tanda]
    bloques = [cato.texto_encargo(enc), cato.texto_existentes(enc["existentes"]),
               "OTRAS DE ESTA EVALUACIÓN (se escriben aparte: no las repitas)\n" + "\n".join(f"- <<<{_delimitado(x[:200])}>>>" for x in otras) if otras else "",
               "PLAN APROBADO\n" + "\n".join(lineas)]
    return "\n\n".join(b for b in bloques if b)


def _emparejar(tanda: List[Dict[str, Any]], preguntas: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """{orden de la línea: su pregunta}: por número y tipo y, si la IA numeró a su manera, por tipo y en orden."""
    hechas: Dict[int, Dict[str, Any]] = {}
    libres = list(preguntas)
    for ln in tanda:
        q = next((q for q in libres if _entero(q.get("orden")) == ln["orden"] and q.get("tipo") == ln["tipo"]), None)
        if q is not None:
            hechas[ln["orden"]] = q
            libres.remove(q)
    for ln in tanda:
        if ln["orden"] not in hechas:
            q = next((q for q in libres if q.get("tipo") == ln["tipo"]), None)
            if q is not None:
                hechas[ln["orden"]] = q
                libres.remove(q)
    return hechas


def _escribir(t: _Trabajo, clave: str, tanda: List[Dict[str, Any]], todas: List[Dict[str, Any]],
              arreglos: Optional[Dict[int, str]] = None, on_texto=None) -> Dict[int, Dict[str, Any]]:
    datos = t.pedir(clave, PROMPT_CREAR_EVALUACION, _texto_tanda(tanda, todas, t.enc, arreglos or {}), CREAR_SCHEMA, 0.6, on_texto=on_texto)
    cato.sanear_preguntas(datos)
    cato.ajustar_forma(datos, t.enc["detalles"])
    hechas = _emparejar(tanda, datos["preguntas"])
    for ln in tanda:
        q = hechas.get(ln["orden"])
        if q is not None:
            _segun_su_linea(q, ln, tanda)
    return hechas


def _segun_su_linea(q: Dict[str, Any], ln: Dict[str, Any], tanda: List[Dict[str, Any]]) -> None:
    """Lo que decide el plan no lo decide la IA: orden, tema, nivel y dónde empieza cada caso."""
    q.update({"orden": ln["orden"], "tema": ln["tema"], "nivel": ln["nivel"]})
    primera = ln["caso"] and next(x for x in tanda if x["caso"] == ln["caso"]) is ln
    compartido = str(q.get("enunciado_compartido") or "").strip()
    if ln["caso"] and not primera:
        q["enunciado_compartido"], q["sigue_enunciado_compartido"] = "", True
    else:
        q["sigue_enunciado_compartido"] = False
        if compartido and ln.get("en_caso"):                  # su caso ya está escrito: no se repite
            q["enunciado_compartido"] = ""
        elif compartido and not ln["caso"]:                  # un caso que nadie pidió: su texto es de esta pregunta
            if _norm(compartido) not in _norm(q.get("enunciado")):
                q["enunciado"] = f"{compartido}\n{q.get('enunciado') or ''}".strip()
            q["enunciado_compartido"] = ""
    cato.armar_partes(q)


# ── 2. Comparar con el plan ─────────────────────────────────────────────────

def _todo_el_texto(q: Dict[str, Any]) -> str:
    return "\n".join([str(q.get("enunciado_compartido") or ""), str(q.get("enunciado") or "")]
                     + [str(o.get("texto") or "") for o in q.get("opciones") or []]
                     + [str(x) for x in (q.get("items_izquierda") or []) + (q.get("items_derecha") or [])] + cato._elementos(q)
                     + [str(o.get("texto") or "") for h in q.get("huecos") or [] for o in h.get("opciones") or []]
                     + [str(q.get("respuesta_texto") or ""), str(q.get("retroalimentacion") or ""), cato._rubrica(q)])


def _pelado(texto: Any) -> str:
    t = re.sub(r"\\(?:mathrm|text|operatorname|(?:right|left)arrow|rightleftharpoons|cdot|times|left|right)(?![a-z])", " ", str(texto or ""))
    return re.sub(r"[\W_]+", "", _norm(t.replace("\\", " ")))


def _cita(trozo: Any, texto: str) -> bool:
    """¿El trozo que copió está en la pregunta? (sin contar signos; «a … b» son dos trozos)."""
    partes = [_pelado(p) for p in re.split(r"…|\.\.\.", str(trozo or ""))]
    partes = [p for p in partes if p]
    return bool(partes) and all(p in texto for p in partes)


def reglas_sin_cumplir(q: Dict[str, Any], reglas: List[str]) -> List[str]:
    """Las reglas del docente que la IA no pudo demostrar con un trozo de la pregunta."""
    texto = _pelado(_todo_el_texto(q))
    cumple = [x for x in q.get("cumple") or [] if isinstance(x, dict)] if isinstance(q.get("cumple"), list) else []
    # «Si la pregunta lleva ángulos, van en grados» no se demuestra: en una de logaritmos no hay nada que cumplir. Si se
    # incumple lo dice la otra lectura.
    return [r for i, r in enumerate(reglas, 1) if not cato_plan.es_condicional(r)
            and not any((_entero(x.get("debe")) == i or len(reglas) == 1) and _cita(x.get("trozo"), texto) for x in cumple)]


def _celda_con_la_respuesta(q: Dict[str, Any]) -> bool:
    if q.get("tipo") != "numerical":
        return False
    respuesta = cato._numero(str(q.get("respuesta_texto") or ""))
    return respuesta is not None and any(cato._numero(c) == respuesta for f in (q["_recursos"].get("tabla") or [])[1:] for c in f)


def defectos(q: Optional[Dict[str, Any]], ln: Dict[str, Any], enc: Dict[str, Any]) -> List[str]:
    """Lo que no cuadra entre una pregunta y su línea, dicho para que la IA lo corrija. Sin defectos: []."""
    if q is None:
        return ["No llegó: escríbela."]
    recursos = q.get("_recursos") or {}
    malos: List[str] = []
    if not _texto(q.get("enunciado"), 20):
        malos.append("El enunciado está vacío.")
    primera = bool(q.get("enunciado_compartido"))
    if ln["caso"] and not q.get("sigue_enunciado_compartido") and not primera:
        malos.append("Falta la situación del caso en «enunciado_compartido».")
    if ln["recurso"] != "ninguno" and ln["recurso"] not in recursos:
        malos.append(f"Falta {NOMBRE_RECURSO[ln['recurso']]}: va en su campo («{ln['recurso']}»), con los datos que hacen falta para contestar.")
    if cato.tabla_rota(recursos.get("tabla") or []):
        malos.append("La tabla no está bien formada: todas las filas con las mismas celdas, de 2 a 6 columnas y al menos una fila de datos.")
    if cato.codigo_roto(q):
        malos.append("El código no se puede ejecutar: revisa la sangría, los paréntesis y los dos puntos.")
    reglas = cato_plan.reglas_de(enc, ln)
    if not reglas:                                           # lo que el docente dijo que no quería
        for r in ("tabla", "codigo"):
            if r in recursos and ln["recurso"] != r and enc["recursos"][r] == "ninguna":
                malos.append(f"No lleva {NOMBRE_RECURSO[r]}: escribe esos datos en frases.")
    malos += [f"No se ve que cumpla el DEBE «{r}»: cúmplelo y copia en «cumple» el trozo donde se ve." for r in reglas_sin_cumplir(q, reglas)]
    if _celda_con_la_respuesta(q):
        malos.append("Una celda de la tabla ya dice la respuesta: que haya que calcularla con varias.")
    resultado = cato.operacion_no_cuadra(q)
    if resultado is not None:
        malos.append(f"La «operacion» da {resultado} y la respuesta dice otra cosa: resuélvela de nuevo y corrige lo que esté mal.")
    da = cato.codigo_no_cuadra(q)
    if da is not None:
        malos.append(f"Al seguir el código da «{da[:200]}» y la respuesta dice otra cosa: corrige la respuesta (y que esté entre las opciones).")
    correctas = sum(1 for o in q.get("opciones") or [] if o.get("correcta"))
    if ln["tipo"] == "multichoice" and ln["varias"] != (correctas > 1) and correctas:
        malos.append("Tiene que tener VARIAS opciones correctas (nunca todas)." if ln["varias"] else "Tiene que tener UNA sola opción correcta.")
    malos += [a + (": cambia esos conceptos por otros que tengan cada uno su propia descripción." if a == "Hay parejas que dicen lo mismo" else ".")
              for a in cato.avisos_de_forma(q, enc["detalles"]) + cato.avisos_de_estructura(q, varias_correctas=ln["varias"])]
    return malos


def _como_quedo(q: Optional[Dict[str, Any]], fallas: List[str]) -> str:
    """La pregunta tal como está y lo que hay que corregir, para escribirla otra vez."""
    lineas = []
    if q is not None:
        lineas.append("   CÓMO QUEDÓ:")
        cuerpo = [str(q.get("enunciado_compartido") or ""), str(q.get("enunciado") or "")]
        cuerpo += [("[correcta] " if o.get("correcta") else "- ") + str(o.get("texto") or "") for o in q.get("opciones") or []]
        cuerpo += [f"{i}. {x}" for i, x in enumerate(cato._elementos(q), 1)]
        if q.get("respuesta_texto"):
            cuerpo.append("Respuesta: " + str(q["respuesta_texto"]))
        if q.get("solucion"):
            cuerpo.append("Solución: " + str(q["solucion"]))
        lineas.append("   <<<" + _delimitado("\n".join(x for x in cuerpo if x))[:3000] + ">>>")
    lineas.append("   QUÉ FALLA: " + " ".join(_delimitado(f) for f in fallas))
    return "\n".join(lineas)


def _reparar(t: _Trabajo, hechas: Dict[int, Dict[str, Any]], lineas: List[Dict[str, Any]]) -> None:
    """Escribe de nuevo, una sola vez, las que no llegaron o no cumplen su línea; se queda la que tenga menos defectos."""
    malas = {ln["orden"]: defectos(hechas.get(ln["orden"]), ln, t.enc) for ln in lineas}
    malas = {o: d for o, d in malas.items() if d}
    if not malas:
        return
    # Si falla la primera de un caso (trae la situación), se escribe el caso entero; si falla otra, va con su situación.
    casos_malos = set()
    primeras: Dict[int, Dict[str, Any]] = {}
    for ln in lineas:
        if ln["caso"]:
            primeras.setdefault(ln["caso"], ln)
    for k, ln in primeras.items():
        if ln["orden"] in malas:
            casos_malos.add(k)
    repetir = [ln for ln in lineas if ln["orden"] in malas or ln["caso"] in casos_malos]
    arreglos = {}
    for ln in repetir:
        texto = _como_quedo(hechas.get(ln["orden"]), malas.get(ln["orden"]) or ["Es parte del caso que hay que escribir de nuevo."])
        if ln["caso"] and ln["caso"] not in casos_malos:
            caso = str((hechas.get(primeras[ln["caso"]]["orden"]) or {}).get("enunciado_compartido") or "")
            texto = f"   La situación del caso YA está escrita y no cambia: <<<{_delimitado(caso)}>>>\n" + texto
        arreglos[ln["orden"]] = texto
    t.avisar("Corrigiendo las que no quedaron como pediste…", clave="ai")
    tandas = _en_tandas(repetir)
    nuevas: Dict[int, Dict[str, Any]] = {}
    for x in en_paralelo(lambda par: t.opcional("corregir una tanda", lambda: _escribir(t, f"reparar:{par[0]}", par[1], lineas, arreglos)),
                         list(enumerate(tandas))):
        nuevas.update(x or {})
    for k in casos_malos:                                    # el caso entra entero o no entra
        suyas = [ln for ln in repetir if ln["caso"] == k]
        antes = sum(len(malas.get(ln["orden"], [])) + 5 * (ln["orden"] not in hechas) for ln in suyas)
        ahora = sum(len(defectos(nuevas.get(ln["orden"]), ln, t.enc)) + 5 * (ln["orden"] not in nuevas) for ln in suyas)
        if ahora < antes:
            hechas.update({ln["orden"]: nuevas[ln["orden"]] for ln in suyas if ln["orden"] in nuevas})
    for ln in repetir:
        nueva = nuevas.get(ln["orden"])
        if ln["caso"] in casos_malos or nueva is None:
            continue
        if ln["caso"] and nueva.get("enunciado_compartido"):
            nueva["enunciado_compartido"] = ""
        if ln["caso"]:
            nueva["sigue_enunciado_compartido"] = True
        if ln["orden"] not in hechas or len(defectos(nueva, ln, t.enc)) < len(malas[ln["orden"]]):
            hechas[ln["orden"]] = nueva


# ── 3. Retoques ─────────────────────────────────────────────────────────────

def _camuflar(t: _Trabajo, payload: Dict[str, Any], reglas: Dict[int, List[str]]) -> None:
    pistas = cato.elegir_para_camuflar(payload["preguntas"])
    delatoras = [q for q in payload["preguntas"] if q.get("orden") in pistas]
    if not delatoras:
        return
    t.avisar("Revisando que las opciones no delaten la respuesta…")
    texto = cato.texto_para_equilibrar(delatoras, pistas)
    con_reglas = [f"Pregunta {q['orden']}: " + "; ".join(reglas[q["orden"]]) for q in delatoras if reglas.get(q["orden"])]
    if con_reglas:
        texto += "\n\nDEBE (condiciones del docente que se siguen cumpliendo)\n" + "\n".join(con_reglas)
    datos = t.pedir("equilibrar", PROMPT_EQUILIBRAR_OPCIONES, texto, EQUILIBRAR_SCHEMA, 0.4, con_material=False)
    n = cato.aplicar_equilibrio(payload, datos, pistas)
    logger.info("Cato: se camuflaron las opciones en %d de %d pregunta(s).", n, len(delatoras))


def _tildes(t: _Trabajo, payload: Dict[str, Any]) -> None:
    sin_tildes = [q for q in payload["preguntas"] if cato.palabra_sin_tilde(q)] if t.enc["idioma"].lower().startswith("espa") else []
    if sin_tildes:
        t.avisar("Poniendo las tildes que faltaban…")
        datos = t.pedir("tildes", PROMPT_TILDES, cato.texto_para_tildes(sin_tildes), TILDES_SCHEMA, 0.0, con_material=False)
        logger.info("Cato: se pusieron tildes en %d texto(s).", cato.aplicar_tildes(sin_tildes, datos))


# ── 4. Comprobar y rehacer ──────────────────────────────────────────────────

def _contestar(t: _Trabajo, clave: str, preguntas: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
               reglas: Dict[int, List[str]]) -> Dict[int, Dict[str, Any]]:
    """{num: lo que contestó otra lectura sin ver la clave}."""
    grupos = [preguntas[i:i + POR_COMPROBACION] for i in range(0, len(preguntas), POR_COMPROBACION)]

    def contestar(par: Tuple[int, List[Dict[str, Any]]]) -> Dict[int, Dict[str, Any]]:
        i, grupo = par
        texto = "PREGUNTAS PARA CONTESTAR\n\n" + "\n\n".join(
            cato.texto_para_comprobar(q, len((answer_key.get(q["num"]) or {}).get("correct_idx") or []) > 1, reglas.get(q["num"])) for q in grupo)
        datos = t.pedir(f"{clave}:{i}", PROMPT_COMPROBAR_EVALUACION, texto, COMPROBAR_SCHEMA, 0.0)
        validos = {q["num"] for q in grupo}
        salida: Dict[int, Dict[str, Any]] = {}
        for r in datos.get("respuestas") or []:
            n = _entero(r.get("orden")) if isinstance(r, dict) else None
            if n in validos:
                salida.setdefault(n, r)
        return salida

    if len(grupos) > 1:
        t.cache_mat.nombre_para_usar()
    juntas: Dict[int, Dict[str, Any]] = {}
    for x in en_paralelo(contestar, list(enumerate(grupos))):
        juntas.update(x)
    return juntas


def _corregir_cuenta(q: Dict[str, Any], clave: Dict[str, Any], cruda: Dict[str, Any], r: Dict[str, Any]) -> bool:
    """En una numérica, si la operación calculada aquí y la otra lectura dan lo mismo y la clave dice otra cosa, la
    clave se corrige: dos cuentas independientes contra una."""
    if q["type"] != "numerical" or cato.operacion_no_cuadra(cruda) is None:
        return False
    valor, texto = cato.valor_de_la_operacion(cruda), str(r.get("respuesta") or "").strip()
    if valor is None or not any(calculo_seguro.es_ese_resultado(valor, x, calculo_seguro.decimales(texto)) for x in calculo_seguro.lecturas(texto)):
        return False
    vieja = str(cruda.get("respuesta_texto") or "")
    nueva = calculo_seguro.como_texto(valor, max(calculo_seguro.decimales(vieja), calculo_seguro.decimales(texto)))
    clave["answer"] = cruda["respuesta_texto"] = nueva
    # La retroalimentación explicaba la cuenta equivocada.
    if q["data"].get("feedback") and vieja and vieja in calculo_seguro.numeros_en(q["data"]["feedback"]):
        q["data"]["feedback"] = ""
    return True


def lo_que_no_cuadra(q: Dict[str, Any], clave: Dict[str, Any], r: Optional[Dict[str, Any]], reglas: List[str], segura: bool = False) -> List[str]:
    """Lo que la otra lectura encontró en una pregunta, dicho para volver a escribirla. `segura`: la respuesta ya se
    comprobó siguiendo el código; si la otra lectura contesta distinto, la que se equivoca es ella."""
    if r is None:
        return []
    respuesta = str(clave.get("answer") or "")
    malos = []
    motivo = _texto(r.get("motivo"), 300)
    defendibles = cato.otras_defendibles(q, respuesta, r, clave)
    if defendibles:
        malos.append("También se puede defender como correcta: " + "; ".join(f"«{x}»" for x in defendibles[:3]) + "."
                     + (f" {motivo}." if motivo else "") + " Cambia esas opciones o el enunciado para que haya una sola respuesta.")
    elif r.get("ambigua") is True:
        malos.append("Puede tener más de una respuesta o le falta un dato" + (f": {motivo}" if motivo else "") + ".")
    elif str(r.get("respuesta") or "").strip() and respuesta != SIN_RESPUESTA and not segura and not cato.coincide_clave(q, clave, str(r["respuesta"])):
        malos.append(f"Otra lectura contestó «{_texto(r['respuesta'], 300)}»" + (f" ({_texto(r.get('pasos'), 400)})" if r.get("pasos") else "")
                     + ": resuélvela de nuevo con cuidado y deja bien la respuesta o el enunciado.")
    malos += [f"No cumple el DEBE «{reglas[i - 1]}»." for i in _no_cumple(r, reglas)]
    if q["type"] not in ("shortanswer", "essay") and _se_quedo_corta(q["data"].get("nivel"), r.get("nivel")):
        malos.append(f"Se contesta solo {cato._COMO_SE_CONTESTA.get(r['nivel'], 'recordando un dato')} y tiene que ser de {q['data']['nivel']}: "
                     "la respuesta no puede ser una regla copiada del material, sino lo que resulta de aplicarla a unos datos concretos (cifras, "
                     "condiciones, lo que hizo cada quien) que cambiarían la respuesta si fueran otros.")
    return malos


def _se_quedo_corta(pedido: Any, real: Any) -> bool:
    """¿Pedía hacer algo (de aplicar en adelante) y se contesta recordando o explicando?"""
    return cato.nivel_flojo(pedido, real) or (pedido in cato.NIVELES[2:] and real in cato.NIVELES[:2])


def _gravedad(malos: List[str]) -> Tuple[int, int]:
    """(problemas con la respuesta, los demás): primero que la clave sea buena."""
    otros = sum(1 for m in malos if m.startswith(("No cumple", "Se contesta")))
    return len(malos) - otros, otros


# Una condición sobre las opciones incorrectas no la puede juzgar quien no sabe cuáles son.
_DE_LAS_MALAS = re.compile(r"incorrect|distractor|equivocad|errad|erróne", re.I)


def _no_cumple(r: Dict[str, Any], reglas: List[str]) -> List[int]:
    crudos = r.get("no_cumple") if isinstance(r.get("no_cumple"), list) else []
    return sorted({n for n in (_entero(x) for x in crudos) if n is not None and 1 <= n <= len(reglas) and not _DE_LAS_MALAS.search(reglas[n - 1])})


def _una_pregunta(cruda: Dict[str, Any], num: int, posicion: Optional[int]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]]:
    """Una pregunta cruda suelta, como llega al editor: (pregunta, clave, cruda)."""
    cato.envolver_formulas([cruda])
    cruda = cato.preparar_payload({"preguntas": [{**cruda, "sigue_enunciado_compartido": False}]})["preguntas"][0]
    if posicion is not None:
        cato._mezclar(cruda, posicion)               # la correcta, en la letra que tenía la de antes
    preguntas, claves = adapt({"es_examen": True, "preguntas": [cruda]})
    if not preguntas or 1 not in claves or preguntas[0]["type"] != cruda["tipo"]:
        return None
    preguntas[0]["num"] = num
    return preguntas[0], claves[1], cruda


def _rehacer(t: _Trabajo, estado: "_Estado", vistas: Dict[int, Dict[str, Any]]) -> None:
    """Escribe otra vez las que la comprobación señaló y se queda con las que pasan la comprobación."""
    fallas: Dict[int, List[str]] = {}
    for q in estado.preguntas:
        ln = estado.linea[q["num"]]
        if q["type"] == "essay":
            continue
        if ln["caso"] and ln["recurso"] != "ninguno" and estado.cruda[q["num"]].get("enunciado_compartido"):
            continue                                         # su tabla o su código es de todo el caso
        malos = lo_que_no_cuadra(q, estado.claves[q["num"]], vistas.get(q["num"]), estado.reglas[q["num"]], estado.segura(q["num"]))
        if malos:
            fallas[q["num"]] = malos
    elegidas = sorted(fallas, key=lambda n: ("contestó" not in fallas[n][0], n))[:MAX_REHACER]
    if not elegidas:
        return
    t.avisar("Escribiendo mejor las que no me convencieron…")
    todas = [estado.linea[q["num"]] for q in estado.preguntas]
    contexto = {q["num"]: q["data"].get("contexto") or "" for q in estado.preguntas}
    # Una pregunta de un caso se escribe sola, con su situación delante: el caso no cambia para las demás.
    suya = {n: {**estado.linea[n], "caso": 0, "en_caso": True} if contexto[n] else estado.linea[n] for n in elegidas}
    lineas = [suya[n] for n in sorted(elegidas)]
    arreglos = {suya[n]["orden"]: (f"   Es de un caso YA escrito, que el estudiante lee antes: <<<{_delimitado(contexto[n])}>>>. No lo repitas ni "
                                   "escribas «enunciado_compartido»; la pregunta usa sus datos.\n" if contexto[n] else "")
                + _como_quedo({**estado.cruda[n], "enunciado_compartido": ""}, fallas[n]) for n in elegidas}
    nuevas: Dict[int, Dict[str, Any]] = {}
    for x in en_paralelo(lambda par: t.opcional("rehacer una tanda", lambda: _escribir(t, f"rehacer:{par[0]}", par[1], todas, arreglos)),
                         list(enumerate(_en_tandas(lineas)))):
        nuevas.update(x or {})
    comprobar_cancelacion()
    candidatas: Dict[int, Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]] = {}
    for n in elegidas:
        ln = suya[n]
        cruda = nuevas.get(ln["orden"])
        if cruda is None or len(defectos(cruda, ln, t.enc)) > len(defectos(estado.cruda[n], ln, t.enc)):
            continue
        _cuentas_claras(cruda, t.enc)
        idx = estado.claves[n].get("correct_idx") or []
        lista = _una_pregunta(cruda, n, idx[0] if ln["tipo"] == "multichoice" and len(idx) == 1 and not ln["varias"] else None)
        if lista is not None:
            if contexto[n]:
                lista[0]["data"]["contexto"] = contexto[n]
            estado.marcar(t.enc, lista[0], lista[2])
            candidatas[n] = lista
    if not candidatas:
        return
    t.avisar("Comprobando las que escribí de nuevo…")
    otra = _contestar(t, "comprobar_2", [c[0] for c in candidatas.values()], {n: c[1] for n, c in candidatas.items()}, estado.reglas)
    hechas = 0
    for n, (q, clave, cruda) in candidatas.items():
        r = otra.get(n)
        if r is None:
            continue
        ahora = lo_que_no_cuadra(q, clave, r, estado.reglas[n], cato.resultado_del_codigo(cruda) is not None)
        if _gravedad(ahora) >= _gravedad(fallas[n]):
            _lo_que_vio_de_mas(estado, vistas, n, q, r)
            continue
        estado.poner(n, q, clave, cruda)
        vistas[n] = r
        hechas += 1
    logger.info("Cato: se rehicieron %d de %d pregunta(s) señaladas.", hechas, len(elegidas))


def _lo_que_vio_de_mas(estado: "_Estado", vistas: Dict[int, Dict[str, Any]], n: int, nueva: Dict[str, Any], r: Dict[str, Any]) -> None:
    """La pregunta reescrita se descarta, pero si tenía las MISMAS opciones y al leerla eligió otra, eso también dice algo
    de la que se queda. Medido con Gemini real: «¿Qué verbo cambia la g por j?», con «Coger» y «Elegir» entre las opciones."""
    vieja = next(q for q in estado.preguntas if q["num"] == n)
    if vieja["type"] != "multichoice" or n not in vistas:
        return
    opciones, otras = vieja["data"].get("options") or {}, nueva["data"].get("options") or {}
    if {cato.huella_opcion(x) for x in opciones.values()} != {cato.huella_opcion(x) for x in otras.values()}:
        return
    eligio = cato.letras_de(r.get("respuesta"), opciones) - {"ABCDEFGHIJ"[i] for i in estado.claves[n].get("correct_idx") or [] if i < 10}
    ya = vistas[n].get("otras_defendibles")
    vistas[n]["otras_defendibles"] = (ya if isinstance(ya, list) else []) + [opciones[k] for k in sorted(eligio)]


class _Estado:
    """Las preguntas ya con la forma del editor, junto a su línea del plan y a lo que escribió la IA."""

    def __init__(self, preguntas, claves, crudas, lineas, enc, fuentes):
        self.preguntas: List[Dict[str, Any]] = preguntas
        self.claves: Dict[int, Dict[str, Any]] = claves
        self.linea = {q["num"]: ln for q, ln in zip(preguntas, lineas)}
        self.cruda = {q["num"]: c for q, c in zip(preguntas, crudas)}
        self.reglas = {n: cato_plan.reglas_de(enc, ln) for n, ln in self.linea.items()}
        self.fuentes = fuentes
        for q in preguntas:
            self.marcar(enc, q, self.cruda[q["num"]])

    def marcar(self, enc: Dict[str, Any], q: Dict[str, Any], cruda: Dict[str, Any]) -> None:
        """Los motivos de «Revisar» que se ven sin la IA, y lo que se pidió (lo usa «Dame otra»)."""
        ln, data = self.linea[q["num"]], q["data"]
        data.pop("_comparte_imagen", None)
        cato.marcar_pregunta(q, cruda, enc, self.fuentes, 1 if ln["varias"] else 0)
        recursos, avisos = cruda.get("_recursos") or {}, data["avisos_ia"]
        if ln["recurso"] != "ninguno" and ln["recurso"] not in recursos:
            avisos.append(cato.AVISO_SIN_RECURSO.format(recurso=NOMBRE_RECURSO[ln["recurso"]]))
        if cato.codigo_roto(cruda):
            avisos.append(cato.AVISO_CODIGO)
        da = cato.codigo_no_cuadra(cruda)
        if da is not None:
            avisos.append(cato.AVISO_CODIGO_DA.format(resultado=cato._recorte(da, 60)))
        reglas = cato_plan.reglas_de(enc, ln)
        avisos += [cato.AVISO_REGLA.format(regla=cato._recorte(r, 120)) for r in reglas_sin_cumplir(cruda, reglas)]
        pedido = {"recurso": ln["recurso"], "reglas": reglas}
        if ln["recurso"] != "ninguno" or reglas:
            data["pedido_ia"] = pedido

    def segura(self, n: int) -> bool:
        """La respuesta sale de seguir el código de la pregunta y coincide con la clave."""
        return cato.resultado_del_codigo(self.cruda[n]) is not None and cato.codigo_no_cuadra(self.cruda[n]) is None

    def poner(self, n: int, q: Dict[str, Any], clave: Dict[str, Any], cruda: Dict[str, Any]) -> None:
        i = next(i for i, x in enumerate(self.preguntas) if x["num"] == n)
        self.preguntas[i], self.claves[n], self.cruda[n] = q, clave, cruda


def _quitar_dudas_resueltas(q: Dict[str, Any], cruda: Dict[str, Any], reglas: List[str], incumplidas: List[int]) -> None:
    """Dos dudas que la otra lectura despeja: la operación (a veces solo es un paso: «(7+1)/2» para hallar la posición
    de la mediana) si contestó lo mismo que la clave, y una regla sin su cita si, al leerla, le pareció que se cumple."""
    avisos = q["data"]["avisos_ia"]
    fuera = [cato.AVISO_REGLA.format(regla=cato._recorte(r, 120)) for i, r in enumerate(reglas, 1)
             if i not in incumplidas and not _DE_LAS_MALAS.search(r)]
    resultado = cato.operacion_no_cuadra(cruda)
    if resultado is not None and cato.AVISO_OTRA_RESPUESTA not in avisos:
        fuera.append(cato.AVISO_OPERACION.format(resultado=resultado))
    q["data"]["avisos_ia"] = [a for a in avisos if a not in fuera]


def _comprobar(t: _Trabajo, estado: _Estado) -> None:
    preguntas = [q for q in estado.preguntas if q["type"] in COMPROBABLES]
    if not preguntas:
        return
    t.avisar("Comprobando las respuestas…")
    vistas = _contestar(t, "comprobar", preguntas, estado.claves, estado.reglas)
    for q in preguntas:
        r = vistas.get(q["num"])
        if r and _corregir_cuenta(q, estado.claves[q["num"]], estado.cruda[q["num"]], r):
            estado.marcar(t.enc, q, estado.cruda[q["num"]])
    t.opcional("rehacer las señaladas", lambda: _rehacer(t, estado, vistas))
    # Los avisos, sobre lo que quedó.
    cato.comprobar_respuestas(estado.preguntas, estado.claves, {"respuestas": [
        {**r, "orden": n, **({"respuesta": "", "ambigua": False} if estado.segura(n) else {})} for n, r in vistas.items()]})
    for q in estado.preguntas:
        reglas, r = estado.reglas[q["num"]], vistas.get(q["num"])
        if r and estado.fuentes is not None and q["type"] != "essay":
            aviso = cato.aviso_de_fuente(t.enc)            # con lo que dijo quien la contestó con el material delante
            q["data"]["avisos_ia"] = ([] if cato.sale_del_material(q, estado.cruda[q["num"]], estado.fuentes, r) else [aviso]) \
                + [a for a in q["data"]["avisos_ia"] if a != aviso]
        if r:
            _quitar_dudas_resueltas(q, estado.cruda[q["num"]], reglas, _no_cumple(r, reglas))
        for i in _no_cumple(r, reglas) if r else []:
            aviso = cato.AVISO_REGLA.format(regla=cato._recorte(reglas[i - 1], 120))
            if aviso not in q["data"]["avisos_ia"]:
                q["data"]["avisos_ia"].append(aviso)


# ── Todo junto ──────────────────────────────────────────────────────────────

def _escribir_todas(t: _Trabajo, lineas: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    tandas = _en_tandas(lineas)
    t.avisar("Estoy escribiendo las preguntas…", clave="ai", expected=len(lineas))
    if len(tandas) > 1:
        t.cache_mat.nombre_para_usar()                       # una sola vez, antes de abrir varios hilos
    cuentas, cerrojo = [0] * len(tandas), threading.Lock()

    def contador(i: int):
        def anotar(n: int) -> None:
            with cerrojo:
                cuentas[i] = min(n, len(tandas[i]))
                total = sum(cuentas)
            cato._emitir(t.progress, type="progress", done=total, expected=len(lineas))
        return contador_de_progreso(r'"orden"\s*:', None if t.progress is None else anotar)

    errores: List[Exception] = []

    def una(par: Tuple[int, List[Dict[str, Any]]]) -> Dict[int, Dict[str, Any]]:
        try:
            return _escribir(t, f"crear:{par[0]}", par[1], lineas, on_texto=contador(par[0]))
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — las demás tandas siguen; esta se pide otra vez al reparar
            logger.warning("Cato: falló una tanda de preguntas: %s", exc)
            errores.append(exc)
            return {}

    hechas: Dict[int, Dict[str, Any]] = {}
    for x in en_paralelo(una, list(enumerate(tandas))):
        hechas.update(x)
    if not hechas and errores:
        raise errores[0]
    return hechas


def _con_formato(preguntas: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]]) -> None:
    try:                                                     # tablas, código, listas y negritas, como formato del editor
        formato_documento.aplicar_a_la_ia(preguntas, claves)
    except Exception as exc:  # noqa: BLE001 — sin él llega el texto igual
        logger.warning("Cato: no se pudo poner el formato: %s", exc)


def _cuentas_claras(q: Dict[str, Any], enc: Dict[str, Any]) -> None:
    """Lo que el código sabe con certeza: qué da el fragmento y a cuántos decimales se redondea."""
    if cato.responder_con_el_codigo(q):
        logger.info("Cato: se corrigió una respuesta con lo que da su código.")
    cato.decir_redondeo(q, enc["idioma"])


def _que_falta(preguntas: List[Dict[str, Any]], lineas: List[Dict[str, Any]]) -> Optional[str]:
    faltan = []
    for tipo in TIPOS:
        n = sum(1 for ln in lineas if ln["tipo"] == tipo) - sum(1 for q in preguntas if q["type"] == tipo)
        if n > 0:
            faltan.append(f"{n} de {NOMBRE_TIPO[tipo]}")
    if not faltan:
        return None
    return f"Pediste {len(lineas)} preguntas y se crearon {len(preguntas)}: faltan {', '.join(faltan)}."


def crear_evaluacion(cuerpo: Dict[str, Any], progress=None, ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`cuerpo` = {"encargo", "lineas": las de la propuesta aprobada, "titulo", "advertencia"}. Devuelve lo mismo que
    una conversión (/api/parse), más `catedra_ia` con los avisos generales."""
    cuerpo = cuerpo or {}
    enc = cato.normalizar_encargo(cuerpo.get("encargo"))
    lineas = cato_plan.lineas_validas(cuerpo.get("lineas"))
    mats = cato._materiales_de(enc)
    cato._comprobar_clave()
    enc["total"] = total = len(lineas)
    t = _Trabajo(enc, cato.partes_material(mats, cato._figuras_a_usar(enc, mats)), progress, ia_cache)
    try:
        hechas = _escribir_todas(t, lineas)
        comprobar_cancelacion()
        t.opcional("corregir las que no cumplen", lambda: _reparar(t, hechas, lineas))
        utiles = [ln for ln in lineas if ln["orden"] in hechas and _texto(hechas[ln["orden"]].get("enunciado"), 20)]
        if not utiles:
            raise HTTPException(status_code=502, detail="Cato no devolvió ninguna pregunta. Inténtalo de nuevo.")
        # Una pregunta «sigue» un caso solo si justo antes está el caso.
        caso = 0
        for ln in utiles:
            q = hechas[ln["orden"]]
            caso = ln["caso"] if q.get("enunciado_compartido") else (caso if ln["caso"] == caso else 0)
            q["sigue_enunciado_compartido"] = bool(ln["caso"] and caso == ln["caso"] and not q.get("enunciado_compartido"))
        for ln in utiles:
            _cuentas_claras(hechas[ln["orden"]], enc)
        payload = cato.preparar_payload({"preguntas": [hechas[ln["orden"]] for ln in utiles]})
        reglas = {i: cato_plan.reglas_de(enc, ln) for i, ln in enumerate(utiles, 1)}
        t.opcional("igualar las opciones", lambda: _camuflar(t, payload, reglas))
        t.opcional("poner las tildes", lambda: _tildes(t, payload))
        t.opcional("escribir las fórmulas en LaTeX", lambda: cato.envolver_formulas(payload["preguntas"]))
        questions, answer_key = adapt(payload)
        fuentes = cato.Fuentes(mats) if any(m.texto.strip() for m in mats) else None
        estado = _Estado(questions, answer_key, payload["preguntas"], utiles, enc, fuentes)
        avisos = _avisos_generales(enc, mats, lineas, cuerpo)
        sin_comprobar = object()
        if t.opcional("comprobar las respuestas", lambda: _comprobar(t, estado) or sin_comprobar) is not sin_comprobar:
            avisos.append(cato.AVISO_SIN_COMPROBACION)
        validas, omitidas = partition_questions(estado.preguntas, estado.claves)
        _con_formato(validas, estado.claves)
        nums = {q["num"] for q in validas}
        return {
            "filename": _texto(cuerpo.get("titulo"), 70) or enc["evaluacion"],
            "questions": validas,
            "answer_key": {n: v for n, v in estado.claves.items() if n in nums},
            "was_reformatted": True,
            "skipped_questions": omitidas,
            "completeness_notice": _que_falta(validas, lineas),
            "color_marks_notice": None,
            "escaneado": False,
            "catedra_ia": {"avisos": avisos, "pedidas": total, "creadas": len(validas),
                           "para_revisar": sum(1 for q in validas if q["data"].get("avisos_ia"))},
        }
    finally:
        t.cache_mat.cerrar()


def _avisos_generales(enc: Dict[str, Any], mats: List["cato.Material"], lineas: List[Dict[str, Any]], cuerpo: Dict[str, Any]) -> List[str]:
    avisos = [cato.AVISO_SIN_MATERIAL] if enc["origen"] == "tema" else []
    corto = cato.material_corto(mats, len(lineas), creado=True, con_imagenes=bool(enc.get("con_imagenes")))
    if corto:
        avisos.append(corto)
    advertencia = _texto(cuerpo.get("advertencia"), 300)     # lo que Cato dijo al leer el material sigue a la vista
    if advertencia:
        avisos.append(advertencia)
    por_tipo = {t: sum(1 for ln in lineas if ln["tipo"] == t) + (enc.get("previas") or {}).get(t, 0) for t in TIPOS}
    largo = cato.no_cabe(cato.minutos_estimados({t: n for t, n in por_tipo.items() if n}, enc["detalles"]), enc.get("duracion"))
    if largo:
        avisos.append(largo)
    if any(m.escaneado for m in mats):
        avisos.append(cato.AVISO_ESCANEADO)
    if enc.get("con_imagenes"):
        avisos.append(cato.AVISO_IMAGENES.format(n=enc["con_imagenes"], imagenes="imagen" if enc["con_imagenes"] == 1 else "imágenes"))
    return avisos


# ── «Dame otra»: una pregunta nueva en lugar de una del editor ───────────────

def crear_una(linea: Dict[str, Any], enc: Dict[str, Any], mats: List["cato.Material"], arreglo: str = "", contexto: str = "",
              imagenes: Sequence[ParteIA] = ()) -> Dict[str, Any]:
    """{pregunta: {type, data}, respuesta}: una sola, escrita, corregida si hace falta y comprobada. `contexto` es el
    enunciado compartido que ya lee el estudiante; `imagenes`, las de la pregunta que reemplaza."""
    suyas = [parte_texto("IMÁGENES DE LA PREGUNTA"), *imagenes] if imagenes else []
    t = _Trabajo(enc, cato.partes_material(mats, cato._figuras_a_usar(enc, mats)) + suyas)
    linea = {**linea, "orden": 1}
    try:
        return _crear_una(t, linea, mats, arreglo, contexto)
    finally:
        t.cache_mat.cerrar()


def _crear_una(t: _Trabajo, linea: Dict[str, Any], mats: List["cato.Material"], arreglo: str, contexto: str) -> Dict[str, Any]:
    enc = t.enc
    hechas = _escribir(t, "crear", [linea], [linea], {1: arreglo} if arreglo else None)
    t.opcional("corregirla", lambda: _reparar(t, hechas, [linea]))
    if 1 not in hechas:
        raise HTTPException(status_code=502, detail="Cato no devolvió la pregunta. Inténtalo de nuevo.")
    _cuentas_claras(hechas[1], enc)
    payload = {"preguntas": [hechas[1]]}
    t.opcional("igualar las opciones", lambda: _camuflar(t, payload, {1: cato_plan.reglas_de(enc, linea)}))
    t.opcional("poner las tildes", lambda: _tildes(t, payload))
    lista = _una_pregunta(hechas[1], 1, None)
    if lista is None:
        raise HTTPException(status_code=502, detail="Cato no pudo escribir la pregunta. Inténtalo de nuevo.")
    q, clave, cruda = lista
    if contexto:
        q["data"]["contexto"] = contexto
    estado = _Estado([q], {1: clave}, [cruda], [linea], enc, cato.Fuentes(mats) if any(m.texto.strip() for m in mats) else None)
    if t.opcional("comprobarla", lambda: _comprobar(t, estado) or True) is None:
        estado.preguntas[0]["data"]["avisos_ia"].append(cato.AVISO_SIN_COMPROBACION)
    _con_formato(estado.preguntas, estado.claves)
    q = estado.preguntas[0]
    return {"pregunta": {"type": q["type"], "data": q["data"]}, "respuesta": estado.claves[1]}
