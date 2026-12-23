"""
columnas_pdf.py — Leer un PDF en el orden en que lo lee una persona (3.29).

pdfplumber agrupa las letras por ALTURA: en una hoja a dos columnas cada renglón salía con un pedazo de la pregunta 2 y
otro de la 7, y las preguntas llegaban mezcladas a la IA. Aquí, sin IA:

  · `limpiar_letras(page)`: quita las letras dibujadas dos o tres veces casi en el mismo sitio (así fingen la negrita
    algunos programas: «JJúúppiitteerr») y pone los espacios que el PDF no trae (LaTeX separa las palabras moviendo el
    lápiz, sin escribir un espacio: «¿Cuáleselplaneta…»).
  · `zonas_de_lectura(page)`: la hoja en trozos, en orden de lectura. Una hoja normal es UN trozo (la misma página, así
    que todo lo que ya se leía bien sale idéntico); con columnas, cada columna es un recorte de pdfplumber, que conserva
    las coordenadas de la hoja.

Partir de más sería peor que no partir: las opciones en dos columnas («a) … b) …» y debajo «c) … d) …») y las dos
columnas de un emparejamiento se leen por renglones. Por eso una franja vertical libre NO basta: hace falta una prueba de
que a cada lado hay preguntas completas (`_son_columnas`).
"""

import re
import unicodedata
from collections import defaultdict
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from patrones import simbolo_de_fuente

MAX_LETRAS = 20_000            # por encima (un plano, un PDF armado a propósito) no se buscan columnas
MAX_TROZOS = 1_500
MAX_COLUMNAS_CANDIDATAS = 24
MIN_RENGLONES = 3              # por lado
_SEPARACION = 5.0              # puntos libres, como mínimo, a la izquierda de una columna

_NUMERO = re.compile(r"^\s*(?:pregunta\s*)?(\d{1,3})\s*(?:[.)\-:°º]+)(?!\d)", re.IGNORECASE)
_LETRA = re.compile(r"^\s*(?:[(\[]\s*)?([A-Ha-h])\s*[.)\]\-:](?!\w)")
_COLUMNA_AB = re.compile(r"\bcolumna\s*(?:[ab12]|izquierda|derecha|i{1,2})\b", re.IGNORECASE)

Caja = Tuple[float, float, float, float]


class Trozo(NamedTuple):
    """Palabras seguidas de un mismo renglón, sin un hueco grande en medio."""
    x0: float
    x1: float
    top: float
    bottom: float
    texto: str


# ── Las letras ─────────────────────────────────────────────────────────────

def _derecha(c: dict) -> bool:
    return bool(c.get("upright", True)) and bool(str(c.get("text", "")).strip())


def _quitar_repetidas(chars: List[dict]) -> None:
    """Quita las letras dibujadas otra vez encima (o a menos de una décima de su tamaño)."""
    vistas: Dict[tuple, List[dict]] = defaultdict(list)
    sobran = set()
    corridas: List[dict] = []
    for i, c in enumerate(chars):
        if not _derecha(c):
            continue
        tam = float(c.get("size") or 0) or 10.0
        lado = max(1.0, 0.12 * tam)
        kx, ky = int(c["x0"] // lado), int(c["top"] // lado)
        igual = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for o in vistas.get((c["text"], kx + dx, ky + dy), ()):
                    if abs(o["x0"] - c["x0"]) <= 0.12 * tam and abs(o["top"] - c["top"]) <= 0.12 * tam \
                            and abs(float(o.get("size") or 0) - float(c.get("size") or 0)) < 0.2:
                        igual = o
                        break
                if igual:
                    break
            if igual:
                break
        if igual is None:
            vistas[(c["text"], kx, ky)].append(c)
            continue
        sobran.add(i)
        if abs(igual["x0"] - c["x0"]) > 0.05 or abs(igual["top"] - c["top"]) > 0.05:
            corridas.append(igual)
    if not sobran:
        return
    # Dibujada dos veces y un poco corrida = negrita fingida: es la marca de la respuesta. Si casi todo el texto va así
    # (una sombra, un controlador de impresora), no marca nada.
    if len({id(c) for c in corridas}) < 0.5 * max(1, len(chars) - len(sobran)):
        for c in corridas:
            if "bold" not in str(c.get("fontname", "")).lower():
                c["fontname"] = f"{c.get('fontname', '')}-Bold"
    chars[:] = [c for i, c in enumerate(chars) if i not in sobran]


def _poner_espacios(chars: List[dict]) -> None:
    """Pone un espacio donde el PDF solo dejó el hueco. Solo si la página no trae (casi) ninguno."""
    visibles = [c for c in chars if _derecha(c)]
    espacios = sum(1 for c in chars if str(c.get("text", "")).isspace())
    if len(visibles) < 20 or espacios >= 0.04 * len(visibles):
        return
    nuevos: List[dict] = []
    renglones: Dict[int, List[dict]] = defaultdict(list)
    for c in visibles:
        renglones[round(float(c["bottom"]))].append(c)
    for letras in renglones.values():
        letras.sort(key=lambda c: c["x0"])
        for a, b in zip(letras, letras[1:]):
            tam = min(float(a.get("size") or 10), float(b.get("size") or 10))
            hueco = b["x0"] - a["x1"]
            if 0.16 * tam < hueco <= 3.0:          # con más de 3 pt pdfplumber ya las separa
                nuevos.append({**a, "text": " ", "x0": a["x1"], "x1": b["x0"], "width": hueco, "_puesto": True})
    chars.extend(nuevos)


# LaTeX sin fuentes T1 dibuja «á» como dos letras: la tilde suelta y una «a» («inform´atica», «fotos´ıntesis»).
_TILDES = {"´": "\u0301", "\u02ca": "\u0301", "`": "\u0300", "¨": "\u0308", "˜": "\u0303", "ˆ": "\u0302", "¸": "\u0327",
           "\u0301": "\u0301", "\u0300": "\u0300", "\u0308": "\u0308", "\u0303": "\u0303", "\u0302": "\u0302", "\u0327": "\u0327"}
_INVISIBLES = {"\u200b", "\u200c", "\u200e", "\u200f", "\u2060", "\ufeff", "\x00"}


def _juntar_tildes(chars: List[dict]) -> None:
    """Pone cada tilde suelta en la letra sobre la que está dibujada, y quita los caracteres invisibles."""
    sobran = set()
    tildes = [i for i, c in enumerate(chars) if c.get("text") in _TILDES and c.get("upright", True)]
    if tildes and len(tildes) < 3_000:
        for i in tildes:
            t = chars[i]
            centro = (t["x0"] + t["x1"]) / 2
            for j in (i + 1, i - 1, i + 2, i - 2):
                if not 0 <= j < len(chars) or j in sobran:
                    continue
                c = chars[j]
                letra = {"ı": "i", "ȷ": "j"}.get(c.get("text"), c.get("text") or "")
                if len(letra) != 1 or not letra.isalpha() or not c["x0"] - 0.5 <= centro <= c["x1"] + 0.5 \
                        or abs(c["bottom"] - t["bottom"]) > 0.5 * float(c.get("size") or 10):
                    continue
                junta = unicodedata.normalize("NFC", letra + _TILDES[t["text"]])
                if len(junta) == 1:
                    c["text"] = junta
                    sobran.add(i)
                    break
    for i, c in enumerate(chars):
        if c.get("text") in _INVISIBLES:
            sobran.add(i)
        elif c.get("text") == "\u00ad":          # el guion con que se partió una palabra al final del renglón
            c["text"] = "-"
    if sobran:
        chars[:] = [c for i, c in enumerate(chars) if i not in sobran]


def sin_descifrar(chars: Sequence[dict]) -> int:
    """Cuántas letras no dicen qué son: la fuente del PDF no trae su tabla («(cid:83)») o son códigos privados."""
    n = 0
    for c in chars:
        t = str(c.get("text", ""))
        if t.startswith("(cid:") or t == "\ufffd" or "\ue000" <= t[:1] <= "\uefff":
            n += 1
    return n


def _traducir_simbolos(chars: List[dict]) -> None:
    """Las casillas y los chulos de Wingdings y parecidas, con el símbolo que se ve («þ» → ☑)."""
    fuentes: Dict[str, bool] = {}
    for c in chars:
        fuente = str(c.get("fontname", ""))
        if fuente not in fuentes:
            fuentes[fuente] = simbolo_de_fuente(fuente, 0) is not None
        texto = str(c.get("text", ""))
        if fuentes[fuente] and len(texto) == 1 and not texto.isspace() and (ord(texto) < 0x100 or 0xF000 <= ord(texto) < 0xF100):
            c["text"] = simbolo_de_fuente(fuente, ord(texto)) or "•"


def limpiar_letras(page) -> None:
    """Deja `page.chars` con una sola copia de cada letra y con sus espacios. Se puede llamar más de una vez."""
    chars = page.chars
    if not chars or len(chars) > 3 * MAX_LETRAS or chars[0].get("_limpia"):
        return
    _traducir_simbolos(chars)
    ilegibles = sin_descifrar(chars)
    if ilegibles > 20 and ilegibles > 0.2 * sum(1 for c in chars if str(c.get("text", "")).strip()):
        page._ilegible = True
        chars.clear()                    # el texto de esta página no se puede leer: va a la IA como imagen
        return
    _juntar_tildes(chars)
    _quitar_repetidas(chars)
    _poner_espacios(chars)
    if chars:
        chars[0]["_limpia"] = True


# ── Las columnas ───────────────────────────────────────────────────────────

def _trozos(page) -> List[Trozo]:
    palabras = [w for w in page.extract_words(extra_attrs=["upright"]) if w.get("upright", True)]
    palabras.sort(key=lambda w: (w["top"], w["x0"]))
    renglones: List[List[dict]] = []
    for w in palabras:
        if renglones and w["top"] - renglones[-1][0]["top"] <= 3:
            renglones[-1].append(w)
        else:
            renglones.append([w])
    out: List[Trozo] = []
    for r in renglones:
        r.sort(key=lambda w: w["x0"])
        actual: List[dict] = []
        for w in r:
            alto = max(4.0, w["bottom"] - w["top"])
            if actual and w["x0"] - actual[-1]["x1"] > 0.85 * alto:
                out.append(_trozo(actual))
                actual = []
            actual.append(w)
        out.append(_trozo(actual))
    return out


def _trozo(ws: List[dict]) -> Trozo:
    return Trozo(ws[0]["x0"], max(w["x1"] for w in ws), min(w["top"] for w in ws), max(w["bottom"] for w in ws),
                 " ".join(w["text"] for w in ws))


def _en_columnas(trozos: Sequence[Trozo]) -> List[List[Trozo]]:
    """Los trozos agrupados por dónde empiezan (cada grupo, de arriba abajo)."""
    grupos: List[List[Trozo]] = []
    for t in sorted(trozos, key=lambda t: t.x0):
        if grupos and t.x0 - grupos[-1][-1].x0 <= 12:
            grupos[-1].append(t)
        else:
            grupos.append([t])
    return [sorted(g, key=lambda t: t.top) for g in grupos]


def _numeros(trozos: Sequence[Trozo]) -> List[Tuple[int, float]]:
    """(número, altura) de los trozos numerados, leídos columna por columna."""
    numerados = [t for t in trozos if _NUMERO.match(t.texto)]
    return [(int(_NUMERO.match(t.texto).group(1)), t.top) for g in _en_columnas(numerados) for t in g]


def _crece(numeros: Sequence[int]) -> bool:
    return all(a < b for a, b in zip(numeros, numeros[1:]))


def _listas_abc(trozos: Sequence[Trozo]) -> int:
    """Cuántas listas «a) b) c)» completas hay, una opción debajo de la otra."""
    total = 0
    for g in _en_columnas([t for t in trozos if _LETRA.match(t.texto)]):
        letras = "".join(_LETRA.match(t.texto).group(1).lower() for t in g)
        total += letras.count("abc")
    return total


def _parrafos(trozos: Sequence[Trozo]) -> Tuple[List[float], int]:
    """(alturas donde empieza un párrafo, renglones que siguen en el de abajo) de un lado de la hoja."""
    ts = sorted(trozos, key=lambda t: (t.top, t.x0))
    borde = max(t.x1 for t in ts)
    ancho = borde - min(t.x0 for t in ts)
    inicios, seguidos, sigue = [], 0, False
    for k, t in enumerate(ts):
        rotulado = bool(_NUMERO.match(t.texto) or _LETRA.match(t.texto))
        if not sigue or rotulado:
            inicios.append(t.top)
        siguiente = ts[k + 1] if k + 1 < len(ts) else None
        sigue = bool(siguiente and t.x1 >= borde - 0.2 * ancho and siguiente.top - t.bottom < 0.8 * (t.bottom - t.top)
                     and not _NUMERO.match(siguiente.texto) and not _LETRA.match(siguiente.texto))
        seguidos += sigue
    return inicios, seguidos


def _filas_de_tabla(izq: Sequence[Trozo], der: Sequence[Trozo]) -> bool:
    """¿Los espacios entre párrafos de un lado caen donde el otro lado también está en blanco? Entonces son las filas de
    una tabla sin líneas (con las celdas centradas, sus textos no empiezan a la misma altura)."""
    def huecos(lado: Sequence[Trozo]) -> List[float]:
        ts = sorted(lado, key=lambda t: t.top)
        saltos = [(b.top - a.bottom, (a.bottom + b.top) / 2) for a, b in zip(ts, ts[1:]) if b.top - a.top > 3]
        normal = min((s for s, _ in saltos), default=0)
        return [y for s, y in saltos if s > normal + 2]
    menos = min(huecos(izq), huecos(der), key=len)
    if len(menos) < 3:
        return False
    libres = sum(1 for y in menos if not any(t.top + 1 < y < t.bottom - 1 for t in (*izq, *der)))
    return libres >= 0.75 * len(menos)


def _titulo_partido(titulos: Sequence[Trozo]) -> bool:
    """¿Hay un «Columna A» sin su «Columna B» en el mismo renglón de este lado?"""
    return any(len(_COLUMNA_AB.findall(t.texto)) < 2 and not any(o is not t and abs(o.top - t.top) <= 6 for o in titulos)
               for t in titulos)


def _son_columnas(izq: Sequence[Trozo], der: Sequence[Trozo]) -> Optional[str]:
    """¿A cada lado hay preguntas completas? «columnas» (se lee primero toda la izquierda), «filas» (1 y 2 arriba, 3 y 4
    debajo) o None (son dos partes de lo mismo: opciones, un emparejamiento, una tabla)."""
    if min(len(izq), len(der)) < 2:
        return None
    # Los dos lados tienen que convivir a la misma altura.
    comun = min(max(t.bottom for t in izq), max(t.bottom for t in der)) - max(min(t.top for t in izq), min(t.top for t in der))
    if comun < 2 * (izq[0].bottom - izq[0].top):
        return None
    # «Columna A» a un lado y «Columna B» al otro, en el mismo renglón: son las dos mitades de un emparejamiento. (Uno
    # entero, con sus dos títulos en la misma columna de la hoja, no impide leer la hoja a columnas.)
    titulos = [[t for t in lado if _COLUMNA_AB.search(t.texto)] for lado in (izq, der)]
    if any(abs(a.top - b.top) <= 6 for a in titulos[0] for b in titulos[1]) \
            or (bool(titulos[0]) != bool(titulos[1]) and _titulo_partido(titulos[0] or titulos[1])):
        return None
    # «a) …, b) …» a la izquierda y «c) …, d) …» a la derecha: la lista sigue en la otra columna (la última pregunta de
    # una hoja a columnas, o las opciones repartidas de arriba abajo).
    li = "".join(_LETRA.match(t.texto).group(1).lower() for g in _en_columnas(izq) for t in g if _LETRA.match(t.texto))
    ld = "".join(_LETRA.match(t.texto).group(1).lower() for g in _en_columnas(der) for t in g if _LETRA.match(t.texto))
    if li and len(ld) >= 2 and li + ld in "abcdefgh" and li[0] == "a":
        return "columnas"
    if min(len(izq), len(der)) < MIN_RENGLONES:
        return None
    ni, nd = _numeros(izq), _numeros(der)
    vi, vd = [n for n, _ in ni], [n for n, _ in nd]
    if vi and vd and _crece(vi) and _crece(vd):
        if vi[-1] < vd[0] and len(vi) + len(vd) >= 3:
            return "columnas"
        if len(vi) >= 2 and len(vd) in (len(vi), len(vi) - 1) and all(a < b for a, b in zip(vi, vd)) \
                and all(b < a for b, a in zip(vd, vi[1:])) and all(abs(a - b) <= 4 for (_, a), (_, b) in zip(ni, nd)):
            return "filas"
    if _listas_abc(izq) and _listas_abc(der):
        return "columnas"
    letras_der = [t for t in der if _LETRA.match(t.texto)]
    letras_izq = [t for t in izq if _LETRA.match(t.texto)]
    if letras_izq or letras_der:
        return None                                # opciones repartidas en dos columnas, o la columna B de un pareo
    # Texto corrido a los dos lados: los párrafos de una columna no empiezan a la altura de los de la otra (en una tabla
    # sin líneas o en un emparejamiento, sí).
    pi, si = _parrafos(izq)
    pd, sd = _parrafos(der)
    if si < 3 or sd < 3 or min(len(pi), len(pd)) < 2:
        return None
    if _filas_de_tabla(izq, der):
        return None
    menos, mas = sorted((pi, pd), key=len)
    parejos = sum(1 for a in menos if any(abs(a - b) <= 3 for b in mas))
    return "columnas" if parejos < 0.6 * len(menos) else None


def _sin_bordes(trozos: List[Trozo]) -> Tuple[float, float]:
    """(desde, hasta): sin los renglones sueltos de arriba o de abajo (encabezado, pie, «Nombre: … Fecha: …»)."""
    ts = sorted(trozos, key=lambda t: t.top)
    altos = sorted(t.bottom - t.top for t in ts)
    alto = altos[len(altos) // 2]
    desde, hasta = ts[0].top, max(t.bottom for t in ts)
    fin = ts[0].bottom
    for k, t in enumerate(ts[1:7], 1):
        if t.top - fin > 1.6 * alto and k <= 6:
            desde = t.top
        fin = max(fin, t.bottom)
    inicio = ts[-1].top
    for t in reversed(ts[max(0, len(ts) - 7):-1]):
        if inicio - t.bottom > 1.6 * alto:
            hasta = t.bottom
        inicio = min(inicio, t.top)
    return (desde, hasta) if hasta > desde else (ts[0].top, max(t.bottom for t in ts))


def _mejor_corte(trozos: List[Trozo], obstaculos: List[Caja]) -> Optional[Tuple[float, List[Tuple[float, float, str]]]]:
    """(x, [(desde, hasta, forma)]): la vertical que separa más texto en columnas y las franjas de la hoja donde lo hace."""
    izquierda, derecha = min(t.x0 for t in trozos), max(t.x1 for t in trozos)
    ancho = derecha - izquierda
    cuantos: Dict[int, int] = defaultdict(int)
    for t in trozos:
        if izquierda + 0.15 * ancho < t.x0 < izquierda + 0.85 * ancho:
            cuantos[round(t.x0)] += 1
    candidatas = sorted(cuantos, key=lambda x: (-cuantos[x], x))[:MAX_COLUMNAS_CANDIDATAS]
    mejor, puntaje = None, 0
    for cx in sorted(candidatas):
        x = cx - 1.0
        cruzan = [(t.top, t.bottom) for t in trozos if t.x0 < x and t.x1 > x - _SEPARACION]
        cruzan += [(o[1], o[3]) for o in obstaculos if o[0] < x - 2 and o[2] > x + 2]
        cruzan.sort()
        franjas, y = [], min(t.top for t in trozos) - 1
        for a, b in cruzan:
            if a > y:
                franjas.append((y, a))
            y = max(y, b)
        franjas.append((y, max(t.bottom for t in trozos) + 1))
        elegidas, suma = [], 0
        for a, b in franjas:
            dentro = [t for t in trozos if a <= (t.top + t.bottom) / 2 <= b]
            if len(dentro) < 4:
                continue
            a2, b2 = _sin_bordes(dentro)
            dentro = [t for t in dentro if a2 <= (t.top + t.bottom) / 2 <= b2]
            izq, der = [t for t in dentro if t.x1 <= x], [t for t in dentro if t.x0 >= x]
            forma = _son_columnas(izq, der)
            if forma:
                elegidas.append((a2, b2, forma))
                suma += len(dentro)
        if suma > puntaje:
            mejor, puntaje = (x - _SEPARACION / 2, elegidas), suma
    return mejor


def _en_caja(trozos: Sequence[Trozo], c: Caja) -> List[Trozo]:
    return [t for t in trozos if c[0] <= (t.x0 + t.x1) / 2 <= c[2] and c[1] <= (t.top + t.bottom) / 2 <= c[3]]


def _partir(trozos: List[Trozo], obstaculos: List[Caja], caja: Caja, nivel: int = 0) -> List[Caja]:
    """La caja en trozos, en orden de lectura."""
    if nivel >= 6 or len(trozos) < 4:
        return [caja]
    corte = _mejor_corte(trozos, obstaculos)
    if corte is None:
        return [caja]
    x, franjas = corte
    x0, top, x1, bottom = caja

    def medio(y: float, hacia_arriba: bool) -> float:
        """El límite de una franja, a mitad del blanco que la separa de lo de al lado."""
        if hacia_arriba:
            vecinos = [t.bottom for t in trozos if (t.top + t.bottom) / 2 < y]
            return max(top, (max(vecinos) + y) / 2) if vecinos else top
        vecinos = [t.top for t in trozos if (t.top + t.bottom) / 2 > y]
        return min(bottom, (min(vecinos) + y) / 2) if vecinos else bottom

    def de(c: Caja) -> List[Trozo]:
        return _en_caja(trozos, c)

    out: List[Caja] = []
    y = top
    for a, b, forma in franjas:
        a, b = max(y, medio(a, True)), medio(b, False)
        if b <= a:
            continue
        if a > y:
            c = (x0, y, x1, a)
            out += _partir(de(c), obstaculos, c, nivel + 1)
        cortes = [a]
        if forma == "filas":                       # 1 y 2 arriba, 3 y 4 debajo: cada fila de preguntas, aparte
            numerados = [alto for _, alto in _numeros([t for t in de((x0, a, x, b))])]
            cortes += [medio(alto, True) for alto in numerados[1:]]
        cortes.append(b)
        for u, v in zip(cortes, cortes[1:]):
            if v <= u:
                continue
            for c in ((x0, u, x, v), (x, u, x1, v)):
                propios = de(c)
                out += _partir(propios, obstaculos, c, nivel + 1) if propios else [c]
        y = b
    if y < bottom:
        c = (x0, y, x1, bottom)
        out += _partir(de(c), obstaculos, c, nivel + 1)
    return out


def _obstaculos(page) -> List[Caja]:
    """Lo que ocupa las dos columnas aunque no sea texto: una tabla de verdad o una imagen ancha."""
    area = float(page.width) * float(page.height) or 1.0
    cajas = [(im["x0"], im["top"], im["x1"], im["bottom"]) for im in page.images
             if im["width"] * im["height"] < 0.5 * area and im["height"] > 20]
    if len(page.lines) + len(page.rects) <= 2_000:
        try:
            for t in page.find_tables():
                filas = t.rows
                if len(filas) >= 2 and max(len([c for c in f.cells if c]) for f in filas) >= 2:
                    cajas.append(tuple(t.bbox))
        except Exception:  # noqa: BLE001 — una tabla rara no impide leer la página
            pass
    return cajas


def _rotulo(t: Trozo) -> bool:
    return bool(_NUMERO.match(t.texto) or _LETRA.match(t.texto))


def _filas_de_opciones(trozos: Sequence[Trozo], obstaculos: Sequence[Caja], caja: Caja) -> List[Caja]:
    """Opciones (o parejas) una al lado de la otra que siguen en el renglón de abajo:

        a) El precio sube cuando la demanda      b) El precio baja siempre que
        aumenta y la oferta se mantiene          aumenta la demanda

    Por renglones salía «…la demanda b) El precio baja siempre que / aumenta y la oferta…». Cada una se lee entera. Si
    ninguna sigue abajo no se toca nada: el renglón ya se lee bien."""
    filas: List[List[Trozo]] = []
    for t in sorted(trozos, key=lambda t: (t.top, t.x0)):
        if filas and t.top - filas[-1][0].top <= 3:
            filas[-1].append(t)
        else:
            filas.append([t])
    for f in filas:
        f.sort(key=lambda t: t.x0)
    x0, top, x1, bottom = caja
    out: List[Caja] = []
    y, k = top, 0
    while k < len(filas):
        f = filas[k]
        k += 1
        if len(f) < 2 or not all(_rotulo(t) for t in f) or any(o[1] <= f[0].top <= o[3] for o in obstaculos):
            continue
        ultimos = list(f)                       # el último renglón leído de cada opción
        limites = [t.x0 for t in f[1:]] + [x1]
        fin = k
        while fin < len(filas):
            sigue = filas[fin]
            if any(_rotulo(t) for t in sigue) or sigue[0].top - max(t.bottom for t in filas[fin - 1]) > sigue[0].bottom - sigue[0].top:
                break
            nuevos = list(ultimos)
            for t in sigue:
                j = max((i for i, r in enumerate(f) if t.x0 >= r.x0 - 1.5), default=None)
                if j is None or t.x1 > limites[j] - 2:
                    break
                previo = ultimos[j]
                primera = t.texto.split(" ", 1)[0]
                letra = (t.x1 - t.x0) / max(1, len(t.texto))
                derecho = limites[j] if j < len(f) - 1 else max(u.x1 for u in trozos) + 4
                if previo is not filas[fin - 1][0] and previo not in filas[fin - 1]:
                    break                       # esa opción ya había terminado
                if previo.x1 + letra * (len(primera) + 1) < derecho - 3 * letra - 0.12 * (derecho - f[j].x0):
                    break                       # la palabra cabía arriba: no es la continuación
                nuevos[j] = t
            else:
                ultimos = nuevos
                fin += 1
                continue
            break
        if fin == k:
            continue
        arriba = (max((t.bottom for t in filas[k - 2]), default=top) + f[0].top) / 2 if k >= 2 else top
        abajo = (max(t.bottom for t in filas[fin - 1]) + filas[fin][0].top) / 2 if fin < len(filas) else bottom
        arriba = max(y, min(arriba, f[0].top))
        if arriba > y:
            out.append((x0, y, x1, arriba))
        cortes = [x0] + [t.x0 - 1.5 for t in f[1:]] + [x1]
        out += [(a, arriba, b, abajo) for a, b in zip(cortes, cortes[1:])]
        y, k = abajo, fin
    if not out:
        return [caja]
    if y < bottom:
        out.append((x0, y, x1, bottom))
    return out


def zonas_de_lectura(page, opciones: bool = True) -> list:
    """La página en trozos, en orden de lectura: [page] si se lee de corrido; con columnas, un recorte por columna.
    `opciones`: además, separa las opciones puestas una al lado de la otra que ocupan varios renglones."""
    try:
        if len(page.chars) > MAX_LETRAS:
            return [page]
        trozos = _trozos(page)
        if not 2 <= len(trozos) <= MAX_TROZOS:
            return [page]
        hoja = tuple(float(v) for v in page.bbox)
        # Un renglón que se sale del papel (una opción larga sin partir) también se lee.
        hoja = (min(hoja[0], *(t.x0 - 1 for t in trozos)), min(hoja[1], *(t.top - 1 for t in trozos)),
                max(hoja[2], *(t.x1 + 1 for t in trozos)), max(hoja[3], *(t.bottom + 1 for t in trozos)))
        columnas = _mejor_corte(trozos, []) is not None
        obstaculos = _obstaculos(page) if columnas or opciones and sum(map(_rotulo, trozos)) >= 2 else []
        cajas = _partir(trozos, obstaculos, hoja) if columnas else [hoja]
        if opciones:
            cajas = [n for c in cajas for n in _filas_de_opciones(_en_caja(trozos, c), obstaculos, c)]
        if len(cajas) < 2:
            return [page]
        zonas = [page.crop(c, strict=False) for c in cajas if c[2] - c[0] > 1 and c[3] - c[1] > 1]
        # Ninguna letra puede perderse al recortar: si falta alguna, la página se lee entera, como siempre.
        letras = sum(1 for c in page.chars if _derecha(c))
        en_zonas = sum(1 for z in zonas for c in z.chars if _derecha(c))
        return zonas if zonas and letras <= en_zonas <= letras * 1.02 + 5 else [page]
    except Exception:  # noqa: BLE001 — sin zonas, la página se lee como siempre
        return [page]
