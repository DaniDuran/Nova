"""Matriz editable de tipos compatibles y revisión preventiva por ciclo."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from nova_app.services.compatibility_service import (
    list_compatibility_matrix,
    set_compatibility,
    validate_cycle_compatibility,
)
from nova_app.services.cycle_service import list_cycles


class CompatibilityView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._cycle_label = tk.StringVar()
        self._cycle_map: dict[str, int] = {}
        self._vehicles: list[dict] = []
        self._parking_types: list[dict] = []
        self._build()
        self._refresh_cycles()
        self._refresh_matrix()
        self._refresh_validation()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 16))
        ttk.Label(header, text="Compatibilidades", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Defina qué tipos de parqueadero pueden recibir cada tipo de vehículo.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))

        matrix_card = ttk.Frame(self, style="Card.TFrame", padding=16)
        matrix_card.pack(fill="x", pady=(0, 14))
        ttk.Label(matrix_card, text="Matriz de compatibilidad", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            matrix_card, text="Doble clic en una celda para cambiar Sí / No. Los espacios prioritarios también deben ser compatibles.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(4, 10))
        table_frame = ttk.Frame(matrix_card)
        table_frame.pack(fill="x")
        self._matrix = ttk.Treeview(table_frame, show="headings", height=6)
        self._matrix.bind("<Double-1>", self._toggle_cell)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self._matrix.xview)
        self._matrix.configure(xscrollcommand=horizontal.set)
        self._matrix.pack(fill="x", expand=True)
        horizontal.pack(fill="x")
        self._matrix_summary = ttk.Label(matrix_card, style="Subtitle.TLabel")
        self._matrix_summary.pack(anchor="w", pady=(8, 0))

        validation = ttk.Frame(self, style="Card.TFrame", padding=16)
        validation.pack(fill="both", expand=True)
        header_row = ttk.Frame(validation, style="Card.TFrame")
        header_row.pack(fill="x")
        ttk.Label(header_row, text="Validación de espacios disponibles", style="Section.TLabel").pack(side="left")
        self._cycle_picker = ttk.Combobox(header_row, textvariable=self._cycle_label, state="readonly", width=37)
        self._cycle_picker.pack(side="right", padx=(7, 0))
        self._cycle_picker.bind("<<ComboboxSelected>>", lambda _event: self._refresh_validation())
        ttk.Label(header_row, text="Ciclo", style="Subtitle.TLabel").pack(side="right")
        self._validation_summary = ttk.Label(validation, style="Subtitle.TLabel")
        self._validation_summary.pack(anchor="w", pady=(8, 8))
        columns = ("unit", "plate", "type", "reason")
        self._issues = ttk.Treeview(validation, columns=columns, show="headings", height=6)
        for column, label, width in (
            ("unit", "UNIDAD", 165), ("plate", "PLACA", 105), ("type", "VEHÍCULO", 195), ("reason", "RESULTADO", 400),
        ):
            self._issues.heading(column, text=label)
            self._issues.column(column, width=width, anchor="w")
        self._issues.pack(fill="both", expand=True)

    def _refresh_cycles(self) -> None:
        cycles = list_cycles()
        self._cycle_map = {
            f"{row['id']} — {row['nombre']} ({row['estado'].replace('_', ' ').title()})": row["id"]
            for row in cycles
        }
        self._cycle_picker.configure(values=tuple(self._cycle_map))
        if self._cycle_label.get() not in self._cycle_map:
            self._cycle_label.set(next(iter(self._cycle_map), ""))

    def refresh(self) -> None:
        self._refresh_cycles()
        self._refresh_matrix()
        self._refresh_validation()

    def _refresh_matrix(self) -> None:
        self._vehicles, self._parking_types = list_compatibility_matrix()
        columns = ("vehicle", *(f"p{item['id']}" for item in self._parking_types))
        self._matrix.configure(columns=columns)
        self._matrix.heading("vehicle", text="TIPO DE VEHÍCULO")
        self._matrix.column("vehicle", width=190, anchor="w", stretch=False)
        for parking_type in self._parking_types:
            column = f"p{parking_type['id']}"
            self._matrix.heading(column, text=parking_type["nombre"])
            self._matrix.column(column, width=150, anchor="center", stretch=False)
        for item in self._matrix.get_children():
            self._matrix.delete(item)
        for vehicle in self._vehicles:
            values = [vehicle["nombre"]]
            values.extend("Sí" if vehicle["compatibilities"][parking_type["id"]] else "No" for parking_type in self._parking_types)
            self._matrix.insert("", "end", iid=str(vehicle["id"]), values=values)
        enabled = sum(sum(vehicle["compatibilities"].values()) for vehicle in self._vehicles)
        cells = len(self._vehicles) * len(self._parking_types)
        self._matrix_summary.configure(text=f"{enabled} de {cells} combinaciones habilitadas")

    def _toggle_cell(self, event) -> None:
        if self._matrix.identify_region(event.x, event.y) != "cell":
            return
        row_id = self._matrix.identify_row(event.y)
        column = self._matrix.identify_column(event.x)
        try:
            column_index = int(column[1:]) - 1
            parking_type = self._parking_types[column_index - 1]
            vehicle = next(item for item in self._vehicles if str(item["id"]) == row_id)
        except (ValueError, IndexError, StopIteration):
            return
        next_value = not vehicle["compatibilities"][parking_type["id"]]
        try:
            set_compatibility(vehicle["id"], parking_type["id"], next_value)
        except ValueError as exc:
            messagebox.showerror("No se pudo cambiar", str(exc), parent=self)
            return
        self._refresh_matrix()
        self._refresh_validation()

    def _refresh_validation(self) -> None:
        cycle_id = self._cycle_map.get(self._cycle_label.get())
        if cycle_id is None:
            self._issues.delete(*self._issues.get_children())
            self._validation_summary.configure(text="Cree un ciclo e inscriba vehículos para ejecutar esta validación.")
            return
        try:
            report = validate_cycle_compatibility(cycle_id)
        except ValueError as exc:
            self._issues.delete(*self._issues.get_children())
            self._validation_summary.configure(text=str(exc))
            return
        issues = report["vehicles_without_available_space"]
        self._issues.delete(*self._issues.get_children())
        self._validation_summary.configure(
            text=f"{report['participating_vehicles']} vehículo(s) activo(s) · "
                 f"{len(issues)} sin espacio compatible disponible"
        )
        for index, row in enumerate(issues):
            self._issues.insert(
                "", "end", iid=str(index),
                values=(f"{row['torre']} - {row['apartamento']}", row["placa"] or "—", row["tipo"], row["motivo"]),
            )
