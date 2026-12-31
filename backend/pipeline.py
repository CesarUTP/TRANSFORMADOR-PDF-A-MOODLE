"""
pipeline.py — Normalización de un documento subido (PDF/TXT) hasta la
respuesta que consume el editor: {questions, answer_key, ...}.

Vive fuera de main.py para que la MISMA lógica la usen tanto los
endpoints HTTP (/api/parse, /api/normalize_with_ai) como el script de
evaluación (tests/eval.py) — así la evaluación mide exactamente lo que
ejecuta la app, no una copia que se pueda desincronizar.

Todas las funciones son síncronas (pdfplumber y la llamada a Gemini
bloquean); main.py las corre en threadpool.
"""

import copy
import dataclasses
import io
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException

from config import ENRICH_PDF_TEXT, NORMALIZER_MODE, NORMALIZER_MODE_AI
# get_api_key ya no se usa aquí (la comprobación la hace el proveedor de IA), pero
# las pruebas lo sustituyen en este módulo: se conserva el nombre.
from credenciales import get_api_key  # noqa: F401
import completar_documento
import confianza
import cotejo
import fidelidad
import formato_documento
import formato_estandar
import ia_proveedor
import markdown_pegado
import ordenar_documento
import origen_docx
import origen_pdf
import originales
from extractor import (
    MAX_IMAGE_PAGES,
    DocumentoDemasiadoGrande,
    comprobar_paginas,
    extract_pages_text,
    extract_pages_enriched_and_tables,
    get_colored_pages,
    join_pages_with_markers,
    extract_text_and_images_from_pdf,
    enderezar_paginas,
    extract_text_from_txt,
    render_all_pages_as_images,
)
from extractor_docx import DocxInvalido, leer_docx
from formatter import verify_and_format, extract_structured, extract_missing, comprobar_cancelacion
from imagenes import asignar_imagenes, candidatas_omitidas_numeradas, extraer_imagenes_pdf
from schema_adapter import adapt, sanear_payload
import mark_resolver
from answer_matching import normalizar_numero, numero_en_palabras, sin_separador_de_miles
from clave_documento import resolver_clave_del_documento
from mark_resolver import (resolve_answer_marks, resolve_code_matching, resolve_inline_matching, resolve_table_marks,
                           resolve_tf_marks)
from modelo import SIN_RESPUESTA
from parser import parse_answer_key, build_questions
from schema_adapter import rellenar_claves_desde_tabla
from validator import (
    solo_falta_la_respuesta,
    partition_questions,
    pre_validate_raw_text,
    estimate_notice_count,
    estimate_expected_questions,
)

logger = logging.getLogger(__name__)

# Aviso genérico cuando el PDF tiene texto en color pero todavía no se sabe
# (o no se pudo determinar) si ese color marca respuestas. _marks_notice lo
# reemplaza por uno concreto cuando las marcas se resolvieron en código.
COLOR_MARKS_NOTICE = "Hay marcas de color que no se pudieron leer. Revisa las preguntas marcadas «Revisar»."

# Un PDF escaneado no tiene capa de texto: ni el color ni ninguna otra marca se
# puede leer en código, solo la ve el modelo en la imagen. Medido (tests/eval x10,
# marcas en rojo contrafácticas): devolvió lo que él cree correcto en 8,7 de 9
# preguntas en vez de lo que el docente marcó. El aviso lo dice sin rodeos.
SCANNED_MARKS_NOTICE = (
    "Escaneado: verifica cada respuesta contra el original. La IA puede cambiar una marca por lo que cree correcto."
)

# Nombre de la marca en el aviso: cualquier color es simplemente "color".
_MARK_LABELS = {"resaltado": "resaltado", "subrayado": "subrayado", "negrita": "negrita", "mixta": "marcas",
                "marca escrita": "la marca escrita junto a la opción"}


def _marks_notice(mark: Any, applied: int, n_table: int, n_uncertain: int,
                  fallback: Any, n_tf: int = 0, n_codigos: int = 0) -> Any:
    """Aviso corto cuando las respuestas salieron de marcas del documento
    (color, resaltado, subrayado, negrita o X en un cuadro). applied y
    n_table cuentan las preguntas que llegan al editor con la respuesta
    leída de la marca; n_uncertain no se usa en el texto (esas preguntas ya
    llevan su propia marca «Revisar»)."""
    kinds = []
    if mark and applied:
        kinds.append(_MARK_LABELS.get(mark, "color"))
    if n_table:
        kinds.append("cuadro con X")
    if n_codigos:
        kinds.append("las letras escritas en el pareo")
    if n_tf:
        kinds.append("marca en verdadero/falso")
    if not kinds:
        return fallback
    lista = kinds[0] if len(kinds) == 1 else ", ".join(kinds[:-1]) + " y " + kinds[-1]
    return f"Respuestas identificadas por {lista}. Revísalas antes de aprobar."


_COLOR_HINT_MIN_LEN = 20  # evita anclar con un enunciado demasiado corto/genérico

# Recibe eventos de avance para la pantalla de carga (ver main.py, los
# endpoints *_stream). Nunca es obligatorio: sin él, el flujo es idéntico.
ProgressCallback = Optional[Callable[[Dict[str, Any]], None]]


def _emit(progress: ProgressCallback, **event: Any) -> None:
    if progress is None:
        return
    try:
        progress(event)
    except Exception:  # noqa: BLE001 — un aviso de progreso nunca debe romper la conversión
        logger.debug("No se pudo emitir un evento de progreso", exc_info=True)


def _ai_progress(progress: ProgressCallback, expected: int):
    """Adapta el conteo de preguntas que reporta formatter al evento que
    consume la pantalla de carga."""
    if progress is None:
        return None
    return lambda done: _emit(progress, type="progress", done=done, expected=expected)


def _ai_retry(progress: ProgressCallback):
    """Aviso de "esperando y reintentando" (Google saturado, límite por
    minuto): la pantalla lo muestra para que no parezca que se colgó."""
    if progress is None:
        return None
    return lambda message: _emit(progress, type="stage", key="retry", message=message)


def _tag_color_review_hints(valid_questions: List[Dict[str, Any]], colored_pages_text: List[str]) -> None:
    """
    Marca in-place cada pregunta multichoice cuya página de origen tenía
    texto de color, agregando data["color_review_hint"] = True. Se ubica la
    página de origen por coincidencia del ENUNCIADO (no de las opciones:
    muchos exámenes reutilizan el mismo set de opciones A/B/C/D en varias
    preguntas distintas — anclar por opción daba falsos positivos casi
    universales; el enunciado, en cambio, es prácticamente único por
    pregunta). Es un heurístico aproximado, no exacto, ya que el prefiltro
    de IA renumera y reescribe el documento (ver REGLA 7) y no conserva de
    qué página vino cada pregunta. Sirve solo para dirigir la revisión
    manual del usuario, no para bloquear nada, así que un falso positivo
    ocasional no es grave.
    """
    normalized_pages = [" ".join(t.split()).lower() for t in colored_pages_text]

    for q in valid_questions:
        if q.get("type") != "multichoice":
            continue
        stem = (q.get("data") or {}).get("stem", "")
        candidate = " ".join(stem.split()).lower()
        if len(candidate) < _COLOR_HINT_MIN_LEN:
            continue
        if any(candidate in page_text for page_text in normalized_pages):
            q["data"]["color_review_hint"] = True


def _mensaje_error_pdf(exc: Exception) -> Optional[str]:
    """Mensaje claro y en español para un fallo conocido al abrir/leer un PDF
    (None si no se reconoce). Antes se mostraba «Error al extraer el texto del
    archivo: » con el detalle vacío (pdfminer lanza PDFPasswordIncorrect sin
    mensaje)."""
    cadena = list(_cadena_de_excepciones(exc))
    if any(type(e).__name__ in ("PDFPasswordIncorrect", "PDFEncryptionError") or "password" in str(e).lower()
           for e in cadena):
        return ("El PDF está protegido con contraseña y no se puede leer. Ábrelo con la contraseña, "
                "quítale la protección (por ejemplo, «Imprimir» → «Guardar como PDF») y súbelo de nuevo.")
    if any(type(e).__name__ in ("PDFSyntaxError", "PSEOF", "PSSyntaxError", "PDFException", "PDFNoValidXRef",
                                "PDFTextExtractionNotAllowed", "PdfminerException", "PDFObjectNotFound",
                                "PDFXRefFallback", "PdfiumError") for e in cadena):
        return ("El PDF parece dañado o no se puede leer. Ábrelo en un lector de PDF y vuelve a guardarlo "
                "(«Imprimir» → «Guardar como PDF»), o prueba con otra copia del archivo.")
    return None


def _cadena_de_excepciones(exc: BaseException, profundidad: int = 5):
    """La excepción y las que lleva dentro: pdfplumber envuelve la de pdfminer
    en PdfminerException (con la causa en args[0] y str() vacío), así que
    mirar solo el tipo de afuera confundía «con contraseña» con «dañado»."""
    vistas = set()
    pendientes = [(exc, 0)]
    while pendientes:
        actual, nivel = pendientes.pop(0)
        if id(actual) in vistas or nivel > profundidad:
            continue
        vistas.add(id(actual))
        yield actual
        hijos = [a for a in getattr(actual, "args", ()) if isinstance(a, BaseException)]
        hijos += [e for e in (actual.__cause__, actual.__context__) if e is not None]
        pendientes.extend((h, nivel + 1) for h in hijos)


def _detalle_lectura(exc: Exception) -> str:
    """Detalle para el docente: el mensaje conocido o, si no se reconoce, uno sin el texto de la librería (viene en
    inglés: «'NoneType' object is not iterable»). El detalle técnico queda en el registro."""
    if isinstance(exc, DocumentoDemasiadoGrande):
        return str(exc)
    return _mensaje_error_pdf(exc) or "El archivo está dañado y no se puede leer. Ábrelo, guárdalo de nuevo y súbelo otra vez."


def _comprobar_clave() -> None:
    """Sin la credencial del proveedor de IA no hay conversión con IA posible (cada proveedor sabe qué le falta:
    ver ia_proveedor.comprobar_listo)."""
    try:
        ia_proveedor.proveedor_actual().comprobar_listo()
    except ia_proveedor.IASinClaveError as exc:
        raise HTTPException(status_code=503, detail=exc.mensaje)
    except ia_proveedor.ErrorConfiguracionIA as exc:
        raise HTTPException(status_code=503, detail=str(exc))


def _que_es(raw: bytes) -> Optional[tuple]:
    """(lo que es el archivo por dentro, su terminación o None si no se puede convertir); None si no se reconoce."""
    inicio = raw[:1024]
    if b"%PDF-" in inicio:
        return "un PDF", ".pdf"
    if inicio.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                nombres = z.namelist()
        except Exception:  # noqa: BLE001 — cortado: lo dirá la lectura del Word
            return None
        for carpeta, que, terminacion in (("word/", "un documento de Word", ".docx"), ("xl/", "una hoja de Excel", None),
                                          ("ppt/", "una presentación de PowerPoint", None)):
            if any(n.startswith(carpeta) for n in nombres):
                return que, terminacion
        return ("un documento de OpenOffice", None) if "content.xml" in nombres else ("un archivo comprimido", None)
    if inicio.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "un Word antiguo (.doc) o con contraseña", None
    if inicio.lstrip()[:5] == b"{\\rtf":
        return "un documento RTF", None
    if inicio.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"II*\x00", b"MM\x00*")) or inicio[4:12] in (b"ftypheic", b"ftypmif1"):
        return "una imagen", None
    if re.match(rb"(?:\xef\xbb\xbf)?\s{0,50}(?:<!doctype html|<html)", inicio, re.IGNORECASE):
        return "una página web", None
    return None


def _comprobar_que_es_lo_que_dice(raw: bytes, suffix: str) -> None:
    """Un archivo con la terminación cambiada (un PDF guardado como .txt) mandaba a la IA sus bytes como si fueran texto,
    o solo se decía que estaba dañado. Se dice qué es y qué hacer."""
    real = _que_es(raw)
    if real is None:
        try:
            es_texto = suffix != ".txt" and b"\x00" not in raw[:4096] and len(raw[:4096].decode("utf-8", "ignore").split()) > 20
        except Exception:  # noqa: BLE001
            es_texto = False
        if not es_texto or raw[:2] == b"PK" or b"obj" in raw[:4096]:
            return
        real = ("texto sin formato", ".txt")
    que, terminacion = real
    if terminacion == suffix or (suffix == ".docx" and "antiguo" in que):
        return                                  # el .doc antiguo ya tiene su mensaje (extractor_docx.leer_docx)
    arreglo = (f"Cámbiale la terminación a {terminacion} y súbelo de nuevo." if terminacion else
               "Ponla en un documento de Word o en un PDF y súbelo." if que == "una imagen" else
               "Ábrelo con su programa, guárdalo como PDF y súbelo de nuevo.")
    raise HTTPException(status_code=422, detail=f"El archivo termina en {suffix}, pero por dentro es {que}. {arreglo}")


def _comprobar_entrada(raw_bytes: bytes, suffix: str, exigir_clave: bool = True) -> None:
    """Antes de leer el documento (lo más caro después de la IA): sin la credencial del proveedor no hay conversión
    posible, y un PDF con demasiadas páginas se rechaza sin procesarlo. `exigir_clave=False` deja la credencial para
    después: un TXT en el formato de Cátedra se convierte sin IA (ver _sin_ia_si_formato_estandar)."""
    _comprobar_que_es_lo_que_dice(raw_bytes, suffix)
    if exigir_clave:
        _comprobar_clave()
    if suffix == ".pdf":
        try:
            comprobar_paginas(raw_bytes)
        except DocumentoDemasiadoGrande as exc:
            raise HTTPException(status_code=413, detail=str(exc))
        except Exception as exc:  # noqa: BLE001
            # Con contraseña se avisa de inmediato y con claridad; cualquier
            # otro PDF dañado lo informa la extracción, como siempre.
            mensaje = _mensaje_error_pdf(exc)
            if mensaje and "contraseña" in mensaje:
                raise HTTPException(status_code=422, detail=mensaje)


def _hay_marca_de_respuestas(marks, respaldo: bool) -> bool:
    """¿El documento marca de verdad las respuestas (color, resaltado,
    subrayado, negrita)? Es lo que decide si vale la pena el reintento de
    calidad de la IA (hasta 3 llamadas completas): antes bastaba CUALQUIER
    texto no gris (un encabezado azul) o cualquier página con una imagen o
    fórmulas. Usa el mismo criterio que mark_resolver aplicará después: una
    marca que se repite en al menos 2 líneas cortas con aspecto de opción.
    Sin texto enriquecido no se puede saber: se usa `respaldo`."""
    if not marks:
        return respaldo
    try:
        return mark_resolver.detectar_marca(marks[0]) is not None
    except Exception:  # noqa: BLE001 — sin poder decidir, el comportamiento de siempre
        logger.debug("No se pudo detectar la marca de respuestas", exc_info=True)
        return respaldo


def _aviso_paginas(total: int, enviadas: int, hay_texto: bool) -> Optional[str]:
    """Aviso cuando solo las primeras `enviadas` de `total` páginas llegaron a
    la IA como imagen. En un escaneado (sin texto) el resto se pierde por
    completo, y como no hay texto no había forma de estimar cuántas preguntas
    faltaban (completeness_notice nunca saltaba)."""
    if total <= enviadas:
        return None
    if hay_texto:
        return (f"El PDF tiene {total} páginas y solo las primeras {enviadas} se enviaron a la IA como imagen "
                "(el texto de todas sí se leyó). Revisa que no falte nada en las últimas páginas: "
                "código en captura, imágenes o marcas de color.")
    return (f"El PDF tiene {total} páginas, pero solo las primeras {enviadas} se pudieron leer como imagen: "
            f"las preguntas de las páginas {enviadas + 1} a {total} NO están en el resultado. "
            f"Divide la evaluación en partes de hasta {enviadas} páginas y conviértelas por separado.")


def _aviso_imagenes(docx) -> Optional[str]:
    """Las imágenes de un Word que no se pudieron abrir (formato antiguo, gráficos de Word): se perdían sin decirlo."""
    n = docx.imagenes_sin_leer if docx is not None else 0
    if not n:
        return None
    return (("Una imagen de tu Word no se pudo leer" if n == 1 else f"{n} imágenes de tu Word no se pudieron leer")
            + " (formato antiguo, o un gráfico o diagrama de Word). Revisa las preguntas que las llevan, o guarda el Word "
              "como PDF y conviértelo.")


def _aviso_sin_leer(paginas: List[int]) -> Optional[str]:
    """Aviso de las páginas que son solo una imagen y no cupieron: sus preguntas no están en el resultado."""
    if not paginas:
        return None
    lista = ", ".join(str(n) for n in paginas[:12]) + ("…" if len(paginas) > 12 else "")
    cuales = f"La página {lista} es una imagen y no se leyó" if len(paginas) == 1 else f"Las páginas {lista} son imágenes y no se leyeron"
    return f"{cuales}: sus preguntas no están en el resultado. Divide el documento en partes más pequeñas."


def _adjuntar_original(resultado: Dict[str, Any], raw_bytes: bytes, filename: str, docx=None) -> Dict[str, Any]:
    """«Revisión con el original»: si el documento es un PDF, el servidor lo conserva
    en memoria (ver originales.py) y la respuesta lleva su `original_id`. Nada del
    examen original va al Historial. Con un Word (3.26) se guarda su vista (párrafos,
    tablas e imágenes reducidas) y cada pregunta lleva `bloques`; el TXT no tiene original."""
    sufijo = Path(filename).suffix.lower()
    # Código, tablas y énfasis del documento (3.28): solo formato, por código; si algo falla, el texto queda como está.
    try:
        n = formato_documento.aplicar(resultado.get("questions") or [], raw_bytes, filename)
        if n:
            logger.info("Formato del documento conservado en %d pregunta(s).", n)
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo conservar el formato del documento: %s", exc)
    if sufijo == ".pdf":
        ident = originales.guardar(raw_bytes)
        if ident:
            resultado["original_id"] = ident
    elif sufijo == ".docx":
        try:
            docx = docx or leer_docx(raw_bytes)
            ubicadas = origen_docx.ubicar_preguntas(docx.bloques_planos, resultado.get("questions") or [])
            ident = originales.guardar_vista(origen_docx.construir_vista(docx))
        except Exception as exc:  # noqa: BLE001 — sin vista del original, la conversión sigue igual
            logger.warning("No se pudo preparar la vista del Word original: %s", exc)
            return resultado
        if ident:
            resultado["original_id"] = ident
            resultado["original_tipo"] = "docx"
            for q in resultado.get("questions") or []:
                lugar = ubicadas.get(q.get("num"))
                if lugar and isinstance(q.get("data"), dict):
                    q["data"]["bloques"] = lugar
    return resultado


def parse_document(raw_bytes: bytes, filename: str, progress: ProgressCallback = None,
                   ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if Path(filename).suffix.lower() == ".pdf":
        raw_bytes = enderezar_paginas(raw_bytes)
    leido: Dict[str, Any] = {}              # el Word ya leído, para no leerlo dos veces
    resultado = _parse_document(raw_bytes, filename, progress, ia_cache, leido)
    return _adjuntar_original(resultado, raw_bytes, filename, leido.get("docx"))


def _sin_markdown(marks):
    """Las páginas de un PDF hecho con el Markdown a la vista, sin sus signos y con sus tablas (ver markdown_pegado.py)."""
    limpias = markdown_pegado.limpiar_paginas(marks[0]) if marks and marks[0] else None
    if not limpias:
        return marks
    return ([x.rico for x in limpias], list(marks[1] or []) + [t for x in limpias for t in x.tablas], *marks[2:])


def _renglones_sin_markdown(ubicaciones) -> None:
    """Los renglones con los que se ubican las preguntas y sus imágenes, también sin los signos de Markdown."""
    for linea in (ubicaciones.lineas if ubicaciones else ()):
        linea.texto = markdown_pegado.renglon(linea.texto)


def _parse_document(raw_bytes: bytes, filename: str, progress: ProgressCallback = None,
                    ia_cache: Optional[Dict[str, Any]] = None, leido: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Flujo de /api/parse: texto (+ imágenes de páginas con imagen incrustada).

    ia_cache: diccionario opcional donde se guarda lo que respondió la IA. Si
    el llamador reintenta tras un fallo del postproceso (main.py), pasa el
    MISMO diccionario y la IA no se vuelve a llamar (un error determinista en
    el postproceso costaba el doble de llamadas)."""
    suffix = Path(filename).suffix.lower()
    if suffix not in (".pdf", ".txt", ".docx"):
        raise HTTPException(
            status_code=400,
            detail=f"Formato no soportado '{suffix}'. Se aceptan archivos .pdf, .docx (Word) o .txt.",
        )
    _comprobar_entrada(raw_bytes, suffix, exigir_clave=suffix != ".txt")

    # ── Extraer texto (+ imágenes de páginas con contenido visual) ─────
    # Las imágenes son solo de páginas que de verdad tienen una incrustada
    # (código en captura, texto marcado por color) — no se renderiza el
    # documento completo.
    _emit(progress, type="stage", key="extract", message="Leyendo el documento…")
    page_images: list = []
    # Imágenes de las preguntas, con el texto que las precede: después de la
    # IA se asignan a su pregunta y llegan a Moodle (ver imagenes.py).
    imagenes_preguntas = None
    docx = None
    limpio_txt = None             # el TXT sin sus signos de Markdown (ver markdown_pegado.py)
    sin_leer: List[int] = []      # páginas sin texto que no cupieron como imagen
    con_senales: List[int] = []   # páginas donde se ve algo que podría señalar una respuesta y no está en el texto
    paginas_texto = None          # el texto de cada página del PDF (para la comprobación de fidelidad)
    try:
        if suffix == ".pdf":
            full_text, page_images, paginas_texto = extract_text_and_images_from_pdf(
                raw_bytes, con_paginas=True, sin_leer=sin_leer, con_senales=con_senales)
            try:
                imagenes_preguntas = extraer_imagenes_pdf(raw_bytes)
            except Exception as exc:  # noqa: BLE001 — sin imágenes, la conversión sigue igual
                logger.warning("No se pudieron extraer las imágenes de '%s': %s", filename, exc)
        elif suffix == ".docx":
            docx = leer_docx(raw_bytes)
            if leido is not None:
                leido["docx"] = docx
            full_text = docx.texto_plano
            imagenes_preguntas = docx.ubicaciones
            # Las mismas imágenes van a la IA (código en captura, gráficos).
            page_images = [im.imagen for im in docx.ubicaciones.imagenes[:MAX_IMAGE_PAGES]]
            limpio = markdown_pegado.limpiar(docx.texto_enriquecido)
            if limpio:                      # el chat de una IA pegado en Word, con sus «##», «**» y «| a | b |»
                docx = dataclasses.replace(docx, texto_plano=limpio.plano, texto_enriquecido=limpio.rico,
                                           tablas=docx.tablas + limpio.tablas)
                full_text = limpio.plano
                _renglones_sin_markdown(imagenes_preguntas)
        else:
            full_text = extract_text_from_txt(raw_bytes)
            limpio_txt = markdown_pegado.limpiar(full_text)
            if limpio_txt:
                full_text = limpio_txt.plano
    except DocxInvalido as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.error("Error extrayendo texto de '%s': %s", filename, exc, exc_info=True)
        raise HTTPException(status_code=422, detail=_detalle_lectura(exc))

    if not full_text.strip():
        raise HTTPException(
            status_code=422,
            detail="El archivo no contiene texto legible.",
        )

    # ── Aviso informativo (no bloqueante): respuestas marcadas por color ──
    # colored_pages_text también se usa para marcar INDIVIDUALMENTE las
    # preguntas cuya página de origen tiene esa marca (ver
    # _tag_color_review_hints), en vez de un solo aviso genérico.
    # colored_page_numbers se calcula aquí mismo (mismo pdfplumber.open())
    # y se reutiliza más abajo en el modo JSON — antes se recalculaba con
    # una segunda pasada por todo el PDF (_colored_pages) más adelante.
    color_marks_notice = None
    colored_pages_text: list = []
    colored_page_numbers: List[int] = []
    if suffix == ".pdf":
        try:
            colored_page_numbers, colored_pages_text = get_colored_pages(raw_bytes)
            if colored_pages_text:
                color_marks_notice = COLOR_MARKS_NOTICE
        except Exception as exc:
            logger.warning("No se pudo chequear texto de color en '%s': %s", filename, exc)

    # ── Pre-validación local ─────────────────────────────────────────────
    try:
        pre_validate_raw_text(full_text)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": "Validación previa fallida:", "errors": [str(exc)]},
        )

    # Cuántas preguntas parece tener el documento ORIGINAL (antes de la IA)
    # — solo para poder avisar si el prefiltro terminó devolviendo bastantes
    # menos de las esperadas.
    estimated_question_count = estimate_notice_count(full_text)

    # ── Un TXT que YA está en el formato de Cátedra no necesita la IA ────────
    # Caso del usuario (4-dic-2026): un TXT con «Pregunta N:» y la tabla RESPUESTAS tardaba un minuto «ordenando las
    # preguntas»; el lector local lo arma entero en centésimas. Solo si lo arma completo y sin dudas; si no, la IA.
    if suffix == ".txt" and not (ia_cache and ("payload" in ia_cache or "texto" in ia_cache)):
        rapido = _sin_ia_si_formato_estandar(filename, full_text, estimated_question_count)
        if rapido is not None:
            _emit(progress, type="stage", key="review", message="El archivo ya viene ordenado: revisando las respuestas…")
            return rapido
    if suffix == ".txt":
        _comprobar_clave()       # este TXT sí necesita la IA

    # ── Gemini prefiltro: normalizar estructura ──────────────────────────
    if suffix == ".pdf":
        marks = _sin_markdown(_deterministic_marks(raw_bytes))
        if marks and paginas_texto and (limpias := markdown_pegado.limpiar_paginas(paginas_texto)):
            paginas_texto = [x.plano for x in limpias]
            _renglones_sin_markdown(imagenes_preguntas)
            full_text = "".join(t + "\n" for t in paginas_texto if t)
    elif docx is not None:
        # Word ya trae sus marcas y tablas: mismo formato que un PDF de una página.
        marks = ([docx.texto_enriquecido], docx.tablas)
    else:
        # Un TXT no tiene colores, pero sí marcas escritas («X», «*», «(correcta)»), la clave al final o
        # «Respuesta: b» debajo de cada pregunta: el código las lee igual (ver clave_documento.py).
        marks = ([limpio_txt.rico], limpio_txt.tablas) if limpio_txt else ([full_text], [])

    comprobar_cancelacion()
    expected = estimate_expected_questions(full_text)
    # El reintento de calidad de la IA solo si el documento marca de verdad
    # las respuestas (ver _hay_marca_de_respuestas).
    reintento_calidad = _hay_marca_de_respuestas(marks, bool(colored_pages_text))
    en_cache = ia_cache is not None and ("payload" in ia_cache or "texto" in ia_cache)
    if not en_cache:
        _emit(progress, type="stage", key="ai", mode=NORMALIZER_MODE, expected=expected,
              images=len(page_images), message="La IA está ordenando las preguntas…")
    on_ai = _ai_progress(progress, expected)

    if NORMALIZER_MODE == "json":
        if ia_cache is not None and "payload" in ia_cache:
            logger.info("Reintento del postproceso: se reutiliza la respuesta de la IA ya obtenida.")
        else:
            if suffix == ".pdf":
                model_text = _model_text_json(raw_bytes, marks)
            elif docx is not None:
                model_text = join_pages_with_markers([docx.texto_enriquecido])
            else:
                model_text = marks[0][0]
            payload = extract_structured(model_text, page_images, progress=on_ai, on_retry=_ai_retry(progress),
                                       permitir_reintento_calidad=reintento_calidad)
            payload = _completar_omitidas(payload, imagenes_preguntas, page_images, _ai_retry(progress),
                                          marks[0] if marks else ())
            if ia_cache is not None:
                ia_cache["payload"] = payload
        comprobar_cancelacion()
        _emit(progress, type="stage", key="review", message="Revisando respuestas y marcas del documento…")
        # Copia: el postproceso (adapt…) puede modificar el payload, y si hay
        # que reintentarlo tiene que partir de la respuesta original de la IA.
        payload = copy.deepcopy(ia_cache["payload"]) if ia_cache is not None else payload
        return _finalize_structured(
            filename, payload,
            estimated_question_count, colored_pages_text, color_marks_notice,
            colored_page_numbers, marks, imagenes_preguntas,
            pdf_bytes=raw_bytes if suffix == ".pdf" else None,
            texto_documento=full_text,
            paginas_documento=paginas_texto,
            aviso_paginas=_aviso_sin_leer(sin_leer) or _aviso_imagenes(docx),
            con_imagenes=bool(page_images), con_senales=con_senales if suffix == ".pdf" else None,
        )

    if ia_cache is not None and "texto" in ia_cache:
        logger.info("Reintento del postproceso: se reutiliza la respuesta de la IA ya obtenida.")
    else:
        model_text = "\n".join(marks[0]) if marks else full_text
        resultado_ia = verify_and_format(model_text, page_images, progress=on_ai, on_retry=_ai_retry(progress),
                                         permitir_reintento_calidad=reintento_calidad)
        if ia_cache is not None:
            ia_cache["texto"] = resultado_ia
        else:
            ia_cache = {"texto": resultado_ia}
    reformatted_text, was_reformatted = ia_cache["texto"]
    comprobar_cancelacion()
    _emit(progress, type="stage", key="review", message="Revisando respuestas y marcas del documento…")

    return finalize_parse_response(
        filename, full_text, reformatted_text, was_reformatted,
        estimated_question_count, colored_pages_text, color_marks_notice, marks,
        pdf_bytes=raw_bytes if suffix == ".pdf" else None,
    )


_ENCABEZADO_PREGUNTA = re.compile(r"^[^\S\n]*Pregunta\s+(\d+)\s*:", re.M | re.I)


_OPCION_MAYUSCULA = re.compile(r"^[^\S\n]*[A-Z][.)]\s+\S", re.M)


def _formas_coinciden(full_text: str, clave: Dict[int, dict]) -> bool:
    """Que la forma de cada pregunta cuadre con el tipo de su fila en RESPUESTAS: la selección múltiple trae opciones
    «A.», el emparejamiento sus columnas y «Completar» sus espacios [A: …]; ninguna otra trae opciones «A.»."""
    cuerpo = full_text.split("RESPUESTAS")[0]
    partes = _ENCABEZADO_PREGUNTA.split(cuerpo)
    bloques = {int(partes[i]): partes[i + 1] for i in range(1, len(partes) - 1, 2)}
    for num, fila in clave.items():
        texto, tipo = bloques.get(num, ""), fila.get("type")
        # Las letras de una Columna B o de los «Elementos:» también pueden venir en mayúscula: no son opciones.
        opciones = len(_OPCION_MAYUSCULA.findall(re.split(r"^[^\S\n]*(?:Columna[^\S\n]+A|Elementos)\b", texto, maxsplit=1, flags=re.M | re.I)[0])) >= 2
        if (tipo == "multichoice") != opciones:
            return False
        if tipo == "matching" and "columna" not in texto.lower():
            return False
        elementos = re.search(r"^[^\S\n]*Elementos[^:\n]{0,80}:[ \t]*$", texto, re.M | re.I)
        if tipo != "ordering" and elementos or tipo == "ordering" and not (elementos or re.search(r"^[^\S\n]*b[.)][^\S\n]+\S", texto, re.M)):
            return False
        if tipo == "cloze" and not re.search(r"\[[A-Z]\s*:", texto):
            return False
    return True


def _sin_ia_si_formato_estandar(filename: str, full_text: str, estimated_question_count: int) -> Optional[Dict[str, Any]]:
    """El resultado sin llamar a la IA si el texto ya está en el formato de Cátedra (el de la Guía → Formato):
    «Pregunta 1:», «Pregunta 2:»… en orden, una sección RESPUESTAS con una fila por pregunta, y el lector local arma
    TODAS con su clave y su tipo, sin omitidas ni avisos de faltantes. Las justificaciones y los enunciados compartidos se
    sacan antes (formato_estandar) y ninguna palabra se puede quedar fuera. Ante cualquier duda, None (se usa la IA)."""
    try:
        numeros = [int(n) for n in _ENCABEZADO_PREGUNTA.findall(full_text)]
        if not numeros or numeros != list(range(1, len(numeros) + 1)) or "RESPUESTAS" not in full_text:
            return None
        separado = formato_estandar.separar(full_text)
        if separado is None:
            return None
        texto = separado.texto
        clave = parse_answer_key(texto)
        if sorted(clave) != numeros:
            return None
        resultado = finalize_parse_response(filename, texto, texto, False, estimated_question_count, [], None)
        preguntas = resultado.get("questions") or []
        if (len(preguntas) != len(numeros) or resultado.get("skipped_questions") or resultado.get("completeness_notice")
                or any(clave.get(q.get("num"), {}).get("type") != q.get("type") for q in preguntas)):
            return None
        if not _formas_coinciden(texto, clave) or not formato_estandar.completo(texto, preguntas):
            return None
        formato_estandar.poner(preguntas, separado)
        logger.info("'%s' ya venía en el formato de Cátedra: %d preguntas sin usar la IA.", filename, len(preguntas))
        return resultado
    except Exception as exc:  # noqa: BLE001 — cualquier sorpresa: el camino de siempre, con la IA
        logger.info("El TXT no se pudo leer sin la IA (%s): se usa la IA.", exc)
        return None


def normalize_document_with_ai(raw_bytes: bytes, filename: str, progress: ProgressCallback = None,
                               ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if Path(filename).suffix.lower() == ".pdf":
        raw_bytes = enderezar_paginas(raw_bytes)
    return _adjuntar_original(_normalize_document_with_ai(raw_bytes, filename, progress, ia_cache), raw_bytes, filename)


def _normalize_document_with_ai(raw_bytes: bytes, filename: str, progress: ProgressCallback = None,
                                ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Flujo de /api/normalize_with_ai: renderiza el documento COMPLETO como
    imágenes y deja que Gemini lo lea visualmente, sin depender de que el
    PDF tenga una capa de texto extraíble (PDF escaneado, o con contenido
    visual que el modo normal no capturó).

    ia_cache: ver parse_document.
    """
    suffix = Path(filename).suffix.lower()
    if suffix != ".pdf":
        raise HTTPException(
            status_code=400,
            detail="Normalizar con IA solo aplica a archivos .pdf (un .txt ya es texto plano).",
        )
    _comprobar_entrada(raw_bytes, suffix)

    _emit(progress, type="stage", key="extract", message="Preparando las páginas del documento…")
    try:
        paginas_texto = extract_pages_text(raw_bytes)          # lo mismo que extract_text_from_pdf, por página
        full_text = "".join(t + "\n" for t in paginas_texto if t)
        page_images, total_paginas = render_all_pages_as_images(raw_bytes, con_total=True)
        colored_page_numbers, colored_pages_text = get_colored_pages(raw_bytes)
    except Exception as exc:
        logger.error("Error extrayendo contenido de '%s' para normalizar: %s", filename, exc, exc_info=True)
        raise HTTPException(status_code=422, detail=_detalle_lectura(exc))

    if not full_text.strip() and not page_images:
        raise HTTPException(
            status_code=422,
            detail="No se pudo extraer ningún contenido (ni texto ni páginas) del archivo.",
        )

    if not full_text.strip():
        color_marks_notice = SCANNED_MARKS_NOTICE
    else:
        color_marks_notice = COLOR_MARKS_NOTICE if colored_pages_text else None
    # Páginas que no llegaron a la IA (el PDF pasa del tope de páginas como imagen).
    aviso_paginas = _aviso_paginas(total_paginas, len(page_images), bool(full_text.strip()))
    if aviso_paginas:
        logger.warning("'%s': %d páginas, solo %d enviadas como imagen.", filename, total_paginas, len(page_images))

    # Sin pre_validate_raw_text aquí a propósito: esa validación exige
    # indicios de "pregunta"/"respuesta" en el TEXTO extraído, pero en el
    # caso escaneado (la razón de ser de este flujo) ese texto está vacío
    # por definición — toda la lectura depende de las imágenes.
    estimated_question_count = estimate_notice_count(full_text)

    comprobar_cancelacion()
    marks = _sin_markdown(_deterministic_marks(raw_bytes))
    # En un escaneado no hay texto del que estimar cuántas preguntas vienen:
    # expected=0 y la pantalla muestra solo el avance, sin "de ~N".
    expected = estimate_expected_questions(full_text) if full_text.strip() else 0
    reintento_calidad = _hay_marca_de_respuestas(marks, bool(colored_pages_text))
    en_cache = ia_cache is not None and ("payload" in ia_cache or "texto" in ia_cache)
    if not en_cache:
        _emit(progress, type="stage", key="ai", mode=NORMALIZER_MODE_AI, expected=expected,
              images=len(page_images), message="La IA está leyendo las páginas del documento…")
    on_ai = _ai_progress(progress, expected)

    if NORMALIZER_MODE_AI == "json":
        if ia_cache is not None and "payload" in ia_cache:
            logger.info("Reintento del postproceso: se reutiliza la respuesta de la IA ya obtenida.")
        else:
            model_text = _model_text_json(raw_bytes, marks)
            payload = extract_structured(model_text, page_images, progress=on_ai, on_retry=_ai_retry(progress),
                                       permitir_reintento_calidad=reintento_calidad)
            if ia_cache is not None:
                ia_cache["payload"] = payload
        comprobar_cancelacion()
        _emit(progress, type="stage", key="review", message="Revisando respuestas y marcas del documento…")
        payload = copy.deepcopy(ia_cache["payload"]) if ia_cache is not None else payload
        return _finalize_structured(
            filename, payload,
            estimated_question_count, colored_pages_text, color_marks_notice,
            colored_page_numbers, marks, aviso_paginas=aviso_paginas, pdf_bytes=raw_bytes,
            escaneado=not full_text.strip(),
            texto_documento=full_text,
            paginas_documento=paginas_texto,
        )

    if ia_cache is not None and "texto" in ia_cache:
        logger.info("Reintento del postproceso: se reutiliza la respuesta de la IA ya obtenida.")
    else:
        resultado_ia = verify_and_format(full_text, page_images, progress=on_ai, on_retry=_ai_retry(progress),
                                         permitir_reintento_calidad=reintento_calidad)
        if ia_cache is not None:
            ia_cache["texto"] = resultado_ia
        else:
            ia_cache = {"texto": resultado_ia}
    reformatted_text, was_reformatted = ia_cache["texto"]
    comprobar_cancelacion()
    _emit(progress, type="stage", key="review", message="Revisando respuestas y marcas del documento…")

    return finalize_parse_response(
        filename, full_text, reformatted_text, was_reformatted,
        estimated_question_count, colored_pages_text, color_marks_notice, marks,
        aviso_paginas=aviso_paginas, pdf_bytes=raw_bytes, escaneado=not full_text.strip(),
    )


def _deterministic_marks(raw_bytes: bytes):
    """(páginas enriquecidas, tablas) si ENRICH_PDF_TEXT está activo, o
    None. Se calcula una vez y sirve para el texto que va al modelo y para
    resolver las marcas en código después (mark_resolver)."""
    if not ENRICH_PDF_TEXT:
        return None
    try:
        return extract_pages_enriched_and_tables(raw_bytes)
    except Exception as exc:  # noqa: BLE001 — sin enriquecer, el flujo sigue igual que antes
        logger.warning("No se pudo enriquecer el texto del PDF: %s", exc)
        return None


def finalize_parse_response(
    filename: str,
    full_text: str,
    reformatted_text: str,
    was_reformatted: bool,
    estimated_question_count: int,
    colored_pages_text: List[str],
    color_marks_notice: Any,
    marks=None,
    aviso_paginas: Optional[str] = None,
    pdf_bytes: Optional[bytes] = None,
    escaneado: bool = False,
) -> Dict[str, Any]:
    """
    Cola común de ambos flujos: ya con el texto reformateado por Gemini, de
    aquí en adelante el procesamiento es idéntico sin importar cómo se
    obtuvo ese texto.
    """
    # ── Parse answer key del texto reformateado ──────────────────────────
    original_answer_key = parse_answer_key(full_text)
    answer_key = parse_answer_key(reformatted_text)

    # Combinar ambas claves para tener la lista completa (origen de verdad de lo que el usuario cargó)
    effective_answer_key = {**original_answer_key, **answer_key}

    if not effective_answer_key:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Error de estructura en la evaluación:",
                "errors": [
                    "No se encontró la sección RESPUESTAS o no pudo parsearse ninguna respuesta.",
                    "Verifica que el archivo contenga la sección 'RESPUESTAS' con el formato correcto."
                ]
            }
        )

    questions = build_questions(reformatted_text, effective_answer_key)

    if not questions:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Error de extracción:",
                "errors": [
                    f"Se encontraron {len(effective_answer_key)} respuestas en la clave pero no se pudo extraer ninguna pregunta del cuerpo del documento.",
                    "Verifica que las preguntas tengan el formato 'Pregunta N:'."
                ]
            }
        )

    # Página verificada y recuadro de cada pregunta (solo PDF con texto).
    _ubicar_en_pdf(questions, pdf_bytes)
    # Modo texto: la respuesta se atribuye al documento solo si él trae su
    # propia clave y la de la IA es idéntica (ver confianza.clave_documento_coincide).
    desde_documento = confianza.clave_documento_coincide(original_answer_key, answer_key)

    return _finalize_common(
        filename, questions, effective_answer_key, was_reformatted,
        estimated_question_count, colored_pages_text, color_marks_notice, marks,
        aviso_paginas=aviso_paginas, desde_documento=desde_documento, escaneado=escaneado,
    )


def _ubicar_en_pdf(questions: List[Dict[str, Any]], pdf_bytes: Optional[bytes]) -> int:
    """Escribe en cada pregunta que se pueda ubicar en el PDF su página
    VERIFICADA (data["page"], que reemplaza a la que dijo la IA) y su recuadro
    (data["recuadro"], fracciones 0–1 de la página). Las que no se ubican con
    certeza quedan como estaban (con la página de la IA, si la dio). Solo PDF
    con texto; ver origen_pdf.py. Informativo: nunca cambia una respuesta."""
    if not pdf_bytes:
        return 0
    try:
        ubicadas = origen_pdf.ubicar_preguntas(pdf_bytes, questions)
    except Exception as exc:  # noqa: BLE001 — sin ubicación, la conversión sigue igual
        logger.warning("No se pudieron ubicar las preguntas en el PDF: %s", exc)
        return 0
    n = 0
    for q in questions:
        u = ubicadas.get(q.get("num"))
        if u and isinstance(q.get("data"), dict):
            q["data"]["page"] = u["page"]
            q["data"]["recuadro"] = u["recuadro"]
            n += 1
    if n:
        logger.info("Preguntas ubicadas en el PDF: %d de %d.", n, len(questions))
    return n


# Cuántas preguntas omitidas hace falta detectar para intentar
# completarlas con una llamada dirigida (ver _completar_omitidas). Con
# más que esto, en la práctica el detector se está confundiendo con
# opciones numeradas o con la columna de un emparejamiento (probado con
# 3 exámenes reales sin ninguna omisión real: dio 9 "candidatas" en cada
# uno), no con omisiones de verdad — mejor no arriesgar una llamada de
# más y dejar la recuperación manual de siempre ("preguntas no
# incluidas" en el editor) como única red de seguridad, igual que si
# esta función no existiera.
MAX_OMITIDAS_A_COMPLETAR = 3


# Con el documento cotejado pregunta por pregunta (cotejo.py) no hay esa confusión: solo cuentan las preguntas numeradas
# entre otras que sí llegaron, así que se pueden pedir más de una vez.
MAX_COTEJADAS_A_COMPLETAR = 15


def _sin_anadidos(nueva: Dict[str, Any], fragmento: str) -> None:
    """Quita del enunciado lo que la IA agregó al final y no está en su fragmento: el código de otra pregunta, copiado de las
    imágenes (visto con un parcial real; pedirle que no lo haga no bastó). Solo si lo de antes ya dice todo el fragmento."""
    def letras(texto: Any) -> str:
        return re.sub(r"[\W_]+", "", str(texto or "")).lower()

    pedido = letras(re.sub(r"^[^\S\n]{0,20}\(?(?:\d{1,3}|[A-Za-z])\s?[.):\-]", "", fragmento, flags=re.M))      # sin los rótulos
    lineas = str(nueva.get("enunciado") or "").split("\n")
    ajena = next((i for i, linea in enumerate(lineas) if letras(linea) and letras(linea) not in pedido), 0)
    if not ajena or any(letras(linea) and letras(linea) in pedido for linea in lineas[ajena:] if len(letras(linea)) > 12):
        return
    for o in [o.get("texto") for o in [*(nueva.get("opciones") or []), *(nueva.get("elementos") or [])]] + [*(nueva.get("items_izquierda") or []), *(nueva.get("items_derecha") or [])]:
        pedido = pedido.replace(letras(o), "", 1) if letras(o) else pedido
    if len(letras("".join(lineas[:ajena]))) >= 0.9 * len(pedido):
        nueva["enunciado"] = "\n".join(lineas[:ajena]).rstrip()


def _completar_omitidas(payload: Dict[str, Any], imagenes_preguntas, page_images, on_retry,
                        paginas=()) -> Dict[str, Any]:
    """
    Antes de adaptar la respuesta de la IA: revisa en código (sin gastar
    otra llamada) si hay preguntas NUMERADAS del documento que la IA se
    saltó por completo (ver imagenes.candidatas_omitidas_numeradas) y, si
    son pocas, le pide a la IA SOLO esas en una llamada pequeña y las
    inserta en su lugar — mucho más barato que repetir la conversión
    entera, y ataca el fallo real más común observado en la práctica (la
    IA omite una pregunta que es solo una imagen con un enunciado corto).

    Es "mejor esfuerzo" de punta a punta: cualquier problema (sin
    candidatas, demasiadas, la detección falla, o la llamada de la IA no
    ayuda) deja `payload` intacto y la conversión sigue exactamente como
    si esta función no existiera — el aviso de "preguntas no incluidas"
    del editor sigue cubriendo lo que quede sin resolver.
    """
    hay_lineas = bool(imagenes_preguntas and getattr(imagenes_preguntas, "lineas", None))
    if not hay_lineas and not paginas:
        return payload
    payload = sanear_payload(payload)        # antes de mirar dentro: la IA puede devolver un tipo equivocado
    preguntas_raw = payload["preguntas"]
    if not preguntas_raw:
        return payload
    # "data" con options/col_a/col_b (no solo el enunciado): el detector
    # necesita comparar contra las opciones YA devueltas para no confundir
    # una pregunta de verdad omitida con una opción numerada de la
    # pregunta anterior (ver el comentario en candidatas_omitidas_numeradas).
    def _liviana(p: Dict[str, Any]) -> Dict[str, Any]:
        opciones = {str(k): o.get("texto", "") for k, o in enumerate(p.get("opciones") or [])}
        izq = {str(k + 1): v for k, v in enumerate(p.get("items_izquierda") or [])}
        der = {chr(97 + k): v for k, v in enumerate(p.get("items_derecha") or [])}
        items = {str(k): o.get("texto", "") for k, o in enumerate(p.get("elementos") or [])}
        return {"stem": p.get("enunciado") or "", "options": opciones, "col_a": izq, "col_b": der, "items": items}
    livianas = [{"num": i, "data": _liviana(p)} for i, p in enumerate(preguntas_raw, 1)]
    tope = MAX_OMITIDAS_A_COMPLETAR
    try:
        faltan = cotejo.omitidas(livianas, cotejo.leer_bloques(paginas)) if paginas else []
        if faltan:
            tope = MAX_COTEJADAS_A_COMPLETAR
            candidatas = [{"texto": f["bloque"].texto(), "despues_de": f["despues_de"]} for f in faltan]
        else:
            candidatas = (candidatas_omitidas_numeradas(livianas, imagenes_preguntas, max_candidatas=tope)
                          if hay_lineas else [])
            # Una fila de un emparejamiento o un «Completar» que la IA sí devolvió no es una omitida: salían repetidas.
            estan = cotejo.ya_estan(livianas, [c["texto"] for c in candidatas])
            candidatas = [c for c, esta in zip(candidatas, estan) if not esta]
    except Exception as exc:  # noqa: BLE001 — nunca debe romper la conversión
        logger.warning("No se pudieron revisar preguntas omitidas: %s", exc)
        return payload
    if not (1 <= len(candidatas) <= tope):
        return payload

    logger.info("Posibles preguntas omitidas por la IA: %d. Pidiendo solo esas…", len(candidatas))
    nuevas = extract_missing([c["texto"] for c in candidatas], page_images, on_retry=on_retry)
    if not nuevas:
        return payload

    # Cada respuesta se empareja con su candidata por el campo "orden" (el
    # número de fragmento que se le pidió a la IA), NO por posición: si la IA
    # devolvía menos preguntas, o las reordenaba, el texto de una candidata
    # quedaba en el hueco de otra (contenido alterado). Lo que no cuadra
    # (sin orden válido, repetido, de un fragmento que no existe) se descarta.
    por_fragmento: Dict[int, Dict[str, Any]] = {}
    for nueva in nuevas:
        if not isinstance(nueva, dict):
            continue
        orden = nueva.get("orden")
        if isinstance(orden, bool) or not (isinstance(orden, int) or isinstance(orden, float) and orden.is_integer()):
            continue
        orden = int(orden)
        if not (1 <= orden <= len(candidatas)) or orden in por_fragmento:
            if orden in por_fragmento:  # dos respuestas para el mismo fragmento: ninguna es fiable
                por_fragmento[orden] = None  # type: ignore[assignment]
            continue
        limpia = sanear_payload({"preguntas": [nueva]})["preguntas"]
        _sin_anadidos(limpia[0], candidatas[orden - 1]["texto"])
        por_fragmento[orden] = limpia[0]
    emparejadas = [(c, por_fragmento.get(i)) for i, c in enumerate(candidatas, 1)]
    if not any(n for _, n in emparejadas):
        return payload

    # Cada una se inserta justo después de la pregunta que la precede (la
    # misma que ya estaba en el documento), con un "orden" propio a mitad
    # de camino hacia la siguiente — no hace falta tocar el de las demás.
    ordenes = [p.get("orden") or 0 for p in preguntas_raw]
    ultima_en: Dict[int, float] = {}         # varias seguidas en el mismo hueco: cada una, después de la anterior
    for candidata, nueva in emparejadas:
        if not nueva:
            continue
        despues_de = candidata["despues_de"] or 0
        if despues_de in ultima_en:
            anterior_orden = ultima_en[despues_de]
        elif 1 <= despues_de <= len(preguntas_raw):
            anterior_orden = preguntas_raw[despues_de - 1].get("orden") or despues_de
        else:
            anterior_orden = 0
        posteriores = [o for o in ordenes if o > anterior_orden]
        siguiente_orden = min(posteriores) if posteriores else anterior_orden + 1
        nueva["orden"] = ultima_en[despues_de] = (anterior_orden + siguiente_orden) / 2
        nueva["_rescatada"] = True  # confianza.py: la recuperó un reintento, no la IA en la primera pasada
        preguntas_raw.append(nueva)
        ordenes.append(nueva["orden"])
    payload["preguntas"] = preguntas_raw
    return payload


def _model_text_json(raw_bytes: bytes, marks) -> str:
    """Texto para el modo JSON: por página con "[Página N]", y enriquecido
    (color y tablas) si ENRICH_PDF_TEXT está activo."""
    if marks:
        return join_pages_with_markers(marks[0])
    return join_pages_with_markers(extract_pages_text(raw_bytes))


def _finalize_structured(
    filename: str,
    payload: Dict[str, Any],
    estimated_question_count: int,
    colored_pages_text: List[str],
    color_marks_notice: Any,
    colored_page_numbers: List[int] = (),
    marks=None,
    imagenes_preguntas=None,
    aviso_paginas: Optional[str] = None,
    pdf_bytes: Optional[bytes] = None,
    escaneado: bool = False,
    texto_documento: str = "",
    paginas_documento: Optional[List[str]] = None,
    con_imagenes: bool = False,
    con_senales: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Modo JSON: la salida del modelo ya viene estructurada; el adaptador
    la deja en la misma forma que produce parser.py en el modo texto.

    `texto_documento`: el texto extraído; si trae una tabla «RESPUESTAS» y el modelo dejó vacía la clave de
    alguna pregunta, se copia de la tabla (ver schema_adapter.rellenar_claves_desde_tabla)."""
    payload = sanear_payload(payload)
    if texto_documento:
        try:
            n = rellenar_claves_desde_tabla(payload, parse_answer_key(texto_documento))
            if n:
                logger.info("Clave del documento copiada en %d pregunta(s) donde la IA la dejó vacía.", n)
        except Exception as exc:  # noqa: BLE001 — sin esto el flujo sigue como antes
            logger.warning("No se pudo leer la tabla de respuestas del documento: %s", exc)
    questions, answer_key = adapt(payload)
    rescatadas, desde_documento = confianza.senales_del_payload(payload)
    # Página verificada en el PDF (reemplaza a la que dijo la IA) y recuadro.
    _ubicar_en_pdf(questions, pdf_bytes)
    # Lo que la IA escribió y no está así en el documento («in Python» por «en Python»): «Revisar» con las palabras.
    # Va después de ubicar la página: lo que salió de una página escaneada o en imagen no se juzga.
    if texto_documento and not escaneado:
        try:
            # En un PDF, el texto de cada página (ya leído al extraer): así se sabe cuáles son escaneadas.
            texto_marcado = join_pages_with_markers(paginas_documento) if paginas_documento else texto_documento
            n_fieles = fidelidad.revisar(questions, texto_marcado)
            if n_fieles:
                logger.info("Fidelidad: %d pregunta(s) con palabras que no están así en el documento.", n_fieles)
        except Exception as exc:  # noqa: BLE001 — es solo un aviso más
            logger.warning("No se pudo comparar las preguntas con el documento: %s", exc)
    # Con la página de origen (la verificada, o la que informa el modelo), el
    # aviso "revisar marca de color" deja de ser un heurístico por texto: es
    # exacto por página.
    colored = set(colored_page_numbers)
    for q in questions:
        if q["type"] == "multichoice" and q["data"].get("page") in colored:
            q["data"]["color_review_hint"] = True
    if not questions:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Error de extracción:",
                "errors": ["No se identificó ninguna pregunta en el documento."],
            },
        )
    return _finalize_common(
        filename, questions, answer_key, True,
        estimated_question_count, colored_pages_text, color_marks_notice, marks,
        imagenes_preguntas, aviso_paginas=aviso_paginas,
        rescatadas=rescatadas, desde_documento=desde_documento, escaneado=escaneado,
        con_imagenes=con_imagenes, con_senales=con_senales,
    )


def _numericas_escritas(questions, answer_key) -> None:
    """Una numérica cuya clave no es un número escrito con cifras: «treinta y dos» es 32; con otra cosa («depende») entra al editor
    sin respuesta y dice qué ponía la clave. Antes la pregunta entera quedaba fuera."""
    for q in questions:
        clave = answer_key.get(q["num"]) or {}
        dice = str(clave.get("answer") or "").strip()
        if q["type"] != "numerical" or not dice or dice == SIN_RESPUESTA or normalizar_numero(dice) is not None:
            continue
        numero = numero_en_palabras(dice)
        if numero is not None:
            clave["answer"] = numero
            continue
        sugerido = sin_separador_de_miles(dice)
        clave["answer"] = SIN_RESPUESTA
        q["data"].setdefault("avisos_ia", []).append(
            f"Escribe la respuesta: la clave de tu documento dice «{dice[:60]}», "
            + (f"que parece {sugerido} con separador de miles." if sugerido else "que no se puede leer como un solo número."))


def _sin_respuesta_al_editor(questions, valid, skipped, answer_key):
    """Las preguntas a las que SOLO les falta la respuesta (el documento no la trae: un examen sin resolver) entran
    al editor en su lugar, sin respuesta, en vez de quedar omitidas. Caso del usuario (5-dic-2026): un parcial sin
    resolver salía con sus 18 preguntas de selección múltiple omitidas, a rescatar una por una. Nunca se inventa la
    respuesta: el editor las muestra «Incompleta» y no deja generar el XML hasta marcarla."""
    por_num = {q["num"]: q for q in questions}
    pasan = {sq["num"] for sq in skipped
             if sq.get("recoverable_data") is not None and sq.get("num") in por_num
             and solo_falta_la_respuesta(sq.get("reasons") or [])}
    if not pasan:
        return valid, skipped
    for num in pasan:
        tipo = por_num[num]["type"]
        if tipo == "cloze":
            answer_key[num] = completar_documento.para_el_editor(por_num[num], answer_key.get(num) or {})
            continue
        answer_key[num] = {"type": tipo, "answer": "", **({"pairs": {}} if tipo == "matching" else {})}
    orden = {q["num"]: i for i, q in enumerate(questions)}
    valid = sorted(valid + [por_num[n] for n in pasan], key=lambda q: orden[q["num"]])
    logger.info("%d pregunta(s) sin respuesta en el documento entran al editor para completarlas.", len(pasan))
    return valid, [sq for sq in skipped if sq["num"] not in pasan]


def _sin_respaldo(questions, answer_key, pages, con_senales, imagenes_preguntas) -> int:
    """Quita las respuestas que el documento no dice (mark_resolver.quitar_sin_respaldo). En un Word, una imagen al final
    del todo puede ser la foto de la clave: entonces no se toca nada."""
    try:
        if con_senales is None and imagenes_preguntas and imagenes_preguntas.imagenes and imagenes_preguntas.lineas:
            if imagenes_preguntas.imagenes[-1].inicio > imagenes_preguntas.lineas[-1].pos:
                return 0
        return mark_resolver.quitar_sin_respaldo(questions, answer_key, pages, con_senales) \
            + ordenar_documento.sin_demostrar(questions, answer_key, con_senales)
    except Exception as exc:  # noqa: BLE001 — es una comprobación más
        logger.warning("No se pudo comprobar de dónde salieron las respuestas: %s", exc)
        return 0


def _cotejar(questions: List[Dict[str, Any]], paginas: List[str], no_incluidas: List[Dict[str, Any]],
             hay_imagenes: bool) -> None:
    """Compara lo convertido con el documento (cotejo.py): lo que no cuadra queda en «Revisar» y lo que falta, entre las
    no incluidas. Informativo: nunca cambia una pregunta ni impide la conversión."""
    try:
        n = cotejo.revisar(questions, paginas, hay_imagenes)
        ya = [str((o.get("recoverable_data") or {}).get("stem") or "") for o in no_incluidas]
        faltan = [cotejo.a_no_incluida(o) for o in cotejo.omitidas(questions, cotejo.leer_bloques(paginas))]
        faltan = [f for f in faltan if not any(y and (y in f["preview"] or f["preview"] in y) for y in ya)]
        no_incluidas.extend(faltan)
        if n or faltan:
            logger.info("Cotejo con el documento: %d pregunta(s) para revisar y %d que faltan.", n, len(faltan))
    except Exception as exc:  # noqa: BLE001 — es una comprobación más
        logger.warning("No se pudo cotejar lo convertido con el documento: %s", exc)


def _finalize_common(
    filename: str,
    questions: List[Dict[str, Any]],
    effective_answer_key: Dict[int, Dict[str, Any]],
    was_reformatted: bool,
    estimated_question_count: int,
    colored_pages_text: List[str],
    color_marks_notice: Any,
    marks=None,
    imagenes_preguntas=None,
    aviso_paginas: Optional[str] = None,
    rescatadas=(),
    desde_documento=(),
    escaneado: bool = False,
    con_imagenes: bool = False,
    con_senales: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Cola compartida por ambos modos: marcas resueltas en código, modo
    tolerante, avisos y recorte de la clave a las preguntas válidas."""
    mark_result: Dict[str, Any] = {"mark": None, "applied": 0, "changed": 0}
    n_table = 0
    n_tf = 0
    if marks:
        pages, tables = marks
        # Siempre, no solo con texto en color: resaltado, subrayado y
        # negrita también son marcas. resolve_answer_marks decide si el
        # documento de verdad marca respuestas así (ver su docstring).
        # La clave escrita en el documento (tabla o apartado al final, «Respuesta: b» debajo) va primero: manda
        # sobre las marcas y sobre lo que dijo la IA (ver clave_documento.py).
        if not con_imagenes and not escaneado:
            renglones = [r for p in pages for r in p.split("\n")]
            completar_documento.reponer_enunciados(questions, effective_answer_key, renglones)
            completar_documento.reponer_comienzos(questions, renglones)
            n_ops = completar_documento.quitar_inventadas(questions, effective_answer_key, "\n".join(pages))
            if n_ops:
                logger.info("«Completar» con opciones que no están en el documento, quitadas: %d.", n_ops)
        if not escaneado:
            ordenar_documento.ubicar(questions, effective_answer_key, pages, tables)
        n_clave = resolver_clave_del_documento(questions, effective_answer_key, pages, tables)
        mark_result = resolve_answer_marks(questions, effective_answer_key, pages)
        n_table = resolve_table_marks(questions, effective_answer_key, tables) if tables else 0
        # Pareos con códigos («ABC» en la columna A y el mismo código junto a su pareja en la B).
        n_table += resolve_code_matching(questions, effective_answer_key, tables) if tables else 0
        n_table += resolve_inline_matching(questions, effective_answer_key, pages)
        n_tf = resolve_tf_marks(questions, effective_answer_key, pages)
        n_table += ordenar_documento.poner_lugares(questions, effective_answer_key)
        if not escaneado:
            n_sin = _sin_respaldo(questions, effective_answer_key, pages, con_senales, imagenes_preguntas)
            if n_sin:
                logger.info("Respuestas que la IA puso sin que el documento las marque, quitadas: %d.", n_sin)
        if mark_result["applied"] or n_table or n_tf or n_clave:
            logger.info("Resueltas en código: %d de la clave del documento, %d por marca (%s), %d por tabla, "
                        "%d en verdadero/falso.", n_clave, mark_result["applied"], mark_result["mark"], n_table, n_tf)

    ordenar_documento.terminar(questions, effective_answer_key)

    # Modo Tolerante: separar preguntas válidas de las que hay que omitir
    # en vez de bloquear TODA la conversión por una sola pregunta
    # problemática — el usuario revisa lo válido en el editor, y ve un
    # resumen de lo que se omitió y por qué.
    # Imágenes: se ubican con TODAS las preguntas (también las que se van a
    # omitir), para que la de una omitida no caiga en la anterior.
    # Siempre se llama: además quita la marca interna _comparte_imagen de la IA.
    omitidas_por_ia: List[Dict[str, Any]] = []
    n_img = asignar_imagenes(questions, imagenes_preguntas, omitidas_por_ia)
    if imagenes_preguntas and imagenes_preguntas.imagenes:
        logger.info("Imágenes asignadas a preguntas: %d de %d.", n_img, len(imagenes_preguntas.imagenes))

    _numericas_escritas(questions, effective_answer_key)
    valid_questions, skipped_questions = partition_questions(questions, effective_answer_key)
    valid_questions, skipped_questions = _sin_respuesta_al_editor(questions, valid_questions, skipped_questions,
                                                                  effective_answer_key)
    # Preguntas con imagen que la IA no devolvió: se ofrecen para rescatar.
    skipped_questions.extend(omitidas_por_ia)
    if marks:
        _cotejar(questions, marks[0], skipped_questions, bool(imagenes_preguntas and imagenes_preguntas.imagenes))

    if colored_pages_text:
        _tag_color_review_hints(valid_questions, colored_pages_text)
    # Una respuesta leída de la marca en código, o de la clave del documento,
    # no necesita "revisar marca": el aviso queda solo para las que la IA
    # tuvo que interpretar.
    for q in valid_questions:
        if q["data"].get("answer_from_marks") or effective_answer_key.get(q["num"], {}).get("from_key"):
            q["data"].pop("color_review_hint", None)
    # De dónde salió cada respuesta y cuánta confianza da (solo informativo;
    # ver confianza.py). Va después de las marcas y de «revisar marca», que son
    # sus entradas.
    confianza.etiquetar(valid_questions, effective_answer_key, rescatadas, desde_documento, escaneado=escaneado)
    n_uncertain = sum(1 for q in valid_questions if q["data"].get("color_review_hint"))
    from_marks = [q for q in valid_questions if q["data"].get("answer_from_marks")]
    color_marks_notice = _marks_notice(
        mark_result["mark"],
        sum(1 for q in from_marks if q["type"] == "multichoice"),
        sum(1 for q in from_marks if q["type"] == "matching" and not q["data"].get("_pareo_por_codigos")),
        n_uncertain, color_marks_notice,
        sum(1 for q in from_marks if q["type"] == "truefalse"),
        sum(1 for q in from_marks if q["data"].get("_pareo_por_codigos")),
    )
    for q in questions:
        q["data"].pop("_pareo_por_codigos", None)

    if not valid_questions:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "No se pudo procesar ninguna pregunta de la evaluación:",
                "errors": [r for sq in skipped_questions for r in sq["reasons"]] or [
                    "Ninguna pregunta del documento coincidió con un tipo soportado (selección múltiple, verdadero o falso, emparejamiento, completar u ordenar)."
                ],
            }
        )

    # Aviso suave (no bloqueante) si el documento parecía tener bastantes
    # más preguntas de las que se terminaron procesando + omitiendo.
    processed_total = len(valid_questions) + len(skipped_questions)
    completeness_notice = None
    if estimated_question_count >= 3 and processed_total < estimated_question_count * 0.6:
        completeness_notice = (
            f"El documento parece tener unas {estimated_question_count} preguntas y se leyeron "
            f"{processed_total}. Revisa que no falte ninguna."
        )
    if aviso_paginas:
        completeness_notice = f"{aviso_paginas} {completeness_notice}" if completeness_notice else aviso_paginas

    # La clave que se manda de vuelta se recorta a solo las preguntas
    # válidas: /api/generate_xml vuelve a validar cruzando questions contra
    # answer_key uno a uno, y con las entradas de las omitidas todavía ahí
    # esa validación las marcaría como "falta el enunciado".
    valid_nums = {q["num"] for q in valid_questions}
    trimmed_answer_key = {num: info for num, info in effective_answer_key.items() if num in valid_nums}

    return {
        "filename": filename,
        "questions": valid_questions,
        "answer_key": trimmed_answer_key,
        "was_reformatted": was_reformatted,
        "skipped_questions": skipped_questions,
        "completeness_notice": completeness_notice,
        "color_marks_notice": color_marks_notice,
        "escaneado": bool(escaneado),
    }
