"""Registro de vehículos asociados a unidades que participan en un ciclo."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


@dataclass(frozen=True)
class VehicleImportRow:
    line: int
    tower: str
    apartment: str
    plate: str
    vehicle_type: str
    brand: str
    model: str
    unit_id: int | None
    type_id: int | None
    issue: str = ""

    @property
    def valid(self) -> bool:
        return not self.issue


def list_vehicle_types(database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT id, codigo, nombre FROM tipos_vehiculos WHERE activo = 1 ORDER BY orden"
        ).fetchall()
    return [dict(row) for row in rows]


def list_eligible_units(cycle_id: int, database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT u.id, u.torre, u.apartamento FROM unidades_residenciales u "
            "JOIN participaciones_ciclo pc ON pc.unidad_id = u.id "
            "WHERE pc.ciclo_id = ? AND pc.participa = 1 AND u.estado = 'ACTIVA' "
            "ORDER BY u.torre, u.apartamento", (cycle_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def list_vehicles(
    cycle_id: int, search: str = "", database_path: str | Path | None = None
) -> list[dict]:
    query = (
        "SELECT v.id, v.unidad_id, v.tipo_vehiculo_id, v.placa, v.marca, v.modelo, "
        "v.caracteristicas, v.estado, "
        "u.torre, u.apartamento, tv.nombre AS tipo "
        "FROM vehiculos v JOIN unidades_residenciales u ON u.id = v.unidad_id "
        "JOIN tipos_vehiculos tv ON tv.id = v.tipo_vehiculo_id "
        "JOIN participaciones_ciclo pc ON pc.unidad_id = u.id "
        "WHERE pc.ciclo_id = ? AND pc.participa = 1"
    )
    parameters: list[object] = [cycle_id]
    if search.strip():
        token = f"%{search.strip()}%"
        query += " AND (v.placa LIKE ? OR u.torre LIKE ? OR u.apartamento LIKE ? OR tv.nombre LIKE ?)"
        parameters.extend((token, token, token, token))
    query += " ORDER BY u.torre, u.apartamento, v.placa"
    with open_database(database_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def save_vehicle(
    *, vehicle_id: int | None, cycle_id: int, unit_id: int, type_id: int,
    plate: str, brand: str = "", model: str = "", features: str = "",
    database_path: str | Path | None = None,
) -> int:
    plate = " ".join(plate.strip().split()).upper()
    if not plate:
        raise ValueError("Ingrese la placa o identificador del vehículo.")
    with open_database(database_path) as connection:
        _validate_eligible_unit(connection, cycle_id, unit_id)
        try:
            if vehicle_id is None:
                cursor = connection.execute(
                    "INSERT INTO vehiculos (unidad_id, tipo_vehiculo_id, placa, marca, modelo, caracteristicas) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (unit_id, type_id, plate, brand.strip(), model.strip(), features.strip()),
                )
                new_id = int(cursor.lastrowid)
                record_audit(
                    connection, action="CREAR_VEHICULO", entity="VEHICULO", entity_id=new_id,
                    cycle_id=cycle_id,
                    after={"unidad_id": unit_id, "tipo_vehiculo_id": type_id, "placa": plate,
                           "marca": brand.strip(), "modelo": model.strip()},
                )
                return new_id
            old = connection.execute(
                "SELECT unidad_id, tipo_vehiculo_id, placa, marca, modelo, estado "
                "FROM vehiculos WHERE id=?", (vehicle_id,)
            ).fetchone()
            cursor = connection.execute(
                "UPDATE vehiculos SET unidad_id=?, tipo_vehiculo_id=?, placa=?, marca=?, modelo=?, "
                "caracteristicas=?, actualizado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?",
                (unit_id, type_id, plate, brand.strip(), model.strip(), features.strip(), vehicle_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("El vehículo seleccionado ya no existe.")
            record_audit(
                connection, action="ACTUALIZAR_VEHICULO", entity="VEHICULO", entity_id=vehicle_id,
                cycle_id=cycle_id, before=dict(old) if old else None,
                after={"unidad_id": unit_id, "tipo_vehiculo_id": type_id, "placa": plate,
                       "marca": brand.strip(), "modelo": model.strip(), "estado": "ACTIVO"},
            )
            return vehicle_id
        except sqlite3.IntegrityError as exc:
            if "vehiculos.placa" in str(exc):
                raise ValueError(f"La placa {plate} ya está registrada.") from exc
            raise


def set_vehicle_state(
    vehicle_id: int, state: str, cycle_id: int, database_path: str | Path | None = None
) -> None:
    if state not in ("ACTIVO", "INACTIVO"):
        raise ValueError("Seleccione un estado válido.")
    with open_database(database_path) as connection:
        _ensure_cycle_open(connection, cycle_id)
        cursor = connection.execute(
            "UPDATE vehiculos SET estado = ?, actualizado_en = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = ? AND EXISTS (SELECT 1 FROM participaciones_ciclo pc "
            "WHERE pc.ciclo_id = ? AND pc.unidad_id = vehiculos.unidad_id AND pc.participa = 1)",
            (state, vehicle_id, cycle_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("El vehículo seleccionado ya no existe.")
        record_audit(
            connection, action="CAMBIAR_ESTADO_VEHICULO", entity="VEHICULO", entity_id=vehicle_id,
            cycle_id=cycle_id, after={"estado": state},
        )


def delete_vehicles(
    vehicle_ids: list[int], cycle_id: int, database_path: str | Path | None = None,
) -> tuple[int, list[tuple[int, str]]]:
    """Elimina en una transacción los vehículos del ciclo que no tienen historial."""
    deleted = 0
    blocked: list[tuple[int, str]] = []
    with open_database(database_path) as connection:
        _ensure_cycle_open(connection, cycle_id)
        for vehicle_id in dict.fromkeys(vehicle_ids):
            row = connection.execute(
                "SELECT v.unidad_id, v.tipo_vehiculo_id, v.placa, v.marca, v.modelo, v.estado, "
                "u.torre, u.apartamento FROM vehiculos v "
                "JOIN unidades_residenciales u ON u.id = v.unidad_id "
                "JOIN participaciones_ciclo pc ON pc.unidad_id = u.id "
                "WHERE v.id = ? AND pc.ciclo_id = ? AND pc.participa = 1",
                (vehicle_id, cycle_id),
            ).fetchone()
            if row is None:
                blocked.append((vehicle_id, "El vehículo ya no pertenece a este ciclo."))
                continue
            try:
                connection.execute("DELETE FROM vehiculos WHERE id = ?", (vehicle_id,))
            except sqlite3.IntegrityError as exc:
                if "FOREIGN KEY constraint failed" in str(exc):
                    blocked.append((
                        vehicle_id,
                        "No se puede eliminar este vehículo porque está ligado a un sorteo o asignación histórica. "
                        "Puede inactivarlo para conservar el historial.",
                    ))
                    continue
                raise
            record_audit(
                connection, action="ELIMINAR_VEHICULO", entity="VEHICULO", entity_id=vehicle_id,
                cycle_id=cycle_id, before=dict(row), detail="Vehículo eliminado del inventario.",
            )
            deleted += 1
    return deleted, blocked


def delete_vehicle(
    vehicle_id: int, cycle_id: int, database_path: str | Path | None = None
) -> None:
    """Elimina un vehículo y conserva la interfaz de borrado individual."""
    deleted, blocked = delete_vehicles([vehicle_id], cycle_id, database_path)
    if not deleted and blocked:
        raise ValueError(blocked[0][1])


def preview_vehicles_csv(
    csv_path: str | Path, cycle_id: int, database_path: str | Path | None = None
) -> list[VehicleImportRow]:
    try:
        with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            field_map = {str(field).strip().casefold(): field for field in reader.fieldnames or []}
            required = {"torre", "apartamento", "placa", "tipo_vehiculo", "marca", "modelo"}
            if not required.issubset(field_map):
                raise ValueError("El CSV debe incluir torre,apartamento,placa,tipo_vehiculo,marca,modelo.")
            with open_database(database_path) as connection:
                _ensure_cycle_open(connection, cycle_id)
                units = {
                    (row["torre"].casefold(), row["apartamento"].casefold()): row["id"]
                    for row in connection.execute(
                        "SELECT u.id, u.torre, u.apartamento FROM unidades_residenciales u "
                        "JOIN participaciones_ciclo pc ON pc.unidad_id=u.id "
                        "WHERE pc.ciclo_id=? AND pc.participa=1 AND u.estado='ACTIVA'", (cycle_id,)
                    )
                }
                types_by_name = {row["nombre"].casefold(): row["id"] for row in connection.execute(
                    "SELECT id, nombre FROM tipos_vehiculos WHERE activo=1"
                )}
                types_by_code = {row["codigo"].casefold(): row["id"] for row in connection.execute(
                    "SELECT id, codigo FROM tipos_vehiculos WHERE activo=1"
                )}
                existing_plates = {row[0].casefold() for row in connection.execute(
                    "SELECT placa FROM vehiculos WHERE placa IS NOT NULL"
                )}
            seen_plates: set[str] = set()
            results: list[VehicleImportRow] = []
            for line, record in enumerate(reader, start=2):
                tower = _clean(record.get(field_map["torre"]) or "")
                apartment = _clean(record.get(field_map["apartamento"]) or "")
                plate = _clean(record.get(field_map["placa"]) or "")
                vehicle_type = " ".join((record.get(field_map["tipo_vehiculo"]) or "").strip().split())
                brand = (record.get(field_map["marca"]) or "").strip()
                model = (record.get(field_map["modelo"]) or "").strip()
                issue = ""
                unit_id = units.get((tower.casefold(), apartment.casefold()))
                normalized_type = vehicle_type.casefold()
                type_id = types_by_name.get(normalized_type, types_by_code.get(normalized_type))
                if not tower or not apartment or not plate or not vehicle_type:
                    issue = "Torre, apartamento, placa y tipo de vehículo son obligatorios."
                elif unit_id is None:
                    issue = "La unidad no existe, no está activa o no participa en el ciclo."
                elif type_id is None:
                    issue = "El tipo de vehículo no corresponde al catálogo configurado."
                elif plate.casefold() in existing_plates:
                    issue = "La placa ya existe en la base de datos."
                elif plate.casefold() in seen_plates:
                    issue = "Placa duplicada dentro del archivo."
                else:
                    seen_plates.add(plate.casefold())
                results.append(VehicleImportRow(
                    line, tower, apartment, plate, vehicle_type, brand, model,
                    unit_id, type_id, issue,
                ))
            return results
    except UnicodeDecodeError as exc:
        raise ValueError("No se pudo leer el archivo. Guárdelo como CSV UTF-8.") from exc
    except OSError as exc:
        raise ValueError(f"No se pudo abrir el archivo CSV: {exc}") from exc


def import_valid_vehicles(
    cycle_id: int, rows: list[VehicleImportRow], database_path: str | Path | None = None
) -> int:
    valid = [row for row in rows if row.valid and row.unit_id is not None and row.type_id is not None]
    imported = 0
    with open_database(database_path) as connection:
        _ensure_cycle_open(connection, cycle_id)
        for row in valid:
            _validate_eligible_unit(connection, cycle_id, row.unit_id)
            try:
                cursor = connection.execute(
                    "INSERT INTO vehiculos (unidad_id, tipo_vehiculo_id, placa, marca, modelo) VALUES (?, ?, ?, ?, ?)",
                    (row.unit_id, row.type_id, row.plate, row.brand, row.model),
                )
                imported += cursor.rowcount
                record_audit(
                    connection, action="IMPORTAR_VEHICULO", entity="VEHICULO",
                    entity_id=cursor.lastrowid, cycle_id=cycle_id,
                    after={"unidad_id": row.unit_id, "tipo_vehiculo_id": row.type_id, "placa": row.plate},
                    detail="Vehículo importado desde CSV.",
                )
            except sqlite3.IntegrityError as exc:
                if "vehiculos.placa" in str(exc):
                    raise ValueError(f"La placa {row.plate} se duplicó después de la vista previa. No se importó el archivo.") from exc
                raise
    return imported


def _ensure_cycle_open(connection, cycle_id: int) -> None:
    row = connection.execute("SELECT estado FROM ciclos_sorteo WHERE id = ?", (cycle_id,)).fetchone()
    if row is None or row[0] != "ABIERTO":
        raise ValueError("Seleccione un ciclo abierto para administrar vehículos.")
    if connection.execute("SELECT 1 FROM sorteos WHERE ciclo_id=? LIMIT 1", (cycle_id,)).fetchone():
        raise ValueError("El sorteo de este ciclo ya fue iniciado; los datos están congelados.")


def _validate_eligible_unit(connection, cycle_id: int, unit_id: int) -> None:
    _ensure_cycle_open(connection, cycle_id)
    row = connection.execute(
        "SELECT u.estado, pc.participa FROM unidades_residenciales u "
        "LEFT JOIN participaciones_ciclo pc ON pc.unidad_id=u.id AND pc.ciclo_id=? WHERE u.id=?",
        (cycle_id, unit_id),
    ).fetchone()
    if row is None or row[0] != "ACTIVA" or row[1] != 1:
        raise ValueError("El vehículo solo se puede registrar para una unidad activa que participe en el ciclo.")


def _clean(value: str) -> str:
    return " ".join(value.strip().split()).upper()
