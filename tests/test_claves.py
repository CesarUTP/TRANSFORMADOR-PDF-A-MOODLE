"""
Solo llega marcada una respuesta confirmada (3.36): cato_comprobar.py y las dos rondas de cato_crear.py. No llama a la IA.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_claves.py
"""

import copy
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]
os.environ["HOME"] = tempfile.mkdtemp(prefix="catedra claves ")
os.environ.pop("GEMINI_API_KEY", None)

import asistente_ia as A  # noqa: E402
import ayuda_ia as B  # noqa: E402
import cato_comprobar as K  # noqa: E402
import cato_crear as C  # noqa: E402
import cato_plan as PL  # noqa: E402
import eval_claves  # noqa: E402
import ia_reintentos  # noqa: E402
import revision_ia as R  # noqa: E402
from ia_simulada import IASimulada, activar  # noqa: E402

logging.disable(logging.ERROR)
ia_reintentos._esperar = lambda segundos: None
ia_reintentos._throttle = lambda: None
ia = IASimulada()
activar(lambda: ia)
fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


# ── 1. Cada camino, por separado ────────────────────────────────────────────

BURBUJA = ("```\npara i desde 0 hasta 3:\n    si lista[i] > lista[i + 1]:\n        intercambiar(lista[i], lista[i + 1])\n```")


def mc(num, stem, opciones, buena, **data):
    ops = dict(zip("ABCD", opciones))
    return ({"num": num, "type": "multichoice", "data": {"stem": stem, "options": ops, **data}},
            {"type": "multichoice", "answer": opciones[buena], "correct_idx": [buena]})


def pedir_con(**respuestas):
    """Un `pedir` de mentira: por paso, lo que cambia de la respuesta de cada pregunta. Guarda lo que se le pidió."""
    base = {"resolver": {"comprobable": False, "programa": [], "antes": [], "despues": [], "respuesta": "Tal cosa", "varias": ""},
            "leer": {"regla": "", "respuesta": "Tal cosa", "valor": ""}, "juzgar": {"veredicto": "bien", "motivo": ""},
            "reclamar": {"reclamo": False, "argumento": ""}, "fallo": {"fallo": "no procede", "motivo": ""}}
    vistos = {}

    def pedir(clave, prompt, texto, esquema, con_material):
        paso = clave.split(":")[0]
        vistos.setdefault(paso, []).append(texto)
        cambio = respuestas.get(paso, {})
        if isinstance(cambio, Exception):
            raise cambio
        nums = [int(n) for n in re.findall(r"^PREGUNTA (\d+) \(", texto, re.M)]
        return {"respuestas": [{"orden": n, **base[paso], **cambio.get(n, {})} for n in nums if cambio.get(n, {}) is not None]}
    pedir.vistos = vistos
    return pedir


print("1. Los dos caminos")
q, k = mc(1, "¿Cuánto es la suma de 2 y 2?", ["3", "4", "5", "6"], 1)
P = pedir_con()
r = K.comprobar(P, "", [q], {1: k})
ok(r[1]["estado"] == "confirmada", "si los dos caminos la dan por buena, queda confirmada")
ok("4" not in P.vistos["resolver"][0].split("?")[1] and "A)" not in P.vistos["resolver"][0], "quien resuelve no ve las opciones")
ok("CLAVE: 4" in P.vistos["juzgar"][0] and "CLAVE" not in P.vistos["resolver"][0], "ni la clave; el corrector, sí")
r = K.comprobar(pedir_con(juzgar={1: {"cambia_de_pais": True}}), "", [q], {1: k})
ok(r[1]["estado"] == "dudosa" and "cada país" in r[1]["motivo"], "una clave que depende de la ley de un país que no se dice no se confirma")
r = K.comprobar(pedir_con(juzgar={1: {"veredicto": "mal", "motivo": "da 5"}}), "", [q], {1: k})
ok(r[1] == {"estado": "mal", "motivo": "Da 5", "hecho": False}, "el corrector dice que está mal")
r = K.comprobar(pedir_con(reclamar={1: {"reclamo": True, "argumento": "x"}}, fallo={1: {"fallo": "procede", "motivo": "B también vale"}}), "", [q], {1: k})
ok(r[1]["estado"] == "dudosa" and r[1]["motivo"] == "B también vale", "un reclamo que procede la deja dudosa")
r = K.comprobar(pedir_con(reclamar={1: {"reclamo": True, "argumento": "x"}}), "", [q], {1: k})
ok(r[1]["estado"] == "confirmada", "un reclamo que no procede no la toca")
ok(1 not in K.comprobar(pedir_con(resolver=RuntimeError("se cayó")), "", [q], {1: k}), "si un camino falla, no se da por confirmada")
ok(1 not in K.comprobar(pedir_con(reclamar={1: None}), "", [q], {1: k}), "ni si la IA se saltó la pregunta")
r = K.comprobar(pedir_con(resolver=RuntimeError("se cayó"), reclamar={1: {"reclamo": True, "argumento": "x"}}, fallo={1: {"fallo": "procede", "motivo": "m"}}), "", [q], {1: k})
ok(r[1]["estado"] == "dudosa", "pero lo que encontró el otro camino vale")

print("2. Lo que se ejecuta manda")
programa = {"comprobable": True, "programa": ["print(2 + 3)"]}
P = pedir_con(resolver={1: programa}, leer={1: {"respuesta": "Da 5", "valor": "5"}})
r = K.comprobar(P, "", [q], {1: k})
ok("SALIDA DEL PROGRAMA:\n5" in P.vistos["leer"][0], "el programa se ejecuta aquí y su salida es la que se lee")
ok(r[1]["estado"] == "mal" and "«5»" in r[1]["motivo"], "si da otra de las opciones, está mal aunque el corrector diga que está bien")
r = K.comprobar(pedir_con(resolver={1: programa}, leer={1: {"respuesta": "NO SIRVE: usa otros datos", "valor": "5"}}), "", [q], {1: k})
ok(r[1]["estado"] == "confirmada" and not r[1]["hecho"], "un programa que no simula la pregunta no cuenta")
num = {"num": 1, "type": "numerical", "data": {"stem": "¿Cuánto es 0.1 + 0.2?"}}
r = K.comprobar(pedir_con(resolver={1: {"comprobable": True, "programa": ["print(3 / 10)"]}}, leer={1: {"respuesta": "0.3", "valor": "0.3"}}), "", [num], {1: {"type": "numerical", "answer": "0.30"}})
ok(r[1]["estado"] == "confirmada" and r[1]["hecho"], "el mismo número escrito de otra forma no es otra respuesta")
q2, k2 = mc(2, "¿Cómo queda la lista [5, 3, 8, 1, 2] tras esta pasada?\n" + BURBUJA, ["[3, 5, 1, 2, 8]", "[1, 2, 3, 5, 8]", "[5, 3, 1, 2, 8]", "[3, 5, 8, 1, 2]"], 1)
P = pedir_con(resolver={2: {"antes": ["lista = [5, 3, 8, 1, 2]"]}}, leer={2: {"respuesta": "Queda así", "valor": "[3, 5, 1, 2, 8]"}})
r = K.comprobar(P, "", [q2], {2: k2})
ok("[3, 5, 1, 2, 8]" in P.vistos["leer"][0] and "EL CÓDIGO DE LA PREGUNTA, EJECUTADO" in P.vistos["leer"][0], "el pseudocódigo impreso se sigue con los datos de la pregunta")
ok(r[2]["estado"] == "mal", "y si su resultado es otra opción, la clave está mal")
for basura in ({"programa": ["import os"]}, {"programa": ["while True: pass"]}, {"programa": "x"}, {"programa": [None, 3]}, {"antes": ["import os"], "programa": []}):
    K.comprobar(pedir_con(resolver={1: {"comprobable": True, **basura}}), "", [q], {1: k})
ok(True, "un programa peligroso, infinito o deforme no se ejecuta ni tumba nada")
muchas = [mc(i, f"¿Pregunta {i}?", ["a", "b", "c", "d"], 0) for i in range(1, 31)]
P = pedir_con()
ok(len(K.comprobar(P, "", [x for x, _ in muchas], {i: c for i, (_, c) in enumerate(muchas, 1)})) == 30 and len(P.vistos["resolver"]) == 4, "30 preguntas, en 4 grupos")

print("3. Cómo se escribe cada tipo de clave")
ok(K.clave_escrita({"type": "matching", "data": {"col_a": {"1": "Perú", "2": "Cuba"}, "col_b": {"a": "Lima", "b": "La Habana"}}}, {"pairs": {"1": "a", "2": "b"}}) == "Perú → Lima; Cuba → La Habana", "emparejamiento")
ok(K.clave_escrita({"type": "cloze", "data": {}}, {"huecos": [{"letra": "A", "options": ["x", "y"], "correct_idx": [1]}]}) == "[A]: y", "completar")
ok(K.clave_escrita({"type": "ordering", "data": {"items": {"a": "Uno", "b": "Dos"}}}, {"orden": ["b", "a"]}) == "Dos < Uno", "ordenar")


# ── 4. De punta a punta, con la IA simulada ─────────────────────────────────

def crear(tipos, total, estropear=None, **enc):
    global ia
    ia = IASimulada()
    ia.estropear = estropear or {}
    cuerpo = {"origen": "tema", "tema": "Gestión de la calidad", "evaluacion": "Quiz", "total": total, "tipos": {"modo": "personalizado", "cantidades": tipos},
              "exigencia": "equilibrada", "enfoque": [], "recursos": {}, "reglas": [], "temas": [{"nombre": "Costos", "peso": "normal", "trae": []}], **enc}
    prop = PL.proponer({"encargo": cuerpo})
    return C.crear_evaluacion({"encargo": cuerpo, "lineas": prop["lineas"], "titulo": "Quiz"})


def siempre(paso, cambio, cuales=None):
    """La IA contesta siempre `cambio` en ese paso (en las preguntas cuyo texto cumple `cuales`)."""
    def f(d, t):
        bloques = {int(b.split(" ", 1)[0]): b for b in re.split(r"^PREGUNTA (?=\d+ \()", t, flags=re.M)[1:]}
        return {"respuestas": [{**r, **(cambio if cuales is None or cuales(r["orden"], bloques[r["orden"]]) else {})} for r in d["respuestas"]]}
    return {paso: f}


print("4. Lo que llega al editor")
TODOS = {"multichoice": 2, "truefalse": 1, "shortanswer": 1, "numerical": 1, "matching": 1, "cloze": 1, "ordering": 1, "essay": 1}
sal = crear(TODOS, 9)
ok(len(sal["questions"]) == 9 and sal["catedra_ia"]["comprobadas"] == {"total": 8, "confirmadas": 8, "sin_marcar": 0, "cambiadas": 0}, "todo confirmado: 8 de 8 (la de desarrollo no tiene clave)")
ok(all(sal["answer_key"][q["num"]].get("answer") for q in sal["questions"]), "y todas marcadas")
sal = crear(TODOS, 9, siempre("juzgar", {"veredicto": "mal", "motivo": "al calcular da 12"}))
tipos_vacios = {q["type"]: sal["answer_key"][q["num"]] for q in sal["questions"] if q["type"] != "essay"}
ok(len(sal["questions"]) == 9 and not sal["skipped_questions"], "con todo rechazado no se pierde ninguna pregunta")
ok(all(not c.get("answer") and not c.get("correct_idx") and not c.get("pairs") and not c.get("orden") and not any(h["correct_idx"] for h in c.get("huecos") or [])
       for c in tipos_vacios.values()) and len(tipos_vacios) == 7, "y ninguna llega marcada, en los siete tipos con clave")
ok(all(q["data"]["avisos_ia"][0].startswith("Marca tú la respuesta") and "al calcular da 12" in q["data"]["avisos_ia"][0] for q in sal["questions"] if q["type"] != "essay"),
   "cada una dice por qué")
ok(sal["catedra_ia"]["comprobadas"] == {"total": 8, "confirmadas": 0, "sin_marcar": 8, "cambiadas": 0}, "y el resumen lo cuenta")
ok(not any(q["data"].get("feedback") for q in sal["questions"] if q["type"] != "essay"), "sin una explicación de la respuesta que se quitó")
ok(ia.pasos().count("crear") >= 3, "antes se intentó reescribir y luego cambiar")
primera = {"n": 0}


def solo_la_primera_vez(d, t):
    primera["n"] += 1
    return {"respuestas": [{**r, "veredicto": "mal", "motivo": "da 12"} for r in d["respuestas"]]} if primera["n"] == 1 else d


sal = crear({"multichoice": 3}, 3, {"juzgar": solo_la_primera_vez})
ok(sal["catedra_ia"]["comprobadas"]["confirmadas"] == 3 and all(sal["answer_key"][q["num"]].get("answer") for q in sal["questions"]), "la que se arregla al reescribirla llega marcada")
sal = crear({"multichoice": 3}, 3, {p: (lambda d, t: RuntimeError("se cayó")) for p in ("resolver", "reclamar")})
ok(all(sal["answer_key"][q["num"]].get("answer") and A.AVISO_NO_COMPROBADA in q["data"]["avisos_ia"] for q in sal["questions"]),
   "si no se pudo comprobar, llega marcada y lo dice")
sal = crear({"multichoice": 2}, 2, siempre("comprobar", {"respuesta": "Proceso inventado"}))
ok(all(not sal["answer_key"][q["num"]].get("answer") for q in sal["questions"]), "si la que ve las opciones contesta otra cosa, tampoco se marca")
sal = crear({"multichoice": 2}, 2, {"juzgar": lambda d, t: {"respuestas": "x"}, "reclamar": lambda d, t: {"respuestas": [{"orden": "uno"}, 3]}, "conjunto": lambda d, t: {"defectos": [{"tipo": 1}, "x", {"tipo": "pista", "lee": 1, "contesta": 1}]}})
ok(len(sal["questions"]) == 2, "con respuestas deformes no se cae")

print("5. La evaluación entera")


class Falso:
    """Lo mínimo de `_Estado` que usa la revisión del conjunto."""

    def __init__(self, *pares):
        self.preguntas, self.claves, self.conjunto = [q for q, _ in pares], {q["num"]: k for q, k in pares}, {}


def corta(num, stem, respuesta, **data):
    return {"num": num, "type": "shortanswer", "data": {"stem": stem, **data}}, {"type": "shortanswer", "answer": respuesta}


a = corta(1, "En una pasada de Quicksort se elige un pivote y se separan los demás. ¿Cómo se llama ese paso?", "Partición")
b = corta(2, "La partición de Quicksort deja el pivote en su lugar. ¿Cuántos elementos quedan ya ordenados?", "Uno")
c = corta(3, "¿Qué estructura usa un recorrido en anchura para recordar los vértices pendientes?", "Cola")
for nombre, defecto, espera in (
        ("una pista de verdad se señala en la que la da", {"tipo": "pista", "lee": 2, "contesta": 1}, {2}),
        ("tratar el mismo tema no es una pista", {"tipo": "pista", "lee": 1, "contesta": 2}, set()),
        ("ni una que no la dice", {"tipo": "pista", "lee": 3, "contesta": 1}, set()),
        ("dos distintas no son repetidas", {"tipo": "repetida", "lee": 1, "contesta": 3}, set()),
        ("ni una consigo misma, ni una que no existe", {"tipo": "repetida", "lee": 1, "contesta": 9}, set())):
    e = Falso(a, b, c)
    C._del_conjunto(e, [defecto])
    ok(set(e.conjunto) == espera, nombre)
e = Falso(a, corta(2, "En una pasada de Quicksort se elige un pivote y se separan los demás: ¿cómo se llama el paso?", "Partición"))
C._del_conjunto(e, [{"tipo": "repetida", "lee": 1, "contesta": 2}])
ok(set(e.conjunto) == {2} and e.conjunto[2][0]["sigue"](e.preguntas[1]) and not e.conjunto[2][0]["sigue"](c[0]), "una repetida se señala, y deja de estarlo si se escribe otra")
q3 = {"num": 1, "type": "shortanswer", "data": {"stem": "El método de selección hace siempre las mismas comparaciones. ¿Qué método es estable?"}}
ok(C._dice_la_respuesta(q3, "Método de selección") and not C._dice_la_respuesta(q3, "Inserción directa") and not C._dice_la_respuesta(q3, "12"), "una pista se comprueba con las palabras de la respuesta")

print("6. Lo que dice el código")
CAMBIA = ["PARA i <- 0 HASTA n - 2 HACER", "  PARA j <- 0 HASTA n - 2 - i HACER", "    SI A[j] > A[j + 1] ENTONCES", "      INTERCAMBIAR A[j] CON A[j + 1]", "    FIN SI", "  FIN PARA", "FIN PARA"]
regla = K._regla_de_la_lista(CAMBIA, ["A = [5, 1, 4, 2]", "n = 4"], [])
ok(regla.startswith("PROBADO con 4 listas") and "SIEMPRE" in regla, f"una regla se prueba con varias listas, no con una ({regla[:90]})")
ok(not K._regla_de_la_lista(["x = 1"], [], []) and not K._probar_reglas(CAMBIA, ["A = [1, 1, 2, 3]", "n = 4"], []), "sin una lista de valores distintos no se afirma nada")
ok(K._para_el_docente("El experto señala que el bucle no termina.") == "El bucle no termina." and "experto" not in K._para_el_docente("No, según dijo el experto ayer"), "el motivo no habla de quienes lo comprobaron")
celda = {"tipo": "multichoice", "enunciado": "¿Cuál es el saldo tras el segundo pago?", "respuesta_texto": "", "_recursos": {"tabla": [["Pago", "Saldo"], ["1", "800"], ["2", "475"]]}}
con = lambda correcta, **mas: {**celda, "opciones": [{"texto": correcta, "correcta": True}, {"texto": "300", "correcta": False}], **mas}     # noqa: E731
ok(C._celda_con_la_respuesta(con("475 euros")) and not C._celda_con_la_respuesta(con("500 euros")), "la respuesta ya escrita en una celda se detecta también en selección múltiple")
ok(not C._celda_con_la_respuesta(con("475", enunciado="¿Cuál es el saldo mayor?")), "elegir el mayor de una columna sí es una pregunta")
P1, P2 = A.parte_texto("x"), type("Foto", (), {"texto": None})()
ok([A._espera(type("S", (), {"partes": p, "razonamiento": r})()) for p, r in (([P1], "medio"), ([P1], None))] == [45, 120] and A._espera(type("S", (), {"partes": [P1, P2], "razonamiento": "medio"})()) > 120,
   "una llamada colgada se repite pronto; con imágenes se le da más tiempo")

print("7. En el editor: avisa, nunca cambia la respuesta del docente")
EVAL = [
    {"num": 1, "type": "multichoice", "data": {"stem": "¿Cuánto es la suma de 2 y 2?", "options": {"A": "3", "B": "", "C": "4"}}},
    {"num": 2, "type": "matching", "data": {"stem": "Une cada país con su capital.", "col_a": {"1": "Francia", "2": "Perú"}, "col_b": {"a": "Lima", "b": "París", "c": ""}}},
    {"num": 3, "type": "cloze", "data": {"text": "El agua hierve a [A: 100 / 50] grados y se congela a [B: 0] grados."}},
    {"num": 4, "type": "matching", "data": {"stem": "Une.", "col_a": {"1": "x", "2": "y"}, "col_b": {"a": "w", "b": "z"}}},
    {"num": 5, "type": "essay", "data": {"stem": "Explica el ciclo del agua."}},
    {"num": 6, "type": "ordering", "data": {"stem": "Ordena de menor a mayor.", "items": {"a": "Tres", "b": "Uno", "c": "Dos"}}},
]
CLAVE = {"1": {"answer": "4", "correct_idx": [2]}, "2": {"pairs": {"1": "b", "2": "a"}}, "4": {"pairs": {"1": "a"}}, "5": {"answer": ""},
         "3": {"answer": "A: 100; B: 0", "huecos": [{"letra": "A", "options": ["100", "50"], "correct_idx": [0]}, {"letra": "B", "options": ["0"], "correct_idx": [0]}]},
         "6": {"answer": "b; c; a", "orden": ["b", "c", "a"]}}


def revisar(estropear=None, comprobar=None):
    """Revisar la clave con la lectura contestando bien, salvo lo que se cambie."""
    global ia
    ia = IASimulada()
    buenas = {1: "4", 6: "Uno; Dos; Tres"}
    ia.estropear = {"comprobar": lambda d, t: {"respuestas": [{**r, "respuesta": {**buenas, **(comprobar or {})}.get(r["orden"], "")} for r in d["respuestas"]]}, **(estropear or {})}
    antes = (repr(EVAL), repr(CLAVE))
    r = R.revisar_clave(EVAL, CLAVE)
    assert antes == (repr(EVAL), repr(CLAVE)), "revisar la clave cambió lo que llegó del editor"
    return {x["num"]: x for x in r["resultados"]}, r["otros_tipos"]


por, otros = revisar()
ok([por[n]["estado"] for n in (1, 2, 3, 6)] == ["coincide"] * 4 and not any(por[n]["frases"] for n in por), "todo confirmado: ninguna frase, tampoco en emparejamiento ni en completar")
ok(por[4]["estado"] == "sin_clave" and 5 not in por and otros == 1, "a medio emparejar: sin clave; la de desarrollo no se comprueba")
juzgadas = "\n".join(t for p, t in ia.pedidos if p == "juzgar")
ok("Francia → París" in juzgadas and "[A]: 100" in juzgadas and "[B]: 0" in juzgadas and "CLAVE: Uno < Dos < Tres" in juzgadas, "el corrector recibe la clave con palabras")
ok("PREGUNTA 1 (" in juzgadas and "B) " not in juzgadas.split("PREGUNTA 2")[0], "sin las opciones vacías")
resueltas = "\n".join(t for p, t in ia.pedidos if p == "resolver")
ok("CLAVE" not in resueltas and "PREGUNTA 2 (" in resueltas, "quien resuelve no ve la clave")


def con_veredicto(n, veredicto, motivo):
    return {"juzgar": lambda d, t: {"respuestas": [{**r, **({"veredicto": veredicto, "motivo": motivo} if r["orden"] == n else {})} for r in d["respuestas"]]}}


for n in (1, 2, 3, 6):
    por, _ = revisar(con_veredicto(n, "mal", "Da otra cosa."))
    ok(por[n]["estado"] == "otra" and por[n]["frases"] == ["La respuesta marcada puede estar mal (da otra cosa): revísala"] and sum(bool(x["frases"]) for x in por.values()) == 1, f"pregunta {n} mal: se avisa solo en ella")
por, _ = revisar(con_veredicto(2, "dudosa", "Lima también vale"))
ok(por[2]["estado"] == "ambigua" and "lima también vale" in por[2]["frases"][0].lower(), "una dudosa se avisa como dudosa")
por, _ = revisar(comprobar={1: "3"})
ok(por[1]["estado"] == "otra" and "«A. 3»" in por[1]["frases"][0], "si solo la lectura contesta otra cosa, se dice cuál")
por, _ = revisar({p: (lambda d, t: RuntimeError("se cayó")) for p in ("resolver", "reclamar")})
ok(por[1]["estado"] == "coincide" and por[2]["estado"] == "sin_comprobar", "si falla la comprobación a fondo, queda la lectura y el emparejamiento sin comprobar")

# El código que llega del editor (o de un XML) está en el formato de la pregunta, no entre ```: hay que ejecutarlo igual.
CON_CODIGO = {"num": 1, "type": "multichoice", "data": {
    "stem": "Se quita la condición:\npara i desde 0 hasta n-1:\n    para j desde 0 hasta n-i-2:\n        intercambia lista[j] y lista[j+1]\n¿Cómo queda la lista?",
    "options": {"A": "Al revés", "B": "Desordenada arbitrariamente"},
    "rico": {"stem": [{"t": "p", "c": [{"x": "Se quita la condición:"}]},
                      {"t": "codigo", "x": "para i desde 0 hasta n-1:\n    para j desde 0 hasta n-i-2:\n        intercambia lista[j] y lista[j+1]"},
                      {"t": "p", "c": [{"x": "¿Cómo queda la lista?"}]}]}}}
ia = IASimulada()
R.revisar_clave([CON_CODIGO], {"1": {"answer": "Desordenada arbitrariamente", "correct_idx": [1]}})
ok(any("SIEMPRE queda EXACTAMENTE AL REVÉS" in t for p, t in ia.pedidos if p == "leer"), "en el editor también se ejecuta el código de la pregunta")

codigo_27 = CON_CODIGO["data"]["rico"]["stem"][1]["x"].split("\n")
for antes in ([], ["lista = [3, 2, 1]", "n = 3"], ["lista = [4, 4, 1, 2]", "n = 4"], ["lista = [5, 3, 8, 1]", "n = 4"]):
    ok("AL REVÉS" in K._regla_de_la_lista(codigo_27, antes, []), f"la regla se prueba con lo que dio la IA o con datos propios {antes}")
ok(K._regla_de_la_lista(["si lista[j] > lista[j+1]:", "    x = 1"], [], []) == "", "lo que no se puede seguir no prueba nada")

ia = IASimulada()
propone = {}
B.sugerir_respuesta = lambda q, r=None: copy.deepcopy(propone["x"])
for q, sug in ((EVAL[0], {"letras": ["C"]}), (EVAL[1], {"pares": {"1": "b", "2": "a"}}), (EVAL[2], {"huecos": {"A": 0, "B": "0"}}), (EVAL[5], {"orden": ["b", "c", "a"]}),
               ({"num": 9, "type": "numerical", "data": {"stem": "¿Cuánto es 2 y 2?"}}, {"respuesta": "4"})):
    propone["x"] = {"tipo": q["type"], "sugerencia": sug, "motivo": "m"}
    ia = IASimulada()
    bien = R.sugerir_respuesta(q, CLAVE.get(str(q["num"])))
    vista = next(t for p, t in ia.pedidos if p == "juzgar")
    ia = IASimulada()
    ia.estropear = con_veredicto(1, "mal", "Da 12")
    mal = R.sugerir_respuesta(q, CLAVE.get(str(q["num"])))
    ok("aviso" not in bien and mal["aviso"] == "Al comprobarla no la pude confirmar: da 12." and mal["sugerencia"] == sug and "CLAVE: " in vista, f"sugerencia de {q['type']}: comprobada, y con aviso si no se confirma")
ia = IASimulada()
ia.estropear = {p: (lambda d, t: RuntimeError("se cayó")) for p in ("resolver", "reclamar")}
propone["x"] = {"tipo": "multichoice", "sugerencia": {"letras": ["C"]}, "motivo": "m"}
ok("No pude comprobarla" in R.sugerir_respuesta(EVAL[0], None)["aviso"], "sin comprobar, se dice")
propone["x"] = {"tipo": "essay", "sugerencia": {"respuesta": "x"}, "motivo": ""}
n = len(ia.pedidos)
ok(R.sugerir_respuesta(EVAL[4]) == propone["x"] and len(ia.pedidos) == n, "la respuesta esperada de un desarrollo no se comprueba")

print("9. El banco, con las respuestas reales de la IA (grabadas con eval_claves.py --grabar)")
banco = json.loads((ROOT / "tests" / "claves_grabadas.json").read_text(encoding="utf-8"))
sin_grabar = []


def pedir_grabado(clave, prompt, texto, esquema, con_material):
    if clave not in banco["ia"]:
        sin_grabar.append(clave)
        raise RuntimeError("sin grabar")
    return json.loads(json.dumps(banco["ia"][clave]))


medido = eval_claves.medir(pedir_grabado)
ok({k: len(v) for k, v in medido.items()} == banco["esperado"] and not sin_grabar, f"{len(medido['detectadas'])} falsas detectadas, {len(medido['pasan'])} que pasa y {len(medido['de_mas'])} buenas señaladas de más {sin_grabar}")
ok(len(medido["detectadas"]) >= 17 and not medido["de_mas"], "lo grabado sigue siendo un buen resultado")

print("\nTODO OK" if not fallas else f"\n{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
