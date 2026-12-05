"""
rutas_ayuda.py — ayudas de IA del editor, de UNA pregunta cada una.

  POST /api/retroalimentacion   «Escribir con IA»
  POST /api/mejorar_enunciado   «Mejorar redacción»
  POST /api/sugerir_respuesta   «Sugerir respuesta» (IA asistida, 2.0)
  POST /api/mejorar_opciones    «Mejorar opciones incorrectas» (3.15)
  POST /api/cambiar_tipo        «Cambiar el tipo con Cato» (3.15)

Y las de TODA la evaluación (3.15, revision_ia.py):

  POST /api/revisar_clave       «Revisar la clave»: Cato contesta sin verla
  POST /api/retroalimentaciones «Escribir la retroalimentación» de las que no la tienen
  POST /api/niveles             el nivel de exigencia de cada pregunta (pantalla final)

Tienen su propio cupo (_CUPOS_IA_PUNTUAL en estado_servidor.py): no esperan
detrás de una conversión larga.
"""

from typing import Any, Dict, List

from fastapi import APIRouter
from pydantic import BaseModel

import ayuda_ia
import revision_ia
from estado_servidor import _con_cupo_puntual

router = APIRouter()


class RetroalimentacionBody(BaseModel):
    pregunta: Dict[str, Any]
    respuesta: Any = None


# Botón «Escribir con IA» del editor: la retroalimentación de UNA pregunta.
# Tiene su propio cupo (no espera detrás de una conversión larga).
@router.post("/api/retroalimentacion")
def api_retroalimentacion(body: RetroalimentacionBody):
    return {"retroalimentacion": _con_cupo_puntual(ayuda_ia.generar, body.pregunta, body.respuesta)}


class EnunciadoBody(BaseModel):
    pregunta: Dict[str, Any]


# Botón «Mejorar redacción» del editor: el enunciado de UNA pregunta.
@router.post("/api/mejorar_enunciado")
def api_mejorar_enunciado(body: EnunciadoBody):
    return _con_cupo_puntual(ayuda_ia.mejorar_enunciado, body.pregunta)


# IA asistida: cuando la clave falta, la IA PROPONE una respuesta (con su motivo).
# El editor la muestra marcada y solo la aplica si el docente la acepta.
@router.post("/api/sugerir_respuesta")
def api_sugerir_respuesta(body: RetroalimentacionBody):
    return _con_cupo_puntual(ayuda_ia.sugerir_respuesta, body.pregunta, body.respuesta)


# Cato propone opciones incorrectas más creíbles para UNA selección múltiple (el docente acepta o rechaza).
@router.post("/api/mejorar_opciones")
def api_mejorar_opciones(body: RetroalimentacionBody):
    return _con_cupo_puntual(revision_ia.mejorar_opciones, body.pregunta, body.respuesta)


class CambiarTipoBody(BaseModel):
    pregunta: Dict[str, Any]
    respuesta: Any = None
    tipo: str


# Cato propone la misma pregunta en otro tipo (el editor la muestra antes de cambiar nada).
@router.post("/api/cambiar_tipo")
def api_cambiar_tipo(body: CambiarTipoBody):
    return _con_cupo_puntual(revision_ia.cambiar_tipo, body.pregunta, body.respuesta, body.tipo)


class EvaluacionBody(BaseModel):
    preguntas: List[Any]
    clave: Dict[str, Any] = {}


@router.post("/api/revisar_clave")
def api_revisar_clave(body: EvaluacionBody):
    return _con_cupo_puntual(revision_ia.revisar_clave, body.preguntas, body.clave)


@router.post("/api/retroalimentaciones")
def api_retroalimentaciones(body: EvaluacionBody):
    return _con_cupo_puntual(revision_ia.retroalimentaciones, body.preguntas, body.clave)


@router.post("/api/niveles")
def api_niveles(body: EvaluacionBody):
    return _con_cupo_puntual(revision_ia.clasificar_niveles, body.preguntas, body.clave)
