"""Series discovery probe for the multi-sport lab (public, unauthenticated).

Why this exists
---------------
`multisport/engine/series_registry.py` may only call a series VERIFIED when a
committed snapshot actually contains live markets for it. For NFL, NCAA
football and NCAA basketball the committed dumps contain no game markets, so
those sports sit at UNVERIFIED and the site says so. This probe turns that
"we never looked" state into measured evidence: it asks the public demo API
directly, records the exact HTTP status and the number of markets returned,
and writes everything to `multisport/data/series_probe.json`.

Design rules (fail closed, never invent):
  * No credentials, no signing, no order endpoints. GET only, public routes.
  * A probe result is a *fact about an HTTP response*, not a claim that a
    market is tradeable. Verdicts are limited to:
      EXISTS_OPEN     HTTP 200 and >=1 open market returned
      EXISTS_NO_OPEN  HTTP 200 with an empty market list
      NOT_FOUND       HTTP 404 (ticker unknown to the exchange)
      HTTP_<code>     any other status, quoted verbatim
      UNREACHABLE     transport error / timeout (no status at all)
  * KXNBAGAME is probed first as a control: if the control is not
    EXISTS_OPEN, nothing else in the run can be trusted and the run is
    marked `control_ok: false`.

Usage
-----
    python3 multisport/engine/series_probe.py            # live probe, writes JSON
    python3 multisport/engine/series_probe.py --dry-run  # print, write nothing

Sources:
  https://docs.kalshi.com/api-reference/market/get-markets
  https://external-api.demo.kalshi.co/trade-api/v2/markets
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parents[1] / "data" / "series_probe.json"
DEFAULT_BASE = "https://external-api.demo.kalshi.co/trade-api/v2"
TIMEOUT = 20

# Control first: an NBA game series that is known to return open markets.
CONTROL = {"sport": "NBA", "series": "KXNBAGAME", "kind": "moneyline"}

# Candidate tickers. These are *hypotheses about ticker spelling*, not facts;
# the probe records whatever the API answers, including 404.
CANDIDATES = [
    {"sport": "NFL", "series": "KXNFLGAME", "kind": "moneyline"},
    {"sport": "NFL", "series": "KXNFLTOTAL", "kind": "total"},
    {"sport": "NFL", "series": "KXNFLSPREAD", "kind": "spread"},
    {"sport": "NCAAF", "series": "KXNCAAFGAME", "kind": "moneyline"},
    {"sport": "NCAAF", "series": "KXNCAAFTOTAL", "kind": "total"},
    {"sport": "NCAAB", "series": "KXNCAABGAME", "kind": "moneyline"},
    {"sport": "NCAAB", "series": "KXNCAABTOTAL", "kind": "total"},
    {"sport": "NCAABW", "series": "KXNCAAWGAME", "kind": "moneyline"},
]


def markets_url(base: str, series: str) -> str:
    q = urllib.parse.urlencode({"series_ticker": series, "status": "open", "limit": 200})
    return f"{base.rstrip('/')}/markets?{q}"


def classify(status: int | None, n_markets: int) -> str:
    """Pure verdict function (unit-tested). Never guesses."""
    if status is None:
        return "UNREACHABLE"
    if status == 200:
        return "EXISTS_OPEN" if n_markets > 0 else "EXISTS_NO_OPEN"
    if status == 404:
        return "NOT_FOUND"
    return f"HTTP_{status}"


def fetch(url: str, timeout: int = TIMEOUT) -> tuple[int | None, dict | None, str | None]:
    """GET a public JSON route. Returns (status, parsed_json, error_text)."""
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "zencoryx-multisport-probe/1 (+paper research, no auth)",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:  # 4xx/5xx with a body
        try:
            body = exc.read().decode("utf-8", "replace")
            parsed = json.loads(body) if body.strip().startswith("{") else None
        except Exception:
            parsed = None
        return exc.code, parsed, None
    except Exception as exc:  # transport / TLS / DNS / timeout
        return None, None, f"{type(exc).__name__}: {exc}"
    try:
        return status, json.loads(raw), None
    except Exception as exc:
        return status, None, f"JSONDecodeError: {exc}"


def probe_one(base: str, spec: dict) -> dict:
    url = markets_url(base, spec["series"])
    status, payload, err = fetch(url)
    markets = (payload or {}).get("markets") or []
    verdict = classify(status, len(markets))
    sample = [m.get("ticker") for m in markets[:3] if isinstance(m, dict)]
    return {
        "sport": spec["sport"],
        "series": spec["series"],
        "kind": spec["kind"],
        "url": url,
        "http_status": status,
        "markets_returned": len(markets) if status == 200 else None,
        "sample_tickers": sample,
        "verdict": verdict,
        "error": err,
    }


def run_probe(base: str = DEFAULT_BASE, timeout: int = TIMEOUT) -> dict:
    control = probe_one(base, CONTROL)
    rows = [probe_one(base, spec) for spec in CANDIDATES]
    control_ok = control["verdict"] == "EXISTS_OPEN"
    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "base_url": base,
        "probe_kind": "public unauthenticated GET /markets?series_ticker=<t>&status=open&limit=200",
        "source_docs": "https://docs.kalshi.com/api-reference/market/get-markets",
        "authenticated": False,
        "orders_placed": 0,
        "control": control,
        "control_ok": control_ok,
        "probes": rows,
        "notes": (
            "A verdict is only a statement about one HTTP response at the "
            "recorded time. EXISTS_NO_OPEN means the ticker resolves but no "
            "open markets were returned; NOT_FOUND means the exchange does not "
            "know that ticker; UNREACHABLE means the probe itself failed and "
            "proves nothing about the market. Nothing here authorises a trade."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Probe public Kalshi demo series (read-only).")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--timeout", type=int, default=TIMEOUT)
    ap.add_argument("--dry-run", action="store_true", help="print only, write nothing")
    args = ap.parse_args(argv)

    result = run_probe(args.base, args.timeout)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.dry_run:
        sys.stdout.write(text)
        return 0
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(text, encoding="utf-8")
    ok = sum(1 for p in result["probes"] if p["verdict"] == "EXISTS_OPEN")
    print(
        f"control KXNBAGAME={result['control']['verdict']} "
        f"({result['control']['markets_returned']} markets); "
        f"{ok}/{len(result['probes'])} candidates EXISTS_OPEN -> {OUT_PATH}"
    )
    # Exit 0 even when the exchange is unreachable or a ticker is unknown: the
    # JSON is the deliverable and an honest negative is a valid result.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
