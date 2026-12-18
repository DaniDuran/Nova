"""Operaciones y validaciones para el inventario de parqueaderos."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path
import unicodedata

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


PARKING_STATES = ("DISPONIBLE", "RESERVADO", "INHABILITADO")


@dataclass(frozen=True)
class ParkingImportRow:
    line: int
    number: str
    kind: str
    zone: str
    observation: str
    size: str
    code: str
    type_name: str
    type_id: int | None
    accessible: bool
    issue: str = ""

    @property
    def valid(self) -> bool:
        return not self.issue


def list_parking(
    search: str = "", state: str = "Todos", type_id: int | None = None,
    database_path: str | Path | None = None,
) -> list[dict]:
    query = (
        "SELECT p.id, p.codigo, p.nivel, p.zona, p.ubicacion, p.tipo_parqueadero_id, "
        "t.nombre AS tipo, p.ancho_m, p.largo_m, p.altura_max_m, p.restricciones, "
        "p.observaciones, p.es_accesible, p.estado FROM parqueaderos p "
        "JOIN tipos_parqueaderos t ON t.id = p.tipo_parqueadero_id WHERE 1=1"
    )
    parameters: list[object] = []
    if search.strip():
        token = f"%{search.strip()}%"
        query += " AND (p.codigo LIKE ? OR p.nivel LIKE ? OR p.zona LIKE ? OR p.ubicacion LIKE ? OR t.nombre LIKE ?)"
        parameters.extend((token, token, token, token, token))
    if state != "Todos":
        query += " AND p.estado = ?"
        parameters.append(state.upper())
    if type_id is not None:
        query += " AND p.tipo_parqueadero_id = ?"
        parameters.append(type_id)
    query += " ORDER BY p.codigo"
    with open_database(database_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def list_parking_types(database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT id, codigo, nombre FROM tipos_parqueaderos WHERE activo = 1 ORDER BY nombre"
        ).fetchall()
    return [dict(row) for row in rows]


def get_parking(parking_id: int, database_path: str | Path | None = None) -> dict:
    with open_database(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM parqueaderos WHERE id = ?", (parking_id,)
        ).fetchone()
    if row is None:
        raise ValueError("El parqueadero seleccionado ya no existe.")
    return dict(row)


def save_parking(
    *, parking_id: int | None, code: str, level: str, zone: str, location: str,
    type_id: int, width: str, length: str, max_height: str, restrictions: str,
    observations: str, state: str, accessible: bool = False,
    database_path: str | Path | None = None,
) -> int:
    code = " ".join(code.strip().split()).upper()
    if not code:
        raise ValueError("Ingrese el código del parqueadero.")
    if state not in PARKING_STATES:
        raise ValueError("Seleccione un estado válido para el parqueadero.")
    width_value = _dimension(width, "ancho")
    length_value = _dimension(length, "largo")
    height_value = _dimension(max_height, "altura máxima")
    values = (
        code, level.strip(), zone.strip(), location.strip(), type_id, int(accessible), width_value,
        length_value, height_value, restrictions.strip(), observations.strip(), state,
    )
    try:
        with open_database(database_path) as connection:
            pending_draw = connection.execute(
                "SELECT 1 FROM ciclos_sorteo c JOIN sorteos s ON s.ciclo_id=c.id "
                "WHERE c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1"
            ).fetchone()
            if pending_draw:
                raise ValueError("El inventario está congelado mientras un sorteo del ciclo esté en revisión.")
            if parking_id is None:
                cursor = connection.execute(
                    "INSERT INTO parqueaderos (codigo, nivel, zona, ubicacion, tipo_parqueadero_id, "
                    "es_accesible, ancho_m, largo_m, altura_max_m, restricciones, observaciones, estado) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values,
                )
                new_id = int(cursor.lastrowid)
                record_audit(
                    connection, action="CREAR_PARQUEADERO", entity="PARQUEADERO", entity_id=new_id,
                    after={"codigo": code, "tipo_parqueadero_id": type_id,
                           "es_accesible": accessible, "estado": state},
                )
                return new_id
            old = connection.execute(
                "SELECT codigo, tipo_parqueadero_id, es_accesible, estado, nivel, zona, ubicacion, ancho_m, largo_m, altura_max_m "
                "FROM parqueaderos WHERE id=?", (parking_id,)
            ).fetchone()
            cursor = connection.execute(
                "UPDATE parqueaderos SET codigo=?, nivel=?, zona=?, ubicacion=?, tipo_parqueadero_id=?, es_accesible=?, "
                "ancho_m=?, largo_m=?, altura_max_m=?, restricciones=?, observaciones=?, estado=?, "
                "actualizado_en=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?",
                (*values, parking_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("El parqueadero seleccionado ya no existe.")
            record_audit(
                connection, action="ACTUALIZAR_PARQUEADERO", entity="PARQUEADERO", entity_id=parking_id,
                before=dict(old) if old else None,
                after={"codigo": code, "tipo_parqueadero_id": type_id, "es_accesible": accessible, "estado": state,
                       "nivel": level.strip(), "zona": zone.strip(), "ubicacion": location.strip(),
                       "ancho_m": width_value, "largo_m": length_value, "altura_max_m": height_value},
            )
            return parking_id
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError(f"El código de parqueadero {code} ya está registrado.") from exc
        raise


def preview_parking_csv(
    csv_path: str | Path, database_path: str | Path | None = None
) -> list[ParkingImportRow]:
    """Valida parqueaderos desde CSV sin modificar el inventario."""
    aliases = {
        "number": {"noparqueadero", "numeroparqueadero", "numero"},
        "kind": {"parqueadero", "tipo", "tipoparqueadero"},
        "zone": {"zona"},
        "observation": {"observacion", "observaciones"},
        "size": {"tamano", "tamano"},
    }
    source = Path(csv_path)
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fields = {_fold(field): field for field in (reader.fieldnames or [])}
            source_fields = {
                key: next((fields[alias] for alias in options if alias in fields), None)
                for key, options in aliases.items()
            }
            if any(source_fields[key] is None for key in ("number", "kind", "zone")):
                raise ValueError(
                    "El CSV debe incluir las columnas No. Parqueadero,Parqueadero,Zona."
                )
            with open_database(database_path) as connection:
                type_by_code = {
                    row["codigo"]: dict(row)
                    for row in connection.execute(
                        "SELECT id, codigo, nombre FROM tipos_parqueaderos WHERE activo=1"
                    )
                }
                existing_codes = {
                    row[0].casefold()
                    for row in connection.execute("SELECT codigo FROM parqueaderos")
                }
            seen_codes: set[str] = set()
            results: list[ParkingImportRow] = []
            for line, record in enumerate(reader, start=2):
                number = (record.get(source_fields["number"]) or "").strip()
                kind = (record.get(source_fields["kind"]) or "").strip()
                zone = (record.get(source_fields["zone"]) or "").strip()
                observation = (record.get(source_fields["observation"]) or "").strip() if source_fields["observation"] else ""
                size = (record.get(source_fields["size"]) or "").strip() if source_fields["size"] else ""
                issues: list[str] = []
                normalized_kind = _fold(kind)
                if normalized_kind in {"vehiculo", "carro", "automovil", "auto"}:
                    kind_key = "vehiculo"
                    parking_prefix = "VEH"
                    size_key = _fold(size)
                    if size_key in {"pequeno", "pequena", "promedio", "mediano", "mediana"}:
                        type_code = "AUTO_PROMEDIO"
                    elif size_key in {"grande", "grandes"}:
                        type_code = "VEHICULO_GRANDE"
                    else:
                        type_code = ""
                        issues.append("Indique tamaño pequeño/promedio o grande para este vehículo.")
                elif normalized_kind in {"moto", "motocicleta"}:
                    kind_key = "moto"
                    parking_prefix = "MOTO"
                    size_key = _fold(size)
                    if size_key in {"pequeno", "pequena", "promedio", "mediano", "mediana"}:
                        type_code = "MOTO_PROMEDIO"
                    elif size_key in {"grande", "grandes"}:
                        type_code = "MOTO_GRANDE"
                    else:
                        type_code = ""
                        issues.append("Indique tamaño pequeño/promedio o grande para esta moto.")
                elif normalized_kind in {"motoelectrica", "motocicletaelectrica"}:
                    kind_key = "moto_electrica"
                    parking_prefix = "MOTOE"
                    type_code = "MOTO_ELECTRICA"
                else:
                    kind_key = ""
                    parking_prefix = ""
                    type_code = ""
                    issues.append("El tipo debe ser Vehiculo, Moto o Moto electrica.")
                number_code = ""
                if not number.isdigit() or int(number or "0") < 1:
                    issues.append("No. Parqueadero debe ser un número entero positivo.")
                else:
                    number_code = f"{int(number):03d}"
                if not zone:
                    issues.append("La zona es obligatoria.")
                zone_code = "".join(char for char in _fold(zone) if char.isalnum()).upper()
                code = f"{zone_code}-{parking_prefix}-{number_code}" if zone_code and parking_prefix and number_code else ""
                if code and code.casefold() in existing_codes:
                    issues.append(f"El código {code} ya existe en el inventario.")
                if code and code.casefold() in seen_codes:
                    issues.append(f"El código {code} está duplicado en el archivo.")
                if code:
                    seen_codes.add(code.casefold())
                parking_type = type_by_code.get(type_code)
                if type_code and parking_type is None:
                    issues.append(f"No está disponible el tipo de parqueadero {type_code}.")
                accessible = "discapac" in _fold(observation) or "accesible" in _fold(observation)
                results.append(ParkingImportRow(
                    line=line, number=number, kind=kind_key or kind, zone=zone,
                    observation=observation, size=size, code=code,
                    type_name=parking_type["nombre"] if parking_type else type_code,
                    type_id=parking_type["id"] if parking_type else None,
                    accessible=accessible, issue=" ".join(issues),
                ))
            return results
    except UnicodeDecodeError as exc:
        raise ValueError("No se pudo leer el archivo. Guárdelo como CSV UTF-8.") from exc
    except OSError as exc:
        raise ValueError(f"No se pudo abrir el archivo CSV: {exc}") from exc


def import_valid_parking(
    rows: list[ParkingImportRow], database_path: str | Path | None = None
) -> int:
    """Inserta las filas válidas de una vista previa en una sola transacción."""
    valid = [row for row in rows if row.valid and row.type_id is not None]
    if not valid:
        return 0
    try:
        with open_database(database_path) as connection:
            pending_draw = connection.execute(
                "SELECT 1 FROM ciclos_sorteo c JOIN sorteos s ON s.ciclo_id=c.id "
                "WHERE c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1"
            ).fetchone()
            if pending_draw:
                raise ValueError("El inventario está congelado mientras un sorteo del ciclo está en revisión.")
            existing_codes = {
                row[0].casefold() for row in connection.execute("SELECT codigo FROM parqueaderos")
            }
            seen_codes: set[str] = set()
            valid_type_ids = {
                row[0] for row in connection.execute("SELECT id FROM tipos_parqueaderos WHERE activo=1")
            }
            for row in valid:
                if row.code.casefold() in existing_codes or row.code.casefold() in seen_codes:
                    raise ValueError(f"El código {row.code} se registró después de la vista previa. Revise el CSV.")
                if row.type_id not in valid_type_ids:
                    raise ValueError("Un tipo de parqueadero cambió después de la vista previa. Revise el CSV.")
                seen_codes.add(row.code.casefold())
            for row in valid:
                cursor = connection.execute(
                    "INSERT INTO parqueaderos (codigo, nivel, zona, ubicacion, tipo_parqueadero_id, "
                    "es_accesible, observaciones, estado) VALUES (?, '', ?, ?, ?, ?, ?, 'DISPONIBLE')",
                    (row.code, row.zone, row.number, row.type_id, int(row.accessible), row.observation),
                )
                record_audit(
                    connection, action="IMPORTAR_PARQUEADERO", entity="PARQUEADERO",
                    entity_id=int(cursor.lastrowid),
                    after={"codigo": row.code, "tipo": row.type_name, "zona": row.zone,
                           "es_accesible": row.accessible, "observaciones": row.observation},
                    detail=f"Parqueadero importado desde CSV (fila {row.line}).",
                )
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError("Hay códigos repetidos en el inventario. Corrija el archivo y vuelva a importarlo.") from exc
        raise
    return len(valid)


def write_parking_import_error_report(csv_path: str | Path, rows: list[ParkingImportRow]) -> Path:
    destination = Path(csv_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("linea", "No. Parqueadero", "Parqueadero", "Zona", "Observacion", "Tamano", "error"))
        writer.writerows(
            (row.line, row.number, row.kind, row.zone, row.observation, row.size, row.issue)
            for row in rows if not row.valid
        )
    return destination


def delete_parkings(
    parking_ids: list[int], database_path: str | Path | None = None,
) -> tuple[int, list[tuple[int, str]]]:
    """Elimina en una transacción los parqueaderos no protegidos por el historial."""
    deleted = 0
    blocked: list[tuple[int, str]] = []
    with open_database(database_path) as connection:
        pending_draw = connection.execute(
            "SELECT 1 FROM ciclos_sorteo c JOIN sorteos s ON s.ciclo_id = c.id "
            "WHERE c.estado NOT IN ('CERRADO', 'CANCELADO') LIMIT 1"
        ).fetchone()
        if pending_draw:
            reason = "El inventario está congelado mientras un sorteo está en revisión."
            return 0, [(parking_id, reason) for parking_id in dict.fromkeys(parking_ids)]
        for parking_id in dict.fromkeys(parking_ids):
            row = connection.execute(
                "SELECT codigo, tipo_parqueadero_id, nivel, zona, ubicacion, estado, observaciones "
                "FROM parqueaderos WHERE id = ?", (parking_id,)
            ).fetchone()
            if row is None:
                blocked.append((parking_id, "El parqueadero seleccionado ya no existe."))
                continue
            try:
                connection.execute("DELETE FROM parqueaderos WHERE id = ?", (parking_id,))
            except sqlite3.IntegrityError as exc:
                if "FOREIGN KEY constraint failed" in str(exc):
                    blocked.append((
                        parking_id,
                        "No se puede eliminar este parqueadero porque está ligado a resultados o asignaciones históricas. "
                        "Puede inhabilitarlo para conservar el historial.",
                    ))
                    continue
                raise
            record_audit(
                connection, action="ELIMINAR_PARQUEADERO", entity="PARQUEADERO", entity_id=parking_id,
                before=dict(row), detail="Parqueadero eliminado del inventario.",
            )
            deleted += 1
    return deleted, blocked


def delete_parking(parking_id: int, database_path: str | Path | None = None) -> None:
    """Elimina un parqueadero y conserva la interfaz de borrado individual."""
    deleted, blocked = delete_parkings([parking_id], database_path)
    if not deleted and blocked:
        raise ValueError(blocked[0][1])


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.strip()).encode("ascii", "ignore").decode("ascii")
    return "".join(character for character in normalized.casefold() if character.isalnum())


def _dimension(raw_value: str, label: str) -> float | None:
    value = raw_value.strip().replace(",", ".")
    if not value:
        return None
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"La dimensión {label} debe ser numérica.") from exc
    if parsed <= 0:
        raise ValueError(f"La dimensión {label} debe ser mayor que cero.")
    return parsed
