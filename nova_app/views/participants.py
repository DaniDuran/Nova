"""Selección manual de participantes y carga de inscripción CSV."""

from __future__ import annotations

import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from nova_app.config.settings import COLORS
from nova_app.views.bulk_delete import select_all_visible
from nova_app.services.cycle_service import list_cycles
from nova_app.services.participants_service import (
    ParticipantImportRow,
    delete_participations,
    import_participants,
    list_participants,
    preview_participants_csv,
    set_resident_type,
    set_disability_priority,
    set_participation,
)
from nova_app.views.cycles import CycleDialog


class ParticipantsView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._cycles: dict[str, int] = {}
        self._cycle_label = tk.StringVar()
        self._resident_type = tk.StringVar(value="PROPIETARIO")
        self._search = tk.StringVar()
        self._filter = tk.StringVar(value="Todos")
        self._search_after_id: str | None = None
        self._render_after_id: str | None = None
        self._render_generation = 0
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 14))
        ttk.Label(header, text="Participantes", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Clasifique cada participante como propietario o arrendatario y registre la prioridad por discapacidad.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))

        cycle_bar = ttk.Frame(self)
        cycle_bar.pack(fill="x", pady=(0, 10))
        ttk.Label(cycle_bar, text="Ciclo", style="Subtitle.TLabel").pack(side="left", padx=(0, 8))
        self._cycle_picker = ttk.Combobox(cycle_bar, textvariable=self._cycle_label, state="readonly", width=44)
        self._cycle_picker.pack(side="left")
        self._cycle_picker.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(cycle_bar, text="Crear ciclo", command=self._create_cycle).pack(side="left", padx=(8, 0))
        ttk.Label(cycle_bar, text="Tipo para selección", style="Subtitle.TLabel").pack(side="left", padx=(14, 6))
        ttk.Combobox(
            cycle_bar, textvariable=self._resident_type,
            values=("PROPIETARIO", "ARRENDATARIO"), state="readonly", width=16,
        ).pack(side="left")
        ttk.Button(cycle_bar, text="Editar participante", command=self._edit_resident_type).pack(side="left", padx=(8, 0))
        ttk.Button(cycle_bar, text="Importar CSV", command=self._import_csv).pack(side="right")

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Label(toolbar, text="Buscar", style="Subtitle.TLabel").pack(side="left", padx=(0, 7))
        search = ttk.Entry(toolbar, textvariable=self._search, width=24)
        search.pack(side="left", padx=(0, 9))
        search.bind("<KeyRelease>", self._schedule_search_refresh)
        filter_box = ttk.Combobox(
            toolbar, textvariable=self._filter,
            values=("Todos", "Participan", "No participan", "Propietarios", "Arrendatarios", "Prioridad discapacidad"),
            state="readonly", width=24,
        )
        filter_box.pack(side="left")
        filter_box.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        ttk.Button(toolbar, text="Quitar prioridad", command=lambda: self._set_priority(False)).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Prioridad discapacidad", command=lambda: self._set_priority(True)).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Seleccionar todo", command=lambda: select_all_visible(self._table)).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Quitar inscripci\u00f3n", command=self._delete_selected).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Excluir", command=lambda: self._set_participation(False)).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Aplicar tipo", command=self._set_resident_type).pack(side="right", padx=(7, 0))
        ttk.Button(toolbar, text="Inscribir seleccionadas", style="Accent.TButton", command=lambda: self._set_participation(True)).pack(side="right")

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        columns = ("tower", "apartment", "participates", "resident_type", "priority", "state", "observations")
        self._table = ttk.Treeview(frame, columns=columns, show="headings", selectmode="extended")
        for column, label, width in (
            ("tower", "TORRE", 115), ("apartment", "APARTAMENTO", 115), ("participates", "PARTICIPA", 105),
            ("resident_type", "TIPO RESIDENTE", 135), ("priority", "DISCAPACIDAD", 120),
            ("state", "UNIDAD", 105), ("observations", "OBSERVACIONES", 250),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        self._table.tag_configure("inactive", foreground="#8A969E")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._table.bind("<Double-1>", lambda _event: self._edit_resident_type())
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

    def refresh(self, preferred_cycle_id: int | None = None) -> None:
        self._cancel_pending_render()
        self._refresh_cycles(preferred_id=preferred_cycle_id)
        cycle_id = self._cycles.get(self._cycle_label.get())
        if cycle_id is None:
            self._table.delete(*self._table.get_children())
            self._summary.configure(text="Cree un ciclo para comenzar a registrar participantes.")
            return
        rows = list_participants(cycle_id, self._search.get(), self._filter.get())
        participation_count = sum(row["participa"] for row in rows)
        self._table.delete(*self._table.get_children())
        self._render_generation += 1
        generation = self._render_generation
        self._summary.configure(text=f"Cargando {len(rows)} unidad(es)…")
        if rows:
            self._insert_participant_batch(rows, 0, participation_count, generation)
        else:
            self._summary.configure(text="0 unidad(es) · 0 participante(s) en esta consulta")

    def _insert_participant_batch(
        self, rows: list[dict], start: int, participation_count: int, generation: int,
    ) -> None:
        self._render_after_id = None
        if generation != self._render_generation:
            return
        end = min(start + 120, len(rows))
        for row in rows[start:end]:
            self._table.insert(
                "", "end", iid=str(row["id"]),
                values=(row["torre"], row["apartamento"], "Sí" if row["participa"] else "No",
                        row["tipo_residente"].title() if row["tipo_residente"] else "—",
                        "Sí" if row["prioridad_discapacidad"] else "No",
                        row["estado"].title(), row["observaciones"]),
                tags=("inactive",) if row["estado"] == "INACTIVA" else (),
            )
        if end < len(rows):
            self._render_after_id = self.after(
                1, lambda: self._insert_participant_batch(rows, end, participation_count, generation),
            )
        else:
            self._summary.configure(
                text=f"{len(rows)} unidad(es) · {participation_count} participante(s) en esta consulta",
            )

    def _schedule_search_refresh(self, _event=None) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except tk.TclError:
                pass
        self._search_after_id = self.after(250, self._run_search_refresh)

    def _run_search_refresh(self) -> None:
        self._search_after_id = None
        self.refresh()

    def _cancel_pending_render(self) -> None:
        self._render_generation += 1
        if self._render_after_id is not None:
            try:
                self.after_cancel(self._render_after_id)
            except tk.TclError:
                pass
            self._render_after_id = None

    def on_hide(self) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except tk.TclError:
                pass
            self._search_after_id = None
        self._cancel_pending_render()

    def _selected_ids(self) -> tuple[int | None, list[int]]:
        cycle_id = self._cycles.get(self._cycle_label.get())
        ids = [int(item) for item in self._table.selection()]
        if cycle_id is None:
            messagebox.showinfo("Ciclo requerido", "Cree o seleccione un ciclo abierto.", parent=self)
            return None, []
        if not ids:
            messagebox.showinfo("Selección requerida", "Seleccione una o más unidades de la tabla.", parent=self)
        return cycle_id, ids

    def _set_participation(self, participates: bool) -> None:
        cycle_id, ids = self._selected_ids()
        if cycle_id is None or not ids:
            return
        try:
            set_participation(cycle_id, ids, participates, resident_type=self._resident_type.get())
        except ValueError as exc:
            messagebox.showerror("No se pudo actualizar", str(exc), parent=self)
            return
        self.refresh()

    def _set_resident_type(self) -> None:
        cycle_id, ids = self._selected_ids()
        if cycle_id is None or not ids:
            return
        try:
            set_resident_type(cycle_id, ids, self._resident_type.get())
        except ValueError as exc:
            messagebox.showerror("No se pudo actualizar", str(exc), parent=self)
            return
        self.refresh()

    def _edit_resident_type(self) -> None:
        cycle_id, ids = self._selected_ids()
        if cycle_id is None or not ids:
            return
        if len(ids) != 1:
            messagebox.showinfo(
                "Editar participante",
                "Para editar, seleccione una sola fila. Para cambiar varias, elija el tipo y pulse Aplicar tipo.",
                parent=self,
            )
            return
        values = self._table.item(str(ids[0]), "values")
        current_type = str(values[3]).upper()
        if current_type not in ("PROPIETARIO", "ARRENDATARIO"):
            current_type = "PROPIETARIO"
        ResidentTypeDialog(
            self, cycle_id, ids[0], f"{values[0]} - {values[1]}", current_type, self.refresh,
        )

    def _delete_selected(self) -> None:
        cycle_id, ids = self._selected_ids()
        if cycle_id is None or not ids:
            return
        if not messagebox.askyesno(
            "Quitar inscripci\u00f3n",
            f"¿Eliminar las inscripciones de {len(ids)} unidad(es) del ciclo abierto? Las unidades y sus veh\u00edculos no se eliminar\u00e1n.",
            parent=self,
        ):
            return
        try:
            delete_participations(cycle_id, ids)
        except ValueError as exc:
            messagebox.showerror("No se pudieron quitar las inscripciones", str(exc), parent=self)
            return
        self.refresh()

    def _set_priority(self, priority: bool) -> None:
        cycle_id, ids = self._selected_ids()
        if cycle_id is None or not ids:
            return
        try:
            set_disability_priority(cycle_id, ids, priority)
        except ValueError as exc:
            messagebox.showerror("No se pudo actualizar", str(exc), parent=self)
            return
        self.refresh()

    def _create_cycle(self) -> None:
        CycleDialog(self, on_save=self._cycle_created)

    def _cycle_created(self, cycle_id: int) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except tk.TclError:
                pass
            self._search_after_id = None
        self._search.set("")
        self._filter.set("Todos")
        self.refresh(preferred_cycle_id=cycle_id)

    def _import_csv(self) -> None:
        cycle_id = self._cycles.get(self._cycle_label.get())
        if cycle_id is None:
            messagebox.showinfo("Ciclo requerido", "Cree o seleccione un ciclo abierto antes de importar.", parent=self)
            return
        filename = filedialog.askopenfilename(
            parent=self, title="Seleccionar inscripciones CSV",
            filetypes=(("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")),
        )
        if not filename:
            return
        try:
            rows = preview_participants_csv(filename, cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo revisar el CSV", str(exc), parent=self)
            return
        ParticipantImportPreview(self, cycle_id, rows, self.refresh)


class ResidentTypeDialog(tk.Toplevel):
    """Edición explícita del tipo de residente de una unidad inscrita."""

    def __init__(
        self, master: tk.Misc, cycle_id: int, unit_id: int,
        unit_label: str, current_type: str, on_save,
    ) -> None:
        super().__init__(master)
        self._cycle_id = cycle_id
        self._unit_id = unit_id
        self._on_save = on_save
        self.title("Editar participante")
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        body = ttk.Frame(self, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Editar tipo de residente", style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"Unidad: {unit_label}", style="Subtitle.TLabel").pack(anchor="w", pady=(8, 14))
        self._resident_type = tk.StringVar(value=current_type)
        ttk.Label(body, text="Participa como", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 5))
        ttk.Combobox(
            body, textvariable=self._resident_type,
            values=("PROPIETARIO", "ARRENDATARIO"), state="readonly", width=24,
        ).pack(fill="x")
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(18, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar cambio", style="Accent.TButton", command=self._save).pack(side="right")

    def _save(self) -> None:
        try:
            set_resident_type(self._cycle_id, [self._unit_id], self._resident_type.get())
        except ValueError as exc:
            messagebox.showerror("No se pudo actualizar", str(exc), parent=self)
            return
        callback = self._on_save
        parent = self.master
        self.destroy()
        try:
            if parent.winfo_exists():
                parent.after_idle(lambda: callback() if parent.winfo_exists() else None)
        except tk.TclError:
            pass


class ParticipantImportPreview(tk.Toplevel):
    def __init__(self, master: tk.Misc, cycle_id: int, rows: list[ParticipantImportRow], on_import) -> None:
        super().__init__(master)
        self._cycle_id, self._rows, self._on_import = cycle_id, rows, on_import
        self.title("Vista previa de participantes")
        self.geometry("900x490")
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._render_after_id: str | None = None
        valid = sum(row.valid for row in rows)
        ttk.Label(self, text=f"Vista previa · {valid} válido(s) · {len(rows) - valid} con error", style="Section.TLabel").pack(anchor="w", padx=18, pady=(16, 10))
        frame = ttk.Frame(self, padding=(18, 0, 18, 0))
        frame.pack(fill="both", expand=True)
        columns = ("line", "unit", "participates", "resident_type", "disability", "result")
        self._table = ttk.Treeview(frame, columns=columns, show="headings")
        for column, label, width in (
            ("line", "FILA", 55), ("unit", "UNIDAD", 150), ("participates", "PARTICIPA", 90),
            ("resident_type", "TIPO RESIDENTE", 125), ("disability", "DISCAPACIDAD", 105),
            ("result", "VALIDACIÓN", 280),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        self._table.tag_configure("invalid", foreground="#A43D36")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for index, row in enumerate(rows[:120]):
            result = "Lista para importar" if row.valid else row.issue
            self._table.insert(
                "", "end", iid=str(index),
                values=(row.line, f"{row.tower} - {row.apartment}", "Sí" if row.participates else "No",
                        row.resident_type.title(), "Sí" if row.disability else "No", result),
                tags=() if row.valid else ("invalid",),
            )
        if len(rows) > 120:
            self._render_after_id = self.after(1, lambda: self._render_batch(120))
        footer = ttk.Frame(self, padding=18)
        footer.pack(fill="x")
        ttk.Button(footer, text="Guardar errores CSV", command=self._save_errors).pack(side="left")
        ttk.Button(footer, text="Cerrar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text=f"Importar {valid} válida(s)", style="Accent.TButton", state="normal" if valid else "disabled", command=self._import).pack(side="right")

    def _render_batch(self, start: int) -> None:
        self._render_after_id = None
        if not self.winfo_exists():
            return
        end = min(start + 120, len(self._rows))
        for index in range(start, end):
            row = self._rows[index]
            result = "Lista para importar" if row.valid else row.issue
            self._table.insert(
                "", "end", iid=str(index),
                values=(row.line, f"{row.tower} - {row.apartment}", "Sí" if row.participates else "No",
                        row.resident_type.title(), "Sí" if row.disability else "No", result),
                tags=() if row.valid else ("invalid",),
            )
        if end < len(self._rows):
            self._render_after_id = self.after(1, lambda: self._render_batch(end))

    def destroy(self) -> None:
        if self._render_after_id is not None:
            try:
                self.after_cancel(self._render_after_id)
            except tk.TclError:
                pass
            self._render_after_id = None
        super().destroy()

    def _import(self) -> None:
        count = sum(row.valid for row in self._rows)
        if not messagebox.askyesno("Confirmar importación", f"Se guardarán {count} inscripción(es). ¿Continuar?", parent=self):
            return
        try:
            imported = import_participants(self._cycle_id, self._rows)
        except ValueError as exc:
            messagebox.showerror("No se pudo importar", str(exc), parent=self)
            return
        parent = self.master
        callback = self._on_import
        self.destroy()
        try:
            if parent.winfo_exists():
                parent.after_idle(callback)
                messagebox.showinfo(
                    "Importación completada", f"Se importaron {imported} inscripción(es).",
                    parent=parent.winfo_toplevel(),
                )
        except tk.TclError:
            pass

    def _save_errors(self) -> None:
        errors = [row for row in self._rows if row.issue]
        destination = filedialog.asksaveasfilename(
            parent=self, title="Guardar reporte de errores", defaultextension=".csv",
            initialfile="errores_participantes.csv", filetypes=(("Archivos CSV", "*.csv"),),
        )
        if not destination:
            return
        try:
            with Path(destination).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("fila", "torre", "apartamento", "participa", "tipo_residente", "discapacidad", "error"))
                for row in errors:
                    writer.writerow((row.line, row.tower, row.apartment, "SI" if row.participates else "NO",
                                     row.resident_type, "SI" if row.disability else "NO", row.issue))
        except OSError as exc:
            messagebox.showerror("No se pudo guardar el reporte", str(exc), parent=self)
            return
        messagebox.showinfo("Reporte guardado", f"Se guardó el archivo:\n{destination}", parent=self)
