from __future__ import annotations

import argparse
import logging
import sys

from .config import Config, load_config_file
from .logging_setup import setup_logging
from .preflight import check_taskbar, is_windows

log = logging.getLogger("eshopshot")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="eshopshot", description="Screenshoty jedné konkrétní stránky (od shora dolů) do dokumentu .docx.")
    p.add_argument("--url", help="URL stránky (produkt, kontakty, homepage…); bez ní se otevře dialog")
    p.add_argument("--config", help="TOML soubor s volbami")
    p.add_argument("--output", help="výstupní složka")
    p.add_argument("--browser", choices=["auto", "chrome", "msedge"])
    p.add_argument("--llm", action="store_true", help="zapnout LLM vision zálohu (vyžaduje ESHOPSHOT_LLM_API_KEY)")
    p.add_argument("--skip-preflight", action="store_true", help="přeskočit kontrolu lišty (jen vývoj/testy!)")
    p.add_argument("--headless", action="store_true", help="vývoj/CI: bez okna a bez snímání plochy")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def config_from_args(args: argparse.Namespace) -> Config:
    cfg = load_config_file(args.config) if args.config else Config()
    for attr, value in (("start_url", args.url), ("output_dir", args.output), ("browser", args.browser)):
        if value is not None:
            setattr(cfg, attr, value)
    if args.llm:
        cfg.use_llm = True
    if args.skip_preflight:
        cfg.skip_preflight = True
    if args.headless:
        cfg.headless = True
        cfg.screen_capture = "page"
        cfg.skip_preflight = True
    return cfg


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.verbose)
    cfg = config_from_args(args)
    from . import ui
    from .runner import Runner

    if not cfg.start_url:
        preflight = None if cfg.skip_preflight or not is_windows() else (lambda: check_taskbar(cfg.allowed_processes))
        cfg = ui.ask_config(cfg, preflight)
        if cfg is None:
            return 1
    try:
        cfg.validate()
    except ValueError as exc:
        ui.show_message("Eshop screenshoty", str(exc), error=True)
        log.error("%s", exc)
        return 2

    gui = sys.stdout is None or not sys.stdout.isatty()
    runner = Runner(cfg, on_preflight_violation=ui.preflight_prompt if (gui or is_windows()) else None)
    try:
        result = runner.run()
    except Exception as exc:  # e.g. preflight failure before the run started
        ui.show_message("Eshop screenshoty", f"Běh selhal: {exc}", error=True)
        log.exception("Run failed")
        return 1
    summary = (
        f"Stav: {result.status}\nSnímků: {result.shots}\n"
        f"Dokument: {result.docx or '-'}\nVýstup: {result.run_dir}"
    )
    log.info(summary.replace("\n", " | "))
    ui.show_message("Eshop screenshoty – hotovo", summary, error=result.status in ("failed", "aborted"))
    return 0 if result.status in ("completed", "limit_reached") else 1


if __name__ == "__main__":
    sys.exit(main())
