"""Bounded HTTP access. No private values are written to errors or public state."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class Response:
    url: str
    status: int
    headers: dict
    body: bytes

    def json(self):
        return json.loads(self.body.decode("utf-8-sig"))

    def text(self):
        return self.body.decode("utf-8-sig", errors="replace")


class FetchError(Exception):
    pass


def fetch(url: str, headers: dict | None = None, method: str = "GET", data: bytes | None = None, timeout: int = 15, retries: int = 1) -> Response:
    base_headers = {"Accept": "application/json, text/html, application/pdf;q=0.9, */*;q=0.8", "User-Agent": "Mozilla/5.0 NBA-Decision-Lab/1.0 (public official-source research)"}
    if headers:
        base_headers.update(headers)
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, data=data, headers=base_headers, method=method)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return Response(response.geturl(), response.status, dict(response.headers), response.read())
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(2 ** attempt, 3))
                continue
            raise FetchError(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < retries:
                time.sleep(min(2 ** attempt, 3))
                continue
            reason = getattr(exc, "reason", exc)
            raise FetchError(str(reason)) from None
    raise FetchError("No response")


def first(urls: list[str], headers: dict | None = None, timeout: int = 15) -> Response:
    errors = []
    for url in urls:
        try:
            return fetch(url, headers=headers, timeout=timeout)
        except (FetchError, ValueError) as exc:
            errors.append(f"{url}: {exc}")
    raise FetchError("; ".join(errors))
