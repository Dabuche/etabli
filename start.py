"""Point d'entrée d'Établi (lancé par START.bat avec python -I)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from etabli.__main__ import main  # noqa: E402

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:  # noqa: BLE001
        pass
    sys.exit(main())
