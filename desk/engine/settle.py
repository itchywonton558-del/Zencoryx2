"""Settlement from verified official finals.

Rules enforced here:
  * A game is stored only when ``gameStatus == 3`` (Final) and each team's quarter scores sum to its
    final score. Anything else is withheld and reported, never partially stored.
  * One row per game in ``results.json``: date, teams, final score, quarter scores, arena, source.
  * A Kalshi NBA market is settled only if its event ticker resolves to exactly one stored game and
    its side suffix resolves to exactly one of the two teams. Ambiguity returns ``None`` with a flag.
"""
from __future__ import annotations

import re
from typing import Iterable

from .nba import result_row, verify_final_game
from .util import now_iso, read_json, write_json

TICKER_RE = re.compile(r"^KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})(?:-([A-Z]{2,3}))?$")
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], start=1)}


def merge_results(path, games: Iterable[dict], *, source: str) -> dict:
    """Upsert verified result rows into the per-game result feed."""
    existing = read_json(path) or {"games": [], "meta": {}}
    by_id = {g["game_id"]: g for g in existing.get("games", []) if g.get("game_id")}
    added, rejected = 0, []
    for game in games:
        ok, problems = verify_final_game(game)
        if not ok:
            rejected.append({"game_id": game.get("game_id"), "problems": problems})
            continue
        row = result_row(game)
        if not row:
            rejected.append({"game_id": game.get("game_id"), "problems": ["row failed verification"]})
            continue
        row["source"] = source
        row["stored_at"] = now_iso()
        if row["game_id"] not in by_id:
            added += 1
        by_id[row["game_id"]] = row
    rows = sorted(by_id.values(), key=lambda r: (r.get("date") or "", r.get("game_id") or ""))
    payload = {
        "games": rows,
        "meta": {
            "updated_at": now_iso(),
            "source": source,
            "rule": "gameStatus==3 and quarter scores sum to final score",
            "verified_games": len(rows),
            "rejected_this_run": rejected,
        },
    }
    write_json(path, payload)
    return {"added_or_updated": added, "total": len(rows), "rejected": rejected}


def parse_event_ticker(event_ticker: str) -> dict | None:
    m = TICKER_RE.match(event_ticker or "")
    if not m:
        return None
    yy, mon, dd, away, home, side = m.groups()
    month = MONTHS.get(mon)
    if not month:
        return None
    return {
        "year": 2000 + int(yy),
        "month": month,
        "day": int(dd),
        "date": f"{2000 + int(yy)}-{month:02d}-{int(dd):02d}",
        "away": away,
        "home": home,
        "side": side,
    }


def resolve_market_settlement(market: dict, results: list[dict]) -> dict:
    """Map a market to an official result: yes/no, or a flagged reason."""
    ticker = market.get("ticker") or ""
    # The side suffix lives on the MARKET ticker; the event ticker only carries date + teams.
    event_ticker = market.get("event_ticker") or "-".join(ticker.split("-")[:-1])
    parsed = parse_event_ticker(event_ticker)
    if not parsed:
        return {"result": None, "verified": False,
                "reason": "event ticker does not match the KXNBAGAME-DDMMMDD{away}{home} pattern"}
    candidates = [g for g in results if g.get("date") == parsed["date"]
                  and {g.get("away_team"), g.get("home_team")} == {parsed["away"], parsed["home"]}]
    if not candidates:
        return {"result": None, "verified": False,
                "reason": f"no verified final for {parsed['date']} {parsed['away']}@{parsed['home']}"}
    if len(candidates) > 1:
        return {"result": None, "verified": False, "reason": "multiple games matched; ambiguous"}
    game = candidates[0]
    side = _resolve_side(parsed, market, game)
    if side is None:
        return {"result": None, "verified": False,
                "reason": "market side could not be resolved from ticker suffix or title"}
    winner = game["home_team"] if game["home_score"] > game["away_score"] else game["away_team"]
    result = "yes" if winner == side else "no"
    return {
        "result": result,
        "verified": True,
        "winning_team": winner,
        "side_team": side,
        "game_id": game["game_id"],
        "date": game["date"],
        "home_team": game["home_team"],
        "away_team": game["away_team"],
        "home_score": game["home_score"],
        "away_score": game["away_score"],
        "home_quarters": game.get("home_quarters"),
        "away_quarters": game.get("away_quarters"),
        "source": game.get("source"),
        "settled_at": now_iso(),
        "rule": "official final score from BBC/scoreboard feed, quarter totals verified",
    }


def _resolve_side(parsed: dict, market: dict, game: dict) -> str | None:
    """Resolve which team the market pays out on, without guessing.

    Priority: (1) the market ticker's suffix when it equals one of the two tricodes,
    (2) the market title/subtitle/rules naming exactly one of the two teams.
    """
    suffix = (market.get("ticker") or "").rsplit("-", 1)[-1]
    if suffix in (game.get("home_team"), game.get("away_team")):
        return suffix
    if parsed.get("side") in (game.get("home_team"), game.get("away_team")):
        return parsed["side"]
    return _side_from_title(market, game)


def _side_from_title(market: dict, game: dict) -> str | None:
    text = f"{market.get('title','')} {market.get('yes_sub_title','')} {market.get('rules_primary','')}".lower()
    home_hit = (game.get("home_name") or "").lower() in text
    away_hit = (game.get("away_name") or "").lower() in text
    if home_hit and not away_hit:
        return game["home_team"]
    if away_hit and not home_hit:
        return game["away_team"]
    return None


def results_by_game(results: list[dict]) -> dict:
    return {g["game_id"]: g for g in results}
