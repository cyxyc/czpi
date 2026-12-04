"""Optional LLM-vision fallback for pop-ups that heuristics cannot close.

Opt-in only: the browser viewport screenshot is sent to an OpenAI-compatible chat completions
endpoint (API key from ESHOPSHOT_LLM_API_KEY). Nothing is sent unless the user enabled it.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import urllib.request

from .config import Config

log = logging.getLogger(__name__)

PROMPT = (
    "The image is a screenshot of an e-shop page ({w}x{h} px). If a pop-up, cookie banner, coupon or newsletter "
    "overlay covers the page, find the single control that dismisses it WITHOUT subscribing, buying or entering "
    "data (a close X, 'No thanks', or accept cookies). Reply with JSON only: "
    '{{"found": true|false, "x": <int>, "y": <int>, "description": "<short>"}} using pixel coordinates of the image.'
)


def parse_response(text: str, width: int, height: int) -> tuple[int, int, str] | None:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not data.get("found"):
        return None
    try:
        x, y = int(data["x"]), int(data["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 <= x < width and 0 <= y < height):
        return None
    return x, y, str(data.get("description", ""))[:80]


class LlmVision:
    def __init__(self, api_key: str, model: str, base_url: str, timeout: int = 60):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @classmethod
    def from_config(cls, cfg: Config) -> "LlmVision | None":
        if not cfg.use_llm:
            return None
        key = os.environ.get("ESHOPSHOT_LLM_API_KEY", "").strip()
        if not key:
            log.warning("LLM vision je zapnuté, ale chybí proměnná prostředí ESHOPSHOT_LLM_API_KEY – vypínám.")
            return None
        return cls(key, os.environ.get("ESHOPSHOT_LLM_MODEL", cfg.llm_model),
                   os.environ.get("ESHOPSHOT_LLM_BASE_URL", cfg.llm_base_url))

    def find_close_target(self, png: bytes, width: int, height: int) -> tuple[int, int, str] | None:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT.format(w=width, h=height)},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                ],
            }],
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - user configured endpoint
            payload = json.loads(resp.read())
        return parse_response(payload["choices"][0]["message"]["content"], width, height)
