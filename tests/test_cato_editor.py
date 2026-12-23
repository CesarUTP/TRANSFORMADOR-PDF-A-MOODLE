"""
«Dame otra» y «Agregar formato» (3.30): Cato con una pregunta que ya está en el editor, con la IA simulada.
Correr: PYTHONUTF8=1 backend/venv/bin/python tests/test_cato_editor.py
"""
import os
import random
import sys
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ / "tests")]
import database  # noqa: E402

_tmp = tempfile.mkdtemp()
database.get_db_path = lambda: os.path.join(_tmp, "prueba.db")
import ia_simulada  # noqa: E402
from ia_simulada import IASimulada, en_partes  # noqa: E402

ia = IASimulada()
ia_simulada.activar(lambda: ia)
from fastapi.testclient import TestClient  # noqa: E402

import asistente_ia as A  # noqa: E402
import cato_editor as E  # noqa: E402
import formato_documento as F  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402
import texto_rico as R  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    if not cond:
        fallas += 1
    print(("  ok    " if cond else "  FALLA ") + msg)


def nueva(**estropear):
    global ia
    ia = IASimulada()
    ia.estropear = estropear


c, H = TestClient(main.app, base_url="http://127.0.0.1:8000"), {"X-Conversor-Token": seguridad.TOKEN}


def otra(q, r=None, **mas):
    return c.post("/api/otra_pregunta", json={"pregunta": q, "respuesta": r, **mas}, headers=H)


def formato(q, r=None):
    return c.post("/api/agregar_formato", json={"pregunta": q, "respuesta": r}, headers=H)


def mc(stem, opciones=("Uno", "Dos", "Tres", "Cuatro"), **data):
    return {"num": 4, "type": "multichoice", "data": {"stem": stem, "options": dict(zip("ABCDEF", opciones)), **data}}


# ══════════════════════════════════════════════════════════════════════════
print("1. «Dame otra»")
# ══════════════════════════════════════════════════════════════════════════
CLAVE = {"answer": "Dos", "correct_idx": [1]}
nueva()
r = otra(mc("¿Qué proceso previene defectos?", tema="Calidad", nivel="comprender"), CLAVE)
una = r.json()
pedido = next(t for p, t in ia.pedidos if p == "crear")
ok(r.status_code == 200 and una["pregunta"]["type"] == "multichoice" and len(una["pregunta"]["data"]["options"]) == 4, "mismo tipo y mismas opciones")
ok(una["pregunta"]["data"]["nivel"] == "comprender" and una["pregunta"]["data"]["tema"] == "Calidad", "mismo nivel y mismo tema")
ok("¿Qué proceso previene defectos?" in pedido and "no la repitas" in pedido, "la IA recibe la original para no repetirla")
ok("comprobar" in ia.pasos(), "otra lectura la contesta antes de proponerla")
q5 = mc("¿Qué proceso?", ("a1", "b1", "c1", "d1", "e1"))
nueva()
otra(q5, CLAVE)
ok("5 opciones" in next(t for p, t in ia.pedidos if p == "crear"), "conserva cuántas opciones tenía")
nueva()
otra(mc("¿Cuáles?"), {"answer": "Uno | Dos", "correct_idx": [0, 1]})
ok("VARIAS correctas" in next(t for p, t in ia.pedidos if p == "crear").split("PLAN APROBADO")[-1], "si tenía varias correctas, la nueva también")
nueva()
sin_tema = otra(mc("¿Qué proceso?"), CLAVE).json()["pregunta"]["data"]
ok("tema" not in sin_tema and not sin_tema["avisos_ia"], "una pregunta convertida (sin tema ni nivel) también sirve")

nueva()
d = otra(mc("¿Qué proceso?", nivel="aplicar"), CLAVE, pedido={"recurso": "tabla", "cambio": "mas", "texto": "con cifras en dólares."}).json()["pregunta"]["data"]
ok(d["nivel"] == "analizar" and d["rico"]["stem"] and any(b["t"] == "tabla" for b in d["rico"]["stem"]), "más exigente y con una tabla")
ok(d["pedido_ia"] == {"recurso": "tabla", "reglas": ["con cifras en dólares"]}, "lo que pide el docente es una regla que se comprueba")
nueva()
otra(mc("¿Qué proceso?", pedido_ia={"recurso": "codigo", "reglas": ["en Python"]}), CLAVE)
t = next(t for p, t in ia.pedidos if p == "crear")
ok("recurso: codigo" in t and "DEBE (1): en Python" in t, "conserva lo que se pidió al crearla")
nueva()
otra(mc("uno " * 50), CLAVE, pedido={"corta": True})
ok("menos de 30 palabras" in next(t for p, t in ia.pedidos if p == "crear"), "«más corta» dice cuántas palabras")
nueva()
r = otra({"type": "matching", "data": {"stem": "Relaciona", "nivel": "aplicar", "col_a": {"1": "a", "2": "b"}, "col_b": {"a": "x", "b": "y"}}}, {"pairs": {"1": "a", "2": "b"}}, pedido={"cambio": "mas"})
ok(r.status_code == 422 and "no da para ser más exigente" in r.json()["detail"] and not ia.pedidos, "si el tipo no da para más, se dice sin gastar una llamada")

nueva()
png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
d = otra(mc("Según la figura, ¿qué proceso?", contexto="Una fábrica anota sus gastos.", images=[{"mime": "image/png", "b64": png}]), CLAVE).json()["pregunta"]["data"]
t = next(t for p, t in ia.pedidos if p == "crear")
ok("Una fábrica anota sus gastos." in t and "ya escrito" in t.lower() and "contexto" not in d, "con enunciado compartido: usa el caso y no lo repite")
ok("IMÁGENES DE LA PREGUNTA" in t and "las conserva" in t, "con imágenes: la nueva se apoya en ellas")
ok("Una fábrica anota sus gastos." in next(t for p, t in ia.pedidos if p == "comprobar"), "la otra lectura también lee el caso")

nueva()
base = {"origen": "material", "materiales": ["a" * 32], "evaluacion": "Quiz"}
r = otra(mc("¿Qué proceso?"), CLAVE, base=base)
ok(r.status_code == 200 and E.AVISO_SIN_SU_MATERIAL in r.json()["pregunta"]["data"]["avisos_ia"], "sin el material en memoria, la escribe y lo avisa")
ident = c.post("/api/asistente/material", files={"file": ("m.txt", ("El proceso alfa previene los defectos de la fábrica. " * 30).encode())}, headers=H).json()["id"]
nueva()
r = otra(mc("¿Qué proceso?"), CLAVE, base={**base, "materiales": [ident]})
ok("previene los defectos de la fábrica" in ia.pedidos[0][1] and E.AVISO_SIN_SU_MATERIAL not in r.json()["pregunta"]["data"]["avisos_ia"], "con el material en memoria, sale de él")

print("   …entradas raras")
for q in ({}, {"type": "multichoice"}, {"type": "x", "data": {"stem": "a"}}, {"type": ["a"], "data": {}}, {"type": "multichoice", "data": [1]}, {"type": "cloze", "data": {"stem": "a"}}):
    nueva()
    ok(otra(q).status_code == formato(q).status_code == 422 and not ia.pedidos, f"422 sin llamar a la IA: {str(q)[:50]}")
RARAS = [None, 7, "x", [], {}, [None], {"a": 1}, -1, True, "ñ" * 9000]
azar = random.Random(330)
malos = []
for _ in range(150):
    nueva()
    tipo = azar.choice(A.TIPOS)
    data = {"stem": "Un enunciado", "text": "Un [A: uno / dos] texto", **{k: azar.choice(RARAS) for k in ("options", "col_a", "col_b", "rico", "nivel", "tema", "contexto", "images", "pedido_ia", "feedback") if azar.random() < 0.5}}
    cuerpo = {"pregunta": {"type": tipo, "data": data}, "respuesta": azar.choice(RARAS + [{"correct_idx": [None, 99], "pairs": 4}])}
    for ruta, mas in (("otra_pregunta", {"pedido": {k: azar.choice(RARAS) for k in ("recurso", "cambio", "corta", "texto")}, "otras": [azar.choice(RARAS)],
                                         "base": {k: azar.choice(RARAS) for k in ("origen", "materiales", "texto", "evaluacion", "tema")}}), ("agregar_formato", {})):
        try:
            x = c.post(f"/api/{ruta}", json={**cuerpo, **mas}, headers=H)
            if x.status_code not in (200, 422):
                malos.append((ruta, x.status_code, x.text[:200], cuerpo))
        except Exception as exc:  # noqa: BLE001
            malos.append((ruta, repr(exc)[:300], traceback.format_exc().split('File ')[-1][:200], str(cuerpo)[:200]))
ok(not malos, f"300 peticiones deformes al azar sin un error interno ({len(malos)}: {sorted({str(m[1:3]) for m in malos})[:6]})")
ia.sin_clave = True
ok(otra(mc("a b"), CLAVE).status_code == formato(mc("a b"), CLAVE).status_code == 503, "sin clave de Gemini: 503")

# ══════════════════════════════════════════════════════════════════════════
print("2. «Agregar formato»: qué se acepta y qué no")
# ══════════════════════════════════════════════════════════════════════════


def doc(t):
    return F.de_la_ia(t) or R.desde_plano(t)


def ve(antes, despues):
    return E.lo_que_cambio(doc(antes), doc(despues))


VENTAS = "La tienda vendió 120 cajas en enero, 95 cajas en febrero y 140 cajas en marzo. ¿En qué mes vendió más?"
SI = [
    (VENTAS, "La tienda vendió:\n| Cajas | Mes |\n| --- | --- |\n| 120 | enero |\n| 95 | febrero |\n| 140 | marzo |\n¿En qué mes vendió más?"),
    ("A y B cuestan 100 y 200 dólares. ¿Cuál es más caro?", "| Producto | Precio (dólares) |\n| --- | --- |\n| A | 100 |\n| B | 200 |\n¿Cuál es más caro?"),
    ("Deriva f(x) = x^2 - 4", "Deriva \\(f(x) = x^2 - 4\\)"),
    ("Calcula (a+b)/2 si a = 3 y b = 5", "Calcula \\(\\frac{a+b}{2}\\) si \\(a = 3\\) y \\(b = 5\\)"),
    ("Si x <= 3 y sqrt(x) >= 1", "Si \\(x \\le 3\\) y \\(\\sqrt{x} \\geq 1\\)"),
    ("El área es πr²", "El área es \\(\\pi r^2\\)"),
    ("¿Qué imprime?\nfor i in range(3): print(i)", "¿Qué imprime?\n```\nfor i in range(3):\n    print(i)\n```"),
    ("La función print() muestra", "La función `print()` muestra"),
    ("¿Cuál NO es un proceso?", "¿Cuál **NO** es un proceso?"),
    ("Hay:\n- pan\n- agua", "Hay:\n- pan\n- agua"),
    ("Con [A: uno / dos] se hace x^2", "Con [A: uno / dos] se hace \\(x^2\\)"),
]
for a, b in SI:
    ok(ve(a, b)[0] == "", f"se acepta: {b[:60]!r} {ve(a, b)}")
NO = [
    (VENTAS, SI[0][1].replace("| 95 |", "| 96 |"), "los números"),
    (VENTAS, SI[0][1].replace("enero", "@").replace("febrero", "enero").replace("@", "febrero"), "el orden de los datos"),
    (VENTAS, SI[0][1].replace("| 120 | enero |\n| 95 | febrero |", "| 95 | enero |\n| 120 | febrero |"), "el orden de los datos"),
    (VENTAS, SI[0][1].replace("más?", "menos?"), "el orden de los datos"),
    ("Los que no pagaron: 3 en enero, 4 en marzo", "| Mes | Pagaron |\n| --- | --- |\n| 3 | enero |\n| 4 | marzo |", "palabras que cambian el sentido"),
    ("Deriva x^2 - 4", "Deriva \\(x^2 + 4\\)", "los signos"),
    ("Si x <= 3", "Si \\(x < 3\\)", "los signos"),
    ("Deriva x^2", "Calcula la derivada de \\(x^2\\)", "el texto"),
    ("¿Cuál NO es?", "¿Cuál es?", "el texto"),
    ("¿Qué imprime?\nprint(2 ** 3)", "¿Qué imprime?\n```\nprint(2 * 3)\n```", "el código"),
    ("¿Qué imprime?\nfor i in range(3): print(i)", "¿Qué imprime?\n```\nfor i in range(3):\nprint(i)\n```", "el código"),
    ("Con [A: uno / dos] y [B: x / y]", "Con [A: dos / uno] y [B: x / y]", "los espacios"),
]
for a, b, que in NO:
    ok(ve(a, b)[0] == que, f"se rechaza ({que}): {b[:50]!r} {ve(a, b)}")
ok(ve(VENTAS, SI[0][1])[1] == [], f"no dice que se perdió nada si solo quitó lo que unía los datos {ve(VENTAS, SI[0][1])}")

# ══════════════════════════════════════════════════════════════════════════
print("3. «Agregar formato»: lo que llega al editor")
# ══════════════════════════════════════════════════════════════════════════
nueva()
q = mc("¿Cuál es la derivada de x^2 - 4?", ("2x", "x^2 + 1", "2", "x"), nivel="aplicar", confianza="alta", avisos_ia=["duda"], page=3)
x = formato(q, {"answer": "x^2 + 1", "correct_idx": [1]}).json()
d = x["pregunta"]["data"]
ok(x["cambio"] and d["stem"] == "¿Cuál es la derivada de \\(x^2 - 4\\)?" and d["options"]["B"] == "\\(x^2 + 1\\)", "la fórmula queda en LaTeX en el enunciado y en la opción")
ok(x["respuesta"] == {"answer": "\\(x^2 + 1\\)", "correct_idx": [1]}, "la respuesta correcta sigue siendo la misma opción")
ok({k: d[k] for k in ("nivel", "confianza", "avisos_ia", "page")} == {k: q["data"][k] for k in ("nivel", "confianza", "avisos_ia", "page")}, "lo demás de la pregunta no cambia")
nueva()
x = formato(mc("¿Qué es un proceso?"), CLAVE).json()
ok(not x["cambio"] and x["pregunta"]["data"] == mc("¿Qué es un proceso?")["data"], "si no hay nada que darle, no cambia")
nueva(formato=lambda d, t: {"enunciado": en_partes(SI[0][1]), "opciones": [{"letra": "A", "texto": "Uno de más"}, {"letra": "Z", "texto": "x"}, 7]})
x = formato(mc(VENTAS), CLAVE).json()
d = x["pregunta"]["data"]
ok(any(b["t"] == "tabla" for b in d["rico"]["stem"]) and R.coincide(d["rico"]["stem"], d["stem"]), "los datos pasan a una tabla y el texto plano coincide con ella")
ok(d["options"]["A"] == "Uno", "una opción que la IA cambió se queda como estaba")
nueva(formato=lambda d, t: {"enunciado": en_partes(VENTAS.replace("95", "59")), "opciones": []})
r = formato(mc(VENTAS), CLAVE)
ok(r.status_code == 502 and "los números" in r.json()["detail"], "si cambió un número, no se propone y se dice")
rico = {"stem": [{"t": "p", "c": [{"x": "Deriva "}, {"x": "bien", "m": ["i"]}, {"x": " x^2 - 4"}]}]}
nueva()
x = formato({"type": "shortanswer", "data": {"stem": "Deriva bien x^2 - 4", "rico": rico}}, {"answer": "2x"}).json()
ok(x["perdido"] == ["la cursiva"], "dice qué formato se pierde")
nueva()
x = formato({"type": "cloze", "data": {"text": "La derivada de x^2 es [A: 2x / x]"}}, {"huecos": [{"options": ["2x", "x"], "correct": 0}]}).json()
ok(x["pregunta"]["data"]["text"] == "La derivada de \\(x^2\\) es [A: 2x / x]", "en «Completar» no toca los espacios")
nueva()
ok(formato(mc("a" * 7000), CLAVE).status_code == 422 and not ia.pedidos, "demasiado larga: se dice sin gastar una llamada")

CLZ = {"type": "cloze", "data": {"text": "En enero 80, en febrero 95 y en marzo 70. El mayor es [A: febrero / enero]"}}
nueva(formato=lambda d, t: {"enunciado": en_partes("| Mes | Piezas |\n| --- | --- |\n| enero | 80 |\n| febrero | 95 |\n| marzo | 70 |\n\nEl mayor es [A: febrero / enero]"), "opciones": []})
x = formato(CLZ, {"huecos": [{"options": ["febrero", "enero"], "correct": 0}]})
ok(x.status_code == 200 and not x.json()["cambio"] and x.json()["pregunta"]["data"]["text"] == CLZ["data"]["text"], "«Completar» no recibe una tabla: su campo no la admite")
ok("NO admite tablas" in str(ia.pedidos[-1]), "y se le dice a la IA")
nueva()
x = otra(CLZ, {"huecos": [{"options": ["febrero", "enero"], "correct": 0}]}, pedido={"recurso": "tabla"}).json()["pregunta"]["data"]
ok(not any(b["t"] == "tabla" for b in (x.get("rico") or {}).get("text") or []), "«Dame otra» de «Completar» no lleva tabla aunque se pida")

PARTES = [{"tipo": "texto", "texto": "Una tienda vendió estas piezas:", "filas": [], "lineas": []},
          {"tipo": "tabla", "texto": "", "filas": [["Mes", "Piezas"], ["enero", "120"], ["febrero", "95"], ["marzo", "140"]], "lineas": []},
          {"tipo": "texto", "texto": "¿Qué mes vendió más?", "filas": [], "lineas": []}]
SUELTO = "Una tienda vendió estas piezas: 120 en enero, 95 en febrero y 140 en marzo. ¿Qué mes vendió más?"
EN_ORDEN = "Una tienda vendió estas piezas: enero 120, febrero 95 y marzo 140. ¿Qué mes vendió más?"
nueva(formato=lambda d, t: {"enunciado": PARTES, "opciones": []})
x = formato({"type": "shortanswer", "data": {"stem": EN_ORDEN}}, {"answer": "marzo"}).json()
ok(x["cambio"] and [b["t"] for b in x["pregunta"]["data"]["rico"]["stem"]] == ["p", "tabla", "p"], "la tabla llega en su propia parte y el código la arma")
ok(formato({"type": "shortanswer", "data": {"stem": SUELTO}}, {"answer": "marzo"}).status_code == 200, "también si la frase dice «120 en enero» y la tabla pone primero el mes")
ok(formato({"type": "shortanswer", "data": {"stem": SUELTO.replace("120", "X").replace("95", "120").replace("X", "95")}}, {"answer": "marzo"}).status_code == 502, "pero un valor en la fila de otro mes no pasa")
con_tabla = x["pregunta"]["data"]
suya = next(b for b in con_tabla["rico"]["stem"] if b["t"] == "tabla")
suya.update({"ancho": "ventana", "bordes": "sin"})
y = formato({"type": "shortanswer", "data": con_tabla}, {"answer": "marzo"})
ok(y.status_code == 200 and suya in (y.json()["pregunta"]["data"].get("rico") or {}).get("stem", []), "una tabla que ya estaba se queda como estaba, con sus ajustes")
nueva(formato=lambda d, t: {"enunciado": [{"tipo": "texto", "texto": "¿Qué imprime?"}, {"tipo": "codigo", "lineas": ["x = 3", "for i in range(2):", "    x = x + i", "print(x)"]}], "opciones": []})
x = formato({"type": "shortanswer", "data": {"stem": "¿Qué imprime? x = 3 for i in range(2): x = x + i print(x)"}}, {"answer": "4"}).json()
ok(x["pregunta"]["data"]["rico"]["stem"][-1]["x"].count("\n") == 3, "un programa en un renglón pasa a sus líneas")
for malas in ([7, {}, {"tipo": "tabla", "filas": [1, []]}, {"tipo": "codigo", "lineas": {}}], {"a": 1}, None, [], [{"tipo": "lista", "lineas": [None, ""]}]):
    nueva(formato=lambda d, t, malas=malas: {"enunciado": malas, "opciones": None})
    ok(formato({"type": "shortanswer", "data": {"stem": EN_ORDEN}}, {"answer": "marzo"}).status_code in (200, 502), f"partes mal formadas: {str(malas)[:40]}")

# Respuestas reales de Gemini (23-dic-2026).
TURNOS = "Un hospital atendió 45 pacientes en el turno de la mañana, 60 en el de la tarde y 38 en el de la noche. ¿Qué turno necesita más personal?"
FILAS = [["Turno", "Pacientes"], ["Mañana", "45"], ["Tarde", "60"], ["Noche", "38"]]


def turnos(intro="Un hospital atendió los siguientes pacientes:", filas=FILAS, fin="¿Qué turno necesita más personal?", stem=TURNOS):
    nueva(formato=lambda d, t: {"enunciado": en_partes(intro) + [{"tipo": "tabla", "texto": "", "filas": filas, "lineas": []}] + (en_partes(fin) if fin else []), "opciones": []})
    return formato({"type": "essay", "data": {"stem": stem}})


x = turnos()
ok(x.status_code == 200 and x.json()["cambio"] and x.json()["perdido"] == [], f"presentar la tabla con «los siguientes» se acepta {x.json()}")
ok(turnos(fin="").status_code == 502, "si la IA se come la pregunta final, no se propone")
ok(turnos(fin="", stem=TURNOS.replace("¿Qué turno necesita más personal?", "Explica qué turno necesita más personal.")).status_code == 502, "tampoco si la pregunta no llevaba «?»")
ok(turnos(intro="Un hospital no atendió los siguientes pacientes:").status_code == 502, "ni si agrega una negación")
ok(turnos(filas=[FILAS[0], ["Mañana", "60"], ["Tarde", "45"], ["Noche", "38"]]).status_code == 502, "ni si cruza dos valores")
for raro in (True, 7, "0", {"a": 1}, [None, "x", 99]):
    nueva()
    cuerpo = {"pregunta": {"num": 1, "type": "multichoice", "data": {"stem": "Vendió 120 en enero y 95 en febrero. ¿Cuántas en total?", "options": {"A": "215", "B": "120"}}}, "respuesta": {"correct_idx": raro, "answer": "215"}}
    ok(all(c.post(f"/api/{ruta}", json=cuerpo, headers=H).status_code in (200, 422, 502) for ruta in ("otra_pregunta", "agregar_formato")), f"una clave con forma rara no da error interno ({raro!r})")
celdas = lambda *x: [[{"x": t}] for t in x]  # noqa: E731
ok(not E._tabla_fiel({"t": "tabla", "enc": True, "filas": [celdas("Mes", "Piezas"), celdas("enero", "120"), celdas("febrero")]}, E._piezas("120 en enero, 95 en febrero")), "ni si a una fila le falta una celda")
ok([E._recurso_actual({"stem": s}) for s in ("Un móvil\n\\(v = d/t\\)\n¿Velocidad?", "La fórmula \\(v = d/t\\) sirve", None)] == ["formula", "ninguno", "ninguno"], "«Dame otra» conserva la fórmula que va en su renglón")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
