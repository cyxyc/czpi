"""Whole-screen grabbing and full-page capture by repeated mouse-wheel scrolling.

The result mimics a human doing it by hand: screenshot, scroll down with the wheel, screenshot, ...
until the bottom of the page is reached. Screenshots are never stitched or edited.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol

from playwright.sync_api import Page

from .config import Config
from .manifest import ShotRecord, now_iso, sha256_file
from .popups import PopupDismisser

log = logging.getLogger(__name__)


class ScreenGrabber(Protocol):
    def grab(self) -> bytes: ...


class DesktopGrabber:
    """Captures the primary monitor (so the Windows taskbar with date and time is visible)."""

    def grab(self) -> bytes:
        import mss
        import mss.tools

        with mss.mss() as sct:
            monitor = _primary_monitor(sct.monitors)
            img = sct.grab(monitor)
            return mss.tools.to_png(img.rgb, img.size)


def _primary_monitor(monitors: list[dict]) -> dict:
    # monitors[0] is the virtual screen of all displays; the primary one has origin (0, 0).
    for m in monitors[1:]:
        if m["left"] == 0 and m["top"] == 0:
            return m
    return monitors[1] if len(monitors) > 1 else monitors[0]


class PageGrabber:
    """Viewport-only grabber used by tests and headless CI (no desktop available)."""

    def __init__(self, page: Page):
        self.page = page

    def grab(self) -> bytes:
        return self.page.screenshot(type="png")


def make_grabber(cfg: Config, page: Page) -> ScreenGrabber:
    return DesktopGrabber() if cfg.screen_capture == "desktop" else PageGrabber(page)


SCROLL_STATE_JS = r"""
() => {
  const se = document.scrollingElement || document.documentElement;
  const hidden = (el) => ['hidden', 'clip'].includes(getComputedStyle(el).overflowY);
  const winScrollable = se.scrollHeight - window.innerHeight > 8 && !(hidden(document.documentElement) && hidden(document.body));
  if (!winScrollable) {
    let best = null;
    for (const el of document.querySelectorAll('body *')) {
      if (el.scrollHeight - el.clientHeight <= 8) continue;
      const oy = getComputedStyle(el).overflowY;
      if (oy !== 'auto' && oy !== 'scroll') continue;
      if (el.clientHeight < window.innerHeight * 0.5 || el.clientWidth < window.innerWidth * 0.5) continue;
      if (!best || el.scrollHeight > best.scrollHeight) best = el;
    }
    if (best) {
      const r = best.getBoundingClientRect();
      return { kind: 'element', y: Math.round(best.scrollTop), view: best.clientHeight, total: best.scrollHeight,
               px: Math.round(r.left + r.width / 2), py: Math.round(r.top + r.height / 2) };
    }
  }
  return { kind: 'window', y: Math.round(se.scrollTop), view: window.innerHeight, total: se.scrollHeight,
           px: window.innerWidth - 10, py: Math.round(window.innerHeight / 2) };
}
"""

SCROLL_TO_JS = r"""
(top) => {
  const se = document.scrollingElement || document.documentElement;
  se.scrollTo({ top, behavior: 'instant' });
  for (const el of document.querySelectorAll('body *')) {
    if (el.scrollTop > 0 && el.scrollHeight - el.clientHeight > 8) el.scrollTo({ top, behavior: 'instant' });
  }
}
"""

SCROLL_BY_JS = r"""
(dy) => {
  const se = document.scrollingElement || document.documentElement;
  const before = se.scrollTop;
  se.scrollBy({ top: dy, behavior: 'instant' });
  if (se.scrollTop !== before) return;
  for (const el of document.querySelectorAll('body *')) {
    if (el.scrollHeight - el.clientHeight > 8 && ['auto', 'scroll'].includes(getComputedStyle(el).overflowY)
        && el.clientHeight >= window.innerHeight * 0.5) { el.scrollBy({ top: dy, behavior: 'instant' }); }
  }
}
"""


@dataclass
class CaptureResult:
    shots: list[ShotRecord] = field(default_factory=list)
    popups: list[dict] = field(default_factory=list)
    needs_review: bool = False
    truncated: bool = False


class PageCapturer:
    def __init__(
        self,
        page: Page,
        grabber: ScreenGrabber,
        popups: PopupDismisser,
        cfg: Config,
        guard: Callable[[], None] | None = None,
        sleep: Callable[[float], None] | None = None,
    ):
        self.page = page
        self.grabber = grabber
        self.popups = popups
        self.cfg = cfg
        self.guard = guard or (lambda: None)
        self._sleep = sleep or time.sleep

    def state(self) -> dict:
        return self.page.evaluate(SCROLL_STATE_JS)

    def _wait_scroll_stable(self, timeout_s: float = 2.5) -> dict:
        deadline = time.monotonic() + timeout_s
        last = self.state()
        stable = 0
        while time.monotonic() < deadline:
            self._sleep(0.12)
            cur = self.state()
            stable = stable + 1 if cur["y"] == last["y"] else 0
            last = cur
            if stable >= 3:
                break
        return last

    def _settle(self) -> None:
        """Let lazy-loaded content arrive after a scroll step."""
        self._sleep(self.cfg.scroll_settle_ms / 1000)
        try:
            self.page.wait_for_load_state("networkidle", timeout=1500)
        except Exception:
            pass

    def _wheel(self, st: dict, dy: int) -> None:
        self.page.mouse.move(st["px"], st["py"])
        self.page.mouse.wheel(0, dy)

    def scroll_to_top(self) -> None:
        self.page.evaluate(SCROLL_TO_JS, 0)
        self._wait_scroll_stable()

    def _grab_clean(self, result: CaptureResult) -> bytes:
        png = b""
        for _ in range(self.cfg.shot_retries + 1):
            res = self.popups.ensure_clean()
            result.popups.extend(res.events)
            self.guard()
            png = self.grabber.grab()
            if not self.popups.overlay_present():
                return png
            result.popups.append({"method": "retake", "detail": "overlay appeared during capture"})
        result.needs_review = True
        return png

    def capture(self, out_dir: Path, prefix: str, run_dir: Path) -> CaptureResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        result = CaptureResult()
        self.scroll_to_top()
        self._settle()
        index = 0
        while True:
            st = self.state()
            png = self._grab_clean(result)
            index += 1
            path = out_dir / f"{prefix}_{index:03d}.png"
            path.write_bytes(png)
            result.shots.append(
                ShotRecord(
                    file=path.relative_to(run_dir).as_posix(),
                    taken_at=now_iso(),
                    scroll_y=st["y"],
                    page_height=st["total"],
                    viewport_height=st["view"],
                    sha256=sha256_file(path),
                )
            )
            if index >= self.cfg.max_scroll_shots:
                result.truncated = True
                log.warning("Scroll shot limit (%s) reached on %s", self.cfg.max_scroll_shots, self.page.url)
                break
            if self._at_bottom(st):
                self._settle()
                st = self.state()
                if self._at_bottom(st):
                    break
            dy = max(50, int(st["view"] * self.cfg.scroll_step_ratio))
            self._wheel(st, dy)
            new = self._wait_scroll_stable()
            if new["y"] <= st["y"]:
                self.page.evaluate(SCROLL_BY_JS, dy)
                new = self._wait_scroll_stable()
                if new["y"] <= st["y"]:
                    result.needs_review = True  # scrolling got stuck before the bottom was reached
                    result.popups.append({"method": "scroll_stuck", "detail": f"y={st['y']}"})
                    break
        result.needs_review = result.needs_review or any(
            e["method"] in ("force_hidden", "llm_click") for e in result.popups
        )
        return result

    @staticmethod
    def _at_bottom(st: dict) -> bool:
        return st["y"] + st["view"] >= st["total"] - 2


def timestamp_slug() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")
