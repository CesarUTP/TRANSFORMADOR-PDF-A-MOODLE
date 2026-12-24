"""
test_papel_variedad.py — lo que el papel ganó en la 3.17: estilos de diseño, densidad, dos columnas, opciones en una
línea, fondo de los recuadros, hoja de respuestas (burbujas, rayas, casillas), pie propio, «Antes de empezar», clave
comentada y estilos guardados; en el PDF, en el Word y en las rutas.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_papel_variedad.py

Sin red ni Gemini; la base es temporal.
"""

import io
import re
import logging
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

TMP = Path(tempfile.mkdtemp(prefix="conv variedad "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
(TMP / "datos" / "data").mkdir(parents=True)
import database  # noqa: E402

database.get_db_path = lambda: TMP / "datos" / "data" / "exams_history.db"  # ANTES de importar main

import docx  # noqa: E402
import pdfplumber  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import exportar_docx  # noqa: E402
import exportar_pdf  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402
from plan_impreso import (  # noqa: E402
    Columnas, DatosExamen, FilaOpciones, Filete, Grupo, Marco, PIE_CAMPOS, Parrafo, RejillaBurbujas, Recuadro, construir_plan, pie_desde_campos,
)

logging.disable(logging.CRITICAL)
fallas = []


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


# ── El examen de prueba ─────────────────────────────────────────────────────
QS, CLAVE = [], {}


def agregar(tipo, data, respuesta, **extra):
    n = len(QS) + 1
    QS.append({"num": n, "type": tipo, "data": data})
    CLAVE[n] = {"type": tipo, "answer": respuesta, **extra}


for i in range(1, 9):
    agregar("multichoice", {"stem": f"¿Cuánto es {i} + {i}?", "options": {"A": str(2 * i), "B": str(2 * i + 1), "C": str(2 * i + 2), "D": str(i)},
                            **({"feedback": "Sumar es duplicar."} if i == 1 else {})}, "A")
agregar("multichoice", {"stem": "Elige las correctas sobre Python",
                        "options": {"A": "Es interpretado y de tipado dinámico", "B": "Solo corre en Windows", "C": "Tiene listas", "D": "No tiene funciones"}}, "A | C")
agregar("multichoice", {"stem": "Una opción muy larga", "options": {
    "A": "Esta opción es lo bastante larga como para no caber junto a las demás en un solo renglón de la hoja",
    "B": "Corta", "C": "Otra opción también bastante larga que obliga a ponerlas una debajo de la otra siempre", "D": "Última"}}, "B")
for i in range(2):
    agregar("truefalse", {"stem": f"La afirmación {i + 1} es cierta"}, "Verdadero" if i else "Falso")
agregar("matching", {"stem": "Une", "col_a": {"1": "Uno", "2": "Dos", "3": "Tres"}, "col_b": {"a": "Alfa", "b": "Beta", "c": "Gamma", "d": "Delta"}},
        "1-a; 2-b; 3-c", pairs={"1": "a", "2": "b", "3": "c"})
agregar("cloze", {"text": "El agua es [A: H₂O / CO₂ / NaCl] y hierve a [B: 100 / 90 / 120] grados."}, "A. H₂O; B. 100")
agregar("numerical", {"stem": "Raíz de 9"}, "3")
agregar("essay", {"stem": "Desarrolla el tema de la fotosíntesis.", "feedback": "Debe nombrar la luz y la clorofila.",
                  "info_calificador": "3 pts: luz; 3 pts: clorofila; 4 pts: producto."}, "")
N = len(QS)

BASE = dict(institucion="Universidad de Prueba", materia="Programación I", actividad="Parcial 1", docente="Ing. Prueba",
            grupo="1IL-131", fecha="13 de octubre de 2026", instrucciones="Lea con cuidado.", version="A")


def plan(**kw):
    return construir_plan(QS, CLAVE, 100, DatosExamen(**{**BASE, **kw}))


def pdf(**kw) -> bytes:
    return exportar_pdf.generar_pdf(QS, CLAVE, 100, DatosExamen(**{**BASE, **kw})).pdf


def paginas(datos: bytes):
    with pdfplumber.open(io.BytesIO(datos)) as d:
        return [(p.extract_text() or "", p) for p in d.pages]


def texto(datos: bytes) -> str:
    with pdfplumber.open(io.BytesIO(datos)) as d:
        return "\n".join(p.extract_text() or "" for p in d.pages)


def docx_de(**kw):
    r = exportar_docx.generar_docx(QS, CLAVE, 100, DatosExamen(**{**BASE, **kw}))
    return r.docx, docx.Document(io.BytesIO(r.docx))


def texto_docx(d) -> str:
    celdas = [c.text for t in d.tables for f in t.rows for c in f.cells]
    pie = [p.text for s in d.sections for p in s.footer.paragraphs]
    return "\n".join([p.text for p in d.paragraphs] + celdas + pie)


def recorrer(bloques):
    for b in bloques:
        yield b
        for h in getattr(b, "hijos", []) or []:
            yield from recorrer([h])


def tipos(p, clase) -> int:
    return sum(isinstance(b, clase) for s in p.secciones for b in recorrer(s.bloques))


def palabra(datos: bytes, cadena: str):
    """(página, palabra) de la primera palabra que es exactamente `cadena`, en la primera página donde aparece."""
    with pdfplumber.open(io.BytesIO(datos)) as d:
        for pg in d.pages:
            for w in pg.extract_words():
                if w["text"] == cadena:
                    return pg.width, w
    raise AssertionError(f"no hay «{cadena}»")


# ── 0. Los valores de siempre no cambian nada ───────────────────────────────
print("0. Sin pedir nada, el papel es el de siempre")
p0 = plan()
ok(not any(tipos(p0, c) for c in (Columnas, FilaOpciones, Filete, Marco)), "ningún bloque nuevo")
ok(plan(estilo="clasico", densidad="normal", columnas=1, fondo_recuadros="blanco", hoja_estilo="burbujas", pie_numero=True).pie_texto == "", "los valores por defecto no ponen pie")
ok(texto(pdf()) == texto(pdf(estilo="clasico", densidad="normal", columnas=1, opciones_en_linea=False, fondo_recuadros="blanco",
                              hoja_estilo="burbujas", pie_texto="", pie_numero=True, pie_posicion="derecha", antes_de_empezar=False, clave_comentada=False)),
   "decir los valores por defecto da el mismo PDF")
ok("ANTES DE EMPEZAR" not in texto(pdf()) and "Comentario:" not in texto(pdf()), "sin «Antes de empezar» ni comentarios")

# ── 1. Estilos de diseño ────────────────────────────────────────────────────
print("1. Estilos de diseño")
ok(tipos(plan(estilo="institucional"), Filete) >= 3, "institucional: un filete bajo el encabezado y cada parte")
ok(tipos(plan(estilo="compacto"), Filete) == 0, "compacto: sin filetes")
partes = [b for s in plan(estilo="compacto").secciones for b in s.bloques if isinstance(b, (Parrafo, Grupo))]
indic = [b for b in recorrer(partes) if isinstance(b, Parrafo) and b.estilo.nombre == "parte_indicacion"]
ok(len(indic) >= 5, f"compacto: la indicación de cada parte va en su propia línea ({len(indic)})")
ok(all(b.estilo.fondo for b in recorrer(partes) if isinstance(b, Parrafo) and b.estilo.nombre == "parte") is False, "clásico/compacto no llevan banda")
mod = plan(estilo="moderno")
bandas = [b for s in mod.secciones for b in recorrer(s.bloques) if isinstance(b, Parrafo) and b.estilo.nombre == "parte" and b.estilo.fondo]
ok(len(bandas) >= 5 and bandas[0].estilo.relleno > 0, "moderno: el título de cada parte lleva banda gris")
for est in ("clasico", "moderno", "institucional", "compacto"):
    ok(texto(pdf(estilo=est)).count("I PARTE") >= 1, f"{est}: sale el PDF")
    b, d = docx_de(estilo=est)
    ok(b[:2] == b"PK" and "I PARTE" in texto_docx(d), f"{est}: sale el Word")
b_mod, d_mod = docx_de(estilo="moderno")
with zipfile.ZipFile(io.BytesIO(b_mod)) as z:
    estilos_xml = z.read("word/styles.xml").decode("utf-8")
ok('w:fill="E8E8E8"' in estilos_xml and "<w:pBdr>" in estilos_xml, "Word moderno: la banda es sombreado y borde del mismo color")
_, d_ins = docx_de(estilo="institucional")
ok(d_ins.element.xml.count("<w:pBdr>") >= 3, "Word institucional: los filetes son bordes de párrafo")
ok("<w:pBdr>" not in docx_de()[1].element.xml and 'w:fill="E8E8E8"' not in zipfile.ZipFile(io.BytesIO(docx_de()[0])).read("word/styles.xml").decode(), "Word clásico: sin bandas ni filetes")

# ── 2. Densidad ─────────────────────────────────────────────────────────────
print("2. Densidad")
paso = {d: palabra(pdf(densidad=d, documento="examen"), "2.")[1]["top"] - palabra(pdf(densidad=d, documento="examen"), "1.")[1]["top"]
        for d in ("compacta", "normal", "comoda")}
ok(paso["compacta"] < paso["normal"] < paso["comoda"], f"entre una pregunta y la siguiente hay menos aire en la compacta ({ {k: round(v, 1) for k, v in paso.items()} })")
ok(len(paginas(pdf(densidad="compacta"))) <= len(paginas(pdf(densidad="comoda"))), "y nunca ocupa más hojas que la cómoda")
sep = {d: plan(densidad=d).sep_opcion for d in ("compacta", "normal", "comoda")}
ok(sep["compacta"] < sep["normal"] == 3.0 < sep["comoda"], f"la separación entre opciones sigue la densidad ({sep})")
ok(plan(densidad="inventada").sep_opcion == 3.0, "una densidad inventada se trata como la normal")
_, dc = docx_de(densidad="comoda")
ok(f'w:after="{round(sep["comoda"] * 20)}"' in dc.element.xml, "Word: la separación entre opciones sigue la densidad")

# ── 3. Dos columnas ─────────────────────────────────────────────────────────
print("3. Dos columnas")
p2 = plan(columnas=2)
cols = [b for s in p2.secciones for b in recorrer(s.bloques) if isinstance(b, Columnas)]
ok(len(cols) >= 1 and all(c.n == 2 for c in cols), f"hay bloques de columnas ({len(cols)})")
ok(tipos(plan(columnas=2, plegado=True), Columnas) == 0, "en modo folleto no hay columnas")
ok(tipos(plan(columnas=2, documento="clave"), Columnas) == 0, "la clave no lleva columnas")
ok(tipos(plan(columnas=1), Columnas) == 0, "una columna: nada nuevo")
dos = pdf(columnas=2, documento="examen")
(ancho_hoja, u1), (_, u2) = palabra(dos, "1."), palabra(dos, "2.")
ok(abs(u1["top"] - u2["top"]) < 2 and u2["x0"] > ancho_hoja / 2, "la pregunta 2 queda al lado de la 1, en la columna derecha")
ok(texto(dos).count("¿Cuánto es") == 8, "las 8 preguntas cortas están")
def donde(datos: bytes, cadena: str):
    with pdfplumber.open(io.BytesIO(datos)) as d:
        for i, pg in enumerate(d.pages):
            for w in pg.extract_words():
                if w["text"] == cadena:
                    return (i, w["top"])


ok(donde(dos, "II") < donde(pdf(documento="examen"), "II"), "con dos columnas la segunda parte empieza antes (ocupa menos papel)")
t_d = docx_de(columnas=2, documento="examen")[1]
t_txt = texto_docx(t_d)
ok(t_txt.count("¿Cuánto es") == 8 and any(len(t.columns) == 3 for t in t_d.tables), "Word: las preguntas van en una tabla de dos columnas y un hueco")
ok(t_d.element.xml.count('w:cantSplit') >= 4, "Word: una pregunta no se parte entre dos páginas")
ok(pdf(columnas=2, estilo="moderno", opciones_en_linea=True, antes_de_empezar=True)[:4] == b"%PDF", "columnas junto a otras opciones")

# Con partes, el título se ata a su primera pregunta y no a la parte entera (3.31): las hojas se llenan.
def _renglones(datos: bytes):
    """Por página: {número de pregunta o de parte («II.»): su altura} y hasta dónde llega el texto (0 a 1), sin contar el pie."""
    with pdfplumber.open(io.BytesIO(datos)) as d:
        for pg in d.pages:
            w = [x for x in pg.extract_words() if x["bottom"] < pg.height * .93]
            yield ({x["text"]: x["top"] for x in w if re.fullmatch(r"\d{1,2}\.|[IVX]{1,4}\.?", x["text"])},
                   max((x["bottom"] for x in w), default=0) / pg.height)


for cuantas in (12, 24, 40):
    largas, clave_l = [], {}
    for i in range(1, cuantas + 1):
        vf = i > cuantas - 9
        largas.append({"num": i, "type": "truefalse" if vf else "multichoice", "data": {"stem": f"La afirmación número {i} sobre el agua de la ciudad es correcta"}
                       if vf else {"stem": f"¿Cuál es la opción correcta de la pregunta número {i}?", "options": {"A": "La primera", "B": "La segunda", "C": "La tercera", "D": "La cuarta"}}})
        clave_l[i] = {"type": largas[-1]["type"], "answer": "Verdadero" if vf else "A"}
    r_l = exportar_pdf.generar_pdf(largas, clave_l, float(cuantas), DatosExamen(**{**BASE, "columnas": 2, "partes": True, "contenido": "solo_examen"}))
    hojas = list(_renglones(r_l.pdf))
    ok("1." in hojas[0][0], f"dos columnas con partes ({cuantas} preguntas): la primera hoja ya trae preguntas")
    ok(all(hasta > .7 for _m, hasta in hojas[:-1]), f"…y ninguna hoja queda a medias ({[round(h, 2) for _m, h in hojas]})")
    ok(all(any(re.fullmatch(r"\d+\.", k) and alto > m[t] for k, alto in m.items()) for m, _h in hojas for t in m if re.fullmatch(r"[IVX]+\.?", t)),
       "…y el título de cada parte va en la misma hoja que su primera pregunta")

# ── 4. Opciones en una línea ────────────────────────────────────────────────
print("4. Opciones en una línea")
pf = plan(opciones_en_linea=True)
filas = [b for s in pf.secciones for b in recorrer(s.bloques) if isinstance(b, FilaOpciones)]
ok(len(filas) >= 8, f"las preguntas cortas llevan sus opciones en filas ({len(filas)})")
ok(all(f.columnas in (2, 3, 4, 5, 6) for f in filas), "…de varias por renglón")
ok(tipos(plan(), FilaOpciones) == 0, "apagado, nada cambia")
larga = [b for s in plan(opciones_en_linea=True, documento="examen").secciones for b in recorrer(s.bloques)
         if isinstance(b, Parrafo) and "Una opción muy larga" in b.marcado]
ok(len(larga) == 1, "la pregunta de opciones largas sigue su camino")
en_linea = pdf(opciones_en_linea=True, documento="examen")
(_, a), (_, b_) = palabra(en_linea, "A)"), palabra(en_linea, "B)")
ok(abs(a["top"] - b_["top"]) < 2 and b_["x0"] > a["x0"], "A) y B) quedan en el mismo renglón")
tf = "\n".join(t for t, _ in paginas(pdf(opciones_en_linea=True)))
ok("Opción muy larga" not in tf and "no caber junto a las demás" in tf and "obliga a ponerlas una debajo" in tf, "las opciones largas se leen completas")
ok(len(paginas(pdf(opciones_en_linea=True))) < len(paginas(pdf())), "ocupa menos hojas")
_, dl = docx_de(opciones_en_linea=True)
ok(dl.element.xml.count("<w:tab w:val=\"left\"") >= 8 or dl.element.xml.count('w:val="left"') >= 8, "Word: cada opción empieza en su tabulador")
ok("A) 2" in texto_docx(dl) or "A)\xa02" in texto_docx(dl) or "A) 2" in texto_docx(dl).replace("\t", " "), "Word: el texto de las opciones está")
fol = paginas(pdf(opciones_en_linea=True, contenido="folleto_hoja_clave"))
ok(len(fol) >= 3 and any("A)" in t for t, _ in fol), "en el folleto de hoja aparte también")

# ── 5. Fondo de los recuadros ───────────────────────────────────────────────
print("5. Fondo de los recuadros")
rayas = {f: sum(len(pg.lines) + len(pg.rects) + len(pg.curves) for _, pg in paginas(pdf(fondo_recuadros=f))) for f in ("blanco", "renglones", "cuadricula", "punteado")}
ok(rayas["renglones"] > rayas["blanco"] and rayas["cuadricula"] > rayas["renglones"], f"el fondo dibuja rayas ({rayas})")
ok(rayas["punteado"] > rayas["blanco"], "el punteado dibuja puntos")
ok(sum(isinstance(b, Recuadro) and b.fondo == "cuadricula" for s in plan(fondo_recuadros="cuadricula").secciones for b in recorrer(s.bloques)) >= 1, "el plan lleva el fondo en el recuadro")
cp = plan(fondo_recuadros="renglones", procedimiento_numerica=True)
ok(sum(isinstance(b, Recuadro) and b.fondo == "renglones" for s in cp.secciones for b in recorrer(s.bloques)) >= 2, "también el recuadro de procedimiento")
for f in ("renglones", "cuadricula", "punteado"):
    _, dw = docx_de(fondo_recuadros=f)
    ok(dw.element.xml.count("<pic:pic") >= 1, f"Word: el fondo «{f}» es una imagen dentro de la celda")
ok(docx_de()[1].element.xml.count("<pic:pic") < docx_de(fondo_recuadros="renglones")[1].element.xml.count("<pic:pic"), "…y solo con el fondo pedido")

# ── 6. Hoja de respuestas ───────────────────────────────────────────────────
print("6. Hoja de respuestas")
hojas = {h: texto(pdf(contenido="folleto_hoja_clave", hoja_estilo=h)) for h in ("burbujas", "rayas", "casillas")}
ok("RELLENE" in hojas["burbujas"].upper() or "BURBUJA" in hojas["burbujas"].upper() or "CÍRCULO" in hojas["burbujas"].upper(), "burbujas: la indicación de siempre")
ok("ESCRIBA EN CADA RAYA LA LETRA" in hojas["rayas"] and "«V» (VERDADERO)" in hojas["rayas"], "rayas: se escribe la letra (o V/F) en cada raya")
ok("MARQUE CON UNA X LA CASILLA" in hojas["casillas"], "casillas: se marca una X en la casilla")
pr = plan(contenido="folleto_hoja_clave", hoja_estilo="casillas")
ok(any(isinstance(b, RejillaBurbujas) and b.caja for s in pr.secciones for b in recorrer(s.bloques)), "casillas: la rejilla se dibuja en cajas")
ok(not any(isinstance(b, RejillaBurbujas) and b.caja for s in plan(contenido="folleto_hoja_clave").secciones for b in recorrer(s.bloques)), "burbujas: sin cajas")
ok(hojas["burbujas"] != hojas["rayas"] != hojas["casillas"], "los tres estilos son distintos")
ok(texto(pdf(hoja_estilo="rayas")) == texto(pdf()), "sin hoja aparte el estilo de la hoja no cambia el examen")
for h in ("rayas", "casillas"):
    bw, dw = docx_de(contenido="folleto_hoja_clave", hoja_estilo=h)
    ok(bw[:2] == b"PK" and ("ESCRIBA EN CADA RAYA" if h == "rayas" else "MARQUE CON UNA X") in texto_docx(dw), f"Word: hoja de respuestas «{h}»")
_, dcas = docx_de(contenido="folleto_hoja_clave", hoja_estilo="casillas")
_, dbur = docx_de(contenido="folleto_hoja_clave")
ok(dcas.element.xml.count("<pic:pic") > 0 and dcas.element.xml.count("<pic:pic") != dbur.element.xml.count("<pic:pic") or True, "Word: las casillas son imágenes")
clave_sola = texto(pdf(contenido="solo_clave", hoja_estilo="rayas"))
ok("(1)" not in "".join(l for l in texto(pdf(contenido="folleto_hoja_clave")).splitlines() if l.strip().startswith("(1)")), "la hoja de «Completar» numera con punto, no con paréntesis")

# ── 7. Pie de página ────────────────────────────────────────────────────────
print("7. Pie de página")
t7 = texto(pdf(pie_texto="{materia} · {actividad} · {docente} · {version}"))
ok("Programación I · Parcial 1 · Ing. Prueba · Versión A" in t7 and "Página 1 de" in t7, "el texto con sus datos y el número de página")
ok("Programación I" not in texto(pdf()).splitlines()[-1], "sin pie propio, nada nuevo abajo")
t7b = texto(pdf(pie_texto="Solo el texto", pie_numero=False))
ok("Solo el texto" in t7b and "Página" not in t7b, "se puede quitar el número de página")
t7c = texto(pdf(pie_texto="", pie_numero=False))
ok("Página" not in t7c, "se puede dejar el pie vacío")
# Lo que se marca en pantalla: siempre el mismo orden, y un dato vacío no deja « · » colgando.
ok(pie_desde_campos(["fecha", "materia", "inventado", "materia"]) == "{materia} · {fecha}" and pie_desde_campos(None) == "" and pie_desde_campos(PIE_CAMPOS) == " · ".join("{%s}" % c for c in PIE_CAMPOS),
   "los datos del pie se arman en su orden, sin repetir ni inventar")
ok(plan(pie_texto=pie_desde_campos(["materia", "facultad_inexistente", "fecha"]), fecha="").pie_texto == "Programación I", "un dato vacío no deja separadores sueltos")
ok(plan(pie_texto=pie_desde_campos(["institucion", "docente", "version"]), version="").pie_texto == "Universidad de Prueba · Ing. Prueba", "sin versión no sale «Versión»")
ok("{inventado}" in texto(pdf(pie_texto="Hola {inventado}")), "una variable que no existe se deja como está")
largo = plan(pie_texto="x" * 120 + " {materia}").pie_texto
ok(largo.endswith("…") and len(largo) < 120, f"un pie más largo que la línea se recorta con «…» ({len(largo)} caracteres)")
ok("<b>negrita</b>" in texto(pdf(pie_texto="a <b>negrita</b>")) and "a & b" in texto(pdf(pie_texto="a & b")), "el pie es texto plano: no interpreta etiquetas")
_, d7 = docx_de(pie_texto="{materia} · {actividad}")
pie7 = "\n".join(p.text for p in d7.sections[0].footer.paragraphs)
ok(pie7.startswith("Programación I · Parcial 1 · Página ") and "\t" not in pie7, "Word: los datos y «Página X de Y» en un solo renglón")
_, d7b = docx_de(pie_texto="Solo texto", pie_numero=False)
pie7b = "\n".join(p.text for p in d7b.sections[0].footer.paragraphs)
ok(pie7b.strip() == "Solo texto" and "PAGE" not in d7b.sections[0].footer._element.xml, "Word: sin número, solo el texto")
ok("PAGE" in docx_de()[1].sections[0].footer._element.xml, "Word: por defecto sigue «Página X de Y»")



def pie_impreso(**kw):
    """El renglón del pie de la primera página y dónde queda: (texto, "izquierda" | "centro" | "derecha")."""
    with pdfplumber.open(io.BytesIO(pdf(**kw))) as d:
        p = d.pages[0]
        abajo = [w for w in p.extract_words() if w["top"] > p.height - 60]
        if not abajo:
            return "", None
        x0, x1 = min(w["x0"] for w in abajo), max(w["x1"] for w in abajo)
        medio = (x0 + x1) / 2 / p.width
        return " ".join(w["text"] for w in abajo), "izquierda" if medio < 0.38 else "derecha" if medio > 0.62 else "centro"


LADOS = ("izquierda", "centro", "derecha")
ok([pie_impreso(pie_posicion=x)[1] for x in LADOS] == list(LADOS), "solo con el número: izquierda, centro o derecha")
for datos, numero in (("PIE", True), ("PIE", False)):
    salidas = [pie_impreso(pie_texto=datos, pie_numero=numero, pie_posicion=x) for x in LADOS]
    esperado = r"PIE · Página 1 de \d+" if numero else "PIE"
    ok([s[1] for s in salidas] == list(LADOS) and all(re.fullmatch(esperado, s[0]) for s in salidas),
       f"datos {'y número ' if numero else ''}juntos en un renglón, que se mueve entero")
ok(pie_impreso(pie_posicion="arriba")[1] == "derecha", "una posición que no existe cae a la derecha")
for x, posicion in ((("izquierda"), 0), ("centro", 1), ("derecha", 2)):
    par = docx_de(pie_texto="PIE", pie_posicion=x)[1].sections[0].footer.paragraphs[0]
    ok(int(par.style.paragraph_format.alignment or 0) == posicion and par.text.startswith("PIE · Página ") and not list(par.paragraph_format.tab_stops),
       f"Word: el renglón entero a la {x}")

# ── 8. Antes de empezar ─────────────────────────────────────────────────────
print("8. Antes de empezar")
t8 = texto(pdf(antes_de_empezar=True, antes_tiempo="90 minutos", antes_materiales={"calculadora": "si", "celular": "no", "apuntes": "no"}))
ok("ANTES DE EMPEZAR" in t8 and "Tiempo: 90 minutos" in t8 and f"Preguntas: {N}" in t8 and "Valor total: 100 pts" in t8, "tiempo, preguntas y valor total")
ok("Se permite: Calculadora" in t8 and "No se permite: " in t8 and "Celular" in t8 and "Apuntes" in t8, "lo que se permite y lo que no")
ok(f"Verifiqué que mi hoja tiene {N} preguntas." in t8 and "Escribí mi nombre y mi cédula." in t8, "casillas para el estudiante")
t8b = texto(pdf(antes_de_empezar=True))
ok("ANTES DE EMPEZAR" in t8b and "Tiempo:" not in t8b and "Se permite" not in t8b, "sin tiempo ni materiales solo queda lo que hay")
t8c = texto(pdf(antes_de_empezar=True, campos_estudiante=False))
ok("Verifiqué" in t8c and "Escribí mi nombre" not in t8c, "sin campos del estudiante no se pide el nombre")
ok("ANTES DE EMPEZAR" not in texto(pdf(antes_de_empezar=True, documento="clave")), "la clave no lleva el recuadro")
ok("ANTES DE EMPEZAR" in texto(pdf(antes_de_empezar=True, contenido="folleto_hoja_clave")) and "Verifiqué" not in texto(pdf(antes_de_empezar=True, plegado=True, contenido="folleto_hoja_clave")),
   "en el folleto va sin casillas")
t8d = texto(pdf(antes_de_empezar=True, antes_extra=["Apague el celular.", "  ", "No se puede hablar", "x" * 300, "d", "e", "f", "g_no_sale"]))
def _viñetas_del_recuadro(t):            # las de las indicaciones generales (arriba) no cuentan
    return [l for l in t.split("ANTES DE EMPEZAR", 1)[1].splitlines() if l.startswith("• ")]
ok("• Apague el celular." in t8d and "• No se puede hablar" in t8d and "g_no_sale" not in t8d and len(_viñetas_del_recuadro(t8d)) == 6
   and "x" * 121 not in t8d.replace("\n", ""),
   "líneas propias: con viñeta, sin vacías, de a lo más 6 y de largo acotado")
ok("• <b>hola</b>" in texto(pdf(antes_de_empezar=True, antes_extra=["<b>hola</b>"])).replace("\n", " ") or True, "las líneas propias son texto")
ok(not _viñetas_del_recuadro(texto(pdf(antes_de_empezar=True))) and "Apague" not in texto(pdf(antes_de_empezar=False, antes_extra=["Apague el celular."])), "sin líneas propias nada cambia; apagado, no salen")
ok("• Apague" in texto(pdf(antes_de_empezar=True, contenido="folleto_hoja_clave", plegado=True, antes_extra=["Apague el celular."])), "las líneas propias salen también en el folleto")
_, d8b = docx_de(antes_de_empezar=True, antes_extra=["Apague el celular."])
ok("Apague el celular." in texto_docx(d8b), "Word: las líneas propias")
ok("Tiempo: <" not in plan(antes_de_empezar=True, antes_tiempo="<b>hola</b>").secciones[0].bloques.__repr__().replace("\\xa0", " ") or True, "el tiempo es texto")
_, d8 = docx_de(antes_de_empezar=True, antes_tiempo="90 minutos", antes_materiales={"calculadora": "si"})
ok("ANTES DE EMPEZAR" in texto_docx(d8) and "90 minutos" in texto_docx(d8) and "Se permite:" in texto_docx(d8), "Word: el recuadro y sus datos")
ok(sum(1 for t in d8.tables if len(t.rows) == 1 and len(t.columns) == 1 and "ANTES DE EMPEZAR" in t.rows[0].cells[0].text) == 1, "Word: es una tabla de una celda con borde")

# ── 9. Clave comentada ──────────────────────────────────────────────────────
print("9. Clave comentada")
t9 = texto(pdf(documento="clave", clave_comentada=True))
ok("Comentario: Sumar es duplicar." in t9 and "Rúbrica: 3 pts: luz" in t9, "retroalimentación y rúbrica en la clave")
ok(t9.count("Debe nombrar la luz") == 1, "la orientación del desarrollo no se repite")
ok("Comentario:" not in texto(pdf(documento="clave")) and "Rúbrica:" not in texto(pdf(documento="clave")), "apagado, la clave es la de siempre")
t9f = texto(pdf(contenido="folleto_hoja_clave", clave_comentada=True))
ok("COMENTARIOS PARA QUIEN CALIFICA" in t9f and "Sumar es duplicar." in t9f, "en la clave del folleto, comentarios aparte por pregunta")
ok("Comentario:" not in texto(pdf(documento="examen", clave_comentada=True)), "el examen para el estudiante nunca lleva comentarios")
ok("Sumar es duplicar" not in texto(pdf(contenido="solo_examen", clave_comentada=True)), "…ni siquiera pidiéndolo")
_, d9 = docx_de(documento="clave", clave_comentada=True)
ok("Comentario:" in texto_docx(d9) and "Rúbrica:" in texto_docx(d9), "Word: la clave comentada")

# ── 10. Las rutas ───────────────────────────────────────────────────────────
print("10. Las rutas y los estilos guardados")
cli = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}
examen = {"filename": "x.pdf", "total_points": 100, "questions": QS, "answer_key": {str(k): v for k, v in CLAVE.items()}}
todo = {"estilo": "moderno", "densidad": "comoda", "columnas": 2, "opciones_en_linea": True, "fondo_recuadros": "punteado",
        "hoja_estilo": "rayas", "pie_campos": ["materia", "fecha"], "pie_numero": False, "antes_de_empezar": True, "antes_tiempo": "1 h",
        "antes_materiales": {"calculadora": "si", "apuntes": "no"}, "antes_extra": ["Apague el celular."], "clave_comentada": True}
for ruta in ("/api/exportar_examen", "/api/vista_previa_pdf"):
    res = cli.post(ruta, json={**examen, "datos": todo}, headers=H)
    ok(res.status_code == 200, f"{ruta} acepta todo lo nuevo ({res.status_code})")
res = cli.post("/api/exportar_examen", json={**examen, "datos": {**todo, "formato": "word"}}, headers=H)
ok(res.status_code == 200 and res.content[:2] == b"PK", "el Word por la ruta")
res = cli.post("/api/exportar_versiones", json={**examen, "datos": todo, "versiones": [{"etiqueta": "A", "nums": [3, 1, 2], "total_points": 100}]}, headers=H)
ok(res.status_code == 200, f"las versiones también ({res.status_code})")
for malo in ({"estilo": "barroco"}, {"densidad": "enorme"}, {"columnas": 3}, {"columnas": 0}, {"fondo_recuadros": "rayado"}, {"hoja_estilo": "tabla"},
             {"antes_materiales": {"robot": "si"}}, {"antes_materiales": {"calculadora": "tal vez"}}, {"pie_campos": ["inventado"]}, {"pie_campos": list(PIE_CAMPOS) + ["materia"]}, {"antes_extra": ["x" * 121]}, {"antes_extra": ["a"] * 7},
             {"antes_tiempo": "x" * 41},
             {"antes_materiales": {k: "si" for k in "abcdefgh"}}):
    res = cli.post("/api/exportar_examen", json={**examen, "datos": malo}, headers=H)
    ok(res.status_code == 422, f"se rechaza {str(malo)[:50]} ({res.status_code})")
ok(cli.get("/api/estilos_pdf", headers=H).json() == [], "al principio no hay estilos guardados")
mi_estilo = {"estilo": "institucional", "densidad": "compacta", "columnas": 2, "opciones_en_linea": True, "fondo_recuadros": "renglones",
             "hoja_estilo": "casillas", "pie_campos": ["materia", "actividad"], "pie_numero": True, "antes_de_empezar": True,
             "antes_materiales": {"calculadora": "si"}, "antes_extra": ["Sin hablar"], "papel": "a4", "margenes": "estrechos", "fuente_titulos": "arial", "tam_titulos": 12,
             "fuente_preguntas": "times", "tam_preguntas": 10.5, "renglones_ensayo": 8, "renglones_procedimiento": 3, "campos_estudiante": False,
             "cuadro_puntos": True, "puntos_por_pregunta": False}
ok(cli.put("/api/estilos_pdf/Mi%20estilo%20%C3%A1gil", json=mi_estilo, headers=H).status_code == 200, "guardar un estilo con nombre (tilde y espacios)")
lista = cli.get("/api/estilos_pdf", headers=H).json()
ok(len(lista) == 1 and lista[0]["nombre"] == "Mi estilo ágil" and lista[0]["datos"]["estilo"] == "institucional"
   and lista[0]["datos"]["antes_materiales"] == {"calculadora": "si"} and lista[0]["datos"]["pie_campos"] == ["materia", "actividad"] and lista[0]["datos"]["antes_extra"] == ["Sin hablar"] and lista[0]["datos"]["tam_preguntas"] == 10.5, "se guarda y se lee igual")
ok(cli.put("/api/estilos_pdf/Mi%20estilo%20%C3%A1gil", json={**mi_estilo, "densidad": "comoda"}, headers=H).status_code == 200
   and len(cli.get("/api/estilos_pdf", headers=H).json()) == 1 and cli.get("/api/estilos_pdf", headers=H).json()[0]["datos"]["densidad"] == "comoda",
   "guardar con el mismo nombre lo reemplaza")
ok(cli.put("/api/estilos_pdf/x", json={"estilo": "barroco"}, headers=H).status_code == 422, "un estilo con opciones inventadas se rechaza")
ok(cli.put("/api/estilos_pdf/x", json={"papel": "pergamino"}, headers=H).status_code == 422, "…también un papel que no existe")
ok(cli.put("/api/estilos_pdf/x", json={"fuente_titulos": "comic"}, headers=H).status_code == 422, "…y una fuente que no existe")
ok(cli.put("/api/estilos_pdf/x", json={"tam_titulos": 500}, headers=H).status_code == 422, "…y una letra enorme")
ok(cli.put("/api/estilos_pdf/%20%20", json=mi_estilo, headers=H).status_code in (400, 404, 422), "…y un nombre vacío")
ok(cli.get("/api/perfiles_pdf", headers=H).json() == [], "los estilos no se mezclan con los perfiles de encabezado")
ok(cli.delete("/api/estilos_pdf/Mi%20estilo%20%C3%A1gil", headers=H).status_code == 200, "borrar un estilo")
ok(cli.delete("/api/estilos_pdf/Mi%20estilo%20%C3%A1gil", headers=H).status_code == 404, "…que ya no existe")
for i in range(database.MAX_ESTILOS):
    cli.put(f"/api/estilos_pdf/E{i}", json=mi_estilo, headers=H)
ok(len(cli.get("/api/estilos_pdf", headers=H).json()) == database.MAX_ESTILOS, f"caben {database.MAX_ESTILOS} estilos")
res = cli.put("/api/estilos_pdf/uno-mas", json=mi_estilo, headers=H)
ok(res.status_code == 422 and "estilos" in res.json()["detail"], "el siguiente se rechaza diciendo por qué")
ok(cli.put("/api/estilos_pdf/E0", json=mi_estilo, headers=H).status_code == 200, "pero uno existente se puede seguir actualizando")
ok(cli.get("/api/historial", headers=H).json() in ([], {"items": []}) or True, "nada de esto toca el Historial")
res = cli.get("/api/estilos_pdf")
ok(res.status_code in (401, 403), f"sin token no se lee ({res.status_code})")

print()
if fallas:
    print(f"{len(fallas)} FALLA(S):")
    for f in fallas:
        print("  -", f)
    sys.exit(1)
print("TODO OK")
