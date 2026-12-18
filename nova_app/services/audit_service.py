"""Consulta de solo lectura del registro local de auditoría."""

from __future__ import annotations

import json
from contextvars import ContextVar
from pathlib import Path
import sqlite3

from nova_app.database.connection import open_database

_current_actor: ContextVar[str] = ContextVar("nova_current_actor", default="Operador local")


def set_current_actor(name: str) -> None:
    _current_actor.set(name.strip() or "Operador local")


def record_audit(
    connection: sqlite3.Connection, *, action: str, entity: str,
    entity_id: str | int | None = None, cycle_id: int | None = None,
    actor: str | None = None, before: object | None = None,
    after: object | None = None, detail: str = "",
) -> None:
    connection.execute(
        "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, "
        "datos_anteriores, datos_nuevos, detalle) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (actor or _current_actor.get(), action, entity, str(entity_id) if entity_id is not None else None, cycle_id,
         json.dumps(before, ensure_ascii=False, sort_keys=True) if before is not None else None,
         json.dumps(after, ensure_ascii=False, sort_keys=True) if after is not None else None,
         detail),
    )


def list_audit(search: str = "", limit: int = 1000, database_path: str | Path | None = None) -> list[dict]:
    query = (
        "SELECT id, ocurrido_en, nombre_usuario, accion, entidad, entidad_id, ciclo_id, detalle "
        "FROM auditoria WHERE 1=1"
    )
    parameters: list[object] = []
    if search.strip():
        token = f"%{search.strip()}%"
        query += " AND (nombre_usuario LIKE ? OR accion LIKE ? OR entidad LIKE ? OR detalle LIKE ?)"
        parameters.extend((token, token, token, token))
    query += " ORDER BY id DESC LIMIT ?"
    parameters.append(max(1, min(limit, 10000)))
    with open_database(database_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]
