"""Kalshi Simulated Paper-Trading and Depth Execution Engine."""
from __future__ import annotations
import math
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DEFAULT_KEY_ID = "6a77cab2-a10a-41ff-a364-14c9a32fee8d"

class KalshiSimulationEngine:
    """Realistic paper and simulated trading engine for Kalshi NBA markets."""
    def __init__(self, initial_cash: float = 10000.0):
        self.cash_balance = initial_cash
        self.initial_cash = initial_cash
        self.positions: Dict[str, Dict[str, Any]] = {}
        self.trades: List[Dict[str, Any]] = []
        self.order_books: Dict[str, Dict[str, Any]] = {}
        self.price_histories: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        self.price_jump_events: List[Dict[str, Any]] = []
        self.initialize_market_universe()

    def initialize_market_universe(self):
        markets = [
            {
                "ticker": "KXNBAGAME-26DEC16-BOSCLE-BOS",
                "title": "Boston Celtics win vs Cleveland Cavaliers",
                "category": "NBA Game Lines",
                "strategy_type": "MODEL_SPREAD",
                "event_id": "0022600412",
                "status": "active",
                "current_price": 0.63,
                "bids": [[0.62, 450], [0.61, 800], [0.60, 1200]],
                "asks": [[0.63, 520], [0.64, 910], [0.65, 1400]],
                "settlement_source": "https://www.nba.com/game/cle-vs-bos-0022600412",
                "rule": "Resolves to YES if Boston Celtics win final game, NO if Cleveland wins.",
                "kalshi_doc": "https://docs.kalshi.com/"
            },
            {
                "ticker": "KXNBATOT-26DEC16-BOSCLE-O229",
                "title": "Total Points Over 228.5 (BOS vs CLE)",
                "category": "NBA Totals",
                "strategy_type": "PACE_EFFICIENCY_TOTAL",
                "event_id": "0022600412",
                "status": "active",
                "current_price": 0.54,
                "bids": [[0.53, 310], [0.52, 600]],
                "asks": [[0.54, 400], [0.55, 750]],
                "settlement_source": "https://www.nba.com/game/cle-vs-bos-0022600412",
                "rule": "Resolves to YES if combined final points >= 229, NO otherwise.",
                "kalshi_doc": "https://docs.kalshi.com/"
            }
        ]
        for m in markets:
            t = m["ticker"]
            self.order_books[t] = m

    def execute_simulated_trade(
        self,
        strategy_id: str,
        strategy_type: str,
        ticker: str,
        action: str,
        contracts: int,
        limit_price: float,
        model_prob: float,
        rationale: str
    ) -> Dict[str, Any]:
        if ticker not in self.order_books:
            self.order_books[ticker] = {
                "ticker": ticker,
                "title": ticker,
                "asks": [[limit_price, contracts * 2]],
                "settlement_source": "https://docs.kalshi.com/"
            }

        book = self.order_books[ticker]
        current_ask = book["asks"][0][0] if book.get("asks") else limit_price
        exec_price = min(limit_price, current_ask)
        fee_per_contract = 0.01
        total_contract_cost = contracts * exec_price
        total_fees = contracts * fee_per_contract
        total_cost = round(total_contract_cost + total_fees, 2)

        if total_cost > self.cash_balance:
            return {"status": "REJECTED", "reason": "Insufficient cash balance"}

        self.cash_balance = round(self.cash_balance - total_cost, 2)
        trade_id = f"TRD-{len(self.trades) + 1:04d}"
        trade_record = {
            "trade_id": trade_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "strategy_id": strategy_id,
            "strategy_type": strategy_type,
            "ticker": ticker,
            "title": book.get("title", ticker),
            "action": action,
            "contracts": contracts,
            "exec_price": exec_price,
            "fees": total_fees,
            "total_cost": total_cost,
            "model_prob": model_prob,
            "market_prob": exec_price,
            "edge_pct": round((model_prob - exec_price) * 100, 2),
            "rationale": rationale,
            "status": "OPEN",
            "source": book.get("settlement_source", "https://docs.kalshi.com/")
        }
        self.trades.append(trade_record)
        if ticker not in self.positions:
            self.positions[ticker] = {
                "ticker": ticker,
                "title": book.get("title", ticker),
                "strategy_type": strategy_type,
                "action": action,
                "contracts": 0,
                "avg_price": 0.0,
                "total_invested": 0.0,
                "current_price": exec_price,
                "status": "OPEN",
                "source": book.get("settlement_source", "https://docs.kalshi.com/")
            }
        pos = self.positions[ticker]
        new_total_inv = pos["total_invested"] + total_contract_cost
        pos["contracts"] += contracts
        pos["avg_price"] = round(new_total_inv / pos["contracts"], 3)
        pos["total_invested"] = round(new_total_inv, 2)
        return {"status": "FILLED", "trade": trade_record}

    def settle_contract(self, ticker: str, outcome_yes: bool, official_source: str) -> Dict[str, Any]:
        if ticker not in self.positions:
            return {"status": "NO_POSITION"}
        pos = self.positions[ticker]
        if pos["status"] == "SETTLED":
            return {"status": "ALREADY_SETTLED"}
        payout_per_contract = 1.00 if outcome_yes else 0.00
        gross_payout = pos["contracts"] * payout_per_contract
        net_pnl = round(gross_payout - pos["total_invested"], 2)
        self.cash_balance = round(self.cash_balance + gross_payout, 2)
        pos["status"] = "SETTLED"
        pos["resolution"] = "YES" if outcome_yes else "NO"
        pos["gross_payout"] = gross_payout
        pos["net_pnl"] = net_pnl
        pos["settlement_source"] = official_source
        pos["settled_at"] = datetime.now(timezone.utc).isoformat()
        for t in self.trades:
            if t["ticker"] == ticker:
                t["status"] = "SETTLED"
                t["resolution"] = pos["resolution"]
                t["pnl"] = net_pnl
        return {"status": "SETTLED", "ticker": ticker, "pnl": net_pnl}

    def get_portfolio_summary(self) -> Dict[str, Any]:
        open_positions_val = sum(pos["contracts"] * pos["current_price"] for pos in self.positions.values() if pos["status"] == "OPEN")
        total_portfolio_value = round(self.cash_balance + open_positions_val, 2)
        total_pnl = round(total_portfolio_value - self.initial_cash, 2)
        total_return_pct = round((total_pnl / self.initial_cash) * 100.0, 2)
        return {
            "initial_cash": self.initial_cash,
            "cash_balance": self.cash_balance,
            "open_positions_value": round(open_positions_val, 2),
            "total_portfolio_value": total_portfolio_value,
            "total_pnl": total_pnl,
            "total_return_pct": total_return_pct,
            "total_trades": len(self.trades),
            "open_positions_count": sum(1 for p in self.positions.values() if p["status"] == "OPEN"),
            "source": "https://docs.kalshi.com/"
        }
