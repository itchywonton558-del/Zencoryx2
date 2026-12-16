"""End-to-end origination run (offline, deterministic).

What this does
--------------
1. Reads the verified official NBA snapshot (``nbaref/data/*``).
2. Originates lines for the next official slate with two independent estimators.
3. Applies the frozen strategy gates to every candidate.
4. Seals eligible picks in the tamper-evident ledger, settles those whose official
   final is verified, and rebuilds the leaderboard/portfolio from the ledger.
5. Writes ``data/dashboard_data.json`` — the machine-readable summary consumed by
   other surfaces — plus the ``data/origination/*`` bundle.

What this deliberately does NOT do
----------------------------------
It does not place orders and it does not invent any. The previous version of this
module called ``execute_simulated_trade`` on tickers that never existed (e.g.
``KXNBAGAME-26DEC16-BOSCLE-BOS``), settled them against game IDs absent from the
official results, and published the synthetic P&L. That produced a fabricated
portfolio, so it was removed (see F-37 on the site's Flagged-for-review page).

Sources:
* https://www.nba.com/schedule
* https://www.nba.com/stats/teams/advanced
* https://www.nba.com/players/injury-report
* https://external-api.demo.kalshi.co/trade-api/v2 (public market reads only)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from origination import engine
from src import verified_data
from src.nba_pipeline import provenance as nba_provenance
from src.tamper_ledger import PRE_REGISTERED_STRATEGIES, TamperEvidentLedger, audit_pre_registrations


def run_full_pipeline(write: bool = True) -> Dict[str, Any]:
    """Run the origination loop and return the published bundle."""
    audit = audit_pre_registrations()
    if not audit["ok"]:
        raise RuntimeError(f"pre-registration audit failed: {audit['problems']}")

    quotes = engine.load_quotes()
    lines = engine.build_lines(quotes=quotes)
    picks = engine.build_picks(lines)

    ledger = TamperEvidentLedger.load(engine.LEDGER_PATH)
    seal = engine.seal_eligible_picks(picks, ledger)
    settle = engine.settle_ledger(ledger)
    if write:
        ledger.write(engine.LEDGER_PATH)
    chain = ledger.verify_chain()
    if not chain["ok"]:
        raise RuntimeError(f"ledger chain broken at entry {chain.get('broken_at')}")

    leaderboard = engine.build_leaderboard(ledger)
    portfolio = engine.build_portfolio(ledger)
    board = engine.build_board(quotes)

    bundle: Dict[str, Any] = {
        "generated_at": engine._now(),
        "mode": "paper (Kalshi demo quotes; no orders placed)",
        "verified_inputs": nba_provenance(),
        "slate": {
            "date": lines.get("slate_date"),
            "games": lines["count"],
            "source": "https://www.nba.com/schedule",
        },
        "lines": lines,
        "picks": picks,
        "eligible_picks": sum(1 for p in picks if p["eligible"]),
        "ledger": ledger.to_json(),
        "seal": seal,
        "settle": settle,
        "leaderboard": leaderboard,
        "portfolio": portfolio,
        "board_summary": {
            "markets": board["market_count"],
            "topics": board["topic_count"],
            "sharp_moves_ge_10c": board["sharp_moves"]["count"],
            "captured_points": board["sharp_moves"]["history_points"],
        },
        "pre_registrations": PRE_REGISTERED_STRATEGIES,
        "official_snapshot": verified_data.snapshot_status(),
        "honesty": {
            "no_orders_placed": True,
            "no_fabricated_picks": True,
            "settlement": "official finals only (nbaref/data/results.json, quarter sums verified)",
            "gated_surfaces": "a pick is published as blocked unless every frozen gate passes",
        },
    }

    if write:
        out = Path("data/dashboard_data.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
    return bundle


if __name__ == "__main__":
    result = run_full_pipeline()
    print(json.dumps({
        "slate_games": result["slate"]["games"],
        "candidates": len(result["picks"]),
        "eligible": result["eligible_picks"],
        "ledger_entries": result["ledger"]["chain"]["count"],
        "settled_trades": result["portfolio"]["trades_count"],
        "markets_quoted": result["board_summary"]["markets"],
    }, indent=1))
