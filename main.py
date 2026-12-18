"""Punto de entrada de NOVA-app."""

from nova_app.views.dashboard import launch


def main() -> None:
    launch()


if __name__ == "__main__":
    main()
