from eshopshot.capture import PageCapturer, PageGrabber
from eshopshot.popups import PopupDismisser


def make(page, cfg, tmp_path):
    popups = PopupDismisser(page, cfg)
    return PageCapturer(page, PageGrabber(page), popups, cfg), tmp_path


def run_capture(page, cfg, tmp_path, url):
    page.goto(url)
    cap, _ = make(page, cfg, tmp_path)
    return cap.capture(tmp_path / "shots", "t", tmp_path)


def assert_complete(result, view=800):
    shots = result.shots
    assert shots[0].scroll_y == 0
    last = shots[-1]
    assert last.scroll_y + last.viewport_height >= last.page_height - 2
    for a, b in zip(shots, shots[1:]):
        assert 0 < b.scroll_y - a.scroll_y <= view, "consecutive shots must overlap or touch (nothing skipped)"


def test_long_page_fully_covered(page, cfg, shop, tmp_path):
    result = run_capture(page, cfg, tmp_path, shop.url + "/long")
    assert len(result.shots) >= 5
    assert result.shots[-1].page_height >= 4000
    assert_complete(result)
    assert not result.truncated and not result.needs_review
    for s in result.shots:
        assert (tmp_path / s.file).exists() and len(s.sha256) == 64


def test_infinite_scroll_loads_everything(page, cfg, shop, tmp_path):
    result = run_capture(page, cfg, tmp_path, shop.url + "/infinite-page")
    assert result.shots[-1].page_height >= 5 * 700
    assert_complete(result)


def test_inner_scroll_container(page, cfg, shop, tmp_path):
    result = run_capture(page, cfg, tmp_path, shop.url + "/inner-scroll")
    assert result.shots[-1].page_height >= 4000
    assert_complete(result)


def test_short_page_single_shot(page, cfg, shop, tmp_path):
    result = run_capture(page, cfg, tmp_path, shop.url + "/kontakt")
    assert len(result.shots) == 1


def test_shot_limit_marks_truncated(page, cfg, shop, tmp_path):
    cfg.max_scroll_shots = 2
    result = run_capture(page, cfg, tmp_path, shop.url + "/long")
    assert len(result.shots) == 2 and result.truncated
