"""
test_ordenar.py — preguntas de «Ordenar» (3.35): la lectura de la clave, el modelo, el XML de Moodle y su vuelta.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_ordenar.py [semilla]

Sin red.
"""

import itertools
import logging
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import ordenar  # noqa: E402
from config import TYPE_WEIGHTS  # noqa: E402
from importar_xml import importar_xml  # noqa: E402
from modelo import Pregunta, preguntas_desde_dicts  # noqa: E402
from schema_adapter import adapt  # noqa: E402
from validator import partition_questions, validate_questions  # noqa: E402
from xml_builder import RespuestaNoResuelta, build_xml, compute_grades  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    fallas += not cond
    print(("  ok   " if cond else "  FALLA ") + msg)


MITOSIS = ["Telofase", "Profase", "Anafase", "Metafase"]       # lo correcto: Profase, Metafase, Anafase, Telofase = b d c a
BUENO, ABC, NUM, SIN = [1, 3, 2, 0], ["a", "b", "c", "d"], ["1", "2", "3", "4"], [""] * 4

print("1. Una clave que solo se puede leer de una manera")
for clave, rotulos in [
    *[(c, ABC) for c in ("b, d, c, a", "b; d; c; a", "B-D-C-A", "bdca", "BDCA", "b → d → c → a", "b > d > c > a", "b d c a", "b, d, c y a", "b) d) c) a)", "(b) (d) (c) (a)",
                         "b $\\rightarrow$ d $\\rightarrow$ c $\\rightarrow$ a", "Orden correcto: b, d, c, a", "Orden: b-d-c-a", "1-b, 2-d, 3-c, 4-a", "1. b 2. d 3. c 4. a",
                         "1.º b, 2.º d, 3.º c, 4.º a", "1ro b, 2do d, 3ro c, 4to a", "a-4, b-1, c-3, d-2", "a4 b1 c3 d2", "b1, d2, c3, a4", "4, 1, 3, 2", "4-1-3-2")],
    *[(c, r) for r in (ABC, NUM, SIN, None) for c in ("Profase, Metafase, Anafase, Telofase", "profase → metafase → anafase → telofase", "Profase > Metafase > Anafase > Telofase",
                         "Profase-Metafase-Anafase-Telofase", "1. Profase 2. Metafase 3. Anafase 4. Telofase", "1.º Profase, 2.º Metafase, 3.º Anafase, 4.º Telofase", "Profase, Metafase, Anafase y Telofase",
                         "Telofase: 4, Profase: 1, Anafase: 3, Metafase: 2", "4 Telofase, 1 Profase, 3 Anafase, 2 Metafase", "Telofase (4) Profase (1) Anafase (3) Metafase (2)",
                         "Profase\nMetafase\nAnafase\nTelofase", "b) Profase, d) Metafase, c) Anafase, a) Telofase", "primero profase, luego metafase, después anafase, finalmente telofase")],
    ("4, 1, 3, 2", SIN),
]:
    r = ordenar.leer_orden(clave, MITOSIS, rotulos)
    if r.orden != BUENO or r.dudosa:
        ok(False, f"{clave!r} con {rotulos}: {r}")
ok(not fallas, "letras, palabras, lugares y parejas, con cualquier separador")

print("2. Una clave con dos lecturas distintas no se adivina; si coinciden, sirve")
ok(ordenar.leer_orden("2-4-3-1", MITOSIS, NUM) == (None, True), "«2-4-3-1» con los elementos numerados: dudosa")
ok(ordenar.leer_orden("1-2, 2-4, 3-3, 4-1", MITOSIS, NUM) == (None, True), "«1-2, 2-4…» con los elementos numerados: dudosa")
ok(ordenar.leer_orden("4-1-3-2", MITOSIS, None) == (None, True), "sin saber cómo están rotulados: dudosa")
ok(ordenar.leer_orden("2-1-4-3", MITOSIS, NUM).orden == [1, 0, 3, 2], "«2-1-4-3» dice lo mismo de las dos maneras")
ok(ordenar.leer_orden("1, 2, 3", ["2", "1", "3"], ["a", "b", "c"]) == (None, True), "los elementos son números y la clave también")
ok(ordenar.leer_orden("3, 5, 9", ["5", "3", "9"], ["a", "b", "c"]).orden == [1, 0, 2], "«3, 5, 9» son los elementos escritos")

print("3. Lo que no es una clave completa no dice nada")
for clave, rotulos in [("", ABC), ("b, d, c", ABC), ("b, d, c, c", ABC), ("b, d, c, e", ABC), ("b, d, c, a, a", ABC), ("Profase, Metafase", ABC), ("5, 1, 3, 2", ABC), ("0-1-2-3", ABC),
                       ("respuesta abierta", ABC), ("Verdadero", ABC), ("1-a, 2-b", ABC), ("Profase y Metafase van antes que Anafase y Telofase, que ocurren al final del ciclo", ABC),
                       ("b, d, c, a = 4", ABC), ("Telofase 4, Profase 1, Anafase 3, Metafase 7", ABC)]:
    r = ordenar.leer_orden(clave, MITOSIS, rotulos)
    ok(r.orden is None, repr(clave[:50]))
ok(ordenar.leer_orden("Meiosis I, Meiosis II, Mitosis", ["Mitosis", "Meiosis II", "Meiosis I"], None).orden == [2, 1, 0], "un elemento dentro de otro («Meiosis I» y «Meiosis II»)")
ok(ordenar.leer_orden("Lavar, enjuagar, y secar; Guardar", ["Guardar", "Lavar, enjuagar, y secar"], None).orden == [1, 0], "elementos con comas propias")
ok(ordenar.leer_orden("lavar, secar, lavar", ["Lavar", "Secar", "Lavar"], None).orden is None, "elementos repetidos: no se sabe cuál es cuál")

SEMILLA = int(sys.argv[1]) if len(sys.argv) > 1 else 35
az, malas = random.Random(SEMILLA), []
PALABRAS = ["Sembrar", "Regar", "Cosechar", "Abonar", "Vender", "Limpiar el terreno", "Elegir la semilla", "Año 1903", "3 de noviembre", "x = 2", "Fase I", "Fase II", "a", "b"]
for _ in range(20_000):
    n = az.randint(2, 7)
    textos = az.sample(PALABRAS, n)
    orden = az.sample(range(n), n)
    rot = az.choice((list("abcdefg"[:n]), [str(i + 1) for i in range(n)], [""] * n, None))
    sep = az.choice((", ", "; ", " → ", " > ", "\n"))
    forma = az.randrange(4)
    if forma == 0:
        clave = sep.join(textos[i] for i in orden)
    elif forma == 1:
        clave = sep.join(f"{k}. {textos[i]}" for k, i in enumerate(orden, 1))
    elif rot and rot[0]:
        clave = sep.join(rot[i] for i in orden) if forma == 2 else sep.join(f"{k}-{rot[i]}" for k, i in enumerate(orden, 1))
    else:
        lugar = {i: k for k, i in enumerate(orden, 1)}
        clave = sep.join(str(lugar[i]) for i in range(n))
    r = ordenar.leer_orden(clave, textos, rot)
    if r.orden is not None and r.orden != orden:
        malas.append((textos, rot, clave, orden, r.orden))
ok(not malas, f"20 000 claves al azar: ninguna leída con otro orden {malas[:2] or ''} ({len(malas)})")

print("4. De la IA: el orden sale de la clave o de lo que está marcado; nunca de su cuenta")


def de_ia(**k):
    q = {"orden": 1, "tipo": "ordering", "enunciado": "Ordena las fases.", "respuesta_marcada": True, "confianza": "alta", "clave_texto": "",
         "elementos": [{"letra_original": L, "texto": t, "lugar": 0} for L, t in zip(ABC, MITOSIS)], **k}
    qs, clave = adapt({"preguntas": [q]})
    return qs[0], clave[1]


q, c = de_ia(clave_texto="b, d, c, a")
ok(c["orden"] == list("bdca") and c["answer"] == "b; d; c; a" and c["from_key"] and q["data"]["items"] == dict(zip("abcd", MITOSIS)), "clave con letras; los elementos, como en el documento")
q, c = de_ia(elementos=[{"letra_original": "", "texto": f"( ) {t}", "lugar": n} for t, n in zip(MITOSIS, (4, 1, 3, 2))])
ok(c["orden"] == list("bdca") and not c.get("from_key") and q["data"]["items"]["a"] == "Telofase", "el lugar marcado junto a cada elemento, sin su paréntesis")
q, c = de_ia(clave_texto="2-4-3-1", elementos=[{"letra_original": n, "texto": t, "lugar": i} for n, t, i in zip(NUM, MITOSIS, (4, 1, 3, 2))])
ok(c["answer"] == "SIN_RESPUESTA" and "dos maneras" in q["data"]["avisos_ia"][0], "una clave dudosa queda sin respuesta y lo dice, aunque la IA proponga un orden")
q, c = de_ia(respuesta_marcada=False, elementos=[{"letra_original": L, "texto": t, "lugar": n} for L, t, n in zip(ABC, MITOSIS, (4, 1, 3, 2))])
ok(c["answer"] == "SIN_RESPUESTA" and not c.get("orden"), "sin marca en el documento, lo que ordene la IA no cuenta")
for raro in (None, 5, "a, b", [None, 3, "Uno", {"texto": None}], [{"texto": "Uno", "lugar": "x"}, {"texto": "Dos", "lugar": float("nan")}], [{"texto": "Uno", "lugar": 1}, {"texto": "Dos", "lugar": 1}]):
    q, c = de_ia(elementos=raro)
    ok(c["answer"] == "SIN_RESPUESTA" or q["type"] == "essay" and "no trae los elementos" in q["data"]["avisos_ia"][0], f"una respuesta deforme no rompe nada: {str(raro)[:45]}")

print("5. Validación")


def pregunta(items, orden, **data):
    letras = ordenar.LETRAS[:len(items)]
    return ([{"num": 1, "type": "ordering", "data": {"stem": "Ordena.", "items": dict(zip(letras, items)), **data}}],
            {1: {"type": "ordering", "answer": "; ".join(orden), "orden": list(orden)}})


ok(validate_questions(*pregunta(MITOSIS, "bdca")).is_valid, "una pregunta completa vale")
for nombre, (qs, clave), dice in (("un solo elemento", pregunta(["Uno"], "a"), "al menos 2"), ("un elemento vacío", pregunta(["Uno", " ", "Tres"], "abc"), "no tiene texto"),
                                  ("dos iguales", pregunta(["Lavar", "Secar", "lavar "], "abc"), "repite el elemento"), ("orden a medias", pregunta(MITOSIS, "bd"), "no dice el orden"),
                                  ("orden con una letra de más", pregunta(MITOSIS, "bdcaa"), "no dice el orden")):
    e = validate_questions(qs, clave).errors
    ok(len(e) == 1 and dice in e[0], f"{nombre}: {e}")
qs, _ = pregunta(MITOSIS, "bdca")
v, o = partition_questions(qs, {1: {"type": "ordering", "answer": "SIN_RESPUESTA"}})
ok(not v and o[0].get("recoverable_data"), "sin respuesta: se puede completar en el editor")
for qs, clave in (pregunta(MITOSIS, "bdca", feedback="Sí", page=3, rico={"items": {}}), pregunta(MITOSIS, "bdca")):
    ok(Pregunta.desde_dict(qs[0]).a_dict() == qs[0] and preguntas_desde_dicts(qs, clave)[0].clave_a_dict() == clave[1], "ida y vuelta exacta por el modelo")
ok(preguntas_desde_dicts(qs, {1: {"type": "ordering", "answer": "b; d; c; a"}})[0].en_orden() == list("bdca"), "sin `orden` (un historial), se lee de la clave escrita")

print("6. El XML y su vuelta")
RICO = {"items": {"a": [{"t": "p", "c": [{"x": "Telo", "m": ["b"]}, {"x": "fase"}]}]}}
qs, clave = pregunta(["Telofase", "\\(x^2\\) < 3 & más", "O'Higgins «sí»", "for i in x:\n    y"], "bdca", rico=RICO, feedback="Porque sí.")
xml, stats = build_xml(qs, clave, grades={"ordering": 2.5})
ok(stats.ordering == 1 and stats.total == 1 and stats.puntos_total == 2.5, "cuenta en el resumen y en el total de puntos")
ok(xml.count("<answer ") == 4 and "<shownumcorrect>1</shownumcorrect>" in xml and xml.index("x^2") < xml.index("for i") < xml.index("Higgins") < xml.index("<strong>Telo"), "los elementos van en su orden correcto")
r = importar_xml(xml.encode())
q, c = r["questions"][0], r["answer_key"][1]
ok([q["data"]["items"][L] for L in c["orden"]] == ["\\(x^2\\) < 3 & más", "for i in x:\n    y", "O'Higgins «sí»", "Telofase"] and q["points"] == 2.5 and not r["completeness_notice"], "al abrirlo vuelven los mismos textos, en su orden")
ok(q["data"]["rico"]["items"][c["orden"][3]][0]["c"][0]["m"] == ["b"] and q["data"]["feedback"] == "Porque sí.", "con su formato y su retroalimentación")
ok(build_xml(r["questions"], r["answer_key"], grades={"ordering": 2.5})[0].split("</question>", 1)[1] == xml.split("</question>", 1)[1], "y el segundo XML es idéntico al primero")
try:
    build_xml(qs, {1: {"type": "ordering", "answer": ""}})
    ok(False, "sin orden no se escribe un XML")
except RespuestaNoResuelta:
    ok(True, "sin orden no se escribe un XML")
raro = xml.replace("ABSOLUTE_POSITION", "RELATIVE_TO_CORRECT").replace(">ALL<", ">RANDOM<").replace("VERTICAL", "HORIZONTAL")
ok(all(t in importar_xml(raro.encode())["completeness_notice"] for t in ("de otra forma", "solo algunos", "horizontal")), "lo que no se conserva de Moodle se avisa")
muchos, cl = pregunta([f"Paso {i}" for i in range(26)], ordenar.LETRAS)
ok(len(importar_xml(build_xml(muchos, cl)[0].encode())["questions"][0]["data"]["items"]) == 26, "26 elementos se conservan")

print("7. Los puntos")
ok(TYPE_WEIGHTS["ordering"] == 3, "pesa como un emparejamiento")
mezcla = [{"type": t} for t in ("multichoice", "multichoice", "cloze", "essay", "ordering")]
g = compute_grades(mezcla, 26)
ok(g["ordering"] == 6 and round(sum(g[q["type"]] for q in mezcla), 6) == 26, "entra en el reparto y el total cuadra")
ok(compute_grades(mezcla[:4], 20) == {**compute_grades(mezcla[:4], 20), "multichoice": 4.0, "cloze": 6.0}, "sin preguntas de ordenar, las demás valen lo de siempre")

print("8. Cómo se le presenta al estudiante")
mal = 0
for n in range(2, 7):
    letras = list(ordenar.LETRAS[:n])
    for orden in itertools.permutations(letras):
        for azar in (None, random.Random(1), random.Random(2)):
            visto = ordenar.para_mostrar(letras, orden, azar)
            mal += sorted(visto) != letras or visto == list(orden) or (n > 2 and visto == list(orden)[::-1])
ok(not mal, "nunca en el orden correcto ni en el inverso, con cualquiera de los 872 órdenes posibles")
ok(ordenar.para_mostrar(list("abcd"), list("bdca")) == list("abcd"), "sin mezclar, como estaban en el documento")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
