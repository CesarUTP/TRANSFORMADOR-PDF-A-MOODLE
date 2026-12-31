"""
cato_crear.py — de la propuesta aprobada a las preguntas del editor (3.30).

  1. Escribe por tandas cortas, varias a la vez, con TODO lo que pide cada línea a su lado.
  2. El código compara cada pregunta con su línea (tipo, recurso, reglas, forma, cuenta) y repite SOLO las que fallan.
  3. Quita las pistas que delatan la correcta, pone las tildes que falten y las fórmulas en LaTeX.
  4. Otras lecturas las contestan sin ver la clave (aquí y en cato_comprobar.py) y otra lee la evaluación entera. Las que no
     cuadran, tienen dos respuestas defendibles o quedaron más fáciles de lo pedido se escriben otra vez, y la nueva se queda
     SOLO si pasa la misma comprobación; si la respuesta sigue sin confirmarse, se cambia por otra pregunta.
  5. Una respuesta que ni así se confirma llega SIN MARCAR, con su motivo: la decide el docente (3.36).
Lo demás que siga sin cuadrar llega con su frase en «Revisar». Si una llamada falla, la evaluación llega sin ese paso.
"""

import copy
import logging
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException

import asistente_ia as cato
import calculo_seguro
import cato_comprobar
import cato_plan
import formato_documento
from asistente_ia import COMPROBABLES, NOMBRE_RECURSO, NOMBRE_TIPO, TIPOS, _delimitado, _entero, _norm, _texto
from en_paralelo import en_paralelo
from ia_cancelacion import ConversionCancelada, comprobar_cancelacion
from ia_prompts import (COMPROBAR_SCHEMA, CONJUNTO_SCHEMA, CREAR_SCHEMA, EQUILIBRAR_SCHEMA, PROMPT_COMPROBAR_EVALUACION, PROMPT_CONJUNTO,
                        PROMPT_CREAR_EVALUACION, PROMPT_EQUILIBRAR_OPCIONES, PROMPT_TILDES, RAZONAMIENTO_COMPROBAR, TILDES_SCHEMA)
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

    def pedir(self, clave: str, prompt: str, texto: str, esquema: dict, temperatura: float, con_material: bool = True, on_texto=None,
              razonamiento: Optional[str] = None) -> dict:
        """Una llamada; si el proceso se reintenta por un fallo posterior, no se vuelve a hacer (ia_cache)."""
        if clave not in self.cache:
            extra = {"material": self.material, "cache": self.cache_mat} if con_material else {}
            if razonamiento:
                extra["razonamiento"] = razonamiento
            self.cache[clave] = cato._llamar(prompt, [parte_texto(texto)], esquema, temperatura, on_texto=on_texto,
                                             on_retry=cato._al_reintentar(self.progress), **extra)
        return copy.deepcopy(self.cache[clave])

    def pedir_comprobacion(self, clave: str, prompt: str, texto: str, esquema: dict, con_material: bool) -> dict:
        return self.pedir(clave, prompt, texto, esquema, 0.0, con_material, razonamiento=RAZONAMIENTO_COMPROBAR)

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


_ELIGE_UN_DATO = re.compile(r"\b(?:m[aá]xim|m[ií]nim|mayor|menor|m[aá]s|menos|mejor|peor|moda|mediana|primer|[uú]ltim|cu[aá]nt[ao]s)", re.I)


def _celda_con_la_respuesta(q: Dict[str, Any]) -> bool:
    """«¿Cuál es el saldo tras el segundo pago?», con ese saldo ya escrito en la tabla: se contesta leyendo."""
    tipo, dicha = q.get("tipo"), str(q.get("respuesta_texto") or "")
    if tipo == "multichoice":
        correctas = [str(o.get("texto") or "") for o in q.get("opciones") or [] if o.get("correcta")]
        solo = re.fullmatch(r"\W{0,3}(-?\d[\d.,]{0,15})(?: ?[^\W\d]{1,12}| ?[%€$])?\.?", correctas[0].strip()) if len(correctas) == 1 else None   # «475 euros»
        dicha = solo.group(1).rstrip(".,") if solo else ""
    elif tipo != "numerical":
        return False
    respuesta = cato._numero(dicha)
    if tipo == "multichoice" and (respuesta is None or abs(respuesta) < 20 or _ELIGE_UN_DATO.search(str(q.get("enunciado") or ""))):
        return False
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
    falta = cato.codigo_cortado(q)
    if falta:
        malos.append(f"El código está cortado: {falta}. Escríbelo entero, con todas sus líneas.")
    if cato.pide_dos_cosas(q):
        malos.append("Hace dos preguntas y solo se puede contestar una: deja una sola.")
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


_NO_ES_DE_LA_RESPUESTA = ("No cumple", "Se contesta", "Su enunciado dice", "Pregunta lo mismo")


def _gravedad(malos: List[str]) -> Tuple[int, int]:
    """(problemas con la respuesta, los demás): primero que la clave sea buena."""
    otros = sum(1 for m in malos if m.startswith(_NO_ES_DE_LA_RESPUESTA))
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


def _mirar(t: _Trabajo, ronda: str, preguntas: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]], reglas: Dict[int, List[str]],
           entera: Optional[List[Dict[str, Any]]] = None) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, Dict[str, Any]], List[Dict[str, Any]]]:
    """Las tres lecturas a la vez: la que contesta con las opciones delante, las que comprueban la clave (cato_comprobar) y,
    con `entera`, la que lee la evaluación completa. (lo que contestó, si la clave es cierta, defectos del conjunto)."""
    if len(preguntas) > cato_comprobar.POR_LOTE:
        t.cache_mat.nombre_para_usar()
    pasos = [lambda: _contestar(t, "comprobar" + ronda, preguntas, claves, reglas),
             lambda: cato_comprobar.comprobar(t.pedir_comprobacion, ronda, preguntas, claves),
             lambda: _leer_entera(t, entera, claves) if entera else []]
    errores: List[Exception] = []

    def hacer(paso: Callable[[], Any]) -> Any:
        try:
            return paso()
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — una lectura que falla no tira las otras
            logger.warning("Cato: falló una de las lecturas de comprobación: %s", exc)
            errores.append(exc)
            return None
    contesto, juicio, defectos_juntas = en_paralelo(hacer, pasos)
    if not contesto and not juicio and errores:
        raise errores[0]
    return contesto or {}, juicio or {}, defectos_juntas or []


def _problemas(estado: "_Estado", q: Dict[str, Any], clave: Dict[str, Any], cruda: Dict[str, Any], r: Optional[Dict[str, Any]],
               juicio: Optional[Dict[str, Any]]) -> List[str]:
    """Todo lo que hay que arreglar en una pregunta, según las lecturas; primero lo de la respuesta."""
    n = q["num"]
    por_su_codigo = cato.resultado_del_codigo(cruda) is not None and cato.codigo_no_cuadra(cruda) is None
    confirmada = bool(juicio) and juicio["estado"] == "confirmada"
    malos = []
    if juicio and not confirmada and not por_su_codigo:
        malos.append(f"La respuesta marcada {'es falsa' if juicio['estado'] == 'mal' else 'no es segura'}: {juicio['motivo'] or 'no se pudo demostrar'}. "
                     "Resuélvela otra vez desde los datos y deja una pregunta cuya respuesta se pueda demostrar.")
    malos += lo_que_no_cuadra(q, clave, r, estado.reglas[n], por_su_codigo or _mas_segura_que_la_lectura(q, juicio))
    return malos + [d["falla"] for d in estado.conjunto.get(n, []) if d["sigue"](q)]


def _mas_segura_que_la_lectura(q: Dict[str, Any], juicio: Optional[Dict[str, Any]]) -> bool:
    """¿La clave está confirmada de un modo que vale más que lo que contestó la lectura con opciones? Porque se ejecutó, o porque
    es un término y el corrector ya vio que dicen lo mismo («Merge Sort» y «ordenamiento por mezcla» se quedaba sin marcar)."""
    return bool(juicio) and juicio["estado"] == "confirmada" and (juicio["hecho"] or q["type"] == "shortanswer")


def _sin_confirmar(estado: "_Estado", n: int, vistas: Dict[int, Dict[str, Any]], juicios: Dict[int, Dict[str, Any]]) -> Optional[str]:
    """Por qué no se puede dar por buena la clave de la pregunta `n`; None si está confirmada; "" si no se pudo comprobar."""
    if estado.segura(n):
        return None
    j, q = juicios.get(n), next(q for q in estado.preguntas if q["num"] == n)
    if j is None:
        return ""
    if j["estado"] != "confirmada":
        return j["motivo"] or "no pude demostrar que sea la correcta"
    if _mas_segura_que_la_lectura(q, j):
        return None
    # Las dos lecturas nuevas la dan por buena, pero la que contestó con las opciones delante eligió otra.
    r = vistas.get(n)
    contesto = str((r or {}).get("respuesta") or "").strip()
    if contesto and not cato.coincide_clave(q, estado.claves[n], contesto) and not cato.otras_defendibles(
            q, str(estado.claves[n].get("answer") or ""), r, estado.claves[n]):
        return f"otra lectura contestó «{cato._recorte(contesto, 80)}»"
    return None


OTRA_PREGUNTA = ("Dos veces seguidas no se pudo demostrar su respuesta. NO la arregles: escribe OTRA pregunta del mismo tema, tipo y nivel, "
                 "con otra situación y otros datos, más directa, cuya respuesta se demuestre en pocos pasos y no dependa de ningún criterio que no digas.")


def _rehacer(t: _Trabajo, estado: "_Estado", vistas: Dict[int, Dict[str, Any]], juicios: Dict[int, Dict[str, Any]], ronda: int) -> bool:
    """Escribe otra vez las que las lecturas señalaron y se queda con las que las pasan. En la segunda ronda solo van las que
    siguen sin una respuesta confirmada, y se cambian por otra pregunta. ¿Cambió algo?"""
    fallas: Dict[int, List[str]] = {}
    for q in estado.preguntas:
        n = q["num"]
        if q["type"] == "essay" and n not in estado.conjunto:
            continue
        malos = _problemas(estado, q, estado.claves[n], estado.cruda[n], vistas.get(n), juicios.get(n))
        if malos and (ronda == 1 or _sin_confirmar(estado, n, vistas, juicios)):
            fallas[n] = malos
    elegidas = sorted(fallas, key=lambda n: (-min(_gravedad(fallas[n])[0], 1), n))[:MAX_REHACER]
    if not elegidas:
        return False
    t.avisar("Escribiendo mejor las que no me convencieron…" if ronda == 1 else "Cambiando las que no pude confirmar…")
    todas = [estado.linea[q["num"]] for q in estado.preguntas]
    contexto = {q["num"]: q["data"].get("contexto") or "" for q in estado.preguntas}
    # Una pregunta de un caso se escribe sola, con su situación (y su tabla o su código) delante: el caso no cambia para las demás.
    suya = {}
    for n in elegidas:
        ln = estado.linea[n]
        if contexto[n]:
            del_caso = bool(estado.cruda[n].get("enunciado_compartido"))
            ln = {**ln, "caso": 0, "en_caso": True, "recurso": "ninguno" if del_caso else ln["recurso"]}
        if ronda == 2:
            ln = {**ln, "idea": "", "datos": "", "razonamiento": "", "giro": "", "error_comun": ""}
        suya[n] = ln
    lineas = [suya[n] for n in sorted(elegidas)]
    arreglos = {suya[n]["orden"]: (f"   Es de un caso YA escrito, que el estudiante lee antes: <<<{_delimitado(contexto[n])}>>>. No lo repitas ni "
                                   "escribas «enunciado_compartido»; la pregunta usa sus datos.\n" if contexto[n] else "")
                + _como_quedo({**estado.cruda[n], "enunciado_compartido": ""}, ([OTRA_PREGUNTA] if ronda == 2 else []) + fallas[n]) for n in elegidas}
    nuevas: Dict[int, Dict[str, Any]] = {}
    marca = "" if ronda == 1 else f"{ronda}_"
    for x in en_paralelo(lambda par: t.opcional("rehacer una tanda", lambda: _escribir(t, f"rehacer:{marca}{par[0]}", par[1], todas, arreglos)),
                         list(enumerate(_en_tandas(lineas)))):
        nuevas.update(x or {})
    comprobar_cancelacion()
    candidatas: Dict[int, Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]] = {}
    for n in elegidas:
        ln, vieja = suya[n], estado.cruda[n]
        cruda = nuevas.get(ln["orden"])
        if cruda is None or len(defectos(cruda, ln, t.enc)) > len(defectos({**vieja, "enunciado_compartido": ""} if contexto[n] else vieja, ln, t.enc)):
            continue
        _cuentas_claras(cruda, t.enc)
        idx = estado.claves[n].get("correct_idx") or []
        lista = _una_pregunta(cruda, n, idx[0] if ln["tipo"] == "multichoice" and len(idx) == 1 and not ln["varias"] else None)
        if lista is not None:
            if contexto[n]:
                lista[0]["data"]["contexto"] = contexto[n]
                if vieja.get("enunciado_compartido"):        # sigue siendo la que trae la situación del caso, con su tabla o su código
                    lista[2]["enunciado_compartido"] = vieja["enunciado_compartido"]
                    lista[2]["_recursos"] = {**(vieja.get("_recursos") or {}), **(lista[2].get("_recursos") or {})}
            estado.marcar(t.enc, lista[0], lista[2])
            candidatas[n] = lista
    if not candidatas:
        return False
    t.avisar("Comprobando las que escribí de nuevo…")
    con_clave = [x[0] for x in candidatas.values() if x[0]["type"] in COMPROBABLES]
    otra, otro_juicio, _ = _mirar(t, f"_{ronda + 1}", con_clave, {n: x[1] for n, x in candidatas.items()}, estado.reglas) if con_clave else ({}, {}, [])
    hechas = 0
    for n, (q, clave, cruda) in candidatas.items():
        r, j = otra.get(n), otro_juicio.get(n)
        if q["type"] in COMPROBABLES and (r is None or j is None):
            continue                                         # sin comprobar no reemplaza a nadie
        ahora = _problemas(estado, q, clave, cruda, r, j)
        if _gravedad(ahora) >= _gravedad(fallas[n]):
            if r is not None:
                _lo_que_vio_de_mas(estado, vistas, n, q, r)
            continue
        estado.poner(n, q, clave, cruda)
        if r is not None:
            vistas[n], juicios[n] = r, j
        if ronda == 2:
            estado.cambiadas.add(n)
        hechas += 1
    logger.info("Cato: se rehicieron %d de %d pregunta(s) señaladas (ronda %d).", hechas, len(elegidas), ronda)
    return True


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
        self.conjunto: Dict[int, List[Dict[str, Any]]] = {}      # lo que se ve al leer la evaluación entera (_del_conjunto)
        self.cambiadas: set = set()                              # las que se cambiaron por otra pregunta
        self.sin_marcar: Dict[int, str] = {}                     # {num: por qué no se marca su respuesta}
        self.confirmadas = 0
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
        falta = cato.codigo_cortado(cruda)
        if falta:
            avisos.append(cato.AVISO_CODIGO_CORTADO.format(falta=falta))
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


def _comprobar(t: _Trabajo, estado: _Estado, entera: bool = False) -> None:
    preguntas = [q for q in estado.preguntas if q["type"] in COMPROBABLES]
    if not preguntas:
        return
    t.avisar("Comprobando las respuestas…")
    vistas, juicios, defectos_juntas = _mirar(t, "", preguntas, estado.claves, estado.reglas, estado.preguntas if entera and len(estado.preguntas) > 1 else None)
    for q in preguntas:
        r = vistas.get(q["num"])
        if r and _corregir_cuenta(q, estado.claves[q["num"]], estado.cruda[q["num"]], r):
            estado.marcar(t.enc, q, estado.cruda[q["num"]])
            juicios[q["num"]] = {"estado": "confirmada", "motivo": "", "hecho": True}     # la operación hecha aquí y la otra lectura dan lo mismo
    _del_conjunto(estado, defectos_juntas)
    for ronda in (1, 2):
        if not t.opcional("rehacer las señaladas", lambda r=ronda: _rehacer(t, estado, vistas, juicios, r)):
            break
    # Los avisos, sobre lo que quedó.
    por_num = {q["num"]: q for q in estado.preguntas}
    fijas = {n for n in vistas if estado.segura(n) or _mas_segura_que_la_lectura(por_num[n], juicios.get(n))}
    cato.comprobar_respuestas(estado.preguntas, estado.claves, {"respuestas": [
        {**r, "orden": n, **({"respuesta": "", "ambigua": False} if n in fijas else {})} for n, r in vistas.items()]})
    for q in estado.preguntas:
        n = q["num"]
        reglas, r = estado.reglas[n], vistas.get(n)
        if r and estado.fuentes is not None and q["type"] != "essay":
            aviso = cato.aviso_de_fuente(t.enc)            # con lo que dijo quien la contestó con el material delante
            q["data"]["avisos_ia"] = ([] if cato.sale_del_material(q, estado.cruda[n], estado.fuentes, r) else [aviso]) \
                + [a for a in q["data"]["avisos_ia"] if a != aviso]
        if r:
            _quitar_dudas_resueltas(q, estado.cruda[n], reglas, _no_cumple(r, reglas))
        for i in _no_cumple(r, reglas) if r else []:
            aviso = cato.AVISO_REGLA.format(regla=cato._recorte(reglas[i - 1], 120))
            if aviso not in q["data"]["avisos_ia"]:
                q["data"]["avisos_ia"].append(aviso)
        q["data"]["avisos_ia"] += [d["aviso"] for d in estado.conjunto.get(n, []) if d["sigue"](q) and d["aviso"]]
        if q["type"] not in COMPROBABLES:
            continue
        motivo = _sin_confirmar(estado, n, vistas, juicios)
        if motivo is None:
            estado.confirmadas += 1
        elif motivo:
            estado.sin_marcar[n] = motivo
        else:
            q["data"]["avisos_ia"].append(cato.AVISO_NO_COMPROBADA)


# ── La evaluación entera ────────────────────────────────────────────────────

def _leer_entera(t: _Trabajo, preguntas: List[Dict[str, Any]], claves: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    texto = "EVALUACIÓN\n\n" + "\n\n".join(
        cato.texto_para_comprobar(q) + (f"\nCLAVE: {cato_comprobar.clave_escrita(q, claves[q['num']])}" if q["type"] in COMPROBABLES else "") for q in preguntas)
    datos = t.pedir("conjunto", PROMPT_CONJUNTO, texto, CONJUNTO_SCHEMA, 0.0, con_material=False, razonamiento=RAZONAMIENTO_COMPROBAR)
    return [x for x in datos.get("defectos") or [] if isinstance(x, dict)]


def _su_enunciado(q: Dict[str, Any]) -> str:
    return str(q["data"].get("text" if q["type"] == "cloze" else "stem") or "")


def _dice_la_respuesta(q: Dict[str, Any], respuesta: str) -> bool:
    """¿El enunciado trae casi todas las palabras de esa respuesta, juntas en una misma frase?"""
    buscadas = cato_plan._contenido(respuesta)
    if not buscadas or not any(len(w) > 3 for w in buscadas):
        return False
    return any(len(buscadas & cato_plan._contenido(f)) >= 0.8 * len(buscadas) for f in re.split(r"[\n.;:?¿]", _su_enunciado(q)[:6000]))


def _del_conjunto(estado: "_Estado", crudos: List[Dict[str, Any]]) -> None:
    """Lo que se ve leyendo la evaluación entera, SOLO si el código lo comprueba (medido: la IA llama «pista» a tratar el
    mismo tema): una pregunta que dice la respuesta de otra y dos que piden lo mismo."""
    por_num = {q["num"]: q for q in estado.preguntas}
    for x in crudos[:20]:
        lee, contesta = por_num.get(_entero(x.get("lee"))), por_num.get(_entero(x.get("contesta")))
        if lee is None or contesta is None or lee is contesta:
            continue
        if x.get("tipo") == "repetida":
            otra = _su_enunciado(lee)
            if not cato_plan.se_parecen(otra, _su_enunciado(contesta)):
                continue
            estado.conjunto.setdefault(contesta["num"], []).append({
                "falla": f"Pregunta lo mismo que otra de la evaluación: «{cato._recorte(otra, 200)}». Pregunta otra cosa del mismo tema.",
                "aviso": cato.AVISO_REPETIDA, "sigue": lambda q, otra=otra: cato_plan.se_parecen(otra, _su_enunciado(q))})
        elif contesta["type"] in ("multichoice", "shortanswer", "numerical"):
            respuesta = cato_comprobar.clave_escrita(contesta, estado.claves[contesta["num"]])
            if not _dice_la_respuesta(lee, respuesta) or respuesta and _norm(respuesta) in _norm(contesta["data"].get("contexto")):
                continue
            estado.conjunto.setdefault(lee["num"], []).append({
                "falla": f"Su enunciado dice la respuesta de otra pregunta («{cato._recorte(respuesta, 120)}»). Escríbelo sin decirla.",
                "aviso": cato.AVISO_PISTA.format(respuesta=cato._recorte(respuesta, 60)), "sigue": lambda q, a=respuesta: _dice_la_respuesta(q, a)})


# ── Sin marcar ──────────────────────────────────────────────────────────────

def quitar_la_clave(q: Dict[str, Any], clave: Dict[str, Any], motivo: str) -> Dict[str, Any]:
    """La clave vacía de una pregunta cuya respuesta no se confirmó: el editor la muestra «Incompleta» hasta que el docente
    la decida. Delante de los avisos queda qué había elegido Cato y por qué no lo marcó."""
    tipo, data = q["type"], q["data"]
    puesta = " y ".join(cato_comprobar.clave_escrita(q, clave).split(" | "))
    motivo = motivo[:1].lower() + motivo[1:].rstrip(". ") if not re.match(r"[A-ZÁÉÍÓÚ]{2}", motivo) else motivo.rstrip(". ")
    frase = (cato.AVISO_SIN_MARCAR.format(respuesta=cato._recorte(puesta, 90), motivo=motivo) if tipo in ("multichoice", "truefalse", "shortanswer", "numerical") and puesta
             else cato.AVISO_SIN_MARCAR_VARIAS.format(motivo=motivo))
    data["avisos_ia"] = [frase] + [a for a in data.get("avisos_ia") or [] if a not in (cato.AVISO_OTRA_RESPUESTA, cato.AVISO_AMBIGUA)]
    if data.get("feedback"):                                 # explicaba la respuesta que se quitó
        data["feedback"] = ""
        (data.get("rico") or {}).pop("feedback", None)
    if tipo == "cloze":
        return {"type": tipo, "answer": "", "huecos": [{**h, "correct_idx": []} for h in clave.get("huecos") or []]}
    return {"type": tipo, "answer": "", **({"pairs": {}} if tipo == "matching" else {})}


def _resumen_de_la_comprobacion(estado: "_Estado", nums: set) -> Optional[Dict[str, Any]]:
    con_clave = [q["num"] for q in estado.preguntas if q["type"] in COMPROBABLES and q["num"] in nums]
    if not con_clave or not estado.confirmadas and not estado.sin_marcar:
        return None
    return {"total": len(con_clave), "confirmadas": min(estado.confirmadas, len(con_clave)), "sin_marcar": sum(1 for n in estado.sin_marcar if n in nums),
            "cambiadas": sum(1 for n in estado.cambiadas if n in nums)}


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
        if t.opcional("comprobar las respuestas", lambda: _comprobar(t, estado, entera=True) or sin_comprobar) is not sin_comprobar:
            avisos.append(cato.AVISO_SIN_COMPROBACION)
        validas, omitidas = partition_questions(estado.preguntas, estado.claves)
        _con_formato(validas, estado.claves)
        nums = {q["num"] for q in validas}
        comprobadas = _resumen_de_la_comprobacion(estado, nums)
        for q in validas:                                    # después de partition_questions: sin clave, la daría por incompleta
            if q["num"] in estado.sin_marcar:
                estado.claves[q["num"]] = quitar_la_clave(q, estado.claves[q["num"]], estado.sin_marcar[q["num"]])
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
                           "para_revisar": sum(1 for q in validas if q["data"].get("avisos_ia")),
                           **({"comprobadas": comprobadas} if comprobadas else {})},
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
    if 1 in estado.sin_marcar:
        estado.claves[1] = quitar_la_clave(q, estado.claves[1], estado.sin_marcar[1])
    return {"pregunta": {"type": q["type"], "data": q["data"]}, "respuesta": estado.claves[1]}
