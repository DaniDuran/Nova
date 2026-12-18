"""Copias y restauración local de SQLite usando su API consistente de respaldo."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sqlite3
import uuid

from nova_app.database.connection import (
    SCHEMA_VERSION,
    create_backup,
    get_database_path,
    initialize_database,
    open_database,
)
from nova_app.services.audit_service import record_audit


def create_manual_backup(
    destination: str | Path, database_path: str | Path | None = None,
    actor: str = "Operador local",
) -> Path:
    source = Path(database_path) if database_path else get_database_path()
    target = Path(destination)
    if source.resolve() == target.resolve():
        raise ValueError("La copia debe guardarse en un archivo distinto de la base activa.")
    target = create_backup(destination, database_path)
    digest, size = _hash_file(target)
    with open_database(database_path) as connection:
        connection.execute(
            "INSERT INTO respaldos (ruta, tipo, estado, tamano_bytes, hash_sha256, detalle) "
            "VALUES (?, 'MANUAL', 'COMPLETADO', ?, ?, 'Copia manual de la base SQLite.')",
            (str(target), size, digest),
        )
        record_audit(
            connection, action="CREAR_RESPALDO", entity="RESPALDO", entity_id=target.name,
            actor=actor, after={"ruta": str(target), "tamano_bytes": size, "sha256": digest},
        )
    return target


def restore_backup(
    source_path: str | Path, database_path: str | Path | None = None,
    actor: str = "Administrador",
) -> Path:
    source = Path(source_path).resolve()
    target = Path(database_path) if database_path else get_database_path()
    target = target.resolve()
    if not source.is_file():
        raise ValueError("No se encontró el archivo de copia de seguridad.")
    if source == target.resolve():
        raise ValueError("Seleccione una copia distinta de la base actualmente abierta.")
    _validate_database(source)

    safety_path = target.parent / "backups" / f"previo_restauracion_{uuid.uuid4().hex}.sqlite3"
    create_backup(safety_path, target)
    safety_hash, safety_size = _hash_file(safety_path)

    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.restore")
    try:
        source_connection = sqlite3.connect(str(source))
        temporary_connection = sqlite3.connect(str(temporary))
        try:
            source_connection.backup(temporary_connection)
            temporary_connection.commit()
        finally:
            temporary_connection.close()
            source_connection.close()
        _validate_database(temporary)
        with open_database(target) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(target) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        os.replace(temporary, target)
        initialize_database(target)
        with open_database(target) as connection:
            connection.execute(
                "INSERT INTO respaldos (ruta, tipo, estado, tamano_bytes, hash_sha256, detalle) "
                "VALUES (?, 'MANUAL', 'COMPLETADO', ?, ?, 'Copia automática previa a restauración.')",
                (str(safety_path), safety_size, safety_hash),
            )
            record_audit(
                connection, action="RESTAURAR_RESPALDO", entity="BASE_DATOS", entity_id=target.name,
                actor=actor, after={"origen": str(source), "respaldo_previo": str(safety_path)},
                detail="Base local restaurada desde una copia validada.",
            )
    finally:
        if temporary.exists():
            temporary.unlink()
    return safety_path


def list_backups(database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT id, ruta, tipo, estado, tamano_bytes, hash_sha256, creado_en, detalle "
            "FROM respaldos ORDER BY id DESC LIMIT 200"
        ).fetchall()
    return [dict(row) for row in rows]


def _validate_database(path: Path) -> None:
    try:
        connection = sqlite3.connect(str(path))
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise ValueError(f"La copia no supera integrity_check: {integrity}")
            foreign_key_error = connection.execute("PRAGMA foreign_key_check").fetchone()
            if foreign_key_error:
                raise ValueError("La copia contiene relaciones foráneas inválidas.")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version < 1 or version > SCHEMA_VERSION:
                raise ValueError("La versión del esquema de esta copia no es compatible con esta aplicación.")
        finally:
            connection.close()
    except sqlite3.DatabaseError as exc:
        raise ValueError("El archivo seleccionado no es una base SQLite válida.") from exc


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            digest.update(block)
    return digest.hexdigest(), size
