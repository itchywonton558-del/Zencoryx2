"""Automated paper/simulated trading engine with portfolio tracking.

- Fills signals against the live Kalshi demo API when reachable, otherwise
  against the SIMULATED feed (clearly labeled) so the full loop runs offline.
- Fees: fee = fee_rate * price * (1 - price) * contracts (Kalshi schedule —
  rate flagged UNVERIFIED until checked against https://kalshi.com/fees).
- Every trade is categorized: strategy, market kind, topic (game), teams.
"""
from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any

from ..config import DATA_DIR, load_kalshi_config
from ..strategies.registry import Signal

TRADES_PATH = DATA_DIR / "runs" / "trades.json"
STATE_PATH = DATA_DIR / "runs" / "portfolio.json"

# slippage in cents against the touch price (simulated fills)
SLIPPAGE_CENTS = 1


@dataclass
class Trade:
    id: str
    ts: str
    strategy_id: str
    ticker: str
    side: str                # yes | no
    action: str              # buy | sell
    size: int
    price: float             # fill price 0..1
    fees: float
    edge: float | None = None
    disagreement: float | None = None
    topic: str = ""
    kind: str = ""
    game_id: str = ""
    teams: list[str] = field(default_factory=list)
    mode: str = "simulated"  # simulated | demo-live
    settled: bool = False
    result: str | None = None     # yes | no
    payout: float | None = None
    pnl: float | None = None      # net of fees, after settlement
    legs: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class PaperPortfolio:
    def __init__(self, start_cash: float = 10_000.0,
                 trades_path: Path | None = None,
                 state_path: Path | None = None):
        self.start_cash = start_cash
        self.trades_path = trades_path or TRADES_PATH
        self.state_path = state_path or STATE_PATH
        self.trades: list[dict] = []
        self.cash = start_cash
        if self.trades_path.exists():
            self.trades = json.loads(self.trades_path.read_text())
        if self.state_path.exists():
            st = json.loads(self.state_path.read_text())
            self.cash = st.get("cash", start_cash)

    # ----------------------------------------------------------- fees
    @staticmethod
    def fees_for(price: float, size: int) -> float:
        cfg = load_kalshi_config()["fees"]
        if not cfg.get("enabled", True):
            return 0.0
        return round(cfg["fee_rate"] * price * (1 - price) * size, 4)

    # ------------------------------------------------------------ buy
    def buy(self, signal: Signal, feed: Any, kind: str = "",
            mode: str = "simulated") -> Trade | None:
        """Fill a signal at the touch price +/- slippage (simulated)."""
        if signal.side not in ("yes", "no") or signal.size <= 0:
            return None
        # fill price
        try:
            book = feed.get_orderbook(signal.ticker.split("+")[0])
            if signal.side == "yes":
                asks = book.get("yes_asks") or []
                touch = asks[0][0] / 100.0 if asks else signal.price
            else:
                bids = book.get("yes_bids") or []
                touch = (1 - bids[0][0] / 100.0) if bids else signal.price
        except Exception:  # noqa: BLE001 — fall back to signal price
            touch = signal.price
        fill = min(0.99, max(0.01, touch + (SLIPPAGE_CENTS / 100.0)
                             if touch <= 0.5 else touch))
        # no: buying NO costs (1 - yes price); slippage applied to cost
        if signal.side == "no":
            fill = min(0.99, max(0.01, touch))
        cost = fill * signal.size
        fees = self.fees_for(fill, signal.size)
        if cost + fees > self.cash:
            # shrink size to what's affordable (never overdraw)
            afford = int(self.cash // (fill + fees / max(signal.size, 1) + 1e-9))
            if afford < 1:
                return None
            signal = Signal(**{**signal.to_dict(), "size": afford})
            cost = fill * signal.size
            fees = self.fees_for(fill, signal.size)
        self.cash -= cost + fees
        t = Trade(
            id=f"T{len(self.trades)+1:05d}",
            ts=dt.datetime.now(dt.timezone.utc).isoformat(),
            strategy_id=signal.strategy_id, ticker=signal.ticker,
            side=signal.side, action="buy", size=signal.size,
            price=round(fill, 4), fees=fees, edge=signal.edge,
            disagreement=signal.disagreement, topic=signal.topic,
            kind=kind or (signal.meta or {}).get("kind", ""),
            game_id=signal.game_id, teams=[x for x in signal.teams if x],
            mode=mode, legs=signal.legs, meta=signal.meta or {})
        self.trades.append(t.to_dict())
        self._flush()
        return t

    # --------------------------------------------------- live demo fill
    def record_live_fill(self, signal: Signal, response: dict,
                         kind: str = "") -> Trade:
        """Record an order accepted by the Kalshi demo API (mode demo-live).
        The response is stored verbatim in meta for audit."""
        price = signal.price
        try:
            order = response.get("order") or response
            ep = order.get("price") or order.get("executed_price")
            if ep is not None:
                price = float(ep) / 100.0 if float(ep) > 1 else float(ep)
        except (TypeError, ValueError):
            pass
        cost = price * signal.size
        fees = self.fees_for(price, signal.size)
        self.cash -= cost + fees
        t = Trade(
            id=f"T{len(self.trades)+1:05d}",
            ts=dt.datetime.now(dt.timezone.utc).isoformat(),
            strategy_id=signal.strategy_id, ticker=signal.ticker,
            side=signal.side, action="buy", size=signal.size,
            price=round(price, 4), fees=fees, edge=signal.edge,
            disagreement=signal.disagreement, topic=signal.topic,
            kind=kind or (signal.meta or {}).get("kind", ""),
            game_id=signal.game_id, teams=[x for x in signal.teams if x],
            mode="demo-live", legs=signal.legs,
            meta={**(signal.meta or {}),
                  "kalshi_response": json.dumps(response, default=str)[:2000],
                  "source": "https://trading-api.readme.io/reference/postorders"})
        self.trades.append(t.to_dict())
        self._flush()
        return t

    # --------------------------------------------------------- settle
    def settle(self, ticker: str, result: str) -> list[dict]:
        """Settle all open trades on `ticker` ('yes'|'no'). Parlays settle
        only when ALL legs have results (leg results passed via meta)."""
        settled = []
        for t in self.trades:
            if t["settled"] or t["ticker"] != ticker:
                continue
            win = (t["side"] == result)
            payout = t["size"] * 1.0 if win else 0.0
            # NO-side wins when result == 'no'; side already encodes that
            t.update({"settled": True, "result": result,
                      "payout": round(payout, 4),
                      "pnl": round(payout - t["price"] * t["size"] - t["fees"], 4)})
            self.cash += payout
            settled.append(t)
        self._flush()
        return settled

    def settle_parlay(self, ticker_pair: str, leg_results: dict[str, str]
                      ) -> list[dict]:
        settled = []
        for t in self.trades:
            if t["settled"] or t["ticker"] != ticker_pair:
                continue
            legs = t.get("legs") or []
            if not legs or any(l["ticker"] not in leg_results for l in legs):
                continue
            all_win = all(leg_results[l["ticker"]] == "yes" for l in legs)
            payout = t["size"] * 1.0 if all_win else 0.0
            t.update({"settled": True,
                      "result": "yes" if all_win else "no",
                      "payout": round(payout, 4),
                      "pnl": round(payout - t["price"] * t["size"]
                                   - t["fees"], 4)})
            self.cash += payout
            settled.append(t)
        self._flush()
        return settled

    # ------------------------------------------------------- reporting
    def equity_curve(self) -> list[float]:
        curve, eq = [], self.start_cash
        for t in self.trades:
            if t["settled"]:
                eq += t["pnl"]
                curve.append(round(eq, 2))
        return curve

    def performance(self) -> dict:
        settled = [t for t in self.trades if t["settled"]]
        open_t = [t for t in self.trades if not t["settled"]]
        pnls = [t["pnl"] for t in settled]
        wins = [p for p in pnls if p > 0]
        # betting z-score: expected wins from entry prices vs observed
        exp_w = sum(t["price"] for t in settled)
        var_w = sum(t["price"] * (1 - t["price"]) for t in settled)
        z = ((len(wins) - exp_w) / var_w ** 0.5) if var_w > 0 else None
        total_in = sum(t["price"] * t["size"] + t["fees"] for t in settled)
        return {
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "start_cash": self.start_cash,
            "cash": round(self.cash, 2),
            "realized_pnl": round(sum(pnls), 2),
            "n_trades": len(self.trades),
            "n_settled": len(settled),
            "n_open": len(open_t),
            "hit_rate": round(len(wins) / len(settled), 3) if settled else None,
            "roi": round(sum(pnls) / total_in, 4) if total_in else None,
            "fees_paid": round(sum(t["fees"] for t in self.trades), 4),
            "z_vs_price_implied": round(z, 2) if z is not None else None,
            "equity_curve": self.equity_curve(),
            "note": "z_vs_price_implied: (observed wins - sum of entry "
                    "prices)/sqrt(sum p(1-p)); |z|>2 = result outside price "
                    "implied noise band",
        }

    def by_category(self) -> dict:
        settled = [t for t in self.trades if t["settled"]]
        out: dict[str, Any] = {"by_strategy": {}, "by_kind": {},
                               "by_topic": {}, "by_team": {}}
        for key, field_name in (("by_strategy", "strategy_id"),
                                ("by_kind", "kind"),
                                ("by_topic", "topic")):
            for t in settled:
                k = t.get(field_name) or "uncategorized"
                d = out[key].setdefault(k, {"n": 0, "pnl": 0.0, "wins": 0})
                d["n"] += 1
                d["pnl"] = round(d["pnl"] + t["pnl"], 2)
                d["wins"] += 1 if t["pnl"] > 0 else 0
        for t in settled:
            for team in t.get("teams") or []:
                d = out["by_team"].setdefault(team, {"n": 0, "pnl": 0.0})
                d["n"] += 1
                d["pnl"] = round(d["pnl"] + t["pnl"], 2)
        for d in out.values():
            for v in d.values():
                if isinstance(v, dict) and v["n"]:
                    v["hit_rate"] = round(v["wins"] / v["n"], 3) \
                        if "wins" in v else None
        return out

    def _flush(self) -> None:
        self.trades_path.parent.mkdir(parents=True, exist_ok=True)
        self.trades_path.write_text(json.dumps(self.trades, indent=1) + "\n")
        self.state_path.write_text(json.dumps(
            {"cash": self.cash, "start_cash": self.start_cash}, indent=2) + "\n")
