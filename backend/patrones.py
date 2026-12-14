"""
patrones.py — Trozos de expresiones regulares que no se disparan con un texto preparado.

Una expresión como «\\((.+?)\\)» vuelve a recorrer todo el resto del texto en cada «\\(» que no se cierra: con unos
cientos de miles de caracteres así, la app entera se queda sin responder. La regla aquí: un recorrido se detiene donde
empieza la siguiente marca, de modo que cada carácter se mira una sola vez. tests/test_entradas_hostiles.py lo vigila.
"""

# «\(» y «\[» que abren una fórmula. Con una sola barra delante es «\\(»: un salto de línea de LaTeX seguido de un
# paréntesis, no una fórmula.
ABRE_PARENTESIS = r"(?<!(?<!\\)\\)\\\("
ABRE_CORCHETE = r"(?<!(?<!\\)\\)\\\["
_DENTRO_PARENTESIS = rf"(?:(?!{ABRE_PARENTESIS})[\s\S])"
_DENTRO_CORCHETE = rf"(?:(?!{ABRE_CORCHETE})[\s\S])"


def entre_parentesis(minimo: str = "*", grupo: bool = False) -> str:
    """«\\( … \\)». `minimo`: «*» admite una fórmula vacía y «+» no; `grupo`: captura el interior."""
    dentro = f"{_DENTRO_PARENTESIS}{minimo}?"
    return rf"{ABRE_PARENTESIS}{f'({dentro})' if grupo else dentro}\\\)"


def entre_corchetes(minimo: str = "*", grupo: bool = False) -> str:
    """«\\[ … \\]», igual que `entre_parentesis`."""
    dentro = f"{_DENTRO_CORCHETE}{minimo}?"
    return rf"{ABRE_CORCHETE}{f'({dentro})' if grupo else dentro}\\\]"
