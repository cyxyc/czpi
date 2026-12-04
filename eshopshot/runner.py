"""Orchestration: preflight -> browser -> one page scrolled top to bottom -> .docx."""
from __future__ import annotations

import logging
import platform
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import __version__
from .browser import open_browser
from .capture import PageCapturer, ScreenGrabber, make_grabber
from .config import Config
from .docx_report import build_docx
from .logging_setup import attach_run_log
from .manifest import Manifest, PageRecord, now_iso
from .popups import PopupDismisser
from .popups_llm import LlmVision
from .preflight import PreflightResult, check_taskbar
from .urls import host_key, slug_from_url, slugify

log = logging.getLogger(__name__)

CHALLENGE_TITLE = re.compile(r"just a moment|attention required|captcha|access denied|are you a robot|ověření", re.I)


class RunAborted(Exception):
    pass


class PreflightError(RunAborted):
    pass


@dataclass
class RunResult:
    run_dir: Path
    status: str
    shots: int
    docx: Path | None = None


class Runner:
    def __init__(
        self,
        cfg: Config,
        on_preflight_violation: Callable[[PreflightResult], bool] | None = None,
        grabber_factory: Callable[[Config, object], ScreenGrabber] | None = None,
        sleep: Callable[[float], None] | None = None,
    ):
        self.cfg = cfg.validate()
        self.on_violation = on_preflight_violation
        self.grabber_factory = grabber_factory or make_grabber
        self._sleep = sleep or time.sleep
        self.run_dir = self._prepare_run_dir()
        self.stop_file = self.run_dir / "STOP"
        self.manifest = Manifest(self.run_dir)
        self.page = None
        self.docx_path: Path | None = None
        self.preflight_events: list[dict] = []

    # ---- setup ----
    def _prepare_run_dir(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"{slugify(host_key(self.cfg.start_url), 40)}_{slug_from_url(self.cfg.start_url)}"
        run_dir = Path(self.cfg.output_dir) / name / stamp
        run_dir.mkdir(parents=True, exist_ok=False)
        return run_dir

    # ---- preflight ----
    def _ensure_preflight(self) -> None:
        if self.cfg.skip_preflight:
            return
        deadline = time.monotonic() + self.cfg.preflight_pause_timeout_s
        while True:
            result = check_taskbar(self.cfg.allowed_processes)
            if result.ok:
                return
            self.preflight_events.append({"at": now_iso(), "detail": result.describe()})
            log.warning("Preflight failed:\n%s", result.describe())
            if not self.on_violation or not self.on_violation(result) or time.monotonic() > deadline:
                raise PreflightError(result.describe())

    def _guard(self) -> None:
        if self.stop_requested():
            raise RunAborted("Běh byl zastaven (soubor STOP nebo zavřené okno prohlížeče).")
        self._ensure_preflight()
        try:
            self.page.bring_to_front()
        except Exception as exc:
            raise RunAborted(f"Okno prohlížeče není dostupné: {exc}") from exc

    def stop_requested(self) -> bool:
        return self.stop_file.exists() or (self.page is not None and self.page.is_closed())

    # ---- navigation ----
    def _visit(self, url: str) -> bool:
        self._guard()
        self._sleep(self.cfg.delay_ms / 1000)
        try:
            resp = self.page.goto(url, wait_until="domcontentloaded")
            try:
                self.page.wait_for_load_state("load", timeout=15000)
            except Exception:
                pass
        except Exception as exc:
            if self.page.is_closed():
                raise RunAborted("Okno prohlížeče bylo zavřeno.") from exc
            log.warning("Navigation to %s failed: %s", url, str(exc).splitlines()[0])
            return False
        if resp is not None and resp.status >= 400:
            log.warning("HTTP %s for %s", resp.status, url)
            return False
        self.popups.wait_and_dismiss()
        return True

    # ---- capture ----
    def _capture(self, kind: str, url: str, folder: Path, prefix: str) -> PageRecord:
        rec = PageRecord(kind=kind, url=url, started_at=now_iso(), folder=folder.relative_to(self.run_dir).as_posix())
        result = self.capturer.capture(folder, prefix, self.run_dir)
        rec.final_url = self.page.url
        rec.title = self.page.title()
        rec.shots = result.shots
        rec.popups = result.popups
        rec.needs_review = result.needs_review
        rec.truncated = result.truncated
        if CHALLENGE_TITLE.search(rec.title):
            rec.needs_review = True
            rec.notes.append("Možná bot-challenge / CAPTCHA – zkontrolujte snímky.")
        return rec

    # ---- main ----
    def run(self) -> RunResult:
        cfg = self.cfg
        log_handler = attach_run_log(self.run_dir)
        status = "completed"
        try:
            self.manifest.set_meta(
                tool_version=__version__,
                start_url=cfg.start_url,
                started_at=now_iso(),
                platform=platform.platform(),
                python=platform.python_version(),
                timezone=str(datetime.now().astimezone().tzinfo),
                config=cfg.to_public_dict(),
                preflight="skipped" if cfg.skip_preflight else "required",
                status="running",
            )
            self.manifest.save()
            self._ensure_preflight()
            with open_browser(cfg) as session:
                self.page = session.page
                self.manifest.set_meta(browser=f"{session.channel} {session.version}")
                self.popups = PopupDismisser(self.page, cfg, llm=LlmVision.from_config(cfg))
                self.capturer = PageCapturer(
                    self.page, self.grabber_factory(cfg, self.page), self.popups, cfg, guard=self._guard
                )
                status = self._capture_page()
        except RunAborted as exc:
            status = "aborted"
            log.error("Run aborted: %s", exc)
            self.manifest.set_meta(abort_reason=str(exc))
        except Exception as exc:
            status = "failed"
            log.exception("Run failed")
            self.manifest.set_meta(abort_reason=repr(exc))
        finally:
            self.manifest.set_meta(status=status, finished_at=now_iso(), preflight_events=self.preflight_events)
            self.manifest.save()
            self.manifest.write_index()
            logging.getLogger().removeHandler(log_handler)
            log_handler.close()
        pages = self.manifest.data["pages"]
        shots = sum(len(p["shots"]) for p in pages)
        return RunResult(self.run_dir, status, shots, self.docx_path)

    def _capture_page(self) -> str:
        cfg = self.cfg
        if not self._visit(cfg.start_url):
            raise RunAborted(f"Stránku se nepodařilo načíst: {cfg.start_url}")
        rec = self._capture("page", cfg.start_url, self.run_dir / "screenshots", "screen")
        self.manifest.add_page(rec)
        log.info("Page captured (%s shots): %s", len(rec.shots), rec.title)
        notes = []
        if rec.needs_review:
            notes.append("Pozor: snímky vyžadují kontrolu (pop-up, CAPTCHA nebo zaseknuté scrollování).")
        if rec.truncated:
            notes.append(f"Pozor: dosažen limit {cfg.max_scroll_shots} snímků, stránka nemusí být zachycena celá.")
        self.docx_path = build_docx(
            self.run_dir / f"{self.run_dir.parent.name}.docx",
            rec.final_url or rec.url,
            rec.title,
            datetime.now().strftime("%d. %m. %Y %H:%M"),
            [self.run_dir / s.file for s in rec.shots],
            " ".join(notes),
        )
        self.manifest.set_meta(docx=self.docx_path.name)
        return "completed"
