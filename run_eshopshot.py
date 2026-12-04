"""Entry point for PyInstaller (a script inside the package would break relative imports)."""
import multiprocessing
import os
import sys
import tempfile
import traceback


def _report_crash() -> None:
    text = traceback.format_exc()
    path = os.path.join(tempfile.gettempdir(), "eshopshot_crash.log")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        pass
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, f"Aplikace spadla.\nLog: {path}\n\n{text[-1500:]}", "Eshop screenshoty", 0x10)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        from eshopshot.__main__ import main

        code = main()
    except SystemExit as exc:
        code = exc.code
    except BaseException:
        _report_crash()
        code = 1
    sys.exit(code)
