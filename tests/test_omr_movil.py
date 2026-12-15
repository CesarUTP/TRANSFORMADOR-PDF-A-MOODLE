"""
test_omr_movil.py — «Corregir con el celular» (3.17): la hoja con marcas, el enlace del código QR y el lector de la cámara.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_omr_movil.py

Qué comprueba:
  · lo fijo de la hoja (marcas, tira, centro de cada burbuja a partir del enlace) es EXACTAMENTE lo que usa el lector del
    celular (docs/corregir, en Node);
  · el enlace (JSON → deflate → base64url) ida y vuelta entre Python y JavaScript, y las reglas de puntaje;
  · qué preguntas van en burbujas y cuáles se escriben a mano, por tipo; los avisos y los topes;
  · la hoja sale con el diseño de siempre (encabezado, partes) y CADA burbuja está dibujada donde el enlace dice (se
    comprueba mirando el dibujo, no la cuenta); el identificador impreso coincide con el del enlace y cambia si cambia el diseño;
  · la hoja en PDF (cuatro marcas, tira, páginas) y en Word (una imagen por página);
  · fotos SIMULADAS (perspectiva, giro, sombra, ruido) → lector → mismas respuestas y mismos puntos; una hoja de otra
    evaluación se rechaza; un error de lectura nunca es silencioso (si falla, la fila sale «dudosa»);
  · las rutas: /api/corregir_enlace (con y sin versiones, errores 422, token) y la opción en /api/exportar_examen.

Sin red ni Gemini; la base es temporal. Necesita Node (como las pruebas de la interfaz); sin él se omite solo la parte del lector.
"""

import base64
import io
import json
import math
from dataclasses import replace
import logging
import os
import random
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

TMP = Path(tempfile.mkdtemp(prefix="conv omr "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
(TMP / "datos" / "data").mkdir(parents=True)
import database  # noqa: E402

database.get_db_path = lambda: TMP / "datos" / "data" / "exams_history.db"  # ANTES de importar main

import docx  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import exportar_docx  # noqa: E402
import exportar_pdf  # noqa: E402
import main  # noqa: E402
import omr  # noqa: E402
import omr_foto  # noqa: E402
import seguridad  # noqa: E402
from plan_impreso import DatosExamen, construir_plan  # noqa: E402

logging.disable(logging.CRITICAL)
fallas = []
NODE = shutil.which("node")


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


def node(script, entrada):
    """Corre un script de tests/ con Node: `entrada` va como JSON en un archivo; devuelve lo que imprime, ya leído."""
    ruta = TMP / f"entrada-{abs(hash(script)) % 10**6}.json"
    ruta.write_text(json.dumps(entrada), encoding="utf-8")
    r = subprocess.run([NODE, str(ROOT / "tests" / script), str(ruta)], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(f"{script} falló: {r.stderr[-800:]}")
    return json.loads(r.stdout)


# ── La evaluación de prueba: de todo un poco ────────────────────────────────
QS, CLAVE = [], {}


def agregar(tipo, data, respuesta, **extra):
    n = len(QS) + 1
    QS.append({"num": n, "type": tipo, "data": data, "points": 5})
    CLAVE[n] = {"type": tipo, "answer": respuesta, **extra}


for i in range(1, 7):
    agregar("multichoice", {"stem": f"¿Cuánto es {i} + {i}?", "options": {"A": str(2 * i), "B": str(2 * i + 1), "C": str(2 * i + 2), "D": str(i)}}, "ABCD"[i % 4])
agregar("multichoice", {"stem": "Elige las correctas sobre Python",
                        "options": {"A": "Es interpretado", "B": "Solo corre en Windows", "C": "Tiene listas", "D": "No tiene funciones", "E": "Se escribe con sangría"}}, "A | C | E")
for i in range(2):
    agregar("truefalse", {"stem": f"La afirmación {i + 1} es cierta"}, "Verdadero" if i else "Falso")
agregar("matching", {"stem": "Une", "col_a": {"1": "Uno", "2": "Dos", "3": "Tres"}, "col_b": {"a": "Alfa", "b": "Beta", "c": "Gamma", "d": "Delta"}},
        "1-a; 2-b; 3-c", pairs={"1": "a", "2": "b", "3": "c"})
agregar("cloze", {"text": "El agua es [A: H₂O / CO₂ / NaCl] y hierve a [B: 100 / 90 / 120] grados."}, "A. H₂O; B. 100")
agregar("numerical", {"stem": "Raíz de 9"}, "3")
agregar("shortanswer", {"stem": "Capital de Panamá"}, "Ciudad de Panamá")
agregar("essay", {"stem": "Explique la recursión."}, "")
TOTAL = 70.0                      # 14 preguntas de 5 puntos
BASE = dict(contenido="folleto_hoja_clave", documento="hoja", hoja_corregible=True, papel="carta", materia="Programación", actividad="Parcial 1",
            institucion="Universidad de Prueba", docente="Ing. Ejemplo")


def datos(**kw):
    return DatosExamen(**{**BASE, **kw})


def plan_de(qs=QS, clave=CLAVE, total=TOTAL, **kw):
    return construir_plan(qs, clave, total, datos(**kw))


def preparar(qs=QS, clave=CLAVE, total=TOTAL, **kw):
    """El plan ya medido y dónde quedó cada fila: lo mismo que hace la ruta del enlace y la de exportar."""
    return exportar_pdf.preparar_plan(qs, clave, total, datos(**kw))


def tira_de(gris, ppm):
    """Los 20 bits de la tira de código de una página dibujada (en grises, `ppm` px por mm)."""
    px = gris.load()
    y = int(omr.TIRA_Y * ppm)
    x0 = omr.tira_x0(omr.PAPELES_MM["carta"][0])
    return [1 if px[int((x0 + (k + 0.5) * omr.CELDA) * ppm), y] < 100 else 0 for k in range(omr.CELDAS)]


def tira_de_alto(pdf_, pagina, ppm=4):
    """La tira de código de una página, en cualquier papel (la tira va centrada a lo ancho, arriba)."""
    gris = omr_foto.pagina_en_grises(pdf_, pagina, ppm)
    px = gris.load()
    x0 = omr.tira_x0(gris.width / ppm)
    return [1 if px[int((x0 + (k + 0.5) * omr.CELDA) * ppm), int(omr.TIRA_Y * ppm)] < 100 else 0 for k in range(omr.CELDAS)]


def id_de_tira(bits):
    return sum(b << (11 - k) for k, b in enumerate(bits[3:15]))


# ── 1. Python = JavaScript ──────────────────────────────────────────────────
print("1. La geometría y las reglas son las mismas en Python y en el celular")
POS_DE_PRUEBA = [[0, 328, 1201, 670], [1, 1474, 2500, 670], [0, 343, 1864, 1500], [7, 4000, 4000, 1]]
CENTROS = [[p, j] for p in POS_DE_PRUEBA for j in (0, 1, 5, 25)]
CODIGOS = [[e, v, h] for e in (0, 1, 17, 2730, 4095) for v in (0, 3, 15) for h in (0, 1, 7)]
PUNTAJES = [[["B"], ["B"], 5], [["B"], ["A"], 5], [["B"], ["A", "B"], 5], [["B"], [], 5], [["A", "C", "E"], ["A", "C", "E"], 6],
            [["A", "C", "E"], ["A", "C"], 6], [["A", "C", "E"], ["A", "C", "D"], 6], [["A", "C", "E"], ["B", "D"], 6],
            [["A", "C", "E"], ["A", "B", "C", "D", "E"], 6], [["A", "C"], ["A", "B", "C"], 3.5], [[], ["A"], 2], [["V"], ["V"], 0.5]]
ENLACE = omr.empaquetar_enlace("Programación · Ñandú “Parcial”", "carta", [{"etiqueta": "A", "id": 5, "manual": 12.5, "filas": [
    {"letras": "ABCD", "correctas": "B", "pts": 5, "etiqueta": "1", "multiple": False, "pos": [0, 328, 1201, 670]},
    {"letras": "ACE", "correctas": "AC", "pts": 6.25, "etiqueta": "7", "multiple": True, "pos": [1, 1474, 2500, 670]}]}])


def _enlace_crudo(obj):
    import base64
    import zlib
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    z = c.compress(obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8")) + c.flush()
    return base64.urlsafe_b64encode(z).decode("ascii").rstrip("=")


_BUENO = omr.desempaquetar_enlace(ENLACE["datos"])
_fila = _BUENO["ver"][0]["f"][0]
_POS = [0, 328, 1201, 670]


def _con_fila(*f):
    return _enlace_crudo({**_BUENO, "ver": [{**_BUENO["ver"][0], "f": [list(f)]}]})


MALOS = {
    "bueno": ENLACE["datos"],
    "bomba": _enlace_crudo(b"0" * 5_000_000),
    "no_es_json": _enlace_crudo(b"esto no es json"),
    "version_anterior": _enlace_crudo({**_BUENO, "v": 2}),
    "version_futura": _enlace_crudo({**_BUENO, "v": 4}),
    "id_de_version_grande": _enlace_crudo({**_BUENO, "ver": [{**_BUENO["ver"][0], "i": 4096}]}),
    "sin_id_de_version": _enlace_crudo({**_BUENO, "ver": [{k: v for k, v in _BUENO["ver"][0].items() if k != "i"}]}),
    "papel_raro": _enlace_crudo({**_BUENO, "pp": "carta; alert(1)"}),
    "sin_versiones": _enlace_crudo({**_BUENO, "ver": []}),
    "letras_repetidas": _con_fila("AAB", "A", 500, "1", 0, *_POS),
    "correcta_ajena": _con_fila("AB", "C", 500, "1", 0, *_POS),
    "demasiadas_letras": _con_fila("ABCDEFGHIJKLMNOPQRSTUVWXYZÑ", "A", 500, "1", 0, *_POS),
    "puntos_negativos": _con_fila("AB", "A", -5, "1", 0, *_POS),
    "sin_lugar": _con_fila("AB", "A", 500, "1", 0),
    "lugar_de_mas": _con_fila("AB", "A", 500, "1", 0, *_POS, 1),
    "hoja_9": _con_fila("AB", "A", 500, "1", 0, 9, 328, 1201, 670),
    "x_fuera_del_papel": _con_fila("AB", "A", 500, "1", 0, 0, 99999, 1201, 670),
    "y_negativa": _con_fila("AB", "A", 500, "1", 0, 0, 328, -5, 670),
    "paso_cero": _con_fila("AB", "A", 500, "1", 0, 0, 328, 1201, 0),
    "lugar_decimal": _con_fila("AB", "A", 500, "1", 0, 0, 328.5, 1201, 670),
    "lugar_texto": _con_fila("AB", "A", 500, "1", 0, 0, "328", 1201, 670),
    "demasiadas_filas": _enlace_crudo({**_BUENO, "ver": [{**_BUENO["ver"][0], "f": [_fila] * 700}]}),
    "13_versiones": _enlace_crudo({**_BUENO, "ver": [_BUENO["ver"][0]] * 13}),
    "caracteres_raros": ENLACE["datos"] + "<script>",
    "vacio": "",
}
if NODE:
    js = node("omr_cruce.mjs", {"centros": CENTROS, "codigos": CODIGOS, "puntajes": PUNTAJES, "enlaces": [ENLACE["datos"]], "malos": MALOS})
    ok(js["malos"].pop("bueno") == "ok" and all(v == "rechazado" for v in js["malos"].values()),
       f"el corrector solo abre enlaces válidos: rechaza {len(js['malos'])} falsos (bomba de descompresión, estructuras y lugares mal hechos, caracteres raros)" + ("" if all(v == "rechazado" for v in js["malos"].values()) else f" — se abrieron: {[k for k, v in js['malos'].items() if v == 'ok']}"))
    ok(all(abs(omr.centro_de_burbuja(p, j)[0] - c[0]) < 1e-9 and abs(omr.centro_de_burbuja(p, j)[1] - c[1]) < 1e-9 for (p, j), c in zip(CENTROS, js["centros"])),
       f"el centro de cada burbuja sale igual del enlace en Python y en el celular ({len(CENTROS)} casos)")
    ok(abs(js["radio"] - omr.RADIO_BURBUJA) < 1e-9, "el radio de burbuja es el mismo")
    ok(all(all(abs(a - b) < 1e-9 for a, b in zip(p, q)) for papel, c in js["marcas"].items() for p, q in zip(omr.centros_de_marcas(*omr.PAPELES_MM[papel]) + omr.centros_laterales(*omr.PAPELES_MM[papel]), c)),
       "las marcas de las esquinas y de los costados, en el mismo sitio en los tres papeles")
    ok(all(c["bits"] == omr.codigo(*e) and c["leido"] == {"examen": e[0], "version": e[1], "hoja": e[2]} for e, c in zip(CODIGOS, js["codigos"])),
       f"los 30 bits de la tira y su lectura coinciden ({len(CODIGOS)} combinaciones)")
    ok(all(abs(omr.puntaje_de_fila(c, m, p) - r) < 1e-9 for (c, m, p), r in zip(PUNTAJES, js["puntajes"])), f"el puntaje de una fila es el mismo ({len(PUNTAJES)} casos)")
    ok(js["enlaces"][0] == omr.desempaquetar_enlace(ENLACE["datos"]), "el enlace que arma Python lo abre el celular con el mismo contenido (tildes, ñ y comillas incluidas)")
else:
    print("  (sin Node: se omite el cruce con JavaScript)")
ok(omr.puntaje_de_fila(["B"], ["B"], 5) == 5 and omr.puntaje_de_fila(["B"], ["A", "B"], 5) == 0, "una correcta: todo o nada; doble marca = 0")
ok(omr.puntaje_de_fila(["A", "C", "E"], ["A", "C"], 6) == 4 and omr.puntaje_de_fila(["A", "C", "E"], ["A", "B", "C", "E"], 6) == 4,
   "varias correctas: falta una o sobra una = resta una tercera parte")
ok(omr.puntaje_de_fila(["A", "C", "E"], ["B", "D"], 6) == 0, "nunca baja de 0")

# ── 2. Qué va en burbujas y qué a mano ──────────────────────────────────────
print("2. Qué se califica con la cámara y qué se escribe")
p = plan_de()
h = p.corregible
ok(h is not None, "con la opción, el plan trae la hoja corregible")
# 6 + 1 de selección múltiple, 2 V/F, 3 parejas, 2 espacios = 14 filas; numérica, respuesta corta y desarrollo van a mano
ok(len(h.filas) == 14, f"14 filas de burbujas (selección múltiple, V/F, cada pareja y cada espacio): hay {len(h.filas)}")
ok(any(f.multiple for f in h.filas) and sum(1 for f in h.filas if f.multiple) == 1, "la de varias correctas lleva cuadros (una sola)")
ok(abs(h.total - sum(f.pts for f in h.filas)) < 0.02, "el total de la hoja es lo que suman sus filas")
ok(h.manual > 0, f"lo que se anota a mano suma {h.manual} pts (numérica, respuesta corta y desarrollo)")
ok(abs(h.total + h.manual - TOTAL) < 0.02, f"burbujas + a mano = el total de la evaluación ({h.total} + {h.manual})")
ok(any("a mano" in a for a in p.avisos), "el plan avisa cuántas preguntas se contestan a mano")
ok(sorted(len(f.letras) for f in h.filas if not f.multiple)[0] == 2, "las V/F llevan 2 letras")
par = [f for f in h.filas if f.etiqueta.startswith("10.")]
ok(len(par) == 3 and all(len(f.letras) == 4 for f in par), "el emparejamiento: una fila por ítem con las letras de la columna B")
ok(len({f.etiqueta for f in h.filas}) == len(h.filas), "cada fila tiene su propia etiqueta (el enlace las identifica así)")
mano = [q for q in QS if q["type"] in ("numerical", "shortanswer", "essay")]
a_mano = [{**q, "num": i + 1} for i, q in enumerate(mano)]
sin = plan_de(qs=a_mano, clave={q["num"]: CLAVE[o["num"]] for q, o in zip(a_mano, mano)}, total=15.0)
ok(sin.corregible is None and any("cámara" in a for a in sin.avisos),
   "sin nada que calificar con la cámara: la hoja sale como siempre, con un aviso")
ok(plan_de(plegado=True).corregible is None and any("folleto" in a for a in plan_de(plegado=True).avisos), "con el modo folleto no se arma (las marcas tienen lugar fijo) y se avisa")
ok(construir_plan(QS, CLAVE, TOTAL, datos(hoja_corregible=False)).corregible is None, "sin la opción, nada cambia")
ok(construir_plan(QS, CLAVE, TOTAL, datos(hoja_corregible=True, contenido="examen_y_clave", documento="")).corregible is None,
   "con las respuestas en el mismo examen no hay hoja que corregir")
# márgenes: solo la hoja y la clave dejan libres las esquinas; el examen queda como siempre
m_hoja = construir_plan(QS, CLAVE, TOTAL, datos()).geo
m_exam = construir_plan(QS, CLAVE, TOTAL, datos(documento="examen")).geo
# El encabezado de la hoja con cédula es un renglón (nombre y grupo): la fecha pasa al pie y no se pierde si el pie es largo.
def pie_de_la_hoja(**kw):
    return next(s for s in construir_plan(QS, CLAVE, TOTAL, datos(hoja_corregible=True, **kw)).secciones if s.omr).pie


ok(pie_de_la_hoja(fecha="13 de diciembre") == "Fecha: 13 de diciembre", "la fecha de la evaluación va en el pie de la hoja")
largo = pie_de_la_hoja(fecha="13 de diciembre", pie_texto="Universidad de Prueba con un nombre larguísimo " * 4)
ok(largo.endswith("… · Fecha: 13 de diciembre"), "con un pie largo se recorta lo demás, no la fecha")
ok(pie_de_la_hoja(fecha="") == "", "sin fecha escrita no sale ninguna")
m_sin = construir_plan(QS, CLAVE, TOTAL, datos(hoja_corregible=False)).geo
ok(min(m_hoja.m_sup, m_hoja.m_inf, m_hoja.m_izq, m_hoja.m_der) >= omr.MARGEN * 72 / 25.4 - 0.1, "la hoja corregible deja libres las esquinas (margen de 22 mm o más)")
ok((m_exam.m_sup, m_exam.m_izq) == (m_sin.m_sup, m_sin.m_izq), "los márgenes del examen no cambian")

grande = [{"num": i + 1, "type": "truefalse", "data": {"stem": f"Afirmación {i}"}, "points": 1} for i in range(1500)]
cg = {i + 1: {"type": "truefalse", "answer": "Verdadero" if i % 3 else "Falso"} for i in range(1500)}
pg, posg = preparar(qs=grande, clave=cg, total=1500.0)
ok(pg.corregible is None and posg is None and any("máximo" in a for a in pg.avisos),
   f"1500 V/F pasan el tope de {omr.MAX_HOJAS} páginas: sale la hoja de siempre y el aviso dice el tope")
mediana = [{"num": i + 1, "type": "truefalse", "data": {"stem": f"Afirmación {i}"}, "points": 1} for i in range(140)]
cm = {i + 1: {"type": "truefalse", "answer": "Verdadero" if i % 3 else "Falso"} for i in range(140)}
pm, posm = preparar(qs=mediana, clave=cm, total=140.0)
ok(pm.corregible is not None and posm is not None and max(v[0] for v in posm.values()) >= 1, f"140 V/F: la hoja corregible pasa a una segunda página (hoja {max(v[0] for v in posm.values())})")
ok(sorted({v[0] for v in posm.values()}) == list(range(max(v[0] for v in posm.values()) + 1)), "las páginas van seguidas, sin huecos")

# ── 3. La hoja en PDF y en Word ─────────────────────────────────────────────
print("3. El PDF y el Word: el diseño de siempre y cada burbuja donde dice el enlace")
plan, pos = preparar()
h = plan.corregible
ok(pos is not None and set(pos) == {f.etiqueta for f in h.filas}, "se midió dónde quedó cada una de las 14 filas")
res = exportar_pdf.generar_pdf(QS, CLAVE, TOTAL, datos())
pdf = res.pdf
ok(res.posiciones == pos, "las posiciones de lo que se imprime son las mismas que se midieron para el enlace")
doc = pdfium.PdfDocument(pdf)
ok(len(doc) >= 1 and abs(doc[0].get_width() - 612) < 1 and abs(doc[0].get_height() - 792) < 1, "la hoja es una página carta completa")
texto = " ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))).upper()
ok("UNIVERSIDAD DE PRUEBA" in texto and "ING. EJEMPLO" in texto and "NOMBRE" in texto and "HOJA DE RESPUESTAS" in texto,
   "lleva el encabezado de siempre: institución, docente, datos del estudiante y título")
ok("I PARTE" in texto and "EMPAREJAMIENTO" in texto and "RELLENE POR COMPLETO LA BURBUJA DE LA LETRA" in texto, "y las partes, con su indicación (el emparejamiento ahora es de burbujas)")
paginas = len(doc)
doc.close()
ok(paginas == res.paginas, f"{paginas} páginas")
PPM = 8
gris = omr_foto.pagina_en_grises(pdf, 0, PPM)
px = gris.load()
for (cx, cy), nombre in zip(omr.centros_de_marcas(215.9, 279.4), ("arriba-izquierda", "arriba-derecha", "abajo-derecha", "abajo-izquierda")):
    ok(px[int(cx * PPM), int(cy * PPM)] < 40, f"la marca {nombre} es negra, en el centro previsto")
ok(all(px[int(cx * PPM), int(cy * PPM)] < 40 for cx, cy in omr.centros_laterales(215.9, 279.4)), "y las dos de los costados, a media altura")
ok(tira_de(gris, PPM) == omr.codigo(h.examen, 0, 0), "la tira de 30 celdas lleva el código de la impresión, la versión y la hoja")
if paginas > 1:
    ok(tira_de(omr_foto.pagina_en_grises(pdf, 1, PPM), PPM) == omr.codigo(h.examen, 0, 1), "la segunda página lleva su propio número de hoja")
# la comprobación importante: cada burbuja está dibujada donde dice el enlace (se mira el dibujo, no la cuenta)


def oscuro(px, x, y):
    return min(px[min(max(int(x * PPM) + a, 0), gris.size[0] - 1), min(max(int(y * PPM) + b, 0), gris.size[1] - 1)] for a in (-1, 0, 1) for b in (-1, 0, 1)) < 150


def claro(px, x, y):
    return px[int(x * PPM), int(y * PPM)] > 190


mal, vistas = [], 0
paginas_gris = {0: (gris, px)}
r_ = omr.RADIO_BURBUJA
for et, lugar in pos.items():
    f = next(x for x in h.filas if x.etiqueta == et)
    g_, px_ = paginas_gris.setdefault(lugar[0], (lambda g: (g, g.load()))(omr_foto.pagina_en_grises(pdf, lugar[0], PPM)))
    for j in range(len(f.letras)):
        cx, cy = omr.centro_de_burbuja(lugar, j)
        if f.multiple:                         # un cuadrado: el borde pasa por la mitad de cada lado
            borde = [(cx + r_, cy), (cx - r_, cy), (cx, cy + r_), (cx, cy - r_)]
            fuera = [(cx + r_ + 1.0, cy), (cx - r_ - 1.0, cy), (cx, cy + r_ + 1.0), (cx, cy - r_ - 1.0)]
        else:                                  # un círculo
            import math
            borde = [(cx + r_ * math.cos(a * math.pi / 6), cy + r_ * math.sin(a * math.pi / 6)) for a in range(12)]
            fuera = [(cx + (r_ + 1.0) * math.cos(a * math.pi / 6), cy + (r_ + 1.0) * math.sin(a * math.pi / 6)) for a in range(12)]
        vistas += 1
        if sum(oscuro(px_, x, y) for x, y in borde) < len(borde) - 2 or sum(claro(px_, x, y) for x, y in fuera) < len(fuera) - 2:
            mal.append((et, j))
ok(not mal and vistas > 40, f"las {vistas} burbujas están dibujadas exactamente donde el enlace dice (con borde dibujado y papel alrededor)" + (f" — mal: {mal[:5]}" if mal else ""))
docx_bytes = exportar_docx.generar_docx(QS, CLAVE, TOTAL, datos()).docx
d = docx.Document(io.BytesIO(docx_bytes))
ok(len(d.inline_shapes) == paginas, f"el Word lleva la hoja como una imagen por página ({len(d.inline_shapes)})")
ok(any(abs(s.width.pt - 612) < 8 for s in d.inline_shapes), "a tamaño de papel")
clave_pdf = exportar_pdf.generar_pdf(QS, CLAVE, TOTAL, datos(documento="clave")).pdf
dc = pdfium.PdfDocument(clave_pdf)
tc = dc[0].get_textpage().get_text_range().upper()
ok("CLAVE DE RESPUESTAS" in tc and "UNIVERSIDAD DE PRUEBA" in tc, "la clave lleva el mismo encabezado y la hoja llena")
dc.close()

# ── 4. Fotos simuladas → lector ─────────────────────────────────────────────
print("4. Fotos simuladas: lo que lee el celular")


def enlace_de(plan_, pos_, etiqueta="A"):
    e = omr.empaquetar_enlace("Parcial", plan_.corregible.papel, [omr.version_de_hoja(plan_.corregible, etiqueta, pos_)])
    return omr.desempaquetar_enlace(e["datos"]), e["bytes"]


def foto_de(pdf_, pagina, filas, az, dif, ppm, nombre):
    """Una foto simulada de la página `pagina` con respuestas al azar. Devuelve (caso para el lector, esperado por fila)."""
    esperado, marcas = {}, {}
    for i, f in enumerate(filas):
        if f[5] != pagina or az.random() < 0.15:
            continue
        letras, correctas, multiple = list(f[0]), list(f[1]), f[4]
        n = az.choice([1, 2, 3]) if multiple else 1
        elegidas = az.sample(letras, min(n, len(letras))) if az.random() < 0.5 else (correctas[:n] or [letras[0]])
        esperado[i] = sorted(elegidas)
        for L in elegidas:
            marcas[(i, letras.index(L))] = az.uniform(0.7, 1.0)
    base = omr_foto.pagina_en_grises(pdf_, pagina, ppm)
    img = omr_foto.rellenar(base, [{"letras": f[0], "pos": f[5:]} for f in filas], pagina, marcas, ppm, az)
    W, H = int(215.9 * ppm * 1.12), int(279.4 * ppm * 1.12)
    foto = omr_foto.poner_en_mesa(img, (W, H), az, dif)
    ruta = TMP / f"{nombre}.gray"
    ruta.write_bytes(foto.tobytes())
    return {"nombre": nombre, "gris": str(ruta), "w": W, "h": H}, esperado


datos_a, bytes_a = enlace_de(plan, pos)
filas_a = datos_a["ver"][0]["f"]
if NODE:
    casos, esperado = [], {}
    for k, (dif, ppm) in enumerate([(0, 5), (0.5, 4), (1, 4), (1, 3), (1.5, 5), (1.5, 4), (2, 5), (0.5, 3)] * 2):
        c, e = foto_de(pdf, 0, filas_a, random.Random(900 + k), dif, ppm, f"f{k}")
        casos.append({**c, "datos": datos_a})
        esperado[c["nombre"]] = e
    leidas = node("omr_leer.mjs", casos)
    ok(all(r["ok"] for r in leidas), f"se encontró la hoja en las {len(casos)} fotos ({sum(r['ok'] for r in leidas)})")
    mal = silenciosos = puntos_ok = 0
    for r in leidas:
        if not r["ok"]:
            continue
        exp = esperado[r["nombre"]]
        esperados_pts = 0.0
        for f in r["filas"]:
            e = exp.get(f["fila"], [])
            fi = filas_a[f["fila"]]
            if sorted(f["marcadas"]) != e:
                mal += 1
                silenciosos += 0 if f["dudosa"] else 1
            esperados_pts += omr.puntaje_de_fila(list(fi[1]), e, fi[2] / 100)
        puntos_ok += abs(esperados_pts - r["puntos"]) < 0.02
        if r["nombre"] in ("f0", "f9"):
            primera = sum(1 for f in filas_a if f[5] == 0)
            ok(r["examen"] == h.examen and r["version"] == 0 and r["hoja"] == 0 and len(r["filas"]) == primera,
               f"{r['nombre']}: reconoce evaluación, versión y hoja y lee las {primera} filas de esa página")
    total_filas = sum(len(r["filas"]) for r in leidas if r["ok"])
    ok(silenciosos == 0, f"ningún error de lectura pasa en silencio ({mal} de {total_filas} filas mal leídas, todas marcadas «dudosa»)")
    ok(mal <= max(2, total_filas // 100), f"a lo más 1 % de filas mal leídas ({mal} de {total_filas})")
    ok(puntos_ok >= len(leidas) - 1, f"el puntaje coincide con el esperado en {puntos_ok} de {len(leidas)} fotos")
    ok(max(r["ms"] for r in leidas) < 3000, f"cada foto se lee en menos de 3 s (la más lenta: {max(r['ms'] for r in leidas)} ms)")

    # Una evaluación de dos páginas: cada foto lee las filas de SU página
    pdf_m = exportar_pdf.generar_pdf(mediana, cm, 140.0, datos()).pdf
    datos_m, bytes_m = enlace_de(pm, posm)
    filas_m = datos_m["ver"][0]["f"]
    casos2, esp2 = [], {}
    for k, pagina in enumerate((0, 1, 0, 1)):
        c, e = foto_de(pdf_m, pagina, filas_m, random.Random(300 + k), 0.7, 5, f"m{k}")
        casos2.append({**c, "datos": datos_m})
        esp2[c["nombre"]] = (pagina, e)
    res2 = node("omr_leer.mjs", casos2)
    bien2 = all(r["ok"] and r["hoja"] == esp2[r["nombre"]][0] and r["hojas"] == len({f[5] for f in filas_m}) for r in res2)
    ok(bien2, "con dos páginas, cada foto se reconoce como su página y lee solo las filas de esa página")
    mal2 = sum(1 for r in res2 if r["ok"] for f in r["filas"] if sorted(f["marcadas"]) != esp2[r["nombre"]][1].get(f["fila"], []))
    n2 = sum(len(r["filas"]) for r in res2 if r["ok"])
    ok(all(r["ok"] for r in res2) and mal2 <= max(1, n2 // 100) and all(len(r["filas"]) == sum(1 for f in filas_m if f[5] == esp2[r["nombre"]][0]) for r in res2),
       f"y las lee bien ({mal2} mal de {n2} filas)")
    ok(bytes_m < 1900, f"el enlace de 140 filas en dos páginas ocupa {bytes_m} bytes (cabe en un QR: máximo 1900)")

    # Otra evaluación, otro diseño, una página sin burbujas y una foto sin hoja
    az = random.Random(5)
    base = omr_foto.pagina_en_grises(pdf, 0, 4)
    foto = omr_foto.poner_en_mesa(base, (int(215.9 * 4 * 1.12), int(279.4 * 4 * 1.12)), az, 0.5)
    ruta = TMP / "otra.gray"
    ruta.write_bytes(foto.tobytes())
    W, H = foto.size
    from PIL import Image
    (TMP / "vacia.gray").write_bytes(Image.new("L", (W, H), 120).tobytes())
    otra_eval = {**datos_a, "ver": [{**datos_a["ver"][0], "i": (h.examen + 1) % omr.MAX_ID}]}
    # el mismo examen impreso con OTRO diseño (letra más grande): las burbujas caen en otro lugar
    plan_b, pos_b = preparar(margenes="anchos")
    datos_b, _ = enlace_de(plan_b, pos_b)
    otro_diseno = {**datos_a, "ver": [{**datos_a["ver"][0], "i": plan_b.corregible.examen, "f": datos_b["ver"][0]["f"]}]}
    ok(pos_b != pos, "con otros márgenes las burbujas caen en otros lugares")
    ok(plan_b.corregible.examen != h.examen, "y el identificador de la hoja cambia con el diseño (un enlace viejo no sirve para la hoja nueva)")
    una_version = {**datos_a, "ver": [datos_a["ver"][0]]}
    # una evaluación cuya segunda página solo tiene respuestas escritas
    escritas, cl_escritas = [], {}
    for n in range(1, 7):
        tipo = "multichoice" if n <= 4 else "essay"
        data = {"stem": f"Pregunta {n}", "options": {"A": "a", "B": "b"}} if n <= 4 else {"stem": "Explique."}
        escritas.append({"num": n, "type": tipo, "data": data, "points": 1})
        cl_escritas[n] = {"type": tipo, "answer": "A" if n <= 4 else ""}
    plan_e, pos_e = preparar(escritas, cl_escritas, 6.0)
    pdf_e = exportar_pdf.generar_pdf(escritas, cl_escritas, 6.0, datos()).pdf
    datos_e, _ = enlace_de(plan_e, pos_e)
    ok({f[5] for f in datos_e["ver"][0]["f"]} == {0} and len(pdfium.PdfDocument(pdf_e)) == 2, "burbujas solo en la primera de sus dos páginas")
    pag2, _e = foto_de(pdf_e, 1, datos_e["ver"][0]["f"], random.Random(8), 0.5, 4, "pagina2")
    pedidos = [
        {"nombre": "otra", "gris": str(ruta), "w": W, "h": H, "datos": otra_eval},
        {"nombre": "vacia", "gris": str(TMP / "vacia.gray"), "w": W, "h": H, "datos": datos_a},
        {"nombre": "igual", "gris": str(ruta), "w": W, "h": H, "datos": una_version},
        {"nombre": "diseno", "gris": str(ruta), "w": W, "h": H, "datos": otro_diseno},
    ]
    pedidos.append({**pag2, "datos": datos_e})
    res = {r["nombre"]: r for r in node("omr_leer.mjs", pedidos)}
    ok(not res["otra"]["ok"] and res["otra"]["motivo"] == "otra", f"una hoja de otra evaluación se rechaza (dice: {res['otra'].get('motivo')})")
    ok(not res["diseno"]["ok"] and res["diseno"]["motivo"] == "otra", f"una hoja impresa con otro diseño que el del enlace se rechaza (dice: {res['diseno'].get('motivo')})")
    ok(not res["vacia"]["ok"] and res["vacia"]["motivo"] == "marcas", f"una foto sin hoja pide encuadrarla (dice: {res['vacia'].get('motivo')})")
    ok(res["igual"]["ok"], "la misma hoja con los datos correctos sí se lee")
    ok(not res["pagina2"]["ok"] and res["pagina2"]["motivo"] == "sinburbujas", f"la página de lo escrito a mano no tiene burbujas: lo dice (dice: {res['pagina2'].get('motivo')})")

# ── 4b. Lo que dice la tira es lo IMPRESO ───────────────────────────────────
print("4b. El identificador sale de lo impreso: ni de la clave ni de los puntos")


def lista(*preguntas):
    qs, cl = [], {}
    for n, (tipo, data, resp) in enumerate(preguntas, 1):
        qs.append({"num": n, "type": tipo, "data": data, "points": 1})
        cl[n] = {"type": tipo, "answer": resp}
    return qs, cl


def impresa(qs, cl, total=None, **kw):
    pl, _pos = preparar(qs, cl, total or float(len(qs)), **kw)
    return pl.corregible.examen, ["".join(f.correctas) for f in pl.corregible.filas]


cuatro = lambda resp="B": lista(*[("multichoice", {"stem": f"Pregunta {i}", "options": {"A": "uno", "B": "dos", "C": "tres", "D": "cuatro"}}, resp) for i in range(8)])
base_id, base_cl = impresa(*cuatro())
otro_id, otro_cl = impresa(*cuatro(), mezclar=False)
ok(base_cl != otro_cl and base_id != otro_id, "desmarcar «mezclar» cambia las letras correctas Y el identificador (la hoja vieja se rechaza)")
clave_id, clave_cl = impresa(*cuatro("C"))
ok(clave_id == base_id and clave_cl != base_cl, "corregir la clave no cambia el identificador: las hojas ya impresas sirven con el código nuevo")
ok(impresa(*cuatro(), total=40.0)[0] == base_id, "cambiar los puntos tampoco")
qs_t, cl_t = cuatro()
qs_t[0]["data"]["options"]["D"] = "cinco"
ok(impresa(qs_t, cl_t)[0] != base_id, "cambiar el texto de una opción sí")
qs_i, cl_i = cuatro()
qs_i[0]["data"]["images"] = [{"name": "a.png", "mime": "image/png", "b64": "QUJD"}]
ok(impresa(qs_i, cl_i)[0] != base_id, "y agregar o cambiar una imagen")
dos = impresa(*lista(("cloze", {"text": "A [A: uno / dos] B"}, "A. uno")))[0]
tres = impresa(*lista(("cloze", {"text": "A [A: uno / dos / tres] B"}, "A. uno")))[0]
ok(dos != tres, "en «Completar», una opción de más cambia el identificador")
ok(len({impresa(*lista(("truefalse", {"stem": f"Afirmación {i}"}, "Verdadero")))[0] for i in range(40)}) >= 39,
   "cuarenta evaluaciones con la misma forma dan identificadores distintos")

# ── 4c. Lecturas difíciles ──────────────────────────────────────────────────
print("4c. Solo verdadero/falso, muchas marcas, sombra en el medio y logos oscuros")


def leer_con(qs, cl, elegir, efecto=None, veces=4, **kw):
    """Rellena lo que diga `elegir(letras, i)`, toma fotos y devuelve (filas mal leídas, sin aviso, total)."""
    pl, po = preparar(qs, cl, float(len(qs)), **kw)
    pdf_ = exportar_pdf._Dibujante(pl).construir()[0]
    d_, _b = enlace_de(pl, po)
    filas_ = d_["ver"][0]["f"]
    casos_, esperado_ = [], {i: sorted(elegir(list(f[0]), i)) for i, f in enumerate(filas_)}
    for k in range(veces):
        az_ = random.Random(40 + k)
        marcas = {(i, list(filas_[i][0]).index(L)): 0.85 for i, letras in esperado_.items() for L in letras}
        img = omr_foto.rellenar(omr_foto.pagina_en_grises(pdf_, 0, 8), [{"letras": f[0], "pos": f[5:]} for f in filas_], 0, marcas, 8, az_)
        foto = omr_foto.poner_en_mesa(img, (1200, 1600), az_, 1.0)
        if efecto:
            foto = efecto(foto, az_)
        ruta_ = TMP / f"d{k}.gray"
        ruta_.write_bytes(foto.tobytes())
        casos_.append({"nombre": f"d{k}", "gris": str(ruta_), "w": foto.width, "h": foto.height, "datos": d_})
    mal = callado = total = 0
    for r in node("omr_leer.mjs", casos_):
        if not r["ok"]:
            return len(filas_) * veces, len(filas_) * veces, len(filas_) * veces
        for f in r["filas"]:
            total += 1
            if sorted(f["marcadas"]) != esperado_[f["fila"]]:
                mal += 1
                callado += not f["dudosa"]
    return mal, callado, total


def sombra(foto, az_):
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    W, H = foto.size
    s = Image.new("L", (W, H), 255)
    cx, cy = W * az_.uniform(.35, .65), H * az_.uniform(.4, .7)
    ImageDraw.Draw(s).ellipse([cx - W * .28, cy - H * .2, cx + W * .28, cy + H * .2], fill=int(255 * .4))
    return ImageChops.multiply(foto, s.filter(ImageFilter.GaussianBlur(W // 30)))


def logo_oscuro():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 20, 60)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


if NODE:
    vf = lista(*[("truefalse", {"stem": f"Afirmación {i}"}, "Verdadero") for i in range(12)])
    mal, _c, n = leer_con(*vf, lambda letras, i: [letras[i % 2]])
    ok(mal == 0, f"una evaluación SOLO de verdadero y falso, todo contestado: {mal} de {n} filas mal")
    mal, _c, n = leer_con(*vf, lambda letras, i: [letras[0]] if i == 0 else [])
    ok(mal == 0, f"y casi en blanco: {mal} de {n} filas mal")
    varias = lista(*[("multichoice", {"stem": f"P{i}", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}, "A | B | C") for i in range(10)])
    mal, _c, n = leer_con(*varias, lambda letras, i: letras[:3])
    ok(mal == 0, f"varias correctas, con tres de cuatro marcadas en todas: {mal} de {n} filas mal")
    mal, _c, n = leer_con(*varias, lambda letras, i: letras)
    ok(mal == 0, f"y con las cuatro marcadas: {mal} de {n} filas mal")
    mal, _c, n = leer_con(*cuatro(), lambda letras, i: [letras[i % 4]], sombra)
    ok(mal == 0, f"con una sombra fuerte en medio de la hoja (la del teléfono): {mal} de {n} filas mal")
    mal, _c, n = leer_con(*cuatro(), lambda letras, i: [letras[i % 4]], logo_izquierdo=logo_oscuro(), logo_derecho=logo_oscuro())
    ok(mal == 0, f"con dos logos oscuros y grandes junto a las marcas: {mal} de {n} filas mal")

# ── 4d. Lo que antes se leía mal SIN avisar ─────────────────────────────────
print("4d. Marcas falsas, papel legal y hoja curvada: o se lee bien o no se lee")


def atacar(qs, cl, ensuciar=None, deformar=None, veces=24, ppm=6, **kw):
    """Fotos con trampas. Devuelve (fotos leídas, filas mal SIN aviso). Una foto que no se lee no cuenta como error."""
    from PIL import Image, ImageDraw
    pl, po = preparar(qs, cl, float(len(qs)), **kw)
    d_, _b = enlace_de(pl, po)
    filas_ = d_["ver"][0]["f"]
    pdf_ = exportar_pdf._Dibujante(replace(pl, secciones=[s for s in pl.secciones if s.omr])).construir()[0]
    base = omr_foto.pagina_en_grises(pdf_, 0, ppm)
    casos_, esperado_ = [], {}
    for k in range(veces):
        az_ = random.Random(700 + k)
        marcas, esp = {}, {}
        for i, f in enumerate(filas_):
            if f[5]:
                continue
            j = az_.randrange(len(f[0]))
            marcas[(i, j)], esp[i] = 0.85, [f[0][j]]
        img = omr_foto.rellenar(base, [{"letras": f[0], "pos": f[5:]} for f in filas_], 0, marcas, ppm, az_).convert("L")
        W, H = img.size
        lienzo = Image.new("L", (int(W * 1.3), int(H * 1.2)), az_.choice([60, 120, 190]))
        ox, oy = (lienzo.width - W) // 2, (lienzo.height - H) // 2
        lienzo.paste(img, (ox, oy))
        if ensuciar:
            ensuciar(ImageDraw.Draw(lienzo), ox, oy, ppm, az_)
        if deformar:
            lienzo = deformar(lienzo, ppm)
        foto = omr_foto.poner_en_mesa(lienzo, (int(lienzo.width * 1.06), int(lienzo.height * 1.06)), az_, az_.choice([0, 0.5, 1]))
        ruta_ = TMP / f"t{k}.gray"
        ruta_.write_bytes(foto.tobytes())
        casos_.append({"nombre": f"t{k}", "gris": str(ruta_), "w": foto.width, "h": foto.height, "datos": d_})
        esperado_[f"t{k}"] = esp
    leidas_ = [r for r in node("omr_leer.mjs", casos_) if r["ok"]]
    callados = sum(1 for r in leidas_ for f in r["filas"] if sorted(f["marcadas"]) != esperado_[r["nombre"]][f["fila"]] and not f["dudosa"])
    return len(leidas_), callados


def cosas_en_la_mesa(d, ox, oy, ppm, az_):
    for _ in range(az_.randint(2, 4)):
        esq = az_.randrange(4)
        cx, cy = [(16, 16), (199.9, 16), (199.9, 263.4), (16, 263.4)][esq]
        sx, sy = (-1 if esq in (0, 3) else 1), (-1 if esq in (0, 1) else 1)
        lado = 8 * ppm * az_.uniform(0.6, 1.3)
        x, y = ox + (cx + sx * az_.uniform(14, 30)) * ppm, oy + (cy + sy * az_.uniform(-6, 26)) * ppm
        d.rectangle([x - lado / 2, y - lado / 2, x + lado / 2, y + lado / 2], fill=az_.randint(5, 50))


def marca_tapada_con_otra_al_lado(d, ox, oy, ppm, az_):
    esq = az_.randrange(4)
    cx, cy = [(16, 16), (199.9, 16), (199.9, 263.4), (16, 263.4)][esq]
    x, y, r = ox + cx * ppm, oy + cy * ppm, az_.uniform(7, 12) * ppm
    d.ellipse([x - r, y - r, x + r, y + r], fill=az_.randint(60, 200))
    lado = 8 * ppm
    x, y = x + (-1 if esq in (0, 3) else 1) * az_.uniform(10, 30) * ppm, y + az_.uniform(-20, 20) * ppm
    d.rectangle([x - lado / 2, y - lado / 2, x + lado / 2, y + lado / 2], fill=15)


def marca_corrida(d, ox, oy, ppm, az_):
    esq = az_.randrange(4)
    cx, cy = [(16, 16), (199.9, 16), (199.9, 263.4), (16, 263.4)][esq]
    x, y, r = ox + cx * ppm, oy + cy * ppm, 6 * ppm
    d.rectangle([x - r, y - r, x + r, y + r], fill=240)
    dx, dy, m = az_.uniform(-9, 9) * ppm, az_.uniform(-9, 9) * ppm, 4 * ppm
    d.rectangle([x + dx - m, y + dy - m, x + dx + m, y + dy + m], fill=10)


def curvada(mm):
    def f(img, ppm):
        from PIL import Image
        W, H, n = *img.size, 24
        malla = []
        for i in range(n):
            for j in range(n):
                caja = (i * W // n, j * H // n, (i + 1) * W // n, (j + 1) * H // n)
                q = []
                for x, y in ((caja[0], caja[1]), (caja[0], caja[3]), (caja[2], caja[3]), (caja[2], caja[1])):
                    q += [x, y + mm * ppm * math.sin(math.pi * y / H)]
                malla.append((caja, q))
        return img.transform((W, H), Image.MESH, malla, Image.BICUBIC, fillcolor=120)
    return f


if NODE:
    mc = lambda n: lista(*[("multichoice", {"stem": f"P{i}", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}, "B") for i in range(n)])
    n_, mal = atacar(*mc(45), ensuciar=cosas_en_la_mesa, veces=40)
    ok(mal == 0 and n_ >= 25, f"cosas cuadradas y oscuras en la mesa: {mal} filas mal sin aviso ({n_} de 40 fotos leídas)")
    n_, mal = atacar(*mc(45), ensuciar=marca_tapada_con_otra_al_lado, veces=40)
    ok(mal == 0, f"una esquina tapada y algo parecido al lado: {mal} filas mal sin aviso ({n_} de 40 leídas)")
    n_, mal = atacar(*mc(45), ensuciar=marca_corrida, veces=40)
    ok(mal == 0, f"una esquina corrida de su sitio: {mal} filas mal sin aviso ({n_} de 40 leídas)")
    for mm in (2, 4):
        n_, mal = atacar(*mc(100), deformar=curvada(mm), veces=10)
        ok(mal == 0 and n_ >= 9, f"hoja curvada {mm} mm y llena de burbujas rellenas: {mal} mal sin aviso ({n_} de 10 leídas)")
    for papel in ("legal", "a4"):
        largas = lista(*[("multichoice", {"stem": f"P{i}", "options": {k: k for k in "ABCDEFGHIJ"}}, "B") for i in range(2)])
        n_, mal = atacar(*largas, papel=papel, veces=16)
        ok(mal == 0 and n_ >= 14, f"papel {papel} con dos filas: {mal} mal sin aviso ({n_} de 16 leídas; antes la legal se leía como carta)")

QS_C, CLAVE_C = [], {}
for i in range(1, 71):
    QS_C.append({"num": i, "type": "multichoice", "data": {"stem": f"Pregunta {i}", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}, "points": 1})
    CLAVE_C[i] = {"type": "multichoice", "answer": "ABCD"[i % 4]}
# ── 4c. La cédula: la cuadrícula se lee y nunca en silencio mal ─────────────
print("4c. La cédula del estudiante")


def puntos_de_cedula(rejilla, letra, campos, az):
    """Dónde rellena el estudiante: en la primera hoja, letra y cifras; en las siguientes, las 4 últimas del asiento."""
    _hoja, vertical, paso, *p = rejilla
    lineas = [(p[2 * i] / 10, p[2 * i + 1] / 10) for i in range(len(p) // 2)]
    salida = []

    def en(linea, k):
        x, y = lineas[linea]
        d = k * paso / 100
        salida.append((x, y + d, az.uniform(0.7, 1.0)) if vertical else (x + d, y, az.uniform(0.7, 1.0)))

    if not vertical:
        for fila, cifra in enumerate(campos[2][-4:].zfill(4)):
            en(fila, int(cifra))
        return salida
    if letra:
        en(0, ["PE", "E", "N", "AV", "PI"].index(letra))
    columna = 1
    for texto, ancho in zip(campos, omr.CED_CAMPOS):
        hueco = ancho - len(texto) if az.random() < 0.5 else 0          # alineado a un lado o al otro
        for j, cifra in enumerate(texto):
            en(columna + hueco + j, int(cifra))
        columna += ancho
    return salida


def cedula_al_azar(az):
    letra = az.choice(["", "", "", "", "PE", "E", "N", "AV", "PI"])
    provincia = "" if letra in ("PE", "E", "N") else str(az.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 20]))
    return letra, (provincia, str(az.randint(1, 9999)), str(az.randint(1, 999999)))


plan_c, pos_c = preparar(QS_C, CLAVE_C, len(QS_C))
pdf_c = exportar_pdf.generar_pdf(QS_C, CLAVE_C, len(QS_C), datos()).pdf
datos_c, bytes_c = enlace_de(plan_c, pos_c)
rejillas = datos_c["ver"][0]["c"]
ok([r[:2] for r in rejillas] == [[0, 1], [1, 0]] and [len(r) for r in rejillas] == [3 + 26, 3 + 8],
   "la primera hoja lleva la cédula entera y la segunda, las 4 últimas cifras")
ok(plan_c.corregible.examen != preparar(QS_C, CLAVE_C, len(QS_C), cedula_burbujas=False)[0].corregible.examen,
   "con y sin cuadrícula son hojas distintas (identificador distinto)")
sin_ = preparar(QS_C, CLAVE_C, len(QS_C), cedula_burbujas=False)
ok("c" not in enlace_de(sin_[0], sin_[1])[0]["ver"][0], "sin cuadrícula el enlace no la menciona")
ok(tira_de(omr_foto.pagina_en_grises(pdf_c, 1, 5), 5) == omr.codigo(plan_c.corregible.examen, 0, 1), "la tira de la segunda hoja")
if NODE:
    filas_c = datos_c["ver"][0]["f"]
    casos, esperado = [], {}
    for k, (dif, ppm) in enumerate([(0, 5), (0.5, 4), (1, 4), (1, 3), (1.5, 5), (1.5, 4), (2, 5), (0.5, 3)] * 4):
        az = random.Random(4200 + k)
        pagina = k % 2
        letra, campos = cedula_al_azar(az)
        rejilla = next(r for r in rejillas if r[0] == pagina)
        marcas = {(i, f[0].index(f[1][0])): 0.9 for i, f in enumerate(filas_c) if f[5] == pagina and az.random() < 0.8}
        base = omr_foto.pagina_en_grises(pdf_c, pagina, ppm)
        img = omr_foto.rellenar(base, [{"letras": f[0], "pos": f[5:]} for f in filas_c], pagina, marcas, ppm, az,
                                sueltas=puntos_de_cedula(rejilla, letra, campos, az))
        W, H = int(215.9 * ppm * 1.12), int(279.4 * ppm * 1.12)
        ruta = TMP / f"ced{k}.gray"
        ruta.write_bytes(omr_foto.poner_en_mesa(img, (W, H), az, dif).tobytes())
        casos.append({"nombre": f"ced{k}", "gris": str(ruta), "w": W, "h": H, "datos": datos_c})
        esperado[f"ced{k}"] = ({"completa": True, "letra": letra, "provincia": campos[0], "tomo": campos[1], "asiento": campos[2]} if pagina == 0
                               else {"completa": False, "ultimas": campos[2][-4:].zfill(4)})
    leidas = node("omr_leer.mjs", casos)
    leidas_ok = [r for r in leidas if r["ok"]]
    iguales = [r for r in leidas_ok if all(r["cedula"][k] == v for k, v in esperado[r["nombre"]].items())]
    mudos = [r["nombre"] for r in leidas_ok if r not in iguales and not r["cedula"]["dudosa"]]
    ok(len(leidas_ok) >= 30, f"se encontró la hoja en {len(leidas_ok)} de {len(casos)} fotos")
    ok(len(iguales) >= len(leidas_ok) - 1, f"cédula leída igual en {len(iguales)} de {len(leidas_ok)}")
    ok(not mudos, f"ninguna cédula mal leída sin avisar ({mudos})")
    ok(all(not r["cedula"]["vacia"] for r in leidas_ok), "ninguna sale vacía")
    # sin rellenar: se sabe que está vacía, no se inventa
    az = random.Random(5)
    base = omr_foto.pagina_en_grises(pdf_c, 0, 5)
    ruta = TMP / "vacia.gray"
    foto = omr_foto.poner_en_mesa(base, (int(215.9 * 5 * 1.12), int(279.4 * 5 * 1.12)), az, 1)
    ruta.write_bytes(foto.tobytes())
    r = node("omr_leer.mjs", [{"nombre": "v", "gris": str(ruta), "w": foto.width, "h": foto.height, "datos": datos_c}])[0]
    ok(r["ok"] and r["cedula"]["vacia"] and r["cedula"]["asiento"] == "" and not r["cedula"]["dudosa"], "una cuadrícula en blanco sale vacía")

# ── 5. Versiones: cada una con su código ────────────────────────────────────
print("5. Versiones")
pv = [preparar(hoja_version=i) for i in (0, 1)]
ok(pv[0][0].corregible.version != pv[1][0].corregible.version, "cada versión lleva su número en la tira")
en = omr.empaquetar_enlace("T", "carta", [omr.version_de_hoja(pl.corregible, e, ps) for (pl, ps), e in zip(pv, ("A", "B"))])
dd = omr.desempaquetar_enlace(en["datos"])
ok([v["e"] for v in dd["ver"]] == ["A", "B"] and [v["i"] for v in dd["ver"]] == [pl.corregible.examen for pl, _ in pv], "el enlace lleva las dos versiones, cada una con su identificador")
ok(en["bytes"] < 1900, f"un examen de 14 filas con dos versiones ocupa {en['bytes']} bytes (cabe en un QR)")

# ── 6. Las rutas ────────────────────────────────────────────────────────────
print("6. /api/corregir_enlace y la opción de exportar")
cli = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}
cuerpo = {"filename": "parcial.xml", "total_points": TOTAL, "questions": QS, "answer_key": {str(k): v for k, v in CLAVE.items()},
          "datos": {"contenido": "folleto_hoja_clave", "materia": "Programación", "actividad": "Parcial 1", "institucion": "Universidad de Prueba",
                    "docente": "Ing. Ejemplo"}}
res = cli.post("/api/corregir_enlace", json=cuerpo, headers=H)
ok(res.status_code == 200, f"responde 200 ({res.status_code})")
j = res.json()
ok(j["url"].startswith("https://catedra-edu.vercel.app/corregir/#d=") and j["cabe_en_qr"] and j["versiones"][0]["filas"] == 14, "el enlace apunta al corrector y trae 14 filas")
ok(any("a mano" in a for a in j["avisos"]), "dice qué queda a mano")
dec = omr.desempaquetar_enlace(j["url"].split("#d=")[1])
ok(dec["v"] == 3 and dec["t"] == "Programación · Parcial 1" and dec["pp"] == "carta" and len(dec["ver"][0]["f"]) == 14, "el enlace se abre y tiene el título, el papel y las filas")
ok(dec["ver"][0]["m"] == round(h.manual * 100), "y lo que se califica a mano (en centésimas)")
ok(all(len(f) == 9 for f in dec["ver"][0]["f"]) and [f[5:] for f in dec["ver"][0]["f"]] == [pos[f[3]] for f in dec["ver"][0]["f"]],
   "cada fila lleva su lugar, el mismo que se midió al dibujar")
ok(dec["ver"][0]["w"] == [["12", 500], ["13", 500], ["14", 500]], "las preguntas escritas, una por una, para anotar sus puntos")
ok(len(j["codigos"]) == 1 and j["codigos"][0]["clave"] and not j["codigos"][0]["lista"] and j["listas"] == [], "sin grupos, un solo código")
# con la lista de un grupo (datos inventados)
m = cli.post("/api/materias", json={"nombre": "Programación"}, headers=H).json()["id"]
import grupos  # noqa: E402
lista = [{"cedula": f"08-{i:04d}-{i * 7:06d}", "apellidos": f"APELLIDO{i} SEGUNDO", "nombres": f"NOMBRE{i}", "retirado": i == 3} for i in range(1, 41)]
gid = grupos.guardar_lista(m, "1AB123", "4567", "II SEMESTRE", lista)
grupos.guardar_correos(gid, {e["id"]: f"estudiante.{e['id']}@correo.example" for e in grupos.leer(gid)["lista"]})
r1 = cli.post("/api/corregir_enlace", json={**cuerpo, "grupos": [gid]}, headers=H).json()
ok(r1["listas"] == [{"grupo": "1AB123 · 4567", "estudiantes": 39}], "resumen de la lista, sin el retirado")
partes = [x for u in r1["codigos"] for x in u["url"].split("#")[1].split("&") if x.startswith("g=")]
listas_dec = [omr.desempaquetar_enlace(x[2:]) for x in partes]
filas_l = [f for d in listas_dec for f in d["e"]]
ok(len(filas_l) == 39 and filas_l[0][:2] == ["-8-1-7", "APELLIDO1 SEGUNDO, NOMBRE1"] and filas_l[0][3] == 0
   and listas_dec[0]["d"] == ["correo.example"] and len({d["k"] for d in listas_dec}) == 1, "la lista viaja con cédula canónica, nombre y correo")
ok(all(len(u["url"].split("#")[1]) <= 1900 for u in r1["codigos"]), f"cada código cabe en un QR ({len(r1['codigos'])} códigos)")
nombres_al_azar = random.Random(77)


def palabra():
    return "".join(nombres_al_azar.choice("ABCDEFGHIJLMNOPRSTUVZ") for _ in range(nombres_al_azar.randint(5, 10)))


g2 = grupos.guardar_lista(m, "2CD456", "4568", "II SEMESTRE", [
    {"cedula": f"{nombres_al_azar.randint(1, 13)}-{nombres_al_azar.randint(1, 9999)}-{nombres_al_azar.randint(1, 999999)}",
     "apellidos": f"{palabra()} {palabra()}", "nombres": f"{palabra()} {palabra()}", "retirado": False} for _ in range(60)])
r2 = cli.post("/api/corregir_enlace", json={**cuerpo, "grupos": [gid, g2]}, headers=H).json()
ok(len(r2["codigos"]) >= 2 and r2["codigos"][0]["clave"] and all(u["lista"] and not u["clave"] for u in r2["codigos"][1:])
   and all(len(u["url"].split("#")[1]) <= 1900 for u in r2["codigos"]), f"con dos grupos: la evaluación y después las listas ({len(r2['codigos'])} códigos)")
ok(cli.post("/api/corregir_enlace", json={**cuerpo, "grupos": [99999]}, headers=H).status_code == 422, "un grupo que no existe: 422")
ex = {**cuerpo, "datos": {**cuerpo["datos"], "formato": "pdf", "documento": "hoja", "hoja_corregible": True}}
res = cli.post("/api/exportar_examen", json=ex, headers=H)
ok(res.status_code == 200 and res.content[:4] == b"%PDF", f"exportar la hoja corregible da un PDF ({res.status_code})")
g0 = omr_foto.pagina_en_grises(res.content, 0, 4)
ok(id_de_tira(tira_de(g0, 4)) == dec["ver"][0]["i"], "el identificador impreso en la hoja es el del enlace (lo que se exportó es lo que el QR espera)")
d2 = pdfium.PdfDocument(res.content)
ok(len(d2) >= 1 and abs(d2[0].get_width() - 612) < 1, "de página completa")
d2.close()
res_c = cli.post("/api/exportar_examen", json={**ex, "datos": {**ex["datos"], "margenes": "anchos"}}, headers=H)
g1 = omr_foto.pagina_en_grises(res_c.content, 0, 4)
ok(id_de_tira(tira_de(g1, 4)) != dec["ver"][0]["i"], "si el docente cambia el diseño después de generar el QR, el identificador impreso ya no coincide con el del enlace")
con_v = {**cuerpo, "versiones": [{"etiqueta": "A", "nums": [n for n in range(1, 15)], "puntos": {}, "total_points": TOTAL},
                                  {"etiqueta": "B", "nums": [n for n in range(14, 0, -1)], "puntos": {}, "total_points": TOTAL}]}
res = cli.post("/api/corregir_enlace", json=con_v, headers=H)
ok(res.status_code == 200 and [v["etiqueta"] for v in res.json()["versiones"]] == ["A", "B"], f"con dos versiones, el enlace lleva las dos ({res.status_code})")
ok(res.status_code == 200 and len(omr.desempaquetar_enlace(res.json()["url"].split("#d=")[1])["ver"]) == 2, "y se abre con ambas")
rep = {**con_v, "versiones": [con_v["versiones"][0], {**con_v["versiones"][1], "etiqueta": "a"}]}
ok(cli.post("/api/corregir_enlace", json=rep, headers=H).status_code == 422, "dos versiones con el mismo nombre: 422")
solo_mano = {**cuerpo, "questions": [{**QS[13], "num": 1}], "answer_key": {"1": CLAVE[14]}, "total_points": 5.0}
res = cli.post("/api/corregir_enlace", json=solo_mano, headers=H)
ok(res.status_code == 422 and "cámara" in res.json()["detail"], f"si nada se puede calificar con la cámara: 422 que lo explica ({res.status_code})")
res = cli.post("/api/corregir_enlace", json={**cuerpo, "questions": grande, "answer_key": {str(k): v for k, v in cg.items()}, "total_points": 1500.0}, headers=H)
ok(res.status_code == 422 and "máximo" in res.json()["detail"], f"si no cabe en el tope de páginas: 422 con el tope ({res.status_code})")
ok(cli.post("/api/corregir_enlace", json={**cuerpo, "answer_key": {"x": 1}}, headers=H).status_code == 422, "una clave que no es número: 422")
ok(cli.post("/api/corregir_enlace", json={**cuerpo, "total_points": -1}, headers=H).status_code == 422, "un total negativo: 422")
ok(cli.post("/api/corregir_enlace", json=cuerpo).status_code in (401, 403), "sin token no responde")
ok(cli.post("/api/corregir_enlace", json=cuerpo, headers={**H, "Origin": "https://ajeno.example"}).status_code in (401, 403), "con un Origin ajeno no responde")

ex_w = {**ex, "datos": {**ex["datos"], "formato": "word"}}
res = cli.post("/api/exportar_examen", json=ex_w, headers=H)
ok(res.status_code == 200 and res.content[:2] == b"PK", f"y también en Word ({res.status_code})")
ex_f = {**ex, "datos": {**ex["datos"], "plegado": True}}
res = cli.post("/api/exportar_examen", json=ex_f, headers=H)
ok(res.status_code == 200, f"con el modo folleto no falla: sale la hoja de siempre ({res.status_code})")
ex_z = {**ex, "datos": {**ex["datos"], "formato": "ambos"}}
res = cli.post("/api/exportar_examen", json=ex_z, headers=H)
ok(res.status_code == 200 and zipfile.is_zipfile(io.BytesIO(res.content)), "PDF y Word juntos: un ZIP")
ev = {"filename": "parcial.xml", "total_points": TOTAL, "questions": QS, "answer_key": cuerpo["answer_key"], "datos": ex["datos"],
      "versiones": con_v["versiones"]}
res = cli.post("/api/exportar_versiones", json=ev, headers=H)
ok(res.status_code == 200 and zipfile.is_zipfile(io.BytesIO(res.content)), f"las versiones también salen con hoja corregible ({res.status_code})")
if res.status_code == 200:
    z = zipfile.ZipFile(io.BytesIO(res.content))
    enlace_v = omr.desempaquetar_enlace(cli.post("/api/corregir_enlace", json=con_v, headers=H).json()["url"].split("#d=")[1])
    codigos = []
    for nombre in sorted(n for n in z.namelist() if n.lower().endswith(".pdf")):
        g = omr_foto.pagina_en_grises(z.read(nombre), 0, 4)
        codigos.append((nombre, tira_de(g, 4)))
    ok(len(codigos) >= 2, f"un PDF por versión ({len(codigos)})")
    ok(len({tuple(b) for _n, b in codigos}) == len(codigos), "y cada una lleva un código distinto en la tira")
    ok([id_de_tira(b) for _n, b in codigos] == [v["i"] for v in enlace_v["ver"]], "con el identificador que el enlace espera para esa versión")

# ── Columnas a plomo, también pasada la pregunta 100 ────────────────────────
print("Columnas de la hoja")
largas = [{"num": i, "type": "multichoice", "data": {"stem": f"P {i}", "options": {k: f"Op {k}" for k in "ABCD"}}, "points": 1} for i in range(1, 106)]
cl_largas = {i: {"type": "multichoice", "answer": "Op A"} for i in range(1, 106)}
plan_l, pos_l = preparar(qs=largas, clave=cl_largas, total=105.0)
xs = sorted({p[1] for p in pos_l.values()})
paginas_l = max(p[0] for p in pos_l.values()) + 1
ok(len(xs) == 4 and max(abs((xs[k + 1] - xs[k]) - (xs[1] - xs[0])) for k in range(3)) <= 1 and paginas_l == 2,
   f"las 105 filas caben en 2 hojas, en 4 columnas exactas y parejas, también de la 100 en adelante (hojas: {paginas_l}, x: {xs})")


def parejas_a_lo_ancho(plan_, pos_):
    """Cada bloque reparte su ancho en columnas iguales: todas las filas empiezan en «margen + j/k del ancho» (k de 1 a 4)."""
    x0, ancho_ = min(p[1] for p in pos_.values()), plan_.geo.ancho / 72 * 254       # décimas de mm
    return all(any(abs(p[1] - x0 - ancho_ * j / k) <= 1.5 for k in (1, 2, 3, 4) for j in range(k)) for p in pos_.values())


ocho = [{**q, "data": {**q["data"], "options": {k: f"Op {k}" for k in "ABCDEFGH"}}} for q in largas[:20]]
mixtas = ocho + [{"num": i, "type": "truefalse", "data": {"stem": f"A {i}"}, "points": 1} for i in range(21, 31)]
cl_mixtas = {**{i: cl_largas[i] for i in range(1, 21)}, **{i: {"type": "truefalse", "answer": "Falso"} for i in range(21, 31)}}
p_x, pos_x = preparar(qs=mixtas, clave=cl_mixtas, total=30.0, partes=True)
sm = {p[1] for k, p in pos_x.items() if int(k) <= 20}
vf = {p[1] for k, p in pos_x.items() if int(k) > 20}
ok(len(vf) > len(sm) and min(vf) == min(sm) and parejas_a_lo_ancho(p_x, pos_x),
   f"cada parte usa las columnas que le caben: verdadero o falso, más que la selección múltiple ({sorted(sm)} y {sorted(vf)})")


pareo = largas[:12] + [{"num": 13, "type": "matching", "data": {"stem": "Une", "col_a": {"1": "a", "2": "b", "3": "c", "4": "d"},
                                                     "col_b": {"a": "w", "b": "x", "c": "y", "d": "z"}}, "points": 4}]
cl_pareo = {**{i: cl_largas[i] for i in range(1, 13)}, 13: {"type": "matching", "answer": "1-a; 2-b; 3-c; 4-d", "pairs": {"1": "a", "2": "b", "3": "c", "4": "d"}}}
for opciones_b in (3, 8, 11):                   # un emparejamiento angosto o ancho no cambia las columnas de las demás
    letras = "abcdefghijk"[:opciones_b]
    ancho = largas[:12] + [{"num": 13, "type": "matching", "data": {"stem": "Une", "col_a": {"1": "a", "2": "b", "3": "c"},
                                                          "col_b": {c: f"v{c}" for c in letras}}, "points": 3}]
    cl_ancho = {**{i: cl_largas[i] for i in range(1, 13)}, 13: {"type": "matching", "answer": "1-a; 2-b; 3-c", "pairs": {"1": "a", "2": "b", "3": "c"}}}
    p_w, pos_w = preparar(qs=ancho, clave=cl_ancho, total=15.0)
    columnas_resto = {p[1] for k, p in pos_w.items() if "." not in k}
    ok(len(columnas_resto) >= 3 and parejas_a_lo_ancho(p_w, pos_w),
       f"con {opciones_b} opciones en la columna B, la selección múltiple conserva sus columnas y todo empieza parejo ({sorted(columnas_resto)})")


def columnas_de_rayas(estilo_n):
    from plan_impreso import Huecos
    plan_r = construir_plan(largas[:estilo_n], cl_largas, float(estilo_n), datos(hoja_corregible=False, hoja_estilo="rayas"))
    bloques, filas_x = [b for s in plan_r.secciones if s.id == "hoja" for b in s.bloques], []
    while bloques:
        b = bloques.pop(0)
        if isinstance(b, Huecos):
            filas_x += [tuple(round(x, 2) for x, *_resto in linea) for linea in b.lineas]
        bloques += list(getattr(b, "hijos", []))
    return filas_x


for cuantas in (14, 105):
    filas_x = columnas_de_rayas(cuantas)
    ancha = max(filas_x, key=len)
    ok(bool(ancha) and all(f == ancha[:len(f)] for f in filas_x), f"hoja de rayas con {cuantas}: todos los renglones usan las mismas columnas")
if NODE:
    datos_l, _b = enlace_de(plan_l, pos_l)
    filas_l = datos_l["ver"][0]["f"]
    pdf_l = exportar_pdf.generar_pdf(largas, cl_largas, 105.0, datos()).pdf
    casos, esperado = [], {}
    for pagina in range(paginas_l):
        c, e = foto_de(pdf_l, pagina, filas_l, random.Random(40 + pagina), 0.5, 4, f"col{pagina}")
        casos.append({**c, "datos": datos_l})
        esperado[c["nombre"]] = e
    leidas = node("omr_leer.mjs", casos)
    mal = [(r["nombre"], f["fila"] + 1) for r in leidas if r["ok"] for f in r["filas"] if sorted(f["marcadas"]) != esperado[r["nombre"]].get(f["fila"], [])]
    leidas_n = sum(len(r["filas"]) for r in leidas if r["ok"])
    ok(all(r["ok"] for r in leidas) and leidas_n == 105 and not mal, f"las {paginas_l} hojas se leen sin errores en sus cuatro columnas ({leidas_n} filas, mal: {mal})")

# ── 7. La hoja se autoajusta y la clave se escanea ──────────────────────────
print("7. El reparto aprovecha la hoja y la clave es la misma hoja rellena")
ancha, c_ancha = [], {}


def otra(tipo, data, respuesta):
    n = len(ancha) + 1
    ancha.append({"num": n, "type": tipo, "data": data, "points": 1})
    c_ancha[n] = {"type": tipo, "answer": respuesta}


for i in range(50):
    otra("multichoice", {"stem": f"Pregunta {i}", "options": {L: f"opción {L}" for L in "ABCDEF"}}, "B")
for _ in range(2):
    otra("matching", {"stem": "Relacione", "col_a": {str(k): f"concepto {k}" for k in range(1, 11)},
                      "col_b": {L: f"definición {L}" for L in "abcdefghijk"}}, "; ".join(f"{k}-{'abcdefghij'[k - 1]}" for k in range(1, 11)))
    c_ancha[len(ancha)]["pairs"] = {str(k): "abcdefghij"[k - 1] for k in range(1, 11)}
for _ in range(2):
    otra("cloze", {"text": " ".join(f"parte [{L}: uno / dos / tres]" for L in "ABCDEFGHIJ")}, "; ".join(f"{L}. uno" for L in "ABCDEFGHIJ"))
otra("shortanswer", {"stem": "Capital de Panamá"}, "una respuesta muy larga que no cabe en la raya de la hoja de respuestas ni con la letra chica " * 2)
otra("essay", {"stem": "Explique."}, "")
largo = datos(papel="legal", partes=True, clave_comentada=True)
p_h, pos_h = exportar_pdf.preparar_plan(ancha, c_ancha, 100.0, replace(largo, documento="hoja"))
n_hojas = max(v[0] for v in pos_h.values()) + 1
ok(n_hojas == 2 and len(pos_h) == 90,
   f"50 de seis opciones, dos pareos de once letras y dos de completar (90 filas) caben en 2 hojas de oficio (salen {n_hojas}, {len(pos_h)} filas; con una sola columna eran 5)")
columnas = {f"{n} opciones": len({pos_h[f.etiqueta][1] for f in p_h.corregible.filas if len(f.letras) == n}) for n in (6, 11, 3)}
ok(0 < columnas["11 opciones"] < columnas["3 opciones"] and parejas_a_lo_ancho(p_h, pos_h), f"cada bloque usa las columnas que le caben, repartidas parejo ({columnas})")
p_c, pos_c = exportar_pdf.preparar_plan(ancha, c_ancha, 100.0, replace(largo, documento="clave"))
sec_c = next(s for s in p_c.secciones if s.omr)
med = exportar_pdf._Dibujante(replace(p_c, secciones=[sec_c]))
med.construir()
reales = med.posiciones({f.etiqueta: len(f.letras) for f in p_c.corregible.filas})
ok(pos_c == pos_h and reales == pos_h and med.rejillas_de_cedula() == p_h.corregible.rejillas,
   "en la clave cada burbuja y cada casilla de cédula cae exactamente donde en la hoja, aun con respuestas largas y desarrollo")
ok(p_c.corregible.examen == p_h.corregible.examen and med.paginas_omr == n_hojas, "y lleva la misma tira de código y las mismas páginas")
pdf_c = exportar_pdf.generar_pdf(ancha, c_ancha, 100.0, replace(largo, documento="clave")).pdf
ok(all(tira_de_alto(pdf_c, k) == omr.codigo(p_h.corregible.examen, 0, k) for k in range(n_hojas)), "cada página de la clave sale con sus marcas y su tira")
ok(any(not s.omr and s.bloques for s in p_c.secciones) and len(pdfium.PdfDocument(pdf_c)) > n_hojas,
   "la respuesta que no cabe y los comentarios van después, en páginas sin marcas")
todo = exportar_pdf.preparar_plan(ancha, c_ancha, 100.0, replace(largo, documento=""))[0]
ok([s.id for s in todo.secciones if s.omr] == ["hoja", "clave"] and todo.corregible.examen == p_h.corregible.examen,
   "pidiendo todo junto, hoja y clave salen con las mismas marcas y el mismo identificador")

print("8. Medir sin pintar da lo mismo y la vista previa no rehace el PDF al pasar de página")
pintado, medido = (exportar_pdf._Dibujante(replace(p_h, secciones=[next(s for s in p_h.secciones if s.omr)])) for _ in range(2))
pintado.construir()
medido.construir(solo_medir=True)
cuantas = {f.etiqueta: len(f.letras) for f in p_h.corregible.filas}
ok(medido.posiciones(cuantas) == pintado.posiciones(cuantas) and medido.rejillas_de_cedula() == pintado.rejillas_de_cedula()
   and medido.paginas_omr == pintado.paginas_omr, "cada burbuja, cada casilla de cédula y la cuenta de páginas salen iguales")
import rutas_pdf  # noqa: E402
veces, generar = [], exportar_pdf.generar_pdf
exportar_pdf.generar_pdf = lambda *a, **k: (veces.append(1), generar(*a, **k))[1]
try:
    cuerpo = dict(filename="previa.txt", questions=ancha, answer_key={str(k): v for k, v in c_ancha.items()}, total_points=100.0)
    pedir = lambda documento, pagina: rutas_pdf._vista_previa_sync(
        rutas_pdf.ExportarPdfRequest(**cuerpo, datos={"contenido": "folleto_hoja_clave", "documento": documento}), c_ancha, pagina)
    una, dos = pedir("examen", 1), pedir("examen", 2)
    pedir("clave", 1)
    otra_vez = pedir("examen", 1)
finally:
    exportar_pdf.generar_pdf = generar
ok(len(veces) == 2 and una[0] != dos[0] and una[0] == otra_vez[0],
   f"pasar de página o volver a un documento reutiliza el PDF ya armado ({len(veces)} armados para 4 peticiones)")

# ── 9. Marcas imperfectas, clave corregida, códigos en partes y número de estudiante (3.25) ─────────────────
print("9. Marcas imperfectas, clave corregida después de imprimir, varios códigos y número de estudiante")
import exportar_pdf as _exportar  # noqa: E402
import listas  # noqa: E402

QS_M = [{"num": i, "type": "multichoice", "data": {"stem": f"Pregunta {i}", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}, "points": 1}
        for i in range(1, 41)]
CL_M = {i: {"type": "multichoice", "answer": "ABCD"[i % 4]} for i in range(1, 41)}
pedir_enlace = lambda qs, clave, **datos_: rutas_pdf._enlace_corregir_sync(rutas_pdf.CorregirEnlaceRequest(
    filename="m", total_points=len(qs), questions=qs, answer_key={str(k): v for k, v in clave.items()}, datos={**BASE, **datos_}), clave)
abrir_enlace = lambda r: omr.desempaquetar_enlace(r["url"].split("#d=")[1].split("&")[0])


def foto_marcada(pdf_, filas, pagina, dibujar, az, nombre, ppm=5, dif=0.7, sueltas=()):
    """Una foto de la página con las marcas que dibuje `dibujar(ImageDraw, x_px, y_px, radio_px, fila)`."""
    from PIL import ImageDraw
    img = omr_foto.rellenar(omr_foto.pagina_en_grises(pdf_, pagina, ppm), [], pagina, {}, ppm, az, sueltas=sueltas)
    d = ImageDraw.Draw(img)
    for i, f in enumerate(filas):
        if f[5] == pagina:
            dibujar(d, i, f, lambda j, f=f: tuple(v * ppm for v in omr.centro_de_burbuja(f[5:], j)), omr.RADIO_BURBUJA * ppm)
    foto = omr_foto.poner_en_mesa(img, (int(215.9 * ppm * 1.12), int(279.4 * ppm * 1.12)), az, dif)
    ruta = TMP / f"{nombre}.gray"
    ruta.write_bytes(foto.tobytes())
    return {"nombre": nombre, "gris": str(ruta), "w": foto.width, "h": foto.height}


if NODE:
    d_m = abrir_enlace(pedir_enlace(QS_M, CL_M))
    filas_m_ = d_m["ver"][0]["f"]
    pdf_m_ = _exportar.generar_pdf(QS_M, CL_M, 40, datos()).pdf
    elegida = {i: (i * 7) % 4 for i in range(len(filas_m_)) if i % 8 != 5}        # una de cada ocho queda en blanco

    def equis(d, i, f, centro, r):
        if i in elegida:
            x, y = centro(elegida[i])
            for dx in (-1, 1):
                d.line([x - dx * r * 0.75, y - r * 0.75, x + dx * r * 0.75, y + r * 0.75], fill=40, width=max(2, int(r * 0.28)))

    def chulo(d, i, f, centro, r):
        if i in elegida:
            x, y = centro(elegida[i])
            d.line([x - r * 0.75, y, x - r * 0.15, y + r * 0.65, x + r * 0.95, y - r * 0.85], fill=40, width=max(2, int(r * 0.28)), joint="curve")

    for nombre, forma in (("una X", equis), ("un chulo", chulo)):
        leidas = node("omr_leer.mjs", [{**foto_marcada(pdf_m_, filas_m_, 0, forma, random.Random(70 + k), f"marca{k}{forma.__name__}"), "datos": d_m}
                                       for k in range(4)])
        pares = [(f, [filas_m_[f["fila"]][0][elegida[f["fila"]]]] if f["fila"] in elegida else []) for r in leidas if r["ok"] for f in r["filas"]]
        marcadas = [(f, e) for f, e in pares if e]
        bien = sum(1 for f, e in marcadas if f["marcadas"] == e)
        ok(bien >= len(marcadas) * 0.9, f"con {nombre} se lee la respuesta en {bien} de {len(marcadas)} filas")
        ok(all(f["marcadas"] in ([], e) for f, e in marcadas), f"con {nombre} nunca se toma otra letra")
        ok(all(f["dudosa"] for f, e in marcadas if f["marcadas"] != e), f"con {nombre}, lo que no se leyó queda señalado")
        ok(sum(1 for f, e in pares if not e and f["marcadas"]) <= 1, f"con {nombre}, las filas en blanco siguen en blanco")

    # El docente acepta una segunda respuesta DESPUÉS de imprimir: la hoja ya impresa se sigue leyendo
    cl_dos = {**CL_M, 2: {"type": "multichoice", "answer": "A | C"}}
    d_dos = abrir_enlace(pedir_enlace(QS_M, cl_dos))
    impreso = _exportar.preparar_plan(QS_M, CL_M, 40, datos())[0].corregible.examen

    def lleno(d, i, f, centro, r):
        x, y = centro(0)
        d.ellipse([x - r * 0.85, y - r * 0.85, x + r * 0.85, y + r * 0.85], fill=30)

    res = node("omr_leer.mjs", [{**foto_marcada(pdf_m_, filas_m_, 0, lleno, random.Random(5), "vieja"), "datos": d_dos}])[0]
    ok(res["ok"] and res["examen"] == impreso and all(f["marcadas"] == ["A"] and not f["dudosa"] for f in res["filas"]),
       f"tras aceptar una segunda respuesta, el código nuevo lee la hoja ya impresa ({res.get('motivo') or 'leída'})")

    # Número de estudiante en vez de cédula
    d_n = abrir_enlace(pedir_enlace(QS_M, CL_M, identificacion="numero", cifras_numero=8))
    pdf_n = _exportar.generar_pdf(QS_M, CL_M, 40, datos(cifras_numero=8)).pdf
    rej = d_n["ver"][0]["c"][0]
    numero = "00451207"
    marcas_num = [(rej[3 + 2 * i] / 10, rej[4 + 2 * i] / 10 + int(c) * rej[2] / 100, 0.9) for i, c in enumerate(numero)]
    res = node("omr_leer.mjs", [{**foto_marcada(pdf_n, d_n["ver"][0]["f"], 0, lleno, random.Random(6), "numero", sueltas=marcas_num), "datos": d_n}])[0]
    ok(rej[1] == 2 and res["ok"] and res["cedula"].get("numero") == numero and not res["cedula"]["dudosa"],
       f"el número de estudiante se lee de su cuadrícula ({res.get('cedula', res.get('motivo'))})")

    # Una evaluación grande: varios códigos que el teléfono junta
    QS_G = [{"num": i, "type": "multichoice", "data": {"stem": f"Pregunta número {i}", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}, "points": 1}
            for i in range(1, 161)]
    CL_G = {i: {"type": "multichoice", "answer": "ABCD"[i % 4]} for i in range(1, 161)}
    r = rutas_pdf._enlace_corregir_sync(rutas_pdf.CorregirEnlaceRequest(
        filename="g", total_points=160, questions=QS_G, answer_key={str(k): v for k, v in CL_G.items()}, datos=BASE,
        versiones=[{"etiqueta": e, "nums": list(range(1, 161)), "total_points": 160} for e in "ABC"]), CL_G)
    urls = [c["url"] for c in r["codigos"]]
    ok(len(urls) > 1 and all(c.get("parte") for c in r["codigos"]) and all(len(u.split("#")[1]) <= rutas_pdf.LIMITE_QR for u in urls),
       f"una evaluación grande sale en {len(urls)} códigos, cada uno legible")
    ok(r["url"].split("#")[1].startswith("d="), "y «Copiar enlace» da el enlace entero")
    junto = node("omr_partes.mjs", list(reversed(urls)))
    ok(junto["texto"] == r["url"].split("#")[1] and junto["faltaban"] == len(urls) - 1,
       "el teléfono los junta, en cualquier orden, y queda el mismo enlace")

    ok(len(listas.leer_lista([["MATRÍCULA", "NOMBRE"], ["004512", "Pérez, Ana"]])["estudiantes"]) == 1
       and len(listas.leer_lista([["Número de estudiante", "Nombre"], ["4513", "Gómez, Luis"]])["estudiantes"]) == 1,
       "la lista del grupo puede traer matrícula o número de estudiante")
    las_dos = listas.leer_lista([["MATRÍCULA", "CÉDULA", "NOMBRE"], ["004512", "8-123-456", "Pérez, Ana"]])
    ok(las_dos["estudiantes"][0]["cedula"] == "8-123-456", "con matrícula y cédula en la lista, manda la cédula")

print()
if fallas:
    print(f"{len(fallas)} FALLA(S):")
    for f in fallas:
        print("  -", f)
    sys.exit(1)
print("TODO OK")
