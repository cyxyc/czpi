from __future__ import annotations

import logging
import sys
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(verbose: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    if sys.stderr is not None and not any(getattr(h, "_eshopshot_stream", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)  # absent in --noconsole builds
        handler.setFormatter(logging.Formatter(FORMAT))
        handler._eshopshot_stream = True  # type: ignore[attr-defined]
        root.addHandler(handler)


def attach_run_log(run_dir: Path) -> logging.Handler:
    handler = logging.FileHandler(run_dir / "run.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter(FORMAT))
    logging.getLogger().addHandler(handler)
    return handler
