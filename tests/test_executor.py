"""Tests for the live-execution layer: H5/H6 signal gates, dedupe, fee gate,
trade categorization, luck z-scores, and pairwise rho (tools/execute_trades.py).

Run: python -m pytest tests/test_executor.py -q
"""
from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Guarded imports: the bare-CI runner (validate.yml) has no requests/cryptography;
# tests skip there and run fully where requirements are installed (tests.yml, local).
_IMPORT_ERROR = None
try:
    from tools.paper_trade import (  # noqa: E402
        fee_per_contract_cents,
        h5_signals,
        h6_signals,
        _open_tickers,
        _minutes_to_close,
    )
    from tools.execute_trades import (  # noqa: E402
        _strategy_stats,
        _per_team_luck,
        _pairwise_rho,
        _category_view,
        _topic_view,
        build_report,
        MIN_N_FOR_RHO,
    )
except Exception as exc:  # noqa: BLE001 — recorded, tests skip
    _IMPORT_ERROR = exc


def _needs_deps(fn):
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        if _IMPORT_ERROR is not None:
            raise unittest.SkipTest(f"deps unavailable on this runner: {_IMPORT_ERROR}")
        return fn(*a, **kw)
    return wrapper

H5_PREREG = json.load(open("strategies/prereg/H5_depth_imbalance.json"))
H6_PREREG = json.load(open("strategies/prereg/H6_jump_fade.json"))
PRUNES = {"H5": H5_PREREG, "H6": H6_PREREG}


def snap_market(**kw):
    m = {
        "ticker": "KXNBAGAME-26DEC16SACOKC-SAC",
        "status": "active",
        "result": "",
        "yes_bid": "0.50", "yes_ask": "0.52",
        "no_bid": "0.48", "no_ask": "0.50",
        "last_price": "0.51",
        "yes_bid_size": 120.0,   # = no_ask_size (complementary books)
        "yes_ask_size": 40.0,
        "no_ask_size": 120.0,
        "close_time": "2027-01-01T03:59:00Z",
    }
    m.update(kw)
    return m


# ------------------------------------------------------------- fee helper
@_needs_deps
def test_fee_per_contract():
    assert fee_per_contract_cents(0.5, 0.07) == 1.75          # 0.07*0.25*100
    assert fee_per_contract_cents(0.1, 0.07) == 0.63
    assert fee_per_contract_cents(1.0, 0.07) == 0.0


@_needs_deps
def test_minutes_to_close():
    assert _minutes_to_close("2030-01-01T00:00:00Z") > 60
    assert _minutes_to_close("2000-01-01T00:00:00Z") < 0
    assert _minutes_to_close("garbage") is None


# ------------------------------------------------------------------- H5
@_needs_deps
def test_h5_fires_on_deep_imbalance_with_value():
    # yes-bid depth 300 vs no-bid depth 100 => imb = 0.5, buy YES
    m = snap_market(no_ask_size=300.0, yes_ask_size=100.0,
                    yes_ask="0.50", last_price="0.50")
    sigs, diag = h5_signals({"markets": [m]}, PRUNES, [])
    assert diag["blocked_reasons"] == []
    assert len(sigs) == 1
    s = sigs[0]
    assert s["strategy"] == "H5" and s["side"] == "yes"
    assert s["ticker"] == "KXNBAGAME-26DEC16SACOKC-SAC"
    # model_raw = 0.5 + 0.15*0.5 = 0.575; anchored = 0.5*0.575+0.5*0.50 = 0.5375
    assert abs(s["detail"]["anchored"] - 0.5375) < 1e-6
    assert abs(s["edge_cents"] - 3.75) < 1e-6
    assert s["prereg_file"].endswith("H5_depth_imbalance.json")
    assert s["count"] == 5


@_needs_deps
def test_h5_skips_low_imbalance_and_thin_books():
    m1 = snap_market(no_ask_size=120.0, yes_ask_size=100.0)   # imb 0.09
    m2 = snap_market(no_ask_size=40.0, yes_ask_size=10.0,     # total 50 < 100
                     yes_ask="0.50", last_price="0.50")
    sigs, _ = h5_signals({"markets": [m1, m2]}, PRUNES, [])
    assert sigs == []


@_needs_deps
def test_h5_value_filter_blocks_unpriced_edge():
    # deep YES side but ask already above anchored model => no trade
    m = snap_market(no_ask_size=300.0, yes_ask_size=100.0,
                    yes_ask="0.60", last_price="0.60")
    sigs, _ = h5_signals({"markets": [m]}, PRUNES, [])
    assert sigs == []


@_needs_deps
def test_h5_dedupes_open_tickers_and_settled():
    m = snap_market(no_ask_size=300.0, yes_ask_size=100.0,
                    yes_ask="0.50", last_price="0.50")
    open_trades = [{"ticker": m["ticker"], "status": "open"}]
    assert h5_signals({"markets": [m]}, PRUNES, open_trades)[0] == []
    settled = [{"ticker": m["ticker"], "status": "settled", "pnl_cents": 10}]
    assert len(h5_signals({"markets": [m]}, PRUNES, settled)[0]) == 1
    m2 = dict(m, ticker="KXNBAGAME-26DEC16SACOKC-SAC", result="yes")
    assert h5_signals({"markets": [m2]}, PRUNES, [])[0] == []


@_needs_deps
def test_h5_requires_prereg():
    m = snap_market(no_ask_size=300.0, yes_ask_size=100.0)
    sigs, diag = h5_signals({"markets": [m]}, {}, [])
    assert sigs == [] and "prereg_H5_missing_or_tampered" in diag["blocked_reasons"]


# ------------------------------------------------------------------- H6
def _hist(ticker, p1, p2, gap_min=20):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    return [
        {"ticker": ticker, "price": p1, "quoted_at": (now - timedelta(minutes=gap_min)).strftime("%Y-%m-%dT%H:%M:%S")},
        {"ticker": ticker, "price": p2, "quoted_at": now.strftime("%Y-%m-%dT%H:%M:%S")},
    ]


@_needs_deps
def test_h6_fades_non_extreme_jump():
    t = "KXNBAGAME-26DEC16SACOKC-SAC"
    m = snap_market(yes_ask="0.40", no_ask="0.62", last_price="0.40",
                    yes_ask_size=80.0, no_ask_size=80.0)
    # price crashed 0.50 -> 0.40 (delta -0.10, in band) => fade: buy YES @ 0.40
    sigs, diag = h6_signals({"markets": [m]}, _hist(t, 0.50, 0.40), PRUNES, [])
    assert diag["blocked_reasons"] == []
    assert len(sigs) == 1
    s = sigs[0]
    assert s["side"] == "yes" and s["strategy"] == "H6"
    # fee at 0.40 = 0.07*0.24*100 = 1.68c; after-fee edge = 5 - 1.68 = 3.32
    assert abs(s["edge_cents"] - 3.32) < 0.01
    assert s["detail"]["delta"] == -0.10


@_needs_deps
def test_h6_up_jump_buys_no():
    t = "KXNBAGAME-26DEC16SACOKC-SAC"
    m = snap_market(yes_ask="0.58", no_ask="0.40", last_price="0.58",
                    yes_ask_size=80.0, no_ask_size=80.0)
    sigs, _ = h6_signals({"markets": [m]}, _hist(t, 0.45, 0.58), PRUNES, [])
    assert len(sigs) == 1 and sigs[0]["side"] == "no"


@_needs_deps
def test_h6_rejects_extreme_and_stale_and_small_moves():
    t = "KXNBAGAME-26DEC16SACOKC-SAC"
    m = snap_market(yes_ask="0.10", last_price="0.10",
                    yes_ask_size=80.0, no_ask_size=80.0)
    # extreme price (0.10) -> SK1's territory, H6 stays out
    assert h6_signals({"markets": [m]}, _hist(t, 0.25, 0.10), PRUNES, [])[0] == []
    # small move
    assert h6_signals({"markets": [snap_market()]}, _hist(t, 0.50, 0.45), PRUNES, [])[0] == []
    # stale history (older than 60 min)
    assert h6_signals({"markets": [snap_market()]}, _hist(t, 0.50, 0.40, gap_min=90), PRUNES, [])[0] == []


@_needs_deps
def test_h6_requires_prereg():
    t = "KXNBAGAME-26DEC16SACOKC-SAC"
    sigs, diag = h6_signals({"markets": [snap_market()]}, _hist(t, 0.5, 0.4), {}, [])
    assert sigs == [] and "prereg_H6_missing_or_tampered" in diag["blocked_reasons"]


@_needs_deps
def test_open_tickers_statuses():
    tr = [{"ticker": "A", "status": "open"}, {"ticker": "B", "status": "settled"},
          {"ticker": "C", "status": "order_placed"},
          {"ticker": "D", "status": "recorded_not_placed (auto_place off)"}]
    assert _open_tickers(tr) == {"A", "C", "D"}


@_needs_deps
def test_create_order_v2_mapping():
    """Legacy /portfolio/orders writes are 410 Gone; orders must use the V2
    single-book shape (side bid=buy YES / ask=sell YES, fixed-point strings)."""
    from kalshi.client import KalshiClient

    c = KalshiClient(api_key_id="test", base_url="https://example.invalid/trade-api/v2")
    captured = {}

    def fake_post(path, payload, **kw):
        captured["path"] = path
        captured["payload"] = payload
        return {"order": {}}, None

    c.post = fake_post
    c.create_order(ticker="T", action="buy", side="yes", count=5, price=51,
                   client_order_id="CID1")
    assert captured["path"] == "/portfolio/events/orders"
    p = captured["payload"]
    assert p["side"] == "bid" and p["price"] == "0.5100" and p["count"] == "5.00"
    assert p["client_order_id"] == "CID1" and p["time_in_force"] == "good_till_canceled"
    # buy NO @ 0.40 == sell YES @ 0.60
    c.create_order(ticker="T", action="buy", side="no", count=3, price=40)
    assert captured["payload"]["side"] == "ask" and captured["payload"]["price"] == "0.6000"
    # sell NO @ 0.30 == buy YES @ 0.70
    c.create_order(ticker="T", action="sell", side="no", count=3, price=30)
    assert captured["payload"]["side"] == "bid" and captured["payload"]["price"] == "0.7000"


# ------------------------------------------------------- execute_trades report
def _trade(pick, strat, ticker, side, price, count, result=None, pnl=None, cat="single"):
    t = {"pick_id": pick, "strategy": strat, "category": cat, "ticker": ticker,
         "side": side, "price_cents": price, "count": count}
    if result:
        t["settled_result"] = result
        t["pnl_cents"] = pnl
    return t


@_needs_deps
def test_strategy_stats_publish_gates():
    wins = [_trade(f"w{i}", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "yes", 50)
            for i in range(12)]
    stats = _strategy_stats(wins)
    st = stats["H5"]
    assert st["n_settled"] == 12 and st["win_rate"] == 1.0
    assert st["z_vs_break_even"] is None  # zero variance -> z undefined, not luck-cleared
    assert st["publishable"] is False and "z undefined" in st["publish_note"]
    mixed = wins[:6] + [_trade(f"l{i}", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "no", -50)
                        for i in range(6)]
    st2 = _strategy_stats(mixed)["H5"]
    assert st2["n_settled"] == 12 and st2["z_vs_break_even"] == 0.0
    assert st2["publishable"] is False and "luck" in st2["publish_note"]
    small = [_trade("x", "H6", "KXNBAGAME-26DEC16SACOKC-SAC", "no", 40, 1, "yes", -40)]
    st3 = _strategy_stats(small)["H6"]
    assert st3["publishable"] is False and "insufficient_n" in st3["publish_note"]


@_needs_deps
def test_per_team_luck_band():
    ts = [_trade(f"t{i}", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "yes", 100)
          for i in range(8)]
    luck = _per_team_luck(ts)
    assert luck["SAC"]["n_settled"] == 8 and luck["OKC"]["n_settled"] == 8
    assert luck["SAC"]["outside_noise_band"] is False  # z undefined (zero variance)
    mixed = ts[:4] + [_trade(f"m{i}", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "no", -50)
                      for i in range(4)]
    luck2 = _per_team_luck(mixed)
    assert luck2["SAC"]["z"] is not None and luck2["SAC"]["z"] > 0
    assert luck2["SAC"]["outside_noise_band"] is False


@_needs_deps
def test_pairwise_rho_insufficient_then_computed():
    # H5: 10 settled — wins on odd tickers, losses on even (variance present)
    trades = []
    for i in range(10):
        win = i % 2 == 1
        trades.append(_trade(f"a{i}", "H5", f"KXNBAGAME-26DEC1{i:02d}AAAA-BBB", "yes",
                             50, 1, "yes" if win else "no", 50 if win else -50))
    rho = _pairwise_rho(trades)
    assert "H5|H6" not in rho["pairs"]  # H6 has no trades
    for i in range(9):  # H6 at 9 settled => insufficient
        win = i % 2 == 1
        trades.append(_trade(f"b{i}", "H6", f"KXNBAGAME-26DEC1{i:02d}AAAA-BBB", "yes",
                             50, 1, "yes" if win else "no", 50 if win else -50))
    rho2 = _pairwise_rho(trades)
    assert rho2["pairs"]["H5|H6"]["rho"] is None
    assert "insufficient_data" in rho2["pairs"]["H5|H6"]["note"]
    # 10th H6 trade matches H5's outcome on that ticker => phi = 1.0
    trades.append(_trade("b9", "H6", "KXNBAGAME-26DEC19AAAA-BBB", "yes", 50, 1, "yes", 50))
    rho3 = _pairwise_rho(trades)
    assert rho3["pairs"]["H5|H6"]["rho"] == 1.0  # perfect co-movement on common tickers
    assert MIN_N_FOR_RHO == 10


@_needs_deps
def test_category_and_topic_views():
    ts = [_trade("a", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "yes", 50, cat="single"),
          _trade("b", "S3", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 1, "no", -50, cat="parlay"),
          _trade("c", "S4", "KXNBAPROP-26DEC16LBJPTS", "yes", 50, 1, cat="prop_combo")]
    cats = _category_view(ts)
    assert cats["single"]["pnl_cents"] == 50 and cats["parlay"]["pnl_cents"] == -50
    assert cats["prop_combo"]["n_trades"] == 1 and cats["prop_combo"]["n_settled"] == 0
    topics = _topic_view(ts)
    assert topics["KXNBAGAME"]["n_trades"] == 2 and topics["KXNBAPROP"]["n_trades"] == 1


@_needs_deps
def test_build_report_writes_perf(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs("data/paper", exist_ok=True)
    with open("data/paper/trades.json", "w") as fh:
        json.dump({"trades": [_trade("a", "H5", "KXNBAGAME-26DEC16SACOKC-SAC", "yes", 50, 2, "yes", 100)]}, fh)
    perf = build_report()
    assert os.path.exists("data/paper/performance.json")
    assert perf["n_trades"] == 1
    assert perf["by_strategy"]["H5"]["pnl_cents"] == 100
    assert perf["live_demo_account"]["authenticated"] is None
    assert any("DEMO" in f for f in perf["honesty_flags"])
