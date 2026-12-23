"""
test_papel_al_azar.py — Exámenes con formato × diseños de papel al azar (3.29): ni el PDF ni el Word fallan, no falta
ninguna pregunta y nada se sale de la hoja.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_papel_al_azar.py [semilla] [cuántos]

Las preguntas salen del generador de test_ida_y_vuelta_xml.py. Sin red; la base es temporal.
"""

import collections
import io
import json
import logging
import os
import random
import re
import sys
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="conv papel "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
import database  # noqa: E402

database.get_db_path = lambda: TMP / "exams_history.db"  # ANTES de importar main

import pypdfium2 as pdfium  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import exportar_pdf as E  # noqa: E402
import main  # noqa: E402
import rutas_pdf  # noqa: E402
import seguridad  # noqa: E402
import test_ida_y_vuelta_xml as gen  # noqa: E402
import texto_rico as tr  # noqa: E402

logging.disable(logging.CRITICAL)
SEMILLA = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
CUANTOS = int(sys.argv[2]) if len(sys.argv) > 2 else 45
R = random.Random(SEMILLA)
gen.R.seed(SEMILLA)
C = TestClient(main.app, base_url="http://127.0.0.1:8000", headers={"X-Conversor-Token": seguridad.TOKEN}, raise_server_exceptions=False)
fallos, ejemplos = collections.Counter(), {}


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallos[texto] += 1


def anota(motivo, ejemplo):
    fallos[motivo] += 1
    ejemplos.setdefault(motivo, ejemplo)


def limpio(s):
    return re.sub(r"[^0-9a-z]", "", s.lower())


def examen(cuantas):
    """Preguntas al azar; cada enunciado empieza con una seña para saber que salió impreso."""
    preguntas, clave = [], {}
    for i in range(1, cuantas + 1):
        q, k, _ = gen.pregunta()
        q["num"] = i
        campo = "text" if q["type"] == "cloze" else "stem"
        rico = q["data"].get("rico") or {}
        if R.random() < .08 and campo == "stem":            # palabras y direcciones que no se pueden partir por un espacio
            q["data"][campo] = R.choice(["supercalifragilisticoespialidoso" * 4, "https://ejemplo.org/" + "ruta/" * 30, "palabra " * 60]).strip()
            rico.pop(campo, None)
        if rico.get(campo):
            rico[campo].insert(0, {"t": "p", "c": [{"x": f"zq{i}z"}]})
            q["data"][campo] = tr.normalizado(tr.plano(rico[campo]))
        else:
            q["data"][campo] = f"zq{i}z {q['data'][campo]}"
        preguntas.append(q)
        clave[str(i)] = k
    return preguntas, clave


def diseno():
    si = lambda p: R.random() < p  # noqa: E731
    return {
        "contenido": R.choice(["examen_y_clave", "solo_examen", "folleto_hoja_clave"]), "papel": R.choice(list(E.PAPELES)), "margenes": R.choice(list(E.MARGENES)),
        "columnas": R.choice([1, 2]), "densidad": R.choice(list(E.DENSIDADES)), "estilo": R.choice(list(E.ESTILOS_DISENO)), "opciones_en_linea": si(.5),
        "fuente_titulos": R.choice(list(E.FUENTES)), "fuente_preguntas": R.choice(list(E.FUENTES)), "tam_titulos": R.choice([E.TAM_MIN, 11, E.TAM_MAX]),
        "tam_preguntas": R.choice([E.TAM_MIN, 10, E.TAM_MAX]), "partes": si(.6), "mezclar": si(.6), "cuadro_puntos": si(.4), "plegado": si(.15),
        "clave_comentada": si(.5), "hoja_corregible": si(.4), "hoja_estilo": R.choice(list(E.ESTILOS_HOJA)), "procedimiento_numerica": si(.3),
        "procedimiento_corta": si(.3), "antes_de_empezar": si(.3), "institucion": R.choice(["", "Universidad de Ejemplo", "X" * 150]), "docente": "Prof. Ñ",
        "instrucciones": R.choice(["", "Lea bien. " * 20]), "identificacion": R.choice(["cedula", "numero"]), "cifras_numero": R.randint(4, 12),
        "pie_campos": R.sample(list(E.PIE_CAMPOS), R.randint(0, len(E.PIE_CAMPOS)))}


def exportar(preguntas, clave, datos, formato):
    return C.post("/api/exportar_examen", json={"filename": "x", "total_points": sum(q["points"] for q in preguntas), "questions": preguntas,
                                                "answer_key": clave, "datos": {**datos, "formato": formato}})


def revisar_pdf(crudo, datos):
    pdf, texto = pdfium.PdfDocument(crudo), ""
    for pagina in pdf:
        tp = pagina.get_textpage()
        ancho, alto = pagina.get_size()
        texto += tp.get_text_range()
        if not datos["plegado"]:                              # en el folleto cada hoja lleva dos páginas dentro
            for j in range(tp.count_rects()):
                x0, y0, x1, y1 = tp.get_rect(j)
                if x1 > ancho - 6 or x0 < 6 or y0 < -1 or y1 > alto + 1:
                    anota("texto fuera de la hoja", (datos, [round(v) for v in (x0, y0, x1, y1, ancho, alto)]))
                    break
    pdf.close()
    return texto


print("La hoja que califica el celular y su clave cambian de página en el mismo sitio")
qs = [{"num": 1, "type": "numerical", "points": 1, "data": {"stem": "¿Cuánto?"}}, {"num": 2, "type": "truefalse", "points": 1, "data": {"stem": "¿Sí?"}},
      {"num": 3, "type": "multichoice", "points": 1, "data": {"stem": "¿Cuál?", "options": {"A": "a", "B": "b", "C": "c"}}}]
ak = {"1": {"type": "numerical", "answer": "5"}, "2": {"type": "truefalse", "answer": "Verdadero"}, "3": {"type": "multichoice", "answer": "b", "correct_idx": [1]}}
base = {"contenido": "folleto_hoja_clave", "hoja_corregible": True, "identificacion": "numero", "cuadro_puntos": True, "partes": True, "margenes": "anchos"}
base["instrucciones"] = "Lea bien. " * 20
distintas, bien = 0, 0
for tam in (11, 16, 18, 20):
    for largo in (0, 100, 130, 160):
        for papel in ("carta", "a4"):
            d = {**base, "tam_titulos": tam, "institucion": "X" * largo, "papel": papel}
            r = exportar(qs, ak, d, "pdf")
            if r.status_code != 200:
                anota("un título largo rompe la hoja con su clave", (d, r.text[:200]))
                continue
            bien += 1
            plan, posiciones = E.preparar_plan(qs, {int(k): v for k, v in ak.items()}, 3, rutas_pdf._datos_examen(rutas_pdf.DatosPortada(**{**d, "documento": "clave"}), "x"))
            if not plan.corregible:
                continue
            seccion = next(x for x in plan.secciones if x.omr)
            dibujo = E._Dibujante(replace(plan, secciones=[seccion]))
            dibujo.construir()
            if dibujo.posiciones({f.etiqueta: len(f.letras) for f in plan.corregible.filas}) != posiciones:
                distintas += 1
ok(bien == 32, "32 encabezados de todos los tamaños: ninguno rompe la exportación")
ok(not distintas, "y cada burbuja de la clave cae donde en la hoja")

print(f"{CUANTOS} exámenes con formato y diseños al azar (semilla {SEMILLA})")
for _ in range(CUANTOS):
    preguntas, clave = examen(R.choice([1, 3, 8, 14]))
    datos = diseno()
    for formato in ("pdf", "word"):
        r = exportar(preguntas, clave, datos, formato)
        if r.status_code != 200:
            anota(f"{formato}: error {r.status_code}", json.dumps([datos, preguntas], ensure_ascii=False)[:1500])
            continue
        if formato == "pdf":
            texto = limpio(revisar_pdf(r.content, datos))
        else:
            texto = limpio(re.sub(r"<[^>]+>", "", zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode("utf-8")))
        faltan = [q["num"] for q in preguntas if f"zq{q['num']}z" not in texto]
        if faltan:
            anota(f"{formato}: faltan preguntas", (datos, faltan))
for motivo, ejemplo in ejemplos.items():
    print(f"  FALLA {motivo} ({fallos[motivo]} veces). Ejemplo: {str(ejemplo)[:900]}")
ok(not ejemplos, "PDF y Word sin errores, con todas las preguntas y nada fuera de la hoja")

print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLA(S)")
sys.exit(1 if fallos else 0)
