import hashlib
import json
from pathlib import Path

from docx import Document

from eshopshot.preflight import PreflightResult
from eshopshot.runner import Runner


def load(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))


def test_single_url_produces_overlapping_shots_and_docx(cfg, shop):
    cfg.start_url = shop.url + "/long"
    result = Runner(cfg, sleep=lambda s: None).run()
    assert result.status == "completed"
    m = load(result.run_dir)
    assert len(m["pages"]) == 1 and m["pages"][0]["kind"] == "page"
    shots = m["pages"][0]["shots"]
    assert len(shots) >= 5 and result.shots == len(shots)
    assert not m["pages"][0]["needs_review"]
    for s in shots:
        f = result.run_dir / s["file"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == s["sha256"]
    for a, b in zip(shots, shots[1:]):
        assert 0 < b["scroll_y"] - a["scroll_y"] < a["viewport_height"], "neighbouring shots must visibly overlap"

    assert result.docx and result.docx.exists() and result.docx.suffix == ".docx"
    doc = Document(str(result.docx))
    assert len(doc.inline_shapes) == len(shots), "every screenshot must be in the document, in order"
    assert shop.url + "/long" in "\n".join(p.text for p in doc.paragraphs)
    assert m["docx"] == result.docx.name
    assert not any(h.startswith(("/kosik", "/hit/newsletter-submitted", "/hit/coupon-taken")) for h in shop.hits)


def test_short_page_single_shot(cfg, shop):
    cfg.start_url = shop.url + "/kontakt"
    result = Runner(cfg, sleep=lambda s: None).run()
    assert result.status == "completed" and result.shots == 1
    assert len(Document(str(result.docx)).inline_shapes) == 1


def test_unreachable_page_aborts(cfg, shop):
    cfg.start_url = shop.url + "/does-not-exist"
    result = Runner(cfg, sleep=lambda s: None).run()
    assert result.status == "aborted" and result.docx is None


def test_stop_file_stops_gracefully(cfg, shop):
    runner = Runner(cfg, sleep=lambda s: None)
    runner.stop_file.write_text("stop")
    result = runner.run()
    assert result.status == "aborted"
    assert load(result.run_dir)["status"] == "aborted"


def test_preflight_violation_refuses_start(cfg, shop, monkeypatch):
    from eshopshot import runner as runner_mod
    from eshopshot.preflight import WindowInfo

    bad = PreflightResult(ok=False, offenders=[WindowInfo("Music", "spotify.exe")])
    monkeypatch.setattr(runner_mod, "check_taskbar", lambda allowed: bad)
    cfg.skip_preflight = False
    result = Runner(cfg, on_preflight_violation=lambda r: False, sleep=lambda s: None).run()
    assert result.status == "aborted" and result.shots == 0
    assert "spotify.exe" in load(result.run_dir)["abort_reason"]


def test_preflight_retry_then_ok(cfg, shop, monkeypatch):
    from eshopshot import runner as runner_mod
    from eshopshot.preflight import WindowInfo

    answers = [PreflightResult(ok=False, offenders=[WindowInfo("x", "x.exe")]), PreflightResult(ok=True)]
    monkeypatch.setattr(runner_mod, "check_taskbar", lambda allowed: answers.pop(0) if len(answers) > 1 else answers[0])
    cfg.skip_preflight = False
    cfg.start_url = shop.url + "/kontakt"
    result = Runner(cfg, on_preflight_violation=lambda r: True, sleep=lambda s: None).run()
    assert result.status == "completed"
    assert load(result.run_dir)["preflight_events"]
