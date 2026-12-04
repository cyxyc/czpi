"""Taskbar pre-flight: only a browser and MS Word may be running (visible on the Windows taskbar)."""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

SHELL_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
}


@dataclass
class WindowInfo:
    title: str
    process: str  # lower-case exe name, e.g. "chrome.exe"
    pid: int = 0


@dataclass
class PreflightResult:
    ok: bool
    offenders: list[WindowInfo] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # taskbar auto-hide, wrong monitor, ...
    warnings: list[str] = field(default_factory=list)  # e.g. pinned (not running) apps
    windows: list[WindowInfo] = field(default_factory=list)

    def describe(self) -> str:
        lines: list[str] = []
        if self.offenders:
            lines.append("Na liště jsou spuštěné nepovolené programy:")
            lines += [f"  • {w.process} – {w.title or '(bez názvu)'}" for w in self.offenders]
        lines += [f"• {p}" for p in self.problems]
        return "\n".join(lines)


def evaluate_windows(
    windows: list[WindowInfo],
    allowed: list[str],
    own_pids: set[int] | None = None,
    problems: list[str] | None = None,
    warnings: list[str] | None = None,
) -> PreflightResult:
    """Pure decision logic (platform independent, unit tested)."""
    allowed_set = {a.lower() for a in allowed}
    own = own_pids or set()
    offenders = [w for w in windows if w.process.lower() not in allowed_set and w.pid not in own]
    problems = list(problems or [])
    return PreflightResult(
        ok=not offenders and not problems,
        offenders=offenders,
        problems=problems,
        warnings=list(warnings or []),
        windows=windows,
    )


def is_windows() -> bool:
    return sys.platform == "win32"


def check_taskbar(allowed: list[str], include_own_process: bool = True) -> PreflightResult:
    if not is_windows():
        raise NotImplementedError("Kontrola lišty je dostupná jen ve Windows (použijte skip_preflight pro vývoj).")
    windows = list_taskbar_windows()
    problems = taskbar_problems()
    own = {os.getpid()} if include_own_process else set()
    return evaluate_windows(windows, allowed, own, problems, pinned_warnings(allowed))


# ---------------------------------------------------------------- Windows implementation
def list_taskbar_windows() -> list[WindowInfo]:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi
    GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, GW_OWNER = -20, 0x80, 0x40000, 4
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DWMWA_CLOAKED = 14

    def exe_name(pid: int) -> str:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
            return ""
        finally:
            kernel32.CloseHandle(handle)

    result: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        cloaked = wintypes.DWORD(0)
        dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        owner = user32.GetWindow(hwnd, GW_OWNER)
        if ex & WS_EX_TOOLWINDOW or (owner and not ex & WS_EX_APPWINDOW):
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if cls.value in SHELL_CLASSES:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if not title.value:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        result.append(WindowInfo(title=title.value, process=exe_name(pid.value), pid=pid.value))
        return True

    user32.EnumWindows(callback, 0)
    return result


def taskbar_problems() -> list[str]:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    problems: list[str] = []
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    class APPBARDATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
            ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM),
        ]

    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(APPBARDATA)
    ABM_GETSTATE, ABS_AUTOHIDE = 4, 1
    if shell32.SHAppBarMessage(ABM_GETSTATE, ctypes.byref(abd)) & ABS_AUTOHIDE:
        problems.append("Lišta Windows je nastavena na automatické skrývání – vypněte ho (Nastavení → Hlavní panel).")

    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if not tray:
        problems.append("Nepodařilo se najít hlavní panel Windows.")
    else:
        rect = wintypes.RECT()
        user32.GetWindowRect(tray, ctypes.byref(rect))
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        if rect.right <= 0 or rect.bottom <= 0 or rect.left >= sw or rect.top >= sh:
            problems.append("Hlavní panel není na primárním monitoru, snímky by ho neobsahovaly.")
    return problems


def pinned_warnings(allowed: list[str]) -> list[str]:  # pragma: no cover - Windows only
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    folder = Path(appdata) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar"
    if not folder.is_dir():
        return []
    allowed_stems = {Path(a).stem.lower() for a in allowed}
    names = ("chrome", "edge", "word", *allowed_stems)
    extra = [p.stem for p in folder.glob("*.lnk") if not any(n in p.stem.lower() for n in names)]
    if extra:
        return ["Na liště jsou připnuté další ikony (nejsou spuštěné, ale budou na snímku vidět): " + ", ".join(extra)]
    return []
