"""Match official game-level predictions to Kalshi markets.

Rules (never guess):
  * The event title "Away at Home" fixes which team is home (names mapped
    through the official tricode table).
  * A market attaches only if its title names EXACTLY ONE of the two teams:
    listed==home -> YES means home win; listed==visitor -> inverted
    (flip=True). Anything ambiguous is skipped and logged as unverified.
  * Kind classification is keyword-based; unknown kinds are skipped.
"""
from __future__ import annotations

import re
from typing import Any

from .kalshi.sim_feed import TEAMS

NAME_TO_TRI = {name: tri for tri, name in TEAMS}


def tri_from_name(name: str) -> str | None:
    """Team code from a display name. Sim feeds use nicknames ("Magic"),
    official Kalshi/NBA titles use full names ("Orlando Magic") — nicknames
    are unique across the 30 teams, so an endswith match is unambiguous."""
    name = (name or "").strip()
    if not name:
        return None
    if name in NAME_TO_TRI:
        return NAME_TO_TRI[name]
    for tri, nick in TEAMS:
        if name.endswith(nick):
            return tri
    return None


def classify_kind(title: str) -> str | None:
    t = (title or "").lower()
    if any(w in t for w in ("over", "under")) and re.search(r"\d", t):
        return "total"
    if re.search(r"[+-]\d+(\.\d+)?", t):
        return "spread"
    if "moneyline" in t or " money line" in t or re.search(r"\bml\b", t):
        return "moneyline"
    if any(w in t for w in ("points", "rebounds", "assists", "threes",
                            "o/u")):
        return "player_prop"
    return None


def _event_home_away(feed, event_ticker: str) -> tuple[str | None, str | None]:
    """-> (home_tri, visitor_tri) from the event title."""
    try:
        ev = feed.get_event(event_ticker)
    except Exception:  # noqa: BLE001
        return None, None
    title = ev.get("title", "")
    if " at " not in title:
        return None, None
    away_name, home_name = title.split(" at ", 1)
    return tri_from_name(home_name), tri_from_name(away_name)


def attach(rows: list[dict], feed: Any, max_markets: int = 400) -> list[dict]:
    """Expand official game-level rows into one row per unambiguous Kalshi
    market (moneyline/spread/total...). Games whose market cannot be matched
    with certainty keep a flagged row with no market — never guessed."""
    log: dict[str, Any] = {"attached": 0, "skipped": [], "flipped": 0}
    markets = feed.get_markets(status="active", limit=max_markets).get(
        "markets", [])
    by_pair = {(r.get("home"), r.get("visitor")): r for r in rows}
    out: list[dict] = []
    matched_pairs: set[tuple] = set()
    for m in markets:
        et = m.get("event_ticker")
        if not et:
            continue
        home, away = _event_home_away(feed, et)
        if not home or not away:
            log["skipped"].append({"ticker": m.get("ticker"),
                                   "why": "event title not mappable to teams"})
            continue
        base = by_pair.get((home, away))
        if base is None:
            continue
        title = m.get("title") or ""
        ticker = m.get("ticker") or ""
        suffix = ticker.rsplit("-", 1)[-1]
        kind = classify_kind(title)
        listed = None
        if suffix in (home, away):
            # Deterministic: the ticker suffix IS the listed team (same rule
            # the verified series map uses). Per-team game moneylines often
            # carry no classifiable title ("X win vs Y" names both teams).
            listed = suffix
            if kind is None and et.startswith("KXNBAGAME-"):
                kind = "moneyline"
        if listed is None:
            named = [tri for tri in (home, away)
                     if _name_of(tri) and _name_of(tri).lower() in title.lower()]
            if len(named) == 1:
                listed = named[0]
        if listed is None:
            log["skipped"].append(
                {"ticker": m.get("ticker"),
                 "why": f"listed team not derivable from ticker suffix or "
                        f"title {title!r} (never guessed)"})
            continue
        if kind is None:
            log["skipped"].append({"ticker": m.get("ticker"),
                                   "why": f"unclassifiable kind: {title!r}"})
            continue
        mid = ((m.get("yes_bid") or 0) + (m.get("yes_ask") or 0)) / 200.0
        flip = listed == away  # YES on this market = visitor wins
        row = dict(base)
        row.update({
            "market_ticker": m.get("ticker"),
            "kind": kind,
            "market_title": title,
            "market_yes_price": (1 - mid) if flip else mid,
            "market_flip": flip,
            "market_source":
                "https://trading-api.readme.io/reference/getmarkets",
        })
        out.append(row)
        matched_pairs.add((home, away))
        if flip:
            log["flipped"] += 1
        log["attached"] += 1
    # game rows with no matched market stay, flagged
    for pair, base in by_pair.items():
        if pair not in matched_pairs:
            row = dict(base)
            row.setdefault("notes", []).append(
                "no unambiguous Kalshi market attached — not tradeable "
                "until matched (flagged)")
            out.append(row)
    for r in out:
        r["match_log"] = log
    return out


def _name_of(tri: str) -> str | None:
    return dict(TEAMS).get(tri)
