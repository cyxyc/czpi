"""manifest.json (machine readable record of the run) and index.html (human overview)."""
from __future__ import annotations

import hashlib
import html
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ShotRecord:
    file: str  # relative to run dir
    taken_at: str
    scroll_y: int
    page_height: int
    viewport_height: int
    sha256: str


@dataclass
class PageRecord:
    kind: str  # page
    url: str
    final_url: str = ""
    title: str = ""
    status: str = "ok"  # ok | error
    started_at: str = ""
    shots: list[ShotRecord] = field(default_factory=list)
    popups: list[dict] = field(default_factory=list)
    needs_review: bool = False
    truncated: bool = False
    notes: list[str] = field(default_factory=list)
    folder: str = ""


class Manifest:
    def __init__(self, run_dir: Path):
        self.run_dir = run_dir
        self.path = run_dir / "manifest.json"
        self.data: dict = {"tool": "eshopshot", "pages": []}

    def set_meta(self, **kwargs) -> None:
        self.data.update(kwargs)

    def add_page(self, page: PageRecord) -> None:
        self.data["pages"].append(asdict(page))
        self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def write_index(self) -> None:
        d = self.data
        rows = []
        for p in d["pages"]:
            shots = "".join(
                f'<a href="{html.escape(s["file"])}"><img loading="lazy" src="{html.escape(s["file"])}" '
                f'title="{html.escape(s["taken_at"])}"></a>'
                for s in p["shots"]
            )
            flag = ' <b class="warn">⚠ ke kontrole</b>' if p["needs_review"] else ""
            rows.append(
                f'<section><h3>{html.escape(p["kind"])}: {html.escape(p["title"] or p["url"])}{flag}</h3>'
                f'<p><a href="{html.escape(p["url"])}">{html.escape(p["url"])}</a> · {html.escape(p["status"])} · '
                f'{len(p["shots"])} snímků · {html.escape(p["started_at"])}</p>'
                f'<div class="shots">{shots}</div></section>'
            )
        doc = (
            '<!doctype html><meta charset="utf-8"><title>Eshop screenshoty</title>'
            "<style>body{font-family:sans-serif;margin:2em}.shots{display:flex;flex-wrap:wrap;gap:8px}"
            ".shots img{height:180px;border:1px solid #888}.warn{color:#b00}</style>"
            f'<h1>{html.escape(str(d.get("start_url", "")))}</h1>'
            f'<p>Začátek: {html.escape(str(d.get("started_at", "")))} · konec: {html.escape(str(d.get("finished_at", "")))} '
            f'· stav: {html.escape(str(d.get("status", "")))}</p>' + "".join(rows)
        )
        (self.run_dir / "index.html").write_text(doc, encoding="utf-8")
