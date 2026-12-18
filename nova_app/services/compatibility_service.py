"""Matriz configurable de compatibilidad y validación preventiva."""

from __future__ import annotations

from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


def list_compatibility_matrix(database_path: str | Path | None = None) -> tuple[list[dict], list[dict]]:
    with open_database(database_path) as connection:
        vehicles = [dict(row) for row in connection.execute(
            "SELECT id, codigo, nombre, orden FROM tipos_vehiculos WHERE activo=1 ORDER BY orden"
        )]
        parking = [dict(row) for row in connection.execute(
            "SELECT id, codigo, nombre FROM tipos_parqueaderos WHERE activo=1 ORDER BY nombre"
        )]
        rules = {
            (row[0], row[1]): bool(row[2])
            for row in connection.execute(
                "SELECT tipo_vehiculo_id, tipo_parqueadero_id, compatible FROM compatibilidades"
            )
        }
    for vehicle in vehicles:
        vehicle["compatibilities"] = {
            item["id"]: rules.get((vehicle["id"], item["id"]), False) for item in parking
        }
    return vehicles, parking


def set_compatibility(
    vehicle_type_id: int, parking_type_id: int, compatible: bool,
    database_path: str | Path | None = None,
) -> None:
    with open_database(database_path) as connection:
        pending_cycle = connection.execute(
            "SELECT 1 FROM ciclos_sorteo c JOIN sorteos s ON s.ciclo_id=c.id "
            "WHERE c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1"
        ).fetchone()
        if pending_cycle:
            raise ValueError("El sorteo en curso tiene los datos congelados; cierre o invalide el sorteo antes de cambiar compatibilidades.")
        connection.execute(
            "INSERT INTO compatibilidades (tipo_vehiculo_id, tipo_parqueadero_id, compatible) "
            "VALUES (?, ?, ?) ON CONFLICT(tipo_vehiculo_id, tipo_parqueadero_id) DO UPDATE SET "
            "compatible=excluded.compatible, actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            (vehicle_type_id, parking_type_id, int(compatible)),
        )
        record_audit(
            connection, action="ACTUALIZAR_COMPATIBILIDAD", entity="COMPATIBILIDAD",
            entity_id=f"{vehicle_type_id}:{parking_type_id}",
            after={"tipo_vehiculo_id": vehicle_type_id, "tipo_parqueadero_id": parking_type_id,
                   "compatible": compatible},
        )


def validate_cycle_compatibility(
    cycle_id: int, database_path: str | Path | None = None
) -> dict:
    """Devuelve vehículos activos del ciclo sin espacios disponibles compatibles."""
    with open_database(database_path) as connection:
        cycle = connection.execute("SELECT estado FROM ciclos_sorteo WHERE id=?", (cycle_id,)).fetchone()
        if cycle is None:
            raise ValueError("Seleccione un ciclo existente.")
        vehicles = connection.execute(
            "SELECT v.id, v.placa, u.torre, u.apartamento, tv.nombre AS tipo, tv.id AS tipo_id "
            "FROM vehiculos v JOIN unidades_residenciales u ON u.id=v.unidad_id "
            "JOIN tipos_vehiculos tv ON tv.id=v.tipo_vehiculo_id "
            "JOIN participaciones_ciclo pc ON pc.unidad_id=u.id "
            "WHERE pc.ciclo_id=? AND pc.participa=1 AND u.estado='ACTIVA' AND v.estado='ACTIVO' "
            "ORDER BY u.torre, u.apartamento, v.placa", (cycle_id,)
        ).fetchall()
        available = {
            row[0] for row in connection.execute(
                "SELECT tipo_parqueadero_id FROM parqueaderos WHERE estado='DISPONIBLE'"
            )
        }
        compatible: dict[int, set[int]] = {}
        for row in connection.execute(
            "SELECT tipo_vehiculo_id, tipo_parqueadero_id FROM compatibilidades WHERE compatible=1"
        ):
            compatible.setdefault(row[0], set()).add(row[1])
    issues = []
    for vehicle in vehicles:
        possible = compatible.get(vehicle["tipo_id"], set()) & available
        if not possible:
            item = dict(vehicle)
            item["motivo"] = "No hay parqueadero disponible marcado como compatible."
            issues.append(item)
    return {
        "cycle_state": cycle[0],
        "participating_vehicles": len(vehicles),
        "vehicles_without_available_space": issues,
    }
