"""Frozen, hashed strategy hypotheses for the market-efficiency lab.

A hypothesis may not be evaluated as "profitable" unless its pre-registration
record is present and its SHA-256 matches the frozen value. The hash covers the
canonical JSON of every field except ``sha256`` itself, so editing a threshold
or the settlement rule changes the hash and invalidates the pre-registration.

All trading is DEMO / SIMULATED. Nothing here is financial advice.
"""
from __future__ import annotations

import hashlib
import json

FREEZE_DATE = "2026-12-16"
FEE_NOTE = "Kalshi taker fee = ceil(0.07 * contracts * price * (1 - price) * 100) / 100 dollars"
SETTLE = ("Official Kalshi market result on the settled KXNBAGAME binary "
          "(status=finalized, result=yes|no); the demo exchange's own resolution "
          "is the truth source and is cross-checked against official NBA finals "
          "where a verified final exists (see flagged limitations).")
UNIVERSE = "settled Kalshi DEMO KXNBAGAME single-game winner markets with 1-hour candles"

_HYPOTHESES = [
    {
        "id": "H-Z1",
        "title": "Favorite-longshot bias at the first print (buy NO on T0 longshots)",
        "statement": (
            "On Kalshi NBA game-winner markets, contracts priced as extreme "
            "longshots at the first hourly close (T0 <= 0.15) settle YES less "
            "often than the T0 price implies, so buying NO at the T0 NO ask and "
            "holding to settlement is positive-EV after taker fees."
        ),
        "signal": (
            "T0 = first 1-hour candle close after market open. If the T0 YES mid "
            "<= 0.15, buy NO at the T0 NO ask = 1 - T0 YES bid, 1 contract, hold "
            "to settlement."
        ),
        "thresholds": {"t0_max_mid": 0.15, "contracts": 1, "min_bid": 0.0},
        "universe": UNIVERSE,
        "settlement_rule": SETTLE,
        "fees": FEE_NOTE,
        "why_it_might_fail": (
            "Kalshi's NBA trader base may be efficient; the 0.15 bucket may be "
            "too thin; the T0 bid/ask may be stale; fees and the spread may eat "
            "the edge; the demo exchange's resolution may not match the real game."
        ),
        "kill_criteria": [
            "fewer than 30 settled observations",
            "net ROI per contract <= 0 after fees",
            "binomial z-score of the win rate vs the entry-implied probability < 1.96",
            "out-of-sample (last 30% by time) ROI <= 0",
        ],
    },
    {
        "id": "H-Z2",
        "title": "Sharp-move continuation on 1-minute candles",
        "statement": (
            "A move of at least $0.10 in the YES close within a 5-minute window "
            "on a KXNBAGAME market predicts continuation: the sign of the next "
            "30-minute forward return matches the move more often than chance."
        ),
        "signal": (
            "Scan consecutive 1-minute closes. When |close[i] - close[i-5]| >= 0.10, "
            "record the sign of the move and the sign of close[i+30] - close[i]."
        ),
        "thresholds": {"jump": 0.10, "lookback_minutes": 5, "forward_minutes": 30,
                       "min_forward_points": 25},
        "universe": ("settled Kalshi DEMO KXNBAGAME markets with 1-minute candles "
                     "in the last 6 hours before close"),
        "settlement_rule": "not a bet; this is a price-path predictiveness test",
        "fees": "none (no trade is placed; fees applied only if turned into a strategy)",
        "why_it_might_fail": (
            "1-minute prints on a thin demo book are noisy; a 5-minute window "
            "mixes genuine information with stub quotes; 30-minute forward "
            "returns may be dominated by the game's own randomness."
        ),
        "kill_criteria": [
            "fewer than 100 sharp-move events",
            "continuation hit rate not significantly above 50% (z < 1.96)",
            "effect disappears when the sample is split by event",
        ],
    },
    {
        "id": "H-Z4",
        "title": "First-print calibration across the price distribution (multiple-bucket test)",
        "statement": (
            "The first hourly close (T0) is calibrated: within each price bucket the "
            "empirical settlement frequency equals the mean T0 price. Any bucket-level "
            "deviation is noise. The classic favourite-longshot bias would show the "
            "lowest bucket's empirical rate BELOW its implied price."
        ),
        "signal": (
            "Bucket T0 mid into [0,0.2) [0.2,0.3) [0.3,0.4) [0.4,0.6) [0.6,0.7) "
            "[0.7,0.8) [0.8,1.0]; per bucket compute mean implied, empirical rate and "
            "z = (empirical - implied) / sqrt(implied*(1-implied)/n)."
        ),
        "thresholds": {"buckets": [[0.0, 0.2], [0.2, 0.3], [0.3, 0.4], [0.4, 0.6],
                                   [0.6, 0.7], [0.7, 0.8], [0.8, 1.0]],
                       "alpha": 0.05, "bonferroni_m": 7, "min_bucket_n": 8},
        "universe": UNIVERSE,
        "settlement_rule": SETTLE,
        "fees": "none (calibration comparison)",
        "why_it_might_fail": (
            "Buckets are small; the demo book is thin; T0 is a single hourly print and "
            "may not represent the true opening line."
        ),
        "kill_criteria": [
            "any bucket survives the Bonferroni-corrected z threshold",
            "fewer than 30 markets overall",
        ],
    },
    {
        "id": "H-Z5",
        "title": "First-print underdog value (forward-only, discovery-driven)",
        "statement": (
            "Underdogs at the first hourly print (T0 mid <= 0.30) are undervalued: "
            "buying YES at the T0 ask and holding to settlement is positive-EV after "
            "fees. This threshold was chosen after inspecting the first capture, so "
            "it is FORWARD-ONLY: the current sample is the in-sample discovery cell "
            "and does not count as validation."
        ),
        "signal": (
            "For markets with T0 mid <= 0.30 and a T0 YES ask, buy YES at the ask, "
            "1 contract, hold to settlement."
        ),
        "thresholds": {"t0_max_mid": 0.30, "contracts": 1, "forward_only": True,
                       "discovery_cell": "capture 2026-12-16T16:18Z"},
        "universe": UNIVERSE,
        "settlement_rule": SETTLE,
        "fees": FEE_NOTE,
        "why_it_might_fail": (
            "The threshold is data-mined; the effect is small relative to its standard "
            "error; the T0 ask may be stale; fees may eat the edge."
        ),
        "kill_criteria": [
            "fewer than 30 out-of-sample observations",
            "out-of-sample net ROI/contract <= 0 after fees",
            "out-of-sample binomial z < 1.96",
        ],
    },
    {
        "id": "H-Z3",
        "title": "Closing-line value benchmark (the efficiency null)",
        "statement": (
            "The final hourly close before market close predicts settlement "
            "better (lower Brier score) than the first hourly close; the market "
            "is efficient and no T0 signal beats the closing line. This is the "
            "null that H-Z1 must beat to claim edge."
        ),
        "signal": (
            "For each market compute Brier(T0 close) and Brier(final close) "
            "against the binary settlement. Report both and their difference."
        ),
        "thresholds": {"min_markets": 30},
        "universe": UNIVERSE,
        "settlement_rule": SETTLE,
        "fees": "none (calibration comparison)",
        "why_it_might_fail": (
            "The final close can be stale for markets that stop trading before "
            "the game ends, which would flatter the T0 comparison."
        ),
        "kill_criteria": [
            "fewer than 30 markets",
            "the comparison is not reported for every market in the universe",
        ],
    },
]


def _freeze(h: dict) -> dict:
    rec = dict(h)
    rec["preregistered_at"] = FREEZE_DATE
    canonical = json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)
    rec["sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return rec


HYPOTHESES = {h["id"]: _freeze(h) for h in _HYPOTHESES}


def verify(h: dict) -> bool:
    """Recompute the frozen hash; True only if the record is untouched."""
    rec = {k: v for k, v in h.items() if k != "sha256"}
    canonical = json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest() == h.get("sha256")


def registry() -> dict:
    return {"freeze_date": FREEZE_DATE, "hypotheses": HYPOTHESES,
            "all_frozen": all(verify(h) for h in HYPOTHESES.values())}


if __name__ == "__main__":
    print(json.dumps(registry(), indent=1))
