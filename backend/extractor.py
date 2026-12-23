"""
extractor.py — Handles text extraction from uploaded files.
Supports .pdf (via pdfplumber) and .txt (direct UTF-8 read).
"""
import pdfplumber
import bisect
import codecs
import hashlib
import io
import logging
import math
import re
from collections import Counter
from typing import List, Optional
from PIL import Image

from columnas_pdf import limpiar_letras, sin_descifrar, zonas_de_lectura
from pdfium_cerrojo import CERROJO as CERROJO_PDFIUM

# pdfminer (debajo de pdfplumber) avisa "CropBox missing from /Page,
# defaulting to MediaBox" por cada página de cada lectura: es normal en PDFs
# exportados desde Word/Docs, usa el tamaño completo de la página (lo
# correcto) y no afecta la extracción. Como el PDF se recorre varias veces
# por examen, llenaba la consola con decenas de líneas iguales. Sus errores
# reales se siguen mostrando.
logging.getLogger("pdfminer").setLevel(logging.ERROR)
logger = logging.getLogger(__name__)

# Tope de páginas que se renderizan como imagen y se envían a Gemini. Un
# examen extremo con decenas de páginas con imágenes no debe disparar el
# costo/latencia sin límite — por encima de esto se ignoran las imágenes
# de las páginas restantes (el texto de esas páginas se sigue extrayendo
# normalmente, solo se pierde la lectura de código/color en imagen ahí).
MAX_IMAGE_PAGES = 15

# Límites para que un PDF enorme o armado a propósito no deje la app sin
# memoria ni CPU. Un examen real queda muy por debajo de todos.
MAX_PAGINAS = 150
# Píxeles por página renderizada (~12 MP = carta a 200 DPI con holgura).
# Una página gigante se renderiza a menos DPI en vez de ocupar cientos de MB.
MAX_PIXELES_RENDER = 12_000_000
# Objetos gráficos (líneas, rectángulos, anotaciones) y caracteres por
# página por encima de los cuales no se buscan marcas (color, subrayado,
# resaltado): esa página se lee con extract_text(), como sin marcas.
MAX_OBJETOS_MARCAS = 2_000
MAX_CARACTERES_MARCAS = 20_000


class DocumentoDemasiadoGrande(ValueError):
    pass


# ── Exponentes y subíndices escritos con formato (10⁶, H₂O) ─────────────────
# Al leer solo el texto, un exponente se perdía: en Word «10⁶» salía «106», y en un PDF el «6» saltaba a otro
# renglón. Se escriben con su carácter Unicode; si alguna letra no lo tiene, como «^(…)» o «_(…)».
_SUPERINDICES = {**dict(zip("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")), "−": "⁻", "–": "⁻",
                 **dict(zip("abcdefghijklmnoprstuvwxyz", "ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"))}
_SUBINDICES = {**dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")), "−": "₋", "–": "₋",
               **dict(zip("aehijklmnoprstuvx", "ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))}
MAX_LARGO_EXPONENTE = 24


def escribir_exponente(texto: str, arriba: bool) -> str:
    """`texto`, que en el documento iba como superíndice (`arriba`) o subíndice, escrito de forma que no se pierda."""
    nucleo = texto.strip()
    if not nucleo:
        return texto
    tabla = _SUPERINDICES if arriba else _SUBINDICES
    if all(c in tabla or c.isspace() for c in nucleo):
        escrito = "".join(tabla.get(c, c) for c in nucleo)
    elif nucleo in ("o", "a", "º", "ª", "°", "™", "®"):
        escrito = nucleo                                   # «1º», «2ª», marcas: ya se leen bien en línea
    else:
        escrito = f"{'^' if arriba else '_'}({nucleo})"
    inicio = texto.index(nucleo[0])
    return texto[:inicio] + escrito + texto[inicio + len(nucleo):]


def _linea_base(ch: dict) -> Optional[float]:
    """Altura de la línea sobre la que se escribió una letra (en el PDF, mayor = más arriba), o None si va girada.
    Sale del borde inferior de su caja (y0 = línea base + descendente, ~0,21 del tamaño) porque la matriz no
    incluye el desplazamiento con el que muchos programas suben o bajan un exponente."""
    if ch.get("y0") is None or not ch.get("upright", True):
        return None
    return float(ch["y0"]) + 0.21 * float(ch.get("size") or 0)


def juntar_exponentes(page) -> None:
    """Reescribe (en los caracteres ya leídos por pdfplumber) los superíndices y subíndices de la página y los
    deja en el renglón de la letra a la que acompañan. Un exponente es una letra claramente más pequeña que la
    que tiene pegada a la izquierda y desplazada hacia arriba o hacia abajo."""
    limpiar_letras(page)            # antes que nada: sin letras repetidas y con sus espacios
    chars = page.chars
    if not chars or len(chars) > 3 * MAX_CARACTERES_MARCAS or any("_exponente" in c for c in chars):
        return
    visibles = sorted((c for c in chars if str(c.get("text", "")).strip() and _linea_base(c) is not None),
                      key=lambda c: c["x0"])
    por_borde = sorted(visibles, key=lambda c: c["x1"])
    bordes = [c["x1"] for c in por_borde]
    grupos: List[tuple] = []                       # (letra base, arriba, [letras del exponente])
    de_grupo: dict = {}                            # id(letra) → su grupo
    for c in visibles:
        tam = float(c.get("size") or 0)
        if tam <= 0:
            continue
        # Las letras que terminan justo donde empieza esta (la más cercana primero).
        desde = bisect.bisect_left(bordes, c["x0"] - tam * 0.6)
        hasta = bisect.bisect_right(bordes, c["x0"] + tam * 0.5)
        vecinas = [v for v in por_borde[desde:hasta]
                   if v is not c and v["x0"] < c["x0"] and v["top"] < c["bottom"] and v["bottom"] > c["top"]]
        if not vecinas:
            continue
        v = max(vecinas, key=lambda v: v["x1"])
        grupo = de_grupo.get(id(v))
        if grupo and abs(float(v["size"]) - tam) < 0.5 and abs(_linea_base(v) - _linea_base(c)) < 0.6:
            grupo[2].append(c)                     # sigue el mismo exponente («10» en 2¹⁰)
            de_grupo[id(c)] = grupo
            continue
        base = grupo[0] if grupo else v            # tras un exponente puede venir un subíndice de la misma letra
        grande = float(base.get("size") or 0)
        if not grande or not 0.4 <= tam / grande <= 0.86 or c["x0"] - v["x1"] > grande * 0.25:
            continue
        salto = _linea_base(c) - _linea_base(base)             # en el PDF, hacia arriba es positivo
        if 0.2 * grande <= salto <= 0.75 * grande:
            arriba = True
        elif -0.6 * grande <= salto <= -0.08 * grande:
            arriba = False
        else:
            continue
        nuevo = (base, arriba, [c])
        grupos.append(nuevo)
        de_grupo[id(c)] = nuevo
    for base, arriba, letras in grupos:
        if len(letras) > MAX_LARGO_EXPONENTE:
            continue
        original = "".join(c["text"] for c in letras)
        escrito = escribir_exponente(original, arriba)
        if len(escrito) == len(original):
            for c, nueva in zip(letras, escrito):
                c["text"] = nueva
        else:                                       # «^(…)»: la marca va con la primera y la última letra
            letras[0]["text"] = ("^(" if arriba else "_(") + letras[0]["text"]
            letras[-1]["text"] += ")"
        for c in letras:
            c["_exponente"] = True
            for k in ("top", "bottom", "doctop"):
                c[k] = base[k]


def texto_de_pagina(page) -> str:
    """El texto de la página en orden de lectura (columna por columna), con los exponentes en su sitio."""
    juntar_exponentes(page)
    textos = [z.extract_text() or "" for z in zonas_de_lectura(page)]
    return "\n".join(t for t in textos if t.strip()) if len(textos) > 1 else textos[0]


def comprobar_paginas(file_bytes: bytes) -> None:
    """Rechaza un PDF con más páginas que MAX_PAGINAS antes de procesarlo."""
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        if len(pdf.pages) > MAX_PAGINAS:
            raise DocumentoDemasiadoGrande(
                f"El PDF tiene {len(pdf.pages)} páginas; el máximo es {MAX_PAGINAS}. "
                "Divide el documento en partes más pequeñas."
            )


def _render(page, dpi: int = 200) -> Image.Image:
    """Renderiza una página a `dpi`, o a menos si pasaría de MAX_PIXELES_RENDER."""
    ancho, alto = float(page.width), float(page.height)
    if ancho <= 0 or alto <= 0:
        raise ValueError("Página del PDF con tamaño inválido.")
    escala = dpi / 72
    if ancho * alto * escala * escala > MAX_PIXELES_RENDER:
        dpi = max(1, int(72 * (MAX_PIXELES_RENDER / (ancho * alto)) ** 0.5))
    with CERROJO_PDFIUM:        # PDFium no es segura entre hilos (ver pdfium_cerrojo.py)
        return page.to_image(resolution=dpi).original


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract all text from a PDF file given its raw bytes."""
    full_text = ""
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            text = texto_de_pagina(page)
            if text:
                full_text += text + "\n"
            _liberar(page)
    return full_text


def extract_pages_text(file_bytes: bytes) -> List[str]:
    """Texto de cada página por separado (mismo extract_text que el resto)."""
    textos: List[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            textos.append(texto_de_pagina(page))
            _liberar(page)
    return textos


def join_pages_with_markers(pages: List[str]) -> str:
    """
    Une el texto de las páginas con una marca "[Página N]" antes de cada
    una. El modo JSON la usa para que el modelo pueda decir de qué página
    viene cada pregunta (campo "pagina"), dato que el formato de texto
    perdía por completo al concatenar todo.
    """
    return "\n\n".join(f"[Página {i}]\n{t}" for i, t in enumerate(pages, start=1) if t.strip())


# Fuentes de ecuaciones: Cambria Math (Word), Computer Modern/AMS (LaTeX),
# STIX y Euclid. "Symbol" no: Word la usa para las viñetas.
_FUENTE_FORMULA = re.compile(r"Math|CMMI|CMSY|CMEX|MSAM|MSBM|STIX|Euclid", re.IGNORECASE)


def pagina_con_formulas(page, minimo: int = 3) -> bool:
    """¿La página tiene al menos `minimo` caracteres en una fuente de fórmulas?"""
    n = 0
    for ch in page.chars:
        if _FUENTE_FORMULA.search(str(ch.get("fontname", ""))):
            n += 1
            if n >= minimo:
                return True
    return False


def _liberar(page) -> None:
    """Suelta los objetos que pdfplumber guardó de una página ya leída
    (caracteres, rectángulos, imágenes…): sin esto, un PDF de 150 páginas
    los tenía todos en memoria hasta cerrarse. Si se vuelve a pedir algo de
    la página, se recalcula."""
    try:
        page.close()
    except Exception:  # noqa: BLE001 — versiones de pdfplumber sin close()
        pass


def huella_imagen(im: dict) -> str:
    """Identifica el CONTENIDO de una imagen incrustada (hash de sus datos
    sin decodificar), para distinguir dos capturas distintas colocadas en
    el mismo lugar y con el mismo tamaño de páginas diferentes."""
    datos = getattr(im.get("stream"), "rawdata", None)
    if isinstance(datos, (bytes, bytearray)) and datos:
        return hashlib.blake2b(bytes(datos), digest_size=12).hexdigest()
    return f"{im.get('name')}|{im.get('srcsize')}"


def clave_imagen(im: dict) -> tuple:
    """Posición, tamaño y contenido: dos imágenes con la misma clave en
    varias páginas son un logo o encabezado repetido."""
    return (round(im["x0"]), round(im["top"]), round(im["width"]), round(im["height"]), huella_imagen(im))


def imagen_diminuta(im: dict) -> bool:
    """Viñeta o ícono: no es contenido del examen."""
    return im["width"] < 40 or im["height"] < 20


def _es_pagina_completa(page, im: dict) -> bool:
    return im["width"] > page.width * 0.85 and im["height"] > page.height * 0.85


# Comienzo de una pregunta o de algo que la anuncia: lo que va DESPUÉS ya es contenido del examen.
_INICIO_DE_CONTENIDO = re.compile(r"(?m)^[^\S\n]*(?:pregunta\s*)?\d{1,3}\s*[.):-]\s*\S|\?|\b(?:imagen|figura|gr[aá]fic[oa]|diagrama)\b",
                                  re.I)


PRIMERA_PREGUNTA = re.compile(r"^[ \t]{0,8}(?:pregunta[ \t]{0,2})?\d{1,3}[ \t]?[.)\-:]", re.IGNORECASE | re.MULTILINE)


def imagen_de_membrete(page, im: dict, n_pagina: int) -> bool:
    """El logo de la institución o de la facultad en el encabezado de la PRIMERA página: no es contenido del
    examen. Antes, un PDF cuya única imagen eran los dos logos de la universidad mostraba el aviso de imágenes y
    mandaba la hoja a la IA como imagen (caso del usuario, 5-dic-2026). Tiene que estar arriba (en el primer
    cuarto de la hoja), ser pequeño, y no tener encima ninguna pregunta ni nada que hable de una imagen."""
    if n_pagina != 0:
        return False
    try:
        alto, ancho = float(page.height), float(page.width)
        if im["bottom"] > alto * 0.25 or im["height"] > alto * 0.15 or im["width"] > ancho * 0.45:
            return False
        encima = page.within_bbox((0, 0, ancho, max(1.0, min(alto, float(im["top"]))))).extract_text() or ""
        if not encima.strip():
            # Sin nada encima y con la pregunta numerada justo debajo: es la figura de esa pregunta, no un logo.
            debajo = page.within_bbox((max(0, im["x0"] - 30), im["bottom"], min(ancho, im["x1"] + 30), alto)).extract_text() or ""
            al_lado = page.within_bbox((0, max(0, im["top"]), ancho, im["bottom"])).extract_text() or ""
            if PRIMERA_PREGUNTA.match(debajo) and (not al_lado.strip() or PRIMERA_PREGUNTA.search(al_lado)):
                return False
    except Exception:  # noqa: BLE001 — sin poder medirla, cuenta como imagen del examen (lo de siempre)
        return False
    return not _INICIO_DE_CONTENIDO.search(encima)


def imagenes_utiles(page, n_pagina: int) -> list:
    """Las imágenes de la página que pueden ser contenido: ni viñetas ni el membrete."""
    return [im for im in page.images if not imagen_diminuta(im) and not imagen_de_membrete(page, im, n_pagina)]


# Lo que el docente puso ENCIMA del PDF con un lector (texto, lápiz, un sello, un óvalo) o escribió en un formulario:
# no está en el texto de la página, solo se ve.
_ANOTACIONES_VISIBLES = {"freetext", "ink", "stamp", "circle", "square", "line", "polygon", "polyline"}
_COMUNES = {"de", "la", "el", "que", "en", "los", "las", "un", "una", "es", "y", "se", "del", "con", "por", "para", "al", "su",
            "the", "of", "and", "is", "in", "to", "a", "what", "which"}


def _con_anotaciones(page) -> bool:
    try:
        for a in page.annots or []:
            datos = a.get("data") or {}
            subtipo = str(datos.get("Subtype", "")).strip("/'").lower()
            if subtipo in _ANOTACIONES_VISIBLES or (subtipo == "widget" and datos.get("V") not in (None, "", b"")):
                return True
    except Exception:  # noqa: BLE001 — una anotación rara no impide leer la página
        pass
    return False


def _texto_dudoso(page, texto: str) -> bool:
    """¿El texto de la página puede no ser lo que se ve? Letras que el PDF no sabe decir, o un texto largo sin ninguna de
    las palabras más comunes (una fuente con las letras cambiadas)."""
    if sin_descifrar(page.chars) >= 10:
        return True
    palabras = re.findall(r"[^\W\d_]+", texto.lower())
    return len(palabras) >= 60 and sum(1 for p in palabras if p in _COMUNES) < 0.03 * len(palabras)


def _tiene_algo_dibujado(page) -> bool:
    return bool(page.images) or len(page.curves) + len(page.lines) + len(page.rects) >= 20


def _con_senales(page, texto: str) -> bool:
    """¿Se ve en la página algo que podría señalar una respuesta y que no está en el texto? Un trazo a mano, un ícono, una
    anotación, una captura con letras encima (escaneada) o una foto casi sin texto (la clave). Ante la duda, sí."""
    if _con_anotaciones(page) or page.curves:
        return True
    ancho = float(page.width) or 1.0
    if any(t["width"] < 0.6 * ancho and (t["height"] >= 2 or t["width"] < 40) for t in (*page.lines, *page.rects)):
        return True
    for im in page.images:
        if imagen_diminuta(im) or len(texto.split()) < 40:
            return True
        dentro = sum(1 for c in page.chars if str(c.get("text", "")).strip()
                     and im["x0"] < (c["x0"] + c["x1"]) / 2 < im["x1"] and im["top"] < (c["top"] + c["bottom"]) / 2 < im["bottom"])
        if dentro >= 3:
            return True
    return False


def extract_text_and_images_from_pdf(file_bytes: bytes, con_paginas: bool = False, sin_leer: Optional[List[int]] = None,
                                     con_senales: Optional[List[int]] = None) -> tuple:
    """
    Extrae el texto completo del PDF, y además renderiza como imagen
    ÚNICAMENTE las páginas que tienen al menos una imagen incrustada
    (código en captura de pantalla, texto marcado solo por color, etc. —
    contenido invisible para extract_text()). Las páginas sin imágenes no
    se renderizan, para no gastar de más en páginas que el texto ya cubre
    por completo.

    Con `con_paginas`, devuelve además el texto de cada página (lo usa la comprobación de fidelidad, que así no
    vuelve a leer el PDF). En `sin_leer` se anotan las páginas SIN texto que no cupieron como imagen: nadie las leyó;
    en `con_senales`, las que muestran algo que podría señalar una respuesta (ver _con_senales).
    """
    full_text = ""
    images: List[Image.Image] = []
    textos: List[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        # Primero se lee el texto de todas las páginas y se anotan sus
        # imágenes (sin renderizar nada); después se eligen las páginas a
        # renderizar. Un logo pequeño o un encabezado repetido en cada
        # página ya no gasta el tope MAX_IMAGE_PAGES antes de llegar a las
        # páginas que sí traen una imagen (misma regla que imagenes.py:
        # se ignoran las diminutas y las que se repiten idénticas).
        pendientes = []  # (página, [(clave, es_página_completa)], ¿fórmulas?)
        for n_pagina, page in enumerate(pdf.pages):
            text = texto_de_pagina(page)
            textos.append(text or "")
            if text:
                full_text += text + "\n"
            claves = [(clave_imagen(im), _es_pagina_completa(page, im)) for im in imagenes_utiles(page, n_pagina)]
            # Páginas con fórmulas: su texto extraído pierde la estructura
            # (fracciones, exponentes), así que también van como imagen para
            # que la IA las transcriba en LaTeX (REGLA 13).
            # Sin texto (escaneada, letras convertidas en dibujo o que el PDF no sabe decir), la imagen es lo único que hay.
            solo_imagen = len((text or "").split()) < 5 and (
                getattr(page, "_ilegible", False) or _tiene_algo_dibujado(page))
            pendientes.append((page, claves, pagina_con_formulas(page) or _con_anotaciones(page)
                               or _texto_dudoso(page, text or ""), solo_imagen))
            if con_senales is not None and _con_senales(page, text or ""):
                con_senales.append(n_pagina + 1)
            _liberar(page)
        repetidas = Counter(k for _, claves, _, _ in pendientes for k, _c in claves)
        elegidas = []                               # (índice, ¿solo tiene imagen?)
        for i, (page, claves, otras, solo_imagen) in enumerate(pendientes):
            significativa = any(completa or repetidas[k] <= 1 or len(pendientes) <= 1 for k, completa in claves)
            if significativa or otras or solo_imagen:
                elegidas.append((i, solo_imagen))
        if len(elegidas) > MAX_IMAGE_PAGES:
            # No caben todas: primero las que no tienen texto (las demás, al menos su texto sí se lee).
            sin_texto = [i for i, solo in elegidas if solo]
            caben = set((sin_texto + [i for i, solo in elegidas if not solo])[:MAX_IMAGE_PAGES])
            if sin_leer is not None:
                sin_leer.extend(i + 1 for i in sin_texto if i not in caben)
            elegidas = [(i, s) for i, s in elegidas if i in caben]
        for i, _solo in elegidas:
            page = pendientes[i][0]
            # 200 DPI en vez de 150: el color de las marcas de respuesta
            # se distingue mejor a esta resolución, sin disparar
            # demasiado el tamaño de la imagen.
            images.append(_render(page))
    return (full_text, images, textos) if con_paginas else (full_text, images)


def render_all_pages_as_images(file_bytes: bytes, con_total: bool = False):
    """
    Renderiza CADA página del PDF como imagen (a diferencia de
    extract_text_and_images_from_pdf, que solo renderiza páginas con
    imágenes incrustadas) — usado por la acción explícita "Normalizar con
    IA", donde el usuario ya aceptó pagar el costo/tiempo extra de que
    Gemini lea el documento completo visualmente. Cubre tanto el PDF
    escaneado (sin ninguna capa de texto) como el que sí tiene texto pero
    con contenido visual disperso que el modo normal no capturó del todo.

    Solo se renderizan las primeras MAX_IMAGE_PAGES páginas. Con
    con_total=True devuelve (imágenes, total_de_páginas_del_PDF) para que el
    llamador pueda avisar de las que quedaron fuera (en un escaneado no hay
    texto que las cubra y se perderían en silencio).
    """
    images: List[Image.Image] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        total = len(pdf.pages)
        for page in pdf.pages:
            if len(images) >= MAX_IMAGE_PAGES:
                break
            images.append(_render(page))
    return (images, total) if con_total else images


def pdf_has_embedded_images(file_bytes: bytes) -> bool:
    """
    Chequeo rápido (sin renderizar nada) de si el PDF trae al menos una
    página con imagen incrustada — señal de un "caso especial" (código en
    captura, marcas de respuesta solo por color, etc.) que el prefiltro de
    IA puede no transcribir con 100% de fiabilidad. Se usa para avisarle al
    usuario ANTES de arrancar el procesamiento pesado, no después.
    """
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        paginas = pdf.pages[:MAX_PAGINAS]
        claves = []
        for n_pagina, page in enumerate(paginas):
            claves += [(clave_imagen(im), _es_pagina_completa(page, im)) for im in imagenes_utiles(page, n_pagina)]
            _liberar(page)
    # Misma regla que extract_text_and_images_from_pdf: un logo idéntico en todas las páginas no cuenta, una hoja
    # escaneada sí.
    repetidas = Counter(k for k, _ in claves)
    return any(completa or repetidas[k] <= 1 or len(paginas) <= 1 for k, completa in claves)


def _a_rgb(color):
    """Color de pdfminer → (r, g, b) en 0-1, o None si no se reconoce.
    Un valor es gris; tres, RGB; cuatro, CMYK (así exportan a PDF muchos
    programas de impresión: una respuesta en rojo CMYK no se veía)."""
    if not isinstance(color, (tuple, list)) or not color:
        return None
    try:
        v = [min(1.0, max(0.0, float(x))) for x in color]
    except (TypeError, ValueError):
        return None
    if len(v) == 1:
        return (v[0], v[0], v[0])
    if len(v) == 3:
        return tuple(v)
    if len(v) == 4:
        c, m, y, k = v
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


def _char_has_color(ch: dict) -> bool:
    if not ch.get("text", "").strip():
        # Un espacio en blanco coloreado es invisible para el lector (no
        # tiene glifo que pintar) — un artefacto común de encabezados/pies
        # de página o hipervínculos que "heredan" el color de un elemento
        # vecino. Contarlo como marca de color daba falsos positivos en
        # documentos completamente en blanco y negro.
        return False
    rgb = _a_rgb(ch.get("non_stroking_color"))
    if rgb is None:
        # Formato inesperado (patrón, espacio de color con nombre…): no es
        # una marca de color reconocible.
        return False
    r, g, b = rgb
    # Un tono "de color" se aleja de la diagonal gris (r≈g≈b); un umbral
    # pequeño evita falsos positivos por antialiasing o negros/grises
    # ligeramente impuros.
    return max(abs(r - g), abs(g - b), abs(r - b)) > 0.15


def _color_name(rgb) -> str:
    """Nombre aproximado de un color RGB (0-1), para que el modelo distinga
    p. ej. una marca en rojo de un título en azul."""
    import colorsys
    r, g, b = _a_rgb(rgb) or (0.0, 0.0, 0.0)
    h, l, sat = colorsys.rgb_to_hls(r, g, b)
    deg = h * 360
    if deg < 15 or deg >= 330:
        return "rojo"
    if deg < 45:
        return "naranja"
    if deg < 70:
        return "amarillo"
    if deg < 170:
        return "verde"
    if deg < 200:
        return "celeste"
    if deg < 260:
        return "azul"
    return "morado"


def _in_bbox(word: dict, bbox) -> bool:
    x0, top, x1, bottom = bbox
    cx, cy = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
    return x0 <= cx <= x1 and top <= cy <= bottom


def _render_table(rows) -> str:
    """Tabla como filas "| celda | celda |" (celdas vacías incluidas: la
    columna en la que está cada marca es justamente la información)."""
    out = []
    for row in rows:
        cells = [" ".join(str(c or "").split()) for c in row]
        out.append("| " + " | ".join(cells) + " |")
    return "[Tabla]\n" + "\n".join(out) + "\n[/Tabla]"


_BOLD_FONT = re.compile(r"bold|black|heavy|semibold|demibold", re.IGNORECASE)
_ITALIC_FONT = re.compile(r"italic|oblique|[-,]it(?:alic)?$", re.IGNORECASE)


def _is_marker_fill(color) -> bool:
    """Relleno "de marcador": un color con tono (amarillo, verde, celeste…),
    no blanco ni gris — el sombreado gris de una celda o un encabezado no
    es una marca de respuesta."""
    rgb = _a_rgb(color)
    if rgb is None:
        return False
    r, g, b = rgb
    return max(abs(r - g), abs(g - b), abs(r - b)) > 0.15


def _es_blanco(color) -> bool:
    rgb = _a_rgb(color)
    return rgb is None or min(rgb) > 0.95


def _highlight_boxes(page) -> List[tuple]:
    """Cajas (x0, top, x1, bottom) de resaltado: rectángulos rellenos de
    color detrás del texto (así exporta Word el resaltado) y anotaciones
    de resaltado hechas con un lector de PDF."""
    hoja = getattr(page, "root_page", page)          # `page` puede ser el recorte de una columna
    area = float(hoja.width * hoja.height) or 1.0
    boxes = []
    for r in page.rects:
        if r.get("fill") and _is_marker_fill(r.get("non_stroking_color")) \
                and (r["width"] * r["height"]) / area < 0.3:
            boxes.append((r["x0"], r["top"], r["x1"], r["bottom"]))
    for a in hoja.annots or []:
        subtype = str((a.get("data") or {}).get("Subtype", "")).lower()
        if "highlight" in subtype:
            boxes.append((a["x0"], a["top"], a["x1"], a["bottom"]))
    # Un óvalo dibujado alrededor de la opción o de su letra (sin relleno, de un solo renglón de alto).
    if len(page.curves) <= MAX_OBJETOS_MARCAS:
        for c in page.curves:
            if (not c.get("fill") or _es_blanco(c.get("non_stroking_color"))) and c.get("stroke", True) \
                    and 9 <= c["height"] <= 45 and 9 <= c["width"] <= 0.6 * float(hoja.width) and len(c.get("pts") or ()) >= 4:
                boxes.append((c["x0"], c["top"], c["x1"], c["bottom"]))
    return boxes


def _underline_segments(page) -> List[tuple]:
    """Segmentos horizontales finos (x0, x1, y): líneas o rectángulos de
    menos de 1.5 pt de alto, que es como se dibuja un subrayado."""
    segs = [(l["x0"], l["x1"], l["top"]) for l in page.lines if abs(l["top"] - l["bottom"]) < 1.5]
    segs += [(r["x0"], r["x1"], r["top"]) for r in page.rects if r["height"] < 1.5 and r["width"] > 3]
    # Ordenados por altura: _word_style solo revisa los que están cerca del
    # borde inferior de cada palabra (bisect), no todos contra todas.
    return sorted(segs, key=lambda s: s[2])


def _sin_bordes_de_celda(segmentos: List[tuple], celdas: List[tuple]) -> List[tuple]:
    """Las rayas de una tabla no subrayan: en una tabla apretada, el borde de abajo de cada celda pasa pegado a su texto
    y todas las palabras de la última línea salían como ⟦subrayado⟧."""
    if not celdas or not segmentos:
        return segmentos
    bordes: dict = {}
    for x0, top, x1, bottom in celdas:
        for y in (top, bottom):
            for k in (int(y) - 1, int(y), int(y) + 1):
                bordes.setdefault(k, []).append((x0, x1, y))
    return [s for s in segmentos
            if not any(abs(s[2] - y) <= 1.6 and s[0] <= x0 + 3 and s[1] >= x1 - 3 for x0, x1, y in bordes.get(int(s[2]), ()))]


def _word_style(word: dict, highlights: List[tuple], underlines: List[tuple],
                under_y: List[float] | None = None) -> str | None:
    """Marca de estilo de una palabra (sin contar el color de texto).
    `underlines` ordenado por y; `under_y` son esas alturas (se calculan una
    vez por página y se pasan aquí para no recorrerlas en cada palabra)."""
    if highlights and any(_in_bbox(word, b) for b in highlights):
        return "resaltado"
    if underlines:
        # abs(): en una página rotada 90°/270° el bbox de una palabra puede
        # venir con x1 < x0 o bottom < top — sin abs(), height/width salían
        # negativos y "above" (más abajo) también, invirtiendo la ventana
        # de comparación y desactivando la detección de subrayado en
        # silencio para esa palabra en vez de solo no encontrar nada.
        width = abs(word["x1"] - word["x0"]) or 1.0
        height = abs(word["bottom"] - word["top"]) or 1.0
        # underlines viene ordenado por y (ver _underline_segments): solo los
        # de la ventana [bottom - 4, bottom + 3] pueden cumplir la condición.
        ys = under_y if under_y is not None else [u[2] for u in underlines]
        desde = bisect.bisect_left(ys, word["bottom"] - 4.0)
        hasta = bisect.bisect_right(ys, word["bottom"] + 3)
        for x0, x1, y in underlines[desde:hasta]:
            overlap = min(x1, word["x1"]) - max(x0, word["x0"])
            # Word dibuja el subrayado sobre la línea base, hasta ~3 pt POR
            # ENCIMA del borde inferior del cuadro de la palabra (Aptos 12 pt:
            # y=358,4 con bottom=361,3); antes solo se aceptaba desde 1 pt por
            # encima y esas opciones subrayadas llegaban al modelo sin marca.
            # El margen es en puntos y tiene tope (4 pt): con uno proporcional,
            # el borde de una tabla que cruza una letra grande de una marca de
            # agua contaba como subrayado (x06).
            above = min(0.35 * height, 4.0)
            if overlap >= 0.6 * width and word["bottom"] - above <= y <= word["bottom"] + 3:
                return "subrayado"
    if _BOLD_FONT.search(str(word.get("fontname", ""))):
        return "negrita"
    if _ITALIC_FONT.search(str(word.get("fontname", ""))):
        return "cursiva"       # la marca más débil: mark_resolver solo la usa si el documento no trae otra
    return None


def _enriched_page_text(page) -> str:
    """
    Texto de UNA página reconstruido desde las palabras de pdfplumber, con
    dos datos que extract_text() pierde y que son justamente las marcas de
    respuesta más comunes en un PDF digital:

    - Color: cada tramo en color va envuelto como ⟦rojo⟧texto⟦/rojo⟧. Sin
      esto, una respuesta marcada en rojo llegaba al modelo como texto
      normal y el modelo terminaba resolviendo la pregunta por su cuenta.
    - Tablas: se insertan con su estructura ("| celda | celda |") en el
      lugar donde están. En texto plano la "X" de un cuadro de marcas
      quedaba al final de la fila, sin saber de qué columna era, y el
      modelo adivinaba la columna por el significado (REGLA 10).
    - Resaltado, subrayado y negrita: igual que el color, como
      ⟦resaltado⟧…⟦/resaltado⟧, ⟦subrayado⟧… y ⟦negrita⟧… (prioridad:
      color > resaltado > subrayado > negrita, una sola marca por palabra).

    Las líneas se agrupan por altura igual que lo hace pdfplumber, columna por columna si la hoja las tiene.
    """
    juntar_exponentes(page)

    # Página con demasiados objetos o caracteres (un PDF armado a propósito,
    # o un plano/diagrama): buscar marcas en ella costaría minutos de CPU.
    if (len(page.lines) + len(page.rects) + len(page.annots or []) > MAX_OBJETOS_MARCAS
            or len(page.chars) > MAX_CARACTERES_MARCAS):
        return page.extract_text() or ""
    textos = [_texto_con_marcas(z) for z in zonas_de_lectura(page)]
    return "\n".join(t for t in textos if t.strip()) if len(textos) > 1 else textos[0]


def _texto_con_marcas(page) -> str:
    """Lo que hace `_enriched_page_text` con una página, o con el recorte de una de sus columnas."""
    from pdfplumber.utils import cluster_objects

    tables, celdas = [], []
    try:
        for t in page.find_tables():
            rows = t.extract()
            if rows and len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                tables.append((t.bbox, rows))
                celdas += [c for c in t.cells if c]
    except Exception:  # noqa: BLE001 — una tabla rara no debe tumbar la extracción
        tables = []

    words = page.extract_words(extra_attrs=["non_stroking_color", "fontname"], keep_blank_chars=False)
    all_words = words
    words = [w for w in words if not any(_in_bbox(w, bbox) for bbox, _ in tables)]
    highlights = _highlight_boxes(page)
    underlines = _sin_bordes_de_celda(_underline_segments(page), celdas)
    under_y = [u[2] for u in underlines]

    blocks = []  # (top, texto)
    for line in cluster_objects(words, "top", tolerance=3):
        blocks.append((min(w["top"] for w in line), _linea_con_marcas(line, highlights, underlines, under_y)))
    for bbox, rows in tables:
        rows = _filas_con_marcas(page, bbox, rows, all_words, highlights, underlines, under_y)
        blocks.append((bbox[1], _render_table(rows)))
    return "\n".join(text for _, text in sorted(blocks, key=lambda b: b[0]))


def _linea_con_marcas(line, highlights, underlines, under_y) -> str:
    """Las palabras de UNA línea, con su color, resaltado, subrayado o negrita como ⟦marca⟧…⟦/marca⟧."""
    line = sorted(line, key=lambda w: w["x0"])
    parts: List[str] = []
    current = None  # nombre del color del tramo abierto
    for w in line:
        color = w.get("non_stroking_color")
        name = _color_name(color) if _char_has_color({"text": w["text"], "non_stroking_color": color}) else None
        name = name or _word_style(w, highlights, underlines, under_y)
        if name != current:
            if current:
                parts[-1] += f"⟦/{current}⟧"
            parts.append(f"⟦{name}⟧{w['text']}" if name else w["text"])
            current = name
        else:
            parts.append(w["text"])
    if current:
        parts[-1] += f"⟦/{current}⟧"
    return " ".join(parts)


def _filas_con_marcas(page, bbox, rows, all_words, highlights, underlines, under_y):
    """Las filas de una tabla del PDF con la marca de cada celda (color, resaltado, subrayado, negrita, o el fondo de la
    celda), como en una tabla de Word: sin esto la opción correcta de una cuadrícula de opciones llegaba sin marca. Si algo
    no cuadra con la estructura que dio pdfplumber, las filas quedan como estaban (texto plano)."""
    from pdfplumber.utils import cluster_objects
    try:
        tabla = next(t for t in page.find_tables() if tuple(t.bbox) == tuple(bbox))
        filas = tabla.rows
        if len(filas) != len(rows):
            return rows
        nuevas = []
        for fila, texto in zip(filas, rows):
            if len(fila.cells) != len(texto):
                return rows
            celdas = []
            for celda, plano in zip(fila.cells, texto):
                if celda is None or not (plano or "").strip():
                    celdas.append(plano)
                    continue
                x0, top, x1, bottom = celda
                dentro = [w for w in all_words
                          if x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and top <= (w["top"] + w["bottom"]) / 2 <= bottom]
                if not dentro:
                    celdas.append(plano)
                    continue
                lineas = cluster_objects(dentro, "top", tolerance=3)
                celdas.append(" ".join(_linea_con_marcas(l, highlights, underlines, under_y)
                                       for l in sorted(lineas, key=lambda l: min(w["top"] for w in l))))
            nuevas.append(celdas)
        return nuevas
    except Exception:  # noqa: BLE001 — una tabla rara no debe tumbar la extracción
        return rows


def _page_needs_enrichment(page) -> bool:
    limpiar_letras(page)                    # una negrita fingida (letra dibujada dos veces) también es una marca
    if any(_char_has_color(ch) for ch in page.chars):
        return True
    if _highlight_boxes(page) or _underline_segments(page):
        return True
    if any(_BOLD_FONT.search(str(ch.get("fontname", ""))) for ch in page.chars):
        return True
    # Cursiva: solo si hay varios rótulos de opción en cursiva («a)», «b)»…); un término en cursiva suelto no basta.
    if sum(1 for ch in page.chars if ch.get("text") == ")" and _ITALIC_FONT.search(str(ch.get("fontname", "")))) >= 2:
        return True
    try:
        return bool(page.find_tables())
    except Exception:  # noqa: BLE001
        return False


def extract_pages_text_enriched(file_bytes: bytes) -> List[str]:
    """
    Como extract_pages_text, pero las páginas con texto de color o con
    tablas salen enriquecidas (ver _enriched_page_text). Las demás salen
    exactamente igual que con extract_text, para no cambiar nada en los
    documentos que no usan ninguna de las dos cosas.
    """
    pages: List[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            pages.append(_enriched_page_text(page) if _page_needs_enrichment(page) else texto_de_pagina(page))
            _liberar(page)
    return pages


def extract_tables(file_bytes: bytes) -> List[List[List[str]]]:
    """Todas las tablas del PDF (filas de celdas), para resolver cuadros de
    marcas en código (ver mark_resolver.resolve_table_marks)."""
    tables: List[List[List[str]]] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            tables.extend(_page_tables(page))
            _liberar(page)
    return tables


def _page_tables(page) -> List[List[List[str]]]:
    tables: List[List[List[str]]] = []
    try:
        juntar_exponentes(page)
        for zona in zonas_de_lectura(page):
            for t in zona.extract_tables():
                rows = [[" ".join(str(c or "").split()) for c in row] for row in t]
                if len(rows) >= 2:
                    tables.append(rows)
    except Exception:  # noqa: BLE001
        pass
    return tables


def extract_pages_enriched_and_tables(file_bytes: bytes) -> tuple[List[str], List[List[List[str]]]]:
    """
    extract_pages_text_enriched() + extract_tables() en un solo
    pdfplumber.open(): pipeline._deterministic_marks las llamaba una
    después de la otra sobre el MISMO archivo — cada pdfplumber.open()
    reparsea la estructura completa del PDF desde cero, así que llamarlas
    por separado duplicaba ese trabajo sin necesidad (una sola petición de
    /api/parse en modo JSON llegaba a abrir el mismo PDF 5 veces; ver
    tests/eval_results/RESULTADOS.md).
    """
    pages: List[str] = []
    tables: List[List[List[str]]] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            pages.append(_enriched_page_text(page) if _page_needs_enrichment(page) else texto_de_pagina(page))
            tables.extend(_page_tables(page))
            _liberar(page)
    return pages, tables


def get_colored_page_numbers(file_bytes: bytes) -> List[int]:
    """Números (1-based) de las páginas que usan texto de color."""
    numeros: List[int] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for p in pdf.pages:
            if any(_char_has_color(ch) for ch in p.chars):
                numeros.append(p.page_number)
            _liberar(p)
    return numeros


def get_colored_text_pages(file_bytes: bytes) -> List[str]:
    """
    Devuelve el texto completo de cada página del PDF que use texto de
    color no-gris (ej. respuestas marcadas en rojo u otro color). Sirve
    para luego ubicar, por coincidencia de texto, cuáles preguntas
    concretas viven en una página con esa marca — y así señalarlas
    individualmente en vez de un aviso genérico para todo el documento.
    """
    pages_text: List[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            if any(_char_has_color(ch) for ch in page.chars):
                pages_text.append(texto_de_pagina(page))
            _liberar(page)
    return pages_text


def get_colored_pages(file_bytes: bytes) -> tuple[List[int], List[str]]:
    """
    get_colored_page_numbers() + get_colored_text_pages() en un solo
    pdfplumber.open() (mismo motivo que extract_pages_enriched_and_tables):
    pipeline.py las llamaba por separado sobre el MISMO archivo dentro de
    la MISMA petición.
    """
    numbers: List[int] = []
    texts: List[str] = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            if any(_char_has_color(ch) for ch in page.chars):
                numbers.append(page.page_number)
                texts.append(texto_de_pagina(page))
            _liberar(page)
    return numbers, texts


def pdf_has_colored_text(file_bytes: bytes) -> bool:
    """
    Chequeo rápido de si el PDF usa texto de color no-gris en vez de
    imágenes incrustadas. A diferencia de pdf_has_embedded_images(), esto
    NO es un "caso especial" para el usuario — el sistema ya sabe
    interpretar este tipo de marca (REGLA 8 del prompt) — solo sirve para
    mostrar después una recomendación de revisar manualmente las
    respuestas, por si la IA se equivocó al identificar alguna marca.
    """
    return bool(get_colored_text_pages(file_bytes))


# ── Texto (.txt) ─────────────────────────────────────────────────────────────

_LETRAS_ES = frozenset("áéíóúüñÁÉÍÓÚÜÑ")
_LETRAS_LATINAS = _LETRAS_ES | frozenset("àèìòùâêîôûãõäëïöçÀÈÌÒÙÂÊÎÔÛÃÕÄËÏÖÇ")
_SIGNOS = frozenset("°ºª²³½¼¾·•…€£™®©×÷±µ«»“”‘’")
_LEJANO = re.compile(r"[^\x00-\x7f]")
_CP1252_ALTOS = {b: bytes([b]).decode("cp1252", "ignore") or chr(b) for b in range(0x80, 0x100)}
_A_CP1252 = {**{chr(b): b for b in range(0x80, 0x100)}, **{c: b for b, c in _CP1252_ALTOS.items()}}
_CONTINUA = "[" + "".join(re.escape(c) for c, b in _A_CP1252.items() if 0x80 <= b < 0xC0) + "]"
# «Â¿CuÃ¡l»: un UTF-8 leído como Windows-1252 y vuelto a guardar.
_MOJIBAKE = re.compile(f"[ÂÃ]{_CONTINUA}|â{_CONTINUA}{{2}}")
_INVISIBLES_TXT = dict.fromkeys(map(ord, "\u00ad\u200b\u200e\u200f\u2060\ufeff\x00"))
_SALTOS_TXT = re.compile("\r\n?|[\u2028\u2029\u0085\x0b\x0c]")


def _verosimil(texto: str) -> float:
    """Cuánto se parecen a un texto de verdad los caracteres que no son ASCII: una «é» dentro de una palabra suma; un
    «¢», o una raya larga entre dos letras, resta."""
    total = 0.0
    for m in _LEJANO.finditer(texto):
        c, i = m.group(), m.start()
        antes, despues = texto[i - 1:i].isalpha(), texto[i + 1:i + 2].isalpha()
        if c in _LETRAS_LATINAS:
            # Una mayúscula acentuada tras una minúscula («cuÁl») es de otra codificación.
            total += (-1 if c.isupper() and texto[i - 1:i].islower() else 0 if not (antes or despues)
                      else 1 if c in _LETRAS_ES else 0.6)
        elif c in "¿¡":
            total += 1 if despues and not antes else -1
        elif c in "“«‘":
            total += 1 if texto[i + 1:i + 2].strip() and not antes else -1
        elif c in "”»" or (c in "–—" and not (antes and despues)):
            total += 1 if texto[i - 1:i].strip() or c in "–—" else -1
        elif c in "–—" or c in _SIGNOS:
            total += -1 if antes and despues and c not in "’·" else 0.3
        elif c == "\u00a0":
            total += -0.5 if antes and despues else 0.1
        else:
            total -= 1
    return total


def _decodificar(datos: bytes) -> str:
    for bom, nombre in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"), (codecs.BOM_UTF16_LE, "utf-16"),
                        (codecs.BOM_UTF16_BE, "utf-16")):
        if datos.startswith(bom):
            try:
                return datos.decode(nombre)
            except UnicodeDecodeError:
                break
    # UTF-16 sin su marca inicial: casi todas las letras del español llevan un byte 0 al lado.
    muestra = datos[:4_000]
    for resto, nombre in ((1, "utf-16-le"), (0, "utf-16-be")):
        mitad, otra = muestra[resto::2], muestra[1 - resto::2]
        if len(mitad) >= 4 and mitad.count(0) > 0.7 * len(mitad) and otra.count(0) < 0.1 * len(otra):
            return datos[:len(datos) // 2 * 2].decode(nombre, "replace")
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    # UTF-8 con unos pocos bytes estropeados: antes TODO el archivo pasaba a leerse como Windows-1252.
    casi = datos.decode("utf-8-sig", "surrogateescape")
    malos = sum(1 for c in casi if "\udc80" <= c <= "\udcff")
    if malos * 3 <= len(_LEJANO.findall(casi)) - malos:
        return "".join(_CP1252_ALTOS[ord(c) - 0xDC00] if "\udc80" <= c <= "\udcff" else c for c in casi)
    # Un byte por letra: Windows, un Mac antiguo o la consola (cp850). Gana la que da palabras de verdad.
    candidatas = [datos.decode("cp1252", "replace"), datos.decode("mac_roman"), datos.decode("cp850")]
    notas = [_verosimil(c[:200_000]) for c in candidatas]
    mejor = notas.index(max(notas))              # si empatan, Windows-1252
    return candidatas[mejor] if mejor or "\ufffd" not in candidatas[0] else datos.decode("latin-1")


def _deshacer_mojibake(texto: str) -> str:
    if len(_MOJIBAKE.findall(texto)) < 3:
        return texto

    def sub(m):
        try:
            return bytes(_A_CP1252.get(c, 0xE2 if c == "â" else 0) for c in m.group()).decode("utf-8")
        except UnicodeDecodeError:
            return m.group()
    return _MOJIBAKE.sub(sub, texto)


def extract_text_from_txt(file_bytes: bytes) -> str:
    """
    El texto de un .txt, venga guardado como venga: UTF-8 (con o sin BOM, también con algún byte estropeado), UTF-16 o
    UTF-32, Windows-1252, Mac antiguo o la consola de Windows (cp850). Deshace el «Â¿CuÃ¡l» de un archivo guardado dos
    veces, quita los caracteres que no se ven y deja todos los saltos de línea como «\\n».
    """
    texto = _deshacer_mojibake(_decodificar(file_bytes))
    return _SALTOS_TXT.sub("\n", texto).translate(_INVISIBLES_TXT)


# ── Hojas giradas ────────────────────────────────────────────────────────────

def enderezar_paginas(raw: bytes) -> bytes:
    """El mismo PDF con las hojas acostadas o de cabeza puestas al derecho (solo si casi todas sus letras van giradas):
    leídas como están, las palabras salen sueltas o al revés. Si no hay ninguna, o algo falla, el PDF tal cual."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as pdfium_c

        with CERROJO_PDFIUM:
            doc = pdfium.PdfDocument(raw)
            try:
                giradas = 0
                for i in range(min(len(doc), MAX_PAGINAS)):
                    pagina = doc[i]
                    texto = pagina.get_textpage()
                    try:
                        n = texto.count_chars()
                        if n < 40:
                            continue
                        angulos = Counter(round(math.degrees(pdfium_c.FPDFText_GetCharAngle(texto.raw, k)) / 90) % 4
                                          for k in range(0, n, max(1, n // 300)))
                        angulo, cuantas = angulos.most_common(1)[0]
                        derecho = (4 - angulo) % 4 * 90
                        if cuantas >= 0.8 * sum(angulos.values()) and derecho != pagina.get_rotation():
                            pagina.set_rotation(derecho)
                            giradas += 1
                    finally:
                        texto.close()
                        pagina.close()
                if not giradas:
                    return raw
                salida = io.BytesIO()
                doc.save(salida)
                return salida.getvalue()
            finally:
                doc.close()
    except Exception as exc:  # noqa: BLE001 — con contraseña o dañado: ya lo dirá la lectura
        logger.info("No se comprobó si el PDF tiene hojas giradas: %s", exc)
        return raw
