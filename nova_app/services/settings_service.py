"""Lectura y actualización validada de reglas administrativas del sorteo."""

from __future__ import annotations

import json
from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


def load_draw_settings(database_path: str | Path | None = None) -> dict:
    with open_database(database_path) as connection:
        values = {row["clave"]: row["valor"] for row in connection.execute("SELECT clave, valor FROM configuracion_sorteo")}
        vehicle_types = [dict(row) for row in connection.execute(
            "SELECT codigo, nombre FROM tipos_vehiculos WHERE activo=1 ORDER BY orden"
        )]
        parking_types = [dict(row) for row in connection.execute(
            "SELECT codigo, nombre FROM tipos_parqueaderos WHERE activo=1 ORDER BY nombre"
        )]
        current_rule = connection.execute(
            "SELECT id, version FROM reglas_asignacion WHERE activa=1 ORDER BY version DESC LIMIT 1"
        ).fetchone()
        priority_parking = _json_list(values.get("tipos_parqueaderos_prioritarios", '["ACCESIBLE"]'))
        priority_vehicles = _json_list(values.get(
            "tipos_vehiculos_prioritarios",
            '["MOTO_PROMEDIO", "MOTO_GRANDE", "MOTO_ELECTRICA", "AUTO_PROMEDIO", "VEHICULO_GRANDE"]',
        ))
        reserved_count = 0
        if priority_parking:
            placeholders = ",".join("?" for _ in priority_parking)
            reserved_count = connection.execute(
                f"SELECT COUNT(*) FROM parqueaderos p JOIN tipos_parqueaderos t "
                f"ON t.id=p.tipo_parqueadero_id WHERE p.estado IN ('DISPONIBLE','RESERVADO') "
                f"AND (t.codigo IN ({placeholders}) OR p.es_accesible=1)", priority_parking
            ).fetchone()[0]
        else:
            reserved_count = connection.execute(
                "SELECT COUNT(*) FROM parqueaderos WHERE estado IN ('DISPONIBLE','RESERVADO') "
                "AND es_accesible=1"
            ).fetchone()[0]
    return {
        "max_per_unit": values.get("max_asignaciones_por_unidad", "1"),
        "owner_percentage": values.get("porcentaje_propietarios", "70"),
        "renter_percentage": values.get("porcentaje_arrendatarios", "30"),
        "interval_seconds": values.get("intervalo_entre_sorteos_segundos", "4"),
        "recent_winners_limit": _recent_winners_limit(values.get("ganadores_recientes_limite", "10")),
        "priority_parking_codes": priority_parking,
        "priority_vehicle_codes": priority_vehicles,
        "priority_rule": values.get("regla_prioridad", "PREFERIR_PRIORITARIOS"),
        "priority_treatment": values.get("tratamiento_cupos_prioritarios_sin_asignar", "liberar_en_fase_general"),
        "reserved_count": int(reserved_count),
        "rule_id": current_rule["id"] if current_rule else None,
        "rule_version": current_rule["version"] if current_rule else 1,
        "vehicle_types": vehicle_types,
        "parking_types": parking_types,
    }


def load_recent_winners_limit(database_path: str | Path | None = None) -> int:
    with open_database(database_path) as connection:
        row = connection.execute(
            "SELECT valor FROM configuracion_sorteo WHERE clave='ganadores_recientes_limite'"
        ).fetchone()
    return _recent_winners_limit(row[0] if row else "10")


def save_recent_winners_limit(
    raw_limit: str | int, actor: str, database_path: str | Path | None = None,
) -> int:
    limit = _recent_winners_limit(raw_limit, strict=True)
    with open_database(database_path) as connection:
        current = connection.execute(
            "SELECT valor FROM configuracion_sorteo WHERE clave='ganadores_recientes_limite'"
        ).fetchone()
        connection.execute(
            "INSERT INTO configuracion_sorteo (clave, valor) VALUES ('ganadores_recientes_limite', ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor, "
            "actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            (str(limit),),
        )
        record_audit(
            connection, action="ACTUALIZAR_LIMITE_GANADORES_RECIENTES", entity="CONFIGURACION",
            actor=actor,
            before={"ganadores_recientes_limite": current[0] if current else "10"},
            after={"ganadores_recientes_limite": str(limit)},
            detail="Se actualizó la cantidad de ganadores recientes mostrados en la pantalla del sorteo.",
        )
    return limit


def save_draw_settings(
    *, max_per_unit: str, priority_parking_codes: list[str], priority_vehicle_codes: list[str],
    priority_rule: str, priority_treatment: str, actor: str,
    owner_percentage: str = "70", renter_percentage: str = "30",
    interval_seconds: str = "4",
    database_path: str | Path | None = None,
) -> None:
    max_per_unit = max_per_unit.strip().casefold()
    if max_per_unit in ("sin límite", "sin limite", "ilimitado"):
        max_value = "0"
    else:
        try:
            parsed = int(max_per_unit)
        except ValueError as exc:
            raise ValueError("El máximo por unidad debe ser 1, 2, 3 o sin límite.") from exc
        if parsed not in (1, 2, 3):
            raise ValueError("El máximo por unidad debe ser 1, 2, 3 o sin límite.")
        max_value = str(parsed)
    owner_value = _percentage(owner_percentage, "propietarios")
    renter_value = _percentage(renter_percentage, "arrendatarios")
    if owner_value + renter_value != 100:
        raise ValueError("Los porcentajes de propietarios y arrendatarios deben sumar 100%.")
    interval_value = _interval_seconds(interval_seconds)
    if priority_rule not in ("PREFERIR_PRIORITARIOS", "SOLO_PRIORITARIOS"):
        raise ValueError("Seleccione una regla de prioridad válida.")
    if priority_treatment not in ("liberar_en_fase_general", "mantener_reservados"):
        raise ValueError("Seleccione un tratamiento válido para los cupos prioritarios sin asignar.")
    parking = sorted(set(code.upper() for code in priority_parking_codes))
    vehicles = sorted(set(code.upper() for code in priority_vehicle_codes))
    with open_database(database_path) as connection:
        pending = connection.execute(
            "SELECT 1 FROM ciclos_sorteo c JOIN sorteos s ON s.ciclo_id=c.id "
            "WHERE c.estado NOT IN ('CERRADO','CANCELADO') LIMIT 1"
        ).fetchone()
        if pending:
            raise ValueError("Cierre el ciclo en curso antes de cambiar la configuración del sorteo.")
        valid_parking = {row[0] for row in connection.execute("SELECT codigo FROM tipos_parqueaderos WHERE activo=1")}
        valid_vehicles = {row[0] for row in connection.execute("SELECT codigo FROM tipos_vehiculos WHERE activo=1")}
        if not set(parking).issubset(valid_parking) or not set(vehicles).issubset(valid_vehicles):
            raise ValueError("La configuración contiene categorías que no existen en los catálogos.")
        before = {row["clave"]: row["valor"] for row in connection.execute("SELECT clave, valor FROM configuracion_sorteo")}
        after = {
            "max_asignaciones_por_unidad": max_value,
            "porcentaje_propietarios": str(owner_value),
            "porcentaje_arrendatarios": str(renter_value),
            "intervalo_entre_sorteos_segundos": str(interval_value),
            "tipos_parqueaderos_prioritarios": json.dumps(parking, ensure_ascii=False),
            "tipos_vehiculos_prioritarios": json.dumps(vehicles, ensure_ascii=False),
            "regla_prioridad": priority_rule,
            "tratamiento_cupos_prioritarios_sin_asignar": priority_treatment,
        }
        connection.executemany(
            "INSERT INTO configuracion_sorteo (clave, valor) VALUES (?, ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor, "
            "actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            after.items(),
        )
        next_version = int(connection.execute(
            "SELECT COALESCE(MAX(version),0)+1 FROM reglas_asignacion"
        ).fetchone()[0])
        connection.execute("UPDATE reglas_asignacion SET activa=0 WHERE activa=1")
        connection.execute(
            "INSERT INTO reglas_asignacion "
            "(version, nombre, max_asignaciones_por_unidad, regla_prioridad, "
            "tratamiento_cupos_prioritarios, tipos_parqueaderos_prioritarios, "
            "tipos_vehiculos_prioritarios, porcentaje_propietarios, porcentaje_arrendatarios, activa) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
            (next_version, f"Reglas v{next_version}", int(max_value), priority_rule,
             priority_treatment, json.dumps(parking, ensure_ascii=False), json.dumps(vehicles, ensure_ascii=False),
             owner_value, renter_value),
        )
        record_audit(
            connection, action="ACTUALIZAR_CONFIGURACION_SORTEO", entity="CONFIGURACION",
            actor=actor, before=before, after=after, detail="Reglas administrativas del sorteo actualizadas.",
        )


def _json_list(value: str) -> list[str]:
    try:
        result = json.loads(value)
    except json.JSONDecodeError:
        return []
    return [item.upper() for item in result if isinstance(item, str)] if isinstance(result, list) else []


def _percentage(raw_value: str, label: str) -> int:
    try:
        value = int(str(raw_value).strip())
    except ValueError as exc:
        raise ValueError(f"El porcentaje para {label} debe ser un numero entero entre 0 y 100.") from exc
    if not 0 <= value <= 100:
        raise ValueError(f"El porcentaje para {label} debe estar entre 0 y 100.")
    return value


def _interval_seconds(raw_value: str) -> int:
    try:
        value = int(str(raw_value).strip())
    except ValueError as exc:
        raise ValueError("El intervalo entre asignaciones debe ser un número entero entre 1 y 60 segundos.") from exc
    if not 1 <= value <= 60:
        raise ValueError("El intervalo entre asignaciones debe estar entre 1 y 60 segundos.")
    return value


def _recent_winners_limit(raw_value: str | int, strict: bool = False) -> int:
    try:
        value = int(str(raw_value).strip())
    except (TypeError, ValueError) as exc:
        if strict:
            raise ValueError("La cantidad de ganadores recientes debe ser un número entre 1 y 100.") from exc
        return 10
    if not 1 <= value <= 100:
        if strict:
            raise ValueError("La cantidad de ganadores recientes debe estar entre 1 y 100.")
        return 10
    return value
