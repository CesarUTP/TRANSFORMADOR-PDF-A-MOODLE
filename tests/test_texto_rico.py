"""El formato de los textos (3.28): texto simple, forma, HTML de Moodle y lectura de un XML ajeno."""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

import texto_rico as tr  # noqa: E402

fallos = []


def comprobar(condicion, nombre):
    print(("  ok    " if condicion else "  FALLA ") + nombre)
    if not condicion:
        fallos.append(nombre)


print("1) Casos compartidos con la interfaz")
for caso in json.loads((RAIZ / "tests" / "casos_texto_rico.json").read_text(encoding="utf-8")):
    doc = tr.validar(caso["doc"])
    comprobar(doc is not None, f"{caso['nombre']}: forma válida")
    comprobar(tr.plano(doc) == caso["plano"], f"{caso['nombre']}: texto simple {tr.plano(doc)!r}")
    comprobar(tr.tiene_formato(doc) == caso["formato"], f"{caso['nombre']}: tiene formato")
    if "valido" in caso:
        comprobar(doc == caso["valido"], f"{caso['nombre']}: queda como se espera {doc!r}")
        comprobar(tr.desde_html(caso["html"]) == (doc, []), f"{caso['nombre']}: vuelve del HTML {tr.desde_html(caso['html'])!r}")
    if "html" in caso:
        comprobar(tr.a_html(doc) == caso["html"], f"{caso['nombre']}: HTML {tr.a_html(doc)!r}")

print("2) Solo vale si coincide con el texto del campo")
rico = {"stem": [{"t": "p", "c": [{"x": "Hola", "m": ["b"]}]}], "options": {"A": [{"t": "p", "c": [{"x": "x", "m": ["i"]}]}]}}
comprobar(tr.rico_de(rico, "stem", "Hola") is not None, "coincide")
comprobar(tr.rico_de(rico, "stem", "  Hola\n") is not None, "coincide salvo blancos de los extremos")
comprobar(tr.rico_de(rico, "stem", "Hola mundo") is None, "texto cambiado: se ignora el formato")
comprobar(tr.rico_de(rico, "options", "x", "A") is not None and tr.rico_de(rico, "options", "x", "B") is None, "por opción")
comprobar(tr.rico_de({"stem": tr.desde_plano("Hola")}, "stem", "Hola") is None, "sin formato no hay nada que hacer")

print("3) Entradas raras: nunca lanza")
malos = [None, 3, "x", {}, [None], [{"t": "x"}], [{"t": "p", "c": 3}], [{"t": "p", "c": [{"x": 3}]}],
         [{"t": "p", "c": [{"x": "a", "m": ["script"]}]}], [{"t": "tabla", "filas": []}],
         [{"t": "tabla", "filas": [[[]], [[], []]]}], [{"t": "tabla", "filas": [[[]] * 9]}],
         [{"t": "tabla", "filas": [[[]]] * 31}], [{"t": "lista", "items": []}], [{"t": "codigo", "x": "a" * 300_000}]]
comprobar(all(tr.validar(m) is None for m in malos), "todas rechazadas")
comprobar(tr.validar([{"t": "p", "c": [{"x": "a\x00\ud800b\nc"}]}])[0]["c"][0]["x"] == "ab c", "caracteres imposibles fuera")

print("4) Ida y vuelta por el HTML")
for caso in json.loads((RAIZ / "tests" / "casos_texto_rico.json").read_text(encoding="utf-8")):
    doc = tr.validar(caso["doc"])
    if not tr.tiene_formato(doc):
        continue
    fuente = tr.a_html(doc)
    comprobar(bool(tr.CON_FORMATO.search(fuente)), f"{caso['nombre']}: se reconoce como texto con formato")
    vuelta, perdidas = tr.desde_html(fuente)
    comprobar(tr.plano(vuelta) == tr.plano(doc) and tr.a_html(vuelta) == fuente and not perdidas,
              f"{caso['nombre']}: vuelve igual ({tr.a_html(vuelta)!r}, {perdidas})")

print("5) HTML ajeno")
doc, perdidas = tr.desde_html('<p><span style="color:red">Rojo</span> <b>b</b> <a href="http://x">enlace</a></p>'
                              '<table><tr><td colspan="2">ancha</td></tr><tr><td>a</td><td>b</td></tr></table>'
                              '<ul><li>uno<ul><li>dentro</li></ul></li></ul><script>alert(1)</script>')
comprobar("alert" not in tr.plano(doc), "el código de un script no entra")
comprobar(any("color" in p for p in perdidas) and any("enlaces" in p for p in perdidas)
          and any("combinadas" in p for p in perdidas) and any("listas" in p for p in perdidas), f"avisa lo que se pierde {perdidas}")
comprobar(any(b["t"] == "tabla" for b in doc) and any(b["t"] == "lista" for b in doc), "tabla y lista reconocidas")
comprobar(tr.desde_html("<table>" + "<tr>" + "<td>x</td>" * 12 + "</tr></table>")[0][0]["t"] == "p", "tabla muy ancha: queda como texto")

print("6) Una evaluación con formato: Moodle XML (ida y vuelta), PDF y Word")
import io, zipfile
import exportar_docx, exportar_pdf, plan_impreso
from importar_xml import importar_xml
from xml_builder import build_xml

P = lambda *c: {"t": "p", "c": list(c)}
r = lambda x, *m: ({"x": x, "m": list(m)} if m else {"x": x})
CODIGO = "def f(a):\n    return a[A:2]   # \\(no es fórmula\\) {1:x:}"
TABLA = {"t": "tabla", "enc": True, "filas": [[[r("Proceso")], [r("Ráfaga")]], [[r("P1")], [r("10 ms", "b")]]]}
docs = {"contexto": [P(r("Lea el "), r("caso", "i")), {"t": "lista", "num": True, "items": [[r("uno")], [r("dos", "b")]]}, TABLA],
        "stem": [P(r("¿Qué "), r("NO", "b", "u"), r(" imprime x"), r("2", "sup"), r("?")), {"t": "codigo", "x": CODIGO}],
        "opcion": [P(r("len(x)", "code"))], "feedback": [P(r("Vea:")), TABLA], "rubrica": [P(r("Tachado", "s"))],
        "cloze": [P(r("Complete el "), r("programa", "b")), {"t": "codigo", "x": "for i in [A: range / len](5):\n    pass"}],
        "col": [P(r("H"), r("2", "sub"), r("O"))]}
t = lambda d: tr.plano(d)
preguntas = [
    {"num": 1, "type": "multichoice", "data": {"contexto": t(docs["contexto"]), "stem": t(docs["stem"]),
     "options": {"A": "len(x)", "B": "nada"}, "feedback": t(docs["feedback"]),
     "rico": {"contexto": docs["contexto"], "stem": docs["stem"], "options": {"A": docs["opcion"]}, "feedback": docs["feedback"]}}},
    {"num": 2, "type": "cloze", "data": {"text": t(docs["cloze"]), "rico": {"text": docs["cloze"]}}},
    {"num": 3, "type": "matching", "data": {"stem": "Une", "col_a": {"1": "H₂O", "2": "Sal"}, "col_b": {"a": "agua", "b": "cloruro"},
                                            "rico": {"col_a": {"1": docs["col"]}}}},
    {"num": 4, "type": "essay", "data": {"stem": "Explique", "info_calificador": "Tachado",
                                         "rico": {"info_calificador": docs["rubrica"]}}},
    {"num": 5, "type": "truefalse", "data": {"stem": "Si \\(\\sqrt{16}=4\\), mide \\(90^{\\circ}\\).",
     "rico": {"stem": [P(r("Si "), r("\\(\\sqrt{16}=4\\)", "b"), r(", mide \\(90^{\\circ}\\)."))]}}},
]
clave = {1: {"type": "multichoice", "answer": "A"}, 2: {"type": "cloze", "answer": "A. range"},
         3: {"type": "matching", "answer": "1-a; 2-b", "pairs": {"1": "a", "2": "b"}}, 4: {"type": "essay", "answer": ""},
         5: {"type": "truefalse", "answer": "Verdadero"}}
for q in preguntas:
    q["points"] = 1.0
xml, _ = build_xml(preguntas, clave)
for trozo in ("<strong><u>NO</u></strong>", "<pre><code>def f(a):", "<ol><li>uno</li>", "<th scope=\"col\">Proceso</th>",
              "<code>len(x)</code>", '<sub class="catedra">2</sub>', "<s>Tachado</s>", "<strong>\\(\\sqrt{16}=4\\)</strong>", "for i in {1:MULTICHOICE_S:=range~len}(5):"):
    comprobar(trozo in xml, f"el XML lleva {trozo!r}")
abierto = importar_xml(xml.encode("utf-8"))
otra, _ = build_xml(abierto["questions"], {int(k): v for k, v in abierto["answer_key"].items()})
comprobar(otra == xml, "abrir ese XML y volver a generarlo da el mismo archivo")
sin = [{**q, "data": {k: v for k, v in q["data"].items() if k != "rico"}} for q in preguntas]
comprobar(build_xml(sin, clave)[0] != xml and "<strong>" not in build_xml(sin, clave)[0], "sin formato, el XML de siempre")

datos = plan_impreso.DatosExamen(clave_comentada=True)
pdf = exportar_pdf.generar_pdf(preguntas, clave, 5, datos)
import pypdfium2 as pdfium
texto = "".join(pagina.get_textpage().get_text_range() for pagina in pdfium.PdfDocument(pdf.pdf))
for trozo in ("Proceso", "10 ms", "return a[A:2]", "(no es fórmula", "len(x)", "Tachado", "√16=4", "90°"):
    comprobar(trozo in texto, f"el PDF lleva {trozo!r}")
docx = zipfile.ZipFile(io.BytesIO(exportar_docx.generar_docx(preguntas, clave, 5, datos).docx)).read("word/document.xml").decode("utf-8")
for trozo in ("<w:u ", "<w:strike/>", "subscript", "superscript", "<w:tblHeader/>"):
    comprobar(trozo in docx, f"el Word lleva {trozo!r}")
largo = [{**preguntas[0], "data": {"stem": "x " * 3000, "options": {"A": "a", "B": "b"},
          "rico": {"stem": [{"t": "codigo", "x": "x " * 3000}]}}}]
comprobar(exportar_pdf.generar_pdf(largo, {1: clave[1]}, 1, datos).paginas > 1, "un código más largo que una página se reparte")

print("7) Casos que rompían la exportación o la reapertura")
angosta = [{"num": 1, "type": "multichoice", "data": {"stem": "", "options": {"A": "a", "B": "b"}}}]
for ajuste in ({"ancho": "fijo", "cols": [0.5] + [40] * 7}, {"ancho": "fijo", "cols": [40, 0.5, 0.5, 0.5]}, {}):
    n = len(ajuste.get("cols", [0] * 8))
    fila = [[{"x": "palabra " * 40}] for _ in range(n)]
    fila[0] = [{"x": "a"}]
    doc = tr.validar([{"t": "tabla", "enc": False, "filas": [fila], **ajuste}])
    angosta[0]["data"].update(stem=tr.plano(doc), rico={"stem": doc})
    try:
        exportar_pdf.generar_pdf(angosta, {1: {"type": "multichoice", "answer": "A"}}, 1, datos)
        bien = True
    except Exception:
        bien = False
    comprobar(bien, f"una tabla con columnas muy angostas se dibuja ({ajuste.get('cols', 'al contenido')})")

# Una marca de formato que cae dentro de una fórmula, o una barra pegada a «\\(»: antes el PDF fallaba o salían «qzA0Azq».
B = "\\"
raros = {"barra pegada": [{"x": "a" + B}, {"x": B + "(x", "m": ["b"]}, {"x": "+1", "m": ["code"]}, {"x": B + ") fin"}],
         "formato dentro de un bloque": [{"x": B + "[ a + "}, {"x": "b", "m": ["b"]}, {"x": " " + B + "] fin"}],
         "formato que empieza a media fórmula": [{"x": "Sea " + B + "[ x", "m": ["i"]}, {"x": "^2", "m": ["b", "u"]}, {"x": B + "] y fin", "m": ["s"]}],
         "dos barras": [{"x": "a" + B * 2, "m": ["sup"]}, {"x": B + "(x^2", "m": ["b"]}, {"x": B + ")", "m": ["sub"]}, {"x": " fin"}],
         "la marca escrita por el docente": [{"x": "qzA1Azq "}, {"x": "negrita", "m": ["b"]}, {"x": " fin"}]}
for nombre, tramos in raros.items():
    doc = tr.validar([{"t": "p", "c": tramos}])
    una = [{"num": 1, "type": "essay", "data": {"stem": tr.plano(doc), "rico": {"stem": doc}}}]
    try:
        pdf = exportar_pdf.generar_pdf(una, {1: {"type": "essay", "answer": ""}}, 1, plan_impreso.DatosExamen())
        texto = "".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(pdf.pdf))
        exportar_docx.generar_docx(una, {1: {"type": "essay", "answer": ""}}, 1, plan_impreso.DatosExamen())
        comprobar("fin" in texto and ("qzA" in texto) == ("qzA" in tr.plano(doc)) and "qzC" not in texto, f"en papel, {nombre}: {texto[:160]!r}")
    except Exception as e:
        comprobar(False, f"en papel, {nombre}: {type(e).__name__} {str(e)[:120]}")

# Dos opciones (o dos elementos de la columna A) que dicen lo mismo con distinto formato.
def con(marca):
    return [{"t": "p", "c": [{"x": "hola", "m": [marca]}]}]
iguales = [{"num": 1, "type": "multichoice", "data": {"stem": "¿Cuál está en cursiva?", "options": {"A": "hola", "B": "hola", "C": "hola"},
            "rico": {"options": {"A": con("b"), "B": con("i")}}}},
           {"num": 2, "type": "matching", "data": {"stem": "Une", "col_a": {"1": "hola", "2": "hola"}, "col_b": {"a": "x", "b": "y"},
            "rico": {"col_a": {"1": con("u"), "2": con("s")}}}}]
clave_i = {1: {"type": "multichoice", "answer": "B", "correct_idx": [1]}, 2: {"type": "matching", "answer": "1-a, 2-b", "pairs": {"1": "a", "2": "b"}}}
for contenido in ("examen_y_clave", "folleto_hoja_clave"):
    d = plan_impreso.DatosExamen(contenido=contenido, mezclar=True)
    docx = zipfile.ZipFile(io.BytesIO(exportar_docx.generar_docx(iguales, clave_i, 2, d).docx)).read("word/document.xml").decode("utf-8")
    parrafos = [r for r in re.findall(r"<w:r>(?:(?!</w:r>).)*hola(?:(?!</w:r>).)*</w:r>", docx, re.S)]
    cuenta = {m: sum(f"<w:{m}" in r for r in parrafos) for m in ("i/", "u ", "strike/")}
    # La B es la correcta: sale en cursiva en la pregunta y en la clave; cada elemento de la A, con lo suyo en las dos.
    # (Con hoja aparte, la clave son las burbujas: no repite los textos.)
    veces = 2 if contenido == "examen_y_clave" else 1
    comprobar(set(cuenta.values()) == {veces}, f"{contenido}: cada opción con SU formato {cuenta}")

doc = tr.validar([{"t": "p", "c": [{"x": "Con b[a] y [A] antes: [A: uno / dos]"}]}, {"t": "codigo", "x": "x = m[b]"}])
completar = [{"num": 1, "type": "cloze", "data": {"text": tr.plano(doc), "rico": {"text": doc}}}]
x, _ = build_xml(completar, {1: {"type": "cloze", "answer": "A. uno"}})
abierto = importar_xml(x.encode("utf-8"))
comprobar(abierto["questions"][0]["data"]["text"] == tr.plano(doc), "al reabrir, «b[a]» en «Completar» sigue siendo texto")
otra, _ = build_xml(abierto["questions"], {int(k): v for k, v in abierto["answer_key"].items()})
comprobar(otra == x, "y el XML vuelve a salir igual")

print(f"\n{len(fallos)} FALLOS" if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
