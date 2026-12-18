"""Pruebas de creación e integridad del esquema base."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database


class DatabaseFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test_nova.sqlite3"
        initialize_database(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_initialization_is_idempotent_and_seeds_catalogs(self) -> None:
        initialize_database(self.database_path)
        with open_database(self.database_path) as connection:
            vehicle_types = connection.execute("SELECT COUNT(*) FROM tipos_vehiculos").fetchone()[0]
            parking_types = connection.execute("SELECT COUNT(*) FROM tipos_parqueaderos").fetchone()[0]
            max_per_unit = connection.execute(
                "SELECT valor FROM configuracion_sorteo WHERE clave = 'max_asignaciones_por_unidad'"
            ).fetchone()[0]
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(vehicle_types, 5)
        self.assertEqual(parking_types, 7)
        self.assertEqual(max_per_unit, "1")
        self.assertEqual(version, 2)

    def test_unit_tower_and_apartment_pair_must_be_unique(self) -> None:
        with open_database(self.database_path) as connection:
            connection.execute(
                "INSERT INTO unidades_residenciales (torre, apartamento) VALUES ('A', '101')"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO unidades_residenciales (torre, apartamento) VALUES ('A', '101')"
                )

    def test_vehicle_cannot_reference_a_missing_unit(self) -> None:
        with open_database(self.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO vehiculos (unidad_id, tipo_vehiculo_id, placa) VALUES (999, 1, 'ABC123')"
                )

    def test_plate_is_unique_without_case_sensitivity(self) -> None:
        with open_database(self.database_path) as connection:
            connection.execute(
                "INSERT INTO unidades_residenciales (torre, apartamento) VALUES ('A', '101')"
            )
            connection.execute(
                "INSERT INTO unidades_residenciales (torre, apartamento) VALUES ('A', '102')"
            )
            connection.execute(
                "INSERT INTO vehiculos (unidad_id, tipo_vehiculo_id, placa) VALUES (1, 1, 'abc123')"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO vehiculos (unidad_id, tipo_vehiculo_id, placa) VALUES (2, 1, 'ABC123')"
                )

    def test_parking_dimensions_must_be_positive(self) -> None:
        with open_database(self.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO parqueaderos (codigo, tipo_parqueadero_id, ancho_m) "
                    "VALUES ('P-01', 1, 0)"
                )

    def test_foreign_keys_are_enabled_for_every_connection(self) -> None:
        with open_database(self.database_path) as connection:
            enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(enabled, 1)


if __name__ == "__main__":
    unittest.main()
