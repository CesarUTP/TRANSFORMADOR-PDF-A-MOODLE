"""
eval_cato.py — Mide a Cato con Gemini REAL sobre los casos fijos de cato_casos.py y, si se pide, graba sus respuestas.

    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py                      # mide y compara con lo grabado
    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py --grabar             # mide y reemplaza las grabaciones
    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py --solo agua-mezcla-10 estadistica-tema-8

USA GEMINI REAL (de 3 a 5 llamadas por caso, unos centavos en total): no correrlo sin pedirlo. Usa la clave
guardada en la app y no la muestra. No toca el historial (no importa main ni database).

Sirve para comparar antes y después de cambiar un prompt o cuando Google cambie el modelo: cantidades exactas,
preguntas para revisar, avisos, letra de la correcta, tokens, segundos y costo estimado. Las grabaciones
(tests/cato_grabaciones/*.json) las reproduce sin red tests/test_cato_grabado.py en cada verificar.py.
"""

import argparse
import datetime
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import asistente_ia as A  # noqa: E402
import cato_casos as C  # noqa: E402
import ia_proveedor  # noqa: E402
from config import GEMINI_MODEL_NAME  # noqa: E402
from xml_builder import build_xml  # noqa: E402

logging.disable(logging.WARNING)


def medir(nombre: str):
    """Corre un caso con Gemini real. Devuelve (ia_cache, uso, resumen, salida)."""
    _, encargo = C.CASOS[nombre]
    prov = ia_proveedor.proveedor_actual()
    original = prov.generar
    uso = {"llamadas": 0, "prompt_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "segundos": 0.0}

    def generar(partes, **kw):
        t = time.time()
        r = original(partes, **kw)
        uso["llamadas"] += 1
        uso["segundos"] = round(uso["segundos"] + time.time() - t, 1)
        uso["prompt_tokens"] += r.prompt_tokens
        uso["output_tokens"] += r.output_tokens
        uso["cached_tokens"] += r.cached_tokens
        return r

    prov.generar = generar
    try:
        cache: dict = {}
        resumen, salida = C.correr(A, encargo, cache)
    finally:
        prov.generar = original
    return cache, uso, resumen, salida


def linea(m: dict, uso: dict) -> str:
    tipos = ", ".join(f"{t} {m['tipos_creados'].get(t, 0)}/{n}" for t, n in m["tipos_pedidos"].items())
    return (f"{m['creadas']}/{m['pedidas']} creadas · {m['para_revisar']} para revisar · {m['omitidas']} omitidas · "
            f"larga {m['correcta_es_la_mas_larga']} · letras {m['correcta_por_letra']}\n      tipos: {tipos}\n"
            f"      {uso['llamadas']} llamadas · {uso['prompt_tokens']} + {uso['output_tokens']} tokens "
            f"({uso.get('cached_tokens', 0)} de caché) · "
            f"{uso['segundos']} s · ${C.costo(uso):.4f}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide a Cato con Gemini real (gasta llamadas).")
    ap.add_argument("--grabar", action="store_true", help="reemplaza las grabaciones con esta corrida")
    ap.add_argument("--solo", nargs="+", metavar="CASO", help="solo estos casos")
    args = ap.parse_args()
    nombres = args.solo or list(C.CASOS)
    desconocidos = [n for n in nombres if n not in C.CASOS]
    if desconocidos:
        print("Casos desconocidos:", ", ".join(desconocidos), "| hay:", ", ".join(C.CASOS))
        return 2
    try:
        ia_proveedor.proveedor_actual().comprobar_listo()
    except ia_proveedor.ErrorIA as exc:
        print("No hay clave de Gemini lista:", exc)
        return 2

    total = {"llamadas": 0, "prompt_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "segundos": 0.0}
    for nombre in nombres:
        descripcion, encargo = C.CASOS[nombre]
        print(f"\n== {nombre}: {descripcion}")
        try:
            cache, uso, resumen, salida = medir(nombre)
        except Exception as exc:  # noqa: BLE001 — un caso que falla no detiene a los demás
            print("   ERROR:", type(exc).__name__, getattr(exc, "detail", exc))
            continue
        for k in total:
            total[k] = round(total[k] + uso[k], 1) if k == "segundos" else total[k] + uso[k]
        m = C.metricas(A, resumen, salida)
        print("   ahora:   ", linea(m, uso))
        print("   avisos:  ", m["avisos"] or "ninguno", "| generales:", m["avisos_generales"] or "ninguno")
        ruta = C.archivo(nombre)
        if ruta.exists():
            antes = json.loads(ruta.read_text(encoding="utf-8"))
            print(f"   grabado ({antes.get('grabado')}, {antes.get('modelo')}):", linea(antes["metricas"], antes["uso"]))
        if args.grabar:
            C.guardar_json(ruta, {
                "caso": nombre, "descripcion": descripcion, "encargo": encargo,
                "modelo": GEMINI_MODEL_NAME, "grabado": datetime.date.today().isoformat(),
                "uso": uso, "metricas": m, "ia": cache,
                "esperado": C.huella(resumen, salida, build_xml),
            })
            print("   grabado en", ruta.relative_to(ROOT))
    print(f"\nTotal: {total['llamadas']} llamadas · {total['prompt_tokens']} + {total['output_tokens']} tokens "
          f"({total['cached_tokens']} de caché) · "
          f"{total['segundos']} s · ${C.costo(total):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
