"""
rutas_grupos.py — los grupos de cada materia: lista oficial, correos de Moodle y borrado (3.20).

  GET    /api/materias/{materia_id}/grupos          los grupos de la materia
  POST   /api/materias/{materia_id}/grupos/lista    lee la lista oficial; con confirmar=1, la guarda
  POST   /api/materias/{materia_id}/grupos/borrar   borra los grupos elegidos (lista y correos)
  GET    /api/grupos/{grupo_id}                     el grupo con sus estudiantes
  POST   /api/grupos/{grupo_id}/moodle              lee la exportación de Moodle; con confirmar=1, guarda los correos
  DELETE /api/grupos/{grupo_id}/moodle              borra los correos

Los archivos no se guardan: se leen en memoria y solo quedan cédula, nombre y correo.
"""

from typing import List

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

import grupos
import listas
from rutas_historial import _historial

router = APIRouter()

_SIN_GRUPO = "Ese grupo ya no existe."


async def _filas_de(file: UploadFile):
    datos = await file.read(listas.MAX_ARCHIVO + 1)
    try:
        return await run_in_threadpool(listas.leer_tabla, datos)
    except listas.ArchivoInvalido as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _grupo_o_404(grupo_id: int) -> dict:
    grupo = _historial(grupos.leer, grupo_id)
    if grupo is None:
        raise HTTPException(status_code=404, detail=_SIN_GRUPO)
    return grupo


@router.get("/api/grupos")
def api_todos_los_grupos():
    return _historial(grupos.todos)


@router.get("/api/materias/{materia_id}/grupos")
def api_grupos(materia_id: int):
    return _historial(grupos.de_materia, materia_id)


@router.post("/api/materias/{materia_id}/grupos/lista")
async def api_subir_lista(materia_id: int, file: UploadFile = File(...), confirmar: bool = Form(False),
                          nombre: str = Form("")):
    filas = await _filas_de(file)
    try:
        lista = await run_in_threadpool(listas.leer_lista, filas)
    except listas.ArchivoInvalido as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    lista["grupo"] = " ".join((nombre or lista["grupo"] or "Grupo").split())[:40]
    ya = await run_in_threadpool(_historial, grupos.buscar, materia_id, lista["grupo"], lista["horario"])
    if not confirmar:
        activos = [e for e in lista["estudiantes"] if not e["retirado"]]
        return {**{k: lista[k] for k in ("grupo", "horario", "materia", "codigo_materia", "periodo")},
                "estudiantes": len(activos), "retirados": len(lista["estudiantes"]) - len(activos),
                "nombres": [listas.nombre_completo(e) for e in activos[:5]], "actualiza": ya is not None}
    try:
        grupo_id = await run_in_threadpool(_historial, grupos.guardar_lista, materia_id, lista["grupo"], lista["horario"],
                                           lista["periodo"], lista["estudiantes"], lista["codigo_materia"])
    except grupos.LimiteDeGrupos:
        raise HTTPException(status_code=422, detail=f"Ya tienes {grupos.MAX_GRUPOS} grupos en esta materia: borra alguno para subir otro.")
    if grupo_id is None:
        raise HTTPException(status_code=404, detail="Materia no encontrada")
    return await run_in_threadpool(_grupo_o_404, grupo_id)


class GruposABorrar(BaseModel):
    ids: List[int] = Field(min_length=1, max_length=grupos.MAX_GRUPOS)


@router.post("/api/materias/{materia_id}/grupos/borrar")
def api_borrar_grupos(materia_id: int, body: GruposABorrar):
    return {"borrados": _historial(grupos.borrar, materia_id, body.ids)}


@router.get("/api/grupos/{grupo_id}")
def api_grupo(grupo_id: int):
    return _grupo_o_404(grupo_id)


@router.post("/api/grupos/{grupo_id}/moodle")
async def api_exportacion_moodle(grupo_id: int, file: UploadFile = File(...), confirmar: bool = Form(False)):
    grupo = await run_in_threadpool(_grupo_o_404, grupo_id)
    filas = await _filas_de(file)
    try:
        moodle = await run_in_threadpool(listas.leer_exportacion, filas)
    except listas.ArchivoInvalido as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    activos = [e for e in grupo["lista"] if not e["retirado"]]
    cruce = await run_in_threadpool(listas.cruzar, activos, moodle)
    if not cruce["correos"]:
        raise HTTPException(status_code=422, detail="Ningún estudiante de esa exportación está en la lista de este grupo. "
                                                    "¿Es la del curso correcto?")
    if confirmar:
        await run_in_threadpool(_historial, grupos.guardar_correos, grupo_id, cruce["correos"])
        return await run_in_threadpool(_grupo_o_404, grupo_id)
    nombre = {e["id"]: listas.nombre_completo(e) for e in activos}
    return {
        "cruzados": len(cruce["correos"]), "total": len(activos),
        "sin_correo": [nombre[i] for i in cruce["sin_correo"]],
        "sobran": cruce["sobran"][:50],
        "cedulas_distintas": [{"nombre": nombre[d["id"]], "lista": d["lista"], "moodle": d["moodle"]}
                              for d in cruce["cedulas_distintas"]],
    }


@router.delete("/api/grupos/{grupo_id}/moodle")
def api_quitar_moodle(grupo_id: int):
    if not _historial(grupos.quitar_correos, grupo_id):
        raise HTTPException(status_code=404, detail=_SIN_GRUPO)
    return _grupo_o_404(grupo_id)
