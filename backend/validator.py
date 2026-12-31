"""
validator.py — Validación de integridad de preguntas contra el spec Moodle XML.

Implementa dos modos de operación:
  - Modo Estricto:  lanza excepción bloqueante si falta un campo obligatorio.
  - Modo Tolerante: permite generar XML parcial y produce warnings_report.txt.

Reglas validadas (basadas en "Formato Moodle XML.txt"):
  - Toda pregunta REQUIERE <name> y <questiontext>  (tags comunes)
  - multichoice: al menos 2 <answer>, uno con fraction="100"
  - truefalse:   exactamente 2 <answer> (true + false), uno con fraction="100"
  - matching:    al menos 2 <subquestion>, cada uno con <text> y <answer><text>
  - cloze:       <questiontext> contiene sintaxis {N:TYPE:...} con opciones válidas
"""

import re
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from config import (
    REQUIRED_FIELDS,
    MIN_MULTICHOICE_OPTIONS,
    MIN_MATCHING_PAIRS,
    MIN_CLOZE_OPTIONS,
    TRANSCRIPTION_FAILED_MARKER,
    VALID_QUESTION_TYPES,
)
from imagenes import errores_imagenes
import ordenar
from answer_matching import clave_de_columna, sin_separador_de_miles
from modelo import (
    Clave, Pregunta, PreguntaCloze, PreguntaMatching, PreguntaMultichoice, PreguntaNumerical,
    PreguntaOrdering, PreguntaTruefalse, SIN_RESPUESTA,
)

logger = logging.getLogger(__name__)

# Cómo se llama cada tipo en lo que lee el docente.
_NOMBRE_TIPO = {"multichoice": "selección múltiple", "truefalse": "verdadero o falso", "matching": "emparejamiento",
                "cloze": "completar", "essay": "desarrollo", "shortanswer": "respuesta corta", "numerical": "numérica",
                "ordering": "ordenar"}


# ── Resultado de validación ─────────────────────────────────────────────────

@dataclass
class ValidationResult:
    """Contenedor de errores y warnings producidos por la validación."""
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    @property
    def total_issues(self) -> int:
        return len(self.errors) + len(self.warnings)


# ── Validador principal ─────────────────────────────────────────────────────

def _textos_validos(data: Dict[str, Any]) -> bool:
    """Opciones y columnas: diccionarios de letra → texto (o no están)."""
    for campo in ("options", "col_a", "col_b", "items"):
        valor = data.get(campo)
        if isinstance(valor, dict) and not all(isinstance(t, str) for t in valor.values()):
            return False
    return True


def validate_questions(
    questions: List[Dict[str, Any]],
    answer_key: Dict[int, Dict[str, Any]],
    strict: bool = True,
) -> ValidationResult:
    """
    Valida la integridad de las preguntas parseadas antes de generar XML.

    Args:
        questions:  Lista de dicts {"num": int, "type": str, "data": dict}.
        answer_key: Dict {num: {"type": str, "answer": str}}.
        strict:     True = errores bloqueantes; False = warnings permisivos.

    Returns:
        ValidationResult con errores y/o warnings.
    """
    result = ValidationResult()
    target = result.errors if strict else result.warnings

    # 0. Forma de cada pregunta. Los datos llegan del navegador (el editor)
    # y se guardan en el historial, que luego se vuelve a dibujar como HTML:
    # un "type" o "num" arbitrario podía colar código en la página. Sin
    # forma válida no se sigue validando (ni se guarda nada).
    for pos, q in enumerate(questions, start=1):
        num = q.get("num") if isinstance(q, dict) else None
        if not isinstance(num, int) or isinstance(num, bool):
            result.errors.append(f"Error: la pregunta en la posición {pos} no tiene un número válido.")
        elif "error" in q:
            continue  # ya viene marcada por el parser; se informa más abajo
        elif not isinstance(q.get("type"), str) or q["type"] not in VALID_QUESTION_TYPES:
            result.errors.append(f"Error: la Pregunta {num} tiene un tipo desconocido.")
        elif not isinstance(q.get("data"), dict):
            result.errors.append(f"Error: la Pregunta {num} no tiene datos válidos.")
        elif not _textos_validos(q["data"]):
            result.errors.append(f"Error: la Pregunta {num} tiene una opción o una pareja que no es texto. Escríbela de nuevo.")
        else:
            # Imágenes y retroalimentación vuelven del navegador y van al XML.
            result.errors.extend(errores_imagenes(num, q["data"].get("images")))
            fb = q["data"].get("feedback")
            if fb is not None and (not isinstance(fb, str) or len(fb) > 5000):
                result.errors.append(f"Error: la retroalimentación de la Pregunta {num} no es válida.")
    if result.errors:
        return result

    # A partir de aquí la forma ya es válida: cada pregunta pasa al modelo
    # tipado (modelo.py) junto con su entrada de la clave.
    preguntas = [Pregunta.desde_dict(q) for q in questions]
    claves = _claves(answer_key)

    # 1. Cruzar la clave de respuestas con las preguntas procesadas para encontrar faltantes o fallidas
    parsed_nums = {p.num for p in preguntas if not p.tiene_error}
    for num in sorted(answer_key.keys()):
        if num not in parsed_nums:
            # Buscar si el parser dejó un error registrado para este número
            q_err = next((q.get("error") for q in questions if q["num"] == num), None)
            if q_err:
                target.append(f"Error: {q_err}")
            else:
                target.append(f"Error: Pregunta {num} está en la clave de respuestas pero no se encontró su enunciado en el documento.")

    # 2. Validar detalladamente cada pregunta que se parseó sin error crítico previo
    for p in preguntas:
        if p.tiene_error:
            continue
        target.extend(_collect_question_errors(p, claves.get(p.num)))

    logger.info(
        "Validación completada: %d errores, %d warnings.",
        len(result.errors), len(result.warnings),
    )
    return result


def _claves(answer_key: Dict[Any, Any]) -> Dict[Any, Clave]:
    """answer_key (dicts) → {num: Clave}; una entrada que no es dict no cuenta."""
    return {n: Clave.desde_dict(e) for n, e in (answer_key or {}).items() if isinstance(e, dict)}


def _collect_question_errors(p: Pregunta, key_info: Optional[Clave]) -> List[str]:
    """
    Corre todas las validaciones de UNA sola pregunta (clave presente,
    respuesta especificada, campos obligatorios, reglas por tipo) y
    devuelve la lista de errores encontrados (vacía si la pregunta está
    bien). Reutilizada tanto por validate_questions (todo-o-nada, para
    /api/generate_xml) como por partition_questions (pregunta por
    pregunta, para /api/parse — ver Modo Tolerante más abajo).
    """
    errors: List[str] = []
    num, qtype = p.num, p.tipo
    p.respuesta = key_info

    # Marca explícita de REGLA 11: la IA vio una imagen que necesitaba para
    # esta pregunta pero no pudo leerla con confianza (borrosa, cortada,
    # ilegible) — se revisa ANTES que cualquier otra cosa porque, a
    # diferencia de "no tiene respuesta especificada" (que suena a que el
    # documento original no marcó nada), este es un motivo distinto y más
    # accionable: hay que ir a revisar esa imagen a mano.
    stem_or_text = p.enunciado
    if TRANSCRIPTION_FAILED_MARKER in stem_or_text:
        errors.append(
            f"Error: la Pregunta {num} ({qtype}) contiene una imagen que la IA no "
            f"pudo transcribir con confianza (borrosa, cortada o ilegible). Revisa "
            f"el documento original y complétala manualmente si quieres incluirla."
        )
        return errors

    if not key_info:   # sin entrada, o vacía ({}): igual que no tener clave
        errors.append(f"Error: falta la respuesta en la clave para el ítem Pregunta {num}.")
        return errors

    # essay (ensayo) se califica manualmente en Moodle — nunca tiene una
    # "respuesta correcta" que validar, así que se salta por completo el
    # chequeo universal de abajo, sin importar qué texto (o ninguno) haya
    # quedado en la clave para esta pregunta.
    if qtype != "essay":
        if p.sin_respuesta:
            errors.append(f"Error: la Pregunta {num} ({_NOMBRE_TIPO.get(qtype, qtype)}) no tiene una respuesta correcta especificada en la evaluación.")
            return errors

    required = REQUIRED_FIELDS.get(qtype, [])
    for field_name in required:
        if not getattr(p, field_name, None):
            errors.append(f"Error: falta '{field_name}' en el ítem Pregunta {num} ({qtype}).")

    if isinstance(p, PreguntaMultichoice):
        _validate_multichoice(p, errors)
    elif isinstance(p, PreguntaTruefalse):
        _validate_truefalse(p, errors)
    elif isinstance(p, PreguntaMatching):
        _validate_matching(p, errors)
    elif isinstance(p, PreguntaCloze):
        _validate_cloze(p, errors)
    elif isinstance(p, PreguntaNumerical):
        _validate_numerical(p, errors)
    elif isinstance(p, PreguntaOrdering):
        _validate_ordering(p, errors)

    return errors


# ── Modo Tolerante ───────────────────────────────────────────────────────────

# Patrones de errores que son ÚNICAMENTE sobre la respuesta correcta (falta,
# no coincide, no es válida) — no sobre el enunciado, las opciones o las
# columnas, que ya se parsearon bien si la pregunta llegó hasta aquí sin
# "error" de estructura. Cuando TODOS los errores de una pregunta calzan con
# alguno de estos patrones, el frontend puede ofrecer "añadirla con lo que
# ya se extrajo" en vez de obligar al usuario a reconstruirla desde cero —
# solo falta que marque/escriba la respuesta correcta.
_ANSWER_ONLY_PATTERNS = [
    r"no tiene una respuesta correcta especificada",
    r"falta la respuesta en la clave",
    r"no coincide con ninguna de las opciones disponibles",
    r"es ambigua: coincide con varias opciones",
    r"respuesta '.*' inválida.*Verdadero.*Falso",
    r"no es un número válido",
    r"no se encontró una clave de respuestas 'número-letra' válida",
    r"se encontraron solo \d+ par\(es\) en la clave",
    r"el número de pares en la clave .* no coincide con los elementos en la Columna A",
    r"referencia el elemento '.*' de la Columna A, que no existe",
    r"referencia la letra '.*' de la Columna B, que no existe",
    r"no se encontró la respuesta correcta del espacio",
    r"el espacio \[.*\] en la Pregunta \d+ \(completar\) no tiene una respuesta correcta especificada",
    r"la clave no dice el orden de todos los elementos",
    r"repite el elemento",                          # se arregla en el editor, cambiando uno de los dos
]


# El documento NO trae la respuesta (no que traiga una que no calza): la pregunta entra igual al editor, sin
# respuesta, para que el docente la marque (ver pipeline._sin_respuesta_al_editor).
_SIN_RESPUESTA_PATTERNS = [
    r"no tiene una respuesta correcta especificada",
    r"falta la respuesta en la clave",
    r"no se encontró una clave de respuestas 'número-letra' válida",
    r"no se encontró la respuesta correcta del espacio",
]


def solo_falta_la_respuesta(errors: List[str]) -> bool:
    return bool(errors) and all(any(re.search(p, e) for p in _SIN_RESPUESTA_PATTERNS) for e in errors)


def _is_answer_only_issue(errors: List[str]) -> bool:
    return bool(errors) and all(
        any(re.search(p, e) for p in _ANSWER_ONLY_PATTERNS) for e in errors
    )


def partition_questions(
    questions: List[Dict[str, Any]],
    answer_key: Dict[int, Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Separa las preguntas parseadas en (válidas, omitidas) en vez de
    bloquear la conversión completa por una sola pregunta problemática —
    ej. una pregunta de respuesta abierta que el prefiltro de IA no pudo
    encajar en ninguno de los 4 tipos soportados, o una que perdió su
    respuesta correcta en el proceso. El usuario revisa lo válido en el
    editor de siempre, y ve un resumen de lo que se omitió y por qué.

    Returns:
        (preguntas_validas, preguntas_omitidas) — cada omitida es
        {"num": int, "type": str, "reasons": List[str]}.
    """
    valid: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    claves = _claves(answer_key)

    for q in questions:
        num = q["num"]
        p = Pregunta.desde_dict(q)
        if "error" in q:
            skipped.append({
                "num": num, "type": q.get("type", "?"),
                "reasons": [q["error"]], "preview": _extract_preview(p),
            })
            continue

        errors = _collect_question_errors(p, claves.get(num))
        if errors:
            entry = {
                "num": num, "type": q["type"],
                "reasons": errors, "preview": _extract_preview(p),
            }
            # Si el enunciado/opciones/columnas ya se parsearon bien y lo
            # único que falla es la respuesta, se manda esa data completa
            # para que el usuario pueda "rescatar" la pregunta en el editor
            # con un clic, en vez de reconstruirla desde cero a mano.
            if _is_answer_only_issue(errors):
                entry["recoverable_data"] = q["data"]
            skipped.append(entry)
        else:
            valid.append(q)

    logger.info(
        "Modo tolerante: %d pregunta(s) válida(s), %d omitida(s).",
        len(valid), len(skipped),
    )
    return valid, skipped


def _extract_preview(p: Pregunta, max_len: int = 160) -> str:
    """
    Fragmento del enunciado real de una pregunta omitida, para mostrarlo
    en el resumen — identificar una pregunta SOLO por su número no
    alcanza: la IA renumera todo de forma secuencial y limpia (ver REGLA 7
    del SYSTEM_PROMPT), así que ese número no necesariamente coincide con
    el que tenía la pregunta en el documento original y puede confundir
    más de lo que ayuda.
    """
    text = p.enunciado or p.raw_text or ""
    text = text.replace(TRANSCRIPTION_FAILED_MARKER, "").strip()
    text = " ".join(text.split())  # colapsa saltos de línea/espacios repetidos
    if len(text) > max_len:
        text = text[:max_len].rstrip() + "…"
    return text


# ── Validadores por tipo ────────────────────────────────────────────────────

def _validate_multichoice(p: PreguntaMultichoice, target: List[str]) -> None:
    """
    Valida pregunta multichoice contra el spec Moodle XML:
    - Necesita al menos 2 opciones (spec: "one <answer> tag for each choice")
    - Al menos una opción debe quedar marcada como correcta
    - Cada respuesta de la clave debe coincidir con alguna opción — la clave
      puede listar MÁS DE UNA respuesta correcta separadas por " | "
      ("selecciona todas las que correspondan"); cada una se valida por
      separado para no rechazar en falso una pregunta de varias respuestas.
    """
    num = p.num
    options = p.options or {}

    # Regla: al menos MIN_MULTICHOICE_OPTIONS opciones
    if len(options) < MIN_MULTICHOICE_OPTIONS:
        target.append(
            f"Error: falta opciones válidas en el ítem Pregunta {num} "
            f"(selección múltiple). Se encontraron {len(options)}, "
            f"se requieren al menos {MIN_MULTICHOICE_OPTIONS}."
        )

    # Regla: ninguna opción puede quedar con texto vacío (ej. "A. \nB. algo"
    # — una letra sin contenido después, típico de un corte al copiar el
    # documento) — el conteo de arriba no lo detecta porque la letra sí
    # cuenta como opción, solo que sin texto.
    for letter, opt_text in options.items():
        if not opt_text.strip():
            target.append(
                f"Error: la opción '{letter}' de la Pregunta {num} "
                f"(selección múltiple) no tiene texto."
            )

    # Regla: cada respuesta correcta listada debe identificar UNA opción. La
    # decisión la toma resolver_correctas (answer_matching.resolver_opcion),
    # la MISMA que usa xml_builder.py para marcar la correcta: antes el
    # validador aceptaba cualquier coincidencia difusa y el constructor, si no
    # era única, marcaba la «A» en silencio (clave «Python» con «Python 2» /
    # «Python 3» marcaba otra).
    if p.respuesta_texto and options:
        _letras, fallos = p.resolver_correctas()
        for respuesta, motivo in fallos:
            if motivo == "ambigua":
                target.append(
                    f"Error: la respuesta correcta '{respuesta[:60]}' es ambigua: coincide con varias "
                    f"opciones de la Pregunta {num}. Escribe la opción completa. "
                    f"Opciones: {list(options.values())}."
                )
            else:
                target.append(
                    f"Error: la respuesta correcta '{respuesta[:60]}' no coincide "
                    f"con ninguna de las opciones disponibles en la Pregunta {num}. "
                    f"Opciones: {list(options.values())}."
                )


def _validate_truefalse(p: PreguntaTruefalse, target: List[str]) -> None:
    """
    Valida pregunta truefalse contra el spec Moodle XML:
    - Debe tener enunciado (stem)
    - La respuesta debe ser exactamente "Verdadero" o "Falso"
    - El XML generará exactamente 2 <answer>: true (fraction=100/0) y false (fraction=0/100)
    """
    if p.es_verdadero() is None:
        target.append(
            f"Error: respuesta '{p.respuesta_texto}' inválida para el ítem "
            f"Pregunta {p.num} (verdadero o falso). Se esperaba 'Verdadero' o 'Falso'."
        )


def _validate_matching(p: PreguntaMatching, target: List[str]) -> None:
    """
    Valida pregunta matching contra el spec Moodle XML:
    - Necesita al menos MIN_MATCHING_PAIRS pares (spec: <subquestion> tags)
    - La clave debe contener pares "número-letra" (ej. "1-a; 2-b; 3-c")
    - Cada número y cada letra referenciados deben existir realmente en
      la Columna A / Columna B respectivamente (evita claves corruptas
      que "cuadran en cantidad" pero no corresponden a las columnas reales)
    - Cada <subquestion> necesita <text> (item) y <answer><text> (respuesta)
    """
    num, correct_answer = p.num, p.respuesta_texto
    col_a = p.col_a or {}
    col_b = p.col_b or {}
    pairs = p.parejas

    if not pairs:
        target.append(
            f"Error: no se encontró una clave de respuestas 'número-letra' "
            f"válida para el ítem Pregunta {num} (emparejamiento). Formato esperado: "
            f"'1-a; 2-b; 3-c'. Recibido: '{correct_answer[:80]}'."
        )
    elif len(pairs) < MIN_MATCHING_PAIRS:
        target.append(
            f"Error: la clave de la Pregunta {num} (emparejamiento) tiene {len(pairs)} de los "
            f"{MIN_MATCHING_PAIRS} pares que Moodle pide."
        )

    if not col_a or not col_b:
        target.append(
            f"Error: no se pudieron extraer 'Columna A' y 'Columna B' en la "
            f"Pregunta {num} (emparejamiento)."
        )
        return

    if len(col_a) < MIN_MATCHING_PAIRS:
        target.append(
            f"Error: la Columna A de la Pregunta {num} necesita al menos {MIN_MATCHING_PAIRS} elementos "
            f"(tiene {len(col_a)})."
        )
    if len(col_b) < MIN_MATCHING_PAIRS:
        target.append(
            f"Error: la Columna B de la Pregunta {num} necesita al menos {MIN_MATCHING_PAIRS} elementos "
            f"(tiene {len(col_b)})."
        )

    # Regla: ningún elemento de las columnas puede quedar con texto vacío
    # (ej. "3.\n4. algo" — un número/letra sin contenido después) — el
    # conteo de arriba no lo detecta porque el número/letra sí cuenta como
    # elemento, solo que sin texto.
    for a_num, item_text in col_a.items():
        if not item_text.strip():
            target.append(
                f"Error: el elemento '{a_num}' de la Columna A en la "
                f"Pregunta {num} (emparejamiento) no tiene texto."
            )
    for letter, item_text in col_b.items():
        if not item_text.strip():
            target.append(
                f"Error: el elemento '{letter}' de la Columna B en la "
                f"Pregunta {num} (emparejamiento) no tiene texto."
            )

    if pairs:
        # Verificar si el número de pares coincide con la Columna A
        if len(pairs) != len(col_a):
            target.append(
                f"Error: el número de pares en la clave ({len(pairs)}) "
                f"no coincide con los elementos en la Columna A ({len(col_a)}) para la Pregunta {num}."
            )
        # Validación semántica: cada número/letra de la clave debe existir de verdad
        for a_num, letter in pairs.items():
            if a_num not in col_a:
                target.append(
                    f"Error: la clave de respuestas de la Pregunta {num} (emparejamiento) "
                    f"referencia el elemento '{a_num}' de la Columna A, que no existe."
                )
            if clave_de_columna(col_b, letter) is None:
                target.append(
                    f"Error: la clave de respuestas de la Pregunta {num} (emparejamiento) "
                    f"referencia la letra '{letter}' de la Columna B, que no existe."
                )


def _validate_cloze(p: PreguntaCloze, target: List[str]) -> None:
    """
    Valida pregunta cloze contra el spec Moodle XML:
    - El questiontext debe contener al menos un espacio [A: opción1 / opción2]
    - Un espacio con una sola opción, la correcta, lo ESCRIBE el estudiante (SHORTANSWER); para elegir, al menos MIN_CLOZE_OPTIONS
    - No deben existir etiquetas vacías {1:MULTICHOICE:}
    - Cada espacio debe tener una respuesta correcta identificada en la clave
      "A. respuesta; B. respuesta" — no solo dentro de los corchetes.
    """
    num = p.num
    text = p.text or ""

    # Los espacios [X: ...] (formato pre-conversión a Moodle) y lo que dice la
    # clave de cada uno. Balanceados: un "[0]" dentro de una opción (código,
    # ej. "arr[0]") no cierra el espacio a mitad de camino (ver
    # find_cloze_brackets). La clave de un Cloze documenta CADA espacio por
    # separado ("A. respuesta; B. respuesta"), a diferencia de los demás tipos
    # donde la respuesta es un único valor; el formato legado de un solo
    # espacio sin prefijo de letra lo resuelve clave_de_huecos.
    huecos = p.huecos()

    # Caso: ya tiene etiquetas Moodle nativas vacías (error de Gemini)
    if not huecos and "{1:MULTICHOICE:" in text:
        target.append(
            f"Error: se detectó una etiqueta Moodle vacía o inválida "
            f"({{1:MULTICHOICE:}}) en el ítem Pregunta {num} (completar). "
            f"Asegúrate de que la pregunta incluya sus opciones."
        )
        return

    # Caso: no tiene ningún espacio
    if not huecos:
        target.append(
            f"Error: no se detectaron espacios con opciones '[A: ...]' en "
            f"el ítem Pregunta {num} (completar). Formato esperado: "
            f"'[A: correcta / incorrecta]'."
        )
        return

    # Validar cada espacio individualmente
    for hueco in huecos:
        slot_letter, options = hueco.letra, hueco.opciones

        reales = [o for o in options if o.strip().upper() != SIN_RESPUESTA]
        if len(reales) < MIN_CLOZE_OPTIONS and not (reales and hueco.respuestas and not hueco.resolver()[1]):
            if not reales:
                target.append(f"Error: no se encontró la respuesta correcta del espacio [{slot_letter}] en la Pregunta {num} (completar).")
                continue
            target.append(
                f"Error: el espacio [{slot_letter}] tiene una sola opción en el ítem Pregunta {num} (completar) y no está marcada "
                f"como la respuesta: no tiene una respuesta correcta especificada."
            )
            continue

        if any(SIN_RESPUESTA in opt.upper() for opt in options):
            target.append(
                f"Error: el espacio [{slot_letter}] en la Pregunta {num} (completar) no tiene una respuesta correcta especificada."
            )
            continue

        slot_answers = hueco.respuestas
        if not slot_answers:
            target.append(
                f"Error: no se encontró la respuesta correcta del espacio [{slot_letter}] "
                f"en la clave de respuestas de la Pregunta {num} (completar). Formato "
                f"esperado en RESPUESTAS: '{slot_letter}. respuesta_correcta'."
            )
        elif any(ans.strip().upper() == SIN_RESPUESTA for ans in slot_answers):
            target.append(
                f"Error: el espacio [{slot_letter}] en la Pregunta {num} (completar) no tiene una respuesta correcta especificada."
            )
        else:
            # Cada respuesta de la clave debe identificar UNA opción del
            # hueco (misma función que usa xml_builder.py para marcarla): sin
            # esto, una clave que no está entre las opciones se resolvía en
            # silencio marcando la primera («Caracas» con Lima/Quito/Bogotá
            # salía «=Lima»).
            _indices, fallos = hueco.resolver()
            for ans, motivo in fallos:
                if motivo == "ambigua":
                    target.append(
                        f"Error: la respuesta correcta '{ans[:60]}' del espacio [{slot_letter}] es ambigua: "
                        f"coincide con varias opciones en la Pregunta {num} (completar). Opciones: {options}."
                    )
                else:
                    target.append(
                        f"Error: la respuesta correcta '{ans[:60]}' del espacio [{slot_letter}] no coincide "
                        f"con ninguna de las opciones disponibles en la Pregunta {num} (completar). Opciones: {options}."
                    )


def _validate_numerical(p: PreguntaNumerical, target: List[str]) -> None:
    """
    Valida pregunta numerical contra el spec Moodle XML:
    - La respuesta debe poder interpretarse como un número (Moodle exige un
      valor numérico real en el <answer>, no texto libre ni un número
      escrito con palabras).
    """
    if p.valor_numerico() is None:
        sugerido = sin_separador_de_miles(p.respuesta_texto)
        pista = (f" Parece llevar separador de miles: escríbelo sin él (por ejemplo {sugerido})." if sugerido else "")
        target.append(
            f"Error: la respuesta '{p.respuesta_texto[:60]}' de la Pregunta {p.num} "
            f"(numérica) no es un número válido.{pista}"
        )


def _validate_ordering(p: PreguntaOrdering, target: List[str]) -> None:
    """
    Valida una pregunta de ordenar: al menos dos elementos, todos con texto y distintos entre sí (dos iguales son
    intercambiables para el estudiante, pero Moodle solo da por bueno uno de los dos sitios), y una clave con cada elemento
    una sola vez. Un orden incompleto nunca se rellena.
    """
    items = p.items or {}
    if len(items) < ordenar.MIN_ELEMENTOS:
        target.append(f"Error: la Pregunta {p.num} (ordenar) necesita al menos {ordenar.MIN_ELEMENTOS} elementos (tiene {len(items)}).")
    if len(items) > ordenar.MAX_ELEMENTOS:
        target.append(f"Error: la Pregunta {p.num} (ordenar) tiene {len(items)} elementos (el máximo es {ordenar.MAX_ELEMENTOS}).")
    for letra, texto in items.items():
        if not texto.strip():
            target.append(f"Error: el elemento '{letra}' de la Pregunta {p.num} (ordenar) no tiene texto.")
    for texto in ordenar.repetidos(items):
        target.append(f"Error: la Pregunta {p.num} (ordenar) repite el elemento «{texto[:60]}». Cambia uno: no se sabría cuál va primero.")
    if items and p.en_orden() is None:
        target.append(f"Error: la clave no dice el orden de todos los elementos de la Pregunta {p.num} (ordenar). "
                      f"Recibido: '{p.respuesta_texto[:60]}'.")


# ── Generador de reporte de warnings ────────────────────────────────────────

def generate_warnings_report(result: ValidationResult) -> str:
    """
    Genera el contenido del archivo warnings_report.txt para modo tolerante.

    Formato:
      === REPORTE DE ADVERTENCIAS (MODO TOLERANTE) ===

      ⚠ Error: falta 'stem' en el ítem Pregunta 5 (truefalse).
      ⚠ Error: la respuesta 'xxx' no coincide con ninguna opción en Pregunta 12.

      Total de incidencias: 2
    """
    lines = [
        "=" * 60,
        "  REPORTE DE ADVERTENCIAS (MODO TOLERANTE)",
        "=" * 60,
        "",
    ]

    for w in result.warnings:
        lines.append(f"  ⚠ {w}")

    lines.append("")
    lines.append(f"  Total de incidencias: {len(result.warnings)}")
    lines.append("=" * 60)

    return "\n".join(lines)


def pre_validate_raw_text(text: str) -> None:
    """
    Validación local previa del texto extraído, antes de enviarlo a Gemini.

    Solo descarta lo obvio: un documento vacío o casi sin texto. Ya NO se
    buscan "indicios de preguntas" (numeración, la palabra "pregunta",
    signos "¿?"): cada regla así rechazaba exámenes reales antes de que la
    IA los viera — preguntas sin número (samples/parcial 2.pdf, exportado
    de un formulario), sin signos de interrogación ("Mencione…",
    "Seleccione…", "Complete: …") o una clave de respuestas sin la palabra
    "respuesta" (samples/golden/s04). Decidir si el documento es una prueba
    lo hace la IA (NOT_AN_EXAM_SENTINEL), que sí entiende el contenido; el
    costo de mandarle un documento que no lo es resulta despreciable.
    """
    if len(text.strip()) < 100:
        raise ValueError("El texto extraído es demasiado corto para ser una evaluación válida (mínimo 100 caracteres).")


def estimate_question_count(raw_text: str) -> int:
    """
    Cuenta aproximada (por encima, no exacta) de cuántas preguntas parece
    tener el documento ORIGINAL, antes de pasarlo por el prefiltro de IA —
    cada línea numerada ("1.", "2)", etc.) cuenta como candidato, aunque
    algunas terminen siendo opciones de respuesta y no preguntas reales
    (por eso es un techo, no un número exacto).

    Sirve solo para detectar si el prefiltro de IA se saltó contenido real
    sin avisar (un riesgo real y ya observado: en documentos largos con
    numeración desordenada, el modelo puede procesar bastante menos
    preguntas de las que el documento realmente tiene) — no para bloquear
    nada, solo para poder mostrarle un aviso al usuario.
    """
    # [ \t]* y no \s*: con \s* un texto de miles de saltos de línea hacía
    # retroceder la expresión en cada uno (tiempo cuadrático).
    matches = re.findall(r'(?m)^[ \t]*\d{1,3}[ \t]*[.\)]\s', raw_text)
    return len(matches)


def estimate_notice_count(raw_text: str) -> int:
    """
    Cuántas preguntas parece tener el documento, para el aviso «parecía
    tener alrededor de N preguntas, pero solo se identificaron M».

    El techo (estimate_question_count) cuenta CUALQUIER línea numerada: los
    5 elementos numerados de cada pregunta de emparejamiento, una lista de
    competencias o los puntos de las instrucciones. En un Word con 20
    preguntas dio 77 y el aviso alarmaba en falso. Cuando hay una secuencia
    1, 2, 3… reconocible (estimate_expected_questions), el techo no puede
    pasar de ella; sin secuencia (numeración desordenada) se conserva el
    techo, que es el caso para el que se creó el aviso.
    """
    techo = estimate_question_count(raw_text)
    esperadas = estimate_expected_questions(raw_text)
    return min(techo, esperadas) if esperadas else techo


def estimate_expected_questions(raw_text: str) -> int:
    """
    Estimación del número de preguntas ANTES de llamar a la IA, para que la
    pantalla de carga pueda decir "pregunta 12 de ~40" y calcular el tiempo
    restante. A diferencia de estimate_question_count (un techo, que cuenta
    cualquier línea numerada), busca la secuencia 1, 2, 3… N más larga de
    números de pregunta: una clave al final repite los mismos números (no
    los duplica) y un número suelto (un año, una opción numerada) no
    extiende la secuencia. Sin numeración, cuenta los enunciados que
    terminan en "?". Es aproximada a propósito (se muestra con "~"):
    exacta en 14 de 16 exámenes del set de regresión, y el mayor desvío
    medido fue de ±30 %.
    """
    nums = {int(n) for n in re.findall(r"(?im)^[ \t]*pregunta[ \t]*(\d{1,3})\b", raw_text)}
    nums |= {int(n) for n in re.findall(r"(?m)^[ \t]*(\d{1,3})[ \t]*[.):\-]", raw_text)}
    k = 0
    while k + 1 in nums:
        k += 1
    lines = [ln.strip() for ln in raw_text.splitlines()]
    question_marks = sum(1 for ln in lines if ln.endswith("?"))
    if not k:
        return question_marks
    # Preguntas SIN número intercaladas entre las numeradas (medido en
    # Computación: 27 numeradas + 6 sueltas tras la 13, y la pantalla
    # decía "de ~27" hasta que llegaba a 33). Un "?" cuenta como pregunta
    # aparte solo si la pregunta numerada anterior ya se cerró con su
    # propio "?"; si no, es la segunda línea de ese mismo enunciado. Una
    # opción rotulada ("A. ¿Cómo…") abre su propio bloque por la misma
    # razón: su "?" en la línea siguiente no es una pregunta nueva.
    numbered = re.compile(r"(?i)^(?:pregunta\s*\d{1,3}\b|\d{1,3}\s*[.):\-]|[a-z]\s*[.)]\s)")
    extra, closed = 0, True
    for ln in lines:
        if numbered.match(ln):
            closed = ln.endswith("?")
        elif ln.endswith("?"):
            if closed:
                extra += 1
            closed = True
    return max(k + extra, question_marks)
