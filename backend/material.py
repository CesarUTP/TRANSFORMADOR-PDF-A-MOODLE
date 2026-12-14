"""
material.py — ¿El documento es una evaluación o un libro/material de estudio?

La IA ya rechaza lo que no es una evaluación, pero un capítulo de libro trae preguntas de repaso y a veces las
convertía. Esto lo mira ANTES, en el equipo y sin gastar la clave: si el documento es largo y casi no tiene
preguntas para su tamaño, o trae un ISBN, Cátedra se detiene y le pregunta al docente.

Medido sobre los documentos de prueba: una evaluación real tiene menos de 100 palabras por pregunta (también las
de 14 y 19 páginas); un libro, cientos. Los límites dejan un margen amplio para los parciales con lecturas.
"""

import re
from typing import Optional

from validator import estimate_expected_questions

PALABRAS_LARGO = 2500          # por debajo no se juzga: decide la IA
PALABRAS_POR_PREGUNTA = 300

_ISBN = re.compile(r"\bISBN(?:-1[03])?\s*(?::\s*)?(?:97[89][-\s]?)?\d[-\s\d]{8,}[\dXx]\b")


def motivo_de_material(texto: str) -> Optional[str]:
    """Una frase para el docente si `texto` parece un libro o material de estudio; None si no."""
    texto = texto or ""
    if _ISBN.search(texto):
        return "Tiene un ISBN: parece un libro."
    palabras = len(texto.split())
    if palabras < PALABRAS_LARGO:
        return None
    # La secuencia 1, 2, 3… de preguntas, o los signos de interrogación si no van numeradas: lo que más haya.
    preguntas = max(estimate_expected_questions(texto), texto.count("?"))
    if preguntas and palabras / preguntas <= PALABRAS_POR_PREGUNTA:
        return None
    if not preguntas:
        cuantas = "ninguna pregunta reconocible"
    else:
        cuantas = "solo 1 pregunta reconocible" if preguntas == 1 else f"solo {preguntas} preguntas reconocibles"
    miles = f"{round(palabras, -2):,}".replace(",", " ")
    return f"Tiene unas {miles} palabras y {cuantas}: parece un libro o material de estudio."
