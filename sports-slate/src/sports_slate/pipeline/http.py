"""Small GET-only HTTP client with host, size, and redirect controls."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import socket
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from .models import utc_now
from .sources import ALLOWED_HOSTS

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
    "Zencoryx2-SlateResearch/0.1"
)


@dataclass
class FetchResult:
    requested_url: str
    final_url: str
    status: int
    retrieved_at: str
    body: bytes
    sha256: str
    ok: bool
    error: Optional[str] = None

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def provenance(self) -> dict:
        return {
            "requested_url": self.requested_url,
            "final_url": self.final_url,
            "http_status": self.status,
            "retrieved_at": self.retrieved_at,
            "sha256": self.sha256,
            "bytes": len(self.body),
            "ok": self.ok,
            "error": self.error,
        }


def validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"URL host is not allowlisted: {parsed.hostname!r}")
    if parsed.username or parsed.password:
        raise ValueError("credentials in URLs are forbidden")


class SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        absolute = urljoin(req.full_url, newurl)
        validate_url(absolute)
        return super().redirect_request(req, fp, code, msg, headers, absolute)


def _error_text(exc: BaseException) -> str:
    # Deliberately exclude request headers and response bodies from errors.
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, URLError):
        reason = exc.reason
        return f"URL error: {type(reason).__name__}"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout"
    return f"{type(exc).__name__}: {str(exc)[:160]}"


def fetch_url(
    url: str,
    timeout: float = 20.0,
    max_bytes: int = 4_000_000,
    respect_robots: bool = False,
    robots_url: Optional[str] = None,
) -> FetchResult:
    """Fetch one public URL using GET; never send credentials or a request body.

    DraftKings collection enables ``respect_robots`` and supplies its retrieved
    robots URL. Unknown or unavailable robots rules fail closed for that source.
    """

    validate_url(url)
    if respect_robots:
        if not robots_url:
            raise ValueError("robots_url is required when respect_robots is enabled")
        validate_url(robots_url)
        if urlparse(robots_url).hostname != urlparse(url).hostname:
            raise ValueError("robots file must belong to the target host")
        robots_result = fetch_url(robots_url, timeout=timeout, max_bytes=64_000)
        if not robots_result.ok:
            raise ValueError("robots rules unavailable; refusing automated collection")
        if not draftkings_robots_allows(url, robots_result.text, USER_AGENT):
            raise ValueError("robots rules disallow this URL")
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    request = Request(
        url,
        method="GET",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.1",
            "Accept-Language": "en-US,en;q=0.8",
        },
    )
    retrieved_at = utc_now()
    try:
        opener = build_opener(SafeRedirectHandler())
        with opener.open(request, timeout=timeout) as response:
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise ValueError(f"response exceeds {max_bytes} byte limit")
            final_url = response.geturl()
            validate_url(final_url)
            status = int(getattr(response, "status", 200))
            return FetchResult(
                requested_url=url,
                final_url=final_url,
                status=status,
                retrieved_at=retrieved_at,
                body=body,
                sha256=hashlib.sha256(body).hexdigest(),
                ok=200 <= status < 300,
            )
    except Exception as exc:  # network errors become provenance, not fake data
        return FetchResult(
            requested_url=url,
            final_url=url,
            status=getattr(exc, "code", 0),
            retrieved_at=retrieved_at,
            body=b"",
            sha256=hashlib.sha256(b"").hexdigest(),
            ok=False,
            error=_error_text(exc),
        )


def draftkings_robots_allows(url: str, robots_text: str, user_agent: str = "Zencoryx2SlateResearch") -> bool:
    """Evaluate the retrieved DraftKings robots rules for a public page URL."""

    validate_url(url)
    if urlparse(url).hostname != "sportsbook.draftkings.com":
        raise ValueError("this helper is only for DraftKings URLs")
    parser = RobotFileParser()
    parser.parse(robots_text.splitlines())
    return parser.can_fetch(user_agent, url)
