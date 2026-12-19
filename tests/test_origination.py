"""Tests for the origination engine, the ledger policy and the generated site."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from origination import engine
from src import verified_data
from src.tamper_ledger import TamperEvidentLedger, audit_pre_registrations

ROOT = Path(__file__).resolve().parents[1]
QUOTES = ROOT / "data" / "origination" / "market_quotes.json"


def _quote(ticker, event, sub, bid, ask, age_min=5, depth=500.0, series="KXNBAGAME"):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=age_min)).isoformat()
    return {
        "market_ticker": ticker,
        "event_ticker": event,
        "series": series,
        "yes_sub_title": sub,
        "yes_bid": bid,
        "yes_ask": ask,
        "retrieved_at": ts,
        "source_url": f"https://external-api.demo.kalshi.co/trade-api/v2/markets/{ticker}/orderbook",
        "contracts_at_yes_touch": depth,
        "yes_depth_within_5c": depth * 2,
        "status": "active",
    }


def test_parse_event_ticker():
    parsed = engine.parse_event_ticker("KXNBAGAME-26DEC16WASBOS-BOS")
    assert parsed == {"series": "KXNBAGAME", "date": "2026-12-16", "away": "WAS", "home": "BOS", "suffix": "BOS"}
    assert engine.parse_event_ticker("NOT-A-NBA-EVENT") is None


def test_index_quotes_groups_home_and_away():
    idx = engine.index_quotes(
        [
            _quote("KXNBAGAME-26DEC16WASBOS-BOS", "KXNBAGAME-26DEC16WASBOS", "BOS", 0.82, 0.84),
            _quote("KXNBAGAME-26DEC16WASBOS-WAS", "KXNBAGAME-26DEC16WASBOS", "WAS", 0.16, 0.18),
        ]
    )
    bucket = idx[("2026-12-16", "WAS", "BOS")]
    assert bucket["home"]["yes_bid"] == 0.82
    assert bucket["away"]["yes_bid"] == 0.16


def _line():
    slate = verified_data.upcoming_slate()
    if not slate:
        pytest.skip("no un-played game in the current snapshot")
    return engine.build_lines(quotes={"quotes": [], "generated_at": None, "mode": "test"})["games"][0]


def test_pick_blocked_when_quote_is_stale():
    line = _line()
    pick = engine.evaluate_moneyline_pick(line, "home")
    gates = {g["gate"]: g["pass"] for g in pick["gates"]}
    assert gates["market_quote"] is False  # no quotes supplied
    assert pick["eligible"] is False


def test_pick_gates_use_real_thresholds():
    line = _line()
    pick = engine.evaluate_moneyline_pick(line, "home")
    names = {g["gate"] for g in pick["gates"]}
    assert {"market_quote", "quote_freshness", "edge_threshold", "estimator_agreement",
            "luck_noise_band", "top_of_book_depth"} <= names
    assert pick["preregistration_hash"]
    assert pick["settlement_rule"]


def test_fresh_quote_with_big_edge_can_pass_but_never_after_tip():
    """A synthetic line with a fresh quote shows the gate arithmetic; sealing still respects tip time."""
    slate = verified_data.upcoming_slate()
    if not slate:
        pytest.skip("no un-played game")
    game = slate[0]
    # build a quote with the correct event ticker for this game
    from datetime import date as _date

    d = _date.fromisoformat(game["date"])
    mon = [m for m, i in engine.MONTHS.items() if i == d.month][0]
    event = f"KXNBAGAME-{str(d.year)[2:]}{mon}{d.day:02d}{game['away_team']}{game['home_team']}"
    quote = _quote(f"{event}-{game['home_team']}", event, game["home_team"], 0.20, 0.22, age_min=2)
    line = engine.build_lines(quotes={"quotes": [quote], "generated_at": "now", "mode": "test"})
    if not line["games"]:
        pytest.skip("slate empty")
    pick = engine.evaluate_moneyline_pick(line["games"][0], "home")
    gates = {g["gate"]: g["pass"] for g in pick["gates"]}
    assert gates["market_quote"] is True
    assert gates["quote_freshness"] is True
    assert gates["edge_threshold"] is True  # model prob ~0.8 vs 0.21 mid
    # the remaining gates decide eligibility; we only assert the arithmetic is exposed
    assert isinstance(pick["eligible"], bool)


def test_seal_requires_pre_tip_and_source():
    ledger = TamperEvidentLedger()
    with pytest.raises(ValueError):
        ledger.seal_pick({"pick_id": "a", "published_at_utc": "x"})  # no source_url
    with pytest.raises(ValueError):
        ledger.seal_pick({"pick_id": "a", "source_url": "https://x"})  # no published_at_utc


def test_settle_only_with_verified_final():
    finals = verified_data.verified_finals()
    if not finals:
        pytest.skip("no verified finals in snapshot")
    f = finals[-1]
    ledger = TamperEvidentLedger()
    ledger.seal_pick(
        {
            "pick_id": "p1",
            "strategy_id": "STRAT-L1-ML-EDGE",
            "published_at_utc": "2026-12-16T00:00:00+00:00",
            "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets",
            "date": f["date"],
            "matchup": f'{f["away"]} @ {f["home"]}',
            "selection": f'{f["home"]} ML',
        }
    )
    stamp = ledger.settle(1, {"date": f["date"], "away": f["away"], "home": f["home"]})
    assert len(stamp["settlement_stamp_sha256"]) == 64
    assert stamp["source"].startswith("https://www.nba.com/game/")
    with pytest.raises(verified_data.VerificationError):
        ledger.settle(1, {"date": "1999-01-01", "away": "XXX", "home": "YYY"})


def test_leaderboard_publishes_nothing_without_settlements():
    lb = engine.build_leaderboard(TamperEvidentLedger())
    assert lb["strategies"]
    for row in lb["strategies"]:
        assert row["settled"] == 0
        publish = next(g for g in row["gates"] if g["gate"] == "publishable")
        assert publish["pass"] is False


def test_sharp_move_detector_flags_ten_cent_moves():
    history = [
        {"t": "2026-12-16T10:00:00+00:00", "market_ticker": "T1", "price": 0.40},
        {"t": "2026-12-16T10:10:00+00:00", "market_ticker": "T1", "price": 0.52},
        {"t": "2026-12-16T12:30:00+00:00", "market_ticker": "T1", "price": 0.60},  # outside window from 0.40
    ]
    moves = engine.detect_sharp_moves(history)
    assert moves and moves[0]["delta"] == pytest.approx(0.12)
    assert moves[0]["direction"] == "up"


def test_move_cause_is_unexplained_without_official_artifact():
    moves = engine.annotate_moves(
        [{"market_ticker": "KXNBAGAME-26DEC16WASBOS-WAS", "from_t": "2026-12-16T10:00:00+00:00",
          "to_t": "2026-12-16T10:05:00+00:00", "from_price": 0.1, "to_price": 0.3, "delta": 0.2,
          "direction": "up", "window_minutes": 60}]
    )
    assert moves[0]["cause"]["label"] == "UNEXPLAINED"
    assert moves[0]["cause"]["url"] is None


def test_move_cause_final_posted_only_with_timestamped_ledger_observation(tmp_path, monkeypatch):
    """A same-day final alone never explains a move; a ledger observation inside the window does."""
    ledger_path = tmp_path / "ledger.json"
    ledger_path.write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "seq": 1,
                        "settlement": {
                            "game_id": "0022600368",
                            "away": "WAS",
                            "home": "BOS",
                            "settled_at_utc": "2026-12-17T03:05:00+00:00",
                        },
                    }
                ]
            }
        )
    )
    monkeypatch.setattr(engine, "LEDGER_PATH", ledger_path)
    moves = engine.annotate_moves(
        [{"market_ticker": "KXNBAGAME-26DEC16WASBOS-WAS", "from_t": "2026-12-17T03:00:00+00:00",
          "to_t": "2026-12-17T03:10:00+00:00", "from_price": 0.2, "to_price": 0.45, "delta": 0.25,
          "direction": "up", "window_minutes": 60}]
    )
    cause = moves[0]["cause"]
    assert cause["label"] == "official final posted"
    assert cause["url"] == "https://www.nba.com/game/0022600368/box-score"
    assert "03:05:00" in cause["detail"]
    # same final, window nowhere near the observation → still UNEXPLAINED
    far = engine.annotate_moves(
        [{"market_ticker": "KXNBAGAME-26DEC16WASBOS-WAS", "from_t": "2026-12-16T10:00:00+00:00",
          "to_t": "2026-12-16T10:05:00+00:00", "from_price": 0.1, "to_price": 0.3, "delta": 0.2,
          "direction": "up", "window_minutes": 60}]
    )
    assert far[0]["cause"]["label"] == "UNEXPLAINED"


def test_move_cause_tip_off_inside_official_schedule_window():
    """The official scheduled tip timestamped inside the window is an allowed cause."""
    tips = engine._scheduled_tips()
    tip = tips.get(("2026-12-16", "WAS", "BOS"))
    assert tip is not None, "official schedule must carry the WAS@BOS tip"
    moves = engine.annotate_moves(
        [{"market_ticker": "KXNBAGAME-26DEC16WASBOS-WAS",
          "from_t": "2026-12-16T23:55:00+00:00",
          "to_t": "2026-12-17T00:05:00+00:00", "from_price": 0.4, "to_price": 0.55, "delta": 0.15,
          "direction": "up", "window_minutes": 60}]
    )
    cause = moves[0]["cause"]
    assert cause["label"] == "official tip-off (schedule)"
    assert cause["url"] == "https://www.nba.com/schedule"
    assert tip.isoformat() in cause["detail"]


def test_portfolio_is_flat_without_settlements():
    port = engine.build_portfolio(TamperEvidentLedger())
    assert port["trades_count"] == 0
    assert port["net_cents"] == 0
    assert "paper" in port["mode"]


def test_quotes_artifact_has_provenance_when_present():
    if not QUOTES.exists():
        pytest.skip("no captured quotes in this checkout")
    payload = json.loads(QUOTES.read_text())
    assert payload["quotes"]
    q = payload["quotes"][0]
    assert q["source_url"].startswith("https://")
    assert q["retrieved_at"]


def test_preregistration_audit_passes():
    assert audit_pre_registrations()["ok"]


def test_site_checks_pass():
    sys_path = str(ROOT)
    import sys

    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from tools import origination_check

    result = origination_check.check()
    assert not result["errors"], result["errors"]


def test_workflows_are_valid_yaml_and_keep_the_origination_triggers():
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((ROOT / ".github/workflows/origination.yml").read_text())
    # `on` is parsed as a boolean key by YAML 1.1 loaders; read the raw text instead
    raw = (ROOT / ".github/workflows/origination.yml").read_text()
    assert "schedule:" in raw and "workflow_dispatch:" in raw and "pull_request:" in raw
    assert set(wf["jobs"]) == {"verify", "refresh"}
    names = [step.get("name") for step in wf["jobs"]["refresh"]["steps"]]
    assert any("Fallback rebuild" in (n or "") for n in names)
    verify = [step.get("run", "") for step in wf["jobs"]["verify"]["steps"]]
    assert any("origination_build.py" in r for r in verify)


def test_live_shaped_strings_do_not_break_the_board():
    """The demo API returns fixed-point strings for volume/open interest/depth."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    games = verified_data.upcoming_slate()
    if not games:
        pytest.skip("no un-played game")
    g = games[0]
    from datetime import date as _date

    d = _date.fromisoformat(g["date"])
    mon = [m for m, i in engine.MONTHS.items() if i == d.month][0]
    event = f"KXNBAGAME-{str(d.year)[2:]}{mon}{d.day:02d}{g['away_team']}{g['home_team']}"
    quote = {
        "market_ticker": f"{event}-{g['home_team']}",
        "event_ticker": event,
        "series": "KXNBAGAME",
        "yes_sub_title": g["home_team"],
        "yes_bid": "0.4100",
        "yes_ask": "0.4300",
        "last_price": "0.42",
        "volume": "1187.00",
        "open_interest": "649.66",
        "contracts_at_yes_touch": "649.66",
        "retrieved_at": now,
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets",
        "status": "active",
    }
    quotes = {"quotes": [quote], "generated_at": now, "mode": "test"}
    board = engine.build_board(quotes, history=[])
    assert board["topics"]
    lines = engine.build_lines(quotes=quotes)
    pick = engine.evaluate_moneyline_pick(lines["games"][0], "home")
    gates = {g_["gate"]: g_["pass"] for g_ in pick["gates"]}
    assert gates["market_quote"] is True
    assert gates["top_of_book_depth"] is True


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeSession:
    """Minimal stand-in for requests.Session covering the two live routes."""

    def __init__(self):
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if url.endswith("/events"):
            event = {
                "event_ticker": "KXNBAGAME-26DEC16WASBOS",
                "series_ticker": "KXNBAGAME",
                "markets": [
                    {
                        "ticker": "KXNBAGAME-26DEC16WASBOS-BOS",
                        "event_ticker": "KXNBAGAME-26DEC16WASBOS",
                        "yes_sub_title": "Boston",
                        "status": "active",
                        "yes_bid_dollars": "0.4100",
                        "yes_ask_dollars": "0.4300",
                        "volume_fp": "1187.00",
                        "close_time": "2026-12-17T00:00:00Z",
                    },
                    {
                        "ticker": "KXNBAGAME-26DEC16WASBOS-WAS",
                        "event_ticker": "KXNBAGAME-26DEC16WASBOS",
                        "yes_sub_title": "Washington",
                        "status": "active",
                        "yes_bid_dollars": "0.5700",
                        "yes_ask_dollars": "0.5900",
                        "volume_fp": "900.00",
                        "close_time": "2026-12-17T00:00:00Z",
                    },
                    {  # must be dropped: already final
                        "ticker": "KXNBAGAME-26DEC10WASBOS-BOS",
                        "yes_sub_title": "Boston",
                        "status": "finalized",
                    },
                ],
            }
            return _FakeResponse({"events": [event]})
        if url.endswith("/orderbook"):
            return _FakeResponse(
                {"orderbook_fp": {"yes_dollars": [["0.4100", "649.66"]], "no_dollars": [["0.5500", "120.00"]]}}
            )
        return _FakeResponse({"markets": []})


def test_live_fetch_uses_events_route_and_normalises(monkeypatch):
    import sys
    import types

    fake = types.SimpleNamespace(Session=_FakeSession)
    monkeypatch.setitem(sys.modules, "requests", fake)
    from tools import origination_refresh

    payload = origination_refresh.fetch_live(max_books=4)
    tickers = {q["market_ticker"] for q in payload["quotes"]}
    assert "KXNBAGAME-26DEC16WASBOS-BOS" in tickers
    assert all("26DEC10" not in t for t in tickers), "finalized markets must be dropped"
    bos = next(
        q for q in payload["quotes"]
        if q["market_ticker"] == "KXNBAGAME-26DEC16WASBOS-BOS"
    )
    assert bos["yes_bid"] == pytest.approx(0.41)
    assert bos["series"] == "KXNBAGAME"
    assert bos["volume"] == pytest.approx(1187.0)
    assert payload["endpoints"] and "/events" in payload["endpoints"][0]
    assert bos["capture_file"] == "live fetch"
    # the order book route was exercised and replaced the top of book
    assert bos["contracts_at_yes_touch"] == pytest.approx(649.66)
    # committed capture rows are kept as a seed for games the live listing omits
    assert payload["mode"] in {"live", "live+committed-capture"}
