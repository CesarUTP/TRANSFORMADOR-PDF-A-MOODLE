"""
test_material_imagenes.py — Cato lee lo que antes se perdía del material (3.26).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_material_imagenes.py

Sin red ni IA. Los archivos se arman aquí mismo:
  · PowerPoint: texto de los diagramas SmartArt y de los gráficos, diapositivas que son solo imagen, imágenes sin logos.
  · PDF con texto: las páginas que son imagen o diagrama se separan (y se avisa); las de solo texto, no.
  · Word: sus imágenes, sin las diminutas ni las repetidas.
  · Con la opción «Leer también las imágenes» el material lleva las imágenes (tope 20), el encargo lo dice y las citas
    que no están en el texto salen con su aviso; sin la opción, nada de eso cambia.
"""

import io
import logging
import random
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

from fastapi import HTTPException  # noqa: E402
from PIL import Image  # noqa: E402

import asistente_ia  # noqa: E402
import material_figuras  # noqa: E402
from extractor_pptx import PptxInvalido, leer_pptx, leer_pptx_completo  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def png(lado=160, semilla=1):
    """Una imagen con ruido (pesa más de 6 KB y no se parece a otra)."""
    im = Image.frombytes("RGB", (lado, lado), random.Random(semilla).randbytes(lado * lado * 3))
    b = io.BytesIO()
    im.save(b, format="PNG")
    return b.getvalue()


# ── PowerPoint ──────────────────────────────────────────────────────────────
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
C = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
D = 'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"'
RELS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def texto(t):
    return f"<p:sp><p:txBody><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:txBody></p:sp>"


def foto(rid):
    return f'<p:pic><p:blipFill><a:blip r:embed="{rid}"/></p:blipFill></p:pic>'


def diapo(cuerpo):
    return f'<?xml version="1.0"?><p:sld {P} {A} {R}><p:cSld><p:spTree>{cuerpo}</p:spTree></p:cSld></p:sld>'


def pptx(diapos, relaciones, extra):
    """diapos: lista de xml; relaciones: {índice: [(Id, tipo, destino)]}; extra: archivos del paquete."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(len(diapos)))
        z.writestr("ppt/presentation.xml", f'<?xml version="1.0"?><p:presentation {P} {R}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>')
        rels = "".join(f'<Relationship Id="rId{i + 1}" Type="{REL}slide" Target="slides/s{i + 1}.xml"/>' for i in range(len(diapos)))
        z.writestr("ppt/_rels/presentation.xml.rels", f'<?xml version="1.0"?><Relationships {RELS}>{rels}</Relationships>')
        for i, xml in enumerate(diapos):
            z.writestr(f"ppt/slides/s{i + 1}.xml", xml)
            lista = "".join(f'<Relationship Id="{rid}" Type="{REL}{tipo}" Target="{destino}"/>' for rid, tipo, destino in relaciones.get(i, []))
            z.writestr(f"ppt/slides/_rels/s{i + 1}.xml.rels", f'<?xml version="1.0"?><Relationships {RELS}>{lista}</Relationships>')
        for nombre, datos in extra.items():
            z.writestr(nombre, datos)
    return b.getvalue()


def punto(etiqueta, valor=None):
    return f"<c:pt><c:v>{etiqueta if valor is None else valor}</c:v></c:pt>"


grafico = (f'<?xml version="1.0"?><c:chartSpace {C} {A}><c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>Ventas por mes</a:t></a:r></a:p></c:rich></c:tx></c:title>'
           '<c:plotArea><c:barChart><c:ser><c:tx><c:strRef><c:strCache>' + punto("Norte") + '</c:strCache></c:strRef></c:tx>'
           '<c:cat><c:strRef><c:strCache>' + punto("Ene") + punto("Feb") + '</c:strCache></c:strRef></c:cat>'
           '<c:val><c:numRef><c:numCache>' + punto("10") + punto("12.5") + '</c:numCache></c:numRef></c:val></c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>')
smartart = (f'<?xml version="1.0"?><dgm:dataModel {D} {A}><dgm:ptLst>'
            '<dgm:pt><dgm:t><a:p><a:r><a:t>Planear</a:t></a:r></a:p></dgm:t></dgm:pt>'
            '<dgm:pt><dgm:t><a:p><a:r><a:t>Hacer</a:t></a:r></a:p></dgm:t></dgm:pt>'
            '<dgm:pt><dgm:t><a:p><a:endParaRPr/></a:p></dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>')

print("1. PowerPoint: diagramas SmartArt, gráficos y diapositivas que son solo imagen")
archivo = pptx(
    [diapo(texto("Ciclo de mejora")), diapo(texto("Resultados")), diapo(foto("rId5")), diapo(texto("Con foto") + foto("rId6")), diapo(texto("Logo") + foto("rId7"))],
    {0: [("rId2", "diagramData", "../diagrams/data1.xml")], 1: [("rId3", "chart", "../charts/chart1.xml")],
     2: [("rId5", "image", "../media/esquema.png")], 3: [("rId6", "image", "../media/foto.png")], 4: [("rId7", "image", "../media/logo.png")]},
    {"ppt/diagrams/data1.xml": smartart, "ppt/charts/chart1.xml": grafico,
     "ppt/media/esquema.png": png(160, 1), "ppt/media/foto.png": png(160, 2), "ppt/media/logo.png": png(160, 3)})
leido = leer_pptx_completo(archivo)
ok("Diagrama: Planear · Hacer" in leido.texto, "el texto del SmartArt entra (y las formas vacías, no)")
ok("Gráfico «Ventas por mes»" in leido.texto and "Serie «Norte»: Ene = 10; Feb = 12.5" in leido.texto, "el gráfico: título, serie, categorías y valores")
ok(leido.solo_imagen == 1, f"una diapositiva es solo imagen ({leido.solo_imagen})")
ok(leido.imagenes_total == 3 and [r for r, _ in leido.imagenes] == ["diapositiva 3", "diapositiva 4", "diapositiva 5"], "las imágenes, con su diapositiva")
ok(leer_pptx(archivo) == leido.texto and leer_pptx_completo(archivo, con_imagenes=False).imagenes == [], "leer_pptx sigue dando solo el texto; sin imágenes no las entrega")

# Un logo repetido en muchas diapositivas no cuenta; lo liviano tampoco.
rep = pptx([diapo(texto(f"Tema {i}") + foto("rId5")) for i in range(5)] + [diapo(texto("Adorno") + foto("rId6"))],
           {**{i: [("rId5", "image", "../media/logo.png")] for i in range(5)}, 5: [("rId6", "image", "../media/viñeta.png")]},
           {"ppt/media/logo.png": png(160, 3), "ppt/media/viñeta.png": png(20, 4)})
ok(leer_pptx_completo(rep).imagenes_total == 0, "la imagen repetida en 5 diapositivas y la diminuta no son contenido")

# Hostil: un gráfico con miles de puntos queda acotado; un diagrama o gráfico roto no se traga el resto.
miles = "".join(punto(str(i)) for i in range(5000))
grande = (f'<?xml version="1.0"?><c:chartSpace {C} {A}><c:chart><c:plotArea><c:lineChart>'
          + "".join(f"<c:ser><c:val><c:numRef><c:numCache>{miles}</c:numCache></c:numRef></c:val></c:ser>" for _ in range(30))
          + '</c:lineChart></c:plotArea></c:chart></c:chartSpace>')
h = leer_pptx_completo(pptx([diapo(texto("x"))], {0: [("rId2", "chart", "../charts/c.xml")]}, {"ppt/charts/c.xml": grande}))
lineas = [l for l in h.texto.splitlines() if l.startswith("Serie")]
ok(len(lineas) == 8 and all(l.count(";") < 40 for l in lineas), "30 series de 5 000 puntos: 8 series y 40 puntos cada una")
try:
    leer_pptx_completo(pptx([diapo(texto("x"))], {0: [("rId2", "chart", "../charts/c.xml")]}, {"ppt/charts/c.xml": "<c:chartSpace"}))
    ok(False, "un gráfico con XML roto debía rechazarse con mensaje claro")
except PptxInvalido as e:
    ok(bool(str(e)), "un gráfico con XML roto: PptxInvalido con mensaje")
ok(leer_pptx_completo(pptx([diapo(texto("x"))], {0: [("rId2", "chart", "../charts/no-existe.xml")]}, {})).texto == "Diapositiva 1\nx", "un gráfico que no está en el paquete se salta")

# ── Por la ruta de Cato: PDF, Word y PowerPoint ─────────────────────────────
print("2. leer_material: lo que trae y lo que se avisa")
m = asistente_ia.leer_material(archivo, "clase.pptx")
ok(m["figuras"] == 3 and m["figuras_total"] == 3, f"el PowerPoint trae 3 imágenes ({m['figuras']})")
ok(m["aviso_imagenes"] == "1 diapositiva es solo imagen: no la leí.", f"aviso: {m['aviso_imagenes']}")
ok(m["aviso"] is None, "el aviso de escaneado sigue aparte")

from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

PALABRAS = " ".join(["energía"] * 60)


def pdf(paginas):
    """paginas: lista de funciones que dibujan sobre el lienzo."""
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=(612, 792))
    for dibujar in paginas:
        dibujar(c)
        c.showPage()
    c.save()
    return b.getvalue()


def parrafo(c, n=60):
    y = 720
    for i in range(0, n, 10):
        c.drawString(72, y, " ".join(["energía"] * 10))
        y -= 14


def con_imagen(c):
    c.drawString(72, 740, "Figura 1: el ciclo")
    c.drawImage(ImageReader(Image.open(io.BytesIO(png(200, 5)))), 100, 300, 300, 300)


def con_imagen_grande_y_texto(c):
    parrafo(c)
    c.drawImage(ImageReader(Image.open(io.BytesIO(png(220, 6)))), 72, 100, 400, 300)


def con_dibujo(c):
    c.drawString(72, 740, "Esquema")
    for i in range(14):
        c.line(100, 300 + i * 20, 400, 300 + i * 20)


def con_membrete(c):
    c.drawImage(ImageReader(Image.open(io.BytesIO(png(80, 7)))), 72, 740, 40, 40)
    parrafo(c)


mixto = pdf([parrafo, con_imagen, con_imagen_grande_y_texto, parrafo, con_dibujo])
mm = asistente_ia.leer_material(mixto, "mixto.pdf")
ok(mm["figuras_total"] == 3 and mm["figuras"] == 3, f"PDF mixto: páginas 2, 3 y 5 son imagen o diagrama ({mm['figuras_total']})")
ok(mm["aviso_imagenes"] == "3 páginas son solo imagen o traen diagramas: no las leí.", f"aviso del PDF: {mm['aviso_imagenes']}")
objeto = asistente_ia.obtener_material(mm["id"])
ok([f.rotulo for f in objeto.figuras] == ["página 2", "página 3", "página 5"], "con su número de página")
ok(all(f.parte.mime == "image/webp" and f.tamano < 400_000 for f in objeto.figuras), "reducidas, en WebP (nada de megas por página)")
solo_texto = asistente_ia.leer_material(pdf([parrafo, parrafo]), "texto.pdf")
ok(solo_texto["figuras"] == 0 and solo_texto["aviso_imagenes"] is None, "un PDF de solo texto: nada que avisar")
logo = asistente_ia.leer_material(pdf([con_membrete, parrafo]), "logo.pdf")
ok(logo["figuras_total"] == 0, "el logo del membrete en la primera hoja no cuenta")

from docx import Document  # noqa: E402
from docx.shared import Cm  # noqa: E402


def word(*imagenes):
    d = Document()
    d.add_paragraph("El sistema solar tiene ocho planetas. " * 5)
    for datos in imagenes:
        d.add_picture(io.BytesIO(datos), width=Cm(8))
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


w = asistente_ia.leer_material(word(png(160, 8), png(160, 8), png(40, 9), png(170, 10)), "guia.docx")
ok(w["figuras"] == 2 and w["aviso_imagenes"] == "Tiene 2 imágenes que no leí.", f"Word: la repetida y la diminuta no cuentan ({w['figuras']}; {w['aviso_imagenes']})")
ok(asistente_ia.leer_material(word(), "limpio.docx")["aviso_imagenes"] is None, "un Word sin imágenes: sin aviso")

# ── Con la opción puesta ────────────────────────────────────────────────────
print("3. Con «Leer también las imágenes»: el material, el encargo y las citas")


def encargo(ids, leer):
    return asistente_ia.normalizar_encargo({"origen": "material", "materiales": ids, "total": 5, "evaluacion": "Quiz",
                                            **({"leer_imagenes": True} if leer else {})})


enc_no = encargo([mm["id"]], False)
mats = asistente_ia._materiales_de(enc_no)
sin = asistente_ia.partes_material(mats, asistente_ia._figuras_a_usar(enc_no, mats))
ok(not any(p.es_imagen for p in sin) and enc_no["con_imagenes"] == 0, "sin la opción no viaja ninguna imagen")
enc_si = encargo([mm["id"]], True)
mats = asistente_ia._materiales_de(enc_si)
con = asistente_ia.partes_material(mats, asistente_ia._figuras_a_usar(enc_si, mats))
ok(sum(p.es_imagen for p in con) == 3 and enc_si["con_imagenes"] == 3, "con la opción viajan las 3")
ok(any("página 2" in (p.texto or "") for p in con), "y cada una dice de dónde sale")
ok(asistente_ia.tokens_aprox(con) > asistente_ia.tokens_aprox(sin) + 3000, "los tokens de las imágenes cuentan para el caché")
texto_enc = asistente_ia.texto_encargo(enc_si, {"multichoice": 5})
ok("IMÁGENES" in texto_enc and "NO llevan imágenes" in texto_enc, "el encargo dice que hay imágenes y que las preguntas deben bastarse con palabras")
ok("IMÁGENES" not in asistente_ia.texto_encargo(enc_no, {"multichoice": 5}), "sin la opción, el encargo queda igual que antes")
ok(asistente_ia.normalizar_encargo({"origen": "tema", "tema": "x", "total": 3, "leer_imagenes": True})["leer_imagenes"] is False, "con un tema (sin material) la opción no aplica")
ok(asistente_ia.normalizar_encargo({"origen": "material", "materiales": [mm["id"]], "total": 3, "leer_imagenes": "sí"})["leer_imagenes"] is False, "solo un verdadero de verdad la activa")

# Tope: 20 imágenes entre todos los archivos.
muchas = pptx([diapo(texto(f"Diapositiva {i}") + foto(f"rId{i + 5}")) for i in range(30)],
              {i: [(f"rId{i + 5}", "image", f"../media/i{i}.png")] for i in range(30)},
              {f"ppt/media/i{i}.png": png(130, 100 + i) for i in range(30)})
gran = asistente_ia.leer_material(muchas, "muchas.pptx")
ok(gran["figuras"] == 20 and gran["figuras_total"] == 30, f"30 imágenes: se guardan 20 y se sabe que eran 30 ({gran['figuras']}/{gran['figuras_total']})")
enc_gran = encargo([gran["id"], mm["id"]], True)
mats = asistente_ia._materiales_de(enc_gran)
ok(len(asistente_ia._figuras_a_usar(enc_gran, mats)) == 20 and enc_gran["con_imagenes"] == 20, "entre todos los archivos: 20 como mucho")

# Un material que es solo imagen: sin la opción no hay nada que leer; con ella, sí.
solo = pptx([diapo(foto("rId5"))], {0: [("rId5", "image", "../media/a.png")]}, {"ppt/media/a.png": png(160, 11)})
s = asistente_ia.leer_material(solo, "solo.pptx")
ok(s["palabras"] == 0 and s["figuras"] == 1, "una presentación de pura imagen ya no se rechaza al adjuntarla")
try:
    asistente_ia._materiales_de(encargo([s["id"]], False))
    ok(False, "sin la opción, un material de pura imagen debía pedir que se marque")
except HTTPException as e:
    ok(e.status_code == 422 and "Leer también las imágenes" in str(e.detail), "sin la opción: 422 que dice qué marcar")
mats_solo = asistente_ia._materiales_de(encargo([s["id"]], True))
ok(any(p.es_imagen for p in asistente_ia.partes_material(mats_solo, asistente_ia._figuras_a_usar(encargo([s["id"]], True), mats_solo))), "con la opción, la imagen viaja")
ok(asistente_ia.material_corto(mats_solo, 10, con_imagenes=True) is None and asistente_ia.material_corto(mats_solo, 10) is not None,
   "el aviso de material corto no se da cuando las imágenes también son material")

# Las citas: lo que no está en el texto sale con su propio aviso.
q = {"type": "multichoice", "data": {}}
cruda = {"fuente": "El diagrama muestra cinco etapas del ciclo", "nivel": "recordar"}
enc_det = {**enc_si, "detalles": asistente_ia.DETALLES_PREDETERMINADOS, "idioma": "español"}
fuentes = asistente_ia.Fuentes(asistente_ia._materiales_de(enc_si))
asistente_ia.marcar_pregunta(q, cruda, enc_det, fuentes, 0)
ok(asistente_ia.AVISO_FUENTE_IMAGEN in q["data"]["avisos_ia"], "con imágenes: «si salió de una imagen, compárala con ella»")
q2 = {"type": "multichoice", "data": {}}
asistente_ia.marcar_pregunta(q2, cruda, {**enc_det, "con_imagenes": 0}, fuentes, 0)
ok(asistente_ia.AVISO_FUENTE_NO in q2["data"]["avisos_ia"] and asistente_ia.AVISO_FUENTE_IMAGEN not in q2["data"]["avisos_ia"], "sin ellas, el aviso de siempre")

# Memoria: las imágenes pesan en el tope de lo guardado.
asistente_ia.olvidar_materiales()
viejo = asistente_ia.MAX_FIGURAS_EN_MEMORIA
try:
    asistente_ia.MAX_FIGURAS_EN_MEMORIA = int(objeto.figuras[0].tamano * 4.5)
    ids = [asistente_ia.leer_material(mixto, f"m{i}.pdf")["id"] for i in range(3)]       # 3 × 3 imágenes
    vivos = 0
    for i in ids:
        try:
            asistente_ia.obtener_material(i)
            vivos += 1
        except HTTPException:
            pass
    ok(vivos < 3, f"las imágenes cuentan para lo que se guarda: se olvidan los materiales más viejos ({vivos} de 3 quedan)")
finally:
    asistente_ia.MAX_FIGURAS_EN_MEMORIA = viejo
    asistente_ia.olvidar_materiales()

# Hostil: imágenes que no se pueden abrir no tumban la lectura.
feo = pptx([diapo(texto("Texto") + foto("rId5") + foto("rId6"))], {0: [("rId5", "image", "../media/roto.png"), ("rId6", "image", "../media/dibujo.emf")]},
           {"ppt/media/roto.png": b"no es una imagen" * 600, "ppt/media/dibujo.emf": b"\x01\x00\x00\x00" * 3000})
f = asistente_ia.leer_material(feo, "feo.pptx")
ok(f["figuras"] == 0 and f["figuras_total"] == 2 and f["aviso_imagenes"] == "Tiene 2 imágenes que no leí.", "imágenes dañadas o EMF: no se leen, se avisa y nada se rompe")
# Una imagen enorme en píxeles pero diminuta en bytes (bomba de descompresión) no se decodifica: se cuenta y no se lee.
grande = io.BytesIO(); Image.new("L", (5000, 5000), 0).save(grande, "PNG")
ok(len(grande.getvalue()) < 100_000, "la imagen de prueba pesa poco en bytes")
figs, total = material_figuras.figuras_de_pptx([("diapositiva 1", grande.getvalue())], 1)
ok(figs == [] and total == 1, "imagen de 25 millones de píxeles: no se lee, se cuenta")
ok(material_figuras.aviso_de_imagenes("pdf", 0) is None and material_figuras.aviso_de_imagenes("pdf", 1) == "1 página es solo imagen o trae un diagrama: no la leí.", "singular y nada")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
