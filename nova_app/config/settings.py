"""Valores de presentación y rutas persistentes de NOVA-app."""

from nova_app import __version__

APP_NAME = "NOVA-app"
APP_SUBTITLE = "Núcleo de Organización Vehicular y Asignaciones"
APP_VERSION = __version__

COLORS = {
    "sidebar": "#142638",
    "sidebar_hover": "#20394F",
    "sidebar_active": "#146B63",
    "canvas": "#F3F6F8",
    "surface": "#FFFFFF",
    "text": "#192B3A",
    "muted": "#687B89",
    "accent": "#16796F",
    "accent_light": "#E5F3F0",
    "border": "#E0E7EB",
    "warning": "#B97722",
}

NAVIGATION = (
    ("Inicio", "⌂", "dashboard"),
    ("Unidades residenciales", "▦", "units"),
    ("Vehículos", "◉", "vehicles"),
    ("Parqueaderos", "▤", "parking"),
    ("Participantes", "✓", "participants"),
    ("Compatibilidades", "⇄", "compatibility"),
    ("Ciclos y sorteos", "⟳", "draws"),
    ("Ejecutar sorteo", "▶", "lottery"),
    ("Ganadores", "★", "winners"),
    ("Reportes", "▥", "reports"),
    ("Auditoría", "◷", "audit"),
    ("Configuración", "⚙", "settings"),
)
