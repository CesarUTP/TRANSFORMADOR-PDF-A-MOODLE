"""
test_ordenar_cato.py — «Ordenar» con Cato y con las ayudas del editor (3.35), con una IA simulada: crear, comprobar, sugerir la
respuesta, revisar la clave, pasar de un tipo a otro y «Dame otra». Lo que se cuida: los elementos se le muestran REVUELTOS a quien
los contesta, nunca salen en su orden correcto y una respuesta a medias no se aplica.

Uso:  backend/venv/bin/python tests/test_ordenar_cato.py
"""

import copy
import os
import random
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ / "tests")]
os.environ.setdefault("PYTHONUTF8", "1")

import asistente_ia as A
import ayuda_ia as Y
import cato_crear as C
import cato_editor as E
import cato_plan as PL
import ia_prompts as P
import ia_simulada
import ordenar
import revision_ia as R
from fastapi import HTTPException
from ia_simulada import ETAPAS, IASimulada
from xml_builder import build_xml

fallas = 0
ia = IASimulada()
ia_simulada.activar(lambda: ia)


def ok(cond, msg):
    global fallas
    fallas += not cond
    print(f"  {'ok   ' if cond else 'FALLA'} {msg}")


def error(fn, *a):
    try:
        fn(*a)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    return 200, ""


def nueva(**estropear):
    global ia
    ia = IASimulada()
    ia.estropear = estropear
    return ia


ENC = {"origen": "tema", "tema": "Logística", "evaluacion": "Quiz", "total": 4, "exigencia": "equilibrada", "enfoque": [], "recursos": {}, "reglas": [],
       "tipos": {"modo": "personalizado", "cantidades": {"ordering": 3, "multichoice": 1}}, "temas": [{"nombre": "Pedidos", "peso": "normal", "trae": []}]}


def crear(**mas):
    enc = {**ENC, **mas}
    prop = PL.proponer({"encargo": enc})
    return prop, C.crear_evaluacion({"encargo": enc, "lineas": prop["lineas"], "titulo": "Quiz"})


def de_ordenar(r):
    return [(q, r["answer_key"].get(q["num"]) or r["answer_key"].get(str(q["num"]))) for q in r["questions"] if q["type"] == "ordering"]


def leidos(q, k):
    return [q["data"]["items"][x] for x in k["orden"]]


print("1. Crear")
nueva()
prop, r = crear()
hechas = de_ordenar(r)
ok(len(hechas) == 3 and all([t.split()[0] for t in leidos(q, k)] == list(ETAPAS) for q, k in hechas), "las tres, con sus elementos en el orden correcto en la clave")
ok(all(list(q["data"]["items"].values()) != leidos(q, k) for q, k in hechas), "guardados revueltos, nunca en su orden")
ok(all(not q["data"].get("avisos_ia") for q, _ in hechas), f"sin avisos {[q['data'].get('avisos_ia') for q, _ in hechas]}")
xml = build_xml(copy.deepcopy(r["questions"]), copy.deepcopy(r["answer_key"]), "Quiz")[0]
ok('type="ordering"' in xml, "va al Moodle XML")
plan = next(t for p, t in ia.pedidos if p == "crear")
ok("hasta 5 elementos" in plan, "el plan dice cuántos elementos")
pide = next(t for p, t in ia.pedidos if p == "comprobar")
q1 = next(b for b in pide.split("PREGUNTA ") if "(ordenar" in b)
ok("desordenados" in q1 and [ln.split(") ")[1].split()[0] for ln in q1.splitlines() if ") " in ln and "el pedido" in ln and ln.startswith("  ")] != list(ETAPAS), "la comprobación los recibe revueltos")
ok(not any(t in A.reparto_por_tipo(A.normalizar_encargo({**ENC, "total": n, "tipos": {"modo": m}})) for n in (5, 20, 60) for m in ("mezcla", "complementar") for t in ("ordering",)),
   "no entra sola en la mezcla: solo si se pide")
ok(A.normalizar_encargo({**ENC, "detalles": {"ordering_elementos": 8}})["detalles"]["ordering_elementos"] == 8
   and A.minutos_por_pregunta("ordering", {"ordering_elementos": 4}) == 2.1, "de 3 a 8 elementos, y el tiempo según cuántos son")


def con(cambio):
    """La IA escribe mal las de ordenar, también al repararlas."""
    def f(datos, _):
        for q in datos["preguntas"]:
            if q["tipo"] == "ordering":
                cambio(q)
        return datos
    nueva(crear=f)
    return de_ordenar(crear()[1])


print("2. Lo que la IA hace mal")
for nombre, cambio, bien in (
        ("«1. …», «Paso 2: …»: se quita el número", lambda q: q.update(elementos=[f"{i}. {x}" for i, x in enumerate(q["elementos"], 1)]), None),
        ("de más: se quedan las primeras", lambda q: q["elementos"].append("Archivar el pedido"), None),
        ("de menos: una secuencia tiene los que tiene", lambda q: q["elementos"].pop(), None),
        ("solo dos: se avisa", lambda q: q.update(elementos=q["elementos"][:2]), "muy pocos elementos"),
        ("«Por último…»: se avisa", lambda q: q["elementos"].__setitem__(4, "Por último, cobrar el pedido"), "ya dice su lugar"),
        ("«Luego…»: se avisa", lambda q: q["elementos"].__setitem__(1, "Luego se prepara el pedido"), "ya dice su lugar"),
        ("números que no van en orden: se avisa", lambda q: q.update(elementos=["3", "18", "25", "7", "100"]), "no van de menor a mayor"),
        ("números en orden: nada", lambda q: q.update(elementos=["100", "25", "18", "7", "3"]), None),
        ("«0.75» y «3/4»: se avisa", lambda q: q.update(elementos=["0.2", "0.75", "3/4", "0.9"]), "valen lo mismo"),
        ("operaciones en orden: nada", lambda q: q.update(elementos=["\\(1/3 \\cdot 2/5\\)", "5/6 - 1/4", "1/2 + 1/4", "3/4 ÷ 1/2"]), None),
        ("notación científica al revés de lo que pide: se avisa", lambda q: q.update(enunciado="Ordena de mayor a menor.", elementos=["\\(4 \\cdot 10^{-3}\\)", "2 x 10^2", "1500"]), "al revés de lo que pide"),
        ("fechas y textos con números: nada", lambda q: q.update(elementos=["12/10/1492", "3/11/1903", "15 de agosto de 1914"]), None),
        ("la instrucción escrita dos veces: queda una", lambda q: q.update(enunciado="Ordena los números.", pregunta="Ordena los números de menor a mayor.", elementos=["1", "2", "3"]), None),
        ("el enunciado los nombra en su orden: se avisa", lambda q: q.update(enunciado="Ordena: " + ", ".join(q["elementos"])), "ya nombra los elementos")):
    hechas = con(cambio)
    avisos = [a for q, _ in hechas for a in q["data"].get("avisos_ia") or [] if not a.startswith("Otra lectura")]
    ok(len(hechas) == 3 and (any(bien in a for a in avisos) if bien else not avisos), f"{nombre} {avisos[:1] if not bien and avisos else ''}")
    ok(all(q["data"]["stem"].lower().count("orden") <= 1 for q, _ in hechas), "   …con una sola instrucción")
    ok(all(list(q["data"]["items"].values()) != leidos(q, k) for q, k in hechas if k.get("orden")), "   …y nunca en su orden a la vista")
hechas = con(lambda q: q.update(elementos=["4.2 \\times 10^{-4}", "\\frac{1}{2}", "2.5"]))
ok(all(leidos(q, k) == ["\\(4.2 \\times 10^{-4}\\)", "\\(\\frac{1}{2}\\)", "2.5"] for q, k in hechas), "un valor en LaTeX sin delimitar sale como fórmula")
hechas = con(lambda q: q.update(elementos=[f"Paso {i}: {x.lower()}" for i, x in enumerate(q["elementos"], 1)]))
ok(all(leidos(q, k)[0].startswith("Registrar") for q, k in hechas), "«Paso 1: registrar» queda «Registrar»")
nueva(crear=lambda d, t: {"preguntas": [{**q, "elementos": q["elementos"][:4] + q["elementos"][:1]} for q in d["preguntas"]]})
r = crear()[1]
ok(not de_ordenar(r) and len(r["skipped_questions"]) == 3 and all("repite el elemento" in x["reasons"][0] and x["recoverable_data"] for x in r["skipped_questions"]),
   "repetidos: queda en «no incluidas», con el motivo y sus datos")
for basura in (None, "x", [], [1, 2, None], [{"texto": "a"}], [["a"], "b"], {"a": 1}, ["", " "]):
    con(lambda q: q.update(elementos=basura))
ok(True, "con respuestas deformes no se cae")

print("3. La comprobación")
al_reves = lambda d, t: {"respuestas": [{**x, "respuesta": ", ".join(reversed(x["respuesta"].split(", ")))} for x in d["respuestas"]]}  # noqa: E731
nueva(comprobar=al_reves)
r = crear()[1]
ok(all(any(a.startswith("Marca tú") for a in q["data"]["avisos_ia"]) and not k.get("orden") for q, k in de_ordenar(r)), "si otra lectura da otro orden, llega sin orden confirmado y se dice")
nueva(comprobar=lambda d, t: {"respuestas": [{**x, "ambigua": True, "motivo": "dos pasos se pueden intercambiar"} for x in d["respuestas"]]})
ok(all(A.AVISO_AMBIGUA in q["data"]["avisos_ia"] for q, _ in de_ordenar(crear()[1])), "dos elementos que se pueden intercambiar: se avisa")
rng, malas = random.Random(35), 0
for _ in range(2000):
    n = rng.randint(2, 12)
    items = {ordenar.LETRAS[i]: f"Elemento {rng.randint(1, 10**6)} {i}" for i in range(n)}
    orden = rng.sample(list(items), n)
    como = ordenar.para_preguntar(items)
    dicho = [ordenar.LETRAS[como.index(k)].upper() for k in orden]
    escrita = rng.choice([", ".join, " → ".join, "; ".join, "".join])(dicho) if n <= 12 else ", ".join(dicho)
    q = {"type": "ordering", "num": 1, "data": {"stem": "x", "items": items}}
    otro = orden[1:] + orden[:1]
    malas += not A.coincide_clave(q, {"orden": orden}, escrita) or A.coincide_clave(q, {"orden": otro}, escrita)
ok(malas == 0, f"2 000 respuestas al azar: coincide solo con su orden ({malas} mal)")

print("4. «Sugerir respuesta»")
CICLO = {"stem": "Ordena las etapas, desde el mar.", "items": {"a": "Evaporación", "b": "Condensación", "c": "Precipitación", "d": "Escorrentía"}}
Q = {"type": "ordering", "num": 1, "data": CICLO}
texto = Y._texto_sugerir(Q, {"orden": ["a", "b", "c", "d"], "answer": "a; b; c; d"})
como = ordenar.para_preguntar(CICLO["items"])
letra = {k: ordenar.LETRAS[i].upper() for i, k in enumerate(como)}
bien = ", ".join(letra[k] for k in "abcd")
ok("a; b" not in texto and texto.index(CICLO["items"][como[0]]) < texto.index(CICLO["items"][como[1]]) and como != list("abcd"), "la IA no ve la respuesta que hay ni el lugar que ocupan")
leer = lambda t: Y.interpretar_sugerencia(f"RESPUESTA: {t}\nMOTIVO: es el ciclo.", Q)  # noqa: E731
ok(leer(bien) == {"tipo": "ordering", "sugerencia": {"orden": list("abcd")}, "motivo": "es el ciclo."}, "el orden, con las letras del editor")
ok(leer("Evaporación → Condensación → Precipitación → Escorrentía")["sugerencia"]["orden"] == list("abcd"), "también si escribe los elementos")
for malo in ("A, B, C", "A, A, B, C", "Z, B, C, A", "Evaporación"):
    try:
        leer(malo)
        ok(False, f"«{malo}» no vale")
    except ValueError:
        ok(True, f"«{malo}» no vale")
ok(error(leer, "NO_SE")[0] == 422, "«no sé» se dice")
ok(error(Y._comprobar_que_se_puede, {"type": "ordering", "data": {"stem": "x", "items": {"a": "uno", "b": ""}}}, None)[0] == 422, "si falta un elemento, se pide antes")
t = Y.texto_pregunta(Q, {"orden": ["d", "c", "b", "a"]})
ok("1. Escorrentía" in t and "4. Evaporación" in t and "SIN_RESPUESTA" not in Y.texto_pregunta(Q, {"answer": "SIN_RESPUESTA"}), "para la retroalimentación, van en su orden")

print("5. «Revisar la clave»")
ciclo = {"num": 1, "type": "ordering", "data": CICLO}
for nombre, clave, contesta, estado in (("coincide", "a; b; c; d", bien, "coincide"), ("no coincide", "b; a; c; d", bien, "otra"), ("sin confirmar", "SIN_RESPUESTA", bien, None)):
    nueva(comprobar=lambda d, t: {"respuestas": [{"orden": 1, "pasos": "", "respuesta": contesta, "ambigua": False, "motivo": "", "otras_defendibles": [], "no_cumple": [], "apoyo": "", "nivel": "recordar"}]})
    if estado is None:
        ok(error(R.revisar_clave, [ciclo], {"1": {"answer": clave}})[0] == 422, "sin orden confirmado, no hay clave que revisar")
        continue
    x = R.revisar_clave([ciclo], {"1": {"answer": clave, "orden": clave.split("; ")}})["resultados"][0]
    ok(x["estado"] == estado and (estado == "coincide" or "Evaporación → Condensación" in x["frases"][0]), f"{nombre} {x['frases']}")

print("6. Pasar de un tipo a otro y «Dame otra»")


def otra(tipo, **campos):
    return lambda d, t: {"preguntas": [{**ia_simulada.VACIA, "orden": 1, "tipo": tipo, "tema": "Agua", "nivel": "comprender", **campos}]}


mc = {"type": "multichoice", "num": 1, "data": {"stem": "¿Qué sigue a la evaporación?", "options": {"A": "Condensación", "B": "Lluvia"}}}
nueva(crear=otra("ordering", enunciado="Ordena las etapas del ciclo del agua, desde el mar.", elementos=list(CICLO["items"].values())))
x = R.cambiar_tipo(mc, {"answer": "Condensación"}, "ordering")
ok([x["pregunta"]["data"]["items"][k] for k in x["respuesta"]["orden"]] == list(CICLO["items"].values()), "de selección múltiple a ordenar")
nueva(crear=otra("ordering", enunciado="Ordena."))
ok(error(R.cambiar_tipo, mc, {"answer": "Condensación"}, "ordering")[0] == 422, "si no hay secuencia, lo dice y no inventa una")
nueva(crear=otra("truefalse", enunciado="La condensación sigue a la evaporación.", respuesta_texto="Verdadero"))
ok(R.cambiar_tipo(Q, {"orden": list("abcd")}, "truefalse")["respuesta"]["answer"] == "Verdadero" and "4. Escorrentía" in ia.pedidos[0][1], "de ordenar a otro tipo, con su orden correcto")
nueva()
x = E.otra_pregunta({"pregunta": Q, "respuesta": {"orden": list("abcd"), "answer": "a; b; c; d"}, "pedido": {}, "base": {}, "otras": []})
ok(x["pregunta"]["type"] == "ordering" and len(x["pregunta"]["data"]["items"]) == 4 and len(x["respuesta"].get("orden") or []) == 4, "«Dame otra» trae tantos elementos como la original")
ok(PL.nivel_vecino("ordering", "aplicar", "mas") is None and "ordering" in P._TIPOS_ENUM, "su nivel llega hasta aplicar")

print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
