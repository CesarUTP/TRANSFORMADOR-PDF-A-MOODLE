"""
test_fidelidad.py — Al convertir, lo que la IA escribe y no está así en el documento se marca «Revisar».

    PYTHONUTF8=1 backend/venv/bin/python tests/test_fidelidad.py

Casos reales: las salidas guardadas de Gemini 3.5 Flash-Lite (tests/eval_results/…_pago_35lite.json, 23-sep-2026)
escribieron «in Python» y «ubicado in» donde los PDF del repositorio dicen «en». Sin red ni Gemini.
"""

import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.ERROR)

import fidelidad as F  # noqa: E402
from extractor import extract_pages_text, join_pages_with_markers  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def pregunta(stem, opciones=(), **data):
    return {"num": 1, "type": "multichoice", "data": {"stem": stem, "options": {chr(65 + i): o for i, o in enumerate(opciones)}, **data}}


DOC = ("[Página 1]\nPregunta 1. Explique las diferencias entre una lista y una tupla en Python.\n"
       "a) Las listas son mutables b) Las tuplas son mutables\n"
       "for i in range(3):\n    print(i)\n"
       "2. El ciclo del agua empieza con la ____ de los océanos.\n"
       "3. Calcule el área si x^2 = 4 en el intervalo dado.\n" + "relleno " * 40)

print("1. Lo que la IA cambia se marca, con las palabras")
q = pregunta("Explique las diferencias entre una lista y una tupla in Python.")
ok(F.revisar([q], DOC) == 1 and q["data"]["avisos_ia"] == ["Tiene palabras que no están así en tu documento («in»): compárala con el original"],
   "«in Python» por «en Python»: se marca aunque «in» está en otra parte del documento (en el código)")
q = pregunta("Explique las diferencias entre una lista y una tupla en Python.", ["Las listas son mutables", "Las tuplas son mutables"])
ok(F.revisar([q], DOC) == 0 and "avisos_ia" not in q["data"], "la transcripción fiel no se marca (enunciado y opciones)")
q = pregunta("Explique las diferencias entre una lista y una tupla en Python.", ["Las listas no son mutables"])
ok(F.revisar([q], DOC) == 1 and "«no»" in q["data"]["avisos_ia"][0], "una opción con una palabra agregada («no») también")

print("2. Lo que la conversión escribe a propósito no cuenta")
ok(F.Documento(DOC).ajenas("El ciclo del agua empieza con la [A: evaporación / condensación] de los océanos.") == [],
   "el espacio de completar con sus opciones corta el texto (las palabras de cada lado no van seguidas)")
ok(F.Documento(DOC).ajenas("Calcule el área si \\(x^{2} = 4\\) en el intervalo dado.") == [], "una fórmula en LaTeX corta el texto")
ok(F.Documento(DOC).ajenas("¿EXPLIQUE las diferencias entre una lista y una tupla en Python?") == [],
   "sin tildes, mayúsculas ni signos («¿», «?»)")
ok(F.Documento("palabra partida por la extrac-\nción del texto y más " * 5).ajenas("palabra partida por la extracción del texto") == [],
   "una palabra partida con guion al final de la línea se une")

ok(F.Documento("¿Qué elemento es el más abundante en eAl universo? Explica con unD ejemplo cotidiano. " * 3).ajenas(
    "¿Qué elemento es el más abundante en el universo? Explica con un ejemplo cotidiano.") == [],
   "una marca de agua que mete letras en las palabras («eAl», «unD») no cuenta (medido con Gemini real)")
ok(F.Documento(DOC).ajenas('Explique las diferencias entre una lista y f una tupla en Python.') == [],
   "una letra suelta no se marca (código o fórmula)")
ok(F.Documento("Que tipo de dato es nom en la siguiente línea de código nom=int(input(“ingrese”)) " * 3).ajenas(
    "Que tipo de dato es nom en la siguiente línea de código n om=int(input(“ingrese”))") == ["om"],
   "«n om» donde el documento dice «nom» sí se marca (caso real de Gemini 3.1)")

ok(F.Documento(DOC).ajenas("Explique las diferencias entre una lista y una tupla en Python.\nlet n = 4;\nconsole.log(n % 3);") == [],
   "las líneas de código no se comparan (el de una captura no está en el texto del PDF; medido con Gemini real)")
ok(F.Documento(DOC).ajenas("Explique las diferencias entre una lista y una tupla in Python.\nprint(x)") == ["in"],
   "la frase de la misma pregunta sí se compara")

ok(F.Documento(DOC + " Que función realiza arreglo_enteros.append(6) en una lista").ajenas(
    "Que función realiza en una lista arreglo_enteros.append(6)") == [],
   "el corte antes del código no parte una palabra («appen»: caso real)")

print("3. Lo que no se puede comprobar no se juzga")
otra = pregunta("Escriba un programa que imprima hola mundo con un bucle y una función propia de su autoría.")
ok(F.Documento(DOC).ajenas(otra["data"]["stem"]) is None, "casi nada coincide (salió de una imagen): no se juzga")
q = pregunta("Explique las diferencias entre una lista y una tupla in Python.", images=[{"name": "x"}])
ok(F.revisar([q], DOC) == 0, "una pregunta con imagen no se juzga (su texto pudo salir de la imagen)")
q = pregunta("Explique las diferencias entre una lista y una tupla in Python.", page=2)
ok(F.revisar([q], DOC + "\n[Página 2]\n(imagen)") == 0, "de una página escaneada o en imagen (sin texto): no se juzga")
ok(F.revisar([pregunta("Explique las diferencias entre una lista y una tupla in Python.")], "poco texto") == 0,
   "documento sin texto (escaneado): no se juzga nada")
ok(F.paginas_con_texto("[Página 1]\n" + "a " * 40 + "\n\n[Página 3]\nhola") == {1} and F.paginas_con_texto("sin marcas") is None,
   "las páginas con texto, por sus marcas")
dos_columnas = "La respiración celular ocurre en          Los mamíferos necesitan\nlas mitocondrias de la célula.        respirar para vivir.\n" * 3
ok(F.Documento(dos_columnas).ajenas("Los mamíferos necesitan respirar para vivir.") == [],
   "a dos columnas, la palabra al final de una línea (la siguiente es de la otra columna) no se marca")

print("4. Salidas reales guardadas de Gemini 3.5 (23-sep-2026) contra los PDF del repositorio")
resultados = json.loads((ROOT / "tests/eval_results/20260923_1051_json_enrich_pago_35lite.json").read_text(encoding="utf-8"))
for doc_id, pdf, buscada in (("real_parcial_1_computacion", "Parcial #1_ Computacion.pdf", "tupla"),
                             ("real_parcial_historia_geografia", "Parcial_Historia_Geografia.pdf", "ubicado")):
    texto = join_pages_with_markers(extract_pages_text((ROOT / "samples" / pdf).read_bytes()))
    encontradas = []
    for corrida in resultados["docs"][doc_id]["runs"]:
        for p in corrida.get("predicted") or []:
            if p.get("status") == "skipped" or buscada not in json.dumps(p, ensure_ascii=False).lower():
                continue
            q = pregunta(p.get("stem", ""), p.get("options") or [])
            F.revisar([q], texto)
            encontradas += [a for a in q["data"].get("avisos_ia", []) if "«in»" in a]
    ok(len(encontradas) >= 1, f"{doc_id}: la traducción al inglés («in») se marca ({len(encontradas)})")

print("5. Por el flujo completo de la conversión (pipeline._finalize_structured), sin volver a leer el PDF")
import pipeline  # noqa: E402

BASE = {"opciones": [], "items_izquierda": [], "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "",
        "respuesta_texto": "", "respuesta_marcada": True, "origen_tabla": False, "pagina": 1, "confianza": "alta"}
PAYLOAD = {"es_examen": True, "preguntas": [
    {**BASE, "orden": 1, "tipo": "multichoice", "enunciado": "Explique las diferencias entre una lista y una tupla in Python.",
     "opciones": [{"letra_original": "a", "texto": "Las listas son mutables", "correcta": True},
                  {"letra_original": "b", "texto": "Las tuplas son mutables", "correcta": False}]},
    {**BASE, "orden": 2, "tipo": "multichoice", "enunciado": "Explique las diferencias entre una lista y una tupla en Python.",
     "opciones": [{"letra_original": "a", "texto": "Las listas son mutables", "correcta": True},
                  {"letra_original": "b", "texto": "Las tuplas son mutables", "correcta": False}]}]}
paginas = [DOC.replace("[Página 1]\n", "")]
leidas = []
pipeline.extract_pages_text = lambda *a: leidas.append(a) or []          # si se llamara, contaría
r = pipeline._finalize_structured("p.pdf", json.loads(json.dumps(PAYLOAD)), 2, [], None,
                                  texto_documento="".join(t + "\n" for t in paginas), paginas_documento=paginas)
qs = {q["num"]: q for q in r["questions"]}
ok(any("«in»" in a for a in qs[1]["data"].get("avisos_ia", [])) and not qs[2]["data"].get("avisos_ia"),
   "la pregunta con «in Python» llega al editor con su «Revisar»; la fiel, sin nada")
ok(not leidas, "usa el texto de cada página ya leído: el PDF no se vuelve a leer")
r = pipeline._finalize_structured("p.pdf", json.loads(json.dumps(PAYLOAD)), 2, [], None, escaneado=True,
                                  texto_documento="".join(t + "\n" for t in paginas), paginas_documento=paginas)
ok(not any(q["data"].get("avisos_ia") for q in r["questions"]), "un PDF escaneado no se compara")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
