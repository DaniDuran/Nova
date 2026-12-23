"""Preparación básica de ciclos periódicos de asignación."""

from __future__ import annotations

from datetime import date
from functools import wraps
from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit
from nova_app.services.logging_service import get_app_logger


_logger = get_app_logger("cycles")


def _log_cycle_process(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        reference = args[0] if args else kwargs.get("cycle_id")
        _logger.info("Inicio del proceso %s; referencia=%r", function.__name__, reference)
        try:
            result = function(*args, **kwargs)
        except Exception:
            _logger.exception("Falló el proceso %s; referencia=%r", function.__name__, reference)
            raise
        result_reference = result if function.__name__ == "create_cycle" else reference
        _logger.info("Finalizó el proceso %s; referencia=%r", function.__name__, result_reference)
        return result

    return wrapped


def list_cycles(database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT id, nombre, fecha_inicio, fecha_cierre_inscripcion, estado, creado_en "
            "FROM ciclos_sorteo ORDER BY creado_en DESC, id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


@_log_cycle_process
def create_cycle(
    name: str, start_date: str = "", registration_close: str = "",
    observations: str = "", database_path: str | Path | None = None,
) -> int:
    name = " ".join(name.strip().split())
    if not name:
        raise ValueError("Ingrese un nombre para el ciclo.")
    start = _parse_date(start_date, "la fecha de inicio")
    close = _parse_date(registration_close, "el cierre de inscripciones")
    if start and close and close < start:
        raise ValueError("El cierre de inscripciones no puede ser anterior al inicio del ciclo.")
    with open_database(database_path) as connection:
        active = connection.execute(
            "SELECT nombre FROM ciclos_sorteo WHERE estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1"
        ).fetchone()
        if active:
            raise ValueError(f"Cierre primero el ciclo activo «{active[0]}» antes de crear otro.")
        # El nuevo ciclo inicia una nueva convocatoria; las asignaciones del ciclo cerrado
        # se conservan en el historial y los espacios vuelven al inventario disponible.
        connection.execute("UPDATE parqueaderos SET estado='DISPONIBLE' WHERE estado='ASIGNADO'")
        cursor = connection.execute(
            "INSERT INTO ciclos_sorteo (nombre, fecha_inicio, fecha_cierre_inscripcion, "
            "estado, observaciones) VALUES (?, ?, ?, 'ABIERTO', ?)",
            (name, start, close, observations.strip()),
        )
        cycle_id = int(cursor.lastrowid)
        record_audit(
            connection, action="CREAR_CICLO", entity="CICLO", entity_id=cycle_id,
            after={"nombre": name, "fecha_inicio": start, "fecha_cierre_inscripcion": close, "estado": "ABIERTO"},
        )
        return cycle_id


@_log_cycle_process
def close_cycle_registrations(cycle_id: int, database_path: str | Path | None = None) -> None:
    with open_database(database_path) as connection:
        cursor = connection.execute(
            "UPDATE ciclos_sorteo SET estado='INSCRIPCIONES_CERRADAS' "
            "WHERE id=? AND estado='ABIERTO'", (cycle_id,)
        )
        if cursor.rowcount != 1:
            raise ValueError("Solo se pueden cerrar inscripciones de un ciclo abierto.")
        record_audit(
            connection, action="CERRAR_INSCRIPCIONES", entity="CICLO", entity_id=cycle_id,
            after={"estado": "INSCRIPCIONES_CERRADAS"}, detail="Cierre de inscripciones.",
        )


@_log_cycle_process
def reopen_cycle_registrations(cycle_id: int, database_path: str | Path | None = None) -> None:
    """Reabre las inscripciones si aún no se han generado resultados de sorteo."""
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        cycle = connection.execute(
            "SELECT id, nombre, estado FROM ciclos_sorteo WHERE id=?", (cycle_id,)
        ).fetchone()
        if cycle is None:
            raise ValueError("El ciclo seleccionado ya no existe.")
        if cycle["estado"] != "INSCRIPCIONES_CERRADAS":
            raise ValueError("Solo se pueden reabrir las inscripciones de un ciclo cerrado para sorteo.")
        draw = connection.execute(
            "SELECT 1 FROM sorteos WHERE ciclo_id=? LIMIT 1", (cycle_id,)
        ).fetchone()
        if draw:
            raise ValueError("El ciclo ya tiene un sorteo guardado y no se pueden modificar sus participantes.")
        connection.execute(
            "UPDATE ciclos_sorteo SET estado='ABIERTO' WHERE id=?", (cycle_id,)
        )
        record_audit(
            connection, action="REABRIR_INSCRIPCIONES", entity="CICLO", entity_id=cycle_id,
            before={"estado": cycle["estado"]}, after={"estado": "ABIERTO"},
            detail=f"Se reabrieron las inscripciones del ciclo {cycle['nombre']}.",
        )


@_log_cycle_process
def close_completed_cycle(cycle_id: int, database_path: str | Path | None = None) -> None:
    with open_database(database_path) as connection:
        cursor = connection.execute(
            "UPDATE ciclos_sorteo SET estado='CERRADO', cerrado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id=? AND estado='EJECUTADO'", (cycle_id,)
        )
        if cursor.rowcount != 1:
            raise ValueError("Solo se puede cerrar un ciclo con asignaciones ejecutadas.")
        record_audit(
            connection, action="CERRAR_CICLO", entity="CICLO", entity_id=cycle_id,
            after={"estado": "CERRADO"}, detail="Ciclo cerrado.",
        )


@_log_cycle_process
def delete_cycle(cycle_id: int, database_path: str | Path | None = None) -> dict:
    """Elimina un ciclo y sus resultados, revisiones y asignaciones asociadas."""
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        cycle = connection.execute(
            "SELECT id, nombre, estado FROM ciclos_sorteo WHERE id=?", (cycle_id,)
        ).fetchone()
        if cycle is None:
            raise ValueError("El ciclo seleccionado ya no existe.")

        draw_count = connection.execute(
            "SELECT COUNT(*) FROM sorteos WHERE ciclo_id=?", (cycle_id,)
        ).fetchone()[0]
        assignment_count = connection.execute(
            "SELECT COUNT(*) FROM asignaciones WHERE ciclo_id=?", (cycle_id,)
        ).fetchone()[0]
        approval_count = connection.execute(
            "SELECT COUNT(*) FROM aprobaciones a JOIN sorteos s ON s.id=a.sorteo_id "
            "WHERE s.ciclo_id=?", (cycle_id,)
        ).fetchone()[0]
        affected_parking = [row[0] for row in connection.execute(
            "SELECT DISTINCT parqueadero_id FROM asignaciones WHERE ciclo_id=?", (cycle_id,)
        ).fetchall()]

        # La eliminación explícita de un ciclo es la única operación que puede purgar
        # resultados inmutables; los disparadores se restauran dentro de la transacción.
        connection.execute("DROP TRIGGER IF EXISTS trg_asignaciones_no_delete")
        connection.execute("DROP TRIGGER IF EXISTS trg_resultados_finales_no_delete")
        connection.execute("DROP TRIGGER IF EXISTS trg_aprobaciones_no_delete")

        connection.execute("DELETE FROM asignaciones WHERE ciclo_id=?", (cycle_id,))
        connection.execute(
            "DELETE FROM aprobaciones WHERE sorteo_id IN "
            "(SELECT id FROM sorteos WHERE ciclo_id=?)", (cycle_id,)
        )
        connection.execute(
            "DELETE FROM resultados_simulacion WHERE sorteo_id IN "
            "(SELECT id FROM sorteos WHERE ciclo_id=?)", (cycle_id,)
        )
        connection.execute(
            "DELETE FROM participantes_sorteo WHERE fase_sorteo_id IN "
            "(SELECT f.id FROM fases_sorteo f JOIN sorteos s ON s.id=f.sorteo_id "
            "WHERE s.ciclo_id=?)", (cycle_id,)
        )
        connection.execute(
            "DELETE FROM fases_sorteo WHERE sorteo_id IN "
            "(SELECT id FROM sorteos WHERE ciclo_id=?)", (cycle_id,)
        )
        connection.execute("DELETE FROM sorteos WHERE ciclo_id=?", (cycle_id,))

        exception_count = connection.execute(
            "DELETE FROM excepciones_unidad WHERE ciclo_id=?", (cycle_id,)
        ).rowcount
        participation_count = connection.execute(
            "DELETE FROM participaciones_ciclo WHERE ciclo_id=?", (cycle_id,)
        ).rowcount
        audit_count = connection.execute(
            "UPDATE auditoria SET ciclo_id=NULL WHERE ciclo_id=?", (cycle_id,)
        ).rowcount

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

        for parking_id in affected_parking:
            remaining_execution = connection.execute(
                "SELECT 1 FROM asignaciones a JOIN ciclos_sorteo c ON c.id=a.ciclo_id "
                "WHERE a.parqueadero_id=? AND c.estado IN ('EJECUTADO','CERRADO') LIMIT 1",
                (parking_id,),
            ).fetchone()
            if remaining_execution is None:
                connection.execute(
                    "UPDATE parqueaderos SET estado='DISPONIBLE', "
                    "actualizado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                    "WHERE id=? AND estado='ASIGNADO'", (parking_id,)
                )

        record_audit(
            connection, action="ELIMINAR_CICLO", entity="CICLO", entity_id=cycle_id,
            after={
                "nombre": cycle["nombre"], "estado": cycle["estado"],
                "inscripciones_eliminadas": participation_count,
                "excepciones_eliminadas": exception_count,
                "sorteos_eliminados": draw_count,
                "asignaciones_eliminadas": assignment_count,
                "aprobaciones_eliminadas": approval_count,
                "auditorias_conservadas_sin_vinculo": audit_count,
            },
            detail=(
                f"Ciclo «{cycle['nombre']}» eliminado. Se purgaron sus sorteos, resultados, "
                "revisiones y asignaciones; los eventos previos de auditoría se conservaron "
                "sin vínculo al ciclo."
            ),
        )
        connection.execute("DELETE FROM ciclos_sorteo WHERE id=?", (cycle_id,))
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise ValueError("No se pudo eliminar el ciclo porque quedarían referencias inconsistentes.")
        return {
            "name": cycle["nombre"], "draws": int(draw_count),
            "assignments": int(assignment_count), "approvals": int(approval_count),
            "participations": int(participation_count), "exceptions": int(exception_count),
        }


def _parse_date(value: str, label: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"Ingrese {label} en formato AAAA-MM-DD.") from exc
