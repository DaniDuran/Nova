"""Listado y alta inicial de ciclos periódicos."""

from __future__ import annotations

from datetime import date
import sqlite3
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from nova_app.config.settings import COLORS
from nova_app.services.cycle_service import (
    close_completed_cycle,
    close_cycle_registrations,
    create_cycle,
    delete_cycle,
    list_cycles,
    reopen_cycle_registrations,
)
from nova_app.services.logging_service import get_app_logger, get_log_file_path
from nova_app.views.bulk_delete import select_all_visible


_logger = get_app_logger("cycles.ui")


class CyclesView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 18))
        ttk.Label(header, text="Ciclos y sorteos", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Cada convocatoria conserva sus propias inscripciones y resultados.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 12))
        ttk.Button(toolbar, text="Crear ciclo", style="Accent.TButton", command=self._create).pack(side="right")
        ttk.Button(toolbar, text="Cerrar ciclo ejecutado", command=self._close_completed).pack(side="right", padx=(0, 8))
        ttk.Button(toolbar, text="Cerrar inscripciones", command=self._close_registration).pack(side="right", padx=(0, 8))
        ttk.Button(toolbar, text="Reabrir inscripciones", command=self._reopen_registration).pack(side="right", padx=(0, 8))
        ttk.Button(toolbar, text="Seleccionar todo", command=lambda: select_all_visible(self._table)).pack(side="right", padx=(0, 8))
        ttk.Button(toolbar, text="Eliminar ciclos", command=self._delete).pack(side="right", padx=(0, 8))
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        self._table = ttk.Treeview(frame, columns=("name", "start", "close", "state"), show="headings", selectmode="extended")
        for column, label, width in (
            ("name", "CICLO", 340), ("start", "INICIO", 160),
            ("close", "CIERRE DE INSCRIPCIONES", 205), ("state", "ESTADO", 180),
        ):
            self._table.heading(column, text=label)
            self._table.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        self._table.configure(yscrollcommand=scrollbar.set)
        self._table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._summary = ttk.Label(self, style="Subtitle.TLabel")
        self._summary.pack(anchor="w", pady=(9, 0))

    def refresh(self) -> None:
        rows = list_cycles()
        _logger.info("Listado de ciclos actualizado; cantidad=%s.", len(rows))
        for item in self._table.get_children():
            self._table.delete(item)
        for row in rows:
            self._table.insert(
                "", "end", iid=str(row["id"]),
                values=(row["nombre"], row["fecha_inicio"] or "—", row["fecha_cierre_inscripcion"] or "—", row["estado"].replace("_", " ").title()),
            )
        self._summary.configure(text=f"{len(rows)} ciclo(s) registrado(s)")

    def _create(self) -> None:
        _logger.info("Se abrió el formulario para crear un ciclo desde la pantalla de ciclos.")
        CycleDialog(self, on_save=lambda _cycle_id: self.refresh())

    def _selected_cycle(self) -> tuple[int, str] | None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar ciclo", "Seleccione un ciclo de la tabla.", parent=self)
            return None
        if len(selected) > 1:
            messagebox.showinfo("Selección múltiple", "Esta acción requiere seleccionar un solo ciclo.", parent=self)
            return None
        item_id = int(selected[0])
        row = next((row for row in list_cycles() if row["id"] == item_id), None)
        if row is None:
            messagebox.showerror("Ciclo no disponible", "El ciclo seleccionado ya no existe.", parent=self)
            self.refresh()
            return None
        return item_id, row["estado"]

    def _close_registration(self) -> None:
        selected = self._selected_cycle()
        if selected is None:
            return
        cycle_id, state = selected
        if state != "ABIERTO":
            messagebox.showinfo("Estado del ciclo", "Solo se cierran inscripciones de un ciclo abierto.", parent=self)
            return
        if not messagebox.askyesno("Cerrar inscripciones", "Después de cerrar, no se podrán cambiar participantes ni vehículos. ¿Continuar?", parent=self):
            return
        try:
            close_cycle_registrations(cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo cerrar", str(exc), parent=self)
            return
        self.refresh()

    def _reopen_registration(self) -> None:
        selected = self._selected_cycle()
        if selected is None:
            return
        cycle_id, state = selected
        if state != "INSCRIPCIONES_CERRADAS":
            messagebox.showinfo(
                "Estado del ciclo", "Seleccione un ciclo con inscripciones cerradas y sin sorteo.", parent=self,
            )
            return
        if not messagebox.askyesno(
            "Reabrir inscripciones",
            "Se podrán volver a cambiar los participantes y sus vehículos. ¿Continuar?",
            parent=self,
        ):
            return
        try:
            reopen_cycle_registrations(cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudieron reabrir", str(exc), parent=self)
            return
        self.refresh()

    def _close_completed(self) -> None:
        selected = self._selected_cycle()
        if selected is None:
            return
        cycle_id, state = selected
        if state != "EJECUTADO":
            messagebox.showinfo("Estado del ciclo", "Solo se cierra un ciclo después de ejecutar sus asignaciones.", parent=self)
            return
        if not messagebox.askyesno("Cerrar ciclo", "El historial se conservará y el siguiente ciclo podrá iniciar una nueva convocatoria. ¿Continuar?", parent=self):
            return
        try:
            close_completed_cycle(cycle_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo cerrar", str(exc), parent=self)
            return
        self.refresh()

    def _delete(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo("Seleccionar ciclos", "Seleccione uno o varios ciclos de la tabla.", parent=self)
            return
        if len(selected) == 1:
            self._delete_one()
            return

        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user or user.get("rol") != "ADMINISTRADOR":
            messagebox.showerror("Permiso requerido", "Solo un administrador puede eliminar ciclos.", parent=self)
            return
        cycles_by_id = {row["id"]: row for row in list_cycles()}
        selected_cycles = [cycles_by_id[int(item_id)] for item_id in selected if int(item_id) in cycles_by_id]
        if len(selected_cycles) != len(selected):
            self.refresh()
            messagebox.showerror("Ciclos no disponibles", "Uno o más ciclos seleccionados ya no existen.", parent=self)
            return
        names = "\n".join(f"• {row['nombre']}" for row in selected_cycles[:8])
        if len(selected_cycles) > 8:
            names += f"\n• y {len(selected_cycles) - 8} ciclo(s) más."
        if not messagebox.askyesno(
            "Eliminar ciclos",
            f"Se eliminarán permanentemente {len(selected_cycles)} ciclos y sus inscripciones, sorteos, "
            f"resultados, aprobaciones y asignaciones. Los eventos de auditoría se conservarán sin vínculo.\n\n"
            f"{names}\n\nEsta acción no se puede deshacer. ¿Continuar?",
            icon="warning", parent=self,
        ):
            return
        confirmation = simpledialog.askstring(
            "Confirmación final",
            f"Escriba ELIMINAR para borrar {len(selected_cycles)} ciclos y sus resultados:", parent=self,
        )
        if confirmation is None or confirmation.strip().upper() != "ELIMINAR":
            messagebox.showinfo("Eliminación cancelada", "La confirmación no coincide. No se borró nada.", parent=self)
            return

        deleted = 0
        blocked: list[tuple[str, str]] = []
        for cycle in selected_cycles:
            try:
                delete_cycle(cycle["id"])
            except (ValueError, sqlite3.Error) as exc:
                blocked.append((cycle["nombre"], " ".join(str(exc).split())))
            else:
                deleted += 1
        self.refresh()
        if blocked:
            details = "\n".join(f"• {name}: {reason}" for name, reason in blocked[:5])
            if len(blocked) > 5:
                details += f"\n• y {len(blocked) - 5} ciclo(s) más."
            messagebox.showwarning(
                "Eliminación parcial",
                f"Se eliminaron {deleted} de {len(selected_cycles)} ciclos. "
                f"{len(blocked)} no se pudieron eliminar:\n{details}", parent=self,
            )
        else:
            messagebox.showinfo("Ciclos eliminados", f"Se eliminaron {deleted} ciclos.", parent=self)

    def _delete_one(self) -> None:
        selected = self._selected_cycle()
        if selected is None:
            return
        cycle_id, _state = selected
        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user or user.get("rol") != "ADMINISTRADOR":
            messagebox.showerror("Permiso requerido", "Solo un administrador puede eliminar ciclos.", parent=self)
            return
        cycle = next((row for row in list_cycles() if row["id"] == cycle_id), None)
        if cycle is None:
            self.refresh()
            messagebox.showerror("Ciclo no disponible", "El ciclo seleccionado ya no existe.", parent=self)
            return
        if not messagebox.askyesno(
            "Eliminar ciclo",
            f"Se eliminará permanentemente el ciclo «{cycle['nombre']}» y sus inscripciones, sorteos, "
            "resultados, aprobaciones y asignaciones. Los eventos de auditoría se conservarán sin vínculo "
            "al ciclo. Las unidades, vehículos y parqueaderos se mantienen. Esta acción no se puede deshacer. ¿Continuar?",
            icon="warning",
            parent=self,
        ):
            return
        confirmation = simpledialog.askstring(
            "Confirmación final",
            f"Escriba ELIMINAR para borrar el ciclo «{cycle['nombre']}» y sus resultados:", parent=self,
        )
        if confirmation is None:
            return
        if confirmation.strip().upper() != "ELIMINAR":
            messagebox.showinfo("Eliminación cancelada", "La palabra de confirmación no coincide. No se borró nada.", parent=self)
            return
        try:
            summary = delete_cycle(cycle_id)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("No se pudo eliminar", str(exc), parent=self)
            return
        self.refresh()
        messagebox.showinfo(
            "Ciclo eliminado",
            f"Se eliminó «{summary['name']}» junto con {summary['draws']} sorteo(s), "
            f"{summary['assignments']} asignación(es) y {summary['approvals']} aprobación(es).",
            parent=self,
        )


class CycleDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, on_save=None) -> None:
        super().__init__(master)
        self._on_save = on_save
        self.title("Crear ciclo de asignación")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._close_dialog)
        self._cycle_name = tk.StringVar(value=f"Ciclo {date.today().year}")
        self._start = tk.StringVar(value=date.today().isoformat())
        self._close = tk.StringVar()
        self._observations = tk.StringVar()
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Nueva convocatoria", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 13))
        for row, label, variable in (
            (1, "Nombre", self._cycle_name), (2, "Fecha de inicio (AAAA-MM-DD)", self._start),
            (3, "Cierre de inscripciones (opcional)", self._close), (4, "Observaciones", self._observations),
        ):
            ttk.Label(body, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", pady=7, padx=(0, 16))
            ttk.Entry(body, textvariable=variable, width=36).grid(row=row, column=1, sticky="ew", pady=7)
        ttk.Label(
            body, text="El ciclo queda abierto para registrar participantes. La ejecución requiere revisión y aprobación posteriores.",
            style="Subtitle.TLabel", wraplength=430,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(5, 10))
        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, columnspan=2, sticky="e")
        ttk.Button(buttons, text="Cancelar", command=self._close_dialog).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Crear ciclo", style="Accent.TButton", command=self._save).pack(side="right")
        body.columnconfigure(1, weight=1)
        self._center(master)

    def _save(self) -> None:
        cycle_name = self._cycle_name.get().strip()
        _logger.info(
            "Inicio de creación de ciclo desde la interfaz; nombre=%r, inicio=%r, cierre_inscripcion=%r.",
            cycle_name, self._start.get().strip(), self._close.get().strip(),
        )
        try:
            cycle_id = create_cycle(cycle_name, self._start.get(), self._close.get(), self._observations.get())
        except Exception as exc:
            self._release_grab()
            _logger.exception("Error al crear el ciclo desde la interfaz; nombre=%r.", cycle_name)
            messagebox.showerror(
                "No se pudo crear el ciclo",
                f"{exc}\n\nRegistro detallado: {get_log_file_path()}",
                parent=self,
            )
            return
        _logger.info("Creación de ciclo completada desde la interfaz; ciclo_id=%s, nombre=%r.", cycle_id, cycle_name)
        callback = self._on_save
        parent = self.master
        self._close_dialog()
        if callback:
            try:
                if parent.winfo_exists():
                    parent.after_idle(lambda: self._run_save_callback(parent, callback, cycle_id))
            except tk.TclError:
                pass

    @staticmethod
    def _run_save_callback(parent: tk.Misc, callback, cycle_id: int) -> None:
        if not parent.winfo_exists():
            return
        try:
            _logger.info("Inicio de actualización de pantalla después de crear ciclo; ciclo_id=%s.", cycle_id)
            callback(cycle_id)
            _logger.info("Actualización de pantalla completada después de crear ciclo; ciclo_id=%s.", cycle_id)
        except Exception as exc:
            _logger.exception(
                "El ciclo se creó, pero falló la actualización de pantalla; ciclo_id=%s.", cycle_id,
            )
            messagebox.showerror(
                "Ciclo creado; error al actualizar",
                f"El ciclo se creó correctamente, pero no se pudo actualizar la pantalla.\n\n"
                f"Detalle: {exc}\n\nRegistro detallado: {get_log_file_path()}",
                parent=parent.winfo_toplevel(),
            )

    def _close_dialog(self) -> None:
        self._release_grab()
        self.destroy()

    def _release_grab(self) -> None:
        try:
            if self.grab_current() == self:
                self.grab_release()
        except tk.TclError:
            pass

    def _center(self, master: tk.Misc) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")
