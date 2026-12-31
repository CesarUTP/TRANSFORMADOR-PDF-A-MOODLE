"""
test_hojas_impresas.py — las hojas para el celular que ya están impresas se siguen leyendo (3.35).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_hojas_impresas.py             # compara con lo fijado
    PYTHONUTF8=1 backend/venv/bin/python tests/test_hojas_impresas.py --guardar   # lo fija de nuevo

El identificador de una hoja sale de lo que quedó impreso en ella y de dónde cayó cada burbuja. Si un cambio mueve una burbuja o
una palabra de una evaluación que no cambió, las hojas repartidas dejan de calificarse. Aquí se fijan el identificador, las
filas y el tamaño del enlace de 26 evaluaciones × 3 diseños. **Volver a guardar significa dejar sin leer hojas ya impresas**:
solo si es inevitable, y diciéndoselo al docente. Sin red.

Las imágenes del ejemplo están fijas en `hojas_impresas_imagenes.json`: el identificador cuenta el archivo de cada imagen, y
hechas en el momento salen con otra compresión en cada sistema (en Linux, otros bytes para los mismos píxeles).
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests"), str(ROOT / "tests" / "synthetic")]

import exportar_pdf  # noqa: E402
import omr  # noqa: E402
import pdf_regresion as pr  # noqa: E402

BASE = ROOT / "tests" / "eval_results" / "hojas_impresas.json"
IMAGENES = json.loads((BASE.parent / "hojas_impresas_imagenes.json").read_text(encoding="utf-8"))
pr._png = lambda ancho, alto, *_: IMAGENES[f"{ancho}x{alto}"]
DISENOS = {"carta": {}, "legal_versiones": {"papel": "legal", "hoja_version": 1}, "a4_sin_partes": {"papel": "a4", "partes": False}}


def evaluaciones():
    yield "extra", *pr.examen_extra()
    for nombre, qs in pr.base.bancos().items():
        questions, clave = pr.adapt(pr.xf.perfect_model(qs))
        validas, _ = pr.partition_questions(questions, clave)
        if validas:
            yield nombre, validas, clave


actual = {}
for nombre, qs, clave in evaluaciones():
    for diseno, extra in DISENOS.items():
        datos = exportar_pdf.DatosExamen(**{**pr.DATOS, "contenido": "folleto_hoja_clave", "documento": "hoja", "hoja_corregible": True, **extra})
        plan, lugar = exportar_pdf.preparar_plan(qs, clave, 100, datos)
        if not plan.corregible:
            actual[f"{nombre}|{diseno}"] = None
            continue
        version = omr.version_de_hoja(plan.corregible, "A", lugar)
        actual[f"{nombre}|{diseno}"] = [plan.corregible.examen, len(version["filas"]),
                                        hashlib.sha256(json.dumps(version, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]]

if "--guardar" in sys.argv:
    BASE.write_text(json.dumps(actual, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Fijadas {len(actual)} hojas ({sum(v is not None for v in actual.values())} con burbujas)")
    sys.exit(0)
fijo = json.loads(BASE.read_text(encoding="utf-8"))
distintas = [k for k in sorted(set(fijo) | set(actual)) if fijo.get(k) != actual.get(k)]
for k in distintas[:20]:
    print(f"  FALLA {k}: {fijo.get(k)} → {actual.get(k)}")
print("TODO OK" if not distintas else f"{len(distintas)} FALLA(S)", f"({len(actual)} hojas)")
sys.exit(1 if distintas else 0)
