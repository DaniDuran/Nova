"""Pantalla de consulta, mantenimiento e importación CSV de unidades."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from nova_app.config.settings import COLORS
from nova_app.services.units_service import (
    UnitImportRow,
    create_unit,
    delete_unit,
    get_unit,
    import_valid_units,
    list_units,
    preview_units_csv,
    update_unit,
    write_import_error_report,
)


class UnitsView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._search = tk.StringVar()
        self._state = tk.StringVar(value="Todos")
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 18))
        ttk.Label(header, text="Unidades residenciales", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Administre apartamentos y cargue unidades desde una plantilla CSV.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 12))
        ttk.Label(toolbar, text="Buscar", style="Subtitle.TLabel").pack(side="left", padx=(0, 7))
        search = ttk.Entry(toolbar, textvariable=self._search, width=28)
        search.pack(side="left", padx=(0, 12))
        search.bind("<KeyRelease>", lambda _event: self.refresh())
        state_filter = ttk.Combobox(
            toolbar, textvariable=self._state, values=("Todos", "Activa", "Inactiva"),
            state="readonly", width=12,
        )
        state_filter.pack(side="left")
        state_filter.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="Importar CSV", command=self._import_csv).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Eliminar", command=self._delete_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Editar", command=self._edit_selected).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Nueva unidad", style="Accent.TButton", command=self._create).pack(side="right")

        table_frame = ttk.Frame(self)
        table_frame.pack(fill="both", expand=True)
        columns = ("tower", "apartment", "state", "observations")
        self._table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self._table.heading("tower", text="TORRE / BLOQUE")
        self._table.heading("apartment", text="APARTAMENTO")
        self._table.heading("state", text="ESTADO")
        self._table.heading("observations", text="OBSERVACIONES")
        self._table.column("tower", width=190, anchor="w")
        self._table.column("apartment", width=150, anchor="w")
        self._table.column("state", width=120, anchor="center")
        self._table.column("observations", width=360, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._table.bind("<Double-1>", lambda _event: self._edit_selected())

        self._summary = ttk.Label(self, style="Subtitle.TLabel")
        self._summary.pack(anchor="w", pady=(9, 0))

    def refresh(self) -> None:
        rows = list_units(self._search.get(), self._state.get())
        for item in self._table.get_children():
            self._table.delete(item)
        for row in rows:
            self._table.insert(
                "", "end", iid=str(row["id"]),
                values=(row["torre"], row["apartamento"], "Activa" if row["estado"] == "ACTIVA" else "Inactiva", row["observaciones"]),
            )
        self._summary.configure(text=f"{len(rows):,} unidad(es) en esta consulta".replace(",", "."))

    def _create(self) -> None:
        UnitDialog(self, on_save=self.refresh)

    def _edit_selected(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar unidad", "Seleccione primero una unidad de la tabla.", parent=self)
            return
        try:
            UnitDialog(self, int(selected[0]), self.refresh)
        except ValueError as exc:
            messagebox.showerror("Unidad no disponible", str(exc), parent=self)
            self.refresh()

    def _delete_selected(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar unidad", "Seleccione primero una unidad de la tabla.", parent=self)
            return
        values = self._table.item(selected[0], "values")
        label = f"{values[0]} - {values[1]}"
        if not messagebox.askyesno(
            "Eliminar unidad",
            f"¿Eliminar la unidad {label}? Solo se puede eliminar si no tiene veh\u00edculos, inscripciones ni historial asociado.",
            parent=self,
        ):
            return
        try:
            delete_unit(int(selected[0]))
        except ValueError as exc:
            messagebox.showerror("No se pudo eliminar", str(exc), parent=self)
            return
        self.refresh()

    def _import_csv(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self, title="Seleccionar archivo de unidades",
            filetypes=(("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")),
        )
        if not filename:
            return
        try:
            rows = preview_units_csv(filename)
        except ValueError as exc:
            messagebox.showerror("No se pudo revisar el CSV", str(exc), parent=self)
            return
        ImportPreviewDialog(self, rows, self.refresh)


class UnitDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, unit_id: int | None = None, on_save=None) -> None:
        super().__init__(master)
        self._unit_id = unit_id
        self._on_save = on_save
        self.title("Editar unidad" if unit_id is not None else "Nueva unidad")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        current = get_unit(unit_id) if unit_id is not None else {}
        self._tower = tk.StringVar(value=current.get("torre", ""))
        self._apartment = tk.StringVar(value=current.get("apartamento", ""))
        self._state = tk.StringVar(value="Activa" if current.get("estado", "ACTIVA") == "ACTIVA" else "Inactiva")
        self._observations = tk.StringVar(value=current.get("observaciones", ""))

        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Datos de la unidad", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 15))
        self._field(body, 1, "Torre / bloque", self._tower)
        self._field(body, 2, "Apartamento", self._apartment)
        ttk.Label(body, text="Estado", style="Subtitle.TLabel").grid(row=3, column=0, sticky="w", pady=7)
        state = ttk.Combobox(body, textvariable=self._state, values=("Activa", "Inactiva"), state="readonly", width=32)
        state.grid(row=3, column=1, sticky="ew", pady=7)
        self._field(body, 4, "Observaciones", self._observations)
        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(15, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar", style="Accent.TButton", command=self._save).pack(side="right")
        body.columnconfigure(1, weight=1)
        self.bind("<Return>", lambda _event: self._save())
        self._center(master)

    @staticmethod
    def _field(parent: ttk.Frame, row: int, label: str, variable: tk.StringVar) -> None:
        ttk.Label(parent, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", pady=7, padx=(0, 18))
        ttk.Entry(parent, textvariable=variable, width=35).grid(row=row, column=1, sticky="ew", pady=7)

    def _save(self) -> None:
        try:
            if self._unit_id is None:
                create_unit(self._tower.get(), self._apartment.get(), self._observations.get())
            else:
                update_unit(
                    self._unit_id, self._tower.get(), self._apartment.get(),
                    "ACTIVA" if self._state.get() == "Activa" else "INACTIVA", self._observations.get(),
                )
        except ValueError as exc:
            messagebox.showerror("Revise los datos", str(exc), parent=self)
            return
        except Exception as exc:
            messagebox.showerror("No se pudo guardar", f"Ocurrió un error al guardar la unidad.\n{exc}", parent=self)
            return
        if self._on_save:
            self._on_save()
        self.destroy()

    def _center(self, master: tk.Misc) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")


class ImportPreviewDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, rows: list[UnitImportRow], on_import) -> None:
        super().__init__(master)
        self._rows = rows
        self._on_import = on_import
        self.title("Vista previa de importación")
        self.geometry("790x500")
        self.minsize(650, 390)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        valid_count = sum(row.valid for row in rows)
        invalid_count = len(rows) - valid_count
        ttk.Label(
            self, text=f"Vista previa · {valid_count} válido(s) · {invalid_count} con error",
            style="Section.TLabel",
        ).pack(anchor="w", padx=18, pady=(16, 10))
        frame = ttk.Frame(self, padding=(18, 0, 18, 0))
        frame.pack(fill="both", expand=True)
        self._table = ttk.Treeview(frame, columns=("line", "tower", "apartment", "result"), show="headings")
        for column, label, width in (
            ("line", "FILA", 65), ("tower", "TORRE", 145), ("apartment", "APARTAMENTO", 145), ("result", "VALIDACIÓN", 370),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        self._table.tag_configure("invalid", foreground="#A43D36")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for index, row in enumerate(rows):
            result = "Lista para importar" if row.valid else row.issue
            self._table.insert(
                "", "end", iid=str(index), values=(row.line, row.tower, row.apartment, result),
                tags=() if row.valid else ("invalid",),
            )
        footer = ttk.Frame(self, padding=18)
        footer.pack(fill="x")
        ttk.Button(footer, text="Guardar reporte de errores", command=self._save_error_report).pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(
            footer, text=f"Importar {valid_count} válida(s)", style="Accent.TButton",
            command=self._import, state="normal" if valid_count else "disabled",
        ).pack(side="right")

    def _import(self) -> None:
        valid_count = sum(row.valid for row in self._rows)
        if not messagebox.askyesno(
            "Confirmar importación", f"Se agregarán {valid_count} unidad(es). ¿Desea continuar?", parent=self
        ):
            return
        try:
            imported = import_valid_units(self._rows)
        except Exception as exc:
            messagebox.showerror("Importación fallida", str(exc), parent=self)
            return
        self._on_import()
        messagebox.showinfo("Importación completada", f"Se importaron {imported} unidad(es).", parent=self)
        self.destroy()

    def _save_error_report(self) -> None:
        errors = [row for row in self._rows if row.issue]
        if not errors:
            messagebox.showinfo("Sin errores", "Todos los registros del archivo son válidos.", parent=self)
            return
        destination = filedialog.asksaveasfilename(
            parent=self, title="Guardar reporte de errores", defaultextension=".csv",
            initialfile="errores_importacion_unidades.csv", filetypes=(("Archivos CSV", "*.csv"),),
        )
        if destination:
            try:
                write_import_error_report(destination, errors)
            except OSError as exc:
                messagebox.showerror("No se pudo guardar el reporte", str(exc), parent=self)
                return
            messagebox.showinfo("Reporte guardado", f"Se guardó el reporte en:\n{destination}", parent=self)
