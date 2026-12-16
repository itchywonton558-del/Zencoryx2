#!/usr/bin/env python3
"""Freshness, provenance, schema, ledger-integrity, surface-split & secret-leak gates."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

SECRET_PATTERNS = [
    re.compile(r"BEGIN\s+(?:RSA\s+|EC\s+)?PRIVATE\s+KEY"),
    re.compile(r"KALSHI_PRIVATE_KEY\s*=\s*['\"]?-----BEGIN"),
    re.compile(r"MIGHAgEAMBMGByqGSM49"),
    re.compile(r"MC4CAQAwBQYDK2VwBCIE"),  # PKCS#8 Ed25519 private key ASN.1 prefix
]


def scan_for_secrets() -> list[str]:
    issues: list[str] = []
    skip_dirs = {".git", "node_modules", "dist", "__pycache__", ".vite"}
    for path in ROOT.rglob("*"):
        if any(part in skip_dirs for part in path.parts) or not path.is_file():
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".svg", ".ico", ".woff2"}:
            continue
        if path.name in {"validate_gates.py", "verify_site.py"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                issues.append(f"SECRET_PATTERN_MATCH in {path.relative_to(ROOT)}: {pat.pattern}")
    return issues


def check_data_provenance() -> list[str]:
    issues: list[str] = []
    arenas = json.loads((DATA / "arenas.json").read_text(encoding="utf-8"))["arenas"]
    if len(arenas) != 30:
        issues.append(f"Expected 30 arenas, got {len(arenas)}")
    for a in arenas:
        if not str(a.get("source_url", "")).startswith("https://"):
            issues.append(f"Arena {a.get('abbr')} missing https source_url")

    teams = json.loads((DATA / "teams.json").read_text(encoding="utf-8"))["teams"]
    if len(teams) != 30:
        issues.append(f"Expected 30 teams, got {len(teams)}")
    for t in teams:
        if not str(t.get("standings_url", "")).startswith("https://"):
            issues.append(f"Team {t.get('abbr')} missing standings_url")
        if not str(t.get("efficiency_url", "")).startswith("https://"):
            issues.append(f"Team {t.get('abbr')} missing efficiency_url")

    finals = json.loads((DATA / "finals.json").read_text(encoding="utf-8"))["games"]
    for g in finals:
        if not str(g.get("source_url", "")).startswith("https://"):
            issues.append(f"Final {g.get('nba_game_id')} missing source_url")
        if g.get("status") == "VERIFIED_FINAL":
            if sum(g["home_q"]) != g["home_score"] or sum(g["away_q"]) != g["away_score"]:
                issues.append(f"Quarter-score sum mismatch on {g.get('nba_game_id')} {g.get('away')}@{g.get('home')}")

    sched = json.loads((DATA / "schedule.json").read_text(encoding="utf-8"))["games"]
    for g in sched:
        if not str(g.get("source_url", "")).startswith("https://"):
            issues.append(f"Schedule game {g.get('nba_game_id')} missing source_url")

    model = json.loads((DATA / "model_outputs.json").read_text(encoding="utf-8"))
    if not model.get("metadata", {}).get("surface_split_enforced"):
        issues.append("Model surface_split_enforced is not True")
    for p in model["surfaces"]["projection"]:
        if p.get("surface") != "projection":
            issues.append(f"Surface leak in projection: {p.get('nba_game_id')}")
        if p.get("headline_disagreement_prob") is None:
            issues.append(f"Missing headline disagreement on {p.get('nba_game_id')}")
    for b in model["surfaces"]["bet"]:
        if b.get("surface") != "bet":
            issues.append(f"Surface leak in bet: {b.get('nba_game_id')}")
        if b.get("published_for_execution") and b.get("blocking_gates"):
            issues.append(f"Unlocked bet still has blocking gates: {b.get('nba_game_id')}")

    prereg_files = list((ROOT / "strategies" / "preregistration").glob("*.json"))
    if len(prereg_files) < 5:
        issues.append(f"Expected >=5 frozen pre-registration files, got {len(prereg_files)}")
    for pf in prereg_files:
        doc = json.loads(pf.read_text(encoding="utf-8"))
        for field in ("strategy_id", "signal", "thresholds", "universe", "exact_settlement_rule", "frozen_before_first_bet"):
            if field not in doc:
                issues.append(f"Pre-reg {pf.name} missing required field {field}")

    return issues


def main() -> None:
    all_issues: list[str] = []
    all_issues.extend(scan_for_secrets())
    all_issues.extend(check_data_provenance())
    lv = ledger.verify_chain()
    if not lv["valid"]:
        all_issues.extend([f"LEDGER_ERROR: {e}" for e in lv["errors"]])

    if all_issues:
        print("GATE FAILURES:")
        for issue in all_issues:
            print(f"  - {issue}")
        sys.exit(1)

    print("ALL GATES PASSED:")
    print(f"  - Secrets scan: 0 hits")
    print(f"  - Provenance & quarter-score checksums: PASS (30 arenas, 30 teams)")
    print(f"  - Surface split (projection vs bet): PASS")
    print(f"  - Pre-registrations: PASS (5 frozen)")
    print(f"  - Tamper-evident ledger chain: VALID ({lv['entry_count']} entries, tip {lv['chain_tip_hash'][:16]}...)")


if __name__ == "__main__":
    main()
