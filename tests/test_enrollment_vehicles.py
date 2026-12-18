"""Pruebas de ciclos, inscripción y vehículos asociados."""

import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database
from nova_app.services.cycle_service import create_cycle
from nova_app.services.participants_service import (
    import_participants,
    list_participants,
    preview_participants_csv,
    set_disability_priority,
    set_participation,
)
from nova_app.services.units_service import create_unit
from nova_app.services.vehicles_service import (
    import_valid_vehicles,
    list_vehicles,
    preview_vehicles_csv,
    save_vehicle,
)


class EnrollmentAndVehicleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "test_nova.sqlite3"
        initialize_database(self.database_path)
        self.cycle_id = create_cycle(
            "Prueba anual", "2026-01-01", "2026-01-15", database_path=self.database_path
        )
        self.unit_1 = create_unit("1", "101", database_path=self.database_path)
        self.unit_2 = create_unit("1", "102", database_path=self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_cycle_dates_must_be_valid_and_ordered(self) -> None:
        with self.assertRaisesRegex(ValueError, "anterior"):
            create_cycle("Incorrecto", "2026-02-01", "2026-01-01", database_path=self.database_path)
        with self.assertRaisesRegex(ValueError, "AAAA-MM-DD"):
            create_cycle("Incorrecto", "01/01/2026", database_path=self.database_path)

    def test_csv_inscription_validates_unit_and_duplicate_rows(self) -> None:
        csv_path = self.root / "participantes.csv"
        csv_path.write_text(
            "torre,apartamento,participa,discapacidad\n1,101,SI,NO\n1,102,SI,SI\n"
            "1,102,NO,NO\n9,999,SI,NO\n1,101,QUIZAS,NO\n",
            encoding="utf-8-sig",
        )
        preview = preview_participants_csv(csv_path, self.cycle_id, self.database_path)
        self.assertTrue(preview[0].valid)
        self.assertTrue(preview[1].valid)
        self.assertIn("duplicada", preview[2].issue)
        self.assertIn("no existe", preview[3].issue)
        self.assertIn("SI o NO", preview[4].issue)
        self.assertEqual(import_participants(self.cycle_id, preview, self.database_path), 2)
        rows = list_participants(self.cycle_id, database_path=self.database_path)
        self.assertEqual(sum(row["participa"] for row in rows), 2)
        self.assertEqual(sum(row["prioridad_discapacidad"] for row in rows), 1)

    def test_inactive_unit_cannot_be_enrolled_or_given_priority(self) -> None:
        with open_database(self.database_path) as connection:
            connection.execute("UPDATE unidades_residenciales SET estado='INACTIVA' WHERE id=?", (self.unit_1,))
        with self.assertRaisesRegex(ValueError, "inactivas"):
            set_participation(self.cycle_id, [self.unit_1], True, database_path=self.database_path)
        set_participation(self.cycle_id, [self.unit_1], False, database_path=self.database_path)
        with self.assertRaisesRegex(ValueError, "activas inscritas"):
            set_disability_priority(self.cycle_id, [self.unit_1], True, database_path=self.database_path)

    def test_vehicle_requires_participating_active_unit_and_unique_plate(self) -> None:
        set_participation(self.cycle_id, [self.unit_1], True, database_path=self.database_path)
        types = {row["codigo"]: row["id"] for row in self._vehicle_types()}
        save_vehicle(
            vehicle_id=None, cycle_id=self.cycle_id, unit_id=self.unit_1,
            type_id=types["MOTO_PROMEDIO"], plate="abc123", database_path=self.database_path,
        )
        self.assertEqual(len(list_vehicles(self.cycle_id, database_path=self.database_path)), 1)
        with self.assertRaisesRegex(ValueError, "ya está registrada"):
            save_vehicle(
                vehicle_id=None, cycle_id=self.cycle_id, unit_id=self.unit_1,
                type_id=types["MOTO_PROMEDIO"], plate="ABC123", database_path=self.database_path,
            )
        with self.assertRaisesRegex(ValueError, "unidad activa"):
            save_vehicle(
                vehicle_id=None, cycle_id=self.cycle_id, unit_id=self.unit_2,
                type_id=types["MOTO_PROMEDIO"], plate="XYZ987", database_path=self.database_path,
            )

    def test_vehicle_csv_preview_and_import(self) -> None:
        set_participation(self.cycle_id, [self.unit_1, self.unit_2], True, database_path=self.database_path)
        csv_path = self.root / "vehiculos.csv"
        csv_path.write_text(
            "torre,apartamento,placa,tipo_vehiculo,marca,modelo\n"
            "1,101,AAA111,MOTO_PROMEDIO,Honda,CB\n"
            "1,102,BBB222,Automóvil promedio,Toyota,Corolla\n"
            "1,102,BBB222,Automóvil promedio,Toyota,Corolla\n"
            "1,102,CCC333,TIPO_INVALIDO,X,Y\n",
            encoding="utf-8-sig",
        )
        preview = preview_vehicles_csv(csv_path, self.cycle_id, self.database_path)
        self.assertTrue(preview[0].valid)
        self.assertTrue(preview[1].valid)
        self.assertIn("duplicada", preview[2].issue)
        self.assertIn("catálogo", preview[3].issue)
        self.assertEqual(import_valid_vehicles(self.cycle_id, preview, self.database_path), 2)
        self.assertEqual(len(list_vehicles(self.cycle_id, database_path=self.database_path)), 2)

    def test_participant_and_vehicle_data_freeze_after_draw_starts(self) -> None:
        set_participation(self.cycle_id, [self.unit_1], True, database_path=self.database_path)
        with open_database(self.database_path) as connection:
            connection.execute(
                "INSERT INTO sorteos (uuid, ciclo_id, numero_simulacion, semilla_aleatoria, "
                "version_algoritmo, version_reglas, hash_entradas, instantanea_entradas) "
                "VALUES ('test-run', ?, 1, '1', 'test', '1', 'hash', '{}')", (self.cycle_id,)
            )
        with self.assertRaisesRegex(ValueError, "congelados"):
            set_participation(self.cycle_id, [self.unit_1], False, database_path=self.database_path)

    def _vehicle_types(self) -> list[dict]:
        with open_database(self.database_path) as connection:
            return [dict(row) for row in connection.execute("SELECT id, codigo FROM tipos_vehiculos")]


if __name__ == "__main__":
    unittest.main()
