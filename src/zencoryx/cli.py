"""Command-line entry point.

  python -m zencoryx e2e        # collect -> freeze -> predict -> signals ->
                                # trade -> settle -> backtest -> report -> verify
  python -m zencoryx collect    # official NBA feeds + provenance gates
  python -m zencoryx freeze     # freeze strategy pre-registrations
  python -m zencoryx predict    # build predictions (official if data present,
                                #     otherwise SIMULATED — labeled)
  python -m zencoryx signals    # generate signals + publish pick hashes
  python -m zencoryx trade      # paper-trade signals (demo API or simulated)
  python -m zencoryx settle     # settle resolved markets into the portfolio
  python -m zencoryx backtest   # walk-forward backtest + gates + critique
  python -m zencoryx report     # performance + categorization report
  python -m zencoryx verify     # verify ledger chain + prereg hashes
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zencoryx.config import DATA_DIR, write_default_config  # noqa: E402
from zencoryx.kalshi.client import KalshiClient, KalshiOffline  # noqa: E402
from zencoryx.kalshi.sim_feed import SimFeed  # noqa: E402


def get_feed():
    """Live Kalshi demo feed (adapter exposing the SimFeed interface) when
    reachable, else SIMULATED (labeled). The raw client is never handed to
    consumers — pipeline/matcher/backtest/settle all expect feed methods."""
    from zencoryx.kalshi.official_feed import OfficialFeed
    c = KalshiClient()
    try:
        c.get_markets(limit=1)
        return OfficialFeed(c), "live-demo"
    except KalshiOffline:
        return SimFeed(), "simulated"


def _save(name: str, obj) -> Path:
    p = DATA_DIR / "runs" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, default=str) + "\n")
    return p


def cmd_collect(_args) -> int:
    from zencoryx.nba.collectors import NbaCollector
    from zencoryx.nba.provenance import evaluate_gates, save_manifest
    c = NbaCollector()
    out = c.collect_all()
    report = evaluate_gates(c.records)
    save_manifest(report, DATA_DIR / "provenance" / "latest_manifest.json")
    print(f"feeds ok: {sum(1 for r in c.records if r.passed)}/{len(c.records)}; "
          f"pick-gate passed: {report['passed']}")
    for f in report["failures"]:
        print(f"  FAIL {f['feed']}: {f['reason'][:100]}")
        print(f"       source: {f['source']}")
    _save("collect_summary.json", {"gates": report, "n_records":
                                   len(out["records"])})
    return 0 if report["passed"] else 2


def cmd_freeze(_args) -> int:
    from zencoryx.strategies.registry import freeze_all
    recs = freeze_all()
    for r in recs:
        print(f"frozen {r['spec']['id']}: {r['sha256'][:16]}…")
    return 0


def _attach_official(pred: dict, feed) -> dict:
    """Official game rows need Kalshi markets attached before trading."""
    if str(pred.get("mode", "")).startswith("official") and pred.get("rows"):
        from zencoryx.market_match import attach
        pred["rows"] = attach(pred["rows"], feed)
        log = pred["rows"][0].get("match_log") if pred["rows"] else {}
        print(f"market match: attached={log.get('attached')} "
              f"skipped={len(log.get('skipped', []))} "
              f"flipped={log.get('flipped')}")
        for s in (log or {}).get("skipped", [])[:5]:
            print(f"  skip {s.get('ticker')}: {s.get('why')}")
    return pred


def cmd_predict(_args) -> int:
    from zencoryx.model.pipeline import build
    feed, mode = get_feed()
    pred = _attach_official(build(feed), feed)
    p = _save("predictions.json", pred)
    print(f"mode={pred['mode']} feed={mode} rows={len(pred['rows'])} "
          f"-> {p}")
    return 0


def cmd_signals(_args) -> int:
    from zencoryx.ledger.chain import Ledger
    from zencoryx.model.pipeline import build
    from zencoryx.strategies.generate import generate
    from zencoryx.strategies.registry import default_specs, freeze_all, verify
    freeze_all()
    feed, mode = get_feed()
    pred = _attach_official(build(feed), feed)
    ledger = Ledger()
    all_out = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "feed": mode, "strategies": {}}
    for spec in default_specs():
        if not verify(spec.id)["ok"]:
            print(f"  {spec.id}: PREREG INVALID — no signals")
            continue
        sigs, notes = generate(spec, pred["rows"], feed, None)
        entries = []
        for s in sigs:
            d = s.to_dict()
            d["id"] = f"{spec.id}:{s.ticker}:{s.side}"
            d["tip_time"] = (feed.get_event(s.game_id).get("close_time")
                             if hasattr(feed, "get_event") and s.game_id
                             else None)
            try:
                ent = ledger.publish_pick(d)
                d["ledger_hash"] = ent["hash"]
            except Exception as e:  # noqa: BLE001
                d["ledger_error"] = str(e)
            entries.append(d)
        all_out["strategies"][spec.id] = {"notes": notes, "signals": entries}
        print(f"  {spec.id}: {len(entries)} signals "
              f"(skipped {notes.get('skipped', 0)})")
    _save("signals.json", all_out)
    print("pick hashes published to data/ledger/published_hashes.json")
    return 0


def cmd_trade(_args) -> int:
    from zencoryx.strategies.registry import Signal
    from zencoryx.trading.paper import PaperPortfolio
    sig_file = DATA_DIR / "runs" / "signals.json"
    if not sig_file.exists():
        print("run `signals` first"); return 1
    feed, mode = get_feed()
    live = (mode == "live-demo" and getattr(feed, "authenticated", False))
    pf = PaperPortfolio()
    n = live_n = 0
    data = json.loads(sig_file.read_text())
    for sid, block in data["strategies"].items():
        for d in block["signals"]:
            s = Signal(**{k: d[k] for k in
                          ("strategy_id", "ticker", "side", "price",
                           "size", "edge", "disagreement", "topic",
                           "game_id", "teams", "legs", "meta")})
            if live:
                try:
                    resp = feed.place_order(
                        ticker=s.ticker, side=s.side, action="buy",
                        count=s.size, price=max(1, min(99, int(round(s.price * 100)))))
                    pf.record_live_fill(s, resp)
                    live_n += 1
                    n += 1
                    continue
                except Exception as e:  # noqa: BLE001 — fall back to paper
                    print(f"  demo order failed for {s.ticker}: {e} "
                          "-> local paper fill")
            t = pf.buy(s, feed, mode=mode)
            if t:
                n += 1
    print(f"filled {n} trades (demo-live={live_n}, mode={mode}); "
          f"cash={pf.cash:.2f}")
    return 0


def cmd_settle(_args) -> int:
    feed, mode = get_feed()
    if hasattr(feed, "finalize_active"):
        # Simulated feed: resolve open events so the settlement loop can run
        # end-to-end offline. Results are labeled simulated.
        done = feed.finalize_active(force=True)
        if done:
            print(f"simulated resolution applied to {len(done)} events "
                  "(SIMULATED outcomes, labeled)")
    from zencoryx.trading.paper import PaperPortfolio
    pf = PaperPortfolio()
    n = 0
    markets = getattr(feed, "_markets", {})
    for t in list(pf.trades):
        if t["settled"]:
            continue
        if "+" in t["ticker"]:
            legs = t["ticker"].split("+")
            res = {k: markets[k].get("result") for k in legs
                   if k in markets}
            if len(res) == len(legs) and all(res.values()):
                pf.settle_parlay(t["ticker"], res)
                n += 1
        else:
            m = markets.get(t["ticker"])
            if m and m.get("result") in ("yes", "no"):
                pf.settle(t["ticker"], m["result"])
                n += 1
    print(f"settled {n} trades (mode={mode})")
    return 0


def cmd_backtest(_args) -> int:
    from zencoryx.backtest.engine import run_backtest
    out = run_backtest()
    print(f"backtest mode={out.get('mode')} events={out.get('n_events_evaluated')}")
    for sid, rep in out.get("strategies", {}).items():
        flag = "PASS" if rep["passed"] else "FAIL"
        print(f"  [{flag}] {sid}: n={rep['n_trades']} pnl={rep['total_pnl']} "
              f"mean={rep['mean_pnl']}")
        for g in rep["gates"]:
            if not g["passed"]:
                print(f"        - {g['id']} {g['name']}: {g['detail'][:90]}")
    print("full report: data/runs/backtests/latest.json")
    return 0


def cmd_report(_args) -> int:
    from zencoryx.trading.paper import PaperPortfolio
    pf = PaperPortfolio()
    perf = pf.performance()
    cats = pf.by_category()
    out = {"performance": perf, "categories": cats,
           "generated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    # attach official demo-account state when the API is reachable
    feed, mode = get_feed()
    if mode == "live-demo":
        try:
            out["kalshi_demo_balance"] = feed.get_balances()
            out["kalshi_demo_positions"] = feed.get_positions()
            out["kalshi_source"] = "https://trading-api.readme.io/reference/getportfolio"
        except KalshiOffline as e:
            out["kalshi_demo_error"] = str(e)
        except Exception as e:  # noqa: BLE001 — unsigned 401 / network errors
            # report must never crash the loop: record the failure honestly
            out["kalshi_demo_error"] = f"{type(e).__name__}: {e}"
    _save("report.json", out)
    print(json.dumps(perf, indent=2))
    print("categories -> data/runs/report.json")
    return 0


def cmd_verify(_args) -> int:
    from zencoryx.ledger.chain import Ledger
    from zencoryx.strategies.registry import default_specs, verify
    led = Ledger().verify()
    print(f"ledger: ok={led['ok']} entries={led['n_entries']}")
    for p in led["problems"]:
        print(f"  PROBLEM: {p}")
    ok = True
    for s in default_specs():
        v = verify(s.id)
        if not v["ok"]:
            ok = False
        print(f"prereg {s.id}: ok={v['ok']} sha256={str(v.get('sha256'))[:16]}")
    return 0 if (led["ok"] and ok) else 1


def _gh_error(msg: str) -> None:
    """Emit a GitHub Actions error annotation (readable via the checks API
    when log downloads are egress-blocked). No-op noise locally."""
    import os
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title=zencoryx e2e::{msg}")


def cmd_e2e(_args) -> int:
    """Full automated loop: no manual input required."""
    steps = [("collect", cmd_collect), ("freeze", cmd_freeze),
             ("predict", cmd_predict), ("signals", cmd_signals),
             ("trade", cmd_trade), ("settle", cmd_settle),
             ("backtest", cmd_backtest), ("report", cmd_report),
             ("verify", cmd_verify)]
    # rc semantics: 0 = clean; 2 = official-data gates closed (expected,
    # visible); any step exception or rc=1 → 1 (unexpected error); rc>2 passes
    # through. Errors dominate gates-closed so the workflow fails loudly.
    rc = 0
    error = False
    for name, fn in steps:
        print(f"\n=== {name} ===")
        try:
            r = fn(_args)
        except Exception as e:  # noqa: BLE001
            print(f"STEP FAILED: {name}: {e}")
            _gh_error(f"e2e step '{name}' raised {type(e).__name__}: {e}")
            error = True
            continue
        if r not in (0, 2):
            error = True
            rc = max(rc, r) if r > 2 else rc
            if r == 1:
                _gh_error(f"e2e step '{name}' returned rc=1")
        rc = rc or r
    if error and rc < 3:
        rc = 1
    print(f"\ne2e finished with rc={rc}")
    return rc


def main(argv=None) -> int:
    write_default_config()
    ap = argparse.ArgumentParser(prog="zencoryx")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("collect", "freeze", "predict", "signals", "trade",
                 "settle", "backtest", "report", "verify", "e2e"):
        sub.add_parser(name)
    args = ap.parse_args(argv)
    fn = globals()[f"cmd_{args.cmd}"]
    return fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
