"""
test_formulas_sueltas.py — Las fórmulas que la IA escribe en texto plano se envuelven en \\( … \\) (Cato, 3.10).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_formulas_sueltas.py

Caso real (3-dic-2026): un examen de métodos numéricos creado con Cato salió en papel con «f(x) = x^2 - 4» y
«x_m = (a + b) / 2» porque Gemini no usó LaTeX. Sin red ni Gemini.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from formulas_sueltas import a_latex, envolver, parece_codigo  # noqa: E402
from latex_texto import formulas_a_texto  # noqa: E402

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


print("1. Se envuelven (los enunciados del examen de métodos numéricos)")
CASOS = [
    ("Para la función f(x) = x^2 - 4, con un intervalo inicial [0, 3], calcule el punto medio. Fórmula: x_m = (a + b) / 2",
     "Para la función \\(f(x) = x^{2} - 4\\), con un intervalo inicial [0, 3], calcule el punto medio. Fórmula: \\(x_{m} = (a + b) / 2\\)"),
    ("usando la fórmula: x_r = b - (f(b)*(a - b)) / (f(a) - f(b)).",
     "usando la fórmula: \\(x_{r} = b - (f(b) \\cdot (a - b)) / (f(a) - f(b))\\)."),
    ("Para f(x) = x^2 - 3 y f'(x) = 2x, con x_0 = 2, calcule la primera iteración x_1.",
     "Para \\(f(x) = x^{2} - 3\\) y \\(f'(x) = 2x\\), con \\(x_{0} = 2\\), calcule la primera iteración \\(x_{1}\\)."),
    ("Fórmula: x_1 = x_0 - f(x_0) / f'(x_0).", "Fórmula: \\(x_{1} = x_{0} - f(x_{0}) / f'(x_{0})\\)."),
    ("una función f(x) = x^3 - 6x^2 + 11x - 6. Se sabe", "una función \\(f(x) = x^{3} - 6x^{2} + 11x - 6\\). Se sabe"),
    ("la función de transferencia es f(x) = e^x - 3x. En el intervalo", "la función de transferencia es \\(f(x) = e^{x} - 3x\\). En el intervalo"),
    ("Considerando f(x) = sin(x) y f'(x) = cos(x), con x_0 = 3",
     "Considerando \\(f(x) = \\sin(x)\\) y \\(f'(x) = \\cos(x)\\), con \\(x_{0} = 3\\)"),
    ("La raíz de sqrt(x) - 2 = 0 es", "La raíz de \\(\\sqrt{x} - 2 = 0\\) es"),
    ("Si a^(n+1) = 8", "Si \\(a^{n+1} = 8\\)"),
]
for crudo, esperado in CASOS:
    ok(envolver(crudo) == esperado, f"«{crudo[:50]}…» → {envolver(crudo)!r}" if envolver(crudo) != esperado else f"«{crudo[:60]}»")

print("2. No se tocan (texto, intervalos, puntos, código, lo que ya es LaTeX)")
IGUALES = [
    "El valor de a y b es 3. La raíz está en [1, 2]. Valor (2 pts).",
    "Calcule el área de un círculo de radio 3 cm.",
    "def f(x):\n    return x**2 + mi_var",
    "Ya en LaTeX: \\(x^2 + 1\\) y \\[\\frac{a}{b}\\]",
    "La variable mi_variable guarda el total.",
    "El intervalo [0, 1.5] contiene la raíz.",
    "Complete: la derivada es [A] y la integral es [B].",
    "Respuesta: 3,75",
    "Una cosa = otra cosa, y el seno de un ángulo.",
    "Use la fórmula de la bisección con a = 1 y b = 2.",
    "",
]
for t in IGUALES:
    ok(envolver(t) == t, f"igual: «{t[:50]}»" + ("" if envolver(t) == t else f" → {envolver(t)!r}"))
ok(envolver(None) is None, "None se devuelve igual")
ok(envolver("Ya en LaTeX \\(x^2\\) y suelta x^2 + 1 = 0.") == "Ya en LaTeX \\(x^2\\) y suelta \\(x^{2} + 1 = 0\\).",
   "lo que ya está en LaTeX se respeta y lo suelto del mismo texto se envuelve")
ok(envolver("la derivada de x^2 es [A] y la de x^3 es [B]") == "la derivada de \\(x^{2}\\) es [A] y la de \\(x^{3}\\) es [B]",
   "los espacios [A] de completar quedan fuera de la fórmula")
ok(parece_codigo("for i in range(3):\n    total = total + i") and not parece_codigo("Para f(x) = x^2 - 4, calcule x_1."),
   "reconoce el código de programación (ahí «a^b» o «mi_var» no son fórmulas)")

print("3. La notación pasa a LaTeX que el papel y Moodle entienden")
ok(a_latex("x_10 + y^-1") == "x_{10} + y^{-1}", "subíndices y exponentes de más de un carácter van entre llaves")
ok(a_latex("2*x") == "2 \\cdot x", "el asterisco es un punto de multiplicación")
ok(a_latex("sen(x)") == "\\operatorname{sen}(x)", "«sen» (español) como función")
texto, convertidas, dejadas = formulas_a_texto(envolver("Para f(x) = x^2 - 4, con x_0 = 2"))
ok(texto == "Para f(x) = x² - 4, con x₀ = 2" and convertidas == 2, f"en el papel: «{texto}» (antes salía «x^2 - 4»)")

import formulas  # noqa: E402
from latex_texto import latex_a_texto  # noqa: E402
for latex, dibujar in (("e^{x} - 3x", True), ("x_{r} = b - a", True), ("x^{2} - 4", False), ("x_{0} = 2", False)):
    ok(formulas.conviene_dibujar(latex, latex_a_texto(latex)) == dibujar,
       f"«{latex}»: " + ("se dibuja (no hay «ˣ» ni «ᵣ» en la fuente: antes salía «e^x»)" if dibujar else "se escribe como texto (x², x₀)"))

print("4. Revisión antes de la 3.12 (casos que salían mal)")
for texto, esperado, por_que in (
        ("La letra 'a' es una vocal.", "La letra 'a' es una vocal.", "una letra entre comillas no es una prima"),
        ("El valor de 'x' cambia.", "El valor de 'x' cambia.", "ídem con «'x'»"),
        ("Si x = 15, ¿cuál imprime 'Mayor que 10'?", "Si x = 15, ¿cuál imprime 'Mayor que 10'?",
         "lo que va entre comillas no se toca (la de cierre no es una prima; caso de una grabación)"),
        ("Para f'(x) = 2x y g'(x) = 3, compare.", "Para \\(f'(x) = 2x\\) y \\(g'(x) = 3\\), compare.", "las primas pegadas a su letra sí"),
        ("El costo es $5 * 3 unidades.", "El costo es $5 * 3 unidades.", "no se envuelve un tramo que empieza con «*» (dejaba «$5 \\(\\cdot 3\\)»)"),
        ("Use H_2O como ejemplo.", "Use \\(H_{2}O\\) como ejemplo.", "«H_2O»: el subíndice es el número, no «2O»"),
        ("¿cuánto vale n^2?", "¿cuánto vale \\(n^{2}\\)?", "el «?» final no impide envolver"),
        ("Halle x_r y x_10.", "Halle \\(x_{r}\\) y \\(x_{10}\\).", "subíndice de una letra o de un número")):
    ok(envolver(texto) == esperado, f"{por_que}: {envolver(texto)!r}")

for texto, esperado in (("Sea f(x) = x^2 +\n3x - 1.", "Sea f(x) = x^2 +\n3x - 1."),
                        ("Si f(x) = x^2 - 4\ncalcule f(2).", "Si \\(f(x) = x^{2} - 4\\)\ncalcule f(2)."),
                        ("a^2 +\n\nb^2", "a^2 +\n\n\\(b^{2}\\)")):
    try:
        salida = envolver(texto)
    except Exception as exc:  # noqa: BLE001
        salida = f"ERROR {exc}"
    ok(salida == esperado, f"una fórmula partida en dos líneas no rompe nada (antes: error y Cato perdía la evaluación): {salida!r}")

print()
for texto, esperado in (("x^2 y ```x``` aquí", "\\(x^{2}\\) y ```x``` aquí"), ("x^2\n```\nsin cerrar", "\\(x^{2}\\)\n```\nsin cerrar"),
                        ("Sea `a = x^2` y y^3.", "Sea `a = x^2` y \\(y^{3}\\).")):
    assert envolver(texto) == esperado, (texto, envolver(texto))     # un ``` sin cerrar no se llama sin fin
print("  ok   el código sin cerrar o dentro de la frase no rompe ni se toca")

print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
