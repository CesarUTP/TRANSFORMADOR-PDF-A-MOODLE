"""
eval_claves.py — ¿cuántas claves falsas detecta Cato y cuántas buenas señala de más? Con Gemini REAL sobre banco_claves.py.

    PYTHONUTF8=1 backend/venv/bin/python tests/eval_claves.py --tope 0.3 --cuenta ARCHIVO          # mide
    PYTHONUTF8=1 backend/venv/bin/python tests/eval_claves.py --grabar                              # y guarda las respuestas

Unas 25 llamadas (~4 centavos). No correrlo sin pedirlo. Las respuestas grabadas (claves_grabadas.json) las reproduce sin
red tests/test_claves.py. Al cambiar uno de sus prompts, repetirlo: lo que importa es no dejar pasar falsas.
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]

import asistente_ia as A  # noqa: E402
import banco_claves  # noqa: E402
import cato_casos  # noqa: E402
import cato_comprobar as K  # noqa: E402
from eval_cato import Gasto, contar_gasto  # noqa: E402
from ia_prompts import RAZONAMIENTO_COMPROBAR  # noqa: E402
from ia_proveedor import parte_texto  # noqa: E402

GRABADAS = ROOT / "tests" / "claves_grabadas.json"
SIN_MATERIAL = [parte_texto("(No hay material: el docente pidió la evaluación por tema.)")]
logging.disable(logging.WARNING)


def pedir_real(grabadas):
    def pedir(clave, prompt, texto, esquema, con_material):
        extra = {"material": SIN_MATERIAL} if con_material else {}
        grabadas[clave] = A._llamar(prompt, [parte_texto(texto)], esquema, 0.0, razonamiento=RAZONAMIENTO_COMPROBAR, **extra)
        return json.loads(json.dumps(grabadas[clave]))
    return pedir


def medir(pedir):
    """(falsas detectadas, falsas que pasan, buenas señaladas, sin comprobar) con sus motivos."""
    filas = banco_claves.todas()
    r = K.comprobar(pedir, "", [q for q, _, _, _ in filas], {q["num"]: k for q, k, _, _ in filas})
    salida = {"detectadas": [], "pasan": [], "de_mas": [], "sin_comprobar": []}
    for q, k, cierta, motivo in filas:
        j = r.get(q["num"])
        texto = (q["data"].get("stem") or q["data"].get("text")).split("\n")[0][:80] + " → " + K.clave_escrita(q, k)[:60]
        if j is None:
            salida["sin_comprobar"].append(texto)
        elif j["estado"] != "confirmada":
            salida["de_mas" if cierta else "detectadas"].append(f"{texto} · {j['estado']}: {j['motivo'][:140]}")
        elif not cierta:
            salida["pasan"].append(f"{texto} (la verdad: {motivo})")
    return salida


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide la comprobación de claves con Gemini real (gasta llamadas).")
    ap.add_argument("--grabar", action="store_true")
    ap.add_argument("--tope", type=float, default=0.2)
    ap.add_argument("--cuenta", default="")
    args = ap.parse_args()
    gasto, uso, grabadas = Gasto(args.tope, args.cuenta), {"llamadas": 0, "prompt_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "segundos": 0.0}, {}
    deshacer, t = contar_gasto(gasto, uso), time.time()
    try:
        r = medir(pedir_real(grabadas))
    finally:
        deshacer()
    print(f"Falsas detectadas {len(r['detectadas'])}/{len(banco_claves.FALSAS) + len(banco_claves.AMBIGUAS)} · buenas señaladas {len(r['de_mas'])}/{len(banco_claves.BUENAS)} · sin comprobar "
          f"{len(r['sin_comprobar'])} · {uso['llamadas']} llamadas · ${cato_casos.costo(uso):.4f} · {time.time() - t:.0f} s")
    for nombre in ("pasan", "de_mas", "sin_comprobar"):
        for x in r[nombre]:
            print(f"  {nombre}: {x}")
    if args.grabar:
        GRABADAS.write_text(json.dumps({"ia": grabadas, "esperado": {k: len(v) for k, v in r.items()}}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("Grabado en", GRABADAS.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
