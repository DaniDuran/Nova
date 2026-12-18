"""Pruebas de reportes, exportaciones offline y consulta de auditoría."""

import csv
import tempfile
import unittest
import zipfile
from pathlib import Path

from nova_app.database.connection import initialize_database
from nova_app.services.audit_service import list_audit
from nova_app.services.cycle_service import create_cycle
from nova_app.services.report_service import export_report, load_report
from nova_app.services.units_service import create_unit


class ReportingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "reports.sqlite3"
        initialize_database(self.database_path)
        self.unit_id = create_unit("Torre A", "101", database_path=self.database_path)
        self.cycle_id = create_cycle("Ciclo de reportes", database_path=self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_unit_report_exports_to_csv_xlsx_and_pdf_without_dependencies(self) -> None:
        report = load_report("unidades", database_path=self.database_path)
        csv_path = export_report(report, self.root / "units.csv", "csv")
        xlsx_path = export_report(report, self.root / "units.xlsx", "xlsx")
        pdf_path = export_report(report, self.root / "units.pdf", "pdf")
        with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
            csv_rows = list(csv.reader(stream))
        self.assertEqual(csv_rows[1][0:2], ["TORRE A", "101"])
        with zipfile.ZipFile(xlsx_path) as archive:
            self.assertIn("xl/worksheets/sheet1.xml", archive.namelist())
            worksheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn("TORRE A", worksheet)
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-1.4"))

    def test_general_report_and_audit_show_local_activity(self) -> None:
        report = load_report("general", self.cycle_id, self.database_path)
        values = {row[0]: row[1] for row in report["rows"]}
        self.assertEqual(values["Unidades registradas"], 1)
        self.assertEqual(values["Unidades participantes"], 0)
        activities = list_audit(database_path=self.database_path)
        self.assertGreaterEqual(len(activities), 2)
        self.assertEqual(activities[0]["accion"], "CREAR_CICLO")


if __name__ == "__main__":
    unittest.main()
