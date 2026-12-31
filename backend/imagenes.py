"""
imagenes.py — las imágenes del examen llegan a Moodle dentro de su pregunta.

La IA lee las imágenes (código en captura, gráficos), pero antes la pregunta
llegaba a Moodle sin ellas. Aquí, en código y sin IA:

  1. Del documento se toman sus líneas de texto y sus imágenes, cada una con
     su POSICIÓN (PDF: página y altura; Word: n.º de párrafo).
  2. Después de la IA, se ubica en esas líneas dónde EMPIEZA cada pregunta:
     con el enunciado que devolvió la IA (así se encuentran también las
     preguntas sin número) o, si no se puede, por su número entre las
     vecinas ya ubicadas.
  3. Cada imagen va a:
       - la pregunta que empieza en su MISMO renglón (un Word exportado a
         PDF pone la imagen en el párrafo de la pregunta: "9. [imagen] ¿qué
         tipo de error es?", con el número alineado con la imagen), o
       - si no, a una de sus dos vecinas: la de ARRIBA o la de ABAJO. La
         cercanía sola no basta (en el parcial de Computación el código
         está en un punto «14.» vacío y es de «15. Cuántos errores tiene el
         código», la de abajo; el de la 17 es de «17. Del siguiente
         código…», la de arriba). Decide el enunciado:
           a) "el siguiente código", "a continuación" miran hacia ABAJO: la
              imagen es de la pregunta de arriba;
           b) si la de arriba no habla de ningún código/imagen/figura y la
              de abajo sí (y empieza pegada a la imagen), es de la de abajo;
           c) si nada decide, la de arriba (el orden habitual: enunciado y
              luego su imagen).
         (Se probó pedirle a la IA una marca «usa_imagen» por pregunta: la
         ponía en casi todas las de una página con imágenes, y empeoraba.)
     El docente puede moverla a la pregunta anterior o siguiente en el
     editor si aun así queda mal.
  3b. Preguntas ENCADENADAS: "15. ¿Cuántos errores tiene el código? / 6 /
     Escribe cuáles son los errores" son dos preguntas sobre la MISMA
     imagen. La que viene justo después de una pregunta con imagen, sin
     imagen propia, recibe una copia si la IA dice que es la misma
     (comparte_imagen_anterior) o, sin esa marca, si habla de «el código», «la imagen»…
     y empieza a pocas líneas. Como mucho _MAX_CADENA seguidas.
  3c. Preguntas que la IA OMITIÓ: una imagen sin dueño cuyo texto de
     arriba es un enunciado que ninguna pregunta usó («17. Del siguiente
     código cuál sería el resultado») se devuelve como pregunta omitida,
     con su imagen, para rescatarla con un clic en el editor (pasó en 3 de
     4 conversiones reales del parcial de Computación).
  4. Se guardan reducidas y en base64 en data["images"]; el editor las
     muestra (se pueden quitar) y xml_builder las incrusta con <file
     encoding="base64"> y @@PLUGINFILE@@, como las exporta Moodle.

Se ubican TODAS las preguntas (también las que luego se omiten): así la
imagen de una pregunta omitida no termina pegada a la anterior. Una imagen
sin pregunta que le corresponda con certeza se descarta.
"""

import base64
import io
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pdfplumber
from PIL import Image

from clave_documento import es_despedida, renglones_con_la_clave
from columnas_pdf import zonas_de_lectura
from extractor import (MAX_PAGINAS, MAX_PIXELES_RENDER, clave_imagen, imagen_de_membrete, imagen_diminuta,
                       juntar_exponentes)
from pdfium_cerrojo import CERROJO as CERROJO_PDFIUM
from patrones import entre_parentesis

logger = logging.getLogger(__name__)

MAX_IMAGENES = 30             # por documento
MAX_POR_PREGUNTA = 5
LADO_MAX = 1000               # px del lado mayor al guardarla
MAX_BYTES_PNG = 350 * 1024    # por encima, se guarda como JPEG
MAX_BYTES_IMAGEN = 2 * 1024 * 1024
# Una imagen de un solo color de 13 000 × 13 000 pesa medio MB y al decodificarla ocupa cientos: se mira el tamaño
# antes de abrirla. 25 MP deja pasar las fotos de un teléfono.
MAX_PIXELES_ENTRADA = 25_000_000
# Cada imagen del documento se guarda en memoria hasta la asignación (hasta
# MAX_IMAGENES a la vez): se reduce a ~2 MP al cargarla. Más que de sobra:
# al guardarla se reduce a LADO_MAX (1000 px) y a la IA le basta esto.
MAX_PIXELES_GUARDADA = 2_000_000
NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,60}\.(png|jpg)$")
MIMES = {"png": "image/png", "jpg": "image/jpeg"}
_B64 = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
# Una línea que abre una pregunta numerada: "12.", "12)", "Pregunta 12".
_NUMERADA = re.compile(r"^\s*(?:pregunta\s*)?(\d{1,3})\s*[.):-]", re.IGNORECASE)
_LETRA_LISTA = re.compile(r"^\s*[a-zA-Z]\s*[.):-]")  # "a.", "b)": columna de un emparejamiento
_MARCAS_DE_COLOR = re.compile(r"⟦/?[^⟦⟧]{0,40}⟧")
# Un número suelto ("14."): la numeración de Word puso una imagen en su
# propio punto de la lista.
_SOLO_NUMERO = re.compile(r"^\s*\d{1,3}\s*(?:[.)]\s*)?$")

Posicion = Tuple[float, ...]   # PDF: (página, altura); Word: (n.º de párrafo,)


@dataclass
class Linea:
    pos: Posicion
    texto: str


@dataclass
class ImagenUbicada:
    """Una imagen y la franja que ocupa: `inicio`–`fin` en las mismas
    coordenadas que las líneas (una línea dentro de la franja está en el
    mismo renglón que la imagen)."""
    imagen: Image.Image
    inicio: Posicion
    fin: Posicion
    ancho_cm: Optional[float] = None   # en Word, el ancho con que se ve en la hoja (para reconocer un logo)


@dataclass
class Ubicaciones:
    lineas: List[Linea] = field(default_factory=list)
    imagenes: List[ImagenUbicada] = field(default_factory=list)


def reducir_imagen(im: Image.Image, max_pixeles: int = MAX_PIXELES_GUARDADA) -> Image.Image:
    """La imagen tal cual si tiene ≤ max_pixeles; si no, reducida
    (proporcionalmente) a ese tamaño. No cambia lo que se manda a Moodle en
    imágenes normales: por debajo de ~2 MP no se toca."""
    ancho, alto = im.size
    if ancho * alto <= max_pixeles:
        return im
    f = (max_pixeles / (ancho * alto)) ** 0.5
    if im.mode in ("P", "PA", "1"):  # el remuestreo de paletas es a saltos
        im = im.convert("RGBA" if "transparency" in im.info or im.mode == "PA" else "RGB")
    return im.resize((max(1, int(ancho * f)), max(1, int(alto * f))), Image.LANCZOS)


def cargar_reducida(im: Image.Image, max_pixeles: int = MAX_PIXELES_GUARDADA) -> Image.Image:
    """Decodifica una imagen recién abierta y la devuelve reducida. En JPEG
    se pide al decodificador que la entregue ya a escala menor (`draft`),
    sin llegar a tener en memoria los píxeles completos."""
    ancho, alto = im.size
    if ancho * alto > max_pixeles:
        f = (max_pixeles / (ancho * alto)) ** 0.5
        try:
            im.draft(None, (int(ancho * f) + 1, int(alto * f) + 1))
        except Exception:  # noqa: BLE001 — solo es una optimización
            pass
    im.load()
    return reducir_imagen(im, max_pixeles)


# ── Extracción desde PDF ───────────────────────────────────────────────────

def extraer_imagenes_pdf(raw: bytes) -> Ubicaciones:
    """Líneas de texto e imágenes del PDF con su posición. Se descartan:
    páginas escaneadas (una imagen del tamaño de la hoja), imágenes
    diminutas y las que se repiten en la misma posición en varias páginas
    (logos, encabezados)."""
    from pdfplumber.utils import cluster_objects

    from pdfplumber.display import PageImage

    ub = Ubicaciones()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        paginas = pdf.pages[:MAX_PAGINAS]
        # Posición, tamaño Y CONTENIDO: dos capturas distintas en el mismo
        # lugar y con el mismo tamaño (un examen que repite la plantilla)
        # no son un logo repetido; solo lo es la que sale idéntica.
        repetidas = Counter(clave_imagen(im) for p in paginas for im in p.images)
        for n, page in enumerate(paginas, 1):
            juntar_exponentes(page)
            # Con columnas, la altura sola no ordena: a cada columna se le suma el alto de las que van antes.
            zonas = zonas_de_lectura(page, opciones=False)
            for k, zona in enumerate(zonas):
                for l in cluster_objects(zona.extract_words(), "top", tolerance=3):
                    palabras = sorted(l, key=lambda w: w["x0"])
                    ub.lineas.append(Linea((n, k * float(page.height) + min(w["top"] for w in l)),
                                           " ".join(w["text"] for w in palabras)))
            # La página se renderiza UNA vez (perezosamente, solo si alguna
            # imagen se va a recortar) y cada imagen se recorta de ese
            # render. Antes, page.crop().to_image() volvía a renderizar la
            # página completa por cada imagen (hasta 30 veces).
            render_pagina = None
            for im in sorted(page.images, key=lambda i: i["top"]):
                if len(ub.imagenes) >= MAX_IMAGENES:
                    break
                ancho, alto = im["width"], im["height"]
                if ancho > page.width * 0.85 and alto > page.height * 0.85:
                    continue  # página escaneada
                if imagen_diminuta(im) or imagen_de_membrete(page, im, n - 1):
                    continue  # viñeta, ícono, logo del encabezado
                if repetidas[clave_imagen(im)] > 1 and len(paginas) > 1:
                    continue  # logo o encabezado repetido
                caja = (max(0, im["x0"]), max(0, im["top"]), min(page.width, im["x1"]), min(page.height, im["bottom"]))
                ancho_pt, alto_pt = caja[2] - caja[0], caja[3] - caja[1]
                if ancho_pt <= 0 or alto_pt <= 0:
                    continue
                try:
                    if render_pagina is None:
                        # DPI fija (150), pero con tope según el tamaño de
                        # la PÁGINA (misma fórmula que extractor._render):
                        # una página con un MediaBox gigante (visto: 5000
                        # pt) rendería más de 100 millones de píxeles.
                        dpi = 150
                        pagina_pt = float(page.width) * float(page.height)
                        if pagina_pt * (dpi / 72) ** 2 > MAX_PIXELES_RENDER:
                            dpi = max(1, int(72 * (MAX_PIXELES_RENDER / pagina_pt) ** 0.5))
                        with CERROJO_PDFIUM:      # PDFium no es segura entre hilos (ver pdfium_cerrojo.py)
                            render_pagina = (page.to_image(resolution=dpi).original, dpi)
                    # PageImage recorta el render exactamente como lo hacía
                    # page.crop(caja).to_image(): mismo resultado.
                    recorte = PageImage(page.crop(caja), original=render_pagina[0],
                                        resolution=render_pagina[1]).original
                    recorte = reducir_imagen(recorte)
                except Exception:  # noqa: BLE001 — una imagen que no se puede recortar se omite
                    continue
                # Margen de 4 pt: el número de la pregunta se alinea con el
                # borde inferior de una imagen en el mismo renglón.
                baja = _zona_de(zonas, im) * float(page.height)
                ub.imagenes.append(ImagenUbicada(recorte, (n, baja + im["top"] - 4), (n, baja + im["bottom"] + 4)))
            render_pagina = None
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
    ub.lineas.sort(key=lambda l: l.pos)
    ub.imagenes.sort(key=lambda i: i.inicio)
    return ub


def _zona_de(zonas: Sequence[Any], im: Dict[str, Any]) -> int:
    """En qué columna (trozo de la hoja) está una imagen: la que contiene su centro."""
    if len(zonas) < 2:
        return 0
    cx, cy = (im["x0"] + im["x1"]) / 2, (im["top"] + im["bottom"]) / 2
    return next((k for k, z in enumerate(zonas) if z.bbox[0] <= cx <= z.bbox[2] and z.bbox[1] <= cy <= z.bbox[3]), 0)


# ── Ubicar preguntas y asignar imágenes ────────────────────────────────────

def _normalizar(texto: str) -> str:
    t = re.sub(r"⟦/?[^⟧]*⟧", "", texto or "")
    t = re.sub(entre_parentesis(), " ", t)                       # fórmulas LaTeX
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"^\s*(?:pregunta\s*)?\d{1,3}\s*[.):-]?\s*", "", t)  # "12." / "Pregunta 12:"
    t = " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())
    # "… imprime 17 ( ) Verdadero ( ) Falso": las opciones de un V/F suelen
    # venir en la misma línea del enunciado y no son parte de él.
    return re.sub(r"(?<!\s)\s+(?:verdadero|cierto|v)\s+(?:falso|f)$", "", t)


def _empieza(linea: str, enunciado: str) -> bool:
    """Coincidencia fuerte: la línea es el COMIENZO del enunciado (por
    palabras completas: "imprime 3" no es el comienzo de "imprime 30"), o
    el enunciado entero más algo que trae la línea (opciones en la misma
    línea)."""
    if len(linea) < 8 or not enunciado:
        return False
    if (enunciado == linea or enunciado.startswith(linea + " ")
            or (len(enunciado) >= 20 and linea.startswith(enunciado + " "))):
        return True
    # Tolerante a errores menores: la IA corrige la ortografía del documento
    # («coreponda» → «corresponda») y la coincidencia exacta fallaba. Solo
    # con líneas largas y casi idénticas al comienzo del enunciado.
    if len(linea) >= 20:
        inicio = enunciado[:len(linea) + 3]
        return SequenceMatcher(None, linea, inicio, autojunk=False).ratio() >= 0.92
    return False


def _aparece(linea: str, enunciado: str) -> bool:
    """Coincidencia débil: la línea está al final o dentro del enunciado (la
    IA puso delante el código que transcribió de una imagen: "Ejemplo:
    print(…) ¿qué tipo de error es?"). Solo se usa con líneas numeradas."""
    if len(linea) < 12 or not enunciado:
        return False
    return enunciado.endswith(" " + linea) or (len(linea) >= 25 and f" {linea} " in f" {enunciado} ")


def _sin_prefijo_transcrito(enunciado: str, linea_doc: str) -> Optional[str]:
    """Si el enunciado trae, delante de la pregunta real del documento, el
    código que la IA transcribió de una imagen (REGLA 9: "Ejemplo:
    print(…) ¿qué tipo de error es?" cuando el documento solo trae "15.
    ¿Qué tipo de error es?"), devuelve el enunciado SIN ese prefijo — la
    imagen que se le acaba de adjuntar ya muestra ese código, no hace
    falta repetirlo en texto. Verifica la coincidencia palabra por palabra
    (no solo por longitud) para no cortar mal un enunciado que en verdad
    solo se PARECE al final; si algo no cuadra, devuelve None y se deja el
    enunciado tal como vino (mejor una duplicación que un enunciado roto)."""
    enunciado_norm = _normalizar(enunciado)
    linea_norm = _normalizar(linea_doc)
    palabras_linea = linea_norm.split()
    if len(linea_norm) < 12 or not palabras_linea or enunciado_norm == linea_norm:
        return None
    if not enunciado_norm.endswith(" " + linea_norm):
        return None
    palabras_enun = list(re.finditer(r"\S+", enunciado))
    if len(palabras_enun) < len(palabras_linea):
        return None
    cola = palabras_enun[-len(palabras_linea):]
    for span, esperada in zip(cola, palabras_linea):
        if _normalizar(span.group()) != esperada:
            return None
    return enunciado[cola[0].start():].strip()


def _quitar_transcripciones_redundantes(questions: List[Dict[str, Any]], lineas: List[Linea],
                                        inicios: List[Optional[int]]) -> None:
    """Recorre las preguntas que acaban de recibir una imagen y, si su
    enunciado trae delante el código transcrito de esa misma imagen (ver
    _sin_prefijo_transcrito), lo quita: la imagen ya lo muestra."""
    for q, k in zip(questions, inicios):
        if k is None:
            continue
        d = q.get("data") or {}
        if not d.get("images"):
            continue
        for campo in ("stem", "text"):
            if d.get(campo):
                limpio = _sin_prefijo_transcrito(d[campo], lineas[k].texto)
                if limpio:
                    d[campo] = limpio
                break


# Cuántas líneas hacia adelante se busca el inicio de la siguiente pregunta:
# evita que un enunciado se "encuentre" en una opción de otra página.
_VENTANA = 60


_ESPACIO = re.compile(r"\[[A-Z]\b[^\[\]]{0,2000}\]|_{2,}")


def _de_espacios(linea: str, q: Dict[str, Any]) -> bool:
    """«Completar»: el documento trae rayas u opciones donde el enunciado trae [A]; se reconoce por el texto fijo de
    delante o, si empieza con un espacio, por el primer trozo largo."""
    partes = _ESPACIO.split(_enunciado(q))
    if len(partes) < 2:
        return False
    fijo = next((t for t in map(_normalizar, partes) if len(t) >= 12), "")
    return len(linea) >= 12 and bool(fijo) and (f" {fijo} " in f" {linea} " or fijo.startswith(linea + " "))


def _ubicar_preguntas(questions: List[Dict[str, Any]], lineas: List[Linea],
                     imagenes: Sequence["ImagenUbicada"] = ()) -> List[Optional[int]]:
    """Índice (en `lineas`) donde empieza cada pregunta, en orden, o None."""
    norm = [_normalizar(l.texto) for l in lineas]
    # Un número suelto en el renglón de una imagen y seguido directamente
    # por otro número («14.» al pie de una captura y luego «15. ¿Cuántos
    # errores…?») es un punto de lista que solo contiene la imagen, no el
    # comienzo de una pregunta. «10.» + imagen + sus opciones sí lo es.
    en_imagen = {k for k, l in enumerate(lineas) if _SOLO_NUMERO.match(l.texto)
                 and any(im.inicio <= l.pos <= im.fin for im in imagenes)
                 and (k + 1 >= len(lineas) or _NUMERADA.match(lineas[k + 1].texto))}
    numeros = [(int(m.group(1)) if (m := _NUMERADA.match(l.texto)) else None) for l in lineas]
    inicio: List[Optional[int]] = []
    cursor = 0
    for q in questions:
        enunciado = _normalizar(q["data"].get("stem") or q["data"].get("text") or "")
        rango = range(cursor, min(len(lineas), cursor + _VENTANA))
        k = next((k for k in rango if _empieza(norm[k], enunciado)), None)
        if k is None:
            k = next((k for k in rango if numeros[k] is not None and _aparece(norm[k], enunciado)), None)
        if k is None:
            k = next((k for k in rango if numeros[k] is not None and _de_espacios(norm[k], q)), None)
        inicio.append(k)
        if k is not None:
            cursor = k + 1
    # Preguntas que no se ubicaron por su texto (ej. "10." seguido solo de
    # una imagen): si entre sus vecinas ubicadas hay tantas líneas numeradas
    # como preguntas sin ubicar, se asignan en orden.
    i = 0
    while i < len(inicio):
        if inicio[i] is not None:
            i += 1
            continue
        fin = i
        while fin < len(inicio) and inicio[fin] is None:
            fin += 1
        desde = (inicio[i - 1] + 1) if i > 0 else 0
        hasta = inicio[fin] if fin < len(inicio) else len(lineas)
        numeradas = [x for x in range(desde, hasta) if numeros[x] is not None and x not in en_imagen]
        if len(numeradas) == fin - i:
            inicio[i:fin] = numeradas
        i = fin
    return inicio


def _sobre_blanco(img: Image.Image) -> Image.Image:
    """RGB con la transparencia compuesta sobre blanco: convert("RGB")
    directo deja negro lo transparente (un PNG RGBA de captura o diagrama
    salía con el fondo negro al guardarse como JPEG)."""
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        rgba = img.convert("RGBA")
        fondo = Image.new("RGB", rgba.size, (255, 255, 255))
        fondo.paste(rgba, mask=rgba.getchannel("A"))
        return fondo
    return img.convert("RGB")


def codificar(img: Image.Image) -> Dict[str, str]:
    """Reduce la imagen (lado mayor ≤ LADO_MAX) y la devuelve en base64:
    PNG si es liviana (capturas de código, diagramas), si no JPEG."""
    img = img.copy()
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGBA")
    img.thumbnail((LADO_MAX, LADO_MAX))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    ext = "png"
    if buf.tell() > MAX_BYTES_PNG:
        buf = io.BytesIO()
        _sobre_blanco(img).save(buf, "JPEG", quality=85, optimize=True)
        ext = "jpg"
    return {"ext": ext, "b64": base64.b64encode(buf.getvalue()).decode("ascii")}


# Un título de parte o sección («II PARTE: IDENTIFIQUE…», «SECCIÓN B», «… VALOR 25 PTS.»): lo que viene debajo ya no
# es de la pregunta de arriba (caso del usuario, 5-dic-2026: el dibujo de la parte del wireframe se pegaba a la
# última pregunta de selección múltiple).
_SECCION = re.compile(
    r"^\s*(?:(?:[IVXLC]{1,6}|\d{1,2}|primera|segunda|tercera|cuarta|quinta|sexta)\s*(?:[.\-–]\s*)?(?:parte|secci[oó]n)\b"
    r"|(?:parte|secci[oó]n)\s+(?:[IVXLC]{1,6}|\d{1,2}|[A-H])\b)"
    r"|\bvalor\s*(?::\s*)?\d+(?:[.,]\d+)?\s*(?:pts?|puntos)\b", re.I)


def es_titulo_de_seccion(texto: str) -> bool:
    return bool(_SECCION.search(re.sub(r"⟦/?[^⟧]*⟧", "", texto or "")))


def _es_de_otra(lineas: List[Linea], desde: Posicion, hasta: Posicion, q: Dict[str, Any], inicios: set) -> bool:
    opciones = {_normalizar(o) for o in (q["data"].get("options") or {}).values()} - {""}
    for l in lineas:
        if desde < l.pos < hasta:
            if _NUMERADA.match(l.texto) and l.pos not in inicios:
                return True
            # «VALOR 20 PUNTOS» al final del propio enunciado no es un título de parte.
            if es_titulo_de_seccion(l.texto) and _normalizar(l.texto) not in _normalizar(_enunciado(q)):
                return True
            if opciones and _normalizar(l.texto) in opciones:
                return True
    return False


_OBJETO = r"(?:c[oó]digos?|programas?|imag[eé]n(?:es)?|figuras?|diagramas?|gr[aá]fic[oa]s?|capturas?|scripts?|fragmentos?|pseudoc[oó]digo|ejemplos?)"
_ADELANTE = re.compile(r"\b(?:siguientes?\s+(?:\w+\s+){0,2}" + _OBJETO + r"|" + _OBJETO + r"\s+(?:\w+\s+){0,1}siguientes?"
                       r"|a\s+continuaci[oó]n|(?:de|m[aá]s)\s+abajo)\b", re.I)
_MENCION = re.compile(r"\b" + _OBJETO + r"\b", re.I)


def _enunciado(q: Dict[str, Any]) -> str:
    d = q.get("data") or {}
    return str(d.get("stem") or d.get("text") or "")


def _mira_adelante(q: Dict[str, Any]) -> bool:
    """"Del siguiente código…", "…a continuación": su imagen viene DESPUÉS."""
    return bool(_ADELANTE.search(_enunciado(q)))


def _menciona(q: Dict[str, Any]) -> bool:
    """Habla de un código, programa, imagen, figura…"""
    return bool(_MENCION.search(_enunciado(q)))


def _al_lado(lineas: List[Linea], ubicadas, img: ImagenUbicada) -> Optional[Dict[str, Any]]:
    """La pregunta que está junto a la imagen, en sus mismos renglones. Una imagen puesta al lado de las opciones suele
    bajar hasta el comienzo de la pregunta siguiente: es de la que ocupa más renglones a su lado."""
    k = next((k for k, (pos, _, _q) in enumerate(ubicadas) if img.inicio <= pos <= img.fin), None)
    if k is None:
        return None
    pos, _, q = ubicadas[k]
    antes = sum(1 for l in lineas if img.inicio <= l.pos < pos)
    hasta = ubicadas[k + 1][0] if k + 1 < len(ubicadas) else img.fin
    suyos = sum(1 for l in lineas if pos <= l.pos <= img.fin and l.pos < max(hasta, pos))
    return ubicadas[k - 1][2] if k > 0 and antes >= 2 and antes > suyos else q


def _van_antes(ub: Ubicaciones, ubicadas) -> set:
    """Hay exámenes que ponen cada imagen ENCIMA de su pregunta. Una sola no lo dice (puede ser de la de arriba), pero
    el conjunto sí: {id de imagen} de las que están entre dos preguntas, tras las opciones de la de arriba, si en este
    documento ese es el sitio de la imagen de abajo. Vacío ante la duda."""
    entre, primera, ultima = [], False, False
    for img in ub.imagenes:
        if _al_lado(ub.lineas, ubicadas, img) is not None:
            continue
        arriba = next(((pos, q) for pos, _, q in reversed(ubicadas) if pos < img.inicio), None)
        abajo = next(((pos, q) for pos, _, q in ubicadas if pos > img.fin), None)
        if abajo is None:
            ultima = True
            continue
        if not _pegada(ub.lineas, img.fin, abajo[0]):
            continue
        if arriba is None:
            primera = True
            entre.append((img, None, None))
            continue
        opciones = {_normalizar(o) for o in (arriba[1]["data"].get("options") or {}).values()} - {""}
        encima = [l for l in ub.lineas if arriba[0] < l.pos < img.inicio]
        if opciones and encima and _normalizar(re.sub(r"^\W*[a-hA-H]\s?[.)\]:-]\s?", "", encima[-1].texto)) in opciones:
            entre.append((img, encima[-1].pos, abajo[0]))
    con_vecina = [e for e in entre if e[1] is not None]
    if ultima or len(entre) < 2 or not con_vecina:
        return set()
    # Lo dice la primera (no tiene a nadie encima) o, en un PDF, que todas estén mucho más cerca de la de abajo.
    cerca = all(len(a) > 1 and a[0] == i.inicio[0] == b[0]
                and 0 < (b[1] - i.fin[1] + 4) * 2 < (i.inicio[1] + 4 - a[1] - 8) for i, a, b in con_vecina)
    return {id(i) for i, _a, _b in entre} if primera or (cerca and len(con_vecina) >= 2) else set()


def _pegada(lineas: List[Linea], fin: Posicion, inicio_q: Posicion) -> bool:
    """La pregunta empieza justo debajo de la imagen: entre ambas solo hay,
    como mucho, un número suelto."""
    return not any(fin < l.pos < inicio_q and not _SOLO_NUMERO.match(l.texto) for l in lineas)


def _elegir(arriba: Dict[str, Any], abajo: Dict[str, Any]) -> Dict[str, Any]:
    """Entre las dos vecinas posibles, de quién es la imagen (ver el
    docstring del módulo: a, b, c)."""
    if _mira_adelante(arriba):
        return arriba
    # «Rellenar el cuadro…» arriba y «¿Cuántos errores tiene el código?»
    # abajo: solo la de abajo habla de algo que se muestra.
    if _menciona(abajo) and not _menciona(arriba):
        return abajo
    return arriba


# «el código», «este programa», «dicha imagen»: algo que ya se mostró.
_YA_MOSTRADO = re.compile(r"\b(?:el|la|los|las|este|esta|estos|ese|esa|dicho|dicha|del|al)\s+" + _OBJETO + r"\b", re.I)
MOTIVO_OMITIDA = ("La IA no incluyó esta pregunta, que en el documento tiene una imagen. "
                  "Revísala: si corresponde, agrégala con su imagen (como pregunta de desarrollo).")
_MAX_CADENA = 3       # preguntas seguidas que comparten una imagen
_CERCA_LINEAS = 8     # sin marca de la IA: la siguiente empieza a ≤ 8 líneas


def _contexto(q: Dict[str, Any]) -> str:
    """El enunciado compartido de la pregunta ("" si no tiene)."""
    return str((q.get("data") or {}).get("contexto") or "").strip()


def _copia_de_imagenes(origen: Dict[str, Any], q: Dict[str, Any]) -> List[Dict[str, str]]:
    return [{**im, "name": f"pregunta{q['num']}-{n}.{im['name'].rsplit('.', 1)[1]}"}
            for n, im in enumerate(origen["data"]["images"][:MAX_POR_PREGUNTA], 1)]


def _es_del_enunciado_compartido(lineas: List[Linea], img: ImagenUbicada, arriba, abajo: Dict[str, Any]) -> bool:
    """La imagen está DENTRO del enunciado compartido que presenta la pregunta de abajo: ese texto empieza después
    de la pregunta de arriba (`arriba` = (posición, pregunta) o None) y antes de la imagen."""
    texto = _contexto(abajo)
    if not texto or (arriba is not None and _contexto(arriba[1]) == texto):
        return False
    inicio = _normalizar(texto.split("\n")[0])
    return any(l.pos < img.inicio and (arriba is None or l.pos > arriba[0]) and _empieza(_normalizar(l.texto), inicio)
               for l in lineas)


def _compartir(questions: List[Dict[str, Any]], inicios: List[Optional[int]]) -> int:
    """Copia la imagen a las preguntas encadenadas (ver 3b del docstring)."""
    copias = 0
    cadena = 0
    for k in range(1, len(questions)):
        q, prev = questions[k], questions[k - 1]
        d, dp = q["data"], prev["data"]
        if d.get("images") or not dp.get("images"):
            cadena = 0
            continue
        # La marca de la IA (comparte_imagen_anterior): en pruebas reales la
        # pone solo en la pregunta encadenada.
        ia = d.get("_comparte_imagen")
        if ia is None:
            cerca = (inicios[k] is not None and inicios[k - 1] is not None
                     and 0 < inicios[k] - inicios[k - 1] <= _CERCA_LINEAS)
            if not (cerca and _YA_MOSTRADO.search(_enunciado(q)) and not _mira_adelante(q)):
                cadena = 0
                continue
        elif not ia:
            cadena = 0
            continue
        # Un grupo con enunciado compartido comparte su imagen entre todas sus preguntas, sin tope.
        if cadena >= _MAX_CADENA and not (_contexto(q) and _contexto(q) == _contexto(prev)):
            continue
        d["images"] = _copia_de_imagenes(prev, q)
        cadena += 1
        copias += 1
    return copias


def _enunciado_omitido(lineas: List[Linea], img: ImagenUbicada, ubicadas, questions) -> Optional[Tuple[str, Optional[int]]]:
    """El enunciado de una pregunta que la IA no devolvió, justo encima de
    una imagen sin dueño, y el número de la pregunta que la precede."""
    arriba = [(pos, q) for pos, _, q in ubicadas if pos < img.inicio]
    desde = arriba[-1][0] if arriba else (img.inicio[0],) + (0.0,) * (len(img.inicio) - 1)
    previa = arriba[-1][1] if arriba else None
    usados = set()
    if previa:
        d = previa["data"]
        usados = {_normalizar(o) for o in (d.get("options") or {}).values()}
        usados |= {_normalizar(v) for k in ("col_a", "col_b", "items") for v in (d.get(k) or {}).values()}
    enunciado_previo = _normalizar(_enunciado(previa)) if previa else ""
    bloque: List[str] = []
    for l in reversed([l for l in lineas if desde < l.pos < img.inicio]):
        n = _normalizar(l.texto)
        if not n or n in usados or (enunciado_previo and n in enunciado_previo):
            break
        bloque.insert(0, l.texto.strip())
        if _NUMERADA.match(l.texto) or es_titulo_de_seccion(l.texto) or len(bloque) >= 4:
            break
    texto = re.sub(r"^\s*(?:pregunta\s*)?\d{1,3}\s*[.):-]\s*", "", " ".join(bloque), flags=re.I).strip()
    texto = re.sub(r"⟦/?[^⟧]*⟧", "", texto)
    # Un título de parte como enunciado: sin «II PARTE:» delante ni «VALOR 25 PTS.» detrás.
    texto = re.sub(r"^\s*(?:[IVXLC]{1,6}|\d{1,2})\s*(?:[.\-–]\s*)?parte\s*[:.\-–]\s*", "", texto, flags=re.I)
    texto = re.sub(r"(?<![\s.,;:])[\s.,;:]*\bvalor\s*(?::\s*)?\d+(?:[.,]\d+)?\s*(?:pts?|puntos)\.?\s*$", "", texto, flags=re.I).strip()
    if len(_normalizar(texto)) < 12:
        return None
    ya = {_normalizar(_enunciado(q)) for q in questions}
    if any(_normalizar(texto) in e for e in ya if e):
        return None
    return texto, (previa["num"] if previa else None)


_PIDE_ALGO = re.compile(r"[?¿]|_{3}|…{2}|\.{5}|:$")


def _encajan_en_la_numeracion(lineas: List[Linea], reclamadas: set, fuera: set) -> set:
    """Los renglones numerados que van en su sitio entre las preguntas que sí llegaron: el 17 detrás del 16 o delante del 18.
    Las instrucciones, la bibliografía o la clave del final llevan su propia numeración (1, 2, 3…) y no encajan."""
    numerados = [(i, int(m.group(1))) for i, x in enumerate(lineas) if i not in fuera and (m := _NUMERADA.match(x.texto))]
    bien = {i for i, _n in numerados if lineas[i].pos in reclamadas}
    for orden, paso in ((numerados, 1), (numerados[::-1], -1)):
        for (i, a), (j, b) in zip(orden, orden[1:]):
            if i in bien and b == a + paso:
                bien.add(j)
    return bien


def candidatas_omitidas_numeradas(questions: List[Dict[str, Any]], ub: Ubicaciones,
                                  max_candidatas: int = 8) -> List[Dict[str, Any]]:
    """
    Líneas numeradas del documento ("17.", "23)") que NINGUNA pregunta
    devuelta por la IA reclama como su propio inicio: casi siempre es una
    pregunta que la IA se saltó entera (visto en la práctica: ~3 de cada 4
    conversiones del parcial de Computación omitían una o dos, casi
    siempre "17. Del siguiente código…" o una encadenada sin número).

    Se usa para pedirle a la IA, en una sola llamada pequeña y dirigida,
    SOLO esas preguntas — ver pipeline._completar_omitidas. Si no hay
    ninguna, o hay más de `max_candidatas` (señal de que algo más general
    salió mal, no de un par de omisiones puntuales), no vale la pena
    intentarlo: se deja como estaba, para que el aviso de "preguntas no
    incluidas" del editor sea la red de seguridad de siempre.

    Cada candidata trae su texto (sin el número ni las marcas ⟦⟧) y el
    número de la pregunta que la precede entre las ya ubicadas (None si
    es la primera del documento), para insertarla en su lugar.
    """
    inicios = _ubicar_preguntas(questions, ub.lineas)
    ubicadas = sorted(((ub.lineas[k].pos, n, q) for n, (q, k) in enumerate(zip(questions, inicios)) if k is not None),
                      key=lambda t: (t[0], t[1]))
    reclamadas = {pos for pos, _, _ in ubicadas}
    ya = {_normalizar(_enunciado(q)) for q in questions} - {""}

    def _opciones(q: Dict[str, Any]) -> set:
        """Normaliza todas las opciones/columnas de una pregunta, para
        distinguir "esta línea numerada es una pregunta nueva" de "esta
        línea numerada es, por casualidad, una de las opciones de la
        pregunta anterior" (visto: un Word que numera sus listas sin
        distinguir pregunta de opción — "1. ¿...?" seguido de "2. Entero
        (int)" — deja la primera opción con el número de una "pregunta 2"
        que en realidad no existe)."""
        d = q.get("data") or {}
        vals = list((d.get("options") or {}).values())
        vals += list((d.get("col_a") or {}).values()) + list((d.get("col_b") or {}).values()) + list((d.get("items") or {}).values())
        return {_normalizar(v) for v in vals} - {""}

    # «1-b, 2-c, 3-lluvia» bajo «Clave de respuestas» empieza con un número, pero no es una pregunta: se le pedía a la IA
    # como si se la hubiera saltado.
    de_la_clave = renglones_con_la_clave([_MARCAS_DE_COLOR.sub("", l.texto) for l in ub.lineas],
                                         {k for k in inicios if k is not None})
    encaja = _encajan_en_la_numeracion(ub.lineas, reclamadas, de_la_clave)
    candidatas: List[Dict[str, Any]] = []
    n = len(ub.lineas)
    i = 0
    while i < n:
        linea = ub.lineas[i]
        if linea.pos in reclamadas or i in de_la_clave or not _NUMERADA.match(linea.texto):
            i += 1
            continue
        anterior = [(pos, q) for pos, _, q in ubicadas if pos < linea.pos]
        opciones_anterior = _opciones(anterior[-1][1]) if anterior else set()
        primera_linea = _normalizar(_NUMERADA.sub("", linea.texto, count=1))
        if primera_linea and primera_linea in opciones_anterior:
            i += 1
            continue
        # El bloque de esta candidata llega hasta la siguiente línea ya
        # reclamada, hasta otra línea numerada, hasta una lista con letras
        # ("a.", "b.": casi siempre columna de un emparejamiento cercano,
        # no continuación de esta candidata) o hasta que aparezca una línea
        # que YA es una opción de otra pregunta (mismo caso que arriba, pero
        # más adelante en el bloque) — lo que venga primero. Tope corto: un
        # bloque real rara vez pasa de unas pocas líneas.
        fin = i + 1
        tope = min(n, i + 8)
        while (fin < tope and ub.lineas[fin].pos not in reclamadas and fin not in de_la_clave
               and not _NUMERADA.match(ub.lineas[fin].texto)
               and not _LETRA_LISTA.match(ub.lineas[fin].texto)
               and _normalizar(ub.lineas[fin].texto) not in opciones_anterior):
            fin += 1
        bloque = " ".join(x.texto.strip() for x in ub.lineas[i:fin])
        texto = re.sub(r"^\s*(?:pregunta\s*)?\d{1,3}\s*[.):-]\s*", "", bloque, flags=re.I).strip()
        texto = re.sub(r"⟦/?[^⟧]*⟧", "", texto).strip()
        norm = _normalizar(texto)
        if len(norm) >= 12 and not any(norm in e for e in ya if e) and (i in encaja or any(_PIDE_ALGO.search(x.texto) and not es_despedida(x.texto) for x in ub.lineas[i:fin])):
            candidatas.append({
                "texto": texto,
                "despues_de": anterior[-1][1]["num"] if anterior else None,
                "pos": linea.pos,
            })
            if len(candidatas) > max_candidatas:
                break
        i = fin
    return candidatas


def asignar_imagenes(questions: List[Dict[str, Any]], ub: Optional[Ubicaciones],
                     omitidas: Optional[List[Dict[str, Any]]] = None) -> int:
    """Pone cada imagen en data["images"] de la pregunta que le corresponde
    (ver el docstring del módulo). Devuelve cuántas se asignaron. Quita de
    cada pregunta la marca interna _comparte_imagen. En `omitidas`, si se
    pasa, agrega las preguntas que la IA no devolvió (3c)."""
    try:
        return _asignar(questions, ub, omitidas) if ub and ub.imagenes else 0
    finally:
        for q in questions:
            (q.get("data") or {}).pop("_comparte_imagen", None)


def _asignar(questions: List[Dict[str, Any]], ub: Ubicaciones, omitidas: Optional[List[Dict[str, Any]]]) -> int:
    inicios = _ubicar_preguntas(questions, ub.lineas, ub.imagenes)
    ubicadas = sorted(((ub.lineas[k].pos, n, q) for n, (q, k) in enumerate(zip(questions, inicios)) if k is not None),
                      key=lambda t: (t[0], t[1]))
    inicios_pos = {pos for pos, _, _ in ubicadas}
    asignadas = 0
    van_antes = _van_antes(ub, ubicadas)
    de_grupo: List[Dict[str, Any]] = []     # primeras preguntas cuya imagen es del enunciado compartido
    for img in ub.imagenes:
        # 1.º la pregunta que empieza en el mismo renglón que la imagen.
        destino = _al_lado(ub.lineas, ubicadas, img)
        if destino is None:
            # 2.º una de sus vecinas. La de arriba solo si nada indica que la
            # imagen es de otra pregunta (una que la IA no devolvió, o la
            # imagen viene después de sus opciones); la de abajo solo si
            # empieza pegada a la imagen.
            arriba = [(pos, q) for pos, _, q in ubicadas if pos < img.inicio]
            abajo = [(pos, q) for pos, _, q in ubicadas if pos > img.fin]
            cand_arriba = (arriba[-1][1] if arriba and not _es_de_otra(
                ub.lineas, arriba[-1][0], img.inicio, arriba[-1][1], inicios_pos) else None)
            cand_abajo = abajo[0][1] if abajo and _pegada(ub.lineas, img.fin, abajo[0][0]) else None
            if abajo and _es_del_enunciado_compartido(ub.lineas, img, arriba[-1] if arriba else None, abajo[0][1]):
                destino = abajo[0][1]
                de_grupo.append(destino)
            elif cand_abajo and id(img) in van_antes and not _mira_adelante(cand_abajo):
                destino = cand_abajo
            elif cand_arriba and cand_abajo:
                destino = _elegir(cand_arriba, cand_abajo)
            elif cand_arriba:
                destino = cand_arriba
            elif cand_abajo and _menciona(cand_abajo) and not _mira_adelante(cand_abajo):
                destino = cand_abajo
        if destino is None:
            hallada = _enunciado_omitido(ub.lineas, img, ubicadas, questions) if omitidas is not None else None
            if hallada:
                texto, despues_de = hallada
                cod = codificar(img.imagen)
                # Varias imágenes bajo el mismo enunciado omitido: una sola pregunta con todas (hasta el máximo).
                previa = next((o for o in omitidas if o.get("recoverable_data", {}).get("stem") == texto), None)
                if previa is not None:
                    imgs = previa["recoverable_data"]["images"]
                    if len(imgs) < MAX_POR_PREGUNTA:
                        imgs.append({"name": f"omitida{omitidas.index(previa) + 1}-{len(imgs) + 1}.{cod['ext']}",
                                     "mime": MIMES[cod["ext"]], "b64": cod["b64"]})
                    continue
                omitidas.append({
                    "num": (despues_de or 0) + 1, "type": "essay",
                    "reasons": [f"{MOTIVO_OMITIDA}"], "preview": texto[:200],
                    "recoverable_data": {"stem": texto, "images": [
                        {"name": f"omitida{len(omitidas) + 1}-1.{cod['ext']}", "mime": MIMES[cod["ext"]], "b64": cod["b64"]}]},
                    "despues_de": despues_de,
                })
                logger.info("Posible pregunta omitida por la IA, con su imagen: %r", texto[:60])
            else:
                logger.info("Imagen sin pregunta que le corresponda con certeza: se omite.")
            continue
        lista = destino["data"].setdefault("images", [])
        if len(lista) >= MAX_POR_PREGUNTA:
            continue
        cod = codificar(img.imagen)
        nombre = f"pregunta{destino['num']}-{len(lista) + 1}.{cod['ext']}"
        lista.append({"name": nombre, "mime": MIMES[cod["ext"]], "b64": cod["b64"]})
        asignadas += 1
    for primera in {id(q): q for q in de_grupo}.values():
        k = next(k for k, q in enumerate(questions) if q is primera)
        for q in questions[k + 1:]:
            if _contexto(q) != _contexto(primera):
                break
            if primera["data"].get("images") and not q["data"].get("images"):
                q["data"]["images"] = _copia_de_imagenes(primera, q)
    if asignadas:
        n = _compartir(questions, inicios)
        if n:
            logger.info("Imagen compartida con %d pregunta(s) encadenada(s).", n)
        _quitar_transcripciones_redundantes(questions, ub.lineas, inicios)
    return asignadas


# ── Validación (llegan del navegador) ──────────────────────────────────────

def errores_imagenes(num: Any, imagenes: Any) -> List[str]:
    """Las imágenes vuelven del editor en /api/generate_xml: se comprueba su
    forma antes de meterlas en el XML (nombre, tipo, base64 y tamaño)."""
    if imagenes is None:
        return []
    if not isinstance(imagenes, list) or len(imagenes) > MAX_POR_PREGUNTA:
        return [f"Error: la Pregunta {num} tiene imágenes no válidas."]
    for im in imagenes:
        if not isinstance(im, dict):
            return [f"Error: la Pregunta {num} tiene imágenes no válidas."]
        nombre, mime, b64 = im.get("name"), im.get("mime"), im.get("b64")
        if not (isinstance(nombre, str) and NOMBRE_VALIDO.match(nombre)
                and mime == MIMES[nombre.rsplit(".", 1)[1]]
                and isinstance(b64, str) and _B64.match(b64)
                and len(b64) * 3 // 4 <= MAX_BYTES_IMAGEN):
            return [f"Error: la Pregunta {num} tiene una imagen no válida."]
    return []
