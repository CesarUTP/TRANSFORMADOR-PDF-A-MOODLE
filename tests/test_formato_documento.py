"""
test_formato_documento.py — al convertir, el código, las tablas y el énfasis del documento se conservan (3.28).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_formato_documento.py

Sin IA: documentos Word, PDF y TXT armados aquí y lo que la IA habría entregado de cada uno.
"""

import io
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402
from docx.enum.style import WD_STYLE_TYPE  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import asistente_ia  # noqa: E402
import formato_documento as fd  # noqa: E402
import formulas_sueltas  # noqa: E402
import pipeline  # noqa: E402
import texto_rico as tr  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


CODIGO = "def saludo(n):\n    for i in range(n):\n        print(i)\nsaludo(3)"
FILAS = [["Proceso", "Ráfaga"], ["P1", "10"], ["P2", "1"]]


def word():
    d = docx.Document()
    d.add_paragraph().add_run("1. ¿Qué imprime el siguiente programa?").bold = True      # el renglón entero: estilo
    estilo = d.styles.add_style("Código fuente", WD_STYLE_TYPE.PARAGRAPH)
    for k, linea in enumerate(CODIGO.split("\n")):
        if k < 2:
            d.add_paragraph().add_run(linea).font.name = "Consolas"
        else:
            d.add_paragraph(linea, style=estilo)                                         # por el nombre del estilo
    p = d.add_paragraph("2. ¿Cuál de estos ")
    p.add_run("NO").bold = True
    p.add_run(" es un lenguaje? Use ")
    p.add_run("print").font.name = "Courier New"
    p.add_run(" si hace falta.")
    d.add_paragraph().add_run("A. Java").bold = True
    d.add_paragraph("3. Según la tabla, ¿qué proceso va primero?")
    t = d.add_table(rows=3, cols=2)
    for i, fila in enumerate(FILAS):
        for j, celda in enumerate(fila):
            t.cell(i, j).text = celda
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def pdf():
    b = io.BytesIO()
    c = canvas.Canvas(b)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(72, 780, "1. ¿Qué imprime el siguiente programa?")
    y = 760
    c.setFont("Courier", 11)
    for linea in CODIGO.split("\n"):
        c.drawString(72 + (len(linea) - len(linea.lstrip())) * 11 * 0.6, y, linea.strip())
        y -= 14
    x = 72
    for trozo, fuente in (("2. ¿Cuál de estos ", "Helvetica"), ("NO", "Helvetica-Bold"), (" es un lenguaje?", "Helvetica")):
        c.setFont(fuente, 12)
        c.drawString(x, y - 20, trozo)
        if trozo == "NO":
            c.line(x, y - 22, x + c.stringWidth(trozo, fuente, 12), y - 22)
        x += c.stringWidth(trozo, fuente, 12)
    c.save()
    return b.getvalue()


def q(num, stem, tipo="essay", **data):
    return {"num": num, "type": tipo, "data": {"stem": stem, **data}}


def stem_rico(p):
    r = (p["data"].get("rico") or {}).get("stem")
    if r:
        assert tr.coincide(r, p["data"]["stem"]), "el formato no coincide con su texto"
    return r


# ── 1. Word: código por letra y por estilo, énfasis, tabla; las opciones no se tocan ───
sin_sangria = "\n".join(x.strip() for x in CODIGO.split("\n"))
preguntas = [q(1, "¿Qué imprime el siguiente programa?\n" + sin_sangria),
             q(2, "¿Cuál de estos NO es un lenguaje? Use print si hace falta.", "multichoice", options={"A": "Java", "B": "HTML"}),
             q(3, "Según la tabla, ¿qué proceso va primero?\n[Tabla]\n| Proceso | Ráfaga |\n| P1 | 10 |\n| P2 | 1 |\n[/Tabla]"),
             q(4, "Proceso Ráfaga\nP1 10\nP2 1"),
             q(5, "Una pregunta sin nada especial."),
             {"num": 6, "type": "cloze", "data": {"text": "El [A: agua / aire] moja."}}]
ok(fd.aplicar(preguntas, word(), "a.docx") == 4, "Word: cuatro preguntas reciben formato")
ok(stem_rico(preguntas[0])[1] == {"t": "codigo", "x": CODIGO}, "Word: el código, con la sangría del documento")
marcadas = [(t["x"], t["m"]) for t in stem_rico(preguntas[1])[0]["c"] if t.get("m")]
ok(marcadas == [("NO", ["b"]), ("print", ["code"])], f"Word: la negrita de una palabra y el código en la frase {marcadas}")
ok(preguntas[1]["data"]["options"] == {"A": "Java", "B": "HTML"} and "options" not in preguntas[1]["data"]["rico"],
   "Word: la opción en negrita del documento no recibe formato")
ok("[Tabla]" not in preguntas[2]["data"]["stem"] and stem_rico(preguntas[2])[1]["t"] == "tabla", "Word: la tabla copiada, como tabla")
ok(stem_rico(preguntas[3])[0]["filas"][1] == [[{"x": "P1"}], [{"x": "10"}]], "Word: una tabla que la IA escribió sin barras")
ok("rico" not in preguntas[4]["data"] and "rico" not in preguntas[5]["data"], "sin formato en el documento, nada cambia")

# ── 2. PDF ──────────────────────────────────────────────────────────────────
preguntas = [q(1, "¿Qué imprime el siguiente programa?\n" + sin_sangria), q(2, "¿Cuál de estos NO es un lenguaje?")]
ok(fd.aplicar(preguntas, pdf(), "a.pdf") == 2, "PDF: las dos reciben formato")
ok(stem_rico(preguntas[0])[1] == {"t": "codigo", "x": CODIGO}, "PDF: el código recupera su sangría")
ok([(t["x"], t["m"]) for t in stem_rico(preguntas[1])[0]["c"] if t.get("m")] == [("NO", ["b", "u"])], "PDF: negrita y subrayado")

# ── 3. TXT con ``` y tablas «| a | b |» ────────────────────────────────────────
preguntas = [q(1, "Mira:\n```python\nfor x in y:\n    pass\n```\n¿Qué hace?"), q(2, "| a | b |\n|---|---|\n| 1 | 2 |")]
fd.aplicar(preguntas, b"nada", "a.txt")
ok(preguntas[0]["data"]["stem"] == "Mira:\nfor x in y:\n    pass\n¿Qué hace?" and stem_rico(preguntas[0])[1]["t"] == "codigo",
   "TXT: lo que va entre ``` es código y las marcas no quedan")
ok(preguntas[1]["data"]["stem"] == "| a | b |\n| 1 | 2 |" and stem_rico(preguntas[1])[0]["t"] == "tabla", "TXT: tabla con barras")

txt = "Pregunta 1:\n¿Qué imprime?\n```\nfor i in range(3):\n    print(i)\n```\n\nRESPUESTAS\n1 ensayo\n"
r = pipeline._sin_ia_si_formato_estandar("a.txt", txt, 1)
ok(bool(r) and "\n    print(i)" in r["questions"][0]["data"]["stem"], "TXT estándar: el código conserva líneas y sangría sin IA")

# ── 4. Un documento escrito entero en Courier no es «código» ────────────────────
d = docx.Document()
for linea in ["1. ¿Qué es un proceso?", "A. Un programa en ejecución", "B. Un archivo"]:
    d.add_paragraph().add_run(linea).font.name = "Courier New"
b = io.BytesIO()
d.save(b)
preguntas = [q(1, "¿Qué es un proceso?")]
ok(fd.aplicar(preguntas, b.getvalue(), "a.docx") == 0, "la letra de todo el documento no convierte el texto en código")

# ── 5. Lo que escribe Cato ──────────────────────────────────────────────────
preguntas = [q(1, "¿Qué hace `len(x)`?\n```\nx = [1, 2]\n```", "multichoice", options={"A": "`2`", "B": "3"}),
             {"num": 2, "type": "cloze", "data": {"text": "La función `len` [A: cuenta / suma]."}}]
fd.aplicar_a_la_ia(preguntas)
ok(preguntas[0]["data"]["stem"] == "¿Qué hace len(x)?\nx = [1, 2]" and stem_rico(preguntas[0])[1]["t"] == "codigo",
   "Cato: bloque y código en la frase")
ok(preguntas[0]["data"]["options"]["A"] == "2" and preguntas[0]["data"]["rico"]["options"]["A"][0]["c"][0]["m"] == ["code"],
   "Cato: código en una opción")
ok(preguntas[1]["data"]["text"] == "La función len [A: cuenta / suma].", "Cato: en «Completar», sin comillas invertidas")
texto = "Si x^2 = 4:\n```\ny = a^2\n```\n¿Cuánto vale x^2?"
envuelto = formulas_sueltas.envolver(texto)
ok("```\ny = a^2\n```" in envuelto and envuelto.count("\\(") == 2, f"las fórmulas no tocan el código {envuelto!r}")
pregunta = {"orden": 1, "enunciado": "El metodo `calculo()` esta mal"}
asistente_ia.aplicar_tildes([pregunta], {"textos": [{"id": "1.enunciado", "texto": "El método `cálculo()` está mal"}]})
ok(pregunta["enunciado"] == "El método `calculo()` está mal", f"las tildes no tocan el código {pregunta['enunciado']!r}")

# ── La primera fila de una tabla: ¿rotula las columnas o ya es de datos? ───────
for fila, es in [(["Proceso", "Ráfaga"], True), (["", "Ráfaga"], True), (["País", "Capital", "Moneda"], True), (["x", "f(x)"], True),
                 (["Ana", "25"], False), (["1", "2", "3"], False), (["P1", "10,5"], False), (["Total", "−3"], False), (["Alza", "15 %"], False),
                 (["Proceso", ""], False), (["a", "", "c"], False)]:
    ok(fd._parece_encabezado(fila) is es, f"{'encabezado' if es else 'datos'}: {fila}")

print()
if fallas:
    print(f"FALLARON {fallas}")
    sys.exit(1)
print("TODO OK")
