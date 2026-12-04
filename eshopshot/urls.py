"""URL helpers: validation and file-name slugs."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

def _strip_diacritics(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def ensure_scheme(url: str) -> str:
    url = url.strip()
    if not url:
        raise ValueError("URL je prázdná")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I):
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Nepodporovaná URL: {url}")
    return url


def host_key(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def slugify(text: str, max_len: int = 60) -> str:
    text = _strip_diacritics(text)
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:max_len].strip("-")) or "page"


def slug_from_url(url: str) -> str:
    parts = urlsplit(url)
    tail = parts.path.strip("/").split("/")[-1] or parts.netloc
    return slugify(tail)
