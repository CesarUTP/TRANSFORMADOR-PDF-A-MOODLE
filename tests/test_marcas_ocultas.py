"""
test_marcas_ocultas.py — La respuesta marcada se lee sin importar cómo esté construido el Word (3.27).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_marcas_ocultas.py

Motivo (15-dic-2026): «no solo casos de escritura y formato: también los de antes, que si se subrayaba o se ponía en
negrita no lo leía». `test_motor_marcas.py` prueba cada forma de marcar con las opciones en párrafos sueltos; aquí la
misma evaluación se arma de otras maneras que usan los docentes de verdad —las opciones en una sola línea («a) … b) … c) …»),
con saltos suaves, en una tabla de una columna, de 2×2, de una fila, o la pregunta entera dentro de una celda— y se marca
de más formas: negrita, subrayado (sencillo, doble, punteado), color (rojo, verde, del tema), resaltado, sombreado de un
párrafo o de una celda, cursiva, estilo de carácter «Strong».

La IA se simula en el PEOR caso: transcribe las preguntas pero no marca ninguna respuesta. Todo acierto salió del código.
Y las trampas: nada marcado (o todo marcado igual), nada inventado. Sin red ni la clave de Gemini.
"""

import copy
import io
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402
from docx.enum.text import WD_COLOR_INDEX, WD_UNDERLINE  # noqa: E402
from docx.oxml import OxmlElement, parse_xml  # noqa: E402
from docx.oxml.ns import nsdecls, qn  # noqa: E402
from docx.shared import RGBColor  # noqa: E402

import pipeline  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


class ProveedorSimulado:
    def comprobar_listo(self):
        return None


pipeline.ia_proveedor.proveedor_actual = lambda: ProveedorSimulado()
pipeline.NORMALIZER_MODE = "json"
pipeline.extract_missing = lambda *a, **k: []

MC = [
    ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"], 1),
    ("¿Qué gas absorben las plantas en la fotosíntesis?", ["Oxígeno", "Nitrógeno", "Dióxido de carbono", "Helio"], 2),
    ("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco", "Ocho", "Siete"], 0),
    ("¿Qué órgano bombea la sangre en el cuerpo humano?", ["Pulmón", "Hígado", "Riñón", "Corazón"], 3),
    ("¿En qué unidad se mide la resistencia eléctrica?", ["Voltio", "Ohmio", "Amperio", "Vatio"], 1),
    ("¿Qué instrumento mide la presión atmosférica?", ["Termómetro", "Higrómetro", "Barómetro", "Anemómetro"], 2),
]
L = "abcd"
VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
         "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "",
         "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False,
         "pagina": 1, "confianza": "alta"}


def payload():
    pre = [{**VACIA, "orden": i, "tipo": "multichoice", "enunciado": e,
            "opciones": [{"letra_original": L[j], "texto": o, "correcta": False} for j, o in enumerate(ops)]}
           for i, (e, ops, _c) in enumerate(MC, 1)]
    return {"es_examen": True, "preguntas": pre}


def esperado():
    return {str(i): ops[c] for i, (_e, ops, c) in enumerate(MC, 1)}


# ── Cómo se marca (sobre un tramo de texto, un párrafo o una celda) ──
def marcar_run(run, marca):
    if marca == "negrita":
        run.bold = True
    elif marca == "subrayado":
        run.underline = True
    elif marca == "subrayado_doble":
        run.underline = WD_UNDERLINE.DOUBLE
    elif marca == "subrayado_punteado":
        run.underline = WD_UNDERLINE.DOTTED
    elif marca == "rojo":
        run.font.color.rgb = RGBColor.from_string("FF0000")
    elif marca == "verde":
        run.font.color.rgb = RGBColor.from_string("00A000")
    elif marca == "azul":
        run.font.color.rgb = RGBColor.from_string("0070C0")
    elif marca == "color_tema":
        c = OxmlElement("w:color")
        c.set(qn("w:val"), "auto")
        c.set(qn("w:themeColor"), "accent2")
        run._r.get_or_add_rPr().append(c)
    elif marca == "resaltado":
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    elif marca == "resaltado_verde":
        run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN
    elif marca == "sombreado_run":
        run._r.get_or_add_rPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="FFFF00"/>'))
    elif marca == "cursiva":
        run.italic = True
    elif marca == "estilo_strong":
        run.style = run.part.document.styles["Strong"]


def marcar_parrafo(p, marca):
    if marca == "sombreado_parrafo":
        p._p.get_or_add_pPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="FFFF00"/>'))


def marcar_celda(c, marca):
    if marca == "sombreado_celda":
        c._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="C6EFCE"/>'))


MARCAS_RUN = ("negrita", "subrayado", "subrayado_doble", "subrayado_punteado", "rojo", "verde", "azul", "color_tema",
              "resaltado", "resaltado_verde", "sombreado_run", "cursiva", "estilo_strong")
MARCAS_PARRAFO = ("sombreado_parrafo",)
MARCAS_CELDA = ("sombreado_celda",)


def _run_con(p, texto, marca, es_correcta):
    r = p.add_run(texto)
    if es_correcta and marca in MARCAS_RUN:
        marcar_run(r, marca)
    return r


def construir(estructura, marca, etiqueta="{l}) {o}"):
    """El Word con la evaluación: la opción correcta lleva la marca, de la forma que diga `marca`."""
    d = docx.Document()
    d.add_paragraph("Examen parcial")
    for i, (e, ops, c) in enumerate(MC, 1):
        enun = f"{i}. {e}"
        etiquetas = [etiqueta.format(l=L[j], L=L[j].upper(), o=o) for j, o in enumerate(ops)]
        if estructura == "parrafos":
            d.add_paragraph(enun)
            for j, t in enumerate(etiquetas):
                p = d.add_paragraph()
                _run_con(p, t, marca, j == c)
                if j == c:
                    marcar_parrafo(p, marca)
        elif estructura == "en_linea":
            d.add_paragraph(enun)
            p = d.add_paragraph()
            for j, t in enumerate(etiquetas):
                _run_con(p, t + ("    " if j < 3 else ""), marca, j == c)
            if marca in MARCAS_PARRAFO:
                pass       # un sombreado de párrafo no distingue una opción dentro de una línea: no aplica
        elif estructura == "salto_suave":
            d.add_paragraph(enun)
            p = d.add_paragraph()
            for j, t in enumerate(etiquetas):
                r = _run_con(p, t, marca, j == c)
                if j < 3:
                    r.add_break()
        elif estructura == "tabla_1col":
            d.add_paragraph(enun)
            t = d.add_table(rows=4, cols=1)
            for j, txt in enumerate(etiquetas):
                celda = t.cell(j, 0)
                _run_con(celda.paragraphs[0], txt, marca, j == c)
                if j == c:
                    marcar_parrafo(celda.paragraphs[0], marca)
                    marcar_celda(celda, marca)
        elif estructura == "tabla_2x2":
            d.add_paragraph(enun)
            t = d.add_table(rows=2, cols=2)
            for j, txt in enumerate(etiquetas):
                celda = t.cell(j // 2, j % 2)
                _run_con(celda.paragraphs[0], txt, marca, j == c)
                if j == c:
                    marcar_parrafo(celda.paragraphs[0], marca)
                    marcar_celda(celda, marca)
        elif estructura == "tabla_fila":
            d.add_paragraph(enun)
            t = d.add_table(rows=1, cols=4)
            for j, txt in enumerate(etiquetas):
                celda = t.cell(0, j)
                _run_con(celda.paragraphs[0], txt, marca, j == c)
                if j == c:
                    marcar_parrafo(celda.paragraphs[0], marca)
                    marcar_celda(celda, marca)
        elif estructura == "pregunta_en_celda":
            t = d.add_table(rows=1, cols=1)
            celda = t.cell(0, 0)
            celda.paragraphs[0].add_run(enun)
            for j, txt in enumerate(etiquetas):
                p = celda.add_paragraph()
                _run_con(p, txt, marca, j == c)
                if j == c:
                    marcar_parrafo(p, marca)
        d.add_paragraph("")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def convertir(raw, pl):
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
    return pipeline.parse_document(raw, "t.docx", progress=lambda e: None, ia_cache={})


def respuestas(res):
    return {str(k): (a.get("answer") or "") for k, a in res["answer_key"].items()
            if (a.get("answer") or "") != "SIN_RESPUESTA"}


def caso(estructura, marca, etiqueta="{l}) {o}", nombre=None):
    try:
        res = convertir(construir(estructura, marca, etiqueta), payload())
    except Exception as e:                                       # noqa: BLE001
        ok(False, f"{nombre or estructura + ' + ' + marca}: error {type(e).__name__}: {e}")
        return
    got, esp = respuestas(res), esperado()
    bien = sum(1 for k, v in esp.items() if got.get(k) == v)
    mal = sum(1 for k, v in esp.items() if got.get(k) and got.get(k) != v)
    ok(bien == len(esp) and mal == 0,
       f"{nombre or estructura + ' + ' + marca}: {bien}/{len(esp)}" + (f", {mal} MAL" if mal else ""))


ESTRUCTURAS = ("parrafos", "en_linea", "salto_suave", "tabla_1col", "tabla_2x2", "tabla_fila", "pregunta_en_celda")


def casos_positivos():
    """(nombre, estructura, marca, rótulo): evaluaciones donde la opción correcta SÍ está marcada."""
    for est in ESTRUCTURAS:
        for marca in MARCAS_RUN + MARCAS_PARRAFO + MARCAS_CELDA:
            if marca in MARCAS_PARRAFO and est in ("en_linea", "salto_suave"):
                continue
            if marca in MARCAS_CELDA and not est.startswith("tabla"):
                continue
            yield (f"{est} + {marca}", est, marca, "{l}) {o}")
    for etq in ("{L}. {o}", "({l}) {o}", "{L}) {o}", "{l}. {o}", "{l}- {o}"):
        for marca in ("negrita", "subrayado", "rojo"):
            yield (f"rótulo «{etq}» + {marca}", "parrafos", marca, etq)
    yield ("en línea, rótulo «A. …» + negrita", "en_linea", "negrita", "{L}. {o}")
    yield ("en línea, rótulo «(a) …» + resaltado", "en_linea", "resaltado", "({l}) {o}")


# ── Trampas: formato que NO significa «correcta». Nada marcado de verdad, nada que el motor pueda tomar por respuesta ──
def _doc(armar):
    d = docx.Document()
    d.add_paragraph("Examen parcial")
    armar(d)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _preguntas(d, enunciado=None, opcion=None, tras_pregunta=None):
    """Las 6 preguntas en párrafos. `enunciado(run, i)` y `opcion(run, i, j)` formatean cada tramo."""
    for i, (e, ops, _c) in enumerate(MC, 1):
        p = d.add_paragraph()
        r = p.add_run(f"{i}. {e}")
        if enunciado:
            enunciado(r, i)
        for j, o in enumerate(ops):
            q = d.add_paragraph()
            r = q.add_run(f"{L[j]}) {o}")
            if opcion:
                opcion(r, i, j, q)
        if tras_pregunta:
            tras_pregunta(d, i)


def _italica(r, *_a):
    r.italic = True


def trampas():
    """(nombre, docx): ninguna respuesta puede salir del formato."""
    yield ("nada marcado", _doc(lambda d: _preguntas(d)))
    yield ("enunciados en negrita (no son opciones)", _doc(lambda d: _preguntas(d, enunciado=lambda r, i: setattr(r, "bold", True))))
    yield ("TODAS las opciones en negrita", _doc(lambda d: _preguntas(d, opcion=lambda r, i, j, q: setattr(r, "bold", True))))
    yield ("TODAS las opciones en rojo", _doc(lambda d: _preguntas(
        d, opcion=lambda r, i, j, q: setattr(r.font.color, "rgb", RGBColor.from_string("C00000")))))
    yield ("TODAS las opciones en cursiva", _doc(lambda d: _preguntas(d, opcion=lambda r, i, j, q: setattr(r, "italic", True))))
    yield ("cursiva en un nombre científico de 2 de 6 preguntas",
           _doc(lambda d: _preguntas(d, opcion=lambda r, i, j, q: setattr(r, "italic", True) if (i in (2, 5) and j == 1) else None)))
    yield ("una sola pregunta con una opción en negrita",
           _doc(lambda d: _preguntas(d, opcion=lambda r, i, j, q: setattr(r, "bold", True) if (i == 1 and j == 1) else None)))
    yield ("encabezados de parte con relleno de color",
           _doc(lambda d: (marcar_parrafo(d.add_paragraph("I PARTE. Selección múltiple"), "sombreado_parrafo"),
                           _preguntas(d))))
    yield ("TODAS las opciones con el párrafo sombreado",
           _doc(lambda d: _preguntas(d, opcion=lambda r, i, j, q: marcar_parrafo(q, "sombreado_parrafo"))))
    yield ("palabra clave en negrita dentro del enunciado y la opción (no la opción entera)",
           _doc(lambda d: _preguntas(d, enunciado=lambda r, i: setattr(r, "bold", True),
                                     opcion=lambda r, i, j, q: None)))
    yield ("tabla de opciones con encabezado en negrita y sombreado",
           _doc(lambda d: _tabla_con_encabezado(d)))
    yield ("letras de las opciones (a, b, c, d) todas en negrita",
           _doc(lambda d: _letras_en_negrita(d)))


def _tabla_con_encabezado(d):
    for i, (e, ops, _c) in enumerate(MC, 1):
        d.add_paragraph(f"{i}. {e}")
        t = d.add_table(rows=5, cols=1)
        r = t.cell(0, 0).paragraphs[0].add_run("Opciones")
        r.bold = True
        marcar_celda(t.cell(0, 0), "sombreado_celda")
        for j, o in enumerate(ops):
            t.cell(j + 1, 0).text = f"{L[j]}) {o}"


def _letras_en_negrita(d):
    for i, (e, ops, _c) in enumerate(MC, 1):
        d.add_paragraph(f"{i}. {e}")
        for j, o in enumerate(ops):
            p = d.add_paragraph()
            p.add_run(f"{L[j]})").bold = True
            p.add_run(f" {o}")


def caso_trampa(nombre, raw):
    try:
        res = convertir(raw, payload())
    except Exception as e:                                       # noqa: BLE001
        ok(False, f"trampa «{nombre}»: error {type(e).__name__}: {e}")
        return
    puestas = {k: v for k, v in respuestas(res).items() if v}
    ok(not puestas, f"trampa «{nombre}»: ninguna respuesta inventada {puestas or ''}")


if __name__ == "__main__":
    print("Evaluaciones CON la respuesta marcada: se lee, y es la correcta")
    for nombre, est, marca, etq in casos_positivos():
        caso(est, marca, etq, nombre=nombre)
    print("\nTrampas: formato que NO significa «correcta»")
    for nombre, raw in trampas():
        caso_trampa(nombre, raw)

    print()
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    sys.exit(1 if fallas else 0)
