"""
rutas_original.py — «Revisión con el original»: el recorte de la página de una pregunta.

  GET /api/original/{original_id}/pagina/{pagina}   PNG de la página (o de la zona de la pregunta)
  GET /api/original/{original_id}/documento         los párrafos de una pregunta de un Word (JSON)

El PDF vive solo en memoria mientras la app está abierta (ver originales.py).
Si el id ya no existe (la app se reabrió, o otra conversión lo desplazó) es un
404 con un mensaje que la interfaz muestra tal cual.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

import originales

router = APIRouter()

MENSAJE_NO_DISPONIBLE = (
    "El original ya no está disponible: solo se conserva mientras la aplicación está abierta, "
    "y no se guarda en Mis materias. Vuelve a convertir la evaluación para verlo."
)


@router.get("/api/original/{original_id}/pagina/{pagina}")
async def api_original_pagina(
    original_id: str,
    pagina: int,
    vista: str = Query("recorte", pattern="^(recorte|pagina)$"),
    recuadro: Optional[str] = Query(None, max_length=80),
    zoom: float = Query(1.0, ge=1.0, le=3.0),
    ancho: Optional[int] = Query(None, ge=400, le=originales.ANCHO_MAX_PX),
):
    try:
        png = await run_in_threadpool(
            originales.renderizar, original_id, pagina, originales.parsear_recuadro(recuadro), vista, zoom, ancho)
    except originales.OriginalNoDisponible:
        raise HTTPException(status_code=404, detail=MENSAJE_NO_DISPONIBLE)
    except IndexError:
        raise HTTPException(status_code=404, detail="Esa página no existe en el documento.")
    except Exception:  # noqa: BLE001 — un PDF raro no debe tumbar la revisión
        raise HTTPException(status_code=422, detail="No se pudo dibujar esa página del original.")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/api/original/{original_id}/documento")
async def api_original_documento(
    original_id: str,
    desde: int = Query(..., ge=0, le=100_000),
    hasta: int = Query(..., ge=0, le=100_000),
    contexto: int = Query(0, ge=0, le=40),
):
    try:
        return await run_in_threadpool(originales.vista_docx, original_id, desde, hasta, contexto)
    except originales.OriginalNoDisponible:
        raise HTTPException(status_code=404, detail=MENSAJE_NO_DISPONIBLE)
    except IndexError:
        raise HTTPException(status_code=404, detail="Esa parte no existe en el documento.")
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="No se pudo mostrar esa parte del original.")
