"""
banco_documentos_ia.py — exámenes inventados con las formas que entregan ChatGPT, Gemini, Copilot o Claude (3.34).

Motivo (30-dic-2026): un parcial hecho con una IA («Cierto o falso», pareo en tabla, selección con las opciones en un
renglón, «Completar» con (a), (b) y (c) sin opciones y la clave al final por partes) salió casi sin respuestas y con las de
completar omitidas. Aquí se arman documentos así, con la respuesta de cada pregunta conocida, en Word, TXT/Markdown y PDF.

    documento(estilo)  → (bytes, nombre, claves)       claves[n] = lo que dice la clave del documento para la pregunta n
    respuesta(estilo, claves, ia)  → lo que devolvería la IA, en varias calidades (ver IAS)
    medir(resultado, estilo)  → {"bien", "vacias", "mal", "omitidas", "fallos"}

La usan test_documentos_de_ia.py y las mediciones. Sin red. Contenido propio y neutro.
"""

import copy
import io
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VF = [("El Sol es una estrella.", True, ""),
      ("La Luna produce su propia luz.", False, "refleja la del Sol"),
      ("El agua pura hierve a 50 °C al nivel del mar.", False, "hierve a 100 °C"),
      ("Un triángulo tiene tres lados.", True, ""),
      ("El sonido viaja en el vacío.", False, "necesita un medio"),
      ("La fotosíntesis produce oxígeno.", True, "")]
MC = [("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"], 1),
      ("¿Cuántos huesos tiene un adulto, aproximadamente?", ["106", "156", "206", "306"], 2),
      ("¿Qué órgano bombea la sangre?", ["El corazón", "El hígado", "El riñón", "El pulmón"], 0),
      ("¿Cuál de estos gases es el más abundante en el aire?", ["Oxígeno", "Argón", "Dióxido de carbono", "Nitrógeno"], 3),
      ("El metal que es líquido a temperatura ambiente es:", ["Hierro", "Mercurio", "Cobre", "Plomo"], 1)]
PAREO_A = ["Célula", "Tejido", "Órgano", "Sistema", "Organismo"]
PAREO_B = ["Grupo de órganos que cumplen una función", "Unidad básica de la vida", "Ser vivo completo",
           "Conjunto de células parecidas", "Conjunto de tejidos con una función"]
PAREO = [1, 3, 4, 0, 2]                         # posición en B de cada ítem de A
COMPLETAR = [("El agua pasa de líquido a gas por ", ["evaporación"], [" y vuelve a líquido al enfriarse."]),
             ("La capital de Francia es ", ["París", "Roma"], [" y la de Italia es ", "."]),
             ("La célula tiene una ", ["membrana", "núcleo", "citoplasma"], [" que la rodea, un ", " que guarda el material genético y un ", " que lo llena."]),
             ("El ángulo recto mide ", ["90", "180"], [" grados y el llano mide ", " grados."])]
CORTAS = [("¿Cómo se llama el instrumento que mide la temperatura?", "Termómetro"),
          ("¿Qué idioma se habla en Brasil?", "Portugués")]
NUMERICAS = [("¿Cuántos minutos hay en 3 horas?", "180"), ("¿Cuánto es 12 por 11?", "132")]
DESARROLLO = [("Explique con sus palabras el ciclo del agua.", "")]

PARTES = ("vf", "pareo", "mc", "completar", "corta", "numerica", "desarrollo")
NOMBRES = {"vf": ("Cierto o falso", "Verdadero o falso", "Verdadero/Falso"), "mc": ("Selección múltiple", "Opción múltiple", "Preguntas de selección única"),
           "pareo": ("Pareo", "Emparejamiento", "Relación de columnas"), "completar": ("Completar", "Completar espacios en blanco", "Complete los espacios"),
           "corta": ("Respuesta corta", "Preguntas de respuesta breve", "Respuesta corta"),
           "numerica": ("Problemas", "Cálculos", "Respuesta numérica"), "desarrollo": ("Desarrollo", "Preguntas abiertas", "Ensayo")}
ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII")
CUANTAS = {"vf": len(VF), "mc": len(MC), "pareo": 1, "completar": len(COMPLETAR), "corta": len(CORTAS), "numerica": len(NUMERICAS), "desarrollo": 1}

# Cada eje del documento y sus formas. La primera es la del documento que falló.
EJES = {
    "formato": ("word", "word_md", "md", "txt", "pdf"),
    "titulo": ("romano", "parte", "seccion", "md", "emoji", "negrita", "mayusculas"),
    "numeracion": ("global", "reinicia"),
    "numero": ("punto", "parentesis", "pregunta", "negrita"),
    "vf": ("nada", "parentesis", "vf", "raya"),
    "tf": ("cf", "vf", "palabra", "nota", "nota_punto", "nota_guion", "palabra_cierto"),
    "opciones": ("renglon", "lineas", "mayusculas", "vinetas", "casillas"),
    "mc": ("letra_texto", "letra", "letra_mayus", "letra_paren", "letra_guion", "solo_texto"),
    "pareo": ("tabla_y_lista", "dos_listas", "tabla_doble"),
    "pares": ("coma", "flecha", "renglones", "tabla"),
    "espacios": ("letras", "rayas", "numeradas", "corchetes", "puntos"),
    "completar": ("tabla", "letras", "comas", "punto_y_coma", "sublista", "barras"),
    "clave": ("partes", "tipos", "corrida", "debajo", "tabla", "titulo_md"),
    "decorado": (False, True),
}
IAS = ("muda", "copia", "cruda", "corta")
# Una IA que se equivoca: se salta preguntas, copia la respuesta de la pregunta de al lado o contesta por su cuenta. La clave
# del documento manda: no puede quedar ninguna respuesta equivocada.
IAS_MALAS = ("pierde", "corrida", "inventa")
FORMATOS_MD = ("word_md", "md")


def al_azar(semilla):
    """Un estilo al azar que un documento real podría tener."""
    r = random.Random(semilla)
    e = {k: r.choice(v) for k, v in EJES.items()}
    cuantas = r.randint(3, 6)
    elegidas = r.sample(PARTES, cuantas)
    e["partes"] = tuple(elegidas) if r.random() < .5 else tuple(p for p in PARTES if p in elegidas)
    e["nombre"] = r.randrange(3)
    if e["clave"] == "corrida":
        e["numeracion"] = "global"           # una clave corrida sin rótulos solo se entiende con números que no se repiten
    if e["clave"] in ("corrida", "tabla") and e["completar"] in ("tabla", "sublista"):
        e["completar"] = "letras"
    if e["clave"] == "tabla" and e["numeracion"] == "reinicia":
        e["numeracion"] = "global"
    return e


BASE = {k: v[0] for k, v in EJES.items()} | {"partes": ("vf", "pareo", "mc", "completar"), "nombre": 0}


def preguntas(estilo):
    """[(parte, índice, número impreso)] en el orden del documento (el pareo es UNA pregunta)."""
    salida, n = [], 0
    for parte in estilo["partes"]:
        if estilo["numeracion"] == "reinicia":
            n = 0
        for i in range(CUANTAS[parte]):
            if parte != "pareo":
                n += 1
            salida.append((parte, i, n))
    return salida


# ── La clave de cada pregunta, escrita como la escribe el documento ─────────
def valor_vf(v, nota, forma):
    n = nota and f"{nota}"
    if forma == "cf":
        return ("C" if v else "F") + (f" ({n})" if n else "")
    if forma == "vf":
        return "V" if v else "F"
    if forma == "palabra":
        return "Verdadero" if v else "Falso"
    if forma == "palabra_cierto":
        return "Cierto" if v else "Falso"
    if forma == "nota":
        return ("Verdadero" if v else "Falso") + (f" ({n})" if n else "")
    if forma == "nota_punto":
        return ("Verdadero." if v else "Falso.") + (f" {n[0].upper()}{n[1:]}." if n else "")
    return ("V" if v else "F") + (f" — {n}" if n else "")


def valor_mc(i, forma):
    _e, ops, c = MC[i]
    letra, t = "abcd"[c], ops[c]
    return {"letra_texto": f"{letra} {t}", "letra": letra, "letra_mayus": letra.upper(), "letra_paren": f"{letra}) {t}",
            "letra_guion": f"{letra.upper()} – {t}", "solo_texto": t}[forma]


def valor_completar(i, forma):
    ps = COMPLETAR[i][1]
    if len(ps) == 1:
        return ps[0]
    if forma in ("letras", "sublista", "tabla"):
        return "; ".join(f"({'abc'[k]}) {p}" for k, p in enumerate(ps)) if forma != "sublista" else "\n".join(f"{'abc'[k]}) {p}" for k, p in enumerate(ps))
    return {"comas": ", ", "punto_y_coma": "; ", "barras": " / "}[forma].join(ps)


def pares(forma):
    letras = ["ABCDE"[b] for b in PAREO]
    return (", " if forma != "flecha" else "; ").join(f"{k}{'-' if forma != 'flecha' else ' → '}{b}" for k, b in enumerate(letras, 1))


def valor(parte, i, estilo):
    if parte == "vf":
        return valor_vf(VF[i][1], VF[i][2], estilo["tf"])
    if parte == "mc":
        return valor_mc(i, estilo["mc"])
    if parte == "pareo":
        return pares(estilo["pares"])
    if parte == "completar":
        return valor_completar(i, estilo["completar"])
    return {"corta": CORTAS, "numerica": NUMERICAS, "desarrollo": [("", "Respuesta abierta")]}[parte][i][1]


# ── El documento, como una lista de bloques ─────────────────────────────────
#    ("h", texto) título · ("p", texto) renglón (con **negrita**) · ("t", filas) tabla
def _titulo(estilo, k, parte):
    nombre = NOMBRES[parte][estilo["nombre"]]
    n = CUANTAS[parte] if parte != "pareo" else len(PAREO_A)
    return {"romano": f"{ROMANOS[k]}. {nombre} ({n} preguntas)", "parte": f"Parte {ROMANOS[k]}. {nombre} ({n * 2} puntos)",
            "seccion": f"SECCIÓN {'ABCDEFG'[k]}: {nombre.upper()}", "md": f"Parte {k + 1}: {nombre} ({n * 2} pts)",
            "emoji": f"📝 Sección {ROMANOS[k]}: {nombre}", "negrita": f"**{ROMANOS[k]}. {nombre}**", "mayusculas": f"{ROMANOS[k]} PARTE. {nombre.upper()}"}[estilo["titulo"]]


def _numero(estilo, n):
    return {"punto": f"{n}. ", "parentesis": f"{n}) ", "pregunta": f"Pregunta {n}: ", "negrita": f"**{n}.** "}[estilo["numero"]]


def _espacio(estilo, k, cuantos):
    letra = "abc"[k]
    return {"letras": f"**({letra})**" if cuantos > 1 else "______________", "rayas": "______________", "numeradas": f"({k + 1}) __________",
            "corchetes": "[__________]", "puntos": "……………………"}[estilo["espacios"]]


def texto_completar(i, estilo):
    antes, ps, resto = COMPLETAR[i]
    out = antes
    for k in range(len(ps)):
        out += _espacio(estilo, k, len(ps)) + resto[k]
    return out


INDICACION = {"vf": "Escriba C si la afirmación es cierta o F si es falsa.", "mc": "Encierre la letra de la respuesta correcta.",
              "pareo": "Escriba en la línea la letra de la definición que corresponde a cada término.",
              "completar": "Complete cada espacio con la palabra o frase correcta.", "corta": "Conteste con una palabra.",
              "numerica": "Escriba solo el número.", "desarrollo": "Conteste en el espacio dado."}


def bloques(estilo):
    b = [("h1", "UNIVERSIDAD DE EJEMPLO"), ("p", "Asignatura: Ciencias    Fecha: ____________"), ("p", "Nombre: ______________________    Grupo: ______")]
    if estilo["decorado"]:
        b += [("p", "✨ ¡Claro! Aquí tienes el examen que pediste. ✨"), ("p", "---")]
    vistas = preguntas(estilo)
    for k, parte in enumerate(estilo["partes"]):
        if estilo["decorado"] and k:
            b.append(("p", "---"))
        b.append(("h", _titulo(estilo, k, parte)))
        b.append(("p", INDICACION[parte]))
        for p, i, n in vistas:
            if p != parte:
                continue
            num = _numero(estilo, n)
            if parte == "vf":
                cola = {"nada": "", "parentesis": " (   )", "vf": "  ( ) V   ( ) F", "raya": ""}[estilo["vf"]]
                b.append(("p", f"{num}{'_____ ' if estilo['vf'] == 'raya' else ''}{VF[i][0]}{cola}"))
            elif parte == "mc":
                e, ops, _c = MC[i]
                b.append(("p", num + e))
                if estilo["opciones"] == "renglon":
                    b.append(("p", "    ".join(f"{'abcd'[j]}) {o}" for j, o in enumerate(ops))))
                else:
                    f = {"lineas": "{a}) {o}", "mayusculas": "{A}. {o}", "vinetas": "- {A}) {o}", "casillas": "- [ ] {a}) {o}"}[estilo["opciones"]]
                    b += [("p", f.format(a="abcd"[j], A="ABCD"[j], o=o)) for j, o in enumerate(ops)]
            elif parte == "pareo":
                if estilo["pareo"] == "tabla_y_lista":
                    b.append(("t", [["N.º", "Término", "Letra"]] + [[str(j + 1), a, "_____"] for j, a in enumerate(PAREO_A)]))
                    b.append(("p", "**Definiciones:**"))
                    b += [("p", f"{'ABCDE'[j]}. {x}") for j, x in enumerate(PAREO_B)]
                elif estilo["pareo"] == "dos_listas":
                    b.append(("p", "**Columna A**"))
                    b += [("p", f"{j + 1}. {x}") for j, x in enumerate(PAREO_A)]
                    b.append(("p", "**Columna B**"))
                    b += [("p", f"{'ABCDE'[j]}. {x}") for j, x in enumerate(PAREO_B)]
                else:
                    b.append(("t", [["Columna A", "Columna B"]] + [[f"{j + 1}. {PAREO_A[j]}", f"{'ABCDE'[j]}. {PAREO_B[j]}"] for j in range(5)]))
            elif parte == "completar":
                b.append(("p", num + texto_completar(i, estilo)))
            else:
                b.append(("p", num + {"corta": CORTAS, "numerica": NUMERICAS, "desarrollo": DESARROLLO}[parte][i][0]))
                b.append(("p", "_" * 40))
            if estilo["clave"] == "debajo":
                v = valor(parte, i, estilo).replace("\n", "; ")
                rot = "Respuesta correcta" if parte == "mc" else "Respuesta"
                b.append(("p", f"**{rot}: {v}**"))
    b += _clave(estilo, vistas)
    if estilo["decorado"]:
        b.append(("p", "¿Quieres que lo convierta a Word o que agregue más preguntas? 😊"))
    return b


def _clave(estilo, vistas):
    forma = estilo["clave"]
    if forma in ("debajo", "ninguna"):
        return []
    b = [("h", {"titulo_md": "✅ Clave de respuestas (solo para el docente)", "corrida": "Clave de respuestas", "tabla": "CLAVE DE RESPUESTAS"}
               .get(forma, "Clave de respuestas"))]
    if forma == "tabla":
        b.append(("t", [["N.º", "Respuesta"]] + [[str(n) if p != "pareo" else "Pareo", valor(p, i, estilo)] for p, i, n in vistas]))
        return b
    for k, parte in enumerate(estilo["partes"]):
        propias = [(i, n) for p, i, n in vistas if p == parte]
        if forma in ("partes", "titulo_md"):
            b.append(("h", _titulo(estilo, k, parte)))
        elif forma == "tipos":
            b.append(("p", f"**{NOMBRES[parte][estilo['nombre']]}**"))
        if parte == "pareo":
            if estilo["pares"] == "renglones" and forma != "corrida":
                b += [("p", f"{j + 1}. {'ABCDE'[x]}") for j, x in enumerate(PAREO)]
            elif estilo["pares"] == "tabla" and forma != "corrida":
                b.append(("t", [["N.º", "Letra"]] + [[str(j + 1), "ABCDE"[x]] for j, x in enumerate(PAREO)]))
            else:
                b.append(("p", ("Pareo: " if forma == "corrida" else "") + pares(estilo["pares"]) + "."))
            continue
        if parte == "completar" and estilo["completar"] == "tabla":
            b.append(("t", [["N.º", "(a)", "(b)", "(c)"]] + [[str(n)] + [COMPLETAR[i][1][j] if j < len(COMPLETAR[i][1]) else "—" for j in range(3)] for i, n in propias]))
            continue
        for i, n in propias:
            v = valor(parte, i, estilo)
            if "\n" in v:
                b.append(("p", f"{n}."))
                b += [("p", x) for x in v.split("\n")]
            else:
                b.append(("p", f"{n}. {v}"))
    return b


# ── A Word, TXT, Markdown y PDF ─────────────────────────────────────────────
def _sin_md(t):
    return t.replace("**", "")


def a_word(bs, crudo=False):
    import docx
    d = docx.Document()
    for tipo, x in bs:
        if tipo == "t" and not crudo:
            t = d.add_table(rows=0, cols=len(x[0]))
            t.style = "Table Grid"
            for f in x:
                for c, v in zip(t.add_row().cells, f):
                    c.text = v
        elif crudo:
            for r in _a_md([(tipo, x)]):
                d.add_paragraph(r)
        elif tipo in ("h", "h1"):
            d.add_heading(_sin_md(x), 1 if tipo == "h1" else 2)
        else:
            p = d.add_paragraph()
            for j, trozo in enumerate(x.split("**")):
                if trozo:
                    p.add_run(trozo).bold = True if j % 2 else None
    salida = io.BytesIO()
    d.save(salida)
    return salida.getvalue()


def _a_md(bs):
    out = []
    for tipo, x in bs:
        if tipo == "t":
            out += ["| " + " | ".join(x[0]) + " |", "|" + "---|" * len(x[0])] + ["| " + " | ".join(f) + " |" for f in x[1:]]
        elif tipo in ("h", "h1"):
            out.append(("# " if tipo == "h1" else "## ") + x)
        else:
            out.append(x)
    return out


def a_md(bs):
    return "\n\n".join("\n".join(g) for g in [_a_md([b]) for b in bs]).encode("utf-8")


def a_txt(bs):
    out = []
    for tipo, x in bs:
        if tipo == "t":
            out += ["\t".join(f) for f in x]
        else:
            out.append(_sin_md(x))
    return "\n".join(out).encode("utf-8")


def a_pdf(bs):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    fuentes = next(ROOT.glob("backend/fuentes*"), None) or next((ROOT / "backend").glob("**/DejaVuSans.ttf")).parent
    regular = next(fuentes.glob("**/DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("DJ", str(regular)))
    pdfmetrics.registerFont(TTFont("DJB", str(regular.with_name("DejaVuSans-Bold.ttf"))))
    pdfmetrics.registerFontFamily("DJ", normal="DJ", bold="DJB", italic="DJ", boldItalic="DJB")
    p = ParagraphStyle("p", fontName="DJ", fontSize=10, leading=14, spaceAfter=3)
    h = ParagraphStyle("h", parent=p, fontName="DJB", fontSize=12, leading=18)
    esc = lambda t: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t.replace("&", "&amp;").replace("<", "&lt;")).replace("  ", "\u00a0 ")
    hist = []
    for tipo, x in bs:
        if tipo == "t":
            hist.append(Table([[Paragraph(esc(c), p) for c in f] for f in x],
                              style=TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.black)])))
        else:
            hist.append(Paragraph(esc(x), h if tipo in ("h", "h1") else p))
    salida = io.BytesIO()
    SimpleDocTemplate(salida, pagesize=letter).build(hist)
    return salida.getvalue()


def documento(estilo, cambiar=None):
    bs = bloques(estilo)
    if cambiar:
        bs = cambiar(bs)
    f = estilo["formato"]
    if f == "word":
        return a_word(bs), "Parcial.docx"
    if f == "word_md":
        return a_word(bs, crudo=True), "Parcial.docx"
    if f == "md":
        return a_md(bs), "Parcial.txt"
    if f == "pdf":
        return a_pdf(bs), "Parcial.pdf"
    return a_txt(bs), "Parcial.txt"


# ── La IA simulada ──────────────────────────────────────────────────────────
VACIA = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
         "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "",
         "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False,
         "pagina": 1, "confianza": "alta"}
TIPOS = {"vf": "truefalse", "mc": "multichoice", "pareo": "matching", "completar": "cloze", "corta": "shortanswer",
         "numerica": "numerical", "desarrollo": "essay"}


def respuesta(estilo, ia="muda"):
    """Lo que devolvería la IA. «muda»: transcribe bien y no dice ninguna respuesta. «copia»: además copia la clave tal
    cual está escrita (como pide el prompt) y pone en cada espacio la única opción que hay. «cruda»: deja los espacios como
    están en el papel. «corta»: toma los «Completar» por respuesta corta."""
    con_clave = ia in ("copia", "corrida") and estilo["clave"] != "ninguna"
    pre = []
    for parte, i, _n in preguntas(estilo):
        q = copy.deepcopy(VACIA) | {"orden": len(pre) + 1, "tipo": TIPOS[parte], "clave_texto": valor(parte, i, estilo) if con_clave else "",
                                    "respuesta_marcada": con_clave}
        if parte == "vf":
            q["enunciado"] = VF[i][0]
        elif parte == "mc":
            q["enunciado"] = MC[i][0]
            q["opciones"] = [{"letra_original": "abcd"[j], "texto": o, "correcta": False} for j, o in enumerate(MC[i][1])]
        elif parte == "pareo":
            q |= {"enunciado": INDICACION["pareo"], "items_izquierda": list(PAREO_A), "items_derecha": list(PAREO_B)}
        elif parte == "completar":
            antes, ps, resto = COMPLETAR[i]
            if ia in ("cruda", "corta"):
                q["enunciado"] = _sin_md(texto_completar(i, estilo))
                if ia == "corta":
                    q["tipo"] = "shortanswer"
            else:
                q["enunciado"] = antes + "".join(f"[{'ABC'[k]}]{resto[k]}" for k in range(len(ps)))
                q["huecos"] = [{"marcador": "ABC"[k], "opciones": [{"letra_original": "", "texto": p, "correcta": True}] if con_clave else []}
                               for k, p in enumerate(ps)]
        elif parte == "desarrollo":
            q |= {"enunciado": DESARROLLO[i][0], "respuesta_marcada": True, "clave_texto": ""}
        else:
            q["enunciado"] = {"corta": CORTAS, "numerica": NUMERICAS}[parte][i][0]
        pre.append(q)
    r = random.Random(repr(sorted(estilo.items())))
    if ia == "pierde":
        for q in r.sample(pre, max(1, len(pre) // 6)):
            pre.remove(q)
    elif ia == "corrida":                              # la respuesta de la anterior de su mismo tipo
        for tipo in {q["tipo"] for q in pre} - {"cloze", "matching"}:
            suyas = [q for q in pre if q["tipo"] == tipo]
            textos = [q["clave_texto"] for q in suyas]
            for q, t in zip(suyas, textos[-1:] + textos[:-1]):
                q["clave_texto"] = t
    elif ia == "inventa":
        for q in pre:
            if q["opciones"]:
                r.choice(q["opciones"])["correcta"] = True
                q["respuesta_marcada"] = True
            elif q["tipo"] == "truefalse":
                q |= {"respuesta_texto": r.choice(("Verdadero", "Falso")), "respuesta_marcada": True}
    return {"es_examen": True, "preguntas": pre}


# ── Medir ───────────────────────────────────────────────────────────────────
def _norm(s):
    return " ".join(str(s or "").lower().split()).strip(" .")


def esperada(parte, i):
    if parte == "vf":
        return "verdadero" if VF[i][1] else "falso"
    if parte == "mc":
        return _norm(MC[i][1][MC[i][2]])
    if parte == "pareo":
        return {_norm(PAREO_A[a]): _norm(PAREO_B[b]) for a, b in enumerate(PAREO)}
    if parte == "completar":
        return [_norm(x) for x in COMPLETAR[i][1]]
    return _norm({"corta": CORTAS, "numerica": NUMERICAS}[parte][i][1]) if parte != "desarrollo" else None


def dada(q, clave):
    """La respuesta que quedó en el editor, en la forma de `esperada` (None = vacía)."""
    t, d = q["type"], q["data"]
    r = str(clave.get("answer") or "")
    if t == "matching":
        pr = clave.get("pairs") or {}
        return {_norm(d["col_a"][a]): _norm(d["col_b"].get(b)) for a, b in pr.items()} or None
    if t == "cloze":
        hs = clave.get("huecos")
        if hs:
            ps = [" | ".join(_norm(h["options"][j]) for j in h.get("correct_idx") or [] if j < len(h["options"])) for h in hs]
        else:
            ps = [_norm(x.split(".", 1)[-1]) for x in r.split(";")] if r else []
        ps = ["" if "sin_respuesta" in p else p for p in ps]
        return ps if any(ps) else None
    return None if not r or "SIN_RESPUESTA" in r else _norm(r)


def medir(resultado, estilo):
    """Compara lo que llegó al editor con la verdad, pregunta por pregunta (en orden)."""
    m = {"total": 0, "editor": 0, "bien": 0, "vacias": 0, "mal": 0, "omitidas": 0, "calificables": 0, "avisos": 0, "sobran": 0, "fallos": []}
    del_editor = {}
    for q in resultado.get("questions") or []:
        d = q["data"]
        del_editor[_letras(d.get("stem") or d.get("text"))] = q
    claves = resultado.get("answer_key") or {}
    for parte, i, n in preguntas(estilo):
        m["total"] += 1
        q = del_editor.get(_huella(parte, i))
        esp = esperada(parte, i)
        m["calificables"] += esp is not None
        if q is None:
            m["omitidas"] += 1
            m["fallos"].append(f"{parte} {n}: no llegó al editor")
            continue
        m["editor"] += 1
        m["avisos"] += bool(q["data"].get("avisos_ia"))
        if q["data"].get("avisos_ia"):
            m["fallos"].append(f"{parte} {n}: aviso {q['data']['avisos_ia']}")
        if esp is None:
            continue
        clave = claves.get(q["num"]) or claves.get(str(q["num"])) or {}
        d = dada(q, clave)
        if d is None:
            m["vacias"] += 1
            m["fallos"].append(f"{parte} {n}: sin respuesta")
        elif d == esp or parte == "completar" and isinstance(d, str) and len(esp) == 1 and d == esp[0]:
            m["bien"] += 1
        elif parte == "completar" and isinstance(d, list) and all(not x or x == y for x, y in zip(d, esp)) and len(d) == len(esp):
            m["vacias"] += 1
            m["fallos"].append(f"{parte} {n}: incompleta {d}")
        else:
            m["mal"] += 1
            m["fallos"].append(f"{parte} {n}: MAL {d!r} (era {esp!r})")
    verdad = {_huella(parte, i) for parte, i, _n in preguntas(estilo)}
    for x in [e for e in del_editor if e not in verdad] + pedidas_de_mas(verdad):
        m["sobran"] += 1
        m["fallos"].append(f"sobra 0: {x[:70]!r}")
    return m


def _letras(t):
    """Un enunciado sin sus espacios: solo las letras del texto."""
    t = re.sub(r"\[[A-Za-z]:[^\]]*\]|\[[_\s]*\]|\(\s?[a-c1-3]\s?\)|_{2,}|…+|\[[A-C]\]", " ", str(t or ""))
    return "".join(c for c in t.lower() if c.isalnum())


def _huella(parte, i):
    if parte == "completar":
        a, _p, resto = COMPLETAR[i]
        return _letras(a + " ".join(resto))
    return _letras({"vf": VF, "mc": MC, "corta": CORTAS, "numerica": NUMERICAS, "desarrollo": DESARROLLO}[parte][i][0]
                   if parte != "pareo" else INDICACION["pareo"])


class _Proveedor:
    def comprobar_listo(self):
        return None


PEDIDAS = []       # lo que el motor le pidió a la IA como «pregunta que se saltó» en la última conversión


def pedidas_de_mas(enunciados):
    """Lo que se le pidió a la IA y no es ninguna pregunta del documento (un trozo de la clave, unas instrucciones)."""
    return [t for t in PEDIDAS if not any(e[:12] in _letras(t) for e in enunciados if e)]


def preparar(raiz=ROOT):
    """El motor de `raiz` con la IA cambiada por la simulada (nunca Gemini)."""
    sys.path.insert(0, str(Path(raiz) / "backend"))
    import logging
    logging.disable(logging.CRITICAL)
    import pipeline
    pipeline.ia_proveedor.proveedor_actual = lambda: _Proveedor()
    pipeline.NORMALIZER_MODE = "json"
    pipeline.extract_missing = lambda textos, *a, **k: PEDIDAS.extend(textos) or []
    return pipeline


def convertir(pipeline, estilo, ia, cambiar=None, estropear=None):
    raw, nombre = documento(estilo, cambiar)
    pl = respuesta(estilo, ia)
    if estropear:
        pl = estropear(pl)
    pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
    PEDIDAS.clear()
    return pipeline.parse_document(raw, nombre)


def _medir_uno(tarea):
    raiz, ia, s = tarea
    est = al_azar(s)
    try:
        return ia, s, medir(convertir(preparar(raiz), est, ia), est), None
    except Exception as exc:  # noqa: BLE001 — se cuenta y se sigue
        return ia, s, None, f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}"


if __name__ == "__main__":
    # Medir un motor:  python tests/banco_documentos_ia.py <raíz del motor> <cuántos documentos> [detalle] [semilla inicial]
    from concurrent.futures import ProcessPoolExecutor
    raiz, cuantos = sys.argv[1], int(sys.argv[2])
    desde = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    ias = IAS_MALAS if "malas" in sys.argv else IAS
    sumas, peores, errores = {ia: {} for ia in ias}, {}, 0
    with ProcessPoolExecutor(5) as grupo:
        for ia, s, r, error in grupo.map(_medir_uno, [(raiz, ia, desde + s) for ia in ias for s in range(cuantos)], chunksize=6):
            if error:
                errores += 1
                print("ERROR", s, ia, error)
                continue
            for k, v in r.items():
                if k != "fallos":
                    sumas[ia][k] = sumas[ia].get(k, 0) + v
            for f in r["fallos"]:
                clase = ia + " · " + re.sub(r" \d+:", ":", f.split("[")[0].split("(era")[0])[:40]
                peores.setdefault(clase, []).append((s, f))
    for ia, suma in sumas.items():
        c = suma.get("calificables") or 1
        print(f"{ia:7} preguntas {suma['total']:5} · en el editor {suma['editor']:5} ({100 * suma['editor'] / suma['total']:.1f} %)"
              f" · con su respuesta {suma['bien']:5} de {c} ({100 * suma['bien'] / c:.1f} %) · vacías {suma['vacias']} · mal {suma['mal']} · sobran {suma['sobran']}"
              f" · avisos {suma['avisos']}")
    print("errores:", errores)
    if len(sys.argv) > 3 and sys.argv[3] == "d":
        for clase, xs in sorted(peores.items(), key=lambda kv: -len(kv[1]))[:40]:
            print(f"{len(xs):5} {clase}  p. ej. {xs[:3]}")
