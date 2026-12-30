"""
markdown_pegado.py — Un examen copiado del chat de una IA con sus signos de Markdown a la vista (3.34).

Quien copia la respuesta de ChatGPT, Gemini o Copilot y la pega en Word o en un TXT suele llevarse «## I. Selección
múltiple», «**b) Júpiter**», «---» y las tablas como renglones «| 1 | b |» con su raya «|---|---|». Con esos signos ningún
lector reconocía los títulos de las partes, la clave ni las tablas. Aquí se cambian por lo que se vería: el título sin
almohadillas, la negrita como marca (⟦negrita⟧…⟦/negrita⟧, igual que la de Word) y la tabla como tabla.

    limpiar(texto)  → None si el texto no lleva Markdown (el caso de siempre: no se toca nada), o
                      Limpio(plano, rico, tablas)

`plano` es lo que se lee; `rico`, lo mismo con las marcas y las tablas entre [Tabla] y [/Tabla]. El código (entre ``` o
`así`) no se toca, y un «2**3» o un «# comentario» sueltos no son Markdown.
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional

_MARCA = re.compile(r"⟦/?[a-záéíóú]+⟧")
_TITULO = re.compile(r"^\s{0,3}(#{1,6})[ \t]+(?=\S)")
_RAYA_TABLA = re.compile(r"^\s{0,3}\|?[ ]{0,4}:?-{2,}:?[ ]{0,4}(?:\|[ ]{0,4}:?-{2,}:?[ ]{0,4}){0,30}\|?\s{0,4}$")
_SEPARADOR = re.compile(r"^\s{0,3}(?:-{3,}|\*{3,}|_{3}|(?:-[ ]){2,8}-|(?:\*[ ]){2,8}\*)\s{0,4}$")
_CERCA = re.compile(r"^\s{0,8}(?:```|~~~)\s{0,3}([\w+#.-]{0,20})\s{0,4}$")
_VINETA = re.compile(r"^(\s{0,12})[-*+•][ \t]+(?=\S)")
_CITA = re.compile(r"^\s{0,3}>[ \t]?")
# «**así**»: el signo de abrir va tras un espacio o puntuación y pegado a lo que marca; «2**3» y «**datos» no lo son.
_NEGRITA = re.compile(r"(?<![\w*\\])\*\*(?=[^\s*])([^*\n]{1,600}?)(?<=[^\s*\\])\*\*(?![\w*])")
_NEGRITA_RAYAS = re.compile(r"(?<![\w_])__(?=[^\s_])([^_\n]{1,300}?[ ][^_\n]{1,300}?)(?<=[^\s_])__(?![\w_])")
_CURSIVA = re.compile(r"(?<![\w*\\])\*(?=[^\s*])([^*\n]{1,600}?)(?<=[^\s*\\])\*(?![\w*])")
_RESALTADO = re.compile(r"(?<![=\w])==(?=[^\s=])([^=\n]{1,300}?)(?<=[^\s=])==(?![=\w])")
_ESCAPE = re.compile(r"\\([_*#.\-!>|~+])")
_BR = re.compile(r"(?<=\S)[ ]?<br[ ]?/?>[ ]?(?=\S)", re.IGNORECASE)
_PLEGABLE = re.compile(r"^\s{0,8}</?(?:details|summary|center|div)(?:\s[^<>\n]{0,80})?>\s{0,4}$", re.IGNORECASE)
_RESUMEN = re.compile(r"</?(?:details|summary)>", re.IGNORECASE)
# «* b) Júpiter» entre opciones sin asterisco: es la marca de la correcta, no una viñeta.
_OPCION_ASTERISCO = re.compile(r"^\s{0,12}(\*[ \t]+)?\(?([A-Ha-h])\s?[.)]\s")
# Un renglón de código escrito sin ```: sus «==» y sus «*» son operadores.
_CODIGO_SUELTO = re.compile(r"^\s{0,40}(?:if|elif|else|while|for|return|print|def|class|import|from|int|float|double|char|var|let|const|public|static)\b.{0,300}(?:[=(;{:]|\*)"
                            r"|^\s{0,40}[A-Za-z_][\w.\[\]]{0,60}\s?(?:[-+*/%]?=)(?!=)|\w\s?==\s?\w|;\s{0,4}$|&&|\|\|")
_EN_LINEA = re.compile(r"(`[^`\n]{1,300}`)")


@dataclass
class Limpio:
    plano: str
    rico: str
    tablas: List[List[List[str]]] = field(default_factory=list)


def _sin_marcas(t: str) -> str:
    return _MARCA.sub("", t)


def _es_fila(t: str) -> bool:
    return t.count("|") >= 1 and bool(t.strip().strip("|").strip())


def _celdas(t: str) -> List[str]:
    t = t.strip()
    t = t[1:] if t.startswith("|") else t
    t = t[:-1] if t.endswith("|") and not t.endswith("\\|") else t
    return [c.replace("\ue103", "|").strip() for c in t.replace("\\|", "\ue103").split("|")]


def _cercas(lineas: List[str]) -> List[bool]:
    """Por renglón, si está dentro de un bloque de código. Una cerca que envuelve el examen entero (```markdown … ```, o
    con títulos «##» dentro) no es código: es la forma en que la IA lo entregó."""
    dentro = [False] * len(lineas)
    i = 0
    while i < len(lineas):
        m = _CERCA.match(lineas[i])
        if not m:
            i += 1
            continue
        fin = next((j for j in range(i + 1, len(lineas)) if (c := _CERCA.match(lineas[j])) and not c.group(1)), None)
        interior = lineas[i + 1:fin if fin is not None else len(lineas)]
        titulos = sum(1 for x in interior if (t := _TITULO.match(x)) and len(t.group(1)) >= 2)
        envuelve = m.group(1).lower() in ("markdown", "md", "text", "txt", "plaintext") or not m.group(1) and titulos >= 2
        if fin is None or envuelve:
            lineas[i] = ""
            if fin is not None:
                lineas[fin] = ""
            i += 1
            continue
        for j in range(i, fin + 1):
            dentro[j] = True
        i = fin + 1
    return dentro


def _senales(lineas: List[str], codigo: List[bool]) -> bool:
    """¿Lleva Markdown de verdad? Un título «##», una tabla con su raya o dos trozos en **negrita**."""
    negritas = 0
    for i, t in enumerate(lineas):
        if codigo[i]:
            continue
        m = _TITULO.match(t)
        if m and len(m.group(1)) >= 2:
            return True
        if "|" in t and i and _RAYA_TABLA.match(t) and _es_fila(lineas[i - 1]) and "|" in lineas[i - 1]:
            return True
        if "**" in t:
            negritas += len(_NEGRITA.findall(t))
            if negritas >= 2:
                return True
    return False


def _es_marca(lineas: List[str], i: int) -> bool:
    """¿El «*» del renglón `i` marca su opción? Sí, si alguna opción de la misma pregunta no lo lleva."""
    m = _OPCION_ASTERISCO.match(lineas[i])
    if not m or not m.group(1):
        return False
    for paso in (-1, 1):
        letra, j, vacios = ord(m.group(2).lower()), i + paso, 0
        while 0 <= j < len(lineas) and vacios < 3:
            if not lineas[j].strip():
                j, vacios = j + paso, vacios + 1
                continue
            o = _OPCION_ASTERISCO.match(lineas[j])
            if not o or ord(o.group(2).lower()) != letra + paso:
                break
            if not o.group(1):
                return True
            letra, j, vacios = letra + paso, j + paso, 0
    return False


def _en_linea(t: str) -> str:
    """Un renglón con sus **negritas**, *cursivas* y ==resaltados== como marcas; el `código` no se toca."""
    ya_marcado = "⟦" in t
    piezas = _EN_LINEA.split(t) if "`" in t else [t]
    codigo = ("==" in t or "*" in t) and bool(_CODIGO_SUELTO.search(_sin_marcas(t)))
    for k in range(0, len(piezas), 2):
        x = piezas[k]
        if "**" in x:
            x = _NEGRITA.sub(r"\1" if ya_marcado else r"⟦negrita⟧\1⟦/negrita⟧", x)
        if "__" in x:
            x = _NEGRITA_RAYAS.sub(r"\1", x)
        if "==" in x and not codigo:
            x = _RESALTADO.sub(r"\1" if ya_marcado else r"⟦resaltado⟧\1⟦/resaltado⟧", x)
        if "*" in x and not codigo:
            x = _CURSIVA.sub(r"\1" if ya_marcado or "⟦" in x else r"⟦cursiva⟧\1⟦/cursiva⟧", x)
        if "\\" in x and "\\(" not in x and "\\[" not in x and "$" not in x:
            x = _ESCAPE.sub(r"\1", x)
        piezas[k] = x
    return "".join(piezas)


def _tabla(filas: List[List[str]], rica: bool) -> str:
    if not rica:
        return "\n".join(" | ".join(_sin_marcas(c) for c in f) for f in filas)
    return "[Tabla]\n" + "\n".join("| " + " | ".join(" ".join(c.split()) for c in f) + " |" for f in filas) + "\n[/Tabla]"


_BR_CRUDO = re.compile(r"[ ]?<br[ ]?/?>[ ]?", re.IGNORECASE)
_NEGRITA_HTML = re.compile(r"<(b|strong)>([^<>\n]{1,600})</\1>", re.IGNORECASE)
_ETIQUETA_SUELTA = re.compile(r"</?(?:p|span|ol|ul|li|div|h[1-6]|b|strong|i|em)(?:\s[^<>\n]{0,80})?>", re.IGNORECASE)


def _sin_html(texto: str) -> str:
    """Un examen pegado con las etiquetas a la vista («¿…?<br>a) Marte<br>b) Júpiter»): los saltos, como saltos. Solo si las
    lleva como formato (renglones con varios <br> pegados al texto); en un examen de HTML, un «<br>» es una opción."""
    if "<br" not in texto.lower():
        return texto
    lineas = texto.split("\n")
    con_varios = [i for i, t in enumerate(lineas) if "|" not in t and len(_BR_CRUDO.split(t)) >= 4 and all(x.strip() for x in _BR_CRUDO.split(t)[:-1])]
    if len(con_varios) < 2:
        return texto
    salida = []
    for t in lineas:
        if "|" not in t:
            t = _BR_CRUDO.sub("\n", _NEGRITA_HTML.sub(r"**\2**", t))
            t = _ETIQUETA_SUELTA.sub("", t)
        salida.append(t)
    return "\n".join(salida)


def limpiar(texto: str) -> Optional[Limpio]:
    """Ver el docstring del módulo."""
    con_html = texto
    texto = _sin_html(texto) if texto else texto
    if texto != con_html:
        rico = "\n".join(_en_linea(t) for t in texto.split("\n"))
        return _limpiar(texto) or Limpio(_sin_marcas(rico), rico)
    return _limpiar(texto)


def _limpiar(texto: str) -> Optional[Limpio]:
    if not texto or not any(s in texto for s in ("**", "##", "|--", "| -", "|:-", "| :-")):
        return None
    lineas = texto.split("\n")
    codigo = _cercas(lineas)
    if not _senales(lineas, codigo):
        return None
    plano: List[str] = []
    rico: List[str] = []
    tablas: List[List[List[str]]] = []
    i = 0
    en_tabla = False                       # dentro de una tabla de Word ya marcada: no se toca
    while i < len(lineas):
        t = lineas[i]
        if t.startswith("[Tabla]"):
            en_tabla = True
        if codigo[i] or en_tabla:
            if not en_tabla:
                plano.append(t)
            elif t not in ("[Tabla]", "[/Tabla]"):
                plano.append(" | ".join(_celdas(_sin_marcas(t))))
            en_tabla = en_tabla and not t.startswith("[/Tabla]")
            rico.append(t)
            i += 1
            continue
        t = _CITA.sub("", t)
        # Una tabla: la fila de nombres, su raya y las filas que siguen (con renglones en blanco de por medio si se pegó en Word).
        j = i + 1
        while j < len(lineas) and not lineas[j].strip():
            j += 1
        if _es_fila(t) and "|" in t and j < len(lineas) and "|" in lineas[j] and _RAYA_TABLA.match(_CITA.sub("", lineas[j])):
            filas = [_celdas(t)]
            k = j + 1
            while k < len(lineas):
                salto = k
                while salto < len(lineas) and not lineas[salto].strip():
                    salto += 1
                if salto >= len(lineas) or not _CITA.sub("", lineas[salto]).lstrip().startswith("|") \
                        and not (salto == k and "|" in lineas[k]):
                    break
                f = _CITA.sub("", lineas[salto])
                if not _RAYA_TABLA.match(f):
                    filas.append(_celdas(f))
                k = salto + 1
            ancho = max(len(f) for f in filas)
            filas = [[_en_linea(_BR.sub("  ", c)) for c in f] + [""] * (ancho - len(f)) for f in filas]
            tablas.append([[_sin_marcas(c) for c in f] for f in filas])
            plano.append(_tabla(filas, False))
            rico.append(_tabla(filas, True))
            i = k
            continue
        i += 1
        if _SEPARADOR.match(t) or _PLEGABLE.match(t):
            plano.append("")
            rico.append("")
            continue
        m = _TITULO.match(_sin_marcas(t))
        if m and (len(m.group(1)) >= 2 or not lineas[i - 2].strip() or i == 1 or not (lineas[i].strip() if i < len(lineas) else "")):
            t = _TITULO.sub("", _sin_marcas(t)).rstrip("# \t") if len(m.group(1)) >= 1 else t
            t = _sin_marcas(_en_linea(t))              # un título en negrita no marca nada
        else:
            t = t if _es_marca(lineas, i - 1) else _VINETA.sub(r"\1", t)
            t = _en_linea(_RESUMEN.sub("", t) if "<" in t else t)
        plano.append(_sin_marcas(t))
        rico.append(t)
    return Limpio("\n".join(plano), "\n".join(rico), tablas)


def renglon(t: str) -> str:
    """Un solo renglón sin sus signos («## **17.** ¿Qué…?» → «17. ¿Qué…?»): para los renglones con su lugar en la página."""
    return _sin_marcas(_en_linea(re.sub(r"^\s{0,3}#{1,6}\s", "", t)))


def limpiar_paginas(paginas: List[str]) -> Optional[List[Limpio]]:
    """Lo mismo para un PDF, página por página: si el documento lleva Markdown, se limpian todas."""
    if not limpiar("\n".join(p or "" for p in paginas)):
        return None
    return [limpiar(p or "") or Limpio(_sin_marcas(p or ""), p or "", []) for p in paginas]
