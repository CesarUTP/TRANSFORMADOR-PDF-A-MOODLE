"""
texto_rico.py — el formato de los textos de una pregunta (3.28): negrita, código, listas y tablas.

El texto de cada campo sigue siendo texto simple (`data["stem"]`, `data["options"]["A"]`…), como siempre: lo leen las
validaciones, la IA y todo lo demás. El formato va APARTE, en `data["rico"]`, y solo vale si su texto simple coincide
con el del campo: si algo cambió el texto sin pasar por el editor, manda el texto y el formato se ignora.

Un documento es una lista de bloques:
    {"t": "p", "c": [tramo, …]}                                   párrafo (una línea del texto)
    {"t": "codigo", "x": "líneas\\nde código"}                    bloque de código
    {"t": "lista", "num": bool, "items": [[tramo, …], …]}         lista con viñetas o numerada
    {"t": "tabla", "enc": bool, "filas": [[[tramo, …], …], …]}    tabla (enc: la primera fila es el encabezado)
        opcionales: "ancho": "ventana" | "fijo" (sin él, según el contenido) · "cols": [cm, …] (con «fijo»)
                    "bordes": "horizontales" | "sin" (sin él, todos) · "alin": ["" | "centro" | "derecha", …]
y un tramo es {"x": "texto", "m": ["b", …]} con marcas de MARCAS.

La MISMA lógica en frontend/js/texto-rico-logica.js, con la misma tabla de casos (tests/casos_texto_rico.json).
Este módulo arma además el HTML de Moodle y lee el HTML de un XML ajeno.
"""

import html
import re
import copy
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple

from extractor import escribir_exponente
from patrones import entre_parentesis

MARCAS = ("b", "i", "u", "s", "sup", "sub", "code")
# Campos de `data` que pueden llevar formato: texto suelto, o un diccionario de textos (opciones, columna A).
CAMPOS = ("stem", "text", "contexto", "feedback", "info_calificador")
CAMPOS_POR_CLAVE = ("options", "col_a", "items")

MAX_COLUMNAS, MAX_FILAS = 8, 30
_MAX_BLOQUES, _MAX_TRAMOS, _MAX_LETRAS = 600, 6000, 200_000

_FORMULA = re.compile(entre_parentesis("+"))
_BASURA = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")

Doc = List[Dict[str, Any]]


# ── Texto simple ────────────────────────────────────────────────────────────

def _texto_de_tramo(tramo: Dict[str, Any]) -> str:
    x, m = tramo.get("x", ""), tramo.get("m") or ()
    if "sup" in m or "sub" in m:
        return escribir_exponente(x, "sup" in m)
    return x


def _linea(tramos: List[Dict[str, Any]]) -> str:
    return "".join(_texto_de_tramo(t) for t in tramos)


def plano(doc: Doc) -> str:
    """El documento como texto simple: lo que va en el campo de siempre."""
    partes: List[str] = []
    for b in doc:
        if b["t"] == "p":
            partes.append(_linea(b["c"]))
        elif b["t"] == "codigo":
            partes.append(b["x"])
        elif b["t"] == "lista":
            partes.extend((f"{k}. " if b.get("num") else "• ") + _linea(it) for k, it in enumerate(b["items"], 1))
        elif b["t"] == "tabla":
            partes.extend("| " + " | ".join(_linea(c).replace("\n", " ") for c in fila) + " |" for fila in b["filas"])
    return "\n".join(partes)


def normalizado(texto: Any) -> str:
    return str(texto or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def desde_plano(texto: str) -> Doc:
    """Un párrafo por línea, sin formato."""
    return [{"t": "p", "c": [{"x": ln}] if ln else []} for ln in str(texto or "").replace("\r\n", "\n").split("\n")]


def coincide(doc: Doc, texto: Any) -> bool:
    return normalizado(plano(doc)) == normalizado(texto)


def tiene_formato(doc: Doc) -> bool:
    return any(b["t"] != "p" or any(t.get("m") for t in b["c"]) for b in doc)


# ── Forma y topes ───────────────────────────────────────────────────────────

def _unir_tramos(tramos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Junta los tramos seguidos con las mismas marcas y deja cada fórmula \\( … \\) con UNA sola forma: si la marca
    empezara a mitad de la fórmula, el HTML la partiría y Moodle no la dibujaría."""
    letras: List[Tuple[str, Tuple[str, ...]]] = []
    for t in tramos:
        m = tuple(k for k in MARCAS if k in (t.get("m") or ()))
        letras.extend((ch, m) for ch in t.get("x", ""))
    texto = "".join(ch for ch, _ in letras)
    for f in _FORMULA.finditer(texto):
        forma = tuple(k for k in letras[f.start()][1] if k not in ("code", "sup", "sub"))
        for i in range(f.start(), f.end()):
            letras[i] = (letras[i][0], forma)
    salida: List[Dict[str, Any]] = []
    previo: Optional[Tuple[str, ...]] = None
    for ch, m in letras:
        if previo == m:
            salida[-1]["x"] += ch
        else:
            salida.append({"x": ch, "m": list(m)} if m else {"x": ch})
            previo = m
    return salida


class _Rechazado(Exception):
    pass


ANCHO_COLUMNA = 3.0                      # cm, con «ancho de columna fijo»
_CSS_ALIN = {"centro": "center", "derecha": "right"}


def _ancho_de_columna(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1000:
        return ANCHO_COLUMNA
    return round(min(max(float(v), 0.5), 25.0), 2)


def _ajustes_de_tabla(b: Dict[str, Any], columnas: int) -> Dict[str, Any]:
    """Los ajustes de una tabla; lo predeterminado (y lo que no se entienda) no se guarda."""
    out: Dict[str, Any] = {}
    if b.get("ancho") == "ventana":
        out["ancho"] = "ventana"
    elif b.get("ancho") == "fijo":
        cols = b.get("cols") if isinstance(b.get("cols"), list) else []
        out["ancho"] = "fijo"
        out["cols"] = [_ancho_de_columna(cols[i] if i < len(cols) else None) for i in range(columnas)]
    if b.get("bordes") in ("horizontales", "sin"):
        out["bordes"] = b["bordes"]
    alin = b.get("alin")
    if isinstance(alin, list):
        alin = [a if a in ("centro", "derecha") else "" for a in (alin + [""] * columnas)[:columnas]]
        if any(alin):
            out["alin"] = alin
    return out


def _tabla_html(b: Dict[str, Any], esc: Callable[[str], str]) -> str:
    alin = b.get("alin") or []
    filas = []
    for k, fila in enumerate(b["filas"]):
        enc = bool(b.get("enc")) and k == 0
        celdas = []
        for j, c in enumerate(fila):
            css = _CSS_ALIN.get(alin[j] if j < len(alin) else "")
            estilo = f' style="text-align:{css}"' if css else ""
            etiqueta = "th" if enc else "td"
            abre = 'th scope="col"' if enc else "td"
            celdas.append(f"<{abre}{estilo}>{_tramos_html(c, esc, False)}</{etiqueta}>")
        filas.append("<tr>" + "".join(celdas) + "</tr>")

    bordes = b.get("bordes")
    clases = ["table"] + ([] if bordes == "horizontales" else ["table-borderless" if bordes == "sin" else "table-bordered"]) + ["table-sm"]
    atributos, columnas = "", ""
    if b.get("ancho") == "fijo":
        cols = b.get("cols") or [ANCHO_COLUMNA] * len(b["filas"][0])
        atributos = f' style="table-layout:fixed;width:{round(sum(cols), 2):g}cm"'
        columnas = "<colgroup>" + "".join(f'<col style="width:{w:g}cm">' for w in cols) + "</colgroup>"
    else:
        clases.append("w-100" if b.get("ancho") == "ventana" else "w-auto")
    borde = "" if bordes else ' border="1"'
    return f'<table class="{" ".join(clases)}"{borde}{atributos}>{columnas}<tbody>' + "".join(filas) + "</tbody></table>"


def validar(crudo: Any) -> Optional[Doc]:
    """El documento con la forma esperada y dentro de los topes, o None. Nunca lanza."""
    cuenta = {"tramos": 0, "letras": 0}

    def texto(x: Any, una_linea: bool) -> str:
        if not isinstance(x, str):
            raise _Rechazado
        x = _BASURA.sub("", x.replace("\r\n", "\n").replace("\r", "\n"))
        cuenta["letras"] += len(x)
        if cuenta["letras"] > _MAX_LETRAS:
            raise _Rechazado
        return x.replace("\n", " ") if una_linea else x

    def tramos(lista: Any) -> List[Dict[str, Any]]:
        if not isinstance(lista, list):
            raise _Rechazado
        cuenta["tramos"] += len(lista)
        if cuenta["tramos"] > _MAX_TRAMOS:
            raise _Rechazado
        out = []
        for t in lista:
            if not isinstance(t, dict):
                raise _Rechazado
            m = t.get("m") or []
            if not isinstance(m, list) or any(k not in MARCAS for k in m):
                raise _Rechazado
            out.append({"x": texto(t.get("x", ""), True), "m": m})
        return _unir_tramos(out)

    try:
        if not isinstance(crudo, list) or len(crudo) > _MAX_BLOQUES:
            return None
        doc: Doc = []
        for b in crudo:
            if not isinstance(b, dict):
                return None
            tipo = b.get("t")
            if tipo == "p":
                doc.append({"t": "p", "c": tramos(b.get("c", []))})
            elif tipo == "codigo":
                doc.append({"t": "codigo", "x": texto(b.get("x", ""), False)})
            elif tipo == "lista":
                items = b.get("items")
                if not isinstance(items, list) or not items or len(items) > _MAX_BLOQUES:
                    return None
                doc.append({"t": "lista", "num": b.get("num") is True, "items": [tramos(i) for i in items]})
            elif tipo == "tabla":
                filas = b.get("filas")
                if not isinstance(filas, list) or not filas or len(filas) > MAX_FILAS:
                    return None
                ancho = len(filas[0]) if isinstance(filas[0], list) else 0
                if not 1 <= ancho <= MAX_COLUMNAS or any(not isinstance(f, list) or len(f) != ancho for f in filas):
                    return None
                doc.append({"t": "tabla", "enc": b.get("enc") is True, "filas": [[tramos(c) for c in f] for f in filas],
                            **_ajustes_de_tabla(b, ancho)})
            else:
                return None
        return doc
    except _Rechazado:
        return None


def apartar(doc: Doc, crudos: List[str], marcas: List[str]) -> Optional[Doc]:
    """Copia de `doc` con cada texto de `crudos` (los espacios de «Completar», en su orden) cambiado por su marca.
    None si alguno no está entero en un tramo: el formato lo partió y no se puede colocar."""
    copia = copy.deepcopy(doc)
    tramos: List[dict] = []
    for b in copia:
        if b["t"] == "codigo":
            tramos.append(b)
        elif b["t"] == "p":
            tramos.extend(b["c"])
        else:
            tramos.extend(t for c in b.get("items", []) for t in c)
            tramos.extend(t for fila in b.get("filas", []) for c in fila for t in c)
    k = 0
    for crudo, marca in zip(crudos, marcas):
        while k < len(tramos) and crudo not in tramos[k]["x"]:
            k += 1
        if k == len(tramos):
            return None
        tramos[k]["x"] = tramos[k]["x"].replace(crudo, marca, 1)
    return copia


def rico_de(rico: Any, campo: str, texto: Any, clave: Optional[str] = None) -> Optional[Doc]:
    """El formato de `campo` (o de `campo[clave]`) si es válido, coincide con `texto` y de verdad da formato."""
    if not isinstance(rico, dict):
        return None
    crudo = rico.get(campo)
    if clave is not None:
        crudo = crudo.get(clave) if isinstance(crudo, dict) else None
    if crudo is None:
        return None
    doc = validar(crudo)
    if doc is None or not tiene_formato(doc) or not coincide(doc, texto):
        return None
    return doc


# ── HTML de Moodle ──────────────────────────────────────────────────────────

_ETIQUETA_DE_MARCA = {"b": "strong", "i": "em", "u": "u", "s": "s", "sup": "sup", "sub": "sub", "code": "code"}


def _sangria(linea: str) -> str:
    return re.sub(r"^[ \t]+", lambda m: "&nbsp;" * len(m.group(0).replace("\t", "    ")), linea)


_BLANCOS = re.compile(r"(?<=[ \t])[ \t]|\t")


def _blancos_seguidos(s: str) -> str:
    """Los espacios seguidos y los tabuladores, como espacios duros: el navegador junta los normales en uno solo. Dentro
    de una fórmula no hacen falta."""
    if "  " not in s and "\t" not in s:
        return s
    salida, fin = [], 0
    duros = lambda x: _BLANCOS.sub(lambda m: "\xa0" * (4 if m.group(0) == "\t" else 1), x)  # noqa: E731
    for f in _FORMULA.finditer(s):
        salida += [duros(s[fin:f.start()]), f.group(0)]
        fin = f.end()
    return "".join(salida) + duros(s[fin:])


def _tramos_html(tramos: List[Dict[str, Any]], escapar: Callable[[str], str], inicio_de_linea: bool = True) -> str:
    salida = []
    for k, t in enumerate(tramos):
        x = t["x"]
        sin_sangria = x.lstrip(" \t") if k == 0 and inicio_de_linea else x
        s = _sangria(x[:len(x) - len(sin_sangria)]) + escapar(_blancos_seguidos(sin_sangria))
        for m in reversed(t.get("m") or []):
            # «class="catedra"»: al volver a abrir el XML, un exponente puesto en Cátedra se recupera como tal.
            extra = ' class="catedra"' if m in ("sup", "sub") else ""
            s = f"<{_ETIQUETA_DE_MARCA[m]}{extra}>{s}</{_ETIQUETA_DE_MARCA[m]}>"
        salida.append(s)
    return "".join(salida)


def a_html(doc: Doc, escapar: Optional[Callable[[str], str]] = None) -> str:
    """El documento como HTML para Moodle. `escapar` convierte el texto en HTML seguro (en «Completar», además,
    pone los espacios); por defecto, html.escape."""
    esc = escapar or (lambda s: html.escape(s, quote=True))
    salida: List[str] = []
    parrafos: List[str] = []

    def cerrar_parrafos() -> None:
        if parrafos:
            salida.append("<p>" + "<br>".join(parrafos) + "</p>")
            parrafos.clear()

    for b in doc:
        if b["t"] == "p":
            parrafos.append(_tramos_html(b["c"], esc))
            continue
        cerrar_parrafos()
        if b["t"] == "codigo":
            salida.append("<pre><code>" + esc(b["x"]) + "</code></pre>")
        elif b["t"] == "lista":
            etiqueta = "ol" if b.get("num") else "ul"
            items = "".join("<li>" + _tramos_html(it, esc, False) + "</li>" for it in b["items"])
            salida.append(f"<{etiqueta}>{items}</{etiqueta}>")
        elif b["t"] == "tabla":
            salida.append(_tabla_html(b, esc))
    cerrar_parrafos()
    return "".join(salida)


# ── Leer el HTML de un XML ──────────────────────────────────────────────────

# Con una de estas etiquetas el HTML se lee como texto con formato; sin ninguna, como texto simple (igual que antes).
CON_FORMATO = re.compile(r"<(?:strong|b|em|i|u|s|del|strike|code|pre|ul|ol|table)(?=[\s/>])|<su[bp]\s+class=\"catedra\"", re.I)

_MARCA_DE_ETIQUETA = {"strong": "b", "b": "b", "em": "i", "i": "i", "u": "u", "s": "s", "del": "s", "strike": "s",
                      "sup": "sup", "sub": "sub", "code": "code", "tt": "code", "kbd": "code", "samp": "code"}
_ANCHO_CM = re.compile(r"(?<![\w-])width\s{0,3}:\s{0,3}(\d{1,3}(?:\.\d{1,4})?)cm")
_ALINEADA = re.compile(r"text-align\s{0,3}:\s{0,3}(center|right)")
_DE_BLOQUE = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "figure", "hr", "caption"}


class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.doc: Doc = []
        self.perdidas: set = set()
        self.tramos: List[Dict[str, Any]] = []
        self.marcas: List[str] = []
        self.pre: Optional[List[str]] = None
        self.lista: Optional[Dict[str, Any]] = None
        self.tabla: Optional[Dict[str, Any]] = None
        self.fila: Optional[list] = None
        self.columnas_cm: list = []
        self.alineadas: Dict[int, str] = {}
        self.en_celda = False
        self.hondo_lista = self.hondo_tabla = 0
        self.hay = False            # hay algo escrito en el párrafo que se está armando
        self.saltar = 0             # dentro de <style> o <script>

    # ── párrafos ──
    def _cerrar_parrafo(self, aunque_vacio: bool = False) -> None:
        if self.lista is not None or self.en_celda:
            return
        tramos = _recortar(self.tramos)
        if tramos or aunque_vacio:
            self.doc.append({"t": "p", "c": tramos})
        self.tramos = []
        self.hay = False

    def handle_starttag(self, tag: str, attrs) -> None:
        a = dict(attrs)
        estilo = (a.get("style") or "").lower()
        if tag in ("style", "script"):
            self.saltar += 1
            return
        if self.pre is not None:
            if tag == "br":
                self.pre.append("\n")
            return
        if "color" in estilo or tag == "font" and a.get("color"):
            self.perdidas.add("el color de la letra o del fondo")
        if tag == "a" and a.get("href"):
            self.perdidas.add("los enlaces")
        if tag == "br":
            if self.lista is not None or self.en_celda:
                self.tramos.append({"x": " "})
            else:
                self._cerrar_parrafo(aunque_vacio=True)
        elif tag == "pre":
            self._cerrar_parrafo()
            self.pre = []
        elif tag in _MARCA_DE_ETIQUETA:
            self.marcas.append(_MARCA_DE_ETIQUETA[tag])
        elif tag in ("ul", "ol"):
            self.hondo_lista += 1
            if self.hondo_lista == 1 and self.tabla is None:
                self._cerrar_parrafo()
                self.lista = {"t": "lista", "num": tag == "ol", "items": []}
                self.tramos = []
            else:
                self.perdidas.add("las listas dentro de otras listas o de tablas")
        elif tag == "li" and self.lista is not None:
            self._cerrar_item()
        elif tag == "table":
            self.hondo_tabla += 1
            if self.hondo_tabla == 1 and self.lista is None:
                self._cerrar_parrafo()
                self.tabla = {"t": "tabla", "enc": False, "filas": []}
                clases = (a.get("class") or "").lower().split()
                if "table-borderless" in clases:
                    self.tabla["bordes"] = "sin"
                elif "table-sm" in clases and "table-bordered" not in clases and not a.get("border"):
                    self.tabla["bordes"] = "horizontales"
                if "w-100" in clases:
                    self.tabla["ancho"] = "ventana"
                elif "table-layout:fixed" in estilo.replace(" ", ""):
                    self.tabla["ancho"] = "fijo"
                self.columnas_cm, self.alineadas = [], {}
            else:
                self.perdidas.add("las tablas dentro de otras tablas o de listas")
        elif tag == "tr" and self.tabla is not None:
            self._cerrar_fila()
            self.fila = []
        elif tag in ("td", "th") and self.tabla is not None:
            self._cerrar_celda()
            if self.fila is None:
                self.fila = []
            if tag == "th" and not self.tabla["filas"]:
                self.tabla["enc"] = True
            if a.get("colspan") or a.get("rowspan"):
                self.perdidas.add("las celdas combinadas")
            self.en_celda, self.tramos = True, []
        elif tag == "col" and self.tabla is not None:
            m = _ANCHO_CM.search(estilo)
            self.columnas_cm.append(float(m.group(1)) if m else None)
        elif tag in _DE_BLOQUE:
            self._cerrar_parrafo()
        if tag in ("td", "th") and self.tabla is not None and self.fila is not None:
            m = _ALINEADA.search(estilo)
            if m:
                self.alineadas.setdefault(len(self.fila), "centro" if m.group(1) == "center" else "derecha")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script"):
            self.saltar = max(0, self.saltar - 1)
            return
        if tag == "pre" and self.pre is not None:
            texto = "".join(self.pre)
            texto = texto[1:] if texto.startswith("\n") else texto
            self.doc.append({"t": "codigo", "x": texto.rstrip("\n")})
            self.pre = None
        elif self.pre is not None:
            return
        elif tag in _MARCA_DE_ETIQUETA:
            marca = _MARCA_DE_ETIQUETA[tag]
            if marca in self.marcas:
                del self.marcas[len(self.marcas) - 1 - self.marcas[::-1].index(marca)]
        elif tag in ("ul", "ol"):
            self.hondo_lista = max(0, self.hondo_lista - 1)
            if self.hondo_lista == 0 and self.lista is not None:
                self._cerrar_item()
                if self.lista["items"]:
                    self.doc.append(self.lista)
                self.lista, self.tramos = None, []
        elif tag == "table":
            self.hondo_tabla = max(0, self.hondo_tabla - 1)
            if self.hondo_tabla == 0 and self.tabla is not None:
                self._cerrar_fila()
                self._guardar_tabla()
        elif tag in ("td", "th") and self.tabla is not None:
            self._cerrar_celda()
        elif tag == "tr" and self.tabla is not None:
            self._cerrar_fila()
        elif tag in _DE_BLOQUE:
            self._cerrar_parrafo()

    def handle_data(self, data: str) -> None:
        if self.saltar:
            return
        if self.pre is not None:
            self.pre.append(data.replace("\r\n", "\n").replace("\r", "\n"))
            return
        # Como lo muestra un navegador: los blancos seguidos son uno (&nbsp; no: la sangría se respeta).
        data = re.sub(r"[ \t\r\n]+", " ", data)
        if not self.hay and data == " ":
            return
        self.hay = True
        tramo: Dict[str, Any] = {"x": data.replace("\xa0", " ")}
        if self.marcas:
            tramo["m"] = list(self.marcas)
        self.tramos.append(tramo)

    def _cerrar_item(self) -> None:
        tramos = _recortar(self.tramos)
        if tramos:
            self.lista["items"].append(tramos)
        self.tramos = []
        self.hay = False

    def _cerrar_celda(self) -> None:
        if self.en_celda:
            self.fila.append(_recortar(self.tramos))
            self.tramos, self.en_celda, self.hay = [], False, False

    def _cerrar_fila(self) -> None:
        if self.tabla is None:
            return
        self._cerrar_celda()
        if self.fila:
            self.tabla["filas"].append(self.fila)
        self.fila = None

    def _guardar_tabla(self) -> None:
        filas = self.tabla["filas"]
        if filas:
            ancho = max(len(f) for f in filas)
            if ancho > MAX_COLUMNAS or len(filas) > MAX_FILAS:
                self.perdidas.add(f"las tablas de más de {MAX_COLUMNAS} columnas o {MAX_FILAS} filas (quedan como texto)")
                self.doc.extend({"t": "p", "c": [{"x": "| " + " | ".join(_linea(c) for c in f) + " |"}]} for f in filas)
            else:
                self.tabla["filas"] = [f + [[] for _ in range(ancho - len(f))] for f in filas]
                if self.tabla.get("ancho") == "fijo":
                    self.tabla["cols"] = self.columnas_cm
                self.tabla["alin"] = [self.alineadas.get(i, "") for i in range(ancho)]
                ajustes = _ajustes_de_tabla(self.tabla, ancho)
                self.doc.append({"t": "tabla", "enc": self.tabla["enc"], "filas": self.tabla["filas"], **ajustes})
        self.tabla, self.tramos = None, []

    def terminar(self) -> Doc:
        self.close()
        if self.pre is not None:
            self.handle_endtag("pre")
        if self.lista is not None:
            self.hondo_lista = 1
            self.handle_endtag("ul")
        if self.tabla is not None:
            self.hondo_tabla = 1
            self.handle_endtag("table")
        self._cerrar_parrafo()
        return self.doc


def _recortar(tramos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    tramos = [dict(t) for t in tramos if t.get("x")]
    while tramos:
        tramos[0]["x"] = tramos[0]["x"].lstrip(" ") if not tramos[0].get("m") else tramos[0]["x"]
        if tramos[0]["x"]:
            break
        tramos.pop(0)
    while tramos:
        tramos[-1]["x"] = tramos[-1]["x"].rstrip(" ") if not tramos[-1].get("m") else tramos[-1]["x"]
        if tramos[-1]["x"]:
            break
        tramos.pop()
    return tramos


def desde_html(fuente: str) -> Tuple[Doc, List[str]]:
    """(documento, lo que se pierde) a partir del HTML de un XML de Moodle."""
    lector = _Lector()
    lector.feed(str(fuente or "")[: _MAX_LETRAS * 3])
    doc = lector.terminar()
    validado = validar(doc)
    if validado is None:        # pasa los topes: se queda con el texto
        return desde_plano(plano(doc)), ["el formato (el texto es demasiado largo)"]
    return validado, sorted(lector.perdidas)
