"""
rutas_pdf.py — el examen revisado como PDF imprimible (2.1).

  POST /api/exportar_pdf   mismas preguntas y clave que /api/generate_xml, más los
                           datos de la portada; devuelve el PDF (cabecera X-PDF-Info
                           con páginas, preguntas y avisos).

  POST /api/exportar_examen  lo mismo, pero con `datos.formato` = «pdf», «word» o «ambos» (un ZIP con los dos): el PDF
                           o el Word (.docx) salen del MISMO plan (plan_impreso.py), así que dicen lo mismo (2.8)

  POST /api/vista_previa_pdf?pagina=N&ancho=PX   lo mismo, pero devuelve la página N como imagen PNG (cabecera X-PDF-Paginas)
  GET    /api/perfiles_pdf              los perfiles de encabezado guardados
  PUT    /api/perfiles_pdf/{nombre}     crea o reemplaza un perfil (institución, logos, formato…)
  POST   /api/perfiles_pdf/{nombre}/renombrar   cambia el nombre (y lo que apuntaba a él)
  DELETE /api/perfiles_pdf/{nombre}

Es un documento de apoyo: no se guarda en el Historial ni cambia el XML.
"""

import hashlib
import io
import json
import logging
import re
import sqlite3
import threading
from collections import OrderedDict
from dataclasses import replace
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

import exportar_docx
import exportar_pdf
import grupos
import omr
import pypdfium2 as pdfium
from pdfium_cerrojo import CERROJO as CERROJO_PDFIUM
import versiones
from listas import clave_cedula, plano
from database import MAX_ESTILOS, MAX_PERFILES, delete_estilo, delete_perfil, get_materia, list_estilos, list_perfiles, rename_perfil, save_estilo, save_perfil
from estado_servidor import ERROR_LOG_PATH, _avisos_para_cabecera, _content_disposition, _detalle_tecnico, _nombre_base, _nombre_nfc
from config import URL_CORREGIR
from rutas_xml import validar_para_exportar

logger = logging.getLogger(__name__)

router = APIRouter()


class TextoParte(BaseModel):
    """Lo que el docente escribió para una parte del examen ("" = lo automático)."""
    nombre: str = Field("", max_length=exportar_pdf.LIMITE_NOMBRE_PARTE)
    indicacion: str = Field("", max_length=exportar_pdf.LIMITE_INDICACION_PARTE)


class DatosPortada(BaseModel):
    """Lo que el docente escribe en el diálogo «Exportar examen en PDF»."""
    institucion: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    facultad: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    departamento: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    materia: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    docente: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    actividad: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    grupo: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    fecha: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    instrucciones: str = Field("", max_length=exportar_pdf.LIMITE_INSTRUCCIONES)
    contenido: str = "examen_y_clave"
    formato: str = "pdf"              # FORMATOS: «pdf», «word» (.docx editable) o «ambos» (un ZIP con los dos)
    # Un solo documento del contenido ("" = todos) y «modo folleto» (media hoja, para doblar; solo afecta al PDF).
    documento: str = ""
    plegado: bool = False
    letra_plegado: float = Field(exportar_pdf.LETRA_PLEGADO, ge=exportar_pdf.LETRA_PLEGADO_MIN, le=exportar_pdf.LETRA_PLEGADO_MAX,
                                 allow_inf_nan=False)
    version: str = Field("", max_length=exportar_pdf.LIMITE_VERSION)     # «A», «B»… (solo en las versiones de un examen)
    papel: str = "carta"
    margenes: str = "moderados"
    # Tipo de letra y tamaño (pt) de los títulos/encabezados/indicaciones y de las preguntas.
    fuente_titulos: str = "dejavu"
    tam_titulos: float = Field(11.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    fuente_preguntas: str = "dejavu"
    tam_preguntas: float = Field(10.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    campos_estudiante: bool = True
    rotulo_docente: str = "facilitador"
    partes: bool = True
    mezclar: bool = True
    puntos_por_pregunta: bool = True
    puntos_enteros: bool = False      # el diálogo lo manda activado por defecto; una llamada sin él conserva los puntos tal cual
    renglones_ensayo: int = Field(6, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    # Recuadro para el procedimiento y, con «Partes», el orden y los textos de cada una.
    procedimiento_numerica: bool = False
    procedimiento_corta: bool = False
    renglones_procedimiento: int = Field(4, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    orden_partes: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.NOMBRE_PARTE))
    textos_partes: Dict[str, TextoParte] = Field(default_factory=dict, max_length=len(exportar_pdf.NOMBRE_PARTE))
    # El cuadro de puntos de la portada, las partes que empiezan en hoja nueva y el tamaño de cada imagen.
    cuadro_puntos: bool = False
    saltos_partes: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.NOMBRE_PARTE))
    tam_imagenes: Dict[str, str] = Field(default_factory=dict, max_length=500)
    alin_imagenes: Dict[str, str] = Field(default_factory=dict, max_length=500)
    # Logos en base64 (el diálogo los reduce antes de enviarlos); "" = sin logo.
    logo_izquierdo: str = Field("", max_length=exportar_pdf.LIMITE_LOGO)
    logo_derecho: str = Field("", max_length=exportar_pdf.LIMITE_LOGO)
    # Más variedad en el papel (3.17): diseño, densidad, columnas, opciones en línea, fondo de los recuadros, hoja de
    # respuestas, pie, «Antes de empezar» y clave comentada. Todo viene apagado o «como siempre».
    estilo: str = "clasico"
    densidad: str = "normal"
    columnas: int = 1
    opciones_en_linea: bool = False
    fondo_recuadros: str = "blanco"
    hoja_estilo: str = "burbujas"
    pie_campos: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.PIE_CAMPOS))
    pie_numero: bool = True
    pie_posicion: str = "derecha"
    antes_de_empezar: bool = False
    antes_tiempo: str = Field("", max_length=exportar_pdf.LIMITE_TIEMPO)
    antes_materiales: Dict[str, str] = Field(default_factory=dict, max_length=len(exportar_pdf.MATERIALES))
    antes_extra: List[str] = Field(default_factory=list, max_length=exportar_pdf.MAX_EXTRA)
    clave_comentada: bool = False
    hoja_corregible: bool = False     # la hoja de respuestas con marcas y burbujas para corregir con el celular (solo con hoja aparte)
    cedula_burbujas: bool = True      # esa hoja lleva la cuadrícula para que el estudiante rellene su cédula
    identificacion: str = "cedula"    # o «numero»: la cuadrícula pide un número de estudiante de `cifras_numero` cifras
    cifras_numero: int = Field(8, ge=4, le=12)


class ExportarPdfRequest(BaseModel):
    filename: str
    total_points: float = Field(gt=0, le=100_000, allow_inf_nan=False)
    questions: List[Dict[str, Any]]
    answer_key: Dict[str, Any]
    datos: DatosPortada = DatosPortada()


FORMATOS = ("pdf", "word", "ambos")
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _partes_validas(d) -> bool:
    """El orden y los textos solo hablan de tipos de pregunta que existen, y el orden no repite ninguno."""
    tipos = set(exportar_pdf.NOMBRE_PARTE)
    return (set(d.orden_partes) <= tipos and len(set(d.orden_partes)) == len(d.orden_partes) and set(d.textos_partes) <= tipos
            and set(d.saltos_partes) <= tipos)


_POSICION_IMAGEN = re.compile(r"\d{1,6}:\d{1,3}")


def _tamanos_validos(d) -> bool:
    return (all(_POSICION_IMAGEN.fullmatch(k) and v in ("pequena", "grande", "completo") for k, v in d.tam_imagenes.items())
            and all(_POSICION_IMAGEN.fullmatch(k) and v in ("centro", "derecha") for k, v in d.alin_imagenes.items()))


def _diseno_valido(d) -> bool:
    """Lo nuevo de la 3.17: cada opción dice una de las cosas que existen (y «Antes de empezar» solo habla de lo que hay)."""
    return (d.estilo in exportar_pdf.ESTILOS_DISENO and d.densidad in exportar_pdf.DENSIDADES and d.columnas in exportar_pdf.COLUMNAS_VALIDAS
            and d.fondo_recuadros in exportar_pdf.FONDOS_RECUADRO and d.hoja_estilo in exportar_pdf.ESTILOS_HOJA
            and all(k in exportar_pdf.MATERIALES and v in ("si", "no") for k, v in d.antes_materiales.items())
            and all(c in exportar_pdf.PIE_CAMPOS for c in d.pie_campos) and d.pie_posicion in exportar_pdf.POSICIONES_PIE
            and all(len(x) <= exportar_pdf.LIMITE_EXTRA for x in d.antes_extra))


def _opciones_validas(d: DatosPortada) -> None:
    if not _diseno_valido(d):
        raise HTTPException(status_code=422, detail="Opciones de exportación no válidas.")
    if (d.contenido not in exportar_pdf.CONTENIDOS or d.papel not in exportar_pdf.PAPELES or d.margenes not in exportar_pdf.MARGENES
            or d.fuente_titulos not in exportar_pdf.FUENTES or d.fuente_preguntas not in exportar_pdf.FUENTES
            or d.rotulo_docente not in exportar_pdf.ROTULOS or d.formato not in FORMATOS or not _partes_validas(d)
            or not _tamanos_validos(d)
            or (d.documento and d.documento not in exportar_pdf.DOCUMENTOS_DE[d.contenido])):
        raise HTTPException(status_code=422, detail="Opciones de exportación no válidas.")


def _datos_examen(d: DatosPortada, titulo_respaldo: str, version: str = "", hoja_version: int = 0) -> exportar_pdf.DatosExamen:
    return exportar_pdf.DatosExamen(
        institucion=d.institucion, facultad=d.facultad, departamento=d.departamento, materia=d.materia, docente=d.docente, actividad=d.actividad,
        grupo=d.grupo, fecha=d.fecha, instrucciones=d.instrucciones,
        titulo_respaldo=titulo_respaldo, version=version or d.version, contenido=d.contenido, papel=d.papel, margenes=d.margenes,
        fuente_titulos=d.fuente_titulos, tam_titulos=d.tam_titulos, fuente_preguntas=d.fuente_preguntas, tam_preguntas=d.tam_preguntas,
        campos_estudiante=d.campos_estudiante, rotulo_docente=d.rotulo_docente, partes=d.partes, mezclar=d.mezclar,
        puntos_por_pregunta=d.puntos_por_pregunta, puntos_enteros=d.puntos_enteros, renglones_ensayo=d.renglones_ensayo,
        logo_izquierdo=d.logo_izquierdo, logo_derecho=d.logo_derecho,
        procedimiento_numerica=d.procedimiento_numerica, procedimiento_corta=d.procedimiento_corta,
        renglones_procedimiento=d.renglones_procedimiento, orden_partes=list(d.orden_partes),
        textos_partes={t: x.model_dump() for t, x in d.textos_partes.items()},
        cuadro_puntos=d.cuadro_puntos, saltos_partes=list(d.saltos_partes), tam_imagenes=dict(d.tam_imagenes),
        alin_imagenes=dict(d.alin_imagenes),
        documento=d.documento, plegado=d.plegado, letra_plegado=d.letra_plegado,
        estilo=d.estilo, densidad=d.densidad, columnas=d.columnas, opciones_en_linea=d.opciones_en_linea,
        fondo_recuadros=d.fondo_recuadros, hoja_estilo=d.hoja_estilo, pie_texto=exportar_pdf.pie_desde_campos(d.pie_campos), pie_numero=d.pie_numero, pie_posicion=d.pie_posicion,
        antes_de_empezar=d.antes_de_empezar, antes_tiempo=d.antes_tiempo, antes_materiales=dict(d.antes_materiales),
        antes_extra=list(d.antes_extra),
        clave_comentada=d.clave_comentada, hoja_corregible=d.hoja_corregible, hoja_version=hoja_version,
        cedula_burbujas=d.cedula_burbujas, cifras_numero=d.cifras_numero if d.identificacion == "numero" else 0)


def _exportar_sync(req: ExportarPdfRequest, clave: Dict[int, Any]):
    validar_para_exportar(req.questions, clave)
    _opciones_validas(req.datos)
    datos = _datos_examen(req.datos, _nombre_base(req.filename))
    try:
        return exportar_pdf.generar_pdf(req.questions, clave, req.total_points, datos)
    except exportar_pdf.PuntosNoEnteros as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _generar(questions, clave, total_points, datos: exportar_pdf.DatosExamen, formato: str) -> Dict[str, Any]:
    """Los archivos de un examen según el formato: {"pdf": bytes, "docx": bytes, "paginas": int|None, "preguntas": int, "avisos": [...]}.
    Los avisos son los del plan (los mismos para el PDF y el Word); `paginas` solo la sabe el PDF."""
    salida: Dict[str, Any] = {"paginas": None}
    try:
        if formato in ("pdf", "ambos"):
            r = exportar_pdf.generar_pdf(questions, clave, total_points, datos)
            salida.update(pdf=r.pdf, paginas=r.paginas, hojas=r.hojas, preguntas=r.preguntas, avisos=r.avisos)
        if formato in ("word", "ambos"):
            w = exportar_docx.generar_docx(questions, clave, total_points, datos)
            salida.update(docx=w.docx, preguntas=w.preguntas)
            salida.setdefault("avisos", w.avisos)
    except exportar_pdf.PuntosNoEnteros as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return salida


def _exportar_examen_sync(req: ExportarPdfRequest, clave: Dict[int, Any]):
    validar_para_exportar(req.questions, clave)
    _opciones_validas(req.datos)
    d = req.datos
    stem = _nombre_base(req.filename)
    g = _generar(req.questions, clave, req.total_points, _datos_examen(d, stem), d.formato)
    de_pdf, de_word = f"{stem}{_sufijo(d)}", f"{stem}{_sufijo(d, 'word')}"
    if d.formato == "pdf":
        return g["pdf"], "application/pdf", f"{de_pdf}.pdf", g
    if d.formato == "word":
        return g["docx"], MIME_DOCX, f"{de_word}.docx", g
    zip_ = versiones.empaquetar([(f"{de_pdf}.pdf", g["pdf"]), (f"{de_word}.docx", g["docx"])])
    return zip_, "application/zip", f"{de_pdf}_pdf_y_word.zip", g


_SUFIJO = {"examen_y_clave": "_evaluacion_y_clave", "solo_examen": "_evaluacion", "solo_clave": "_clave",
           "folleto_hoja_clave": "_folleto_hoja_y_clave"}


def _sufijo(d: DatosPortada, formato: str = "pdf") -> str:
    """Lo que se añade al nombre del archivo: qué documento es y, en el PDF, si va en modo folleto."""
    if d.documento == "examen":
        base = "_preguntas" if d.contenido == "folleto_hoja_clave" else "_evaluacion"
    elif d.documento:
        base = {"hoja": "_hoja_de_respuestas", "clave": "_clave"}[d.documento]
    else:
        base = _SUFIJO.get(d.contenido, "")
    return base + ("_folleto" if d.plegado and formato == "pdf" else "")


@router.post("/api/exportar_pdf")
async def api_exportar_pdf(req: ExportarPdfRequest):
    try:
        clave = {int(k): v for k, v in req.answer_key.items()}
    except ValueError:
        raise HTTPException(status_code=422, detail="Las claves de answer_key deben ser enteros.")
    req.filename = _nombre_nfc(req.filename)
    try:
        r = await run_in_threadpool(_exportar_sync, req, clave)
        nombre = f"{_nombre_base(req.filename)}{_sufijo(req.datos)}.pdf"
        info = json.dumps({"paginas": r.paginas, "hojas": r.hojas, "preguntas": r.preguntas, "avisos": _avisos_para_cabecera(r.avisos)})
        return Response(content=r.pdf, media_type="application/pdf",
                        headers={"Content-Disposition": _content_disposition(nombre), "X-PDF-Info": info})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado generando el PDF de '%s'", req.filename)
        raise HTTPException(status_code=500, detail=(
            "Ocurrió un error inesperado al generar el PDF. Tu trabajo sigue intacto y el XML no se ve afectado: "
            f"vuelve a intentarlo. Si se repite, envía al desarrollador el registro «{ERROR_LOG_PATH}». "
            f"(Detalle técnico: {_detalle_tecnico(exc)})"))


@router.post("/api/exportar_examen")
async def api_exportar_examen(req: ExportarPdfRequest):
    """El examen en el formato que pida `datos.formato`: PDF, Word (.docx) o un ZIP con los dos."""
    try:
        clave = {int(k): v for k, v in req.answer_key.items()}
    except ValueError:
        raise HTTPException(status_code=422, detail="Las claves de answer_key deben ser enteros.")
    req.filename = _nombre_nfc(req.filename)
    try:
        contenido, mime, nombre, g = await run_in_threadpool(_exportar_examen_sync, req, clave)
        info = json.dumps({"paginas": g["paginas"], "hojas": g.get("hojas", 0), "preguntas": g["preguntas"],
                           "avisos": _avisos_para_cabecera(g["avisos"])})
        return Response(content=contenido, media_type=mime, headers={"Content-Disposition": _content_disposition(nombre), "X-PDF-Info": info})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado generando la evaluación de '%s' (%s)", req.filename, req.datos.formato)
        raise HTTPException(status_code=500, detail=(
            "Ocurrió un error inesperado al generar el archivo. Tu trabajo sigue intacto y el XML no se ve afectado: "
            f"vuelve a intentarlo. Si se repite, envía al desarrollador el registro «{ERROR_LOG_PATH}». "
            f"(Detalle técnico: {_detalle_tecnico(exc)})"))


# ── Versiones de un examen (2.5) ────────────────────────────────────────────
class VersionPdf(BaseModel):
    """Una versión: qué preguntas del examen lleva (en qué orden) y, si el docente los ajustó, sus puntos."""
    etiqueta: str = Field(min_length=1, max_length=exportar_pdf.LIMITE_VERSION)
    nums: List[int] = Field(min_length=1, max_length=2000)
    puntos: Dict[str, float] = Field(default_factory=dict)
    total_points: float = Field(gt=0, le=100_000, allow_inf_nan=False)


class ExportarVersionesRequest(BaseModel):
    """El examen COMPLETO (el mismo del XML) y las versiones que se sacan de él."""
    filename: str
    total_points: float = Field(gt=0, le=100_000, allow_inf_nan=False)
    questions: List[Dict[str, Any]]
    answer_key: Dict[str, Any]
    datos: DatosPortada = DatosPortada()
    versiones: List[VersionPdf] = Field(min_length=1, max_length=versiones.MAX_VERSIONES)


def _exportar_versiones_sync(req: ExportarVersionesRequest, clave: Dict[int, Any]):
    d = req.datos
    _opciones_validas(d)
    validar_para_exportar(req.questions, clave)          # el examen completo cumple lo mismo que para el XML
    etiquetas = [v.etiqueta.strip() for v in req.versiones]
    if len({e.upper() for e in etiquetas}) != len(etiquetas) or not all(etiquetas):
        raise HTTPException(status_code=422, detail="Cada versión necesita un nombre distinto.")
    archivos, resumen, avisos = [], [], []
    stem = _nombre_base(req.filename)
    for i, (v, etiqueta) in enumerate(zip(req.versiones, etiquetas)):
        try:
            qs, clave_v = versiones.subconjunto(req.questions, clave, v.nums, {int(k): p for k, p in v.puntos.items()})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Versión {etiqueta}: {exc}")
        try:
            g = _generar(qs, clave_v, v.total_points, _datos_examen(d, stem, etiqueta, i), d.formato)
        except HTTPException as exc:
            raise HTTPException(status_code=exc.status_code, detail=f"Versión {etiqueta}: {exc.detail}")
        base = f"{stem}_version_{versiones.etiqueta_para_archivo(etiqueta)}"
        if "pdf" in g:
            archivos.append((f"{base}{_sufijo(d)}.pdf", g["pdf"]))
        if "docx" in g:
            archivos.append((f"{base}{_sufijo(d, 'word')}.docx", g["docx"]))
        resumen.append({"etiqueta": etiqueta, "paginas": g["paginas"], "preguntas": g["preguntas"]})
        avisos += [f"Versión {etiqueta}: {a}" for a in g["avisos"]]
    return versiones.empaquetar(archivos), resumen, avisos


@router.post("/api/exportar_versiones")
async def api_exportar_versiones(req: ExportarVersionesRequest):
    try:
        clave = {int(k): v for k, v in req.answer_key.items()}
    except ValueError:
        raise HTTPException(status_code=422, detail="Las claves de answer_key deben ser enteros.")
    req.filename = _nombre_nfc(req.filename)
    try:
        contenido, resumen, avisos = await run_in_threadpool(_exportar_versiones_sync, req, clave)
        nombre = f"{_nombre_base(req.filename)}_versiones.zip"
        info = json.dumps({"versiones": resumen, "avisos": _avisos_para_cabecera(avisos)})
        return Response(content=contenido, media_type="application/zip",
                        headers={"Content-Disposition": _content_disposition(nombre), "X-PDF-Info": info})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado generando las versiones de '%s'", req.filename)
        raise HTTPException(status_code=500, detail=(
            "Ocurrió un error inesperado al generar las versiones. Tu trabajo sigue intacto y el XML no se ve afectado: "
            f"vuelve a intentarlo. Si se repite, envía al desarrollador el registro «{ERROR_LOG_PATH}». "
            f"(Detalle técnico: {_detalle_tecnico(exc)})"))


# ── Corregir con el celular (3.17) ──────────────────────────────────────────
class CorregirEnlaceRequest(BaseModel):
    """Lo mismo que exportar (la evaluación y sus opciones) y, si hay versiones, cuáles. No se guarda nada."""
    filename: str
    total_points: float = Field(gt=0, le=100_000, allow_inf_nan=False)
    questions: List[Dict[str, Any]]
    answer_key: Dict[str, Any]
    datos: DatosPortada = DatosPortada()
    versiones: List[VersionPdf] = Field(default_factory=list, max_length=versiones.MAX_VERSIONES)
    grupos: List[int] = Field(default_factory=list, max_length=grupos.MAX_GRUPOS)   # sus listas van al teléfono


# Un código QR de versión 40 con corrección baja lleva ~2 950 bytes; más allá no se lee bien desde una pantalla.
LIMITE_QR = 1900
TROZO_QR = 1880                  # lo de cada parte, dejando sitio a «p=id.parte.de.»
MAX_TROZOS = 9


def _codigos_de_la_clave(datos: str) -> List[Dict[str, Any]]:
    """Los códigos con los que viaja la evaluación: uno, o varios trozos que el teléfono junta. Si ni así (más de
    nueve), queda el enlace entero para copiarlo."""
    entero = [{"url": f"{URL_CORREGIR}#d={datos}", "lista": False, "clave": True}]
    n = -(-len(datos) // TROZO_QR)
    if len(datos) <= LIMITE_QR or n > MAX_TROZOS:
        return entero
    ident = hashlib.sha256(datos.encode("ascii")).hexdigest()[:6]
    paso = -(-len(datos) // n)
    return [{"url": f"{URL_CORREGIR}#p={ident}.{i + 1}.{n}.{datos[i * paso:(i + 1) * paso]}", "lista": False, "clave": True, "parte": True}
            for i in range(n)]


def _enlace_corregir_sync(req: CorregirEnlaceRequest, clave: Dict[int, Any]) -> Dict[str, Any]:
    d = req.datos
    _opciones_validas(d)
    validar_para_exportar(req.questions, clave)
    stem = _nombre_base(req.filename)
    pedidas = [(v.etiqueta.strip(), v) for v in req.versiones] or [("", None)]
    if len({e.upper() for e, _ in pedidas}) != len(pedidas) or (req.versiones and not all(e for e, _ in pedidas)):
        raise HTTPException(status_code=422, detail="Cada versión necesita un nombre distinto.")
    salida, resumen, avisos = [], [], []
    for i, (etiqueta, v) in enumerate(pedidas):
        try:
            if v is None:
                qs, clave_v, total = req.questions, clave, req.total_points
            else:
                qs, clave_v = versiones.subconjunto(req.questions, clave, v.nums, {int(k): p for k, p in v.puntos.items()})
                total = v.total_points
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Versión {etiqueta}: {exc}")
        # Se arma y se mide la hoja igual que para imprimirla: lo que lee el celular sale de las mismas filas y de los
        # mismos lugares que el papel.
        datos = _datos_examen(d.model_copy(update={"hoja_corregible": True, "contenido": "folleto_hoja_clave", "documento": "hoja",
                                                   "plegado": False}), stem, etiqueta, i)
        try:
            plan, posiciones = exportar_pdf.preparar_plan(qs, clave_v, total, datos)
        except exportar_pdf.PuntosNoEnteros as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        hoja = plan.corregible
        if hoja is None or posiciones is None:
            motivo = next((a for a in plan.avisos if "hoja para el celular" in a or "Ninguna pregunta" in a), "")
            raise HTTPException(status_code=422, detail=(f"Versión {etiqueta}: " if etiqueta else "") + (motivo or (
                "Ninguna pregunta se puede calificar con la cámara: solo opción múltiple, verdadero o falso, "
                "emparejamiento, «Completar» con opciones y ordenar.")))
        salida.append(omr.version_de_hoja(hoja, etiqueta or (d.version or "—"), posiciones))
        if any(f.multiple for f in hoja.filas):
            # La hoja pudo imprimirse antes de aceptar una segunda respuesta: el celular lee las dos disposiciones.
            antes, posiciones_antes = exportar_pdf.preparar_plan(qs, clave_v, total, replace(datos, indicacion_de_una=True))
            if antes.corregible is not None and posiciones_antes is not None:
                omr.anadir_alterna(salida[-1], antes.corregible, posiciones_antes)
        resumen.append({"etiqueta": etiqueta, "filas": len(hoja.filas), "puntos": hoja.total, "a_mano": hoja.manual,
                        "hojas": max(p[0] for p in posiciones.values()) + 1})
        avisos += [f"Versión {etiqueta}: {a}" if etiqueta else a for a in plan.avisos if "a mano" in a]
    titulo = " · ".join(x for x in (d.materia, d.actividad) if x) or stem
    paq = omr.empaquetar_enlace(titulo, d.papel if d.papel in omr.PAPELES_MM else "carta", salida)
    listas, partes_de_lista = _listas_para_el_telefono(req.grupos)
    url = f"{URL_CORREGIR}#d={paq['datos']}"
    largo = paq["bytes"] + sum(len(p) + 3 for p in partes_de_lista)
    if largo <= LIMITE_QR:                        # todo en un código: un solo escaneo
        url += "".join(f"&g={p}" for p in partes_de_lista)
        codigos = [{"url": url, "lista": bool(partes_de_lista), "clave": True}]
    else:                                         # primero la evaluación y después las listas, juntando las que quepan
        codigos = _codigos_de_la_clave(paq["datos"])
        pendientes, actual = list(partes_de_lista), []
        while pendientes:
            actual.append(pendientes.pop(0))
            if not pendientes or sum(len(p) + 3 for p in actual + pendientes[:1]) > LIMITE_QR:
                codigos.append({"url": f"{URL_CORREGIR}#g=" + "&g=".join(actual), "lista": True, "clave": False})
                actual = []
    # `url` es el enlace que se copia: si la evaluación va en trozos, el entero.
    return {"url": url if codigos[0].get("parte") else codigos[0]["url"], "bytes": paq["bytes"], "cabe_en_qr": paq["bytes"] <= LIMITE_QR,
            "codigos": codigos, "listas": listas, "versiones": resumen, "avisos": avisos}


def _listas_para_el_telefono(ids: List[int]):
    """([{grupo, estudiantes}], [los textos «g=» ya comprimidos, partidos para que cada uno quepa en un código])."""
    resumen, textos = [], []
    for gid in dict.fromkeys(ids):
        g = grupos.leer(gid)
        if g is None:
            raise HTTPException(status_code=422, detail="Uno de los grupos elegidos ya no existe: vuelve a abrir esta ventana.")
        materia = (get_materia(g["materia_id"]) or {}).get("nombre", "")
        estudiantes = [(clave_cedula(e["cedula"]), ", ".join(x for x in (e["apellidos"], e["nombres"]) if x), e["correo"] or "")
                       for e in g["lista"] if not e["retirado"]]
        clave = hashlib.sha256(f"{plano(materia)}|{plano(g['nombre'])}|{plano(g['horario'] or '')}".encode("utf-8")).hexdigest()[:10]
        nombre = " · ".join(x for x in (g["nombre"], g["horario"]) if x)
        for partes in range(1, len(estudiantes) + 2):
            tam = -(-len(estudiantes) // partes) or 1
            trozos = [estudiantes[i:i + tam] for i in range(0, len(estudiantes), tam)] or [[]]
            paquetes = [omr.empaquetar_grupo(nombre, materia, clave, t, i, len(trozos)) for i, t in enumerate(trozos, 1)]
            if all(p["bytes"] <= LIMITE_QR - 100 for p in paquetes):
                break
        textos += [p["datos"] for p in paquetes]
        resumen.append({"grupo": nombre, "estudiantes": len(estudiantes)})
    return resumen, textos


@router.post("/api/corregir_enlace")
async def api_corregir_enlace(req: CorregirEnlaceRequest):
    """El enlace (y por tanto el código QR) que abre el corrector del celular con las claves de esta evaluación."""
    try:
        clave = {int(k): v for k, v in req.answer_key.items()}
    except ValueError:
        raise HTTPException(status_code=422, detail="Las claves de answer_key deben ser enteros.")
    req.filename = _nombre_nfc(req.filename)
    try:
        return await run_in_threadpool(_enlace_corregir_sync, req, clave)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado armando el enlace para corregir '%s'", req.filename)
        raise HTTPException(status_code=500, detail=(
            "Ocurrió un error inesperado al preparar la corrección con el celular. Tu trabajo sigue intacto: vuelve a intentarlo. "
            f"Si se repite, envía al desarrollador el registro «{ERROR_LOG_PATH}». (Detalle técnico: {_detalle_tecnico(exc)})"))


# ── Vista previa ────────────────────────────────────────────────────────────
_CERROJO_RENDER = CERROJO_PDFIUM        # el mismo que usan la lectura de escaneados y el recorte de imágenes


# Cambiar de página (o volver a un documento ya visto) no rehace el PDF: con la hoja para el celular, o con muchas
# fórmulas e imágenes, armarlo tarda bastante más que dibujar una página. Solo en memoria, y muy pocos.
_PREVIAS: "OrderedDict[bytes, Any]" = OrderedDict()
_PREVIAS_MAX = 4                        # los tres documentos y uno más
_PREVIAS_CERROJO = threading.Lock()


def _pdf_de_previa(req: ExportarPdfRequest, clave: Dict[int, Any]):
    huella = hashlib.sha256(req.model_dump_json().encode("utf-8", "surrogatepass")).digest()
    with _PREVIAS_CERROJO:
        r = _PREVIAS.get(huella)
        if r is not None:
            _PREVIAS.move_to_end(huella)
            return r
    r = _exportar_sync(req, clave)          # lo que falla no se guarda: se vuelve a intentar entero
    with _PREVIAS_CERROJO:
        _PREVIAS[huella] = r
        while len(_PREVIAS) > _PREVIAS_MAX:
            _PREVIAS.popitem(last=False)
    return r


def _vista_previa_sync(req: ExportarPdfRequest, clave: Dict[int, Any], pagina: int, ancho: Optional[int] = None):
    r = _pdf_de_previa(req, clave)
    with _CERROJO_RENDER:
        doc = pdfium.PdfDocument(r.pdf)
        try:
            n = len(doc)
            pag = doc[min(max(pagina, 1), n) - 1]
            # `ancho`: los píxeles que la hoja ocupa en la pantalla del docente (densidad.js); a 2400, 0,03 s más
            imagen = pag.render(scale=ancho / pag.get_width() if ancho else 1.4).to_pil().convert("RGB")
        finally:
            doc.close()
    salida = io.BytesIO()
    imagen.save(salida, "PNG", optimize=False)
    return salida.getvalue(), n, r.partes_automaticas


@router.post("/api/vista_previa_pdf")
async def api_vista_previa_pdf(req: ExportarPdfRequest, pagina: int = Query(1, ge=1, le=2000),
                               ancho: Optional[int] = Query(None, ge=400, le=2400)):
    try:
        clave = {int(k): v for k, v in req.answer_key.items()}
    except ValueError:
        raise HTTPException(status_code=422, detail="Las claves de answer_key deben ser enteros.")
    req.filename = _nombre_nfc(req.filename)
    try:
        png, paginas, partes = await run_in_threadpool(_vista_previa_sync, req, clave, pagina, ancho)
        # X-PDF-Partes: lo que cada parte dice por sí sola (JSON en ASCII, para ir en una cabecera)
        return Response(content=png, media_type="image/png",
                        headers={"X-PDF-Paginas": str(paginas), "X-PDF-Partes": json.dumps(partes), "Cache-Control": "no-store"})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error inesperado en la vista previa del PDF de '%s'", req.filename)
        raise HTTPException(status_code=500, detail=f"No se pudo preparar la vista previa. (Detalle técnico: {_detalle_tecnico(exc)})")


# ── Perfiles de encabezado ──────────────────────────────────────────────────
LIMITE_LOGO_PERFIL = 400_000      # base64: el diálogo reduce los logos a 320 px (unos pocos KB)


class PerfilPdf(BaseModel):
    """Lo que se guarda en un perfil: el encabezado y el formato, NO lo propio de cada examen
    (materia, actividad, grupo, fecha, qué incluir)."""
    institucion: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    facultad: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    departamento: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    docente: str = Field("", max_length=exportar_pdf.LIMITE_CAMPO)
    rotulo_docente: str = "facilitador"
    instrucciones: str = Field("", max_length=exportar_pdf.LIMITE_INSTRUCCIONES)
    logo_izquierdo: str = Field("", max_length=LIMITE_LOGO_PERFIL)
    logo_derecho: str = Field("", max_length=LIMITE_LOGO_PERFIL)
    papel: str = "carta"
    margenes: str = "moderados"
    fuente_titulos: str = "dejavu"
    tam_titulos: float = Field(11.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    fuente_preguntas: str = "dejavu"
    tam_preguntas: float = Field(10.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    campos_estudiante: bool = True
    partes: bool = True
    mezclar: bool = True
    puntos_por_pregunta: bool = True
    puntos_enteros: bool = True        # los perfiles nuevos (y los viejos, al leerlos) usan puntos enteros
    renglones_ensayo: int = Field(6, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    # Recuadro para el procedimiento y, con «Partes», el orden y los textos de cada una.
    procedimiento_numerica: bool = False
    procedimiento_corta: bool = False
    renglones_procedimiento: int = Field(4, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    orden_partes: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.NOMBRE_PARTE))
    textos_partes: Dict[str, TextoParte] = Field(default_factory=dict, max_length=len(exportar_pdf.NOMBRE_PARTE))
    cuadro_puntos: bool = False
    saltos_partes: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.NOMBRE_PARTE))


def _nombre_perfil(nombre: str) -> str:
    n = " ".join(str(nombre or "").split())
    if not n or len(n) > 60 or "/" in n or "\\" in n:
        raise HTTPException(status_code=422, detail="El nombre del perfil debe tener entre 1 y 60 caracteres y no puede llevar «/» ni «\\».")
    return n


def _perfiles(operacion, *args):
    try:
        return operacion(*args)
    except (sqlite3.Error, OSError) as exc:
        logger.exception("Error en los perfiles del PDF")
        raise HTTPException(status_code=503, detail=f"No se pudo acceder a los perfiles guardados ({type(exc).__name__}).")


@router.get("/api/perfiles_pdf")
def api_perfiles_pdf():
    salida = []
    for fila in _perfiles(list_perfiles):
        try:
            datos = json.loads(fila["datos"])
        except ValueError:
            continue                    # un perfil dañado no impide ver los demás
        if isinstance(datos, dict):
            salida.append({"nombre": fila["nombre"], "datos": datos, "actualizado": fila["actualizado"]})
    return salida


@router.put("/api/perfiles_pdf/{nombre}")
def api_guardar_perfil_pdf(nombre: str, body: PerfilPdf):
    n = _nombre_perfil(nombre)
    if (body.rotulo_docente not in exportar_pdf.ROTULOS or body.papel not in exportar_pdf.PAPELES
            or body.margenes not in exportar_pdf.MARGENES or body.fuente_titulos not in exportar_pdf.FUENTES
            or body.fuente_preguntas not in exportar_pdf.FUENTES or not _partes_validas(body)):
        raise HTTPException(status_code=422, detail="El perfil trae opciones no válidas.")
    if not _perfiles(save_perfil, n, body.model_dump_json()):
        raise HTTPException(status_code=422, detail=f"Ya hay {MAX_PERFILES} perfiles guardados: borra alguno para crear otro.")
    return {"nombre": n}


class RenombrarPerfil(BaseModel):
    nuevo: str


@router.post("/api/perfiles_pdf/{nombre}/renombrar")
def api_renombrar_perfil_pdf(nombre: str, body: RenombrarPerfil):
    res = _perfiles(rename_perfil, _nombre_perfil(nombre), _nombre_perfil(body.nuevo))
    if res == "no_existe":
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    if res == "ya_existe":
        raise HTTPException(status_code=409, detail="Ya tienes un perfil con ese nombre.")
    return {"nombre": _nombre_perfil(body.nuevo)}


@router.delete("/api/perfiles_pdf/{nombre}")
def api_borrar_perfil_pdf(nombre: str):
    if not _perfiles(delete_perfil, _nombre_perfil(nombre)):
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    return {"deleted": True}


# ── Estilos de papel guardados (3.17) ───────────────────────────────────────
class EstiloPdf(BaseModel):
    """Lo que se guarda en un estilo de papel: cómo se ve el examen impreso, NO su encabezado ni lo propio de cada examen."""
    estilo: str = "clasico"
    densidad: str = "normal"
    columnas: int = 1
    opciones_en_linea: bool = False
    fondo_recuadros: str = "blanco"
    hoja_estilo: str = "burbujas"
    pie_campos: List[str] = Field(default_factory=list, max_length=len(exportar_pdf.PIE_CAMPOS))
    pie_numero: bool = True
    pie_posicion: str = "derecha"
    antes_de_empezar: bool = False
    antes_materiales: Dict[str, str] = Field(default_factory=dict, max_length=len(exportar_pdf.MATERIALES))
    antes_extra: List[str] = Field(default_factory=list, max_length=exportar_pdf.MAX_EXTRA)
    papel: str = "carta"
    margenes: str = "moderados"
    fuente_titulos: str = "dejavu"
    tam_titulos: float = Field(11.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    fuente_preguntas: str = "dejavu"
    tam_preguntas: float = Field(10.0, ge=exportar_pdf.TAM_MIN, le=exportar_pdf.TAM_MAX, allow_inf_nan=False)
    renglones_ensayo: int = Field(6, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    renglones_procedimiento: int = Field(4, ge=exportar_pdf.RENGLONES_MIN, le=exportar_pdf.RENGLONES_MAX)
    campos_estudiante: bool = True
    cuadro_puntos: bool = False
    puntos_por_pregunta: bool = True


@router.get("/api/estilos_pdf")
def api_estilos_pdf():
    salida = []
    for fila in _perfiles(list_estilos):
        try:
            datos = json.loads(fila["datos"])
        except ValueError:
            continue                    # un estilo dañado no impide ver los demás
        if isinstance(datos, dict):
            salida.append({"nombre": fila["nombre"], "datos": datos, "actualizado": fila["actualizado"]})
    return salida


@router.put("/api/estilos_pdf/{nombre}")
def api_guardar_estilo_pdf(nombre: str, body: EstiloPdf):
    n = _nombre_perfil(nombre)
    if (not _diseno_valido(body) or body.papel not in exportar_pdf.PAPELES or body.margenes not in exportar_pdf.MARGENES
            or body.fuente_titulos not in exportar_pdf.FUENTES or body.fuente_preguntas not in exportar_pdf.FUENTES):
        raise HTTPException(status_code=422, detail="El estilo trae opciones no válidas.")
    if not _perfiles(save_estilo, n, body.model_dump_json()):
        raise HTTPException(status_code=422, detail=f"Ya hay {MAX_ESTILOS} estilos guardados: borra alguno para crear otro.")
    return {"nombre": n}


@router.delete("/api/estilos_pdf/{nombre}")
def api_borrar_estilo_pdf(nombre: str):
    if not _perfiles(delete_estilo, _nombre_perfil(nombre)):
        raise HTTPException(status_code=404, detail="Estilo no encontrado")
    return {"deleted": True}
