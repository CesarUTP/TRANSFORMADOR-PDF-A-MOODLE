"""
servidor_demo_manual.py — Cátedra con datos INVENTADOS, para tomar las capturas del manual de usuario.

    backend/venv/bin/python scripts/servidor_demo_manual.py            # http://127.0.0.1:8794/#t=prueba-local

Usa una base de datos y una carpeta de usuario TEMPORALES (nunca toca tu Historial, tu perfil ni tu clave) y llena
la aplicación con una persona, tres materias, un perfil de encabezado y unos exámenes de ejemplo. No llama a Gemini.
Lo usa scripts/capturas_manual_usuario.py.
"""

import json
import logging
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ / "scripts"), str(RAIZ / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="catedra demo manual "))
# Donde capturas_manual_usuario.py busca los identificadores de la demo (Windows no tiene /tmp).
PARA_CAPTURAS = Path("/tmp" if os.name != "nt" else tempfile.gettempdir())
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ["CONVERSOR_TOKEN"] = "prueba-local"
# Nunca la clave de nadie: si el entorno ya trae la variable (aunque vacía), el .env de desarrollo NO se lee.
os.environ["GEMINI_API_KEY"] = ""

import database  # noqa: E402

(TMP / "data").mkdir()
database.get_db_path = lambda: TMP / "data" / "exams_history.db"  # ANTES de importar main
logging.disable(logging.CRITICAL)
database.init_db()

PUERTO = int(os.environ.get("PUERTO_DEMO", "8794"))

TEMAS = ["ríos de Panamá", "el Canal", "clima tropical", "población", "relieve", "costas", "provincias", "recursos hídricos"]


def examen(n: int, prefijo: str, tipos=("multichoice", "truefalse", "matching")):
    """Un examen inventado de `n` preguntas: [(preguntas, clave)]."""
    qs, clave = [], {}
    for i in range(1, n + 1):
        tema = TEMAS[i % len(TEMAS)]
        t = tipos[(i - 1) % len(tipos)]
        if t == "multichoice":
            qs.append({"num": i, "type": "multichoice", "points": 2,
                       "data": {"stem": f"{prefijo}: ¿Cuál de estas afirmaciones sobre {tema} es correcta?",
                                "options": {"A": f"Primera idea sobre {tema}", "B": f"Segunda idea sobre {tema}",
                                            "C": f"Tercera idea sobre {tema}", "D": f"Cuarta idea sobre {tema}"}}})
            clave[str(i)] = {"type": "multichoice", "answer": "ABCD"[i % 4]}
        elif t == "truefalse":
            qs.append({"num": i, "type": "truefalse", "points": 1, "data": {"stem": f"{prefijo}: {tema.capitalize()} se estudia en la unidad {i % 5 + 1}."}})
            clave[str(i)] = {"type": "truefalse", "answer": "Verdadero" if i % 2 else "Falso"}
        else:
            qs.append({"num": i, "type": "matching", "points": 3,
                       "data": {"stem": f"{prefijo}: relaciona cada concepto de {tema} con su definición",
                                "col_a": {"1": f"Concepto {i}A", "2": f"Concepto {i}B"}, "col_b": {"a": f"Definición {i}a", "b": f"Definición {i}b"}}})
            clave[str(i)] = {"type": "matching", "answer": "1-b; 2-a", "pairs": {"1": "b", "2": "a"}}
    return qs, clave


def con_procedencia(qs, clave):
    """Un examen «leído de un PDF»: con página, origen y confianza de cada respuesta, y una pregunta sin respuesta."""
    for q in qs:
        i = q["num"]
        q["data"]["page"] = (i - 1) // 5 + 1
        fila = (i - 1) % 5
        q["data"]["recuadro"] = [0.09, round((95 + fila * 135) / 792, 4), 0.91, round((95 + fila * 135 + 118) / 792, 4)]
        if i % 7 == 0:
            q["data"]["origen_respuesta"], q["data"]["confianza"] = "ia", "media"
    qs[2]["data"]["origen_respuesta"], qs[2]["data"]["confianza"] = "ia", "baja"
    clave["4"] = {"type": "multichoice", "answer": "SIN_RESPUESTA"}
    return qs, clave


def guardar(nombre, categoria, total, materia_id, actividad, n, prefijo, rico=False):
    qs, clave = examen(n, prefijo)
    if rico:
        qs, clave = con_procedencia(qs, clave)
    editor = json.dumps({"questions": qs, "answer_key": clave}, ensure_ascii=False)
    database.save_conversion(nombre, categoria, float(total), "<quiz/>", editor, materia_id, actividad)


def pdf_original(qs, clave) -> bytes:
    """El «examen original» del parcial 1 (cuatro páginas, cinco preguntas cada una), para la revisión lado a lado."""
    import io
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for pagina in range(4):
        c.setFont("Helvetica-Bold", 13)
        c.drawCentredString(306, 750, "Universidad de Ejemplo")
        c.setFont("Helvetica", 11)
        c.drawCentredString(306, 733, "Geografía de Panamá · Parcial 1 (ejemplo inventado)")
        for fila in range(5):
            q = qs[pagina * 5 + fila]
            arriba = 792 - (95 + fila * 135)
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(70, arriba - 14, f"{q['num']}. {q['data']['stem']}"[:95])
            c.setFont("Helvetica", 10)
            if q["type"] == "multichoice":
                for k, (letra, texto) in enumerate(q["data"]["options"].items()):
                    c.drawString(90, arriba - 36 - k * 18, f"{letra}) {texto}")
            elif q["type"] == "truefalse":
                c.drawString(90, arriba - 36, "Verdadero          Falso")
            else:
                for k, (n, texto) in enumerate(q["data"]["col_a"].items()):
                    c.drawString(90, arriba - 36 - k * 18, f"{n}. {texto}")
                for k, (letra, texto) in enumerate(q["data"]["col_b"].items()):
                    c.drawString(320, arriba - 36 - k * 18, f"{letra}) {texto}")
        c.showPage()
    c.save()
    return buf.getvalue()


# Una clave FALSA, guardada solo en la carpeta temporal, para que la aplicación no la pida al usar la IA
# (la comprobación con Google no se hace: no se llama a Gemini).
import credenciales  # noqa: E402

credenciales._escribir_archivo("AIzaSyDEMO-clave-falsa-para-capturas-0000")
credenciales._cargar()

database.set_ajustes({"nombre": "Ing. Ana Pérez", "rotulo_docente": "facilitador"})
database.save_perfil("Perfil de ejemplo", json.dumps({
    "institucion": "Universidad de Ejemplo", "facultad": "Facultad de Ingeniería de Sistemas", "departamento": "Ingeniería de Software",
    "docente": "", "rotulo_docente": "facilitador", "instrucciones": "Toda respuesta dejada a lápiz no tiene derecho a reclamo.\nNo se permite ningún dispositivo electrónico.",
    "logo_izquierdo": "", "logo_derecho": "", "papel": "carta", "margenes": "moderados", "fuente_titulos": "dejavu", "tam_titulos": 11,
    "fuente_preguntas": "dejavu", "tam_preguntas": 10, "campos_estudiante": True, "partes": True, "mezclar": True, "puntos_por_pregunta": True,
    "renglones_ensayo": 6}))
database.set_ajustes({"perfil_predeterminado": "Perfil de ejemplo"})
geo = database.create_materia("Geografía de Panamá", "verde", "Perfil de ejemplo", "Ing. Ana Pérez", "1IL-131")
calc = database.create_materia("Cálculo II", "violeta", "Perfil de ejemplo", "Ing. Ana Pérez", "2IS-11")
database.create_materia("Redes de computadoras", "turquesa", None, None, None)
# La lista oficial de un grupo (inventada), para calificar por cédula y ver las tarjetas de grupo.
import grupos  # noqa: E402
_ALUMNOS = [("8-900-1001", "EJEMPLO UNO", "ANA"), ("8-900-1002", "EJEMPLO DOS", "BETO"), ("8-900-1003", "EJEMPLO TRES", "CARLA"),
            ("8-900-1004", "EJEMPLO CUATRO", "DANIEL"), ("8-900-1005", "EJEMPLO CINCO", "ELSA")]
grupos.guardar_lista(calc["id"], "2IS-11", "9001", "II Semestre",
                     [{"cedula": c, "apellidos": a, "nombres": n, "retirado": False} for c, a, n in _ALUMNOS], "0756")
guardar("banco_geografia.docx", "Banco-Geografia", 100, geo["id"], "Banco de preguntas", 60, "Geografía")
guardar("parcial1_geografia.pdf", "Parcial-1-Geografia", 100, geo["id"], "Parcial 1", 20, "Parcial 1", rico=True)
_qs_p1, _clave_p1 = con_procedencia(*examen(20, "Parcial 1"))
import originales  # noqa: E402
_id_original = originales.guardar(pdf_original(_qs_p1, _clave_p1))
Path(os.environ.get("ID_ORIGINAL_DEMO", PARA_CAPTURAS / "catedra_demo_original_id.txt")).write_text(_id_original or "", encoding="utf-8")


def word_original():
    """Un «examen en Word» inventado (con color, una tabla y una figura) para la vista del original de un .docx (3.26).
    Devuelve {id, questions, answer_key}: las preguntas ya traen `data.bloques`, como las deja la conversión."""
    import io
    from docx import Document
    from docx.shared import Cm, RGBColor
    from PIL import Image, ImageDraw
    import extractor_docx
    import origen_docx
    d = Document()
    d.add_paragraph("EXAMEN PARCIAL DE CIENCIAS NATURALES")
    d.add_paragraph("Instrucciones: marque la respuesta correcta en cada pregunta.")
    d.add_paragraph("")
    d.add_paragraph("1. ¿Cuál es el planeta más grande del sistema solar?")
    d.add_paragraph("a) Marte")
    p = d.add_paragraph("b) ")
    r = p.add_run("Júpiter")
    r.font.color.rgb = RGBColor(0xC0, 0, 0)
    r.bold = True
    d.add_paragraph("c) Venus")
    d.add_paragraph("")
    d.add_paragraph("2. Relacione cada país con su capital.")
    t = d.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    for (i, j), v in {(0, 0): "Francia", (0, 1): "París", (1, 0): "Italia", (1, 1): "Roma"}.items():
        t.cell(i, j).text = v
    d.add_paragraph("")
    d.add_paragraph("3. Observe la figura y diga cuántos lados tiene el polígono mostrado en ella.")
    im = Image.new("RGB", (360, 200), "white")
    ImageDraw.Draw(im).polygon([(60, 170), (180, 20), (300, 170)], outline="black", fill="#cfe0ff")
    buf_im = io.BytesIO()
    im.save(buf_im, "PNG")
    buf_im.seek(0)
    d.add_picture(buf_im, width=Cm(5))
    d.add_paragraph("a) Tres")
    p = d.add_paragraph("b) ")
    r = p.add_run("Cuatro")
    r.font.highlight_color = 7
    d.add_paragraph("Fin del examen. Revise sus respuestas antes de entregar la prueba completa.")
    buf = io.BytesIO()
    d.save(buf)
    leido = extractor_docx.leer_docx(buf.getvalue())
    qs = [
        {"num": 1, "type": "multichoice", "points": 3, "data": {"stem": "¿Cuál es el planeta más grande del sistema solar?",
         "options": {"A": "Marte", "B": "Júpiter", "C": "Venus"}, "origen_respuesta": "marca", "confianza": "alta"}},
        {"num": 2, "type": "matching", "points": 4, "data": {"stem": "Relacione cada país con su capital.",
         "col_a": {"1": "Francia", "2": "Italia"}, "col_b": {"a": "París", "b": "Roma"}, "origen_respuesta": "ia", "confianza": "media"}},
        {"num": 3, "type": "multichoice", "points": 3, "data": {"stem": "Observe la figura y diga cuántos lados tiene el polígono mostrado en ella.",
         "options": {"A": "Tres", "B": "Cuatro"}, "origen_respuesta": "marca", "confianza": "alta"}},
    ]
    clave = {"1": {"type": "multichoice", "answer": "B"}, "2": {"type": "matching", "answer": "1-a; 2-b", "pairs": {"1": "a", "2": "b"}},
             "3": {"type": "multichoice", "answer": "B"}}
    lugares = origen_docx.ubicar_preguntas(leido.bloques_planos, qs)
    for q in qs:
        if q["num"] in lugares:
            q["data"]["bloques"] = lugares[q["num"]]
    ident = originales.guardar_vista(origen_docx.construir_vista(leido))
    return {"id": ident or "", "questions": qs, "answer_key": clave}


Path(os.environ.get("ID_WORD_DEMO", PARA_CAPTURAS / "catedra_demo_word.json")).write_text(json.dumps(word_original(), ensure_ascii=False), encoding="utf-8")
guardar("quiz2_integrales.pdf", "Quiz-2-Calculo", 20, calc["id"], "Quiz 2", 10, "Quiz 2")
guardar("final_calculo.docx", "Final-Calculo", 100, calc["id"], "Examen final", 30, "Final")
guardar("examen_viejo.pdf", "mis-preguntas", 50, None, None, 8, "Examen")

# Un quiz pequeño con lo que trajo la 3.0 (opciones de más, varias correctas, un número ambiguo y un «Completar»), armado
# importando un XML de Moodle: así sus datos tienen exactamente la forma que tienen para una persona de verdad.
def _sub(izq: str, der: str) -> str:
    return f'<subquestion format="html"><text><![CDATA[{izq}]]></text><answer><text><![CDATA[{der}]]></text></answer></subquestion>'

XML_NOVEDADES = ("<quiz>"
    '<question type="matching"><name><text>P1</text></name><questiontext format="html"><text><![CDATA[<p>Relaciona cada país con su capital.</p>]]></text></questiontext>'
    '<defaultgrade>4</defaultgrade>' + _sub("Perú", "Lima") + _sub("Chile", "Santiago") + _sub("", "Bogotá") + _sub("", "Quito") + "</question>"
    '<question type="multichoice"><name><text>P2</text></name><questiontext format="html"><text><![CDATA[<p>Elige los planetas rocosos del sistema solar.</p>]]></text></questiontext>'
    '<defaultgrade>4</defaultgrade><single>false</single><answer fraction="50"><text>Mercurio</text></answer><answer fraction="50"><text>Venus</text></answer>'
    '<answer fraction="-50"><text>Júpiter</text></answer><answer fraction="-50"><text>Saturno</text></answer></question>'
    '<question type="numerical"><name><text>P3</text></name><questiontext format="html"><text><![CDATA[<p>¿Cuántos metros tiene un kilómetro?</p>]]></text></questiontext>'
    '<defaultgrade>2</defaultgrade><answer fraction="100"><text>1,000</text><tolerance>0</tolerance></answer></question>'
    '<question type="cloze"><name><text>P4</text></name><questiontext format="html"><text><![CDATA[<p>El Canal de Panamá une el océano {1:MULTICHOICE:=Atlántico~Índico} con el {1:MULTICHOICE:=Pacífico~Ártico} y tiene {1:MULTICHOICE:=tres~cinco~siete} juegos de esclusas.</p>]]></text></questiontext>'
    "<defaultgrade>3</defaultgrade></question></quiz>")
import importar_xml  # noqa: E402
_nov = importar_xml.importar_xml(XML_NOVEDADES.encode("utf-8"), "quiz3_novedades.xml")
database.save_conversion("quiz3_novedades.pdf", "Quiz-3-Geografia", 13.0, "<quiz/>",
                         json.dumps({"questions": _nov["questions"], "answer_key": _nov["answer_key"]}, ensure_ascii=False), geo["id"], "Quiz 3")

# Un quiz corto con un enunciado compartido por tres preguntas (3.2) y una pregunta independiente.
_CASO = ("La cuenca del Canal de Panamá abastece de agua a las esclusas y a más de la mitad de la población del país. "
         "En la estación seca el nivel de los lagos baja y se limita el calado de los barcos.")
_q4 = [{"num": i, "type": t, "points": 2, "data": d} for i, (t, d) in enumerate([
    ("multichoice", {"stem": "¿Qué se limita cuando baja el nivel de los lagos?", "contexto": _CASO,
                     "options": {"A": "El calado de los barcos", "B": "El número de provincias", "C": "La altura de las montañas"}}),
    ("truefalse", {"stem": "La cuenca solo se usa para las esclusas.", "contexto": _CASO}),
    ("essay", {"stem": "Explica una medida para cuidar el agua de la cuenca.", "contexto": _CASO}),
    ("shortanswer", {"stem": "¿Cómo se llama la estación en la que baja el nivel de los lagos?"}),
], start=1)]
_k4 = {"1": {"type": "multichoice", "answer": "El calado de los barcos", "correct_idx": [0]}, "2": {"type": "truefalse", "answer": "Falso"},
       "3": {"type": "essay", "answer": ""}, "4": {"type": "shortanswer", "answer": "Seca"}}
database.save_conversion("quiz4_lectura.pdf", "Quiz-4-Geografia", 8.0, "<quiz/>",
                         json.dumps({"questions": _q4, "answer_key": _k4}, ensure_ascii=False), geo["id"], "Quiz 4")

# Cato sin Gemini: la IA simulada de las pruebas (tests/ia_simulada.py), que contesta según el plan que recibe, y donde
# coincide con un caso grabado (tests/cato_grabaciones/agua-mezcla-10.json: el material «ciclo del agua», un Quiz de 10
# preguntas), lo que Gemini respondió de verdad. Así las capturas de Cato muestran preguntas reales.
GRABACION_CATO = RAIZ / "tests" / "cato_grabaciones" / "agua-mezcla-10.json"
import time  # noqa: E402

# Consumo inventado de las últimas semanas, para que «Acerca de → Clave de Gemini» tenga qué mostrar.
import consumo  # noqa: E402

_USOS = [  # (hace cuántos días, acción, evaluación, llamadas, tokens enviados, tokens recibidos)
    (0, "Sugerir respuesta", "Parcial 1", 1, 620, 90), (0, "Cato: crear las preguntas", "Regiones de Panamá", 3, 27400, 9100),
    (0, "Cato: preparar la propuesta", "Regiones de Panamá", 1, 8200, 640), (1, "Convertir un documento", "parcial1_geografia.pdf", 2, 14800, 4900),
    (3, "Mejorar redacción", "Quiz 2", 1, 410, 70), (3, "Revisar la clave", "Examen final", 2, 7300, 1100),
    (6, "Convertir un documento", "quiz2_integrales.pdf", 1, 9600, 2700), (9, "Retroalimentación de la evaluación", "Parcial 1", 1, 5100, 2300),
    (14, "Convertir un documento", "banco_geografia.docx", 4, 41000, 17800), (22, "Tiempo y exigencia", "Banco de preguntas", 1, 6900, 500),
    (33, "Convertir un documento", "final_calculo.docx", 2, 19500, 6400), (41, "Cato: crear las preguntas", "Integrales", 3, 24100, 8300),
]
for _i, (_dias, _accion, _nombre, _llamadas, _entrada, _salida) in enumerate(_USOS):
    for _n in range(_llamadas):
        database.guardar_consumo({
            "momento": time.time() - _dias * 86400 - _i * 420, "uso": f"demo{_i}", "accion": _accion,
            "evaluacion": _nombre, "modelo": "gemini-3.1-flash-lite", "entrada": _entrada // _llamadas,
            "salida": _salida // _llamadas, "cache": 0, "clave_fin": "0000",
            "costo": consumo.costo("gemini-3.1-flash-lite", _entrada // _llamadas, _salida // _llamadas),
        })

from ia_simulada import IASimulada, activar, lineas_de  # noqa: E402


class _CatoGrabado(IASimulada):
    def __init__(self):
        super().__init__()
        self.ia = json.loads(GRABACION_CATO.read_text(encoding="utf-8"))["ia"]
        self.preguntas = {q["orden"]: q for k, v in self.ia["crear"].items() if k.startswith("crear") for q in v.get("preguntas") or []}
        self.respuestas = {r["orden"]: r for k, v in self.ia["crear"].items() if k.startswith("comprobar") for r in v.get("respuestas") or []}
        self.usadas = set()

    def generar(self, partes, **mas):
        time.sleep(1.2)
        r = super().generar(partes, **mas)
        if mas.get("on_texto"):
            mas["on_texto"](r.text)
        return r

    def _temas(self, texto):
        return self.ia["temas"]["temas"] if "ciclo" in texto.lower() or "agua" in texto.lower() else super()._temas(texto)

    def _toque(self, texto):
        """Los estados que se ven en la pantalla: una idea corta es vaga, pedir casos es una decisión y lo demás es claro."""
        d = super()._toque(texto)
        for x in d["ideas"]:
            idea = x["regla"].lower()
            if "caso" in idea:
                x.update(estado="decision", regla="", mensaje="Eso se elige arriba, en «Enfoque»: marca «Casos de estudio».")
            elif "dibuj" in idea or "video" in idea:
                x.update(estado="no_se_puede", regla="", mensaje="No puedo dibujar figuras; puedo describirlas con sus medidas.")
            elif len(idea.split()) < 4:
                x.update(estado="vaga", regla="", opciones=["El enunciado plantea una situación con datos concretos",
                         "Cada opción incorrecta es un error real de los estudiantes", "Para contestar hacen falta al menos dos pasos"])
            else:
                x["regla"] = "El enunciado cumple: " + x["regla"]
        return d

    def _propuesta(self, texto):
        d = super()._propuesta(texto)
        ideas = self.ia["propuesta"]["ideas"]
        plan = {n: (tipo, tema) for n, tipo, _, tema, *_ in lineas_de(texto)}
        for x in d["lineas"]:
            real = ideas.get(str(x["orden"]))
            q = self.preguntas.get(x["orden"])
            if real and q and plan.get(x["orden"]) == (q["tipo"], q["tema"]) and "CAMBIO QUE PIDE EL DOCENTE" not in texto:
                x.update({k: real.get(k) or "" for k in ("datos", "idea", "razonamiento", "giro", "error_comun")})
        return d

    def _crear(self, texto):
        d = super()._crear(texto)
        plan = {n: (tipo, reglas, recurso) for n, tipo, _, _, recurso, _, reglas in lineas_de(texto.split("PLAN APROBADO\n")[-1])}
        self.usadas = getattr(self, "usadas", set())
        for i, q in enumerate(d["preguntas"]):
            real = self.preguntas.get(q["orden"])
            tipo, reglas, recurso = plan[q["orden"]]
            if real and (real["tipo"], real["tema"]) == (tipo, q["tema"]) and not reglas and recurso == "ninguno":
                d["preguntas"][i] = json.loads(json.dumps(real))
                self.usadas.add(q["orden"])
        return d

    def _comprobar(self, texto):
        d = super()._comprobar(texto)
        d["respuestas"] = [self.respuestas.get(r["orden"], r) if r["orden"] in self.usadas else r for r in d["respuestas"]]
        return d


_demo = _CatoGrabado()
activar(lambda: _demo)

if __name__ == "__main__":
    import uvicorn
    import main  # noqa: E402
    print(f"Cátedra de demostración en http://127.0.0.1:{PUERTO}/#t=prueba-local  (datos inventados en {TMP})", flush=True)
    uvicorn.run(main.app, host="127.0.0.1", port=PUERTO, log_level="warning")
