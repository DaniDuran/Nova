"""Inscripción por ciclo y carga CSV de participantes."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
import unicodedata

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


@dataclass(frozen=True)
class ParticipantImportRow:
    line: int
    tower: str
    apartment: str
    participates: bool
    disability: bool
    unit_id: int | None
    issue: str = ""
    resident_type: str = "PROPIETARIO"

    @property
    def valid(self) -> bool:
        return not self.issue


def list_participants(
    cycle_id: int, search: str = "", filter_value: str = "Todos",
    database_path: str | Path | None = None,
) -> list[dict]:
    query = (
        "SELECT u.id, u.torre, u.apartamento, u.estado, "
        "COALESCE(pc.participa, 0) AS participa, "
        "COALESCE(pc.tipo_residente, '') AS tipo_residente, "
        "COALESCE(pc.prioridad_discapacidad, 0) AS prioridad_discapacidad, "
        "COALESCE(pc.observaciones, '') AS observaciones "
        "FROM unidades_residenciales u LEFT JOIN participaciones_ciclo pc "
        "ON pc.unidad_id = u.id AND pc.ciclo_id = ? WHERE 1=1"
    )
    parameters: list[object] = [cycle_id]
    if search.strip():
        token = f"%{search.strip()}%"
        query += " AND (u.torre LIKE ? OR u.apartamento LIKE ? OR u.torre || '-' || u.apartamento LIKE ?)"
        parameters.extend((token, token, token))
    if filter_value == "Participan":
        query += " AND COALESCE(pc.participa, 0) = 1"
    elif filter_value == "No participan":
        query += " AND COALESCE(pc.participa, 0) = 0"
    elif filter_value == "Prioridad discapacidad":
        query += " AND COALESCE(pc.prioridad_discapacidad, 0) = 1"
    elif filter_value in ("Propietarios", "Arrendatarios"):
        resident_type = "PROPIETARIO" if filter_value == "Propietarios" else "ARRENDATARIO"
        query += " AND pc.tipo_residente = ?"
        parameters.append(resident_type)
    query += " ORDER BY u.torre, u.apartamento"
    with open_database(database_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def set_participation(
    cycle_id: int, unit_ids: list[int], participates: bool,
    disability: bool | None = None, database_path: str | Path | None = None,
    resident_type: str | None = None,
) -> int:
    if not unit_ids:
        return 0
    if resident_type is not None:
        resident_type = _normalize_resident_type(resident_type)
    with open_database(database_path) as connection:
        _ensure_cycle_editable(connection, cycle_id)
        placeholders = ",".join("?" for _ in unit_ids)
        units = connection.execute(
            f"SELECT id, estado FROM unidades_residenciales WHERE id IN ({placeholders})", unit_ids
        ).fetchall()
        if len(units) != len(set(unit_ids)):
            raise ValueError("Una o más unidades seleccionadas ya no existen.")
        inactive = [row["id"] for row in units if row["estado"] != "ACTIVA"]
        if participates and inactive:
            raise ValueError("Las unidades inactivas no pueden participar. Revise la selección.")
        for unit in units:
            current = connection.execute(
                "SELECT participa, tipo_residente, prioridad_discapacidad, observaciones FROM participaciones_ciclo "
                "WHERE ciclo_id = ? AND unidad_id = ?", (cycle_id, unit["id"])
            ).fetchone()
            priority = int(disability) if disability is not None else (current["prioridad_discapacidad"] if current else 0)
            category = resident_type or (current["tipo_residente"] if current else "PROPIETARIO")
            observations = current["observaciones"] if current else ""
            connection.execute(
                "INSERT INTO participaciones_ciclo "
                "(ciclo_id, unidad_id, participa, tipo_residente, prioridad_discapacidad, observaciones) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(ciclo_id, unidad_id) DO UPDATE SET "
                "participa=excluded.participa, prioridad_discapacidad=excluded.prioridad_discapacidad, "
                "tipo_residente=excluded.tipo_residente, "
                "actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
                (cycle_id, unit["id"], int(participates), category, priority, observations),
            )
            record_audit(
                connection, action="ACTUALIZAR_PARTICIPACION", entity="PARTICIPACION",
                entity_id=unit["id"], cycle_id=cycle_id,
                before={"participa": bool(current["participa"]) if current else False,
                        "tipo_residente": current["tipo_residente"] if current else "PROPIETARIO",
                        "discapacidad": bool(current["prioridad_discapacidad"]) if current else False},
                after={"participa": participates, "tipo_residente": category, "discapacidad": bool(priority)},
            )
    return len(units)


def set_resident_type(
    cycle_id: int, unit_ids: list[int], resident_type: str,
    database_path: str | Path | None = None,
) -> int:
    if not unit_ids:
        return 0
    category = _normalize_resident_type(resident_type)
    with open_database(database_path) as connection:
        _ensure_cycle_editable(connection, cycle_id)
        placeholders = ",".join("?" for _ in unit_ids)
        rows = connection.execute(
            f"SELECT u.id, COALESCE(pc.participa, 0) AS participa, "
            f"COALESCE(pc.tipo_residente, 'PROPIETARIO') AS tipo_residente, "
            f"COALESCE(pc.prioridad_discapacidad, 0) AS prioridad_discapacidad, "
            f"COALESCE(pc.observaciones, '') AS observaciones "
            f"FROM unidades_residenciales u LEFT JOIN participaciones_ciclo pc "
            f"ON pc.unidad_id=u.id AND pc.ciclo_id=? WHERE u.id IN ({placeholders})",
            (cycle_id, *unit_ids),
        ).fetchall()
        if len(rows) != len(set(unit_ids)):
            raise ValueError("Una o m\u00e1s unidades seleccionadas ya no existen.")
        for row in rows:
            connection.execute(
                "INSERT INTO participaciones_ciclo "
                "(ciclo_id, unidad_id, participa, tipo_residente, prioridad_discapacidad, observaciones) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(ciclo_id, unidad_id) DO UPDATE SET "
                "tipo_residente=excluded.tipo_residente, actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
                (cycle_id, row["id"], row["participa"], category,
                 row["prioridad_discapacidad"], row["observaciones"]),
            )
            record_audit(
                connection, action="ACTUALIZAR_TIPO_RESIDENTE", entity="PARTICIPACION",
                entity_id=row["id"], cycle_id=cycle_id,
                before={"tipo_residente": row["tipo_residente"]},
                after={"tipo_residente": category},
            )
    return len(rows)


def delete_participations(
    cycle_id: int, unit_ids: list[int], database_path: str | Path | None = None
) -> int:
    """Quita inscripciones seleccionadas de un ciclo abierto y las deja auditadas."""
    if not unit_ids:
        return 0
    with open_database(database_path) as connection:
        _ensure_cycle_editable(connection, cycle_id)
        deleted = 0
        for unit_id in dict.fromkeys(unit_ids):
            row = connection.execute(
                "SELECT participa, tipo_residente, prioridad_discapacidad, observaciones "
                "FROM participaciones_ciclo WHERE ciclo_id = ? AND unidad_id = ?",
                (cycle_id, unit_id),
            ).fetchone()
            if row is None:
                continue
            connection.execute(
                "DELETE FROM participaciones_ciclo WHERE ciclo_id = ? AND unidad_id = ?",
                (cycle_id, unit_id),
            )
            record_audit(
                connection, action="ELIMINAR_INSCRIPCION", entity="PARTICIPACION",
                entity_id=unit_id, cycle_id=cycle_id, before=dict(row),
                detail="Inscripci\u00f3n retirada del ciclo.",
            )
            deleted += 1
    if not deleted:
        raise ValueError("Las unidades seleccionadas no tienen una inscripci\u00f3n que se pueda eliminar.")
    return deleted


def set_disability_priority(
    cycle_id: int, unit_ids: list[int], priority: bool,
    database_path: str | Path | None = None,
) -> int:
    if not unit_ids:
        return 0
    with open_database(database_path) as connection:
        _ensure_cycle_editable(connection, cycle_id)
        placeholders = ",".join("?" for _ in unit_ids)
        rows = connection.execute(
            f"SELECT u.id, u.estado, COALESCE(pc.participa, 0) AS participa, "
            f"COALESCE(pc.prioridad_discapacidad, 0) AS prioridad_discapacidad, "
            f"COALESCE(pc.observaciones, '') AS observaciones FROM unidades_residenciales u "
            f"LEFT JOIN participaciones_ciclo pc ON pc.unidad_id=u.id AND pc.ciclo_id=? "
            f"WHERE u.id IN ({placeholders})", (cycle_id, *unit_ids)
        ).fetchall()
        if len(rows) != len(set(unit_ids)):
            raise ValueError("Una o más unidades seleccionadas ya no existen.")
        if priority and any(row["estado"] != "ACTIVA" or not row["participa"] for row in rows):
            raise ValueError("La prioridad se registra para unidades activas inscritas en el ciclo.")
        for row in rows:
            connection.execute(
                "INSERT INTO participaciones_ciclo "
                "(ciclo_id, unidad_id, participa, prioridad_discapacidad, observaciones) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(ciclo_id, unidad_id) DO UPDATE SET "
                "prioridad_discapacidad=excluded.prioridad_discapacidad, "
                "actualizada_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
                (cycle_id, row["id"], row["participa"], int(priority), row["observaciones"]),
            )
            record_audit(
                connection, action="ACTUALIZAR_PRIORIDAD", entity="PARTICIPACION",
                entity_id=row["id"], cycle_id=cycle_id,
                before={"participa": bool(row["participa"]), "discapacidad": bool(row["prioridad_discapacidad"])},
                after={"participa": bool(row["participa"]), "discapacidad": priority},
            )
    return len(rows)


def preview_participants_csv(
    csv_path: str | Path, cycle_id: int, database_path: str | Path | None = None
) -> list[ParticipantImportRow]:
    try:
        with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            field_map = {str(field).strip().casefold(): field for field in reader.fieldnames or []}
            required = {"torre", "apartamento", "participa", "discapacidad"}
            if not required.issubset(field_map):
                raise ValueError("El CSV debe incluir torre,apartamento,participa,discapacidad.")
            resident_field = next((field_map[name] for name in (
                "tipo_residente", "propietario/arrendatario", "propietario_arrendatario", "tipo_residencia", "tipo"
            ) if name in field_map), None)
            with open_database(database_path) as connection:
                _ensure_cycle_editable(connection, cycle_id)
                units = {
                    (row["torre"].casefold(), row["apartamento"].casefold()):
                    (row["id"], row["estado"])
                    for row in connection.execute(
                        "SELECT id, torre, apartamento, estado FROM unidades_residenciales"
                    )
                }
                existing = {
                    row[0] for row in connection.execute(
                        "SELECT unidad_id FROM participaciones_ciclo WHERE ciclo_id = ?", (cycle_id,)
                    )
                }
            seen: set[tuple[str, str]] = set()
            results: list[ParticipantImportRow] = []
            for line, record in enumerate(reader, start=2):
                tower = _clean(record.get(field_map["torre"]) or "")
                apartment = _clean(record.get(field_map["apartamento"]) or "")
                participates_value = _yes_no(record.get(field_map["participa"]) or "")
                disability_value = _yes_no(record.get(field_map["discapacidad"]) or "")
                resident_value = _normalize_resident_type(
                    (record.get(resident_field) or "PROPIETARIO") if resident_field else "PROPIETARIO",
                    strict=False,
                )
                issue = ""
                if resident_value is None:
                    issue = "Tipo de residente debe ser PROPIETARIO o ARRENDATARIO."
                unit_id = None
                if not tower or not apartment:
                    issue = "Torre y apartamento son obligatorios."
                elif participates_value is None or disability_value is None:
                    issue = "Use SI o NO en participa y discapacidad."
                else:
                    key = (tower.casefold(), apartment.casefold())
                    unit = units.get(key)
                    if key in seen:
                        issue = "Unidad duplicada dentro del archivo."
                    elif unit is None:
                        issue = "La unidad no existe en el inventario."
                    elif participates_value and unit[1] != "ACTIVA":
                        issue = "La unidad está inactiva y no puede participar."
                    elif unit[0] in existing:
                        issue = "La unidad ya tiene inscripción en este ciclo."
                    else:
                        unit_id = unit[0]
                        seen.add(key)
                results.append(ParticipantImportRow(
                    line, tower, apartment, bool(participates_value), bool(disability_value),
                    unit_id, issue, resident_value or "PROPIETARIO"
                ))
            return results
    except UnicodeDecodeError as exc:
        raise ValueError("No se pudo leer el archivo. Guárdelo como CSV UTF-8.") from exc
    except OSError as exc:
        raise ValueError(f"No se pudo abrir el archivo CSV: {exc}") from exc


def import_participants(
    cycle_id: int, rows: list[ParticipantImportRow], database_path: str | Path | None = None
) -> int:
    valid = [row for row in rows if row.valid and row.unit_id is not None]
    if not valid:
        return 0
    with open_database(database_path) as connection:
        _ensure_cycle_editable(connection, cycle_id)
        for row in valid:
            unit = connection.execute(
                "SELECT estado FROM unidades_residenciales WHERE id = ?", (row.unit_id,)
            ).fetchone()
            if unit is None or (row.participates and unit[0] != "ACTIVA"):
                raise ValueError("La información cambió después de la vista previa. Revise de nuevo el CSV.")
            connection.execute(
                "INSERT INTO participaciones_ciclo "
                "(ciclo_id, unidad_id, participa, tipo_residente, prioridad_discapacidad) VALUES (?, ?, ?, ?, ?)",
                (cycle_id, row.unit_id, int(row.participates), row.resident_type, int(row.disability)),
            )
            record_audit(
                connection, action="IMPORTAR_PARTICIPACION", entity="PARTICIPACION",
                entity_id=row.unit_id, cycle_id=cycle_id,
                after={"participa": row.participates, "tipo_residente": row.resident_type,
                       "discapacidad": row.disability},
                detail="Inscripción importada desde CSV.",
            )
    return len(valid)


def _ensure_cycle_editable(connection, cycle_id: int) -> None:
    cycle = connection.execute("SELECT estado FROM ciclos_sorteo WHERE id = ?", (cycle_id,)).fetchone()
    if cycle is None:
        raise ValueError("Seleccione un ciclo existente.")
    if cycle[0] != "ABIERTO":
        raise ValueError("Las inscripciones solo se pueden modificar en un ciclo abierto.")
    started = connection.execute("SELECT 1 FROM sorteos WHERE ciclo_id = ? LIMIT 1", (cycle_id,)).fetchone()
    if started:
        raise ValueError("El sorteo de este ciclo ya fue iniciado; los datos están congelados.")


def _yes_no(value: str) -> bool | None:
    normalized = value.strip().upper()
    if normalized == "SI":
        return True
    if normalized == "NO":
        return False
    return None


def _normalize_resident_type(value: str, strict: bool = True) -> str | None:
    normalized = unicodedata.normalize("NFKD", str(value).strip())
    normalized = "".join(character for character in normalized if not unicodedata.combining(character))
    normalized = " ".join(normalized.upper().replace("_", " ").split())
    compact = normalized.replace(" ", "")
    if compact in ("PROPIETARIO", "PROPIETARIA"):
        return "PROPIETARIO"
    if compact in ("ARRENDATARIO", "ARRENDATARIA"):
        return "ARRENDATARIO"
    if strict:
        raise ValueError("Seleccione PROPIETARIO o ARRENDATARIO.")
    return None


def _clean(value: str) -> str:
    return " ".join(value.strip().split()).upper()
