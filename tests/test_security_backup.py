"""Pruebas de cuentas locales y respaldo/restauración SQLite."""

import tempfile
import unittest
from pathlib import Path

from nova_app.database.connection import initialize_database, open_database
from nova_app.services.backup_service import create_manual_backup, restore_backup
from nova_app.services.user_service import authenticate, create_user, list_users, set_user_active, set_user_password
from nova_app.services.units_service import create_unit


class SecurityAndBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "security.sqlite3"
        initialize_database(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_local_password_hash_authentication_roles_and_admin_guard(self) -> None:
        with self.assertRaisesRegex(ValueError, "administrador activo"):
            create_user("operador", "una-clave-muy-larga", "OPERADOR", self.database_path)
        admin = create_user("admin", "clave segura de prueba", "ADMINISTRADOR", self.database_path)
        with open_database(self.database_path) as connection:
            stored = connection.execute("SELECT hash_contrasena FROM usuarios WHERE id=?", (admin["id"],)).fetchone()[0]
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertNotIn("clave segura de prueba", stored)
        self.assertIsNone(authenticate("admin", "incorrecta", self.database_path))
        self.assertEqual(authenticate("admin", "clave segura de prueba", self.database_path)["rol"], "ADMINISTRADOR")
        set_user_password(admin["id"], "contraseña nueva segura", "admin", self.database_path)
        self.assertIsNone(authenticate("admin", "clave segura de prueba", self.database_path))
        self.assertIsNotNone(authenticate("admin", "contraseña nueva segura", self.database_path))
        with self.assertRaisesRegex(ValueError, "No puede desactivar"):
            set_user_active(admin["id"], False, "admin", self.database_path)
        operator = create_user("operador", "otra clave segura", "OPERADOR", self.database_path)
        self.assertEqual(len(list_users(self.database_path)), 2)
        set_user_active(operator["id"], False, "admin", self.database_path)
        self.assertIsNone(authenticate("operador", "otra clave segura", self.database_path))

    def test_sqlite_backup_validation_and_restore(self) -> None:
        create_unit("1", "101", database_path=self.database_path)
        backup = create_manual_backup(self.root / "backup.sqlite3", self.database_path, actor="admin")
        create_unit("1", "102", database_path=self.database_path)
        safety = restore_backup(backup, self.database_path, actor="admin")
        self.assertTrue(safety.exists())
        with open_database(self.database_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM unidades_residenciales").fetchone()[0]
            check = connection.execute("PRAGMA integrity_check").fetchone()[0]
            restored = connection.execute(
                "SELECT COUNT(*) FROM auditoria WHERE accion='RESTAURAR_RESPALDO'"
            ).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertEqual(check, "ok")
        self.assertEqual(restored, 1)

    def test_invalid_backup_is_rejected_without_changing_database(self) -> None:
        create_unit("1", "101", database_path=self.database_path)
        invalid = self.root / "not-a-database.sqlite3"
        invalid.write_text("not sqlite", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no es una base SQLite"):
            restore_backup(invalid, self.database_path)
        with open_database(self.database_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM unidades_residenciales").fetchone()[0]
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
