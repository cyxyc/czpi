"""Small tkinter start dialog and native message boxes.

The dialog is closed before the run starts: any other window would appear on the Windows taskbar
and spoil the screenshots (only the browser and MS Word may be there).
"""
from __future__ import annotations

import logging
import sys
from typing import Callable

from .config import Config
from .preflight import PreflightResult

log = logging.getLogger(__name__)


def show_message(title: str, text: str, error: bool = False) -> None:
    if sys.platform == "win32":
        import ctypes

        MB_OK, MB_ICONERROR, MB_ICONINFO, MB_TOPMOST = 0x0, 0x10, 0x40, 0x40000
        ctypes.windll.user32.MessageBoxW(0, text, title, MB_OK | (MB_ICONERROR if error else MB_ICONINFO) | MB_TOPMOST)
        return
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        (messagebox.showerror if error else messagebox.showinfo)(title, text)
        root.destroy()
    except Exception:
        log.info("%s: %s", title, text)


def ask_retry(title: str, text: str) -> bool:
    """OK = retry, Cancel = abort."""
    if sys.platform == "win32":
        import ctypes

        MB_OKCANCEL, MB_ICONWARNING, MB_TOPMOST, IDOK = 0x1, 0x30, 0x40000, 1
        return ctypes.windll.user32.MessageBoxW(0, text, title, MB_OKCANCEL | MB_ICONWARNING | MB_TOPMOST) == IDOK
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        answer = messagebox.askokcancel(title, text)
        root.destroy()
        return bool(answer)
    except Exception:
        return False


def preflight_prompt(result: PreflightResult) -> bool:
    return ask_retry(
        "Eshop screenshoty – nepovolené programy na liště",
        result.describe() + "\n\nZavřete tyto programy a klikněte na OK pro opakování, nebo Storno pro ukončení.",
    )


def ask_config(defaults: Config, preflight: Callable[[], PreflightResult | None] | None = None) -> Config | None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("Eshop screenshoty")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=14)
    frame.grid()

    url = tk.StringVar(value=defaults.start_url)
    browser = tk.StringVar(value=defaults.browser)
    output = tk.StringVar(value=defaults.output_dir)
    use_llm = tk.BooleanVar(value=defaults.use_llm)
    chosen: dict = {}

    ttk.Label(frame, text="URL stránky:").grid(row=0, column=0, sticky="w")
    entry = ttk.Entry(frame, textvariable=url, width=56)
    entry.grid(row=0, column=1, columnspan=2, pady=3)
    entry.focus()
    ttk.Label(frame, text="Prohlížeč:").grid(row=1, column=0, sticky="w")
    ttk.Combobox(frame, textvariable=browser, values=["auto", "chrome", "msedge"], width=10, state="readonly").grid(
        row=1, column=1, sticky="w"
    )
    ttk.Label(frame, text="Výstupní složka:").grid(row=2, column=0, sticky="w")
    ttk.Entry(frame, textvariable=output, width=44).grid(row=2, column=1, pady=3)
    ttk.Button(frame, text="…", width=3, command=lambda: output.set(filedialog.askdirectory() or output.get())).grid(
        row=2, column=2
    )
    ttk.Checkbutton(
        frame,
        text="LLM vision záloha pro pop-upy (odešle snímek okna prohlížeče externí službě; vyžaduje ESHOPSHOT_LLM_API_KEY)",
        variable=use_llm,
    ).grid(row=3, column=0, columnspan=3, sticky="w")
    ttk.Label(
        frame,
        text="Před startem zavřete všechny programy kromě prohlížeče a MS Word.\nBěh probíhá bez dalších oken; "
        "zastavíte ho vytvořením souboru STOP ve výstupní složce.",
        foreground="#555",
    ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 4))

    def start() -> None:
        try:
            cfg = Config(**{**defaults.to_public_dict(), "start_url": url.get(), "browser": browser.get(),
                            "output_dir": output.get(), "use_llm": use_llm.get()})
            cfg.validate()
        except ValueError as exc:
            messagebox.showerror("Neplatné zadání", str(exc), parent=root)
            return
        if preflight and not cfg.skip_preflight:
            result = preflight()
            if result is not None and not result.ok:
                messagebox.showwarning("Nepovolené programy na liště", result.describe() + "\n\nZavřete je a zkuste to znovu.", parent=root)
                return
        chosen["cfg"] = cfg
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=5, column=0, columnspan=3, sticky="e")
    ttk.Button(buttons, text="Storno", command=root.destroy).grid(row=0, column=0, padx=4)
    ttk.Button(buttons, text="Start", command=start).grid(row=0, column=1)
    root.bind("<Return>", lambda _e: start())
    root.mainloop()
    return chosen.get("cfg")
