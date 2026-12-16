"""HTTP helper built on urllib so the pipeline needs no runtime HTTP dependency.

Network policy: this module is only used from GitHub Actions or a developer machine. The agent
sandbox used to author the code has no outbound access to kalshi/nba hosts; that is documented in
COORDINATION.md and surfaced in the site's limitations page.
"""
from __future__ import annotations

import gzip
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from typing import Any

USER_AGENT = ("NBADecisionLab/1.0 (+https://github.com/itchywonton558-del/Zencoryx2; "
              "research; contact via repository issues)")
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/html;q=0.9, */*;q=0.5",
    "Accept-Encoding": "gzip, deflate",
}


@dataclass
class Response:
    url: str
    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    elapsed_ms: int = 0
    retrieved_at: str | None = None

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and self.error is None

    def json(self) -> Any:
        if not self.body:
            raise ValueError(f"empty body from {self.url} (status {self.status})")
        return json.loads(self.body.decode("utf-8"))

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Response {self.status} {self.url} {len(self.body)}B err={self.error!r}>"


def _decode(response: urllib.response.addinfourl | Any, raw: bytes) -> bytes:
    encoding = (response.headers.get("Content-Encoding") or "").lower()
    if "gzip" in encoding:
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    if "deflate" in encoding:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return raw
    return raw


def request(method: str, url: str, *, headers: dict[str, str] | None = None,
            body: bytes | None = None, timeout: float = 25.0, retries: int = 2,
            backoff: float = 1.5, accept_status: tuple[int, ...] = ()) -> Response:
    """Perform an HTTP request. Network errors are returned, never raised.

    ``accept_status`` lets callers treat specific non-2xx codes as expected (e.g. 404 probes).
    """
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)
    attempt = 0
    last: Response | None = None
    while attempt <= retries:
        started = time.time()
        req = urllib.request.Request(url, data=body, headers=merged, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                payload = _decode(resp, raw)
                return Response(url=url, status=getattr(resp, "status", 200), body=payload,
                                headers={k.lower(): v for k, v in resp.headers.items()},
                                elapsed_ms=int((time.time() - started) * 1000),
                                retrieved_at=_now())
        except urllib.error.HTTPError as exc:  # server responded with an error status
            try:
                payload = exc.read()
            except Exception:
                payload = b""
            last = Response(url=url, status=exc.code, body=payload,
                            headers={k.lower(): v for k, v in (exc.headers or {}).items()},
                            error=f"HTTP {exc.code}", elapsed_ms=int((time.time() - started) * 1000),
                            retrieved_at=_now())
            if exc.code in accept_status:
                return last
            if exc.code < 500 and exc.code != 429:
                return last  # client errors are not retryable
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            reason = getattr(exc, "reason", exc)
            last = Response(url=url, status=0, error=f"network: {reason}",
                            elapsed_ms=int((time.time() - started) * 1000), retrieved_at=_now())
        except Exception as exc:  # pragma: no cover - defensive
            last = Response(url=url, status=0, error=f"{type(exc).__name__}: {exc}",
                            elapsed_ms=int((time.time() - started) * 1000), retrieved_at=_now())
        attempt += 1
        if attempt <= retries:
            time.sleep(backoff ** attempt)
    assert last is not None
    return last


def _now() -> str:
    from .util import now_iso
    return now_iso()


def get(url: str, **kwargs: Any) -> Response:
    return request("GET", url, **kwargs)


def get_json(url: str, **kwargs: Any) -> tuple[dict | list | None, Response]:
    resp = request("GET", url, **kwargs)
    if not resp.ok:
        return None, resp
    try:
        data = resp.json()
    except Exception as exc:
        resp.error = f"decode: {exc}"
        return None, resp
    return data, resp


def build_url(base: str, path: str, params: dict[str, Any] | None = None) -> str:
    url = base.rstrip("/") + "/" + path.lstrip("/")
    if params:
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        if clean:
            url += "?" + urllib.parse.urlencode(clean, safe=",:-")
    return url
