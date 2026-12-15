"""
test_marcas_pdf.py — La respuesta marcada se lee sin importar cómo esté dibujada en el PDF (3.27).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_marcas_pdf.py

Igual que `test_marcas_ocultas.py` (Word), pero con PDF digitales dibujados con ReportLab: la opción correcta lleva negrita,
color (rojo, verde, azul), resaltado (un rectángulo de color detrás, como lo exporta Word o un lector de PDF), subrayado
(sencillo o doble, una línea dibujada), cursiva, o el fondo de su celda; con las opciones una por renglón, varias en el
mismo renglón, en dos columnas o en una cuadrícula; y con rótulos «a)», «(a)», «A.». La IA se simula en el PEOR caso
(transcribe las preguntas, no marca ninguna respuesta): todo acierto salió del código. Las trampas comprueban que un
formato que NO significa «correcta» (todo en negrita, solo los títulos, relleno gris…) no inventa nada. Sin red ni clave.
"""

import copy
import io
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

from reportlab.lib.pagesizes import LETTER  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
from reportlab.pdfbase.pdfmetrics import stringWidth  # noqa: E402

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


# ── Dibujo ──
FUENTE, NEGRITA, CURSIVA = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"
COLORES = {"rojo": (0.9, 0, 0), "verde": (0, 0.6, 0), "azul": (0, 0.35, 0.75)}
FONDOS = {"resaltado": (1, 1, 0), "resaltado_verde": (0.4, 1, 0.4), "resaltado_celeste": (0.6, 0.9, 1),
          "fondo_celda": (0.78, 0.94, 0.81)}


def texto(c, x, y, s, marca=None, tam=11):
    """Dibuja `s` en (x, y) con la marca; devuelve el ancho."""
    fuente = NEGRITA if marca in ("negrita", "negrita_color") else CURSIVA if marca == "cursiva" else FUENTE
    w = stringWidth(s, fuente, tam)
    if marca in FONDOS:
        c.setFillColorRGB(*FONDOS[marca])
        c.rect(x - 2, y - 3, w + 4, tam + 3, stroke=0, fill=1)
    c.setFillColorRGB(*(COLORES["rojo"] if marca == "negrita_color" else COLORES.get(marca, (0, 0, 0))))
    c.setFont(fuente, tam)
    c.drawString(x, y, s)
    c.setFillColorRGB(0, 0, 0)
    if marca in ("subrayado", "subrayado_doble"):
        c.setStrokeColorRGB(0, 0, 0)
        c.setLineWidth(0.8)
        c.line(x, y - 1.5, x + w, y - 1.5)
        if marca == "subrayado_doble":
            c.line(x, y - 3.5, x + w, y - 3.5)
    return w


def construir(estructura, marca, etiqueta="{l}) {o}", titulos_en_negrita=False):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    ancho, alto = LETTER
    y = alto - 60
    texto(c, 60, y, "Examen parcial", "negrita" if titulos_en_negrita else None, 14)
    y -= 30
    for i, (e, ops, cor) in enumerate(MC, 1):
        if y < 130:
            c.showPage(); y = alto - 60
        texto(c, 60, y, f"{i}. {e}", "negrita" if titulos_en_negrita == "enunciados" else None)
        y -= 18
        et = [etiqueta.format(l=L[j], L=L[j].upper(), o=o) for j, o in enumerate(ops)]
        m = [marca if j == cor else None for j in range(4)]
        if marca == "negrita_todas":
            m = ["negrita"] * 4
        if estructura == "parrafos":
            for j in range(4):
                texto(c, 80, y, et[j], m[j]); y -= 16
        elif estructura == "en_linea":
            x = 80
            for j in range(4):
                x += texto(c, x, y, et[j], m[j]) + 28
            y -= 18
        elif estructura == "dos_columnas":
            for j in range(4):
                texto(c, 80 + (j % 2) * 220, y - (j // 2) * 16, et[j], m[j])
            y -= 34
        elif estructura == "cuadricula":                          # una tabla con líneas, una opción por celda
            c.setStrokeColorRGB(0, 0, 0); c.setLineWidth(0.5)
            for j in range(4):
                x0, y0 = 80 + (j % 2) * 220, y - (j // 2) * 20
                if estructura == "cuadricula" and titulos_en_negrita == "gris":     # toda la cuadrícula en gris: no es una marca
                    c.setFillColorRGB(0.85, 0.85, 0.85); c.rect(x0, y0 - 6, 220, 20, stroke=0, fill=1)
                    c.setFillColorRGB(0, 0, 0)
                if m[j] == "fondo_celda":
                    c.setFillColorRGB(*FONDOS["fondo_celda"]); c.rect(x0, y0 - 6, 220, 20, stroke=0, fill=1)
                    c.setFillColorRGB(0, 0, 0)
                c.rect(x0, y0 - 6, 220, 20, stroke=1, fill=0)
                texto(c, x0 + 4, y0, et[j], None if m[j] == "fondo_celda" else m[j])
            y -= 48
        y -= 10
    c.save()
    return buf.getvalue()


def convertir(raw, pl):
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
    return pipeline.parse_document(raw, "t.pdf", progress=lambda e: None, ia_cache={})


def respuestas(res):
    return {str(k): (a.get("answer") or "") for k, a in res["answer_key"].items()
            if (a.get("answer") or "") != "SIN_RESPUESTA"}


def caso(nombre, estructura, marca, etiqueta="{l}) {o}"):
    try:
        res = convertir(construir(estructura, marca, etiqueta), payload())
    except Exception as e:                                       # noqa: BLE001
        ok(False, f"{nombre}: error {type(e).__name__}: {e}")
        return
    got, esp = respuestas(res), esperado()
    bien = sum(1 for k, v in esp.items() if got.get(k) == v)
    mal = sum(1 for k, v in esp.items() if got.get(k) and got.get(k) != v)
    ok(bien == len(esp) and mal == 0, f"{nombre}: {bien}/{len(esp)}" + (f", {mal} MAL" if mal else ""))


MARCAS = ("negrita", "rojo", "verde", "azul", "negrita_color", "resaltado", "resaltado_verde", "resaltado_celeste",
          "subrayado", "subrayado_doble", "cursiva")


def casos_positivos():
    for est in ("parrafos", "en_linea", "dos_columnas", "cuadricula"):
        for marca in MARCAS + (("fondo_celda",) if est == "cuadricula" else ()):
            yield f"{est} + {marca}", est, marca, "{l}) {o}"
    for etq in ("{L}. {o}", "({l}) {o}", "{L}) {o}", "{l}. {o}"):
        for marca in ("negrita", "subrayado", "rojo", "resaltado"):
            yield f"rótulo «{etq}» + {marca}", "parrafos", marca, etq


def trampas():
    """(nombre, pdf): ninguna respuesta puede salir de estos formatos."""
    yield "nada marcado", construir("parrafos", None)
    yield "solo el título en negrita", construir("parrafos", None, titulos_en_negrita=True)
    yield "todos los enunciados en negrita", construir("parrafos", None, titulos_en_negrita="enunciados")
    yield "cuadrícula con todas las celdas en gris", construir("cuadricula", None, titulos_en_negrita="gris")
    yield "cuadrícula con todas las opciones en negrita", construir("cuadricula", "negrita_todas")
    yield "una sola pregunta marcada de las seis", _una_marcada()
    yield "todas las opciones en negrita", _todas("negrita")
    yield "todas las opciones en rojo", _todas("rojo")
    yield "todas las opciones resaltadas", _todas("resaltado")
    yield "todas las opciones subrayadas", _todas("subrayado")
    yield "opciones en cursiva en 2 de 6 (términos)", _algunas("cursiva", {1, 4})
    yield "opciones en negrita en 1 de cada 6 (palabra clave)", _algunas("negrita", {2})


def _con(marcador):
    """PDF de las 6 preguntas donde `marcador(i, j)` dice qué marca lleva la opción j de la pregunta i (o None)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    y = LETTER[1] - 60
    texto(c, 60, y, "Examen parcial", None, 14)
    y -= 30
    for i, (e, ops, _cor) in enumerate(MC):
        texto(c, 60, y, f"{i + 1}. {e}"); y -= 18
        for j, o in enumerate(ops):
            texto(c, 80, y, f"{L[j]}) {o}", marcador(i, j)); y -= 16
        y -= 10
    c.save()
    return buf.getvalue()


def _una_marcada():
    return _con(lambda i, j: "negrita" if (i == 0 and j == 1) else None)


def _todas(marca):
    return _con(lambda i, j: marca)


def _algunas(marca, preguntas):
    return _con(lambda i, j: marca if (i in preguntas and j == 1) else None)


def caso_trampa(nombre, raw):
    try:
        res = convertir(raw, payload())
    except Exception as e:                                       # noqa: BLE001
        ok(False, f"trampa «{nombre}»: error {type(e).__name__}: {e}")
        return
    puestas = {k: v for k, v in respuestas(res).items() if v}
    ok(not puestas, f"trampa «{nombre}»: ninguna respuesta inventada {puestas or ''}")


if __name__ == "__main__":
    print("PDF CON la respuesta marcada: se lee, y es la correcta")
    for nombre, est, marca, etq in casos_positivos():
        caso(nombre, est, marca, etq)
    print("\nTrampas: formato que NO significa «correcta»")
    for nombre, raw in trampas():
        caso_trampa(nombre, raw)
    print()
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    sys.exit(1 if fallas else 0)
