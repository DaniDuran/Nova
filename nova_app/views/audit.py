"""Registro de actividad de solo lectura."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from nova_app.services.audit_service import list_audit


class AuditView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._search = tk.StringVar()
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 16))
        ttk.Label(header, text="Auditoría", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Consulta de solo lectura de las acciones registradas en el equipo.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(0, 12))
        ttk.Label(controls, text="Buscar actividad", style="Subtitle.TLabel").pack(side="left", padx=(0, 8))
        entry = ttk.Entry(controls, textvariable=self._search, width=38)
        entry.pack(side="left")
        entry.bind("<KeyRelease>", lambda _event: self.refresh())
        ttk.Button(controls, text="Actualizar", command=self.refresh).pack(side="right")
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        columns = ("date", "user", "action", "entity", "entity_id", "cycle", "detail")
        self._table = ttk.Treeview(frame, columns=columns, show="headings")
        for column, heading, width in (
            ("date", "FECHA Y HORA (UTC)", 185), ("user", "USUARIO", 135), ("action", "ACCIÓN", 185),
            ("entity", "ENTIDAD", 110), ("entity_id", "ID", 70), ("cycle", "CICLO", 70),
            ("detail", "DETALLE", 350),
        ):
            self._table.heading(column, text=heading)
            self._table.column(column, width=width, anchor="w")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self._table.xview)
        self._table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self._table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self._summary = ttk.Label(self, style="Subtitle.TLabel")
        self._summary.pack(anchor="w", pady=(8, 0))

    def refresh(self) -> None:
        rows = list_audit(self._search.get())
        self._table.delete(*self._table.get_children())
        for index, row in enumerate(rows):
            action = row["accion"]
            detail = row["detalle"]
            if action == "SIMULAR_SORTEO":
                action = "INICIAR_SORTEO"
                detail = "Resultado del sorteo preparado y pendiente de aprobación."
            self._table.insert(
                "", "end", iid=str(index),
                values=(row["ocurrido_en"], row["nombre_usuario"], action, row["entidad"],
                        row["entidad_id"] or "—", row["ciclo_id"] or "—", detail),
            )
        self._summary.configure(text=f"{len(rows)} evento(s) · Se muestran como máximo 1.000 registros recientes")
