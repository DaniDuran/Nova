"""Configuración de reglas, usuarios locales y copias de seguridad."""

from __future__ import annotations

from tkinter import filedialog, messagebox, simpledialog, ttk
import tkinter as tk
import sqlite3

from nova_app.config.settings import COLORS
from nova_app.database.connection import get_database_path
from nova_app.services.backup_service import create_manual_backup, list_backups, restore_backup
from nova_app.services.settings_service import (
    load_draw_settings,
    save_draw_settings,
    save_recent_winners_limit,
)
from nova_app.services.user_service import create_user, list_users, set_user_active, set_user_password
from nova_app.services.maintenance_service import clear_system_data


class SettingsView(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self._user = getattr(master.winfo_toplevel(), "active_user", None) or {}
        self._parking_vars: dict[str, tk.BooleanVar] = {}
        self._vehicle_vars: dict[str, tk.BooleanVar] = {}
        self._owner_percentage = tk.StringVar(value="70")
        self._renter_percentage = tk.StringVar(value="30")
        self._interval_seconds = tk.StringVar(value="4")
        self._recent_winners_limit = tk.StringVar(value="10")
        self._build()
        self.refresh()

    @property
    def is_admin(self) -> bool:
        return self._user.get("rol") == "ADMINISTRADOR"

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(5, 12))
        ttk.Label(header, text="Configuración", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header, text="Use las pestañas para consultar usuarios, reglas y copias de seguridad.", style="Subtitle.TLabel"
        ).pack(anchor="w", pady=(5, 0))

        self._sections = ttk.Notebook(self)
        self._sections.pack(fill="both", expand=True)

        users_page = ttk.Frame(self._sections, padding=(0, 12, 0, 0))
        rules_page = ttk.Frame(self._sections, padding=(0, 12, 0, 0))
        backup_page = ttk.Frame(self._sections, padding=(0, 12, 0, 0))
        self._sections.add(users_page, text="Usuarios locales")
        self._sections.add(rules_page, text="Reglas del sorteo")
        self._sections.add(backup_page, text="Copias de seguridad")

        if self.is_admin:
            self._build_users(users_page)
            self._build_draw_settings(rules_page)
            self._sections.select(users_page)
        else:
            self._build_restricted_section(users_page, "Usuarios locales")
            self._build_restricted_section(rules_page, "Reglas del sorteo")
            self._sections.select(backup_page)
        self._build_backup(backup_page)

    @staticmethod
    def _build_restricted_section(parent: ttk.Frame, title: str) -> None:
        panel = ttk.Frame(parent, style="Card.TFrame", padding=18)
        panel.pack(fill="x")
        ttk.Label(panel, text=title, style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            panel, text="Solo un usuario administrador puede consultar o cambiar esta sección.",
            style="Body.TLabel",
        ).pack(anchor="w", pady=(7, 0))

    def _build_backup(self, parent: ttk.Frame) -> None:
        backup = ttk.Frame(parent, style="Card.TFrame", padding=14)
        backup.pack(fill="x", anchor="n")
        ttk.Label(backup, text="Base de datos y copias", style="Section.TLabel").pack(anchor="w")
        self._db_path = ttk.Label(backup, style="Subtitle.TLabel", wraplength=850)
        self._db_path.pack(anchor="w", pady=(4, 9))
        actions = ttk.Frame(backup, style="Card.TFrame")
        actions.pack(fill="x")
        ttk.Button(actions, text="Crear copia", command=self._create_backup).pack(side="left")
        ttk.Button(actions, text="Restaurar copia", command=self._restore_backup).pack(side="left", padx=(8, 0))
        self._backup_summary = ttk.Label(actions, style="Subtitle.TLabel")
        self._backup_summary.pack(side="left", padx=14)
        if self.is_admin:
            maintenance = ttk.Frame(parent, style="Card.TFrame", padding=14)
            maintenance.pack(fill="x", pady=(12, 0), anchor="n")
            ttk.Label(maintenance, text="Restablecer datos para pruebas", style="Section.TLabel").pack(anchor="w")
            ttk.Label(
                maintenance,
                text=(
                    "Elimina unidades, parqueaderos, vehículos, ciclos, sorteos, compatibilidades, auditoría, registros locales y copias internas. "
                    "Conserva las cuentas de usuario y restablece la configuración a sus valores predeterminados."
                ),
                style="Body.TLabel", wraplength=850, justify="left",
            ).pack(anchor="w", pady=(6, 10))
            ttk.Button(
                maintenance, text="Limpiar sistema", command=self._clear_system,
            ).pack(anchor="e")

    def _build_draw_settings(self, parent: ttk.Frame) -> None:
        settings = load_draw_settings()
        card = ttk.Frame(parent, style="Card.TFrame", padding=14)
        card.pack(fill="x", pady=(0, 10))
        top = ttk.Frame(card, style="Card.TFrame")
        top.pack(fill="x")
        ttk.Label(top, text="Reglas de asignación", style="Section.TLabel").pack(side="left")
        ttk.Label(top, text="Máximo por unidad", style="Subtitle.TLabel").pack(side="left", padx=(20, 7))
        current_max = str(settings["max_per_unit"])
        max_label = "Sin límite" if current_max in ("0", "sin_limite") else current_max
        self._max_per_unit = tk.StringVar(value=max_label)
        ttk.Combobox(top, textvariable=self._max_per_unit, values=("1", "2", "3", "Sin límite"), state="readonly", width=11).pack(side="left")
        self._interval_seconds.set(settings["interval_seconds"])
        ttk.Label(top, text="Espera entre asignaciones (segundos)", style="Subtitle.TLabel").pack(side="left", padx=(18, 6))
        ttk.Entry(top, textvariable=self._interval_seconds, width=5).pack(side="left")

        allocation = ttk.Frame(card, style="Card.TFrame")
        allocation.pack(fill="x", pady=(10, 0))
        self._owner_percentage.set(settings["owner_percentage"])
        self._renter_percentage.set(settings["renter_percentage"])
        ttk.Label(allocation, text="Distribución de parqueaderos", style="Subtitle.TLabel").pack(side="left", padx=(0, 12))
        ttk.Label(allocation, text="Propietarios", style="Subtitle.TLabel").pack(side="left")
        ttk.Entry(allocation, textvariable=self._owner_percentage, width=5).pack(side="left", padx=(5, 3))
        ttk.Label(allocation, text="%", style="Subtitle.TLabel").pack(side="left")
        ttk.Label(allocation, text="Arrendatarios", style="Subtitle.TLabel").pack(side="left", padx=(15, 0))
        ttk.Entry(allocation, textvariable=self._renter_percentage, width=5).pack(side="left", padx=(5, 3))
        ttk.Label(allocation, text="% (deben sumar 100%)", style="Subtitle.TLabel").pack(side="left")

        groups = ttk.Frame(card, style="Card.TFrame")
        groups.pack(fill="x", pady=(10, 0))
        groups.columnconfigure(0, weight=1)
        groups.columnconfigure(1, weight=1)
        parking_box = ttk.LabelFrame(groups, text="Tipos de parqueadero prioritarios", padding=9)
        parking_box.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        for row, item in enumerate(settings["parking_types"]):
            variable = tk.BooleanVar(value=item["codigo"] in settings["priority_parking_codes"])
            self._parking_vars[item["codigo"]] = variable
            ttk.Checkbutton(parking_box, text=item["nombre"], variable=variable).grid(row=row, column=0, sticky="w", pady=1)
        vehicle_box = ttk.LabelFrame(groups, text="Vehículos elegibles en prioridad", padding=9)
        vehicle_box.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        for row, item in enumerate(settings["vehicle_types"]):
            variable = tk.BooleanVar(value=item["codigo"] in settings["priority_vehicle_codes"])
            self._vehicle_vars[item["codigo"]] = variable
            ttk.Checkbutton(vehicle_box, text=item["nombre"], variable=variable).grid(row=row, column=0, sticky="w", pady=1)

        options = ttk.Frame(card, style="Card.TFrame")
        options.pack(fill="x", pady=(9, 0))
        self._priority_rule = tk.StringVar(value=settings["priority_rule"])
        ttk.Label(options, text="Regla", style="Subtitle.TLabel").pack(side="left")
        ttk.Radiobutton(options, text="Preferir espacios prioritarios", variable=self._priority_rule, value="PREFERIR_PRIORITARIOS").pack(side="left", padx=(8, 0))
        ttk.Radiobutton(options, text="Usar solo espacios prioritarios", variable=self._priority_rule, value="SOLO_PRIORITARIOS").pack(side="left", padx=(8, 0))
        self._priority_treatment = tk.StringVar(value=settings["priority_treatment"])
        ttk.Label(options, text="Cupos sin asignar", style="Subtitle.TLabel").pack(side="left", padx=(18, 7))
        ttk.Combobox(
            options, textvariable=self._priority_treatment,
            values=("liberar_en_fase_general", "mantener_reservados"), state="readonly", width=25,
        ).pack(side="left")
        ttk.Button(card, text="Guardar reglas", style="Accent.TButton", command=self._save_settings).pack(anchor="e", pady=(10, 0))
        self._priority_count = ttk.Label(card, text=f"El inventario tiene {settings['reserved_count']} espacios de tipos prioritarios.", style="Subtitle.TLabel")
        self._priority_count.pack(anchor="w", pady=(7, 0))

        recent_row = ttk.Frame(card, style="Card.TFrame")
        recent_row.pack(fill="x", pady=(12, 0))
        self._recent_winners_limit.set(str(settings["recent_winners_limit"]))
        ttk.Label(recent_row, text="Ganadores recientes a mostrar", style="Subtitle.TLabel").pack(side="left")
        ttk.Spinbox(
            recent_row, from_=1, to=100, textvariable=self._recent_winners_limit, width=6,
        ).pack(side="left", padx=(8, 5))
        ttk.Label(recent_row, text="filas · placa y parqueadero", style="Subtitle.TLabel").pack(side="left")
        ttk.Button(
            recent_row, text="Guardar cantidad", command=self._save_recent_limit,
        ).pack(side="right")

    def _build_users(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=14)
        card.pack(fill="both", expand=True, anchor="n")
        toolbar = ttk.Frame(card, style="Card.TFrame")
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(toolbar, text="Usuarios locales", style="Section.TLabel").pack(side="left")
        ttk.Button(toolbar, text="Crear usuario", command=self._create_user).pack(side="right")
        ttk.Button(toolbar, text="Activar / desactivar", command=self._toggle_user).pack(side="right", padx=(0, 8))
        ttk.Button(toolbar, text="Restablecer contraseña", command=self._reset_password).pack(side="right", padx=(0, 8))
        table_frame = ttk.Frame(card, style="Card.TFrame")
        table_frame.pack(fill="both", expand=True)
        self._users_table = ttk.Treeview(table_frame, columns=("username", "role", "state", "last_login"), show="headings", height=10)
        for column, heading, width in (
            ("username", "USUARIO", 180), ("role", "PERFIL", 160), ("state", "ESTADO", 120), ("last_login", "ÚLTIMO ACCESO", 220),
        ):
            self._users_table.heading(column, text=heading)
            self._users_table.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self._users_table.yview)
        self._users_table.configure(yscrollcommand=scrollbar.set)
        self._users_table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def refresh(self) -> None:
        backups = list_backups()
        users = list_users() if self.is_admin and hasattr(self, "_users_table") else []
        self._db_path.configure(text=f"Base activa: {get_database_path()}")
        self._backup_summary.configure(text=f"{len(backups)} copia(s) registrada(s)")
        if self.is_admin and hasattr(self, "_users_table"):
            self._users_table.delete(*self._users_table.get_children())
            for user in users:
                self._users_table.insert(
                    "", "end", iid=str(user["id"]),
                    values=(user["nombre_usuario"], user["rol"].title(), "Activo" if user["activo"] else "Inactivo", user["ultimo_acceso"] or "—"),
                )

    def _save_settings(self) -> None:
        if not self.is_admin:
            return
        try:
            save_draw_settings(
                max_per_unit=self._max_per_unit.get(),
                priority_parking_codes=[code for code, var in self._parking_vars.items() if var.get()],
                priority_vehicle_codes=[code for code, var in self._vehicle_vars.items() if var.get()],
                priority_rule=self._priority_rule.get(), priority_treatment=self._priority_treatment.get(),
                actor=self._user["nombre_usuario"],
                owner_percentage=self._owner_percentage.get(),
                renter_percentage=self._renter_percentage.get(),
                interval_seconds=self._interval_seconds.get(),
            )
        except ValueError as exc:
            messagebox.showerror("No se pudo guardar", str(exc), parent=self)
            return
        settings = load_draw_settings()
        self._priority_count.configure(text=f"El inventario tiene {settings['reserved_count']} espacios de tipos prioritarios.")
        messagebox.showinfo("Configuración guardada", "Las reglas se aplicarán a los siguientes sorteos.", parent=self)

    def _save_recent_limit(self) -> None:
        if not self.is_admin:
            return
        try:
            saved_limit = save_recent_winners_limit(
                self._recent_winners_limit.get(), self._user["nombre_usuario"],
            )
        except ValueError as exc:
            messagebox.showerror("Cantidad no válida", str(exc), parent=self)
            return
        self._recent_winners_limit.set(str(saved_limit))
        messagebox.showinfo(
            "Cantidad guardada", f"Se mostrarán hasta {saved_limit} ganadores recientes en la pantalla del sorteo.",
            parent=self,
        )

    def _create_backup(self) -> None:
        destination = filedialog.asksaveasfilename(
            parent=self, title="Crear copia de seguridad", defaultextension=".sqlite3",
            initialfile="nova_app_respaldo.sqlite3", filetypes=(("Base SQLite", "*.sqlite3"), ("Todos", "*.*")),
        )
        if not destination:
            return
        try:
            path = create_manual_backup(destination, actor=self._user.get("nombre_usuario", "Operador local"))
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se pudo crear la copia", str(exc), parent=self)
            return
        self.refresh()
        messagebox.showinfo("Copia creada", f"Respaldo guardado en:\n{path}", parent=self)

    def _restore_backup(self) -> None:
        source = filedialog.askopenfilename(
            parent=self, title="Seleccionar copia para restaurar",
            filetypes=(("Bases SQLite", "*.sqlite3 *.db"), ("Todos", "*.*")),
        )
        if not source:
            return
        if not messagebox.askyesno(
            "Confirmar restauración",
            "La restauración reemplazará la base activa. Se guardará antes una copia de seguridad. "
            "La aplicación se cerrará para que vuelva a iniciar sesión. ¿Continuar?",
            parent=self,
        ):
            return
        try:
            safety_path = restore_backup(source, actor=self._user.get("nombre_usuario", "Administrador"))
        except (OSError, ValueError) as exc:
            messagebox.showerror("No se pudo restaurar", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Restauración completada", f"Se restauró la base y se guardó el estado anterior en:\n{safety_path}\n\nVuelva a iniciar NOVA-app.", parent=self
        )
        self.winfo_toplevel().destroy()

    def _clear_system(self) -> None:
        if not self.is_admin:
            messagebox.showerror("Permiso requerido", "Solo un administrador puede limpiar el sistema.", parent=self)
            return
        if not messagebox.askyesno(
            "Limpiar sistema",
            "Se eliminarán permanentemente las unidades residenciales, parqueaderos, vehículos, ciclos, inscripciones, "
            "sorteos, compatibilidades, configuraciones personalizadas, auditoría, registros locales y copias internas. "
            "Se conservarán todas las cuentas de usuario y se restaurarán los valores predeterminados de configuración. "
            "Los respaldos exportados manualmente fuera de la carpeta de NOVA-app no se borrarán. "
            "Esta operación no se puede deshacer. ¿Desea continuar?",
            icon="warning", parent=self,
        ):
            return
        confirmation = simpledialog.askstring(
            "Confirmación final",
            "Escriba LIMPIAR para borrar los datos del sistema y cerrar la aplicación:",
            parent=self,
        )
        if confirmation is None:
            return
        if confirmation.strip().upper() != "LIMPIAR":
            messagebox.showinfo("Limpieza cancelada", "La palabra de confirmación no coincide. No se borró nada.", parent=self)
            return
        try:
            summary = clear_system_data()
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("No se pudo limpiar el sistema", str(exc), parent=self)
            return

        message = (
            "Sistema limpio.\n\n"
            f"Cuentas de usuario conservadas: {summary['preserved_users']}\n"
            f"Unidades eliminadas: {summary['deleted_units']}\n"
            f"Parqueaderos eliminados: {summary['deleted_parking']}\n"
            f"Vehículos eliminados: {summary['deleted_vehicles']}\n"
            f"Ciclos eliminados: {summary['deleted_cycles']}\n"
            f"Sorteos eliminados: {summary['deleted_draws']}\n\n"
            "La configuración y los catálogos quedaron restablecidos. Inicie sesión con una cuenta conservada."
        )
        if summary["backup_cleanup_failures"] or summary["log_cleanup_failures"]:
            message += (
                "\n\nNo se pudieron eliminar algunos registros o respaldos internos; revise la carpeta de datos de NOVA-app."
            )
        messagebox.showinfo("Sistema limpio", message, parent=self)
        self.winfo_toplevel().destroy()

    def _create_user(self) -> None:
        if self.is_admin:
            UserDialog(self, self._user["nombre_usuario"], self.refresh)

    def _toggle_user(self) -> None:
        selected = self._users_table.selection() if hasattr(self, "_users_table") else ()
        if not selected:
            messagebox.showinfo("Seleccionar usuario", "Seleccione un usuario de la tabla.", parent=self)
            return
        user_id = int(selected[0])
        current = next((item for item in list_users() if item["id"] == user_id), None)
        if current is None:
            self.refresh()
            return
        next_state = not bool(current["activo"])
        if not messagebox.askyesno("Confirmar cambio", f"¿Desea {'activar' if next_state else 'desactivar'} a {current['nombre_usuario']}?", parent=self):
            return
        try:
            set_user_active(user_id, next_state, self._user["nombre_usuario"])
        except ValueError as exc:
            messagebox.showerror("No se pudo cambiar", str(exc), parent=self)
            return
        self.refresh()

    def _reset_password(self) -> None:
        selected = self._users_table.selection() if hasattr(self, "_users_table") else ()
        if not selected:
            messagebox.showinfo("Seleccionar usuario", "Seleccione un usuario de la tabla.", parent=self)
            return
        user_id = int(selected[0])
        target = next((item for item in list_users() if item["id"] == user_id), None)
        if target is None:
            self.refresh()
            return
        PasswordResetDialog(self, user_id, target["nombre_usuario"], self._user["nombre_usuario"], self.refresh)


class UserDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, actor: str, on_save=None) -> None:
        super().__init__(master)
        self._actor, self._on_save = actor, on_save
        self.title("Crear usuario local")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._username = tk.StringVar()
        self._password = tk.StringVar()
        self._confirm = tk.StringVar()
        self._role = tk.StringVar(value="OPERADOR")
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Nueva cuenta", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        for row, label, variable in (
            (1, "Usuario", self._username), (2, "Contraseña (mínimo 10 caracteres)", self._password),
            (3, "Confirmar contraseña", self._confirm),
        ):
            ttk.Label(body, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 14), pady=6)
            ttk.Entry(body, textvariable=variable, show="•" if row > 1 else "", width=33).grid(row=row, column=1, sticky="ew", pady=6)
        ttk.Label(body, text="Perfil", style="Subtitle.TLabel").grid(row=4, column=0, sticky="w", padx=(0, 14), pady=6)
        ttk.Combobox(body, textvariable=self._role, values=("OPERADOR", "ADMINISTRADOR"), state="readonly", width=30).grid(row=4, column=1, sticky="ew", pady=6)
        buttons = ttk.Frame(body)
        buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Crear cuenta", style="Accent.TButton", command=self._save).pack(side="right")

    def _save(self) -> None:
        if self._password.get() != self._confirm.get():
            messagebox.showerror("Contraseña", "Las contraseñas no coinciden.", parent=self)
            return
        try:
            create_user(self._username.get(), self._password.get(), self._role.get())
        except ValueError as exc:
            messagebox.showerror("No se pudo crear", str(exc), parent=self)
            return
        if self._on_save:
            self._on_save()
        self.destroy()


class PasswordResetDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, user_id: int, username: str, actor: str, on_save=None) -> None:
        super().__init__(master)
        self._user_id, self._username, self._actor, self._on_save = user_id, username, actor, on_save
        self.title("Restablecer contraseña")
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self._password = tk.StringVar()
        self._confirm = tk.StringVar()
        body = ttk.Frame(self, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Nueva contraseña para {username}", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        for row, label, variable in (
            (1, "Contraseña nueva (mínimo 10 caracteres)", self._password),
            (2, "Confirmar contraseña", self._confirm),
        ):
            ttk.Label(body, text=label, style="Subtitle.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=6)
            ttk.Entry(body, textvariable=variable, show="•", width=32).grid(row=row, column=1, sticky="ew", pady=6)
        buttons = ttk.Frame(body)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Guardar contraseña", style="Accent.TButton", command=self._save).pack(side="right")

    def _save(self) -> None:
        if self._password.get() != self._confirm.get():
            messagebox.showerror("Contraseña", "Las contraseñas no coinciden.", parent=self)
            return
        try:
            set_user_password(self._user_id, self._password.get(), self._actor)
        except ValueError as exc:
            messagebox.showerror("No se pudo cambiar", str(exc), parent=self)
            return
        if self._on_save:
            self._on_save()
        self.destroy()
