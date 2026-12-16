"""Provenance-recording fetcher for official www.nba.com pages (stdlib only).

Every call returns a Fetch record: url, HTTP status, retrieval time (UTC), byte count, SHA-256 of
the raw body, and the parsed `props.pageProps` object from the page's embedded `__NEXT_DATA__`
JSON. Failures are returned as data (ok=False, error=...), never raised, so callers fail closed.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
NEXT_RE = re.compile(rb'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)

TEAM_URL = "https://www.nba.com/team/{team_id}/{slug}"
BOX_URL = "https://www.nba.com/game/{game_id}/box-score"
GAMES_URL = "https://www.nba.com/games?date={date}"
INJURY_INDEX_URL = "https://www.nba.com/players/injury-report"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Fetch:
    url: str
    ok: bool
    status: int | None = None
    retrieved_at: str = field(default_factory=utc_now)
    bytes: int = 0
    sha256: str | None = None
    error: str | None = None
    page_props: dict | None = None
    body: bytes | None = None

    def provenance(self) -> dict:
        return {"source_url": self.url, "ok": self.ok, "http_status": self.status,
                "retrieved_at": self.retrieved_at, "bytes": self.bytes,
                "sha256": self.sha256, "error": self.error}


def http_get(url: str, timeout: int = 40, retries: int = 2, pause: float = 1.5) -> Fetch:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                               "Accept": "text/html,application/json,application/pdf,*/*"})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                return Fetch(url, True, r.status, utc_now(), len(body), hashlib.sha256(body).hexdigest(), None, None, body)
        except urllib.error.HTTPError as e:
            last = Fetch(url, False, e.code, utc_now(), error=f"HTTP {e.code}")
            if e.code in (403, 404):
                return last
        except Exception as e:  # timeout, DNS, TLS, blocked egress
            last = Fetch(url, False, None, utc_now(), error=f"{type(e).__name__}: {e}"[:300])
        time.sleep(pause * (attempt + 1))
    return last


def extract_page_props(body: bytes) -> dict | None:
    m = NEXT_RE.search(body or b"")
    if not m:
        return None
    try:
        return json.loads(m.group(1)).get("props", {}).get("pageProps")
    except ValueError:
        return None


def fetch_page_props(url: str, **kw) -> Fetch:
    f = http_get(url, **kw)
    if f.ok:
        f.page_props = extract_page_props(f.body)
        if f.page_props is None:
            f.ok, f.error = False, "no __NEXT_DATA__ pageProps in response"
    f.body = None  # raw HTML is not stored; its SHA-256 is
    return f
