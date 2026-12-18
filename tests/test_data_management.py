"""Pruebas de registro de unidades y parqueaderos de la Entrega 2."""

import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database
from nova_app.services.parking_service import list_parking, list_parking_types, save_parking
from nova_app.services.units_service import (
    create_unit,
    import_valid_units,
    list_units,
    preview_units_csv,
)


class DataManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "test_nova.sqlite3"
        initialize_database(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_manual_unit_registration_normalizes_and_rejects_duplicates(self) -> None:
        create_unit(" torre  1 ", " apt 101 ", database_path=self.database_path)
        self.assertEqual(len(list_units(database_path=self.database_path)), 1)
        with self.assertRaisesRegex(ValueError, "ya está registrada"):
            create_unit("TORRE 1", "APT 101", database_path=self.database_path)

    def test_csv_preview_flags_existing_and_file_duplicates_then_imports_valid_rows(self) -> None:
        create_unit("1", "101", database_path=self.database_path)
        csv_path = self.root / "unidades.csv"
        csv_path.write_text(
            "torre,apartamento\n1,101\n2,201\n2,201\n,302\n",
            encoding="utf-8-sig",
        )
        preview = preview_units_csv(csv_path, database_path=self.database_path)
        self.assertEqual(len(preview), 4)
        self.assertTrue(preview[1].valid)
        self.assertIn("ya existe", preview[0].issue)
        self.assertIn("duplicada", preview[2].issue)
        self.assertIn("obligatorios", preview[3].issue)
        imported = import_valid_units(preview, database_path=self.database_path)
        self.assertEqual(imported, 1)
        self.assertEqual(len(list_units(database_path=self.database_path)), 2)

    def test_csv_requires_expected_headers(self) -> None:
        csv_path = self.root / "incorrecto.csv"
        csv_path.write_text("bloque,unidad\n1,101\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "torre,apartamento"):
            preview_units_csv(csv_path, database_path=self.database_path)

    def test_bulk_import_accepts_1970_residential_units(self) -> None:
        csv_path = self.root / "unidades_1970.csv"
        rows = ["torre,apartamento"]
        rows.extend(
            f"{tower},{apartment}"
            for tower in range(1, 11)
            for apartment in range(1, 198)
        )
        csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

        preview = preview_units_csv(csv_path, database_path=self.database_path)
        self.assertEqual(len(preview), 1970)
        self.assertTrue(all(row.valid for row in preview))
        self.assertEqual(import_valid_units(preview, database_path=self.database_path), 1970)
        self.assertEqual(len(list_units(database_path=self.database_path)), 1970)

    def test_parking_registration_validates_dimensions_and_duplicate_codes(self) -> None:
        parking_type = list_parking_types(self.database_path)[0]["id"]
        args = dict(
            parking_id=None, code="  a-01 ", level="S1", zone="Norte", location="Fila A",
            type_id=parking_type, width="2,40", length="4.80", max_height="2.1",
            restrictions="", observations="", state="DISPONIBLE", database_path=self.database_path,
        )
        save_parking(**args)
        self.assertEqual(len(list_parking(database_path=self.database_path)), 1)
        with self.assertRaisesRegex(ValueError, "mayor que cero"):
            save_parking(**{**args, "code": "A-02", "width": "0"})
        with self.assertRaisesRegex(ValueError, "ya está registrado"):
            save_parking(**args)


if __name__ == "__main__":
    unittest.main()
