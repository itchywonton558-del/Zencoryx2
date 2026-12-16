"""Assemble the JSON bundles the dashboard renders.

Nothing here computes a sports or market fact; it only reshapes data that the pipeline already
collected, and it always carries the provenance block alongside.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .config import POLICY_NOTES, SOURCE_REGISTER
from .editorial import CHANGELOG, EXEC_SUMMARY, LIMITATIONS, QUESTIONS, SUGGESTIONS
from .util import age_seconds, money, now_iso, parse_iso, read_json, sha256_obj, write_json

MAX_SERIES_POINTS = 2000
JUMP_THRESHOLD = 0.10


def write_site(data_dir: Path, name: str, payload: dict) -> Path:
    path = data_dir / name
    payload.setdefault("generated_at", now_iso())
    write_json(path, payload)
    return path


# --------------------------------------------------------------------------------------------
# Market series and jumps
# --------------------------------------------------------------------------------------------
def to_series_points(candles_payload: dict) -> list[list]:
    """Convert candlesticks to ``[ts_seconds, yes_mid_or_close]`` points."""
    points: list[list] = []
    for c in candles_payload.get("candlesticks", []) or []:
        ts = c.get("end_period_ts")
        price = c.get("price") or {}
        bid = c.get("yes_bid") or {}
        ask = c.get("yes_ask") or {}
        close = money(price.get("close_dollars"))
        if close is None:
            close = money(bid.get("close_dollars"))
        if ts is None or close is None:
            continue
        mid = None
        b = money(bid.get("close_dollars"))
        a = money(ask.get("close_dollars"))
        if b is not None and a is not None and a >= b:
            mid = round((a + b) / 2, 4)
        points.append([int(ts), close, mid, money(price.get("mean_dollars")),
                       money(price.get("min_dollars")), money(price.get("max_dollars"))])
    points.sort(key=lambda p: p[0])
    return points


def unwrap_series(payload) -> dict:
    """Return ``{ticker: row}`` from any nesting depth the file has been written at.

    The bundle is written as ``{"series": {...}}`` and the ingest file as a bare map; older runs
    produced one extra level, so unwrap until the value is no longer a wrapper.
    """
    data = payload if isinstance(payload, dict) else {}
    for _ in range(4):
        inner = data.get("series")
        if isinstance(inner, dict):
            data = inner
        else:
            break
    return {k: v for k, v in data.items() if isinstance(v, dict) and "-" in str(k)}


def upsert_series(existing: dict, ticker: str, points: list[list]) -> dict:
    row = existing.setdefault(ticker, {"points": [], "updated_at": None})
    merged: dict[int, list] = {p[0]: p for p in row.get("points", [])}
    for p in points:
        merged[int(p[0])] = p
    row["points"] = [merged[k] for k in sorted(merged)][-MAX_SERIES_POINTS:]
    row["updated_at"] = now_iso()
    return existing


def detect_jumps(series: dict, *, threshold: float = JUMP_THRESHOLD) -> list[dict]:
    """Detect moves >= threshold. Accepts a bare {ticker: row} map or a wrapped site payload."""
    jumps: list[dict] = []
    payload = series or {}
    if isinstance(payload.get("series"), dict):
        payload = payload["series"]
    for ticker, row in payload.items():
        if not isinstance(row, dict):
            continue
        points = [p for p in (row.get("points") or []) if isinstance(p, (list, tuple)) and len(p) > 1]
        if not points:
            continue
        prev = None
        for p in points:
            price = p[1] if len(p) > 1 else None
            if price is None:
                continue
            if prev is not None:
                delta = round(price - prev[1], 4)
                if abs(delta) >= threshold - 1e-9:
                    jumps.append({
                        "ticker": ticker,
                        "ts": p[0],
                        "time": parse_iso_ts(p[0]),
                        "from": prev[1],
                        "to": price,
                        "delta": delta,
                        "direction": "up" if delta > 0 else "down",
                        "abs_delta": abs(delta),
                    })
            prev = p
    jumps.sort(key=lambda j: j["ts"], reverse=True)
    return jumps[:200]


def parse_iso_ts(ts: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def attach_jump_context(jumps: Iterable[dict], *, scoreboard: dict | None,
                        injury_meta: dict | None, market_url_base: str) -> list[dict]:
    """Attach *candidate* context. This is explicitly not a causal claim."""
    out = []
    for j in jumps:
        ctx = []
        if injury_meta and injury_meta.get("url"):
            ctx.append({"label": "latest official injury report index", "url": injury_meta["url"]})
        if scoreboard and scoreboard.get("url"):
            ctx.append({"label": "official NBA scoreboard at snapshot", "url": scoreboard["url"]})
        ctx.append({"label": "Kalshi market page (login required)", "url": market_url_base + j["ticker"]})
        ctx.append({"label": "Kalshi Pro Canvas (trend context)", "url": "https://pro.kalshi.com/canvas"})
        out.append({**j, "candidate_context": ctx,
                    "attribution": "not established: these are candidate references, not causes"})
    return out


def market_row(market: dict, *, book: dict | None = None) -> dict:
    yes_bid = market.get("yes_bid")
    yes_ask = market.get("yes_ask")
    mid = None
    if yes_bid is not None and yes_ask not in (None, 0):
        mid = round((yes_bid + yes_ask) / 2, 4)
    implied = mid if mid is not None else market.get("last_price")
    return {
        "ticker": market.get("ticker"),
        "event_ticker": market.get("event_ticker"),
        "series_ticker": market.get("series_ticker"),
        "title": market.get("title"),
        "yes_sub_title": market.get("yes_sub_title"),
        "status": market.get("status"),
        "result": market.get("result"),
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": market.get("no_bid"),
        "no_ask": market.get("no_ask"),
        "mid": mid,
        "implied_probability": implied,
        "spread_cents": round((market.get("spread") or 0) * 100, 2),
        "yes_ask_size": market.get("yes_ask_size"),
        "yes_bid_size": market.get("yes_bid_size"),
        "volume": market.get("volume"),
        "volume_24h": market.get("volume_24h"),
        "open_interest": market.get("open_interest"),
        "close_time": market.get("close_time"),
        "occurrence_datetime": market.get("occurrence_datetime"),
        "rules_primary": market.get("rules_primary"),
        "exchange_index": market.get("exchange_index"),
        "book": book,
        "updated_time": market.get("updated_time"),
    }


# --------------------------------------------------------------------------------------------
# Status / questions / sources
# --------------------------------------------------------------------------------------------
def feed_rows(provenance: dict) -> list[dict]:
    rows = []
    for name, meta in (provenance or {}).items():
        age = age_seconds((meta or {}).get("retrieved_at"))
        rows.append({
            "feed": name,
            "url": (meta or {}).get("url"),
            "http_status": (meta or {}).get("http_status"),
            "retrieved_at": (meta or {}).get("retrieved_at"),
            "sha256": (meta or {}).get("sha256"),
            "age_minutes": round(age / 60, 1) if age is not None else None,
            "error": (meta or {}).get("error"),
        })
    return rows


def questions_payload(status: dict) -> dict:
    """Merge authored questions with the live gate state so answers never go stale silently."""
    gates = {g["id"]: g for g in (status.get("gates") or [])}
    rows = []
    for q in QUESTIONS:
        row = dict(q)
        if q["id"] == "Q1":
            row["live_state"] = "credentials present" if gates.get("credentials:kalshi", {}).get("passed") \
                else "credentials missing"
        elif q["id"] == "Q9":
            row["live_state"] = "workflow run recorded" if status.get("last_run") else "no run recorded"
        elif q["id"] == "Q6":
            row["live_state"] = f"{status.get('counts', {}).get('training_games', 0)} games available"
        elif q["id"] == "Q4":
            row["live_state"] = (f"{status.get('counts', {}).get('injury_reports_stored', 0)} PDFs stored, "
                                 f"{status.get('counts', {}).get('injury_rows_parsed', 0)} rows machine-parsed")
        else:
            row["live_state"] = "see gates" if status.get("gates") else "not evaluated"
        rows.append(row)
    return {"questions": rows, "count": len(rows), "generated_at": now_iso(),
            "note": ("A question is answered only when a gate passes or a source is stored. Everything "
                     "else is listed with the specific evidence that is missing.")}


def sources_payload(provenance: dict) -> dict:
    runtime = []
    for name, meta in (provenance or {}).items():
        if not meta:
            continue
        runtime.append({
            "feed": name,
            "url": meta.get("url"),
            "http_status": meta.get("http_status"),
            "retrieved_at": meta.get("retrieved_at"),
            "sha256": meta.get("sha256"),
            "error": meta.get("error"),
        })
    return {
        "register": SOURCE_REGISTER,
        "runtime_provenance": runtime,
        "policy": POLICY_NOTES,
        "generated_at": now_iso(),
        "note": "Each runtime row is a URL this pipeline actually requested, with its hash and time.",
    }


def limitations_payload() -> dict:
    return {"limitations": LIMITATIONS, "count": len(LIMITATIONS), "generated_at": now_iso()}


def suggestions_payload() -> dict:
    return {
        "suggestions": SUGGESTIONS,
        "changelog": CHANGELOG,
        "count": len(SUGGESTIONS),
        "generated_at": now_iso(),
        "how_to_review": ("Each suggestion has a status. 'proposed' means it is a decision for a human; "
                          "'implemented' means the code and data path exist in this repository."),
    }


def exec_summary_payload(status: dict) -> dict:
    counts = status.get("counts", {}) or {}
    facts = [
        {"label": "Kalshi environment", "value": status.get("environment", "demo")},
        {"label": "Feeds with a stored hash", "value": len([f for f in (status.get("feeds") or [])
                                                            if f.get("sha256")])},
        {"label": "Verified official finals stored", "value": counts.get("verified_results", 0)},
        {"label": "Training games available", "value": counts.get("training_games", 0)},
        {"label": "Live NBA markets tracked", "value": counts.get("markets", 0)},
        {"label": "Pre-registered strategies", "value": counts.get("preregistered", 0)},
        {"label": "Sealed ledger entries", "value": counts.get("ledger_entries", 0)},
        {"label": "Resolved paper trades", "value": counts.get("resolved_trades", 0)},
    ]
    return {"summary": EXEC_SUMMARY, "facts": facts,
            "surfaces": status.get("surfaces"), "generated_at": now_iso()}


def prepare_site_bundles(data_dir: Path) -> dict:
    """Read whatever the pipeline has written and return the bundle map (for tests / build)."""
    names = ["status", "markets", "series", "jumps", "slate", "results", "projections", "injuries",
             "strategies", "ledger", "portfolio", "backtests", "luck", "questions", "suggestions",
             "limitations", "sources", "exec-summary"]
    return {n: read_json(data_dir / f"{n}.json") for n in names}


def manifest(data_dir: Path) -> dict:
    rows = []
    for path in sorted(data_dir.glob("*.json")):
        raw = path.read_bytes()
        rows.append({"file": f"data/{path.name}", "bytes": len(raw),
                     "sha256": sha256_obj({"f": path.name}), "modified": now_iso()})
    return {"files": rows, "generated_at": now_iso()}
