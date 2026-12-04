"""Run configuration (dataclass + optional TOML file)."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

from .urls import ensure_scheme

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

DEFAULT_ALLOWED_PROCESSES = ["chrome.exe", "msedge.exe", "winword.exe"]


def default_output_dir() -> str:
    """Packaged exe: 'output' next to it if writable, else in Documents (no admin rights needed)."""
    if not getattr(sys, "frozen", False):
        return "output"
    for base in (Path(sys.executable).parent, Path.home() / "Documents"):
        target = base / "output"
        try:
            target.mkdir(parents=True, exist_ok=True)
            probe = target / ".write_test"
            probe.write_text("x")
            probe.unlink()
            return str(target)
        except OSError:
            continue
    return str(Path.home() / "eshopshot-output")


@dataclass
class Config:
    start_url: str = ""  # the one page (product, contacts, homepage, ...) to capture
    output_dir: str = field(default_factory=default_output_dir)

    browser: str = "auto"  # auto | chrome | msedge
    headless: bool = False  # only for tests/CI; real runs need the visible desktop
    locale: str = "cs-CZ"
    screen_capture: str = "desktop"  # desktop (whole screen incl. taskbar) | page (viewport only, tests)
    viewport_width: int = 1280  # used only when headless
    viewport_height: int = 800

    scroll_step_ratio: float = 0.8  # <1: consecutive shots overlap by (1 - ratio) of the window
    scroll_settle_ms: int = 800
    max_scroll_shots: int = 60
    shot_retries: int = 2

    nav_timeout_ms: int = 45000
    delay_ms: int = 1500
    popup_wait_s: float = 3.0
    cookie_policy: str = "accept"  # accept | reject_if_possible
    allow_force_hide: bool = True

    use_llm: bool = False
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"

    skip_preflight: bool = False
    allowed_processes: list[str] = field(default_factory=lambda: list(DEFAULT_ALLOWED_PROCESSES))
    preflight_pause_timeout_s: int = 300

    def validate(self) -> "Config":
        self.start_url = ensure_scheme(self.start_url)
        if self.browser not in ("auto", "chrome", "msedge"):
            raise ValueError("browser musí být auto, chrome nebo msedge")
        if self.screen_capture not in ("desktop", "page"):
            raise ValueError("screen_capture musí být desktop nebo page")
        if self.cookie_policy not in ("accept", "reject_if_possible"):
            raise ValueError("cookie_policy musí být accept nebo reject_if_possible")
        if not 0.2 <= self.scroll_step_ratio <= 0.9:
            raise ValueError("scroll_step_ratio musí být v rozsahu 0.2–0.9 (snímky se musí překrývat)")
        for name in ("max_scroll_shots", "delay_ms"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} nesmí být záporné")
        if self.max_scroll_shots < 1:
            raise ValueError("max_scroll_shots musí být alespoň 1")
        self.allowed_processes = [p.strip().lower() for p in self.allowed_processes]
        return self

    def to_public_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def load_config_file(path: str | Path, base: Config | None = None) -> Config:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    cfg = base or Config()
    known = {f.name for f in fields(Config)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Neznámé volby v konfiguraci: {', '.join(sorted(unknown))}")
    for key, value in data.items():
        setattr(cfg, key, value)
    return cfg
