
from eshopshot.capture import PageCapturer, PageGrabber
from eshopshot.popups import PopupDismisser


def visible(page, selector):
    return page.evaluate("(s) => { const e = document.querySelector(s); return !!e && e.getBoundingClientRect().height > 0; }", selector)


def test_landing_popups_dismissed_and_nothing_submitted(page, cfg, shop):
    page.goto(shop.url)
    d = PopupDismisser(page, cfg)
    res = d.wait_and_dismiss(4.0)
    methods = [e["detail"] for e in res.events]
    assert not res.remaining
    assert not visible(page, "#cookie-bar") and not visible(page, "#newsletter") and not visible(page, "#coupon")
    assert any("Souhlas" in m for m in methods)
    assert any(m in ("×", "Zavřít") or "close" in m.lower() for m in methods)
    assert any("děkuji" in m.lower() for m in methods)
    assert not any("submitted" in h or "coupon-taken" in h for h in shop.hits), "must never subscribe or take coupons"
    assert not res.needs_review


def test_fixed_header_and_chat_widget_are_not_overlays(page, cfg, shop):
    page.goto(shop.url + "/kontakt")
    page.evaluate("localStorage.setItem('cc','1')")
    page.reload()
    d = PopupDismisser(page, cfg)
    assert d.overlays() == []
    d.dismiss()
    assert visible(page, "#hdr") and visible(page, "#chat")


def test_force_hide_when_nothing_clickable(page, cfg, shop):
    page.goto(shop.url + "/kontakt")
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'stubborn'; d.className = 'modal';
        d.style.cssText = 'position:fixed;inset:0;background:#000;z-index:9999;color:#fff'; d.textContent = 'Reklama bez tlačítka';
        document.body.appendChild(d); }""")
    d = PopupDismisser(page, cfg, sleep=lambda s: None)
    res = d.dismiss()
    assert any(e["method"] == "force_hidden" for e in res.events)
    assert res.needs_review and not res.remaining
    cfg.allow_force_hide = False
    page.evaluate("""() => { const d = document.createElement('div'); d.className = 'modal';
        d.style.cssText = 'position:fixed;inset:0;background:#000;z-index:9999'; document.body.appendChild(d); }""")
    res = PopupDismisser(page, cfg, sleep=lambda s: None).dismiss()
    assert res.remaining and res.needs_review


def test_popup_appearing_mid_scroll_is_cleaned_before_each_shot(page, cfg, shop, tmp_path):
    page.goto(shop.url + "/long")
    page.evaluate("localStorage.setItem('cc','1')")
    page.evaluate("""() => setTimeout(() => {
        const c = document.createElement('div'); c.id = 'late'; c.style.cssText = 'position:fixed;left:20%;top:20%;width:60%;height:50%;background:#fff;border:2px solid red;z-index:9000';
        c.innerHTML = '<div class="popup">Hurá sleva</div><button class="close" aria-label="close">×</button>'; document.body.appendChild(c);
    }, 300)""")
    seen = []

    class Spy(PageGrabber):
        def grab(self):
            seen.append(visible(page, "#late"))
            return super().grab()

    cap = PageCapturer(page, Spy(page), PopupDismisser(page, cfg), cfg)
    res = cap.capture(tmp_path / "s", "x", tmp_path)
    assert seen and not any(seen), "pop-up must never be visible in a screenshot"
    assert any(e["method"] == "click" for e in res.popups)


def test_llm_fallback_used_when_heuristics_fail(page, cfg, shop):
    page.goto(shop.url + "/kontakt")
    page.evaluate("""() => { const d = document.createElement('div'); d.id = 'odd'; d.className = 'modal';
        d.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9999';
        d.innerHTML = '<span id="hit" style="position:absolute;left:100px;top:100px;width:40px;height:40px;background:#fff;cursor:pointer" ' +
                      'onclick="document.getElementById(\\'odd\\').remove()"></span>'; document.body.appendChild(d); }""")

    class FakeLlm:
        def find_close_target(self, png, w, h):
            assert png[:4] == b"\x89PNG"
            return 120, 120, "white square"

    res = PopupDismisser(page, cfg, llm=FakeLlm(), sleep=lambda s: None).dismiss()
    assert any(e["method"] == "llm_click" for e in res.events)
    assert not res.remaining
