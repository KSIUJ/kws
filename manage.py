#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys


def start_debugpy():
    """Debugger dla compose.debug.yml (DEBUGPY=1). Słucha tylko w procesie
    potomnym autoreloadera (RUN_MAIN), który faktycznie obsługuje zapytania.
    Po przeładowaniu kodu trzeba ponownie podłączyć debugger w VS Code."""
    if os.environ.get("DEBUGPY") == "1" and os.environ.get("RUN_MAIN") == "true":
        import debugpy  # noqa: T100 (tylko compose.debug.yml)

        debugpy.listen(("0.0.0.0", 5678))  # noqa: T100 (w kontenerze; na hoście tylko 127.0.0.1)
        print("debugpy nasłuchuje na :5678", flush=True)


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    start_debugpy()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
