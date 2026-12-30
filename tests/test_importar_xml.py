"""
test_importar_xml.py — Versión 2.0: importar un Moodle XML existente al editor.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_importar_xml.py

Sin red ni Gemini. La prueba principal es el VIAJE DE IDA Y VUELTA: cada uno de los 25
exámenes sintéticos (y el XML de conformidad con Moodle) se genera con xml_builder, se
importa con importar_xml y debe volver con las mismas preguntas, opciones, respuestas,
parejas y huecos. Además: un XML hecho como los que exporta Moodle, los tipos que no se
pueden editar (van a «no incluidas» con su motivo), imágenes, y la seguridad (XML
dañado, entidades externas, «billion laughs», el tamaño).
"""

import base64
import logging
import os
import re
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "synthetic"))

TMP = Path(tempfile.mkdtemp(prefix="conv importar "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
(TMP / "datos" / "data").mkdir(parents=True)
import database  # noqa: E402

database.get_db_path = lambda: TMP / "datos" / "data" / "exams_history.db"  # ANTES de importar main

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import xml_fidelity as xf  # noqa: E402  (apaga el logging)
import test_xml_baseline as base  # noqa: E402
import importar_xml as ix  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402
from modelo import Clave, Pregunta, huecos_de_cloze  # noqa: E402
from schema_adapter import adapt  # noqa: E402
from validator import partition_questions  # noqa: E402
from xml_builder import build_xml  # noqa: E402

logging.disable(logging.CRITICAL)
fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def lineas(t):
    return re.sub(r"\n{3,}", "\n\n", "\n".join(ln.rstrip() for ln in str(t or "").strip().split("\n")))


def canon(q, clave):
    """La pregunta como la entiende el docente: sin depender de letras, orden de claves ni formato interno."""
    d = q["data"]
    tipo = q["type"]
    if tipo == "multichoice":
        p = Pregunta.desde_dict(q)
        p.respuesta = Clave.desde_dict(clave)
        letras, fallos = p.resolver_correctas()
        opciones = [d["options"][k] for k in sorted(d["options"])]
        return (tipo, lineas(d["stem"]), opciones, sorted(d["options"][L] for L in letras))
    if tipo == "truefalse":
        return (tipo, lineas(d["stem"]), clave["answer"].strip().lower())
    if tipo == "matching":
        pares = {d["col_a"][n]: d["col_b"][L] for n, L in (clave.get("pairs") or {}).items()}
        return (tipo, lineas(d["stem"]), sorted(pares.items()))
    if tipo == "cloze":
        hs = huecos_de_cloze(d["text"], clave.get("answer", ""), Clave.desde_dict(clave).huecos)
        return (tipo, lineas(re.sub(r"\[[A-Za-z]:[^\]]*\]", "[·]", d["text"])),
                [(h.opciones, sorted(h.opciones[i] for i in h.resolver()[0])) for h in hs])
    if tipo == "numerical":
        # Moodle pide punto decimal: xml_builder escribe «9,75» como «9.75» (a propósito).
        return (tipo, lineas(d["stem"]), clave["answer"].strip().replace(",", "."))
    if tipo == "shortanswer":
        return (tipo, lineas(d["stem"]), clave["answer"].strip())
    return (tipo, lineas(d["stem"]))


def viaje(validas, key, categoria="Prueba"):
    xml, _ = build_xml(validas, key, category=categoria)
    return xml, ix.importar_xml(xml.encode("utf-8"), "x.xml")


# ══════════════════════════════════════════════════════════════════════════
print("1. Ida y vuelta: build_xml → importar_xml (los 25 exámenes sintéticos)")
# ══════════════════════════════════════════════════════════════════════════
total = 0
ruidosos = []
for nombre, qs in base.bancos().items():
    questions, key = adapt(xf.perfect_model(qs))
    validas, _ = partition_questions(questions, key)
    if not validas:
        continue
    xml, imp = viaje(validas, key)
    if imp.get("completeness_notice"):
        ruidosos.append((nombre, imp["completeness_notice"][:80]))
    a = [canon(q, key[q["num"]]) for q in validas]
    b = [canon(q, imp["answer_key"][q["num"]]) for q in imp["questions"]]
    iguales = a == b and not imp["skipped_questions"]
    if not iguales:
        malas = [(i + 1, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y][:1]
        ok(False, f"{nombre}: {len(a)}→{len(b)} preguntas, omitidas {len(imp['skipped_questions'])}, primera diferencia {malas}")
    else:
        ok(True, f"{nombre}: {len(a)} preguntas vuelven idénticas")
    total += len(a)
ok(total > 300, f"en total {total} preguntas hicieron el viaje")
ok(not ruidosos, f"el XML que exporta esta aplicación se reimporta SIN avisos de pérdidas {ruidosos[:1]}")

conf = (ROOT / "tests" / "conformidad_moodle" / "conformidad_moodle.xml").read_bytes()
imp = ix.importar_xml(conf, "conformidad.xml")
ok(len(imp["questions"]) == 10 and not imp["skipped_questions"], "el XML de conformidad con Moodle (10 preguntas, con los caracteres difíciles) se importa entero")
cl = next(q for q in imp["questions"] if q["type"] == "cloze")
ok(imp["answer_key"][cl["num"]]["huecos"][1]["options"] == ['dijo "hola"', "{llave}", "a~b", "c#d", "e}f", "g\\h", "R&D", "x < y"],
   "«Completar» con / \" { } ~ # \\ & < vuelve exacto")
ok(next(q for q in imp["questions"] if q["data"].get("images"))["data"]["images"][0]["mime"] == "image/png", "la imagen en base64 vuelve como PNG")
ok(imp["categoria"] == "PRUEBA-conformidad (borrar)", "la categoría se lee de «$course$/…»")
_g = [float(x) for x in re.findall(r"<defaultgrade>([\d.]+)</defaultgrade>", conf.decode())]
ok(abs(imp["puntos_total"] - sum(_g)) < 1e-6 and [q["points"] for q in imp["questions"]] == _g, f"los puntos (defaultgrade) se conservan ({imp['puntos_total']})")
ok(all(q["data"].get("origen_respuesta") == "documento" and q["data"].get("confianza") == "alta"
       for q in imp["questions"] if q["type"] != "essay"), "toda respuesta importada es «documento / alta» (ninguna IA la interpretó)")
ok(imp["importado"] is True and imp["escaneado"] is False and imp["was_reformatted"] is False, "marcas de la importación")

# ══════════════════════════════════════════════════════════════════════════
print("2. Un XML como los que exporta Moodle")
# ══════════════════════════════════════════════════════════════════════════
MOODLE = """<?xml version="1.0" encoding="UTF-8"?>
<quiz>
<question type="category"><category><text>$course$/top/Biología/Células</text></category></question>
<question type="multichoice">
  <name><text>Pregunta de célula</text></name>
  <questiontext format="html"><text><![CDATA[<p>¿Qué organelo produce energía?<br></p><p>Piensa&nbsp;bien.</p>]]></text></questiontext>
  <generalfeedback format="html"><text><![CDATA[<p>Es la <b>mitocondria</b>.</p>]]></text></generalfeedback>
  <defaultgrade>3.0000000</defaultgrade><penalty>0.3333333</penalty><hidden>0</hidden>
  <single>false</single><shuffleanswers>true</shuffleanswers><answernumbering>abc</answernumbering>
  <answer fraction="50" format="html"><text><![CDATA[<p>Mitocondria</p>]]></text><feedback format="html"><text></text></feedback></answer>
  <answer fraction="50" format="html"><text><![CDATA[<p>Cloroplasto</p>]]></text><feedback format="html"><text></text></feedback></answer>
  <answer fraction="-33.33333" format="html"><text><![CDATA[<p>Núcleo</p>]]></text><feedback format="html"><text></text></feedback></answer>
  <answer fraction="-33.33333" format="html"><text><![CDATA[<p>Ribosoma</p>]]></text><feedback format="html"><text></text></feedback></answer>
</question>
<question type="truefalse"><name><text>TF</text></name>
  <questiontext format="html"><text><![CDATA[<p>La célula es la unidad básica.</p>]]></text></questiontext>
  <defaultgrade>1.0</defaultgrade>
  <answer fraction="100" format="moodle_auto_format"><text>true</text></answer>
  <answer fraction="0" format="moodle_auto_format"><text>false</text></answer>
</question>
<question type="matching"><name><text>M</text></name>
  <questiontext format="html"><text><![CDATA[<p>Relaciona.</p>]]></text></questiontext><defaultgrade>2.0</defaultgrade>
  <subquestion format="html"><text><![CDATA[<p>ADN</p>]]></text><answer><text>Núcleo</text></answer></subquestion>
  <subquestion format="html"><text><![CDATA[<p>ATP</p>]]></text><answer><text>Mitocondria</text></answer></subquestion>
  <subquestion format="html"><text></text><answer><text>Pared celular</text></answer></subquestion>
</question>
<question type="shortanswer"><name><text>SA</text></name>
  <questiontext format="html"><text><![CDATA[<p>Organelo de la fotosíntesis</p>]]></text></questiontext>
  <answer fraction="100" format="plain_text"><text>cloroplasto</text></answer>
  <answer fraction="100" format="plain_text"><text>Cloroplasto</text></answer>
  <answer fraction="0" format="plain_text"><text>*</text></answer>
</question>
<question type="numerical"><name><text>N</text></name>
  <questiontext format="html"><text><![CDATA[<p>Pares de cromosomas humanos</p>]]></text></questiontext>
  <answer fraction="100" format="plain_text"><text>23</text><tolerance>0</tolerance></answer>
</question>
<question type="essay"><name><text>E</text></name>
  <questiontext format="html"><text><![CDATA[<p>Describe la mitosis.</p>]]></text></questiontext><responseformat>editor</responseformat>
</question>
<question type="cloze"><name><text>C</text></name>
  <questiontext format="html"><text><![CDATA[<p>La {1:MULTICHOICE:=mitocondria#bien~ribosoma#no~%100%núcleo} produce {2:MULTIRESPONSE:=ATP~=energía~agua} y el {1:SHORTANSWER:=ADN}.</p>]]></text></questiontext>
</question>
<question type="cloze"><name><text>C2</text></name>
  <questiontext format="html"><text><![CDATA[<p>La {1:MC:=mitocondria~ribosoma} es del {1:MCV:=núcleo~=citoplasma}.</p>]]></text></questiontext>
</question>
<question type="calculated"><name><text>Calc</text></name>
  <questiontext format="html"><text><![CDATA[<p>{a} + {b}</p>]]></text></questiontext>
</question>
<question type="description"><name><text>D</text></name>
  <questiontext format="html"><text><![CDATA[<p>Lee el texto.</p>]]></text></questiontext>
</question>
<question type="multichoice"><name><text>SinClave</text></name>
  <questiontext format="html"><text><![CDATA[<p>¿Sin respuesta marcada?</p>]]></text></questiontext>
  <answer fraction="0" format="html"><text>Uno</text></answer><answer fraction="0" format="html"><text>Dos</text></answer>
</question>
</quiz>"""
m = ix.importar_xml(MOODLE.encode("utf-8"), "banco.xml")
por_tipo = [(q["num"], q["type"]) for q in m["questions"]]
ok(por_tipo == [(1, "multichoice"), (2, "truefalse"), (3, "matching"), (4, "shortanswer"), (5, "numerical"), (6, "essay"), (7, "cloze"), (8, "cloze")],
   f"se importan los 7 tipos que se editan, en orden ({por_tipo})")
ok(m["categoria"] == "Células", f"la subcategoría ({m['categoria']})")
q1 = m["questions"][0]
ok(q1["data"]["stem"] == "¿Qué organelo produce energía?\n\nPiensa bien." and q1["points"] == 3.0, f"HTML → texto: párrafos, <br>, &nbsp; ({q1['data']['stem']!r})")
ok(q1["data"]["options"] == {"A": "Mitocondria", "B": "Cloroplasto", "C": "Núcleo", "D": "Ribosoma"}, "las opciones pierden su <p>")
ok(m["answer_key"][1]["answer"] == "Mitocondria | Cloroplasto", "varias correctas por fracción positiva (50 + 50)")
ok(q1["data"]["feedback"] == "Es la mitocondria.", "la retroalimentación general")
ok(m["answer_key"][2]["answer"] == "Verdadero", "verdadero/falso")
c = m["answer_key"][3]
ok(c["pairs"] == {"1": "a", "2": "b"} and m["questions"][2]["data"]["col_b"] == {"a": "Núcleo", "b": "Mitocondria", "c": "Pared celular"},
   "emparejamiento: el elemento sin pregunta (distractor) queda en la columna B sin pareja")
ok(m["answer_key"][4]["answer"] == "cloroplasto", "respuesta corta: la primera correcta")
ok(m["answer_key"][5]["answer"] == "23", "numérica")
ok(m["questions"][6]["data"]["text"].startswith("La [A: "), "completar: el hueco vuelve como [A: opciones]")
ok(len(m["skipped_questions"]) >= 3, f"no incluidas: {[ (s['type'], s['reasons'][0][:50]) for s in m['skipped_questions']]}")
tipos_omitidos = {s["type"] for s in m["skipped_questions"]}
ok({"calculated", "description"} <= tipos_omitidos, "las calculadas y las descripciones van a «no incluidas» con su motivo")
escrito = next(q for q in m["questions"] if "ADN" in str(q["data"].get("text")))
hueco_escrito = m["answer_key"][escrito["num"]]["huecos"][-1]
ok(hueco_escrito["options"] == ["ADN"] and hueco_escrito["correct_idx"] == [0],
   "un «Completar» con un hueco de texto (SHORTANSWER) entra como espacio de escribir")
m3 = ix.importar_xml(MOODLE.replace("{1:SHORTANSWER:=ADN}", "{1:SHORTANSWER:=ADN~=ácido desoxirribonucleico}").encode("utf-8"), "banco3.xml")
ok(any("varias respuestas escritas" in r for s in m3["skipped_questions"] for r in s["reasons"]), "con dos respuestas distintas no se pierde una en silencio: no se incluye y se explica")
sin_clave = [s for s in m["skipped_questions"] if "Sin" in s["preview"] or "marcada" in s["preview"]]
ok(sin_clave and sin_clave[0].get("recoverable_data"), "una opción múltiple sin respuesta marcada: omitida pero RESCATABLE en el editor")
ok(all(isinstance(s["despues_de"], int) for s in m["skipped_questions"]), "cada no incluida dice después de qué pregunta iba")
ok(sorted((s["type"], s["despues_de"]) for s in m["skipped_questions"]) == sorted([("calculated", 8), ("description", 8), ("multichoice", 8)]),
   f"…contando solo las INCLUIDAS ({sorted((s['type'], s['despues_de']) for s in m['skipped_questions'])})")

# El segundo cloze (MC/MCV) sí es editable
m2 = ix.importar_xml(MOODLE.replace('{1:SHORTANSWER:=ADN}', 'x').encode("utf-8"), "banco2.xml")
cl1 = next(q for q in m2["questions"] if q["type"] == "cloze")
h1 = m2["answer_key"][cl1["num"]]["huecos"]
ok(h1[0]["options"] == ["mitocondria", "ribosoma", "núcleo"] and h1[0]["correct_idx"] == [0, 2] and h1[1]["options"] == ["ATP", "energía", "agua"] and h1[1]["correct_idx"] == [0, 1],
   f"completar de Moodle: «=», «%100%», «#comentario» y MULTIRESPONSE ({h1})")
ok("#" not in str(h1) and "bien" not in str(h1), "la retroalimentación del hueco (#…) no se mezcla con las opciones")

# ══════════════════════════════════════════════════════════════════════════
print("2b. Lo que el editor no conserva (crédito parcial, alternativas, tolerancia, retroalimentación)")
# ══════════════════════════════════════════════════════════════════════════
def _pregunta(tipo, cuerpo, extra=""):
    return (f'<question type="{tipo}"><name><text>x</text></name><questiontext format="html"><text><![CDATA[<p>Enunciado</p>]]>'
            f"</text></questiontext>{extra}{cuerpo}</question>")

def _resp(fraccion, texto, extra=""):
    return f'<answer fraction="{fraccion}" format="html"><text>{texto}</text>{extra}</answer>'

def _importar(*preguntas):
    return ix.importar_xml(("<quiz>" + "".join(preguntas) + "</quiz>").encode("utf-8"), "p.xml")

def _avisos(r):
    return r["completeness_notice"] or ""

# Respuesta única: solo cuenta la de 100 %
r = _importar(_pregunta("multichoice", _resp(100, "Roma") + _resp(50, "Milán") + _resp(0, "Lima"), "<single>true</single>"))
ok(r["answer_key"][1]["answer"] == "Roma", "respuesta única: la correcta es la de 100 %")
ok("crédito parcial a 1 opción" in _avisos(r) and "Milán" in _avisos(r) and "100 %" in _avisos(r), f"…y se avisa de la que valía 50 % ({_avisos(r)[:110]})")
RELLENO = _pregunta("essay", "")     # con solo preguntas sin respuesta el importador responde 422
r = _importar(RELLENO, _pregunta("multichoice", _resp(50, "Roma") + _resp(50, "Milán") + _resp(0, "Lima"), "<single>true</single>"))
ok(len(r["questions"]) == 1 and len(r["skipped_questions"]) == 1,
   "respuesta única donde ninguna vale 100 %: no se inventa la correcta (queda en «no incluidas», rescatable)")
ok("Ninguna vale 100 %" in _avisos(r), "…y se dice")
# Varias respuestas: toda fracción positiva es correcta; solo se avisa si los porcentajes son desiguales
r = _importar(_pregunta("multichoice", _resp(50, "Roma") + _resp(50, "Milán") + _resp(-50, "Lima") + _resp(-50, "Quito"), "<single>false</single>"))
ok(r["answer_key"][1]["answer"] == "Roma | Milán" and not _avisos(r), "varias respuestas 50 + 50 (y negativas): sin avisos")
r = _importar(_pregunta("multichoice", _resp(70, "Roma") + _resp(30, "Milán") + _resp(0, "Lima"), "<single>false</single>"))
ok(r["answer_key"][1]["answer"] == "Roma | Milán" and "70 %, 30 %" in _avisos(r) and "partes iguales" in _avisos(r), f"varias respuestas 70 + 30: se avisa ({_avisos(r)[:100]})")
r = _importar(_pregunta("multichoice", _resp(10, "A") * 1 + _resp(5, "B") + _resp(0, "C"), "<single>false</single>"))
ok(not _avisos(r), "el reparto 10 % / 5 % (el de esta aplicación con muchas opciones) no se avisa")
# Respuesta corta: alternativas
r = _importar(_pregunta("shortanswer", _resp(100, "mar") + _resp(50, "océano") + _resp(0, "*")))
ok(r["answer_key"][1]["answer"] == "mar" and "acepta 1 respuesta más" in _avisos(r) and "océano" in _avisos(r), "respuesta corta: la alternativa al 50 % se avisa")
r = _importar(_pregunta("shortanswer", _resp(100, "Panamá") + _resp(100, "Panama") + _resp(100, "PANAMÁ") + _resp(0, "*")))
ok(not _avisos(r), "la variante sin tildes (y la de mayúsculas) no se avisa: la hace esta aplicación")
# Numérica: tolerancia
r = _importar(_pregunta("numerical", _resp(100, "9.8", "<tolerance>0.5</tolerance>")))
ok(r["answer_key"][1]["answer"] == "9.8" and "±0.5" in _avisos(r), "numérica con tolerancia: se avisa")
r = _importar(_pregunta("numerical", _resp(100, "9.8", "<tolerance>0</tolerance>")))
ok(not _avisos(r), "numérica con tolerancia 0: sin aviso")
# Retroalimentación por opción
_muchas = lambda n: _pregunta("multichoice", "".join(_resp(100 if i == 0 else 0, f"o{i}") for i in range(n)), "<single>true</single>")
r = _importar(_muchas(26))
ok(len(r["questions"][0]["data"]["options"]) == 26 and not r["skipped_questions"], "26 opciones: entran todas")
try:
    r = _importar(_muchas(27)); motivo = " ".join(x for s in r["skipped_questions"] for x in s["reasons"]); entraron = len(r["questions"])
except Exception as e:  # noqa: BLE001 — con una sola pregunta, el importador responde con el error
    motivo, entraron = str(getattr(e, "detail", e)), 0
ok(entraron == 0 and "27 opciones" in motivo and "máximo es 26" in motivo, f"27 opciones: no se recortan en silencio, se explica ({motivo[:90]})")
_con = lambda nota, q: q.replace("</questiontext>", f"</questiontext><defaultgrade>{nota}</defaultgrade>", 1)
_mc = _pregunta("multichoice", _resp(100, "a") + _resp(0, "b"), "<single>true</single>")
_cl = _pregunta("cloze", "", "").replace("<p>Enunciado</p>", "<p>Es {3:MULTICHOICE:=x~y} y {2:MULTICHOICE:=z~w}</p>")
r = _importar(_con(8, _mc), _con(0, _mc), _mc, _con(9, _cl))
ok([q.get("points") for q in r["questions"]] == [8, 0, 1, 5] and r["puntos_total"] == 14,
   f"puntos de un XML: se respetan los de 0, sin <defaultgrade> vale 1 (como en Moodle) y «Completar» suma sus pesos ({[q.get('points') for q in r['questions']]})")
fb = lambda t: f'<feedback format="html"><text><![CDATA[<p>{t}</p>]]></text></feedback>'
r = _importar(_pregunta("multichoice", _resp(100, "Roma", fb("¡Correcto!")) + _resp(0, "Lima", fb("Incorrecto.")), "<single>true</single>"))
ok(not _avisos(r), "«¡Correcto!» e «Incorrecto.» (los de esta aplicación): sin aviso")
r = _importar(_pregunta("multichoice", _resp(100, "Roma", fb("Es la capital desde 1871")) + _resp(0, "Lima", fb("Lima es de Perú")), "<single>true</single>"))
ok("retroalimentación propia de 2 opciones" in _avisos(r) and "capital desde 1871" in _avisos(r), "retroalimentación propia de cada opción: se avisa")
r = _importar(_pregunta("cloze", "", "").replace("<p>Enunciado</p>", "<p>Es {1:MULTICHOICE:=Roma#sí~Lima#no}</p>"))
ok("retroalimentación propia en sus espacios" in _avisos(r), "«Completar» con retroalimentación en un hueco (#…): se avisa")
r = _importar(_pregunta("cloze", "", "").replace("<p>Enunciado</p>", "<p>Es {1:MULTICHOICE:=Roma~Lima}</p>"))
ok(not _avisos(r), "«Completar» sin retroalimentación: sin aviso")
# Verdadero/falso: solo 100 %
r = _importar(RELLENO, _pregunta("truefalse", _resp(50, "true") + _resp(0, "false")))
ok(len(r["skipped_questions"]) == 1 or r["answer_key"][2]["answer"] in ("", "SIN_RESPUESTA"), "verdadero/falso al 50 %: no se toma como respuesta")

# Respuestas cortas con caracteres difíciles: ida y vuelta exacta (se escriben como texto plano)
for _resp_txt in ("O'Higgins", "AT&T", "R&D", "x < y", "a<b>c", 'dijo "hola"', "a]]>b", "H₂O"):
    _qs = [{"num": 1, "type": "shortanswer", "data": {"stem": "¿Cuál?"}}]
    _ak = {1: {"type": "shortanswer", "answer": _resp_txt}}
    _xml, _ = build_xml(_qs, _ak)
    _r = ix.importar_xml(_xml.encode("utf-8"), "sa.xml")
    ok(_r["answer_key"][1]["answer"] == _resp_txt, f"respuesta corta «{_resp_txt}»: vuelve igual ({_r['answer_key'][1]['answer']!r})")

# ══════════════════════════════════════════════════════════════════════════
print("3. Imágenes")
# ══════════════════════════════════════════════════════════════════════════
def png(n=8):
    def trozo(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    filas = b"".join(b"\x00" + b"\x20\x80\xd0" * n for _ in range(n))
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(filas)) + trozo(b"IEND", b""))


def con_imagen(nombre, datos, extra=""):
    return f"""<quiz><question type="essay"><name><text>I</text></name><questiontext format="html">
<text><![CDATA[<p>Mira<img src="@@PLUGINFILE@@/{nombre}" alt="x"></p>]]></text>
<file name="{nombre}" path="/" encoding="base64">{base64.b64encode(datos).decode()}</file>{extra}</questiontext></question></quiz>""".encode("utf-8")


r = ix.importar_xml(con_imagen("figura 1.png", png()))
ok(r["questions"][0]["data"]["images"][0]["name"] == "pregunta1-1.png" and r["questions"][0]["data"]["stem"] == "Mira", "PNG: se importa con un nombre válido y el <img> sale del texto")
r = ix.importar_xml(con_imagen("a.gif", b"GIF89a" + b"\x00" * 30))
ok("images" not in r["questions"][0]["data"] and "no es PNG ni JPEG" in (r["completeness_notice"] or ""), "GIF: no se importa y se avisa")
r = ix.importar_xml(con_imagen("grande.png", png() + b"\x00" * (2 * 1024 * 1024 + 10)))
ok("images" not in r["questions"][0]["data"] and "2 MB" in (r["completeness_notice"] or ""), "imagen de más de 2 MB: se avisa")
r = ix.importar_xml(con_imagen("rota.png", b"\x89PNG\r\n\x1a\nbasura"))
ok("images" not in r["questions"][0]["data"] and "no se pudo leer" in (r["completeness_notice"] or ""), "PNG dañado: se avisa")

# ══════════════════════════════════════════════════════════════════════════
print("4. Seguridad y errores")
# ══════════════════════════════════════════════════════════════════════════
def rechaza(raw, contiene):
    try:
        ix.importar_xml(raw)
        return False
    except HTTPException as e:
        d = e.detail if isinstance(e.detail, str) else (e.detail.get("message", "") + " ".join(e.detail.get("errors", [])))
        return e.status_code == 422 and contiene in d


ok(rechaza(b"esto no es xml", "dañado o incompleto"), "texto que no es XML: 422 claro")
ok(rechaza(b"<quiz><question type='essay'>", "dañado o incompleto"), "XML cortado: 422 claro")
ok(not rechaza(b"<quiz><question type='essay'>", "line 1") and not rechaza(b"<quiz><question type='essay'>", "Premature"),
   "y sin el texto en inglés del lector de XML")
ok(rechaza(b"<html><body>hola</body></html>", "no es un archivo de preguntas de Moodle"), "un XML que no es un quiz: 422")
ok(rechaza(b"<quiz></quiz>", "ninguna pregunta"), "un quiz vacío: 422")
ok(rechaza(b"<quiz><question type='calculated'><questiontext><text>x</text></questiontext></question></quiz>", "calculada"), "solo tipos que no se editan: 422 con el motivo")
secreto = TMP / "secreto.txt"
secreto.write_text("CONTENIDO-SECRETO-123", encoding="utf-8")
xxe = f"""<?xml version="1.0"?><!DOCTYPE q [<!ENTITY leer SYSTEM "file://{secreto}">]>
<quiz><question type="essay"><name><text>x</text></name><questiontext><text>A &leer; B</text></questiontext></question></quiz>""".encode()
try:
    r = ix.importar_xml(xxe)
    ok("CONTENIDO-SECRETO" not in str(r), "una entidad externa (XXE) NO lee archivos del equipo")
except HTTPException:
    ok(True, "una entidad externa (XXE) se rechaza")
bomba = ("""<?xml version="1.0"?><!DOCTYPE b [<!ENTITY a "AAAAAAAAAA"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">
<!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;"><!ENTITY e "&d;&d;&d;&d;&d;&d;&d;&d;&d;&d;"><!ENTITY f "&e;&e;&e;&e;&e;&e;&e;&e;&e;&e;">]>
<quiz><question type="essay"><name><text>x</text></name><questiontext><text>&f;&f;&f;&f;&f;&f;&f;&f;&f;&f;</text></questiontext></question></quiz>""").encode()
t0 = time.time()
try:
    r = ix.importar_xml(bomba)
    largo = len(r["questions"][0]["data"]["stem"])
except HTTPException:
    largo = 0
ok(time.time() - t0 < 2 and largo < 1000, f"«billion laughs»: no se expande ({largo} caracteres, {time.time() - t0:.2f} s)")
muchas = ("<quiz>" + "<question type='essay'><name><text>x</text></name><questiontext><text>p</text></questiontext></question>" * (ix.MAX_PREGUNTAS + 1) + "</quiz>").encode()
ok(rechaza(muchas, "máximo"), f"más de {ix.MAX_PREGUNTAS} preguntas: 422")

# ══════════════════════════════════════════════════════════════════════════
print("5. Ruta /api/importar_xml")
# ══════════════════════════════════════════════════════════════════════════
c = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}
r = c.post("/api/importar_xml", files={"file": ("conformidad.xml", conf, "text/xml")}, headers=H)
j = r.json()
ok(r.status_code == 200 and len(j["questions"]) == 10 and j["importado"] and j["filename"] == "conformidad.xml", f"200 con el resultado del editor ({r.status_code})")
r = c.post("/api/importar_xml", files={"file": ("mal.xml", b"nada", "text/xml")}, headers=H)
ok(r.status_code == 422 and "dañado" in r.json()["detail"], "XML dañado: 422 con mensaje")
ok(c.post("/api/importar_xml", files={"file": ("a.xml", conf, "text/xml")}).status_code == 401, "sin token: 401")
r = c.post("/api/importar_xml", files={"file": ("a.xml", conf, "text/xml")}, headers=H)
xml_de_vuelta = c.post("/api/generate_xml", json={
    "questions": r.json()["questions"], "answer_key": {str(k): v for k, v in r.json()["answer_key"].items()},
    "filename": "a.xml", "category": r.json()["categoria"], "total_points": 18,
}, headers=H)
ok(xml_de_vuelta.status_code == 200, f"lo importado vuelve a pasar por «Generar XML» ({xml_de_vuelta.status_code})")
ok("a_editado.xml" in xml_de_vuelta.headers.get("content-disposition", ""), "y el XML que sale no se llama igual que el original (a_editado.xml)")
# Un examen escrito desde cero no tiene extensión: un punto en su nombre no es una extensión.
nuevo_ = {"questions": [{"num": 1, "type": "essay", "points": 5, "data": {"stem": "Explique."}}], "answer_key": {"1": {"type": "essay", "answer": ""}},
          "filename": "Parcial 2.1", "category": "redes", "total_points": 5}
r = c.post("/api/generate_xml", json=nuevo_, headers=H)
ok(r.status_code == 200 and 'filename="Parcial 2.1.xml"' in r.headers.get("content-disposition", ""), f"«Parcial 2.1» se descarga como «Parcial 2.1.xml» ({r.headers.get('content-disposition', '')[:60]})")
fila = [x for x in c.get("/api/history", headers=H).json() if x["filename"] == "Parcial 2.1"]
ok(len(fila) == 1 and 'filename="Parcial 2.1.xml"' in c.get(f"/api/history/{fila[0]['id']}/download", headers=H).headers.get("content-disposition", ""), "y también desde el Historial")
r = c.post("/api/exportar_examen", json={**nuevo_, "datos": {"documento": "examen"}}, headers=H)
ok(r.status_code == 200 and 'filename="Parcial 2.1_evaluacion.pdf"' in r.headers.get("content-disposition", ""), "y el PDF conserva el nombre")


# ══════════════════════════════════════════════════════════════════════════
print("Lo que una revisión con evaluaciones al azar encontró: reimportar no cambia el contenido")
# ══════════════════════════════════════════════════════════════════════════
def mc_(num, stem, correctas="A", contexto=None):
    d = {"stem": stem, "options": {"A": "uno", "B": "dos"}}
    if contexto is not None:
        d["contexto"] = contexto
    return {"num": num, "type": "multichoice", "data": d, "points": 6.6666667}, {"type": "multichoice", "answer": correctas}


def ida(*pares):
    qs = [q for q, _ in pares]
    key = {q["num"]: k for q, k in pares}
    return viaje(qs, key)[1]


imp = ida(mc_(1, "Según el texto, ¿qué ocurre?", contexto="Según el texto"))
ok(imp["questions"][0]["data"]["stem"] == "Según el texto, ¿qué ocurre?",
   "un enunciado que empieza igual que el compartido no se recorta")
ok(imp["questions"][0]["data"].get("contexto") == "Según el texto", "y un enunciado compartido de una sola pregunta se conserva")
imp = ida(mc_(1, "red de datos", contexto="red"), mc_(2, "otra", contexto="red"))
ok([q["data"]["stem"] for q in imp["questions"]] == ["red de datos", "otra"], "tampoco en un grupo de dos")
imp = ida(mc_(1, "¿Cuáles?", correctas="A | B"))
ok(not imp["skipped_questions"] and imp["answer_key"][1]["answer"] == "uno | dos",
   "una selección múltiple con TODAS las opciones correctas vuelve con su respuesta")
ok(imp["questions"][0]["points"] == 6.6666667 , "los puntos vuelven con todos sus decimales")
corta = {"num": 1, "type": "shortanswer", "data": {"stem": "¿Qué operador multiplica?"}, "points": 1}
xml_, imp = viaje([corta], {1: {"type": "shortanswer", "answer": "a*b"}})
ok(imp["answer_key"][1]["answer"] == "a*b" and not imp["completeness_notice"], "un asterisco de verdad vuelve sin la barra")
ok(build_xml(imp["questions"], imp["answer_key"], category="Prueba")[0].count("a\\*b") == xml_.count("a\\*b") > 0,
   "y al generar otra vez no se duplica la barra")
con_comodin = ix.importar_xml(xml_.replace("a\\*b", "foto*").encode("utf-8"), "x.xml")
ok("comodín" in (con_comodin["completeness_notice"] or ""), "un comodín de Moodle se avisa (al exportar sería un carácter normal)")
for raro in ("inf", "nan", "1e999", "-3", "x"):
    r_ = ix.importar_xml(re.sub(r"<defaultgrade>[^<]*", f"<defaultgrade>{raro}", xml_).encode("utf-8"), "x.xml")
    ok("points" not in r_["questions"][0] and r_["puntos_total"] is None, f"puntos «{raro}»: se importa sin puntos (antes podía fallar)")

# ══════════════════════════════════════════════════════════════════════════
print("\nHTML escrito en Moodle: no se pierde ni se pega nada")
h = ix.html_a_texto
ok(h("<p>10<sup>6</sup>, H<sub>2</sub>O y x<sup><span>n+1</span></sup></p>") == "10⁶, H₂O y xⁿ⁺¹", "exponentes y subíndices")
ok(h("<table><tr><td>10</td> <td>20</td></tr>\n<tr><th>a</th>\n<th>b</th></tr></table>").split() == "10 | 20 a | b".split(),
   "las celdas de una tabla no se pegan")
ok(h("<p>Una línea que el editor\npartió en dos.</p>\n<p>Otro párrafo<br>\n    con salto</p>")
   == "Una línea que el editor partió en dos.\n\nOtro párrafo\ncon salto", "un salto del código HTML es un espacio")
ok(h("<p>x<br>&nbsp;&nbsp;sangría</p>") == "x\n  sangría" and h("<pre>a\n  b</pre>") == "a\n  b",
   "la sangría con &nbsp; y el texto preformateado se conservan")
ok(h("uno\ndos", "moodle_auto_format") == "uno\ndos", "en formato automático de Moodle los saltos se ven: se conservan")
ok(h("<p>\\(a \t b\n c\\)</p>") == "\\(a b c\\)" and h("\\(a\tb\\)", "plain_text") == "\\(a b\\)",
   "un tabulador dentro de una fórmula no se vuelve «\\t»")
m_ = ix.importar_xml(("<quiz><question type=\"essay\"><name><text>E</text></name><questiontext format=\"html\"><text>"
                      "<![CDATA[<p>Observa \\(x\ty\\) <img src=\"https://ejemplo.test/a.png\"></p>]]></text></questiontext>"
                      "</question></quiz>").encode("utf-8"), "x.xml")
ok(m_["questions"][0]["data"]["stem"] == "Observa \\(x y\\)", "la fórmula llega igual hasta el editor")
ok("enlazada desde internet" in (m_["completeness_notice"] or ""), "una imagen enlazada se avisa (antes desaparecía en silencio)")

# ══════════════════════════════════════════════════════════════════════════
print("\nVarias líneas y formato en opciones y columna A (3.29)")
def _mc(*opciones):
    resp = "".join(f'<answer fraction="{100 if i == 0 else 0}" format="html"><text><![CDATA[{o}]]></text></answer>' for i, o in enumerate(opciones))
    return ix.importar_xml(('<quiz><question type="multichoice"><name><text>P</text></name><questiontext format="html"><text>¿Cuál?</text></questiontext>'
                            f'<single>true</single>{resp}</question></quiz>').encode("utf-8"), "x.xml")["questions"][0]["data"]
d_ = _mc("<pre><code>for x in y:\n    print(x)</code></pre>", "uno<br>dos", "<strong>hola</strong>", "<em>hola</em>", "tres")
ok(d_["options"]["A"] == "for x in y:\n    print(x)" and d_["rico"]["options"]["A"] == [{"t": "codigo", "x": "for x in y:\n    print(x)"}],
   "una opción con un programa conserva los saltos, la sangría y el formato (antes, un solo renglón sin formato)")
ok(d_["options"]["B"] == "uno\ndos", "una opción de dos renglones sin formato conserva el salto")
ok(d_["rico"]["options"]["C"][0]["c"][0]["m"] == ["b"] and d_["rico"]["options"]["D"][0]["c"][0]["m"] == ["i"] and "E" not in d_["rico"]["options"],
   "dos opciones con el mismo texto conservan cada una su formato")
sub_ = lambda a, b: f'<subquestion format="html"><text><![CDATA[{a}]]></text><answer><text>{b}</text></answer></subquestion>'  # noqa: E731
q_ = ix.importar_xml(('<quiz><question type="matching"><name><text>P</text></name><questiontext format="html"><text>Une</text></questiontext>'
                      + sub_("<p>uno <strong>dos</strong></p><pre><code>a = 1\n  b = 2</code></pre>", "x") + sub_("tres<br>cuatro", "y")
                      + "</question></quiz>").encode("utf-8"), "x.xml")["questions"][0]["data"]
ok(q_["col_a"] == {"1": "uno dos a = 1 b = 2", "2": "tres cuatro"}
   and [t.get("m") for t in q_["rico"]["col_a"]["1"][0]["c"]] == [None, ["b"], None, ["code"], None, ["code"]],
   "la columna A es de un renglón: se unen sus líneas y se conserva la letra (antes perdía el formato)")
x_ = build_xml([{"num": 1, "type": "matching", "data": {"stem": "Une", "col_a": {"1": "a\nb", "2": "c"}, "col_b": {"a": "x", "b": "y"}}}],
               {1: {"type": "matching", "answer": "1-a, 2-b", "pairs": {"1": "a", "2": "b"}}}, category="P")[0]
ok("a<br>b" in x_, "una columna A de dos renglones sin formato se ve en dos renglones en Moodle")
h2 = ix._texto_y_formato("<p><strong>a </strong>b&nbsp; c <em>d </em></p>", "html")
ok(h2[0] == "a b  c d" and h2[1][0]["c"][-1] == {"x": "d ", "m": ["i"]}, "un espacio duro y el espacio final en cursiva se conservan")
c_ = build_xml([{"num": 1, "type": "cloze", "data": {"text": "Es [A: {1:MC:=a~b} / x]."}}],
               {1: {"type": "cloze", "answer": "A. x", "huecos": [{"letra": "A", "options": ["{1:MC:=a~b}", "x"], "correct_idx": [1]}]}}, category="P")[0]
r_ = ix.importar_xml(c_.encode("utf-8"), "x.xml")
ok([h["options"] for h in r_["answer_key"][1]["huecos"]] == [["{1:MC:=a~b}", "x"]], "una opción de «Completar» que parece un espacio de Moodle no rompe el suyo")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
