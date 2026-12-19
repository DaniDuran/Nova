"""Registro de procesos y errores de NOVA-app en un archivo de texto."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import threading

from nova_app.database.connection import get_database_path


LOG_FILENAME = "nova_app.log"
_EXCEPTION_HOOKS_INSTALLED = False


def get_log_file_path() -> Path:
    return get_database_path().parent / "logs" / LOG_FILENAME


def get_app_logger(component: str = "app") -> logging.Logger:
    root_logger = logging.getLogger("nova_app")
    root_logger.setLevel(logging.INFO)
    root_logger.propagate = False

    if not root_logger.handlers:
        try:
            log_path = get_log_file_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s [%(name)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            ))
            root_logger.addHandler(handler)
        except OSError:
            root_logger.addHandler(logging.NullHandler())

    logger = logging.getLogger(f"nova_app.{component}")
    logger.setLevel(logging.INFO)
    logger.propagate = True
    return logger


def install_exception_logging() -> None:
    """Registra excepciones no controladas de los hilos principal y secundarios."""
    global _EXCEPTION_HOOKS_INSTALLED
    if _EXCEPTION_HOOKS_INSTALLED:
        return

    logger = get_app_logger("uncaught")

    def main_exception_hook(exc_type, exc_value, exc_traceback) -> None:
        logger.critical(
            "Excepción no controlada en el hilo principal.",
            exc_info=(exc_type, exc_value, exc_traceback),
        )
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    def thread_exception_hook(args) -> None:
        thread_name = args.thread.name if args.thread is not None else "desconocido"
        logger.critical(
            "Excepción no controlada en el hilo %s.", thread_name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        threading.__excepthook__(args)

    sys.excepthook = main_exception_hook
    threading.excepthook = thread_exception_hook
    _EXCEPTION_HOOKS_INSTALLED = True
