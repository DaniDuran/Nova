"""Persistencia SQLite de NOVA-app."""

from .connection import get_connection, get_database_path, initialize_database

__all__ = ["get_connection", "get_database_path", "initialize_database"]
