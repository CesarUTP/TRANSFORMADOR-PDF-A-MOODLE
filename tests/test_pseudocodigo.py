"""
El código de una pregunta, tal como se imprime: pseudocodigo.py lo traduce sin arreglarle nada y dice si está cortado.

Al azar: programas que se escriben en Python, en pseudocódigo en español, en «for i from…» y al estilo de C; lo que da
seguir la versión impresa tiene que ser lo que da el Python de verdad, o no seguirse. No llama a la IA.

Uso: PYTHONUTF8=1 backend/venv/bin/python tests/test_pseudocodigo.py [semilla] [cuántos]
"""

import contextlib
import io
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

import pseudocodigo as P  # noqa: E402
import traza_codigo as T  # noqa: E402

FALLOS = []


def comprobar(condicion, nombre):
    if not condicion:
        FALLOS.append(nombre)
        print(f"FALLO: {nombre}")


def lineas(t):
    return t.strip("\n").split("\n")


BURBUJA = """
Para i desde 0 hasta n-1:
    Para j desde 0 hasta n-i-2:
        Si lista[j] > lista[j+1]:
            Intercambia lista[j] y lista[j+1]"""
# Sin la condición, el código impreso no ordena: da la lista al revés.
SIN_CONDICION = """
Para i desde 0 hasta n-1:
    Para j desde 0 hasta n-i-2:
        Intercambia lista[j] y lista[j+1]"""
INSERCION = """
Para i desde 1 hasta n-1:
    valor = lista[i]
    j = i - 1
    Mientras j >= 0 y lista[j] > valor:
        lista[j + 1] = lista[j]
        j = j - 1
    lista[j + 1] = valor"""
PARTICION = """
función particion(lista, inicio, fin):
    pivote = lista[fin]
    i = inicio - 1
    para j desde inicio hasta fin - 1:
        si lista[j] <= pivote:
            i = i + 1
            intercambia lista[i] y lista[j]
    intercambia lista[i + 1] y lista[fin]
    retornar i + 1"""
EN_C = """
int s = 0;
for (int i = 0; i < 5; i++) {
  if (i % 2 == 0) s += i;
}
console.log(s);"""
BINARIA = """
mientras inicio <= fin
    medio = (inicio + fin) div 2
    si arr[medio] = x entonces
        retornar medio
    sino si arr[medio] < x entonces
        inicio = medio + 1
    sino
        fin = medio - 1
    fin si
fin mientras
retornar -1"""
REPETIR = """
repetir
    x = x + 2
hasta que x > 9
escribir x"""


def probar_conocidos():
    datos = ["lista = [5, 3, 8, 1]", "n = 4"]
    casos = [
        (BURBUJA, datos, [], "lista", [1, 3, 5, 8]), (SIN_CONDICION, datos, [], "lista", [1, 8, 3, 5]), (INSERCION, datos, [], "lista", [1, 3, 5, 8]),
        (PARTICION, datos, ["donde = particion(lista, 0, 3)"], "donde", 0),
        ("Push(40)\nPop()\nPush(50)", ["pila = [1]"], [], "pila", [1, 50]),
        ("Encolar(A)\nEncolar(B)\nDesencolar()\nEncolar(C)", ["cola = []"], [], "cola", ["B", "C"]),
        ("while (!A.isEmpty()) {\n  B.push(A.pop())\n}", ["A = [1, 2, 3]", "B = []"], [], "B", [3, 2, 1]),
        (BINARIA, ["arr = [1, 3, 5, 7]", "x = 7", "inicio = 0", "fin = 3"], [], "devuelve", 3),
        ("for i from 0 to length(arr) - 1:\n  if arr[i] == target:\n    return i", ["arr = [4, 5]", "target = 5"], [], "devuelve", 1),
        ("total ← 0\npara cada x en lista hacer\n  si x es_par o x > 4 entonces\n    total ← total + x", datos, [], None, None),
        ("total ← 0\npara cada x en lista hacer\n  si x mod 2 = 0 o x > 4 entonces\n    total ← total + x", datos, [], "total", 13),
    ]
    for codigo, antes, despues, variable, esperado in casos:
        r = P.seguir(lineas(codigo), antes, despues)
        if variable is None:
            comprobar(r is None, f"no se entiende y se siguió: {codigo[:40]!r}")
        else:
            comprobar(r is not None and r["variables"].get(variable) == esperado, f"{codigo.strip()[:40]!r}: {r and r['variables']}")
    comprobar(P.seguir(lineas(EN_C))["salida"] == "6\n", "estilo C")
    comprobar(P.seguir(lineas(REPETIR), ["x = 1"])["salida"] == "11\n", "repetir hasta que")
    v = P.seguir(lineas(BURBUJA), datos)["vueltas"]
    comprobar(len(v) == 4 and v[0]["lista"] == "[3, 5, 1, 8]", "el estado tras la primera pasada")
    # Los datos de partida solo pueden ser datos: un ciclo o un «if» ahí cambiaría el programa.
    comprobar(P.seguir(lineas(BURBUJA), ["lista = [2, 1]", "n = 2", "if n > 1: lista = []"]) is None, "datos con programa dentro")


def probar_lo_que_no_se_afirma():
    for codigo, antes in [
        ("puntero = cabeza\nwhile (puntero != null) {\n  procesar(puntero)\n  puntero = puntero.siguiente\n}", []),
        ("SELECT Categoria\nFROM Ventas\nGROUP BY Categoria", []),
        ("medio = (inicio + fin) / 2", ["inicio = 0", "fin = 3"]),                    # ¿con decimales o entera?
        ("si inicio >= fin:\n    retornar\npivote = lista[fin]\n...", ["inicio = 0", "fin = 3", "lista = [1, 2, 3, 4]"]),
        ("para i desde 1 hasta n:\n    escribir lista[i]", ["lista = [4, 5]", "n = 2"]),   # se sale de la lista
        ("j = 0\nmientras lista[j] > 0:\n    j = j - 1", ["lista = [4, 5]"]),              # lista[-1] no es «el último» en pseudocódigo
        ("nuevo.siguiente = nodo.siguiente\nnodo.siguiente = nuevo", []),
        ("Ordenar la lista\nTomar el primero", ["lista = [2, 1]"]),
        ("if (x > 1)\n  y = 2;\nz = 3; }", ["x = 2"]),
    ]:
        comprobar(P.seguir(lineas(codigo), antes) is None, f"se afirmó algo de {codigo[:50]!r}")


def probar_cortados():
    si = ["si lista[j] <= pivote:", "para j desde inicio hasta fin - 1:\n    si lista[j] <= pivote:",
          "Mientras j >= 0 y lista[j] > valor:\n    lista[j + 1] = lista[j]", "mientras x < 10:\n  escribir x", "while (i < n) {\n}",
          "Para i desde 0 hasta n-1:\n    Para j desde 0 hasta n-i-2:\n        Si lista[j] > lista[j+1]:", "for i in range(3):\nprint(i)"]
    no = [BURBUJA, INSERCION, PARTICION, EN_C, BINARIA, REPETIR, SIN_CONDICION, "while (!A.isEmpty()) {\n  B.push(A.pop())\n}",
          "Mientras j >= 0 y lista[j] > valor:\n    lista[j + 1] = lista[j]\n    j = j - 1", "función q(l):\n    si a >= b:\n        retornar\n    p = l[b]\n    ...",
          "while inicio <= fin:\n    medio = (inicio + fin) // 2\n    if arr[medio] == x: return medio", "mientras True:\n    x = x + 1\n    si x > 3: romper",
          "mientras a != b:\n    a, b = b, a % b", "while (lista[i] > 0) {\n  lista[i] = lista[i] - 1\n}", "while n:\n    n -= 1", "mientras x < [A]:\n    escribir x",
          "mientras hay_datos():\n    escribir x", "puntero = cabeza\nwhile (puntero != null) {\n  puntero = puntero.siguiente\n}", "si x > 3 entonces\nescribir x\nfin si"]
    for c in si:
        comprobar(P.cortado(lineas(c)), f"no se vio cortado: {c[:50]!r}")
    for c in no:
        comprobar(not P.cortado(lineas(c)), f"está entero: {c.strip()[:50]!r} → {P.cortado(lineas(c))}")


# ── Al azar, contra el Python de verdad ─────────────────────────────────────

class Azar:
    """El mismo programa escrito de cuatro maneras."""

    def __init__(self, r):
        self.r, self.n = r, 0

    def valor(self):
        r = self.r
        return r.choice(["a", "b", "c", str(r.randint(-3, 9)), "L[i % n]", "L[0]", "a + 1", "b - a", "a * 2", "(a + b) MOD 5", "(a + b) DIV 2", "LARGO"])

    def condicion(self):
        r = self.r
        una = f"{self.valor()} {r.choice(['<', '>', 'LE', 'GE', 'EQ', 'NE'])} {self.valor()}"
        return una + (f" {r.choice(['AND', 'OR'])} {self.valor()} {r.choice(['<', '>'])} {self.valor()}" if r.random() < .3 else "")

    def bloque(self, hondo, en_ciclo=False):
        r, salida = self.r, []
        for _ in range(r.randint(1, 3)):
            que = r.random()
            if que < .45 or hondo > 2:
                salida.append(("asigna", r.choice(["a", "b", "c", "L[0]", "L[1]"]), self.valor()))
            elif que < .55:
                salida.append(("cambia", "L[0]", r.choice(["L[1]", "L[n - 1]"])))
            elif que < .75:
                salida.append(("si", self.condicion(), self.bloque(hondo + 1), self.bloque(hondo + 1) if r.random() < .5 else None))
            elif que < .9 and not en_ciclo:
                salida.append(("para", "i", str(r.randint(0, 2)), r.choice(["n - 1", "3", "a"]), self.bloque(hondo + 1, True)))
            else:
                salida.append(("ver", self.valor()))
        return salida

    def escribir(self, bloque, modo, s=0):
        e = "    " * s if modo != "c" else "  " * s
        cambio = {"python": {"MOD": "%", "DIV": "//", "LE": "<=", "GE": ">=", "EQ": "==", "NE": "!=", "AND": "and", "OR": "or", "LARGO": "len(L)"},
                  "es": {"MOD": "mod", "DIV": "div", "LE": "≤", "GE": ">=", "EQ": "=", "NE": "<>", "AND": "y", "OR": "o", "LARGO": "longitud(L)"},
                  "en": {"MOD": "mod", "DIV": "div", "LE": "<=", "GE": "≥", "EQ": "==", "NE": "≠", "AND": "and", "OR": "OR", "LARGO": "length(L)"},
                  "c": {"MOD": "%", "DIV": "div", "LE": "<=", "GE": ">=", "EQ": "==", "NE": "!=", "AND": "&&", "OR": "||", "LARGO": "L.length"}}[modo]

        def t(x):
            for a, b in cambio.items():
                x = x.replace(a, b)
            return x
        salida = []
        for n in bloque:
            if n[0] == "asigna":
                salida.append(f"{e}{n[1]} {'←' if modo == 'es' else '='} {t(n[2])}{';' if modo == 'c' else ''}")
            elif n[0] == "cambia":
                salida.append({"python": f"{e}{n[1]}, {n[2]} = {n[2]}, {n[1]}", "es": f"{e}Intercambiar {n[1]} con {n[2]}", "en": f"{e}swap({n[1]}, {n[2]})", "c": f"{e}swap({n[1]}, {n[2]});"}[modo])
            elif n[0] == "ver":
                salida.append({"python": f"{e}print({t(n[1])})", "es": f"{e}Escribir {t(n[1])}", "en": f"{e}print {t(n[1])}", "c": f"{e}console.log({t(n[1])});"}[modo])
            elif n[0] == "si":
                salida.append({"python": f"{e}if {t(n[1])}:", "es": f"{e}Si {t(n[1])} entonces", "en": f"{e}if {t(n[1])} then:", "c": f"{e}if ({t(n[1])}) {{"}[modo])
                salida += self.escribir(n[2], modo, s + 1)
                if n[3]:
                    salida.append({"python": f"{e}else:", "es": f"{e}Sino", "en": f"{e}else", "c": f"{e}}} else {{"}[modo])
                    salida += self.escribir(n[3], modo, s + 1)
                salida += [e + "}"] if modo == "c" else [e + "Fin si"] if modo == "es" else []
            else:
                salida.append({"python": f"{e}for i in range({n[2]}, ({t(n[3])}) + 1):", "es": f"{e}Para i desde {n[2]} hasta {t(n[3])} hacer", "en": f"{e}for i = {n[2]} to {t(n[3])} do",
                               "c": f"{e}for (int i = {n[2]}; i <= {t(n[3])}; i++) {{"}[modo])
                salida += self.escribir(n[4], modo, s + 1)
                salida += [e + "}"] if modo == "c" else [e + "Fin para"] if modo == "es" else []
        return salida


def de_verdad(texto):
    f, fuera = {}, io.StringIO()
    try:
        with contextlib.redirect_stdout(fuera):
            exec(compile(texto, "x", "exec"), {"__builtins__": {"range": range, "len": len, "print": print}}, f)  # noqa: S102 — programas de esta prueba
    except Exception:  # noqa: BLE001
        return None
    return fuera.getvalue(), {k: f[k] for k in ("a", "b", "c", "L")}


def probar_al_azar(semilla, cuantos):
    r, seguidos, distintos = random.Random(semilla), 0, 0
    antes = ["a = 2", "b = 5", "c = 0", "i = 0", "L = [4, 1, 7, 3]", "n = 4"]
    for k in range(cuantos):
        z = Azar(r)
        programa = z.bloque(0)
        real = de_verdad("\n".join(antes + z.escribir(programa, "python")))
        # Con «for (…; i <= a; i++)», el tope se mira en cada vuelta y `i` sigue viva después: no es el mismo programa.
        for modo in ("es", "en", "c"):
            escrito = z.escribir(programa, modo)
            if modo == "c" and ("<= a;" in "\n".join(escrito) or "[i" in "\n".join(escrito)):
                continue
            da = P.seguir(escrito, antes)
            if da is None:
                continue
            seguidos += 1
            if real is None or da["salida"] != real[0] or any(da["variables"].get(x) != real[1][x] for x in ("a", "b", "c", "L")):
                distintos += 1
                if distintos < 4:
                    print("\n".join(escrito), "\n→", da, "\nreal", real)
    comprobar(distintos == 0, f"{distintos} de {seguidos} programas dieron otra cosa que Python")
    comprobar(seguidos > cuantos, f"solo se siguieron {seguidos} de {cuantos * 3}")
    return seguidos


def main():
    semilla = int(sys.argv[1]) if len(sys.argv) > 1 else 336
    cuantos = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
    probar_conocidos()
    probar_lo_que_no_se_afirma()
    probar_cortados()
    seguidos = probar_al_azar(semilla, cuantos)
    comprobar(T.seguir("x = [1, 2]\nprint(x[-1])")["salida"] == "2\n", "en Python, lista[-1] es el último")
    print(f"{seguidos} programas al azar iguales al Python real · {len(FALLOS)} fallo(s)")
    sys.exit(1 if FALLOS else 0)


if __name__ == "__main__":
    main()
