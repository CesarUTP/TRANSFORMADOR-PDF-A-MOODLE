"""
rutas_asistente.py — Cato (3.6): crear una evaluación con IA (ver asistente_ia.py).

  POST /api/asistente/material   Lee un PDF, Word, PowerPoint o TXT y lo guarda en memoria (sin IA). → {id, nombre, palabras…}
  POST /api/asistente/resumen    1.ª llamada: qué va a tener la evaluación, para que el docente lo apruebe.
  POST /api/asistente/crear      2.ª y 3.ª llamadas: la evaluación, con la forma de una conversión (/api/parse).

Las dos últimas reciben JSON y responden con el avance en NDJSON, como /api/parse_stream: comparten el cupo de
las conversiones, se cancelan al cerrar la conexión y reintentan una vez un fallo inesperado sin volver a llamar a
la IA (ia_cache).
"""

import json
from typing import Any, Dict

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

import asistente_ia
import consumo
from estado_servidor import _ndjson_progress_stream, _nombre_nfc

router = APIRouter()


def _cuerpo(raw: bytes) -> Dict[str, Any]:
    try:
        datos = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        datos = None
    if not isinstance(datos, dict):
        raise HTTPException(status_code=422, detail="El pedido llegó vacío o mal formado.")
    return datos


def _nombrar(cuerpo) -> None:
    """Para el consumo: si la evaluación aún no tiene nombre, lo que arma Cato se nombra por su tema."""
    encargo = (cuerpo or {}).get("encargo")
    consumo.nombrar(encargo.get("tema") if isinstance(encargo, dict) else "", solo_si_falta=True)


def _resumen(raw: bytes, _nombre: str, progress=None, ia_cache=None):
    cuerpo = _cuerpo(raw)
    _nombrar(cuerpo)
    return asistente_ia.proponer_resumen(cuerpo, progress, ia_cache)


def _crear(raw: bytes, _nombre: str, progress=None, ia_cache=None):
    cuerpo = _cuerpo(raw)
    _nombrar(cuerpo)
    return asistente_ia.crear_evaluacion(cuerpo, progress, ia_cache)


@router.post("/api/asistente/material")
async def api_asistente_material(file: UploadFile = File(...)):
    raw = await file.read()
    return await run_in_threadpool(asistente_ia.leer_material, raw, _nombre_nfc(file.filename) or "material")


async def _antes(request: Request) -> bytes:
    """Lo que se puede decir sin la IA (pedido incompleto, archivo olvidado, sin clave) se responde de inmediato
    con su código; la llamada larga va después, con avance."""
    raw = await request.body()
    await run_in_threadpool(asistente_ia.comprobar_pedido, _cuerpo(raw))
    return raw


@router.post("/api/asistente/resumen")
async def api_asistente_resumen(request: Request):
    return _ndjson_progress_stream(_resumen, await _antes(request), "Cato")


@router.post("/api/asistente/crear")
async def api_asistente_crear(request: Request):
    return _ndjson_progress_stream(_crear, await _antes(request), "Cato")
