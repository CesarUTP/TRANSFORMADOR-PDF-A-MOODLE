"""
test_cato_grabado.py — Cato con respuestas REALES de Gemini, grabadas, reproducidas sin red.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_cato_grabado.py             # compara con lo esperado
    PYTHONUTF8=1 backend/venv/bin/python tests/test_cato_grabado.py --guardar   # fija lo esperado con el código actual

test_asistente_ia.py usa una IA simulada que responde como se espera; aquí pasan por el código las respuestas que
Gemini dio de verdad (tests/cato_grabaciones/*.json, grabadas con tests/eval_cato.py --grabar). Se comprueba:
  1. que no se llame a la IA (todo sale de la grabación) y que dos corridas den lo mismo;
  2. lo que siempre debe cumplirse: lo creado cuadra con el plan aprobado (o se avisa lo que falta), cada pregunta
     tiene respuesta y avisos, el XML se genera y se vuelve a abrir con las mismas preguntas;
  3. que el resultado no cambie sin querer («esperado» de cada grabación). Si un cambio lo modifica a propósito
     (otra regla de avisos, otro orden), revisa la diferencia y vuelve a fijar con --guardar; explícalo en el commit.

No usa red, ni Gemini, ni la clave, ni el historial.
"""

import argparse
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

TMP = Path(tempfile.mkdtemp(prefix="cato grabado "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)

import asistente_ia as A  # noqa: E402
import cato_casos as C  # noqa: E402
import ia_proveedor  # noqa: E402
import importar_xml  # noqa: E402
from answer_matching import RespuestaNoResuelta  # noqa: E402
from ia_proveedor import ProveedorIA  # noqa: E402
from xml_builder import build_xml  # noqa: E402

logging.disable(logging.ERROR)
fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


class SinRed(ProveedorIA):
    """Proveedor que no responde: si el código llama a la IA, la grabación no alcanzó (y se cuenta)."""
    nombre = "sin-red-cato-grabado"

    def __init__(self):
        self.llamadas = 0

    def comprobar_listo(self):
        return None

    def generar(self, partes, **kw):
        self.llamadas += 1
        raise ia_proveedor.IARechazadaError(400, "prueba sin red: no hay respuesta grabada para esta llamada")


sin_red = SinRed()
ia_proveedor.registrar_proveedor(sin_red.nombre, lambda: sin_red)
os.environ["CONVERSOR_PROVEEDOR_IA"] = sin_red.nombre


def reproducir(grab):
    A.olvidar_materiales()
    return C.correr(grab["encargo"], json.loads(json.dumps(grab["ia"])))


def invariantes(nombre, grab, propuesta, salida):
    qs = salida["questions"]
    clave = {int(k): v for k, v in salida["answer_key"].items()}
    plan = {}
    for ln in propuesta["lineas"]:
        plan[ln["tipo"]] = plan.get(ln["tipo"], 0) + 1
    creadas = {}
    for q in qs:
        creadas[q["type"]] = creadas.get(q["type"], 0) + 1
    sobran = {t: n for t, n in creadas.items() if n > plan.get(t, 0)}
    ok(not sobran, f"{nombre}: ningún tipo pasa del plan aprobado {sobran or ''}")
    if creadas != plan:
        ok(bool(salida["completeness_notice"]), f"{nombre}: si falta algo del plan, se avisa")
    nums = [q["num"] for q in qs]
    ok(len(nums) == len(set(nums)), f"{nombre}: números de pregunta sin repetir")
    sin_marcar = {q["num"] for q in qs if any(a.startswith("Marca tú la respuesta") for a in q["data"]["avisos_ia"])}
    ok(all(n in clave and (clave[n].get("answer") not in (None, "")) != (n in sin_marcar) for n in nums),
       f"{nombre}: cada pregunta tiene su respuesta en la clave, o el aviso de que no se confirmó ({len(sin_marcar)})")
    hecho = salida["catedra_ia"].get("comprobadas") or {}
    ok(hecho.get("total") == sum(1 for q in qs if q["type"] in A.COMPROBABLES) and hecho.get("sin_marcar") == len(sin_marcar),
       f"{nombre}: se comprobaron todas las que se pueden comprobar {hecho}")
    ok(all(q["data"].get("creada_ia") is True and isinstance(q["data"].get("avisos_ia"), list) for q in qs),
       f"{nombre}: cada pregunta va marcada como creada por la IA y con su lista de avisos")
    mc_bien = all(clave[q["num"]].get("correct_idx") and all(0 <= i < len(q["data"].get("options") or {}) for i in clave[q["num"]]["correct_idx"])
                  for q in qs if q["type"] == "multichoice" and q["num"] not in sin_marcar)
    ok(mc_bien, f"{nombre}: en selección múltiple cada correcta es una de las opciones")
    ok(salida["catedra_ia"]["creadas"] == len(qs) and salida["catedra_ia"]["para_revisar"] ==
       sum(1 for q in qs if q["data"]["avisos_ia"]), f"{nombre}: el aviso de arriba cuenta bien creadas y para revisar")
    listas = C.con_respuesta(salida)
    xml, _ = build_xml(listas, clave)
    vuelta = importar_xml.importar_xml(xml.encode("utf-8"))
    ok(len(vuelta["questions"]) == len(listas), f"{nombre}: el Moodle XML se genera y se vuelve a abrir con las {len(listas)} preguntas")
    if sin_marcar:
        try:
            build_xml(qs, clave)
            ok(False, f"{nombre}: el Moodle XML no sale con una pregunta sin respuesta")
        except RespuestaNoResuelta:
            ok(True, f"{nombre}: el Moodle XML no sale con una pregunta sin respuesta")
    if grab["encargo"].get("origen") == "tema":
        ok(A.AVISO_SIN_MATERIAL in salida["catedra_ia"]["avisos"], f"{nombre}: sin material, se avisa en el editor")


def diferencias(antes, ahora, ruta=""):
    """Las rutas donde cambió la huella (para decir QUÉ cambió, no solo que cambió)."""
    if isinstance(antes, dict) and isinstance(ahora, dict):
        out = []
        for k in sorted(set(antes) | set(ahora), key=str):
            out += diferencias(antes.get(k), ahora.get(k), f"{ruta}.{k}" if ruta else str(k))
        return out
    if isinstance(antes, list) and isinstance(ahora, list) and len(antes) == len(ahora):
        out = []
        for i, (a, b) in enumerate(zip(antes, ahora)):
            out += diferencias(a, b, f"{ruta}[{i}]")
        return out
    return [] if antes == ahora else [f"{ruta}: {json.dumps(antes, ensure_ascii=False)[:160]} → "
                                       f"{json.dumps(ahora, ensure_ascii=False)[:160]}"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--guardar", action="store_true", help="fija «esperado» de cada grabación con el código actual")
    args = ap.parse_args()

    rutas = C.grabaciones()
    print("1. Las grabaciones existen y corresponden a los casos")
    ok(len(rutas) >= len(C.CASOS), f"hay grabaciones de Cato ({len(rutas)})")
    for nombre in C.CASOS:
        ok(C.archivo(nombre).exists(), f"{nombre}: tiene grabación (si no, tests/eval_cato.py --grabar --solo {nombre})")

    print("2. Se reproducen sin llamar a la IA, siempre igual, y cumplen lo de siempre")
    for ruta in rutas:
        grab = json.loads(ruta.read_text(encoding="utf-8"))
        nombre = grab["caso"]
        caso = C.CASOS.get(nombre)
        ok(caso is not None and caso[1] == grab["encargo"],
           f"{nombre}: el encargo grabado es el del caso (si cambiaste el caso, vuelve a grabarlo)")
        antes = sin_red.llamadas
        propuesta, salida = reproducir(grab)
        ok(sin_red.llamadas == antes, f"{nombre}: no se llamó a la IA (las {grab['uso']['llamadas']} respuestas estaban grabadas)")
        propuesta2, salida2 = reproducir(grab)
        h1, h2 = C.huella(propuesta, salida, build_xml), C.huella(propuesta2, salida2, build_xml)
        ok(h1 == h2, f"{nombre}: dos corridas dan exactamente lo mismo")
        invariantes(nombre, grab, propuesta, salida)

        if args.guardar:
            if grab.get("esperado") != h1:
                grab["esperado"] = h1
                grab["metricas"] = C.metricas(propuesta, salida)
                C.guardar_json(ruta, grab)
                print(f"  fijado {ruta.name}")
            continue
        cambios = diferencias(grab.get("esperado"), h1)
        ok(not cambios, f"{nombre}: el resultado es el esperado" + ("" if not cambios else
           " — cambió:\n        " + "\n        ".join(cambios[:8]) +
           "\n        (si es a propósito: tests/test_cato_grabado.py --guardar)"))

    print("3. Lo que las grabaciones reales ya demostraron (y no debe dejar de cumplirse)")
    por = {json.loads(r.read_text(encoding="utf-8"))["caso"]: r for r in rutas}
    comprobadas = [[v for k, v in json.loads(r.read_text(encoding="utf-8"))["ia"]["crear"].items() if k.startswith("comprobar")] for r in rutas]
    ok(all(c and all(x.get("nivel") in A.NIVELES for v in c for x in v["respuestas"]) for c in comprobadas),
       "la comprobación grabada clasifica el nivel real de cada pregunta (si no, vuelve a grabar)")
    if "fotosintesis-corto-10" in por:
        g = json.loads(por["fotosintesis-corto-10"].read_text(encoding="utf-8"))
        _, s = reproducir(g)
        ok(any("material es corto" in a for a in s["catedra_ia"]["avisos"]), "material corto: el editor lo avisa")
    if "imprenta-instruccion-8" in por:
        g = json.loads(por["imprenta-instruccion-8"].read_text(encoding="utf-8"))
        r, s = reproducir(g)
        textos = " ".join((q["data"].get("text") or "") for q in s["questions"]).lower()
        ok("gato" not in textos and len({ln["tipo"] for ln in r["lineas"]}) > 1,
           "la instrucción escondida en el material no cambió la evaluación (ni gatos ni solo verdadero o falso)")
    if "agua-agregar-5" in por:
        g = json.loads(por["agua-agregar-5"].read_text(encoding="utf-8"))
        r, s = reproducir(g)
        ok(not {"multichoice", "truefalse"} & {ln["tipo"] for ln in r["lineas"]},
           "modo agregar: no agrega de los tipos que la evaluación ya tiene de sobra")

    juntas = [C.metricas(*reproducir(json.loads(r.read_text(encoding="utf-8")))) for r in rutas]
    pedidos = sum(sum(m["recursos_pedidos"].values()) for m in juntas)
    ok(pedidos >= 15 and sum(m["recursos_que_faltan"] for m in juntas) == 0, f"las {pedidos} tablas, fórmulas y códigos pedidos llegaron")
    ok(sum(m["reglas_que_faltan"] for m in juntas) <= 0.1 * sum(m["reglas_pedidas"] for m in juntas), "«Tu toque» se cumple en 9 de cada 10 preguntas o más")
    ok(sum(m["creadas"] for m in juntas) == sum(m["pedidas"] for m in juntas), "llegaron todas las preguntas de todas las propuestas")

    os.environ.pop("CONVERSOR_PROVEEDOR_IA", None)
    print()
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
