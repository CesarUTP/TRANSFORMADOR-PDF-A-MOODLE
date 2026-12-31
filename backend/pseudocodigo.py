"""
pseudocodigo.py — el código de una pregunta, tal como lo lee el estudiante, en el Python que sabe seguir traza_codigo (3.36).

Muchas preguntas llevan pseudocódigo en español, «for i from 0 to n» o algo al estilo de C. La IA, al comprobarlas, lo
traducía de memoria y le agregaba lo que faltaba (una condición, la salida temprana): el resultado era el del algoritmo
famoso, no el del código impreso. Aquí se traduce renglón por renglón, sin arreglar nada. Lo que no se entiende con
seguridad no se traduce: devuelve None y no se afirma nada.

`cortado` dice si al código le falta un trozo (un ciclo sin cuerpo, un «mientras» que nunca termina).
"""

import ast
import re
import warnings
from typing import Dict, List, Optional, Tuple

import traza_codigo

MAX_LINEAS, MAX_RENGLON = 60, 200

_TEXTOS = re.compile(r"\"[^\"\n]{0,200}\"|'[^'\n]{0,200}'")

# ── Expresiones ─────────────────────────────────────────────────────────────
_SIMBOLOS = (("≤", "<="), ("≥", ">="), ("≠", "!="), ("<>", "!="), ("←", "="), (":=", "="), ("&&", " and "), ("||", " or "), ("×", "*"),
             ("−", "-"), ("–", "-"), ("===", "=="), ("!==", "!="))
_PALABRAS = {"verdadero": "True", "falso": "False", "true": "True", "false": "False", "nulo": "None", "null": "None", "nil": "None",
             "mod": "%", "div": "//", "and": "and", "or": "or", "not": "not", "no": "not"}
_LARGO = r"(?:length|longitud|tama[nñ]o|size|len|largo)"


def _fuera_de_textos(s: str, hacer) -> str:
    """Aplica `hacer` a lo que no está entre comillas."""
    salida, corte = [], 0
    for m in _TEXTOS.finditer(s):
        salida += [hacer(s[corte:m.start()]), m.group(0)]
        corte = m.end()
    return "".join(salida + [hacer(s[corte:])])


def _expresion(s: str, condicion: bool = False, letras: bool = True) -> str:
    """Una expresión en Python. `letras`: si «y» y «o» son palabras (no lo son cuando el programa usa esas variables)."""
    def hacer(t: str) -> str:
        for de, a in _SIMBOLOS:
            t = t.replace(de, a)
        t = re.sub(r"!(?![=\s])", " not ", t)
        t = re.sub(rf"\b([A-Za-z_]\w{{0,30}})\.{_LARGO}\b(?:\(\))?", r"len(\1)", t, flags=re.I)
        t = re.sub(rf"\b{_LARGO}\(", "len(", t, flags=re.I)
        t = re.sub(r"\b([A-Za-z_]\w{0,30})\.(?:isEmpty|is_empty|empty|esta_?vaci[ao])\(\)", r"(len(\1) == 0)", t, flags=re.I)
        t = re.sub(r"\b([A-Za-z_]\w{0,30})\.(?:peek|top|cima|tope)\(\)", r"\1[-1]", t, flags=re.I)
        t = re.sub(r"\b([A-Za-z_]\w{0,30})\.(?:front|frente)\(\)", r"\1[0]", t, flags=re.I)
        t = re.sub(r"\b([A-Za-z_]\w{0,30})\.(?:dequeue|desencolar|shift)\(\)", r"\1.pop(0)", t, flags=re.I)
        t = re.sub(r"\b([A-Za-z_]\w{0,30})\.desapilar\(\)", r"\1.pop()", t, flags=re.I)
        t = re.sub(r"\b[A-Za-z]{2,10}\b", lambda m: _PALABRAS.get(m.group(0).lower(), m.group(0)), t)
        if letras:
            t = re.sub(r"(?<=[\w\])]) (?:y|Y) (?=[\w(])", " and ", t)
            t = re.sub(r"(?<=[\w\])]) (?:o|O|u) (?=[\w(])", " or ", t)
        if condicion:
            t = re.sub(r"(?<![<>=!])=(?!=)", "==", t)
        return t
    return _fuera_de_textos(s, hacer).strip()


# ── Renglones ───────────────────────────────────────────────────────────────
_FINALES = re.compile(r"^(?:fin|end)(?:[ _]?(?:para|si|mientras|for|if|while|funci[oó]n|function|procedimiento|algoritmo|repetir|loop))?\s?[.;]?$|^(?:next \w{1,20}|fi|od)$", re.I)
_CABEZA = r"(?:\s?(?:hacer|haga|do|entonces|then|hace))?\s?:?\s?$"
_PARA = re.compile(r"^(?:para|desde|for)\s(?:cada\s)?(?:int\s)?([A-Za-z_]\w{0,30})\s?(?:desde|from|=|:=|←|<-|in|en|de|va de)\s?(.{1,80}?)(?:\s(?:hasta(?: que)?|to|a|downto)\s|\s?\.\.\s?)(.{1,80}?)"
                   r"(?:,?\s(?:(?:con\s)?(?:paso|step|incremento)(?:\sde)?|by)\s(.{1,20}?))?" + _CABEZA, re.I)
_CADA = re.compile(r"^(?:para|for)(?:\scada|\seach)?\s([A-Za-z_]\w{0,30}(?:,\s?[A-Za-z_]\w{0,30})?)\s(?:en|in|de|of)\s(.{1,120}?)" + _CABEZA, re.I)
_MIENTRAS = re.compile(r"^(?:mientras(?: que)?|while)\b\s?(.{1,160}?)" + _CABEZA, re.I)
_SI = re.compile(r"^(?:si|if)\b\s?(.{1,160}?)" + _CABEZA, re.I)
_SINO_SI = re.compile(r"^(?:sino,?\ssi|si\sno,?\ssi|else\sif|elif|elseif|de lo contrario,?\ssi)\b\s?(.{1,160}?)" + _CABEZA, re.I)
_SINO = re.compile(r"^(?:sino|si no|else|de lo contrario|en otro caso|otherwise)\s?:?$", re.I)
_REPETIR = re.compile(r"^(?:repetir|repeat|hacer|do)\s?:?$", re.I)
_HASTA_QUE = re.compile(r"^(?:hasta(?: que)?|until)\s(.{1,160}?)\s?[:.]?$", re.I)
_FUNCION = re.compile(r"^(?:funci[oó]n|function|procedimiento|procedure|algoritmo|def|subproceso)\s([A-Za-z_áéíóúñ]\w{0,40})\s?\(([^()]{0,120})\)\s?:?$", re.I)
_VUELVE = re.compile(r"^(?:retornar|retorna|retorne|devolver|devuelve|devuelva|regresar|return)\b\s?(.{0,160})$", re.I)
_CAMBIA = re.compile(r"^(?:intercambiar|intercambia|intercambie|permutar|swap|exchange)\s?\(?\s?(.{1,60}?)\s?(?:\s(?:y|con|and|with|por)\s|,|↔|<->)\s?(.{1,60}?)\s?\)?$", re.I)
_AGREGA = re.compile(r"^(?:agregar|agrega|a[nñ]adir|a[nñ]ade|insertar al final|append|add)\s(.{1,80}?)\s(?:al final de|a la lista|a|to|en)\s([A-Za-z_]\w{0,30})$", re.I)
_ESCRIBE = re.compile(r"^(?:imprimir|imprime|imprima|escribir|escribe|mostrar|muestra|print|console\.log|output|write)\b\s?(.{1,160})$", re.I)
_DECLARA = re.compile(r"^(?:int|float|double|string|bool|boolean|char|let|var|const|entero|real|cadena)(?:\[\])?\s(?=[A-Za-z_]\w{0,30}\s?(?:=|←|:=))", re.I)
_ASIGNA = re.compile(r"^([A-Za-z_][\w.]{0,40}(?:\[[^\[\]]{1,60}\]){0,2}(?:\s?,\s?[A-Za-z_]\w{0,40}(?:\[[^\[\]]{1,60}\]){0,2}){0,3})\s?(=|\+=|-=|\*=|//=|%=|←|:=|<-)\s?(.{1,200})$")
_SUMA_UNO = re.compile(r"^([A-Za-z_]\w{0,30}(?:\[[^\[\]]{1,60}\])?)\s?(\+\+|--)$")
_METODO = re.compile(r"^([A-Za-z_]\w{0,30})\.(push|append|add|enqueue|encolar|apilar|agregar|pop|dequeue|desencolar|desapilar)\((.{0,80})\)$", re.I)
_SUELTA = re.compile(r"^(push|apilar|pop|desapilar|encolar|enqueue|desencolar|dequeue)\s?\((.{0,80})\)$", re.I)
_PONE = {"push", "append", "add", "enqueue", "encolar", "apilar", "agregar"}
_FOR_C = re.compile(r"^for\s?\(\s?(?:int |let |var )?([A-Za-z_]\w{0,30})\s?=\s?([^;]{1,60});\s?([^;]{1,80});\s?([^;]{1,40})\)$", re.I)


class _NoSeEntiende(Exception):
    pass


def _balanceado(s: str) -> Optional[int]:
    """Dónde termina el paréntesis con que empieza `s`."""
    hondo = 0
    for i, c in enumerate(s):
        hondo += (c == "(") - (c == ")")
        if hondo == 0:
            return i
    return None


def _sin_comentario(s: str) -> str:
    return _fuera_de_textos(s, lambda t: re.split(r"//(?!\s?=?\s?[\w(])|(?<=[\s;{}])//|^//|#", t, maxsplit=1)[0]) if ("//" in s or "#" in s) else s


def _de_llaves(renglones: List[str]) -> List[Tuple[int, str]]:
    """Un programa con llaves → (profundidad, renglón). Un «if (…) algo;» en un renglón se parte en dos."""
    salida: List[Tuple[int, str]] = []
    hondo = 0
    for r in renglones:
        t = r.strip()
        while t.startswith("}"):
            hondo -= 1
            t = t[1:].strip()
        if hondo < 0:
            raise _NoSeEntiende
        abre = t.endswith("{")
        t = t[:-1].strip() if abre else t
        if "{" in t or "}" in t.rstrip("};") or t.count("}") > 1:
            raise _NoSeEntiende
        cierra = t.endswith("}")
        t = t.rstrip("}").strip()
        cabeza = re.match(r"^(?:else if|if|while|for)\s?(?=\()", t, re.I)
        if cabeza and not abre:
            fin = _balanceado(t[cabeza.end():])
            if fin is None:
                raise _NoSeEntiende
            resto = t[cabeza.end() + fin + 1:].strip()
            if not resto:
                raise _NoSeEntiende                    # el cuerpo sin llaves en otro renglón: no se adivina
            salida += [(hondo, t[:cabeza.end() + fin + 1]), (hondo + 1, resto.rstrip(";").strip())]
        elif t:
            salida.append((hondo, t.rstrip(";").strip()))
        hondo += abre - cierra
    if hondo:
        raise _NoSeEntiende
    return salida


def _con_sangria(renglones: List[str]) -> List[Tuple[int, str]]:
    return [(len(r) - len(r.lstrip(" ")), r.strip().rstrip(";").strip()) for r in renglones]


def _sin_parentesis(s: str) -> str:
    s = s.strip()
    return s[1:-1].strip() if s.startswith("(") and _balanceado(s) == len(s) - 1 else s


class _Traductor:
    def __init__(self, renglones: List[str]):
        todo = " ".join(renglones)
        # «y» y «o» son palabras salvo que el programa las use como variables.
        self.letras = not re.search(r"(?:^|[\s(,])[yo]\s?(?:=|\+=|-=|\[|←|,|\))", todo)
        self.salida: List[Tuple[int, str]] = []
        self.vueltas: set = set()                      # las variables de «para i desde…»: su valor al salir no está definido
        self.pendientes: List[Tuple[int, str]] = []    # lo que un «for (…; i++)» hace al final de cada vuelta
        self.repetir: List[int] = []

    def e(self, s: str, condicion: bool = False) -> str:
        if "/" in re.sub(r"//", "", _TEXTOS.sub("", s)):
            raise _NoSeEntiende                        # «(a + b) / 2»: ¿con decimales o entera? Depende del lenguaje
        return _expresion(s, condicion, self.letras)

    def poner(self, sangria: int, texto: str) -> None:
        self.salida.append((sangria, texto))

    def cerrar(self, sangria: int) -> None:
        while self.pendientes and self.pendientes[-1][0] >= sangria:
            s, paso = self.pendientes.pop()
            self.poner(s + 1, paso)

    def renglon(self, s: int, t: str) -> None:
        self.cerrar(s)
        if _FINALES.match(t):
            return
        if re.search(r"\.\.\.(?!\.)|…|_{3,}|\[[A-Z]\]", t) and not _PARA.match(t):
            raise _NoSeEntiende
        m = _FOR_C.match(t)
        if m:
            i, a, cond, paso = m.groups()
            if any(re.match(rf"{i} (?:\+|-)?=", x[1]) for x in self.pendientes):
                raise _NoSeEntiende                    # dos ciclos, uno dentro del otro, con la misma variable: depende del lenguaje
            paso = _SUMA_UNO.sub(lambda x: f"{x.group(1)} {x.group(2)[0]}= 1", paso.strip())
            if not re.fullmatch(rf"{i} (?:\+|-)= ?\w{{1,20}}|{i} ?= ?{i} ?[-+] ?\w{{1,20}}", paso):
                raise _NoSeEntiende
            self.poner(s, f"{i} = {self.e(a)}")
            self.poner(s, f"while {self.e(cond, True)}:")
            self.pendientes.append((s, paso))
            return
        m = _PARA.match(t)
        if m and not re.search(r"\brange\b|\brango\b", t):
            i, a, b, paso = m.groups()
            baja = "downto" in t.lower() or bool(paso and paso.strip().startswith(("-", "−")))
            if "downto" in t.lower() and not paso:
                paso = "-1"
            self.vueltas.add(i)
            self.poner(s, f"for {i} in range({self.e(a)}, ({self.e(b)}) {'-' if baja else '+'} 1{', ' + self.e(paso) if paso else ''}):")
            return
        m = _CADA.match(t)
        if m:
            self.vueltas.update(x.strip() for x in m.group(1).split(","))
            self.poner(s, f"for {m.group(1)} in {self.e(re.sub(r'^rango(?=[(])', 'range', m.group(2)))}:")
            return
        for patron, palabra in ((_SINO_SI, "elif"), (_MIENTRAS, "while"), (_SI, "if")):
            m = patron.match(t)
            if m and not (palabra == "if" and _SINO.match(t)):
                self.poner(s, f"{palabra} {self.e(_sin_parentesis(m.group(1)), True)}:")
                return
        if _SINO.match(t):
            self.poner(s, "else:")
        elif _REPETIR.match(t):
            self.repetir.append(s)
            self.poner(s, "while True:")
        elif self.repetir and self.repetir[-1] == s and _HASTA_QUE.match(t):
            inicio = max(i for i, (x, linea) in enumerate(self.salida) if x == self.repetir[-1] and linea == "while True:")
            if inicio + 1 >= len(self.salida):
                raise _NoSeEntiende
            self.repetir.pop()
            self.poner(self.salida[inicio + 1][0], f"if {self.e(_sin_parentesis(_HASTA_QUE.match(t).group(1)), True)}: break")
        elif _FUNCION.match(t):
            nombre, args = _FUNCION.match(t).groups()
            args = ", ".join(a.split()[-1] for a in args.split(",") if a.strip())
            self.poner(s, f"def {nombre}({args}):")
        elif _VUELVE.match(t):
            x = _VUELVE.match(t).group(1).strip()
            self.poner(s, f"return {self.e(x)}" if x else "return")
        else:
            self.instruccion(s, t)

    def instruccion(self, s: int, t: str) -> None:
        t = _DECLARA.sub("", t)
        m = _CAMBIA.match(t)
        if m:
            a, b = self.e(m.group(1)), self.e(m.group(2))
            return self.poner(s, f"{a}, {b} = {b}, {a}")
        m = _AGREGA.match(t)
        if m:
            return self.poner(s, f"{m.group(2)}.append({self.e(m.group(1))})")
        m = _METODO.match(t)
        if m:
            return self.poner(s, self._pila(m.group(1), m.group(2).lower(), m.group(3)))
        m = _SUELTA.match(t)
        if m:
            que = m.group(1).lower()
            return self.poner(s, self._pila("pila" if que in ("push", "apilar", "pop", "desapilar") else "cola", que, m.group(2)))
        m = _SUMA_UNO.match(t)
        if m:
            return self.poner(s, f"{self.e(m.group(1))} {m.group(2)[0]}= 1")
        m = _ASIGNA.match(t)
        if m:
            signo = "=" if m.group(2) in ("←", ":=", "<-") else m.group(2)
            return self.poner(s, f"{self.e(m.group(1))} {signo} {self.e(m.group(3))}")
        m = _ESCRIBE.match(t)
        if m:
            return self.poner(s, f"print({self.e(_sin_parentesis(m.group(1)))})")
        if re.fullmatch(r"break|continue|romper|salir(?: del (?:ciclo|bucle))?|terminar", t, re.I):
            if t.lower() == "continue" and self.pendientes:
                raise _NoSeEntiende
            return self.poner(s, "continue" if t.lower() == "continue" else "break")
        if re.fullmatch(r"[A-Za-z_]\w{0,40}\(.{0,120}\)", t):
            return self.poner(s, self.e(t))
        raise _NoSeEntiende

    def _pila(self, cual: str, que: str, dentro: str) -> str:
        if que in _PONE:
            if not dentro.strip():
                raise _NoSeEntiende
            return f"{cual}.append({self.e(dentro)})"
        if dentro.strip():
            raise _NoSeEntiende
        return f"{cual}.pop()" if que in ("pop", "desapilar") else f"{cual}.pop(0)"


def _limpios(codigo: List[str]) -> List[str]:
    renglones = [_sin_comentario(str(r).replace("\t", "    ")[:MAX_RENGLON]).rstrip() for r in codigo[:MAX_LINEAS + 1]]
    return [re.sub(r"(?<=\S)[ ]{2,}", " ", r) for r in renglones if r.strip()]


def _se_lee(texto: str) -> bool:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.parse(texto)
        return True
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return False


def _comillas(renglones: List[str]) -> List[str]:
    """«Encolar(A)»: una letra que nadie define es el dato, no una variable."""
    puestas = set(re.findall(r"\b([A-Za-z_]\w*)\s*(?:=(?!=)|,.*=(?!=))", "\n".join(renglones)))
    return [re.sub(r"\.append\(([A-Z])\)$", lambda m: m.group(0) if m.group(1) in puestas else f".append('{m.group(1)}')", r) for r in renglones]


def a_python(codigo: List[str]) -> Optional[Dict[str, object]]:
    """{lineas: el programa en Python, propio: si ya era Python, vueltas: variables de sus ciclos}, o None."""
    texto = "\n".join(str(x) for x in codigo)
    if not texto.strip() or len(codigo) > MAX_LINEAS or len(texto) > traza_codigo.MAX_TEXTO:
        return None
    if _se_lee(texto):
        # «Push(40)» y «nodo.siguiente = x» también se leen como Python: el primero se traduce, el segundo no se sigue.
        if not re.search(r"^[ ]*(?:push|pop|apilar|desapilar|encolar|desencolar|enqueue|dequeue)\s?\(|\.(?:push|enqueue|dequeue|encolar|desencolar|apilar|desapilar|isEmpty)\(", texto, re.M | re.I):
            return {"lineas": [str(x) for x in codigo], "propio": True, "vueltas": set()}
    renglones = _limpios(codigo)
    if not renglones:
        return None
    try:
        de_llaves = any(r.rstrip().endswith("{") or r.strip().startswith("}") for r in renglones)
        pares = _de_llaves(renglones) if de_llaves else _con_sangria(renglones)
        tr = _Traductor([p[1] for p in pares])
        for s, t in pares:
            tr.renglon(s, t)
        tr.cerrar(0)
        if tr.repetir:
            return None
    except (_NoSeEntiende, RecursionError):
        return None
    # La sangría de Python: la del código más el renglón que se agregó dentro de un ciclo.
    lineas = _comillas(_ordenar_sangria(tr.salida))
    return {"lineas": lineas, "propio": False, "vueltas": tr.vueltas} if lineas and _se_lee("\n".join(lineas)) else None


def _ordenar_sangria(pares: List[Tuple[int, str]]) -> List[str]:
    """Sangrías cualesquiera (3, 7 u 8 espacios; o «una más que el ciclo») → niveles de cuatro."""
    pila, salida, abre = [min((s for s, _ in pares[:1]), default=0)], [], False
    for s, t in pares:
        if abre and s > pila[-1]:
            pila.append(s)
        else:
            while len(pila) > 1 and s < pila[-1]:
                pila.pop()
        salida.append(" " * 4 * (len(pila) - 1) + t)
        abre = t.endswith(":")
    return salida


# ── Seguirlo ────────────────────────────────────────────────────────────────

def seguir(codigo: List[str], antes: Optional[List[str]] = None, despues: Optional[List[str]] = None) -> Optional[Dict[str, object]]:
    """Lo que da el código TAL COMO ESTÁ IMPRESO, con los valores de partida `antes` y, detrás, `despues` (la llamada a la
    función, o lo que se quiere ver): {salida, variables, vueltas: el estado tras cada vuelta del ciclo de fuera}. None si
    no se entiende o no se puede seguir."""
    py = a_python(codigo)
    if py is None:
        return None
    if py["propio"] and re.search(r"(?<!/)/(?!/)", _TEXTOS.sub("", "\n".join(codigo))) and not re.search(r":\s*$|\bprint\(|\brange\(|\blen\(", "\n".join(codigo), re.M):
        return None                                    # «medio = (inicio + fin) / 2» suelto puede ser de cualquier lenguaje
    antes, despues = [str(x) for x in antes or []], [str(x) for x in despues or []]
    cuerpo = list(py["lineas"])
    if not _es_solo_datos(antes):
        return None
    sangria = min((len(x) - len(x.lstrip(" ")) for x in cuerpo if x.strip()), default=0)
    cuerpo = [x[sangria:] for x in cuerpo]
    if any(re.match(r"return\b", x.strip()) for x in cuerpo) and not any(x.startswith("def ") for x in cuerpo):
        # Un fragmento con «retornar»: es el cuerpo de una función que la pregunta no escribió.
        todo = ["def fragmento_():"] + ["    " + x for x in antes + cuerpo] + ["devuelve = fragmento_()"]
        despues = []
    else:
        todo = antes + cuerpo + despues
    r = traza_codigo.seguir("\n".join(todo), por_vueltas=True, indices_negativos=bool(py["propio"]))
    if r is None:
        return None
    if not py["propio"]:
        r["variables"] = {k: v for k, v in r["variables"].items() if k not in py["vueltas"]}
    return r


def _es_solo_datos(antes: List[str]) -> bool:
    """Los valores de partida son asignaciones con un valor escrito: ni ciclos ni nada que cambie el programa."""
    if len(antes) > 12:
        return False
    try:
        arbol = ast.parse("\n".join(antes))
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return False
    return all(isinstance(n, ast.Assign) and all(isinstance(x, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.UnaryOp, ast.USub, ast.Load, ast.Name, ast.Call, ast.BinOp, ast.operator))
                                                 for x in ast.walk(n.value)) for n in arbol.body)


# ── ¿Le falta un trozo? ─────────────────────────────────────────────────────
_ABRE = re.compile(r"^(?:(?:para|desde|for|mientras|while|si|if|sino|else|elif|funci[oó]n|function|def|repetir)\b.{0,190}:|.{0,190}\{)$", re.I)
_SALE = re.compile(r"\b(?:break|return|retornar?|devolver|devuelve|romper|salir|terminar|exit|lanzar|raise|throw)\b", re.I)


def _se_cambia(nombre_o_celda: str, cuerpo: str) -> bool:
    n = re.escape(nombre_o_celda).replace(r"\ ", r"\s?")
    return bool(re.search(rf"(?<![\w.\]]){n}\s?(?:=(?!=)|\+=|-=|\*=|/=|//=|%=|←|:=|<-|\+\+|--)|(?:\+\+|--)\s?{n}(?!\w)"
                          rf"|(?<![\w.]){n}\s?,[^=\n]{{1,60}}=(?!=)|,\s?{n}\s?=(?!=)"
                          rf"|(?:intercambi|swap|permutar)[^\n]{{0,60}}(?<![\w.]){n}(?!\w)", cuerpo, re.I))


def cortado(codigo: List[str]) -> Optional[str]:
    """Qué le falta al código, dicho para el docente y para la IA; None si está entero (o si no se puede saber)."""
    if any(re.search(r"\.\.\.|…|_{3,}|\[[A-Z]\]|\?{2,}", str(x)) for x in codigo[:MAX_LINEAS]):
        return None                                    # el hueco es a propósito
    renglones = _limpios(codigo)
    if not renglones or len(renglones) > MAX_LINEAS:
        return None
    llaves = any(r.endswith("{") or r.strip().startswith("}") for r in renglones)
    pares = [(len(r) - len(r.lstrip(" ")), r.strip().rstrip(";").strip()) for r in renglones]
    for i, (s, t) in enumerate(pares):
        if not _ABRE.match(t):
            continue
        sigue = pares[i + 1] if i + 1 < len(pares) else None
        vacio = sigue is None or (sigue[1].startswith("}") if llaves else sigue[0] <= s)
        if vacio:
            if not llaves and sigue is not None and any(_FINALES.match(x) for _, x in pares):
                continue                               # sin sangría pero con «fin para»: el cuerpo está
            return f"«{t[:60]}» no tiene nada dentro"
        m = _MIENTRAS.match(t.rstrip("{").strip())
        if not m:
            continue
        j = i + 1
        while j < len(pares) and (pares[j][0] > s or (llaves and not pares[j][1].startswith("}"))):
            j += 1
        cuerpo, condicion = "\n".join(x for _, x in pares[i + 1:j]), m.group(1)
        if _SALE.search(cuerpo) or re.search(r"\w\s?\(", _TEXTOS.sub("", condicion).lstrip("(")) or re.search(r"\b[A-Za-z_]\w*(?:\.\w+)?\(", cuerpo):
            continue                                   # sale por dentro, o llama a algo que puede cambiarlo todo
        celdas = re.findall(r"[A-Za-z_][\w.]{0,40}\[[^\[\]]{1,40}\]", condicion)
        nombres = set(re.findall(r"(?<![\w.])[A-Za-z_]\w{0,40}(?!\w|\()", _TEXTOS.sub(" ", condicion))) - {
            "y", "o", "no", "and", "or", "not", "null", "nulo", "None", "True", "False", "true", "false", "verdadero", "falso", "mod", "div"}
        arreglos = {c.split("[")[0] for c in celdas}
        if nombres and not any(_se_cambia(x, cuerpo) for x in (nombres - arreglos) | set(celdas)) and not re.search(r"\b(?:agregar|quitar|eliminar|sacar|leer|pedir|avanzar|siguiente)\b", cuerpo, re.I):
            return f"en «{t[:60]}» nada cambia la condición: el ciclo no termina"
    return None
