"""Conexiones y preparación de la base de datos SQLite local."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 3
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
MIGRATIONS_PATH = Path(__file__).with_name("migrations")
DATABASE_FILENAME = "nova_app.sqlite3"


def get_data_directory() -> Path:
    """Devuelve una carpeta persistente, separada del ejecutable."""
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        root = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    else:
        data_home = os.environ.get("XDG_DATA_HOME")
        root = Path(data_home) if data_home else Path.home() / ".local" / "share"
    return root / "NOVA-app"


def get_database_path() -> Path:
    return get_data_directory() / "data" / DATABASE_FILENAME


def get_connection(database_path: str | Path | None = None) -> sqlite3.Connection:
    """Abre una conexión con integridad referencial y espera breve ante bloqueos."""
    path = str(database_path or get_database_path())
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    if path != ":memory:":
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
    return connection


@contextmanager
def open_database(database_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Cierra la conexión al terminar y confirma o revierte la transacción."""
    connection = get_connection(database_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(database_path: str | Path | None = None) -> Path:
    """Crea el esquema base y los catálogos iniciales de forma idempotente."""
    path = Path(database_path) if database_path else get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with open_database(path) as connection:
        current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if current_version > SCHEMA_VERSION:
            raise ValueError("La base de datos pertenece a una versi\u00f3n posterior de NOVA-app.")
        connection.executescript(schema)
        if current_version < 1:
            _record_schema_version(connection, 1)
        if current_version < 2:
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(parqueaderos)")}
            if "es_accesible" not in columns:
                migration = MIGRATIONS_PATH / "002_parqueaderos_accesibles.sql"
                connection.executescript(migration.read_text(encoding="utf-8"))
            _record_schema_version(connection, 2)
        if current_version < 3:
            connection.commit()
            connection.execute("PRAGMA foreign_keys = OFF")
            try:
                connection.execute("BEGIN IMMEDIATE")
                participation_columns = {
                    row["name"] for row in connection.execute("PRAGMA table_info(participaciones_ciclo)")
                }
                if "tipo_residente" not in participation_columns:
                    connection.execute(
                        "ALTER TABLE participaciones_ciclo ADD COLUMN tipo_residente TEXT NOT NULL "
                        "DEFAULT 'PROPIETARIO' CHECK (tipo_residente IN ('PROPIETARIO', 'ARRENDATARIO'))"
                    )
                rule_columns = {
                    row["name"] for row in connection.execute("PRAGMA table_info(reglas_asignacion)")
                }
                if "porcentaje_propietarios" not in rule_columns:
                    connection.execute(
                        "ALTER TABLE reglas_asignacion ADD COLUMN porcentaje_propietarios INTEGER NOT NULL "
                        "DEFAULT 70 CHECK (porcentaje_propietarios BETWEEN 0 AND 100)"
                    )
                if "porcentaje_arrendatarios" not in rule_columns:
                    connection.execute(
                        "ALTER TABLE reglas_asignacion ADD COLUMN porcentaje_arrendatarios INTEGER NOT NULL "
                        "DEFAULT 30 CHECK (porcentaje_arrendatarios BETWEEN 0 AND 100)"
                    )
                migration = MIGRATIONS_PATH / "003_tipos_residente_y_fases.sql"
                for statement in migration.read_text(encoding="utf-8").split(";"):
                    if statement.strip():
                        connection.execute(statement)
                violations = connection.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise sqlite3.IntegrityError(
                        "La migración de tipos de residente dejó referencias inconsistentes."
                    )
                _record_schema_version(connection, 3)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        seed_default_catalogs(connection)
    return path


def _record_schema_version(connection: sqlite3.Connection, version: int) -> None:
    connection.execute(
        "INSERT OR IGNORE INTO versiones_esquema (version, aplicada_en) "
        "VALUES (?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))", (version,)
    )


def seed_default_catalogs(connection: sqlite3.Connection) -> None:
    """Asegura los catálogos y reglas básicos requeridos por la aplicación."""
    vehicle_types = (
        ("MOTO_PROMEDIO", "Moto promedio", 1),
        ("MOTO_GRANDE", "Moto grande", 2),
        ("MOTO_ELECTRICA", "Moto eléctrica", 3),
        ("AUTO_PROMEDIO", "Automóvil promedio", 4),
        ("VEHICULO_GRANDE", "Camioneta o automóvil grande", 5),
    )
    parking_types = (
        ("MOTO_PROMEDIO", "Parqueadero para moto promedio"),
        ("MOTO_GRANDE", "Parqueadero para moto grande"),
        ("MOTO_ELECTRICA", "Parqueadero para moto eléctrica"),
        ("AUTO_PROMEDIO", "Parqueadero para automóvil promedio"),
        ("VEHICULO_GRANDE", "Parqueadero para vehículo grande"),
        ("ACCESIBLE", "Parqueadero accesible o prioritario"),
        ("MIXTO", "Parqueadero mixto"),
    )
    connection.executemany(
        "INSERT OR IGNORE INTO tipos_vehiculos (codigo, nombre, orden) VALUES (?, ?, ?)",
        vehicle_types,
    )
    connection.executemany(
        "INSERT OR IGNORE INTO tipos_parqueaderos (codigo, nombre) VALUES (?, ?)",
        parking_types,
    )
    defaults = (
        ("max_asignaciones_por_unidad", "1"),
        ("requiere_aprobacion_humana", "true"),
        ("frecuencia_periodo", "personalizada"),
        ("transicion_fases_segundos", "3"),
        ("tratamiento_cupos_prioritarios_sin_asignar", "liberar_en_fase_general"),
        ("tipos_parqueaderos_prioritarios", '["ACCESIBLE"]'),
        ("tipos_vehiculos_prioritarios", '["MOTO_PROMEDIO", "MOTO_GRANDE", "MOTO_ELECTRICA", "AUTO_PROMEDIO", "VEHICULO_GRANDE"]'),
        ("regla_prioridad", "PREFERIR_PRIORITARIOS"),
        ("renovar_asignaciones_por_ciclo", "true"),
        ("porcentaje_propietarios", "70"),
        ("porcentaje_arrendatarios", "30"),
        ("intervalo_entre_sorteos_segundos", "4"),
        ("ganadores_recientes_limite", "10"),
    )
    connection.executemany(
        "INSERT OR IGNORE INTO configuracion_sorteo (clave, valor) VALUES (?, ?)", defaults
    )
    connection.execute(
        "INSERT OR IGNORE INTO reglas_asignacion "
        "(id, version, nombre, max_asignaciones_por_unidad, regla_prioridad, "
        "tratamiento_cupos_prioritarios, tipos_parqueaderos_prioritarios, tipos_vehiculos_prioritarios, activa) "
        "VALUES (1, 1, 'Configuración predeterminada', 1, 'PREFERIR_PRIORITARIOS', "
        "'liberar_en_fase_general', '[\"ACCESIBLE\"]', "
        "'[\"MOTO_PROMEDIO\",\"MOTO_GRANDE\",\"MOTO_ELECTRICA\",\"AUTO_PROMEDIO\",\"VEHICULO_GRANDE\"]', 1)"
    )


def create_backup(destination: str | Path, database_path: str | Path | None = None) -> Path:
    """Crea una copia consistente usando la API de respaldo propia de SQLite."""
    source_path = Path(database_path) if database_path else get_database_path()
    target_path = Path(destination)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    source = get_connection(source_path)
    target = sqlite3.connect(str(target_path))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return target_path
