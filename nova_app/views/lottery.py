"""Animación por fases, revisión y aprobación del sorteo."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from nova_app.config.settings import COLORS
from nova_app.services.cycle_service import list_cycles
from nova_app.services.draw_service import (
    approve_draw,
    execute_approved_draw,
    get_draw_summary,
    get_latest_draw_for_cycle,
    invalidate_draw,
    simulate_cycle,
)


class LotteryView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._cycle_label = tk.StringVar()
        self._cycle_map: dict[str, dict] = {}
        self._draw_id: int | None = None
        self._summary: dict | None = None
        self._presentation_events: list[dict] = []
        self._presentation_index = 0
        self._total_parking = 0
        self._available_parking = 0
        self._animated_assignments = 0
        self._paused = False
        self._paused_by_navigation = False
        self._hidden = False
        self._after_id: str | None = None
        self._is_presenting = False
        self._build()
        self._refresh_cycles()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 14))
        ttk.Label(header, text="Sorteo supervisado", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="La animación presenta placa y parqueadero. Los detalles completos quedan disponibles en los reportes.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))

        cycle_row = ttk.Frame(self)
        cycle_row.pack(fill="x", pady=(0, 10))
        ttk.Label(cycle_row, text="Ciclo", style="Subtitle.TLabel").pack(side="left", padx=(0, 8))
        self._cycle_picker = ttk.Combobox(
            cycle_row, textvariable=self._cycle_label, state="readonly", width=42,
        )
        self._cycle_picker.pack(side="left")
        self._cycle_picker.bind("<<ComboboxSelected>>", lambda _event: self._load_selected_cycle())

        self._button_row = ttk.Frame(cycle_row)
        self._button_row.pack(side="right")
        self._simulate_button = ttk.Button(
            self._button_row, text="Iniciar sorteo", style="Accent.TButton", command=self._simulate,
        )
        self._simulate_button.pack(side="left", padx=(7, 0))
        self._pause_button = ttk.Button(
            self._button_row, text="Pausar", command=self._pause, state="disabled",
        )
        self._pause_button.pack(side="left", padx=(7, 0))
        self._continue_button = ttk.Button(
            self._button_row, text="Continuar", command=self._continue, state="disabled",
        )
        self._continue_button.pack(side="left", padx=(7, 0))
        self._show_button = ttk.Button(
            self._button_row, text="Omitir animación", command=self._show_all, state="disabled",
        )
        self._show_button.pack(side="left", padx=(7, 0))

        self._phase_banner = tk.Frame(self, background=COLORS["sidebar"], padx=18, pady=13)
        self._phase_banner.pack(fill="x", pady=(0, 10))
        self._phase_title = tk.StringVar(value="Seleccione un ciclo con inscripciones cerradas")
        self._phase_detail = tk.StringVar(value="La ejecución definitiva requiere aprobación humana.")
        tk.Label(
            self._phase_banner, textvariable=self._phase_title, background=COLORS["sidebar"],
            foreground="#FFFFFF", font=("Segoe UI", 15, "bold"), anchor="w",
        ).pack(anchor="w")
        tk.Label(
            self._phase_banner, textvariable=self._phase_detail, background=COLORS["sidebar"],
            foreground="#C4D0D8", font=("Segoe UI", 9), anchor="w",
        ).pack(anchor="w", pady=(5, 0))
        self._progress = ttk.Progressbar(self, maximum=12, mode="determinate")
        self._progress.pack(fill="x", pady=(0, 11))

        display = ttk.Frame(self)
        display.pack(fill="both", expand=True, pady=(0, 8))
        display.columnconfigure(0, weight=3, uniform="draw_display")
        display.columnconfigure(1, weight=2, uniform="draw_display")
        display.rowconfigure(0, weight=1)

        assignment_card = ttk.Frame(display, style="Card.TFrame", padding=(24, 18))
        assignment_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(assignment_card, text="Asignación actual", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            assignment_card, text="PLACA", style="CardLabel.TLabel",
        ).pack(anchor="center", pady=(25, 3))
        self._plate_label = ttk.Label(
            assignment_card, text="—", style="CardValue.TLabel", anchor="center",
        )
        self._plate_label.pack(fill="x")
        ttk.Label(assignment_card, text="VS", style="Subtitle.TLabel", anchor="center").pack(
            fill="x", pady=7,
        )
        ttk.Label(
            assignment_card, text="PARQUEADERO", style="CardLabel.TLabel",
        ).pack(anchor="center", pady=(0, 3))
        self._parking_label = ttk.Label(
            assignment_card, text="Esperando asignación", style="CardValue.TLabel",
            anchor="center", wraplength=520,
        )
        self._parking_label.pack(fill="x")
        self._assignment_status = ttk.Label(
            assignment_card, text="", style="Body.TLabel", anchor="center",
        )
        self._assignment_status.pack(fill="x", pady=(12, 0))

        availability_card = ttk.Frame(display, style="Card.TFrame", padding=(18, 18))
        availability_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        ttk.Label(availability_card, text="Disponibilidad", style="Section.TLabel").pack(anchor="w")
        self._availability_canvas = tk.Canvas(
            availability_card, width=250, height=225, background=COLORS["surface"],
            highlightthickness=0, borderwidth=0,
        )
        self._availability_canvas.pack(expand=True, pady=(5, 0))
        self._availability_label = ttk.Label(
            availability_card, text="Sin parqueaderos registrados", style="Body.TLabel",
            anchor="center", justify="center",
        )
        self._availability_label.pack(fill="x", pady=(3, 0))

        footer = ttk.Frame(self)
        footer.pack(fill="x", pady=(8, 0))
        self._approve_button = ttk.Button(
            footer, text="Aprobar resultado", command=self._approve, state="disabled",
        )
        self._approve_button.pack(side="right", padx=(8, 0))
        self._execute_button = ttk.Button(
            footer, text="Ejecutar asignaciones definitivas", style="Accent.TButton",
            command=self._execute, state="disabled",
        )
        self._execute_button.pack(side="right")
        self._repeat_button = ttk.Button(
            footer, text="Repetir sorteo (admin)", command=self._repeat, state="disabled",
        )
        self._repeat_button.pack(side="right", padx=(8, 0))

    def _refresh_cycles(self) -> None:
        rows = list_cycles()
        self._cycle_map = {
            f"{row['id']} — {row['nombre']} ({row['estado'].replace('_', ' ').title()})": row
            for row in rows
        }
        self._cycle_picker.configure(values=tuple(self._cycle_map))
        if self._cycle_label.get() not in self._cycle_map:
            preferred = next(
                (label for label, row in self._cycle_map.items() if row["estado"] != "CERRADO"),
                None,
            )
            self._cycle_label.set(preferred or next(iter(self._cycle_map), ""))
        self._load_selected_cycle()

    def refresh(self) -> None:
        self._hidden = False
        if not self._is_presenting:
            self._refresh_cycles()
            return

        selected = self._cycle_map.get(self._cycle_label.get())
        selected_id = selected["id"] if selected else None
        rows = list_cycles()
        refreshed = {
            f"{row['id']} — {row['nombre']} ({row['estado'].replace('_', ' ').title()})": row
            for row in rows
        }
        self._cycle_map = refreshed
        self._cycle_picker.configure(values=tuple(refreshed))
        current_label = next(
            (label for label, row in refreshed.items() if row["id"] == selected_id), None,
        )
        if current_label is not None:
            self._cycle_label.set(current_label)
            if self._paused_by_navigation:
                self._paused = False
                self._paused_by_navigation = False
                self._pause_button.configure(state="normal")
                self._continue_button.configure(state="disabled")
                self._after_id = self.after(1, self._advance_presentation)
            return

        self._stop_playback()
        self._refresh_cycles()

    def on_hide(self) -> None:
        self._hidden = True
        if not self._is_presenting or self._paused:
            return
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._paused = True
        self._paused_by_navigation = True

    def _load_selected_cycle(self) -> None:
        cycle = self._cycle_map.get(self._cycle_label.get())
        draw_id = get_latest_draw_for_cycle(cycle["id"]) if cycle else None
        summary = get_draw_summary(draw_id) if draw_id is not None else None

        self._stop_playback()
        self._draw_id = draw_id
        self._summary = summary
        self._total_parking = int(summary["total_parking"]) if summary else 0
        self._available_parking = self._total_parking
        self._animated_assignments = 0
        self._draw_availability()
        self._set_current_assignment(None)
        self._progress.configure(value=0)
        self._approve_button.configure(state="disabled")
        self._execute_button.configure(state="disabled")
        self._repeat_button.configure(state="disabled")
        self._show_button.configure(state="disabled", text="Omitir animación", command=self._show_all)
        self._pause_button.configure(state="disabled")
        self._continue_button.configure(state="disabled")
        if cycle is None:
            self._phase_title.set("Cree un ciclo para preparar el sorteo")
            self._phase_detail.set("La inscripción requiere un ciclo abierto.")
            self._simulate_button.configure(state="disabled")
            return

        self._simulate_button.configure(
            state="normal" if cycle["estado"] == "INSCRIPCIONES_CERRADAS" else "disabled",
        )
        self._phase_title.set(cycle["nombre"])
        self._phase_detail.set("Cierre las inscripciones para iniciar la animación del sorteo.")
        if summary:
            self._display_saved_summary()

    def _simulate(self) -> None:
        cycle = self._cycle_map.get(self._cycle_label.get())
        if not cycle or cycle["estado"] != "INSCRIPCIONES_CERRADAS":
            return
        if not messagebox.askyesno(
            "Iniciar simulación",
            "Se sortearán primero las fases de propietarios y luego las de arrendatarios. ¿Iniciar?",
            parent=self,
        ):
            return
        try:
            self._draw_id = simulate_cycle(cycle["id"])
            self._summary = get_draw_summary(self._draw_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo simular", str(exc), parent=self)
            return
        self._start_presentation()

    def _start_presentation(self) -> None:
        if not self._summary:
            return
        self._stop_playback()
        self._is_presenting = True
        self._paused_by_navigation = False
        self._presentation_index = 0
        self._total_parking = int(self._summary.get("total_parking", 0))
        self._available_parking = self._total_parking
        self._animated_assignments = 0

        phases = self._summary["phases"]
        results_by_phase: dict[int, list[dict]] = {}
        for result in self._summary["results"]:
            results_by_phase.setdefault(result["phase_order"], []).append(result)
        owners = [phase for phase in phases if phase["codigo"].startswith("PROPIETARIO_")]
        renters = [phase for phase in phases if phase["codigo"].startswith("ARRENDATARIO_")]

        self._presentation_events = [{"kind": "welcome", "role": "propietarios"}]
        self._append_group_events(owners, results_by_phase, "propietarios")
        owner_phase_orders = {phase["orden"] for phase in owners}
        assigned_to_owners = sum(
            1 for result in self._summary["results"]
            if result["phase_order"] in owner_phase_orders and result["estado"] == "ASIGNADO"
        )
        if renters and assigned_to_owners < self._total_parking:
            self._presentation_events.append({"kind": "pause"})
            self._presentation_events.append({"kind": "welcome", "role": "arrendatarios"})
            self._append_group_events(renters, results_by_phase, "arrendatarios")

        self._progress.configure(maximum=max(1, len(phases)), value=0)
        self._pause_button.configure(state="normal")
        self._continue_button.configure(state="disabled")
        self._show_button.configure(state="normal", text="Omitir animación", command=self._show_all)
        self._approve_button.configure(state="disabled")
        self._execute_button.configure(state="disabled")
        self._repeat_button.configure(state="disabled")
        self._draw_availability()
        self._set_current_assignment(None)
        self._advance_presentation()

    def _append_group_events(
        self, phases: list[dict], results_by_phase: dict[int, list[dict]], role: str,
    ) -> None:
        for phase_index, phase in enumerate(phases, start=1):
            self._presentation_events.append({
                "kind": "phase", "phase": phase, "role": role,
                "phase_index": phase_index, "phase_count": len(phases),
            })
            self._presentation_events.extend(
                {"kind": "result", "result": result}
                for result in results_by_phase.get(phase["orden"], [])
                if result.get("estado") == "ASIGNADO"
            )

    def _advance_presentation(self) -> None:
        self._after_id = None
        if not self._is_presenting or self._paused:
            return
        if self._presentation_index >= len(self._presentation_events):
            self._finish_presentation()
            return

        event = self._presentation_events[self._presentation_index]
        self._presentation_index += 1
        delay = 650
        if event["kind"] == "welcome":
            role = event["role"]
            self._phase_title.set(f"¡Bienvenidos, {role}!")
            self._phase_detail.set(f"Inicia el sorteo de asignación para {role}.")
            self._set_current_assignment(None)
            delay = 2600
        elif event["kind"] == "pause":
            self._phase_title.set("Pausa del sorteo")
            self._phase_detail.set(
                "Finalizó la fase de propietarios. Enseguida iniciará la participación de arrendatarios."
            )
            self._continue_button.configure(state="normal")
            delay = 4500
        elif event["kind"] == "phase":
            phase = event["phase"]
            category = phase["nombre"].split("·", 1)[-1].strip()
            self._phase_title.set(
                f"{event['role'].title()} · fase {event['phase_index']} de {event['phase_count']}"
            )
            self._phase_detail.set(category)
            self._progress.configure(value=phase["orden"])
        elif event["kind"] == "result":
            result = event["result"]
            self._set_current_assignment(result)
            if result["estado"] == "ASIGNADO":
                self._animated_assignments += 1
                self._available_parking = max(0, self._total_parking - self._animated_assignments)
                self._draw_availability()
            interval = self._summary.get("configuration", {}).get("assignment_interval_seconds", 4)
            delay = max(1, int(interval)) * 1000

        self._after_id = self.after(delay, self._advance_presentation)

    def _set_current_assignment(self, result: dict | None) -> None:
        if result is None or result.get("estado") != "ASIGNADO":
            self._plate_label.configure(text="—")
            self._parking_label.configure(text="Esperando asignación")
            self._assignment_status.configure(text="")
            return
        self._plate_label.configure(text=result["placa"] or "Sin placa")
        self._parking_label.configure(text=result["parking"] or "Parqueadero asignado")
        self._assignment_status.configure(text="Cupo asignado")

    def _draw_availability(self) -> None:
        canvas = self._availability_canvas
        canvas.delete("all")
        left, top, right, bottom = 20, 8, 220, 208
        total = max(0, self._total_parking)
        available = min(max(0, self._available_parking), total)
        ratio = available / total if total else 0
        canvas.create_oval(left, top, right, bottom, fill="#E6ECEF", outline="")
        if ratio >= 1:
            canvas.create_oval(left, top, right, bottom, fill=COLORS["accent"], outline="")
        elif ratio > 0:
            canvas.create_arc(
                left, top, right, bottom, start=90, extent=360 * ratio,
                style=tk.PIESLICE, fill=COLORS["accent"], outline="",
            )
        canvas.create_text(
            120, 96, text=f"{round(ratio * 100)}%", fill=COLORS["text"],
            font=("Segoe UI", 23, "bold"),
        )
        canvas.create_text(
            120, 126, text="disponible", fill=COLORS["muted"], font=("Segoe UI", 9),
        )
        self._availability_label.configure(
            text=f"{available} de {total} parqueadero(s) disponibles"
            if total else "Sin parqueaderos registrados"
        )

    def _pause(self) -> None:
        if not self._is_presenting or self._paused:
            return
        self._paused = True
        self._paused_by_navigation = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._phase_title.set("Sorteo pausado")
        self._phase_detail.set("Presione Continuar para seguir con la siguiente asignación.")
        self._pause_button.configure(state="disabled")
        self._continue_button.configure(state="normal")

    def _continue(self) -> None:
        if self._is_presenting and self._paused:
            self._paused = False
            self._paused_by_navigation = False
            self._continue_button.configure(state="disabled")
            self._pause_button.configure(state="normal")
            self._advance_presentation()

    def _finish_presentation(self) -> None:
        self._is_presenting = False
        self._paused = False
        self._after_id = None
        if not self._summary:
            return
        self._phase_title.set("Sorteo finalizado")
        self._phase_detail.set("La propuesta está lista para revisión.")
        self._progress.configure(
            maximum=max(1, len(self._summary["phases"])), value=len(self._summary["phases"]),
        )
        self._pause_button.configure(state="disabled")
        self._continue_button.configure(state="disabled")
        self._show_button.configure(
            state="normal", text="Reproducir animación", command=self._start_presentation,
        )
        self._update_review_actions()

    def _display_saved_summary(self) -> None:
        if not self._summary:
            return
        assigned = [row for row in self._summary["results"] if row["estado"] == "ASIGNADO"]
        self._total_parking = int(self._summary.get("total_parking", 0))
        self._animated_assignments = len(assigned)
        self._available_parking = max(0, self._total_parking - len(assigned))
        self._draw_availability()
        last_result = assigned[-1] if assigned else None
        self._set_current_assignment(last_result)
        status = self._summary["draw"]["estado"].replace("_", " ").title()
        self._phase_title.set(f"Simulación lista · {status}")
        self._phase_detail.set("Reproduzca la animación o revise el resultado para continuar.")
        self._progress.configure(
            maximum=max(1, len(self._summary["phases"])), value=len(self._summary["phases"]),
        )
        self._pause_button.configure(state="disabled")
        self._continue_button.configure(state="disabled")
        self._show_button.configure(
            state="normal", text="Reproducir animación", command=self._start_presentation,
        )
        self._update_review_actions()

    def _update_review_actions(self) -> None:
        if not self._summary:
            return
        status = self._summary["draw"]["estado"]
        self._approve_button.configure(state="normal" if status == "PENDIENTE_REVISION" else "disabled")
        self._execute_button.configure(state="normal" if status == "APROBADO" else "disabled")
        user = getattr(self.winfo_toplevel(), "active_user", None)
        can_repeat = bool(
            user and user.get("rol") == "ADMINISTRADOR"
            and status in ("PENDIENTE_REVISION", "APROBADO")
        )
        self._repeat_button.configure(state="normal" if can_repeat else "disabled")

    def _approve(self) -> None:
        if self._draw_id is None or not self._summary:
            return
        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user or user.get("rol") != "ADMINISTRADOR":
            messagebox.showerror("Permiso requerido", "Solo un administrador puede aprobar el resultado.", parent=self)
            return
        if not messagebox.askyesno(
            "Confirmar aprobación", "Se registrará la aprobación de esta simulación. ¿Desea continuar?", parent=self,
        ):
            return
        try:
            approve_draw(self._draw_id, user["nombre_usuario"])
        except ValueError as exc:
            messagebox.showerror("No se pudo aprobar", str(exc), parent=self)
            return
        self._summary = get_draw_summary(self._draw_id)
        self._display_saved_summary()
        messagebox.showinfo(
            "Aprobación registrada", "El resultado quedó aprobado y listo para ejecución definitiva.", parent=self,
        )

    def _execute(self) -> None:
        if self._draw_id is None:
            return
        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user:
            messagebox.showerror("Sesión requerida", "Inicie sesión antes de ejecutar asignaciones.", parent=self)
            return
        confirmation = simpledialog.askstring(
            "Confirmación crítica", "Escriba EJECUTAR para aplicar las asignaciones definitivas:", parent=self,
        )
        if confirmation is None:
            return
        if not messagebox.askyesno(
            "Confirmar asignaciones definitivas",
            "La operación guardará una copia de seguridad y actualizará el inventario. ¿Continuar?",
            parent=self,
        ):
            return
        try:
            backup_path = execute_approved_draw(self._draw_id, confirmation, user["nombre_usuario"])
        except ValueError as exc:
            messagebox.showerror("No se pudo ejecutar", str(exc), parent=self)
            return
        self._summary = get_draw_summary(self._draw_id)
        self._display_saved_summary()
        messagebox.showinfo(
            "Sorteo ejecutado", f"Las asignaciones quedaron guardadas.\nCopia previa:\n{backup_path}", parent=self,
        )
        self._refresh_cycles()

    def _repeat(self) -> None:
        if self._draw_id is None or not self._summary:
            return
        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user or user.get("rol") != "ADMINISTRADOR":
            messagebox.showerror("Permiso requerido", "Solo un administrador puede autorizar la repetición.", parent=self)
            return
        cycle = self._cycle_map.get(self._cycle_label.get())
        if cycle is None:
            return
        reason = simpledialog.askstring(
            "Motivo administrativo", "Explique por qué se repetirá el sorteo (mínimo 10 caracteres):", parent=self,
        )
        if reason is None:
            return
        if not messagebox.askyesno(
            "Autorizar repetición",
            "La ejecución actual quedará INVALIDADA en el historial. Sus resultados se conservarán y se generará una nueva ejecución. ¿Continuar?",
            parent=self,
        ):
            return
        try:
            invalidate_draw(self._draw_id, user["nombre_usuario"], reason)
            self._draw_id = simulate_cycle(cycle["id"])
        except ValueError as exc:
            messagebox.showerror("No se pudo repetir", str(exc), parent=self)
            self._refresh_cycles()
            return
        self._summary = get_draw_summary(self._draw_id)
        self._refresh_cycles()
        self._start_presentation()

    def _show_all(self) -> None:
        if not self._summary:
            return
        self._stop_playback()
        assigned = [row for row in self._summary["results"] if row["estado"] == "ASIGNADO"]
        self._total_parking = int(self._summary.get("total_parking", 0))
        self._animated_assignments = len(assigned)
        self._available_parking = max(0, self._total_parking - len(assigned))
        self._draw_availability()
        last_result = assigned[-1] if assigned else None
        self._set_current_assignment(last_result)
        self._finish_presentation()

    def _stop_playback(self) -> None:
        self._is_presenting = False
        self._paused = False
        self._paused_by_navigation = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
