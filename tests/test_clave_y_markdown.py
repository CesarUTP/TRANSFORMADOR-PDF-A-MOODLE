"""
Casos que salieron de la revisión de la 3.34: claves en tablas para marcar, números con multiplicador, claves en inglés, la
marca «* b)» y el código sin ``` en un documento con Markdown, y «Sugerir respuesta» en «Completar». Sin IA y sin red.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_clave_y_markdown.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import markdown_pegado  # noqa: E402
from ayuda_ia import interpretar_sugerencia  # noqa: E402
from clave_documento import numero_con_unidad, resolver_clave_del_documento  # noqa: E402
from mark_resolver import resolve_answer_marks  # noqa: E402
from schema_adapter import adapt  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok  " if cond else "  FALLA  ") + msg)
    fallas += not cond


VF = ["La Tierra gira alrededor del Sol", "El Sol es un planeta", "El agua hierve a cien grados"]
SM = ["¿Cuál es el planeta más grande?", "¿Cuál es el planeta rojo?", "¿Cuál es el planeta más caliente?"]
OPCIONES = {"A": "Marte", "B": "Júpiter", "C": "Venus"}


def leer(tipo, tabla, como_tabla):
    enunciados = VF if tipo == "truefalse" else SM
    qs = [{"num": i, "type": tipo, "data": {"stem": s, **({"options": dict(OPCIONES)} if tipo == "multichoice" else {})}}
          for i, s in enumerate(enunciados, 1)]
    clave = {i: {"type": tipo, "answer": "SIN_RESPUESTA"} for i in (1, 2, 3)}
    doc = "\n".join(f"{i}. {s}" + ("\na) Marte\nb) Júpiter\nc) Venus" if tipo == "multichoice" else "") for i, s in enumerate(enunciados, 1))
    doc += "\nClave de respuestas\n"
    if como_tabla:
        doc += "[Tabla]\n" + "\n".join("| " + " | ".join(f) + " |" for f in tabla) + "\n[/Tabla]"
    else:
        doc += "\n".join("\t".join(f) for f in tabla)
    resolver_clave_del_documento(qs, clave, [doc], [tabla] if como_tabla else [])
    return [e.get("correct_idx") or e["answer"] for e in clave.values()]


print("Tablas de clave para marcar")
for cab in (["N.º", "Verdadero", "Falso"], ["N.º", "V", "F"]):
    for marca in ("X", "x", "✓", "●"):
        for como_tabla in (True, False):
            r = leer("truefalse", [cab, ["1", marca, ""], ["2", "", marca], ["3", marca, ""]], como_tabla)
            ok(r == ["Verdadero", "Falso", "Verdadero"], f"{cab[1]}/{cab[2]} con «{marca}» ({'tabla' if como_tabla else 'TXT'}): {r}")
r = leer("truefalse", [["N.º", "V", "F"], ["1", "X", "X"], ["2", "", "X"], ["3", "X", ""]], True)
ok(r[0] == "SIN_RESPUESTA", f"dos marcas en una fila: esa no se adivina: {r}")
r = leer("multichoice", [["N.º", "A", "B", "C"], ["1", "", "X", ""], ["2", "X", "", ""], ["3", "", "", "X"]], True)
ok(r == [[1], [0], [2]], f"selección múltiple por columnas: {r}")

print("\nNúmeros con su unidad")
for texto in ("3 millones", "un millón y 3 más", "5 mil", "2π", "2x", "3 cuartos", "3 docenas", "2 raíz de tres", "x = 4, y = 3", "x = 3 o x = -3", "3 y medio"):
    ok(numero_con_unidad(texto) is None, f"«{texto}» no se toma por otro número")
for texto, n in (("75 km/h", "75"), ("x = 4", "4"), ("v = d / t = 150 / 2 = 75 km/h", "75"), ("25 %", "25"), ("25 por ciento", "25"), ("4 m²", "4"),
                 ("12 horas", "12"), ("3 millas", "3"), ("5 mililitros", "5"), ("8 milímetros", "8")):
    ok(numero_con_unidad(texto) == n, f"«{texto}» → {n}")

print("\nClave en inglés")
q = [{"orden": i, "tipo": "truefalse", "enunciado": s, "clave_texto": c} for i, (s, c) in enumerate(zip(VF, "TFT"), 1)]
ok([e["answer"] for e in adapt({"preguntas": q})[1].values()] == ["Verdadero", "Falso", "Verdadero"], "T / F / T")
q = [{"orden": i, "tipo": "truefalse", "enunciado": s, "clave_texto": c} for i, (s, c) in enumerate(zip(VF, "cad"), 1)]
ok({e["answer"] for e in adapt({"preguntas": q})[1].values()} == {"SIN_RESPUESTA"}, "«c, a, d» es la clave de otro examen: no se usa")

print("\nMarkdown sin perder marcas ni código")


def con_marca(marca, resto=""):
    lineas = []
    for i, (s, buena) in enumerate(zip(SM, "bac"), 1):
        lineas += [f"**{i}. {s}**"] + [(marca if x == buena else resto) + f"{x}) {t}" for x, t in zip("abc", OPCIONES.values())]
    qs = [{"num": i, "type": "multichoice", "data": {"stem": s, "options": dict(OPCIONES)}} for i, s in enumerate(SM, 1)]
    clave = {i: {"type": "multichoice", "answer": "SIN_RESPUESTA"} for i in (1, 2, 3)}
    resolve_answer_marks(qs, clave, [markdown_pegado.limpiar("\n".join(lineas)).rico])
    return [e.get("correct_idx") for e in clave.values()]


ok(con_marca("* ") == [[1], [0], [2]], "«* b)» solo en la correcta es una marca")
ok(con_marca("* ", "* ") == [None] * 3, "«* » en todas las opciones es una viñeta")
codigo = ["if x ==5 and y== 2:", "    print(a *b* c)", "total = a *b* c", "while i ==0 or j== 1:"]
plano = markdown_pegado.limpiar("**1. ¿Qué imprime?**\n" + "\n".join(codigo) + "\n**2. ¿Otra?**").plano.split("\n")
ok(plano[1:5] == codigo, f"el código sin ``` llega igual: {plano[1:5]}")
rico = markdown_pegado.limpiar("**1. Uno**\n**2. Dos**\nb) ==Júpiter==\nc) *Venus*").rico
ok("⟦resaltado⟧Júpiter" in rico and "⟦cursiva⟧Venus" in rico, "el resaltado y la cursiva de verdad se conservan")

print("\nSugerir respuesta en «Completar»")
elegir = {"num": 1, "type": "cloze", "data": {"text": "La [A: uno / dos] y la [B: tres / cuatro]"}}
for t in ("A=2; B=1", "A=2, B=1", "A=2 B=1", "A: 2; B: 1", "A=2\nB=1"):
    ok(interpretar_sugerencia(f"RESPUESTA: {t}\nMOTIVO: x", elegir)["sugerencia"]["huecos"] == {"A": 1, "B": 0}, f"«{t}»")
mixta = {"num": 1, "type": "cloze", "data": {"text": "La [A: uno / dos] y [B: ]"}}
r = interpretar_sugerencia("RESPUESTA: A=2; B=v = d / t, siempre\nMOTIVO: x", mixta)["sugerencia"]["huecos"]
ok(r == {"A": 1, "B": "v = d / t, siempre"}, f"una respuesta escrita con comas y signos: {r}")
try:
    interpretar_sugerencia("RESPUESTA: A=2; B=1; C=1\nMOTIVO: x", elegir)
    ok(False, "un espacio que no existe se rechaza")
except ValueError:
    ok(True, "un espacio que no existe se rechaza")

print("\nTODO OK" if not fallas else f"\n{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
