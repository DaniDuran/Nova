"""Operaciones administrativas de reinicio de datos."""

from __future__ import annotations

from pathlib import Path

from nova_app.database.connection import get_database_path, open_database, seed_default_catalogs


def clear_system_data(database_path: str | Path | None = None) -> dict:
    """Elimina los datos operativos y conserva unidades y parqueaderos."""
    source_path = Path(database_path) if database_path else get_database_path()
    local_backup_directory = (source_path.parent / "backups").resolve()
    local_backup_paths: list[Path] = []

    with open_database(source_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        preserved_units = connection.execute(
            "SELECT COUNT(*) FROM unidades_residenciales"
        ).fetchone()[0]
        preserved_parking = connection.execute(
            "SELECT COUNT(*) FROM parqueaderos"
        ).fetchone()[0]
        assigned_parking = connection.execute(
            "SELECT COUNT(*) FROM parqueaderos WHERE estado='ASIGNADO'"
        ).fetchone()[0]
        counts = {
            "vehicles": connection.execute("SELECT COUNT(*) FROM vehiculos").fetchone()[0],
            "cycles": connection.execute("SELECT COUNT(*) FROM ciclos_sorteo").fetchone()[0],
            "draws": connection.execute("SELECT COUNT(*) FROM sorteos").fetchone()[0],
            "users": connection.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0],
            "audit_events": connection.execute("SELECT COUNT(*) FROM auditoria").fetchone()[0],
        }
        backup_rows = connection.execute("SELECT ruta FROM respaldos").fetchall()
        for row in backup_rows:
            backup_path = Path(row["ruta"]).resolve()
            if backup_path.parent == local_backup_directory:
                local_backup_paths.append(backup_path)

        connection.execute("DROP TRIGGER IF EXISTS trg_asignaciones_no_delete")
        connection.execute("DROP TRIGGER IF EXISTS trg_resultados_finales_no_delete")
        connection.execute("DROP TRIGGER IF EXISTS trg_aprobaciones_no_delete")

        for table in (
            "asignaciones",
            "aprobaciones",
            "resultados_simulacion",
            "participantes_sorteo",
            "fases_sorteo",
            "sorteos",
            "excepciones_unidad",
            "participaciones_ciclo",
            "auditoria",
            "historial_estados",
            "respaldos",
            "vehiculos",
            "compatibilidades",
            "ciclos_sorteo",
            "reglas_excepcion",
            "configuracion_periodos",
            "reglas_asignacion",
            "configuracion_sorteo",
            "usuarios",
        ):
            connection.execute(f"DELETE FROM {table}")

        connection.execute("DELETE FROM tipos_vehiculos")
        connection.execute(
            "DELETE FROM tipos_parqueaderos WHERE id NOT IN "
            "(SELECT tipo_parqueadero_id FROM parqueaderos)"
        )
        seed_default_catalogs(connection)

        connection.execute(
            "UPDATE parqueaderos SET estado='DISPONIBLE', "
            "actualizado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE estado='ASIGNADO'"
        )

        connection.execute(
            "CREATE TRIGGER trg_asignaciones_no_delete BEFORE DELETE ON asignaciones "
            "BEGIN SELECT RAISE(ABORT, 'Las asignaciones históricas no se eliminan.'); END"
        )
        connection.execute(
            "CREATE TRIGGER trg_resultados_finales_no_delete BEFORE DELETE ON resultados_simulacion "
            "WHEN EXISTS (SELECT 1 FROM sorteos WHERE id=OLD.sorteo_id AND estado IN ('APROBADO', 'EJECUTADO')) "
            "BEGIN SELECT RAISE(ABORT, 'Los resultados aprobados no se eliminan.'); END"
        )
        connection.execute(
            "CREATE TRIGGER trg_aprobaciones_no_delete BEFORE DELETE ON aprobaciones "
            "BEGIN SELECT RAISE(ABORT, 'Las aprobaciones históricas no se eliminan.'); END"
        )

        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise ValueError("La limpieza se canceló porque la base contiene referencias inconsistentes.")

    deleted_local_backups = 0
    backup_cleanup_failures: list[str] = []
    for backup_path in set(local_backup_paths):
        try:
            backup_path.unlink(missing_ok=True)
            deleted_local_backups += 1
        except OSError:
            backup_cleanup_failures.append(str(backup_path))

    return {
        "preserved_units": int(preserved_units),
        "preserved_parking": int(preserved_parking),
        "released_parking": int(assigned_parking),
        "deleted_vehicles": int(counts["vehicles"]),
        "deleted_cycles": int(counts["cycles"]),
        "deleted_draws": int(counts["draws"]),
        "deleted_users": int(counts["users"]),
        "deleted_audit_events": int(counts["audit_events"]),
        "deleted_local_backups": deleted_local_backups,
        "backup_cleanup_failures": backup_cleanup_failures,
    }
