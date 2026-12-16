"""Temporary runner verification: run the real poller against the live DEMO API
and write a summary to .probe/poll_check.txt (committed by the probe workflow).
The poller's own outputs go to data/ticks.json + data/live_snapshot.json but are
NOT committed by this workflow."""
import json, sys, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

lines = []
try:
    from src import poll_kalshi as pk
    # Redirect the poller's outputs into .probe/data so the tracked data/*.json
    # stay clean (a dirty tree would block the workflow's rebase/push).
    out_dir = ROOT / ".probe" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    pk.DATA = out_dir
    pk.main()
    ticks = json.loads((out_dir / "ticks.json").read_text())
    snap = json.loads((out_dir / "live_snapshot.json").read_text())
    lines.append(f"ok={ticks['ok']} series={ticks['series']} series_source={ticks['series_source']}")
    lines.append(f"markets_open={snap['markets_open']} books={snap['books_captured']} ticks={snap['ticks_stored']} added={snap['ticks_added']} jumps={snap['jumps_stored']} resolutions={snap['resolutions_stored']} errors={len(snap['errors'])} list_errors={ticks['list_errors']}")
    for e in snap["errors"][:6]:
        lines.append(f"  err[{e.get('stage')}] {e.get('ticker','')} {e.get('error')}")
    for r in snap["markets"][:4]:
        lines.append(f"  mkt {r['ticker']} bid={r['yes_bid']} ask={r['yes_ask']} mid={r['mid']} vol={r['volume']} oi={r['open_interest']} close={r['close_time']}")
    book_keys = list(ticks["books"].keys())[:3]
    for k in book_keys:
        b = ticks["books"][k]
        lines.append(f"  book {k} best_yes_bid={b['best_yes_bid']} best_no_bid={b['best_no_bid']} implied_ask={b['implied_yes_ask']} levels={len(b['yes_bids'])}/{len(b['no_bids'])}")
    for k, v in list(ticks["resolutions"].items())[:4]:
        lines.append(f"  res {k} result={v['result']} settle={v['settlement_value_dollars']} close={v['close_time']}")
    lines.append(f"tick_sample={json.dumps(ticks['ticks'][:2])}")
except Exception:
    lines.append("EXCEPTION:\n" + traceback.format_exc())

(ROOT / ".probe" / "poll_check.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
# trigger
