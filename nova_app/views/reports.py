"""Consulta y exportación de informes generales y resultados de sorteos."""

from __future__ import annotations

from tkinter import filedialog, messagebox, ttk
import tkinter as tk

from nova_app.services.cycle_service import list_cycles
from nova_app.services.report_service import REPORTS, export_report, load_report


class ReportsView(ttk.Frame):
    def __init__(self, master: tk.Misc, initial_report: str = "general") -> None:
        super().__init__(master)
        self._report_key = tk.StringVar(value=initial_report)
        self._report_label = tk.StringVar(value=REPORTS.get(initial_report, REPORTS["general"]))
        self._cycle_label = tk.StringVar()
        self._cycles: dict[str, int] = {}
        self._data: dict | None = None
        self._build()
        self._refresh_cycles()
        self._load()

    def _build(self) -> None:
        title = "Ganadores" if self._report_key.get() == "ganadores" else "Reportes"
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 16))
        ttk.Label(header, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Consulte resultados y exporte los datos a CSV, Excel o PDF.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))
        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(0, 12))
        self._report_box = ttk.Combobox(
            controls, textvariable=self._report_label, values=tuple(REPORTS.values()), state="readonly", width=34
        )
        self._report_box.pack(side="left", padx=(0, 8))
        self._report_box.bind("<<ComboboxSelected>>", self._report_changed)
        self._cycle_box = ttk.Combobox(controls, textvariable=self._cycle_label, state="readonly", width=43)
        self._cycle_box.pack(side="left")
        self._cycle_box.bind("<<ComboboxSelected>>", lambda _event: self._load())
        ttk.Button(controls, text="Actualizar", command=self._load).pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="PDF", command=lambda: self._export("pdf")).pack(side="right")
        ttk.Button(controls, text="Excel", command=lambda: self._export("xlsx")).pack(side="right", padx=(8, 0))
        ttk.Button(controls, text="CSV", command=lambda: self._export("csv")).pack(side="right", padx=(8, 0))

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        self._table = ttk.Treeview(frame, show="headings")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self._table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self._table.xview)
        self._table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self._table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self._status = ttk.Label(self, style="Subtitle.TLabel")
        self._status.pack(anchor="w", pady=(8, 0))

    def _refresh_cycles(self) -> None:
        rows = list_cycles()
        self._cycles = {
            f"{row['id']} — {row['nombre']} ({row['estado'].replace('_', ' ').title()})": row["id"]
            for row in rows
        }
        self._cycle_box.configure(values=tuple(self._cycles))
        if self._cycle_label.get() not in self._cycles:
            self._cycle_label.set(next(iter(self._cycles), ""))

    def refresh(self) -> None:
        self._refresh_cycles()
        self._load()

    def _load(self) -> None:
        report_key = self._report_key.get()
        cycle_id = self._cycles.get(self._cycle_label.get())
        if report_key in ("unidades", "parqueaderos", "compatibilidad"):
            cycle_id = None
        try:
            self._data = load_report(report_key, cycle_id)
        except ValueError as exc:
            self._data = None
            self._status.configure(text=str(exc))
            self._set_table([], [])
            return
        columns = self._data["columns"]
        rows = self._data["rows"]
        self._set_table(columns, rows)
        self._status.configure(
            text=f"{self._data['title']} · {len(rows)} fila(s) · Generado {self._data['generated_at']}"
        )

    def _set_table(self, columns: list[str], rows: list[list]) -> None:
        self._table.delete(*self._table.get_children())
        self._table.configure(columns=tuple(f"c{index}" for index in range(len(columns))))
        for index, heading in enumerate(columns):
            column = f"c{index}"
            self._table.heading(column, text=heading)
            self._table.column(column, width=max(120, min(260, len(heading) * 9)), anchor="w", stretch=True)
        for row_index, row in enumerate(rows):
            self._table.insert("", "end", iid=str(row_index), values=tuple("" if value is None else value for value in row))

    def _export(self, file_type: str) -> None:
        if self._data is None:
            self._load()
        if self._data is None:
            return
        title_slug = self._report_key.get()
        destination = filedialog.asksaveasfilename(
            parent=self, title="Exportar reporte", defaultextension=f".{file_type}",
            initialfile=f"nova_{title_slug}.{file_type}",
            filetypes=((f"{file_type.upper()} (*.{file_type})", f"*.{file_type}"),),
        )
        if not destination:
            return
        try:
            export_report(self._data, destination, file_type)
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se pudo exportar", str(exc), parent=self)
            return
        messagebox.showinfo("Reporte exportado", f"Se guardó el reporte en:\n{destination}", parent=self)

    def _report_changed(self, _event=None) -> None:
        self._report_key.set(next(
            (key for key, label in REPORTS.items() if label == self._report_label.get()), "general"
        ))
        self._load()
