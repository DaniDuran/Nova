"""Consultas de solo lectura para los indicadores del panel principal."""

from __future__ import annotations

from pathlib import Path

from nova_app.database.connection import open_database


def get_dashboard_stats(database_path: str | Path | None = None) -> dict[str, int | str]:
    with open_database(database_path) as connection:
        units = connection.execute("SELECT COUNT(*) FROM unidades_residenciales").fetchone()[0]
        vehicles = connection.execute(
            "SELECT COUNT(*) FROM vehiculos WHERE estado = 'ACTIVO'"
        ).fetchone()[0]
        available = connection.execute(
            "SELECT COUNT(*) FROM parqueaderos WHERE estado = 'DISPONIBLE'"
        ).fetchone()[0]
        cycles = connection.execute(
            "SELECT COUNT(*) FROM ciclos_sorteo WHERE estado NOT IN ('CERRADO', 'CANCELADO')"
        ).fetchone()[0]
        current_cycle = connection.execute(
            "SELECT nombre, estado FROM ciclos_sorteo "
            "WHERE estado NOT IN ('CERRADO', 'CANCELADO') "
            "ORDER BY creado_en DESC LIMIT 1"
        ).fetchone()
    return {
        "units": int(units),
        "vehicles": int(vehicles),
        "available_parking": int(available),
        "open_cycles": int(cycles),
        "cycle_name": current_cycle["nombre"] if current_cycle else "Sin ciclo abierto",
        "cycle_state": current_cycle["estado"] if current_cycle else "Preparación pendiente",
    }
