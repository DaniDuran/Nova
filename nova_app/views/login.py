"""Configuración inicial del administrador e inicio de sesión local."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from nova_app.config.settings import APP_NAME, COLORS
from nova_app.services.user_service import authenticate, create_user


class LoginDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, first_run: bool) -> None:
        super().__init__(master)
        self.first_run = first_run
        self.user: dict | None = None
        self._attempts = 0
        self.title("Configurar administrador" if first_run else "Iniciar sesión")
        self.configure(background=COLORS["canvas"])
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.grab_set()
        self._username = tk.StringVar()
        self._password = tk.StringVar()
        self._confirm = tk.StringVar()
        self._error = tk.StringVar()

        body = ttk.Frame(self, padding=28)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=APP_NAME, style="Title.TLabel").pack(anchor="w")
        heading = "Cree la cuenta administradora local." if first_run else "Ingrese sus credenciales locales."
        ttk.Label(body, text=heading, style="Subtitle.TLabel").pack(anchor="w", pady=(4, 17))
        ttk.Label(body, text="Usuario", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 5))
        self._username_entry = ttk.Entry(body, textvariable=self._username, width=36)
        self._username_entry.pack(fill="x", pady=(0, 12))
        ttk.Label(body, text="Contraseña", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 5))
        self._password_entry = ttk.Entry(body, textvariable=self._password, show="•", width=36)
        self._password_entry.pack(fill="x", pady=(0, 12))
        if first_run:
            ttk.Label(body, text="Confirmar contraseña", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 5))
            self._confirm_entry = ttk.Entry(body, textvariable=self._confirm, show="•", width=36)
            self._confirm_entry.pack(fill="x", pady=(0, 10))
            ttk.Label(
                body, text="Use al menos 10 caracteres. Se guardará un hash PBKDF2, no la contraseña.",
                style="Subtitle.TLabel", wraplength=360,
            ).pack(anchor="w", pady=(0, 9))
        self._error_label = ttk.Label(body, textvariable=self._error, foreground="#A43D36", wraplength=360)
        self._error_label.pack(anchor="w", pady=(0, 10))
        action = ttk.Button(
            body, text="Crear administrador" if first_run else "Iniciar sesión",
            style="Accent.TButton", command=self._submit,
        )
        action.pack(anchor="e")
        self.bind("<Return>", lambda _event: self._submit())
        self.update_idletasks()
        self.geometry(f"+{master.winfo_rootx() + 100}+{master.winfo_rooty() + 80}")
        self.deiconify()
        self.lift()
        self.focus_force()
        self._username_entry.focus_set()

    def _submit(self) -> None:
        username, password = self._username.get().strip(), self._password.get()
        if self.first_run:
            if password != self._confirm.get():
                self._error.set("Las contraseñas no coinciden.")
                return
            try:
                self.user = create_user(username, password, "ADMINISTRADOR")
            except ValueError as exc:
                self._error.set(str(exc))
                return
            self.destroy()
            return
        self.user = authenticate(username, password)
        if self.user is None:
            self._attempts += 1
            self._error.set("Usuario o contraseña incorrectos." if self._attempts < 5 else "Demasiados intentos. Cierre y vuelva a iniciar la aplicación.")
            if self._attempts >= 5:
                self._password_entry.configure(state="disabled")
            self._password.set("")
            return
        self.destroy()

    def _cancel(self) -> None:
        self.user = None
        self.destroy()
