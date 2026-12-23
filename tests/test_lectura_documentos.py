"""
test_lectura_documentos.py — El documento se lee entero y en orden, esté como esté (3.29).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_lectura_documentos.py

Documentos difíciles hechos al vuelo (tests/banco_lectura.py) con las mismas 12 preguntas: PDF a columnas, girados, con
tildes sueltas o sin espacios; Word con controles de contenido, en modo estricto, maquetados con tablas; TXT en otras
codificaciones; respuestas marcadas con casillas u óvalos; imágenes que tienen que llegar a SU pregunta; emparejamientos
dentro de una hoja a columnas; y archivos con la terminación cambiada. La IA se simula: sin red ni clave.
"""

import io
import re
import sys
import unicodedata

from banco_lectura import (CON_IMAGEN, EXAMEN, LETRAS, LETTER, cambiar_partes, canvas, casilla, casilla_heredada,
                           casilla_wingdings, convertir, fallos_de_lectura, leer_figura, limpio, negrita, ovalo, payload, pdf,
                           pdf_con_imagenes, respuestas, sin_espacios, sombra, tilde_suelta, txt, word, word_a_columnas,
                           word_con_imagenes, word_document2, word_en_controles, word_estricto)
from fastapi import HTTPException

fallas = 0


def check(nombre, ok, detalle=""):
    global fallas
    fallas += not ok
    print(f"  [{'ok ' if ok else 'MAL'}] {nombre}" + (f" → {detalle}" if not ok else ""))


def se_lee(nombre, raw, archivo, esperadas=None):
    r, texto = convertir(raw, archivo)
    fallos, resp = fallos_de_lectura(texto), respuestas(r)
    check(nombre, not fallos and resp[1] == 0 and (esperadas is None or resp[0] == esperadas), f"{fallos[:6]} respuestas {resp}")


print("PDF: todo llega, en el orden en que se lee")
for columnas in (1, 2, 3):
    se_lee(f"{columnas} columna(s)", pdf(columnas=columnas), "a.pdf")
se_lee("2 columnas muy juntas", pdf(columnas=2, gap=10), "a.pdf")
se_lee("2 columnas con encabezado y pie", pdf(columnas=2, encabezado="Universidad de Ejemplo · Parcial 1"), "a.pdf")
for forma in (sombra, sin_espacios, tilde_suelta):
    se_lee(forma.__name__, pdf(forma), "a.pdf")
    se_lee(forma.__name__ + ", 2 columnas", pdf(forma, 2), "a.pdf")
for grados in (90, 180, 270):
    se_lee(f"hoja girada {grados}°", pdf(girar=grados), "a.pdf")
se_lee("la correcta en negrita, 2 columnas", pdf(negrita, 2), "a.pdf", 12)
se_lee("la correcta con un óvalo", pdf(ovalo), "a.pdf", 12)

print("Word: tablas, controles y variantes del formato")
se_lee("celdas en controles de contenido", word_en_controles(), "a.docx")
se_lee("filas en controles de contenido", word_en_controles(fila=True), "a.docx")
se_lee("Word estricto", word_estricto(), "a.docx")
se_lee("document2.xml", word_document2(), "a.docx")
se_lee("hoja a columnas hecha con una tabla", word_a_columnas(), "a.docx", 12)
for forma in (casilla, casilla_heredada, casilla_wingdings):
    se_lee(forma.__name__, word(forma), "a.docx", 12)

print("TXT: codificaciones y casillas")
t = txt()
for nombre, raw in {"UTF-16 sin BOM": t.encode("utf-16-le"), "Windows": t.encode("cp1252"), "Mac": t.encode("mac_roman"),
                    "DOS": t.encode("cp850", "replace"), "UTF-8 con un byte malo": t.encode() + b"\xff",
                    "UTF-8 leído como Windows": t.encode().decode("cp1252", "replace").encode(),
                    "tildes separadas": unicodedata.normalize("NFD", t).encode(), "espacios de no separación":
                    t.replace(" ", "\u00a0").encode(), "solo CR": t.replace("\n", "\r").encode()}.items():
    if nombre == "DOS":
        r, texto = convertir(raw, "a.txt")
        check(nombre, len([f for f in fallos_de_lectura(texto) if f != "10"]) == 0, fallos_de_lectura(texto))     # «» no existe en DOS
    else:
        se_lee(nombre, raw, "a.txt")
FORMAS = {"☒ a)": lambda l, o, b: ("☒ " if b else "☐ ") + f"{l}) {o}", "[x] sin letra": lambda l, o, b: ("[x] " if b else "[ ] ") + o,
          "a) ●": lambda l, o, b: f"{l}) " + ("● " if b else "○ ") + o, "detrás (X)": lambda l, o, b: f"{l}) {o} " + ("(X)" if b else "( )")}
for nombre, f in FORMAS.items():
    se_lee(nombre, txt(f).encode(), "a.txt", 12)
for nombre, f in {"casillas todas vacías": lambda l, o, b: f"☐ {l}) {o}", "viñetas ●": lambda l, o, b: f"● {o}",
                  "todas llenas": lambda l, o, b: f"■ {l}) {o}"}.items():
    check(f"trampa: {nombre}", respuestas(convertir(txt(f).encode(), "a.txt")[0]) == (0, 0, 12))
funciones = [(f"¿Qué instrucción número {i} imprime en la consola?", ["print()", "f(x)", "input()", "[]"], 1) for i in range(1, 5)]
r, _ = convertir(txt(examen=funciones).encode(), "a.txt", payload(funciones))
check("trampa: «print()» no es una casilla", list(r["questions"][0]["data"]["options"].values()) == funciones[0][1])

print("Cada imagen llega a su pregunta")


def imagenes(nombre, raw, archivo):
    r, _ = convertir(raw, archivo)
    llegan = {q["num"]: [leer_figura(im["b64"]) for im in q["data"].get("images", [])] for q in r["questions"]}
    check(nombre, all(llegan.get(i, []) == ([i] if i in CON_IMAGEN else []) for i in range(1, 13)), llegan)


for donde in ("bajo el enunciado", "tras las opciones", "al lado", "encima"):
    imagenes(f"PDF, {donde}", pdf_con_imagenes(1, donde), "a.pdf")
    imagenes(f"PDF a 2 columnas, {donde}", pdf_con_imagenes(2, donde), "a.pdf")
for donde in ("bajo el enunciado", "tras las opciones", "encima", "una pregunta por fila"):
    imagenes(f"Word, {donde}", word_con_imagenes(donde), "a.docx")

imagenes("Word, encima y pequeñas (la primera no es un logo)", word_con_imagenes("encima", 5), "a.docx")

print("Emparejamientos dentro de una hoja a columnas")
A, B = ["Newton", "Julio", "Vatio", "Pascal", "Hercio"], ["Presión", "Fuerza", "Frecuencia", "Energía", "Potencia"]


def pareo(lineas):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=LETTER)
    for col, bloque in enumerate((EXAMEN[:3], EXAMEN[4:9])):
        x, y = 50 + col * 268, 720
        for i, (e, ops, _c) in enumerate(bloque, 1 if col == 0 else 5):
            for r in [f"{i}. " + e[:45], e[45:92], e[92:]]:
                if r.strip():
                    c.setFont("Helvetica", 9)
                    c.drawString(x, y, r)
                    y -= 12
            for j, o in enumerate(ops):
                c.drawString(x + 10, y, f"{LETRAS[j]}) {o[:40]}")
                y -= 12
            y -= 6
        if col == 0:
            c.drawString(x, y, "4. Relacione cada unidad con su magnitud.")
            y -= 14
            filas = [("Columna A", "Columna B")] + [(f"{k + 1}. {a}", f"{LETRAS[k]}. {b_}") for k, (a, b_) in enumerate(zip(A, B))]
            for k, (a, b_) in enumerate(filas):
                c.drawString(x + 3, y, a)
                c.drawString(x + 110, y, b_)
                if lineas:
                    c.grid([x, x + 105, x + 220], [y + 9, y - 3])
                y -= 12
    c.save()
    return b.getvalue()


for lineas in (True, False):
    _, texto = convertir(pareo(lineas), "a.pdf")
    plano = limpio(texto)
    lugares = [plano.find(f"{k + 1}. {a}") for k, a in enumerate(A)] + [plano.find(f"{LETRAS[k]}. {b}") for k, b in enumerate(B)]
    desde, hasta = plano.find("4. Relacione"), plano.find("5. ¿En qué")
    check(f"{'con' if lineas else 'sin'} líneas: sus filas van juntas, en su pregunta", all(desde < p < hasta for p in lugares), plano[desde:desde + 260])
    if lineas:
        check("los bordes de la tabla no subrayan", "⟦subrayado⟧" not in texto, re.findall(r"⟦subrayado⟧[^⟦]*", texto)[:4])

print("Word: lo que antes se perdía sin aviso")
nota = ('<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:footnote w:id="1"><w:p><w:r>'
        "<w:t>Considere g = 9,8 m/s².</w:t></w:r></w:p></w:footnote></w:footnotes>")
marca = "sistema solar?</w:t></w:r>"
_, texto = convertir(cambiar_partes(word(), lambda n, x: x.replace(marca.encode(), (marca + '<w:r><w:footnoteReference w:id="1"/></w:r>').encode())
                                    if n == "word/document.xml" else x, nuevas={"word/footnotes.xml": nota}), "a.docx")
check("una nota al pie", "[Nota al pie: Considere g = 9,8 m/s².]" in texto, texto[:200])
rota = cambiar_partes(word_con_imagenes("bajo el enunciado"), lambda n, x: b"\x01\x00\x00\x00" + bytes(400) if n.endswith("image1.png") else x)
check("una imagen que no se puede abrir se dice", "no se pudo leer" in (convertir(rota, "a.docx")[0]["completeness_notice"] or ""))
check("sin imágenes rotas no hay aviso", not convertir(word(), "a.docx")[0]["completeness_notice"])

print("Archivos con la terminación cambiada: se dice qué son")


def rechaza(nombre, raw, archivo, *dice):
    try:
        convertir(raw, archivo)
        check(nombre, False, "se convirtió")
    except HTTPException as e:
        check(nombre, e.status_code == 422 and all(d in str(e.detail) for d in dice), e.detail)


rechaza("PDF guardado como .txt", pdf(), "a.txt", "es un PDF", ".pdf")
rechaza("Word guardado como .txt", word(), "a.txt", "documento de Word", ".docx")
rechaza("Word guardado como .pdf", word(), "a.pdf", "documento de Word")
rechaza("texto guardado como .docx", t.encode(), "a.docx", "texto sin formato", ".txt")
rechaza("RTF guardado como .docx", (r"{\rtf1\ansi " + "hola " * 50 + "}").encode(), "a.docx", "RTF")
rechaza("imagen guardada como .pdf", b"\x89PNG\r\n\x1a\n" + bytes(300), "a.pdf", "una imagen")
rechaza("PDF cortado", pdf()[:900], "a.pdf", "dañado")
rechaza("Word antiguo", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(900), "a.docx", ".doc antiguo")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
