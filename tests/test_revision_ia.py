"""
test_revision_ia.py — Cato en el editor (3.15): revisar la clave, retroalimentación de toda la evaluación, mejorar las
opciones incorrectas, cambiar el tipo y el nivel de exigencia.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_revision_ia.py

Sin red ni Gemini: la IA es un proveedor falso que devuelve lo que se le indica. Lo que se comprueba es lo que cuida el
producto: la IA solo PROPONE y el código valida la propuesta (opciones que faltan, repetidas, que copian la correcta o
dejan el largo más desparejo se rechazan, nunca se «arreglan»); una respuesta distinta de la clave se dice con la
letra; un grupo que falla no tira la revisión entera; sin clave de Gemini, 503.
"""

import json
import logging
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

TMP = Path(tempfile.mkdtemp(prefix="conv revision ia "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("XDG_DATA_HOME", None)

import database  # noqa: E402

DB_DIR = TMP / "datos" / "data"
DB_DIR.mkdir(parents=True)
database.get_db_path = lambda: DB_DIR / "exams_history.db"  # ANTES de importar main

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import ia_prompts  # noqa: E402
import ia_proveedor  # noqa: E402
import ia_reintentos  # noqa: E402
import main  # noqa: E402
import revision_ia as R  # noqa: E402
import seguridad  # noqa: E402
from ia_proveedor import ProveedorIA, RespuestaIA  # noqa: E402

logging.disable(logging.CRITICAL)
ia_reintentos._esperar = lambda s: None

import texto_rico  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


class Falso(ProveedorIA):
    nombre = "falso-revision-ia"

    def __init__(self):
        self.respuestas, self.recibido, self.sin_clave = [], [], False

    def comprobar_listo(self):
        if self.sin_clave:
            raise ia_proveedor.IASinClaveError("Falta tu clave de Gemini.")

    def crear_cache(self, partes, *, instruccion="", segundos=600):
        return None

    def borrar_cache(self, nombre):
        pass

    def generar(self, partes, *, instruccion="", esquema=None, temperatura=0.0, max_tokens=None, stream=True,
                on_texto=None, timeout=60, cache=None):
        textos = [p.texto or "" for p in partes]
        if instruccion == ia_prompts.PREAMBULO_CATO:
            i = next(k for k, t in enumerate(textos) if t.startswith("TAREA DE ESTA LLAMADA\n\n"))
            instruccion = textos[i][len("TAREA DE ESTA LLAMADA\n\n"):]
            textos = textos[i + 1:] + textos[:i]
        self.recibido.append({"instruccion": instruccion, "textos": textos, "esquema": esquema,
                              "imagenes": sum(1 for p in partes if p.es_imagen), "temperatura": temperatura})
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            r = r(textos)
        return RespuestaIA(text=json.dumps(r, ensure_ascii=False), finish_reason="STOP")


falso = Falso()
ia_proveedor.registrar_proveedor(falso.nombre, lambda: falso)
os.environ["CONVERSOR_PROVEEDOR_IA"] = falso.nombre

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="

EVAL = [
    {"num": 1, "type": "multichoice", "data": {"stem": "¿Cuál es el planeta más grande?", "options": {"A": "Marte", "B": "Júpiter", "C": "Venus", "D": ""}}},
    {"num": 2, "type": "truefalse", "data": {"stem": "El agua hierve a 100 °C al nivel del mar."}},
    {"num": 3, "type": "shortanswer", "data": {"stem": "¿Cómo se llama la capital de Francia?"}},
    {"num": 4, "type": "numerical", "data": {"stem": "¿Cuántos minutos tiene una hora?"}},
    {"num": 5, "type": "essay", "data": {"stem": "Explica la fotosíntesis."}},
    {"num": 6, "type": "multichoice", "data": {"stem": "¿Qué gas absorben las plantas?", "options": {"A": "Oxígeno", "B": "Dióxido de carbono", "C": "Nitrógeno"}}},
    {"num": 7, "type": "multichoice", "data": {"stem": "Elige los números pares.", "options": {"A": "2", "B": "3", "C": "4"}}},
    {"num": 8, "type": "truefalse", "data": {"stem": "La Luna es una estrella."}},
]
CLAVE = {
    "1": {"answer": "Marte", "correct_idx": [0]},       # mal a propósito: Cato contestará Júpiter
    "2": {"answer": "Verdadero"},
    "3": {"answer": "París"},
    "4": {"answer": "60"},
    "5": {"answer": ""},
    "6": {"answer": "Dióxido de carbono", "correct_idx": [1]},
    "7": {"answer": "2 | 4", "correct_idx": [0, 2]},
    "8": {"answer": ""},                                   # sin respuesta
}


def resp(orden, respuesta, ambigua=False, motivo="", otras=None, nivel="recordar"):
    return {"orden": orden, "respuesta": respuesta, "ambigua": ambigua, "motivo": motivo,
            "otras_defendibles": otras or [], "nivel": nivel}


# ══════════════════════════════════════════════════════════════════════════
print("1. Revisar la clave")
# ══════════════════════════════════════════════════════════════════════════
falso.respuestas = [{"respuestas": [
    resp(1, "Júpiter"), resp(2, "Verdadero"), resp(3, "Paris"), resp(4, "60.0", nivel="aplicar"),
    resp(6, "Dióxido de carbono", otras=["Oxígeno"]), resp(7, "2 | 4"),
]}]
r = R.revisar_clave(EVAL, CLAVE)
por = {x["num"]: x for x in r["resultados"]}
enviado = falso.recibido[-1]
ok(enviado["instruccion"] == ia_prompts.PROMPT_COMPROBAR_EVALUACION and enviado["esquema"] is ia_prompts.COMPROBAR_SCHEMA
   and enviado["temperatura"] == 0.0, "usa la comprobación de Cato (mismo prompt y esquema, temperatura 0)")
lista = "\n".join(enviado["textos"])
ok("Marte" in lista and "Respuesta" not in lista and "Dióxido de carbono" in lista, "Cato ve las preguntas SIN la clave")
ok(") \n" not in lista and "D) " not in lista, "las opciones vacías no se mandan")
ok("varias correctas" in lista, "la de varias correctas se presenta como tal (casillas)")
ok("Explica la fotosíntesis" not in lista and "La Luna" not in lista, "no se mandan el desarrollo ni las que no tienen respuesta")
ok(r["otros_tipos"] == 1, "cuenta los tipos que no se comprueban así (desarrollo)")
ok(por[1]["estado"] == "otra" and por[1]["respuesta_ia"] == "B. Júpiter"
   and por[1]["frases"] == ["Cato contestó «B. Júpiter»: revisa la clave"], "otra respuesta: se dice cuál, con su letra")
ok(por[2]["estado"] == "coincide" and por[2]["frases"] == [], "V/F que coincide: sin frases")
ok(por[3]["estado"] == "coincide", "respuesta corta igual salvo la tilde: coincide")
ok(por[4]["estado"] == "coincide" and por[4]["nivel"] == "aplicar", "numérica 60 = 60.0; trae el nivel")
ok(por[6]["estado"] == "defendible" and "«Oxígeno»" in por[6]["frases"][0], "otra opción defendible: dice cuál")
ok(por[7]["estado"] == "coincide", "varias correctas: coinciden las dos")
ok(por[8]["estado"] == "sin_clave" and 5 not in por, "sin respuesta: «sin_clave»; el desarrollo no aparece")

falso.respuestas = [{"respuestas": [resp(4, "30.0")]}]
r = R.revisar_clave([x for x in EVAL if x["num"] == 4], CLAVE)
ok(r["resultados"][0]["frases"] == ["Cato contestó «30»: revisa la clave"], "numérica: «30.0» se muestra «30» (caso real de Gemini)")

falso.respuestas = [{"respuestas": [resp(1, "Marte", ambigua=True, motivo="El enunciado no dice si es por masa o por tamaño.")]}]
r = R.revisar_clave(EVAL[:1], CLAVE)
ok(r["resultados"][0]["estado"] == "ambigua"
   and r["resultados"][0]["frases"] == ["Puede tener más de una respuesta defendible (el enunciado no dice si es por masa o por tamaño): revísala"],
   "ambigua: la frase lleva el motivo")
falso.respuestas = [{"respuestas": []}]
r = R.revisar_clave(EVAL[:1], CLAVE)
ok(r["resultados"][0]["estado"] == "sin_comprobar", "si Cato no contestó una: «sin_comprobar», sin frases")

# Lotes: 30 preguntas = 2 llamadas; si una falla, la otra cuenta.
MUCHAS = [{"num": i, "type": "truefalse", "data": {"stem": f"Afirmación {i}."}} for i in range(1, 31)]
CLAVE_MUCHAS = {str(i): {"answer": "Verdadero"} for i in range(1, 31)}
falso.respuestas = [{"respuestas": [resp(i, "Verdadero") for i in range(1, 26)]}, HTTPException(status_code=502, detail="cortada")]
r = R.revisar_clave(MUCHAS, CLAVE_MUCHAS)
estados = [x["estado"] for x in r["resultados"]]
ok(estados.count("coincide") == 25 and estados.count("sin_comprobar") == 5, "30 preguntas en 2 grupos; el que falla queda «sin_comprobar»")
# Si la IA numera el segundo grupo desde 1, sus respuestas NO pisan las del primero (revisión open-code-review).
falso.respuestas = [{"respuestas": [resp(i, "Verdadero") for i in range(1, 26)]},
                    {"respuestas": [resp(i, "Falso") for i in range(1, 6)]}]
r = R.revisar_clave(MUCHAS, CLAVE_MUCHAS)
por = {x["num"]: x for x in r["resultados"]}
ok(all(por[i]["estado"] == "coincide" for i in range(1, 26)) and all(por[i]["estado"] == "sin_comprobar" for i in range(26, 31)),
   "un grupo numerado desde 1 otra vez no cae sobre las preguntas de otro grupo")
falso.respuestas = [HTTPException(status_code=502, detail="cortada"), HTTPException(status_code=502, detail="cortada")]
try:
    R.revisar_clave(MUCHAS, CLAVE_MUCHAS)
    ok(False, "si fallan todos los grupos, error")
except HTTPException as exc:
    ok(exc.status_code == 502, "si fallan todos los grupos, error 502")
falso.respuestas = [HTTPException(status_code=503, detail="saturado")]
try:
    R.revisar_clave(MUCHAS, CLAVE_MUCHAS)
    ok(False, "IA saturada: 503")
except HTTPException as exc:
    ok(exc.status_code == 503 and falso.respuestas == [], "IA saturada: 503 sin seguir con el resto")

# Imágenes: van con su pregunta y una pregunta con muchas no se junta con otras.
CON_IMG = [{"num": i, "type": "truefalse", "data": {"stem": f"Mira la figura {i}.", "images": [{"mime": "image/png", "b64": PNG}] * 5}}
           for i in range(1, 4)]
falso.respuestas = [lambda t: {"respuestas": [resp(1, "Verdadero")]}, lambda t: {"respuestas": [resp(2, "Verdadero")]},
                    lambda t: {"respuestas": [resp(3, "Verdadero")]}]
n_antes = len(falso.recibido)
R.revisar_clave(CON_IMG, {str(i): {"answer": "Verdadero"} for i in range(1, 4)})
llamadas = falso.recibido[n_antes:]
ok([x["imagenes"] for x in llamadas] == [10, 5], f"las imágenes van con su pregunta, hasta {R.MAX_IMAGENES_LOTE} por llamada")

try:
    R.revisar_clave([EVAL[4]], CLAVE)
    ok(False, "solo desarrollo: 422")
except HTTPException as exc:
    ok(exc.status_code == 422 and "selección múltiple" in exc.detail, "sin preguntas que comprobar: 422 que lo explica")
falso.sin_clave = True
try:
    R.revisar_clave(EVAL, CLAVE)
    ok(False, "sin clave: 503")
except HTTPException as exc:
    ok(exc.status_code == 503, "sin clave de Gemini: 503 (el editor la pide y repite)")
falso.sin_clave = False
for malo in ([], None, "x", [{"num": "a", "type": "x"}], [{"num": 1, "type": "multichoice", "data": "x"}]):
    try:
        R.revisar_clave(malo, {})
        ok(False, f"cuerpo malo {malo!r}: 422")
    except HTTPException as exc:
        ok(exc.status_code == 422, f"cuerpo malo {str(malo)[:40]!r}: 422")


# ══════════════════════════════════════════════════════════════════════════
print("2. Retroalimentación de toda la evaluación")
# ══════════════════════════════════════════════════════════════════════════
falso.respuestas = [{"retroalimentaciones": [
    {"orden": 1, "texto": "Retroalimentación: **Júpiter** es el más grande del sistema solar."},
    {"orden": 2, "texto": "2. El agua hierve a 100 °C a una atmósfera."},
    {"orden": 99, "texto": "De otra pregunta."},
]}]
r = R.retroalimentaciones(EVAL[:3], CLAVE)
textos = {x["num"]: x["texto"] for x in r["retroalimentaciones"]}
ok(textos == {1: "Júpiter es el más grande del sistema solar.", 2: "El agua hierve a 100 °C a una atmósfera."},
   "se limpia el texto (sin «Retroalimentación:», negritas ni número delante) y se ignora lo que no es de la lista")
ok(r["sin_escribir"] == [3], "la que Cato no escribió se dice")
enviado = falso.recibido[-1]
ok(enviado["instruccion"] == ia_prompts.PROMPT_RETRO_LOTE and "PREGUNTA 1 (" in enviado["textos"][0]
   and "Respuesta correcta: Marte" in enviado["textos"][0], "cada pregunta va numerada y con su respuesta")
try:
    R.retroalimentaciones([{"num": 1, "type": "multichoice", "data": {"stem": "  "}}], {})
    ok(False, "sin enunciado: 422")
except HTTPException as exc:
    ok(exc.status_code == 422, "sin enunciado: 422")


# ══════════════════════════════════════════════════════════════════════════
print("3. Mejorar las opciones incorrectas")
# ══════════════════════════════════════════════════════════════════════════
MC = {"type": "multichoice", "data": {"stem": "¿Qué hace la mitocondria?",
                                      "options": {"A": "Produce energía para la célula mediante la respiración celular",
                                                  "B": "Nada", "C": "Es verde", "D": "Todas las anteriores"}}}
R_MC = {"answer": "Produce energía para la célula mediante la respiración celular", "correct_idx": [0]}
buenas = ["Almacena la información genética de la célula en su núcleo", "Sintetiza las proteínas a partir del ARN mensajero"]
falso.respuestas = [{"incorrectas": ["B) " + buenas[0], buenas[1]], "motivo": "Las hice del largo de la correcta."}]
r = R.mejorar_opciones(MC, R_MC)
ok(r["opciones"] == {"B": buenas[0], "C": buenas[1]} and r["motivo"] == "Las hice del largo de la correcta.",
   "propone las incorrectas nuevas por letra (sin la letra que escribió delante); «Todas las anteriores» no se toca")
enviado = falso.recibido[-1]["textos"][0]
ok("Correcta (62 caracteres)" in enviado and "Opción que no cambia: Todas las anteriores" in enviado
   and "Incorrectas que hay que mejorar (2" in enviado and "al menos una de más de 62" in enviado,
   "la IA sabe cuál es la correcta, su largo, qué no cambia y el largo pedido")
for malo, motivo in ((["Solo una"], "faltan"), ([buenas[0], buenas[0]], "repetidas"),
                     ([buenas[0], R_MC["answer"]], "copia la correcta"), ([buenas[0], "Ninguna de las anteriores"], "posicional"),
                     (["A", "B"], "dejan el largo más desparejo")):
    falso.respuestas = [{"incorrectas": malo, "motivo": ""}]
    try:
        R.mejorar_opciones(MC, R_MC)
        ok(False, f"se rechaza si {motivo}")
    except HTTPException as exc:
        ok(exc.status_code == 502, f"se rechaza si {motivo} (502, nada cambia)")
for q, r_, motivo in ((MC, {"answer": ""}, "sin correcta marcada"),
                      ({"type": "truefalse", "data": {"stem": "x"}}, {}, "no es de selección múltiple"),
                      ({"type": "multichoice", "data": {"stem": "x", "options": {"A": "Uno", "B": "Todas las anteriores"}}},
                       {"answer": "Uno", "correct_idx": [0]}, "solo hay posicionales")):
    try:
        R.mejorar_opciones(q, r_)
        ok(False, f"422 si {motivo}")
    except HTTPException as exc:
        ok(exc.status_code == 422, f"422 si {motivo}")
# Por texto, sin correct_idx (p. ej. una clave vieja).
falso.respuestas = [{"incorrectas": buenas, "motivo": ""}]
ok(set(R.mejorar_opciones(MC, {"answer": R_MC["answer"]})["opciones"]) == {"B", "C"}, "la correcta también se reconoce por su texto")


# ══════════════════════════════════════════════════════════════════════════
print("4. Cambiar el tipo")
# ══════════════════════════════════════════════════════════════════════════
def cruda(**k):
    base = {"orden": 1, "tema": "Planetas", "nivel": "recordar", "tipo": "multichoice", "fuente": "", "enunciado_compartido": "",
            "sigue_enunciado_compartido": False, "enunciado": "", "opciones": [], "items_izquierda": [], "items_derecha": [],
            "parejas": [], "huecos": [], "respuesta_texto": "", "retroalimentacion": "", "rubrica": []}
    base.update(k)
    return base


TF = {"type": "truefalse", "data": {"stem": "Júpiter es el planeta más grande del sistema solar.", "contexto": "Caso común"}}
falso.respuestas = [{"preguntas": [cruda(enunciado="¿Cuál es el planeta más grande del sistema solar?", opciones=[
    {"texto": "Júpiter", "correcta": True}, {"texto": "Saturno", "correcta": False},
    {"texto": "Neptuno", "correcta": False}, {"texto": "Urano", "correcta": False}], retroalimentacion="Júpiter tiene más masa.")]}]
r = R.cambiar_tipo(TF, {"answer": "Verdadero"}, "multichoice")
p = r["pregunta"]
ok(p["type"] == "multichoice" and len(p["data"]["options"]) == 4 and "Júpiter" in p["data"]["options"].values(),
   "devuelve la pregunta en la forma del editor")
correcta = [L for L, t in p["data"]["options"].items() if t == "Júpiter"][0]
ok(r["respuesta"].get("answer") == "Júpiter", "con su respuesta")
ok(p["data"]["avisos_ia"][0] == "Cato la pasó a selección múltiple: revisa el enunciado y la respuesta", "queda en «Revisar» con el motivo")
ok(p["data"].get("feedback") == "Júpiter tiene más masa.", "trae su retroalimentación")
ok(not any(k.startswith("_") for k in p["data"]), "sin marcas internas del adaptador (_comparte_imagen; caso real de Gemini)")
enviado = falso.recibido[-1]
ok(enviado["instruccion"] == ia_prompts.PROMPT_CAMBIAR_TIPO and "TIPO NUEVO: selección múltiple (multichoice)" in enviado["textos"][0]
   and "Respuesta correcta: Verdadero" in enviado["textos"][0] and "Caso común" in enviado["textos"][0],
   "la IA recibe la pregunta, su respuesta, el compartido y el tipo nuevo")
falso.respuestas = [{"preguntas": [cruda(tipo="cloze", enunciado="El planeta más grande es [A].", huecos=[
    {"marcador": "A", "opciones": [{"texto": "Júpiter", "correcta": True}, {"texto": "Marte", "correcta": False}]}])]}]
r = R.cambiar_tipo(TF, {"answer": "Verdadero"}, "cloze")
ok(r["pregunta"]["type"] == "cloze" and "Júpiter" in r["pregunta"]["data"]["text"], "a completar: el texto con su espacio")
falso.respuestas = [{"preguntas": [cruda(tipo="essay", enunciado="Explica por qué Júpiter es el más grande.",
                                         rubrica=[{"criterio": "Contenido", "descripcion": "Usa la masa"}])]}]
r = R.cambiar_tipo(TF, {"answer": "Verdadero"}, "essay")
ok(r["pregunta"]["data"].get("info_calificador") == "Contenido: Usa la masa", "a desarrollo: con su rúbrica")
falso.respuestas = [{"preguntas": [cruda(tipo="multichoice", enunciado="x", opciones=[{"texto": "a", "correcta": True}])]}]
try:
    R.cambiar_tipo(TF, {"answer": "Verdadero"}, "matching")
    ok(False, "si llega otro tipo: 502")
except HTTPException as exc:
    ok(exc.status_code == 502, "si llega otro tipo, 502 (nada cambia)")
falso.respuestas = [{"preguntas": [cruda(tipo="multichoice", enunciado="¿Cuál?", opciones=[
    {"texto": "Júpiter", "correcta": False}, {"texto": "Saturno", "correcta": False}])]}]
r = R.cambiar_tipo(TF, {"answer": "Verdadero"}, "multichoice")
ok("No tiene ninguna opción marcada como correcta" in r["pregunta"]["data"]["avisos_ia"], "lo que llega roto se dice en «Revisar»")
for tipo in ("truefalse", "inventado"):
    try:
        R.cambiar_tipo(TF, {}, tipo)
        ok(False, f"tipo {tipo}: 422")
    except HTTPException as exc:
        ok(exc.status_code == 422, f"tipo «{tipo}» (el mismo o desconocido): 422")


# ══════════════════════════════════════════════════════════════════════════
print("5. Nivel de exigencia")
# ══════════════════════════════════════════════════════════════════════════
falso.respuestas = [{"preguntas": [{"orden": 1, "nivel": "recordar"}, {"orden": 5, "nivel": "analizar"},
                                   {"orden": 3, "nivel": "inventado"}, {"orden": 42, "nivel": "crear"}]}]
r = R.clasificar_niveles(EVAL, CLAVE)
ok(r["niveles"] == {"1": "recordar", "5": "analizar"}, "solo niveles válidos de preguntas que existen")
ok(falso.recibido[-1]["instruccion"] == ia_prompts.PROMPT_NIVELES and "Explica la fotosíntesis" in falso.recibido[-1]["textos"][0],
   "clasifica todos los tipos (también el desarrollo)")


# ══════════════════════════════════════════════════════════════════════════
print("6. Rutas")
# ══════════════════════════════════════════════════════════════════════════
cliente = TestClient(main.app, base_url="http://127.0.0.1:8000")
cab = {seguridad.CABECERA_TOKEN.decode(): seguridad.TOKEN}
falso.respuestas = [{"respuestas": [resp(1, "Júpiter")]}]
res = cliente.post("/api/revisar_clave", json={"preguntas": EVAL[:1], "clave": CLAVE}, headers=cab)
ok(res.status_code == 200 and res.json()["resultados"][0]["estado"] == "otra", "POST /api/revisar_clave")
falso.respuestas = [{"incorrectas": buenas, "motivo": "m"}]
res = cliente.post("/api/mejorar_opciones", json={"pregunta": MC, "respuesta": R_MC}, headers=cab)
ok(res.status_code == 200 and "B" in res.json()["opciones"], "POST /api/mejorar_opciones")
res = cliente.post("/api/cambiar_tipo", json={"pregunta": TF, "respuesta": {}, "tipo": "truefalse"}, headers=cab)
ok(res.status_code == 422, "POST /api/cambiar_tipo valida el tipo")
falso.respuestas = [{"retroalimentaciones": [{"orden": 1, "texto": "Porque sí."}]}]
res = cliente.post("/api/retroalimentaciones", json={"preguntas": EVAL[:1], "clave": CLAVE}, headers=cab)
ok(res.status_code == 200 and res.json()["retroalimentaciones"] == [{"num": 1, "texto": "Porque sí."}], "POST /api/retroalimentaciones")
falso.respuestas = [{"preguntas": [{"orden": 1, "nivel": "aplicar"}]}]
res = cliente.post("/api/niveles", json={"preguntas": EVAL[:1], "clave": CLAVE}, headers=cab)
ok(res.status_code == 200 and res.json()["niveles"] == {"1": "aplicar"}, "POST /api/niveles")
res = cliente.post("/api/niveles", json={"preguntas": EVAL[:1]})
ok(res.status_code == 401, "sin token: 401")

print("7. Con formato")
falso.respuestas = [{"retroalimentaciones": [{"orden": 1, "texto": "Usa `print(x)` para verlo."}]}]
r = cliente.post("/api/retroalimentaciones", json={"preguntas": EVAL[:1], "clave": CLAVE}, headers=cab).json()["retroalimentaciones"][0]
ok(r["texto"] == "Usa print(x) para verlo." and texto_rico.coincide(r["rico"], r["texto"]), "el código de una retroalimentación llega como formato, sin comillas a la vista")

print()
print("TODO EN VERDE" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
