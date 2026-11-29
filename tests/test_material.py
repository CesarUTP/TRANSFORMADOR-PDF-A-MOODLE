"""
test_material.py — un libro o material de estudio se detiene antes de la IA, y ninguna evaluación de prueba cae.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_material.py

Sin red ni Gemini.
"""

import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["HOME"] = tempfile.mkdtemp()
logging.disable(logging.CRITICAL)

from extractor import extract_text_from_pdf, extract_text_from_txt  # noqa: E402
from material import motivo_de_material  # noqa: E402
from rutas_convertir import _material_en  # noqa: E402

fallas = []


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


PARRAFO = ("El ciclo del agua describe cómo el agua se mueve entre la superficie y la atmósfera, impulsada por la energía "
           "del Sol, y cómo vuelve a la tierra en forma de lluvia que alimenta los ríos y los acuíferos de cada cuenca. ")
libro = "Capítulo 1\n" + PARRAFO * 90 + "\nPreguntas de repaso\n1. ¿Qué es la evaporación?\n2. ¿Qué es una cuenca?\n3. ¿Por qué llueve?\n"

print("1. Se detiene el material de estudio")
motivo = motivo_de_material(libro)
ok(motivo and "libro o material de estudio" in motivo and "solo 3 preguntas reconocibles" in motivo, f"un capítulo largo con 3 preguntas ({motivo})")
ok("ninguna pregunta" in (motivo_de_material(PARRAFO * 90) or ""), "un texto largo sin preguntas")
ok("ISBN" in (motivo_de_material("Fundamentos de redes. ISBN 978-607-32-4010-5. " + PARRAFO) or ""), "un libro con ISBN, aunque el trozo sea corto")
ok(_material_en(libro.encode("utf-8"), ".txt", "capitulo.txt") == motivo, "el chequeo previo lo dice también de un TXT")

print("2. No se detiene una evaluación")
ok(motivo_de_material(PARRAFO * 5 + "\n1. ¿Qué es la evaporación?") is None, "un parcial con una lectura corta (decide la IA)")
casos = PARRAFO * 45 + "\n" + "".join(f"{i}. Explique el caso {i}.\n" for i in range(1, 11))
ok(motivo_de_material(casos) is None, "un parcial con lecturas largas y 10 preguntas")
sin_numeros = (PARRAFO * 2 + "¿Qué ocurre después?\n") * 40
ok(motivo_de_material(sin_numeros) is None, "preguntas sin numerar")
lista = subprocess.run(["git", "ls-files", "samples"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
detenidas, vistas = [], 0
for ruta in lista:
    if ruta.endswith((".pdf", ".txt")) and "no_es_examen" not in ruta:
        datos = (ROOT / ruta).read_bytes()
        texto = extract_text_from_pdf(datos) if ruta.endswith(".pdf") else extract_text_from_txt(datos)
        vistas += 1
        if motivo_de_material(texto):
            detenidas.append(ruta)
ok(vistas >= 20 and not detenidas, f"ninguna de las {vistas} evaluaciones de prueba se detiene {detenidas}")
ok(_material_en(b"no es un pdf", ".pdf", "roto.pdf") is None, "un archivo ilegible no se juzga aquí")

print()
print("TODO OK" if not fallas else f"{len(fallas)} FALLA(S)")
sys.exit(1 if fallas else 0)
