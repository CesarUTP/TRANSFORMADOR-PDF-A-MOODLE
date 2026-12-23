"""
consumo.py — Cuánto consume la IA (3.19): cada petición a Gemini con sus tokens y su costo aproximado.

Se registra en UN solo sitio (ia_gemini), y solo cuando la petición viene de una ruta de la app: la marca la
pone MarcarUso. Las pruebas y tests/eval.py llaman a la capa de IA sin marca, así que no escriben nada.

El precio sale del modelo que Google dice haber usado en cada respuesta (`modelVersion`), no del que la app
cree pedir. Se guarda el costo ya calculado: si Google cambia sus precios, lo anterior no se reescribe.

Nunca se guarda la clave (solo sus 4 últimos caracteres) ni nada de lo que se envía o se recibe.
"""

import contextvars
import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import unquote

import database
from config import PRECIO_CACHE_HORA, PRECIOS_IA

logger = logging.getLogger(__name__)

# Qué pidió el docente, según la ruta. Marca las peticiones que se anotan y queda en el registro (no se muestra).
ACCIONES = {
    "/api/parse": "Convertir un documento",
    "/api/parse_stream": "Convertir un documento",
    "/api/normalize_with_ai": "Leer un documento como imágenes",
    "/api/normalize_with_ai_stream": "Leer un documento como imágenes",
    "/api/asistente/resumen": "Cato: preparar el resumen",
    "/api/asistente/crear": "Cato: crear las preguntas",
    "/api/sugerir_respuesta": "Sugerir respuesta",
    "/api/mejorar_enunciado": "Mejorar redacción",
    "/api/mejorar_opciones": "Mejorar opciones incorrectas",
    "/api/cambiar_tipo": "Reescribir en otro tipo",
    "/api/otra_pregunta": "Dame otra",
    "/api/agregar_formato": "Agregar formato",
    "/api/revisar_clave": "Revisar la clave",
    "/api/retroalimentacion": "Retroalimentación de una pregunta",
    "/api/retroalimentaciones": "Retroalimentación de la evaluación",
    "/api/niveles": "Tiempo y exigencia",
}
CABECERA_ACTIVIDAD = b"x-catedra-actividad"
PERIODOS = ("mes", "30", "todo")
MAX_USOS_EN_PANTALLA = 200

_uso: contextvars.ContextVar = contextvars.ContextVar("catedra_uso_ia", default=None)


def _nombre_limpio(texto: Any) -> str:
    return " ".join("".join(c for c in str(texto or "") if c.isprintable()).split())[:120]


class MarcarUso:
    """Middleware ASGI: anota qué acción del docente está pidiendo la IA. La marca viaja con la petición
    (contextvars) también a los hilos de trabajo."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        accion = ACCIONES.get(scope.get("path")) if scope["type"] == "http" else None
        if accion is None:
            return await self.app(scope, receive, send)
        nombre = ""
        for clave, valor in scope.get("headers") or []:
            if clave == CABECERA_ACTIVIDAD:
                nombre = _nombre_limpio(unquote(valor.decode("latin-1")))
        ficha = _uso.set({"id": uuid.uuid4().hex, "accion": accion, "evaluacion": nombre})
        try:
            await self.app(scope, receive, send)
        finally:
            _uso.reset(ficha)


def nombrar(evaluacion: Any, *, solo_si_falta: bool = False) -> None:
    """Pone nombre a la evaluación del uso en curso (p. ej. el del archivo que se convierte)."""
    uso = _uso.get()
    nombre = _nombre_limpio(evaluacion)
    if uso is not None and nombre and not (solo_si_falta and uso["evaluacion"]):
        uso["evaluacion"] = nombre


def precios_de(modelo: str) -> Optional[tuple]:
    """(entrada, salida, caché) en dólares por millón, o None si no se conoce. «-001» es el mismo modelo."""
    for nombre, precios in PRECIOS_IA.items():
        if re.fullmatch(re.escape(nombre) + r"(-\d{3})?", modelo or ""):
            return precios
    return None


def costo(modelo: str, entrada: int, salida: int, cache: int = 0) -> Optional[float]:
    precios = precios_de(modelo)
    if precios is None:
        return None
    de_entrada, de_salida, de_cache = precios
    cache = max(0, min(cache, entrada))
    return ((entrada - cache) * de_entrada + cache * de_cache + salida * de_salida) / 1e6


def _guardar(uso: Dict[str, str], modelo: str, entrada: int, salida: int, cache: int,
             valor: Optional[float], clave: str) -> None:
    try:
        database.guardar_consumo({
            "momento": time.time(), "uso": uso["id"], "accion": uso["accion"], "evaluacion": uso["evaluacion"],
            "modelo": _nombre_limpio(modelo), "entrada": entrada, "salida": salida, "cache": cache,
            "costo": valor, "clave_fin": (clave or "")[-4:],
        })
    except Exception as exc:  # noqa: BLE001 — el registro nunca debe romper una conversión
        logger.warning("No se pudo anotar el consumo de la IA: %s", type(exc).__name__)


def registrar(*, modelo: str, entrada: int = 0, salida: int = 0, pensamiento: int = 0, cache: int = 0,
              clave: str = "") -> None:
    """Anota una petición. El «pensamiento» del modelo se cobra como salida."""
    uso = _uso.get()
    if uso is None:
        return
    try:   # se llama desde un `finally`: un dato raro de Google no puede tapar el resultado ni el error de la conversión
        entrada, cache = max(0, int(entrada)), max(0, int(cache))
        total_salida = max(0, int(salida)) + max(0, int(pensamiento))
        valor = costo(modelo, entrada, total_salida, cache)
    except (TypeError, ValueError):
        logger.warning("No se pudo anotar el consumo de la IA: cifras de uso que no son números.")
        return
    _guardar(uso, modelo, entrada, total_salida, cache, valor, clave)


def registrar_almacen(*, modelo: str, tokens: int, segundos: float, clave: str = "") -> None:
    """Lo que cuesta tener el material de Cato en el caché de Google mientras se usa (no suma tokens)."""
    uso = _uso.get()
    if uso is None or tokens <= 0:
        return
    valor = tokens / 1e6 * PRECIO_CACHE_HORA * max(0.0, segundos) / 3600 if precios_de(modelo) else None
    _guardar(uso, modelo, 0, 0, 0, valor, clave)


# ── Lo que se muestra ────────────────────────────────────────────────────────
def _inicio(periodo: str, hoy: date) -> Optional[date]:
    if periodo == "mes":
        return hoy.replace(day=1)
    if periodo == "30":
        return hoy - timedelta(days=29)
    return None


def _serie(filas: List[Dict[str, Any]], desde: Optional[date], hoy: date) -> Dict[str, Any]:
    """Costo y usos por día (con los días sin uso); por mes si el periodo pasa de dos meses."""
    if not filas:
        return {"paso": "dia", "puntos": []}
    primero = desde or min(f["dia"] for f in filas)
    paso = "mes" if (hoy - primero).days > 62 else "dia"
    clave = (lambda d: d.strftime("%Y-%m")) if paso == "mes" else (lambda d: d.isoformat())
    puntos: Dict[str, Dict[str, Any]] = {}
    dia = primero
    while dia <= max(hoy, primero):
        puntos.setdefault(clave(dia), {"fecha": clave(dia), "costo": 0.0, "usos": set()})
        dia += timedelta(days=1)
    for f in filas:
        punto = puntos.setdefault(clave(f["dia"]), {"fecha": clave(f["dia"]), "costo": 0.0, "usos": set()})
        punto["costo"] += f["costo"] or 0.0
        punto["usos"].add(f["uso"])
    return {"paso": paso, "puntos": [{**p, "costo": round(p["costo"], 6), "usos": len(p["usos"])}
                                     for _, p in sorted(puntos.items())]}


def resumen(periodo: str, clave: str, ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Totales, serie y detalle (un renglón por cada cosa que hizo el docente) del periodo, con la clave actual
    (o de todas si no hay clave)."""
    periodo = periodo if periodo in PERIODOS else "mes"
    hoy = (ahora or datetime.now()).date()
    fin = (clave or "")[-4:]
    desde = _inicio(periodo, hoy)
    momento = datetime.combine(desde, datetime.min.time()).timestamp() if desde else 0.0
    filas = database.leer_consumo(momento, fin or None)
    for f in filas:
        f["dia"] = datetime.fromtimestamp(f["momento"]).date()

    usos: Dict[str, Dict[str, Any]] = {}
    for f in filas:  # vienen de la más vieja a la más nueva
        u = usos.setdefault(f["uso"], {
            "momento": f["momento"], "accion": f["accion"], "evaluacion": f["evaluacion"], "entrada": 0, "salida": 0, "costo": 0.0, "sin_precio": False,
        })
        u["entrada"] += f["entrada"]
        u["salida"] += f["salida"]
        u["evaluacion"] = f["evaluacion"] or u["evaluacion"]
        if f["costo"] is None:
            u["sin_precio"] = True
        else:
            u["costo"] += f["costo"]

    lista = sorted(usos.values(), key=lambda u: u["momento"], reverse=True)
    total = {
        "usos": len(lista),
        "entrada": sum(u["entrada"] for u in lista),
        "salida": sum(u["salida"] for u in lista),
        "costo": round(sum(u["costo"] for u in lista), 6),
        "sin_precio": any(u["sin_precio"] for u in lista),
    }
    detalle = []
    for u in lista[:MAX_USOS_EN_PANTALLA]:
        momento_uso = u.pop("momento")
        detalle.append({**u, "costo": round(u["costo"], 6),
                        "fecha": datetime.fromtimestamp(momento_uso).isoformat(timespec="minutes")})
    return {
        "periodo": periodo,
        "clave_fin": fin or None,
        "otras_claves": bool(fin) and database.hay_consumo_de_otras_claves(fin),
        "hay_registro": database.hay_consumo(),   # de cualquier periodo o clave: para poder borrarlo
        "total": total,
        "serie": _serie(filas, desde, hoy),
        "usos": detalle,
        "usos_sin_mostrar": max(0, len(lista) - MAX_USOS_EN_PANTALLA),
    }


def borrar() -> None:
    database.borrar_consumo()
