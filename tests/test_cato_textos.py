"""
test_cato_textos.py — las piezas de texto del motor de Cato: comparar respuestas, leer números y operaciones, arreglar
fórmulas y reacciones, y limpiar lo que escribe la IA. Cada caso sale de un fallo visto (con Gemini real o al forzarlo).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_cato_textos.py
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="catedra textos "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)

import asistente_ia as A  # noqa: E402
import calculo_seguro as N  # noqa: E402
import cato_crear as C  # noqa: E402
import cato_plan as PL  # noqa: E402
import comparar_respuestas as K  # noqa: E402
import formula_ia as F  # noqa: E402
import revision_ia as R  # noqa: E402
from formulas_sueltas import envolver, expresion  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def tabla(nombre, casos, fn):
    """Cada caso: (entrada…, lo que debe dar)."""
    mal = [(c[:-1], fn(*c[:-1]), c[-1]) for c in casos if fn(*c[:-1]) != c[-1]]
    ok(bool(casos) and not mal, f"{nombre} ({len(casos)})" + (f" {mal[:3]}" if mal else ""))


def mc(*opciones, **mas):
    """Una selección múltiple cruda; la primera opción es la correcta."""
    return {"tipo": "multichoice", "orden": 1, "enunciado": mas.pop("enunciado", "Enunciado"),
            "opciones": [{"texto": t, "correcta": i == 0} for i, t in enumerate(opciones)], **mas}


print("1. ¿Dicen lo mismo?")
casos = json.loads((Path(__file__).parent / "casos_opciones.json").read_text(encoding="utf-8"))
tabla("opciones iguales", [(*x, True) for x in casos["iguales"]], lambda a, b: K.huella_opcion(a) == K.huella_opcion(b))
tabla("opciones distintas", [(*x, False) for x in casos["distintas"]], lambda a, b: K.huella_opcion(a) == K.huella_opcion(b))
tabla("respuesta corta: la misma", [("5", "5", True), ("5", "15", False), ("O(n)", "O(n^2)", False), ("HTTP", "HTTPS", False), ("inercia", "la inercia", True),
                                    ("aseguramiento", "aseguramiento de la calidad", True), ("sol", "solución", False), ("sin^2(x)", "\\(\\sin^{2}(x)\\)", True), ("", "x", False)],
      lambda a, b: K.coincide("shortanswer", a, b))
tabla("numérica: la misma", [("1000", "1001", False), ("3.67", "3.6667", True), ("1500", "1,500", True), ("25", "25 %", True), ("0.5", "0.4", False), ("10", "", False)],
      lambda a, b: K.coincide("numerical", a, b))
tabla("verdadero o falso", [("Verdadero", "True", True), ("Falso", "Verdadero", False), ("Falso", "Falso, porque el bucle no termina", True), ("Verdadero", "?", False)],
      lambda a, b: K.coincide("truefalse", a, b))
OPS = {"A": "\\(\\log(a + b) = \\log(a) + \\log(b)\\)", "B": "\\(\\log(a \\cdot b) = \\log(a) + \\log(b)\\)"}
tabla("la opción que eligió la otra lectura", [
    ("log(a · b) = log(a) + log(b)", OPS, {"B"}), ("log(a * b) = log(a) + log(b)", OPS, {"B"}), ("p ∧ q", {"A": "p ∨ q", "B": "p AND q"}, set()),
    ("C) Tres", {"A": "Uno", "C": "Tres"}, {"C"}), ("C", {"A": "Uno", "C": "Tres"}, {"C"}), ("B) Coger", {"A": "Coger", "B": "Elegir"}, {"A"}),
    ("√2/2", {"A": "\\frac{\\sqrt{2}}{2}", "B": "\\sqrt{2}"}, {"A"}), ("(a+b)/2", {"A": "a+b/2", "B": "\\frac{a+b}{2}"}, {"B"}), ("x^2", {"A": "x²", "B": "x2"}, {"A"}),
    ("H2O", {"A": "H₂O", "B": "H₂O₂"}, {"A"}), ("A veces llueve", {"A": "Nunca", "B": "Siempre"}, set()), ("", OPS, set())], K.cuales)
ok(K.partes("Uno | Tres", {"A": "Uno", "B": "Tres"}) == ["Uno", "Tres"] and K.partes("x | y", {"A": "x | y"}) == ["x | y"], "«|» separa respuestas, salvo si es de la opción")
HUECOS = {"huecos": [{"letra": "A", "options": ["<", ">", "="], "correct_idx": [0]}, {"letra": "B", "options": ["d.get('k')", "d['k']"], "correct_idx": [1]}]}
cloze = {"num": 1, "type": "cloze", "data": {}}
tabla("«Completar» con signos", [("A: <; B: d['k']", True), ("A: >; B: d['k']", False), ("A: <", False)], lambda t: A.coincide_clave(cloze, HUECOS, t))
ok(A.otras_defendibles(cloze, "", {"otras_defendibles": ["B: d.get('k')", "B: d['k']", "Z: x", 7]}, HUECOS) == ["B: d.get('k')"], "un espacio con otra opción que también sirve se dice; la correcta y lo inventado no")
PAREO = ({"num": 1, "type": "matching", "data": {"col_b": {"a": "Usa Pitágoras", "b": "Usa razones"}}}, "", {"otras_defendibles": ["4: Usa razones", "4: a", "9: x", "4: b"]}, {"pairs": {"4": "a"}})
ok(A.otras_defendibles(*PAREO) == ["4: Usa razones"], "en un emparejamiento, otra pareja que también sirve")
ok(A.otras_defendibles({"num": 1, "type": "matching", "data": {}}, "", {"otras_defendibles": ["1-a"]}) == [] and A.otras_defendibles({"num": 1, "type": "numerical", "data": {}}, "", {"otras_defendibles": ["1"]}) == [], "sin clave o en los demás tipos, nada")
ok(R._como_se_ve({"num": 1, "type": "multichoice", "data": {"options": {"A": "Uno", "B": "Dos", "C": "Tres"}}}, "Uno | Tres") == "A. Uno y C. Tres", "«Revisar la clave» dice cada opción con su letra")

for a, b, igual in (("Aumenta la velocidad de evaporación", "Aumenta la tasa de evaporación", True), ("Favorece la evaporación", "Acelera la evaporación.", True),
                    ("Aumenta la evaporación", "Reduce la evaporación", False), ("Aumenta la velocidad", "Aumenta el ritmo", False), ("El agua disuelve la sal", "La sal disuelve el agua", False),
                    ("Trabaja con más de 10 datos", "Trabaja con más de 20 datos", False), ("x + 1", "x - 1", False), ("p ∨ (q ∨ r)", "(p ∨ q) ∧ r", False), ("Permite el paso", "No permite el paso", False)):
    e, f = K.mismo_efecto(a), K.mismo_efecto(b)
    ok((bool(e) and e == f) is igual, f"¿el mismo efecto? «{a}» y «{b}»: {'sí' if igual else 'no'}")
print("2. Números y operaciones")
tabla("operaciones", [("sin(30)", 0.5), ("(3 + 5) / 2 = 4", 4.0), ("1,500 + 200", 1700.0), ("(5 + 3)(2)", 16.0), ("5!", 120.0), ("9**9**9", None), ("__import__('os')", None), ("", None), (None, None)],
      lambda t: None if N.calcular(t) is None else round(N.calcular(t), 6))
ok(any(abs(v - 2) < 1e-9 for v in N.posibles("log(100)")[0]) and N.posibles("log(100)")[1], "«log(100)»: también la lectura de base 10, y con duda")
ok(any(abs(v - 30) < 1e-9 for v in N.posibles("15 % 200")[0]), "«15 % 200»: el quince por ciento")
tabla("un número escrito", [("1,500", [1.5, 1500.0]), ("1,500.50", [1500.5]), ("1.500,50", [1500.5]), ("0,250", [0.25]), ("1.2.3", []), ("abc", [])], N.lecturas)
tabla("¿la opción da el resultado?", [(16.0, "16 cm", True), (0.25, "25 %", True), (1500.0, "S/ 1,500", True), (3.0, "4", False), (3.0, "ninguno", None)], N.resultado_en)


def limpio(texto, operacion=""):
    q = {"tipo": "numerical", "respuesta_texto": texto, "operacion": operacion}
    A.limpiar_numero(q)
    return q["respuesta_texto"]


tabla("la respuesta de una numérica es solo el número", [("250 USD", "", "250"), ("25 %", "", "25"), ("1,500", "1000 + 500", "1500"), ("1,500", "", "1,500"), ("3/4", "", "3/4"), ("de 3 a 5", "", "de 3 a 5"), ("9.8 m/s²", "", "9.8")], limpio)


def redondeo(texto, operacion, idioma="español"):
    q = {"tipo": "numerical", "respuesta_texto": texto, "operacion": operacion, "enunciado": "¿Cuánto es?"}
    return A.decir_redondeo(q, idioma), q["respuesta_texto"], q["enunciado"]


ok(redondeo("0.0023", "0.0023148 * 1")[1] == "0.0023", "un número pequeño no se redondea a cero")
ok(redondeo("3.606", "sqrt(13)") == (True, "3.61", "¿Cuánto es? Redondea a dos decimales."), "se dice a cuántos decimales")
ok(not redondeo("0.25", "1/4")[0] and not redondeo("5", "10/2")[0], "si es exacto no se pide redondear")

print("3. Fórmulas, reacciones y sustancias")
tabla("fórmulas sueltas en el texto", [
    ("dada por x(t) = 5.0 t² + 2.0 t + 10.0, donde", "dada por \\(x(t) = 5.0 t^{2} + 2.0 t + 10.0\\), donde"),
    ("es x²+y²+Dx+Ey+F=0. Si", "es \\(x^{2}+y^{2}+Dx+Ey+F=0\\). Si"), ("D = b^2 - 4ac de la", "\\(D = b^{2} - 4ac\\) de la"), ("la de x^2+ax=(x+a/2)^2 para", "la de \\(x^{2}+ax=(x+a/2)^{2}\\) para"),
    ("sen^2(x) + cos^2(x) = ?", "\\(\\operatorname{sen}^{2}(x) + \\cos^{2}(x)\\) = ?"),
    ("de 8.0 m/s², el factor", "de 8.0 m/s², el factor"), ("mide 5 cm + 3 cm", "mide 5 cm + 3 cm"), ("5 kg + 3 kg = 8 kg", "5 kg + 3 kg = 8 kg"), ("un área de 5 m²", "un área de 5 m²"),
    ("a 9.8 m/s^2 y 5 m^2", "a 9.8 m/s² y 5 m²"), ("densidad en g/cm^3", "densidad en g/cm³"), ("E = m^2 y y = m^2", "\\(E = m^{2}\\) y \\(y = m^{2}\\)"),
    ("Tiene 5 t + 3 y sigue", "Tiene 5 t + 3 y sigue"), ("a = 3 y b = 4", "a = 3 y b = 4")], envolver)
tabla("una opción que es toda una expresión", [("log(a) - log(b)", "\\(\\log(a) - \\log(b)\\)"), ("sen(B) > sen(A)", "\\(\\operatorname{sen}(B) > \\operatorname{sen}(A)\\)"),
                                               ("No se puede determinar", None), ("45 grados", None), ("8", None), ("", None), ("d.get(k)", None)], expresion)
qs = [mc("\\(\\log(a) \\cdot \\log(b)\\)", "log(a) - log(b)", "Ninguna de ellas es cierta")]
A.envolver_formulas(qs)
ok([o["texto"] for o in qs[0]["opciones"]] == ["\\(\\log(a) \\cdot \\log(b)\\)", "\\(\\log(a) - \\log(b)\\)", "Ninguna de ellas es cierta"], "si una opción va en LaTeX, las demás expresiones también (una distinta llama la atención)")
tabla("el campo «formula»", [
    ("\\text{sen}(\\theta) = \\frac{\\text{opuesto}}{\\text{hipotenusa}}", "\\operatorname{sen}(\\theta) = \\frac{\\text{opuesto}}{\\text{hipotenusa}}"),
    ("a = \\frac{\\text{F}_1 - \\text{F}_2}{\\text{m}}", "a = \\frac{F_1 - F_2}{m}"), ("c^2 = a^2 - 2ab \\cdot \\text{cos}(C)", "c^2 = a^2 - 2ab \\cdot \\cos(C)"),
    ("2 \\cdot \\text{a} \\cdot \\Delta\\text{x}", "2 \\cdot a \\cdot \\Delta x"), ("\\text{(x-h)}^2 = x^2", "(x-h)^2 = x^2"), ("\\text{masa molar}", "\\text{masa molar}"),
    ("E_p = mgh", "E_{p} = mgh"), ("PV = nRT", "PV = nRT"), ("", "")], F.arreglar)
ok("\\text{Rendimiento}" in F.arreglar("Rendimiento = (Real / Teórico) * 100") and "\\sqrt" in F.arreglar("s = sqrt(x^2 / N)"), "…las palabras como texto y la raíz como raíz")
tabla("reacciones", [("Sea 2H2 + O2 -> 2H2O en exceso", "Sea \\(\\mathrm{2H_{2} + O_{2} \\rightarrow 2H_{2}O}\\) en exceso"), ("CO2 = 44 g/mol", "CO2 = 44 g/mol"),
                     ("de C1 -> C2", "de C1 -> C2"), ("`H2 + O2 -> H2O`", "`H2 + O2 -> H2O`"), (None, None)], lambda t: F.reacciones(t)[0])
tabla("sustancias", [("el H2O y el CO2", "el H₂O y el CO₂"), ("CSS3, PHP8, B2B y H1", "CSS3, PHP8, B2B y H1"), ("usa `CO2`", "usa `CO2`"), (5, 5)], F.sustancias)

print("4. Lo que escribe la IA, limpio")


def armada(**campos):
    return A.armar_partes({"tipo": "multichoice", "enunciado": "", "formula": "", "tabla": [], "codigo": [], "pregunta": "", **campos})


ok(A._latex_entero({"formula": "\x0crac{a}{b} \theta", "codigo": ["\tx = 1"]}) == {"formula": "\\frac{a}{b} \\theta", "codigo": ["\tx = 1"]}, "«\\frac» sin su barra doblada se rehace; el tabulador del código no se toca")
tabla("un salto dentro de un texto del programa", [('print("a\nb")', 'print("a\\nb")'), ("x = 1\ny = 2", "x = 1\ny = 2"), ("# don't\nx = 1", "# don't\nx = 1"), ('s = """a\nb"""', 's = """a\nb"""')], A._saltos_en_su_texto)
q = armada(enunciado="Analiza el código: x = 1\nprint(x)", codigo=["x = 1", "print(x)"], pregunta="¿Qué imprime?")
ok(q["enunciado"].count("print(x)") == 1 and q["enunciado"].startswith("Analiza el código:"), f"el programa no sale dos veces ({q['enunciado']!r})")
q = armada(enunciado="Usa la fórmula d = sqrt((x2-x1)^2) para hallarla.", formula="d = \\sqrt{(x2-x1)^{2}}", pregunta="¿Cuánto mide?")
ok("\\sqrt" not in q["enunciado"], "la fórmula que ya está en el enunciado no se repite aparte")
ok("\\(v = d/t\\)" in armada(enunciado="Un móvil recorre 5 m.", formula="v = d/t", pregunta="¿Velocidad?")["enunciado"], "…y si no está, se pone")
VACIAS = ["¿Verdadero o falso?", "Verdadero", "Falso.", "True", "La afirmación anterior es:", "La afirmación es…", "True or False?", "Indica si es verdadero o falso.", "La afirmación anterior es verdadera.", "Esta afirmación es verdadera o falsa.", "¿Es correcta la afirmación anterior?"]
tabla("en verdadero o falso, la pregunta que sobra se quita", [(p, "El sol es una estrella.") for p in VACIAS], lambda p: armada(tipo="truefalse", enunciado="El sol es una estrella.", pregunta=p)["enunciado"])
ok("es falsa" in armada(tipo="truefalse", enunciado="El sol es una estrella.", pregunta="La afirmación anterior es falsa.")["enunciado"], "«La afirmación anterior es falsa» se queda: cambia la respuesta")
tabla("la retroalimentación no felicita a quien falló", [("Correcto. El radio es la mitad.", "El radio es la mitad."), ("¡Muy bien! es así.", "Es así."), ("Correcto es sumar.", "Correcto es sumar."), ("Correcto.", "Correcto.")],
      lambda t: armada(retroalimentacion=t)["retroalimentacion"])


def roto(codigo, enunciado):
    return A.codigo_roto({"enunciado": enunciado, "_recursos": {"codigo": codigo}})


ok(roto(["def f(:", "  return 1"], "¿Qué imprime?") and not roto(["def f(:", "  return 1"], "¿Qué error tiene?") and not roto(["def f():", "  return 1"], "¿Qué da?"), "un programa que no se puede leer se señala, salvo que se pregunte por el error")
ok(A.es_de_ortografia(mc("canción", "cancion")) and A.es_de_ortografia({"enunciado": "¿Qué palabra lleva tilde?"}) and not A.es_de_ortografia(mc("rojo", "azul", enunciado="¿De qué color es?")), "en una pregunta de ortografía no se ponen tildes")
p = {"preguntas": [{"tipo": "cloze", "huecos": [{"marcador": "A", "opciones": [{"texto": "h", "correcta": True}, {"texto": "", "correcta": False}]}, {"marcador": "B", "opciones": [{"texto": "a", "correcta": True}, {"texto": "b"}, {"texto": " "}]},
     {"marcador": "C", "opciones": [{"texto": "h"}, {"texto": "j"}, {"texto": "", "correcta": True}]}]}]}
p = A.preparar_payload(p)
ok([sorted(o["texto"] for o in h["opciones"]) for h in p["preguntas"][0]["huecos"]] == [["h", "—"], ["a", "b"], ["h", "j", "—"]], "«_idrógeno» con «h» o sin nada: la opción vacía se escribe «—» y la pregunta no se pierde")

print("5. Avisos: los que hacen falta y ninguno de más")


def avisos(q):
    return A.avisos_de_estructura(q)


def corta(respuesta, enunciado="¿Cómo se llama?"):
    return {"tipo": "shortanswer", "enunciado": enunciado, "respuesta_texto": respuesta}


tabla("respuesta corta", [("inercia", 0), ("punto y coma", 0), ("sumar los átomos", 1), ("aprender a aprender", 0), ("poder", 0), ("ser humano", 0), ("lugar geométrico", 0), ("una frase larga que nadie escribe igual", 1)], lambda t: len(avisos(corta(t))))
ok(avisos(corta("ATP y NADPH", "¿Cuáles son las dos moléculas?")) and not avisos(corta("ATP", "¿Qué molécula?")), "dos cosas en una respuesta corta: aviso")
TABLA = {"_recursos": {"tabla": [["Sistema", "Masa"], ["A", "2"], ["B", "5"], ["C", "3"]]}}
sobra = lambda *o: any("no está en la tabla" in a for a in avisos(mc(*o, **TABLA)))  # noqa: E731
ok(sobra("Sistema A", "Sistema B", "Sistema C", "Sistema D") and not sobra("Sistema A", "Sistema B", "Sistema C") and not sobra("Sistema A", "Sistema B", "Ninguno")
   and not sobra("Sistema A", "Sistema B", "No se puede saber") and not sobra("4 m/s", "2 m/s", "3 m/s") and not sobra("El A, porque es menor", "El B, porque es mayor", "Los tres"), "un candidato que no está en la tabla se señala; «Ninguno» o una cantidad, no")
FRASE = "Compramos pan, queso y vino, pero nada más."
ok(any("ya contiene la respuesta" in a for a in avisos(mc(FRASE, "Compramos pan queso y vino.", enunciado=f"¿Cómo se puntúa «{FRASE}»?"))) and
   not any("ya contiene" in a for a in avisos(mc("El radio", "El diámetro", enunciado="El radio y el diámetro…"))), "el enunciado que ya trae la respuesta copiada se señala")
ok(any("menos de dos opciones" in a for a in avisos({"tipo": "cloze", "enunciado": "El [A] sale.", "huecos": [{"marcador": "A", "opciones": [{"texto": "sol", "correcta": True}]}]})), "un espacio con una sola opción se escribe de nuevo")
ok("absolutos" not in A.pistas_de_la_correcta(mc("La tercera frase tiene un error", "La primera frase tiene un error", "Ninguna frase tiene un error")) and
   "absolutos" in A.pistas_de_la_correcta(mc("A veces conviene usarlo así", "Siempre conviene usarlo de este modo", "Conviene usarlo de otra manera")), "«Ninguna frase…» no es un absoluto que delate; «Siempre…» sí")
q = mc("Depende del contexto dado", "Siempre conviene hacerlo", "Conviene según el caso")
A.aplicar_equilibrio({"preguntas": [q]}, {"preguntas": [{"orden": 1, "incorrectas": ["Suele convenir hacerlo así", "La cuarta frase cambiada"]}]}, {1: ["absolutos"]})
ok([o["texto"] for o in q["opciones"]] == ["Depende del contexto dado", "Suele convenir hacerlo así", "Conviene según el caso"], "si solo delataba un «siempre», las demás incorrectas no se tocan")

print("6. «Tu toque»: algunas preguntas y reglas que dependen del tema")
ENC = {"origen": "tema", "tema": "Programación", "evaluacion": "Quiz", "total": 12, "tipos": {"modo": "mezcla"}, "exigencia": "equilibrada", "enfoque": [], "recursos": {"codigo": "algunas"},
       "temas": [{"nombre": "Ciclos", "peso": "normal", "trae": ["codigo"]}], "reglas": [{"regla": "El código tiene un error y se pide encontrarlo", "alcance": ["algunas"]}]}
lineas = PL.esqueleto(A.normalizar_encargo(ENC))
con = [ln for ln in lineas if ln.get("algunas")]
ok(2 <= len(con) <= 4 and all(ln["recurso"] == "codigo" for ln in con), f"una regla para «algunas» va en unas pocas, donde mejor cabe ({len(con)} de {len(lineas)})")
ok([ln["algunas"] for ln in PL.lineas_validas(json.loads(json.dumps(lineas)))] == [ln.get("algunas", []) for ln in lineas] and
   all(not ln["algunas"] for ln in PL.lineas_validas([{**ln, "algunas": 7} for ln in lineas])), "la pantalla las devuelve iguales; un dato raro no rompe nada")
tabla("«que haya preguntas de…» no son todas", [("que haya preguntas de encontrar el error", True), ("algunas preguntas con tablas", True), ("al menos dos problemas de cálculo", True), ("que siempre salga la fórmula", False), ("usa nombres del Caribe", False)],
      lambda t: bool(PL._SOLO_ALGUNAS.search(t)))
CONDICION = "Si la pregunta lleva ángulos, se expresan en grados"
q = {"tipo": "multichoice", "enunciado": "¿Cuánto es log(100)?", "cumple": []}
ok(C.reglas_sin_cumplir(q, [CONDICION]) == [] and C.reglas_sin_cumplir(q, ["Nombra a la empresa Marea"]) == ["Nombra a la empresa Marea"], "una regla con condición no se exige; una fija, sí")
texto = PL.texto_linea({**lineas[0], "algunas": []}, A.normalizar_encargo({**ENC, "reglas": [{"regla": CONDICION, "alcance": ["todas"]}]}))
ok("SOLO SI VIENE AL CASO" in texto, "…y a la IA se le dice que es solo si viene al caso")

print("7. Textos hostiles: nada se queda pensando")
ATAQUES = ["(" * 9000, "\\frac{" * 3000, "a^" * 8000, "2H2 + " * 4000, "H2O" * 6000, "x = " * 6000, "5 t² " * 5000, "\\text{" * 3000, "| a " * 6000, "sen(" * 5000, "1," * 9000, "1.000" * 4000, "a b " * 6000,
           "\n" * 20000, " " * 20000, "`" * 9000, "\\(" * 6000, "-" * 20000, "a / " * 6000, "log(" * 4000, "=" * 9000, "{}" * 9000, "√" * 9000, "A) " * 6000]
FUNCIONES = {"envolver": envolver, "expresion": expresion, "arreglar": F.arreglar, "reacciones": F.reacciones, "sustancias": F.sustancias, "formula_quimica": F.formula_quimica,
             "en_matematicas": K.en_matematicas, "huella_opcion": K.huella_opcion, "cuales": lambda t: K.cuales(t, {"A": t[1:], "B": "x"}), "coincide": lambda t: K.coincide("shortanswer", t, t[1:]),
             "posibles": N.posibles, "lecturas": N.lecturas, "numeros_en": N.numeros_en, "saltos": A._saltos_en_su_texto, "ortografia": lambda t: A.es_de_ortografia({"enunciado": t}),
             "sin_repetir": lambda t: A._sin_repetir(t[:12000], ["x = 1", "print(x)"], [["a", "b"], ["1", "2"]]), "armar": lambda t: armada(enunciado=t[:12000], pregunta=t[:2000], formula=t[:600], retroalimentacion=t[:3000]),
             "avisos": lambda t: avisos(mc(t[:600], t[:599], enunciado=t[:12000], **TABLA)), "algunas": lambda t: PL._SOLO_ALGUNAS.search(t[:300])}
lentas = []
for nombre, fn in FUNCIONES.items():
    for t in ATAQUES:
        antes = time.perf_counter()
        fn(t)
        tardo = time.perf_counter() - antes
        if tardo > 1:
            lentas.append((nombre, t[:8], round(tardo, 1)))
ok(not lentas, f"{len(FUNCIONES)} funciones con {len(ATAQUES)} textos hostiles, todas en menos de 1 s {lentas[:6]}")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
