"""Pantalla de consulta y mantenimiento del inventario de parqueaderos."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from nova_app.config.settings import COLORS
from nova_app.services.parking_service import (
    ParkingImportRow,
    delete_parking,
    import_valid_parking,
    list_parking,
    list_parking_types,
    preview_parking_csv,
    save_parking,
    write_parking_import_error_report,
)


class ParkingView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._search = tk.StringVar()
        self._state = tk.StringVar(value="Todos")
        self._type = tk.StringVar(value="Todos los tipos")
        self._types = list_parking_types()
        self._type_by_name = {item["nombre"]: item["id"] for item in self._types}
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 18))
        ttk.Label(header, text="Parqueaderos", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Inventario físico, tipología, ubicación y disponibilidad.", style="Subtitle.TLabel"
        ).pack(anchor="w", pady=(5, 0))

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 12))
        ttk.Label(toolbar, text="Buscar", style="Subtitle.TLabel").pack(side="left", padx=(0, 7))
        search = ttk.Entry(toolbar, textvariable=self._search, width=20)
        search.pack(side="left", padx=(0, 10))
        search.bind("<KeyRelease>", lambda _event: self.refresh())
        state = ttk.Combobox(toolbar, textvariable=self._state, values=("Todos", "Disponible", "Reservado", "Inhabilitado"), state="readonly", width=13)
        state.pack(side="left", padx=(0, 8))
        state.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        type_filter = ttk.Combobox(
            toolbar, textvariable=self._type, values=("Todos los tipos", *self._type_by_name),
            state="readonly", width=27,
        )
        type_filter.pack(side="left")
        type_filter.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="Importar CSV", command=self._import_csv).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Eliminar", command=self._delete_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Editar", command=self._edit_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Nuevo parqueadero", style="Accent.TButton", command=self._create).pack(side="right")

        table_frame = ttk.Frame(self)
        table_frame.pack(fill="both", expand=True)
        columns = ("code", "type", "location", "dimensions", "priority", "observations", "state")
        self._table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for column, label, width in (
            ("code", "CÓDIGO", 100), ("type", "TIPO", 150), ("location", "UBICACIÓN", 155),
            ("dimensions", "DIMENSIONES", 105), ("priority", "PRIORIDAD", 100),
            ("observations", "OBSERVACIONES", 145), ("state", "ESTADO", 100),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._table.bind("<Double-1>", lambda _event: self._edit_selected())
        self._summary = ttk.Label(self, style="Subtitle.TLabel")
        self._summary.pack(anchor="w", pady=(9, 0))

    def refresh(self) -> None:
        type_id = self._type_by_name.get(self._type.get())
        state = "Todos" if self._state.get() == "Todos" else self._state.get().upper()
        rows = list_parking(self._search.get(), state, type_id)
        for item in self._table.get_children():
            self._table.delete(item)
        for row in rows:
            dimensions = "—"
            if row["ancho_m"] is not None or row["largo_m"] is not None:
                width = f"{row['ancho_m']:.2f}" if row["ancho_m"] is not None else "—"
                length = f"{row['largo_m']:.2f}" if row["largo_m"] is not None else "—"
                dimensions = f"{width} × {length} m"
            location = " · ".join(value for value in (row["nivel"], row["zona"], row["ubicacion"]) if value) or "—"
            self._table.insert(
                "", "end", iid=str(row["id"]),
                values=(row["codigo"], row["tipo"], location, dimensions,
                        "Discapacidad" if row["es_accesible"] else "—", row["observaciones"], row["estado"].title()),
            )
        self._summary.configure(text=f"{len(rows):,} espacio(s) en esta consulta".replace(",", "."))

    def _create(self) -> None:
        ParkingDialog(self, self._types, on_save=self.refresh)

    def _import_csv(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self, title="Seleccionar inventario de parqueaderos",
            filetypes=(("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")),
        )
        if not filename:
            return
        try:
            rows = preview_parking_csv(filename)
        except ValueError as exc:
            messagebox.showerror("No se pudo revisar el CSV", str(exc), parent=self)
            return
        ParkingImportPreview(self, rows, self.refresh)

    def _edit_selected(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar parqueadero", "Seleccione primero un parqueadero de la tabla.", parent=self)
            return
        row = self._table.item(selected[0], "values")
        from nova_app.services.parking_service import get_parking
        try:
            values = get_parking(int(selected[0]))
        except ValueError as exc:
            messagebox.showerror("Registro no disponible", str(exc), parent=self)
            self.refresh()
            return
        ParkingDialog(self, self._types, values, self.refresh)

    def _delete_selected(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar parqueadero", "Seleccione primero un parqueadero de la tabla.", parent=self)
            return
        values = self._table.item(selected[0], "values")
        code = values[0]
        if not messagebox.askyesno(
            "Eliminar parqueadero",
            f"¿Eliminar el parqueadero {code}? Los espacios vinculados a sorteos o asignaciones hist\u00f3ricas se conservan.",
            parent=self,
        ):
            return
        try:
            delete_parking(int(selected[0]))
        except ValueError as exc:
            messagebox.showerror("No se pudo eliminar", str(exc), parent=self)
            return
        self.refresh()


class ParkingImportPreview(tk.Toplevel):
    def __init__(self, master: tk.Misc, rows: list[ParkingImportRow], on_import) -> None:
        super().__init__(master)
        self._rows = rows
        self._on_import = on_import
        self.title("Vista previa de parqueaderos")
        self.geometry("1040x530")
        self.minsize(850, 430)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        valid = sum(row.valid for row in rows)
        ttk.Label(
            self, text=f"Vista previa · {valid} válido(s) · {len(rows) - valid} con error",
            style="Section.TLabel",
        ).pack(anchor="w", padx=18, pady=(16, 10))
        frame = ttk.Frame(self, padding=(18, 0, 18, 0))
        frame.pack(fill="both", expand=True)
        columns = ("line", "code", "type", "zone", "size", "accessible", "observation", "result")
        self._table = ttk.Treeview(frame, columns=columns, show="headings")
        for column, label, width in (
            ("line", "FILA", 50), ("code", "CÓDIGO", 130), ("type", "TIPO", 185),
            ("zone", "ZONA", 105), ("size", "TAMAÑO", 90), ("accessible", "PRIORIDAD", 100),
            ("observation", "OBSERVACIÓN", 135), ("result", "VALIDACIÓN", 340),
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
                values=(row.line, row.code, row.type_name, row.zone, row.size,
                        "Discapacidad" if row.accessible else "—", row.observation,
                        "Lista para importar" if row.valid else row.issue),
                tags=() if row.valid else ("invalid",),
            )
        footer = ttk.Frame(self, padding=18)
        footer.pack(fill="x")
        ttk.Button(footer, text="Guardar reporte de errores", command=self._save_errors).pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(
            footer, text=f"Importar {valid} parqueadero(s)", style="Accent.TButton",
            state="normal" if valid else "disabled", command=self._import,
        ).pack(side="right")

    def _import(self) -> None:
        valid = sum(row.valid for row in self._rows)
        if not messagebox.askyesno(
            "Confirmar importación", f"Se agregarán {valid} parqueadero(s) disponibles. ¿Continuar?", parent=self
        ):
            return
        try:
            imported = import_valid_parking(self._rows)
        except ValueError as exc:
            messagebox.showerror("No se pudo importar", str(exc), parent=self)
            return
        self._on_import()
        messagebox.showinfo("Importación completada", f"Se importaron {imported} parqueadero(s).", parent=self)
        self.destroy()

    def _save_errors(self) -> None:
        errors = [row for row in self._rows if not row.valid]
        if not errors:
            messagebox.showinfo("Sin errores", "Todos los registros del archivo son válidos.", parent=self)
            return
        destination = filedialog.asksaveasfilename(
            parent=self, title="Guardar errores de parqueaderos", defaultextension=".csv",
            initialfile="errores_parqueaderos.csv", filetypes=(("Archivos CSV", "*.csv"),),
        )
        if destination:
            try:
                write_parking_import_error_report(destination, errors)
            except OSError as exc:
                messagebox.showerror("No se pudo guardar el reporte", str(exc), parent=self)
                return
            messagebox.showinfo("Reporte guardado", f"Se guardó el reporte en:\n{destination}", parent=self)


class ParkingDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, types: list[dict], current: dict | None = None, on_save=None) -> None:
        super().__init__(master)
        self._current = current or {}
        self._on_save = on_save
        self.title("Editar parqueadero" if current else "Nuevo parqueadero")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        self._code = tk.StringVar(value=self._current.get("codigo", ""))
        self._level = tk.StringVar(value=self._current.get("nivel", ""))
        self._zone = tk.StringVar(value=self._current.get("zona", ""))
        self._location = tk.StringVar(value=self._current.get("ubicacion", ""))
        self._type_names = {item["id"]: item["nombre"] for item in types}
        self._type = tk.StringVar(value=self._type_names.get(self._current.get("tipo_parqueadero_id"), ""))
        self._width = tk.StringVar(value=self._value("ancho_m"))
        self._length = tk.StringVar(value=self._value("largo_m"))
        self._height = tk.StringVar(value=self._value("altura_max_m"))
        self._restrictions = tk.StringVar(value=self._current.get("restricciones", ""))
        self._observations = tk.StringVar(value=self._current.get("observaciones", ""))
        self._state = tk.StringVar(value=self._current.get("estado", "DISPONIBLE"))
        self._accessible = tk.BooleanVar(value=bool(self._current.get("es_accesible", 0)))

        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Datos del espacio", style="Section.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 12))
        self._entry(body, 1, 0, "Código", self._code)
        self._entry(body, 1, 2, "Nivel / sótano", self._level)
        self._entry(body, 2, 0, "Zona", self._zone)
        self._entry(body, 2, 2, "Ubicación", self._location)
        ttk.Label(body, text="Tipo", style="Subtitle.TLabel").grid(row=3, column=0, sticky="w", pady=7)
        ttk.Combobox(body, textvariable=self._type, values=tuple(self._type_names.values()), state="readonly", width=23).grid(row=3, column=1, sticky="ew", padx=(0, 14), pady=7)
        ttk.Label(body, text="Estado", style="Subtitle.TLabel").grid(row=3, column=2, sticky="w", pady=7)
        ttk.Combobox(body, textvariable=self._state, values=("DISPONIBLE", "RESERVADO", "INHABILITADO"), state="readonly", width=22).grid(row=3, column=3, sticky="ew", pady=7)
        self._entry(body, 4, 0, "Ancho (m)", self._width)
        self._entry(body, 4, 2, "Largo (m)", self._length)
        self._entry(body, 5, 0, "Altura máxima (m)", self._height)
        self._entry(body, 5, 2, "Restricciones", self._restrictions)
        self._entry(body, 6, 0, "Observaciones", self._observations, span=3)
        ttk.Checkbutton(
            body, text="Cupo prioritario para discapacidad", variable=self._accessible,
        ).grid(row=7, column=0, columnspan=4, sticky="w", pady=(5, 0))
        ttk.Label(body, text="Deje dimensiones vacías si no se conocen; si se informan, deben ser mayores que cero.", style="Subtitle.TLabel").grid(row=8, column=0, columnspan=4, sticky="w", pady=(3, 4))
        buttons = ttk.Frame(body)
        buttons.grid(row=9, column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar", style="Accent.TButton", command=self._save).pack(side="right")
        for col in (1, 3):
            body.columnconfigure(col, weight=1)
        self._center(master)

    def _value(self, field: str) -> str:
        value = self._current.get(field)
        return "" if value is None else str(value)

    @staticmethod
    def _entry(parent: ttk.Frame, row: int, col: int, label: str, variable: tk.StringVar, span: int = 1) -> None:
        ttk.Label(parent, text=label, style="Subtitle.TLabel").grid(row=row, column=col, sticky="w", pady=7, padx=(0, 10))
        ttk.Entry(parent, textvariable=variable, width=23).grid(row=row, column=col + 1, columnspan=span, sticky="ew", pady=7, padx=(0, 14) if col == 0 else 0)

    def _save(self) -> None:
        type_name = self._type.get()
        type_id = next((item_id for item_id, name in self._type_names.items() if name == type_name), None)
        if type_id is None:
            messagebox.showerror("Tipo requerido", "Seleccione el tipo de parqueadero.", parent=self)
            return
        try:
            save_parking(
                parking_id=self._current.get("id"), code=self._code.get(), level=self._level.get(),
                zone=self._zone.get(), location=self._location.get(), type_id=type_id,
                width=self._width.get(), length=self._length.get(), max_height=self._height.get(),
                restrictions=self._restrictions.get(), observations=self._observations.get(),
                state=self._state.get(), accessible=self._accessible.get(),
            )
        except ValueError as exc:
            messagebox.showerror("Revise los datos", str(exc), parent=self)
            return
        except Exception as exc:
            messagebox.showerror("No se pudo guardar", f"Ocurrió un error al guardar el parqueadero.\n{exc}", parent=self)
            return
        if self._on_save:
            self._on_save()
        self.destroy()

    def _center(self, master: tk.Misc) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")
