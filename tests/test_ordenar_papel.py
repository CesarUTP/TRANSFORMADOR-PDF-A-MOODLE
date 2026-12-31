"""
test_ordenar_papel.py — «Ordenar» en el PDF, en el Word y en la hoja que califica el celular (3.35).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_ordenar_papel.py [--ejemplo CARPETA]

Lo impreso se lee de vuelta: los elementos con sus letras, el lugar de cada uno, y que la clave diga lo mismo que el editor. La
hoja se rellena, se fotografía (simulada) y la lee el corrector de verdad (Node). Sin red.
"""

import io
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]

import docx  # noqa: E402
import pdfplumber  # noqa: E402

import exportar_pdf  # noqa: E402
import omr  # noqa: E402
import omr_foto  # noqa: E402
from exportar_docx import generar_docx  # noqa: E402
from exportar_pdf import DatosExamen, generar_pdf  # noqa: E402
from ordenar import LETRAS  # noqa: E402

fallas = 0
NODE = shutil.which("node")


def ok(cond, texto):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + texto)
    fallas += not cond


def q(num, textos, orden, stem="Ordena las fases.", **data):
    items = dict(zip(LETRAS, textos))
    return ({"num": num, "type": "ordering", "points": 6, "data": {"stem": stem, "items": items, **data}},
            {"type": "ordering", "answer": "; ".join(orden), "orden": list(orden)})


def examen(*pares):
    return [p[0] for p in pares], {p[0]["num"]: p[1] for p in pares}


def otra(num, tipo, data, resp, **extra):
    return {"num": num, "type": tipo, "points": 6, "data": data}, {"type": tipo, "answer": resp, **extra}


def texto_pdf(b):
    with pdfplumber.open(io.BytesIO(b)) as d:
        return "\n".join(p.extract_text() or "" for p in d.pages)


def texto_word(b):
    d = docx.Document(io.BytesIO(b))
    return "\n".join(t.text or "" for t in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))


FASES = ["Telofase", "Profase", "Anafase", "Metafase"]
MITOSIS = q(1, FASES, "bdca")
CORRECTO = ["Profase", "Metafase", "Anafase", "Telofase"]
MC = otra(2, "multichoice", {"stem": "¿Cuánto es 2 + 2?", "options": {"A": "4", "B": "5", "C": "6"}}, "A")
VF = otra(3, "truefalse", {"stem": "El agua moja."}, "Verdadero")
PARES = otra(4, "matching", {"stem": "Une", "col_a": {"1": "Uno", "2": "Dos", "3": "Tres"}, "col_b": {"a": "Alfa", "b": "Beta", "c": "Gamma"}},
             "1-a; 2-b; 3-c", pairs={"1": "a", "2": "b", "3": "c"})
LARGO = q(5, ["Se cierra la válvula de paso y se comprueba, con el manómetro, que la presión del circuito haya bajado por completo a cero.",
              "Se avisa al responsable del área y se coloca el letrero de equipo en mantenimiento a la vista de todos.",
              "Se retira la tapa \\(\\frac{a}{b}\\)", "Se cambia el filtro", "Se vuelve a abrir el paso"], "bacde", stem="Ordena el cambio de un filtro.")
TODO = examen(MITOSIS, MC, VF, PARES, LARGO)


def datos(**kw):
    return DatosExamen(**{"contenido": "examen_y_clave", "materia": "Biología", "actividad": "Parcial 1", **kw})


def pdf(ex=None, **kw):
    ex = ex or examen(MITOSIS)
    return generar_pdf(*ex, 6 * len(ex[0]), datos(**kw)).pdf


def letras_impresas(texto, textos=FASES):
    """{letra: elemento} como se lee en el papel."""
    return {m.group(1): m.group(2) for m in re.finditer(r"\b([a-z])\)\s+(" + "|".join(map(re.escape, textos)) + r")\b", texto)}


print("1. En el PDF")
t = texto_pdf(pdf(contenido="solo_examen"))
puestas = letras_impresas(t)
ok(sorted(puestas.values()) == sorted(FASES) and sorted(puestas) == list("abcd"), "los cuatro elementos salen con las letras a, b, c y d")
ok("ORDENAR: ESCRIBA EN CADA LUGAR LA LETRA DEL ELEMENTO QUE CORRESPONDE." in " ".join(t.split()), "la parte se llama ORDENAR y dice qué hacer")
ok(all(f"{i}.º ______" in t.replace("\u00a0", " ") for i in range(1, 5)) and "5.º" not in t, "hay una raya por lugar")
c = texto_pdf(pdf(contenido="solo_clave"))
dicho = re.findall(r"(\d)\.º\s+([a-d])\)\s+(\w+)", c)
ok([(x[0], x[2]) for x in dicho] == [(str(i), f) for i, f in enumerate(CORRECTO, 1)] and all(puestas[x[1]] == x[2] for x in dicho), "la clave dice el orden, con las letras impresas")

print("2. Nunca trae su respuesta")
mal = 0
for num in range(1, 60):
    for mezclar in (True, False):
        for orden in ("abcd", "dcba", "bdca", "badc"):
            qs, cl = examen(q(num, FASES, orden))
            armador = exportar_pdf.construir_plan(qs, cl, 6, datos(contenido="solo_examen", mezclar=mezclar, partes=False))
            visto = [h.vineta[0] + h.marcado for b in armador.secciones[0].bloques for s in getattr(b, "hijos", []) for h in getattr(s, "hijos", [])
                     if getattr(h, "vineta", None) and getattr(h, "marcado", "") in FASES]
            ideal = [FASES[LETRAS.index(x)] for x in orden]
            textos = [v[1:] for v in visto]
            mal += [v[0] for v in visto] != list("abcd") or textos in (ideal, ideal[::-1])
ok(not mal, "con mezclar encendido o apagado, en 472 exámenes, nunca en el orden correcto ni en el inverso")
qs, cl = examen(q(1, FASES, "bdca"))
ok(list(letras_impresas(texto_pdf(pdf(contenido="solo_examen", mezclar=False))).values()) == FASES, "sin mezclar, como estaban en el documento")

print("3. En todos los diseños, y el Word dice lo mismo")
for nombre, kw in {"normal": {}, "dos columnas": {"columnas": 2}, "en una línea": {"opciones_en_linea": True}, "compacto": {"estilo": "compacto", "densidad": "compacta"},
                   "sin partes": {"partes": False}, "folleto": {"contenido": "folleto_hoja_clave"}, "hoja con rayas": {"contenido": "folleto_hoja_clave", "hoja_estilo": "rayas"},
                   "hoja con casillas": {"contenido": "folleto_hoja_clave", "hoja_estilo": "casillas"}, "cuadro de puntos": {"cuadro_puntos": True},
                   "doblado": {"contenido": "folleto_hoja_clave", "documento": "examen", "plegado": True}}.items():
    a = texto_pdf(pdf(TODO, **kw))
    letras = letras_impresas(a)
    bien = sorted(letras.values()) == sorted(FASES) and all(x in " ".join(a.split()) for x in ("Se cambia el filtro", "comprueba, con el manómetro"))
    if kw.get("documento") != "examen":
        bien &= bool(re.search(r"1\.º.*2\.º.*3\.º.*4\.º", a.replace("\n", " ")))
    if not kw.get("plegado"):
        w = " ".join(texto_word(generar_docx(*TODO, 30, datos(**kw)).docx).split())
        bien &= all(x in w for x in ["ORDENAR" if kw.get("partes", True) else "Telofase", *FASES, "Se cambia el filtro", "1.º"])
    ok(bien, nombre)

print("4. La clave de la hoja de respuestas")
qs, cl = TODO
hojas = texto_pdf(generar_pdf(qs, cl, 30, datos(contenido="folleto_hoja_clave", hoja_estilo="rayas")).pdf)
letras = letras_impresas(hojas)
de = {v: k for k, v in letras.items()}
ok(re.search(r"\s*".join(rf"{i}\.º\s*{de[f]}\b" for i, f in enumerate(CORRECTO, 1)), hojas.replace("\n", " ")), "cada raya lleva la letra impresa de su elemento")

print("5. Casos extremos")
muchos = examen(q(1, [f"Paso número {i} del procedimiento" for i in range(26)], LETRAS[::-1]))
ok(" ".join(texto_pdf(pdf(muchos)).split()).count("Paso número") == 52 and generar_docx(*muchos, 6, datos()).docx, "26 elementos")
dos = examen(q(1, ["Uno", "Dos"], "ab"))
ok(letras_impresas(texto_pdf(pdf(dos, contenido="solo_examen")), ["Uno", "Dos"]) == {"a": "Dos", "b": "Uno"}, "dos elementos salen al revés de su orden (la única otra posibilidad)")
rico = {"items": {"b": [{"t": "p", "c": [{"x": "Pro", "m": ["b"]}, {"x": "fase"}]}], "a": [{"t": "codigo", "x": "Telofase", "l": ""}]}}
ok("Profase" in texto_pdf(pdf(examen(q(1, FASES, "bdca", rico=rico)))), "un elemento con formato y otro de código")

print("6. La hoja que califica el celular")
BASE = dict(contenido="folleto_hoja_clave", hoja_corregible=True)
plan, pos = exportar_pdf.preparar_plan(qs, cl, 30, datos(documento="hoja", **BASE))
h = plan.corregible
filas = {f.etiqueta: f for f in h.filas}
grupos = sorted({e.split(".")[0] for e in filas if "." in e})
de_ordenar = [g for g in grupos if len([e for e in filas if e.startswith(g + ".")]) in (4, 5)]
ok(len(de_ordenar) == 2 and h.manual == 0 and not h.escritas, "todas las preguntas van en burbujas: nada a mano")
g = next(x for x in de_ordenar if f"{x}.5" not in filas)
ok([filas[f"{g}.{i}"].correctas for i in range(1, 5)] == [[de[f]] for f in CORRECTO] and sum(filas[f"{g}.{i}"].pts for i in range(1, 5)) == 6, "una fila por lugar, con la letra impresa y los puntos repartidos")
largos = examen(q(1, FASES, "bdca"), q(2, [f"Paso {i}" for i in range(26)], LETRAS))
plan2, _ = exportar_pdf.preparar_plan(*largos, 12, datos(documento="hoja", **BASE))
ok(len(plan2.corregible.filas) == 4 and plan2.corregible.manual == 6, "con más letras de las que caben, esa pregunta se contesta a mano y las demás no")
# Corregir la clave: la hoja impresa sigue valiendo si los elementos se imprimieron igual. Si la clave nueva obliga a mostrarlos en otro
# orden (el impreso era justo el correcto, o su inverso), el identificador cambia y el celular pide la hoja nueva: nunca califica mal.
iguales = cambiadas = mal = 0
qs5, cl5 = examen(LARGO)
base5 = exportar_pdf.preparar_plan(qs5, cl5, 6, datos(documento="hoja", **BASE))[0].corregible
for orden in ("abcde", "badce", "edcba", "cabed", "daebc", "ecbad"):
    x = exportar_pdf.preparar_plan(qs5, {5: {**cl5[5], "answer": "; ".join(orden), "orden": list(orden)}}, 6, datos(documento="hoja", **BASE))[0].corregible
    mismo_papel = x.filas[0].huella == base5.filas[0].huella
    iguales += mismo_papel and x.examen == base5.examen
    cambiadas += not mismo_papel
    mal += mismo_papel != (x.examen == base5.examen)
ok(not mal and iguales >= 5, f"corregir la clave no invalida las hojas ya impresas ({iguales} de 6; si cambia el orden impreso, el celular lo nota)")

if NODE:
    TMP = Path(tempfile.mkdtemp(prefix="ordenar-"))
    pdf_hoja = generar_pdf(qs, cl, 30, datos(documento="hoja", **BASE)).pdf
    d = omr.desempaquetar_enlace(omr.empaquetar_enlace("Parcial", h.papel, [omr.version_de_hoja(h, "A", pos)])["datos"])
    f_ = d["ver"][0]["f"]
    ppm, casos, esperado = 5, [], {}
    W, H = int(215.9 * ppm * 1.12), int(279.4 * ppm * 1.12)
    # La clave impresa (la misma hoja rellena) y ocho hojas de estudiantes.
    clave_png = omr_foto.pagina_en_grises(generar_pdf(qs, cl, 30, datos(documento="clave", **BASE)).pdf, 0, ppm)
    for k in range(9):
        az = random.Random(70 + k)
        marcas = {}
        if k:
            for i, f in enumerate(f_):
                if f[5] == 0:
                    elegida = f[1][0] if az.random() < 0.5 else az.choice(f[0])
                    marcas[(i, f[0].index(elegida))] = az.uniform(0.75, 1)
        base = omr_foto.rellenar(omr_foto.pagina_en_grises(pdf_hoja, 0, ppm), [{"letras": f[0], "pos": f[5:]} for f in f_], 0, marcas, ppm, az) if k else clave_png
        foto = omr_foto.poner_en_mesa(base, (W, H), az, 0.8 if k else 0)
        (TMP / f"{k}.gray").write_bytes(foto.tobytes())
        casos.append({"nombre": str(k), "gris": str(TMP / f"{k}.gray"), "w": foto.width, "h": foto.height, "datos": d})
        esperado[str(k)] = {i: [f_[i][0][j]] for i, j in marcas} if k else {i: list(f[1]) for i, f in enumerate(f_) if f[5] == 0}
    (TMP / "m.json").write_text(json.dumps(casos), encoding="utf-8")
    r = subprocess.run([NODE, str(ROOT / "tests" / "omr_leer.mjs"), str(TMP / "m.json")], capture_output=True, text=True, encoding="utf-8")
    leidas = json.loads(r.stdout) if r.returncode == 0 else []
    malas = [(x["nombre"], f["fila"]) for x in leidas if x["ok"] for f in x["filas"] if sorted(f["marcadas"]) != esperado[x["nombre"]].get(f["fila"], []) and not f["dudosa"]]
    ok(len(leidas) == 9 and all(x["ok"] for x in leidas) and not malas, f"nueve fotos leídas sin una fila equivocada {malas or r.stderr[-300:]}")
    ok(leidas and round(leidas[0]["puntos"], 2) == round(sum(f[2] for f in f_ if f[5] == 0) / 100, 2), "la clave impresa, escaneada, da el puntaje completo de su página")
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print("       (sin Node: no se leyeron fotos)")

if "--ejemplo" in sys.argv:
    carpeta = Path(sys.argv[sys.argv.index("--ejemplo") + 1])
    (carpeta / "examen.pdf").write_bytes(pdf(TODO))
    (carpeta / "hoja.pdf").write_bytes(generar_pdf(qs, cl, 30, datos(**BASE)).pdf)
    (carpeta / "examen.docx").write_bytes(generar_docx(*TODO, 30, datos()).docx)

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
