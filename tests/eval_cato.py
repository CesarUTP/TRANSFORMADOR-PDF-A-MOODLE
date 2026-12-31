"""
eval_cato.py — Mide a Cato con Gemini REAL sobre los casos fijos de cato_casos.py y, si se pide, graba sus respuestas.

    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py                      # mide y compara con lo grabado
    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py --grabar             # mide y reemplaza las grabaciones
    PYTHONUTF8=1 backend/venv/bin/python tests/eval_cato.py --solo agua-mezcla-10 estadistica-tema-8

USA GEMINI REAL (de 12 a 25 llamadas por caso, unos 3 o 4 centavos cada uno): no correrlo sin pedirlo. `--tope` es un límite
duro de gasto en dólares y `--cuenta` el archivo donde se suma lo gastado entre corridas. Usa la clave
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
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import cato_casos as C  # noqa: E402
import ia_proveedor  # noqa: E402
from config import GEMINI_MODEL_NAME  # noqa: E402
from xml_builder import build_xml  # noqa: E402

logging.disable(logging.WARNING)


class SinPresupuesto(RuntimeError):
    pass


class Gasto:
    """Lo gastado en Gemini, sumado en un archivo entre corridas; no deja empezar una llamada que pueda pasar del tope."""
    MARGEN = 0.02                                    # más que la llamada más cara que hace Cato

    def __init__(self, tope: float, archivo: str = ""):
        self.tope, self.archivo, self.cerrojo = tope, Path(archivo) if archivo else None, threading.Lock()
        self.total = json.loads(self.archivo.read_text())["usd"] if self.archivo and self.archivo.exists() else 0.0

    def antes(self) -> None:
        with self.cerrojo:
            if self.total + self.MARGEN * 10 > self.tope:        # hasta diez llamadas a la vez (escribir o comprobar)
                raise SinPresupuesto(f"Se llegó al tope de ${self.tope:.2f} (gastados ${self.total:.4f}).")

    def sumar(self, usd: float) -> None:
        with self.cerrojo:
            self.total += usd
            if self.archivo:
                self.archivo.write_text(json.dumps({"usd": round(self.total, 6)}))


def contar_gasto(gasto: Gasto, uso: dict):
    """Envuelve el proveedor para sumar cada llamada (también las que van a la vez). Devuelve la función que lo deshace."""
    prov = ia_proveedor.proveedor_actual()
    original, original_cache = prov.generar, prov.crear_cache

    def generar(partes, **kw):
        gasto.antes()
        t = time.time()
        r = original(partes, **kw)
        una = {"prompt_tokens": r.prompt_tokens, "output_tokens": r.output_tokens, "cached_tokens": r.cached_tokens}
        gasto.sumar(C.costo(una))
        with gasto.cerrojo:
            uso["llamadas"] += 1
            uso["segundos"] = round(uso["segundos"] + time.time() - t, 1)
            for k, v in una.items():
                uso[k] += v
        return r

    def crear_cache(partes, **kw):
        gasto.antes()
        gasto.sumar(sum(len(p.texto or "") for p in partes) / 3 * C.PRECIO_ENTRADA / 1_000_000)
        return original_cache(partes, **kw)

    prov.generar, prov.crear_cache = generar, crear_cache

    def deshacer() -> None:
        prov.generar, prov.crear_cache = original, original_cache
    return deshacer


def medir(nombre: str, gasto: Gasto):
    """Corre un caso con Gemini real. Devuelve (ia_cache, uso, propuesta, salida)."""
    _, encargo = C.CASOS[nombre]
    uso = {"llamadas": 0, "prompt_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "segundos": 0.0}
    deshacer = contar_gasto(gasto, uso)
    inicio = time.time()
    try:
        cache: dict = {}
        propuesta, salida = C.correr(encargo, cache)
    finally:
        deshacer()
    uso["reloj"] = round(time.time() - inicio, 1)
    return cache, uso, propuesta, salida


def linea(m: dict, uso: dict) -> str:
    tipos = ", ".join(f"{t} {m['tipos_creados'].get(t, 0)}/{n}" for t, n in m["tipos_pedidos"].items())
    return (f"{m['creadas']}/{m['pedidas']} creadas · {m['para_revisar']} para revisar · {m['omitidas']} omitidas · "
            f"larga {m['correcta_es_la_mas_larga']} · letras {m['correcta_por_letra']}\n      tipos: {tipos}\n"
            f"      recursos {m.get('recursos_pedidos')} (faltan {m.get('recursos_que_faltan')}) · reglas {m.get('reglas_pedidas')} "
            f"(sin demostrar {m.get('reglas_que_faltan')}) · niveles {m.get('niveles')}\n"
            f"      {uso['llamadas']} llamadas · {uso['prompt_tokens']} + {uso['output_tokens']} tokens "
            f"({uso.get('cached_tokens', 0)} de caché) · "
            f"{uso.get('reloj', uso['segundos'])} s · ${C.costo(uso):.4f}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide a Cato con Gemini real (gasta llamadas).")
    ap.add_argument("--grabar", action="store_true", help="reemplaza las grabaciones con esta corrida")
    ap.add_argument("--solo", nargs="+", metavar="CASO", help="solo estos casos")
    ap.add_argument("--tope", type=float, default=0.5, help="dólares que no se pueden pasar (0,50 si no se dice)")
    ap.add_argument("--cuenta", default="", help="archivo donde se suma lo gastado entre corridas")
    ap.add_argument("--salida", default="", help="carpeta donde dejar lo creado en JSON, para leerlo")
    args = ap.parse_args()
    gasto = Gasto(args.tope, args.cuenta)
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
            cache, uso, propuesta, salida = medir(nombre, gasto)
        except SinPresupuesto as exc:
            print("   DETENIDO:", exc)
            return 3
        except Exception as exc:  # noqa: BLE001 — un caso que falla no detiene a los demás
            print("   ERROR:", type(exc).__name__, getattr(exc, "detail", exc))
            continue
        for k in total:
            total[k] = round(total[k] + uso[k], 1) if k == "segundos" else total[k] + uso[k]
        m = C.metricas(propuesta, salida)
        if args.salida:
            Path(args.salida).mkdir(parents=True, exist_ok=True)
            C.guardar_json(Path(args.salida) / f"{nombre}.json", {"propuesta": propuesta, "salida": salida, "ia": cache, "uso": uso})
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
                "esperado": C.huella(propuesta, salida, build_xml),
            })
            print("   grabado en", ruta.relative_to(ROOT))
    print(f"\nGastado en total: ${gasto.total:.4f} de ${gasto.tope:.2f}")
    print(f"Total: {total['llamadas']} llamadas · {total['prompt_tokens']} + {total['output_tokens']} tokens "
          f"({total['cached_tokens']} de caché) · "
          f"{total['segundos']} s · ${C.costo(total):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
