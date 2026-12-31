"""
test_formato_estandar_piezas.py — justificaciones y enunciados compartidos de un TXT en el formato de Cátedra (3.35).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_formato_estandar_piezas.py [semilla] [cuántos]

Fallo de la 3.13 a la 3.34: «Justificación: …» se pegaba a la última opción o al enunciado (el estudiante leía la respuesta), y
el enunciado compartido se perdía sin aviso. Aquí: cada pieza con cada tipo, trampas que tienen que ir a la IA, y exámenes al
azar donde TODA palabra del documento tiene que llegar a su sitio. Sin red.
"""

import logging
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import pipeline  # noqa: E402
from xml_builder import build_xml  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    fallas += not cond
    print(("  ok   " if cond else "  FALLA ") + msg)


class IAUsada(Exception):
    pass


def _no(*a, **k):
    raise IAUsada()


class _Proveedor:
    def comprobar_listo(self):
        pass


pipeline.extract_structured = pipeline.verify_and_format = _no
pipeline.ia_proveedor.proveedor_actual = lambda: _Proveedor()

# tipo → (cuerpo, palabra de RESPUESTAS, respuesta, tipo interno, datos esperados)
PIEZAS = {
    "multiple": ("¿Cuál es la capital de Francia?\nA. Lyon\nB. París\nC. Niza", "múltiple", "París",
                 {"stem": "¿Cuál es la capital de Francia?", "options": {"A": "Lyon", "B": "París", "C": "Niza"}}),
    "vf": ("El Sol es una estrella.", "ciertofalso", "Verdadero", {"stem": "El Sol es una estrella."}),
    "pareo": ("Relaciona cada animal.\n\nColumna A:\n1. Perro\n2. Gato\n\nColumna B:\na. Felino\nb. Canino\nc. Bovino", "emparejamiento", "1-b; 2-a",
              {"stem": "Relaciona cada animal.", "col_a": {"1": "Perro", "2": "Gato"}, "col_b": {"a": "Felino", "b": "Canino", "c": "Bovino"}}),
    "ordenar": ("Ordena los números.\n\nElementos:\na. Diez\nb. Dos\nc. Cinco", "ordenar", "b, c, a",
                {"stem": "Ordena los números.", "items": {"a": "Diez", "b": "Dos", "c": "Cinco"}}),
    "completar": ("El agua hierve a [A: 100 / 50] grados.", "completar", "A. 100", {"text": "El agua hierve a [A: 100 / 50] grados."}),
    "corta": ("¿Cómo se llama el gas que respiramos?", "respuestacorta", "oxígeno", {"stem": "¿Cómo se llama el gas que respiramos?"}),
    "numerica": ("¿Cuántos minutos tiene una hora?", "numerico", "60", {"stem": "¿Cuántos minutos tiene una hora?"}),
    "ensayo": ("Explica qué es la gravedad.", "ensayo", "respuesta abierta", {"stem": "Explica qué es la gravedad."}),
}
RANGOS = ("Lee el siguiente caso y responde las preguntas {a} a {b}:", "Observe la siguiente tabla y conteste las preguntas {a} a la {b}.",
          "Usa el siguiente texto para responder las preguntas {a}-{b}:", "Texto para las preguntas {a} a {b}")
JUST = ("Justificación: {}", "JUSTIFICACIÓN: {}", "**Justificación:** {}", "Retroalimentación: {}")


def armar(partes):
    """partes: [(tipo, justificación | "", material | "", cuántas lo usan, forma del rango)]"""
    cuerpo, clave = "Prueba de repaso\nNombre: ________\n\n", "RESPUESTAS\nNº  Tipo  Respuesta correcta\n"
    for n, (tipo, just, material, usan, rango) in enumerate(partes, 1):
        texto, palabra, resp, _ = PIEZAS[tipo]
        if material:
            cuerpo += rango.format(a=n, b=n + usan - 1) + "\n" + material + "\n\n"
        cuerpo += f"Pregunta {n}:\n{texto}\n" + (just + "\n" if just else "") + "\n"
        clave += f"{n}   {palabra}   {resp}\n"
    return cuerpo + clave


def leer(texto):
    try:
        return pipeline.parse_document(texto.encode("utf-8"), "prueba.txt")
    except IAUsada:
        return None


def comprobar(partes):
    """"" si cada cosa quedó en su sitio; si no, qué falló."""
    r = leer(armar(partes))
    if r is None:
        return "fue a la IA"
    if len(r["questions"]) != len(partes):
        return f"salen {len(r['questions'])} preguntas"
    contexto, hasta = "", 0
    for n, (q, (tipo, just, material, usan, _r)) in enumerate(zip(r["questions"], partes), 1):
        if material:
            contexto, hasta = material, n + usan - 1
        d = q["data"]
        for campo, valor in PIEZAS[tipo][3].items():
            if d.get(campo) != valor:
                return f"{n} {tipo}.{campo} = {d.get(campo)!r}"
        dicho = just.split(":", 1)[1].strip(" *") if just else None
        if d.get("feedback") != dicho:
            return f"{n} {tipo}: justificación {d.get('feedback')!r}"
        if d.get("contexto") != ((TABLA_LEIDA if contexto == TABLA else contexto) if n <= hasta else None):
            return f"{n} {tipo}: enunciado compartido {d.get('contexto')!r}"
        if contexto == TABLA and n <= hasta and (d.get("rico") or {}).get("contexto", [{}])[0].get("t") != "tabla":
            return f"{n} {tipo}: la tabla del enunciado compartido llega como texto"
    return ""


TABLA = "| mes | ventas |\n| --- | --- |\n| enero | 5 |"      # llega como tabla de verdad (data.rico), con este texto plano
TABLA_LEIDA = "| mes | ventas |\n| enero | 5 |"
CASO = "Una tienda vende 10 cajas.\nCada caja cuesta 5."
print("1. La justificación, con cada tipo: última, en medio y con cada forma de escribirla")
for tipo in PIEZAS:
    malas = [m for f in JUST for p in ([(tipo, f.format("Porque sí."), "", 0, "")] * 3, [("vf", "", "", 0, ""), (tipo, f.format("Es (b), 3 de 4."), "", 0, ""), ("corta", "", "", 0, "")])
             if (m := comprobar(p))]
    ok(not malas, f"{tipo} {malas[:1] or ''}")

print("2. El enunciado compartido, con cada tipo delante y detrás")
for tipo in PIEZAS:
    malas = []
    for rango in RANGOS:
        for p in ([(tipo, "", CASO, 2, rango), ("vf", "", "", 0, ""), ("corta", "", "", 0, "")],                     # al principio
                  [(tipo, "", "", 0, ""), (tipo, "", CASO, 2, rango), (tipo, "", "", 0, ""), ("vf", "", "", 0, "")],     # en medio
                  [(tipo, "Justificación: Sí.", "", 0, ""), ("vf", "", CASO, 2, rango), (tipo, "", "", 0, "")],       # tras una justificación
                  [(tipo, "", CASO, 2, rango), ("vf", "", "", 0, ""), (tipo, "", "Otro material.", 2, rango), (tipo, "", "", 0, "")]):   # dos seguidos
            malas += [m] if (m := comprobar(p)) else []
    ok(not malas, f"{tipo} {malas[:1] or ''}")

print("3. Lo que no se entiende con seguridad va a la IA (nunca se pega ni se pierde)")
MC, VF = PIEZAS["multiple"][0], PIEZAS["vf"][0]
R2 = "RESPUESTAS\n1   múltiple   París\n2   ciertofalso   Verdadero\n"
BASE = "Prueba de repaso de conocimientos generales para el curso\n\n"
for nombre, texto in {
    "el rango no empieza en la pregunta que sigue": f"Lee el siguiente caso y responde las preguntas 2 a 3:\n{CASO}\n\nPregunta 1:\n{MC}\n\nPregunta 2:\n{VF}\n\n{R2}",
    "el rango se sale de la evaluación": f"Lee el siguiente caso y responde las preguntas 1 a 9:\n{CASO}\n\nPregunta 1:\n{MC}\n\nPregunta 2:\n{VF}\n\n{R2}",
    "la línea del rango trae datos": f"Un tanque pierde 2 litros por hora; responde las preguntas 1 a 2:\n{CASO}\n\nPregunta 1:\n{MC}\n\nPregunta 2:\n{VF}\n\n{R2}",
    "el rango habla de lo anterior": f"{CASO}\nCon base en el caso anterior responde las preguntas 1 a 2:\n\nPregunta 1:\n{MC}\n\nPregunta 2:\n{VF}\n\n{R2}",
    "un material sin decir qué preguntas lo usan": f"Lee el siguiente texto:\n{CASO}\n\nPregunta 1:\n{MC}\n\nPregunta 2:\n{VF}\n\n{R2}",
    "un título de parte entre preguntas": f"Pregunta 1:\n{MC}\n\nII PARTE. Verdadero o falso\n\nPregunta 2:\n{VF}\n\n{R2}",
    "un párrafo suelto tras las opciones": f"Pregunta 1:\n{MC}\n\nUna tienda vende diez cajas.\n\nPregunta 2:\n{VF}\n\n{R2}",
    "la justificación antes de las opciones": "Pregunta 1:\n¿Cuál es la capital de Francia?\nJustificación: Es la sede.\nA. Lyon\nB. París\n\nPregunta 2:\n" + VF + "\n\n" + R2,
    "otro párrafo tras la justificación": f"Pregunta 1:\n{MC}\nJustificación: Es la sede.\n\nUna tienda vende diez cajas.\n\nPregunta 2:\n{VF}\n\n{R2}",
    "de ordenar en la clave, y sin ninguna lista": f"Pregunta 1:\nOrdena los números.\nDiez\nDos\n\nPregunta 2:\n{VF}\n\nRESPUESTAS\n1   ordenar   b, a\n2   ciertofalso   Verdadero\n",
    "una lista de «Elementos:» en una de selección múltiple": f"Pregunta 1:\nOrdena los números.\nElementos:\na. Diez\nb. Dos\n\nPregunta 2:\n{VF}\n\nRESPUESTAS\n1   múltiple   Dos\n2   ciertofalso   Verdadero\n",
    "una pregunta que es solo su justificación": f"Pregunta 1:\n{MC}\n\nPregunta 2:\nJustificación: Es una estrella.\n\n{R2}",
    "un elemento entre las dos columnas que nadie recoge": "Pregunta 1:\nRelaciona.\n\nColumna A:\nPrimero esto\n1. Perro\n2. Gato\n\nColumna B:\na. Felino\nb. Canino\n\nPregunta 2:\n" + VF
                                                           + "\n\nRESPUESTAS\n1   emparejamiento   1-b; 2-a\n2   ciertofalso   Verdadero\n",
}.items():
    ok(leer(BASE + texto) is None, nombre)

print("4. Lo que parece y no es")
r = leer(BASE + "Pregunta 1:\nEl Sol es una estrella.\nJustificación: ______________\n\nPregunta 2:\nEl cielo es azul.\n\nRESPUESTAS\n1   ciertofalso   Verdadero\n2   ciertofalso   Verdadero\n")
ok(r is not None and "Justificación" in r["questions"][0]["data"]["stem"] and "feedback" not in r["questions"][0]["data"],
   "«Justificación: ____» es el espacio para que el estudiante escriba: se queda en el enunciado")
r = leer(BASE + "Pregunta 1:\n¿Cuántas preguntas tiene la prueba?\nA. 10\nB. 20\n\nPregunta 2:\nEl cielo es azul.\n\nRESPUESTAS\n1   múltiple   20\n2   ciertofalso   Verdadero\n")
ok(r is not None, "«¿Cuántas preguntas…?» no es un rango")

r = leer(BASE + f"Pregunta 1:\n{PIEZAS['ordenar'][0]}\n\nPregunta 2:\n{PIEZAS['ordenar'][0]}\n\nRESPUESTAS\n1   ordenar   b, c, a\n2   ordenar   b, b, a\n")
ok(r is None or r["answer_key"][1].get("orden") == ["b", "c", "a"] and not r["answer_key"][2].get("orden"), "un orden que repite una letra no se adivina")

print("5. El estudiante no ve la justificación, y el material sale en Moodle")
r = leer(armar([("multiple", "Justificación: Secreto uno.", CASO, 2, RANGOS[0]), ("vf", "Justificación: Secreto dos.", "", 0, "")]))
xml, _ = build_xml(r["questions"], r["answer_key"])
fuera = "".join(t.split("</generalfeedback>")[-1] for t in xml.split("<generalfeedback"))
ok("Secreto" in xml and "Secreto" not in fuera and xml.count("Una tienda vende 10 cajas") == 2, "la explicación va solo en la retroalimentación; el caso, en sus dos preguntas")

SEMILLA, CUANTOS = (int(x) for x in (sys.argv[1:3] + ["35", "400"][len(sys.argv[1:3]):]))
print(f"6. {CUANTOS} evaluaciones al azar (semilla {SEMILLA})")
az, malas = random.Random(SEMILLA), []
for _ in range(CUANTOS):
    partes, libre, total = [], 0, az.randint(2, 14)
    for n in range(1, total + 1):
        material, usan = "", 0
        if libre < n < total and az.random() < .35:
            usan = az.randint(2, min(4, total - n + 1))
            libre = n + usan - 1
            material = az.choice((CASO, TABLA, "A. Mendel cruzó guisantes.\nLuego contó.", "x = 1\n\ny = 2", "Hubo 3 a 4 casos."))
        partes.append((az.choice(list(PIEZAS)), az.choice(JUST).format(az.choice(("Porque sí.", "La B es falsa: 3 < 4.", "Ver a) y b).")))
                       if az.random() < .4 else "", material, usan, az.choice(RANGOS)))
    if (m := comprobar(partes)):
        malas.append((m, armar(partes)))
ok(not malas, f"todas con cada palabra en su sitio {malas[0][0] if malas else ''} ({len(malas)})")
if malas and "-v" in sys.argv:
    print(malas[0][1])

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
