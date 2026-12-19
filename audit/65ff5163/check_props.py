#!/usr/bin/env python3
"""Reproduce focused, read-only checks of the published multisport props data."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import urlparse

DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def function_node(path: Path, name: str) -> ast.FunctionDef | None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def references_name(node: ast.AST | None, needle: str) -> bool:
    if node is None:
        return False
    return any(
        isinstance(child, ast.Name) and needle.lower() in child.id.lower()
        for child in ast.walk(node)
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--snapshot", default="unknown")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    props_path = root / "multisport" / "data" / "props.json"
    dashboard_path = root / "multisport" / "data" / "dashboard.json"
    props = json.loads(props_path.read_text(encoding="utf-8"))
    dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
    rows = props.get("screened") or []
    parlays = props.get("parlays") or []

    implied_line_matches = 0
    clear_count_matches = 0
    at_least_nine = 0
    for row in rows:
        values = [float(value) for value in row.get("last10") or []]
        line = float(row["line"])
        if len(values) == 10 and sorted(values)[1] == line:
            implied_line_matches += 1
        clears = sum(value >= line for value in values)
        if clears == row.get("clears"):
            clear_count_matches += 1
        if clears >= 9:
            at_least_nine += 1

    offered_keys = sorted({
        key
        for row in rows
        for key in row
        if any(token in key.lower() for token in ("offered", "draftkings", "sportsbook", "dk_"))
    })
    hosts = Counter(
        urlparse(row.get("source_url") or "").hostname or "(blank)" for row in rows
    )
    shared_rho = (dashboard.get("props") or {}).get("rho_pts_reb")
    pair_rows = []
    for parlay in parlays:
        legs = parlay.get("legs") or []
        pair_rows.append({
            "team": parlay.get("team"),
            "legs": [
                {
                    "player": leg.get("player"),
                    "stat": leg.get("stat"),
                    "has_pair_specific_rho_field": any(
                        "rho" in key.lower() or "correlation" in key.lower()
                        for key in leg
                    ),
                }
                for leg in legs
            ],
            "pricing": parlay.get("pricing"),
        })

    engine_path = root / "multisport" / "engine" / "props.py"
    build_path = root / "multisport" / "engine" / "build.py"
    injury_references = {
        "load_logs": references_name(function_node(engine_path, "load_logs"), "injury"),
        "screen": references_name(function_node(engine_path, "screen"), "injury"),
        "build_main": references_name(function_node(build_path, "main"), "injury"),
    }
    app_text = (root / "multisport" / "app.js").read_text(encoding="utf-8")
    visible_match = re.search(r"DATA\.props\.screened\.slice\(0,\s*(\d+)\)", app_text)

    result = {
        "snapshot": args.snapshot,
        "screened_total_in_data": props.get("count"),
        "screened_rows_in_data": len(rows),
        "screened_rows_visible_per_page": int(visible_match.group(1)) if visible_match else None,
        "published_parlays": len(parlays),
        "offered_line_fields": offered_keys,
        "rows_whose_line_equals_second_smallest_of_same_last10": implied_line_matches,
        "rows_whose_published_clears_recompute_from_same_last10": clear_count_matches,
        "rows_with_at_least_9_of_10_at_derived_line": at_least_nine,
        "published_rows_have_offered_line_fields": bool(offered_keys),
        "single_source_url_rows": sum(isinstance(row.get("source_url"), str) for row in rows),
        "source_url_array_rows": sum(isinstance(row.get("source_urls"), list) for row in rows),
        "source_url_hosts": dict(sorted(hosts.items())),
        "shared_dashboard_pts_reb_rho": shared_rho,
        "parlays_using_shared_rho": sum(
            (parlay.get("pricing") or {}).get("rho") == shared_rho for parlay in parlays
        ),
        "distinct_parlay_rho_values": sorted({
            (parlay.get("pricing") or {}).get("rho") for parlay in parlays
        }, key=lambda value: (value is None, value)),
        "parlay_pairs": pair_rows,
        "injury_name_references_in_qualification_path": injury_references,
        "injury_data_referenced_in_qualification_path": any(injury_references.values()),
        "out_injury_filter_implemented_in_qualification_path": (
            False if not any(injury_references.values()) else None
        ),
        "interpretation": (
            "A second-smallest line derived from the same ten outcomes is circular, "
            "not an independent offered-line qualification. A shared PTS-REB rho is "
            "not pair-specific evidence for every published leg pair. Static name "
            "checks do not prove injury status correct; they test whether the "
            "documented filter exists in this qualification path."
        ),
    }
    rendered = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
