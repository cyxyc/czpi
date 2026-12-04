"""Launch a real (headed) Chrome/Edge via Playwright, maximised and in the foreground."""
from __future__ import annotations

import logging
import tempfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

from .config import Config

log = logging.getLogger(__name__)

LAUNCH_ARGS = [
    "--start-maximized",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-notifications",
    "--disable-search-engine-choice-screen",
    "--disable-features=Translate,TranslateUI,PasswordLeakDetection",
    "--password-store=basic",
    "--disable-infobars",
]


class BrowserSession:
    def __init__(self, context: BrowserContext, page: Page, channel: str):
        self.context = context
        self.page = page
        self.channel = channel

    @property
    def version(self) -> str:
        return self.context.browser.version if self.context.browser else ""


def _channels(cfg: Config) -> list[str]:
    return ["chrome", "msedge"] if cfg.browser == "auto" else [cfg.browser]


def _maximize(context: BrowserContext, page: Page) -> None:
    try:
        cdp = context.new_cdp_session(page)
        window = cdp.send("Browser.getWindowForTarget")
        cdp.send("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": "maximized"}})
    except Exception as exc:  # not supported in headless / older builds
        log.debug("Maximize via CDP failed: %s", exc)


def _guard_extra_pages(context: BrowserContext, main: Page) -> None:
    def on_page(new: Page) -> None:
        if new != main:
            log.info("Closing unexpected window/tab: %s", new.url)
            try:
                new.close()
                main.bring_to_front()
            except Exception:
                pass

    context.on("page", on_page)


@contextmanager
def open_browser(cfg: Config):
    with sync_playwright() as pw, tempfile.TemporaryDirectory(prefix="eshopshot-profile-") as profile:
        last_error: Exception | None = None
        for channel in _channels(cfg):
            try:
                options: dict = dict(
                    channel=channel,
                    headless=cfg.headless,
                    args=LAUNCH_ARGS,
                    ignore_default_args=["--enable-automation"],
                    locale=cfg.locale,
                    accept_downloads=False,
                    permissions=[],
                )
                if cfg.headless:
                    options["viewport"] = {"width": cfg.viewport_width, "height": cfg.viewport_height}
                else:
                    options["no_viewport"] = True
                context = pw.chromium.launch_persistent_context(str(Path(profile)), **options)
                break
            except Exception as exc:
                log.warning("Browser channel %s unavailable: %s", channel, str(exc).splitlines()[0])
                last_error = exc
        else:
            raise RuntimeError(
                "Nepodařilo se spustit Chrome ani Edge. Nainstalujte Google Chrome nebo Microsoft Edge."
            ) from last_error

        try:
            page = context.pages[0] if context.pages else context.new_page()
            context.set_default_navigation_timeout(cfg.nav_timeout_ms)
            context.set_default_timeout(10000)
            page.on("dialog", lambda d: d.dismiss())
            _guard_extra_pages(context, page)
            if not cfg.headless:
                _maximize(context, page)
            page.bring_to_front()
            yield BrowserSession(context, page, channel)
        finally:
            try:
                context.close()
            except Exception:
                pass
