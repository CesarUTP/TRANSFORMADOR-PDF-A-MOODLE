"""
test_motor_marcas.py — El código encuentra la respuesta que marcó el docente, en Word, PDF y TXT (3.15).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_motor_marcas.py

La IA se simula en el PEOR caso: transcribe bien las preguntas pero no marca ninguna respuesta ni copia la clave.
Todo lo que sale con respuesta lo encontró el código en el documento: negrita, subrayado, color, resaltado, «X» o
«*» o «✓» junto a la opción, «(correcta)», la letra sola en negrita, la clave en tabla o en un renglón al final,
«Respuesta: b» debajo, las letras escritas en el pareo y el V/F escrito delante. También las trampas: documentos
SIN respuestas donde el código no debe poner ninguna. Y los logos del membrete, que no son imágenes del examen.
Sin red ni la clave de Gemini.
"""

import copy
import io
import logging
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402
from docx.enum.text import WD_COLOR_INDEX  # noqa: E402
from docx.shared import Cm, RGBColor  # noqa: E402
from PIL import Image  # noqa: E402
from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import extractor  # noqa: E402
import extractor_docx  # noqa: E402
import imagenes  # noqa: E402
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

# ── El examen: 6 de selección múltiple, 2 de verdadero o falso y un pareo ──
MC = [
    ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"], 1),
    ("¿Qué gas absorben las plantas en la fotosíntesis?", ["Oxígeno", "Nitrógeno", "Dióxido de carbono", "Helio"], 2),
    ("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco", "Ocho", "Siete"], 0),
    ("¿Qué órgano bombea la sangre en el cuerpo humano?", ["Pulmón", "Hígado", "Riñón", "Corazón"], 3),
    ("¿En qué unidad se mide la resistencia eléctrica?", ["Voltio", "Ohmio", "Amperio", "Vatio"], 1),
    ("¿Qué instrumento mide la presión atmosférica?", ["Termómetro", "Higrómetro", "Barómetro", "Anemómetro"], 2),
]
VF = [("El agua hierve a 100 grados Celsius al nivel del mar.", True),
      ("La Luna tiene luz propia que emite durante la noche.", False)]
PAREO_A = ["Capital de Francia", "Capital de Japón", "Capital de Italia", "Capital de Egipto"]
PAREO_B = ["Roma", "El Cairo", "París", "Tokio"]
PAREO = {1: 3, 2: 4, 3: 1, 4: 2}     # 1-c 2-d 3-a 4-b
L = "abcd"
VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
         "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "",
         "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False,
         "pagina": 1, "confianza": "alta"}


def mc(orden, enunciado, opciones):
    return {**VACIA, "orden": orden, "tipo": "multichoice", "enunciado": enunciado,
            "opciones": [{"letra_original": L[j], "texto": o, "correcta": False} for j, o in enumerate(opciones)]}


def payload():
    pre = [mc(i, e, ops) for i, (e, ops, _c) in enumerate(MC, 1)]
    pre += [{**VACIA, "orden": k, "tipo": "truefalse", "enunciado": e} for k, (e, _v) in enumerate(VF, len(MC) + 1)]
    pre.append({**VACIA, "orden": len(pre) + 1, "tipo": "matching",
                "enunciado": "Relacione cada país con su capital escribiendo la letra en la línea.",
                "items_izquierda": PAREO_A, "items_derecha": PAREO_B})
    return {"es_examen": True, "preguntas": pre}


def esperado():
    out = {str(i): ops[c] for i, (_e, ops, c) in enumerate(MC, 1)}
    out.update({str(k): "verdadero" if v else "falso" for k, (_e, v) in enumerate(VF, len(MC) + 1)})
    out[str(len(MC) + len(VF) + 1)] = "; ".join(f"{a}-{L[b - 1]}" for a, b in PAREO.items())
    return out


# Cómo marca el docente la opción correcta. Un renglón es una lista de tramos (texto, formato).
def opcion(j, texto, correcta, estilo):
    et = f"{L[j]}) "
    if not correcta:
        return [(et + texto, set())]
    return {
        "negrita": [(et + texto, {"b"})], "subrayado": [(et + texto, {"u"})], "rojo": [(et + texto, {"rojo"})],
        "verde": [(et + texto, {"verde"})], "resaltado": [(et + texto, {"amarillo"})],
        "x_delante": [("X " + et + texto, set())], "x_detras": [(et + texto + "   X", set())],
        "asterisco": [("*" + et + texto, set())], "check": [(et + texto + " ✓", set())],
        "correcta_txt": [(et + texto + " (correcta)", set())], "letra_negrita": [(et, {"b"}), (texto, set())],
        "rojo_negrita": [(et + texto, {"rojo", "b"})],
    }.get(estilo, [(et + texto, set())])


# Lo que se espera por estilo: (aciertos en Word y PDF, aciertos en TXT). Un TXT no lleva formato: con negrita,
# color o subrayado solo se recuperan el V/F escrito delante y las letras del pareo.
FORMATO = ("negrita", "subrayado", "rojo", "verde", "resaltado", "letra_negrita", "rojo_negrita")
ESTILOS = {**{e: (9, 3) for e in FORMATO},
           **{e: (9, 9) for e in ("x_delante", "x_detras", "asterisco", "check", "correcta_txt", "tabla_clave",
                                 "respuesta_debajo")},
           "linea_clave": (8, 8),        # la clave de un renglón no trae el pareo
           "sin_marca": (0, 0)}
SIN_LETRAS = ("sin_marca", "tabla_clave", "linea_clave")


def renglones(estilo):
    r = [[("UNIVERSIDAD DE PRUEBA — Examen parcial", {"b"})], [("Nombre: ____________________", set())],
         [("I PARTE. Selección múltiple. Encierre la respuesta correcta.", {"b"})]]
    for i, (e, ops, c) in enumerate(MC, 1):
        r.append([(f"{i}. {e}", {"b"})])          # enunciados en negrita: NO son una marca de respuesta
        r += [opcion(j, o, j == c, estilo) for j, o in enumerate(ops)]
        if estilo == "respuesta_debajo":
            r.append([(f"Respuesta: {L[c]}", set())])
    r.append([("II PARTE. Verdadero o falso.", {"b"})])
    for k, (e, v) in enumerate(VF, len(MC) + 1):
        if estilo in SIN_LETRAS:
            r.append([(f"{k}. ______ {e}", set())])
        elif estilo == "respuesta_debajo":
            r += [[(f"{k}. {e}", set())], [(f"Respuesta: {'V' if v else 'F'}", set())]]
        else:
            fmt = {"b", "u"} if estilo in ("negrita", "subrayado", "letra_negrita") else (
                {"rojo"} if "rojo" in estilo else set())
            r.append([(f"{k}. ", set()), ("V" if v else "F", fmt), (f"  {e}", set())])
    n = len(MC) + len(VF) + 1
    r += [[("III PARTE. Pareo.", {"b"})],
          [(f"{n}. Relacione cada país con su capital escribiendo la letra en la línea.", {"b"})]]
    for a, txt in enumerate(PAREO_A, 1):
        cod = "___" if estilo in SIN_LETRAS else L[PAREO[a] - 1]
        r.append([(f"{a}. {txt}  ", set()), (f"( {cod} )", {"rojo"} if "rojo" in estilo else set())])
    r += [[(f"{L[b]}. {txt}", set())] for b, txt in enumerate(PAREO_B)]
    if estilo == "linea_clave":
        partes = [f"{i}-{L[c].upper()}" for i, (_e, _o, c) in enumerate(MC, 1)]
        partes += [f"{k}-{'V' if v else 'F'}" for k, (_e, v) in enumerate(VF, len(MC) + 1)]
        r.append([("Clave: " + ", ".join(partes), set())])
    return r


def tabla_clave():
    filas = [["Pregunta", "Respuesta"]]
    filas += [[str(i), L[c].upper()] for i, (_e, _o, c) in enumerate(MC, 1)]
    filas += [[str(k), "V" if v else "F"] for k, (_e, v) in enumerate(VF, len(MC) + 1)]
    filas += [[str(len(MC) + len(VF) + 1), " ".join(f"{a}-{L[b - 1]}" for a, b in PAREO.items())]]
    return filas


def a_docx(estilo):
    d = docx.Document()
    for ren in renglones(estilo):
        p = d.add_paragraph()
        for t, f in ren:
            run = p.add_run(t)
            run.bold, run.underline = "b" in f, "u" in f
            if "rojo" in f:
                run.font.color.rgb = RGBColor.from_string("FF0000")
            if "verde" in f:
                run.font.color.rgb = RGBColor.from_string("00A000")
            if "amarillo" in f:
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    if estilo == "tabla_clave":
        d.add_paragraph("RESPUESTAS")
        filas = tabla_clave()
        t = d.add_table(rows=len(filas), cols=2)
        for i, fila in enumerate(filas):
            for j, v in enumerate(fila):
                t.cell(i, j).text = v
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


FUENTES = ROOT / "backend" / "fuentes"
if (FUENTES / "DejaVuSans.ttf").exists():
    pdfmetrics.registerFont(TTFont("DV", str(FUENTES / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DVB", str(FUENTES / "DejaVuSans-Bold.ttf")))
    NORMAL, NEGRITA = "DV", "DVB"
else:
    NORMAL, NEGRITA = "Helvetica", "Helvetica-Bold"


def a_pdf(estilo):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    _w, h = letter
    y = h - 60
    for ren in renglones(estilo):
        if y < 60:
            c.showPage()
            y = h - 60
        x = 60
        for t, f in ren:
            fuente = NEGRITA if "b" in f else NORMAL
            c.setFont(fuente, 10.5)
            ancho = pdfmetrics.stringWidth(t, fuente, 10.5)
            if "amarillo" in f:
                c.setFillColorRGB(1, 1, 0)
                c.rect(x - 1, y - 3, ancho + 2, 13, stroke=0, fill=1)
            col = (1, 0, 0) if "rojo" in f else (0, 0.63, 0) if "verde" in f else (0, 0, 0)
            c.setFillColorRGB(*col)
            c.drawString(x, y, t)
            if "u" in f:
                c.setStrokeColorRGB(*col)
                c.line(x, y - 2, x + ancho, y - 2)
            x += ancho
        c.setFillColorRGB(0, 0, 0)
        y -= 17
    if estilo == "tabla_clave":
        c.showPage()
        y = h - 60
        c.setFont(NEGRITA, 11)
        c.drawString(60, y, "RESPUESTAS")
        y -= 20
        for fila in tabla_clave():
            c.setFont(NORMAL, 10.5)
            c.drawString(60, y, fila[0])
            c.drawString(160, y, fila[1])
            c.rect(55, y - 5, 100, 17)
            c.rect(155, y - 5, 200, 17)
            y -= 17
    c.save()
    return buf.getvalue()


def a_txt(estilo):
    out = ["".join(t for t, _f in ren) for ren in renglones(estilo)]
    if estilo == "tabla_clave":       # la tabla copiada de un Word a un TXT: columnas separadas por tabuladores
        out += ["RESPUESTAS"] + [f"{a}\t{b}" for a, b in tabla_clave()]
    return "\n".join(out).encode("utf-8")


def convertir(raw, nombre, pl):
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
    return pipeline.parse_document(raw, nombre, progress=lambda e: None, ia_cache={})


def respuestas(res):
    sal = {}
    for k, a in res["answer_key"].items():
        v = a.get("answer") or ""
        sal[str(k)] = "" if v == "SIN_RESPUESTA" else (str(v).lower() if a.get("type") == "truefalse" else v)
    return sal


# ── 1. Cada forma de marcar, en los tres formatos ──
print("Cada forma de marcar la respuesta (IA que no marca nada)")
ESP = esperado()
for estilo, (en_doc, en_txt) in ESTILOS.items():
    for fmt, gen in (("docx", a_docx), ("pdf", a_pdf), ("txt", a_txt)):
        res = convertir(gen(estilo), f"examen.{fmt}", payload())
        sal = respuestas(res)
        bien = sum(1 for k in ESP if sal.get(k) == ESP[k])
        malas = {k: sal.get(k) for k in ESP if sal.get(k) not in ("", None, ESP[k])}
        quiere = en_txt if fmt == "txt" else en_doc
        ok(not malas and bien == quiere and len(res["questions"]) == 9,
           f"{estilo} en {fmt}: {bien}/9 (se esperaban {quiere}), ninguna equivocada {malas or ''}")
        if estilo == "x_delante" and fmt == "docx":
            aviso = res.get("color_marks_notice") or ""
            ok("la marca escrita junto a la opción" in aviso and " y " in aviso and "“" not in aviso,
               f"el aviso nombra las marcas en una lista natural («… y …»): {aviso[:90]}")
            textos = [o for q in res["questions"] for o in (q["data"].get("options") or {}).values()]
            ok(not any(re.match(r"^\s*X\b", t) for t in textos), "la «X» escrita no queda en el texto de la opción")
        if estilo == "sin_marca" and fmt == "docx":
            ok(not (res.get("color_marks_notice") or ""),
               "los enunciados en negrita no cuentan como marca de respuesta (sin aviso)")
            ok(not res["skipped_questions"], "sin respuesta, las preguntas entran al editor (no se omiten)")

# ── 2. Trampas: nada marcado, nada se inventa ──
print("\nTrampas: documentos sin respuestas")


def trampa(nombre, texto, preguntas, formatos=("txt", "docx")):
    for fmt in formatos:
        if fmt == "txt":
            raw = texto.encode()
        else:
            d = docx.Document()
            for linea in texto.splitlines():
                d.add_paragraph(linea)
            b = io.BytesIO()
            d.save(b)
            raw = b.getvalue()
        res = convertir(raw, "t." + fmt, {"es_examen": True, "preguntas": preguntas})
        puestas = {k: v for k, v in respuestas(res).items() if v and "abierta" not in v}
        ok(not puestas, f"{nombre} ({fmt}): ninguna respuesta inventada {puestas or ''}")


trampa("una opción «Eje X»",
       "1. ¿Qué eje es horizontal en el plano cartesiano?\na) Eje X\nb) Eje Y\nc) Eje Z\n"
       "2. ¿Cuál es el eje vertical en un gráfico típico?\na) Eje Y\nb) Eje X\nc) Eje W\n",
       [mc(1, "¿Qué eje es horizontal en el plano cartesiano?", ["Eje X", "Eje Y", "Eje Z"]),
        mc(2, "¿Cuál es el eje vertical en un gráfico típico?", ["Eje Y", "Eje X", "Eje W"])])
trampa("«Respuestas cortas:» como título de parte",
       "I PARTE\n1. ¿Cuál es el planeta más grande del sistema solar?\na) Marte\nb) Júpiter\nc) Venus\n"
       "Respuestas cortas: conteste en una línea.\n2. A partir de la tabla, ¿cuál es la capital?\n"
       "3. B es un punto del plano. ¿Qué es?\n4. C es una constante. Diga cuál.\n",
       [mc(1, MC[0][0], ["Marte", "Júpiter", "Venus"])]
       + [{**VACIA, "orden": k, "tipo": "shortanswer", "enunciado": e} for k, e in (
           (2, "A partir de la tabla, ¿cuál es la capital?"), (3, "B es un punto del plano. ¿Qué es?"),
           (4, "C es una constante. Diga cuál."))])
trampa("verdadero o falso que empieza con V o F",
       "1. ______ F es la fuerza que actúa sobre un cuerpo en movimiento.\n"
       "2. ______ V representa el voltaje en la ley de Ohm aplicada.\n3. ( ) Verdadero ( ) Falso El sol es una estrella.\n",
       [{**VACIA, "orden": k, "tipo": "truefalse", "enunciado": e} for k, e in (
           (1, "F es la fuerza que actúa sobre un cuerpo en movimiento."),
           (2, "V representa el voltaje en la ley de Ohm aplicada."), (3, "El sol es una estrella."))])
def _docx_de_texto(texto):
    d = docx.Document()
    for linea in texto.splitlines():
        d.add_paragraph(linea)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


# Partes que reinician la numeración: desde la 3.27 la clave rotulada por partes SE LEE (era una limitación: el motor no
# tocaba nada y todo salía «deducido por la IA»). Mismo documento de antes; ahora cada respuesta sale de su parte.
_p = [mc(k, e, ops) for k, (e, ops) in enumerate([(MC[0][0], ["Marte", "Júpiter", "Venus"]),
                                                  (MC[1][0], ["Oxígeno", "Nitrógeno", "Dióxido de carbono"]),
                                                  (MC[2][0], ["Seis", "Cinco", "Ocho"]),
                                                  (MC[3][0], ["Pulmón", "Corazón", "Riñón"])], 1)]
_t = ("I PARTE\n1. ¿Cuál es el planeta más grande del sistema solar?\na) Marte\nb) Júpiter\nc) Venus\n"
      "2. ¿Qué gas absorben las plantas en la fotosíntesis?\na) Oxígeno\nb) Nitrógeno\nc) Dióxido de carbono\n"
      "II PARTE\n1. ¿Cuántos lados tiene un hexágono regular?\na) Seis\nb) Cinco\nc) Ocho\n"
      "2. ¿Qué órgano bombea la sangre en el cuerpo humano?\na) Pulmón\nb) Corazón\nc) Riñón\n"
      "CLAVE\nI parte: 1-B, 2-C\nII parte: 1-A, 2-B\n")
for _fmt in ("txt", "docx"):
    _raw = _t.encode() if _fmt == "txt" else _docx_de_texto(_t)
    _r = respuestas(convertir(_raw, f"t.{_fmt}", {"es_examen": True, "preguntas": _p}))
    ok(_r == {"1": "Júpiter", "2": "Dióxido de carbono", "3": "Seis", "4": "Corazón"},
       f"partes que reinician la numeración: la clave por partes se lee ({_fmt}): {_r}")
trampa("opciones con «f(x)», «h (x)», «x», «*» y «**»",
       "1. ¿Cuál es la derivada de x^2 respecto de x?\na) f(x)\nb) 2x (x)\nc) x\n"
       "2. ¿Cuál función es lineal en su dominio real?\na) g(x)\nb) h (x)\nc) k(x)\n"
       "3. ¿Qué operador eleva a una potencia en Python?\na) *\nb) **\nc) ^\n"
       "4. ¿Qué tipo declara un puntero a carácter en C?\na) char\nb) char*\nc) int*\n",
       [mc(1, "¿Cuál es la derivada de x^2 respecto de x?", ["f(x)", "2x (x)", "x"]),
        mc(2, "¿Cuál función es lineal en su dominio real?", ["g(x)", "h (x)", "k(x)"]),
        mc(3, "¿Qué operador eleva a una potencia en Python?", ["*", "**", "^"]),
        mc(4, "¿Qué tipo declara un puntero a carácter en C?", ["char", "char*", "int*"])])

# Una opción que TERMINA en «X» o «*» marcada en rojo: la respuesta es la opción entera y su texto no se recorta
# (antes salía «Eje» y la opción perdía la X; con «char» y «char*» la pregunta quedaba sin respuesta).
FINALES = [("¿Qué tipo declara un puntero a carácter en C?", ["char", "char*", "int*", "void"], 1),
           ("¿Qué eje es el horizontal en el plano?", ["Eje X", "Eje Y", "Eje Z", "Eje W"], 0)]
d = docx.Document()
for i, (e, ops, c) in enumerate(FINALES, 1):
    d.add_paragraph(f"{i}. {e}")
    for j, o in enumerate(ops):
        run = d.add_paragraph().add_run(f"{L[j]}) {o}")
        if j == c:
            run.font.color.rgb = RGBColor.from_string("FF0000")
b = io.BytesIO()
d.save(b)
res = convertir(b.getvalue(), "t.docx", {"es_examen": True, "preguntas": [mc(i, e, o) for i, (e, o, _c) in
                                                                         enumerate(FINALES, 1)]})
r = respuestas(res)
ok(r["1"] == "char*" and r["2"] == "Eje X", f"opciones que terminan en «*» o «X», marcadas en rojo: {r['1']!r}, {r['2']!r}")
ok([list(q["data"]["options"].values()) for q in res["questions"]] == [o for _e, o, _c in FINALES],
   "y el texto de las opciones queda como en el documento")

# Todas las letras de las opciones en negrita: es el estilo del documento, no una respuesta.
d = docx.Document()
for ren in renglones("sin_marca"):
    p = d.add_paragraph()
    for t, f in ren:
        m = re.match(r"^([a-d]\) )(.*)$", t)
        if m:
            p.add_run(m.group(1)).bold = True
            p.add_run(m.group(2))
        else:
            p.add_run(t).bold = "b" in f
b = io.BytesIO()
d.save(b)
puestas = {k: v for k, v in respuestas(convertir(b.getvalue(), "t.docx", payload())).items() if v}
ok(not puestas, f"todas las letras en negrita (estilo, no respuesta): ninguna respuesta {puestas or ''}")

# ── 3. La clave escrita en el documento ──
print("\nLa clave del documento")


def con_clave(texto_clave, preguntas, enunciados_y_opciones):
    texto = "".join(f"{i}. {e}\n" + "".join(f"{L[j]}) {o}\n" for j, o in enumerate(ops))
                    for i, (e, ops) in enumerate(enunciados_y_opciones, 1)) + texto_clave
    return respuestas(convertir(texto.encode(), "t.txt", {"es_examen": True, "preguntas": preguntas}))


TRES = [(MC[i][0], MC[i][1]) for i in range(4)]
PRE = [mc(i, e, ops) for i, (e, ops) in enumerate(TRES, 1)]
r = con_clave("\nCLAVE DE RESPUESTAS\n1. B\n2. C\n3. A\n4. D\n", PRE, TRES)
ok([r[k] for k in "1234"] == ["Júpiter", "Dióxido de carbono", "Seis", "Corazón"], f"clave en renglones «N. letra»: {r}")
r = con_clave("\nClave: 1-b, 2-c, 3-a, 4-d\n", PRE, TRES)
ok([r[k] for k in "1234"] == ["Júpiter", "Dióxido de carbono", "Seis", "Corazón"], "clave en un renglón «Clave: 1-b, 2-c…»")
r = con_clave("\nSOLUCIONARIO (uso del docente)\n1) (b)\n2) (c)\n3) (a)\n4) (d)\n", PRE, TRES)
ok([r[k] for k in "1234"] == ["Júpiter", "Dióxido de carbono", "Seis", "Corazón"], "título con paréntesis y «1) (b)»")
r = con_clave("\nRESPUESTAS\n1. B\n2. C\n", PRE, TRES)
ok(not any(r.values()), "una clave con menos de la mitad de las preguntas no se aplica")
r = con_clave("\nRESPUESTAS\n1. B\n2. C\n3. A\n4. B\n4. D\n", PRE, TRES)
ok(not any(r.values()), "el mismo número con dos valores: no se toca nada")
r = con_clave("\nRESPUESTAS\n1. b) Júpiter / c) Venus\n2. C\n3. A\n4. D\n", PRE, TRES)
ok(r["1"] == "Júpiter | Venus", f"varias correctas en la clave («b) Júpiter / c) Venus»): {r['1']}")
r = con_clave("\nRESPUESTAS\n1. b) Marte\n2. C\n3. A\n4. D\n", PRE, TRES)
ok(not any(r.values()), "letra y texto que no cuadran («b) Marte»): la numeración puede no ser esta, no se aplica")

ABIERTAS = [mc(1, MC[0][0], MC[0][1]), mc(2, MC[1][0], MC[1][1]),
            {**VACIA, "orden": 3, "tipo": "shortanswer", "enunciado": "¿Cómo se llama el paso del agua líquida a vapor?"},
            {**VACIA, "orden": 4, "tipo": "numerical", "enunciado": "¿Cuántos grados suman los ángulos de un triángulo?"},
            {**VACIA, "orden": 5, "tipo": "matching", "enunciado": "Relacione cada país con su capital.",
             "items_izquierda": PAREO_A, "items_derecha": PAREO_B}]
texto = (f"1. {MC[0][0]}\n" + "".join(f"{L[j]}) {o}\n" for j, o in enumerate(MC[0][1]))
         + f"2. {MC[1][0]}\n" + "".join(f"{L[j]}) {o}\n" for j, o in enumerate(MC[1][1]))
         + "3. ¿Cómo se llama el paso del agua líquida a vapor?\n4. ¿Cuántos grados suman los ángulos de un triángulo?\n"
         + "5. Relacione cada país con su capital.\n" + "".join(f"{i}. {t} ___\n" for i, t in enumerate(PAREO_A, 1))
         + "".join(f"{L[j]}. {t}\n" for j, t in enumerate(PAREO_B))
         + "\nCLAVE DE RESPUESTAS\n1. B\n2. C\n3. Evaporación\n4. 180\n5. 1-c, 2-d, 3-a, 4-b\n")
r = respuestas(convertir(texto.encode(), "t.txt", {"es_examen": True, "preguntas": ABIERTAS}))
ok(r["3"] == "Evaporación" and r["4"] == "180", f"respuesta corta y numérica desde la clave: {r['3']!r}, {r['4']!r}")
ok(r["5"] == "1-c; 2-d; 3-a; 4-b", f"el renglón del pareo («5. 1-c, 2-d…») son sus parejas, no otras preguntas: {r['5']}")

# La clave debajo de cada pregunta.
texto = "".join(f"{i}. {e}\n" + "".join(f"{L[j]}) {o}\n" for j, o in enumerate(ops)) + f"Resp.: {L[c]}\n"
                for i, (e, ops, c) in enumerate(MC[:3], 1))
r = respuestas(convertir(texto.encode(), "t.txt", {"es_examen": True, "preguntas": [mc(i, e, o) for i, (e, o, _c) in
                                                                                     enumerate(MC[:3], 1)]}))
ok([r[k] for k in "123"] == ["Júpiter", "Dióxido de carbono", "Seis"], "«Resp.: b» debajo de cada pregunta")

# El pareo en tabla con códigos combinados («ABC», «DEF»…): el código de la columna A es el de su pareja en la B
# (así venía el parcial de HCI del usuario). Sin códigos en la A (examen sin resolver), sin respuesta.
CODIGOS = ["ABC", "DEF", "GHI", "JKL"]
B_DOC = ["Tokio", "Roma", "El Cairo", "París"]          # la B del documento, con sus códigos en este orden
PAREJA = {"Capital de Francia": "París", "Capital de Japón": "Tokio", "Capital de Italia": "Roma",
          "Capital de Egipto": "El Cairo"}


def pareo_en_tabla(resuelto: bool):
    d = docx.Document()
    d.add_paragraph("1. Relacione cada concepto con su definición escribiendo el código en la casilla.")
    t = d.add_table(rows=len(PAREO_A) + 1, cols=4)
    for j, v in enumerate(["Concepto", "Código", "Código", "Definición"]):
        t.cell(0, j).text = v
    for i, a in enumerate(PAREO_A, 1):
        t.cell(i, 0).text = a
        t.cell(i, 1).text = CODIGOS[B_DOC.index(PAREJA[a])] if resuelto else ""
        t.cell(i, 2).text = CODIGOS[i - 1]
        t.cell(i, 3).text = B_DOC[i - 1]
    b = io.BytesIO()
    d.save(b)
    pl = {"es_examen": True, "preguntas": [{**VACIA, "orden": 1, "tipo": "matching", "origen_tabla": True,
                                             "enunciado": "Relacione cada concepto con su definición escribiendo el "
                                                          "código en la casilla.",
                                             "items_izquierda": PAREO_A, "items_derecha": PAREO_B}]}
    res = convertir(b.getvalue(), "pareo.docx", pl)
    q = res["questions"][0]["data"]
    pares = (res["answer_key"].get(1) or {}).get("pairs") or {}
    col_a = {str(k): v for k, v in q["col_a"].items()}
    return {col_a[str(n)]: q["col_b"][letra] for n, letra in pares.items()}


ok(pareo_en_tabla(True) == PAREJA, "pareo en tabla con códigos «ABC»: cada concepto con su pareja")
ok(pareo_en_tabla(False) == {}, "el mismo pareo sin códigos en la columna A: sin respuesta")

# El pareo a dos columnas en el mismo renglón: «(a) Roma» rotula el ítem de la B, no es la respuesta del 1.
PL_PAREO = {"es_examen": True, "preguntas": [{**VACIA, "orden": 1, "tipo": "matching",
                                              "enunciado": "Relacione cada país con su capital.",
                                              "items_izquierda": PAREO_A, "items_derecha": PAREO_B}]}
for nombre, fila in (("( )   (a) Roma", lambda i, a, b, c: f"{i}. {a} ( )    ({L[i - 1]}) {b}"),
                     ("[ ]   [A] Roma", lambda i, a, b, c: f"{i}. {a} [   ]    [{L[i - 1].upper()}] {b}"),
                     ("____  _a_ Roma", lambda i, a, b, c: f"{i}. {a} ____    _{L[i - 1]}_ {b}")):
    texto = "1. Relacione cada país con su capital.\n" + "\n".join(
        fila(i, a, b, None) for i, (a, b) in enumerate(zip(PAREO_A, PAREO_B), 1))
    r = respuestas(convertir(texto.encode(), "t.txt", PL_PAREO))
    ok(not r.get("1"), f"pareo sin resolver a dos columnas «{nombre}»: sin respuesta inventada {r.get('1') or ''}")
texto = "1. Relacione cada país con su capital.\n" + "\n".join(
    f"{i}. {a} ( {c} )    ({L[i - 1]}) {b}" for i, (a, b, c) in enumerate(zip(PAREO_A, PAREO_B, "cdab"), 1))
r = respuestas(convertir(texto.encode(), "t.txt", PL_PAREO))
ok(r.get("1") == "1-c; 2-d; 3-a; 4-b", f"el mismo pareo resuelto («( c )   (a) Roma»): {r.get('1')}")

# ── 4. El membrete (logos de la institución) no es una imagen del examen ──
print("\nLogos del membrete")


def png(color, tam=(240, 120)):
    b = io.BytesIO()
    Image.new("RGB", tam, color).save(b, "PNG")
    return b.getvalue()


def pdf_con_imagenes(posiciones, paginas=1):
    """posiciones: (x, y_desde_arriba, ancho, alto) en puntos. Texto de examen debajo del encabezado."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    _w, h = letter
    for _ in range(paginas):
        for x, y, ancho, alto in posiciones:
            c.drawImage(ImageReader(io.BytesIO(png((20, 60, 140)))), x, h - y - alto, ancho, alto)
        c.setFont(NORMAL, 11)
        yy = h - 150
        c.drawString(60, h - 110, "UNIVERSIDAD DE PRUEBA — Facultad de Ingeniería — Parcial 2")
        for i, (e, ops, _c) in enumerate(MC, 1):
            c.drawString(60, yy, f"{i}. {e}")
            yy -= 16
            for j, o in enumerate(ops):
                c.drawString(75, yy, f"{L[j]}) {o}")
                yy -= 15
        c.showPage()
    c.save()
    return buf.getvalue()


logos = [(50, 30, 70, 50), (480, 30, 70, 50)]
ok(not extractor.pdf_has_embedded_images(pdf_con_imagenes(logos)),
   "un PDF de una hoja cuyas únicas imágenes son los dos logos: se lee como texto (antes, como imagen)")
ok(not extractor.pdf_has_embedded_images(pdf_con_imagenes(logos, paginas=3)),
   "los mismos logos repetidos en cada hoja: tampoco")
ok(extractor.pdf_has_embedded_images(pdf_con_imagenes(logos + [(150, 420, 300, 200)])),
   "con una figura entre las preguntas, sí hay imágenes")
ok(extractor.pdf_has_embedded_images(pdf_con_imagenes([(200, 300, 120, 80)])),
   "una imagen pequeña en medio de la hoja (no arriba) sigue contando")
ub = imagenes.extraer_imagenes_pdf(pdf_con_imagenes(logos + [(150, 420, 300, 200)]))
ok(len(ub.imagenes) == 1, f"al ubicar las imágenes, los logos no se asignan a ninguna pregunta ({len(ub.imagenes)} imagen)")


def docx_con(logos_arriba: bool, figura: bool):
    d = docx.Document()
    if logos_arriba:
        p = d.add_paragraph()
        p.add_run().add_picture(io.BytesIO(png((20, 60, 140))), width=Cm(2.5))
        p.add_run("   UNIVERSIDAD DE PRUEBA   ")
        p.add_run().add_picture(io.BytesIO(png((140, 20, 20))), width=Cm(2.5))
    d.add_paragraph("Facultad de Ingeniería — Parcial 2")
    for i, (e, ops, _c) in enumerate(MC, 1):
        d.add_paragraph(f"{i}. {e}")
        for j, o in enumerate(ops):
            d.add_paragraph(f"{L[j]}) {o}")
        if figura and i == 2:
            d.add_paragraph().add_run().add_picture(io.BytesIO(png((10, 120, 10), (600, 400))), width=Cm(10))
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


ok(not extractor_docx.docx_tiene_imagenes(docx_con(True, False)), "un Word con solo los logos del membrete: sin imágenes")
ok(extractor_docx.docx_tiene_imagenes(docx_con(True, True)), "un Word con logos y una figura en la pregunta 2: con imágenes")
ok(len(extractor_docx.leer_docx(docx_con(True, True)).ubicaciones.imagenes) == 1, "y solo la figura se ubica")

# ── 5. Títulos de sección (cortan el enunciado al que se asigna una imagen) ──
print("\nTítulos de sección")
for t in ("II PARTE: Diseño de interfaces", "SECCIÓN B", "Parte III", "Tercera parte", "VALOR 25 PTS",
          "⟦negrita⟧II PARTE⟦/negrita⟧ (20 puntos)", "Valor: 10 puntos"):
    ok(imagenes.es_titulo_de_seccion(t), f"«{t}» es un título de sección")
for t in ("1. ¿Qué parte del ojo enfoca la luz?", "La sección transversal del cable es circular.",
          "a) Segunda opción", "El valor de x es 25"):
    ok(not imagenes.es_titulo_de_seccion(t), f"«{t}» no lo es")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
