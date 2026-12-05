"""
test_material_pptx.py — Cato lee una presentación de PowerPoint (.pptx) como material (3.13).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_material_pptx.py

Las presentaciones se arman aquí mismo (un .pptx es un ZIP con XML), sin red ni IA: orden de la presentación (no el
de los nombres de archivo), diapositivas ocultas, notas del orador, tablas, grupos y saltos de línea; y los archivos
hostiles (ZIP que se infla, entidades XML, rutas que salen del paquete, .ppt antiguo, cifrado) dan un mensaje claro.
"""

import io
import logging
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

from fastapi import HTTPException  # noqa: E402

import asistente_ia  # noqa: E402
from extractor_pptx import PptxInvalido, leer_pptx  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RELS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
T_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
T_NOTAS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"


def forma(*parrafos):
    ps = "".join("<a:p>" + "".join(f"<a:r><a:t>{t}</a:t></a:r>" if t != "<br>" else "<a:br/>" for t in par) + "</a:p>"
                 for par in parrafos)
    return f"<p:sp><p:txBody>{ps}</p:txBody></p:sp>"


def diapositiva(cuerpo, oculta=False):
    show = ' show="0"' if oculta else ""
    return f'<?xml version="1.0"?><p:sld {P} {A} {R}{show}><p:cSld><p:spTree>{cuerpo}</p:spTree></p:cSld></p:sld>'


def notas(texto):
    return (f'<?xml version="1.0"?><p:notes {P} {A}><p:cSld><p:spTree>'
            f'<p:sp><p:nvSpPr><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>7</a:t></a:r></a:p></p:txBody></p:sp>'
            f'<p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>{texto}</a:t></a:r></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld></p:notes>')


def pptx(diapos, orden=None, extra=None, rels_extra=""):
    """diapos: {nombre de archivo: (xml, xml de notas o None)}; orden: los nombres en el orden de la presentación."""
    orden = orden or list(diapos)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(orden)))
        z.writestr("ppt/presentation.xml", f'<?xml version="1.0"?><p:presentation {P} {R}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>')
        rels = "".join(f'<Relationship Id="rId{i + 1}" Type="{T_SLIDE}" Target="slides/{n}"/>' for i, n in enumerate(orden))
        z.writestr("ppt/_rels/presentation.xml.rels", f'<?xml version="1.0"?><Relationships {RELS}>{rels}{rels_extra}</Relationships>')
        for n, (xml, nota) in diapos.items():
            z.writestr(f"ppt/slides/{n}", xml)
            if nota is not None:
                z.writestr(f"ppt/notesSlides/notas-{n}", nota)
                z.writestr(f"ppt/slides/_rels/{n}.rels",
                           f'<?xml version="1.0"?><Relationships {RELS}><Relationship Id="rId9" Type="{T_NOTAS}" Target="../notesSlides/notas-{n}"/></Relationships>')
        for nombre, datos in (extra or {}).items():
            z.writestr(nombre, datos)
    return b.getvalue()


print("1. El texto, en el orden de la presentación")
tabla = ('<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>Fase</a:t></a:r></a:p></a:txBody></a:tc>'
         '<a:tc><a:txBody><a:p><a:r><a:t>Evaporación</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
grupo = "<p:grpSp>" + forma(["Dentro de un grupo"]) + "</p:grpSp>"
archivo = pptx({
    "slide2.xml": (diapositiva(forma(["El ciclo del agua"], ["Calor del ", "Sol", "<br>", "segunda línea"])), notas("Explicar con un ejemplo")),
    "slide10.xml": (diapositiva(forma(["Primera en la presentación"]) + tabla + grupo), None),
    "slide3.xml": (diapositiva(forma(["Esto está oculto"]), oculta=True), None),
    "slide4.xml": (diapositiva(forma(["Última"])), None),
}, orden=["slide10.xml", "slide2.xml", "slide3.xml", "slide4.xml"])
texto = leer_pptx(archivo)
ok(texto.index("Primera en la presentación") < texto.index("El ciclo del agua"), "sigue <p:sldIdLst>, no el nombre (slide10 antes que slide2)")
ok("Diapositiva 1\n" in texto and "Diapositiva 2\n" in texto and "Diapositiva 4\n" in texto, "cada diapositiva con su número")
ok("Esto está oculto" not in texto and "Diapositiva 3" not in texto, "la oculta no entra (y no cambia la numeración de las demás)")
ok("Calor del Sol\nsegunda línea" in texto, "los tramos de un párrafo se juntan y el salto de línea se respeta")
ok("Fase" in texto and "Evaporación" in texto and "Dentro de un grupo" in texto, "tablas y grupos")
ok("Notas: Explicar con un ejemplo" in texto and "\n7\n" not in texto, "las notas del orador, sin el número de diapositiva")

print("2. Por la ruta de Cato")
m = asistente_ia.leer_material(archivo, "Clase 3.pptx")
ok(m["palabras"] > 10 and m["nombre"] == "Clase 3.pptx", f"leer_material acepta .pptx ({m['palabras']} palabras)")
ok("Explicar con un ejemplo" in asistente_ia.obtener_material(m["id"]).texto, "y guarda el texto en memoria")


def codigo(raw, nombre="x.pptx"):
    try:
        asistente_ia.leer_material(raw, nombre)
        return 200
    except HTTPException as e:
        return e.status_code


ok(codigo(pptx({"slide1.xml": (diapositiva(""), None)})) == 422, "una presentación sin texto: «No encontré texto» (422)")
ok(codigo(b"no es un zip") == 422, "lo que no es un ZIP: 422 con mensaje claro")
ok(codigo(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100) == 422, ".ppt antiguo o con contraseña: 422")
ok(codigo(b"x", "clase.ppt") == 400, "la extensión .ppt se rechaza con lo que sí se acepta (400)")

print("3. Archivos hostiles")
for nombre, raw in [
    ("sin presentation.xml", pptx({"slide1.xml": (diapositiva(forma(["x"])), None)}) .replace(b"ppt/presentation.xml", b"ppt/presentacion.xml")),
    ("XML roto", pptx({"slide1.xml": ("<p:sld", None)})),
]:
    try:
        leer_pptx(raw)
        ok(False, f"{nombre}: debía rechazarse")
    except PptxInvalido as e:
        ok(bool(str(e)), f"{nombre}: PptxInvalido («{str(e)[:50]}…»)")

# Un ZIP que dice inflarse a más de lo permitido
b = io.BytesIO()
with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("ppt/presentation.xml", f"<p:presentation {P}/>")
    z.writestr("ppt/media/relleno.bin", b"\0" * (130 * 1024 * 1024))
try:
    leer_pptx(b.getvalue())
    ok(False, "ZIP que se infla: debía rechazarse")
except PptxInvalido as e:
    ok("grande" in str(e), f"ZIP que se infla a 130 MB ({len(b.getvalue()) // 1024} KB comprimido): rechazado sin abrirlo")

# Entidades XML: no se expanden (ni archivos del equipo ni «billion laughs»)
xxe = ('<?xml version="1.0"?><!DOCTYPE p:sld [<!ENTITY x SYSTEM "file:///etc/passwd"><!ENTITY a "AAAA">]>'
       f'<p:sld {P} {A}><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>&x;&a;fin</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
try:
    t = leer_pptx(pptx({"slide1.xml": (xxe, None)}))
    ok("root:" not in t and "AAAA" not in t, "las entidades XML no se expanden")
except PptxInvalido:
    ok(True, "las entidades XML no se expanden (rechazado)")

# Una relación que apunta fuera del paquete o a otra parte no rompe nada
fuera = pptx({"slide1.xml": (diapositiva(forma(["Hola"])), None)},
             rels_extra=f'<Relationship Id="rId7" Type="{T_SLIDE}" Target="../../../../etc/passwd"/>'
                        f'<Relationship Id="rId8" Type="{T_SLIDE}" Target="https://ejemplo.invalid/x" TargetMode="External"/>')
ok(leer_pptx(fuera).strip() == "Diapositiva 1\nHola", "relaciones que salen del paquete o externas: se ignoran")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
