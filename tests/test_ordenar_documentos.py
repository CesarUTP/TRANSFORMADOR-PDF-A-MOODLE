"""
test_ordenar_documentos.py — «Ordenar» en un documento (3.35): el orden sale de lo que el documento dice, nunca de la IA.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_ordenar_documentos.py [semilla] [cuántos al azar] [--todo]

La IA se simula en sus peores casos: no marca nada; inventa el lugar de cada elemento; los devuelve ya ordenados y dice que estaban
marcados; o copia la clave de la pregunta de al lado. Se prueba cada forma de escribir la lista por cada forma de escribir la
clave, en Word, TXT y PDF; claves por partes y en tabla; las trampas (sin clave NUNCA queda un orden); los tipos que la IA
confunde; y exámenes al azar con los demás tipos mezclados. Sin `--todo`, los formatos y las IA se turnan. Sin red.
"""

import collections
import copy
import io
import json
import logging
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
logging.disable(logging.CRITICAL)

import docx  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import pipeline  # noqa: E402


class SinIA:
    def comprobar_listo(self):
        return None


pipeline.ia_proveedor.proveedor_actual = lambda: SinIA()
pipeline.NORMALIZER_MODE = "json"
pipeline.extract_missing = lambda *a, **k: []
pdfmetrics.registerFont(TTFont("DV", str(ROOT / "backend" / "fuentes" / "DejaVuSans.ttf")))
TODO = "--todo" in sys.argv
ARGS = [int(a) for a in sys.argv[1:] if a.isdigit()]
fallas = 0


def ok(cond, msg):
    global fallas
    fallas += not cond
    print(("  ok   " if cond else "  FALLA ") + msg)


# ── Documentos ──────────────────────────────────────────────────────────────

def a_docx(renglones):
    d = docx.Document()
    for x in renglones:
        if isinstance(x, list):
            t = d.add_table(rows=0, cols=len(x[0]))
            for fila in x:
                for celda, texto in zip(t.add_row().cells, fila):
                    celda.text = texto
        else:
            d.add_paragraph(x)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def a_pdf(renglones):
    b = io.BytesIO()
    c = canvas.Canvas(b)
    y = 0
    for x in renglones:
        if y < 60:
            if y:
                c.showPage()
            c.setFont("DV", 9)
            y = 800
        c.drawString(40, y, x)
        y -= 18
    c.save()
    return b.getvalue()


FORMATOS = {"docx": a_docx, "txt": lambda r: "\n".join(r).encode(), "pdf": a_pdf}

VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [], "items_derecha": [], "parejas": [],
         "huecos": [], "elementos": [], "clave_texto": "", "respuesta_texto": "", "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False,
         "comparte_imagen_anterior": False, "pagina": 1, "confianza": "alta"}


def mc(n, e, ops):
    return {**VACIA, "orden": n, "tipo": "multichoice", "enunciado": e, "opciones": [{"letra_original": "abcd"[i], "texto": o, "correcta": False} for i, o in enumerate(ops)]}


def otra(n, tipo, e, **k):
    return {**VACIA, "orden": n, "tipo": tipo, "enunciado": e, **k}


def orden(n, e, items, lugares=None, **k):
    return otra(n, "ordering", e, elementos=[{"letra_original": "", "texto": t, "lugar": lugares[i] if lugares else 0} for i, t in enumerate(items)],
                **{"respuesta_marcada": bool(lugares), **k})


def lista(items, forma="{a}) {t}"):
    return [forma.format(a="abcdefgh"[i], n=i + 1, t=t) for i, t in enumerate(items)]


def convertir(renglones, formato, preguntas):
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy({"es_examen": True, "preguntas": preguntas})
    return pipeline.parse_document(FORMATOS[formato](renglones), f"examen.{formato}", progress=lambda e: None, ia_cache={})


def leido(r):
    """[(tipo, respuesta)]: de «Ordenar», los textos en su orden (None: sin respuesta)."""
    salida = []
    for q in r["questions"]:
        k = r["answer_key"].get(q["num"]) or {}
        salida.append((q["type"], [q["data"]["items"][x] for x in k["orden"]] if k.get("orden") else k.get("answer") or None))
    return salida


def espera(nombre, renglones, preguntas, respuestas, formatos=("docx", "txt", "pdf"), aviso=""):
    """`preguntas`: función que arma lo que devuelve la IA. `respuestas`: una por pregunta, o (tipo, respuesta)."""
    for f in formatos:
        r = convertir(renglones, f, preguntas())
        dado = leido(r)
        bien = len(dado) == len(respuestas) and all(d == e if isinstance(e, tuple) else d[1] == e for d, e in zip(dado, respuestas))
        dicho = " ".join(a for q in r["questions"] for a in q["data"].get("avisos_ia") or [])
        restos = [k for q in r["questions"] for k in (*q, *q["data"]) if k.startswith("_")]
        if not bien or aviso not in dicho or restos or r["skipped_questions"]:
            ok(False, f"{nombre} ({f}): {dado} {dicho} {restos} {[x['reasons'] for x in r['skipped_questions']]}")
            return
    ok(True, nombre)


MC1, MC2 = ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"]), ("¿Cuántos lados tiene un hexágono regular?", ["Seis", "Cinco", "Ocho", "Siete"])
E = "Ordene las fases de la mitosis, desde la primera hasta la última."
MIT, BIEN = ["Telofase", "Profase", "Anafase", "Metafase"], ["Profase", "Metafase", "Anafase", "Telofase"]
LUGAR = {t: str(BIEN.index(t) + 1) for t in MIT}
E2 = "Ordene los pasos para usar el equipo de laboratorio."
PASOS = ["Retirar el carrete, y limpiar la base", "Conectar el equipo a la corriente", "Encender el equipo - modo normal",
         "Calibrar la temperatura de la boquilla según el material que se va a usar en la práctica"]
PASOS_BIEN = [PASOS[1], PASOS[2], PASOS[3], PASOS[0]]
ANTES, DESPUES = ["1. " + MC1[0], *lista(MC1[1]), "2. " + E], ["3. " + MC2[0], *lista(MC2[1])]


def tres(items=MIT, lugares=None, **k):
    return [mc(1, *MC1), orden(2, E, items, lugares, **k), mc(3, *MC2)]


# ── 1. Cada lista por cada clave ────────────────────────────────────────────

def matriz():
    listas = {"a)": lista(MIT), "1.": lista(MIT, "{n}. {t}"), "(  )": lista(MIT, "(   ) {t}"), "____": lista(MIT, "____ {t}"), "-": lista(MIT, "- {t}"),
              "a) ( )": lista(MIT, "{a}) ( ) {t}"), "detrás ____": lista(MIT, "{t} ____"), "sin nada": MIT, "de corrido": ["Elementos: " + ", ".join(MIT) + "."]}
    secuencias = [" → ".join(BIEN), ", ".join(BIEN), " > ".join(BIEN), " ".join(f"{i}. {t}" for i, t in enumerate(BIEN, 1)),
                  ", ".join(f"{i}.º {t}" for i, t in enumerate(BIEN, 1)), ", ".join(f"{t} ({LUGAR[t]})" for t in MIT)]
    letras = ["b, d, c, a", "b-d-c-a", "bdca", "b → d → c → a", "1-b, 2-d, 3-c, 4-a"]
    final = lambda *v: ["Clave de respuestas", "1. b", f"2. {v[0]}", *v[1:], "3. a"]  # noqa: E731
    casos = []
    for n, l in listas.items():
        casos.append((n, "sin clave", l, [], None))
        con_letra = letras if n.startswith("a)") else []
        casos += [(n, "«El orden correcto es b, d, c, a.»", l + ["El orden correcto es b, d, c, a."], [], BIEN)] if con_letra else []
        for s in [*secuencias, *con_letra]:
            casos += [(n, f"«Respuesta: {s}»", l + ["Respuesta: " + s], [], BIEN), (n, f"«Orden correcto: {s}»", l + ["Orden correcto: " + s], [], BIEN), (n, f"al final «{s}»", l, final(s), BIEN)]
        casos += [(n, f"de corrido «{s}»", l, [f"Clave: 1-b, 2: {s}, 3-a"], BIEN) for s in con_letra]
        casos += [(n, "debajo, uno por renglón", l + ["Orden correcto:", *lista(BIEN, "{n}. {t}")], [], BIEN),
                  (n, "al final, uno por renglón", l, final("Orden correcto:", *lista(BIEN, "{n}. {t}")), BIEN)]
        if n == "1.":
            casos.append((n, "al final «2-4-3-1», que se lee de dos maneras", l, final("2-4-3-1"), None))
        elif n not in ("a)", "a) ( )", "de corrido"):
            casos.append((n, "al final, sus lugares «4, 1, 3, 2»", l, final("4, 1, 3, 2"), BIEN))
    for n, forma in {"(3) t": "({p}) {t}", "__3__ t": "__{p}__ {t}", "[ 3 ] t": "[ {p} ] {t}", "3. t": "{p}. {t}", "a) ( 3 ) t": "{a}) ( {p} ) {t}", "a) t (3)": "{a}) {t} ({p})",
                     "t: 3": "{t}: {p}", "t ___3___": "{t} ___{p}___", "t → 3": "{t} → {p}"}.items():
        casos.append((n, "escrito al lado", [forma.format(p=LUGAR[t], a="abcd"[i], t=t) for i, t in enumerate(MIT)], [], BIEN))
    ias = {"muda": lambda: tres(), "inventa": lambda: tres(MIT, [1, 3, 2, 4]), "ordena": lambda: tres(["Anafase", "Profase", "Metafase", "Telofase"], [1, 2, 3, 4])}
    todas = [(f, ia) for f in FORMATOS for ia in ias]
    cuenta, malas = collections.Counter(), []
    for i, (n, c, l, clave, esp) in enumerate(casos):
        for f, ia in todas if TODO else [todas[i % 9], todas[(i * 4 + 5) % 9]]:
            r = convertir([*ANTES, *l, *DESPUES, *clave], f, ias[ia]())
            dado = leido(r)
            otras = [x[1] for x in (dado[0], dado[-1])] == (["Júpiter", "Seis"] if clave else [None, None])
            bien = len(dado) == 3 and dado[1] == ("ordering", esp) and otras and sorted(r["questions"][1]["data"]["items"].values()) == sorted(MIT)
            cuenta["bien" if bien else "sin leer" if dado[1][1] is None else "MAL"] += 1
            malas += [] if bien else [f"{n} · {c} · {f} · IA {ia}: {dado}"]
    for m in malas[:15]:
        print("       ", m)
    ok(not malas, f"{sum(cuenta.values())} conversiones de {len(casos)} casos: {dict(cuenta)}")


# ── 2. Varias, por partes y en tabla ────────────────────────────────────────

def partes_y_tablas():
    dec, dec_bien = ["3,5", "1.25", "10", "2/4"], ["2/4", "1.25", "3,5", "10"]
    e3 = "Ordene de menor a mayor los siguientes números decimales."
    base = ["1. " + E, *lista(MIT), "2. " + E2, *lista(PASOS), "3. " + e3, *lista(dec)]
    ps = lambda: [orden(1, E, MIT), orden(2, E2, PASOS), orden(3, e3, dec)]  # noqa: E731
    bien = [BIEN, PASOS_BIEN, dec_bien]
    espera("tres seguidas, con letras", base + ["Respuestas", "1. b, d, c, a", "2. b, c, d, a", "3. d, b, a, c"], ps, bien)
    espera("tres seguidas, con sus textos", base + ["Respuestas", "1. " + " → ".join(BIEN), "2. " + " → ".join(PASOS_BIEN), "3. " + " < ".join(dec_bien)], ps, bien)
    espera("tres seguidas, uno por renglón", base + ["Respuestas"] + [x for n, b in enumerate(bien, 1) for x in (f"{n}.", *lista(b, "{n}) {t}"))], ps, bien)
    espera("tres seguidas, «1-b, 2-d»", base + ["Respuestas", "1. 1-b, 2-d, 3-c, 4-a", "2. 1-b, 2-c, 3-d, 4-a", "3. 1-d, 2-b, 3-a, 4-c"], ps, bien)
    espera("tres seguidas, sin clave", base, ps, [None] * 3)
    vf = ["El agua hierve a 100 grados Celsius al nivel del mar.", "La Luna tiene luz propia que emite durante la noche."]
    examen = ["Parte I. Selección múltiple", "1. " + MC1[0], *lista(MC1[1]), "2. " + MC2[0], *lista(MC2[1]), "Parte II. Ordenar", "1. " + E, *lista(MIT), "2. " + E2, *lista(PASOS),
              "Parte III. Cierto o falso", "1. " + vf[0], "2. " + vf[1]]
    pp = lambda: [mc(1, *MC1), mc(2, *MC2), orden(3, E, MIT), orden(4, E2, PASOS), otra(5, "truefalse", vf[0]), otra(6, "truefalse", vf[1])]  # noqa: E731
    todo = ["Júpiter", "Seis", BIEN, PASOS_BIEN, "Verdadero", "Falso"]
    espera("por partes, en un renglón cada una", examen + ["Clave de respuestas", "Parte I: 1-b, 2-a", "Parte II: 1. b, d, c, a; 2. b, c, d, a", "Parte III: 1-V, 2-F"], pp, todo)
    espera("por partes, un renglón por pregunta", examen + ["Clave de respuestas", "Parte I", "1. b", "2. a", "Parte II", "1. bdca", "2. " + " / ".join(PASOS_BIEN), "Parte III", "1. V", "2. F"], pp, todo)
    una = ["Parte I. Selección múltiple", "1. " + MC1[0], *lista(MC1[1]), "2. " + MC2[0], *lista(MC2[1]), "Parte II. Ordenar", E, *lista(MIT)]
    for v in ("1-b, 2-d, 3-c, 4-a", "b, d, c, a", " → ".join(BIEN)):
        espera(f"una sola en su parte, «{v[:18]}»", una + ["Clave de respuestas", "Parte I: 1-b, 2-a", "Parte II: " + v], lambda: [mc(1, *MC1), mc(2, *MC2), orden(3, E, MIT)], todo[:3])
    tabla = lambda *f: [*ANTES, [list(x) for x in f], *DESPUES]  # noqa: E731
    espera("tabla «Orden | Fase»", tabla(("Orden", "Fase"), *((LUGAR[t], t) for t in MIT)), tres, [None, BIEN, None], ("docx",))
    espera("tabla «N.º | Fase | Orden»", tabla(("N.º", "Fase", "Orden"), *((str(i), t, LUGAR[t]) for i, t in enumerate(MIT, 1))), tres, [None, BIEN, None], ("docx",))
    espera("tabla sin contestar", tabla(("Orden", "Fase"), *(("", t) for t in MIT)), lambda: tres(MIT, [4, 1, 3, 2]), [None] * 3, ("docx",))
    espera("tabla con la columna «N.º»: solo numera", tabla(("N.º", "Fase"), *((str(i), t) for i, t in enumerate(MIT, 1))), lambda: tres(MIT, [1, 2, 3, 4]), [None] * 3, ("docx",))
    for v in ("b, d, c, a", " → ".join(BIEN)):
        espera(f"clave del final en una tabla, «{v[:12]}»", [*ANTES, *lista(MIT), *DESPUES, "Clave", [["Pregunta", "Respuesta"], ["1", "b"], ["2", v], ["3", "a"]]], tres, ["Júpiter", BIEN, "Seis"], ("docx",))


# ── 3. Trampas ──────────────────────────────────────────────────────────────

def trampas():
    nada, clave = [None] * 3, lambda v: ["Clave de respuestas", "1. b", "2. " + v, "3. a"]
    espera("los puntos junto a cada elemento", [*ANTES, *lista(MIT, "{t} (2 pts)"), *DESPUES], tres, nada)
    hechos, e = ["Caída de Constantinopla (1453)", "Llegada a América (1492)", "Revolución francesa (1789)", "Imprenta de Gutenberg (1440)"], "Ordene cronológicamente los siguientes hechos históricos."
    espera("el año junto a cada elemento", ["1. " + e, *lista(hechos), "2. " + MC1[0], *lista(MC1[1])], lambda: [orden(1, e, hechos, [2, 3, 4, 1]), mc(2, *MC1)], [None, None])
    espera("ya vienen en el orden correcto y nadie lo dice", [*ANTES, *lista(BIEN), *DESPUES], lambda: tres(BIEN, [1, 2, 3, 4]), nada)
    espera("a medias", [*ANTES, "(  ) Telofase", "(1) Profase", "(  ) Anafase", "(  ) Metafase", *DESPUES], lambda: tres(MIT, [4, 1, 3, 2]), nada)
    espera("lugares repetidos", [*ANTES, *(f"({k}) {t}" for k, t in zip((1, 2, 2, 4), MIT)), *DESPUES], tres, nada)
    espera("la IA inventa la clave, con letras", [*ANTES, *lista(MIT), *DESPUES], lambda: tres(clave_texto="b, d, c, a"), nada)
    espera("la IA inventa la clave, con palabras", [*ANTES, *lista(MIT), *DESPUES], lambda: tres(clave_texto=", ".join(BIEN)), nada)
    for v in ("b, d, c, a, e", "b, d, d, a"):
        espera(f"una clave que no cuadra («{v}») no estropea las demás", [*ANTES, *lista(MIT), *DESPUES, *clave(v)], tres, ["Júpiter", None, "Seis"])
    q2 = "¿En qué fase de la mitosis se alinean los cromosomas en el centro?"
    dos = ["1. " + E, *lista(MIT), "2. " + q2, *lista(BIEN)]
    espera("otra pregunta trae los mismos textos, en orden", dos, lambda: [orden(1, E, MIT), mc(2, q2, BIEN)], [None, None])
    espera("y con la clave", dos + ["Respuestas", "1. b, d, c, a", "2. b"], lambda: [orden(1, E, MIT), mc(2, q2, BIEN)], [BIEN, "Metafase"])
    subir, bajar, nums = "Ordene los números de menor a mayor.", "Ordene los números de mayor a menor.", ["30", "10", "20"]
    espera("dos preguntas con los mismos elementos", ["1. " + subir, *lista(nums), "2. " + bajar, *lista(nums), "Respuestas", "1. 10, 20, 30", "2. 30, 20, 10"],
           lambda: [orden(1, subir, nums), orden(2, bajar, nums)], [["10", "20", "30"], ["30", "20", "10"]])
    n4 = ["2", "4", "1", "3"]
    espera("los elementos son 1, 2, 3 y 4: la clave se lee de dos maneras", ["1. " + bajar, *lista(n4), "2. " + MC1[0], *lista(MC1[1]), "3. " + MC2[0], *lista(MC2[1]), "Respuestas", "1. 4, 3, 2, 1", "2. b", "3. a"],
           lambda: [orden(1, bajar, n4), mc(2, *MC1), mc(3, *MC2)], [None, "Júpiter", "Seis"], aviso="se puede leer de dos maneras")


# ── 4. Que no se confunda con otro tipo ─────────────────────────────────────

def tipos():
    clave = lambda v: ["Clave de respuestas", "1. b", "2. " + v, "3. a"]  # noqa: E731
    con = lambda q: lambda: [mc(1, *MC1), q, mc(3, *MC2)]  # noqa: E731
    pareo = lambda marcada: otra(2, "matching", E, items_izquierda=MIT, items_derecha=["1", "2", "3", "4"], respuesta_marcada=marcada,  # noqa: E731
                                 parejas=[{"izquierda": i, "derecha": int(LUGAR[t])} for i, t in enumerate(MIT, 1)] if marcada else [])
    m = ("multichoice", None)
    espera("la IA dijo emparejamiento con los lugares 1 a 4: es de ordenar", [*ANTES, *lista(MIT), *DESPUES, *clave("b, d, c, a")], con(pareo(False)), [("multichoice", "Júpiter"), ("ordering", BIEN), ("multichoice", "Seis")])
    espera("  marcada en el documento", [*ANTES, *(f"({LUGAR[t]}) {t}" for t in MIT), *DESPUES], con(pareo(True)), [m, ("ordering", BIEN), m])
    espera("  sin que nadie la marque", [*ANTES, *lista(MIT), *DESPUES], con(pareo(True)), [m, ("ordering", None), m])
    sec, e = ["1-3-2-4", "2-1-4-3", "4-3-2-1", "1-2-3-4"], "Indique el orden correcto de las capas, desde la más interna."
    doc = ["1. " + MC1[0], *lista(MC1[1]), "2. " + e, *lista(sec), *DESPUES, *clave("c")]
    r = [("multichoice", "Júpiter"), ("multichoice", "4-3-2-1"), ("multichoice", "Seis")]
    espera("selección múltiple cuyas opciones son secuencias", doc, con(mc(2, e, sec)), r)
    espera("  aunque la IA diga ordenar", doc, con(orden(2, e, sec)), r, aviso="Comprueba el tipo")
    e = "¿Cuál es la primera fase de la mitosis?"
    espera("la IA dijo ordenar y la clave la contesta con una letra", ["1. " + MC1[0], *lista(MC1[1]), "2. " + e, *lista(MIT), *DESPUES, *clave("b")], con(orden(2, e, MIT)),
           [m, ("ordering", None), m], aviso="una sola letra («b»)")
    e = "Explique en orden los pasos de la digestión."
    espera("la IA dijo ordenar, sin elementos: es de desarrollo", ["1. " + MC1[0], *lista(MC1[1]), "2. " + e, *DESPUES], con(orden(2, e, [])),
           [m, ("essay", "respuesta abierta, se califica manualmente"), m], aviso="no trae los elementos")
    a, b = ["Capital de Francia", "Capital de Japón", "Capital de Italia", "Capital de Egipto"], ["Roma", "El Cairo", "París", "Tokio"]
    e = "Relacione cada capital con su país."
    espera("emparejamiento y ordenar, los dos con «1-b, 2-d»", ["1. " + e, *lista(a, "{n}. {t}"), *lista(b), "2. " + E, *lista(MIT), "Respuestas", "1. 1-c, 2-d, 3-a, 4-b", "2. 1-b, 2-d, 3-c, 4-a"],
           lambda: [otra(1, "matching", e, items_izquierda=a, items_derecha=b), orden(2, E, MIT)], [("matching", "1-c; 2-d; 3-a; 4-b"), ("ordering", BIEN)])
    pasos = ["Primer paso", "Segundo paso", "Tercer paso"]
    acc = ["Encender el equipo", "Calibrar la sonda", "Tomar la lectura"]
    e = "Relacione cada paso, en orden, con su acción."
    espera("emparejamiento con «Primer paso, Segundo paso»", ["1. " + e, *lista(pasos, "{n}. {t}"), *lista(acc), "2. " + MC1[0], *lista(MC1[1]), "Respuestas", "1. 1-b, 2-c, 3-a", "2. b"],
           lambda: [otra(1, "matching", e, items_izquierda=pasos, items_derecha=acc), mc(2, *MC1)], [("matching", "1-b; 2-c; 3-a"), ("multichoice", "Júpiter")])


# ── 5. Al azar, con los demás tipos ─────────────────────────────────────────

BANCO = [("Ordene las fases de la mitosis, desde la primera hasta la última.", BIEN),
         ("Ordena de menor a mayor los siguientes números.", ["-3", "0,5", "2", "7", "12"]),
         ("Ordene cronológicamente los siguientes hechos de la historia.", ["Imperio romano", "Edad Media, su inicio", "Renacimiento", "Revolución industrial"]),
         ("Coloque en orden las capas de la Tierra, desde el centro.", ["Núcleo interno", "Núcleo externo", "Manto", "Corteza"]),
         ("Ordene los pasos del método científico.", ["Observar el fenómeno", "Plantear una hipótesis", "Diseñar y hacer el experimento", "Analizar los datos", "Escribir las conclusiones"]),
         ("Ordene los enteros de menor a mayor.", ["-7", "-3", "0", "3", "7", "13"]), ("Ordene las fracciones de menor a mayor.", ["1/4", "1/2", "3/4", "4"]),
         ("Ordene los pasos: primero lo que se hace antes.", ["Abrir", "Abrir la llave", "Cerrar", "Cerrar la llave"]),
         ("Ordene las siguientes palabras alfabéticamente.", ["árbol", "barco", "casa"])]
OTRAS = [("multichoice", *MC1, "b", "Júpiter"), ("multichoice", *MC2, "a", "Seis"), ("multichoice", "¿Qué órgano bombea la sangre en el cuerpo humano?", ["Pulmón", "Hígado", "Riñón", "Corazón"], "d", "Corazón"),
         ("truefalse", "El agua hierve a 100 grados Celsius al nivel del mar.", None, "V", "Verdadero"), ("truefalse", "La Luna tiene luz propia que emite durante la noche.", None, "F", "Falso"),
         ("shortanswer", "¿Cómo se llama el instrumento que mide la temperatura?", None, "Termómetro", "Termómetro"), ("numerical", "¿Cuántos minutos hay en dos horas?", None, "120", "120")]


def al_azar(semilla, cuantos):
    cuenta, malas = collections.Counter(), []
    for s in range(semilla, semilla + cuantos):
        az = random.Random(s)
        bolsa = [("O", *x) for x in az.sample(BANCO, az.randint(1, 3))] + [("X", *x) for x in az.sample(OTRAS, az.randint(3, 6))]
        az.shuffle(bolsa)
        forma, ia, con_clave = az.choice(["{a}) {t}", "{n}. {t}", "(  ) {t}", "___ {t}", "- {t}"]), az.choice(["muda", "inventa", "ordena", "corre"]), az.random() < .8
        clave_como, sep = az.choice(["letras", "textos", "lugares"]), az.choice([", ", " - ", " → ", "; "])
        if clave_como == "letras" and forma[:3] != "{a}" or clave_como == "lugares" and forma[:3] in ("{a}", "{n}"):
            clave_como = "textos"
        renglones, preguntas, valores, esperadas = [], [], [], []
        for n, (que, *x) in enumerate(bolsa, 1):
            if que == "O":
                e, bien = x
                items = az.sample(bien, len(bien))
                while items == bien:
                    items = az.sample(bien, len(bien))
                renglones += [f"{n}. {e}", *lista(items, forma)]
                valores.append(sep.join({"letras": lambda: ["abcdefgh"[items.index(t)] for t in bien], "textos": lambda: bien, "lugares": lambda: [str(bien.index(t) + 1) for t in items]}[clave_como]()))
                esperadas.append(("ordering", bien if con_clave else None))
                dichos = az.sample(items, len(items)) if ia == "ordena" else items
                preguntas.append(orden(n, e, dichos, az.sample(range(1, len(items) + 1), len(items)) if ia in ("inventa", "ordena") else None))
            else:
                tipo, e, ops, v, r = x
                renglones += [f"{n}. {e}", *(lista(ops) if ops else [])]
                valores.append(v)
                esperadas.append((tipo, r if con_clave else None))
                preguntas.append(mc(n, e, ops) if ops else otra(n, tipo, e))
        if ia == "corre":
            for q, v in zip(preguntas, valores[1:] + valores[:1]):
                if q["tipo"] == "ordering":
                    q["clave_texto"] = v
        if con_clave:
            renglones += [az.choice(["Clave de respuestas", "RESPUESTAS", "Solucionario"]), *(f"{n}. {v}" for n, v in enumerate(valores, 1))]
        f = az.choice(list(FORMATOS))
        try:
            dado = leido(convertir(renglones, f, preguntas))
        except Exception as exc:  # noqa: BLE001
            dado = f"{type(exc).__name__}: {str(getattr(exc, 'detail', exc))[:200]}"
        for d, e in zip(dado, esperadas) if len(dado) == len(esperadas) else [((None, "error"), e) for e in esperadas]:
            que = "ordenar" if e[0] == "ordering" else "las demás"
            cuenta[f"{que}: " + ("bien" if d == e else "sin leer" if d[1] is None and d[0] == e[0] else "MAL")] += 1
        if dado != esperadas:
            malas.append(f"semilla {s} ({f}, IA {ia}, clave {clave_como} «{sep}»): {[(d, e) for d, e in zip(dado, esperadas) if d != e][:2]}")
    for m in malas[:8]:
        print("       ", m)
    ok(not malas, f"{cuantos} exámenes al azar: {dict(sorted(cuenta.items()))}")


# ── 6. Con Gemini real, grabado ─────────────────────────────────────────────

GRABADAS = Path(__file__).with_name("ordenar_grabaciones.json")
HECHOS = ["Fundación de la ciudad", "Construcción del puente", "Llegada del ferrocarril", "Inauguración del aeropuerto"]
CICLO = ["Evaporación", "Condensación", "Precipitación", "Escorrentía hacia el mar"]
CODIGO = ["def area(b, h):", "resultado = b * h", "return resultado", "print(area(2, 3))"]


def casos_reales():
    """{nombre: (renglones, formato, [(tipo, respuesta)])}: lo que Gemini tiene que entender, con sus vecinas al lado."""
    m1, m2 = ["1. " + MC1[0], *lista(MC1[1])], lambda n: [f"{n}. " + MC2[0], *lista(MC2[1])]
    j, s6 = ("multichoice", "Júpiter"), ("multichoice", "Seis")
    m, o, d = ("multichoice", None), lambda *b: ("ordering", list(b)), ("essay", "respuesta abierta, se califica manualmente")
    des = lambda b: [b[2], b[0], b[3], b[1]]  # noqa: E731
    hechos, ciclo, codigo = des(HECHOS), des(CICLO), des(CODIGO)
    pn = {t: i for i, t in enumerate(HECHOS, 1)}
    return {
        "sin clave, letras": (["PARCIAL DE REPASO", *m1, "2. Ordene cronológicamente los siguientes hechos.", *lista(hechos), *m2(3)], "docx", [m, ("ordering", None), m]),
        "sin clave, ya en orden": (["PRUEBA CORTA", "1. Ordene los pasos del ciclo del agua, empezando por el mar.", *lista(CICLO, "(  ) {t}"), *m2(2)], "pdf", [("ordering", None), m]),
        "números escritos en el paréntesis": (["EXAMEN PARCIAL", "1. Escriba en el paréntesis el número que le corresponde a cada hecho, del más antiguo al más reciente.",
                                              *(f"( {pn[t]} ) {t}" for t in hechos), "2. Explique en orden los pasos para presentar un informe."], "docx", [o(*HECHOS), d]),
        "clave con letras y parecidas": (["PRIMER PARCIAL", *m1, "2. Coloque en orden las etapas del ciclo del agua, desde la evaporación.", *lista(ciclo),
                                          "3. ¿Cuál es la secuencia correcta para encender el equipo? 1: conectar, 2: revisar, 3: encender.", *lista(["1-3-2", "2-1-3", "3-2-1", "1-2-3"]),
                                          "CLAVE", "1. b", "2. b, d, a, c", "3. b"], "pdf", [j, o(*CICLO), ("multichoice", "2-1-3")]),
        "clave con palabras": (["QUIZ", "1. Ordene de menor a mayor.", *lista(["25", "3", "100", "18"]), "2. Ordene los hechos según ocurrieron.", *lista(hechos, "- {t}"), "Respuestas:", "1. 3, 18, 25, 100",
                                "2. " + " → ".join(HECHOS)], "docx", [o("3", "18", "25", "100"), o(*HECHOS)]),
        "emparejamiento de pasos y ordenar": (["EXAMEN", "1. Relacione cada paso con su acción.", "Columna A", *lista(["Primer paso", "Segundo paso", "Tercer paso"], "{n}. {t}"), "Columna B",
                                              *lista(["Calibrar la sonda", "Tomar la lectura", "Encender el equipo"]), "2. Ordene las etapas del ciclo del agua.", *lista(ciclo, "{n}. {t}"),
                                              "Clave de respuestas", "1. 1-c, 2-a, 3-b", "2. " + ", ".join(CICLO)], "pdf", [("matching", "1-c; 2-a; 3-b"), o(*CICLO)]),
        "«Respuesta:» debajo": (["GUÍA DE PREGUNTAS", "1. Ordene las líneas del programa para que calcule un área.", *lista(codigo), "Respuesta: b, d, a, c", *m2(2), "Respuesta: a"], "docx", [o(*CODIGO), s6]),
        "TXT, por partes": (["EXAMEN FINAL", "PARTE I. Selección múltiple", *m1, "PARTE II. Ordene según se indica", "1. Los hechos, del más antiguo al más reciente:", *lista(hechos), "2. Las etapas del ciclo del agua:", *lista(ciclo),
                             "PARTE III. Cierto o falso", "1. La Luna tiene luz propia que emite durante la noche.", "SOLUCIONARIO", "Parte I: 1-b", "Parte II: 1. b, d, a, c  2. b, d, a, c", "Parte III: 1-F"], "txt",
                            [j, o(*HECHOS), o(*CICLO), ("truefalse", "Falso")]),
        "tabla con la columna Orden": (["EXAMEN PARCIAL", "1. Numere los hechos en la columna de la izquierda, del más antiguo al más reciente.", [["Orden", "Hecho"], *([str(pn[t]), t] for t in hechos)], *m2(2)], "docx", [o(*HECHOS), m]),
        "la primera de todas": (["PRUEBA", "1. ¿Cuál de estos hechos ocurrió primero?", *lista(hechos), "2. ¿Cuántas etapas tiene el ciclo del agua en el esquema?", "3. Ordene las etapas del ciclo del agua.",
                                 *lista(ciclo, "____ {t}"), "Clave", "1. b", "2. 4", "3. 3, 1, 4, 2"], "pdf", [("multichoice", HECHOS[0]), ("numerical", "4"), o(*CICLO)]),
        "instrucciones numeradas": (["EXAMEN DE CÁTEDRA", "Instrucciones:", "1. Lea todo el examen antes de empezar.", "2. Escriba con tinta.", "3. Entregue la hoja al terminar.", "Preguntas:", *m1,
                                     "2. Ordene de lo más pequeño a lo más grande.", *lista(["Órgano", "Célula", "Sistema", "Tejido"]), "3. Describa los pasos del método científico en el orden en que se aplican."], "docx",
                                    [m, ("ordering", None), d]),
        "completar con números y ordenar": (["PARCIAL", "1. El ciclo del agua tiene ____ etapas y empieza con la ____.", "2. Ordene las etapas.", *lista(ciclo, "(   ) {t}"), "Respuestas", "1. cuatro; evaporación",
                                             "2. (3) Precipitación, (1) Evaporación, (4) Escorrentía hacia el mar, (2) Condensación"], "docx", [("cloze", None), o(*CICLO)]),
    }


def grabadas():
    if not GRABADAS.exists():
        ok(False, "faltan las respuestas grabadas (tests/ordenar_grabaciones.json)")
        return
    guardado = json.loads(GRABADAS.read_text(encoding="utf-8"))
    for nombre, (renglones, formato, esperado) in casos_reales().items():
        veces = guardado.get(nombre) or []
        malas = []
        for p in veces:
            r = convertir(renglones, formato, p)
            dado = leido(r)
            if len(dado) != len(esperado) or any(x[0] != e[0] or e != ("cloze", None) and x[1] != e[1] for x, e in zip(dado, esperado)):
                malas.append(f"{dado} {[x['reasons'] for x in r['skipped_questions']]}")
        ok(veces and not malas, f"{nombre} ({len(veces)} respuestas) {malas[:1] or ''}")


def main():
    for titulo, f in (("1. Cada forma de la lista por cada forma de la clave", matriz), ("2. Varias, por partes y en tabla", partes_y_tablas), ("3. Trampas", trampas),
                      ("4. Que no se confunda con otro tipo", tipos), ("5. Al azar, con los demás tipos", lambda: al_azar(*(ARGS + [2026, 120][len(ARGS):])[:2])),
                      ("6. Con Gemini real, grabado", grabadas)):
        print(titulo)
        f()
    print()
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
