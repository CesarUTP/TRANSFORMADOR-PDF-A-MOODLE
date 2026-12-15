"""
test_original_docx.py — Versión 3.26: «Revisión con el original» también para Word (.docx).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_original_docx.py

Sin red ni Gemini y sin tocar el historial ni la clave. Un Word no tiene páginas: se
guarda su VISTA en memoria (párrafos, tablas, imágenes, con las marcas de color) y
cada pregunta lleva `bloques` = [primero, último]. Cubre:
  1. ubicar_preguntas: enunciado hallado, fin de cada pregunta, lo que NO se ubica.
  2. construir_vista: marcas, tablas, imágenes reducidas, tope.
  3. originales: la vista solo en memoria, con tope, y el PDF no se confunde con ella.
  4. La ruta GET /api/original/{id}/documento: datos, contexto, errores, validación.
  5. De punta a punta: _adjuntar_original con un .docx real (`original_tipo`, `bloques`).
  6. Entradas hostiles.
"""

import io
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

TMP = Path(tempfile.mkdtemp(prefix="conv original docx "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("XDG_DATA_HOME", None)

import database  # noqa: E402

DB_DIR = TMP / "datos" / "data"
DB_DIR.mkdir(parents=True)
database.get_db_path = lambda: DB_DIR / "exams_history.db"  # ANTES de importar main

from docx import Document  # noqa: E402
from docx.shared import Cm, RGBColor  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

import xml_fidelity as xf  # noqa: E402  (apaga el logging)
import extractor_docx  # noqa: E402
import main  # noqa: E402
import origen_docx  # noqa: E402
import originales  # noqa: E402
import pipeline  # noqa: E402
import seguridad  # noqa: E402

logging.disable(logging.CRITICAL)
fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def png_ruido(lado=300, semilla=7):
    import random
    azar = random.Random(semilla)
    im = Image.frombytes("RGB", (lado, lado), azar.randbytes(lado * lado * 3))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def word():
    """Un examen con: instrucciones, 3 preguntas (la 1 con la correcta en rojo, la 2 con una
    tabla de pareo, la 3 con una imagen) y un cierre que no es de ninguna."""
    d = Document()
    d.add_paragraph("EXAMEN PARCIAL DE CIENCIAS")
    d.add_paragraph("Instrucciones: marque la respuesta correcta en cada pregunta.")
    d.add_paragraph("")
    d.add_paragraph("1. ¿Cuál es el planeta más grande del sistema solar?")
    d.add_paragraph("a) Marte")
    p = d.add_paragraph("b) ")
    r = p.add_run("Júpiter")
    r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    r.bold = True
    d.add_paragraph("c) Venus")
    d.add_paragraph("")
    d.add_paragraph("2. Relacione cada país con su capital de la columna derecha.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "Francia"
    t.cell(0, 1).text = "París"
    t.cell(1, 0).text = "Italia"
    t.cell(1, 1).text = "Roma"
    d.add_paragraph("")
    d.add_paragraph("3. Observe la figura y diga cuántos lados tiene el polígono mostrado en ella.")
    ruta = TMP / "figura.png"
    ruta.write_bytes(png_ruido())
    d.add_picture(str(ruta), width=Cm(6))
    d.add_paragraph("a) Tres")
    d.add_paragraph("b) Cuatro")
    d.add_paragraph("Fin del examen. Revise sus respuestas antes de entregar la prueba completa.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def preguntas():
    return [
        {"num": 1, "type": "multichoice", "data": {"stem": "¿Cuál es el planeta más grande del sistema solar?", "options": {"A": "Marte", "B": "Júpiter", "C": "Venus"}}},
        {"num": 2, "type": "matching", "data": {"stem": "Relacione cada país con su capital de la columna derecha.", "col_a": {"1": "Francia", "2": "Italia"}, "col_b": {"a": "París", "b": "Roma"}}},
        {"num": 3, "type": "multichoice", "data": {"stem": "Observe la figura y diga cuántos lados tiene el polígono mostrado en ella.", "options": {"A": "Tres", "B": "Cuatro"}}},
    ]


raw = word()
docx = extractor_docx.leer_docx(raw)

# ══════════════════════════════════════════════════════════════════════════
print("1. Ubicación de las preguntas")
# ══════════════════════════════════════════════════════════════════════════
planos = docx.bloques_planos
ok(len(planos) == len(docx.bloques_ricos) and any("Júpiter" in t for t in planos), f"el lector expone sus bloques ({len(planos)})")
lugares = origen_docx.ubicar_preguntas(planos, preguntas())
ok(set(lugares) == {1, 2, 3}, f"las tres preguntas se ubican ({lugares})")
texto = lambda n: " ".join(planos[lugares[n][0]:lugares[n][1] + 1])
ok(planos[lugares[1][0]].lstrip().startswith("1.") or "planeta" in planos[lugares[1][0]], "la 1 empieza en su enunciado")
ok("Júpiter" in texto(1) and "Venus" in texto(1) and "Francia" not in texto(1), "la 1 abarca sus opciones y nada de la 2")
ok("Francia" in texto(2) and "Roma" in texto(2) and "Júpiter" not in texto(2), "la 2 abarca su tabla de pareo")
ok("Cuatro" in texto(3) and "Fin del examen" not in texto(3), "la 3 abarca sus opciones y no el cierre del examen")
ok(lugares[1][1] < lugares[2][0] < lugares[2][1] < lugares[3][0], "los rangos van en el orden del documento y sin cruzarse")
# lo que no se encuentra NO se adivina
raras = preguntas()
raras[1]["data"]["stem"] = "Un enunciado que la IA reescribió por completo y no está en el documento"
raras[2]["data"]["stem"] = "corto"
l2 = origen_docx.ubicar_preguntas(planos, raras)
ok(set(l2) == {1}, f"enunciado reescrito o demasiado corto: no se ubica ({l2})")
ok(origen_docx.ubicar_preguntas([], preguntas()) == {} and origen_docx.ubicar_preguntas(planos, []) == {}, "sin bloques o sin preguntas: nada")
# una pregunta repetida en otro lugar no se toma antes de tiempo (el puntero avanza)
dup = origen_docx.ubicar_preguntas(["1. ¿Cuál es la capital de Francia?", "a) París", "2. ¿Cuál es la capital de Francia?", "a) París"],
                                   [{"num": 1, "type": "multichoice", "data": {"stem": "¿Cuál es la capital de Francia?", "options": {"A": "París"}}},
                                    {"num": 2, "type": "multichoice", "data": {"stem": "¿Cuál es la capital de Francia?", "options": {"A": "París"}}}])
ok(dup == {1: [0, 1], 2: [2, 3]}, f"dos preguntas con el mismo texto: cada una en su lugar ({dup})")

# ══════════════════════════════════════════════════════════════════════════
print("2. La vista")
# ══════════════════════════════════════════════════════════════════════════
vista = origen_docx.construir_vista(docx)
ok(vista and len(vista["bloques"]) == len(planos), "un bloque de la vista por bloque del documento")
b_j = vista["bloques"][next(i for i, t in enumerate(planos) if "Júpiter" in t)]
marcas = {tuple(t) for t in b_j["p"]}
ok(("Júpiter", "rojo") in marcas, f"la marca de color se conserva en la vista ({b_j['p']})")
b_t = next(b for b in vista["bloques"] if "t" in b)
ok(len(b_t["t"]) == 2 and len(b_t["t"][0]) == 2 and b_t["t"][1][1][0][0] == "Roma", "la tabla conserva sus filas y celdas")
ok(len(vista["imagenes"]) == 1 and vista["imagenes"][0].startswith("data:image/jpeg;base64,"), "la imagen va reducida, como JPEG")
ok(sum(len(b.get("i", [])) for b in vista["bloques"]) == 1, "la imagen está en el bloque donde aparece")
ok(origen_docx._tramos("a ⟦rojo⟧b⟦/rojo⟧ c ⟦inventada⟧d⟦/inventada⟧") == [["a ", None], ["b", "rojo"], [" c ", None], ["d", None]],
   "las marcas desconocidas no pasan a la vista (ni como clase de estilo)")

# ══════════════════════════════════════════════════════════════════════════
print("3. Memoria")
# ══════════════════════════════════════════════════════════════════════════
originales.olvidar_todo()
oid = originales.guardar_vista(vista)
ok(oid and originales.hay_originales() == 1, "la vista queda en memoria")
try:
    originales.obtener(oid)
    ok(False, "una vista de Word no se pide como PDF")
except originales.OriginalNoDisponible:
    ok(True, "una vista de Word no se pide como PDF")
pdf_id = originales.guardar(b"%PDF-1.4 x")
try:
    originales.vista_docx(pdf_id, 0, 0)
    ok(False, "un PDF no se pide como Word")
except originales.OriginalNoDisponible:
    ok(True, "un PDF no se pide como Word")
originales.olvidar_todo()
ids = [originales.guardar_vista(vista) for _ in range(originales.MAX_DOCUMENTOS + 2)]
ok(originales.hay_originales() == originales.MAX_DOCUMENTOS and originales.guardar_vista(None) is None and originales.guardar_vista({"bloques": []}) is None,
   "tope de documentos y vistas vacías no se guardan")
import inspect  # noqa: E402
ok("open(" not in inspect.getsource(origen_docx).replace("Image.open", "") and "write(" not in inspect.getsource(origen_docx), "origen_docx.py no abre ni escribe archivos")

# ══════════════════════════════════════════════════════════════════════════
print("4. Ruta /api/original/{id}/documento")
# ══════════════════════════════════════════════════════════════════════════
c = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}
originales.olvidar_todo()
oid = originales.guardar_vista(vista)
d1, h1 = lugares[1]
r = c.get(f"/api/original/{oid}/documento?desde={d1}&hasta={h1}", headers=H)
j = r.json()
ok(r.status_code == 200 and j["desde"] == d1 and j["hasta"] == h1 and len(j["bloques"]) == h1 - d1 + 1, "200 con los bloques de la pregunta")
ok(j["imagenes"] == {}, "sin imágenes si la pregunta no las usa")
r = c.get(f"/api/original/{oid}/documento?desde={d1}&hasta={h1}&contexto=3", headers=H)
j = r.json()
ok(j["primero"] == max(0, d1 - 3) and j["ultimo"] == min(j["total"] - 1, h1 + 3) and len(j["bloques"]) == j["ultimo"] - j["primero"] + 1, "con contexto: tres bloques más a cada lado")
d3, h3 = lugares[3]
j3 = c.get(f"/api/original/{oid}/documento?desde={d3}&hasta={h3}", headers=H).json()
ok(list(j3["imagenes"]) == ["0"], "la imagen de la pregunta 3 viaja con ella")
ok(c.get(f"/api/original/{oid}/documento?desde=0&hasta=9999", headers=H).status_code == 404, "bloques fuera del documento: 404")
ok(c.get(f"/api/original/{oid}/documento?desde=5&hasta=2", headers=H).status_code == 404, "desde mayor que hasta: 404")
ok(c.get(f"/api/original/{oid}/documento?desde=-1&hasta=2", headers=H).status_code == 422, "negativo: 422")
ok(c.get(f"/api/original/{oid}/documento?desde=0&hasta=2&contexto=99", headers=H).status_code == 422, "contexto fuera de rango: 422")
r = c.get("/api/original/" + "0" * 32 + "/documento?desde=0&hasta=1", headers=H)
ok(r.status_code == 404 and "ya no está disponible" in r.json()["detail"], "id desconocido: 404 con el motivo")
ok(c.get(f"/api/original/{oid}/documento?desde=0&hasta=1").status_code == 401, "sin token: 401")
ok(c.get(f"/api/original/{oid}/pagina/1", headers=H).status_code == 404, "pedir la página de un Word no rompe (404)")

# ══════════════════════════════════════════════════════════════════════════
print("5. De punta a punta")
# ══════════════════════════════════════════════════════════════════════════
originales.olvidar_todo()
res = pipeline._adjuntar_original({"questions": preguntas()}, raw, "examen.docx")
ok(res.get("original_id") and res.get("original_tipo") == "docx", "un .docx devuelve `original_id` y `original_tipo`")
ok(all(q["data"].get("bloques") for q in res["questions"]), "cada pregunta ubicada lleva sus `bloques`")
ok(res["questions"][0]["data"]["bloques"] == list(lugares[1]), "los mismos que ubicar_preguntas")
res_txt = pipeline._adjuntar_original({"questions": preguntas()}, b"hola", "x.txt")
ok("original_id" not in res_txt, "un TXT no tiene original")
res_mal = pipeline._adjuntar_original({"questions": preguntas()}, b"esto no es un docx", "x.docx")
ok("original_id" not in res_mal and not any("bloques" in q["data"] for q in res_mal["questions"]), "un .docx dañado: la conversión sigue, sin original")
import modelo  # noqa: E402
q = modelo.Pregunta.desde_dict(res["questions"][0]) if hasattr(modelo.Pregunta, "desde_dict") else None
if q is not None:
    ok(list(q.a_dict()["data"]["bloques"]) == list(lugares[1]), "`bloques` viaja por el modelo de la pregunta")
ok(modelo._es_par_de_enteros([1, 2]) and not any(modelo._es_par_de_enteros(x) for x in ([1], [1, 2, 3], ["a", "b"], [True, 2], "12", None)), "el campo `bloques` solo acepta un par de enteros")

# ══════════════════════════════════════════════════════════════════════════
print("6. Entradas hostiles")
# ══════════════════════════════════════════════════════════════════════════
t0 = time.time()
enorme = ["⟦rojo⟧" * 400 + "x" * 5000 for _ in range(50)]
class _D:  # un Word inventado muy cargado
    bloques_planos = ["texto " * 600] * 50
    bloques_ricos = enorme
    tablas_ricas = {}
    ubicaciones = None
v = origen_docx.construir_vista(_D())
ok(v and all(sum(len(t[0]) for t in b["p"]) <= origen_docx.MAX_TEXTO_BLOQUE for b in v["bloques"]), "un párrafo enorme se corta en la vista")
largo = ["a" * 5000 + " ⟦" * 3000 for _ in range(300)]
origen_docx.ubicar_preguntas(largo, preguntas())
origen_docx.construir_vista(type("X", (), {"bloques_planos": largo, "bloques_ricos": largo, "tablas_ricas": {}, "ubicaciones": None})())
ok(time.time() - t0 < 2, f"textos patológicos no cuelgan ({time.time() - t0:.2f} s)")
ok(origen_docx.construir_vista(type("X", (), {"bloques_planos": ["x"] * (origen_docx.MAX_BLOQUES + 1), "bloques_ricos": ["x"] * (origen_docx.MAX_BLOQUES + 1), "tablas_ricas": {}, "ubicaciones": None})()) is None,
   "un documento con demasiados bloques no guarda vista")
for malo in (None, [], [1], [1, 2, 3], ["a", 2], [3, 1], [-1, 2], [True, 2], [0, 10**9], "12"):
    assert origen_docx.parsear_bloques(malo) is None, malo
ok(origen_docx.parsear_bloques([2, 5]) == (2, 5), "parsear_bloques: válidos e inválidos")
originales.olvidar_todo()

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
