"""Animación por fases, revisión y aprobación del sorteo."""

from __future__ import annotations

import math
from pathlib import Path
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
from nova_app.services.settings_service import load_recent_winners_limit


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
        self._resident_quotas = {"PROPIETARIO": 0, "ARRENDATARIO": 0}
        self._resident_assigned = {"PROPIETARIO": 0, "ARRENDATARIO": 0}
        self._animated_assignments = 0
        self._paused = False
        self._paused_by_navigation = False
        self._hidden = False
        self._after_id: str | None = None
        self._ball_after_id: str | None = None
        self._is_presenting = False
        self._pending_result: dict | None = None
        self._animation_ticks = 0
        self._ball_frame = 0
        self._animation_plates: list[str] = []
        self._ball_header_id: int | None = None
        self._ball_items: list[tuple[int, int, int]] = []
        self._promo_images: list[tk.PhotoImage] = []
        self._recent_winners_limit = load_recent_winners_limit()
        self._build()
        self._refresh_cycles()
        self._start_ball_animation()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(2, 8))
        title_block = ttk.Frame(header)
        title_block.pack(side="left", fill="y")
        ttk.Label(title_block, text="Sorteo supervisado", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            title_block,
            text="Placa y parqueadero asignado · resultados completos en Reportes.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))
        self._build_minksoft_promo(header)

        cycle_row = ttk.Frame(self)
        cycle_row.pack(fill="x", pady=(0, 8))
        ttk.Label(cycle_row, text="Ciclo", style="Subtitle.TLabel").pack(side="left", padx=(0, 8))
        self._cycle_picker = ttk.Combobox(
            cycle_row, textvariable=self._cycle_label, state="readonly", width=42,
        )
        self._cycle_picker.pack(side="left")
        self._cycle_picker.bind("<<ComboboxSelected>>", lambda _event: self._load_selected_cycle())

        self._button_row = ttk.Frame(self)
        self._button_row.pack(fill="x", pady=(0, 8))
        self._simulate_button = ttk.Button(
            self._button_row, text="Iniciar sorteo", style="Accent.TButton", command=self._simulate,
        )
        self._simulate_button.pack(side="left", padx=(0, 7))
        self._pause_button = ttk.Button(
            self._button_row, text="Pausar", command=self._toggle_pause, state="disabled",
        )
        self._pause_button.pack(side="left", padx=(0, 7))
        self._show_button = ttk.Button(
            self._button_row, text="Omitir animación", command=self._show_all, state="disabled",
        )
        self._show_button.pack(side="left", padx=(0, 7))
        self._approve_execute_button = ttk.Button(
            self._button_row, text="Aprobar y asignar cupos", style="Accent.TButton",
            command=self._approve_and_execute, state="disabled",
        )
        self._approve_execute_button.pack(side="left")

        self._phase_banner = tk.Frame(self, background=COLORS["sidebar"], padx=16, pady=10)
        self._phase_banner.pack(fill="x", pady=(0, 8))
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
        self._progress.pack(fill="x", pady=(0, 8))

        display = ttk.Frame(self)
        display.pack(fill="both", expand=True, pady=(0, 4))
        display.columnconfigure(0, weight=3, uniform="draw_display")
        display.columnconfigure(1, weight=2, uniform="draw_display")
        display.rowconfigure(0, weight=1)

        assignment_card = ttk.Frame(display, style="Card.TFrame", padding=(18, 8))
        assignment_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(assignment_card, text="Extracción de balotas", style="Section.TLabel").pack(anchor="w")
        self._draw_canvas = tk.Canvas(
            assignment_card, height=105, background=COLORS["surface"],
            highlightthickness=0, borderwidth=0,
        )
        self._draw_canvas.pack(fill="x", expand=True, pady=(5, 2))
        ttk.Label(
            assignment_card, text="PLACA", style="CardLabel.TLabel",
        ).pack(anchor="center", pady=(4, 2))
        self._plate_label = ttk.Label(
            assignment_card, text="—", style="CardValue.TLabel", anchor="center", font=("Segoe UI", 25, "bold"),
        )
        self._plate_label.pack(fill="x")
        ttk.Label(
            assignment_card, text="PARQUEADERO", style="CardLabel.TLabel",
        ).pack(anchor="center", pady=(5, 2))
        self._parking_label = ttk.Label(
            assignment_card, text="Esperando asignación", style="CardValue.TLabel",
            anchor="center", wraplength=620, font=("Segoe UI", 20, "bold"),
        )
        self._parking_label.pack(fill="x")
        self._assignment_status = ttk.Label(
            assignment_card, text="", style="Body.TLabel", anchor="center",
        )
        self._assignment_status.pack(fill="x", pady=(5, 0))

        side_panel = ttk.Frame(display)
        side_panel.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        side_panel.columnconfigure(0, weight=1)
        side_panel.rowconfigure(1, weight=1)
        availability_row = ttk.Frame(side_panel)
        availability_row.grid(row=0, column=0, sticky="ew", pady=(0, 7))
        for column in range(3):
            availability_row.columnconfigure(column, weight=1, uniform="availability")
        self._availability_canvas, self._availability_label = self._build_availability_card(
            availability_row, 0, "General",
        )
        self._owner_canvas, self._owner_label = self._build_availability_card(
            availability_row, 1, "Propietarios",
        )
        self._renter_canvas, self._renter_label = self._build_availability_card(
            availability_row, 2, "Arrendatarios",
        )

        recent_card = ttk.Frame(side_panel, style="Card.TFrame", padding=(10, 9))
        recent_card.grid(row=1, column=0, sticky="nsew")
        recent_header = ttk.Frame(recent_card, style="Card.TFrame")
        recent_header.pack(fill="x", pady=(0, 6))
        ttk.Label(recent_header, text="Últimos ganadores", style="Section.TLabel").pack(side="left")
        self._recent_count_label = ttk.Label(recent_header, text="0", style="Subtitle.TLabel")
        self._recent_count_label.pack(side="right")
        recent_table_frame = ttk.Frame(recent_card, style="Card.TFrame")
        recent_table_frame.pack(fill="both", expand=True)
        self._recent_table = ttk.Treeview(
            recent_table_frame, columns=("plate", "parking"), show="headings", height=4,
        )
        self._recent_table.heading("plate", text="PLACA")
        self._recent_table.heading("parking", text="PARQUEADERO")
        self._recent_table.column("plate", width=92, minwidth=75, anchor="center", stretch=True)
        self._recent_table.column("parking", width=115, minwidth=85, anchor="center", stretch=True)
        recent_scroll = ttk.Scrollbar(recent_table_frame, orient="vertical", command=self._recent_table.yview)
        self._recent_table.configure(yscrollcommand=recent_scroll.set)
        self._recent_table.pack(side="left", fill="both", expand=True)
        recent_scroll.pack(side="right", fill="y")

    def _build_availability_card(
        self, parent: ttk.Frame, column: int, title: str,
    ) -> tuple[tk.Canvas, ttk.Label]:
        card = ttk.Frame(parent, style="Card.TFrame", padding=(5, 7))
        card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 3, 0))
        ttk.Label(card, text=title, style="Section.TLabel", anchor="center").pack(fill="x")
        canvas = tk.Canvas(
            card, width=108, height=76, background=COLORS["surface"],
            highlightthickness=0, borderwidth=0,
        )
        canvas.pack(fill="x", expand=True, pady=(1, 0))
        label = ttk.Label(
            card, text="0 / 0 disponibles", style="Body.TLabel", anchor="center",
            justify="center", font=("Segoe UI", 8),
        )
        label.pack(fill="x")
        return canvas, label

    def _build_minksoft_promo(self, parent: ttk.Frame) -> None:
        background = "#E7EFF2"
        promo = tk.Frame(
            parent, background=background, padx=12, pady=6,
            highlightthickness=1, highlightbackground="#D5E0E4",
        )
        promo.pack(side="left", fill="both", expand=True, padx=(16, 0), pady=(1, 2))
        tk.Label(
            promo, text="MINKSOFT", background=background,
            foreground=COLORS["accent"], font=("Segoe UI", 10, "bold"), anchor="center",
        ).pack(fill="x", pady=(0, 4))
        contacts = tk.Frame(promo, background=background)
        contacts.pack(fill="both", expand=True)
        for column in range(3):
            contacts.columnconfigure(column, weight=1, uniform="minksoft_contacts")
        assets = Path(__file__).resolve().parent.parent / "assets"
        for column, (filename, text) in enumerate((
            ("promo_instagram.png", "@mink.soft"),
            ("promo_whatsapp.png", "3503902155"),
            ("promo_website.png", "www.minksoft.co"),
        )):
            photo = tk.PhotoImage(file=str(assets / filename))
            self._promo_images.append(photo)
            tk.Label(
                contacts, image=photo, text=text, compound="left",
                background=background, foreground=COLORS["text"],
                font=("Segoe UI", 10, "bold"), padx=6, anchor="center",
            ).grid(row=0, column=column, sticky="nsew", padx=(0, 6))

    def _refresh_cycles(self) -> None:
        self._recent_winners_limit = load_recent_winners_limit()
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
        self._start_ball_animation()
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
                self._pause_button.configure(text="Pausar", state="normal")
                self._start_ball_animation()
                self._after_id = self.after(1, self._advance_presentation)
            return

        self._stop_playback()
        self._refresh_cycles()

    def on_hide(self) -> None:
        self._hidden = True
        self._stop_ball_animation()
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
        self._set_resident_availability([])
        self._animation_plates = list(dict.fromkeys(
            result["placa"] for result in summary["results"] if result.get("placa")
        )) if summary else []
        self._draw_availability()
        self._set_current_assignment(None)
        self._clear_recent_winners()
        self._draw_lottery_balls(self._ball_frame, moving=True)
        self._start_ball_animation()
        self._progress.configure(value=0)
        self._approve_execute_button.configure(state="disabled", text="Aprobar y asignar cupos")
        self._show_button.configure(state="disabled", text="Omitir animación", command=self._show_all)
        self._pause_button.configure(text="Pausar", state="disabled")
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
        if not self._welcome_to_draw(cycle["nombre"], "propietarios", allow_cancel=True):
            return
        try:
            self._draw_id = simulate_cycle(cycle["id"])
            self._summary = get_draw_summary(self._draw_id)
        except ValueError as exc:
            messagebox.showerror("No se pudo simular", str(exc), parent=self)
            return
        self._start_presentation()

    def _welcome_to_draw(self, cycle_name: str, group: str, allow_cancel: bool) -> bool:
        dialog = DrawWelcomeDialog(self, cycle_name, group, allow_cancel)
        return dialog.started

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
        self._set_resident_availability([])
        self._animation_plates = list(dict.fromkeys(
            result["placa"] for result in self._summary["results"] if result.get("placa")
        ))
        phases = self._summary["phases"]
        results_by_phase: dict[int, list[dict]] = {}
        for result in self._summary["results"]:
            results_by_phase.setdefault(result["phase_order"], []).append(result)
        owners = [
            phase for phase in phases
            if phase["codigo"].startswith("PROPIETARIO_") and phase["participantes_habilitados"] > 0
        ]
        renters = [
            phase for phase in phases
            if phase["codigo"].startswith("ARRENDATARIO_") and phase["participantes_habilitados"] > 0
        ]

        self._presentation_events = []
        self._append_group_events(owners, results_by_phase, "propietarios")
        if renters:
            self._presentation_events.append({
                "kind": "welcome", "role": "arrendatarios",
                "cycle_name": self._summary["draw"].get("ciclo", "el ciclo actual"),
            })
            self._append_group_events(renters, results_by_phase, "arrendatarios")

        self._progress.configure(maximum=max(1, len(phases)), value=0)
        self._pause_button.configure(text="Pausar", state="normal")
        self._show_button.configure(state="normal", text="Omitir animación", command=self._show_all)
        self._approve_execute_button.configure(state="disabled", text="Aprobar y asignar cupos")
        self._draw_availability()
        self._clear_recent_winners()
        self._draw_lottery_balls(self._ball_frame, moving=True)
        self._set_current_assignment(None)
        self._start_ball_animation()
        self._advance_presentation()

    def _append_group_events(
        self, phases: list[dict], results_by_phase: dict[int, list[dict]], role: str,
    ) -> None:
        for phase_index, phase in enumerate(phases, start=1):
            self._presentation_events.append({
                "kind": "phase", "phase": phase, "role": role,
                "phase_index": phase_index, "phase_count": len(phases),
                "plates": [
                    result["placa"] for result in results_by_phase.get(phase["orden"], [])
                    if result.get("placa")
                ],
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

        if self._pending_result is not None:
            self._animation_ticks -= 1
            if self._animation_ticks > 0:
                self._after_id = self.after(85, self._advance_presentation)
                return

            result = self._pending_result
            self._pending_result = None
            self._set_current_assignment(result)
            self._record_recent_winner(result)
            if result.get("estado") == "ASIGNADO":
                self._animated_assignments += 1
                self._available_parking = max(0, self._total_parking - self._animated_assignments)
                resident_type = result.get("tipo_residente")
                if resident_type in self._resident_assigned:
                    self._resident_assigned[resident_type] += 1
                self._draw_availability()
            interval = self._summary.get("configuration", {}).get("assignment_interval_seconds", 4)
            self._after_id = self.after(max(1, int(interval)) * 1000, self._advance_presentation)
            return

        if self._presentation_index >= len(self._presentation_events):
            self._finish_presentation()
            return

        event = self._presentation_events[self._presentation_index]
        self._presentation_index += 1
        delay = 650
        if event["kind"] == "welcome":
            self._phase_title.set("¡Bienvenidos, arrendatarios!")
            self._phase_detail.set("Los propietarios terminaron. La etapa de arrendatarios comenzará en unos segundos.")
            self._set_current_assignment(None)
            self._welcome_to_draw(
                event.get("cycle_name", "el ciclo actual"), "arrendatarios", allow_cancel=False,
            )
            delay = 250
        elif event["kind"] == "phase":
            phase = event["phase"]
            self._animation_plates = event["plates"]
            self._draw_lottery_balls(
                self._ball_frame, moving=True, plates=self._animation_plates,
            )
            category = phase["nombre"].split("·", 1)[-1].strip()
            self._phase_title.set(
                f"{event['role'].title()} · fase {event['phase_index']} de {event['phase_count']}"
            )
            self._phase_detail.set(category)
            self._progress.configure(value=phase["orden"])
        elif event["kind"] == "result":
            self._pending_result = event["result"]
            self._animation_ticks = 18
            self._set_current_assignment(None)
            self._assignment_status.configure(text="Las balotas están girando…")
            self._after_id = self.after(85, self._advance_presentation)
            return

        self._after_id = self.after(delay, self._advance_presentation)

    def _draw_lottery_balls(
        self, frame: int, moving: bool, plates: list[str] | None = None,
    ) -> None:
        canvas = self._draw_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        available_plates = plates if plates is not None else self._animation_plates
        palette = (COLORS["accent"], COLORS["warning"], COLORS["sidebar_active"], "#3D7894", "#76609A")
        radius = max(8, min(25, height // 4, max(8, (width - 24) // 10)))
        top_center = 24 + radius
        bottom_center = height - 4 - radius
        center_y = (top_center + bottom_center) / 2
        vertical_amplitude = max(0, (bottom_center - top_center) / 2)
        spacing = max(0, (width - 2 * radius - 24) / 4)
        horizontal_amplitude = min(spacing * 0.12, radius * 0.35)

        if not self._ball_items:
            self._ball_header_id = canvas.create_text(
                width / 2, 14, text="", fill=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            )
            for fill in palette:
                body = canvas.create_oval(0, 0, 0, 0, fill=fill, outline="")
                shine = canvas.create_oval(
                    0, 0, 0, 0, fill="#FFFFFF", outline="", stipple="gray50",
                )
                label = canvas.create_text(
                    0, 0, text="", fill="#FFFFFF", font=("Segoe UI", 8, "bold"),
                )
                self._ball_items.append((body, shine, label))

        if self._ball_header_id is not None:
            canvas.coords(self._ball_header_id, width / 2, 14)
            canvas.itemconfigure(
                self._ball_header_id,
                text="PLACAS EN MOVIMIENTO" if moving else "LISTOS PARA EL SORTEO",
            )

        for index, fill in enumerate(palette):
            base_x = radius + 12 + spacing * index
            if moving:
                angle = frame * 0.075 + index * 1.25
                x = base_x + math.sin(angle) * horizontal_amplitude
                y = center_y + math.cos(angle) * vertical_amplitude
            else:
                x = base_x
                y = center_y
            body, shine, label = self._ball_items[index]
            canvas.coords(body, x - radius, y - radius, x + radius, y + radius)
            canvas.coords(shine, x - radius + 6, y - radius + 5, x - 2, y - 2)
            plate_index = (frame // 6 + index * 2) % len(available_plates) if available_plates else 0
            plate = available_plates[plate_index] if available_plates else "—"
            canvas.coords(label, x, y + 1)
            canvas.itemconfigure(
                label,
                text=plate.upper(),
                font=("Segoe UI", max(7, min(10, 54 // max(1, len(plate)))), "bold"),
            )

    def _clear_recent_winners(self) -> None:
        self._recent_table.delete(*self._recent_table.get_children())
        self._recent_count_label.configure(text=f"0 / {self._recent_winners_limit}")

    def _record_recent_winner(self, result: dict) -> None:
        if result.get("estado") != "ASIGNADO":
            return
        self._recent_table.insert(
            "", 0, values=(result.get("placa") or "Sin placa", result.get("parking") or "—"),
        )
        children = self._recent_table.get_children()
        for item_id in children[self._recent_winners_limit:]:
            self._recent_table.delete(item_id)
        self._recent_count_label.configure(
            text=f"{min(len(children), self._recent_winners_limit)} / {self._recent_winners_limit}"
        )

    def _populate_recent_winners(self, results: list[dict]) -> None:
        self._clear_recent_winners()
        for result in results:
            self._record_recent_winner(result)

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
        total = max(0, self._total_parking)
        available = min(max(0, self._available_parking), total)
        self._draw_pie(self._availability_canvas, available, total)
        self._availability_label.configure(text=f"{available} / {total} disponibles")

        owner_total = max(0, self._resident_quotas["PROPIETARIO"])
        owner_available = max(0, owner_total - self._resident_assigned["PROPIETARIO"])
        self._draw_pie(self._owner_canvas, owner_available, owner_total)
        self._owner_label.configure(text=f"{owner_available} / {owner_total} disponibles")

        renter_total = max(0, self._resident_quotas["ARRENDATARIO"])
        renter_available = max(0, renter_total - self._resident_assigned["ARRENDATARIO"])
        self._draw_pie(self._renter_canvas, renter_available, renter_total)
        self._renter_label.configure(text=f"{renter_available} / {renter_total} disponibles")

    def _draw_pie(self, canvas: tk.Canvas, available: int, total: int) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), canvas.winfo_reqwidth())
        height = max(canvas.winfo_height(), canvas.winfo_reqheight())
        diameter = max(52, min(width - 10, height - 4))
        left = (width - diameter) / 2
        top = (height - diameter) / 2
        right, bottom = left + diameter, top + diameter
        ratio = min(1, max(0, available) / total) if total else 0
        canvas.create_oval(left, top, right, bottom, fill="#E6ECEF", outline="")
        if ratio >= 1:
            canvas.create_oval(left, top, right, bottom, fill=COLORS["accent"], outline="")
        elif ratio > 0:
            canvas.create_arc(
                left, top, right, bottom, start=90, extent=360 * ratio,
                style=tk.PIESLICE, fill=COLORS["accent"], outline="",
            )
        canvas.create_text(
            width / 2, height / 2, text=f"{round(ratio * 100)}%", fill=COLORS["text"],
            font=("Segoe UI", 14, "bold"),
        )

    def _set_resident_availability(self, assigned_results: list[dict]) -> None:
        quotas = self._summary.get("resident_quotas", {}) if self._summary else {}
        self._resident_quotas = {
            "PROPIETARIO": max(0, int(quotas.get("PROPIETARIO", 0))),
            "ARRENDATARIO": max(0, int(quotas.get("ARRENDATARIO", 0))),
        }
        self._resident_assigned = {
            resident_type: sum(
                row.get("estado") == "ASIGNADO" and row.get("tipo_residente") == resident_type
                for row in assigned_results
            )
            for resident_type in ("PROPIETARIO", "ARRENDATARIO")
        }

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
        self._pause_button.configure(text="Continuar", state="normal")

    def _continue(self) -> None:
        if self._is_presenting and self._paused:
            self._paused = False
            self._paused_by_navigation = False
            self._pause_button.configure(text="Pausar", state="normal")
            self._start_ball_animation()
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
        self._pending_result = None
        self._pause_button.configure(text="Pausar", state="disabled")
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
        self._set_resident_availability(assigned)
        self._draw_availability()
        self._populate_recent_winners(assigned)
        last_result = assigned[-1] if assigned else None
        self._set_current_assignment(last_result)
        status = self._summary["draw"]["estado"].replace("_", " ").title()
        self._phase_title.set(f"Simulación lista · {status}")
        self._phase_detail.set("Reproduzca la animación o revise el resultado para continuar.")
        self._progress.configure(
            maximum=max(1, len(self._summary["phases"])), value=len(self._summary["phases"]),
        )
        self._pause_button.configure(text="Pausar", state="disabled")
        self._show_button.configure(
            state="normal", text="Reproducir animación", command=self._start_presentation,
        )
        self._update_review_actions()

    def _update_review_actions(self) -> None:
        if not self._summary:
            return
        status = self._summary["draw"]["estado"]
        user = getattr(self.winfo_toplevel(), "active_user", None)
        is_admin = bool(user and user.get("rol") == "ADMINISTRADOR")
        if status == "PENDIENTE_REVISION":
            self._approve_execute_button.configure(
                text="Aprobar y asignar cupos",
                state="normal" if is_admin else "disabled",
            )
        elif status == "APROBADO":
            self._approve_execute_button.configure(text="Ejecutar asignaciones", state="normal")
        else:
            self._approve_execute_button.configure(
                text="Aprobar y asignar cupos", state="disabled",
            )

    def _toggle_pause(self) -> None:
        if not self._is_presenting:
            return
        if self._paused:
            self._continue()
        else:
            self._pause()

    def _approve_and_execute(self) -> None:
        if self._draw_id is None or not self._summary:
            return
        user = getattr(self.winfo_toplevel(), "active_user", None)
        if not user:
            messagebox.showerror("Sesión requerida", "Inicie sesión antes de aprobar y asignar los cupos.", parent=self)
            return
        draw_status = self._summary["draw"]["estado"]
        needs_approval = draw_status == "PENDIENTE_REVISION"
        if needs_approval and user.get("rol") != "ADMINISTRADOR":
            messagebox.showerror(
                "Permiso requerido", "Solo un administrador puede aprobar y asignar los cupos.", parent=self,
            )
            return
        if draw_status not in ("PENDIENTE_REVISION", "APROBADO"):
            return
        action = (
            "aprobar el resultado y ejecutar las asignaciones definitivas"
            if needs_approval else "ejecutar las asignaciones definitivas aprobadas"
        )
        if not messagebox.askyesno(
            "Confirmar sorteo definitivo",
            f"Se va a {action}. La aplicación creará una copia de seguridad antes de actualizar el inventario. "
            "¿Desea continuar?",
            parent=self,
        ):
            return
        try:
            if needs_approval:
                approve_draw(self._draw_id, user["nombre_usuario"])
            backup_path = execute_approved_draw(
                self._draw_id, "EJECUTAR", user["nombre_usuario"],
            )
        except ValueError as exc:
            self._summary = get_draw_summary(self._draw_id)
            self._display_saved_summary()
            messagebox.showerror("No se pudo completar el sorteo", str(exc), parent=self)
            return
        self._summary = get_draw_summary(self._draw_id)
        self._display_saved_summary()
        messagebox.showinfo(
            "Sorteo ejecutado",
            f"El resultado se aprobó y las asignaciones quedaron guardadas.\nCopia previa:\n{backup_path}",
            parent=self,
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
        if not self._welcome_to_draw(cycle["nombre"], "propietarios", allow_cancel=True):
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
        self._set_resident_availability(assigned)
        self._draw_availability()
        self._populate_recent_winners(assigned)
        last_result = assigned[-1] if assigned else None
        self._set_current_assignment(last_result)
        self._finish_presentation()

    def _stop_playback(self) -> None:
        self._is_presenting = False
        self._paused = False
        self._paused_by_navigation = False
        self._pending_result = None
        self._animation_ticks = 0
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _start_ball_animation(self) -> None:
        if self._ball_after_id is None and not self._hidden:
            self._ball_after_id = self.after(33, self._animate_ball_frame)

    def _animate_ball_frame(self) -> None:
        self._ball_after_id = None
        if self._hidden:
            return
        self._ball_frame += 1
        self._draw_lottery_balls(self._ball_frame, moving=True)
        self._start_ball_animation()

    def _stop_ball_animation(self) -> None:
        if self._ball_after_id is not None:
            try:
                self.after_cancel(self._ball_after_id)
            except tk.TclError:
                pass
            self._ball_after_id = None


class DrawWelcomeDialog(tk.Toplevel):
    def __init__(
        self, master: tk.Misc, cycle_name: str, group: str, allow_cancel: bool,
    ) -> None:
        super().__init__(master)
        self.started = False
        self._cycle_name = cycle_name
        self._group = group
        self._allow_cancel = allow_cancel
        self._remaining_seconds = 5
        self._timer_id: str | None = None
        self.title("Inicio del sorteo")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self._cancel if allow_cancel else self._ignore_close)

        panel = tk.Frame(self, background=COLORS["surface"], padx=28, pady=23)
        panel.pack(fill="both", expand=True, padx=12, pady=12)
        tk.Label(
            panel, text="NOVA-app  ·  SORTEO SUPERVISADO", background=COLORS["surface"],
            foreground=COLORS["accent"], font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        if group == "propietarios":
            title = "Bienvenidos al sorteo de propietarios"
            detail = "En unos segundos iniciaremos la selección para este ciclo."
        else:
            title = "Bienvenidos al sorteo de arrendatarios"
            detail = "La etapa de propietarios terminó. Continuaremos con los arrendatarios."
        tk.Label(
            panel, text=title, background=COLORS["surface"], foreground=COLORS["text"],
            font=("Segoe UI", 17, "bold"), anchor="w", justify="left", wraplength=490,
        ).pack(fill="x", pady=(10, 5))
        tk.Label(
            panel, text=f"Ciclo: {cycle_name}\n{detail}", background=COLORS["surface"],
            foreground=COLORS["muted"], font=("Segoe UI", 10), anchor="w", justify="left",
            wraplength=490,
        ).pack(fill="x")
        countdown_text = (
            "El sorteo comenzará en 5 segundos" if allow_cancel
            else "La etapa está en pausa. Inicie cuando esté listo."
        )
        self._countdown_label = tk.StringVar(value=countdown_text)
        tk.Label(
            panel, textvariable=self._countdown_label, background=COLORS["surface"],
            foreground=COLORS["accent"], font=("Segoe UI", 13, "bold"), anchor="center",
        ).pack(fill="x", pady=(18, 13))
        buttons = ttk.Frame(panel, style="Card.TFrame")
        buttons.pack(fill="x")
        if allow_cancel:
            ttk.Button(buttons, text="Cancelar", command=self._cancel).pack(side="right", padx=(8, 0))
            start_label = "Iniciar sorteo ahora"
        else:
            start_label = "Iniciar arrendatarios"
        ttk.Button(
            buttons, text=start_label, style="Accent.TButton", command=self._start,
        ).pack(side="right")

        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - self.winfo_width()) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        if allow_cancel:
            self._timer_id = self.after(1000, self._tick)
        self.wait_window()

    def _tick(self) -> None:
        self._timer_id = None
        self._remaining_seconds -= 1
        if self._remaining_seconds <= 0:
            self._start()
            return
        self._countdown_label.set(
            f"El sorteo comenzará en {self._remaining_seconds} segundo(s)"
        )
        self._timer_id = self.after(1000, self._tick)

    def _start(self) -> None:
        self.started = True
        self._close_dialog()

    def _cancel(self) -> None:
        if self._allow_cancel:
            self.started = False
            self._close_dialog()

    def _ignore_close(self) -> None:
        return

    def _close_dialog(self) -> None:
        if self._timer_id is not None:
            try:
                self.after_cancel(self._timer_id)
            except tk.TclError:
                pass
            self._timer_id = None
        try:
            if self.grab_current() == self:
                self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
