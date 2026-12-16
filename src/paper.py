"""Paper-trading simulator + game-flow analysis.

Simulated fills use the quoted Kalshi price at decision time + verified taker
fee. Every simulated trade records strategy_id, category (single/parlay/prop),
model prob, market prob, disagreement, and the settlement rule — so portfolio
results can be categorised and strategies ranked. Settlement happens ONLY from
official verified finals (see ledger).
"""
from __future__ import annotations
import math
from .market import kalshi_taker_fee, copula_joint
from .util import now_iso

class PaperBook:
    def __init__(self, starting_balance=1000.0):
        self.balance = starting_balance; self.trades = []

    def maybe_trade(self, signal, market_quote, bankroll_frac_cap=0.02):
        """signal: {strategy_id, category, model_prob, side_prob...}
        market_quote: {ticker, price (yes ask in $), depth_contracts}
        Trade only if edge after fees > 0 and size within caps. Returns trade|None+reason."""
        p_model = signal["model_prob"]; price = market_quote["price"]
        if price <= 0 or price >= 1: return {"traded": False, "reason": "invalid price"}
        max_contracts = int(market_quote.get("depth_contracts", 0))
        # Kelly-lite capped: risk at most bankroll_frac_cap of balance
        risk_budget = self.balance * bankroll_frac_cap
        contracts = int(risk_budget // price) if price > 0 else 0
        contracts = min(contracts, max_contracts)
        if contracts < 1: return {"traded": False, "reason": "size below 1 contract after caps/depth"}
        fee = kalshi_taker_fee(contracts, price, market_quote.get("fee_multiplier", 1.0))
        cost = contracts*price + fee
        ev = contracts * (p_model*(1-price) - (1-p_model)*price) - fee
        if ev <= 0: return {"traded": False, "reason": f"non-positive EV after fees ({ev:.2f})"}
        self.balance -= cost
        trade = {"traded_at": now_iso(), "status": "open", "contracts": contracts,
                 "price": price, "fee": round(fee, 4), "cost": round(cost, 4),
                 "model_prob": p_model, "ev_at_entry": round(ev, 2), **signal,
                 "ticker": market_quote["ticker"]}
        self.trades.append(trade)
        return {"traded": True, "trade": trade}

    def settle(self, trade, outcome_yes: bool):
        payout = trade["contracts"] * 1.0 if outcome_yes else 0.0
        pnl = payout - trade["cost"]
        self.balance += payout
        trade.update({"status": "settled", "outcome_yes": outcome_yes,
                      "payout": payout, "pnl": round(pnl, 2), "settled_at": now_iso()})
        return trade

    def summary(self):
        settled = [t for t in self.trades if t["status"] == "settled"]
        by_strategy, by_category = {}, {}
        for t in settled:
            for bucket, key in ((by_strategy, t.get("strategy_id")), (by_category, t.get("category"))):
                b = bucket.setdefault(key, {"trades": 0, "pnl": 0.0, "wins": 0})
                b["trades"] += 1; b["pnl"] += t["pnl"]; b["wins"] += 1 if t["outcome_yes"] else 0
        equity, peak, maxdd = self.balance, self.balance, 0.0
        # reconstruct rough equity path from settled pnls in order
        eq = self.balance - sum(t["pnl"] for t in settled)
        path = [eq]
        for t in settled:
            eq += t["pnl"]; path.append(eq); peak = max(peak, eq); maxdd = max(maxdd, peak-eq)
        return {"balance": round(self.balance, 2), "open": len(self.trades)-len(settled),
                "settled": len(settled), "by_strategy": by_strategy, "by_category": by_category,
                "equity_path": [round(x, 2) for x in path], "max_drawdown": round(maxdd, 2)}

def game_flow(margin_exp, total_exp, home_edge, rest_home, rest_away, injuries_home, injuries_away):
    """Narrative game-flow flags from model inputs only (no invented play-by-play)."""
    flags = []
    if abs(margin_exp) < 3: flags.append("coin-flip spread: late-game fouling/FT variance dominates; spreads are fragile")
    if total_exp and total_exp > 235: flags.append("high-total environment: pace-up both ends; bench depth matters")
    if total_exp and total_exp < 210: flags.append("low-total environment: half-court execution & TO margin dominate")
    if rest_home is not None and rest_away is not None:
        if rest_home >= 2 and rest_away == 0: flags.append("rest edge: home rested, away on back-to-back")
        if rest_away >= 2 and rest_home == 0: flags.append("rest edge: away rested, home on back-to-back")
    if injuries_home: flags.append(f"home availability risk: {len(injuries_home)} player(s) flagged out/questionable — see Injuries page redistribution")
    if injuries_away: flags.append(f"away availability risk: {len(injuries_away)} player(s) flagged — see Injuries page redistribution")
    return flags
