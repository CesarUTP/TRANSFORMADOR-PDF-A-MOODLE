"""
Entradas preparadas para colgar la app: ninguna expresión ni el lector del XML pueden tardar más de la cuenta.

Una expresión que vuelve sobre el mismo texto desde cada carácter tarda el cuadrado de su largo y, mientras corre, no
deja responder a nada más. Aquí cada expresión compilada del backend se prueba con trozos repetidos, y el XML se abre
con etiquetas y marcas sin cerrar. No llama a la IA ni toca la base.

Uso: PYTHONUTF8=1 backend/venv/bin/python tests/test_entradas_hostiles.py
"""

import ast
import importlib
import pathlib
import re
import sys
import time

BACKEND = pathlib.Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

FALLOS = []
LARGO = 40_000
LIMITE = 1.0        # segundos: lo lineal tarda milésimas; lo cuadrático, varios segundos


def comprobar(condicion, nombre):
    if not condicion:
        FALLOS.append(nombre)
        print(f"FALLO: {nombre}")


SEMILLAS = ["<", "<img ", "<sup>", "<sub ", "<pre ", "<br ", "</p ", "</td> ", "<div class=\"", " ", "\n", " \n", "\t", "  x",
            "{1:MC:", "\\{1:MC:", "\\(", "\\\\(", "\\\\\\(", "\\[", "\\\\[", "\\\\\\[", "(", "[", "[A:", "( ", "a ", "x ", "1. ",
            "1 ", "A) ", "a) ", "-", "- ", "=", "= ", "->", ".", "x", "*", "* ", "_", "_ ", "|", " | ", " / ", "$", "$ ",
            "← ", "✓ ", "⟦", "⟦rojo⟧", "Respuesta: ", "http://", "{", "^", "\\", "\"", "«", ": ", ", ", "1-a,", "==",
            "@@PLUGINFILE@@"]
# Se aplican solo a texto que arma la propia app (no a lo que llega de fuera).
PROPIAS = {("exportar_docx", "_ATRIBUTO"), ("exportar_docx", "_ETIQUETA")}


def expresiones():
    for ruta in sorted(BACKEND.glob("*.py")):
        if ruta.stem in ("main", "autoprueba"):
            continue
        modulo = importlib.import_module(ruta.stem)
        for nombre, valor in sorted(vars(modulo).items()):
            if isinstance(valor, re.Pattern) and isinstance(valor.pattern, str) and (ruta.stem, nombre) not in PROPIAS:
                yield ruta.stem, nombre, valor


def lenta(patron, semilla):
    """El tiempo, si pasa del límite, o None. Primero con un texto corto, para no esperar minutos por una mala."""
    for largo in (LARGO // 8, LARGO):
        texto = semilla * (largo // len(semilla)) + "!"
        inicio = time.perf_counter()
        for _ in patron.finditer(texto):
            pass
        tardo = time.perf_counter() - inicio
        if tardo > LIMITE:
            return tardo
    return None


def probar_expresiones():
    total = 0
    for modulo, nombre, patron in expresiones():
        total += 1
        for semilla in SEMILLAS:
            tardo = lenta(patron, semilla)
            if tardo is not None:
                comprobar(False, f"{modulo}.{nombre} tarda {tardo:.1f} s con {semilla!r} repetido")
                break
    comprobar(total > 60, f"se esperaban las expresiones del backend y solo hay {total}")
    return total


def escritas_en_funciones():
    """Las expresiones que se escriben dentro de una función (`re.sub(r"…")`): no quedan en ningún módulo."""
    for ruta in sorted(BACKEND.glob("*.py")):
        if ruta.stem in ("main", "autoprueba"):
            continue
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
            if not (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) and nodo.args
                    and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "re"
                    and nodo.func.attr in ("sub", "subn", "search", "findall", "finditer", "split")):     # con ancla: aparte
                continue
            primero = nodo.args[0]
            if isinstance(primero, ast.Constant) and isinstance(primero.value, str):
                banderas = 0
                for hijo in (x for a in [*nodo.args[1:], *(k.value for k in nodo.keywords)] for x in ast.walk(a)):
                    valor = getattr(re, hijo.attr, None) if isinstance(hijo, ast.Attribute) else None
                    if isinstance(valor, re.RegexFlag):
                        banderas |= valor
                yield ruta.stem, f"línea {nodo.lineno}", re.compile(primero.value, banderas)


# Lo que deja a una expresión pasar de su comienzo y ponerse a repartir un tramo largo que al final no encaja.
COMIENZOS = ["", "x.", "1. x", "a) x", "Respuesta: x", "Clave", "\\(x", "1"]
TRAMOS = [" ", "1", "  x", "x", "-"]
CORTO = 20_000


def probar_con_comienzo():
    probadas = 0
    for modulo, nombre, patron in [*expresiones(), *escritas_en_funciones()]:
        probadas += 1
        for comienzo, tramo in ((c, t) for c in COMIENZOS for t in TRAMOS):
            texto = comienzo + tramo * (CORTO // len(tramo)) + "y\nz!"
            inicio = time.perf_counter()
            for n, _ in enumerate(patron.finditer(texto)):
                if n > 3000:
                    break
            tardo = time.perf_counter() - inicio
            if tardo > LIMITE / 5:          # más estricto que el de arriba: los equipos del CI son varias veces más lentos
                comprobar(False, f"{modulo}.{nombre} tarda {tardo:.1f} s con {comienzo!r} y {tramo!r} repetido")
                break
    comprobar(probadas > 150, f"se esperaban también las expresiones escritas en funciones y solo hay {probadas}")


def xml(enunciado: str) -> bytes:
    return ('<?xml version="1.0"?><quiz><question type="essay"><name><text>p</text></name>'
            f'<questiontext format="html"><text><![CDATA[{enunciado}]]></text></questiontext>'
            '<defaultgrade>1</defaultgrade></question></quiz>').encode()


def cloze(enunciado: str) -> bytes:
    return ('<?xml version="1.0"?><quiz><question type="cloze"><name><text>p</text></name>'
            f'<questiontext format="html"><text><![CDATA[{enunciado}]]></text></questiontext></question></quiz>').encode()


def probar_xml():
    from fastapi import HTTPException
    import importar_xml
    casos = {f"«{s}» repetido": xml(s * (200_000 // len(s))) for s in SEMILLAS}
    casos["huecos sin cerrar"] = cloze("{1:MC:" * 30_000)
    casos["un hueco lleno de «#» escapados"] = cloze("{1:MC:=" + "\\#" * 100_000 + "}")
    casos["espacios dentro de una fórmula"] = xml("\\(" + " " * 200_000 + "x\\)")
    for nombre, datos in casos.items():
        inicio = time.perf_counter()
        try:
            importar_xml.importar_xml(datos)
        except HTTPException:
            pass
        tardo = time.perf_counter() - inicio
        comprobar(tardo < 3 * LIMITE, f"abrir un XML con {nombre} tarda {tardo:.1f} s")
    return len(casos)


def probar_conversion():
    """Un documento con renglones preparados, de punta a punta (la IA simulada): las marcas las busca el código."""
    import copy
    import logging

    import pipeline
    logging.disable(logging.CRITICAL)

    class ProveedorSimulado:
        def comprobar_listo(self):
            return None

    pipeline.ia_proveedor.proveedor_actual = lambda: ProveedorSimulado()
    pipeline.NORMALIZER_MODE = "json"
    pipeline.extract_missing = lambda *a, **k: []
    base = {"enunciado_compartido": "", "sigue_enunciado_compartido": False, "opciones": [], "items_izquierda": [],
            "items_derecha": [], "parejas": [], "huecos": [], "clave_texto": "", "respuesta_texto": "",
            "retroalimentacion": "", "respuesta_marcada": False, "origen_tabla": False, "comparte_imagen_anterior": False,
            "confianza": "alta"}
    preguntas = [
        dict(base, orden=1, tipo="multichoice", enunciado="¿Cuál es el planeta más grande del sistema solar?",
             opciones=[{"texto": t, "correcta": False} for t in ("Marte", "Júpiter", "Venus", "Mercurio")]),
        dict(base, orden=2, tipo="truefalse", enunciado="El agua hierve a 100 grados Celsius al nivel del mar."),
        dict(base, orden=3, tipo="matching", enunciado="Empareja cada país con su capital.",
             items_izquierda=[{"letra": "1", "texto": "Capital de Francia"}, {"letra": "2", "texto": "Capital de Italia"}],
             items_derecha=[{"letra": "a", "texto": "Roma"}, {"letra": "b", "texto": "París"}]),
    ]
    examen = ("1. ¿Cuál es el planeta más grande del sistema solar?\na) Marte\nb) Júpiter{r}\nc) Venus\nd) Mercurio\n"
              "2. El agua hierve a 100 grados Celsius al nivel del mar. {r}\n"
              "3. Empareja cada país con su capital.\n1. Capital de Francia {r}\n2. Capital de Italia\na) Roma\nb) París\n")
    for semilla in SEMILLAS:
        pipeline.extract_structured = lambda *a, **k: {"tipo_documento": "examen", "preguntas": copy.deepcopy(preguntas)}
        relleno = semilla * (LARGO // len(semilla))
        texto = examen.replace("{r}", " " + relleno + " fin")
        inicio = time.perf_counter()
        try:
            pipeline.parse_document(texto.encode(), "x.txt", progress=lambda e: None, ia_cache={})
        except Exception:        # noqa: BLE001 — aquí solo se mide el tiempo
            pass
        tardo = time.perf_counter() - inicio
        comprobar(tardo < 4 * LIMITE, f"convertir un TXT con {semilla!r} repetido tarda {tardo:.1f} s")
    logging.disable(logging.NOTSET)
    return len(SEMILLAS)


if __name__ == "__main__":
    n = probar_expresiones()
    probar_con_comienzo()
    casos = probar_xml()
    documentos = probar_conversion()
    if FALLOS:
        print(f"\n{len(FALLOS)} fallos")
        sys.exit(1)
    print(f"OK: {n} expresiones, {casos} XML y {documentos} documentos hostiles, sin ninguno lento")
