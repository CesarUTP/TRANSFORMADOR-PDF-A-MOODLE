"""
traza_codigo.py — qué da de verdad un fragmento corto de Python que Cato puso en una pregunta (3.30).

Seguir un código paso a paso es donde la IA más se equivoca (medido: contestó 10 donde daba 17). Este módulo NO ejecuta
Python: recorre el árbol del fragmento con su propio intérprete, que solo conoce números, textos, listas, condicionales,
bucles, funciones propias y unas pocas funciones de la biblioteca, con topes de pasos y de tamaño. Lo que no conoce
(archivos, importaciones, clases, atributos…) no se sigue: devuelve None y la pregunta queda como la dejó la IA.
"""

import ast
import operator
import re
import warnings
from typing import Any, Dict, List, Optional

MAX_PASOS, MAX_TEXTO, MAX_LARGO, MAX_NUMERO, MAX_LLAMADAS = 5_000, 6_000, 2_000, 10 ** 30, 40
MAX_VUELTAS = 12


class NoSeSigue(Exception):
    pass


class _Corta(Exception):
    pass


class _Sigue(Exception):
    pass


class _Devuelve(Exception):
    def __init__(self, valor: Any):
        super().__init__()
        self.valor = valor


class _Vista:
    """Lo que dan enumerate, zip, reversed y las claves de un diccionario: el recorrido real de Python, que se usa en el
    momento. Guardado, impreso o comparado no se comporta como una lista: ahí no se sigue."""
    def __init__(self, real: Any):
        self.real = real


class _Local(dict):
    """Las variables de una función. `suyos`: los nombres que la función asigna, que Python nunca busca fuera."""
    suyos: frozenset = frozenset()


_CONSUMEN_VISTA = {"len", "min", "max", "sum", "sorted", "list", "tuple", "enumerate", "zip"}
_MODIFICAN = {"append", "pop", "insert", "remove", "sort", "reverse", "extend"}


def _mismo(a: Any, b: Any) -> bool:
    # Si dos números o textos iguales son «el mismo objeto» depende de cada Python.
    if isinstance(a, (int, float, str)) and isinstance(b, (int, float, str)) and not isinstance(a, bool) and not isinstance(b, bool):
        raise NoSeSigue("is")
    return a is b


_BINARIAS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
             ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_COMPARACIONES = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
                  ast.GtE: operator.ge, ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
                  ast.Is: _mismo, ast.IsNot: lambda a, b: not _mismo(a, b)}
_FUNCIONES = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "int": int, "float": float, "str": str, "bool": bool,
              "round": round, "sorted": sorted, "list": list, "tuple": tuple,
              "enumerate": lambda x: _Vista(enumerate(x)), "zip": lambda *x: _Vista(zip(*x)), "reversed": lambda x: _Vista(reversed(x))}
_METODOS = {list: {"append", "pop", "insert", "remove", "index", "count", "sort", "reverse", "extend"},
            str: {"upper", "lower", "strip", "count", "find", "startswith", "endswith", "isdigit", "isalpha", "replace", "split", "join"},
            dict: {"get", "keys", "values", "items"}}


def _medir(v: Any) -> Any:
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        if abs(v) > MAX_NUMERO:
            raise NoSeSigue("número enorme")
    elif isinstance(v, str):
        if len(v) > MAX_LARGO:
            raise NoSeSigue("demasiado largo")
    elif isinstance(v, (list, tuple, dict)):
        # Se cuenta TODO lo que hay dentro: «a = [a, a]» cuarenta veces mide dos y pesa un billón.
        pendientes, vistos = [v], 0
        while pendientes:
            x = pendientes.pop()
            vistos += 1
            if vistos > MAX_LARGO or len(pendientes) > MAX_LARGO:
                raise NoSeSigue("demasiado largo")
            if isinstance(x, (list, tuple, dict)):
                if len(x) > MAX_LARGO:
                    raise NoSeSigue("demasiado largo")
                pendientes.extend(x if not isinstance(x, dict) else [*x.keys(), *x.values()])
            elif isinstance(x, str) and len(x) > 200:
                vistos += len(x) // 20
    elif not isinstance(v, (range, _Funcion, _Vista)):
        raise NoSeSigue(type(v).__name__)
    return v


class _Funcion:
    def __init__(self, nodo: ast.FunctionDef, porfijo: List[Any]):
        self.nodo, self.porfijo = nodo, porfijo              # los valores por defecto se calculan UNA vez, al definirla
        self.suyos = frozenset(x.id for x in ast.walk(nodo) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store))


def _sin_vista(x: Any) -> Any:
    if isinstance(x, _Vista):
        raise NoSeSigue("vista")
    return x


class _Programa:
    def __init__(self, por_vueltas: bool = False, indices_negativos: bool = True) -> None:
        self.globales: Dict[str, Any] = {}
        self.salida: List[str] = []
        self.pasos = self.hondo = self.ciclos = 0
        # Para seguir el código impreso de una pregunta: el estado tras cada vuelta del ciclo de fuera, y «lista[-1]» no
        # vale en pseudocódigo (ahí es salirse de la lista, no el último).
        self.vueltas: Optional[List[Dict[str, str]]] = [] if por_vueltas else None
        self.indices_negativos = indices_negativos

    def anotar_vuelta(self, v: Dict[str, Any]) -> None:
        if self.vueltas is not None and self.ciclos == 1 and self.hondo <= 1 and len(self.vueltas) < MAX_VUELTAS:
            self.vueltas.append({k: str(x)[:200] for k, x in v.items() if not isinstance(x, (_Funcion, _Vista, range))})

    def paso(self) -> None:
        self.pasos += 1
        if self.pasos > MAX_PASOS:
            raise NoSeSigue("demasiados pasos")

    # ── instrucciones ──
    def cuerpo(self, nodos: List[ast.stmt], v: Dict[str, Any]) -> None:
        for n in nodos:
            self.instruccion(n, v)

    def instruccion(self, n: ast.stmt, v: Dict[str, Any]) -> None:
        self.paso()
        if isinstance(n, ast.Assign):
            valor = _sin_vista(self.valor(n.value, v))
            for destino in n.targets:
                self.asignar(destino, valor, v)
        elif isinstance(n, ast.AugAssign) and type(n.op) in _BINARIAS:
            antes, mas = self.valor(n.target, v), self.valor(n.value, v)
            if isinstance(antes, (list, dict)):              # «a += [1]» cambia la MISMA lista, también para quien la comparte
                if not isinstance(antes, list) or not isinstance(n.op, ast.Add) or not isinstance(n.target, ast.Name):
                    raise NoSeSigue("cambio en el sitio")
                antes.extend(self.recorrible(mas))
                self.asignar(n.target, antes, v)
            else:
                self.asignar(n.target, self.operar(n.op, antes, mas), v)
        elif isinstance(n, ast.If):
            self.cuerpo(n.body if _sin_vista(self.valor(n.test, v)) else n.orelse, v)
        elif isinstance(n, (ast.While, ast.For)):
            self.bucle(n, v)
        elif isinstance(n, ast.Expr):
            self.valor(n.value, v)
        elif isinstance(n, ast.FunctionDef) and not n.decorator_list and v is self.globales:
            a = n.args
            if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
                raise NoSeSigue("argumentos")
            v[n.name] = _Funcion(n, [_sin_vista(self.valor(d, v)) for d in a.defaults])
        elif isinstance(n, ast.Return) and v is not self.globales:
            raise _Devuelve(_sin_vista(self.valor(n.value, v)) if n.value else None)
        elif isinstance(n, ast.Break):
            raise _Corta
        elif isinstance(n, ast.Continue):
            raise _Sigue
        elif isinstance(n, ast.Match):
            self.casos(n, v)
        elif not isinstance(n, ast.Pass):
            raise NoSeSigue(type(n).__name__)

    def bucle(self, n: Any, v: Dict[str, Any]) -> None:
        # Se recorre la lista viva: quitarle elementos mientras tanto salta otros, como en Python.
        cosas = iter(self.recorrible(self.valor(n.iter, v))) if isinstance(n, ast.For) else None
        while True:
            self.paso()
            if cosas is None:
                if not self.valor(n.test, v):
                    break
            else:
                try:
                    self.asignar(n.target, next(cosas), v)
                except StopIteration:
                    break
            self.ciclos += 1
            try:
                self.cuerpo(n.body, v)
            except _Corta:
                self.anotar_vuelta(v)
                return
            except _Sigue:
                pass
            else:
                self.anotar_vuelta(v)
                continue
            finally:
                self.ciclos -= 1
            self.ciclos += 1
            self.anotar_vuelta(v)
            self.ciclos -= 1
        self.cuerpo(n.orelse, v)

    def recorrible(self, x: Any) -> Any:
        if isinstance(x, _Vista):
            return x.real
        if not isinstance(x, (list, tuple, str, range, dict)) or len(x) > MAX_PASOS:
            raise NoSeSigue("no se recorre")
        return x

    def casos(self, n: ast.Match, v: Dict[str, Any]) -> None:
        tema = self.valor(n.subject, v)

        def calza(p: ast.pattern) -> bool:
            if isinstance(p, ast.MatchValue):
                return self.valor(p.value, v) == tema
            if isinstance(p, ast.MatchSingleton):
                return p.value is tema
            if isinstance(p, ast.MatchOr):
                return any(calza(x) for x in p.patterns)
            if isinstance(p, ast.MatchAs) and p.pattern is None:
                if p.name:
                    v[p.name] = tema
                return True
            raise NoSeSigue("caso")
        for c in n.cases:
            if calza(c.pattern) and (c.guard is None or self.valor(c.guard, v)):
                return self.cuerpo(c.body, v)

    def asignar(self, destino: ast.expr, valor: Any, v: Dict[str, Any]) -> None:
        if isinstance(destino, ast.Name):
            v[destino.id] = _medir(valor)
        elif isinstance(destino, (ast.Tuple, ast.List)):
            partes = list(self.recorrible(valor))
            if len(partes) != len(destino.elts) or any(isinstance(d, ast.Starred) for d in destino.elts):
                raise NoSeSigue("desempaquetar")
            for d, x in zip(destino.elts, partes, strict=True):
                self.asignar(d, x, v)
        elif isinstance(destino, ast.Subscript):
            caja = self.valor(destino.value, v)
            if not isinstance(caja, (list, dict)) or isinstance(destino.slice, ast.Slice):
                raise NoSeSigue("asignar")
            i = self.valor(destino.slice, v)
            if not self.indices_negativos and isinstance(caja, list) and isinstance(i, int) and i < 0:
                raise NoSeSigue("fuera de la lista")
            caja[i] = _medir(valor)
            _medir(caja)
        else:
            raise NoSeSigue("asignar")

    # ── expresiones ──
    def operar(self, op: ast.operator, a: Any, b: Any) -> Any:
        if isinstance(op, ast.Pow) and (not isinstance(b, (int, float)) or abs(b) > 100 or (isinstance(a, (int, float)) and abs(a) > 1e6)):
            raise NoSeSigue("potencia")
        if isinstance(op, ast.Mod) and isinstance(a, str):
            raise NoSeSigue("formato")
        if isinstance(op, ast.Mult) and any(isinstance(x, (str, list, tuple)) for x in (a, b)):
            largo, veces = (a, b) if isinstance(a, (str, list, tuple)) else (b, a)
            if not isinstance(veces, int) or len(largo) * max(0, veces) > MAX_LARGO:
                raise NoSeSigue("demasiado largo")
        return _medir(_BINARIAS[type(op)](a, b))

    def valor(self, n: ast.expr, v: Dict[str, Any]) -> Any:
        self.paso()
        if isinstance(n, ast.Constant) and (n.value is None or isinstance(n.value, (bool, int, float, str))):
            return _medir(n.value)
        if isinstance(n, ast.Name):
            if n.id in v:
                return v[n.id]
            if isinstance(v, _Local) and n.id in v.suyos:
                raise NoSeSigue("sin valor todavía")
            if n.id in self.globales:
                return self.globales[n.id]
            raise NoSeSigue(n.id)
        if isinstance(n, ast.BinOp) and type(n.op) in _BINARIAS:
            return self.operar(n.op, _sin_vista(_medir(self.valor(n.left, v))), _sin_vista(_medir(self.valor(n.right, v))))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.Not, ast.USub, ast.UAdd)):
            x = self.valor(n.operand, v)
            return not x if isinstance(n.op, ast.Not) else -x if isinstance(n.op, ast.USub) else +x
        if isinstance(n, ast.BoolOp):
            x = None
            for parte in n.values:
                x = _sin_vista(self.valor(parte, v))
                if bool(x) != isinstance(n.op, ast.And):
                    return x
            return x
        if isinstance(n, ast.Compare):
            a = _sin_vista(_medir(self.valor(n.left, v)))
            for op, der in zip(n.ops, n.comparators, strict=True):
                b = _medir(self.valor(der, v))
                if isinstance(b, _Vista) and isinstance(op, (ast.In, ast.NotIn)):
                    b = b.real
                _sin_vista(b)
                if not _COMPARACIONES[type(op)](a, b):
                    return False
                a = b
            return True
        if isinstance(n, ast.IfExp):
            return self.valor(n.body if _sin_vista(self.valor(n.test, v)) else n.orelse, v)
        if isinstance(n, (ast.List, ast.Tuple)):
            x = [_sin_vista(self.valor(e, v)) for e in n.elts]
            return _medir(x if isinstance(n, ast.List) else tuple(x))
        if isinstance(n, ast.Dict) and all(n.keys):
            return _medir({self.valor(k, v): _sin_vista(self.valor(x, v)) for k, x in zip(n.keys, n.values, strict=True)})
        if isinstance(n, ast.Subscript):
            caja = _sin_vista(self.valor(n.value, v))
            if not isinstance(caja, (list, tuple, str, dict, range)):
                raise NoSeSigue("índice")
            if isinstance(n.slice, ast.Slice):
                corte = slice(*(self.valor(x, v) if x else None for x in (n.slice.lower, n.slice.upper, n.slice.step)))
                return _medir(caja[corte])
            i = self.valor(n.slice, v)
            if not self.indices_negativos and isinstance(i, int) and i < 0 and not isinstance(n.slice, ast.UnaryOp):
                raise NoSeSigue("fuera de la lista")
            return caja[i]
        if isinstance(n, ast.JoinedStr):
            texto = ""
            for p in n.values:
                if isinstance(p, ast.Constant):
                    texto += p.value
                elif isinstance(p, ast.FormattedValue) and p.conversion == -1:
                    formato = self.valor(p.format_spec, v) if p.format_spec else ""
                    if not re.fullmatch(r"(?:\.\d{1,2}f|\d{0,2}d?)", formato):
                        raise NoSeSigue("formato")
                    x = _sin_vista(_medir(self.valor(p.value, v)))
                    texto = _medir(texto + (format(x, formato) if formato else str(x)))
                else:
                    raise NoSeSigue("formato")
            return _medir(texto)
        if isinstance(n, ast.ListComp) and len(n.generators) == 1 and not n.generators[0].is_async:
            g, salida, suyas = n.generators[0], [], _Local(v)
            suyas.suyos = getattr(v, "suyos", frozenset())
            for x in self.recorrible(self.valor(g.iter, v)):
                self.paso()
                self.asignar(g.target, x, suyas)
                if all(self.valor(c, suyas) for c in g.ifs):
                    salida.append(_sin_vista(self.valor(n.elt, suyas)))
            return _medir(salida)
        if isinstance(n, ast.Call):
            return self.llamar(n, v)
        raise NoSeSigue(type(n).__name__)

    def llamar(self, n: ast.Call, v: Dict[str, Any]) -> Any:
        if any(isinstance(a, ast.Starred) for a in n.args):
            raise NoSeSigue("argumentos")
        args = [_medir(self.valor(a, v)) for a in n.args]
        claves = {k.arg: self.valor(k.value, v) for k in n.keywords if k.arg}
        if len(claves) != len(n.keywords):
            raise NoSeSigue("argumentos")
        if isinstance(n.func, ast.Attribute):
            caja, metodo = self.valor(n.func.value, v), n.func.attr
            if claves or metodo not in _METODOS.get(type(caja), ()):
                raise NoSeSigue(metodo)
            if metodo == "replace" and len(caja) * max(1, len(str(args[-1]))) > MAX_LARGO * 4:
                raise NoSeSigue("demasiado largo")
            if metodo not in ("join", "extend"):
                for a in args:
                    _sin_vista(a)
            x = getattr(caja, metodo)(*(a.real if isinstance(a, _Vista) else a for a in args))
            _medir(caja)
            return _medir(_Vista(x) if type(x).__name__.startswith("dict_") else x)
        if not isinstance(n.func, ast.Name):
            raise NoSeSigue("llamada")
        nombre = n.func.id
        if nombre not in _CONSUMEN_VISTA:
            for a in args:
                _sin_vista(a)
        if isinstance(v, _Local) and nombre in v.suyos and nombre not in v:
            raise NoSeSigue(nombre)
        propia = v.get(nombre, self.globales.get(nombre))
        if isinstance(propia, _Funcion):
            return self.funcion(propia, args, claves)
        if propia is not None:
            raise NoSeSigue(nombre)
        if nombre == "print" and set(claves) <= {"sep", "end"}:
            sep, fin = claves.get("sep", " "), claves.get("end", "\n")
            self.salida.append((" " if sep is None else str(sep)).join(str(a) for a in args) + ("\n" if fin is None else str(fin)))
            if sum(map(len, self.salida)) > MAX_LARGO:
                raise NoSeSigue("demasiada salida")
            return None
        if nombre == "range" and not claves and all(type(a) is int for a in args):
            return range(*args)
        if nombre in _FUNCIONES and not (set(claves) - ({"reverse"} if nombre == "sorted" else set())):
            if any(isinstance(a, range) and len(a) > MAX_PASOS for a in args):
                raise NoSeSigue("demasiado largo")
            return _medir(_FUNCIONES[nombre](*(a.real if isinstance(a, _Vista) else a for a in args), **claves))
        raise NoSeSigue(nombre)

    def funcion(self, propia: _Funcion, args: List[Any], claves: Dict[str, Any]) -> Any:
        f = propia.nodo
        nombres = [a.arg for a in f.args.args]
        suyas = _Local(zip(nombres[len(nombres) - len(propia.porfijo):], propia.porfijo, strict=True))
        suyas.suyos = propia.suyos
        suyas.update(zip(nombres, args))
        suyas.update(claves)
        if len(args) > len(nombres) or set(suyas) != set(nombres):
            raise NoSeSigue("argumentos")
        self.hondo += 1
        if self.hondo > MAX_LLAMADAS:
            raise NoSeSigue("demasiada profundidad")
        try:
            self.cuerpo(f.body, suyas)
            return None
        except _Devuelve as d:
            return d.valor
        finally:
            self.hondo -= 1


def seguir(codigo: str, por_vueltas: bool = False, indices_negativos: bool = True) -> Optional[Dict[str, Any]]:
    """{salida: lo que imprime, variables: {nombre: valor final}}, o None si no se puede seguir. Con `por_vueltas`, además
    `vueltas`: las variables tras cada vuelta del ciclo de fuera."""
    if not codigo.strip() or len(codigo) > MAX_TEXTO:
        return None
    p = _Programa(por_vueltas, indices_negativos)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            arbol = ast.parse(codigo)
        p.cuerpo(arbol.body, p.globales)
    except (NoSeSigue, _Corta, _Sigue, _Devuelve, SyntaxError, ValueError, TypeError, ArithmeticError, LookupError, MemoryError,
            RecursionError, AttributeError, RuntimeError):
        return None
    return {"salida": "".join(p.salida), "variables": {k: x for k, x in p.globales.items() if not isinstance(x, (_Funcion, range))},
            **({"vueltas": p.vueltas} if p.vueltas is not None else {})}


_PIDE_SALIDA = re.compile(r"imprim|salida|se muestra|muestra (?:en|el|al)|consola|pantalla|output|\bprint", re.I)
_PIDE_OTRA_COSA = re.compile(r"cu[aá]nt[ao]s\b|\btipo\b|longitud|tama[nñ]o|posici[oó]n|[ií]ndice|inicial|\bantes\b|al (?:inicio|comienzo|principio)|por qu[eé]|\bsi (?:se )?(?:cambi|reemplaz|modific|quit|agreg|el usuario)|"
                             r"\bnunca\b|\bprimer[ao]?\b|segund[ao]|iteraci[oó]n|error|corregir|complet", re.I)


def lo_que_da(codigo: List[str], pregunta: str, siguiendo: Any = None) -> Optional[str]:
    """La respuesta de una pregunta directa sobre el código («¿qué imprime?», «¿cuál es el valor final de `x`?»), o None
    si pregunta otra cosa o no se puede seguir. `siguiendo`: quién lo sigue (pseudocodigo.seguir, si no es Python)."""
    if _PIDE_OTRA_COSA.search(pregunta):
        return None
    r = seguir("\n".join(codigo)) if siguiendo is None else siguiendo(codigo)
    if r is None:
        return None
    if r["salida"].strip():
        return r["salida"].strip() if _PIDE_SALIDA.search(pregunta) else None
    if not re.search(r"\bvalor\b|\bvale\b|contiene|contenido|queda", pregunta, re.I):
        return None
    nombradas = [k for k in r["variables"] if re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", pregunta)]
    if len(nombradas) != 1:
        return None
    valor = r["variables"][nombradas[0]]
    parte = re.search(rf"(?<![\w]){re.escape(nombradas[0])}`?((?:\[-?\w{{1,20}}\]){{1,3}})", pregunta)      # «el valor de `L[1]`» no es el de `L`
    for i in re.findall(r"\[(-?\w+)\]", parte.group(1)) if parte else []:
        try:
            valor = valor[int(i)]
        except (TypeError, ValueError, LookupError):
            return None
    return str(valor)


def _piezas(texto: str) -> List[str]:
    t = re.sub(r"[`'\"\[\]()«»]", " ", str(texto or "")).replace("\u2212", "-")
    piezas = [p.lower() for p in re.split(r"[\s,;]+", t) if p]
    traduce = {"verdadero": "true", "falso": "false", "ninguno": "none", "nulo": "none"}
    salida = []
    for p in piezas:
        p = traduce.get(p, p)
        try:
            salida.append(repr(float(p)))
        except ValueError:
            salida.append(p)
    return salida


def es_lo_mismo(da: str, escrito: str) -> bool:
    """«0\\n1\\n2» y «0, 1, 2» son la misma salida; «B» y «'B'», el mismo valor."""
    a, b = _piezas(da), _piezas(escrito)
    return bool(a) and a == b
