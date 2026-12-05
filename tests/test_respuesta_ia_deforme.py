"""
test_respuesta_ia_deforme.py — Una respuesta de la IA con forma rara no tumba la conversión (ni inventa respuestas).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_respuesta_ia_deforme.py

Ataque al motor de conversión (4-dic-2026): con «preguntas» nula o un número, una pregunta que es un texto, opciones
que no son una lista, «orden» = "Z" o NaN, la conversión entera terminaba en un error interno (500). Ahora
schema_adapter.sanear_payload lleva todo a la forma esperada: lo que no se entiende queda vacío o «no es la correcta».
Sin red.
"""

import copy
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
logging.disable(logging.CRITICAL)

from fastapi import HTTPException  # noqa: E402

import pipeline  # noqa: E402
from schema_adapter import adapt, sanear_payload  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def finalizar(payload):
    """(preguntas y omitidas, None) o (None, código HTTP) — nunca otra excepción."""
    try:
        r = pipeline._finalize_structured("x.pdf", payload, 1, [], None)
        return r["questions"] + (r.get("skipped_questions") or []), None
    except HTTPException as e:
        return None, e.status_code


BUENA = {"es_examen": True, "preguntas": [
    {"orden": 1, "tipo": "multichoice", "enunciado": "¿Capital de Panamá?", "respuesta_marcada": True,
     "opciones": [{"letra_original": "a", "texto": "Colón", "correcta": False},
                  {"letra_original": "b", "texto": "Ciudad de Panamá", "correcta": True}]},
    {"orden": 2, "tipo": "truefalse", "enunciado": "El canal une dos océanos.", "respuesta_texto": "Verdadero",
     "respuesta_marcada": True},
]}

print("1. Formas imposibles: rechazo controlado o conversión, nunca un error interno")
for nombre, payload in [
    ("preguntas nula", {"preguntas": None}),
    ("preguntas es un número", {"preguntas": 1.5}),
    ("preguntas es un texto", {"preguntas": "Z"}),
    ("una pregunta nula", {"preguntas": [None, BUENA["preguntas"][1]]}),
    ("el payload es una lista", ["x"]),
]:
    qs, codigo = finalizar(copy.deepcopy(payload))
    ok(qs is not None or (codigo is not None and codigo < 500), f"{nombre} → {'convertida' if qs else codigo}")

print("2. Campos deformes dentro de una pregunta")
deforme = copy.deepcopy(BUENA)
deforme["preguntas"][0]["opciones"] = float("nan")
deforme["preguntas"][1]["orden"] = "Z"
qs, codigo = finalizar(deforme)
ok(qs is not None and len(qs) == 2, "opciones NaN y orden «Z»: las dos siguen ahí (la que no tiene opciones, como omitida)")

raras = copy.deepcopy(BUENA)
raras["preguntas"][0]["opciones"] = ["Colón", {"texto": "Ciudad de Panamá", "correcta": "sí"}, None, 7]
qs, clave = adapt(raras)
ok(not (clave.get(1) or {}).get("correct_idx"), "una «correcta» que no es verdadero/falso no marca nada (no se inventa)")
ok([o for o in qs[0]["data"]["options"].values()][:2] == ["Colón", "Ciudad de Panamá"], "las opciones de texto suelto se conservan")

print("3. Lo que ya tiene la forma correcta no cambia")
original = copy.deepcopy(BUENA)
ok(sanear_payload(copy.deepcopy(BUENA)) == original, "sanear_payload deja igual una respuesta bien formada")
ok(adapt(copy.deepcopy(BUENA)) == adapt(sanear_payload(copy.deepcopy(BUENA))), "y adapt da lo mismo")
COMPLETAR = {"preguntas": [{"orden": 1, "tipo": "cloze", "enunciado": "El agua hierve a [A: grados] °C.",
                             "huecos": [{"marcador": "A", "respuesta_texto": "100"}]}]}
ok(sanear_payload(copy.deepcopy(COMPLETAR)) == COMPLETAR, "un espacio de «Completar» sin lista de opciones no recibe una vacía")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
