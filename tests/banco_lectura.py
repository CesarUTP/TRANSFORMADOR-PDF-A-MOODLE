"""
banco_lectura.py — Documentos difíciles de leer, hechos al vuelo, para `test_lectura_documentos.py` y `test_cotejo.py`.

Todos traen las mismas 12 preguntas (`EXAMEN`), así que se sabe qué tiene que llegar a la IA, entero y en orden. La IA se
simula: transcribe bien y no marca ninguna respuesta (o se equivoca a propósito, en test_cotejo.py). Sin red ni clave.
"""

import base64
import copy
import io
import logging
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402
from docx.oxml import parse_xml  # noqa: E402
from docx.shared import Cm  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from reportlab.lib.pagesizes import LETTER  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfbase.pdfmetrics import stringWidth  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import pipeline  # noqa: E402


class _Proveedor:
    def comprobar_listo(self):
        return None


pipeline.ia_proveedor.proveedor_actual = lambda: _Proveedor()
pipeline.NORMALIZER_MODE = "json"
pipeline.extract_missing = lambda *a, **k: []

LETRAS = "abcdefgh"
EXAMEN = [
    ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"], 1),
    ("¿Qué gas absorben las plantas durante la fotosíntesis que ocurre en los cloroplastos de sus hojas verdes?",
     ["Oxígeno molecular disuelto en el agua", "Nitrógeno atmosférico fijado por bacterias",
      "Dióxido de carbono tomado del aire que las rodea", "Helio liberado por el suelo"], 2),
    ("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco", "Ocho", "Siete"], 0),
    ("¿Qué órgano bombea la sangre en el cuerpo humano?", ["Pulmón", "Hígado", "Riñón", "Corazón"], 3),
    ("¿En qué unidad se mide la resistencia eléctrica de un conductor metálico cuando circula por él una corriente continua?",
     ["Voltio", "Ohmio", "Amperio", "Vatio"], 1),
    ("¿Qué instrumento mide la presión atmosférica?", ["Termómetro", "Higrómetro", "Barómetro", "Anemómetro"], 2),
    ("¿Cuál de los siguientes metales es líquido a temperatura ambiente?",
     ["Hierro", "Mercurio metálico", "Cobre", "Plomo"], 1),
    ("¿Qué científico formuló la ley de la gravitación universal?", ["Newton", "Darwin", "Pasteur", "Mendel"], 0),
    ("Seleccione la afirmación correcta sobre la oferta y la demanda en un mercado competitivo.",
     ["El precio sube cuando la demanda aumenta y la oferta se mantiene", "El precio baja siempre que aumenta la demanda",
      "La oferta nunca depende del precio", "El mercado fija la cantidad por decreto"], 0),
    ("¿Qué figura literaria compara dos elementos usando la palabra «como»?",
     ["Metáfora", "Hipérbole", "Anáfora", "Símil"], 3),
    ("¿En qué año llegó el ser humano a la Luna por primera vez?", ["1959", "1965", "1969", "1972"], 2),
    ("¿Cuál es el resultado de sumar los ángulos internos de un triángulo?",
     ["90 grados", "180 grados", "270 grados", "360 grados"], 1),
]
_VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
          "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "", "retroalimentacion": "",
          "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False, "pagina": 1,
          "confianza": "alta"}


def payload(examen=EXAMEN):
    return {"es_examen": True, "preguntas": [
        {**_VACIA, "orden": i, "tipo": "multichoice", "enunciado": e,
         "opciones": [{"letra_original": LETRAS[j], "texto": o, "correcta": False} for j, o in enumerate(ops)]}
        for i, (e, ops, _c) in enumerate(examen, 1)]}


def convertir(raw, nombre, respuesta=None):
    """(resultado, texto que recibió la IA)."""
    visto = {"texto": ""}

    def ia(texto, _imagenes, **_k):
        visto["texto"] = texto
        return copy.deepcopy(respuesta or payload())
    pipeline.extract_structured = ia
    return pipeline.parse_document(raw, nombre), visto["texto"]


def limpio(s):
    return " ".join(unicodedata.normalize("NFC", re.sub(r"⟦/?[^⟧]*⟧", "", s)).split())


def fallos_de_lectura(texto, examen=EXAMEN):
    """Los enunciados y opciones que no llegaron enteros, seguidos y en su orden."""
    todo, fallos, desde = limpio(texto), [], 0
    for i, (e, ops, _c) in enumerate(examen, 1):
        k = todo.find(limpio(e), desde)
        if k < 0:
            fallos.append(f"{i}")
            continue
        desde = k + len(limpio(e))
        for j, o in enumerate(ops):
            k = todo.find(limpio(o), desde)
            if k < 0 or k - desde > 60:
                fallos.append(f"{i}{LETRAS[j]}")
            else:
                desde = k + len(limpio(o))
    return fallos


def respuestas(r, examen=EXAMEN):
    """(bien, mal, sin respuesta)."""
    bien = mal = vacias = 0
    por_enunciado = {q["data"].get("stem"): q for q in r["questions"]}
    for e, ops, c in examen:
        q = por_enunciado.get(e)
        a = (r["answer_key"].get(q["num"]) or {}).get("answer", "") if q else ""
        if not a:
            vacias += 1
        elif a == ops[c]:
            bien += 1
        else:
            mal += 1
    return bien, mal, vacias


# ── PDF ────────────────────────────────────────────────────────────────────

def _partir(texto, tam, ancho, fuente="Helvetica"):
    renglones, actual = [], ""
    for p in texto.split():
        if actual and stringWidth(f"{actual} {p}", fuente, tam) > ancho:
            renglones.append(actual)
            actual = p
        else:
            actual = f"{actual} {p}".strip()
    return renglones + [actual]


def normal(c, x, y, t, tam, _bien):
    c.setFont("Helvetica", tam)
    c.drawString(x, y, t)


def negrita(c, x, y, t, tam, bien):
    c.setFont("Helvetica-Bold" if bien else "Helvetica", tam)
    c.drawString(x, y, t)


def ovalo(c, x, y, t, tam, bien):
    normal(c, x, y, t, tam, bien)
    if bien:
        c.ellipse(x - 3, y - 4, x + 11, y + 10, stroke=1, fill=0)


def sombra(c, x, y, t, tam, bien):
    """Negrita falsa: cada letra dibujada dos veces."""
    normal(c, x, y, t, tam, bien)
    c.drawString(x + 0.3, y, t)


def sin_espacios(c, x, y, t, tam, _bien):
    """Como LaTeX: los espacios no se escriben, son un salto de posición."""
    c.setFont("Helvetica", tam)
    for p in t.split():
        c.drawString(x, y, p)
        x += stringWidth(p, "Helvetica", tam) + tam * 0.25


def tilde_suelta(c, x, y, t, tam, _bien):
    """Como LaTeX sin T1: la tilde es otro signo, encima de la letra."""
    c.setFont("Helvetica", tam)
    letras = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n"}
    for ch in t:
        base = letras.get(ch, ch)
        w = stringWidth(base, "Helvetica", tam)
        if ch in letras:
            signo = "˜" if ch == "ñ" else "´"
            c.drawString(x + (w - stringWidth(signo, "Helvetica", tam)) / 2, y, signo)
        c.drawString(x, y, base)
        x += w


def pdf(dibujar=normal, columnas=1, examen=EXAMEN, gap=24, encabezado=None, girar=0):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=LETTER)
    ancho, alto = LETTER
    m, tam = 50, 10
    cw = (ancho - 2 * m - gap * (columnas - 1)) / columnas
    col, y, pagina = 0, alto - 70, 1

    def adornos():
        if encabezado:
            c.setFont("Helvetica", 8)
            c.drawString(m, alto - 30, encabezado)
            c.drawCentredString(ancho / 2, 25, f"Página {pagina} de 3")
        if girar:
            c.setPageRotation(girar)
    adornos()
    for i, (e, ops, correcta) in enumerate(examen, 1):
        renglones = [(0, r, False) for r in _partir(f"{i}. {e}", tam, cw)]
        for j, o in enumerate(ops):
            renglones += [(14, r, j == correcta) for r in _partir(f"{LETRAS[j]}) {o}", tam, cw - 14)]
        if y - 13 * len(renglones) < m:
            col, y = col + 1, alto - 70
            if col == columnas:
                col, pagina = 0, pagina + 1
                c.showPage()
                adornos()
        for dx, r, bien in renglones:
            dibujar(c, m + col * (cw + gap) + dx, y, r, tam, bien)
            y -= 13
        y -= 6
    c.save()
    return b.getvalue()


# ── Imágenes que dicen de qué pregunta son ─────────────────────────────────

CON_IMAGEN = (1, 3, 4, 7, 8, 11, 12)


def figura(n, w=200, h=120):
    im = Image.new("RGB", (w, h), (235, 240, 250))
    d = ImageDraw.Draw(im)
    for b in range(4):
        d.rectangle([b * w // 4 + 8, 20, (b + 1) * w // 4 - 8, h - 20], fill=(20, 20, 60) if n >> b & 1 else (250, 200, 60))
    return im


def leer_figura(b64):
    im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    w, h = im.size
    return sum(1 << b for b in range(4) if sum(im.getpixel((int((b + 0.5) * w / 4), h // 2))) < 250)


def _chulo(c, x, y):
    """Dibujado a mano, con dos trazos: no está en el texto, solo se ve."""
    c.setLineWidth(1.6)
    c.line(x - 13, y + 4, x - 9, y)
    c.line(x - 9, y, x - 3, y + 10)
    c.setLineWidth(1)


def pdf_con_imagenes(columnas, donde, chulos=False, final=""):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=LETTER)
    ancho, alto = LETTER
    m, gap, iw, ih = 50, 24, 110, 66
    cw = (ancho - 2 * m - gap * (columnas - 1)) / columnas
    col, y = 0, alto - 70
    for i, (e, ops, _c) in enumerate(EXAMEN, 1):
        lleva = i in CON_IMAGEN
        renglones = _partir(f"{i}. {e}", 10, cw)
        if y - 13 * (len(renglones) + len(ops)) - 10 - (ih + 10 if lleva and donde != "al lado" else 0) < m:
            col, y = col + 1, alto - 70
            if col == columnas:
                col = 0
                c.showPage()
        x = m + col * (cw + gap)

        def poner(px, py, i=i):
            c.drawImage(ImageReader(figura(i)), px, py - ih + 8, iw, ih)
        c.setFont("Helvetica", 10)
        if lleva and donde == "encima":
            poner(x + 10, y)
            y -= ih + 8
        for r in renglones:
            c.drawString(x, y, r)
            y -= 13
        if lleva and donde == "bajo el enunciado":
            poner(x + 10, y)
            y -= ih + 8
        if lleva and donde == "al lado":
            poner(x + cw - iw, y + 2)
        for j, o in enumerate(ops):
            c.drawString(x + 12, y, f"{LETRAS[j]}) {o}")
            if chulos and j == _c:
                _chulo(c, x + 12, y)
            y -= 13
        if lleva and donde == "tras las opciones":
            poner(x + 10, y)
            y -= ih + 8
        y -= 10
    c.drawString(50, 30, final)
    c.save()
    return b.getvalue()


# ── Word ───────────────────────────────────────────────────────────────────

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def guardar(d):
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def word(opcion=None, examen=EXAMEN):
    """`opcion(parrafo, texto con su letra, es la correcta)` escribe cada opción."""
    d = docx.Document()
    for i, (e, ops, c) in enumerate(examen, 1):
        d.add_paragraph(f"{i}. {e}")
        for j, o in enumerate(ops):
            p = d.add_paragraph()
            (opcion or (lambda p, t, _b: p.add_run(t)))(p, f"{LETRAS[j]}) {o}", j == c)
    return guardar(d)


def cambiar_partes(raw, cambio, renombrar=None, nuevas=None):
    b = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as o:
        for i in z.infolist():
            o.writestr((renombrar or {}).get(i.filename, i.filename), cambio(i.filename, z.read(i.filename)))
        for nombre, datos in (nuevas or {}).items():
            o.writestr(nombre, datos)
    return b.getvalue()


def word_estricto():
    raro = ((b"http://schemas.openxmlformats.org/wordprocessingml/2006/main", b"http://purl.oclc.org/ooxml/wordprocessingml/main"),
            (b"http://schemas.openxmlformats.org/officeDocument/2006/relationships",
             b"http://purl.oclc.org/ooxml/officeDocument/relationships"))

    def f(_n, datos):
        for a, b in raro:
            datos = datos.replace(a, b)
        return datos
    return cambiar_partes(word(), f)


def word_document2():
    return cambiar_partes(word(), lambda _n, x: x.replace(b"word/document.xml", b"word/document2.xml"),
                          {"word/document.xml": "word/document2.xml", "word/_rels/document.xml.rels": "word/_rels/document2.xml.rels"})


def word_en_controles(fila=False):
    """Una tabla cuyas celdas (o filas) van dentro de un control de contenido."""
    d = docx.Document()
    t = d.add_table(rows=0, cols=2)
    for i, (e, ops, _c) in enumerate(EXAMEN, 1):
        r = t.add_row()
        r.cells[0].text, r.cells[1].text = str(i), e
        for j, o in enumerate(ops):
            r.cells[1].add_paragraph(f"{LETRAS[j]}) {o}")
        el = r._tr if fila else r.cells[1]._tc
        s = parse_xml(f"<w:sdt {_W}><w:sdtPr/><w:sdtContent/></w:sdt>")
        el.addprevious(s)
        s[1].append(el)
    return guardar(d)


def word_a_columnas():
    """Una tabla que solo acomoda la hoja: seis preguntas en cada celda."""
    d = docx.Document()
    t = d.add_table(rows=1, cols=2)
    for k in range(2):
        for i in range(k * 6, k * 6 + 6):
            e, ops, c = EXAMEN[i]
            t.rows[0].cells[k].add_paragraph(f"{i + 1}. {e}")
            for j, o in enumerate(ops):
                t.rows[0].cells[k].add_paragraph().add_run(f"{LETRAS[j]}) {o}").bold = j == c
    return guardar(d)


def casilla(p, t, bien):
    p.add_run(("☒ " if bien else "☐ ") + t)


def casilla_heredada(p, t, bien):
    r = p.add_run()
    for x in (f'<w:fldChar {_W} w:fldCharType="begin"><w:ffData><w:checkBox><w:sizeAuto/><w:default w:val="{int(bien)}"/>'
              "</w:checkBox></w:ffData></w:fldChar>", f"<w:instrText {_W}> FORMCHECKBOX </w:instrText>",
              f'<w:fldChar {_W} w:fldCharType="end"/>'):
        r._r.append(parse_xml(x))
    p.add_run(" " + t)


def casilla_wingdings(p, t, bien):
    p.add_run()._r.append(parse_xml(f'<w:sym {_W} w:font="Wingdings" w:char="{"F0FE" if bien else "F0A8"}"/>'))
    p.add_run(" " + t)


def word_con_imagenes(donde, ancho_cm=9):
    d = docx.Document()
    tabla = d.add_table(rows=0, cols=3) if donde == "una pregunta por fila" else None

    def poner(parrafo, i, cm=ancho_cm):
        f = io.BytesIO()
        figura(i).save(f, "PNG")
        f.seek(0)
        parrafo.add_run().add_picture(f, width=Cm(cm))
    for i, (e, ops, _c) in enumerate(EXAMEN, 1):
        lleva = i in CON_IMAGEN
        if tabla is not None:
            celdas = tabla.add_row().cells
            celdas[0].text, celdas[1].text = f"{i}.", e
            for j, o in enumerate(ops):
                celdas[1].add_paragraph(f"{LETRAS[j]}) {o}")
            if lleva:
                poner(celdas[2].paragraphs[0], i, 4)
            continue
        if lleva and donde == "encima":
            poner(d.add_paragraph(), i)
        d.add_paragraph(f"{i}. {e}")
        if lleva and donde == "bajo el enunciado":
            poner(d.add_paragraph(), i)
        for j, o in enumerate(ops):
            d.add_paragraph(f"{LETRAS[j]}) {o}")
        if lleva and donde == "tras las opciones":
            poner(d.add_paragraph(), i)
    return guardar(d)


def word_mixto():
    """Un emparejamiento en una tabla, un «Completar» con su figura y otra figura: (el Word, lo que devuelve una IA que lee bien)."""
    d = docx.Document()
    d.add_paragraph("1. ¿Cuántos lados tiene un hexágono regular?")
    f = io.BytesIO()
    figura(1).save(f, "PNG")
    f.seek(0)
    d.add_paragraph().add_run().add_picture(f, width=Cm(9))
    for o in ("a) Seis", "b) Cinco"):
        d.add_paragraph(o)
    d.add_paragraph("2. Relacione cada país con su capital.")
    t = d.add_table(rows=0, cols=2)
    for a, b in (("Columna A", "Columna B"), ("1. Francia", "a. Roma"), ("2. Italia", "b. París"), ("3. Argentina", "c. Lima")):
        celdas = t.add_row().cells
        celdas[0].text, celdas[1].text = a, b
    d.add_paragraph("3. Complete: El corazón bombea ______ (sangre / aire / agua) y los pulmones toman ______ (oxígeno / helio).")
    f = io.BytesIO()
    figura(3).save(f, "PNG")
    f.seek(0)
    d.add_paragraph().add_run().add_picture(f, width=Cm(9))
    hueco = lambda m, *ops: {"marcador": m, "opciones": [{"letra_original": "", "texto": o, "correcta": False} for o in ops]}  # noqa: E731
    return guardar(d), {"es_examen": True, "preguntas": [
        payload([("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco"], 0)])["preguntas"][0],
        {**_VACIA, "orden": 2, "tipo": "matching", "enunciado": "Relacione cada país con su capital.",
         "items_izquierda": ["Francia", "Italia", "Argentina"], "items_derecha": ["Roma", "París", "Lima"]},
        {**_VACIA, "orden": 3, "tipo": "cloze", "enunciado": "Complete: El corazón bombea [A] y los pulmones toman [B].",
         "huecos": [hueco("A", "sangre", "aire", "agua"), hueco("B", "oxígeno", "helio")]}]}


# ── TXT ────────────────────────────────────────────────────────────────────

def txt(opcion=lambda letra, texto, _bien: f"{letra}) {texto}", examen=EXAMEN):
    return "\n".join(f"{i}. {e}\n" + "\n".join(opcion(LETRAS[j], o, j == c) for j, o in enumerate(ops))
                     for i, (e, ops, c) in enumerate(examen, 1))
