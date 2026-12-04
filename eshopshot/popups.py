"""Dismissal of cookie bars, newsletter/coupon pop-ups and other overlays covering the shop.

Strategy per round: (1) click the best candidate inside a detected overlay (known CMP buttons,
accept / close / "no thanks" buttons), (2) Escape, (3) click the backdrop, (4) optional LLM vision,
(5) last resort - hide the overlay by CSS (flagged for manual review).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from playwright.sync_api import Frame, Page

from .config import Config

log = logging.getLogger(__name__)

# Single JS function: detects overlays and (optionally) marks the best click candidate.
SCAN_JS = r"""
(opts) => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const KW = /cookie|consent|gdpr|privacy|souhlas|soukrom|newsletter|popup|pop-up|modal|overlay|lightbox|dialog|subscribe|coupon|kupon|discount|\bcmp\b|onetrust|cookiebot|didomi|usercentrics|klaro|exit-?intent/i;
  const TEXTKW = /cookies?|souhlas|soukrom|newsletter|odb[ěe]r|slev[auy]|kup[óo]n|privacy|consent|gdpr|personal data|e-?mail/i;
  const KNOWN = [
    '#onetrust-accept-btn-handler', '#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll',
    '#CybotCookiebotDialogBodyButtonAccept', '#didomi-notice-agree-button',
    '[data-testid="uc-accept-all-button"]', '.cm-btn-success', '.cc-allow', '.cc-dismiss', '.cc-btn.cc-allow',
    '#CookieBoxSaveButton', '.fc-cta-consent', '#cookie-law-info-bar .cli_action_button', '#wt-cli-accept-all-btn',
    '#cookiescript_accept', '.cookie-notice-accept', '#accept-all-cookies', 'button[id*="accept-all" i]',
    'button[data-cookiebanner="accept_button"]', '#truste-consent-button', '.js-cookie-accept', '.cookies-accept-all'
  ].join(',');
  const REJECT_KNOWN = ['#onetrust-reject-all-handler', '#CybotCookiebotDialogBodyButtonDecline', '#didomi-notice-disagree-button',
    '[data-testid="uc-deny-all-button"]', '.cm-btn-decline'].join(',');

  const els = [];
  (function collect(root) {
    for (const el of root.querySelectorAll('*')) { els.push(el); if (el.shadowRoot) collect(el.shadowRoot); }
  })(document);

  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= vh || r.left >= vw) return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.05;
  }
  function textOf(el) { return ((el.innerText || el.value || '') + '').trim(); }
  function attrs(el) { return ((el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '')); }
  function sig(el) {
    return el.tagName + '#' + (el.id || '') + '.' + attrs(el).slice(0, 60) + '|' + textOf(el).slice(0, 30) + '|' + (el.getAttribute('aria-label') || '');
  }

  // ---- overlay detection ----
  const found = [];
  const rootOverlay = opts.assumeOverlay ? [document.body] : [];
  for (const el of els) {
    if (el.tagName === 'HEADER' || el.tagName === 'NAV' || el.tagName === 'BODY' || el.tagName === 'HTML') continue;
    const cs = getComputedStyle(el);
    const pos = cs.position;
    const isDialog = el.getAttribute('role') === 'dialog' || el.getAttribute('role') === 'alertdialog' ||
                     el.getAttribute('aria-modal') === 'true' || (el.tagName === 'DIALOG' && el.open);
    if (!isDialog && pos !== 'fixed' && pos !== 'sticky' && pos !== 'absolute') continue;
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    const w = Math.min(r.right, vw) - Math.max(r.left, 0), h = Math.min(r.bottom, vh) - Math.max(r.top, 0);
    const frac = (w * h) / (vw * vh);
    const z = parseInt(cs.zIndex) || 0;
    const kw = KW.test(attrs(el));
    const head = textOf(el).slice(0, 400);
    let ok = false, why = '';
    if (isDialog && frac > 0.02) { ok = true; why = 'dialog'; }
    else if (kw && z >= 10 && frac >= 0.01 && pos !== 'sticky') { ok = true; why = 'keyword'; }
    else if (pos === 'fixed' && frac >= 0.25 && z >= 10 && (kw || TEXTKW.test(head))) { ok = true; why = 'large-fixed'; }
    else if (pos === 'fixed' && frac >= 0.04 && w >= vw * 0.6 && TEXTKW.test(head) && /cookie|souhlas|consent|gdpr|soukrom/i.test(head)) { ok = true; why = 'bar'; }
    if (!ok) continue;
    const cx = Math.min(Math.max(r.left + r.width / 2, 0), vw - 1), cy = Math.min(Math.max(r.top + r.height / 2, 0), vh - 1);
    const top = document.elementFromPoint(cx, cy);
    const onTop = top && (el === top || el.contains(top) || (top.getRootNode() instanceof ShadowRoot && el.contains(top.getRootNode().host)));
    if (!onTop && why !== 'dialog') continue;
    found.push({ el, why, frac, z });
  }
  // keep outermost only
  const overlays = found.filter(a => !found.some(b => b !== a && b.el.contains(a.el)));
  const roots = overlays.map(o => o.el).concat(rootOverlay);

  const result = {
    overlays: overlays.map(o => ({ tag: o.el.tagName, id: o.el.id || '', cls: attrs(o.el).slice(0, 80), why: o.why, frac: +o.frac.toFixed(3) })),
    candidate: null, backdrop: null,
  };
  if (!opts.mark) return result;

  // ---- candidate selection ----
  const exclude = new Set(opts.exclude || []);
  const DENY = /ko[šs][ií]k|cart|koupit|objednat|checkout|p[řr]ihl[áa][šs]|login|registr|nastaven|settings|p[řr]izp[ůu]sobit|customi[sz]e|spravovat|manage|v[íi]ce informac|zjistit v[íi]c|learn more|z[áa]sady|policy|podm[íi]nky|odb[ěe]r|odeb[ée]rat|newsletter|subscribe|odeslat|submit|z[íi]skat|get my|sign ?up|zaregistrovat|p[řr]idat/i;
  const ACCEPT = /^(souhlas|p[řr]ijmout|p[řr]ij[ií]m[áa]m|povolit|rozum[ií]m|ch[áa]pu|ok$|okay$|accept|allow|agree|got it|i agree|i understand|zgadzam|akzeptieren|einverstanden)/i;
  const REJECT = /^(odm[ií]tnout|pouze nezbytn|jen nezbytn|nesouhlas|reject|decline|deny|only necessary|necessary only|refuse|ablehnen)/i;
  const CLOSE_TEXT = /^(×|✕|✖|✗|╳|⨯|x|close|zav[řr][ií]t|zav[řr][ií]t okno|skr[ýy]t|nechci|ne,? ?(d[ěe]kuji|d[ií]ky)|no,? ?thanks|n[ěe]jak jindy|ny[ní]í ne|te[ďd] ne|pozd[ěe]ji|skip|dismiss|not now|maybe later|zru[šs]it|cancel)$/i;
  const CLOSE_ATTR = /close|zav[řr]|dismiss|cross|times|btn-x|modal-x/i;

  function scoreOf(el) {
    const t = textOf(el).slice(0, 60);
    const label = (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '');
    const all = (t + ' ' + label).trim();
    if (DENY.test(all)) return 0;
    if (el.matches(REJECT_KNOWN)) return opts.rejectFirst ? 13 : 7;
    if (el.matches(KNOWN)) return 11;
    if (REJECT.test(t)) return opts.rejectFirst ? 12 : 7;
    if (ACCEPT.test(t)) return opts.rejectFirst ? 8 : 10;
    if (CLOSE_TEXT.test(t) || CLOSE_TEXT.test(label.trim())) return 9;
    if ((t.length <= 2 || !t) && (CLOSE_ATTR.test(attrs(el) + ' ' + label))) return 8;
    return 0;
  }
  const CLICKABLE = 'button, a, [role="button"], input[type="button"], input[type="submit"], [onclick], span, div, i, svg, label';
  function clickablesIn(root) {
    const out = [];
    (function collect(r) {
      for (const el of r.querySelectorAll(CLICKABLE)) { out.push(el); }
      for (const el of r.querySelectorAll('*')) if (el.shadowRoot) collect(el.shadowRoot);
      if (r.shadowRoot) collect(r.shadowRoot);
    })(root);
    return out;
  }

  let best = null;
  // Known CMP buttons are accepted anywhere on the page, other candidates only inside overlays.
  for (const el of els) {
    if (!el.matches || !(el.matches(KNOWN) || el.matches(REJECT_KNOWN)) || !visible(el)) continue;
    const s = scoreOf(el);
    if (s && !exclude.has(sig(el)) && (!best || s > best.s)) best = { el, s };
  }
  for (const root of roots) {
    for (const el of clickablesIn(root)) {
      if (!visible(el)) continue;
      // generic wrappers only count when they look like icons/short controls
      if ((el.tagName === 'DIV' || el.tagName === 'SPAN' || el.tagName === 'I' || el.tagName === 'SVG' || el.tagName === 'LABEL')) {
        const r = el.getBoundingClientRect();
        if (r.width > 90 || r.height > 90) continue;
        if (el.children.length > 2) continue;
      }
      const s = scoreOf(el);
      if (!s || exclude.has(sig(el))) continue;
      if (!best || s > best.s) best = { el, s };
    }
  }
  if (best) {
    const mark = String(Date.now() % 100000000) + String(Math.floor(Math.random() * 1000));
    best.el.setAttribute('data-eshopshot-click', mark);
    result.candidate = { mark, sig: sig(best.el), text: textOf(best.el).slice(0, 40), score: best.s };
  }
  // backdrop: the page corner is covered by an overlay element -> click there to close the modal
  if (overlays.length) {
    const corner = document.elementFromPoint(6, 6);
    if (corner && overlays.some(o => o.el === corner || o.el.contains(corner)) && overlays.some(o => o.frac >= 0.6)) {
      result.backdrop = { x: 6, y: 6 };
    }
  }
  return result;
}
"""

HIDE_JS = r"""
() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  let hidden = 0;
  const targets = [];
  const scan = (root) => {
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) scan(el.shadowRoot);
      const cs = getComputedStyle(el);
      const isDialog = el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true';
      if (cs.position !== 'fixed' && !isDialog) continue;
      if (el.tagName === 'HEADER' || el.tagName === 'NAV') continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2 || cs.display === 'none' || cs.visibility === 'hidden') continue;
      const frac = (Math.min(r.right, vw) - Math.max(r.left, 0)) * (Math.min(r.bottom, vh) - Math.max(r.top, 0)) / (vw * vh);
      const txt = (el.innerText || '').slice(0, 400);
      const id = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '');
      if (isDialog || (/cookie|consent|gdpr|modal|popup|overlay|newsletter|coupon|kupon|subscribe|backdrop|cmp/i.test(id) && frac >= 0.01)
          || (frac >= 0.25 && /cookie|souhlas|newsletter|slev|kup[óo]n/i.test(txt))) targets.push(el);
    }
  };
  scan(document);
  const outer = targets.filter(a => !targets.some(b => b !== a && b.contains(a)));
  for (const el of outer) { el.style.setProperty('display', 'none', 'important'); hidden++; }
  for (const el of [document.documentElement, document.body]) {
    if (!el) continue;
    el.style.setProperty('overflow', 'auto', 'important');
    el.style.removeProperty('position');
  }
  return hidden;
}
"""


@dataclass
class DismissResult:
    events: list[dict] = field(default_factory=list)
    remaining: list[dict] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.remaining) or any(e["method"] in ("force_hidden", "llm_click") for e in self.events)


class PopupDismisser:
    def __init__(self, page: Page, cfg: Config, llm=None, sleep: Callable[[float], None] | None = None):
        self.page = page
        self.cfg = cfg
        self.llm = llm
        self._sleep = sleep or time.sleep

    # ---- detection ----
    def _opts(self, **extra) -> dict:
        base = {"mark": False, "exclude": [], "rejectFirst": self.cfg.cookie_policy == "reject_if_possible", "assumeOverlay": False}
        base.update(extra)
        return base

    def overlays(self) -> list[dict]:
        try:
            return self.page.evaluate(SCAN_JS, self._opts())["overlays"]
        except Exception as exc:
            log.debug("overlay scan failed: %s", exc)
            return []

    def overlay_present(self) -> bool:
        return bool(self.overlays())

    # ---- dismissal ----
    def _frames_to_scan(self) -> list[tuple[Frame, bool]]:
        frames: list[tuple[Frame, bool]] = [(self.page.main_frame, False)]
        if len(self.page.frames) == 1:
            return frames
        try:
            vw, vh = self.page.evaluate("[innerWidth, innerHeight]")
        except Exception:
            vw, vh = 1280, 800
        for fr in self.page.frames:
            if fr == self.page.main_frame:
                continue
            try:
                box = fr.frame_element().bounding_box()
            except Exception:
                continue
            if box and box["width"] * box["height"] > 0.04 * vw * vh:
                frames.append((fr, True))
        return frames

    def _click_candidate(self, frame: Frame, cand: dict) -> bool:
        loc = frame.locator(f'[data-eshopshot-click="{cand["mark"]}"]').first
        try:
            loc.click(timeout=2000)
            return True
        except Exception:
            try:
                loc.evaluate("e => e.click()")
                return True
            except Exception as exc:
                log.debug("click failed: %s", exc)
                return False

    def dismiss(self, max_rounds: int = 6) -> DismissResult:
        result = DismissResult()
        tried: list[str] = []
        escaped = backdrop_clicked = llm_tried = False
        for _ in range(max_rounds):
            acted = False
            main_overlays: list[dict] = []
            backdrop = None
            for frame, assume in self._frames_to_scan():
                try:
                    res = frame.evaluate(SCAN_JS, self._opts(mark=True, exclude=tried, assumeOverlay=assume))
                except Exception as exc:
                    log.debug("scan failed in frame: %s", exc)
                    continue
                if frame == self.page.main_frame:
                    main_overlays = res["overlays"]
                    backdrop = res["backdrop"]
                cand = res["candidate"]
                if cand and (main_overlays or assume or cand["score"] >= 11):
                    tried.append(cand["sig"])
                    if self._click_candidate(frame, cand):
                        result.events.append({"method": "click", "detail": cand["text"] or cand["sig"][:60]})
                        log.info("Popup click: %r", cand["text"] or cand["sig"][:60])
                        acted = True
                        break
            if acted:
                self._sleep(0.6)
                continue
            if not main_overlays:
                break
            if not escaped:
                escaped = True
                self.page.keyboard.press("Escape")
                self._sleep(0.5)
                if not self.overlays():
                    result.events.append({"method": "escape", "detail": ""})
                    break
                continue
            if backdrop and not backdrop_clicked:
                backdrop_clicked = True
                self.page.mouse.click(backdrop["x"], backdrop["y"])
                self._sleep(0.5)
                if not self.overlays():
                    result.events.append({"method": "backdrop_click", "detail": ""})
                    break
                continue
            if self.llm and not llm_tried:
                llm_tried = True
                if self._llm_click(result):
                    self._sleep(0.6)
                    continue
            if self.cfg.allow_force_hide:
                hidden = self.page.evaluate(HIDE_JS)
                self._sleep(0.3)
                result.events.append({"method": "force_hidden", "detail": f"{hidden} element(s)"})
                log.warning("Overlay force-hidden (%s elements) - flagged for review", hidden)
            break
        result.remaining = self.overlays()
        return result

    def _llm_click(self, result: DismissResult) -> bool:
        try:
            size = self.page.viewport_size or {"width": 1280, "height": 800}
            png = self.page.screenshot(type="png", scale="css")
            target = self.llm.find_close_target(png, size["width"], size["height"])
        except Exception as exc:
            log.warning("LLM fallback failed: %s", exc)
            return False
        if not target:
            return False
        x, y, desc = target
        self.page.mouse.click(x, y)
        result.events.append({"method": "llm_click", "detail": f"{desc} @({x},{y})"})
        return True

    def wait_and_dismiss(self, wait_s: float | None = None) -> DismissResult:
        """Used after navigation: pop-ups often appear with a delay, so poll for a few seconds."""
        wait_s = self.cfg.popup_wait_s if wait_s is None else wait_s
        total = DismissResult()
        start = time.monotonic()
        deadline = start + wait_s
        while True:
            res = self.dismiss()
            total.events.extend(res.events)
            total.remaining = res.remaining
            now = time.monotonic()
            if res.events:
                deadline = max(deadline, now + 1.5)  # another pop-up may follow the one just closed
            if now >= deadline or now > start + wait_s + 12:
                break
            self._sleep(0.5)
        return total

    def ensure_clean(self) -> DismissResult:
        """Fast path before every screenshot: only does real work when an overlay is present."""
        if not self.overlay_present():
            return DismissResult()
        return self.dismiss()
