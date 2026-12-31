"""
test_cotejo.py — Si la IA pierde, inventa o cambia algo del documento, el docente se entera (3.29).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_cotejo.py

`cotejo.py` compara cada pregunta con el documento. Aquí la IA se equivoca a propósito (se salta preguntas, junta dos,
pierde una opción, cambia 1969 por 1968…) y tiene que salir en «Revisar» o entre las no incluidas; y con las referencias
revisadas de `samples/golden/` (725 preguntas bien convertidas) no puede haber ni un aviso. Sin red ni clave.
"""

import json
import random
import sys

from banco_lectura import (EXAMEN, ROOT, convertir, payload, pdf, pdf_con_imagenes, respuestas, txt, word, word_con_imagenes,
                           word_mixto)

import cotejo
import pipeline
from extractor import extract_pages_enriched_and_tables

fallas = 0


def check(nombre, ok, detalle=""):
    global fallas
    fallas += not ok
    print(f"  [{'ok ' if ok else 'MAL'}] {nombre}" + (f" → {detalle}" if not ok else ""))


def omitir(*numeros):
    def f(p):
        p["preguntas"] = [q for q in p["preguntas"] if q["orden"] not in numeros]
        for i, q in enumerate(p["preguntas"], 1):
            q["orden"] = i
    return f


def cambiar(i, **campos):
    return lambda p: p["preguntas"][i - 1].update(campos)


def opcion(i, j, texto):
    def f(p):
        p["preguntas"][i - 1]["opciones"][j]["texto"] = texto
    return f


def juntar(p):
    a, b = p["preguntas"][3], p["preguntas"][4]
    a["enunciado"] += " " + b["enunciado"]
    a["opciones"] += b["opciones"]
    del p["preguntas"][4]


def cruzar(p):
    a, b = p["preguntas"][0], p["preguntas"][2]
    a["opciones"], b["opciones"] = b["opciones"], a["opciones"]


def repetir(p):
    p["preguntas"].insert(5, json.loads(json.dumps(p["preguntas"][2])))


def reordenar(p):
    for q in p["preguntas"]:
        random.Random(3).shuffle(q["opciones"])


def de_mas(p):
    p["preguntas"][2]["opciones"].append({"letra_original": "e", "texto": "Ninguna de las anteriores", "correcta": False})


# qué hace la IA → (cambio, {número de la pregunta: lo que dice su aviso}, números que salen como no incluidos)
CASOS = {
    "transcribe bien": (lambda p: None, {}, []),
    "ordena las opciones de otra forma": (reordenar, {}, []),
    "se salta una": (omitir(7), {}, [7]),
    "se salta la última": (omitir(12), {}, [12]),
    "se salta cuatro": (omitir(3, 4, 7, 10), {}, [3, 4, 7, 10]),
    "se salta la mitad": (omitir(1, 2, 3, 8, 9, 10), {}, [1, 2, 3, 8, 9, 10]),
    "junta dos": (juntar, {4: "Junta dos preguntas de tu documento (la 4 y la 5)"}, []),
    "pierde una opción": (lambda p: p["preguntas"][2]["opciones"].pop(1), {3: "Le falta una opción de tu documento: «Cinco»"}, []),
    "agrega una opción": (de_mas, {3: "«Ninguna de las anteriores» no es una de sus opciones"}, []),
    "cambia una cifra": (opcion(11, 2, "1968"), {11: "allá es «1969» y aquí «1968»"}, []),
    "traduce una opción": (opcion(4, 3, "Heart"), {4: "allá es «Corazón» y aquí «Heart»"}, []),
    "traduce el enunciado": (cambiar(1, enunciado="Which is the largest planet of the solar system?"), {1: "enunciado"}, []),
    "corta el enunciado": (cambiar(5, enunciado="¿En qué unidad se mide la resistencia eléctrica?"), {5: "Al enunciado le falta una parte"}, []),
    "cambia una palabra": (cambiar(9, enunciado=EXAMEN[8][0].replace("correcta", "incorrecta")), {9: "«incorrecta»"}, []),
    "cruza las opciones de dos": (cruzar, {1: "Sus opciones no son las que tiene", 3: "Sus opciones no son las que tiene"}, []),
    "repite una": (repetir, {4: "Está repetida"}, []),
    "la pasa a respuesta corta": (cambiar(6, tipo="shortanswer", opciones=[], respuesta_texto="Barómetro"), {6: "tiene opciones"}, []),
}
print("La IA se equivoca: se dice en su pregunta, y solo en ella")
DOCUMENTOS = {"Word": (word(), "a.docx"), "TXT": (txt().encode(), "a.txt"), "PDF": (pdf(columnas=2), "a.pdf")}
for nombre, (cambio, avisos, faltan) in CASOS.items():
    for formato, (raw, archivo) in DOCUMENTOS.items():
        p = payload()
        cambio(p)
        r, _ = convertir(raw, archivo, p)
        hay = {q["num"]: " | ".join(q["data"]["avisos_ia"]) for q in r["questions"] if q["data"].get("avisos_ia")}
        fuera = [o["num"] for o in r["skipped_questions"]]
        check(f"{formato}: {nombre}", set(hay) == set(avisos) and all(t in hay[n] for n, t in avisos.items()) and fuera == faltan,
              f"{hay} no incluidas {fuera}")

print("Una omitida se puede agregar tal cual, y primero se le vuelve a pedir a la IA")
r, _ = convertir(*DOCUMENTOS["Word"], respuesta=(lambda p: (omitir(7)(p), p)[1])(payload()))
o = r["skipped_questions"][0]
check("lleva su enunciado, sus opciones y su lugar", o["recoverable_data"] == {"stem": EXAMEN[6][0], "options": dict(zip("ABCD", EXAMEN[6][1]))}
      and o["despues_de"] == 6 and o["type"] == "multichoice", o)
pedidos = []


def la_devuelve(fragmentos, *_a, **_k):
    pedidos.append(fragmentos)
    return [{**payload()["preguntas"][n - 1], "orden": k} for k, n in enumerate((3, 7), 1)]


pipeline.extract_missing = la_devuelve
p = payload()
omitir(3, 7)(p)
r, _ = convertir(*DOCUMENTOS["TXT"], respuesta=p)
pipeline.extract_missing = lambda *a, **k: []
check("las recupera en su lugar", [q["data"]["stem"] for q in r["questions"]] == [e for e, _o, _c in EXAMEN] and not r["skipped_questions"])
check("solo pide las que faltan", len(pedidos) == 1 and len(pedidos[0]) == 2 and EXAMEN[2][0] in pedidos[0][0] and "Mercurio metálico" in pedidos[0][1], pedidos)

COD = "\n# Una lista\nnumeros = 1, 2\nif x in numeros:\n    print(x)"
for nombre, enunciado, fragmento, queda in (
        ("el código de otra pregunta se quita", "Del siguiente código, ¿cuál es el resultado?" + COD, "22. Del siguiente código, ¿cuál es el resultado?", "Del siguiente código, ¿cuál es el resultado?"),
        ("con opciones", "¿Qué imprime?" + COD, "3) ¿Qué imprime?\na) uno\nb) dos", "¿Qué imprime?"),
        ("el que sí está en el fragmento se queda", "¿Qué imprime?" + COD, "3) ¿Qué imprime?" + COD, None),
        ("una fórmula escrita en LaTeX se queda", "Halle el valor de\n\\(\\frac{x}{2}\\)\nsi x es 4 unidades", "Halle el valor de\nx/2\nsi x es 4 unidades", None),
        ("la fórmula del final también", "Resuelva\n\\(\\sqrt{x}\\)", "5. Resuelva\n√x = 3 más dos por la integral", None)):
    n = {"enunciado": enunciado, "opciones": [{"texto": "uno"}, {"texto": "dos"}]}
    pipeline._sin_anadidos(n, fragmento)
    check(f"una recuperada: {nombre}", n["enunciado"] == (queda or enunciado), n["enunciado"])

for quita in ((1, 2, 3), (5, 6, 7), (11, 12), (1, 6, 7, 12)):
    pipeline.extract_missing = lambda f, *a, _q=quita, **k: [{**payload()["preguntas"][n - 1], "orden": i} for i, n in enumerate(_q, 1)]
    p = payload()
    omitir(*quita)(p)
    orden = [q["data"]["stem"] for q in convertir(*DOCUMENTOS["Word"], respuesta=p)[0]["questions"]]
    check(f"varias seguidas quedan en su orden: {quita}", orden == [e for e, _o, _c in EXAMEN])
pipeline.extract_missing = lambda *a, **k: []
p = payload()
omitir(1, 2)(p)
check("las primeras dicen que van al principio", [o["despues_de"] for o in convertir(*DOCUMENTOS["Word"], respuesta=p)[0]["skipped_questions"]] == [0, 0])

raw, bien = word_mixto()
for nombre, cambio in {"": lambda p: None, " (con las columnas cambiadas de lado)": lambda p: p["preguntas"][1].update(
        items_izquierda=p["preguntas"][1]["items_derecha"], items_derecha=p["preguntas"][1]["items_izquierda"])}.items():
    p = json.loads(json.dumps(bien))
    cambio(p)
    pedidos.clear()
    pipeline.extract_missing = lambda f, *a, **k: pedidos.append(f) or []
    r, _ = convertir(raw, "a.docx", p)
    check(f"un emparejamiento y un «Completar» que sí vinieron no se piden otra vez{nombre}",
          not pedidos and not r["skipped_questions"] and len(r["questions"]) == 3, (pedidos, r["skipped_questions"]))
    check(f"y cada figura queda en su pregunta, también la del «Completar»{nombre}",
          [len(q["data"].get("images", [])) for q in r["questions"]] == [1, 0, 1],
          [len(q["data"].get("images", [])) for q in r["questions"]])
pipeline.extract_missing = lambda *a, **k: []

print("Con figuras, la IA contesta lo que nadie marcó: sin marca no hay respuesta")
inventa = payload()
for q, (_e, _o, c) in zip(inventa["preguntas"], EXAMEN):
    q["respuesta_marcada"] = q["opciones"][c]["correcta"] = True
for nombre, raw, archivo, esperado in (
        ("Word sin marcas", word_con_imagenes("una pregunta por fila"), "a.docx", (0, 0, 12)),
        ("PDF sin marcas", pdf_con_imagenes(1, "encima"), "a.pdf", (0, 0, 12)),
        ("PDF a 2 columnas sin marcas", pdf_con_imagenes(2, "al lado"), "a.pdf", (0, 0, 12)),
        ("PDF con chulos dibujados: se respetan", pdf_con_imagenes(1, "encima", chulos=True), "a.pdf", (12, 0, 0)),
        ("PDF que las dice al final a su manera: se respetan",
         pdf_con_imagenes(1, "encima", final="Las correctas son Júpiter, el dióxido de carbono, seis…"), "a.pdf", (12, 0, 0))):
    r, _ = convertir(raw, archivo, json.loads(json.dumps(inventa)))
    check(nombre, respuestas(r) == esperado and len(r["questions"]) == 12, respuestas(r))

print("Referencias revisadas: ningún aviso de más")
total = 0
for f in sorted((ROOT / "samples" / "golden").glob("[sx]*.expected.json")):
    g = json.loads(f.read_text(encoding="utf-8"))
    documento = ROOT / "samples" / g["file"]
    if not g["questions"] or not documento.exists():
        continue
    paginas = extract_pages_enriched_and_tables(documento.read_bytes())[0]
    preguntas = []
    for i, q in enumerate(g["questions"], 1):
        d = {k: v for k, v in q.items() if k != "type"}
        if isinstance(d.get("options"), list):
            d["options"] = {chr(65 + k): t if isinstance(t, str) else t.get("text") for k, t in enumerate(d["options"])}
        if q.get("pairs"):
            d["col_a"] = {str(k): x[0] for k, x in enumerate(q["pairs"])}
            d["col_b"] = {str(k): x[1] for k, x in enumerate(q["pairs"])}
        preguntas.append({"num": i, "type": q["type"], "data": d})
    total += len(preguntas)
    n = cotejo.revisar(preguntas, paginas)
    faltan = [x["bloque"].texto()[:60] for x in cotejo.omitidas(preguntas, cotejo.leer_bloques(paginas))]
    if n or faltan:
        check(f.stem, False, [(q["data"].get("stem", "")[:40], q["data"]["avisos_ia"]) for q in preguntas if q["data"].get("avisos_ia")] + faltan)
check(f"{total} preguntas sin avisos", total > 600, total)

print("Al azar: nunca rompe la conversión")
azar = random.Random(7)
trozos = ["1.", "2)", "a)", "b)", "c)", "¿", "?", "⟦rojo⟧", "⟦/rojo⟧", "[Tabla]", "[/Tabla]", "|", "\n", "\n\n", " ", "x", "999.", "(", "/", "\ud83d", "Pregunta"]
try:
    for _ in range(1500):
        texto = "".join(azar.choice(trozos) for _ in range(azar.randint(0, 80)))
        qs = [{"num": k, "type": azar.choice(["multichoice", "essay", "matching", "cloze", "raro"]),
               "data": azar.choice([{}, {"stem": None}, {"stem": texto, "options": {"A": None, "B": 3}}, {"col_a": ["x"], "col_b": None},
                                    {"text": texto, "options": []}])} for k in range(1, 5)]
        cotejo.revisar(qs, [texto, texto])
        for o in cotejo.omitidas(qs, cotejo.leer_bloques([texto])):
            cotejo.a_no_incluida(o)
    check("1 500 documentos sin sentido", True)
except Exception as exc:  # noqa: BLE001
    check("1 500 documentos sin sentido", False, repr(exc))

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
