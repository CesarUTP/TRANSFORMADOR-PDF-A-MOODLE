"""
calculo_seguro.py — la operación que Cato escribe para cada respuesta numérica, calculada aquí (3.30).

La IA razona bien el planteamiento y a veces se equivoca en la cuenta. Por eso entrega, además de la respuesta, la
operación con números («(120 + 80) / 4») y el resultado lo pone este módulo. No usa `eval` ni ejecuta código: recorre el
árbol de la expresión y solo admite números, operaciones y unas pocas funciones; cualquier otra cosa no se calcula.
"""

import ast
import math
import re
import warnings
from typing import Any, List, Optional, Tuple

MAX_CARACTERES, MAX_NODOS, MAX_EXPONENTE, MAX_VALOR = 400, 120, 400, 1e200


class NoSeCalcula(ValueError):
    pass


_FUNCIONES = {
    "sqrt": math.sqrt, "abs": abs, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
    "atan": math.atan, "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2, "exp": math.exp,
    "floor": math.floor, "ceil": math.ceil, "radians": math.radians, "degrees": math.degrees,
    "min": min, "max": max, "round": round, "factorial": lambda n: _factorial(n), "comb": lambda n, k: _comb(n, k),
}
_VARIOS = {"min": (1, 30), "max": (1, 30), "round": (1, 2), "log": (1, 2), "comb": (2, 2)}
_CONSTANTES = {"pi": math.pi, "e": math.e}


def _entero_corto(n: float, tope: int) -> int:
    if n != int(n) or not 0 <= n <= tope:
        raise NoSeCalcula("fuera de rango")
    return int(n)


def _factorial(n: float) -> int:
    return math.factorial(_entero_corto(n, 100))


def _comb(n: float, k: float) -> int:
    return math.comb(_entero_corto(n, 1000), _entero_corto(k, 1000))


def _limpiar(texto: str) -> str:
    t = str(texto or "").strip().strip("`$").replace("\u2212", "-").replace("\u00d7", "*").replace("\u00b7", "*").replace("\u00f7", "/")
    return t.replace("^", "**").replace("\u221a", "sqrt").replace("\u03c0", "pi").replace("math.", "").replace("np.", "").strip()


def _calcular(t: str, grados: bool = False, base10: bool = False) -> Optional[float]:
    if not t or len(t) > MAX_CARACTERES or not re.search(r"\d|pi", t):
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            arbol = ast.parse(t, mode="eval")
        if sum(1 for _ in ast.walk(arbol)) > MAX_NODOS:
            return None
        valor = float(_valor(arbol.body, grados, base10))
    except (NoSeCalcula, SyntaxError, ValueError, TypeError, ArithmeticError, MemoryError, RecursionError):
        return None
    return valor if math.isfinite(valor) else None


_ANGULO = re.compile(r"(?<![a-z])(?:sin|cos|tan)\(\s*-?\s*(\d{1,4}(?:\.\d{1,6})?)\s*\)")
_UN_LOG = re.compile(r"(?<![a-z])log\((?!.{0,200}(?:log|ln)\(.{0,200}/|[^()]{0,200},)")


def posibles(texto: Any) -> Tuple[List[float], bool]:
    """(resultados que puede tener la operación, ¿hay duda?). Casi siempre es uno. La IA a veces escribe el ángulo en grados
    («sin(30)»), «log» por el de base 10, «15 % 200» por el quince por ciento o «1,500» por mil quinientos: en esos casos van
    todas las lecturas, la más probable primero."""
    t = _limpiar(texto)
    # «(3 + 5) / 2 = 4» o «x = (3 + 5) / 2»: el lado que sea una operación.
    lados = [x.strip() for x in t.split("=")]
    t = next((x for x in lados if re.search(r"[-+*/(!%]", x[1:]) and re.search(r"\d|pi", x)), lados[0])
    valores: List[float] = []

    def anotar(v: Optional[float]) -> None:
        if v is not None and not any(abs(v - x) <= 1e-12 * max(1.0, abs(x)) for x in valores):
            valores.append(v)

    en_grados = [float(x) for x in _ANGULO.findall(t)]
    if any(x > 6.3 for x in en_grados):                    # más de una vuelta en radianes: son grados
        anotar(_calcular(t, grados=True))
        duda = False
    else:
        duda = bool(en_grados and any(en_grados))
        anotar(_calcular(t))
        if duda:
            anotar(_calcular(t, grados=True))
    if _UN_LOG.search(t):
        n = len(valores)
        anotar(_calcular(t, base10=True))
        duda = duda or len(valores) > n
    if "%" in t:
        n = len(valores)
        anotar(_calcular(re.sub(r"(\d)\s{0,3}%\s{0,3}(?=[\d(])", r"\1/100*", re.sub(r"(\d)\s{0,3}%(?=\s{0,3}(?:[*)+/-]|$))", r"\1/100", t))))
        duda = duda or len(valores) > n and n > 0
    if not valores:                                        # escrita como en el cuaderno: «1,500 + 200», «(5 + 3)(2)», «5!»
        u = re.sub(r"(?<![\w!)])(\d{1,3})!(?!=)", r"factorial(\1)", t)
        u = re.sub(r"\)\s{0,3}(?=[(\d])", ")*", re.sub(r"(?<![A-Za-z\d_.])(\d{1,15}(?:\.\d{1,10})?)\s{0,3}\(", r"\1*(", u))
        for v in (re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", u), re.sub(r"(?<=\d),(?=\d)", ".", u)):
            anotar(_calcular(v))
        duda = len(valores) > 1
    return valores, duda


def calcular(texto: Any) -> Optional[float]:
    """El resultado de la operación (la lectura más probable), o None si no es una operación que se pueda calcular aquí."""
    valores = posibles(texto)[0]
    return valores[0] if valores else None


def _valor(n: ast.AST, grados: bool = False, base10: bool = False) -> float:
    if isinstance(n, ast.Constant):
        if isinstance(n.value, bool) or not isinstance(n.value, (int, float)):
            raise NoSeCalcula("no es un número")
        return _acotar(n.value)
    if isinstance(n, ast.Name) and n.id in _CONSTANTES:
        return _CONSTANTES[n.id]
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
        v = _valor(n.operand, grados, base10)
        return -v if isinstance(n.op, ast.USub) else v
    if isinstance(n, ast.BinOp):
        a, b = _valor(n.left, grados, base10), _valor(n.right, grados, base10)
        if isinstance(n.op, ast.Add):
            return _acotar(a + b)
        if isinstance(n.op, ast.Sub):
            return _acotar(a - b)
        if isinstance(n.op, ast.Mult):
            return _acotar(a * b)
        if isinstance(n.op, ast.Div):
            return _acotar(a / b)
        if isinstance(n.op, ast.FloorDiv):
            return _acotar(a // b)
        if isinstance(n.op, ast.Mod):
            return _acotar(a % b)
        if isinstance(n.op, ast.Pow):
            # Sin tope, 9**9**9 dejaría la app colgada.
            if abs(b) > MAX_EXPONENTE or abs(a) > 1e9 or (a < 0 and b != int(b)):
                raise NoSeCalcula("exponente")
            return _acotar(float(a) ** b)
        raise NoSeCalcula("operación")
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCIONES and not n.keywords:
        minimo, maximo = _VARIOS.get(n.func.id, (1, 1))
        if not minimo <= len(n.args) <= maximo:
            raise NoSeCalcula("argumentos")
        args: List[Any] = [_valor(a, grados, base10) for a in n.args]
        if grados and n.func.id in ("sin", "cos", "tan"):
            args[0] = math.radians(args[0])
        if base10 and n.func.id == "log" and len(args) == 1:
            return _acotar(math.log10(args[0]))
        if n.func.id == "round" and len(args) == 2:
            args[1] = _entero_corto(args[1], 12)
        return _acotar(_FUNCIONES[n.func.id](*args))
    raise NoSeCalcula(type(n).__name__)


def _acotar(v: float) -> float:
    if abs(v) > MAX_VALOR:
        raise NoSeCalcula("demasiado grande")
    return v


def decimales(texto: str) -> int:
    """Cuántos decimales trae escrito un número («3.50» → 2)."""
    m = re.search(r"[.,](\d{1,12})\s*$", str(texto or "").strip())
    return len(m.group(1)) if m else 0


def es_ese_resultado(valor: float, escrito: float, n_decimales: int) -> bool:
    """¿El número escrito es el resultado, tal cual o redondeado a los decimales con que se escribió?"""
    if abs(valor - escrito) <= 1e-9 * max(1.0, abs(valor)):
        return True
    return abs(valor - escrito) <= 0.5 * 10 ** -n_decimales * 1.02


def como_texto(valor: float, n_decimales: int) -> str:
    """El resultado con esos decimales, sin ceros de más («4.50» → «4.5», «16» → «16»)."""
    t = f"{valor:.{max(0, min(n_decimales, 10))}f}"
    t = t.rstrip("0").rstrip(".") if "." in t else t
    return "0" if t in ("-0", "") else t


_NUMERO_EN_TEXTO = re.compile(r"(?<![\w.,])[-\u2212]?(?:\d{1,3}(?:,\d{3}){1,4}\.\d{1,10}|\d{1,3}(?:\.\d{3}){1,4},\d{1,10}|\d{1,3}(?:[.,]\d{3}){2,4}|"
                              r"\d{1,15}(?:[.,]\d{1,10})?)(?![\w]|[.,]\d)")


def numeros_en(texto: str) -> List[str]:
    return [m.group(0).replace("\u2212", "-") for m in _NUMERO_EN_TEXTO.finditer(str(texto or "")[:4000])]


def lecturas(texto: Any) -> List[float]:
    """Los valores que puede tener un número escrito: «1,500» es 1,5 o 1500; «1,500.50» solo puede ser 1500,5. []: no es un número."""
    t = re.sub(r"\s", "", str(texto or "")[:60]).replace("\u2212", "-").lstrip("+")
    if not re.fullmatch(r"-?(?:\d[\d.,]*|\.\d+)(?:[eE][-+]?\d{1,3})?", t):
        return []
    if t.count(",") + t.count(".") <= 1:
        formas = [t.replace(",", ".")]
        if re.fullmatch(r"-?[1-9]\d{0,2}[.,]\d{3}", t):
            formas.append(re.sub(r"[.,]", "", t))
    else:                                                  # el último signo es el decimal, si no se repite
        ultimo = max(t.rfind(","), t.rfind("."))
        otro = "." if t[ultimo] == "," else ","
        if t.count(t[ultimo]) > 1 and not re.fullmatch(r"-?\d{1,3}(?:[.,]\d{3})+", t):
            return []
        formas = [re.sub(r"[.,]", "", t)] if t.count(t[ultimo]) > 1 else [t.replace(otro, "").replace(",", ".")]
    try:
        return [v for v in (float(x) for x in formas) if math.isfinite(v)]
    except ValueError:
        return []


def resultado_en(valor: float, texto: str) -> Optional[bool]:
    """¿Una opción («16 cm», «S/ 4.50 por unidad») da ese resultado? None si no trae ningún número con qué comparar."""
    numeros = numeros_en(texto)
    if not numeros:
        return None
    for x in numeros:
        for i, escrito in enumerate(lecturas(x)):
            n = 0 if i else decimales(x)                   # la segunda lectura es la de los miles
            if es_ese_resultado(valor, escrito, n):
                return True
            # Un porcentaje puede venir como fracción (0.25 → «25 %»).
            if "%" in texto and es_ese_resultado(valor * 100, escrito, n):
                return True
    return False
