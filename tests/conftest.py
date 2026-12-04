import pytest
from playwright.sync_api import sync_playwright

from eshopshot.config import Config

from .mock_shop import MockShop


@pytest.fixture(scope="session")
def _shop_server():
    s = MockShop().start()
    yield s
    s.stop()


@pytest.fixture
def shop(_shop_server):
    _shop_server.hits.clear()  # per-test request log
    return _shop_server


# module scope: the Runner starts its own sync Playwright, which cannot coexist with a live one
@pytest.fixture(scope="module")
def browser_context():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser_context):
    ctx = browser_context.new_context(viewport={"width": 1280, "height": 800}, locale="cs-CZ")
    pg = ctx.new_page()
    yield pg
    ctx.close()


@pytest.fixture
def cfg(shop, tmp_path):
    return Config(
        start_url=shop.url, output_dir=str(tmp_path / "out"), headless=True, screen_capture="page",
        skip_preflight=True, delay_ms=0, popup_wait_s=3.2, scroll_settle_ms=250,
    ).validate()
