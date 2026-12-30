"""
test_imagenes_moodle.py — con qué tamaño y en qué sitio salen las imágenes en Moodle (3.34).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_imagenes_moodle.py

Sin red ni Gemini. La cuenta de medidas (la misma que en frontend/js/editor/imagen-logica.js), lo que se escribe en el
XML, que vuelva igual al abrirlo, lo que alguien cambió en Moodle y los valores raros que pueda mandar el navegador.
"""

import base64
import io
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from PIL import Image  # noqa: E402

import importar_xml as ix  # noqa: E402
import medidas_imagen as mi  # noqa: E402
import xml_builder  # noqa: E402

fallos = 0


def ok(cond, que, detalle=""):
    global fallos
    print(("  ok   " if cond else "  FALLA ") + que + ("" if cond else f"  → {detalle}"))
    fallos += not cond


def png(w, h):
    b = io.BytesIO()
    Image.new("L", (w, h), 200).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode("ascii")


def imagen(w, h, n=1, **mas):
    return {"name": f"pregunta1-{n}.png", "mime": "image/png", "b64": png(w, h), **mas}


def xml_de(*imagenes, tipo="multichoice", contexto=None):
    data = {"options": {"A": "Uno", "B": "Dos"}, "stem": "¿Qué se ve?"} if tipo == "multichoice" else {
        "text": "Se ve un [A: círculo / cuadro]."}
    if contexto is not None:
        data["contexto"] = contexto
    clave = {"type": "multichoice", "answer": "A", "correct_idx": [0]} if tipo == "multichoice" else {
        "type": "cloze", "answer": "A. círculo"}
    return xml_builder.build_xml([{"num": 1, "type": tipo, "data": {**data, "images": list(imagenes)}}], {1: clave}, "X")[0]


def etiquetas(xml):
    return re.findall(r"<p[^>]*><img[^>]*></p>", xml)


def abrir(xml):
    return ix.importar_xml(xml.encode("utf-8"))["questions"][0]["data"]


print("La cuenta de medidas")
casos = json.loads((ROOT / "tests" / "casos_imagenes.json").read_text(encoding="utf-8"))
mal = [c for c in casos["casos"] if mi.ancho_en_moodle(*c[:3]) != c[3]]
ok(not mal, f"{len(casos['casos'])} medidas compartidas con la pantalla", mal[:3])
mal = [c[0] for c in casos["cabeceras"] if (mi.medidas(c[1]) or (0, 0)) != (c[2], c[3])]
ok(not mal, "las medidas se leen de la propia imagen; de una dañada, ninguna", mal)
mal = []
for w in range(1, 1001, 37):
    for h in range(1, 1001, 37):
        antes = 0
        for t in ("pequena", "mediana", "", "completa"):
            a = mi.ancho_en_moodle(w, h, t)
            caja = mi.CAJAS.get(t, (w, h))
            if not (antes <= a <= w and a <= caja[0] and (a * h / w <= caja[1] + 0.5 * h / w + 1e-9 or a == 1)):
                mal.append((w, h, t, a))
            antes = a
ok(not mal, "nunca se agranda, siempre cabe en su caja y cada tamaño es mayor o igual que el anterior", mal[:3])

print("Lo que se escribe en el XML")
ok(etiquetas(xml_de(imagen(500, 300))) == ['<p><img src="@@PLUGINFILE@@/pregunta1-1.png" alt="Imagen de P1" class="img-fluid"></p>'],
   "una imagen que cabe sale igual que antes", etiquetas(xml_de(imagen(500, 300))))
for w, h, mas, espera in [(1000, 560, {}, ' width="600"'), (600, 1000, {}, ' width="270"'), (1000, 560, {"tam": "pequena"}, ' width="300"'),
                          (600, 1000, {"tam": "completa"}, ' width="600"'), (180, 120, {"tam": "completa"}, "")]:
    e = etiquetas(xml_de(imagen(w, h, **mas)))[0]
    ok(e.endswith(f'class="img-fluid"{espera}></p>'), f"{w} × {h} {mas or ''}: «{espera.strip() or 'sin ancho'}»", e)
for t in ("multichoice", "cloze"):
    e = etiquetas(xml_de(imagen(1000, 560, alin="centro"), imagen(1000, 560, 2, alin="derecha"), tipo=t))
    ok([x[:32] for x in e] == ['<p style="text-align: center;"><', '<p style="text-align: right;"><i'], f"centro y derecha ({t})", e)

print("Ida y vuelta")
mal = []
for t in ("multichoice", "cloze"):
    for tam in ("", "pequena", "mediana", "completa"):
        for alin in ("", "centro", "derecha"):
            for w, h in ((1000, 560), (600, 1000)):
                for ctx in (None, "Observe la figura."):
                    im = imagen(w, h, **({"tam": tam} if tam else {}), **({"alin": alin} if alin else {}), **({"compartida": True} if ctx else {}))
                    x = xml_de(im, tipo=t, contexto=ctx)
                    d = abrir(x)
                    if d["images"] != [im] or d.get("contexto") != ctx or d.get("rico"):
                        mal.append((t, tam, alin, w, {k: v for k, v in d["images"][0].items() if k != "b64"}, d.get("contexto"), d.get("rico")))
ok(not mal, "96 combinaciones vuelven iguales (tamaño, posición, texto y enunciado compartido)", mal[:3])
ok(abrir(xml_de(imagen(180, 120, tam="pequena")))["images"][0].get("tam") is None, "en una imagen que no cambia de tamaño, no queda nada puesto")

print("Antes o después del enunciado")


def orden(xml):
    """El texto del enunciado con cada imagen como «[n]», en su orden."""
    t = re.search(r"<questiontext.*?<text><!\[CDATA\[(.*?)\]\]></text>", xml, re.S).group(1)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", re.sub(r"<img[^>]*pregunta1-(\d)[^>]*>", r"[\1]", t))).strip()


A = {"lugar": "antes"}
ok(orden(xml_de(imagen(200, 100), imagen(200, 100, 2, **A))) == "[2] ¿Qué se ve? [1]", "una antes y otra después", orden(xml_de(imagen(200, 100), imagen(200, 100, 2, **A))))
x = xml_de(imagen(200, 100, **A), tipo="cloze")
ok(orden(x).startswith("[1] Se ve un"), "en «Completar», antes del texto con sus espacios", orden(x))
COMP = {"compartida": True}
x = xml_de(imagen(200, 100, 1, **COMP, **A), imagen(200, 100, 2, **COMP), imagen(200, 100, 3, **A), imagen(200, 100, 4), contexto="Lea el caso.")
ok(orden(x) == "[1] Lea el caso. [2] [3] ¿Qué se ve? [4]", "con enunciado compartido, cada una respecto del suyo", orden(x))
mal = []
for t in ("multichoice", "cloze"):
    for ctx in (None, "Lea el caso."):
        ims = [imagen(700, 400, 1, tam="pequena", alin="centro", **A), imagen(300, 400, 2, **A), imagen(200, 100, 3)]
        if ctx:
            ims = [{**im, **COMP} for im in ims[:2]] + ims[2:]
        d = abrir(xml_de(*ims, tipo=t, contexto=ctx))
        if d["images"] != ims or d.get("contexto") != ctx or d.get("rico"):
            mal.append((t, ctx, [{k: v for k, v in im.items() if k != "b64"} for im in d["images"]]))
ok(not mal, "vuelven a su lugar al abrir el XML", mal[:2])
solo = abrir(xml_de(imagen(200, 100, **COMP, **A), contexto=""))
ok("lugar" not in solo["images"][0], "un enunciado compartido que es solo una imagen: ni antes ni después", solo["images"][0].get("lugar"))

print("En el papel")
from exportar_docx import generar_docx  # noqa: E402
from exportar_pdf import generar_pdf  # noqa: E402
from plan_impreso import DatosExamen, Imagen as EnPapel, Parrafo, construir_plan  # noqa: E402


def hojas(preguntas, **mas):
    claves = {p["num"]: ({"type": "cloze", "answer": "A. círculo"} if p["type"] == "cloze" else {"type": "multichoice", "answer": "A", "correct_idx": [0]}) for p in preguntas}
    datos = DatosExamen(contenido="solo_examen", **mas)
    plan = construir_plan(preguntas, claves, 10, datos)
    salida = []

    def ver(o):
        if isinstance(o, EnPapel):
            salida.append("[img]")
        elif isinstance(o, Parrafo):
            salida.append(((o.vineta or "") + " " + re.sub(r"<[^>]*>", "", o.marcado).replace("\u00a0", " ").strip()).strip())
        elif isinstance(o, (list, tuple)):
            for y in o:
                ver(y)
        elif hasattr(o, "__dataclass_fields__"):
            for c in o.__dataclass_fields__:
                ver(getattr(o, c))
    ver(plan)
    assert generar_pdf(preguntas, claves, 10, datos).pdf[:4] == b"%PDF" and len(generar_docx(preguntas, claves, 10, datos).docx) > 1000
    return salida


def pregunta(tipo, *ims, **mas):
    d = {"text": "Se ve un [A: círculo / cuadro]."} if tipo == "cloze" else {"stem": "¿Qué se ve?", "options": {"A": "Uno", "B": "Dos"}}
    return {"num": 1, "type": tipo, "data": {**d, **mas, "images": list(ims)}}


for tipo, texto in (("multichoice", "¿Qué se ve?"), ("cloze", "Se ve un")):
    s = hojas([pregunta(tipo, imagen(300, 200, **A))])
    k = s.index("[img]")
    ok(s[k - 1] == "1." and s[k + 1].startswith(texto), f"antes: el número, la imagen y el enunciado ({tipo})", s[k - 1:k + 2])
    s = hojas([pregunta(tipo, imagen(300, 200))])
    ok(s[s.index("[img]") - 1].startswith("1. " + texto), f"después: como siempre ({tipo})", s)
s = hojas([pregunta("multichoice", imagen(300, 200, **COMP, **A), imagen(320, 200, 2), contexto="Lea el caso.")])
k = s.index("Lea el caso.")
ok(s[k - 1] == "[img]" and s[k + 1].startswith("1. ¿Qué"), "la del enunciado compartido, antes de su texto", s)

print("Lo que alguien cambió en Moodle")
base = etiquetas(xml_de(imagen(1000, 500)))[0]
fuente = base[len("<p>"):-len("</p>")].replace(' width="600"', "")


def en_moodle(html):
    d = abrir(xml_de(imagen(1000, 500)).replace(base, html))
    return tuple(d["images"][0].get(k, "") for k in ("tam", "alin"))


def lugar_en_moodle(html):
    x = xml_de(imagen(1000, 500))
    enunciado = re.search(r"<text><!\[CDATA\[(.*?)\]\]></text>\s*<file", x, re.S).group(1)
    return abrir(x.replace(enunciado, html))["images"][0].get("lugar", "")


for html, espera, que in [
    (f"<p>{fuente}</p><p>¿Qué se ve?</p>", "antes", "la imagen arriba y el texto debajo: antes"),
    (f"<p>{fuente} ¿Qué se ve?</p>", "antes", "la imagen al comienzo del renglón: antes"),
    (f"<p>&nbsp;</p><p><br></p><p>{fuente}</p><p>¿Qué se ve?</p>", "antes", "los renglones vacíos no cuentan como texto"),
    (f"<p>Observe:</p><p>{fuente}</p><p>¿Qué se ve?</p>", "", "en medio del texto: después, como siempre"),
    (f"<p>¿Qué se ve?</p>{fuente}", "", "debajo del texto: después"),
]:
    r = lugar_en_moodle(html)
    ok(r == espera, que, r)


img = lambda extra: fuente[:-1] + " " + extra + ">"  # noqa: E731
for html, espera, que in [
    (f"<p>{fuente}</p>", ("", ""), "sin ancho: el predeterminado"),
    (f'<p>{img("width=320 height=160")}</p>', ("pequena", ""), "320 px: pequeña"),
    (f'<p>{img("width=430")}</p>', ("mediana", ""), "430 px: mediana"),
    (f'<p>{img("width=1000")}</p>', ("completa", ""), "a su tamaño: completa"),
    (f'<p style="text-align:center">{img(chr(115) + "tyle=" + chr(34) + "width: 50%" + chr(34))}</p>', ("pequena", "centro"), "50 % y centrada"),
    (f'<div style="text-align: right;"><p>{fuente}</p></div>', ("", "derecha"), "la posición de fuera se hereda"),
    (f'<div style="text-align: right;"><p style="text-align: left;">{fuente}</p></div>', ("", ""), "manda la de dentro"),
    (f'<p class="text-center">{fuente}</p>', ("", "centro"), "con las clases de Moodle"),
    (f'<p>{img(chr(115) + "tyle=" + chr(34) + "display: block; margin: 0 auto;" + chr(34))}</p>', ("", "centro"), "con márgenes automáticos"),
    (f'<p>{img(chr(115) + "tyle=" + chr(34) + "float: right; margin-left: 1rem;" + chr(34))}</p>', ("", "derecha"), "al lado del texto: a la derecha"),
    (f'<p style="text-align: center;">hola</p><p>{fuente}</p>', ("", ""), "el párrafo de al lado no cuenta"),
    (f'<p style="text-align: center;">hola<p>{fuente}', ("", "centro"), "un <p> sin cerrar no rompe nada"),
    (f'<p>{img("width=cien")}</p>', ("", ""), "un ancho que no es un número"),
    (f'<p>{img("width=0")}</p>', ("", ""), "un ancho de cero"),
]:
    r = en_moodle(html)
    ok(r == espera, que, r)

print("Valores raros")
for lugar in ("arriba", 3, ["antes"], None, True):
    ok(orden(xml_de(imagen(200, 100, lugar=lugar))) == "¿Qué se ve? [1]", f"lugar {lugar!r}: después")
for tam, alin in [("enorme", "arriba"), (5, ["centro"]), ({"a": 1}, None), ('"><script>', '"><script>'), (None, True)]:
    x = xml_de(imagen(1000, 560, tam=tam, alin=alin))
    ok(etiquetas(x) == etiquetas(xml_de(imagen(1000, 560))), f"{tam!r} y {alin!r}: lo predeterminado", etiquetas(x))
rota = {"name": "pregunta1-1.png", "mime": "image/png", "b64": base64.b64encode(b"\x89PNG\r\n\x1a\nnada").decode()}
ok('class="img-fluid"></p>' in xml_de(rota), "una imagen que no se puede medir sale sin ancho")
for que, hostil in [("etiquetas sin cerrar", "<div>" * 60_000), ("cierres sueltos", "<div>" * 400 + "</b>" * 60_000),
                    ("un estilo enorme", '<img src="@@PLUGINFILE@@/a" style="' + "a:b;" * 60_000 + '">'),
                    ("un ancho enorme", '<img src="@@PLUGINFILE@@/a" width="' + "9" * 200_000 + '">'),
                    ("«<» sueltos", "<" * 100_000), ("comentarios sin cerrar", "<!-- " * 40_000), ("comillas sueltas", '<img src="' * 20_000)]:
    t0 = time.perf_counter()
    mi.leer_html(hostil)
    t = time.perf_counter() - t0
    ok(t < 1, f"{que}: no se atasca", f"{t:.2f} s")

print("\nTODO OK" if not fallos else f"\n{fallos} FALLOS")
sys.exit(1 if fallos else 0)
