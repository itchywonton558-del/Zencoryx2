#!/usr/bin/env python3
"""Compare the synthetic paper fee with Kalshi's official rounding example.

No network, credentials, ledger writes, or orders. The account type and actual
net fee remain unknown; only the documented examples are computed.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_CEILING
import importlib.util
import json
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
FEE_ROUNDING_SOURCE = "https://docs.kalshi.com/getting_started/fee_rounding"
FEE_SCHEDULE_SOURCE = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--snapshot", default="unknown")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    module_path = root / "multisport" / "engine" / "paper.py"
    spec = importlib.util.spec_from_file_location("audit_paper", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    # Kalshi's non-direct worked example has revenue -$0.055 and model fee
    # $0.00363825, corresponding to one synthetic contract at $0.055.
    fill = module.paper_fill(
        "SYNTHETIC-NOT-A-MARKET", "yes", 0.055, 1, "AUDIT-ONLY", {"synthetic": True}
    )
    code_cost = Decimal(str(fill["cost"]))
    raw_cost = (
        Decimal("0.055") * Decimal("1") + Decimal(str(fill["fee"]))
    )
    non_direct_cost = Decimal("0.060000")  # official worked example
    direct_cost = raw_cost.quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
    result = {
        "snapshot": args.snapshot,
        "synthetic_input": {"price": 0.055, "contracts": 1, "multiplier": 1},
        "code_result": {
            "trade_fee": fill["fee"],
            "raw_cost_before_output_rounding": float(raw_cost),
            "published_cost_after_four_decimal_rounding": fill["cost"],
            "output_rounding_effect_on_cost": float(code_cost - raw_cost),
            "mode": fill["mode"],
        },
        "official_non_direct_example": {
            "trade_fee": 0.003639,
            "rounding_fee": 0.001361,
            "net_fee_before_accumulator_rebate": 0.005,
            "aligned_cost": float(non_direct_cost),
            "code_cost_understatement": float(non_direct_cost - code_cost),
        },
        "direct_member_precision_calculation": {
            "target_precision": 0.0001,
            "aligned_cost_before_accumulator_rebate": float(direct_cost),
            "omitted_balance_alignment_amount": float(direct_cost - raw_cost),
            "code_cost_understatement": float(direct_cost - code_cost),
        },
        "account_type": None,
        "actual_net_fee": None,
        "limitation": (
            "The code computes ceil_6dp(model_fee), then rounds published total "
            "cost to four decimals. Current official docs also define "
            "balance-alignment rounding fees and an order-level accumulator/"
            "rebate. Actual net cost depends on account precision and fill "
            "history and is therefore unverified, not assumed."
        ),
        "official_sources": [FEE_ROUNDING_SOURCE, FEE_SCHEDULE_SOURCE],
    }
    rendered = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
