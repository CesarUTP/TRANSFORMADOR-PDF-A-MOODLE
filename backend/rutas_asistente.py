"""
rutas_asistente.py — Cato (3.6): crear una evaluación con IA (ver asistente_ia.py).

  POST /api/asistente/material   Lee un PDF, Word, PowerPoint o TXT y lo guarda en memoria (sin IA). → {id, nombre, palabras…}
  POST /api/asistente/temas      Lee el material y ofrece los temas (cato_plan.leer_temas).
  POST /api/asistente/toque      Convierte en reglas lo que escribió el docente (cato_plan.entender_toque).
  POST /api/asistente/propuesta  Una línea por pregunta, para que el docente la apruebe (cato_plan.proponer).
  POST /api/asistente/otra_idea  Cambia UNA línea de la propuesta (cato_plan.otra_idea).
  POST /api/asistente/crear      La evaluación, con la forma de una conversión (cato_crear.crear_evaluacion).

«temas», «propuesta» y «crear» responden con el avance en NDJSON, como /api/parse_stream: comparten el cupo de las
conversiones, se cancelan al cerrar la conexión y reintentan una vez un fallo inesperado sin volver a llamar a la IA
(ia_cache). «toque» y «otra_idea» son cortas y usan el cupo de las ayudas del editor.
"""

import json
from typing import Any, Dict

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

import asistente_ia
import cato_crear
import cato_plan
import consumo
from estado_servidor import _con_cupo_puntual, _ndjson_progress_stream, _nombre_nfc
from xml_builder import quitar_sustitutos

router = APIRouter()


def _cuerpo(raw: bytes) -> Dict[str, Any]:
    try:
        datos = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        datos = None
    if not isinstance(datos, dict):
        raise HTTPException(status_code=422, detail="El pedido llegó vacío o mal formado.")
    return quitar_sustitutos(datos)


def _nombrar(cuerpo) -> None:
    """Para el consumo: si la evaluación aún no tiene nombre, lo que arma Cato se nombra por su tema."""
    encargo = (cuerpo or {}).get("encargo")
    consumo.nombrar(encargo.get("tema") if isinstance(encargo, dict) else "", solo_si_falta=True)


def _con_avance(hacer):
    """`hacer(cuerpo, progress, ia_cache)` con la forma que espera _ndjson_progress_stream."""
    def correr(raw: bytes, _nombre: str, progress=None, ia_cache=None):
        cuerpo = _cuerpo(raw)
        _nombrar(cuerpo)
        return hacer(cuerpo, progress, ia_cache)
    return correr


@router.post("/api/asistente/material")
async def api_asistente_material(file: UploadFile = File(...)):
    raw = await file.read()
    return await run_in_threadpool(asistente_ia.leer_material, raw, _nombre_nfc(file.filename) or "material")


async def _antes(request: Request) -> bytes:
    """Lo que se puede decir sin la IA (pedido incompleto, archivo olvidado, sin clave) se responde de inmediato
    con su código; la llamada larga va después, con avance."""
    raw = await request.body()
    await run_in_threadpool(cato_plan.comprobar_pedido, _cuerpo(raw))
    return raw


@router.post("/api/asistente/temas")
async def api_asistente_temas(request: Request):
    return _ndjson_progress_stream(_con_avance(cato_plan.leer_temas), await _antes(request), "Cato")


@router.post("/api/asistente/propuesta")
async def api_asistente_propuesta(request: Request):
    return _ndjson_progress_stream(_con_avance(cato_plan.proponer), await _antes(request), "Cato")


@router.post("/api/asistente/crear")
async def api_asistente_crear(request: Request):
    return _ndjson_progress_stream(_con_avance(cato_crear.crear_evaluacion), await _antes(request), "Cato")


async def _corta(request: Request, hacer):
    cuerpo = _cuerpo(await request.body())
    _nombrar(cuerpo)
    return await run_in_threadpool(_con_cupo_puntual, hacer, cuerpo)


@router.post("/api/asistente/toque")
async def api_asistente_toque(request: Request):
    return await _corta(request, cato_plan.entender_toque)


@router.post("/api/asistente/otra_idea")
async def api_asistente_otra_idea(request: Request):
    return await _corta(request, cato_plan.otra_idea)
