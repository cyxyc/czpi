"""A small local e-shop that behaves like real ones: cookie bar, delayed newsletter/coupon pop-ups,
fixed header, long pages with lazy content, pagination, load-more, infinite scroll, sitemap."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PRODUCTS = {i: f"Produkt {i}" for i in range(1, 17)}
ORPHAN_ID = 99  # reachable only through the sitemap
PAGES = {  # category -> product ids
    "pagination": list(range(1, 7)),  # 2 pages of 3
    "loadmore": list(range(7, 12)),
    "infinite": list(range(12, 17)),
}
PER_PAGE = 3

STYLE = """
<style>
body{margin:0;font-family:sans-serif}
#hdr{position:fixed;top:0;left:0;right:0;height:60px;background:#222;color:#fff;z-index:1000;display:flex;gap:20px;align-items:center;padding:0 20px}
#hdr a{color:#fff}
main{margin-top:70px;padding:20px}
.card{display:inline-block;width:220px;margin:10px;border:1px solid #ccc;padding:8px;vertical-align:top}
.card img{width:200px;height:120px;background:#ddd;display:block}
.filler{height:1200px;background:linear-gradient(#fafafa,#cde)}
#chat{position:fixed;right:10px;bottom:90px;width:56px;height:56px;border-radius:50%;background:#0a7;z-index:900}
#cookie-bar{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:2px solid #333;padding:16px;z-index:5000}
.modal-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:6000;display:flex;align-items:center;justify-content:center}
.modal-box{background:#fff;padding:30px;width:420px;position:relative}
.modal-close{position:absolute;top:6px;right:10px;cursor:pointer;font-size:22px;border:0;background:none}
</style>
"""

POPUPS_JS = """
<script>
if (!localStorage.getItem('cc')) {
  document.addEventListener('DOMContentLoaded', () => {
    const bar = document.createElement('div'); bar.id = 'cookie-bar';
    bar.innerHTML = 'Tento web používá cookies. <button id="cc-ok">Souhlasím</button> <button>Nastavení</button>';
    document.body.appendChild(bar);
    bar.querySelector('#cc-ok').onclick = () => { localStorage.setItem('cc', '1'); bar.remove(); fetch('/hit/cookie-accepted'); };
  });
}
%(extra)s
</script>
"""

NEWSLETTER_JS = """
setTimeout(() => {
  if (sessionStorage.getItem('nl')) return;
  const m = document.createElement('div'); m.className = 'modal-backdrop'; m.id = 'newsletter';
  m.innerHTML = '<div class="modal-box"><button class="modal-close" aria-label="Zavřít">×</button><h2>Odebírejte newsletter</h2>' +
                '<input placeholder="e-mail"><button id="nl-submit">Odebírat</button></div>';
  document.body.appendChild(m);
  m.querySelector('.modal-close').onclick = () => { sessionStorage.setItem('nl', '1'); m.remove(); };
  m.querySelector('#nl-submit').onclick = () => fetch('/hit/newsletter-submitted');
}, 1200);
"""

COUPON_JS = """
setTimeout(() => {
  const c = document.createElement('div'); c.id = 'coupon'; c.style.cssText = 'position:fixed;left:50%%;top:30%%;transform:translateX(-50%%);width:380px;background:#fffbe6;border:3px solid orange;padding:24px;z-index:7000';
  c.innerHTML = '<h2>Sleva 10 %% na první nákup!</h2><button id="coupon-take">Získat kupón</button> <a href="#" id="coupon-no">Ne, děkuji</a>';
  document.body.appendChild(c);
  c.querySelector('#coupon-no').onclick = (e) => { e.preventDefault(); c.remove(); };
  c.querySelector('#coupon-take').onclick = () => fetch('/hit/coupon-taken');
}, %(delay)d);
"""


def card(pid: int) -> str:
    return (f'<div class="card"><a href="/p/{pid}"><img alt=""></a><h3><a href="/p/{pid}">{PRODUCTS[pid]}</a></h3>'
            f'<span class="price">{pid * 100 + 99} Kč</span></div>')


def page(title: str, body: str, extra_js: str = "") -> bytes:
    html = (f'<!doctype html><html lang="cs"><head><meta charset="utf-8"><title>{title}</title>{STYLE}</head><body>'
            '<div id="hdr"><b>MockShop</b><nav><a href="/c/pagination">Stránkování</a> <a href="/c/loadmore">Načítání</a> '
            '<a href="/c/infinite">Nekonečno</a> <a href="/kontakt">Kontakt</a> <a href="/kosik">Košík</a></nav></div>'
            f'<div id="chat"></div><main>{body}</main>' + POPUPS_JS % {"extra": extra_js} + '</body></html>')
    return html.encode()


class Handler(BaseHTTPRequestHandler):
    server_version = "MockShop"

    def log_message(self, *args):  # silence
        pass

    def _send(self, body: bytes, ctype: str = "text/html; charset=utf-8", status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        shop: MockShop = self.server.shop  # type: ignore[attr-defined]
        parts = urlsplit(self.path)
        path, qs = parts.path, parse_qs(parts.query)
        shop.hits.append(self.path)
        base = f"http://{self.headers['Host']}"
        if path.startswith("/hit/"):
            return self._send(b"ok", "text/plain")
        if path == "/":
            body = ('<h1>Vítejte v MockShopu</h1><div class="filler"></div><h2>Doporučené</h2>' + card(1) + card(7) + card(12) +
                    '<div class="filler"></div><footer>Patička</footer>')
            return self._send(page("Mock landing", body, NEWSLETTER_JS + COUPON_JS % {"delay": 2400}))
        if path == "/robots.txt":
            return self._send(f"User-agent: *\nSitemap: {base}/sitemap.xml\n".encode(), "text/plain")
        if path == "/sitemap.xml":
            urls = [f"{base}/p/{i}" for i in list(PRODUCTS) + [ORPHAN_ID]] + [f"{base}/kontakt", f"{base}/c/pagination"]
            xml = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
                   "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")
            return self._send(xml.encode(), "application/xml")
        if path.startswith("/c/"):
            return self._category(path[3:], qs)
        if path.startswith("/api/more/"):
            ids = PAGES[path.rsplit("/", 1)[1]]
            start = int(qs.get("from", ["0"])[0])
            return self._send(json.dumps({"html": "".join(card(i) for i in ids[start:start + PER_PAGE]),
                                          "next": start + PER_PAGE if start + PER_PAGE < len(ids) else None}).encode(),
                              "application/json")
        if path.startswith("/p/"):
            pid = int(path[3:])
            if pid not in PRODUCTS and pid != ORPHAN_ID:
                return self._send(b"not found", status=404)
            name = PRODUCTS.get(pid, "Sirotek")
            ld = {"@context": "https://schema.org", "@type": "Product", "name": name,
                  "offers": {"@type": "Offer", "price": pid * 100 + 99, "priceCurrency": "CZK"}}
            body = (f'<script type="application/ld+json">{json.dumps(ld)}</script><h1>{name}</h1><p class="price">{pid * 100 + 99} Kč</p>'
                    '<button>Do košíku</button><div class="filler"></div><h2>Popis</h2><div class="filler"></div>'
                    f'<link rel="canonical" href="{base}/p/{pid}">')
            return self._send(page(name, body, COUPON_JS % {"delay": 1500}))
        if path == "/kontakt":
            return self._send(page("Kontakt", "<h1>Kontakt</h1><p>info@mock.cz</p>"))
        if path == "/kosik":
            return self._send(page("Košík", "<h1>Košík</h1>"))
        if path == "/long":
            return self._send(page("Long", "".join(f'<div style="height:400px;border-bottom:1px solid #999">Blok {i}</div>' for i in range(1, 11))))
        if path == "/infinite-page":
            js = """
            let n = 0; const main = document.querySelector('main');
            function more(){ if (n >= 5) return; n++; const d = document.createElement('div'); d.style.cssText='height:700px;border-bottom:1px solid #666'; d.textContent='Sekce '+n; main.appendChild(d); }
            more(); window.addEventListener('scroll', () => { if (innerHeight + scrollY >= document.documentElement.scrollHeight - 50) setTimeout(more, 200); });
            """
            return self._send(page("Infinite", "", js))
        if path == "/inner-scroll":
            body = ('<style>html,body{height:100%;overflow:hidden}#sc{position:absolute;top:60px;left:0;right:0;bottom:0;overflow-y:auto}</style>'
                    '<div id="sc">' + "".join(f'<div style="height:500px;border-bottom:1px solid #999">Vnitřní {i}</div>' for i in range(1, 9)) + '</div>')
            return self._send(page("Inner scroll", body))
        self._send(b"not found", status=404)

    def _category(self, name: str, qs: dict):
        if name not in PAGES:
            return self._send(b"not found", status=404)
        ids = PAGES[name]
        if name == "pagination":
            pg = int(qs.get("page", ["1"])[0])
            chunk = ids[(pg - 1) * PER_PAGE: pg * PER_PAGE]
            nav = ""
            if pg * PER_PAGE < len(ids):
                nav = f'<a rel="next" href="/c/pagination?page={pg + 1}">Další</a>'
            body = f"<h1>Stránkování {pg}</h1>" + "".join(card(i) for i in chunk) + f"<div>{nav}</div>"
            return self._send(page("Kategorie stránkování", body))
        if name == "loadmore":
            body = ('<h1>Načítání</h1><div id="list">' + "".join(card(i) for i in ids[:PER_PAGE]) + '</div>'
                    '<button id="more" data-from="3">Načíst další produkty</button>')
            js = """
            const btn = document.getElementById('more');
            btn.onclick = async () => { const r = await (await fetch('/api/more/loadmore?from=' + btn.dataset.from)).json();
              document.getElementById('list').insertAdjacentHTML('beforeend', r.html);
              if (r.next === null) btn.remove(); else btn.dataset.from = r.next; };
            """
            return self._send(page("Kategorie načítání", body, js))
        body = '<h1>Nekonečno</h1><div id="list">' + "".join(card(i) for i in ids[:PER_PAGE]) + "</div>"
        js = """
        let from = 3, busy = false;
        window.addEventListener('scroll', async () => {
          if (busy || from === null) return;
          if (innerHeight + scrollY >= document.documentElement.scrollHeight - 100) {
            busy = true; const r = await (await fetch('/api/more/infinite?from=' + from)).json();
            document.getElementById('list').insertAdjacentHTML('beforeend', r.html); from = r.next; busy = false; }
        });
        """
        return self._send(page("Kategorie nekonečno", body + '<div class="filler"></div>', js))


class MockShop:
    def __init__(self):
        self.hits: list[str] = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.shop = self  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def start(self) -> "MockShop":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
