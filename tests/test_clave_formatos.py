"""
test_clave_formatos.py — La clave que trae el documento se lee SIEMPRE, sea cual sea su forma (3.27).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_clave_formatos.py

Motivo (15-dic-2026): un Word con la clave al final «Parte I: 1-b, 2-b… / Parte II: 1-D… / Parte III: 1-C, 2-F (…)»
salió con las respuestas «deducidas por la IA» y el verdadero o falso sin ninguna. La numeración reinicia en cada
parte y el motor, ante números repetidos, no tocaba nada. Si el documento trae la clave, el programa tiene que leerla.

La IA se simula en el PEOR caso: transcribe bien las preguntas pero no marca ninguna respuesta ni copia la clave. Todo lo
que salga con respuesta salió del documento (`from_key`) y tiene que ser LA correcta. Cada forma se prueba en Word y TXT.
Y las trampas: una clave que no es de este examen, o que no cuadra, no se aplica (nunca una respuesta inventada).
Sin red ni la clave de Gemini.
"""

import copy
import io
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402

import pipeline  # noqa: E402

fallas = 0
resumen_fallas = []


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    if not cond:
        fallas += 1
        resumen_fallas.append(msg)


class ProveedorSimulado:
    def comprobar_listo(self):
        return None


pipeline.ia_proveedor.proveedor_actual = lambda: ProveedorSimulado()
pipeline.NORMALIZER_MODE = "json"
pipeline.extract_missing = lambda *a, **k: []

VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
         "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "",
         "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False,
         "pagina": 1, "confianza": "alta"}

# ── El examen: contenido neutro, con la respuesta de cada pregunta conocida ──
MC = [  # (enunciado, opciones, índice de la correcta)
    ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"], 1),
    ("¿Qué gas absorben las plantas en la fotosíntesis?", ["Oxígeno", "Nitrógeno", "Dióxido de carbono", "Helio"], 2),
    ("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco", "Ocho", "Siete"], 0),
    ("¿Qué órgano bombea la sangre en el cuerpo humano?", ["Pulmón", "Hígado", "Riñón", "Corazón"], 3),
    ("¿En qué unidad se mide la resistencia eléctrica?", ["Voltio", "Ohmio", "Amperio", "Vatio"], 1),
    ("¿Qué instrumento mide la presión atmosférica?", ["Termómetro", "Higrómetro", "Barómetro", "Anemómetro"], 2),
    ("¿Cuál es el metal líquido a temperatura ambiente?", ["Hierro", "Mercurio", "Cobre", "Plomo"], 1),
    ("¿Qué científico formuló la ley de la gravitación universal?", ["Newton", "Darwin", "Pasteur", "Mendel"], 0),
]
VF = [("El agua hierve a 100 grados Celsius al nivel del mar.", True),
      ("La Luna tiene luz propia que emite durante la noche.", False),
      ("El sonido se propaga más rápido en el aire que en el agua.", False),
      ("Un triángulo equilátero tiene sus tres lados iguales.", True),
      ("La fotosíntesis ocurre en los cloroplastos de las células vegetales.", True),
      ("Los mamíferos ponen huevos con cáscara dura sin excepción alguna.", False)]
PAREO_A = ["Capital de Francia", "Capital de Japón", "Capital de Italia", "Capital de Egipto", "Capital de Perú"]
PAREO_B = ["Roma", "El Cairo", "Lima", "París", "Tokio"]          # la B, en el orden del documento
PAREO = {1: "D", 2: "E", 3: "A", 4: "B", 5: "C"}                  # letra de la B de cada ítem de la A
CORTAS = [("¿Cómo se llama el paso del agua líquida a vapor?", "Evaporación"),
          ("¿Cómo se llama el instrumento que mide la temperatura?", "Termómetro")]
LET = "abcd"


def pregunta_mc(orden, e, ops):
    return {**VACIA, "orden": orden, "tipo": "multichoice", "enunciado": e,
            "opciones": [{"letra_original": LET[j], "texto": o, "correcta": False} for j, o in enumerate(ops)]}


# Cada parte: (id, tipo, cuántas, título). La numeración dentro de la parte siempre empieza en 1.
def partes(con_cortas=False):
    p = [("I", "mc", 6), ("II", "pareo", 5), ("III", "vf", 6)]
    if con_cortas:
        p.append(("IV", "corta", 2))
    return p


def payload(con_cortas=False):
    pre = []
    for i, (e, ops, _c) in enumerate(MC[:6], 1):
        pre.append(pregunta_mc(i, e, ops))
    pre.append({**VACIA, "orden": len(pre) + 1, "tipo": "matching",
                "enunciado": "Escriba en la línea la letra de la columna B que corresponda a cada término de la columna A.",
                "items_izquierda": PAREO_A, "items_derecha": PAREO_B})
    for e, _v in VF:
        pre.append({**VACIA, "orden": len(pre) + 1, "tipo": "truefalse", "enunciado": e})
    if con_cortas:
        for e, _r in CORTAS:
            pre.append({**VACIA, "orden": len(pre) + 1, "tipo": "shortanswer", "enunciado": e})
    return {"es_examen": True, "preguntas": pre}


def esperado(con_cortas=False):
    """{número global de pregunta: respuesta esperada (texto como queda en answer_key)}"""
    out, n = {}, 0
    for e, ops, c in MC[:6]:
        n += 1
        out[n] = ops[c]
    n += 1
    out[n] = "; ".join(f"{a}-{PAREO_B_LETRA[b]}" for a, b in PAREO.items())
    for _e, v in VF:
        n += 1
        out[n] = "verdadero" if v else "falso"
    if con_cortas:
        for _e, r in CORTAS:
            n += 1
            out[n] = r
    return out


# La letra de la B del documento (A, B, C…) es la posición de cada texto en PAREO_B; el motor la guarda con la letra
# interna de la columna B (a, b, c… en el orden de la IA). Aquí se compara con la letra del documento.
PAREO_B_LETRA = {chr(65 + i): chr(97 + i) for i in range(len(PAREO_B))}


# ── Cómo se escribe cada título de parte (en el examen y, igual, en la clave) ──
def titulo_parte(estilo, pid, nombre, pts):
    n = {"I": 1, "II": 2, "III": 3, "IV": 4}[pid]
    return {
        "parte_punto": f"Parte {pid}. {nombre} ({pts} puntos)",
        "romana_antes": f"{pid} PARTE: {nombre.upper()}",
        "seccion_letra": f"Sección {'ABCD'[n - 1]}: {nombre}",
        "parte_numero": f"Parte {n} - {nombre}",
        "bloque": f"BLOQUE {n}. {nombre}",
    }[estilo]


def rotulo_parte(estilo, pid):
    n = {"I": 1, "II": 2, "III": 3, "IV": 4}[pid]
    return {"parte_punto": f"Parte {pid}", "romana_antes": f"{pid} PARTE", "seccion_letra": f"Sección {'ABCD'[n - 1]}",
            "parte_numero": f"Parte {n}", "bloque": f"BLOQUE {n}"}[estilo]


NOMBRES = {"mc": "Selección múltiple", "pareo": "Pareo", "vf": "Cierto o falso", "corta": "Respuesta corta"}


def cuerpo(estilo_parte, con_cortas=False, numeracion="parte"):
    """El examen como bloques: ('p', texto) o ('t', filas). `numeracion`: 'parte' reinicia en cada parte, 'global'
    sigue contando."""
    b = [("p", "Examen de Ciencias Naturales"), ("p", "Nombre: ______  Fecha: ______  Puntaje total: 30 puntos")]
    g = 0
    for pid, tipo, n in partes(con_cortas):
        b.append(("p", titulo_parte(estilo_parte, pid, NOMBRES[tipo], 10)))
        if tipo == "mc":
            b.append(("p", "Escoja la única respuesta correcta."))
            for i, (e, ops, _c) in enumerate(MC[:6], 1):
                g += 1
                b.append(("p", f"{g if numeracion == 'global' else i}. {e}"))
                b += [("p", f"{LET[j]}) {o}") for j, o in enumerate(ops)]
        elif tipo == "pareo":
            b.append(("p", "Escriba en la línea la letra de la columna B que corresponda a cada término de la columna A."))
            filas = [["#", "Columna A", "Respuesta"]]
            for i, t in enumerate(PAREO_A, 1):
                filas.append([str(i), t, ""])
            b.append(("t", filas))
            b.append(("p", "Columna B"))
            b += [("p", f"{chr(65 + j)}) {t}") for j, t in enumerate(PAREO_B)]
            g += 1
        elif tipo == "vf":
            b.append(("p", "Escriba C si es cierto o F si es falso."))
            for i, (e, _v) in enumerate(VF, 1):
                g += 1
                b.append(("p", f"{g if numeracion == 'global' else i}. {e}"))
        else:
            for i, (e, _r) in enumerate(CORTAS, 1):
                g += 1
                b.append(("p", f"{g if numeracion == 'global' else i}. {e}"))
    return b


def valor_tf(v, forma):
    return {"CF": "C" if v else "F", "VF": "V" if v else "F", "palabra": "Verdadero" if v else "Falso",
            "cierto": "Cierto" if v else "Falso"}[forma]


def pares_pareo(sep="-", mayus=True):
    return ", ".join(f"{a}{sep}{(b if mayus else b.lower())}" for a, b in PAREO.items())


# ── Cómo se escribe la clave (cada forma devuelve bloques) ──
def clave_por_partes_linea(estilo_parte, con_cortas=False, tf="CF", nota_tf=True, titulo="Clave de respuestas"):
    b = [("p", titulo)]
    mc = ", ".join(f"{i}-{LET[c]}" for i, (_e, _o, c) in enumerate(MC[:6], 1))
    tfs = []
    for i, (_e, v) in enumerate(VF, 1):
        x = f"{i}-{valor_tf(v, tf)}"
        if nota_tf and not v:
            x += " (afirmación corregida: es falsa porque la idea no se cumple)"
        tfs.append(x)
    b.append(("p", f"{rotulo_parte(estilo_parte, 'I')}: {mc}"))
    b.append(("p", f"{rotulo_parte(estilo_parte, 'II')}: {pares_pareo()}"))
    b.append(("p", f"{rotulo_parte(estilo_parte, 'III')}: {', '.join(tfs)}"))
    if con_cortas:
        b.append(("p", f"{rotulo_parte(estilo_parte, 'IV')}: 1-Evaporación, 2-Termómetro"))
    return b


def clave_por_partes_renglones(estilo_parte, con_cortas=False):
    """Título de parte en su renglón y una respuesta por renglón."""
    b = [("p", "Respuestas")]
    b.append(("p", rotulo_parte(estilo_parte, "I")))
    b += [("p", f"{i}. {LET[c]}") for i, (_e, _o, c) in enumerate(MC[:6], 1)]
    b.append(("p", rotulo_parte(estilo_parte, "II")))
    b += [("p", f"{a}. {x}") for a, x in PAREO.items()]
    b.append(("p", rotulo_parte(estilo_parte, "III")))
    b += [("p", f"{i}. {'Verdadero' if v else 'Falso'}") for i, (_e, v) in enumerate(VF, 1)]
    if con_cortas:
        b.append(("p", rotulo_parte(estilo_parte, "IV")))
        b += [("p", f"{i}. {r}") for i, (_e, r) in enumerate(CORTAS, 1)]
    return b


def clave_por_partes_dos_puntos(estilo_parte, con_cortas=False):
    """«Parte I» y debajo, en un solo renglón, las respuestas separadas por espacios («1-b 2-c …»)."""
    b = [("p", "CLAVE DE RESPUESTAS")]
    b.append(("p", rotulo_parte(estilo_parte, "I")))
    b.append(("p", " ".join(f"{i}-{LET[c]}" for i, (_e, _o, c) in enumerate(MC[:6], 1))))
    b.append(("p", rotulo_parte(estilo_parte, "II")))
    b.append(("p", " ".join(f"{a}-{x}" for a, x in PAREO.items())))
    b.append(("p", rotulo_parte(estilo_parte, "III")))
    b.append(("p", " ".join(f"{i}-{'V' if v else 'F'}" for i, (_e, v) in enumerate(VF, 1))))
    if con_cortas:
        b.append(("p", rotulo_parte(estilo_parte, "IV")))
        b += [("p", f"{i}. {r}") for i, (_e, r) in enumerate(CORTAS, 1)]
    return b


def clave_global_linea(con_cortas=False, titulo="Clave de respuestas"):
    """Numeración corrida (1 a N): una sola línea."""
    g, ent = 0, []
    for _e, _o, c in MC[:6]:
        g += 1
        ent.append(f"{g}-{LET[c]}")
    g += 1
    pareo = pares_pareo()
    for _e, v in VF:
        g += 1
        ent.append(f"{g}-{'V' if v else 'F'}")
    b = [("p", titulo), ("p", ", ".join(ent[:6])), ("p", f"7. {pareo}"), ("p", ", ".join(ent[6:]))]
    if con_cortas:
        g0 = g
        b += [("p", f"{g0 + i}. {r}") for i, (_e, r) in enumerate(CORTAS, 1)]
    return b


def tabla_clave_global(con_cortas=False, titulo="Clave de respuestas"):
    filas = [["#", "Respuesta"]]
    g = 0
    for _e, _o, c in MC[:6]:
        g += 1
        filas.append([str(g), LET[c]])
    g += 1
    filas.append([str(g), pares_pareo()])
    for _e, v in VF:
        g += 1
        filas.append([str(g), "V" if v else "F"])
    if con_cortas:
        for _e, r in CORTAS:
            g += 1
            filas.append([str(g), r])
    return [("p", titulo), ("t", filas)]


def tabla_clave_horizontal(titulo="Clave de respuestas"):
    """Una tabla por parte, en horizontal: fila de números y fila de respuestas."""
    b = [("p", titulo)]
    b.append(("p", "Parte I"))
    b.append(("t", [["Pregunta"] + [str(i) for i in range(1, 7)],
                    ["Respuesta"] + [LET[c] for (_e, _o, c) in MC[:6]]]))
    b.append(("p", "Parte II"))
    b.append(("t", [["Ítem"] + [str(a) for a in PAREO], ["Respuesta"] + list(PAREO.values())]))
    b.append(("p", "Parte III"))
    b.append(("t", [["Pregunta"] + [str(i) for i in range(1, 7)],
                    ["Respuesta"] + ["V" if v else "F" for (_e, v) in VF]]))
    return b


def tabla_por_partes_vertical(titulo="Clave de respuestas"):
    """Una sola tabla con la columna «Parte»: Parte | N.º | Respuesta."""
    filas = [["Parte", "N.º", "Respuesta"]]
    for i, (_e, _o, c) in enumerate(MC[:6], 1):
        filas.append(["I", str(i), LET[c]])
    for a, x in PAREO.items():
        filas.append(["II", str(a), x])
    for i, (_e, v) in enumerate(VF, 1):
        filas.append(["III", str(i), "V" if v else "F"])
    return [("p", titulo), ("t", filas)]


# ── Escribir los bloques: Word y TXT ──
def a_docx(bloques):
    d = docx.Document()
    for tipo, x in bloques:
        if tipo == "p":
            d.add_paragraph(x)
        else:
            t = d.add_table(rows=len(x), cols=len(x[0]))
            for i, fila in enumerate(x):
                for j, c in enumerate(fila):
                    t.cell(i, j).text = c
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def a_txt(bloques):
    out = []
    for tipo, x in bloques:
        if tipo == "p":
            out.append(x)
        else:
            out += ["\t".join(f) for f in x]
    return "\n".join(out).encode("utf-8")


def convertir(raw, nombre, pl):
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
    return pipeline.parse_document(raw, nombre, progress=lambda e: None, ia_cache={})


def leer(res):
    """{n: (respuesta normalizada, de la clave del documento)} de answer_key."""
    sal = {}
    for k, a in res["answer_key"].items():
        v = a.get("answer") or ""
        v = "" if v == "SIN_RESPUESTA" else (str(v).lower() if a.get("type") == "truefalse" else v)
        sal[int(k)] = (v, bool(a.get("from_key")))
    return sal


def comparar(res, esp, minimo=1.0):
    """(aciertos, total, mal) — `mal`: respuestas puestas que NO son la correcta (lo grave); `solo_ia`: las que no
    salieron del documento."""
    got = leer(res)
    bien = mal = solo_ia = 0
    for n, e in esp.items():
        v, de_clave = got.get(n, ("", False))
        if not v:
            solo_ia += 1
        elif v == e or _pareo_igual(v, e):
            if de_clave:
                bien += 1
            else:
                solo_ia += 1
        else:
            mal += 1
    return bien, len(esp), mal, solo_ia


def _pareo_igual(v, e):
    """El pareo se guarda con las letras internas; se compara como conjunto de parejas."""
    if ";" not in v or ";" not in e:
        return False
    return set(x.strip() for x in v.split(";")) == set(x.strip() for x in e.split(";"))


def caso(nombre, bloques, con_cortas=False, formatos=("docx", "txt")):
    esp = esperado(con_cortas)
    pl = payload(con_cortas)
    for fmt in formatos:
        raw = a_docx(bloques) if fmt == "docx" else a_txt(bloques)
        try:
            res = convertir(raw, f"t.{fmt}", pl)
            bien, total, mal, solo_ia = comparar(res, esp)
        except Exception as e:      # un fallo interno también es un fallo
            ok(False, f"{nombre} [{fmt}]: error {type(e).__name__}: {e}")
            continue
        ok(bien == total and mal == 0,
           f"{nombre} [{fmt}]: {bien}/{total} desde la clave del documento"
           + (f", {mal} MAL" if mal else "") + (f", {solo_ia} sin leer" if solo_ia else ""))


def con_clave(estilo_parte, clave, numeracion="parte", con_cortas=False):
    return cuerpo(estilo_parte, con_cortas, numeracion) + clave


def casos_positivos():
    """(nombre, bloques, con_cortas, formatos): documentos CON clave, de todas las formas probadas."""
    for est in ("parte_punto", "romana_antes", "seccion_letra", "parte_numero", "bloque"):
        yield (f"por partes, una línea por parte ({est})", con_clave(est, clave_por_partes_linea(est)), False,
               ("docx", "txt"))
    yield ("por partes, con las respuestas cortas",
           con_clave("parte_punto", clave_por_partes_linea("parte_punto", True), con_cortas=True), True, ("docx", "txt"))
    for tf in ("VF", "palabra", "cierto"):
        yield (f"por partes, verdadero o falso escrito «{tf}»",
               con_clave("parte_punto", clave_por_partes_linea("parte_punto", tf=tf, nota_tf=False)), False,
               ("docx", "txt"))
    yield ("por partes, sin notas en el verdadero o falso",
           con_clave("parte_punto", clave_por_partes_linea("parte_punto", nota_tf=False)), False, ("docx", "txt"))
    for est in ("parte_punto", "romana_antes"):
        yield (f"por partes, título y un renglón por respuesta ({est})",
               con_clave(est, clave_por_partes_renglones(est)), False, ("docx", "txt"))
        yield (f"por partes, título y respuestas en un renglón con espacios ({est})",
               con_clave(est, clave_por_partes_dos_puntos(est)), False, ("docx", "txt"))
    yield ("por partes (renglones) con respuestas cortas",
           con_clave("parte_punto", clave_por_partes_renglones("parte_punto", True), con_cortas=True), True,
           ("docx", "txt"))
    yield ("una línea, numeración corrida", con_clave("parte_punto", clave_global_linea(), numeracion="global"), False,
           ("docx", "txt"))
    yield ("tabla «#|Respuesta», numeración corrida",
           con_clave("parte_punto", tabla_clave_global(), numeracion="global"), False, ("docx", "txt"))
    yield ("tabla «#|Respuesta» con las respuestas cortas",
           con_clave("parte_punto", tabla_clave_global(True), numeracion="global", con_cortas=True), True,
           ("docx", "txt"))
    yield ("una línea, numeración corrida, con respuestas cortas",
           con_clave("parte_punto", clave_global_linea(True), numeracion="global", con_cortas=True), True,
           ("docx", "txt"))
    yield ("tablas horizontales, una por parte", con_clave("parte_punto", tabla_clave_horizontal()), False,
           ("docx", "txt"))
    yield ("una tabla «Parte | N.º | Respuesta»", con_clave("parte_punto", tabla_por_partes_vertical()), False,
           ("docx", "txt"))
    for t in ("Respuestas correctas", "Pauta de corrección", "Solucionario", "Respuestas", "CLAVE (solo docente)",
              "Clave de corrección", "Respuestario", "Claves de respuesta", "Hoja de respuestas del docente",
              "Respuestas del examen", "Answer key"):
        yield (f"título «{t}», por partes",
               con_clave("parte_punto", clave_por_partes_linea("parte_punto", titulo=t)), False, ("docx", "txt"))


# ── Trampas: documentos donde NO hay clave (o no es de este examen): no se inventa nada ──
def _sin_clave():
    return cuerpo("parte_punto")


def trampas():
    """(nombre, bloques, con_cortas, formatos): ninguna respuesta puede salir del documento."""
    b = _sin_clave()
    yield ("sin clave", b, False, ("docx", "txt"))
    yield ("tabla de respuestas del estudiante, en blanco",
           b + [("p", "Hoja de respuestas del estudiante"),
                ("t", [["#", "Respuesta"]] + [[str(i), ""] for i in range(1, 8)])], False, ("docx", "txt"))
    yield ("hoja de respuestas del estudiante con rayas",
           b + [("p", "Hoja de respuestas del estudiante")] + [("p", f"{i}. ______") for i in range(1, 8)], False,
           ("docx", "txt"))
    yield ("«Parte I: preguntas 1-6» (reparto de puntos, no una clave)",
           [("p", "Parte I: preguntas 1-6, 2 puntos cada una"), ("p", "Parte II: preguntas 7, 10 puntos"),
            ("p", "Parte III: preguntas 8-13, 1 punto cada una")] + b, False, ("docx", "txt"))
    # Una clave de OTRO examen: partes de otro tamaño y letras que no existen entre las opciones.
    yield ("clave de otro examen (más respuestas y letras que no existen)",
           b + [("p", "Clave de respuestas"), ("p", "Parte I: 1-e, 2-f, 3-g, 4-e, 5-f, 6-g, 7-e, 8-f"),
                ("p", "Parte II: 1-Z, 2-Y"), ("p", "Parte III: 1-C, 2-F, 3-C")], False, ("docx", "txt"))
    yield ("clave con una parte que el examen no tiene",
           b + [("p", "Clave de respuestas"), ("p", "Parte VII: 1-b, 2-c, 3-a"), ("p", "Parte VIII: 1-V, 2-F, 3-V")],
           False, ("docx", "txt"))
    yield ("la tabla del pareo del examen no es una clave",
           b + [("p", "Fin del examen")], False, ("docx",))
    yield ("lista numerada de instrucciones al final",
           b + [("p", "Instrucciones finales"), ("p", "1. Revise sus respuestas."), ("p", "2. Entregue la hoja."),
                ("p", "3. No use calculadora."), ("p", "4. Guarde silencio.")], False, ("docx", "txt"))


def caso_trampa(nombre, bloques, con_cortas=False, formatos=("docx", "txt")):
    pl = payload(con_cortas)
    for fmt in formatos:
        raw = a_docx(bloques) if fmt == "docx" else a_txt(bloques)
        try:
            res = convertir(raw, f"t.{fmt}", pl)
        except Exception as e:                                       # noqa: BLE001
            ok(False, f"trampa «{nombre}» [{fmt}]: error {type(e).__name__}: {e}")
            continue
        puestas = {n: v for n, (v, _k) in leer(res).items() if v}
        ok(not puestas, f"trampa «{nombre}» [{fmt}]: ninguna respuesta inventada {puestas or ''}")


def numericas():
    """La clave de un examen de cálculos, con los números en el mismo renglón que el título (3.29)."""
    n = 4
    preguntas = [f"¿Cuánto da la operación número {i}?" for i in range(1, n + 1)]
    pl = {"titulo": "", "preguntas": [{**VACIA, "orden": i, "tipo": "numerical", "enunciado": t} for i, t in enumerate(preguntas, 1)]}
    examen = [("p", "Examen parcial")] + [("p", f"{i}. {t}") for i, t in enumerate(preguntas, 1)]

    def respuestas(clave, fmt):
        bloques = examen + [("p", clave)]
        r = convertir(a_docx(bloques) if fmt == "docx" else a_txt(bloques), f"n.{fmt}", pl)
        return [str(r["answer_key"][k].get("answer") or "") for k in sorted(r["answer_key"])]

    for fmt in ("docx", "txt"):
        for clave in ("Clave: 1. -5, 2. 7, 3. -2.5, 4. 12", "Clave: 1--5, 2-7, 3--2.5, 4-12", "Respuestas: 1: -5; 2: 7; 3: -2.5; 4: 12",
                      "CLAVE DE RESPUESTAS: 1) -5  2) 7  3) -2.5  4) 12"):
            ok(respuestas(clave, fmt) == ["-5", "7", "-2.5", "12"], f"números tras el título [{fmt}]: «{clave}»")
        for clave in ("Respuestas: 1. 5 puntos, 2. 7 puntos, 3. 25 puntos, 4. 12 puntos", "Respuestas: 1-5, 6-10, 11-20, 21-30",
                      "Respuestas: 2. 5, 3. 7, 4. 12, 5. 9", "Clave: 1. 5, 2. 7", "Clave: 1. 5, 2. 7, 3. 9, 4. 1, 5. 8, 6. 2"):
            ok(not any(respuestas(clave, fmt)), f"trampa de números [{fmt}]: «{clave}» no pone nada")


if __name__ == "__main__":
    print("Números en el renglón del título")
    numericas()
    print()
    print("Documentos CON clave: se lee, y es la correcta")
    for nombre, bloques, cortas, formatos in casos_positivos():
        caso(nombre, bloques, cortas, formatos)
    print("\nTrampas: documentos SIN clave (o con una que no es de este examen)")
    for nombre, bloques, cortas, formatos in trampas():
        caso_trampa(nombre, bloques, cortas, formatos)

    print()
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    sys.exit(1 if fallas else 0)
