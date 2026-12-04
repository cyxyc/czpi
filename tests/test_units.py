
import pytest

from eshopshot.config import Config, load_config_file
from eshopshot.popups_llm import parse_response
from eshopshot.preflight import WindowInfo, evaluate_windows
from eshopshot.urls import ensure_scheme, slug_from_url


def test_ensure_scheme():
    assert ensure_scheme("shop.cz") == "https://shop.cz"
    with pytest.raises(ValueError):
        ensure_scheme("ftp://shop.cz")
    with pytest.raises(ValueError):
        ensure_scheme("  ")


def test_slug():
    assert slug_from_url("https://shop.cz/p/Žluťoučký-kůň/") == "zlutoucky-kun"


def test_preflight_evaluate():
    wins = [WindowInfo("Eshop - Chrome", "chrome.exe", 10), WindowInfo("Doc", "WINWORD.EXE", 11),
            WindowInfo("Spotify", "spotify.exe", 12), WindowInfo("eshopshot", "python.exe", 99)]
    res = evaluate_windows(wins, ["chrome.exe", "msedge.exe", "winword.exe"], own_pids={99})
    assert not res.ok
    assert [w.process for w in res.offenders] == ["spotify.exe"]
    assert "spotify.exe" in res.describe()
    assert evaluate_windows(wins[:2], ["chrome.exe", "winword.exe"]).ok
    assert not evaluate_windows([], ["chrome.exe"], problems=["auto-hide"]).ok


def test_llm_parse():
    assert parse_response('ok {"found": true, "x": 10, "y": 20, "description": "X"}', 100, 100) == (10, 20, "X")
    assert parse_response('{"found": false}', 100, 100) is None
    assert parse_response('{"found": true, "x": 500, "y": 1}', 100, 100) is None
    assert parse_response("nonsense", 100, 100) is None


def test_config_file(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('scroll_step_ratio = 0.7\nbrowser = "chrome"\n', encoding="utf-8")
    cfg = load_config_file(f)
    assert cfg.scroll_step_ratio == 0.7 and cfg.browser == "chrome"
    f.write_text("bogus = 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config_file(f)
    with pytest.raises(ValueError):
        Config(start_url="x.cz", browser="firefox").validate()
