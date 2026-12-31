"""
test_tipos_completos.py — ninguna lista de tipos de pregunta se queda sin uno (3.35).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_tipos_completos.py

Los tipos se enumeran por su cuenta en decenas de sitios (nombres, puntos, papel, Cato, colores…). Olvidar uno no da error:
la pregunta sale sin nombre, no suma puntos o desaparece del resumen. Aquí se busca en TODO el backend y el frontend cada
lista, diccionario o conjunto que nombre tres tipos o más, y cada comparación encadenada, y se exige que estén todos o que la
excepción esté escrita abajo con su motivo. Sin red.
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from config import VALID_QUESTION_TYPES  # noqa: E402

TIPOS = set(VALID_QUESTION_TYPES) - {"description"}      # «description» no se convierte ni se edita: solo se reconoce
MINIMO = 3
fallas = 0

# «archivo: lo que falta» → por qué es a propósito. Una excepción que ya no hace falta también se avisa.
EXCEPCIONES = {
    "asistente_ia.py: cloze essay matching ordering":
        "la mezcla de una evaluación corta (hasta 5): los tipos largos no entran",
    "asistente_ia.py: essay ordering":
        "la mezcla automática: el desarrollo se suma aparte y «Ordenar» solo si se pide (no todo tema tiene una secuencia)",
    "asistente_ia.py: cloze essay matching ordering truefalse":
        "seguir el código solo comprueba una respuesta escrita o una opción",
    "asistente_ia.py: essay":
        "un desarrollo no tiene una respuesta que comprobar",
    "asistente_ia.py: essay multichoice numerical ordering shortanswer":
        "quita la pregunta de relleno («Completa…») de los tipos que ya traen su texto",
    "catedra-ia-logica.js: cloze essay matching ordering":
        "la misma mezcla corta de asistente_ia",
    "catedra-ia-logica.js: essay ordering":
        "la misma mezcla automática de asistente_ia",
    "catedra-ia-logica.js: cloze matching ordering":
        "los minutos de estos tres dependen de su forma y se calculan antes",
    "catedra-ia-logica.js: cloze matching ordering shortanswer truefalse":
        "los que pueden ser «Los problemas», como cato_plan",
    "catedra-ia-logica.js: essay multichoice numerical":
        "los tres llegan al nivel más alto (el tope que sale si no está en la lista)",
    "catedra-ia-logica.js: essay numerical shortanswer truefalse":
        "no tienen forma que elegir",
    "cato-editor.js: essay multichoice numerical shortanswer truefalse":
        "los que no llevan tabla, código ni fórmula aparte, como cato_editor.SIN_RECURSO",
    "cato_crear.py: cloze essay matching ordering":
        "las que tienen una sola respuesta que citar en el aviso «Marca tú la respuesta»; las demás llevan el aviso general",
    "cato_crear.py: cloze essay matching ordering truefalse":
        "las que tienen una respuesta escrita que otra pregunta podría delatar",
    "cato_editor.py: cloze matching ordering shortanswer truefalse":
        "los demás parten del nivel «comprender»",
    "cato_editor.py: essay multichoice numerical shortanswer truefalse":
        "los que no llevan tabla, código ni fórmula aparte",
    "cato_plan.py: cloze essay matching ordering":
        "los que caben en un caso compartido",
    "cato_plan.py: cloze matching ordering":
        "los que admiten código, y el orden dentro de un caso",
    "cato_plan.py: cloze matching ordering shortanswer":
        "los que admiten fórmula o tabla",
    "cato_plan.py: cloze matching ordering shortanswer truefalse":
        "los que pueden ser «Los problemas»",
    "cato_plan.py: essay matching multichoice numerical":
        "los que suben a «aplicar» cuando faltan de ese nivel",
    "cato_plan.py: essay multichoice numerical":
        "los demás llegan a niveles más altos",
    "cato_plan.py: essay multichoice numerical shortanswer truefalse":
        "los que no se convierten en un problema",
    "clave_documento.py: essay":
        "la clave de un desarrollo no se marca",
    "confianza.py: essay":
        "un desarrollo no tiene respuesta que valorar",
    "cotejo.py: cloze matching multichoice ordering truefalse":
        "los tipos sin opciones: si el documento las trae, algo se leyó mal",
    "formato_documento.py: cloze":
        "«Completar» guarda su formato por otro camino",
    "importar_xml.py: cloze essay matching ordering":
        "los que Moodle guarda con una respuesta por <answer fraction>",
    "procedencia.js: numerical shortanswer":
        "las dos usan el caso general: su respuesta es el texto escrito",
    "revision_ia.py: cloze essay matching":
        "no los contesta la lectura con opciones a la vista; los comprueba cato_comprobar, como a todos",
    "schema_adapter.py: cloze matching multichoice ordering truefalse":
        "las que solo tienen enunciado y una respuesta escrita",
    "tarjetas.js: cloze matching multichoice ordering":
        "los tipos entre los que se cambia sin IA: tienen los mismos campos",
}


def anotar(vistos, archivo, linea, tipos):
    faltan = TIPOS - tipos
    if len(tipos) >= MINIMO and faltan:
        vistos.setdefault(f"{archivo}: {' '.join(sorted(faltan))}", []).append(linea)


def textos_de(nodo):
    """Los textos de primer nivel de un literal (o de sus parejas: [("multichoice", "Selección múltiple"), …])."""
    if isinstance(nodo, ast.Dict):
        hijos = nodo.keys
    elif isinstance(nodo, (ast.List, ast.Tuple, ast.Set)):
        hijos = [h.elts[0] if isinstance(h, (ast.Tuple, ast.List)) and h.elts else h for h in nodo.elts]
    else:
        return set()
    return {h.value for h in hijos if isinstance(h, ast.Constant) and isinstance(h.value, str)} & TIPOS


def python(vistos):
    n = 0
    for ruta in sorted((ROOT / "backend").glob("*.py")):
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
            tipos = textos_de(nodo)
            n += len(tipos) >= MINIMO
            anotar(vistos, ruta.name, getattr(nodo, "lineno", 0), tipos)
    return n


ABRE, CIERRA = "[{(", "]})"


def literales(texto):
    """(línea, contenido de primer nivel) de cada [ ], { } y ( ) de un archivo de JS, sin entrar en lo que hay dentro."""
    pila = []
    for i, c in enumerate(texto):
        if c in ABRE:
            pila.append((i, []))
        elif c in CIERRA and pila:
            i0, huecos = pila.pop()
            dentro, desde = "", i0 + 1
            for a, b in huecos:
                # De una pareja ['multichoice', …] interesa su primer texto; de un objeto { key: 'multichoice', … }, su «key».
                m = re.match(r"""[\[{(]\s*(?:key\s*:\s*|\w+\s*:\s*)?(['"]\w+['"])""", texto[a:b])
                dentro += texto[desde:a] + (m.group(1) if m else " ")
                desde = b
            yield texto.count("\n", 0, i0) + 1, dentro + texto[desde:i]
            if pila:
                pila[-1][1].append((i0, i + 1))


def javascript(vistos):
    n = 0
    nombres = "|".join(sorted(TIPOS))
    patron = re.compile(rf"""['"]({nombres})['"]|\b({nombres})\s*:""")
    for ruta in sorted((ROOT / "frontend" / "js").rglob("*.js")):
        if "vendor" in ruta.parts or ruta.name == "pruebas.js":
            continue
        texto = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), ruta.read_text(encoding="utf-8"), flags=re.S)
        for linea, dentro in literales(texto):
            tipos = {a or b for a, b in patron.findall(dentro)}
            n += len(tipos) >= MINIMO
            anotar(vistos, ruta.name, linea, tipos)
    return n


vistos = {}
total = python(vistos) + javascript(vistos)
print(f"{total} listas de tipos encontradas")
for clave, lineas in sorted(vistos.items()):
    if clave in EXCEPCIONES:
        print(f"  ok   {clave} (línea {', '.join(map(str, sorted(set(lineas))))}): {EXCEPCIONES[clave]}")
    else:
        fallas += 1
        print(f"  FALLA {clave.split(':')[0]}, línea {', '.join(map(str, sorted(set(lineas))))}: falta {clave.split(': ')[1]}")
for clave in sorted(set(EXCEPCIONES) - set(vistos)):
    fallas += 1
    print(f"  FALLA la excepción «{clave}» ya no hace falta: bórrala")

# El CSS y el HTML nombran cada tipo por su clase: su insignia y sus tres colores en los dos modos.
css = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "frontend" / "css").glob("*.css")))
for tipo in sorted(TIPOS):
    if f".type-badge.{tipo}" not in css:
        fallas += 1
        print(f"  FALLA el CSS no tiene .type-badge.{tipo}")
guia = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
sin_ficha = [t for t in sorted(TIPOS) if f'type-badge guia-tipo {t}"' not in guia]
fallas += bool(sin_ficha)
print(f"  {'FALLA' if sin_ficha else 'ok   '} cada tipo tiene su ficha en la Guía {sin_ficha or ''}")
print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
