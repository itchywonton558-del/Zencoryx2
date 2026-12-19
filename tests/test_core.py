"""End-to-end and unit tests. Run: .venv/bin/python -m pytest tests/ -q"""
import json
import math
import sys
from pathlib import Path

try:
    import pytest
except ImportError:  # validate.yml runs unittest with no pytest installed;
    pytest = None    # these tests are pytest-style and never run there


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


# ---------------------------------------------------------------- kalshi
def test_ed25519_signing_roundtrip():
    # throwaway key generated in-test; real credentials never enter the repo
    from cryptography.hazmat.primitives.asymmetric.ed25519 import \
        Ed25519PrivateKey
    from zencoryx.kalshi.auth import auth_headers, sign_request
    key = Ed25519PrivateKey.generate()
    ts = "2026-12-16T00:00:00Z"
    sig = sign_request(key, ts, "GET", "/markets?limit=1", "")
    h = auth_headers("kid", key, "GET", "/markets?limit=1", "", ts=ts)
    assert h["KALSHI-ACCESS-SIGNATURE"] == sig
    assert h["KALSHI-ACCESS-TIMESTAMP"] == ts
    assert len(sig) > 60  # base64 of 64-byte ed25519 sig


def test_sim_feed_is_labeled_and_deterministic():
    from zencoryx.kalshi.sim_feed import SimFeed
    a, b = SimFeed(seed=42), SimFeed(seed=42)
    ma = a.get_markets()["markets"]
    mb = b.get_markets()["markets"]
    assert ma and all(m.get("simulated") for m in ma)
    assert [m["ticker"] for m in ma] == [m["ticker"] for m in mb]


def test_sharp_move_detector_threshold():
    from zencoryx.kalshi.sim_feed import SimFeed
    f = SimFeed()
    moves = f.sharp_moves(threshold_cents=10)
    assert moves, "sim feed must contain >= $0.10 jumps for the detector"
    assert all(abs(m["delta"]) >= 0.10 - 1e-9 for m in moves)
    assert all(m["cause_status"].startswith("UNVERIFIED") for m in moves)


# ---------------------------------------------------------- provenance
def test_offline_collectors_fail_gates_honestly(tmp_path):
    pytest.importorskip("requests")  # CI minimal step has no network deps
    from zencoryx.nba.collectors import NbaCollector
    from zencoryx.nba.provenance import evaluate_gates
    c = NbaCollector(store_dir=tmp_path)
    # force failure: unreachable host
    c.session.get = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
    c.collect_schedule()
    rep = evaluate_gates(c.records)
    assert rep["passed"] is False
    assert rep["failures"][0]["source"].startswith("https://")


def test_freshness_gate_stale_payload():
    import datetime as dt
    from zencoryx.nba.provenance import evaluate_gates, make_record
    old = {"retrieved_at": (dt.datetime.now(dt.timezone.utc) -
                            dt.timedelta(hours=48)).isoformat(), "x": 1}
    rec = make_record("standings", old, dt.datetime.now(dt.timezone.utc))
    assert rec.passed is False and rec.status == "stale"
    rep = evaluate_gates([rec])
    assert rep["passed"] is False


# --------------------------------------------------------------- model
def test_hca_pinned_to_measured_rate():
    from zencoryx.model.estimators import measured_home_elo_advantage
    h = measured_home_elo_advantage(0.585)
    # invert: at equal ratings P(home) must return the measured rate
    p = 1 / (1 + 10 ** (-h / 400))
    assert abs(p - 0.585) < 1e-9
    with pytest.raises(ValueError):
        measured_home_elo_advantage(1.5)


def test_disagreement_is_headline():
    from zencoryx.model.combine import blend_estimators
    out = blend_estimators(0.7, 0.4, None, None)
    assert out["disagreement"] == pytest.approx(0.3)
    assert "disagreement" in out["headline"]
    # single estimator must refuse to publish
    out2 = blend_estimators(0.7, None, None, None)
    assert out2["disagreement"] is None
    assert "NOT publishable" in out2["headline"]


def test_market_anchor_weight_by_log_loss():
    from zencoryx.model.combine import market_anchor
    # model has HALF the market's loss -> w_model = L_mkt/(L_model+L_mkt)=2/3
    a = market_anchor(0.6, 0.55, 0.2, 0.4)
    assert a["w_model"] == pytest.approx(2 / 3, abs=1e-9)
    # unmeasured losses -> refuses to compute
    b = market_anchor(0.6, 0.55, None, None)
    assert b["p_anchored"] is None


def test_luck_zscore_band():
    from zencoryx.model.luck import team_z_scores, teams_outside_band
    # team A wins 10/10 games where model said 0.5 -> z huge
    games = [{"home": "A", "visitor": "B", "p_home_blend": 0.5,
              "home_won": True} for _ in range(10)]
    z = team_z_scores(games)
    assert z["A"]["z"] > 2
    assert "A" in teams_outside_band(z)


def test_minutes_redistribution_conserves_most_share():
    from zencoryx.model.minutes import minutes_shares, redistribute_on_out
    sh = minutes_shares({f"p{i}": 40 - i for i in range(10)})
    assert len(sh) == 8
    red = redistribute_on_out(sh, ["p0"])
    assert "p0" not in red["new_shares"]
    assert red["freed_share"] > 0
    # lost share = freed * (1 - efficiency) [values rounded to 4dp]
    assert red["lost_share"] == pytest.approx(red["freed_share"] * 0.15,
                                              abs=1e-3)


# ---------------------------------------------------------- strategies
def test_prereg_freeze_and_tamper_detection(tmp_path):
    from zencoryx.strategies.registry import StrategySpec, freeze, verify
    spec = StrategySpec(id="t1", name="n", signal="s",
                        thresholds={"x": 1}, universe={},
                        settlement_rule="r")
    rec = freeze(spec, tmp_path)
    assert verify("t1", tmp_path)["ok"] is True
    # same content -> idempotent
    freeze(spec, tmp_path)
    assert verify("t1", tmp_path)["ok"] is True
    # mutated content -> tamper raised
    spec2 = StrategySpec(id="t1", name="n", signal="s",
                         thresholds={"x": 2}, universe={},
                         settlement_rule="r")
    with pytest.raises(RuntimeError, match="TAMPER"):
        freeze(spec2, tmp_path)


def test_phi_and_parlay_rho_price():
    from zencoryx.strategies.correlation import (phi_correlation,
                                                 parlay_prices,
                                                 parlay_report)
    y1 = [1, 1, 0, 0, 1, 1, 0, 0] * 5
    y2 = [1, 1, 0, 0, 1, 1, 0, 0] * 5
    assert phi_correlation(y1, y2) == pytest.approx(1.0)
    assert phi_correlation(y1, [1 - y for y in y2]) == pytest.approx(-1.0)
    # positive rho -> parlay price above naive product
    p = parlay_prices(0.6, 0.55, 0.5)
    assert p > 0.6 * 0.55
    # rho=None -> refuses to price
    rep = parlay_report(0.6, 0.55, None)
    assert rep["rho_price"] is None and "NOT priced" in rep["note"]


def test_rho_requires_joint_history(tmp_path):
    from zencoryx.kalshi.sim_feed import SimFeed
    from zencoryx.strategies.correlation import measured_rho
    f = SimFeed()
    rho, n, note = measured_rho(f, "moneyline", "moneyline")
    assert rho is None  # identical kinds refused
    rho2, n2, _ = measured_rho(f, "moneyline", "spread")
    assert rho2 is not None and n2 >= 30


# --------------------------------------------------------------- gates
def _mk_trades(n, mean_pnl, seed=0):
    import random
    rng = random.Random(seed)
    return [{"pnl": mean_pnl + rng.gauss(0, 1.0), "edge": 0.08,
             "teams": ["AAA"]} for _ in range(n)]


def test_gates_pass_clearly_profitable():
    from zencoryx.strategies.gates import evaluate
    trades = _mk_trades(80, 0.6)
    z = {"AAA": {"outside_noise_band": False, "z": 0.1}}
    rep = evaluate(trades, prereg_ok=True, fees_included=True, z_table=z,
                   params={"min_n": 30})
    assert rep["passed"] is True, rep["gates"]


def test_gates_fail_unprofitable_and_luck_reliant():
    from zencoryx.strategies.gates import evaluate
    trades = _mk_trades(80, -0.6)
    z = {"AAA": {"outside_noise_band": False, "z": 0.1}}
    rep = evaluate(trades, prereg_ok=True, fees_included=True, z_table=z,
                   params={"min_n": 30})
    assert rep["passed"] is False
    # luck-reliant strategy must fail even when profitable
    good = _mk_trades(80, 0.6)
    z_bad = {"AAA": {"outside_noise_band": True, "z": 3.2}}
    rep2 = evaluate(good, prereg_ok=True, fees_included=True, z_table=z_bad,
                    params={"min_n": 30})
    assert rep2["passed"] is False
    g6 = next(g for g in rep2["gates"] if g["id"] == "G6")
    assert g6["passed"] is False
    # broken prereg must fail
    rep3 = evaluate(good, prereg_ok=False, fees_included=True, z_table=z,
                    params={"min_n": 30})
    assert rep3["passed"] is False


# -------------------------------------------------------------- ledger
def test_ledger_chain_and_tamper(tmp_path):
    from zencoryx.ledger.chain import Ledger
    led = Ledger(tmp_path / "c.jsonl", tmp_path / "p.json")
    led.publish_pick({"id": "x1", "ticker": "A", "side": "yes"})
    led.publish_pick({"id": "x2", "ticker": "B", "side": "no"})
    led.settle_pick("x1", {"result": "yes"})
    assert led.verify()["ok"] is True
    # tamper with a stored pick
    led.entries[0]["pick"]["ticker"] = "HACKED"
    assert led.verify()["ok"] is False
    assert any("TAMPERED" in p for p in led.verify()["problems"])


# ---------------------------------------------------- paper portfolio
def test_paper_portfolio_buy_and_settle(tmp_path):
    from zencoryx.strategies.registry import Signal
    from zencoryx.trading.paper import PaperPortfolio
    from zencoryx.kalshi.sim_feed import SimFeed
    feed = SimFeed()
    pf = PaperPortfolio(start_cash=1000.0, trades_path=tmp_path / "t.json",
                        state_path=tmp_path / "s.json")
    ms = feed.get_markets(status="active")["markets"]
    s = Signal(strategy_id="t", ticker=ms[0]["ticker"], side="yes",
               price=0.5, size=10, teams=["AAA"], topic="T")
    t = pf.buy(s, feed, mode="simulated")
    assert t is not None and pf.cash < 1000
    settled = pf.settle(ms[0]["ticker"], "yes")
    assert len(settled) == 1
    tr = settled[0]
    assert tr["pnl"] == pytest.approx(10 - tr["price"] * 10 - tr["fees"],
                                      abs=1e-6)
    perf = pf.performance()
    assert perf["n_settled"] == 1
    cats = pf.by_category()
    assert "t" in cats["by_strategy"]


# ------------------------------------------------------------ backtest
def test_backtest_full_report():
    from zencoryx.backtest.engine import run_backtest
    p = ROOT / "data" / "runs" / "backtests" / "latest.json"
    backup = p.read_bytes() if p.is_file() else None
    try:
        out = run_backtest()
        assert out["mode"] == "simulated"
        assert out["n_events_evaluated"] >= 100
        ids = set(out["strategies"])
        assert ids == {"value_side", "fade_heavy_favorite", "disagreement_scout",
                       "rho_aware_parlay", "injury_rotation_prop"}
        for rep in out["strategies"].values():
            assert rep["gates"], "every strategy must run all gates"
            assert rep["critique"], "every strategy must be critiqued"
            assert rep["prereg_sha256"]
        # the flagship strategy must demonstrate a full pass end-to-end
        assert out["strategies"]["value_side"]["passed"] is True
        # strategies without enough evidence must NOT pass
        assert out["strategies"]["injury_rotation_prop"]["passed"] is False
        # simulated disclaimer always present
        assert "SIMULATED" in out["disclaimer"]
    finally:
        # keep the working tree byte-identical to the commit
        if backup is not None:
            p.write_bytes(backup)


def test_backtest_report_written_and_json_serializable():
    from zencoryx.backtest.engine import run_backtest
    p = ROOT / "data" / "runs" / "backtests" / "latest.json"
    backup = p.read_bytes() if p.is_file() else None
    try:
        run_backtest()
        assert p.exists()
        json.loads(p.read_text())  # must be valid JSON
    finally:
        # keep the working tree byte-identical to the commit
        if backup is not None:
            p.write_bytes(backup)


# ------------------------------------------------------- market matching
def test_market_match_expands_and_never_guesses():
    from zencoryx.kalshi.sim_feed import SimFeed
    from zencoryx.market_match import NAME_TO_TRI, attach, classify_kind
    f = SimFeed()
    rows = []
    for ev in f.get_events(limit=40)["events"]:
        if " at " not in ev["title"]:
            continue
        away, home = ev["title"].split(" at ")
        h, a = NAME_TO_TRI.get(home), NAME_TO_TRI.get(away)
        if h and a:
            rows.append({"home": h, "visitor": a, "p_blend": 0.55,
                         "disagreement": 0.03, "game_id": ev["event_ticker"]})
    out = attach(rows, f)
    log = out[0]["match_log"]
    assert log["attached"] >= 1, log
    matched = [r for r in out if r.get("market_ticker")]
    assert matched and all(r.get("kind") for r in matched)
    # unmatched games keep a flagged row instead of being dropped or guessed
    assert any("not tradeable" in " ".join(r.get("notes", []))
               for r in out if not r.get("market_ticker"))
    # kind classification
    assert classify_kind("Warriors -3.5") == "spread"
    assert classify_kind("Over 220.5") == "total"
    assert classify_kind("Celtics Moneyline") == "moneyline"
    assert classify_kind("Random Thing") is None
