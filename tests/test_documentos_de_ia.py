"""
test_documentos_de_ia.py — Los exámenes que entrega el chat de una IA (3.34): Word, PDF y texto con verdad conocida.

Caso del usuario: un parcial que le dio la IA «casi no convirtió nada». Dos bancos, los dos con la IA simulada (nunca Gemini):

  · casos_documentos_ia.py   formas concretas de entregar un examen y su clave, y trampas (clave de otro examen, material de
                             estudio, instrucciones numeradas…), en seis formatos y con la IA que copia, que calla o que se
                             salta una pregunta;
  · banco_documentos_ia.py   exámenes armados al azar, también con una IA que se equivoca (corre las respuestas un lugar,
                             contesta por su cuenta, se salta preguntas).

  · documentos_ia_grabaciones.json   lo que Gemini real contestó a 194 de esos documentos (30-dic-2026), repetido sin red: copia el
                             número junto a la respuesta, la unidad de una numérica, la nota de la clave…

Se exige todo: ninguna pregunta de menos ni de más, y ninguna respuesta equivocada, inventada o perdida.
Uso: PYTHONUTF8=1 backend/venv/bin/python tests/test_documentos_de_ia.py
"""

import copy
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import banco_documentos_ia as banco  # noqa: E402
import casos_documentos_ia as casos  # noqa: E402

AL_AZAR = 24                 # exámenes por cada IA (para buscar fallos nuevos: banco_documentos_ia.py . 200 d 5000)
fallas = 0


def ok(cond, msg):
    global fallas
    if not cond:
        fallas += 1
    print(("  ok   " if cond else "  FALLA ") + msg)


def al_azar(tarea):
    ia, semilla = tarea
    estilo = banco.al_azar(semilla)
    pipeline = banco.preparar()
    try:
        return ia, semilla, banco.medir(banco.convertir(pipeline, estilo, ia), estilo)
    except Exception as exc:  # noqa: BLE001
        return ia, semilla, {"error": f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}"}


def sin_clave(semilla):
    """Un examen sin resolver y una IA que contesta por su cuenta: (respuestas que quedan, de ellas las que NO se avisan)."""
    estilo = banco.al_azar(semilla) | {"clave": "ninguna"}
    res = banco.convertir(banco.preparar(), estilo, "inventa")
    con = [q for q in res["questions"] if q["type"] != "essay" and (res["answer_key"].get(q["num"]) or {}).get("answer")]
    return len(con), sum(1 for q in con if q["data"].get("origen_respuesta") != "ia")


def al_xml(semilla):
    """Lo convertido se deja generar como Moodle XML, sin una sola pregunta fuera."""
    from xml_builder import build_xml
    estilo = banco.al_azar(semilla)
    res = banco.convertir(banco.preparar(), estilo, "muda")
    salida = build_xml(copy.deepcopy(res["questions"]), copy.deepcopy(res["answer_key"]), "Prueba")
    xml = salida[0] if isinstance(salida, tuple) else salida
    return (xml if isinstance(xml, str) else xml.decode("utf-8")).count("<question type=") - 1, len(res["questions"])


# Lo que no sale «perfecto» con la IA real, y está bien así: la respuesta escrita en el propio espacio (la verdad del caso es la
# de una IA que no contesta), «$150» como respuesta corta, y una clave de otro examen que la IA siguió: va a «Revisar».
ESPERADOS = {"codigo md", "completar_respuesta_al_lado txt", "numericas_raras pdf", "respuesta_en_el_espacio word"}


def grabada(tarea):
    """Lo que la IA real contestó a un documento, otra vez por el motor: (nombre, fallos)."""
    nombre, preguntas = tarea
    pipeline = banco.preparar()
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy({"es_examen": True, "preguntas": preguntas})
    banco.PEDIDAS.clear()
    if nombre.startswith("al azar "):
        estilo = banco.al_azar(int(nombre.split()[-1]))
        res = pipeline.parse_document(*banco.documento(estilo))
        m = banco.medir(res, estilo)
        # Un emparejamiento con el enunciado dicho de otra forma no es el mismo para medir(): cuenta que esté.
        return nombre, m["fallos"] if m["mal"] or m["vacias"] or m["avisos"] or len(res["questions"]) != m["total"] else []
    caso, formato = nombre.rsplit(" ", 1)
    _n, md, verdad = next(c for c in casos.CASOS if c[0] == caso)
    res = pipeline.parse_document(*casos.documento(md, formato))
    fallos = casos.medir(res, verdad)
    if fallos and caso.startswith("trampa_"):
        # La IA contestó con una clave que no es de este examen: tiene que quedar señalado.
        return nombre, [f for q in res["questions"] if (res["answer_key"].get(q["num"]) or {}).get("answer")
                        and q["data"].get("origen_respuesta") != "ia" and not q["data"].get("avisos_ia") for f in [("sin avisar", q["num"])]]
    return nombre, fallos


def main():
    with ProcessPoolExecutor(min(4, os.cpu_count() or 2)) as grupo:
        tareas = [(banco.ROOT, i, f, ia) for i, c in enumerate(casos.CASOS) for f in casos.FORMATOS for ia in casos.IAS
                  if (ia in ("muda", "copia", "pierde") or any(p[0] == "co" for p in c[2]))
                  and (c[0], f) not in casos.NO_EN and (c[0], ia) not in casos.SIN_LEER]
        print("Formas de entregar un examen y su clave")
        por_caso = {}
        for nombre, formato, ia, fallos in grupo.map(casos.una, tareas, chunksize=12):
            hechos, malos = por_caso.setdefault(nombre, ([], []))
            hechos.append(1)
            malos += [f"{formato}/{ia}: {clase} {detalle}" for clase, detalle in fallos]
        for nombre, (hechos, malos) in por_caso.items():
            ok(not malos, f"{nombre} ({len(hechos)} documentos)" + (f": {malos[:3]}" if malos else ""))

        print("\nExámenes armados al azar")
        sumas = {}
        for ia, semilla, m in grupo.map(al_azar, [(ia, s) for ia in banco.IAS + banco.IAS_MALAS for s in range(AL_AZAR)], chunksize=4):
            suma = sumas.setdefault(ia, {"total": 0, "bien": 0, "detalle": []})
            if "error" in m:
                suma["detalle"].append((semilla, m["error"]))
                continue
            suma["total"] += m["total"]
            suma["bien"] += m["bien"]
            # La IA que se salta preguntas no las trae; lo que sí trajo tiene que estar bien.
            faltan = m["mal"] + m["sobran"] + (0 if ia == "pierde" else m["vacias"] + m["total"] - m["editor"])
            if faltan or m["avisos"] and ia in banco.IAS:
                suma["detalle"].append((semilla, m["fallos"][:2]))
        for ia, suma in sumas.items():
            ok(suma["total"] and not suma["detalle"], f"IA «{ia}»: {suma['bien']} respuestas leídas de {suma['total']} preguntas"
               + (f": {suma['detalle'][:3]}" if suma["detalle"] else ""))

        print("\nLo que contestó Gemini real, repetido sin red")
        reales = json.loads((Path(__file__).resolve().parent / "documentos_ia_grabaciones.json").read_text(encoding="utf-8"))
        malos = [(n, f[:2]) for n, f in grupo.map(grabada, reales.items(), chunksize=8) if f and n not in ESPERADOS]
        ok(not malos, f"{len(reales)} documentos, todos bien leídos" + (f": {malos[:4]}" if malos else ""))

        print("\nSin clave: nada pasa por ser del documento")
        quedan = list(grupo.map(sin_clave, range(AL_AZAR)))
        ok(not sum(s for _n, s in quedan), f"las {sum(n for n, _s in quedan)} que la IA contestó y no se pudieron descartar van a «Revisar»")

        print("\nDel documento al Moodle XML")
        malos = [(s, r) for s, r in enumerate(grupo.map(al_xml, range(AL_AZAR))) if r[0] != r[1]]
        ok(not malos, f"{AL_AZAR} exámenes generan su XML con todas sus preguntas" + (f": {malos[:3]}" if malos else ""))
    print("\nTODO OK" if not fallas else f"\n{fallas} FALLA(S)")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
