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


# ── Casillas y marcas de las fuentes de símbolos ───────────────────────────
# Word (y el PDF que sale de él) escribe las casillas y los chulos con una letra de Wingdings: «þ» se ve ☑. Por fuera de
# esa fuente el código no dice nada.
_WINGDINGS = {0xFC: "✓", 0xFB: "✗", 0xFE: "☑", 0xFD: "☒", 0xA8: "☐", 0x6F: "☐", 0x71: "☐", 0x72: "☐", 0x78: "☒", 0xA1: "○",
              0xA4: "◉", 0x6D: "○", 0x6C: "●"}
_WINGDINGS_2 = {0x50: "✓", 0x4F: "✗", 0x52: "☑", 0x51: "☒", 0x53: "☒", 0x54: "☒", 0xA3: "☐", 0x2A: "☐", 0x30: "☐"}
_WEBDINGS = {0x61: "✓", 0x72: "✗", 0x63: "☐"}


def simbolo_de_fuente(fuente: str, codigo: int):
    """El símbolo que se ve con ese código en Wingdings, Wingdings 2 o Webdings («» si no es una casilla ni un chulo);
    None si no es una de esas fuentes."""
    f = (fuente or "").lower().replace(" ", "").replace("-", "")
    if "wingdings3" in f:
        return ""
    tabla = _WINGDINGS_2 if "wingdings2" in f else _WINGDINGS if "wingdings" in f else _WEBDINGS if "webdings" in f else None
    return None if tabla is None else tabla.get(codigo & 0xFF, "")
