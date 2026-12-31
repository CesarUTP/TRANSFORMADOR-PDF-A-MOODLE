"""
en_paralelo.py — varias llamadas a la IA a la vez, dentro del mismo pedido (3.30).

Cada hilo lleva la Cancelacion del pedido (ia_cancelacion la guarda por hilo) y su contexto (consumo.py lo usa para saber
qué pidió el docente): cancelar corta todas y el gasto se anota completo.
"""

import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, List, Sequence

from ia_cancelacion import cancelacion_actual, usar_cancelacion

MAX_A_LA_VEZ = 4


def en_paralelo(funcion: Callable[[Any], Any], cosas: Sequence[Any], a_la_vez: int = MAX_A_LA_VEZ) -> List[Any]:
    """[funcion(x) for x in cosas], en el mismo orden. La primera excepción se lanza cuando todas terminaron."""
    if len(cosas) <= 1:
        return [funcion(x) for x in cosas]
    cancelacion = cancelacion_actual()

    def hacer(x: Any) -> Any:
        usar_cancelacion(cancelacion)
        try:
            return funcion(x)
        finally:
            usar_cancelacion(None)

    with ThreadPoolExecutor(max_workers=min(a_la_vez, len(cosas))) as grupo:
        futuros = [grupo.submit(contextvars.copy_context().run, hacer, x) for x in cosas]
    return [f.result() for f in futuros]
