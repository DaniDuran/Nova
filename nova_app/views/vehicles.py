"""Registro, consulta e importación CSV de vehículos."""

from __future__ import annotations

import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from nova_app.config.settings import COLORS
from nova_app.views.bulk_delete import delete_selected_rows, select_all_visible
from nova_app.services.cycle_service import list_cycles
from nova_app.services.vehicles_service import (
    VehicleImportRow,
    delete_vehicles,
    import_valid_vehicles,
    list_vehicles,
    preview_vehicles_csv,
    save_vehicle,
    set_vehicle_state,
)
from nova_app.services.vehicles_service import list_eligible_units, list_vehicle_types
from nova_app.views.cycles import CycleDialog


class VehiclesView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._cycles: dict[str, int] = {}
        self._cycle_label = tk.StringVar()
        self._search = tk.StringVar()
        self._build()
        self._refresh_cycles()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 14))
        ttk.Label(header, text="Vehículos", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Asocie vehículos a unidades inscritas y activas del ciclo seleccionado.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))
        cycle_bar = ttk.Frame(self)
        cycle_bar.pack(fill="x", pady=(0, 10))
        ttk.Label(cycle_bar, text="Ciclo", style="Subtitle.TLabel").pack(side="left", padx=(0, 8))
        self._cycle_picker = ttk.Combobox(cycle_bar, textvariable=self._cycle_label, state="readonly", width=44)
        self._cycle_picker.pack(side="left")
        self._cycle_picker.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(cycle_bar, text="Crear ciclo", command=self._create_cycle).pack(side="left", padx=(8, 0))
        ttk.Button(cycle_bar, text="Importar CSV", command=self._import_csv).pack(side="right")
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Label(toolbar, text="Buscar", style="Subtitle.TLabel").pack(side="left", padx=(0, 7))
        search = ttk.Entry(toolbar, textvariable=self._search, width=28)
        search.pack(side="left")
        search.bind("<KeyRelease>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="Activar / desactivar", command=self._toggle_state).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Seleccionar todo", command=lambda: select_all_visible(self._table)).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Eliminar", command=self._delete_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Editar", command=self._edit_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Nuevo vehículo", style="Accent.TButton", command=self._create).pack(side="right")

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        columns = ("unit", "plate", "type", "brand", "model", "state")
        self._table = ttk.Treeview(frame, columns=columns, show="headings", selectmode="extended")
        for column, label, width in (
            ("unit", "UNIDAD", 145), ("plate", "PLACA", 110), ("type", "TIPO DE VEHÍCULO", 230),
            ("brand", "MARCA", 140), ("model", "MODELO", 135), ("state", "ESTADO", 105),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        self._table.tag_configure("inactive", foreground="#8A969E")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._table.bind("<Double-1>", lambda _event: self._edit_selected())
        self._summary = ttk.Label(self, style="Subtitle.TLabel")
        self._summary.pack(anchor="w", pady=(9, 0))

    def _refresh_cycles(self, preferred_id: int | None = None) -> None:
        cycles = list_cycles()
        self._cycles = {
            f"{row['id']} — {row['nombre']} ({row['estado'].replace('_', ' ').title()})": row["id"]
            for row in cycles
        }
        self._cycle_picker.configure(values=tuple(self._cycles))
        if preferred_id is not None:
            self._cycle_label.set(next((label for label, item_id in self._cycles.items() if item_id == preferred_id), ""))
        elif self._cycle_label.get() not in self._cycles:
            self._cycle_label.set(next(iter(self._cycles), ""))
        self.refresh()

    def refresh(self) -> None:
        cycle_id = self._cycles.get(self._cycle_label.get())
        if cycle_id is None:
            for item in self._table.get_children():
                self._table.delete(item)
            self._summary.configure(text="Cree un ciclo e inscriba unidades antes de registrar vehículos.")
            return
        rows = list_vehicles(cycle_id, self._search.get())
        for item in self._table.get_children():
            self._table.delete(item)
        for row in rows:
            unit_label = f"{row['torre']} - {row['apartamento']}"
            self._table.insert(
                "", "end", iid=str(row["id"]),
                values=(unit_label, row["placa"] or "—", row["tipo"], row["marca"] or "—", row["modelo"] or "—", row["estado"].title()),
                tags=("inactive",) if row["estado"] == "INACTIVO" else (),
            )
        self._summary.configure(text=f"{len(rows)} vehículo(s) de unidades participantes")

    def _current_cycle(self) -> int | None:
        cycle_id = self._cycles.get(self._cycle_label.get())
        if cycle_id is None:
            messagebox.showinfo("Ciclo requerido", "Cree o seleccione un ciclo abierto.", parent=self)
        return cycle_id

    def _create_cycle(self) -> None:
        CycleDialog(self, on_save=lambda cycle_id: self._refresh_cycles(cycle_id))

    def _create(self) -> None:
        cycle_id = self._current_cycle()
        if cycle_id is None:
            return
        VehicleDialog(self, cycle_id, on_save=self.refresh)

    def _selected(self) -> tuple[int | None, dict | None]:
        cycle_id = self._current_cycle()
        selection = self._table.selection()
        if cycle_id is None:
            return None, None
        if not selection:
            messagebox.showinfo("Selección requerida", "Seleccione un vehículo de la tabla.", parent=self)
            return cycle_id, None
        if len(selection) > 1:
            messagebox.showinfo("Selección múltiple", "Edite o cambie el estado de un solo vehículo a la vez.", parent=self)
            return cycle_id, None
        item_id = int(selection[0])
        current = next((row for row in list_vehicles(cycle_id) if row["id"] == item_id), None)
        return cycle_id, current

    def _edit_selected(self) -> None:
        cycle_id, current = self._selected()
        if cycle_id is not None and current is not None:
            VehicleDialog(self, cycle_id, current, self.refresh)

    def _toggle_state(self) -> None:
        cycle_id, current = self._selected()
        if cycle_id is None or current is None:
            return
        next_state = "INACTIVO" if current["estado"] == "ACTIVO" else "ACTIVO"
        if not messagebox.askyesno("Confirmar cambio", f"¿Desea marcar este vehículo como {next_state.lower()}?", parent=self):
            return
        try:
            set_vehicle_state(current["id"], next_state, cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo actualizar", str(exc), parent=self)
            return
        self.refresh()

    def _delete_selected(self) -> None:
        cycle_id = self._current_cycle()
        if cycle_id is None:
            return
        delete_selected_rows(
            self, self._table, "vehículo", lambda item_ids: delete_vehicles(item_ids, cycle_id),
            self.refresh, lambda values: str(values[1] or values[0]),
            "Los vehículos ligados a sorteos o asignaciones históricas se conservarán.",
        )

    def _import_csv(self) -> None:
        cycle_id = self._current_cycle()
        if cycle_id is None:
            return
        filename = filedialog.askopenfilename(
            parent=self, title="Seleccionar vehículos CSV",
            filetypes=(("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")),
        )
        if not filename:
            return
        try:
            rows = preview_vehicles_csv(filename, cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo revisar el CSV", str(exc), parent=self)
            return
        VehicleImportPreview(self, cycle_id, rows, self.refresh)


class VehicleDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, cycle_id: int, current: dict | None = None, on_save=None) -> None:
        super().__init__(master)
        self._cycle_id, self._current, self._on_save = cycle_id, current or {}, on_save
        self.title("Editar vehículo" if current else "Nuevo vehículo")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        units = list_eligible_units(cycle_id)
        self._unit_map = {f"{row['id']} — {row['torre']} - {row['apartamento']}": row["id"] for row in units}
        self._type_map = {row["nombre"]: row["id"] for row in list_vehicle_types()}
        current_unit = self._current.get("unidad_id")
        current_type = self._current.get("tipo_vehiculo_id")
        self._unit = tk.StringVar(value=next((label for label, item_id in self._unit_map.items() if item_id == current_unit), ""))
        self._type = tk.StringVar(value=next((label for label, item_id in self._type_map.items() if item_id == current_type), ""))
        self._plate = tk.StringVar(value=self._current.get("placa", ""))
        self._brand = tk.StringVar(value=self._current.get("marca", ""))
        self._model = tk.StringVar(value=self._current.get("modelo", ""))
        self._features = tk.StringVar(value=self._current.get("caracteristicas", ""))

        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Datos del vehículo", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))
        self._combo(body, 1, "Unidad participante", self._unit, tuple(self._unit_map))
        self._combo(body, 2, "Tipo de vehículo", self._type, tuple(self._type_map))
        self._field(body, 3, "Placa", self._plate)
        self._field(body, 4, "Marca (opcional)", self._brand)
        self._field(body, 5, "Modelo (opcional)", self._model)
        self._field(body, 6, "Características", self._features)
        buttons = ttk.Frame(body)
        buttons.grid(row=7, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar", style="Accent.TButton", command=self._save).pack(side="right")
        body.columnconfigure(1, weight=1)
        self._center(master)

    @staticmethod
    def _field(parent: ttk.Frame, row: int, label: str, variable: tk.StringVar) -> None:
        ttk.Label(parent, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", pady=7, padx=(0, 15))
        ttk.Entry(parent, textvariable=variable, width=36).grid(row=row, column=1, sticky="ew", pady=7)

    @staticmethod
    def _combo(parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, values: tuple[str, ...]) -> None:
        ttk.Label(parent, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", pady=7, padx=(0, 15))
        ttk.Combobox(parent, textvariable=variable, values=values, state="readonly", width=33).grid(row=row, column=1, sticky="ew", pady=7)

    def _save(self) -> None:
        unit_id = self._unit_map.get(self._unit.get())
        type_id = self._type_map.get(self._type.get())
        if unit_id is None:
            messagebox.showerror("Unidad requerida", "Seleccione una unidad activa inscrita en el ciclo.", parent=self)
            return
        if type_id is None:
            messagebox.showerror("Tipo requerido", "Seleccione el tipo de vehículo.", parent=self)
            return
        try:
            save_vehicle(
                vehicle_id=self._current.get("id"), cycle_id=self._cycle_id, unit_id=unit_id,
                type_id=type_id, plate=self._plate.get(), brand=self._brand.get(),
                model=self._model.get(), features=self._features.get(),
            )
        except ValueError as exc:
            messagebox.showerror("Revise los datos", str(exc), parent=self)
            return
        except Exception as exc:
            messagebox.showerror("No se pudo guardar", f"Ocurrió un error al guardar el vehículo.\n{exc}", parent=self)
            return
        if self._on_save:
            self._on_save()
        self.destroy()

    def _center(self, master: tk.Misc) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")


class VehicleImportPreview(tk.Toplevel):
    def __init__(self, master: tk.Misc, cycle_id: int, rows: list[VehicleImportRow], on_import) -> None:
        super().__init__(master)
        self._cycle_id, self._rows, self._on_import = cycle_id, rows, on_import
        self.title("Vista previa de vehículos")
        self.geometry("900x500")
        self.transient(master.winfo_toplevel())
        self.grab_set()
        valid = sum(row.valid for row in rows)
        ttk.Label(self, text=f"Vista previa · {valid} válido(s) · {len(rows) - valid} con error", style="Section.TLabel").pack(anchor="w", padx=18, pady=(16, 10))
        frame = ttk.Frame(self, padding=(18, 0, 18, 0))
        frame.pack(fill="both", expand=True)
        columns = ("line", "unit", "plate", "type", "result")
        self._table = ttk.Treeview(frame, columns=columns, show="headings")
        for column, label, width in (
            ("line", "FILA", 50), ("unit", "UNIDAD", 155), ("plate", "PLACA", 100),
            ("type", "TIPO", 185), ("result", "VALIDACIÓN", 400),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        self._table.tag_configure("invalid", foreground="#A43D36")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for index, row in enumerate(rows):
            self._table.insert(
                "", "end", iid=str(index),
                values=(row.line, f"{row.tower} - {row.apartment}", row.plate, row.vehicle_type, "Lista para importar" if row.valid else row.issue),
                tags=() if row.valid else ("invalid",),
            )
        footer = ttk.Frame(self, padding=18)
        footer.pack(fill="x")
        ttk.Button(footer, text="Guardar errores CSV", command=self._save_errors).pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text=f"Importar {valid} válido(s)", style="Accent.TButton", state="normal" if valid else "disabled", command=self._import).pack(side="right")

    def _import(self) -> None:
        count = sum(row.valid for row in self._rows)
        if not messagebox.askyesno("Confirmar importación", f"Se registrarán {count} vehículo(s). ¿Continuar?", parent=self):
            return
        try:
            imported = import_valid_vehicles(self._cycle_id, self._rows)
        except ValueError as exc:
            messagebox.showerror("No se pudo importar", str(exc), parent=self)
            return
        self._on_import()
        messagebox.showinfo("Importación completada", f"Se importaron {imported} vehículo(s).", parent=self)
        self.destroy()

    def _save_errors(self) -> None:
        errors = [row for row in self._rows if row.issue]
        destination = filedialog.asksaveasfilename(
            parent=self, title="Guardar reporte de errores", defaultextension=".csv",
            initialfile="errores_vehiculos.csv", filetypes=(("Archivos CSV", "*.csv"),),
        )
        if not destination:
            return
        try:
            with Path(destination).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("fila", "torre", "apartamento", "placa", "tipo_vehiculo", "marca", "modelo", "error"))
                for row in errors:
                    writer.writerow((row.line, row.tower, row.apartment, row.plate, row.vehicle_type, row.brand, row.model, row.issue))
        except OSError as exc:
            messagebox.showerror("No se pudo guardar el reporte", str(exc), parent=self)
            return
        messagebox.showinfo("Reporte guardado", f"Se guardó el archivo:\n{destination}", parent=self)
