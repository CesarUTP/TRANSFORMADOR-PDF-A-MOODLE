"""
actualizaciones.py — ¿hay una versión más nueva de la app?

Al arrancar, la interfaz pregunta a /api/actualizacion; aquí se descarga
un JSON pequeño (config.URL_ACTUALIZACIONES) con esta forma:

    {"version": "1.3", "url": "https://github.com/…/releases/…", "notas": "…"}

Todo lo que viene de afuera se trata como no confiable: tamaño máximo,
versión con formato numérico, enlace solo dentro de PREFIJO_DESCARGAS y
notas recortadas (la interfaz además las muestra como texto, no HTML).
Cualquier fallo (sin internet, 404, JSON raro) equivale a "no hay nada
nuevo": el aviso es una ayuda, nunca debe molestar ni bloquear.
"""

import json
import logging
import re

import requests

from config import APP_VERSION, PREFIJO_DESCARGAS, URL_ACTUALIZACIONES, direccion_permitida

logger = logging.getLogger(__name__)

_MAX_BYTES = 16 * 1024
_VERSION = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")
_cache: dict | None = None


def _tupla(version: str) -> tuple:
    return tuple(int(p) for p in version.split("."))


def _consultar() -> dict:
    """
    Devuelve siempre "estado", para que la interfaz no confunda «estás al
    día» con «no se pudo preguntar»:
      "al_dia" — se consultó y no hay nada más nuevo.
      "nueva"  — hay una versión más nueva (con version, url y notas).
      "error"  — no se pudo saber: sin internet, el servidor no respondió
                 o la respuesta no era válida ("motivo" dice cuál).
    """
    def error(motivo: str) -> dict:
        return {"estado": "error", "hay": False, "actual": APP_VERSION, "motivo": motivo}

    try:
        r = requests.get(URL_ACTUALIZACIONES, timeout=4, stream=True, allow_redirects=False)
        try:
            if r.status_code != 200:
                return error("servidor")
            cuerpo = r.raw.read(_MAX_BYTES + 1, decode_content=True)
        finally:
            r.close()
    except requests.RequestException as exc:  # sin conexión, DNS, tiempo agotado…
        logger.info("No se pudo comprobar si hay actualizaciones: %s", type(exc).__name__)
        return error("conexion")
    except Exception as exc:  # noqa: BLE001
        logger.info("No se pudo comprobar si hay actualizaciones: %s", type(exc).__name__)
        return error("servidor")
    try:
        datos = json.loads(cuerpo.decode("utf-8")) if len(cuerpo) <= _MAX_BYTES else None
    except ValueError:
        datos = None
    if not isinstance(datos, dict):
        return error("respuesta")
    version, url = str(datos.get("version", "")), str(datos.get("url", ""))
    if not _VERSION.fullmatch(version) or not direccion_permitida(url, (PREFIJO_DESCARGAS,)) or len(url) > 300:
        return error("respuesta")
    if _tupla(version) <= _tupla(APP_VERSION):
        return {"estado": "al_dia", "hay": False, "actual": APP_VERSION}
    return {"estado": "nueva", "hay": True, "actual": APP_VERSION, "version": version, "url": url,
            "notas": str(datos.get("notas", ""))[:300]}


def comprobar(forzar: bool = False) -> dict:
    """Una consulta por arranque; `forzar` (botón «Buscar actualizaciones»
    de Acerca de) vuelve a preguntar."""
    global _cache
    if _cache is None or forzar:
        resultado = _consultar()
        # Un fallo no se guarda: la próxima vez se vuelve a intentar.
        if resultado["estado"] != "error":
            _cache = resultado
        return resultado
    return _cache
