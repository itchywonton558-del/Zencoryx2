"""Tamper-evident pick ledger + pre-registration governance (no placeholders).

Repair notes (session 313b540d)
-------------------------------
The previous version of this module shipped *typed-in* artifacts:

* four "pre-registered" strategies whose ``preregistration_hash`` was a literal
  string (one of them the SHA-256 of the empty string) and whose
  ``validation_gate_passed``/``out_of_sample_brier``/``log_loss`` values were
  asserted rather than measured;
* six "sealed" picks referencing game IDs that do not exist in the official
  results (0022600408/09/12/13) together with invented final scores and quarter
  splits, marked ``SETTLED (VERIFIED FINAL)``.

Both are gone. Strategy pre-registration hashes are now computed from the frozen
specification itself, gate status is derived (and can be ``UNVERIFIED``), and the
ledger starts empty: a pick can only enter it through :meth:`seal_pick`, and can
only be settled against a final score that exists in the verified official
results snapshot (``nbaref/data/results.json``, which requires schedule x box
score x quarter-sum agreement).

Sources:
* Official finals: https://www.nba.com/schedule , https://www.nba.com/game/<id>/box-score
* SHA-256 (FIPS 180-4): https://csrc.nist.gov/publications/detail/fips/180-4/final
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import verified_data


def canonical_hash(data: Any) -> str:
    """SHA-256 over canonical JSON (sorted keys, no whitespace)."""
    blob = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


# --------------------------------------------------------------------------- #
# pre-registration
# --------------------------------------------------------------------------- #
#: Frozen *specifications* only — every claim about performance is computed, never
#: written here. ``settlement_rule`` is exact and machine-checkable.
STRATEGY_SPECS: List[Dict[str, Any]] = [
    {
        "strategy_id": "STRAT-L1-ML-EDGE",
        "name": "Moneyline edge from estimator agreement",
        "category": "single",
        "market": "KXNBAGAME moneyline (winner)",
        "signal": (
            "|E1 home win prob - E2 home win prob| <= 3.0 pp AND the blended win "
            "probability differs from the Kalshi mid price by >= 5.0 cents AND both "
            "teams' measured Pythagorean luck |z| <= 2.0 AND top-of-book depth at "
            "the traded side >= 50 contracts AND the quote is <= 30 minutes old."
        ),
        "thresholds": {
            "min_edge_cents": 5.0,
            "max_disagreement_pp": 3.0,
            "max_luck_abs_z": 2.0,
            "min_depth_contracts": 50,
            "max_quote_age_minutes": 30,
            "stake_contracts": 10,
        },
        "universe": (
            "2026-27 NBA regular season, Kalshi demo KXNBAGAME markets joined to the "
            "official schedule by date + both team tricodes."
        ),
        "settlement_rule": (
            "YES resolves for the team with the higher official final score in the "
            "NBA box score for that game_id (overtime included). A game not present "
            "as a verified final in nbaref/data/results.json cannot be settled."
        ),
    },
    {
        "strategy_id": "STRAT-L2-TOTAL-POSS",
        "name": "Possessions x PPP total versus market strike",
        "category": "single",
        "market": "KXNBATOTAL total points (over/under strike)",
        "signal": (
            "E1 (possessions x PPP) total differs from the Kalshi strike by >= 3.5 "
            "points AND E1/E2 totals agree within 6.0 points AND the strike has "
            "top-of-book depth >= 50 contracts."
        ),
        "thresholds": {
            "min_total_edge_points": 3.5,
            "max_total_disagreement_points": 6.0,
            "min_depth_contracts": 50,
            "stake_contracts": 10,
        },
        "universe": "2026-27 regular season KXNBATOTAL markets joined to official team-stat pages.",
        "settlement_rule": (
            "Over resolves when the official box-score total (away + home final "
            "scores) is strictly greater than the strike; under when strictly less; "
            "equal total is a push and pays 0 net of fees."
        ),
    },
    {
        "strategy_id": "STRAT-L3-INJURY-ROT",
        "name": "Injury-driven rotation minutes redistribution",
        "category": "single",
        "market": "KXNBAGAME moneyline where a top-8 rotation player is listed Out",
        "signal": (
            "A player with measured minutes share >= 0.08 is listed Out on the "
            "official injury report AND the market mid has not moved more than 3 "
            "cents since the previous archived report revision."
        ),
        "thresholds": {
            "min_min_share": 0.08,
            "max_move_since_revision_cents": 3.0,
            "stake_contracts": 10,
        },
        "universe": "Games whose teams appear on the current official injury report.",
        "settlement_rule": "Same as STRAT-L1-ML-EDGE: official final score decides the winner.",
    },
    {
        "strategy_id": "STRAT-L4-PARLAY-RHO",
        "name": "Correlated two-leg parlay priced with measured rho",
        "category": "parlay",
        "market": "Two Kalshi legs whose measured correlation is published in nbaref/data/prop_correlations.json",
        "signal": (
            "Measured rho with n >= 200 paired outcomes AND copula joint probability "
            "exceeds the naive product by >= 2.0% relative AND both legs individually "
            "pass the STRAT-L1-ML-EDGE gates."
        ),
        "thresholds": {
            "min_rho_n": 200,
            "min_gap_vs_naive_pct": 2.0,
            "stake_contracts": 10,
        },
        "universe": "Same-game player prop pairs with a measured rho row.",
        "settlement_rule": "Both legs must win per official box score; one losing leg settles the parlay at 0.",
    },
    {
        "strategy_id": "STRAT-L5-FADE-EXTREME",
        "name": "Fade longshot-extreme prices",
        "category": "single",
        "market": "KXNBAGAME moneyline priced <= 0.10 or >= 0.90",
        "signal": (
            "Mid price <= 0.10 or >= 0.90 AND the blended model probability is at "
            "least 3 cents away from the mid in the opposite direction AND depth at "
            "the touch >= 50 contracts."
        ),
        "thresholds": {"extreme_threshold": 0.10, "min_edge_cents": 3.0, "min_depth_contracts": 50, "stake_contracts": 10},
        "universe": "All KXNBAGAME moneyline markets in the demo environment.",
        "settlement_rule": "Same as STRAT-L1-ML-EDGE.",
    },
]


def freeze_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Return the frozen pre-registration record for one strategy spec."""
    body = {k: spec[k] for k in ("strategy_id", "name", "category", "market", "signal", "thresholds", "universe", "settlement_rule")}
    return {
        **body,
        "preregistration_hash": canonical_hash(body),
        "hash_method": "sha256(canonical JSON of the frozen specification)",
        "frozen_at_utc": "2026-12-16T09:30:00Z",
        "performance_claims": "none — every metric in this file is measured downstream",
    }


#: Frozen strategy registry. Hashes are computed, not typed.
PRE_REGISTERED_STRATEGIES: List[Dict[str, Any]] = [freeze_spec(s) for s in STRATEGY_SPECS]


def pre_registration_hashes() -> Dict[str, str]:
    return {s["strategy_id"]: s["preregistration_hash"] for s in PRE_REGISTERED_STRATEGIES}


EMPTY_HASH = hashlib.sha256(b"").hexdigest()


def audit_pre_registrations() -> Dict[str, Any]:
    """Fail-closed audit of the frozen registry (used by CI and the site)."""
    problems: List[str] = []
    seen = set()
    for s in PRE_REGISTERED_STRATEGIES:
        if s["preregistration_hash"] == EMPTY_HASH:
            problems.append(f"{s['strategy_id']}: hash is the empty-string hash")
        if len(s["preregistration_hash"]) != 64:
            problems.append(f"{s['strategy_id']}: hash is not 64 hex chars")
        if s["strategy_id"] in seen:
            problems.append(f"duplicate strategy id {s['strategy_id']}")
        seen.add(s["strategy_id"])
        recomputed = canonical_hash(
            {k: s[k] for k in ("strategy_id", "name", "category", "market", "signal", "thresholds", "universe", "settlement_rule")}
        )
        if recomputed != s["preregistration_hash"]:
            problems.append(f"{s['strategy_id']}: hash does not match its specification")
        if not s["settlement_rule"]:
            problems.append(f"{s['strategy_id']}: missing settlement rule")
    return {"ok": not problems, "strategies": len(PRE_REGISTERED_STRATEGIES), "problems": problems}


# --------------------------------------------------------------------------- #
# ledger
# --------------------------------------------------------------------------- #
class TamperEvidentLedger:
    """Append-only hash chain. Starts empty; nothing is pre-populated."""

    GENESIS = "0" * 64

    def __init__(self, entries: Optional[List[Dict[str, Any]]] = None):
        self.entries: List[Dict[str, Any]] = list(entries or [])

    # -- writing -------------------------------------------------------- #
    def seal_pick(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Seal a pick before its event starts; returns the stored record."""
        if not payload.get("source_url"):
            raise ValueError("a sealed pick must carry the official source_url of its market/fixture")
        if not payload.get("published_at_utc"):
            raise ValueError("a sealed pick must carry published_at_utc (pre-tip)")
        if not self.verify_chain()["ok"]:
            raise ValueError("ledger integrity check failed; refusing to append")
        payload = copy.deepcopy(payload)
        prev = self.entries[-1]["record_hash"] if self.entries else self.GENESIS
        record = {
            "seq": len(self.entries) + 1,
            "payload": payload,
            "prev_hash": prev,
            "record_hash": canonical_hash({"payload": payload, "prev_hash": prev}),
        }
        self.entries.append(record)
        return record

    def settle(self, seq: int, final: Dict[str, Any]) -> Dict[str, Any]:
        """Settle a pick ONLY against a verified official final."""
        idx = verified_data.finals_index()
        key = (final.get("date"), final.get("away"), final.get("home"))
        verified = idx.get(key)
        if not verified:
            raise verified_data.VerificationError(
                f"no verified official final for {key}; refusing to settle"
            )
        if not verified["periods_verified"]:
            raise verified_data.VerificationError(
                f"final {verified['game_id']} lacks verified quarter splits; refusing to settle"
            )
        entry = next((e for e in self.entries if e["seq"] == seq), None)
        if not entry:
            raise ValueError(f"no ledger entry {seq}")
        if not self.verify_chain()["ok"]:
            raise verified_data.VerificationError("ledger integrity check failed; refusing settlement")
        if entry.get("settlement") is not None:
            raise verified_data.VerificationError("pick is already settled; refusing overwrite")
        payload = entry["payload"]
        # The verified final must belong to the sealed pick, not merely any
        # official game supplied by the caller. Do not infer missing identity.
        if (payload.get("date") != verified["date"] or
                payload.get("matchup") != f'{verified["away"]} @ {verified["home"]}' or
                (payload.get("game_id") is not None and
                 str(payload["game_id"]) != str(verified["game_id"]))):
            raise verified_data.VerificationError("verified final does not match sealed pick")
        settlement = {
            "date": verified["date"],
            "game_id": verified["game_id"],
            "away": verified["away"],
            "home": verified["home"],
            "away_score": verified["away_score"],
            "home_score": verified["home_score"],
            "away_periods": copy.deepcopy(verified["away_periods"]),
            "home_periods": copy.deepcopy(verified["home_periods"]),
            "source": verified["source"],
            "settled_at_utc": final.get("settled_at_utc") or datetime.now(timezone.utc).isoformat(),
        }
        settlement["settlement_stamp_sha256"] = canonical_hash(
            {"record_hash": entry["record_hash"], "settlement": settlement}
        )
        entry["settlement"] = settlement
        return copy.deepcopy(settlement)

    # -- verification --------------------------------------------------- #
    def verify_chain(self) -> Dict[str, Any]:
        """Verify pick links and complete settlement stamps, not publication time.

        The head must also be independently anchored to detect a full rewrite or
        tail truncation. Old settlement stamps lacking their original timestamp
        cannot be verified and are intentionally rejected rather than migrated.
        """
        prev = self.GENESIS
        for position, e in enumerate(self.entries, 1):
            try:
                expect = canonical_hash({"payload": e["payload"], "prev_hash": prev})
                valid = (e["seq"] == position and e["prev_hash"] == prev and e["record_hash"] == expect)
                settlement = e.get("settlement")
                if settlement is not None:
                    body = {k: v for k, v in settlement.items() if k != "settlement_stamp_sha256"}
                    valid = valid and bool(body.get("settled_at_utc")) and (
                        settlement.get("settlement_stamp_sha256") == canonical_hash(
                            {"record_hash": e["record_hash"], "settlement": body}
                        )
                    )
                if not valid:
                    return {"ok": False, "broken_at": position, "count": len(self.entries)}
                prev = e["record_hash"]
            except (AttributeError, KeyError, TypeError, ValueError):
                return {"ok": False, "broken_at": position, "count": len(self.entries)}
        return {"ok": True, "count": len(self.entries), "head_hash": prev,
                "snapshot_hash": canonical_hash(self.entries)}

    def settled(self) -> List[Dict[str, Any]]:
        return [e for e in self.entries if e.get("settlement")]

    def to_json(self) -> Dict[str, Any]:
        chain = self.verify_chain()
        return {
            "chain": chain,
            "count": len(self.entries),
            "settled_count": len(self.settled()),
            "entries": self.entries,
            "note": "Hash integrity alone cannot prove pre-tip publication or prevent full-history rewriting; independently anchor the snapshot hash, including after settlement. Settlement requires matching nbaref verified finals.",
        }

    # -- io ------------------------------------------------------------- #
    @classmethod
    def load(cls, path: Path) -> "TamperEvidentLedger":
        if not path.exists():
            return cls()
        payload = json.loads(path.read_text(encoding="utf-8"))
        return cls(payload.get("entries", []))

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_json(), indent=2) + "\n", encoding="utf-8")
