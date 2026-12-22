"""Simulación determinista, aprobación y ejecución transaccional de sorteos."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from pathlib import Path

from nova_app.database.connection import create_backup, get_database_path, open_database
from nova_app.services.logging_service import get_app_logger


ALGORITHM_VERSION = "nova-hmac-sha256-fisher-yates-3"
PHASES = (
    (1, "DISCAPACIDAD", "Residentes con discapacidad", None),
    (2, "MOTO_GRANDE", "Motos grandes", "MOTO_GRANDE"),
    (3, "MOTO_PROMEDIO", "Motos promedio", "MOTO_PROMEDIO"),
    (4, "MOTO_ELECTRICA", "Motos eléctricas", "MOTO_ELECTRICA"),
    (5, "VEHICULO_GRANDE", "Camionetas y automóviles grandes", "VEHICULO_GRANDE"),
    (6, "AUTO_PROMEDIO", "Automóviles promedio", "AUTO_PROMEDIO"),
)
RESIDENT_GROUPS = (
    ("PROPIETARIO", "Propietarios"),
    ("ARRENDATARIO", "Arrendatarios"),
)
_logger = get_app_logger("draw")


def simulate_cycle(
    cycle_id: int, seed: int | str | None = None, database_path: str | Path | None = None
) -> int:
    """Calcula y guarda una simulación provisional y reproducible."""
    _logger.info(
        "Inicio de simulación; ciclo_id=%s, semilla_explicita=%s.",
        cycle_id, seed is not None,
    )
    seed_value = secrets.token_hex(32) if seed is None else str(seed)
    rng = DeterministicRandom(seed_value)
    source_path = Path(database_path) if database_path else get_database_path()
    run_uuid = str(uuid.uuid4())
    with open_database(source_path) as connection:
        cycle = connection.execute(
            "SELECT id, estado FROM ciclos_sorteo WHERE id = ?", (cycle_id,)
        ).fetchone()
        if cycle is None:
            raise ValueError("Seleccione un ciclo existente.")
        if connection.execute(
            "SELECT 1 FROM sorteos WHERE ciclo_id = ? AND estado <> 'INVALIDADO' LIMIT 1", (cycle_id,)
        ).fetchone():
            raise ValueError("Este ciclo ya tiene una simulación. No se puede volver a sortear desde esta pantalla.")
        if cycle["estado"] != "INSCRIPCIONES_CERRADAS":
            raise ValueError("Cierre las inscripciones antes de simular el sorteo.")

    backup_path = source_path.parent / "backups" / f"previo_inicio_sorteo_{run_uuid}.sqlite3"
    create_backup(backup_path, source_path)
    backup_hash = _file_sha256(backup_path)
    backup_size = backup_path.stat().st_size
    with open_database(source_path) as connection:
        connection.execute(
            "INSERT INTO respaldos (ruta, tipo, estado, tamano_bytes, hash_sha256, detalle) "
            "VALUES (?, 'AUTOMATICO', 'COMPLETADO', ?, ?, ?)",
            (str(backup_path), backup_size, backup_hash,
             f"Copia automática previa al inicio del ciclo {cycle_id}."),
        )
        connection.execute(
            "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, datos_nuevos, detalle) "
            "VALUES ('Sistema local', 'RESPALDAR_ANTES_DE_SORTEO', 'RESPALDO', ?, ?, ?, "
            "'Copia automática previa a la simulación')",
            (backup_path.name, cycle_id, _canonical({"ruta": str(backup_path), "sha256": backup_hash})),
        )

    with open_database(source_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        cycle = connection.execute(
            "SELECT id, estado FROM ciclos_sorteo WHERE id = ?", (cycle_id,)
        ).fetchone()
        if cycle is None:
            raise ValueError("Seleccione un ciclo existente.")
        prior = connection.execute(
            "SELECT estado FROM sorteos WHERE ciclo_id = ? AND estado <> 'INVALIDADO'", (cycle_id,)
        ).fetchall()
        if prior:
            raise ValueError("Este ciclo ya tiene una simulación. No se puede volver a sortear desde esta pantalla.")
        if cycle["estado"] != "INSCRIPCIONES_CERRADAS":
            raise ValueError("Cierre las inscripciones antes de simular el sorteo.")

        snapshot = _load_input_snapshot(connection, cycle_id)
        _logger.info(
            "Entradas cargadas; ciclo_id=%s, unidades=%s, unidades_prioritarias=%s, "
            "vehiculos=%s, parqueaderos=%s, compatibilidades=%s, porcentaje_propietarios=%s, "
            "porcentaje_arrendatarios=%s.",
            cycle_id,
            len(snapshot["units"]),
            sum(bool(unit["priority"]) for unit in snapshot["units"]),
            len(snapshot["vehicles"]),
            len(snapshot["parking"]),
            len(snapshot["compatibilities"]),
            snapshot["configuration"]["owner_percentage"],
            snapshot["configuration"]["renter_percentage"],
        )
        if not snapshot["vehicles"]:
            raise ValueError("El ciclo no tiene vehículos activos de unidades inscritas.")
        snapshot_text = _canonical(snapshot)
        input_hash = _sha256(snapshot_text)
        rules_version = f"rules-{_sha256(_canonical({'configuration': snapshot['configuration'], 'compatibilities': snapshot['compatibilities']}))[:12]}"
        simulation_number = int(connection.execute(
            "SELECT COALESCE(MAX(numero_simulacion), 0) + 1 FROM sorteos WHERE ciclo_id=?", (cycle_id,)
        ).fetchone()[0])
        cursor = connection.execute(
            "INSERT INTO sorteos (uuid, ciclo_id, regla_asignacion_id, numero_simulacion, estado, semilla_aleatoria, "
            "version_algoritmo, version_reglas, hash_entradas, instantanea_entradas) "
            "VALUES (?, ?, ?, ?, 'PENDIENTE_REVISION', ?, ?, ?, ?, ?)",
            (run_uuid, cycle_id, snapshot["configuration"]["rule_id"], simulation_number, str(seed_value), ALGORITHM_VERSION,
             rules_version, input_hash, snapshot_text),
        )
        draw_id = int(cursor.lastrowid)
        try:
            result = _run_phases(connection, draw_id, snapshot, rng)
        except Exception:
            _logger.exception(
                "Error al calcular fases; ciclo_id=%s, sorteo_id=%s, unidades=%s, "
                "vehiculos=%s, parqueaderos=%s, unidades_prioritarias=%s.",
                cycle_id,
                draw_id,
                len(snapshot["units"]),
                len(snapshot["vehicles"]),
                len(snapshot["parking"]),
                sum(bool(unit["priority"]) for unit in snapshot["units"]),
            )
            raise
        for row in result:
            connection.execute(
                "INSERT INTO resultados_simulacion "
                "(sorteo_id, fase_sorteo_id, vehiculo_id, unidad_id, parqueadero_id, estado, es_prioritario, motivo) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (draw_id, row["phase_id"], row["vehicle_id"], row["unit_id"], row["parking_id"],
                 row["status"], int(row["priority"]), row["reason"]),
            )
        connection.execute(
            "UPDATE ciclos_sorteo SET estado='PENDIENTE_APROBACION' WHERE id=?", (cycle_id,)
        )
        connection.execute(
            "UPDATE sorteos SET finalizado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?", (draw_id,)
        )
        connection.execute(
            "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, datos_nuevos, detalle) "
            "VALUES ('Sistema local', 'SIMULAR_SORTEO', 'SORTEO', ?, ?, ?, 'Simulación reproducible creada; pendiente de revisión')",
            (str(draw_id), cycle_id, _canonical({"seed": str(seed_value), "input_hash": input_hash})),
        )
        _logger.info(
            "Simulación completada; ciclo_id=%s, sorteo_id=%s, resultados=%s, asignados=%s, "
            "sin_cupo=%s, hash_entradas=%s.",
            cycle_id,
            draw_id,
            len(result),
            sum(row["status"] == "ASIGNADO" for row in result),
            sum(row["status"] != "ASIGNADO" for row in result),
            input_hash,
        )
    return draw_id


def approve_draw(
    draw_id: int, reviewer_name: str, database_path: str | Path | None = None
) -> None:
    reviewer_name = " ".join(reviewer_name.strip().split())
    if len(reviewer_name) < 3:
        raise ValueError("Ingrese el nombre del responsable que revisó los resultados.")
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        draw = connection.execute(
            "SELECT id, ciclo_id, estado, hash_entradas, version_algoritmo "
            "FROM sorteos WHERE id=?", (draw_id,)
        ).fetchone()
        if draw is None or draw["estado"] != "PENDIENTE_REVISION":
            raise ValueError("La simulación no está pendiente de revisión.")
        current_hash = _sha256(_canonical(_load_input_snapshot(connection, draw["ciclo_id"])))
        if current_hash != draw["hash_entradas"]:
            raise ValueError("Los datos cambiaron después de la simulación. No se puede aprobar este resultado.")
        result_hash = _result_hash(connection, draw_id)
        connection.execute(
            "INSERT INTO aprobaciones (sorteo_id, nombre_revisor, resultado_revision, "
            "observaciones, version_resultado, hash_resultado) VALUES (?, ?, 'APROBADO', ?, ?, ?)",
            (draw_id, reviewer_name, "Revisión y aprobación explícita de resultados provisionales.",
             draw["version_algoritmo"], result_hash),
        )
        connection.execute("UPDATE sorteos SET estado='APROBADO' WHERE id=?", (draw_id,))
        connection.execute("UPDATE ciclos_sorteo SET estado='APROBADO' WHERE id=?", (draw["ciclo_id"],))
        connection.execute(
            "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, datos_nuevos, detalle) "
            "VALUES (?, 'APROBAR_SORTEO', 'SORTEO', ?, ?, ?, 'Aprobación humana registrada')",
            (reviewer_name, str(draw_id), draw["ciclo_id"], _canonical({"result_hash": result_hash})),
        )


def invalidate_draw(
    draw_id: int, actor: str, reason: str, database_path: str | Path | None = None
) -> None:
    """Invalida una propuesta sin borrar resultados para permitir una repetición administrativa."""
    actor = " ".join(actor.strip().split())
    reason = " ".join(reason.strip().split())
    if len(actor) < 3:
        raise ValueError("No se identificó al administrador responsable.")
    if len(reason) < 10:
        raise ValueError("Explique el motivo administrativo con al menos 10 caracteres.")
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        admin = connection.execute(
            "SELECT id FROM usuarios WHERE nombre_usuario=? COLLATE NOCASE "
            "AND rol='ADMINISTRADOR' AND activo=1", (actor,)
        ).fetchone()
        if admin is None:
            raise ValueError("Se requiere una cuenta de administrador activa para autorizar la repetición.")
        draw = connection.execute(
            "SELECT ciclo_id, estado FROM sorteos WHERE id=?", (draw_id,)
        ).fetchone()
        if draw is None or draw["estado"] not in ("PENDIENTE_REVISION", "APROBADO"):
            raise ValueError("Solo se puede repetir una simulación pendiente o aprobada que no se haya ejecutado.")
        if connection.execute(
            "SELECT 1 FROM asignaciones WHERE sorteo_id=? LIMIT 1", (draw_id,)
        ).fetchone():
            raise ValueError("Este sorteo ya tiene asignaciones definitivas. Cree un ciclo nuevo para otra convocatoria.")
        cycle = connection.execute(
            "SELECT estado FROM ciclos_sorteo WHERE id=?", (draw["ciclo_id"],)
        ).fetchone()
        if cycle is None or cycle["estado"] not in ("PENDIENTE_APROBACION", "APROBADO"):
            raise ValueError("El ciclo no está en un estado que permita repetir la simulación.")
        connection.execute("UPDATE sorteos SET estado='INVALIDADO' WHERE id=?", (draw_id,))
        connection.execute(
            "UPDATE ciclos_sorteo SET estado='INSCRIPCIONES_CERRADAS' WHERE id=?", (draw["ciclo_id"],)
        )
        connection.execute(
            "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, datos_anteriores, datos_nuevos, detalle) "
            "VALUES (?, 'INVALIDAR_SORTEO', 'SORTEO', ?, ?, ?, ?, ?)",
            (actor, str(draw_id), draw["ciclo_id"], _canonical({"estado": draw["estado"]}),
             _canonical({"estado": "INVALIDADO", "repeticion_autorizada": True}), reason),
        )


def execute_approved_draw(
    draw_id: int, confirmation: str, executor_name: str,
    database_path: str | Path | None = None,
) -> Path:
    """Respalda y materializa una simulación aprobada dentro de una transacción."""
    if confirmation.strip().upper() != "EJECUTAR":
        raise ValueError("Escriba EJECUTAR para confirmar la asignación definitiva.")
    executor_name = " ".join(executor_name.strip().split())
    if len(executor_name) < 3:
        raise ValueError("Ingrese el nombre del responsable que ejecuta las asignaciones.")
    source_path = Path(database_path) if database_path else get_database_path()
    with open_database(source_path) as connection:
        draw = connection.execute(
            "SELECT id, ciclo_id, estado, uuid, hash_entradas FROM sorteos WHERE id=?", (draw_id,)
        ).fetchone()
        if draw is None or draw["estado"] != "APROBADO":
            raise ValueError("Solo se pueden ejecutar simulaciones aprobadas.")
        current_hash = _sha256(_canonical(_load_input_snapshot(connection, draw["ciclo_id"])))
        if current_hash != draw["hash_entradas"]:
            raise ValueError("Los datos del ciclo ya no coinciden con la fotografía aprobada.")
        current_result_hash = _result_hash(connection, draw_id)
        approval = connection.execute(
            "SELECT hash_resultado FROM aprobaciones WHERE sorteo_id=? AND resultado_revision='APROBADO' "
            "ORDER BY id DESC LIMIT 1", (draw_id,)
        ).fetchone()
        if approval is None or approval["hash_resultado"] != current_result_hash:
            raise ValueError("La aprobación no corresponde a los resultados actuales.")

    backup_dir = source_path.parent / "backups"
    backup_path = backup_dir / f"previo_sorteo_{draw['uuid']}.sqlite3"
    create_backup(backup_path, source_path)
    backup_hash = _file_sha256(backup_path)
    backup_size = backup_path.stat().st_size

    with open_database(source_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        draw = connection.execute(
            "SELECT id, ciclo_id, estado, hash_entradas FROM sorteos WHERE id=?", (draw_id,)
        ).fetchone()
        if draw is None or draw["estado"] != "APROBADO":
            raise ValueError("La simulación dejó de estar aprobada antes de ejecutarse.")
        if _sha256(_canonical(_load_input_snapshot(connection, draw["ciclo_id"]))) != draw["hash_entradas"]:
            raise ValueError("Los datos cambiaron antes de la ejecución. No se aplicaron asignaciones.")
        current_result_hash = _result_hash(connection, draw_id)
        approval = connection.execute(
            "SELECT hash_resultado FROM aprobaciones WHERE sorteo_id=? AND resultado_revision='APROBADO' "
            "ORDER BY id DESC LIMIT 1", (draw_id,)
        ).fetchone()
        if approval is None or approval["hash_resultado"] != current_result_hash:
            raise ValueError("Los resultados ya no coinciden con la aprobación. No se aplicaron asignaciones.")

        snapshot = json.loads(connection.execute(
            "SELECT instantanea_entradas FROM sorteos WHERE id=?", (draw_id,)
        ).fetchone()[0])
        max_per_unit = snapshot["configuration"]["max_assignments_per_unit"]
        results = connection.execute(
            "SELECT r.*, f.orden AS phase_order FROM resultados_simulacion r "
            "JOIN fases_sorteo f ON f.id=r.fase_sorteo_id "
            "WHERE r.sorteo_id=? AND r.estado='ASIGNADO' ORDER BY f.orden, r.vehiculo_id", (draw_id,)
        ).fetchall()
        per_unit: dict[int, int] = {}
        for result in results:
            if max_per_unit is not None and per_unit.get(result["unidad_id"], 0) >= max_per_unit:
                raise ValueError("El resultado excede el máximo de asignaciones por unidad.")
            checks = connection.execute(
                "SELECT p.estado, v.estado, u.estado, pc.participa, c.compatible "
                "FROM parqueaderos p JOIN resultados_simulacion r ON r.parqueadero_id=p.id "
                "JOIN vehiculos v ON v.id=r.vehiculo_id JOIN unidades_residenciales u ON u.id=r.unidad_id "
                "JOIN participaciones_ciclo pc ON pc.unidad_id=u.id AND pc.ciclo_id=? "
                "LEFT JOIN compatibilidades c ON c.tipo_vehiculo_id=v.tipo_vehiculo_id "
                "AND c.tipo_parqueadero_id=p.tipo_parqueadero_id "
                "WHERE r.id=?", (draw["ciclo_id"], result["id"])
            ).fetchone()
            if checks is None or checks[0] != "DISPONIBLE" or checks[1] != "ACTIVO" or checks[2] != "ACTIVA" or checks[3] != 1 or checks[4] != 1:
                raise ValueError("La disponibilidad o compatibilidad cambió. No se aplicaron asignaciones.")
            connection.execute(
                "INSERT INTO asignaciones (ciclo_id, sorteo_id, resultado_id, vehiculo_id, unidad_id, "
                "parqueadero_id, fase_sorteo_id, es_prioritaria) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (draw["ciclo_id"], draw_id, result["id"], result["vehiculo_id"], result["unidad_id"],
                 result["parqueadero_id"], result["fase_sorteo_id"], result["es_prioritario"]),
            )
            connection.execute("UPDATE parqueaderos SET estado='ASIGNADO' WHERE id=?", (result["parqueadero_id"],))
            per_unit[result["unidad_id"]] = per_unit.get(result["unidad_id"], 0) + 1

        connection.execute(
            "INSERT INTO respaldos (ruta, tipo, estado, tamano_bytes, hash_sha256, detalle) "
            "VALUES (?, 'PREVIO_A_SORTEO', 'COMPLETADO', ?, ?, ?)",
            (str(backup_path), backup_size, backup_hash, "Copia automática previa a ejecución definitiva."),
        )
        connection.execute("UPDATE sorteos SET estado='EJECUTADO' WHERE id=?", (draw_id,))
        connection.execute("UPDATE ciclos_sorteo SET estado='EJECUTADO' WHERE id=?", (draw["ciclo_id"],))
        connection.execute(
            "INSERT INTO auditoria (nombre_usuario, accion, entidad, entidad_id, ciclo_id, datos_nuevos, detalle) "
            "VALUES (?, 'EJECUTAR_ASIGNACIONES', 'SORTEO', ?, ?, ?, 'Asignaciones definitivas aplicadas en una transacción')",
            (executor_name, str(draw_id), draw["ciclo_id"], _canonical({"asignaciones": len(results), "backup": str(backup_path)})),
        )
    return backup_path


def get_draw_summary(draw_id: int, database_path: str | Path | None = None) -> dict:
    with open_database(database_path) as connection:
        draw = connection.execute(
            "SELECT s.id, s.uuid, s.ciclo_id, s.regla_asignacion_id, s.numero_simulacion, s.estado, s.semilla_aleatoria, "
            "s.version_algoritmo, s.version_reglas, s.iniciado_en, s.instantanea_entradas, c.nombre AS ciclo "
            "FROM sorteos s JOIN ciclos_sorteo c ON c.id=s.ciclo_id WHERE s.id=?", (draw_id,)
        ).fetchone()
        if draw is None:
            raise ValueError("No se encontró la simulación solicitada.")
        draw_data = dict(draw)
        snapshot = json.loads(draw_data.pop("instantanea_entradas"))
        total_parking = len(snapshot.get("parking", []))
        draw_configuration = snapshot.get("configuration", {})
        phases = [dict(row) for row in connection.execute(
            "SELECT id, orden, codigo, nombre, estado, participantes_habilitados, "
            "parqueaderos_disponibles, ganadores, iniciada_en, finalizada_en "
            "FROM fases_sorteo WHERE sorteo_id=? ORDER BY orden", (draw_id,)
        )]
        results = [dict(row) for row in connection.execute(
            "SELECT r.id, f.orden AS phase_order, f.nombre AS phase, u.torre, u.apartamento, "
            "pc.tipo_residente AS tipo_residente, "
            "v.placa, tv.nombre AS vehicle_type, p.codigo AS parking, r.estado, r.es_prioritario, r.motivo "
            "FROM resultados_simulacion r JOIN fases_sorteo f ON f.id=r.fase_sorteo_id "
            "JOIN unidades_residenciales u ON u.id=r.unidad_id JOIN vehiculos v ON v.id=r.vehiculo_id "
            "JOIN tipos_vehiculos tv ON tv.id=v.tipo_vehiculo_id "
            "JOIN sorteos s ON s.id=r.sorteo_id "
            "JOIN participaciones_ciclo pc ON pc.ciclo_id=s.ciclo_id AND pc.unidad_id=r.unidad_id "
            "LEFT JOIN parqueaderos p ON p.id=r.parqueadero_id "
            "WHERE r.sorteo_id=? ORDER BY f.orden, u.torre, u.apartamento, v.placa", (draw_id,)
        )]
        approval = connection.execute(
            "SELECT nombre_revisor, revisada_en FROM aprobaciones WHERE sorteo_id=? "
            "AND resultado_revision='APROBADO' ORDER BY id DESC LIMIT 1", (draw_id,)
        ).fetchone()
    return {
        "draw": draw_data,
        "phases": phases,
        "results": results,
        "approval": dict(approval) if approval else None,
        "total_parking": total_parking,
        "configuration": draw_configuration,
        "resident_quotas": _resident_quotas(
            total_parking,
            int(draw_configuration.get("owner_percentage", 70)),
            snapshot.get("units", []),
        ),
    }


def get_latest_draw_for_cycle(cycle_id: int, database_path: str | Path | None = None) -> int | None:
    with open_database(database_path) as connection:
        row = connection.execute(
            "SELECT id FROM sorteos WHERE ciclo_id=? ORDER BY numero_simulacion DESC LIMIT 1", (cycle_id,)
        ).fetchone()
    return int(row[0]) if row else None


def _resident_quotas(total_parking: int, owner_percentage: int, units: list[dict]) -> dict[str, int]:
    """Calcula los cupos por grupo con la misma distribución usada por el sorteo."""
    disabled_by_group = {
        resident_type: sum(
            unit.get("resident_type") == resident_type and bool(unit.get("priority"))
            for unit in units
        )
        for resident_type, _ in RESIDENT_GROUPS
    }
    owner_total_quota = (total_parking * owner_percentage + 50) // 100
    group_total_quota = {
        "PROPIETARIO": owner_total_quota,
        "ARRENDATARIO": total_parking - owner_total_quota,
    }
    remaining_slots = total_parking - sum(disabled_by_group.values())
    group_needs = {
        resident_type: max(0, group_total_quota[resident_type] - disabled_by_group[resident_type])
        for resident_type, _ in RESIDENT_GROUPS
    }
    need_total = sum(group_needs.values())
    if need_total > remaining_slots and need_total:
        owner_normal_quota = (
            remaining_slots * group_needs["PROPIETARIO"] * 2 + need_total
        ) // (2 * need_total)
        normal_quota = {
            "PROPIETARIO": owner_normal_quota,
            "ARRENDATARIO": remaining_slots - owner_normal_quota,
        }
    else:
        extra_slots = remaining_slots - need_total
        owner_extra = (extra_slots * owner_percentage + 50) // 100
        normal_quota = {
            "PROPIETARIO": group_needs["PROPIETARIO"] + owner_extra,
            "ARRENDATARIO": group_needs["ARRENDATARIO"] + extra_slots - owner_extra,
        }
    return {
        resident_type: disabled_by_group[resident_type] + normal_quota[resident_type]
        for resident_type, _ in RESIDENT_GROUPS
    }


def _run_phases(connection: sqlite3.Connection, draw_id: int, snapshot: dict, rng: "DeterministicRandom") -> list[dict]:
    unit_by_id = {unit["id"]: unit for unit in snapshot["units"]}
    vehicles = snapshot["vehicles"]
    parking = snapshot["parking"]
    compat = {(item["vehicle_type_id"], item["parking_type_id"]) for item in snapshot["compatibilities"]}
    parking_by_id = {item["id"]: item for item in parking}
    priority_codes = set(snapshot["configuration"]["priority_parking_codes"])
    priority_parking_ids = {
        item["id"] for item in parking
        if item["accessible"] or item["type_code"] in priority_codes
    }
    max_per_unit = snapshot["configuration"]["max_assignments_per_unit"]
    priority_vehicle_codes = set(snapshot["configuration"]["priority_vehicle_codes"])
    keep_priority = snapshot["configuration"]["priority_treatment"] == "mantener_reservados"
    available_ids = set(parking_by_id)
    assigned: dict[int, tuple[int, int, bool]] = {}
    counts_by_unit: dict[int, int] = {}
    last_phase: dict[int, int] = {}
    vehicles_by_unit: dict[int, list[dict]] = {}
    for vehicle in vehicles:
        vehicles_by_unit.setdefault(vehicle["unit_id"], []).append(vehicle)

    disability_units = [unit for unit in snapshot["units"] if unit["priority"]]
    guaranteed_by_unit = _match_disability_participants(
        disability_units, vehicles_by_unit, parking, compat, priority_parking_ids,
        priority_vehicle_codes, rng
    )
    guaranteed_by_vehicle = {
        vehicle_id: (unit_id, parking_id)
        for unit_id, (vehicle_id, parking_id) in guaranteed_by_unit.items()
    }
    available_ids.difference_update(parking_id for _, parking_id in guaranteed_by_unit.values())

    total_parking = len(parking)
    remaining_slots = total_parking - len(disability_units)
    quotas = _resident_quotas(
        total_parking, snapshot["configuration"]["owner_percentage"], disability_units,
    )
    normal_quota = {
        resident_type: quotas[resident_type] - sum(
            unit["resident_type"] == resident_type for unit in disability_units
        )
        for resident_type, _ in RESIDENT_GROUPS
    }
    normal_assignments_by_group = {resident_type: 0 for resident_type, _ in RESIDENT_GROUPS}

    for resident_type, group_label in RESIDENT_GROUPS:
        for category_order, code, category_name, vehicle_code in PHASES:
            order = (0 if resident_type == "PROPIETARIO" else len(PHASES)) + category_order
            phase_code = f"{resident_type}_{code}"
            phase_name = f"{group_label} · {category_name}"
            phase_cursor = connection.execute(
                "INSERT INTO fases_sorteo (sorteo_id, orden, codigo, nombre, estado, iniciada_en) "
                "VALUES (?, ?, ?, ?, 'EN_CURSO', strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                (draw_id, order, phase_code, phase_name),
            )
            phase_id = int(phase_cursor.lastrowid)
            candidates = [
                vehicle for vehicle in vehicles
                if unit_by_id[vehicle["unit_id"]]["resident_type"] == resident_type
                and (
                    unit_by_id[vehicle["unit_id"]]["priority"] if category_order == 1
                    else vehicle["type_code"] == vehicle_code
                )
            ]
            candidate_by_id = {vehicle["id"]: vehicle for vehicle in candidates}
            guaranteed_vehicles = [
                vehicle_id for vehicle_id, (unit_id, _) in guaranteed_by_vehicle.items()
                if category_order == 1
                and unit_by_id[unit_id]["resident_type"] == resident_type
                and vehicle_id in candidate_by_id
            ]
            rng.shuffle(guaranteed_vehicles)
            guaranteed_set = set(guaranteed_vehicles)
            other_candidates = [vehicle for vehicle in candidates if vehicle["id"] not in guaranteed_set]
            rng.shuffle(other_candidates)
            candidates = [candidate_by_id[vehicle_id] for vehicle_id in guaranteed_vehicles] + other_candidates

            phase_parking = [
                parking_id for parking_id in sorted(available_ids)
                if not (category_order > 1 and keep_priority and parking_id in priority_parking_ids)
            ]
            rows_to_record = []
            enabled_count = 0
            winners = 0
            for vehicle in candidates:
                vehicle_id, unit_id = vehicle["id"], vehicle["unit_id"]
                last_phase[vehicle_id] = phase_id
                reason = ""
                guarantee = guaranteed_by_vehicle.get(vehicle_id)
                if guarantee is not None and category_order == 1:
                    guaranteed_unit_id, parking_id = guarantee
                    if guaranteed_unit_id != unit_id or vehicle_id in assigned:
                        _logger.error(
                            "Reserva prioritaria inconsistente; sorteo_id=%s, fase=%s, "
                            "codigo_fase=%s, categoria=%s, tipo_residente=%s, vehiculo_id=%s, "
                            "unidad_candidata_id=%s, unidad_reservada_id=%s, parqueadero_reservado_id=%s, "
                            "asignacion_previa=%s.",
                            draw_id,
                            phase_id,
                            phase_code,
                            code,
                            resident_type,
                            vehicle_id,
                            unit_id,
                            guaranteed_unit_id,
                            parking_id,
                            assigned.get(vehicle_id),
                        )
                        raise ValueError("La reserva de discapacidad contiene un participante inconsistente.")
                    enabled_count += 1
                    assigned[vehicle_id] = (parking_id, phase_id, True)
                    counts_by_unit[unit_id] = counts_by_unit.get(unit_id, 0) + 1
                    winners += 1
                elif vehicle_id in assigned:
                    reason = "Ya obtuvo parqueadero en una fase anterior."
                elif max_per_unit is not None and counts_by_unit.get(unit_id, 0) >= max_per_unit:
                    reason = "La unidad alcanzó el máximo de asignaciones configurado."
                elif normal_assignments_by_group[resident_type] >= normal_quota[resident_type]:
                    reason = f"Se alcanzó la cuota configurada para {group_label.lower()}."
                else:
                    enabled_count += 1
                    compatible = [
                        parking_id for parking_id in phase_parking
                        if parking_id in available_ids
                        and (vehicle["type_id"], parking_by_id[parking_id]["type_id"]) in compat
                    ]
                    if category_order == 1:
                        preferred = [parking_id for parking_id in compatible if parking_id in priority_parking_ids]
                        if snapshot["configuration"]["priority_rule"] == "SOLO_PRIORITARIOS":
                            compatible = preferred
                        elif preferred:
                            compatible = preferred
                    if compatible:
                        parking_id = rng.choice(compatible)
                        available_ids.remove(parking_id)
                        is_priority = bool(unit_by_id[unit_id]["priority"])
                        assigned[vehicle_id] = (parking_id, phase_id, is_priority)
                        counts_by_unit[unit_id] = counts_by_unit.get(unit_id, 0) + 1
                        normal_assignments_by_group[resident_type] += 1
                        winners += 1
                rows_to_record.append((
                    phase_id, vehicle_id, unit_id, int(not reason),
                    int(unit_by_id[unit_id]["priority"]), reason,
                ))
            connection.executemany(
                "INSERT INTO participantes_sorteo (fase_sorteo_id, vehiculo_id, unidad_id, habilitado, "
                "es_prioritario, motivo_exclusion) VALUES (?, ?, ?, ?, ?, ?)", rows_to_record,
            )
            connection.execute(
                "UPDATE fases_sorteo SET estado='COMPLETADA', participantes_habilitados=?, "
                "parqueaderos_disponibles=?, ganadores=?, "
                "finalizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?",
                (enabled_count, len(phase_parking) + len(guaranteed_vehicles), winners, phase_id),
            )

    results: list[dict] = []
    for vehicle in vehicles:
        assignment = assigned.get(vehicle["id"])
        if assignment:
            parking_id, phase_id, priority = assignment
            results.append({
                "vehicle_id": vehicle["id"], "unit_id": vehicle["unit_id"],
                "parking_id": parking_id, "phase_id": phase_id,
                "status": "ASIGNADO", "priority": priority, "reason": "",
            })
        else:
            phase_id = last_phase[vehicle["id"]]
            unit_id = vehicle["unit_id"]
            resident_type = unit_by_id[unit_id]["resident_type"]
            if max_per_unit is not None and counts_by_unit.get(unit_id, 0) >= max_per_unit:
                reason = "El máximo de asignaciones por unidad ya se alcanzó."
            elif normal_assignments_by_group[resident_type] >= normal_quota[resident_type]:
                reason = f"Se alcanzó la cuota configurada para {resident_type.lower()}."
            else:
                has_compatible_inventory = any(
                    (vehicle["type_id"], item["type_id"]) in compat for item in parking
                )
                reason = (
                    "Los parqueaderos compatibles se agotaron antes de su fase."
                    if has_compatible_inventory else "No hay un parqueadero compatible en el inventario disponible."
                )
            results.append({
                "vehicle_id": vehicle["id"], "unit_id": unit_id,
                "parking_id": None, "phase_id": phase_id,
                "status": "SIN_ASIGNACION", "priority": False, "reason": reason,
            })

    assigned_units = {row["unit_id"] for row in results if row["status"] == "ASIGNADO"}
    missing_disability_units = [unit for unit in disability_units if unit["id"] not in assigned_units]
    if missing_disability_units:
        raise ValueError("No fue posible asignar un cupo a todos los participantes con discapacidad.")
    return results


def _match_disability_participants(
    disability_units: list[dict], vehicles_by_unit: dict[int, list[dict]], parking: list[dict],
    compat: set[tuple[int, int]], priority_parking_ids: set[int],
    priority_vehicle_codes: set[str], rng: "DeterministicRandom",
) -> dict[int, tuple[int, int]]:
    if not disability_units:
        return {}
    edges_by_unit: dict[int, list[tuple[int, int]]] = {}
    for unit in disability_units:
        unit_vehicles = list(vehicles_by_unit.get(unit["id"], []))
        priority_vehicles = [vehicle for vehicle in unit_vehicles if vehicle["type_code"] in priority_vehicle_codes]
        other_vehicles = [vehicle for vehicle in unit_vehicles if vehicle["type_code"] not in priority_vehicle_codes]
        rng.shuffle(priority_vehicles)
        rng.shuffle(other_vehicles)
        unit_vehicles = priority_vehicles + other_vehicles
        preferred_edges: list[tuple[int, int]] = []
        other_edges: list[tuple[int, int]] = []
        for vehicle in unit_vehicles:
            for item in parking:
                if (vehicle["type_id"], item["type_id"]) not in compat:
                    continue
                edge = (item["id"], vehicle["id"])
                (preferred_edges if item["id"] in priority_parking_ids else other_edges).append(edge)
        rng.shuffle(preferred_edges)
        rng.shuffle(other_edges)
        edges_by_unit[unit["id"]] = preferred_edges + other_edges

    matching: dict[int, tuple[int, int]] = {}

    def place(unit_id: int, seen_parking: set[int]) -> bool:
        for parking_id, vehicle_id in edges_by_unit[unit_id]:
            if parking_id in seen_parking:
                continue
            seen_parking.add(parking_id)
            occupant = matching.get(parking_id)
            if occupant is None or place(occupant[0], seen_parking):
                matching[parking_id] = (unit_id, vehicle_id)
                return True
        return False

    ordered_units: list[int] = []
    for resident_type, _ in RESIDENT_GROUPS:
        group_units = [unit["id"] for unit in disability_units if unit["resident_type"] == resident_type]
        rng.shuffle(group_units)
        ordered_units.extend(group_units)
    for unit_id in ordered_units:
        if not place(unit_id, set()):
            unmatched = {unit["id"] for unit in disability_units} - {value[0] for value in matching.values()}
            _logger.error(
                "No hay reserva compatible para participantes prioritarios; unidades_sin_reserva=%s, "
                "unidades_prioritarias=%s, parqueaderos=%s, parqueaderos_prioritarios=%s, "
                "compatibilidades=%s, vehiculos_candidatos=%s.",
                sorted(unmatched),
                len(disability_units),
                len(parking),
                len(priority_parking_ids),
                len(compat),
                {
                    missing_unit_id: [
                        {"vehiculo_id": vehicle["id"], "tipo_vehiculo": vehicle["type_code"]}
                        for vehicle in vehicles_by_unit.get(missing_unit_id, [])
                    ]
                    for missing_unit_id in sorted(unmatched)
                },
            )
            labels = [
                f"{unit['torre']}-{unit['apartamento']}"
                for unit in disability_units if unit["id"] in unmatched
            ]
            detail = ", ".join(labels[:8])
            if len(labels) > 8:
                detail += f" y {len(labels) - 8} más"
            raise ValueError(
                "No se puede iniciar el sorteo: cada participante con discapacidad requiere un parqueadero "
                f"compatible disponible. Revise el inventario y la compatibilidad de: {detail}."
            )
    return {unit_id: (vehicle_id, parking_id) for parking_id, (unit_id, vehicle_id) in matching.items()}

def _load_input_snapshot(connection: sqlite3.Connection, cycle_id: int) -> dict:
    units = [dict(row) for row in connection.execute(
        "SELECT u.id, u.torre, u.apartamento, pc.prioridad_discapacidad AS priority, "
        "pc.tipo_residente AS resident_type "
        "FROM unidades_residenciales u JOIN participaciones_ciclo pc ON pc.unidad_id=u.id "
        "WHERE pc.ciclo_id=? AND pc.participa=1 AND u.estado='ACTIVA' "
        "ORDER BY u.id", (cycle_id,)
    )]
    unit_ids = [unit["id"] for unit in units]
    if unit_ids:
        placeholders = ",".join("?" for _ in unit_ids)
        vehicles = [dict(row) for row in connection.execute(
            f"SELECT v.id, v.unidad_id AS unit_id, v.tipo_vehiculo_id AS type_id, "
            f"tv.codigo AS type_code, v.placa, v.marca, v.modelo "
            f"FROM vehiculos v JOIN tipos_vehiculos tv ON tv.id=v.tipo_vehiculo_id "
            f"WHERE v.estado='ACTIVO' AND v.unidad_id IN ({placeholders}) ORDER BY v.id", unit_ids
        )]
    else:
        vehicles = []
    parking = [dict(row) for row in connection.execute(
        "SELECT p.id, p.codigo, p.tipo_parqueadero_id AS type_id, tp.codigo AS type_code, "
        "p.es_accesible AS accessible, "
        "p.ancho_m, p.largo_m, p.altura_max_m, p.nivel, p.zona, p.ubicacion "
        "FROM parqueaderos p JOIN tipos_parqueaderos tp ON tp.id=p.tipo_parqueadero_id "
        "WHERE p.estado='DISPONIBLE' ORDER BY p.id"
    )]
    compatibility = [dict(row) for row in connection.execute(
        "SELECT tipo_vehiculo_id AS vehicle_type_id, tipo_parqueadero_id AS parking_type_id "
        "FROM compatibilidades WHERE compatible=1 ORDER BY tipo_vehiculo_id, tipo_parqueadero_id"
    )]
    configuration = {
        row["clave"]: row["valor"]
        for row in connection.execute("SELECT clave, valor FROM configuracion_sorteo ORDER BY clave")
    }
    rule = connection.execute(
        "SELECT id, version, max_asignaciones_por_unidad, regla_prioridad, "
        "tratamiento_cupos_prioritarios, tipos_parqueaderos_prioritarios, tipos_vehiculos_prioritarios, "
        "porcentaje_propietarios, porcentaje_arrendatarios "
        "FROM reglas_asignacion WHERE activa=1 ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if rule is None:
        raise ValueError("No hay una versión activa de reglas de asignación.")
    try:
        max_setting = str(rule["max_asignaciones_por_unidad"]).strip().casefold()
        max_per_unit = None if max_setting in ("0", "sin_limite", "sin límite", "ilimitado") else int(max_setting)
        if max_per_unit is not None and max_per_unit < 1:
            raise ValueError
    except ValueError as exc:
        raise ValueError("La regla de máximo por unidad no es válida.") from exc
    try:
        priority_codes = json.loads(rule["tipos_parqueaderos_prioritarios"])
    except json.JSONDecodeError as exc:
        raise ValueError("La lista de tipos de parqueadero prioritarios no es válida.") from exc
    if not isinstance(priority_codes, list) or any(not isinstance(code, str) for code in priority_codes):
        raise ValueError("La configuración de parqueaderos prioritarios debe ser una lista de códigos.")
    try:
        priority_vehicle_codes = json.loads(rule["tipos_vehiculos_prioritarios"])
    except json.JSONDecodeError as exc:
        raise ValueError("La lista de vehículos prioritarios no es válida.") from exc
    if not isinstance(priority_vehicle_codes, list) or any(not isinstance(code, str) for code in priority_vehicle_codes):
        raise ValueError("La configuración de vehículos prioritarios debe ser una lista de códigos.")
    priority_rule = rule["regla_prioridad"]
    if priority_rule not in ("PREFERIR_PRIORITARIOS", "SOLO_PRIORITARIOS"):
        raise ValueError("La regla de prioridad configurada no es válida.")
    owner_percentage = int(rule["porcentaje_propietarios"])
    renter_percentage = int(rule["porcentaje_arrendatarios"])
    if (not 0 <= owner_percentage <= 100 or not 0 <= renter_percentage <= 100
            or owner_percentage + renter_percentage != 100):
        raise ValueError("Los porcentajes de propietarios y arrendatarios configurados no suman 100%.")
    try:
        assignment_interval_seconds = int(configuration.get("intervalo_entre_sorteos_segundos", "4"))
    except (TypeError, ValueError) as exc:
        raise ValueError("El intervalo entre asignaciones configurado no es válido.") from exc
    if not 1 <= assignment_interval_seconds <= 60:
        raise ValueError("El intervalo entre asignaciones debe estar entre 1 y 60 segundos.")
    normalized_configuration = {
        "max_assignments_per_unit": max_per_unit,
        "rule_id": rule["id"],
        "rule_version": rule["version"],
        "priority_parking_codes": sorted(set(code.upper() for code in priority_codes)),
        "priority_vehicle_codes": sorted(set(code.upper() for code in priority_vehicle_codes)),
        "priority_rule": priority_rule,
        "priority_treatment": rule["tratamiento_cupos_prioritarios"],
        "owner_percentage": owner_percentage,
        "renter_percentage": renter_percentage,
        "assignment_interval_seconds": assignment_interval_seconds,
        "phase_transition_seconds": 3,
    }
    return {
        "cycle_id": cycle_id,
        "units": units,
        "vehicles": vehicles,
        "parking": parking,
        "compatibilities": compatibility,
        "configuration": normalized_configuration,
    }


def _result_hash(connection: sqlite3.Connection, draw_id: int) -> str:
    rows = [dict(row) for row in connection.execute(
        "SELECT fase_sorteo_id, vehiculo_id, unidad_id, parqueadero_id, estado, es_prioritario, motivo "
        "FROM resultados_simulacion WHERE sorteo_id=? ORDER BY vehiculo_id", (draw_id,)
    )]
    return _sha256(_canonical(rows))


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class DeterministicRandom:
    """Flujo pseudoaleatorio reproducible basado en bloques HMAC-SHA256."""

    def __init__(self, seed: str) -> None:
        self._key = hashlib.sha256(seed.encode("utf-8")).digest()
        self._counter = 0

    def _block(self) -> int:
        counter = self._counter.to_bytes(16, "big")
        self._counter += 1
        return int.from_bytes(hmac.new(self._key, counter, hashlib.sha256).digest(), "big")

    def randbelow(self, upper_bound: int) -> int:
        if upper_bound <= 0:
            raise ValueError("El límite aleatorio debe ser mayor que cero.")
        if upper_bound == 1:
            return 0
        bits = upper_bound.bit_length()
        mask = (1 << bits) - 1
        while True:
            candidate = self._block() & mask
            if candidate < upper_bound:
                return candidate

    def shuffle(self, items: list) -> None:
        for index in range(len(items) - 1, 0, -1):
            other = self.randbelow(index + 1)
            items[index], items[other] = items[other], items[index]

    def choice(self, items: list):
        if not items:
            raise IndexError("No hay elementos disponibles para seleccionar.")
        return items[self.randbelow(len(items))]
