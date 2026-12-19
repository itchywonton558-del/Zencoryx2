"""Offline characterization probes for the 2026-12-18 multisport review.

This is an AUDIT GATE, not a certification suite. Exit 1 means at least one
reviewed defect reproduced. Exit 0 means none of these specific probes
reproduced; it does not prove the system safe or profitable. No network is
used. Order transport and signing are mocked before any order function call.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from multisport.engine import build as build_module
from multisport.engine import hypothesis, kalshi_client, paper, props


def probe_publication_gate() -> tuple[bool, str]:
    result = hypothesis.critique("SYNTHETIC", [0.10] * 29 + [0.20], 5)
    reproduced = result["publishable"] is True and result["gates"]["multiple_testing"]["pass"] is True
    return reproduced, f"publishable={result['publishable']} without prereg/walk-forward/BH evidence"


def probe_bh_step_up() -> tuple[bool, str]:
    observed = hypothesis.benjamini_hochberg([0.04, 0.03], 0.05)
    # Standard BH step-up finds rank 2 passes and therefore rejects both.
    return observed != [True, True], f"observed={observed}; standard step-up=[True, True]"


def probe_self_derived_prop_line() -> tuple[bool, str]:
    rows = [
        {
            "player": "Synthetic", "team": "TST", "date_et": f"2026-12-{i + 1:02d}",
            "min": "30", "pts": str(i + 1), "reb": "5", "ast": "5",
            "box_url": "https://www.nba.com/game/synthetic/box-score",
        }
        for i in range(10)
    ]
    row = next(r for r in props.screen(rows) if r["stat"] == "PTS")
    reproduced = row["line"] == 2.0 and row["clears"] == 9
    return reproduced, f"self-derived line={row['line']}, clears={row['clears']} from values 1..10"


def probe_parlay_label() -> tuple[bool, str]:
    result = props.parlay_price([{"hit_rate": 0.9}] * 3, 0.25)
    reproduced = result["rho_adjusted"] == result["naive"] and result["rho"] is not None
    return reproduced, f"three-leg output={result}"


def probe_invalid_paper_fills() -> tuple[bool, str]:
    observed = []
    for price, contracts in ((0.0, 10), (-0.2, 10), (0.5, -5), (1.2, 10)):
        fill = paper.paper_fill("SYNTHETIC", "yes", price, contracts, "PROBE", {})
        observed.append((price, contracts, fill["contracts"], fill["cost"]))
    reproduced = any(cost <= 0 or count < 0 or p > 1 for p, _c, count, cost in observed)
    return reproduced, f"price,input-contracts,output-contracts,cost={observed}"


def probe_order_guards() -> tuple[bool, str]:
    captured = {}

    def fake_http(method, path, body=None, headers=None, timeout=25):
        captured.update(method=method, path=path, body=body, base=kalshi_client.BASE)
        return 200, {"mocked": True}

    old_base = kalshi_client.BASE
    try:
        kalshi_client.BASE = "https://example.invalid"
        with mock.patch.object(kalshi_client, "signed_headers", return_value={}), mock.patch.object(
            kalshi_client, "http_json", side_effect=fake_http
        ):
            kalshi_client.place_order("SYNTHETIC", "bid", "999", "0.99", "offline-probe")
    finally:
        kalshi_client.BASE = old_base
    reproduced = captured.get("base") == "https://example.invalid" and captured.get("body", {}).get("count") == "999"
    return reproduced, f"mocked transport received base={captured.get('base')}, count={captured.get('body', {}).get('count')}"


def probe_occurrence_as_close() -> tuple[bool, str]:
    occurrence = "2026-12-19T00:00:00Z"
    actual_close = "2026-12-19T01:00:00Z"

    def fake_load(path, default=None):
        name = str(path).replace("\\", "/")
        if name.endswith("desk/data/series.json"):
            return {"series": {}}
        if name.endswith("desk/data/markets.json"):
            return {"markets": [{"ticker": "SYNTHETIC", "occurrence_datetime": occurrence, "close_time": actual_close}]}
        if name.endswith("mission/data/dashboard.json"):
            return {}
        return {} if default is None else default

    with mock.patch.object(build_module, "load_json", side_effect=fake_load):
        _series, closes = build_module.load_series()
    expected_occurrence = int(datetime.fromisoformat(occurrence.replace("Z", "+00:00")).timestamp())
    expected_close = int(datetime.fromisoformat(actual_close.replace("Z", "+00:00")).timestamp())
    reproduced = closes.get("SYNTHETIC") == expected_occurrence and expected_occurrence != expected_close
    return reproduced, f"selected={closes.get('SYNTHETIC')}, occurrence={expected_occurrence}, actual_close_field={expected_close}"


def probe_automation_claims() -> tuple[bool, str]:
    build_source = (ROOT / "multisport/engine/build.py").read_text(encoding="utf-8")
    workflow_source = (ROOT / ".github/workflows/multisport.yml").read_text(encoding="utf-8")
    ledger_exists = (ROOT / "multisport/data/paper_ledger.jsonl").exists()
    wired = any(token in build_source + workflow_source for token in ("paper_fill(", "place_order(", "critique("))
    reproduced = not wired and not ledger_exists
    return reproduced, f"trading_function_wired={wired}; paper_ledger_exists={ledger_exists}"


def probe_auth_reporting() -> tuple[bool, str]:
    workflow = (ROOT / ".github/workflows/kalshi-auth-check.yml").read_text(encoding="utf-8")
    standalone = (ROOT / "multisport/auth_check.py").read_text(encoding="utf-8")
    skipped_success = "AUTH_CHECK: SKIPPED" in workflow and "sys.exit(0)" in workflow
    extra_metadata = "response keys:" in standalone
    return skipped_success or extra_metadata, f"missing_secrets_can_exit_zero={skipped_success}; standalone_prints_response_keys={extra_metadata}"


PROBES = (
    ("MSR-01", probe_order_guards),
    ("MSR-02", probe_publication_gate),
    ("MSR-02B", probe_bh_step_up),
    ("MSR-03", probe_self_derived_prop_line),
    ("MSR-04", probe_parlay_label),
    ("MSR-05", probe_invalid_paper_fills),
    ("MSR-07", probe_occurrence_as_close),
    ("MSR-08", probe_automation_claims),
    ("MSR-09", probe_auth_reporting),
)


def main() -> int:
    reproduced_count = 0
    for finding_id, probe in PROBES:
        reproduced, detail = probe()
        if reproduced:
            reproduced_count += 1
        print(f"{finding_id}: reproduced={str(reproduced).lower()} — {detail}")
    print(f"audit_defects_reproduced={reproduced_count}")
    print("Audit reproduction only; exit 0 is not a safety or profitability certification.")
    return 1 if reproduced_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
