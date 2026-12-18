"""Helpers para seleccionar y eliminar varios registros de una tabla."""

from __future__ import annotations

import sqlite3
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk


def select_all_visible(table: ttk.Treeview) -> None:
    """Selecciona todas las filas visibles en la consulta actual."""
    table.selection_set(*table.get_children())


def delete_selected_rows(
    parent: tk.Misc,
    table: ttk.Treeview,
    entity: str,
    delete_many: Callable[[list[int]], tuple[int, list[tuple[int, str]]]],
    refresh: Callable[[], None],
    describe: Callable[[tuple], str],
    constraints: str,
) -> None:
    selected = table.selection()
    if not selected:
        messagebox.showinfo(
            "Seleccionar registros", f"Seleccione uno o varios {entity}(s) de la tabla.", parent=parent,
        )
        return

    records = [
        (int(item_id), describe(table.item(item_id, "values")))
        for item_id in selected
    ]
    if not messagebox.askyesno(
        f"Eliminar {entity}(s)",
        f"¿Eliminar {len(records)} {entity}(s) seleccionados? {constraints}",
        icon="warning", parent=parent,
    ):
        return

    try:
        deleted, blocked_ids = delete_many([record_id for record_id, _label in records])
    except (ValueError, sqlite3.Error) as exc:
        reason = " ".join(str(exc).split())
        deleted = 0
        blocked_ids = [(record_id, reason) for record_id, _label in records]
    labels_by_id = dict(records)
    blocked = [
        (labels_by_id.get(record_id, str(record_id)), " ".join(reason.split()))
        for record_id, reason in blocked_ids
    ]

    refresh()
    if blocked:
        details = "\n".join(f"• {label}: {reason}" for label, reason in blocked[:5])
        if len(blocked) > 5:
            details += f"\n• y {len(blocked) - 5} registro(s) más."
        messagebox.showwarning(
            "Eliminación parcial",
            f"Se eliminaron {deleted} de {len(records)} {entity}(s). "
            f"{len(blocked)} se conservaron por restricciones:\n{details}",
            parent=parent,
        )
    else:
        messagebox.showinfo(
            "Eliminación completada", f"Se eliminaron {deleted} {entity}(s).", parent=parent,
        )
