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

print("4. Preguntas que la IA se saltó: también se sanean antes de mirarlas (3.29)")
import imagenes  # noqa: E402

lineas = imagenes.Ubicaciones(lineas=[imagenes.Linea((1, 100.0 + 14 * i), t) for i, t in enumerate(
    ["1. ¿Cuál es la capital de Francia?", "a) París", "2. ¿Cuál es el río más largo de Asia?", "a) Yangtsé", "3. ¿Cuál es la capital de Italia?", "a) Roma"])])
_real = pipeline.extract_missing
try:
    pipeline.extract_missing = lambda *a, **k: [{"orden": 1, "tipo": "shortanswer", "enunciado": 7, "opciones": "x"}, {"orden": float("inf")}, 5]
    r = pipeline._completar_omitidas({"preguntas": [
        {"orden": 1, "tipo": "multichoice", "enunciado": "¿Cuál es la capital de Francia?", "opciones": [7, None, {"texto": 3}]},
        {"orden": "Z", "tipo": "matching", "enunciado": "¿Cuál es la capital de Italia?", "items_izquierda": 4, "items_derecha": [None, "Roma"]}, "x"]},
        lineas, [], None)
    ok(len(r["preguntas"]) >= 2 and all(isinstance(q["enunciado"], str) for q in r["preguntas"]), "opciones que son números, listas que no lo son: sigue sin fallar")
finally:
    pipeline.extract_missing = _real

print("5. Cato y la revisión: un dato raro no tumba la evaluación entera")
import json  # noqa: E402
import random  # noqa: E402

import cato_crear  # noqa: E402
import cato_plan  # noqa: E402
import ia_prompts as P  # noqa: E402
import ia_proveedor  # noqa: E402
import ia_reintentos  # noqa: E402
import ia_seleccion  # noqa: E402
from ia_proveedor import ProveedorIA, RespuestaIA  # noqa: E402
from schema_adapter import con_la_forma  # noqa: E402

ESQUEMAS = {n: getattr(P, n) for n in dir(P) if n.endswith("_SCHEMA") and isinstance(getattr(P, n), dict)}
RAROS = [None, "", 0, -1, 3.5, True, [], {}, "\ud83d", [1, "a"], {"texto": "z"}, float("inf"), "２", "Z"]


def fabricar(e, azar, rareza):
    if azar.random() < rareza:
        return copy.deepcopy(azar.choice(RAROS))
    if e.get("enum"):
        return azar.choice(e["enum"])
    t = e.get("type")
    if t == "object":
        return {k: fabricar(v, azar, rareza) for k, v in (e.get("properties") or {}).items() if not rareza or azar.random() > 0.04}
    if t == "array":
        return [fabricar(e["items"], azar, rareza) for _ in range(azar.randint(0, 4))]
    return {"integer": azar.randint(1, 5), "boolean": azar.random() < 0.5}.get(t, azar.choice(["agua", "El [A] y el [B]", "B", "x^2 + 1"]))


def cumple(v, e, dentro=True):
    t = e.get("type")
    if t == "object":
        return isinstance(v, dict) and all(k in v for k in e.get("required", ())) and all(cumple(x, e["properties"][k]) for k, x in v.items() if k in e["properties"])
    if t == "array":
        return isinstance(v, list) and all(cumple(x, e["items"]) for x in v)
    return {"string": isinstance(v, str), "integer": v is None or type(v) is int, "boolean": type(v) is bool}[t]


azar = random.Random(29)
ok(all(con_la_forma(fabricar(e, azar, 0), e) is not None and (b := fabricar(e, azar, 0)) == con_la_forma(copy.deepcopy(b), e) for e in ESQUEMAS.values() for _ in range(40)),
   f"lo que cumple el esquema queda idéntico ({len(ESQUEMAS)} esquemas)")
ok(all(cumple(con_la_forma(fabricar(e, azar, 0.15), e), e) for e in ESQUEMAS.values() for _ in range(300)), "y lo que no, sale siempre con los tipos del esquema")


ia_reintentos._esperar = lambda s: None        # los reintentos, sin esperar


class Rara(ProveedorIA):
    nombre = "rara"
    azar = random.Random(1)

    def comprobar_listo(self):
        pass

    def generar(self, partes, *, esquema=None, **k):
        datos = fabricar(esquema, self.azar, 0.02)
        for lista in datos.values() if isinstance(datos, dict) else []:      # cada línea, con su número: así llega más lejos
            for i, x in enumerate(lista if isinstance(lista, list) else [], 1):
                if isinstance(x, dict) and "orden" in x and self.azar.random() > 0.1:
                    x["orden"] = i
        return RespuestaIA(text=json.dumps(datos), finish_reason="STOP")


ia_proveedor.registrar_proveedor("rara", Rara)
import os  # noqa: E402

os.environ["CONVERSOR_PROVEEDOR_IA"] = "rara"
encargo = {"origen": "tema", "tema": "Agua", "evaluacion": "Quiz", "total": 6, "tipos": {"modo": "mezcla"}, "exigencia": "equilibrada", "casos": True}
internos, hechas = [], 0
for semilla in range(120):
    Rara.azar = random.Random(semilla)
    try:
        leido = cato_plan.leer_temas({"encargo": encargo})
        completo = {**encargo, "temas": leido["temas"], "recursos": {"tabla": "muchas", "formula": "algunas", "codigo": "algunas"}}
        entendido = cato_plan.entender_toque({"encargo": completo, "ideas": ["que salga la fórmula", "datos con unidades"]})["ideas"]
        completo["reglas"] = [{"regla": i["regla"] or "lleva unidades", "alcance": i["alcance"] or ["todas"]} for i in entendido]
        lineas = cato_plan.proponer({"encargo": completo})["lineas"]
        lineas[0] = cato_plan.otra_idea({"encargo": completo, "lineas": lineas, "orden": lineas[0]["orden"], "cambio": "otra"})["linea"]
        hechas += bool(cato_crear.crear_evaluacion({"encargo": completo, "lineas": lineas, "titulo": leido["titulo"]})["questions"])
    except HTTPException:
        pass
    except Exception as exc:  # noqa: BLE001
        internos.append(f"semilla {semilla}: {type(exc).__name__}: {exc}")
ok(not internos and hechas > 8, f"120 evaluaciones con datos deformes en todos los pasos: ninguna falla por dentro ({hechas} llegaron con preguntas; {internos[:2]})")
os.environ.pop("CONVERSOR_PROVEEDOR_IA")
for crudo in ("[]", "5", '"x"', "null"):
    try:
        ia_seleccion.parse_structured_response(RespuestaIA(text=crudo, finish_reason="STOP"))
        ok(False, f"conversión con {crudo}")
    except ValueError:
        ok(True, f"una conversión que llega como {crudo} se reintenta (respuesta mal formada)")
r = ia_seleccion.parse_structured_response(RespuestaIA(text='{"es_examen": true, "preguntas": [5, {"orden": 1, "tipo": "essay", "enunciado": "a\\ud83db"}]}', finish_reason="STOP"))
ok(r["preguntas"] == [{"orden": 1, "tipo": "essay", "enunciado": "ab"}], "un emoji partido o una pregunta que no lo es no tumban la conversión")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
