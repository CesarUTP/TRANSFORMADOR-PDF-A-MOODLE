"""
test_formato_estandar.py — Un TXT que ya viene en el formato de Cátedra se convierte SIN la IA.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_formato_estandar.py

Caso del usuario (4-dic-2026): un TXT con «Pregunta N:» y la tabla RESPUESTAS tardaba un minuto «ordenando las
preguntas» con Gemini; el lector local lo arma en centésimas. Ante la menor duda, se sigue usando la IA. Sin red.
"""

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import pipeline  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


llamadas = []


class IAUsada(Exception):
    pass


def ia_simulada(*a, **k):
    llamadas.append(1)
    raise IAUsada()


pipeline.extract_structured = ia_simulada
pipeline.verify_and_format = ia_simulada


class ProveedorSimulado:
    """Sin red ni la clave del equipo: el resultado no depende de si este equipo tiene una clave guardada (en el CI
    no hay; aquí sí)."""
    con_clave = True

    def comprobar_listo(self):
        if not self.con_clave:
            raise pipeline.ia_proveedor.IASinClaveError("Falta tu clave de Gemini.")


PROVEEDOR = ProveedorSimulado()
pipeline.ia_proveedor.proveedor_actual = lambda: PROVEEDOR

ESTANDAR = """Pregunta 1:
¿Cuál es la capital de Panamá?
A. Colón
B. Ciudad de Panamá
C. David

Pregunta 2:
El Canal de Panamá une dos océanos.

Pregunta 3:
Relaciona cada país con su capital.

Columna A:
1. Perú
2. Chile

Columna B:
a. Lima
b. Santiago
c. Quito

Pregunta 4:
El agua hierve a [A: 100 / 50 / 20] grados al nivel del mar.

RESPUESTAS
Nº  Tipo            Respuesta correcta
1   múltiple        Ciudad de Panamá
2   verdaderofalso  Verdadero
3   emparejamiento  1-a; 2-b
4   completar       A. 100
"""


def convertir(texto: str):
    llamadas.clear()
    try:
        return pipeline.parse_document(texto.encode("utf-8"), "evaluacion.txt"), False
    except IAUsada:
        return None, True


print("1. En el formato de Cátedra: sin IA")
r, uso_ia = convertir(ESTANDAR)
ok(not uso_ia and r is not None and len(r["questions"]) == 4, "las 4 preguntas salen sin llamar a la IA")
if r:
    tipos = [q["type"] for q in r["questions"]]
    ok(tipos == ["multichoice", "truefalse", "matching", "cloze"], f"cada una con su tipo ({tipos})")
    ok(r["answer_key"][1]["answer"] == "Ciudad de Panamá" and r["answer_key"][3]["pairs"] == {"1": "a", "2": "b"},
       "con la clave del documento")
    ok(not r.get("skipped_questions"), "sin preguntas omitidas")

print("2. Ante cualquier duda: con IA, como siempre")
_, uso_ia = convertir(ESTANDAR.split("RESPUESTAS")[0])
ok(uso_ia, "sin la sección RESPUESTAS")
_, uso_ia = convertir(ESTANDAR.replace("Pregunta 2:", "Pregunta 5:"))
ok(uso_ia, "numeración con un salto")
_, uso_ia = convertir(ESTANDAR.replace("4   completar       A. 100\n", ""))
ok(uso_ia, "una pregunta sin su fila en RESPUESTAS")
_, uso_ia = convertir(ESTANDAR.replace("1   múltiple ", "1   ensayo   "))
ok(uso_ia, "el tipo de la tabla no coincide con la pregunta")
_, uso_ia = convertir("1. ¿Cuál es la capital de Panamá?\na) Colón\nb) Ciudad de Panamá\nRespuesta: b\n" * 3)
ok(uso_ia, "un examen en otro formato")

print("3. Sin clave de Gemini")
PROVEEDOR.con_clave = False
r, uso_ia = convertir(ESTANDAR)
ok(not uso_ia and r is not None and len(r["questions"]) == 4, "el TXT en el formato de Cátedra se convierte igual")
try:
    convertir("1. ¿Cuál es la capital de Panamá?\na) Colón\nb) Ciudad de Panamá\nRespuesta: b\n" * 3)
    ok(False, "un TXT en otro formato pide la clave (503)")
except pipeline.HTTPException as exc:
    ok(exc.status_code == 503 and "clave" in str(exc.detail), "un TXT en otro formato pide la clave (503)")
try:
    pipeline.parse_document(b"%PDF-1.4", "evaluacion.pdf")
    ok(False, "un PDF pide la clave antes de leerse")
except pipeline.HTTPException as exc:
    ok(exc.status_code == 503, "un PDF pide la clave antes de leerse")
PROVEEDOR.con_clave = True

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
