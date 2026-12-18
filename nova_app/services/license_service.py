"""Control local de acceso de NOVA-app."""

from __future__ import annotations

from datetime import date


LICENSE_BLOCK_DATE = date(2027, 6, 1)
LICENSE_BLOCK_MESSAGE = (
    "La licencia fue suspendida. Para recuperar el acceso, comuníquese con Minksoft."
)


def is_license_suspended(today: date | None = None) -> bool:
    """Bloquea el inicio a partir del 1 de junio de 2027."""
    return (today or date.today()) >= LICENSE_BLOCK_DATE
