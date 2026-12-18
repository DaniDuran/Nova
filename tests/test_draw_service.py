"""Pruebas del sorteo de seis fases, prioridad y ejecución supervisada."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database
from nova_app.services.compatibility_service import set_compatibility
from nova_app.services.cycle_service import close_cycle_registrations, create_cycle
from nova_app.services.draw_service import (
    approve_draw,
    execute_approved_draw,
    get_draw_summary,
    invalidate_draw,
    simulate_cycle,
)
from nova_app.services.parking_service import list_parking_types, save_parking
from nova_app.services.participants_service import set_disability_priority, set_participation
from nova_app.services.units_service import create_unit
from nova_app.services.user_service import create_user
from nova_app.services.vehicles_service import list_vehicle_types, save_vehicle


class DrawServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "draw.sqlite3"
        initialize_database(self.database_path)
        self.cycle_id, self.units, self.vehicles = self._prepare_data(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_six_phases_priority_compatibility_and_global_unit_limit(self) -> None:
        close_cycle_registrations(self.cycle_id, self.database_path)
        draw_id = simulate_cycle(self.cycle_id, seed=987654, database_path=self.database_path)
        summary = get_draw_summary(draw_id, self.database_path)
        self.assertEqual(len(summary["phases"]), 6)
        self.assertEqual([phase["orden"] for phase in summary["phases"]], [1, 2, 3, 4, 5, 6])
        assignments = [row for row in summary["results"] if row["estado"] == "ASIGNADO"]
        self.assertEqual(len(assignments), 4)
        priority_winner = next(row for row in assignments if row["es_prioritario"])
        self.assertEqual(priority_winner["torre"], "1")
        self.assertEqual(priority_winner["parking"], "ACC-01")
        unit_two_assignments = [row for row in assignments if row["torre"] == "2"]
        self.assertEqual(len(unit_two_assignments), 1)
        moto_average = next(row for row in summary["results"] if row["placa"] == "MOT202")
        self.assertEqual(moto_average["estado"], "SIN_ASIGNACION")
        self.assertIn("máximo", moto_average["motivo"])
        unsupplied_car = next(row for row in summary["results"] if row["placa"] == "CAR303")
        self.assertEqual(unsupplied_car["estado"], "SIN_ASIGNACION")
        self.assertIn("No hay un parqueadero compatible", unsupplied_car["motivo"])
        by_plate = {row["placa"]: row for row in summary["results"]}
        for plate, phase_order in {
            "PRM101": 1, "MOT201": 2, "MOT202": 3, "ELE401": 4,
            "SUV501": 5, "SUV602": 5, "CAR303": 6,
        }.items():
            self.assertEqual(by_plate[plate]["phase_order"], phase_order)
        large_vehicle_results = [by_plate[plate] for plate in ("SUV501", "SUV602")]
        self.assertEqual(sum(row["estado"] == "ASIGNADO" for row in large_vehicle_results), 1)
        shortage = next(row for row in large_vehicle_results if row["estado"] == "SIN_ASIGNACION")
        self.assertIn("se agotaron", shortage["motivo"])
        self.assertEqual(summary["draw"]["semilla_aleatoria"], "987654")
        self.assertIsNotNone(summary["draw"].get("regla_asignacion_id"))
        with self.assertRaisesRegex(ValueError, "ya tiene una simulación"):
            simulate_cycle(self.cycle_id, seed=7, database_path=self.database_path)

    def test_same_seed_and_snapshot_reproduce_the_same_results(self) -> None:
        close_cycle_registrations(self.cycle_id, self.database_path)
        first_id = simulate_cycle(self.cycle_id, seed=222, database_path=self.database_path)
        first = self._outcomes(first_id, self.database_path)

        other_root = Path(self.temp_dir.name) / "second"
        other_root.mkdir()
        other_database = other_root / "draw.sqlite3"
        initialize_database(other_database)
        other_cycle, _, _ = self._prepare_data(other_database)
        close_cycle_registrations(other_cycle, other_database)
        second_id = simulate_cycle(other_cycle, seed=222, database_path=other_database)
        second = self._outcomes(second_id, other_database)
        self.assertEqual(first, second)

    def test_approval_execution_backup_and_historical_immutability(self) -> None:
        create_user("admin", "TestingPass123", "ADMINISTRADOR", self.database_path)
        close_cycle_registrations(self.cycle_id, self.database_path)
        draw_id = simulate_cycle(self.cycle_id, seed=42, database_path=self.database_path)
        with self.assertRaisesRegex(ValueError, "nombre"):
            approve_draw(draw_id, "A", self.database_path)
        approve_draw(draw_id, "Administración", self.database_path)
        with self.assertRaisesRegex(ValueError, "EJECUTAR"):
            execute_approved_draw(draw_id, "sí", "Operador", self.database_path)
        backup = execute_approved_draw(draw_id, "EJECUTAR", "Operador local", self.database_path)
        self.assertTrue(backup.exists())
        with open_database(self.database_path) as connection:
            draw_state = connection.execute("SELECT estado FROM sorteos WHERE id=?", (draw_id,)).fetchone()[0]
            cycle_state = connection.execute("SELECT estado FROM ciclos_sorteo WHERE id=?", (self.cycle_id,)).fetchone()[0]
            assignments = connection.execute("SELECT COUNT(*) FROM asignaciones WHERE ciclo_id=?", (self.cycle_id,)).fetchone()[0]
            backups = connection.execute("SELECT COUNT(*) FROM respaldos WHERE tipo='PREVIO_A_SORTEO'").fetchone()[0]
            automatic_backups = connection.execute(
                "SELECT COUNT(*) FROM respaldos WHERE tipo='AUTOMATICO'"
            ).fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM asignaciones WHERE ciclo_id=?", (self.cycle_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE resultados_simulacion SET motivo='alterado' WHERE sorteo_id=?", (draw_id,))
        self.assertEqual((draw_state, cycle_state), ("EJECUTADO", "EJECUTADO"))
        self.assertEqual(assignments, 4)
        self.assertEqual(backups, 1)
        self.assertEqual(automatic_backups, 1)
        with self.assertRaisesRegex(ValueError, "pendiente o aprobada"):
            invalidate_draw(draw_id, "admin", "Sorteo repetido por solicitud", self.database_path)

    def test_interrupted_simulation_rolls_back_and_can_resume_after_reopen(self) -> None:
        close_cycle_registrations(self.cycle_id, self.database_path)
        with open_database(self.database_path) as connection:
            connection.execute(
                "CREATE TRIGGER simulated_interruption BEFORE INSERT ON resultados_simulacion "
                "BEGIN SELECT RAISE(ABORT, 'simulated power interruption'); END"
            )

        with self.assertRaisesRegex(sqlite3.IntegrityError, "simulated power interruption"):
            simulate_cycle(self.cycle_id, seed=81, database_path=self.database_path)

        with open_database(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT estado FROM ciclos_sorteo WHERE id=?", (self.cycle_id,)).fetchone()[0],
                "INSCRIPCIONES_CERRADAS",
            )
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM sorteos").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM fases_sorteo").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM resultados_simulacion").fetchone()[0], 0)
            connection.execute("DROP TRIGGER simulated_interruption")

        recovered_draw_id = simulate_cycle(self.cycle_id, seed=81, database_path=self.database_path)
        recovered = get_draw_summary(recovered_draw_id, self.database_path)
        self.assertEqual(len(recovered["phases"]), 6)
        self.assertEqual(recovered["draw"]["semilla_aleatoria"], "81")

    def test_administrator_repeat_preserves_the_invalidated_run(self) -> None:
        create_user("admin", "TestingPass123", "ADMINISTRADOR", self.database_path)
        create_user("operator", "TestingPass123", "OPERADOR", self.database_path)
        close_cycle_registrations(self.cycle_id, self.database_path)
        first_id = simulate_cycle(self.cycle_id, seed=101, database_path=self.database_path)
        approve_draw(first_id, "Administración", self.database_path)
        first_before = get_draw_summary(first_id, self.database_path)

        with self.assertRaisesRegex(ValueError, "administrador activa"):
            invalidate_draw(first_id, "operator", "Se corrigió el padrón de participantes", self.database_path)
        with self.assertRaisesRegex(ValueError, "10 caracteres"):
            invalidate_draw(first_id, "admin", "Rehacer", self.database_path)
        invalidate_draw(first_id, "admin", "Se corrigió el padrón de participantes", self.database_path)
        second_id = simulate_cycle(self.cycle_id, seed=202, database_path=self.database_path)

        first_after = get_draw_summary(first_id, self.database_path)
        second = get_draw_summary(second_id, self.database_path)
        self.assertEqual(first_after["draw"]["estado"], "INVALIDADO")
        self.assertEqual(first_after["draw"]["semilla_aleatoria"], "101")
        self.assertEqual(first_after["results"], first_before["results"])
        self.assertEqual(second["draw"]["numero_simulacion"], 2)
        self.assertEqual(second["draw"]["semilla_aleatoria"], "202")
        with open_database(self.database_path) as connection:
            states = connection.execute(
                "SELECT estado, numero_simulacion FROM sorteos ORDER BY numero_simulacion"
            ).fetchall()
            audit = connection.execute(
                "SELECT COUNT(*) FROM auditoria WHERE accion='INVALIDAR_SORTEO'"
            ).fetchone()[0]
        self.assertEqual([(row["estado"], row["numero_simulacion"]) for row in states], [
            ("INVALIDADO", 1), ("PENDIENTE_REVISION", 2),
        ])
        self.assertEqual(audit, 1)

    def test_data_cannot_change_while_simulation_is_pending_approval(self) -> None:
        close_cycle_registrations(self.cycle_id, self.database_path)
        simulate_cycle(self.cycle_id, seed=7, database_path=self.database_path)
        with self.assertRaisesRegex(ValueError, "congelado"):
            set_compatibility(1, 1, False, self.database_path)
        parking_type = next(item for item in list_parking_types(self.database_path) if item["codigo"] == "MOTO_GRANDE")
        with self.assertRaisesRegex(ValueError, "congelado"):
            save_parking(
                parking_id=None, code="NEW-01", level="S1", zone="A", location="A",
                type_id=parking_type["id"], width="2", length="3", max_height="", restrictions="",
                observations="", state="DISPONIBLE", database_path=self.database_path,
            )

    def _prepare_data(self, database_path: Path) -> tuple[int, dict[str, int], dict[str, int]]:
        cycle_id = create_cycle("Sorteo de prueba", "2026-01-01", database_path=database_path)
        units = {
            "priority": create_unit("1", "101", database_path=database_path),
            "multi": create_unit("2", "202", database_path=database_path),
            "no_space": create_unit("3", "303", database_path=database_path),
            "electric": create_unit("4", "404", database_path=database_path),
            "large_vehicle_one": create_unit("5", "501", database_path=database_path),
            "large_vehicle_two": create_unit("6", "602", database_path=database_path),
        }
        set_participation(cycle_id, list(units.values()), True, database_path=database_path)
        set_disability_priority(cycle_id, [units["priority"]], True, database_path=database_path)
        vehicle_types = {row["codigo"]: row["id"] for row in list_vehicle_types(database_path)}
        vehicles = {
            "priority_car": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["priority"],
                type_id=vehicle_types["MOTO_PROMEDIO"], plate="PRM101", database_path=database_path,
            ),
            "large_moto": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["multi"],
                type_id=vehicle_types["MOTO_GRANDE"], plate="MOT201", database_path=database_path,
            ),
            "average_moto": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["multi"],
                type_id=vehicle_types["MOTO_PROMEDIO"], plate="MOT202", database_path=database_path,
            ),
            "car_no_space": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["no_space"],
                type_id=vehicle_types["AUTO_PROMEDIO"], plate="CAR303", database_path=database_path,
            ),
            "electric_motorcycle": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["electric"],
                type_id=vehicle_types["MOTO_ELECTRICA"], plate="ELE401", database_path=database_path,
            ),
            "large_vehicle_one": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["large_vehicle_one"],
                type_id=vehicle_types["VEHICULO_GRANDE"], plate="SUV501", database_path=database_path,
            ),
            "large_vehicle_two": save_vehicle(
                vehicle_id=None, cycle_id=cycle_id, unit_id=units["large_vehicle_two"],
                type_id=vehicle_types["VEHICULO_GRANDE"], plate="SUV602", database_path=database_path,
            ),
        }
        parking_types = {row["codigo"]: row["id"] for row in list_parking_types(database_path)}
        pairs = (
            ("MOTO_PROMEDIO", "ACCESIBLE"),
            ("MOTO_GRANDE", "MOTO_GRANDE"),
            ("MOTO_PROMEDIO", "MOTO_PROMEDIO"),
            ("MOTO_ELECTRICA", "MOTO_ELECTRICA"),
            ("VEHICULO_GRANDE", "VEHICULO_GRANDE"),
        )
        for vehicle_code, parking_code in pairs:
            set_compatibility(
                vehicle_types[vehicle_code], parking_types[parking_code], True, database_path
            )
        for code, parking_code in (("ACC-01", "ACCESIBLE"), ("MGR-01", "MOTO_GRANDE"), ("MPR-01", "MOTO_PROMEDIO")):
            save_parking(
                parking_id=None, code=code, level="S1", zone="A", location=code,
                type_id=parking_types[parking_code], width="2", length="4", max_height="",
                restrictions="", observations="", state="DISPONIBLE", database_path=database_path,
            )
        for code, parking_code in (("ELE-01", "MOTO_ELECTRICA"), ("SUV-01", "VEHICULO_GRANDE")):
            save_parking(
                parking_id=None, code=code, level="S1", zone="A", location=code,
                type_id=parking_types[parking_code], width="2", length="4", max_height="",
                restrictions="", observations="", state="DISPONIBLE", database_path=database_path,
            )
        return cycle_id, units, vehicles

    @staticmethod
    def _outcomes(draw_id: int, database_path: Path) -> list[tuple]:
        summary = get_draw_summary(draw_id, database_path)
        return [
            (row["phase"], row["torre"], row["apartamento"], row["placa"], row["parking"], row["estado"], row["motivo"])
            for row in summary["results"]
        ]


if __name__ == "__main__":
    unittest.main()
