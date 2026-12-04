"""Entry point for PyInstaller (a script inside the package would break relative imports)."""
import sys

from eshopshot.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
