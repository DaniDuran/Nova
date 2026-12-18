"""Operaciones y validaciones para unidades residenciales."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


@dataclass(frozen=True)
class UnitImportRow:
    line: int
    tower: str
    apartment: str
    issue: str = ""

    @property
    def valid(self) -> bool:
        return not self.issue


def _clean(value: str) -> str:
    return " ".join(value.strip().split()).upper()


def list_units(search: str = "", state: str = "Todos", database_path: str | Path | None = None) -> list[dict]:
    query = "SELECT id, torre, apartamento, estado, observaciones FROM unidades_residenciales WHERE 1=1"
    parameters: list[str] = []
    if search.strip():
        token = f"%{search.strip()}%"
        query += " AND (torre LIKE ? OR apartamento LIKE ? OR torre || '-' || apartamento LIKE ?)"
        parameters.extend((token, token, token))
    if state != "Todos":
        query += " AND estado = ?"
        parameters.append("ACTIVA" if state == "Activa" else "INACTIVA")
    query += " ORDER BY torre, apartamento"
    with open_database(database_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def get_unit(unit_id: int, database_path: str | Path | None = None) -> dict:
    with open_database(database_path) as connection:
        row = connection.execute(
            "SELECT id, torre, apartamento, estado, observaciones "
            "FROM unidades_residenciales WHERE id = ?", (unit_id,)
        ).fetchone()
    if row is None:
        raise ValueError("La unidad seleccionada ya no existe.")
    return dict(row)


def create_unit(
    tower: str, apartment: str, observations: str = "", database_path: str | Path | None = None
) -> int:
    tower, apartment = _clean(tower), _clean(apartment)
    _validate_unit(tower, apartment)
    try:
        with open_database(database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO unidades_residenciales (torre, apartamento, observaciones) "
                "VALUES (?, ?, ?)", (tower, apartment, observations.strip())
            )
            unit_id = int(cursor.lastrowid)
            record_audit(
                connection, action="CREAR_UNIDAD", entity="UNIDAD", entity_id=unit_id,
                after={"torre": tower, "apartamento": apartment, "estado": "ACTIVA"},
            )
            return unit_id
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError(f"La unidad {tower} - {apartment} ya está registrada.") from exc
        raise


def delete_units(
    unit_ids: list[int], database_path: str | Path | None = None,
) -> tuple[int, list[tuple[int, str]]]:
    """Elimina en una transacción las unidades que no tengan dependencias protegidas."""
    deleted = 0
    blocked: list[tuple[int, str]] = []
    with open_database(database_path) as connection:
        for unit_id in dict.fromkeys(unit_ids):
            drawn = connection.execute(
                "SELECT 1 FROM participaciones_ciclo pc JOIN sorteos s ON s.ciclo_id = pc.ciclo_id "
                "JOIN ciclos_sorteo c ON c.id = pc.ciclo_id "
                "WHERE pc.unidad_id = ? AND c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1",
                (unit_id,),
            ).fetchone()
            if drawn:
                blocked.append((unit_id, "Esta unidad pertenece a un sorteo iniciado; sus datos están congelados."))
                continue
            row = connection.execute(
                "SELECT torre, apartamento, estado, observaciones FROM unidades_residenciales WHERE id = ?",
                (unit_id,),
            ).fetchone()
            if row is None:
                blocked.append((unit_id, "La unidad seleccionada ya no existe."))
                continue
            try:
                connection.execute("DELETE FROM unidades_residenciales WHERE id = ?", (unit_id,))
            except sqlite3.IntegrityError as exc:
                if "FOREIGN KEY constraint failed" in str(exc):
                    blocked.append((
                        unit_id,
                        "No se puede eliminar la unidad porque tiene vehículos, inscripciones o historial asociado. "
                        "Puede marcarla como inactiva para conservar sus datos.",
                    ))
                    continue
                raise
            record_audit(
                connection, action="ELIMINAR_UNIDAD", entity="UNIDAD", entity_id=unit_id,
                before=dict(row), detail="Unidad eliminada del inventario.",
            )
            deleted += 1
    return deleted, blocked


def delete_unit(unit_id: int, database_path: str | Path | None = None) -> None:
    """Elimina una unidad y conserva la interfaz de borrado individual."""
    deleted, blocked = delete_units([unit_id], database_path)
    if not deleted and blocked:
        raise ValueError(blocked[0][1])


def update_unit(
    unit_id: int, tower: str, apartment: str, state: str, observations: str = "",
    database_path: str | Path | None = None,
) -> None:
    tower, apartment = _clean(tower), _clean(apartment)
    _validate_unit(tower, apartment)
    normalized_state = "ACTIVA" if state == "ACTIVA" else "INACTIVA"
    try:
        with open_database(database_path) as connection:
            drawn = connection.execute(
                "SELECT 1 FROM participaciones_ciclo pc JOIN sorteos s ON s.ciclo_id = pc.ciclo_id "
                "JOIN ciclos_sorteo c ON c.id=pc.ciclo_id "
                "WHERE pc.unidad_id = ? AND c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1", (unit_id,)
            ).fetchone()
            if drawn:
                raise ValueError("Esta unidad ya está asociada a un sorteo iniciado y sus datos están congelados.")
            old = connection.execute(
                "SELECT torre, apartamento, estado, observaciones FROM unidades_residenciales WHERE id=?", (unit_id,)
            ).fetchone()
            cursor = connection.execute(
                "UPDATE unidades_residenciales SET torre = ?, apartamento = ?, estado = ?, "
                "observaciones = ?, actualizada_en = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE id = ?",
                (tower, apartment, normalized_state, observations.strip(), unit_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("La unidad seleccionada ya no existe.")
            if normalized_state == "INACTIVA":
                connection.execute(
                    "UPDATE participaciones_ciclo SET participa = 0, prioridad_discapacidad = 0, "
                    "actualizada_en = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE unidad_id = ? AND ciclo_id IN "
                    "(SELECT id FROM ciclos_sorteo WHERE estado = 'ABIERTO')", (unit_id,)
                )
            record_audit(
                connection, action="ACTUALIZAR_UNIDAD", entity="UNIDAD", entity_id=unit_id,
                before=dict(old) if old else None,
                after={"torre": tower, "apartamento": apartment, "estado": normalized_state, "observaciones": observations.strip()},
            )
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError(f"La unidad {tower} - {apartment} ya está registrada.") from exc
        raise


def preview_units_csv(
    csv_path: str | Path, database_path: str | Path | None = None
) -> list[UnitImportRow]:
    source = Path(csv_path)
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = {str(name).strip().casefold() for name in (reader.fieldnames or [])}
            if not {"torre", "apartamento"}.issubset(headers):
                raise ValueError("El CSV debe incluir las columnas torre,apartamento.")
            # Permite encabezados con espacios o variaciones de mayúsculas.
            source_headers = {str(name).strip().casefold(): name for name in reader.fieldnames or []}
            with open_database(database_path) as connection:
                existing = {
                    (row[0].casefold(), row[1].casefold())
                    for row in connection.execute(
                        "SELECT torre, apartamento FROM unidades_residenciales"
                    )
                }
            seen: set[tuple[str, str]] = set()
            preview: list[UnitImportRow] = []
            for line, record in enumerate(reader, start=2):
                tower = _clean(str(record.get(source_headers["torre"]) or ""))
                apartment = _clean(str(record.get(source_headers["apartamento"]) or ""))
                issue = ""
                if not tower or not apartment:
                    issue = "Torre y apartamento son obligatorios."
                else:
                    key = (tower.casefold(), apartment.casefold())
                    if key in existing:
                        issue = "La unidad ya existe en la base de datos."
                    elif key in seen:
                        issue = "Unidad duplicada dentro del archivo."
                    else:
                        seen.add(key)
                preview.append(UnitImportRow(line, tower, apartment, issue))
            return preview
    except UnicodeDecodeError as exc:
        raise ValueError("No se pudo leer el archivo. Guárdelo como CSV UTF-8.") from exc
    except OSError as exc:
        raise ValueError(f"No se pudo abrir el archivo CSV: {exc}") from exc


def import_valid_units(
    rows: list[UnitImportRow], database_path: str | Path | None = None
) -> int:
    valid_rows = [row for row in rows if row.valid]
    if not valid_rows:
        return 0
    imported = 0
    with open_database(database_path) as connection:
        for row in valid_rows:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO unidades_residenciales (torre, apartamento) VALUES (?, ?)",
                (row.tower, row.apartment),
            )
            imported += cursor.rowcount
        record_audit(
            connection, action="IMPORTAR_UNIDADES", entity="UNIDAD", after={"cantidad": imported},
            detail="Importación CSV de unidades residenciales.",
        )
    return imported


def write_import_error_report(csv_path: str | Path, rows: list[UnitImportRow]) -> Path:
    destination = Path(csv_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("fila", "torre", "apartamento", "error"))
        for row in rows:
            if row.issue:
                writer.writerow((row.line, row.tower, row.apartment, row.issue))
    return destination


def _validate_unit(tower: str, apartment: str) -> None:
    if not tower:
        raise ValueError("Ingrese la torre o bloque de la unidad.")
    if not apartment:
        raise ValueError("Ingrese el número de apartamento.")
