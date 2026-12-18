"""Autenticación local con PBKDF2 y perfiles de usuario."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from pathlib import Path

from nova_app.database.connection import open_database
from nova_app.services.audit_service import record_audit


ITERATIONS = 310_000
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


def user_count(database_path: str | Path | None = None) -> int:
    with open_database(database_path) as connection:
        return int(connection.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0])


def create_user(
    username: str, password: str, role: str,
    database_path: str | Path | None = None,
) -> dict:
    username = username.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError("El usuario debe tener entre 3 y 32 letras, números, puntos, guiones o guiones bajos.")
    if len(password) < 10:
        raise ValueError("La contraseña debe tener al menos 10 caracteres.")
    role = role.upper()
    if role not in ("ADMINISTRADOR", "OPERADOR"):
        raise ValueError("Seleccione un perfil válido.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    stored = f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"
    try:
        with open_database(database_path) as connection:
            if role == "OPERADOR" and not connection.execute(
                "SELECT 1 FROM usuarios WHERE rol='ADMINISTRADOR' AND activo=1 LIMIT 1"
            ).fetchone():
                raise ValueError("Debe existir al menos un administrador activo antes de crear operadores.")
            cursor = connection.execute(
                "INSERT INTO usuarios (nombre_usuario, hash_contrasena, rol) VALUES (?, ?, ?)",
                (username, stored, role),
            )
            user_id = int(cursor.lastrowid)
            record_audit(
                connection, action="CREAR_USUARIO", entity="USUARIO", entity_id=user_id,
                after={"nombre_usuario": username, "rol": role},
            )
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ValueError("Ese nombre de usuario ya está registrado.") from exc
        raise
    return {"id": user_id, "nombre_usuario": username, "rol": role}


def authenticate(
    username: str, password: str, database_path: str | Path | None = None
) -> dict | None:
    with open_database(database_path) as connection:
        row = connection.execute(
            "SELECT id, nombre_usuario, hash_contrasena, rol, activo FROM usuarios "
            "WHERE nombre_usuario=? COLLATE NOCASE", (username.strip(),)
        ).fetchone()
        if row is None or not row["activo"]:
            return None
        valid = _verify_password(password, row["hash_contrasena"])
        if not valid:
            return None
        connection.execute(
            "UPDATE usuarios SET ultimo_acceso=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?",
            (row["id"],),
        )
        record_audit(
            connection, action="INICIAR_SESION", entity="USUARIO", entity_id=row["id"],
            actor=row["nombre_usuario"], detail="Autenticación local correcta.",
        )
        return {"id": row["id"], "nombre_usuario": row["nombre_usuario"], "rol": row["rol"]}


def list_users(database_path: str | Path | None = None) -> list[dict]:
    with open_database(database_path) as connection:
        rows = connection.execute(
            "SELECT id, nombre_usuario, rol, activo, creado_en, ultimo_acceso FROM usuarios ORDER BY nombre_usuario"
        ).fetchall()
    return [dict(row) for row in rows]


def set_user_password(
    user_id: int, password: str, actor: str,
    database_path: str | Path | None = None,
) -> None:
    if len(password) < 10:
        raise ValueError("La contraseña debe tener al menos 10 caracteres.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    stored = f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"
    with open_database(database_path) as connection:
        row = connection.execute("SELECT nombre_usuario FROM usuarios WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise ValueError("El usuario seleccionado ya no existe.")
        connection.execute("UPDATE usuarios SET hash_contrasena=? WHERE id=?", (stored, user_id))
        record_audit(
            connection, action="RESTABLECER_CONTRASENA", entity="USUARIO", entity_id=user_id,
            actor=actor, detail=f"El administrador restableció la contraseña de {row[0]}.",
        )


def set_user_active(
    user_id: int, active: bool, actor: str,
    database_path: str | Path | None = None,
) -> None:
    with open_database(database_path) as connection:
        user = connection.execute("SELECT nombre_usuario, rol, activo FROM usuarios WHERE id=?", (user_id,)).fetchone()
        if user is None:
            raise ValueError("El usuario seleccionado ya no existe.")
        if not active and user["nombre_usuario"].casefold() == actor.casefold():
            raise ValueError("No puede desactivar la cuenta con la que inició esta sesión.")
        if not active and user["rol"] == "ADMINISTRADOR":
            other_admin = connection.execute(
                "SELECT 1 FROM usuarios WHERE rol='ADMINISTRADOR' AND activo=1 AND id<>? LIMIT 1", (user_id,)
            ).fetchone()
            if not other_admin:
                raise ValueError("Debe conservarse al menos un administrador activo.")
        connection.execute("UPDATE usuarios SET activo=? WHERE id=?", (int(active), user_id))
        record_audit(
            connection, action="CAMBIAR_ESTADO_USUARIO", entity="USUARIO", entity_id=user_id,
            actor=actor, before={"activo": bool(user["activo"])}, after={"activo": active},
        )


def _verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        calculated = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(calculated.hex(), digest_hex)
    except (ValueError, TypeError):
        return False
