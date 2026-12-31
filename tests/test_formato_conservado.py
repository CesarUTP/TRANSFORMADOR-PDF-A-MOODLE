"""
El formato que se pide no se rompe: órdenes de LaTeX partidas por el JSON, reacciones, símbolos sueltos y código cortado (3.36).
No llama a la IA.

Uso: PYTHONUTF8=1 backend/venv/bin/python tests/test_formato_conservado.py
"""

import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

import asistente_ia as cato  # noqa: E402
import schema_adapter  # noqa: E402

FALLOS = []


def comprobar(condicion, nombre):
    if not condicion:
        FALLOS.append(nombre)
        print(f"FALLO: {nombre}")


def como_llega(texto, campo="enunciado"):
    """Un enunciado desde que se recibe el JSON hasta el editor."""
    q = cato._latex_entero({"tipo": "essay", campo: texto, "opciones": []})
    cato.envolver_formulas([q])
    return q[campo]


def probar_latex():
    for entra, sale in [
        ("Es 2H_2 + O_2 \rightarrow 2H_2O. Se dispone", "Es \\(\\mathrm{2H_{2} + O_{2} \\rightarrow 2H_{2}O}\\). Se dispone"),
        ("Es 2H_2 + O_2\nightarrow 2H_2O.", "Es \\(\\mathrm{2H_{2} + O_{2} \\rightarrow 2H_{2}O}\\)."),
        ("A + 2B\rightarrow C, se mezclan", "A + 2B → C, se mezclan"),
        ("Con 2NH_3 y H_2SO_4", "Con 2NH₃ y H₂SO₄"),
        ("El ángulo \theta y 2 \times 3", "El ángulo θ y 2 × 3"),
        ("Si x \neq 3", "Si x ≠ 3"),
        ("4.2 \\times 10^{-4}", "\\(4.2 \\times 10^{-4}\\)"),
        ("Vale \\frac{a}{b}", "Vale \\(\\frac{a}{b}\\)"),
        ("\\(a \\rightarrow b\\)", "\\(a \\rightarrow b\\)"),
        ("Usa `a \\to b`", "Usa `a \\to b`"),
        ("S_1 + S_2 = 3", "\\(S_{1} + S_{2} = 3\\)"),
        ("mi_var y otra_1", "mi_var y otra_1"),
        ("uno\ndos\ttres\nho", "uno\ndos\ttres\nho"),
        ("Un renglón\neq", "Un renglón ≠"),
    ]:
        comprobar(como_llega(entra) == sale, f"{entra!r} → {como_llega(entra)!r}")
    # Las palabras de verdad que empiezan igual que el resto de una orden no se tocan.
    r = random.Random(36)
    palabras = "imesa eta otro an auto negro hola angulo rima mira ese equis abla o m ext".split()
    for _ in range(4000):
        t = "".join(r.choice(palabras) + r.choice([" ", "\n", "\t", ". "]) for _ in range(6))
        if any(x in t for x in ("\nabla ", "\nabla.", "\nabla\n", "\nabla\t")) or t.endswith("abla"):
            continue
        comprobar(schema_adapter._latex(t) == t, f"cambió un texto normal: {t!r}")


def probar_una_sola_pregunta():
    una = lambda enunciado, pregunta: cato.armar_partes({"tipo": "multichoice", "enunciado": enunciado, "pregunta": pregunta})["enunciado"]     # noqa: E731
    comprobar(una("Tienes la red 192.168.1.0/24. ¿Cuál es la máscara de subred necesaria?", "¿Cuál es la máscara de subred correcta?")
              == "Tienes la red 192.168.1.0/24.\n¿Cuál es la máscara de subred correcta?", "la misma pregunta dos veces: queda una")
    comprobar(una("Hay dos listas. ¿Cuál es más larga?", "¿Qué método conviene para ordenarlas?").count("¿") == 2, "dos distintas no se tocan")


def probar_codigo_cortado():
    def q(codigo, pregunta="¿Qué hace este código?"):
        return {"tipo": "multichoice", "enunciado": pregunta, "_recursos": {"codigo": codigo.split("\n")}}
    comprobar(cato.codigo_cortado(q("si lista[j] <= pivote:")), "código sin cuerpo")
    comprobar(not cato.codigo_cortado(q("si lista[j] <= pivote:", "¿Qué instrucción falta dentro del «si»?")), "el hueco es la pregunta")
    comprobar(cato.codigo_cortado(q("mientras x < 9:\n    escribir x")), "un ciclo que no termina")
    comprobar(not cato.codigo_cortado(q("mientras x < 9:\n    escribir x", "¿Por qué este ciclo es infinito?")), "y se pregunta por eso")
    comprobar(cato.codigo_cortado(q("mientras j >= 0 y lista[j] > valor:\n    lista[j + 1] = lista[j]", "¿Cuál es la lista tras completar esta inserción?")), "«tras completar» no pide completar el código")
    comprobar(not cato.codigo_cortado(q("mientras x < 9:\n    escribir x", "Completa el código para que termine.")), "«completa el código», sí")
    comprobar(not cato.codigo_cortado({"tipo": "multichoice", "enunciado": "¿?"}), "sin código")


def main():
    probar_latex()
    probar_codigo_cortado()
    probar_una_sola_pregunta()
    print(f"{len(FALLOS)} fallo(s)")
    sys.exit(1 if FALLOS else 0)


if __name__ == "__main__":
    main()
