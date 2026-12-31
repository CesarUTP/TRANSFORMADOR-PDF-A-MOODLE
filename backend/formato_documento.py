"""
formato_documento.py — al convertir, el código, las tablas y el énfasis del documento vuelven a su pregunta (3.28).

La IA entrega cada enunciado como texto simple. Aquí, sin IA, se compara con el documento original y se guarda el
formato en `data["rico"]`:
  · código: las líneas que el documento escribe en letra de programación (Consolas, Courier…) o entre ```;
  · tablas: las filas de una tabla del documento que la IA copió en el enunciado (o filas «| a | b |»);
  · negrita, cursiva, subrayado, tachado y código en la línea: solo en PARTE de un renglón (un renglón entero en
    negrita es el estilo del documento, no un énfasis).

Reglas: solo el enunciado y el enunciado compartido; NUNCA las opciones ni las parejas (en un documento el formato de
una opción suele marcar la respuesta); en «Completar», nada. El texto no cambia: solo se quitan las marcas ``` , las
etiquetas [Tabla] y se devuelve la sangría del código tal como está en el documento.
"""

import io
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

import markdown_pegado
import texto_rico
from columnas_pdf import limpiar_letras, zonas_de_lectura
from extractor import (MAX_CARACTERES_MARCAS, MAX_PAGINAS, _BOLD_FONT, _ITALIC_FONT, _underline_segments,
                       escribir_exponente, extract_text_from_txt)
from extractor_docx import (MAX_DESCOMPRIMIDO, NS, W, _PARSER, _encendido, _leer, _texto_de_run, _val, dentro_de,
                            parte_auxiliar, parte_principal)

logger = logging.getLogger(__name__)

TIPOS = ("multichoice", "truefalse", "essay", "shortanswer", "numerical", "matching", "ordering")
CAMPOS = ("stem", "contexto")
_MARCAS = ("b", "i", "u", "s", "code")
_PARTE_MAXIMA = 0.6          # una marca que cubre más del renglón es estilo del documento, no énfasis
_MAX_LETRAS = 400_000
_FUENTE_CODIGO = re.compile(r"courier|consol|menlo|monaco|monospace|mono\b|sourcecode|typewriter|cascadia|inconsolata|"
                            r"fira ?code|jetbrains|letter ?gothic|andale mono|liberationmono|dejavusansmono|robotomono|"
                            r"sfmono|ubuntumono|spacemono|ptmono|notomono|notosansmono|ibmplexmono", re.IGNORECASE)
_ESTILO_CODIGO = re.compile(r"code|c[oó]digo|monospace|preformat", re.IGNORECASE)
_CERCA = re.compile(r"^\s*```[\w+#.-]{0,20}\s*$")
_SOLO_NUMERO = re.compile(r"^[-+−]?\d[\d.,]*\s?%?$")
_BARRA = re.compile(r"(?<!\\)\|")            # la que separa celdas; «\\|» es una barra dentro de la celda
_SEPARADOR_MD = re.compile(r"^:?-{2,}:?$")


def _junto(texto: str) -> str:
    return " ".join(texto.split())


class Formato:
    """Lo que el documento dice de su formato."""

    def __init__(self) -> None:
        self.codigo: List[str] = []                 # líneas en letra de programación, con su sangría
        self.tablas: List[List[List[str]]] = []
        self.letras: List[str] = []                 # el documento seguido, con los blancos juntados
        self.marcas: List[frozenset] = []
        self.lineas = 0

    def linea(self, tramos: List[Tuple[str, frozenset]]) -> None:
        """Un renglón del documento: tramos (texto, marcas)."""
        entero = "".join(t for t, _ in tramos)
        if not entero.strip() or len(self.letras) > _MAX_LETRAS:
            return
        self.lineas += 1
        con_letra = [m for t, m in tramos if t.strip()]
        if all("code" in m for m in con_letra):
            self.codigo.append(entero.rstrip())
        blanco = bool(self.letras)
        for texto, marcas in tramos:
            for ch in texto:
                if ch.isspace():
                    blanco = bool(self.letras)
                    continue
                if blanco:
                    self.letras.append(" ")
                    self.marcas.append(frozenset())
                    blanco = False
                self.letras.append(ch)
                self.marcas.append(marcas)


# ── Lectura de cada formato ─────────────────────────────────────────────────

def _estilos_word(z: zipfile.ZipFile) -> Dict[str, frozenset]:
    """styleId → marcas que pone el estilo (con su herencia)."""
    parte = parte_auxiliar(z, "styles")
    if parte is None:
        return {}
    raiz = etree.fromstring(_leer(z, parte), _PARSER)
    crudos = {}
    for st in raiz.findall("w:style", NS):
        sid = _val(st, "styleId")
        if sid:
            nombre = f"{sid} {_val(st.find('w:name', NS)) or ''}"
            crudos[sid] = (_val(st.find("w:basedOn", NS)), _marcas_word(st.find("w:rPr", NS)),
                           bool(_ESTILO_CODIGO.search(nombre)))
    resueltos: Dict[str, frozenset] = {}
    for sid in crudos:
        cadena, visto, actual = [], set(), sid
        while actual in crudos and actual not in visto and actual not in resueltos:
            visto.add(actual)
            cadena.append(actual)
            actual = crudos[actual][0]
        marcas = dict(resueltos.get(actual) or ())
        for nodo in reversed(cadena):
            propias = dict(crudos[nodo][1])
            if crudos[nodo][2]:
                propias["code"] = True
            marcas.update(propias)
            resueltos[nodo] = frozenset(marcas.items())
    return resueltos


def _marcas_word(rpr) -> Dict[str, bool]:
    """Lo que un <w:rPr> dice de las marcas (solo lo que aparece: así un «sin negrita» anula el del estilo)."""
    out: Dict[str, bool] = {}
    if rpr is None:
        return out
    for etiqueta, marca in (("b", "b"), ("i", "i"), ("strike", "s"), ("dstrike", "s")):
        el = rpr.find(f"w:{etiqueta}", NS)
        if el is not None:
            out[marca] = _encendido(el)
    u = rpr.find("w:u", NS)
    if u is not None:
        out["u"] = (_val(u) or "single").lower() != "none"
    fuentes = rpr.find("w:rFonts", NS)
    if fuentes is not None:
        nombre = _val(fuentes, "ascii") or _val(fuentes, "hAnsi")
        if nombre:
            out["code"] = bool(_FUENTE_CODIGO.search(nombre))
    return out


def _leer_word(raw: bytes) -> Formato:
    out = Formato()
    z = zipfile.ZipFile(io.BytesIO(raw))
    if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
        return out
    doc = etree.fromstring(_leer(z, parte_principal(z)), _PARSER)
    estilos = _estilos_word(z)
    for p in doc.iter(W + "p"):
        base = dict(estilos.get(_val(p.find("w:pPr/w:pStyle", NS)) or "", ()))
        renglon: List[Tuple[str, frozenset]] = []
        for r in p.iter(W + "r"):
            rpr = r.find("w:rPr", NS)
            estilo_r = _val(rpr.find("w:rStyle", NS)) if rpr is not None else None
            marcas = {**base, **dict(estilos.get(estilo_r or "", ())), **_marcas_word(rpr)}
            activas = frozenset(k for k, v in marcas.items() if v)
            vertical = _val(rpr.find("w:vertAlign", NS)) if rpr is not None else None
            for x in r:
                etiqueta = etree.QName(x).localname if isinstance(x.tag, str) else ""
                if etiqueta == "t":
                    texto = _texto_de_run(x.text or "", rpr)
                    if vertical in ("superscript", "subscript"):
                        texto = escribir_exponente(texto, vertical == "superscript")
                    renglon.append((texto, activas))
                elif etiqueta == "tab":
                    renglon.append(("    ", activas))
                elif etiqueta == "noBreakHyphen":
                    renglon.append(("-", activas))
                elif etiqueta in ("br", "cr"):
                    out.linea(renglon)
                    renglon = []
        out.linea(renglon)
    for tbl in doc.iter(W + "tbl"):
        filas = [[" ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in tc.iter(W + "p"))
                  for tc in dentro_de(tr, "tc")] for tr in dentro_de(tbl, "tr")]
        out.tablas.append(filas)
    return out


def _leer_pdf(raw: bytes) -> Formato:
    import pdfplumber

    out = Formato()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page in pdf.pages[:MAX_PAGINAS]:
            if len(page.chars) > MAX_CARACTERES_MARCAS:
                continue
            limpiar_letras(page)
            rayas = _underline_segments(page)[:400]
            renglones = [r for zona in zonas_de_lectura(page) for r in zona.extract_text_lines(return_chars=True)]
            anteriores: List[Tuple[float, float, str]] = []      # (x0, tamaño, texto) de un bloque de código en curso

            def cerrar_bloque() -> None:
                if anteriores:
                    base = min(x for x, _, _ in anteriores)
                    for x, tamano, texto in anteriores:
                        sangria = max(0, min(40, round((x - base) / (tamano * 0.6 or 6))))
                        out.codigo.append(" " * sangria + texto)
                    anteriores.clear()

            for renglon in renglones:
                por_letra = [c for c in renglon["chars"] for ch in c.get("text", "") if not ch.isspace()]
                tramos, k, ultimo = [], 0, frozenset()
                for ch in renglon["text"]:
                    if ch.isspace() or k >= len(por_letra):
                        tramos.append((ch, ultimo))
                        continue
                    c = por_letra[k]
                    k += 1
                    fuente = str(c.get("fontname", ""))
                    marcas = set()
                    if _FUENTE_CODIGO.search(fuente):
                        marcas.add("code")
                    if _BOLD_FONT.search(fuente):
                        marcas.add("b")
                    if _ITALIC_FONT.search(fuente):
                        marcas.add("i")
                    if any(x0 <= (c["x0"] + c["x1"]) / 2 <= x1 and c["bottom"] - 4 <= y <= c["bottom"] + 3
                           for x0, x1, y in rayas):
                        marcas.add("u")
                    ultimo = frozenset(marcas)
                    tramos.append((ch, ultimo))
                antes = len(out.codigo)
                out.linea(tramos)
                if len(out.codigo) > antes:          # línea de código: su sangría sale de dónde empieza
                    out.codigo.pop()
                    primero = renglon["chars"][0]
                    anteriores.append((primero["x0"], float(primero.get("size") or 10), renglon["text"].strip()))
                else:
                    cerrar_bloque()
            cerrar_bloque()
            try:
                for tabla in page.find_tables():
                    filas = tabla.extract()
                    if filas:
                        out.tablas.append([[str(c or "") for c in f] for f in filas])
            except Exception:  # noqa: BLE001 — una tabla rara no deja sin formato al resto
                pass
    return out


def leer(raw: bytes, filename: str) -> Formato:
    sufijo = Path(filename).suffix.lower()
    if sufijo == ".docx":
        out = _leer_word(raw)
    elif sufijo == ".pdf":
        out = _leer_pdf(raw)
    else:
        out = Formato()
        texto = extract_text_from_txt(raw)
        limpio = markdown_pegado.limpiar(texto)          # una tabla del chat de una IA llega sin sus barras: aquí están
        out.tablas.extend(limpio.tablas if limpio else ())
        for ln in texto.splitlines():
            out.linea([(ln, frozenset())])
    # Si casi todo el documento está en esa letra, es SU letra, no código.
    if len(out.codigo) > out.lineas * 0.9:
        out.codigo = []
        out.marcas = [m - {"code"} for m in out.marcas]
    return out


# ── Armar el formato de un texto ────────────────────────────────────────────

def _celdas_de_barras(linea: str) -> Optional[List[str]]:
    t = linea.strip()
    if len(t) > 2 and t.startswith("|") and t.endswith("|") and not t.endswith("\\|"):
        return [c.strip().replace("\\|", "|") for c in _BARRA.split(t[1:-1])]
    return None


def _sin_barras(linea: str) -> str:
    return _junto(linea.replace("|", " "))


def _parece_encabezado(fila: List[str]) -> bool:
    """¿La primera fila rotula las columnas? No, si trae un número suelto («Ana | 25») o le falta un rótulo que no sea
    el de la esquina: esa fila ya es de datos. En la duda queda como encabezado (se cambia en el editor)."""
    return all(fila[1:]) and not any(_SOLO_NUMERO.match(c) for c in fila)


def _tablas_en(lineas: List[str], tablas: List[List[List[str]]]) -> Dict[int, Tuple[int, List[List[str]], bool]]:
    """{primera línea: (cuántas líneas, filas, con encabezado)} de cada tabla reconocida en el texto."""
    out: Dict[int, Tuple[int, List[List[str]], bool]] = {}
    usadas: set = set()
    claves = [_sin_barras(ln) for ln in lineas]
    for tabla in tablas:
        columnas = max((len(f) for f in tabla), default=0)
        if not (2 <= columnas <= texto_rico.MAX_COLUMNAS and 2 <= len(tabla) <= texto_rico.MAX_FILAS):
            continue
        filas = [[_junto(c) for c in f] + [""] * (columnas - len(f)) for f in tabla]
        buscadas = [_junto(" ".join(f).replace("|", " ")) for f in filas]
        if not all(buscadas):
            continue
        for i in range(len(lineas) - len(filas) + 1):
            tramo = range(i, i + len(filas))
            if claves[i:i + len(filas)] == buscadas and not usadas.intersection(tramo):
                usadas.update(tramo)
                out[i] = (len(filas), filas, _parece_encabezado(filas[0]))
                break
    # Filas «| a | b |» que no salieron de una tabla del documento (un TXT, o lo que escribió la IA).
    i = 0
    while i < len(lineas):
        celdas = None if i in usadas else _celdas_de_barras(lineas[i])
        if not celdas or len(celdas) < 2:
            i += 1
            continue
        filas, j = [celdas], i + 1
        while j < len(lineas) and j not in usadas:
            otra = _celdas_de_barras(lineas[j])
            if not otra or len(otra) != len(celdas):
                break
            filas.append(otra)
            j += 1
        con_separador = len(filas) > 1 and all(_SEPARADOR_MD.match(c) for c in filas[1])
        if con_separador:
            del filas[1]
        if 2 <= len(filas) <= texto_rico.MAX_FILAS and len(celdas) <= texto_rico.MAX_COLUMNAS:
            out[i] = (j - i, filas, con_separador or _parece_encabezado(filas[0]))
        i = j
    return out


def _codigo_en(lineas: List[str], codigo: List[str], libres: List[bool]) -> Dict[int, Tuple[int, str]]:
    """{primera línea: (cuántas, texto del bloque)} de las líneas que el documento escribe como código."""
    conocidas = {_junto(c) for c in codigo if c.strip()}
    seguidas = [c for c in codigo if c.strip()]
    normas = [_junto(c) for c in seguidas]
    out: Dict[int, Tuple[int, str]] = {}
    i = 0
    while i < len(lineas):
        if not (libres[i] and _junto(lineas[i]) in conocidas):
            i += 1
            continue
        j = i + 1
        while j < len(lineas) and libres[j] and (not lineas[j].strip() or _junto(lineas[j]) in conocidas):
            j += 1
        while not lineas[j - 1].strip():
            j -= 1
        bloque = lineas[i:j]
        buscadas = [_junto(ln) for ln in bloque if ln.strip()]
        if any(len(b) >= 3 for b in buscadas):
            # La sangría del documento, si el bloque está ahí seguido y tiene alguna.
            n = len(buscadas)
            for k in range(len(normas) - n + 1):
                if normas[k:k + n] == buscadas:
                    originales = seguidas[k:k + n]
                    base = min(len(o) - len(o.lstrip()) for o in originales)
                    if any(len(o) - len(o.lstrip()) > base for o in originales):
                        it = iter(o[base:] for o in originales)
                        bloque = [next(it) if ln.strip() else "" for ln in bloque]
                    break
            out[i] = (j - i, "\n".join(bloque))
        i = j
    return out


def _tramos_de(linea: str, f: Formato, seguido: str) -> List[Dict[str, Any]]:
    """La línea con las marcas que el documento le pone en ese mismo texto."""
    posiciones = [k for k, ch in enumerate(linea) if not ch.isspace()]
    buscada = _junto(linea)
    if len(buscada) < 3:
        return [{"x": linea}] if linea else []
    halladas, desde = [], seguido.find(buscada)
    while desde >= 0 and len(halladas) < 20:
        halladas.append(desde)
        desde = seguido.find(buscada, desde + 1)
    if not halladas:
        return [{"x": linea}]
    letra = [k for k, ch in enumerate(buscada) if ch != " "]      # su posición dentro de lo buscado
    # Solo lo que el documento marca igual en TODAS las apariciones de ese texto.
    marcas = [frozenset(_MARCAS).intersection(*[f.marcas[d + k] for d in halladas]) for k in letra]
    if len(marcas) != len(posiciones):
        return [{"x": linea}]
    quitar = {m for m in _MARCAS if sum(m in x for x in marcas) >= len(marcas) * _PARTE_MAXIMA}
    for m in _MARCAS:                    # una marca solo sobre signos («¿», «:») tampoco es énfasis
        if not any(m in x and linea[p].isalnum() for p, x in zip(posiciones, marcas)):
            quitar.add(m)
    por_posicion = {p: x - quitar for p, x in zip(posiciones, marcas)}
    _solo_palabras(linea, por_posicion)
    letras = [por_posicion.get(k) for k in range(len(linea))]
    anterior: frozenset = frozenset()
    for k, x in enumerate(letras):       # un blanco lleva marca solo si la llevan sus dos vecinos
        if x is None:
            siguiente = next((letras[j] for j in range(k + 1, len(letras)) if letras[j] is not None), frozenset())
            letras[k] = anterior & siguiente
        else:
            anterior = x
    tramos: List[Dict[str, Any]] = []
    previas = None
    for ch, x in zip(linea, letras):
        if x == previas:
            tramos[-1]["x"] += ch
        else:
            tramos.append({"x": ch, "m": [m for m in _MARCAS if m in x]} if x else {"x": ch})
            previas = x
    return tramos


def _solo_palabras(linea: str, por_posicion: Dict[int, frozenset]) -> None:
    """Un énfasis va de palabra entera: letras sueltas o un trozo de palabra en negrita son restos de una marca de agua
    o de cómo se armó el documento."""
    for m in _MARCAS:
        k = 0
        while k < len(linea):
            if m not in por_posicion.get(k, ()):
                k += 1
                continue
            fin = k
            while fin + 1 < len(linea) and (m in por_posicion.get(fin + 1, ()) or linea[fin + 1] == " "):
                fin += 1
            while linea[fin] == " ":
                fin -= 1
            partida = (k > 0 and linea[k - 1].isalnum() and linea[k].isalnum()) or \
                (fin + 1 < len(linea) and linea[fin + 1].isalnum() and linea[fin].isalnum())
            if partida or sum(ch.isalnum() for ch in linea[k:fin + 1]) < 2:
                for p in range(k, fin + 1):
                    if p in por_posicion:
                        por_posicion[p] = por_posicion[p] - {m}
            k = fin + 1


def armar(texto: str, f: Formato, seguido: Optional[str] = None) -> Optional[texto_rico.Doc]:
    """El documento con formato de un texto, o None si no le corresponde ninguno."""
    seguido = "".join(f.letras) if seguido is None else seguido
    lineas = [ln for ln in texto.replace("\r\n", "\n").split("\n") if ln.strip() not in ("[Tabla]", "[/Tabla]")]
    # 1. Lo que viene entre ``` es código.
    cercas = [k for k, ln in enumerate(lineas) if _CERCA.match(ln)]
    bloques: Dict[int, Tuple[int, Dict[str, Any]]] = {}
    libres = [True] * len(lineas)
    for a, b in zip(cercas[::2], cercas[1::2]):
        if b > a + 1:
            bloques[a] = (b - a + 1, {"t": "codigo", "x": "\n".join(lineas[a + 1:b])})
            libres[a:b + 1] = [False] * (b - a + 1)
    # 2. Las líneas que el documento escribe en letra de programación.
    for i, (n, x) in _codigo_en(lineas, f.codigo, libres).items():
        bloques[i] = (n, {"t": "codigo", "x": x})
        libres[i:i + n] = [False] * n
    # 3. Las tablas, en lo que no es código.
    tapadas = [ln if libre else "" for ln, libre in zip(lineas, libres)]
    for i, (n, filas, enc) in _tablas_en(tapadas, f.tablas).items():
        bloques[i] = (n, {"t": "tabla", "enc": enc, "filas": [[[{"x": c}] if c else [] for c in fila] for fila in filas]})
    # 4. Lo demás, renglón por renglón, con su énfasis.
    doc: texto_rico.Doc = []
    i = 0
    while i < len(lineas):
        if i in bloques:
            n, bloque = bloques[i]
            doc.append(bloque)
            i += n
        else:
            doc.append({"t": "p", "c": _tramos_de(lineas[i], f, seguido)})
            i += 1
    if not texto_rico.tiene_formato(doc):
        return None
    return texto_rico.validar(doc)


def aplicar(preguntas: List[Dict[str, Any]], raw: bytes, filename: str) -> int:
    """Pone `data.rico` en el enunciado de las preguntas que lo tengan en el documento. Devuelve cuántas cambiaron."""
    candidatas = [q for q in preguntas
                  if isinstance(q.get("data"), dict) and (q.get("type") in TIPOS or q["data"].get("contexto"))]
    if not candidatas:
        return 0
    f = leer(raw, filename)
    seguido = "".join(f.letras)
    hechas: Dict[str, Optional[texto_rico.Doc]] = {}
    n = 0
    for q in candidatas:
        data, puesto = q["data"], False
        # El enunciado compartido, en todos los tipos: si en «Completar» quedara sin su formato, el grupo se partiría.
        for campo in CAMPOS if q.get("type") in TIPOS else ("contexto",):
            texto = data.get(campo)
            if not isinstance(texto, str) or not texto.strip() or (data.get("rico") or {}).get(campo):
                continue
            if texto not in hechas:
                hechas[texto] = armar(texto, f, seguido)
            doc = hechas[texto]
            if doc:
                data[campo] = texto_rico.plano(doc).strip("\n")
                data.setdefault("rico", {})[campo] = doc
                puesto = True
        n += puesto
    return n


# ── Lo que escribe Cato ─────────────────────────────────────────────────────
# Cato escribe el formato con marcas en el texto: ``` y ` para el código, «| a | b |» para una tabla, «- » o «1. » para
# una lista y **…** para una palabra clave. Aquí se vuelven formato de verdad, y donde no puede haberlo se quitan.

_EN_LINEA = re.compile(r"(?<!`)`([^`\n]{1,200})`(?!`)")
_CERCA_EN_LINEA = re.compile(r"```([^`\n]{1,200})```")
_NEGRITA = re.compile(r"(?<![\w*])\*\*(?=[^\s*])([^*\n]{1,200})(?<=\S)\*\*(?![\w*])")
_VINETA = re.compile(r"^\s{0,8}[-•*]\s{1,4}(?=\S)")
_NUMERADA = re.compile(r"^\s{0,8}(\d{1,2})[.)]\s{1,4}(?=\S)")
_HUECO = re.compile(r"\[[A-Z]{1,2}:[^\]\n]{0,2000}\]")
_PUEDE_LLEVAR_FORMATO = re.compile(r"[`|]|\*\*|^\s{0,8}(?:[-•*]|\d{1,2}[.)])\s", re.MULTILINE)


def sin_comillas_de_codigo(texto: str) -> str:
    """Para lo que Moodle muestra como texto plano (la respuesta, las listas desplegables): sin las ` del código."""
    return _EN_LINEA.sub(r"\1", _CERCA_EN_LINEA.sub(r"\1", texto))


def sin_marcas(texto: str) -> str:
    """El texto sin ninguna marca de formato: para los campos que no lo admiten."""
    if "`" not in texto and "**" not in texto:
        return texto
    lineas = [ln for ln in texto.split("\n") if not _CERCA.match(ln)]
    return _NEGRITA.sub(r"\1", sin_comillas_de_codigo("\n".join(lineas)))


def _marcar(tramos: List[Dict[str, Any]], patron, marca: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in tramos:
        m = list(t.get("m") or [])
        if "code" in m:                         # dentro del código, los asteriscos son código
            out.append(t)
            continue
        for k, parte in enumerate(patron.split(t.get("x", ""))):
            if parte:
                out.append({"x": parte, "m": m + [marca]} if k % 2 else {**t, "x": parte})
    return out


def _con_marcas(tramos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`código` y **negrita** dentro de un renglón. Si casi todo el renglón va en negrita, no destaca nada: se quita."""
    tramos = _marcar(_marcar(tramos, _EN_LINEA, "code"), _NEGRITA, "b")
    largo = sum(len(t["x"]) for t in tramos)
    if sum(len(t["x"]) for t in tramos if "b" in (t.get("m") or ())) > largo * _PARTE_MAXIMA:
        tramos = [{**t, "m": [m for m in t.get("m") or [] if m != "b"]} for t in tramos]
    return tramos


def _quitar_inicio(tramos: List[Dict[str, Any]], n: int) -> List[Dict[str, Any]]:
    out = []
    for t in tramos:
        x = t.get("x", "")
        if n >= len(x):
            n -= len(x)
            continue
        out.append({**t, "x": x[n:]})
        n = 0
    return out


def _con_listas(doc: texto_rico.Doc) -> texto_rico.Doc:
    """Dos o más renglones seguidos con guion o viñeta (o numerados desde 1) son una lista."""
    def rotulo(b: Dict[str, Any], k: int) -> Tuple[str, int]:
        texto = "".join(t.get("x", "") for t in b["c"]) if b["t"] == "p" else ""
        m = _VINETA.match(texto)
        if m:
            return "v", m.end()
        m = _NUMERADA.match(texto)
        return ("n", m.end()) if m and int(m.group(1)) == k + 1 else ("", 0)

    out: texto_rico.Doc = []
    i = 0
    while i < len(doc):
        clase, items, j = rotulo(doc[i], 0)[0], [], i
        while clase and j < len(doc):
            otra, largo = rotulo(doc[j], j - i)
            if otra != clase:
                break
            items.append(_quitar_inicio(doc[j]["c"], largo))
            j += 1
        if len(items) >= 2:
            out.append({"t": "lista", "num": clase == "n", "items": items})
            i = j
        else:
            out.append(doc[i])
            i += 1
    return out


def de_la_ia(texto: str, listas: bool = True) -> Optional[texto_rico.Doc]:
    """El documento con formato de un texto que escribió la IA, o None si no lleva ninguno."""
    texto = _CERCA_EN_LINEA.sub(r"`\1`", texto)
    doc = armar(texto, Formato(), "") or texto_rico.desde_plano(texto)
    if listas:
        doc = _con_listas(doc)
    for b in doc:
        if b["t"] == "p":
            b["c"] = _con_marcas(b["c"])
        elif b["t"] == "lista":
            b["items"] = [_con_marcas(c) for c in b["items"]]
        elif b["t"] == "tabla":
            b["filas"] = [[_con_marcas(c) for c in fila] for fila in b["filas"]]
    doc = texto_rico.validar(doc)
    return doc if doc and texto_rico.tiene_formato(doc) else None


def texto_y_rico(texto: str) -> Tuple[str, Optional[texto_rico.Doc]]:
    """(el texto como se lee, su formato o None) de un campo corto que escribió la IA con código o negritas."""
    doc = de_la_ia(texto, listas=False)
    return (texto_rico.plano(doc), doc) if doc else (sin_marcas(texto), None)


def filas_en_texto(filas: List[List[str]], encabezado: bool = True) -> List[str]:
    """Las filas de una tabla como renglones «| a | b |» (una barra dentro de una celda va como «\\|»)."""
    lineas = ["| " + " | ".join(_junto(c).replace("\\|", "|").replace("|", "\\|") for c in f) + " |" for f in filas]
    if encabezado and filas:
        lineas.insert(1, "|" + " --- |" * len(filas[0]))
    return lineas


def a_la_ia(texto: Any, doc: Optional[texto_rico.Doc]) -> str:
    """Lo contrario de `de_la_ia`: un campo del editor escrito con las marcas que Cato entiende y sabe devolver."""
    if not doc:
        return str(texto or "")

    def linea(tramos: List[Dict[str, Any]]) -> str:
        out = ""
        for t in tramos:
            x, m = texto_rico.plano([{"t": "p", "c": [t]}]), t.get("m") or ()
            marca = "`" if "code" in m else "**" if "b" in m else ""
            out += f"{marca}{x}{marca}" if marca and x.strip() == x and marca[0] not in x else x
        return out

    partes: List[str] = []
    for b in doc:
        if b["t"] == "p":
            partes.append(linea(b["c"]))
        elif b["t"] == "codigo":
            partes += ["```", b["x"], "```"]
        elif b["t"] == "lista":
            partes += [(f"{k}. " if b.get("num") else "- ") + linea(it) for k, it in enumerate(b["items"], 1)]
        else:
            partes += filas_en_texto([[linea(c) for c in f] for f in b["filas"]], bool(b.get("enc")))
    return "\n".join(partes)


def aplicar_a_la_ia(preguntas: List[Dict[str, Any]], clave: Optional[Dict[Any, Dict[str, Any]]] = None) -> int:
    """Las marcas que escribió Cato quedan como formato, y la clave se pone al día con los textos ya limpios: si no, una
    opción escrita `x == 10` dejaba de coincidir con su respuesta. Devuelve cuántas preguntas cambiaron."""
    n = 0
    for q in preguntas:
        data, puesto = q.get("data"), False
        if not isinstance(data, dict):
            continue
        r = (clave or {}).get(q.get("num"))
        r = r if isinstance(r, dict) else {}
        tipo = q.get("type")
        if tipo == "cloze" and isinstance(data.get("text"), str):
            # Las opciones de un espacio van en una lista desplegable: sin formato. Lo demás del texto, sí.
            data["text"] = _HUECO.sub(lambda m: sin_marcas(m.group(0)), data["text"])
            if isinstance(r.get("answer"), str):
                r["answer"] = sin_marcas(r["answer"])
            for h in r.get("huecos") or []:
                if isinstance(h, dict) and isinstance(h.get("options"), list):
                    h["options"] = [sin_marcas(o) if isinstance(o, str) else o for o in h["options"]]
        elif tipo in ("shortanswer", "numerical") and isinstance(r.get("answer"), str):
            r["answer"] = sin_marcas(r["answer"])
        elif tipo == "matching" and isinstance(data.get("col_b"), dict):
            data["col_b"] = {k: sin_marcas(v) if isinstance(v, str) else v for k, v in data["col_b"].items()}
        letras = sorted(data["options"]) if isinstance(data.get("options"), dict) else []
        correctas = [letras[i] for i in r.get("correct_idx") or [] if isinstance(i, int) and 0 <= i < len(letras)]

        sitios = [(data, campo, campo, None) for campo in texto_rico.CAMPOS]
        for grupo in texto_rico.CAMPOS_POR_CLAVE:
            if isinstance(data.get(grupo), dict):
                sitios += [(data[grupo], k, grupo, str(k)) for k in list(data[grupo])]
        for contenedor, k, campo, sub in sitios:
            texto = contenedor.get(k)
            if not isinstance(texto, str) or not _PUEDE_LLEVAR_FORMATO.search(texto):
                continue
            doc = de_la_ia(texto, listas=sub is None)
            if doc is None:
                limpio = sin_marcas(texto)          # marcas que no dieron formato (una frase entera en negrita)
                if limpio != texto:
                    contenedor[k], puesto = limpio, True
                continue
            contenedor[k] = texto_rico.plano(doc).strip("\n")
            rico = data.setdefault("rico", {})
            if sub is None:
                rico[campo] = doc
            else:
                rico.setdefault(campo, {})[sub] = doc
            puesto = True
        if tipo == "multichoice" and correctas and puesto:
            r["answer"] = " | ".join(str(data["options"][L]) for L in correctas)
        n += puesto
    return n
