"""Package entry point.

- `python -m app` launches the desktop UI.
- `python -m app stock|fefo|dispense ...` preserves the existing CLI.
"""
from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from .cli import main as cli_main

        cli_main()
        return 0

    from .gui import main as gui_main

    return gui_main()


if __name__ == "__main__":
    raise SystemExit(main())
