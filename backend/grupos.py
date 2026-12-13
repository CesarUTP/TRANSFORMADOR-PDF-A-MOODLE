"""
grupos.py — lo que se guarda de los grupos (3.20): la lista oficial y los correos de Moodle.

Las tablas se crean en database.py. De la lista y de la exportación solo se guarda cédula, nombre y correo.
"""

import sqlite3
from typing import Any, Dict, List, Optional

import database
from listas import clave_cedula, plano

MAX_GRUPOS = 40            # por materia


class LimiteDeGrupos(Exception):
    """Ya hay MAX_GRUPOS grupos en la materia."""


def _filas(conn: sqlite3.Connection, sql: str, datos=()) -> List[Dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    return [dict(f) for f in conn.execute(sql, datos).fetchall()]


_RESUMEN = """
    SELECT g.id, g.materia_id, g.nombre, g.horario, g.codigo_materia, g.periodo, g.actualizado,
           (SELECT count(*) FROM estudiantes e WHERE e.grupo_id = g.id AND e.retirado = 0) AS estudiantes,
           (SELECT count(*) FROM estudiantes e WHERE e.grupo_id = g.id AND e.retirado = 1) AS retirados,
           (SELECT count(*) FROM estudiantes e WHERE e.grupo_id = g.id AND e.retirado = 0 AND e.correo IS NOT NULL) AS con_correo
    FROM grupos g
"""


def todos() -> List[Dict[str, Any]]:
    """Todos los grupos, con el nombre de su materia (para elegir cuáles van al teléfono)."""
    def operacion():
        with database._connection() as conn:
            return _filas(conn, "SELECT r.*, m.nombre AS materia FROM (" + _RESUMEN + ") r JOIN materias m ON m.id = r.materia_id "
                                "ORDER BY m.nombre, r.nombre, r.horario, r.id")
    return database._con_reintento_tabla(operacion)


def de_materia(materia_id: int) -> List[Dict[str, Any]]:
    def operacion():
        with database._connection() as conn:
            return _filas(conn, _RESUMEN + " WHERE g.materia_id = ? ORDER BY g.nombre, g.horario, g.id", (materia_id,))
    return database._con_reintento_tabla(operacion)


def leer(grupo_id: int) -> Optional[Dict[str, Any]]:
    """El grupo con sus estudiantes (los retirados al final)."""
    def operacion():
        with database._connection() as conn:
            g = _filas(conn, _RESUMEN + " WHERE g.id = ?", (grupo_id,))
            if not g:
                return None
            lista = _filas(conn, "SELECT id, cedula, apellidos, nombres, correo, retirado FROM estudiantes "
                                 "WHERE grupo_id = ?", (grupo_id,))
            lista.sort(key=lambda e: (e["retirado"], plano(e["apellidos"]), plano(e["nombres"])))
            return {**g[0], "lista": [{**e, "retirado": bool(e["retirado"])} for e in lista]}
    return database._con_reintento_tabla(operacion)


def buscar(materia_id: int, nombre: str, horario: str) -> Optional[int]:
    """El grupo de la materia que ya se llama así (volver a subir la lista lo actualiza)."""
    for g in de_materia(materia_id):
        if plano(g["nombre"]) == plano(nombre) and plano(g["horario"] or "") == plano(horario):
            return g["id"]
    return None


def guardar_lista(materia_id: int, nombre: str, horario: str, periodo: str, estudiantes: List[Dict],
                  codigo_materia: str = "") -> Optional[int]:
    """Crea el grupo o actualiza el que ya existe, sin perder los correos. None si la
    materia no existe."""
    def operacion():
        with database._connection() as conn:
            if not conn.execute("SELECT 1 FROM materias WHERE id = ?", (materia_id,)).fetchone():
                return None
            existentes = _filas(conn, "SELECT id, nombre, horario FROM grupos WHERE materia_id = ?", (materia_id,))
            grupo_id = next((g["id"] for g in existentes if plano(g["nombre"]) == plano(nombre)
                             and plano(g["horario"] or "") == plano(horario)), None)
            if grupo_id is None:
                if len(existentes) >= MAX_GRUPOS:
                    raise LimiteDeGrupos()
                grupo_id = conn.execute("INSERT INTO grupos (materia_id, nombre, horario, periodo, codigo_materia) VALUES (?, ?, ?, ?, ?)",
                                        (materia_id, nombre, horario or None, periodo or None, codigo_materia or None)).lastrowid
            else:
                conn.execute("UPDATE grupos SET nombre = ?, horario = ?, periodo = ?, codigo_materia = ?, actualizado = CURRENT_TIMESTAMP "
                             "WHERE id = ?", (nombre, horario or None, periodo or None, codigo_materia or None, grupo_id))
            correos = {clave_cedula(f["cedula"]): f["correo"] for f in
                       _filas(conn, "SELECT cedula, correo FROM estudiantes WHERE grupo_id = ? AND correo IS NOT NULL", (grupo_id,))}
            conn.execute("DELETE FROM estudiantes WHERE grupo_id = ?", (grupo_id,))
            conn.executemany(
                "INSERT INTO estudiantes (grupo_id, cedula, apellidos, nombres, correo, retirado) VALUES (?, ?, ?, ?, ?, ?)",
                [(grupo_id, e["cedula"], e["apellidos"], e["nombres"], correos.get(clave_cedula(e["cedula"])),
                  1 if e["retirado"] else 0) for e in estudiantes])
            conn.commit()
            return grupo_id
    return database._con_reintento_tabla(operacion)


def guardar_correos(grupo_id: int, correos: Dict[int, str]) -> None:
    def operacion():
        with database._connection() as conn:
            conn.execute("UPDATE estudiantes SET correo = NULL WHERE grupo_id = ?", (grupo_id,))
            conn.executemany("UPDATE estudiantes SET correo = ? WHERE id = ? AND grupo_id = ?",
                             [(correo, i, grupo_id) for i, correo in correos.items()])
            conn.execute("UPDATE grupos SET actualizado = CURRENT_TIMESTAMP WHERE id = ?", (grupo_id,))
            conn.commit()
    database._con_reintento_tabla(operacion)


def _compactar(conn: sqlite3.Connection) -> None:
    """Devuelve el espacio de lo borrado (bases con auto_vacuum incremental): los datos no quedan sueltos."""
    if conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2:
        conn.execute("PRAGMA incremental_vacuum(200)").fetchall()


def borrar(materia_id: int, ids: List[int]) -> int:
    """Borra esos grupos de la materia con su lista y correos. La materia y sus evaluaciones quedan."""
    def operacion():
        with database._connection() as conn:
            conn.execute("PRAGMA secure_delete = ON")   # que no queden los datos en el archivo
            borrados = 0
            for grupo_id in ids:
                if not conn.execute("SELECT 1 FROM grupos WHERE id = ? AND materia_id = ?", (grupo_id, materia_id)).fetchone():
                    continue
                conn.execute("DELETE FROM estudiantes WHERE grupo_id = ?", (grupo_id,))
                conn.execute("DELETE FROM grupos WHERE id = ?", (grupo_id,))
                borrados += 1
            conn.commit()
            _compactar(conn)
            return borrados
    return database._con_reintento_tabla(operacion)


def quitar_correos(grupo_id: int) -> bool:
    """Borra lo que vino de la exportación de Moodle."""
    def operacion():
        with database._connection() as conn:
            if not conn.execute("SELECT 1 FROM grupos WHERE id = ?", (grupo_id,)).fetchone():
                return False
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("UPDATE estudiantes SET correo = NULL WHERE grupo_id = ?", (grupo_id,))
            conn.commit()
            return True
    return database._con_reintento_tabla(operacion)
