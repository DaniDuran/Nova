"""Ventana principal y navegación inicial de NOVA-app."""

from __future__ import annotations

import logging
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

from nova_app import __version__
from nova_app.config.settings import APP_NAME, APP_SUBTITLE, COLORS, NAVIGATION
from nova_app.database.connection import get_database_path, initialize_database
from nova_app.services.audit_service import set_current_actor
from nova_app.services.dashboard_service import get_dashboard_stats
from nova_app.services.license_service import (
    LICENSE_BLOCK_MESSAGE,
    is_license_suspended,
)
from nova_app.services.logging_service import get_app_logger, install_exception_logging
from nova_app.services.user_service import user_count
from nova_app.views.compatibility import CompatibilityView
from nova_app.views.cycles import CyclesView
from nova_app.views.lottery import LotteryView
from nova_app.views.audit import AuditView
from nova_app.views.login import LoginDialog
from nova_app.views.reports import ReportsView
from nova_app.views.settings import SettingsView
from nova_app.views.parking import ParkingView
from nova_app.views.participants import ParticipantsView
from nova_app.views.units import UnitsView
from nova_app.views.vehicles import VehiclesView


class NovaApplication(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.active_user: dict | None = None
        self.title(f"{APP_NAME} | {APP_SUBTITLE}")
        self.geometry("1240x780")
        self.minsize(980, 640)
        self.configure(background=COLORS["canvas"])
        self._configure_styles()
        self._sidebar_visible = True
        self._active_key: str | None = None
        self._buttons: dict[str, tk.Button] = {}
        self._account_label = tk.StringVar(value="Sesión no iniciada")
        self._content: ttk.Frame | None = None
        self._page_frames: dict[str, ttk.Frame] = {}
        self._page_instances: dict[str, ttk.Frame] = {}
        self._notice_after_id: str | None = None
        self._ui_logger = self._configure_error_logging()
        self._ui_logger.info("Se inició la interfaz principal.")
        self._stats: dict[str, tk.StringVar] = {}
        self._build_shell()
        self._show_page("dashboard")

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=COLORS["canvas"])
        style.configure("Card.TFrame", background=COLORS["surface"])
        style.configure(
            "Title.TLabel", background=COLORS["canvas"], foreground=COLORS["text"],
            font=("Segoe UI", 23, "bold"),
        )
        style.configure(
            "Subtitle.TLabel", background=COLORS["canvas"], foreground=COLORS["muted"],
            font=("Segoe UI", 10),
        )
        style.configure(
            "CardLabel.TLabel", background=COLORS["surface"], foreground=COLORS["muted"],
            font=("Segoe UI", 10),
        )
        style.configure(
            "CardValue.TLabel", background=COLORS["surface"], foreground=COLORS["text"],
            font=("Segoe UI", 23, "bold"),
        )
        style.configure(
            "Section.TLabel", background=COLORS["surface"], foreground=COLORS["text"],
            font=("Segoe UI", 13, "bold"),
        )
        style.configure(
            "Body.TLabel", background=COLORS["surface"], foreground=COLORS["muted"],
            font=("Segoe UI", 10),
        )
        style.configure(
            "Accent.TButton", background=COLORS["accent"], foreground="#FFFFFF",
            borderwidth=0, padding=(16, 10), font=("Segoe UI", 10, "bold"),
        )
        style.map("Accent.TButton", background=[("active", "#105F57")])
        style.configure(
            "ErrorNotice.TLabel", background="#FCE8E6", foreground="#8F2D28",
            padding=(10, 8), font=("Segoe UI", 9),
        )

    def _build_shell(self) -> None:
        shell = tk.Frame(self, background=COLORS["canvas"])
        shell.pack(fill="both", expand=True)
        self._sidebar = tk.Frame(shell, background=COLORS["sidebar"], width=245)
        self._sidebar.pack(side="left", fill="y")
        self._sidebar.pack_propagate(False)

        brand = tk.Frame(self._sidebar, background=COLORS["sidebar"], padx=12, pady=12)
        brand.pack(fill="x")
        assets = Path(__file__).resolve().parent.parent / "assets"
        self._primary_logo = tk.PhotoImage(file=str(assets / "logo_principal.png"))
        tk.Label(
            brand, image=self._primary_logo, background=COLORS["sidebar"], borderwidth=0,
        ).pack(anchor="center")
        tk.Label(
            brand, text="NOVA-app", background=COLORS["sidebar"], foreground="#FFFFFF",
            font=("Segoe UI", 12, "bold"), anchor="center",
        ).pack(anchor="center", pady=(4, 0))

        tk.Label(
            self._sidebar, text="En colaboración con", background=COLORS["sidebar"],
            foreground="#A9BAC6", font=("Segoe UI", 8), anchor="center",
        ).pack(fill="x", padx=12, pady=(3, 5))
        partner_card = tk.Frame(self._sidebar, background="#FFFFFF", padx=6, pady=6)
        partner_card.pack(padx=35, pady=(0, 13))
        self._collaboration_logo = tk.PhotoImage(file=str(assets / "logo_colaboracion.png"))
        tk.Label(
            partner_card, image=self._collaboration_logo, background="#FFFFFF", borderwidth=0,
        ).pack()

        separator = tk.Frame(self._sidebar, height=1, background="#2D4253")
        separator.pack(fill="x", padx=18, pady=(0, 14))
        self._navigation_area = tk.Frame(self._sidebar, background=COLORS["sidebar"])
        self._navigation_area.pack(fill="both", expand=True)
        self._navigation_canvas = tk.Canvas(
            self._navigation_area, background=COLORS["sidebar"],
            highlightthickness=0, borderwidth=0,
        )
        navigation_scrollbar = ttk.Scrollbar(
            self._navigation_area, orient="vertical", command=self._navigation_canvas.yview,
        )
        self._navigation_canvas.configure(yscrollcommand=navigation_scrollbar.set)
        navigation_scrollbar.pack(side="right", fill="y")
        self._navigation_canvas.pack(side="left", fill="both", expand=True)
        self._navigation_buttons = tk.Frame(self._navigation_canvas, background=COLORS["sidebar"])
        self._navigation_window = self._navigation_canvas.create_window(
            (0, 0), window=self._navigation_buttons, anchor="nw",
        )
        self._navigation_buttons.bind("<Configure>", self._update_navigation_scrollregion)
        self._navigation_canvas.bind("<Configure>", self._resize_navigation_content)
        self.bind_all("<MouseWheel>", self._on_navigation_mousewheel)
        for label, icon, key in NAVIGATION:
            button = tk.Button(
                self._navigation_buttons,
                text=f"  {icon}    {label}",
                command=lambda page_key=key: self._show_page(page_key),
                anchor="w", relief="flat", bd=0, cursor="hand2",
                background=COLORS["sidebar"], foreground="#C4D0D8",
                activebackground=COLORS["sidebar_hover"], activeforeground="#FFFFFF",
                font=("Segoe UI", 10), padx=18, pady=10,
            )
            button.pack(fill="x", padx=10, pady=2)
            self._buttons[key] = button

        footer = tk.Frame(self._sidebar, background=COLORS["sidebar"], padx=20, pady=15)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, height=1, background="#2D4253").pack(fill="x", pady=(0, 12))
        tk.Label(
            footer, text="Operación local · Sin conexión", background=COLORS["sidebar"],
            foreground="#A9BAC6", font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x")
        tk.Label(
            footer, text=f"Versión {__version__}", background=COLORS["sidebar"],
            foreground="#718696", font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x", pady=(4, 0))
        tk.Label(
            footer, textvariable=self._account_label, background=COLORS["sidebar"],
            foreground="#A9BAC6", font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x", pady=(8, 0))

        self._main_area = ttk.Frame(shell, padding=(30, 23))
        self._main_area.pack(side="left", fill="both", expand=True)
        self._main_toolbar = ttk.Frame(self._main_area)
        self._main_toolbar.pack(fill="x", pady=(0, 8))
        self._sidebar_toggle = ttk.Button(
            self._main_toolbar, text="☰ Ocultar menú", command=self._toggle_sidebar,
        )
        self._sidebar_toggle.pack(side="left")
        self._notice = ttk.Label(self._main_area, style="ErrorNotice.TLabel", wraplength=1000, justify="left")

    def _toggle_sidebar(self) -> None:
        if self._sidebar_visible:
            self._sidebar.pack_forget()
            self._main_area.configure(padding=(12, 12))
            self._sidebar_toggle.configure(text="☰ Mostrar menú")
            self._sidebar_visible = False
            self._ui_logger.info("Menú lateral ocultado.")
            return

        self._sidebar.pack(side="left", fill="y", before=self._main_area)
        self._main_area.configure(padding=(30, 23))
        self._sidebar_toggle.configure(text="☰ Ocultar menú")
        self._sidebar_visible = True
        self._ui_logger.info("Menú lateral mostrado.")

    def _update_navigation_scrollregion(self, _event=None) -> None:
        self._navigation_canvas.configure(scrollregion=self._navigation_canvas.bbox("all"))

    def _resize_navigation_content(self, event) -> None:
        self._navigation_canvas.itemconfigure(self._navigation_window, width=event.width)

    def _on_navigation_mousewheel(self, event):
        widget = self.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if widget == self._navigation_area:
                units = int(-event.delta / 120)
                if units == 0:
                    units = -1 if event.delta > 0 else 1
                self._navigation_canvas.yview_scroll(units, "units")
                return "break"
            widget = widget.master
        return None

    def _show_page(self, key: str) -> None:
        if key == self._active_key:
            return
        self._ui_logger.info("Navegación solicitada a la pantalla %s.", key)

        labels = {page_key: label for label, _icon, page_key in NAVIGATION}
        factories = {
            "units": UnitsView,
            "parking": ParkingView,
            "participants": ParticipantsView,
            "compatibility": CompatibilityView,
            "vehicles": VehiclesView,
            "draws": CyclesView,
            "lottery": LotteryView,
            "winners": lambda parent: ReportsView(parent, initial_report="ganadores"),
            "reports": ReportsView,
            "audit": AuditView,
            "settings": SettingsView,
        }
        if key != "dashboard" and key not in factories:
            self._show_notice(f"Sección desconocida: {key}")
            return

        content = self._page_frames.get(key)
        page = self._page_instances.get(key)
        created = content is None
        if created:
            content = ttk.Frame(self._main_area)
            try:
                if key == "dashboard":
                    self._build_dashboard(content)
                else:
                    page = factories[key](content)
                    page.pack(fill="both", expand=True)
            except Exception as exc:
                self._ui_logger.exception("No se pudo abrir la pantalla %s.", key)
                try:
                    content.destroy()
                except tk.TclError:
                    pass
                self._show_notice(
                    f"No se pudo abrir {labels.get(key, key)}. La pantalla anterior sigue disponible. "
                    f"Detalle: {self._short_error(exc)}"
                )
                return

        old_key = self._active_key
        old_content = self._content
        old_page = self._page_instances.get(old_key) if old_key else None
        if old_page is not None:
            on_hide = getattr(old_page, "on_hide", None)
            if callable(on_hide):
                try:
                    on_hide()
                except Exception:
                    self._ui_logger.exception("No se pudo pausar la pantalla %s.", old_key)

        if old_content is not None and old_content is not content:
            old_content.pack_forget()
            if old_key == "dashboard":
                old_content.destroy()

        content.pack(fill="both", expand=True)
        self._content = content
        self._active_key = key
        if created and key != "dashboard" and page is not None:
            self._page_frames[key] = content
            self._page_instances[key] = page
        elif not created and page is not None:
            self.after_idle(lambda page_key=key, page_instance=page: self._refresh_visible_page(page_key, page_instance))

        for button_key, button in self._buttons.items():
            active = button_key == key
            button.configure(
                background=COLORS["sidebar_active"] if active else COLORS["sidebar"],
                foreground="#FFFFFF" if active else "#C4D0D8",
            )
        self._clear_notice()

    def _refresh_visible_page(self, key: str, page: ttk.Frame) -> None:
        if self._active_key != key or self._page_instances.get(key) is not page:
            return
        refresh = getattr(page, "refresh", None)
        if not callable(refresh):
            refresh = getattr(page, "on_show", None)
        if not callable(refresh):
            return
        try:
            self._ui_logger.info("Actualización de pantalla iniciada: %s.", key)
            refresh()
            self._ui_logger.info("Actualización de pantalla completada: %s.", key)
        except Exception as exc:
            self._ui_logger.exception("No se pudo actualizar la pantalla %s.", key)
            label = next((label for label, _icon, page_key in NAVIGATION if page_key == key), key)
            self._show_notice(f"No se pudo actualizar {label}. La información anterior sigue disponible. Detalle: {self._short_error(exc)}")

    def _configure_error_logging(self) -> logging.Logger:
        return get_app_logger("interface")

    def report_callback_exception(self, exc, value, tb) -> None:
        self._ui_logger.error(
            "Error inesperado en una acción de la interfaz.",
            exc_info=(exc, value, tb),
        )
        try:
            if self.winfo_exists():
                self._show_notice(
                    "Ocurrió un error al actualizar la pantalla. Puede continuar navegando o volver a abrirla. "
                    f"Detalle: {self._short_error(value)}"
                )
        except tk.TclError:
            pass

    @staticmethod
    def _short_error(error: object) -> str:
        message = " ".join(str(error).split())
        return message[:240] or "Error inesperado."

    def _show_notice(self, message: str) -> None:
        try:
            if not self.winfo_exists() or not self._notice.winfo_exists():
                return
            self._notice.configure(text=message)
            if not self._notice.winfo_manager():
                self._notice.pack(side="bottom", fill="x", pady=(10, 0))
            if self._notice_after_id is not None:
                self.after_cancel(self._notice_after_id)
            self._notice_after_id = self.after(12000, self._hide_notice)
        except tk.TclError:
            self._notice_after_id = None

    def _hide_notice(self) -> None:
        self._notice_after_id = None
        try:
            if self._notice.winfo_exists():
                self._notice.pack_forget()
        except tk.TclError:
            pass

    def _clear_notice(self) -> None:
        try:
            if self._notice_after_id is not None:
                self.after_cancel(self._notice_after_id)
            self._notice_after_id = None
            self._notice.pack_forget()
        except tk.TclError:
            self._notice_after_id = None
    def apply_user(self, user: dict) -> None:
        self.active_user = user
        set_current_actor(user["nombre_usuario"])
        self._account_label.set(f"{user['nombre_usuario']} · {user['rol'].title()}")
        self.after(60_000, self._check_license_access)

    def _check_license_access(self) -> None:
        if is_license_suspended():
            messagebox.showerror("Licencia suspendida", LICENSE_BLOCK_MESSAGE, parent=self)
            self.destroy()
            return
        self.after(60_000, self._check_license_access)

    def _build_dashboard(self, parent: ttk.Frame) -> None:
        header = ttk.Frame(parent)
        header.pack(fill="x", pady=(5, 23))
        ttk.Label(header, text="Panel principal", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Resumen de la información local y del estado de preparación del sistema.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(5, 0))

        stats = get_dashboard_stats()
        card_specs = (
            ("UNIDADES RESIDENCIALES", "units", "Unidades activas e inactivas"),
            ("VEHÍCULOS ACTIVOS", "vehicles", "Registros habilitados"),
            ("PARQUEADEROS DISPONIBLES", "available_parking", "Según inventario actual"),
            ("CICLOS EN PREPARACIÓN", "open_cycles", "Ciclos no cerrados"),
        )
        cards = ttk.Frame(parent)
        cards.pack(fill="x", pady=(0, 22))
        for column in range(4):
            cards.columnconfigure(column, weight=1, uniform="cards")
        for column, (title, stat_key, detail) in enumerate(card_specs):
            card = ttk.Frame(cards, style="Card.TFrame", padding=(17, 17))
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 8 if column < 3 else 0))
            ttk.Label(card, text=title, style="CardLabel.TLabel").pack(anchor="w")
            value = tk.StringVar(value=f"{stats[stat_key]:,}".replace(",", "."))
            self._stats[stat_key] = value
            ttk.Label(card, textvariable=value, style="CardValue.TLabel").pack(anchor="w", pady=(11, 5))
            ttk.Label(card, text=detail, style="CardLabel.TLabel").pack(anchor="w")

        lower = ttk.Frame(parent)
        lower.pack(fill="both", expand=True)
        lower.columnconfigure(0, weight=3)
        lower.columnconfigure(1, weight=2)
        cycle_card = ttk.Frame(lower, style="Card.TFrame", padding=20)
        cycle_card.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        ttk.Label(cycle_card, text="Ciclo de asignación", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            cycle_card, text="La preparación y aprobación siempre están bajo control del operador.",
            style="Body.TLabel", wraplength=520,
        ).pack(anchor="w", pady=(8, 17))
        cycle_name = stats["cycle_name"]
        cycle_state = stats["cycle_state"]
        self._draw_cycle_status(cycle_card, str(cycle_name), str(cycle_state))

        setup_card = ttk.Frame(lower, style="Card.TFrame", padding=20)
        setup_card.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
        ttk.Label(setup_card, text="Flujo de trabajo", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            setup_card,
            text="Registre unidades y espacios, configure compatibilidades, cierre la inscripción y "
                 "ejecute un sorteo auditable con aprobación administrativa.",
            style="Body.TLabel", wraplength=300, justify="left",
        ).pack(anchor="w", pady=(10, 17))
        ttk.Button(
            setup_card, text="Abrir ciclos y sorteos", style="Accent.TButton",
            command=lambda: self._show_page("draws"),
        ).pack(anchor="w")

        status = ttk.Frame(parent)
        status.pack(fill="x", pady=(16, 0))
        ttk.Label(
            status,
            text=f"Base de datos local: {get_database_path()}",
            style="Subtitle.TLabel", wraplength=940,
        ).pack(anchor="w")

    def _draw_cycle_status(self, parent: ttk.Frame, name: str, state: str) -> None:
        row = tk.Frame(parent, background=COLORS["accent_light"], padx=14, pady=13)
        row.pack(fill="x")
        dot = tk.Label(
            row, text="●", background=COLORS["accent_light"], foreground=COLORS["accent"],
            font=("Segoe UI", 12),
        )
        dot.pack(side="left", padx=(0, 10))
        text = tk.Frame(row, background=COLORS["accent_light"])
        text.pack(side="left", fill="x", expand=True)
        tk.Label(
            text, text=name, background=COLORS["accent_light"], foreground=COLORS["text"],
            font=("Segoe UI", 10, "bold"), anchor="w",
        ).pack(anchor="w")
        tk.Label(
            text, text=state.replace("_", " ").title(), background=COLORS["accent_light"],
            foreground=COLORS["muted"], font=("Segoe UI", 9), anchor="w",
        ).pack(anchor="w", pady=(3, 0))


def launch() -> None:
    install_exception_logging()
    startup_logger = get_app_logger("startup")
    startup_logger.info("Inicio del proceso de apertura de NOVA-app.")
    if is_license_suspended():
        startup_logger.warning("Inicio detenido porque la licencia está suspendida.")
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Licencia suspendida", LICENSE_BLOCK_MESSAGE, parent=root)
        root.destroy()
        return

    startup_logger.info("Inicialización de la base de datos.")
    initialize_database()
    app = NovaApplication()
    app.withdraw()
    login = LoginDialog(app, first_run=(user_count() == 0))
    app.wait_window(login)
    if login.user is None:
        app.destroy()
        return
    app.apply_user(login.user)
    app.deiconify()
    app.mainloop()
    startup_logger.info("La ventana principal se cerró correctamente.")
