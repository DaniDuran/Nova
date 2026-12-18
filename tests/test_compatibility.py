"""Pruebas de la matriz editable y del chequeo preventivo de espacios."""

import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database
from nova_app.services.compatibility_service import (
    list_compatibility_matrix,
    set_compatibility,
    validate_cycle_compatibility,
)
from nova_app.services.cycle_service import create_cycle
from nova_app.services.parking_service import list_parking_types, save_parking
from nova_app.services.participants_service import set_participation
from nova_app.services.units_service import create_unit
from nova_app.services.vehicles_service import list_vehicle_types, save_vehicle


class CompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "compat.sqlite3"
        initialize_database(self.database_path)
        self.cycle_id = create_cycle("Compatibilidad", database_path=self.database_path)
        unit_id = create_unit("1", "101", database_path=self.database_path)
        set_participation(self.cycle_id, [unit_id], True, database_path=self.database_path)
        vehicle_type = next(item for item in list_vehicle_types(self.database_path) if item["codigo"] == "MOTO_PROMEDIO")
        save_vehicle(
            vehicle_id=None, cycle_id=self.cycle_id, unit_id=unit_id, type_id=vehicle_type["id"],
            plate="MOT123", database_path=self.database_path,
        )
        parking_type = next(item for item in list_parking_types(self.database_path) if item["codigo"] == "MOTO_PROMEDIO")
        self.parking_type_id = parking_type["id"]
        save_parking(
            parking_id=None, code="M-01", level="S1", zone="A", location="A1",
            type_id=parking_type["id"], width="1.2", length="2.3", max_height="",
            restrictions="", observations="", state="DISPONIBLE", database_path=self.database_path,
        )
        self.vehicle_type_id = vehicle_type["id"]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_matrix_starts_closed_and_can_enable_a_pair(self) -> None:
        vehicles, parking = list_compatibility_matrix(self.database_path)
        self.assertEqual((len(vehicles), len(parking)), (5, 7))
        self.assertFalse(vehicles[0]["compatibilities"][self.parking_type_id])
        set_compatibility(self.vehicle_type_id, self.parking_type_id, True, self.database_path)
        vehicles, _ = list_compatibility_matrix(self.database_path)
        motorcycle = next(item for item in vehicles if item["id"] == self.vehicle_type_id)
        self.assertTrue(motorcycle["compatibilities"][self.parking_type_id])

    def test_validation_reports_only_vehicles_without_a_compatible_available_space(self) -> None:
        report = validate_cycle_compatibility(self.cycle_id, self.database_path)
        self.assertEqual(report["participating_vehicles"], 1)
        self.assertEqual(len(report["vehicles_without_available_space"]), 1)
        set_compatibility(self.vehicle_type_id, self.parking_type_id, True, self.database_path)
        report = validate_cycle_compatibility(self.cycle_id, self.database_path)
        self.assertEqual(report["vehicles_without_available_space"], [])

    def test_matrix_cannot_change_during_an_open_draw(self) -> None:
        with open_database(self.database_path) as connection:
            connection.execute(
                "INSERT INTO sorteos (uuid, ciclo_id, numero_simulacion, semilla_aleatoria, "
                "version_algoritmo, version_reglas, hash_entradas, instantanea_entradas) "
                "VALUES ('compat-run', ?, 1, '7', 'test', '1', 'hash', '{}')", (self.cycle_id,)
            )
        with self.assertRaisesRegex(ValueError, "sorteo en curso"):
            set_compatibility(self.vehicle_type_id, self.parking_type_id, True, self.database_path)


if __name__ == "__main__":
    unittest.main()
