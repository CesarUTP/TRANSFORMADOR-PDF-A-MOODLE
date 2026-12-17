"""
formulas_sueltas.py — Las fórmulas que la IA escribe «a mano» («f(x) = x^2 - 4», «x_m = (a + b) / 2», «f'(x_0)»),
envueltas en LaTeX \\( … \\) para que se vean bien en todas partes.

Toda la app ya entiende \\( … \\): el editor muestra la vista previa (KaTeX), Moodle la dibuja (MathJax) y el papel la
escribe como texto (latex_texto: x², √2) o la dibuja como imagen (formulas.py). Lo que no estaba entre \\( y \\) salía
tal cual: «x^2 - 4» en el PDF. Medido con Gemini real (3-dic-2026, un examen de métodos numéricos): aunque el prompt
pide LaTeX, a veces escribe la notación de texto plano.

Es conservador: solo envuelve un tramo con ^, _, ' (prima), * o una función f(…) junto a un «=»; corta en las palabras
(«con», «para», «y») y en los corchetes ([0, 3] y los espacios [A] de completar quedan como están); no toca lo que ya
está entre \\( y \\) ni un texto que parezca código de programación. Solo se usa con lo que escribe Cato (la IA): en
una conversión, el contenido del documento no se cambia.

    envolver("Para f(x) = x^2 - 4, calcule x_1.") → "Para \\(f(x) = x^{2} - 4\\), calcule \\(x_{1}\\)."
"""

import re
from typing import List, Optional, Tuple

from patrones import entre_corchetes, entre_parentesis

# Lo que ya está en LaTeX se deja como está.
_YA_LATEX = re.compile(entre_parentesis("+") + "|" + entre_corchetes("+"))
_FUNCIONES = ("sin", "cos", "tan", "sen", "cot", "sec", "csc", "ln", "log", "exp", "sqrt")
# Un trozo (entre espacios) que puede ser parte de una fórmula: letras sueltas, números, operadores, paréntesis.
_TROZO_MATEMATICO = re.compile(r"[A-Za-z0-9_^'()+\-−*/=.,|{}]+")
_OPERADOR = set("+-−*/=^_(")
_OPERADOR_FINAL = set("+-−*/=^_(")
_OPERADOR_INICIAL = set("+-−*/=^_)")


def parece_codigo(texto: str) -> bool:
    """¿Trae código de programación? (ahí «a^b» o «mi_var» no son fórmulas)."""
    t = texto or ""
    return bool(re.search(r"^[ \t]{2,}\S|[;{}]\s*$|==|!=|\b(def|return|print|import|for|while|function|var|let|const|int)\b\s*[\w(]",
                          t, re.M))


def _letras(trozo: str) -> List[str]:
    """Las «palabras» de letras del trozo (para saber si es español o una fórmula)."""
    return re.findall(r"[A-Za-z]+", trozo)


def _es_matematico(trozo: str) -> bool:
    """Un trozo sin espacios que puede ser parte de una fórmula: sus palabras son letras sueltas o funciones."""
    if not _TROZO_MATEMATICO.fullmatch(trozo) or trozo.startswith("'"):
        return False             # «'a'» es una letra entre comillas, no una prima (revisión del 3-dic-2026)
    # Solo letras sueltas o nombres de función: «cosa» o «seno» son palabras, no «cos» + «a» (revisión del 3-dic-2026).
    return all(len(p) == 1 or p in _FUNCIONES for p in _letras(trozo)) and not re.fullmatch(r"[.,]+", trozo)


def _sin_puntuacion_final(trozo: str) -> Tuple[str, str]:
    """«4,» → («4», «,»): la coma o el punto que cierran la frase no son de la fórmula."""
    m = re.fullmatch(r"(.*?)([.,:;?!]*)", trozo, re.S)
    return m.group(1), m.group(2)


def _equilibrado(s: str) -> bool:
    n = 0
    for c in s:
        n += (c == "(") - (c == ")")
        if n < 0:
            return False
    return n == 0


def _es_formula(s: str) -> bool:
    """¿El tramo es de verdad una fórmula? (no basta «[0, 3]» ni «(2 pts)»)."""
    if len(s) < 3 or not _equilibrado(s) or not re.search(r"[A-Za-z0-9]", s):
        return False
    # Un tramo no empieza ni termina en un operador: «$5 * 3» dejaba fuera el «$5» y envolvía «* 3».
    if s[0] in "*/=^_+" or s[-1] in "*/=^_+-−":
        return False
    if re.search(r"[\^_'*]", s) and re.search(r"[A-Za-z0-9)]\s*[\^_]|'|\*", s):
        return True
    if "sqrt(" in s:
        return True
    return "=" in s and bool(re.search(r"(?<![A-Za-z])(?:[a-zA-Z]|sin|cos|tan|sen|ln|log|exp)\(", s))


def _grupo(s: str, i: int) -> Tuple[str, int]:
    """El argumento de ^ o _ que empieza en s[i]: (…) equilibrado, -n, o una corrida de letras/números."""
    if i < len(s) and s[i] == "(":
        n, j = 0, i
        while j < len(s):
            n += (s[j] == "(") - (s[j] == ")")
            if n == 0:
                return s[i + 1:j], j + 1
            j += 1
        return s[i:], len(s)
    # Números, o letras con sus números detrás (x_1, x_max, x_n2); «H_2O» es H₂O, no H con «2O» abajo.
    m = re.match(r"[-−]?(?:[0-9]+(?:\.[0-9]+)?|[A-Za-z]+[0-9]*)", s[i:])
    if m:
        return m.group(0), i + m.end()
    return "", i


def a_latex(s: str) -> str:
    """La notación de texto plano de UNA fórmula, en LaTeX (sin los \\( \\))."""
    out: List[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c in "^_":
            arg, j = _grupo(s, i + 1)
            if arg:
                out.append(f"{c}{{{a_latex(arg)}}}")
                i = j
                continue
        if c == "*":
            out.append(" \\cdot ")
            i += 1
            continue
        m = re.match(r"(sqrt|sin|cos|tan|cot|sec|csc|ln|log|exp|sen)(?=\()", s[i:])
        if m and (i == 0 or not s[i - 1].isalpha()):
            nombre = m.group(1)
            if nombre == "sqrt":
                arg, j = _grupo(s, i + 4)
                out.append(f"\\sqrt{{{a_latex(arg)}}}")
                i = j
                continue
            out.append("\\operatorname{sen}" if nombre == "sen" else f"\\{nombre}")
            i += len(nombre)
            continue
        out.append(c)
        i += 1
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def _envolver_tramo(texto: str) -> str:
    """Envuelve las fórmulas de un texto SIN LaTeX."""
    piezas = re.split(r"(\s+)", texto)           # trozos y los espacios entre ellos, en orden
    salida: List[str] = []
    i = 0
    while i < len(piezas):
        trozo = piezas[i]
        if not trozo or trozo.isspace() or not _es_matematico(_sin_puntuacion_final(trozo)[0]):
            salida.append(trozo)
            i += 1
            continue
        # Un tramo: trozos matemáticos seguidos, unidos por un operador (dos operandos solo con un espacio, como
        # «3 y f'(x)», cortan: «y» es una palabra).
        j = i
        while j + 2 < len(piezas):
            actual, siguiente = _sin_puntuacion_final(piezas[j])[0], piezas[j + 2]
            # Un salto de línea corta (una fórmula no sigue en la línea de abajo: así también se cortaba el código).
            if "\n" in piezas[j + 1] or _sin_puntuacion_final(piezas[j])[1] or not _es_matematico(_sin_puntuacion_final(siguiente)[0]):
                break
            if not (actual[-1:] in _OPERADOR_FINAL or siguiente[:1] in _OPERADOR_INICIAL or siguiente[:1] in "(" and actual[-1:] in "=+-−*/"):
                break
            j += 2
        tramo = "".join(piezas[i:j + 1])
        cuerpo, puntuacion = _sin_puntuacion_final(tramo)
        # Una letra suelta al borde de una frase («a», «y», «o», «e») no es fórmula si no la acompaña un operador.
        if _es_formula(cuerpo):
            salida.append(f"\\({a_latex(cuerpo)}\\){puntuacion}")
        else:
            salida.append(tramo)
        i = j + 1
    return "".join(salida)


_CON_CERCAS = re.compile(r"(^[ \t]{0,8}```[^\n]{0,40}\n(?:(?![ \t]{0,8}```)[^\n]*\n)*[ \t]{0,8}```[ \t]{0,8}$)", re.MULTILINE)


_EN_LINEA = re.compile(r"(```[^`\n]{1,200}```|`[^`\n]{1,200}`)")


def envolver(texto: Optional[str]) -> Optional[str]:
    """`texto` con sus fórmulas de texto plano envueltas en \\( … \\). Lo que ya está en LaTeX, el código y los
    corchetes quedan como están. Si no hay nada que envolver, devuelve el mismo texto."""
    if not isinstance(texto, str) or not re.search(r"[\^_'*=]", texto):
        return texto
    trozos = _CON_CERCAS.split(texto) if "```" in texto else [texto]
    if len(trozos) == 1 and "`" in texto:
        trozos = _EN_LINEA.split(texto)
    if len(trozos) > 1:                      # el código (entre ``` o `comillas invertidas`) no se toca; lo demás, sí
        return "".join(t if k % 2 else envolver(t) for k, t in enumerate(trozos))
    if parece_codigo(texto):
        return texto
    partes: List[str] = []
    ultimo = 0
    for m in _YA_LATEX.finditer(texto):
        partes.append(_por_corchetes(texto[ultimo:m.start()]))
        partes.append(m.group(0))
        ultimo = m.end()
    partes.append(_por_corchetes(texto[ultimo:]))
    return "".join(partes)


# Lo que no se toca: los corchetes («[0, 3]», «[A]» de completar) y un texto entre comillas simples («'Mayor que
# 10'»: la comilla de cierre no es una prima; caso real de una grabación). Una prima va pegada a su letra («f'(x)»),
# así que la comilla que abre (sin letra delante) no se confunde con ella.
# El tope de los corchetes: sin él, cada «[» que no se cierra recorre todo el resto del texto.
_INTOCABLE = re.compile(r"(\[[^\]]{0,500}\]|(?<![\w)])'[^'\n]*'(?![\w(]))")


def _por_corchetes(texto: str) -> str:
    """Se envuelve lo que hay entre los corchetes y los textos entre comillas, por separado."""
    return "".join(p if _INTOCABLE.fullmatch(p) else _envolver_tramo(p) for p in _INTOCABLE.split(texto))
