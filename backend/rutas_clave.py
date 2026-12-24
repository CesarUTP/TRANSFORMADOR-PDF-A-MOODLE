"""
rutas_clave.py — la clave de Gemini, «Acerca de» y las actualizaciones.

  GET    /api/salud          firma para el launcher (sin token, ver seguridad.py)
  GET    /api/actualizacion  ¿hay una versión nueva?
  GET    /api/acerca         versión y dónde guarda la app lo del docente
  GET    /api/api-key        estado de la clave (nunca se devuelve completa)
  POST   /api/api-key        valida y guarda la clave (cifrada, ver credenciales.py)
  DELETE /api/api-key
  GET    /api/consumo        cuánto ha consumido la IA (totales, por día y detalle)
  DELETE /api/consumo        borra ese registro
"""

import logging
import unicodedata
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import actualizaciones
import consumo
import credenciales
import seguridad
from config import APP_VERSION
from database import get_db_path
from estado_servidor import ERROR_LOG_PATH

logger = logging.getLogger(__name__)

router = APIRouter()


# El launcher confirma con esta firma que quien responde en el puerto es
# este servidor y no otro programa (ver launcher._wait_for_server).
@router.get(seguridad.RUTA_SALUD, include_in_schema=False)
def api_salud(n: str = ""):
    return {"firma": seguridad.firma_salud(n)}


# ¿Hay una versión nueva? (ver actualizaciones.py). Corre en threadpool: la
# consulta a internet puede tardar unos segundos.
@router.get("/api/actualizacion")
def api_actualizacion(forzar: bool = False):
    return actualizaciones.comprobar(forzar)


# Datos para «Acerca de»: versión y dónde guarda la app lo del docente.
@router.get("/api/acerca")
def api_acerca():
    casa = str(Path.home())

    def corta(p) -> str:  # "~/Library/…" en vez de "/Users/nombre/Library/…"
        p = str(p)
        return "~" + p[len(casa):] if casa and p.startswith(casa) else p

    return {
        "version": APP_VERSION,
        "historial": corta(get_db_path()),
        "clave": corta(credenciales.ARCHIVO),
        "registro": corta(ERROR_LOG_PATH),
    }


class ApiKeyBody(BaseModel):
    clave: str


@router.get("/api/api-key")
def api_key_status():
    return credenciales.estado()


@router.post("/api/api-key")
def api_key_save(body: ApiKeyBody):
    # Al copiar suelen colarse espacios, saltos de línea o caracteres que no se ven (de un correo o un PDF).
    clave = "".join(c for c in body.clave if not c.isspace() and unicodedata.category(c) not in ("Cf", "Cc"))
    if not clave:
        raise HTTPException(status_code=422, detail="Pega tu clave en el cuadro de texto.")
    # Una clave solo lleva letras, números y signos ASCII: con un guion largo, la petición a Google ni siquiera sale.
    if not clave.isascii():
        raise HTTPException(status_code=422, detail="La clave tiene caracteres que no van. Cópiala otra vez desde Google AI Studio.")
    if len(clave) < 20:
        raise HTTPException(status_code=422, detail="Esa clave es demasiado corta. Revisa que la copiaste completa.")
    try:
        credenciales.validar(clave)
    except credenciales.ClaveInvalida:
        # Google tarda un poco en reconocer una clave recién creada, y mientras tanto contesta lo mismo que con una mala.
        raise HTTPException(status_code=422, detail=(
            "Google no aceptó esa clave. Revisa que la copiaste completa, sin espacios de más. "
            "Si la acabas de crear, espera un par de minutos e inténtalo otra vez."))
    except credenciales.SinConexion as exc:
        logger.warning("No se pudo comprobar la clave de Gemini: %s", exc)
        raise HTTPException(status_code=503, detail="No se pudo comprobar la clave con Google. Revisa tu conexión a internet e inténtalo otra vez.")
    try:
        credenciales.guardar(clave)
    except OSError as exc:
        logger.exception("No se pudo escribir la clave de Gemini")
        raise HTTPException(status_code=500, detail=(
            "La clave es válida, pero no se pudo guardar en este equipo (falta permiso o espacio en la "
            f"carpeta de datos de la aplicación: {type(exc).__name__}). Revisa el permiso de esa carpeta e inténtalo de nuevo."))
    except Exception as exc:  # noqa: BLE001
        logger.exception("No se pudo guardar la clave de Gemini")
        raise HTTPException(status_code=500, detail=f"La clave es válida, pero no se pudo guardar ({type(exc).__name__}).")
    return credenciales.estado()


@router.delete("/api/api-key")
def api_key_delete():
    try:
        credenciales.borrar()
    except OSError as exc:
        logger.exception("No se pudo borrar la clave de Gemini")
        raise HTTPException(status_code=500, detail=(
            "No se pudo borrar la clave guardada (falta permiso en la carpeta de datos de la aplicación: "
            f"{type(exc).__name__}). Revisa el permiso de esa carpeta e inténtalo de nuevo."))
    return credenciales.estado()


# Cuánto ha consumido la IA con la clave actual (ver consumo.py).
@router.get("/api/consumo")
def api_consumo(periodo: str = "mes"):
    try:
        return consumo.resumen(periodo, credenciales.get_api_key() or "")
    except Exception as exc:  # noqa: BLE001 — la base del equipo puede no estar disponible
        logger.warning("No se pudo leer el consumo: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="No se pudo leer el registro del consumo.")


@router.delete("/api/consumo")
def api_borrar_consumo():
    try:
        consumo.borrar()
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo borrar el consumo: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="No se pudo borrar el registro del consumo.")
    return {"ok": True}
