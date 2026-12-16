"""Orchestrate the stratlab loop: collect -> backtest -> report -> build site.

Usage:
    python3 -m stratlab_src.run                 # full loop
    python3 -m stratlab_src.run --no-collect    # reuse committed data
    python3 -m stratlab_src.run --verify        # verify the ledger chain only
"""
from __future__ import annotations

import argparse
import json

from . import build_site, collect, ledger, report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-collect", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args(argv)

    if args.verify:
        entries = ledger.build([], "none")
        rep = json.load(open(report.DATA / "report.json"))
        v = ledger.verify(rep["ledger"]["entries"])
        print(json.dumps(v, indent=1))
        return 0 if v["ok"] else 1

    summary = None
    if not args.no_collect:
        summary = collect.collect()
    rep = report.build()
    site = build_site.build()
    out = {"collect": summary, "ledger": rep["ledger"]["verify"],
           "verdicts": {k: v["critique"]["status"] for k, v in rep["results"].items()
                        if k.startswith("H-")},
           "site": site}
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
