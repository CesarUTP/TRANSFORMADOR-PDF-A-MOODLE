"""
test_ida_y_vuelta_xml.py — Editor → Moodle XML → volver a abrir, con preguntas al azar (3.29).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_ida_y_vuelta_xml.py [semilla] [cuántas]

Cada pregunta (los ocho tipos, con y sin formato, con textos difíciles: LaTeX, comillas, etiquetas, «~», «]]>»,
corchetes, sintaxis de «Completar»…) se exporta, se vuelve a abrir y debe tener el mismo texto, el mismo formato, la
misma respuesta y los mismos puntos; y la segunda exportación debe ser idéntica a la primera. Sin red.
"""

import collections
import copy
import logging
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import texto_rico as tr  # noqa: E402
from importar_xml import importar_xml  # noqa: E402
from xml_builder import build_xml  # noqa: E402

R = random.Random(2026)          # tests/test_papel_al_azar.py usa este mismo generador
FRASES = ["Panamá", "el año", "H₂O", "x² + 1", "a < b", "b > a && c", "«cita»", '"doble"', "'simple'", "O'Higgins", "&amp;", "&nbsp;",
          "100 %", "50%", "$5", "C#", "C:\\ruta", "\\(x^2\\)", "\\(\\frac{a}{b}\\)", "[0, 3]", "b[i]", "lista[A]", "{x}", "~", "=", "#hash",
          "a ~ b", "1. uno", "• punto", "| a | b |", "`cod`", "**neg**", "_sub_", "—", "…", "ñandú", "¿qué?", "α β", "ﬁn", "🙂", "<b>",
          "</p>", "<br>", "//", "1,5", "-3", "]]>", "@@PLUGINFILE@@", "NULL", "None", "x*y", "*", "=SUM(1)", "dos  espacios",
          "{1:MC:=a~b}", "{1:SHORTANSWER:=x}"]


def frase(n=5, saltos=True):
    separador = R.choice([" ", " ", " ", "\n"]) if saltos else " "
    return separador.join(R.choice(FRASES) for _ in range(R.randint(1, n))).strip()


def tramos(n=4):
    salida = []
    for i in range(R.randint(1, n)):
        t = {"x": (" " if i else "") + R.choice(FRASES)}
        if R.random() < .5:
            t["m"] = [m for m in tr.MARCAS if R.random() < .25 and m != "sub"]
        salida.append(t)
    return salida


def documento():
    d = []
    for _ in range(R.randint(1, 3)):
        k = R.random()
        if k < .5:
            d.append({"t": "p", "c": tramos()})
        elif k < .68:
            d.append({"t": "codigo", "x": "\n".join((R.choice(["", "  "]) if i else "") + frase(3, False) for i in range(R.randint(1, 4)))})
        elif k < .84:
            d.append({"t": "lista", "num": R.random() < .5, "items": [tramos(2) for _ in range(R.randint(1, 3))]})
        else:
            c = R.randint(1, 4)
            b = {"t": "tabla", "enc": R.random() < .5, "filas": [[tramos(2) for _ in range(c)] for _ in range(R.randint(1, 3))]}
            b.update({k: v for k, v in (("ancho", R.choice(["ventana", "fijo"])), ("bordes", R.choice(["horizontales", "sin"])),
                                        ("alin", [R.choice(["", "centro", "derecha"]) for _ in range(c)])) if R.random() < .3})
            d.append(b)
    return tr.validar(d)


def campo(data, nombre, clave=None):
    una_linea = nombre == "col_a"                    # la columna A es de un renglón
    if R.random() < .6:
        d = tr.validar([{"t": "p", "c": tramos()}]) if una_linea else documento()
        texto = tr.normalizado(tr.plano(d))
        rico = data.setdefault("rico", {})
        if clave is None:
            rico[nombre] = d
        else:
            rico.setdefault(nombre, {})[clave] = d
        return texto
    return frase(saltos=not una_linea)


def distintas(cuantas, generar):
    lista = []
    while len(lista) < cuantas:
        x = generar()
        if x not in lista:
            lista.append(x)
    return lista


def en_orden(d, k):
    """Los elementos de un «Ordenar» en su orden, con su formato: al abrir un XML las letras pueden ser otras."""
    return [(d["items"][x], tr.rico_de(d.get("rico"), "items", d["items"][x], x)) for x in k["orden"]]


def pregunta():
    """(pregunta, clave, lo que debe volver como respuesta)."""
    t = R.choice(["multichoice", "truefalse", "matching", "essay", "shortanswer", "numerical", "cloze", "ordering"])
    d, k = {}, {"type": t}
    espera = None
    if t == "cloze":
        ops = distintas(3, lambda: R.choice([f for f in FRASES if not set(f) & set("/|[]") and "  " not in f]))
        c = R.randrange(3)
        if R.random() < .6:
            doc = tr.validar(documento() + [{"t": "p", "c": [{"x": "queda "}, {"x": f"[A: {' / '.join(ops)}]", "m": R.choice([[], ["b"]])}, {"x": " fin"}]}])
            d["rico"] = {"text": doc}
            d["text"] = tr.normalizado(tr.plano(doc))
        else:
            d["text"] = f"{frase()} [A: {' / '.join(ops)}] {frase(2)}"
        k.update(answer=f"A. {ops[c]}", huecos=[{"letra": "A", "options": ops, "correct_idx": [c]}])
        espera = (ops, [c])
    else:
        d["stem"] = campo(d, "stem")
        for nombre, prob in (("feedback", .3), ("contexto", .2)):
            if R.random() < prob:
                d[nombre] = campo(d, nombre)
    if t == "multichoice":
        d["options"] = {}
        for i in range(R.randint(2, 5)):
            while (o := campo(d, "options", chr(65 + i))) in d["options"].values():
                pass
            d["options"][chr(65 + i)] = o
        ops = list(d["options"].values())
        espera = sorted(R.sample(range(len(ops)), R.choice([1, 1, 2]) if len(ops) > 2 else 1))
        k.update(correct_idx=espera, answer=" | ".join(ops[i] for i in espera))
    elif t == "truefalse":
        espera = k["answer"] = R.choice(["Verdadero", "Falso"])
    elif t == "matching":
        m = R.randint(2, 4)
        d["col_a"] = {}
        for i in range(m):
            d["col_a"][str(i + 1)] = campo(d, "col_a", str(i + 1))
        d["col_b"] = {chr(97 + i): o for i, o in enumerate(distintas(m, lambda: " ".join(frase(3, False).split())))}
        orden = R.sample(range(m), m)
        k["pairs"] = {str(i + 1): chr(97 + orden[i]) for i in range(m)}
        k["answer"] = ", ".join(f"{a}-{b}" for a, b in k["pairs"].items())
        espera = {(d["col_a"][a], d["col_b"][b]) for a, b in k["pairs"].items()}
    elif t == "shortanswer":
        espera = k["answer"] = " ".join(frase(2, False).split())
    elif t == "numerical":
        espera = k["answer"] = str(R.choice([5, -3, 2.5, 0]))
    elif t == "ordering":
        d["items"], vistos = {}, set()
        for i in range(R.randint(2, 6)):
            while (n := " ".join((o := campo(d, "items", chr(97 + i))).split()).casefold()) in vistos:
                pass
            vistos.add(n)
            d["items"][chr(97 + i)] = o
        k["orden"] = R.sample(list(d["items"]), len(d["items"]))
        k["answer"] = "; ".join(k["orden"])
        espera = en_orden(d, k)
    elif t == "essay":
        k["answer"] = ""
    return {"num": 1, "type": t, "data": d, "points": float(R.randint(1, 5))}, k, espera


def respuesta(q, k):
    if q["type"] == "cloze":
        return k["huecos"][0]["options"], k["huecos"][0]["correct_idx"]
    if q["type"] == "multichoice":
        return k["correct_idx"]
    if q["type"] == "matching":
        return {(q["data"]["col_a"][a], q["data"]["col_b"][b]) for a, b in k["pairs"].items()}
    if q["type"] == "ordering":
        return en_orden(q["data"], k)
    return None if q["type"] == "essay" else k["answer"]


fallos, ejemplos = collections.Counter(), {}


def anota(motivo, ejemplo):
    fallos[motivo] += 1
    if motivo not in ejemplos or len(str(ejemplo)) < len(str(ejemplos[motivo])):
        ejemplos[motivo] = ejemplo


def main():
    semilla = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    cuantas = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
    R.seed(semilla)
    for _ in range(cuantas):
        q, k, espera = pregunta()
        t, d = q["type"], q["data"]
        xml = build_xml(copy.deepcopy([q]), {1: copy.deepcopy(k)}, category="c")[0]
        vuelta = importar_xml(xml.encode("utf-8"), "a.xml")
        if not vuelta["questions"]:
            anota(f"{t}: no se pudo volver a abrir", vuelta["skipped_questions"])
            continue
        q2, k2 = vuelta["questions"][0], vuelta["answer_key"][1]
        d2 = q2["data"]
        if (q2["type"], q2["points"]) != (t, q["points"]):
            anota(f"{t}: cambió el tipo o los puntos", (q2["type"], q2["points"]))
            continue
        for c in ("stem", "text", "feedback", "contexto"):
            if c in d:
                if tr.normalizado(d[c]) != tr.normalizado(d2.get(c)):
                    anota(f"{t}.{c}: cambió el texto", (d[c], d2.get(c)))
                elif tr.rico_de(d.get("rico"), c, d[c]) != tr.rico_de(d2.get("rico"), c, d2[c]):
                    anota(f"{t}.{c}: cambió el formato", (d["rico"][c], (d2.get("rico") or {}).get(c)))
        for c in ("options", "col_a"):
            for letra, texto in (d.get(c) or {}).items():
                if texto != (d2.get(c) or {}).get(letra):
                    anota(f"{t}.{c}: cambió el texto", (texto, d2.get(c)))
                elif tr.rico_de(d.get("rico"), c, texto, letra) != tr.rico_de(d2.get("rico"), c, texto, letra):
                    anota(f"{t}.{c}: cambió el formato", (d["rico"][c][letra], ((d2.get("rico") or {}).get(c) or {}).get(letra)))
        if respuesta(q2, k2) != espera:
            anota(f"{t}: cambió la RESPUESTA", (espera, respuesta(q2, k2)))
        if build_xml(vuelta["questions"], vuelta["answer_key"], category="c")[0] != xml:
            anota(f"{t}: la segunda exportación no es igual", d)

    for motivo, n in fallos.most_common():
        print(f"  FALLA {motivo} ({n} veces). Ejemplo: {str(ejemplos[motivo])[:400]}")
    print(f"  {'ok   ' if not fallos else 'FALLA'} {cuantas} preguntas al azar de ida y vuelta (semilla {semilla})")
    print("TODO OK" if not fallos else f"{len(fallos)} FALLA(S)")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
