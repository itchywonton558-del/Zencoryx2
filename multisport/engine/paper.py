"""Automated paper / simulated trading engine (Kalshi demo account).

Two modes, never pooled:
  * paper — simulated fill at the quoted ask + Kalshi taker fee. No order
    is sent. Used for strategy testing.
  * kalshi-demo-signed — real signed order on the DEMO account via
    kalshi_client.place_order. Only attempted from GitHub Actions with
    KALSHI_KEY_ID / KALSHI_PRIVATE_KEY secrets and explicit dispatch.
    Caps: <= 10 contracts, <= $10 notional, one order per run.

Fee model (https://kalshi.com/docs/kalshi-fee-schedule.pdf):
  taker fee = ceil(0.07 * C * P * (1 - P)) to 6dp dollars.

Every fill is appended to a hash-chained JSONL ledger (tamper-evident).
Settlement is from official finals only (nbaref/data/results.json).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

MAX_CONTRACTS = 10
MAX_NOTIONAL = 10.0


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def taker_fee(price: float, contracts: float) -> float:
    if contracts <= 0 or not (0 < price < 1):
        return 0.0
    raw = Decimal("0.07") * Decimal(str(contracts)) * Decimal(str(price)) * (Decimal(1) - Decimal(str(price)))
    return float(raw.quantize(Decimal("0.000001"), rounding=ROUND_CEILING))


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


class PaperLedger:
    """Append-only hash-chained ledger. Verify with verify()."""

    def __init__(self, path: Path):
        self.path = path
        self.entries: list[dict] = []
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line:
                    self.entries.append(json.loads(line))

    def _head(self) -> str:
        return self.entries[-1]["hash"] if self.entries else "GENESIS"

    def append(self, record: dict) -> dict:
        record = dict(record)
        record["seq"] = len(self.entries)
        record["prev_hash"] = self._head()
        record["recorded_at"] = now_iso()
        record["hash"] = sha256_hex({k: v for k, v in record.items() if k != "hash"})
        self.entries.append(record)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def verify(self) -> dict:
        prev = "GENESIS"
        for i, e in enumerate(self.entries):
            if e.get("seq") != i or e.get("prev_hash") != prev:
                return {"ok": False, "at": i, "reason": "chain break"}
            body = {k: v for k, v in e.items() if k != "hash"}
            if sha256_hex(body) != e.get("hash"):
                return {"ok": False, "at": i, "reason": "hash mismatch"}
            prev = e["hash"]
        return {"ok": True, "entries": len(self.entries), "head": prev}


def paper_fill(ticker: str, side: str, price: float, contracts: float, strategy_id: str, signal: dict) -> dict:
    """Simulated fill at the quoted price + fee. No network, no order."""
    contracts = min(float(contracts), MAX_CONTRACTS)
    notional = price * contracts
    if notional > MAX_NOTIONAL:
        contracts = MAX_NOTIONAL / price
        notional = price * contracts
    fee = taker_fee(price, contracts)
    return {
        "mode": "paper",
        "ticker": ticker,
        "side": side,
        "price": price,
        "contracts": contracts,
        "notional": round(notional, 4),
        "fee": fee,
        "cost": round(notional + fee, 4),
        "strategy_id": strategy_id,
        "signal": signal,
        "client_order_id": f"paper-{uuid.uuid4().hex[:12]}",
        "status": "open",
    }


def settle(fill: dict, result: str) -> dict:
    """result: 'yes' | 'no' | 'push'. Returns realized PnL in dollars."""
    payout = 0.0
    if result == "yes" and fill["side"] == "yes":
        payout = fill["contracts"] * 1.0
    elif result == "no" and fill["side"] == "no":
        payout = fill["contracts"] * 1.0
    elif result == "push":
        payout = fill["notional"]
    pnl = payout - fill["cost"]
    return {"result": result, "payout": round(payout, 4), "pnl": round(pnl, 4)}
