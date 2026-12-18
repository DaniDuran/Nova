"""Pruebas de configuración de prioridades y límites del sorteo."""

import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database
from nova_app.services.settings_service import load_draw_settings, save_draw_settings


class DrawSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "settings.sqlite3"
        initialize_database(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_administrator_can_configure_quota_and_priority_policy(self) -> None:
        parking_codes = ["ACCESIBLE", "MIXTO"]
        vehicle_codes = ["AUTO_PROMEDIO", "VEHICULO_GRANDE"]
        save_draw_settings(
            max_per_unit="2", priority_parking_codes=parking_codes,
            priority_vehicle_codes=vehicle_codes, priority_rule="SOLO_PRIORITARIOS",
            priority_treatment="mantener_reservados", actor="admin",
            database_path=self.database_path,
        )
        settings = load_draw_settings(self.database_path)
        self.assertEqual(settings["max_per_unit"], "2")
        self.assertEqual(settings["priority_parking_codes"], parking_codes)
        self.assertEqual(settings["priority_vehicle_codes"], vehicle_codes)
        self.assertEqual(settings["priority_rule"], "SOLO_PRIORITARIOS")
        self.assertEqual(settings["priority_treatment"], "mantener_reservados")
        self.assertEqual(settings["rule_version"], 2)
        with open_database(self.database_path) as connection:
            rules = connection.execute(
                "SELECT version, activa FROM reglas_asignacion ORDER BY version"
            ).fetchall()
        self.assertEqual([(row["version"], row["activa"]) for row in rules], [(1, 0), (2, 1)])

    def test_invalid_policy_values_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "máximo por unidad"):
            save_draw_settings(
                max_per_unit="-1", priority_parking_codes=[], priority_vehicle_codes=[],
                priority_rule="PREFERIR_PRIORITARIOS", priority_treatment="liberar_en_fase_general",
                actor="admin", database_path=self.database_path,
            )
        with self.assertRaisesRegex(ValueError, "regla de prioridad"):
            save_draw_settings(
                max_per_unit="1", priority_parking_codes=[], priority_vehicle_codes=[],
                priority_rule="ARBITRARIA", priority_treatment="liberar_en_fase_general",
                actor="admin", database_path=self.database_path,
            )


if __name__ == "__main__":
    unittest.main()
