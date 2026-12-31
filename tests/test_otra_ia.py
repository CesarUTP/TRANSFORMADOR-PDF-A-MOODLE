"""
test_otra_ia.py — las dos instrucciones de la Guía → «Con otra IA» (3.35), de punta a punta y sin red.

Con Gemini haciendo de «otra IA» se grabaron sus respuestas (tests/otra_ia_grabaciones.json): tres documentos para convertir
(con clave, sin clave y con marcas) y cuatro encargos para crear. Cada una tiene que entrar SIN usar la IA de Cátedra, con las
respuestas del documento y ni una inventada, y con las cantidades que pidió el docente.

Uso:  backend/venv/bin/python tests/test_otra_ia.py
"""

import collections
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

import ia_proveedor
import pipeline

fallas = 0
JS = RAIZ / "frontend" / "js" / "ui" / "otra-ia-logica.js"


def prohibido():
    raise AssertionError("Esta prueba no puede usar la IA.")


ia_proveedor.registrar_proveedor("gemini", prohibido)


def ok(cond, msg):
    global fallas
    fallas += not cond
    print(f"  {'ok   ' if cond else 'FALLA'} {msg}")


def leer(texto):
    return pipeline._sin_ia_si_formato_estandar("x.txt", texto, len(re.findall(r"^Pregunta \d+:", texto, re.M)))


NOMBRES = ("multichoice", "truefalse", "matching", "cloze", "essay", "shortanswer", "numerical", "ordering")
CLAVE = {1: "Corazón", 2: "Verdadero", 3: "1-b; 2-a; 3-c", 4: "A. celulosa", 6: "dióxido de carbono", 7: "60", 8: "b; d; a; c", 9: "Mercurio, Venus, Tierra"}
PEDIDO = {"crear_material": {"multichoice": 4, "truefalse": 2, "ordering": 1, "cloze": 1}, "crear_tema": {"multichoice": 4, "numerical": 2, "matching": 1},
          "crear_ocho": {**dict.fromkeys(NOMBRES, 1), "multichoice": 2}, "crear_ordenar": {"ordering": 4}}

# La otra IA también se equivoca contando (1 de 12): se deja como vino, y la Guía le dice al docente que lo revise.
CONTO_MAL = {("crear_tema", 2): {"numerical": 1}}

print("1. Lo que otra IA devolvió, grabado")
for caso, textos in json.loads((RAIZ / "tests" / "otra_ia_grabaciones.json").read_text(encoding="utf-8")).items():
    for i, texto in enumerate(textos, 1):
        r = leer(texto)
        if r is None:
            ok(False, f"{caso} ({i}): entra sin la IA")
            continue
        claves = {n: str(k.get("answer") or "").strip() for n, k in r["answer_key"].items()}
        if caso.startswith("conv"):
            esperado = CLAVE if caso != "conv_sin" else dict.fromkeys(CLAVE, "")
            mal = {n: claves.get(n) for n, v in esperado.items() if (claves.get(n) or "") != v}
            ok(not mal and len(r["questions"]) == 9, f"{caso} ({i}): las nueve, con {'ninguna respuesta inventada' if caso == 'conv_sin' else 'la clave del documento'} {mal or ''}")
        else:
            esperado = {**PEDIDO[caso], **CONTO_MAL.get((caso, i), {})}
            hay = collections.Counter(q["type"] for q in r["questions"])
            ok(hay == esperado and all(claves.values()), f"{caso} ({i}): lo pedido, y todas con respuesta {dict(hay) if hay != esperado else ''}")
            ok(all(q["data"].get("feedback") for q in r["questions"]), "   la justificación queda como retroalimentación")
            ok(not any("Justificación" in json.dumps({k: v for k, v in q["data"].items() if k != "feedback"}, ensure_ascii=False) for q in r["questions"]), "   …y no a la vista del estudiante")

print("2. El formato que se pide es el que Cátedra lee")
if shutil.which("node"):
    orden = f"import {{instrucciones,PALABRAS}} from {json.dumps(JS.as_uri())}; console.log(JSON.stringify([instrucciones('convertir'),instrucciones('crear'),PALABRAS]))"
    convertir, crear, palabras = json.loads(subprocess.run(["node", "--input-type=module", "-e", orden], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    for nombre, texto in (("convertir", convertir), ("crear", crear)):
        cuerpo = texto.split("TIPO 1 –", 1)[1].split("(Verdadero o falso, Desarrollo,", 1)[0]
        cuerpo = re.sub(r"^(?:TIPO \d –.*| ?Selección múltiple:|\(.*\))\n", "", cuerpo, flags=re.M).split("Pregunta 1:", 1)[1]
        cuerpo = cuerpo.replace("a. Un elemento de la lista", "a. Uno").replace("b. Otro elemento", "b. Dos").replace("c. Otro elemento", "c. Tres").replace("d. Otro elemento", "d. Cuatro")
        cuerpo = re.sub(r"^([abc])\. Definición o pareja de alguno de los conceptos", r"\1. Definición \1", cuerpo, flags=re.M)
        filas = texto.split("\nRESPUESTAS\n", 1)[1].split("\n\n", 1)[0]
        filas = filas.replace("Escribe aquí el texto EXACTO de la opción correcta (cópialo tal cual de las opciones)", "Segunda opción").replace("   ← o Falso", "")
        filas = filas.replace("opción correcta del espacio A", "opción correcta").replace("opción correcta del espacio B", "otra respuesta correcta")
        filas = filas.replace("Solo el número (por ejemplo, «60»), nunca escrito en palabras ni con unidades", "60").replace("   (las letras de los elementos, del primero al último)", "")
        r = leer(f"Pregunta 1:{cuerpo}\n\nRESPUESTAS\n{filas}\n")
        ok(r is not None and [q["type"] for q in r["questions"]] == list(NOMBRES) and r["answer_key"][8]["orden"] == list("cadb"), f"el ejemplo de «{nombre}», con los ocho tipos, se lee sin la IA")
    ok(all(re.search(rf"^\d   {p}\b", convertir, re.M) for p in palabras) and len(palabras) == 8, "cada palabra de RESPUESTAS tiene su fila de ejemplo")
else:
    print("  (sin Node: el ejemplo de los ocho tipos lo revisa el CI)")

print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
