#!/usr/bin/env python3
"""Offline, read-only adversarial audit for merged PRs #135 and #138.

The auditor uses only the Python standard library. It never reads credential
files or environment secrets, never calls a network endpoint, and never writes
to an audited engine or shared generated surface. Order-client and auth-workflow
probes are stubbed/network-blocked. Existing test suites are subprocesses only.

Default mode writes deterministic evidence under audit/independent/. --check
recomputes in memory and compares the committed evidence without writing it.
Pinned input or commit drift is an error, not a silently re-labelled pass.
"""
from __future__ import annotations

import argparse
import contextlib
import ast
import csv
import hashlib
import importlib.util
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable
from unittest import mock

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
NETWORK_BLOCK_SNIPPET = """import socket
import urllib.request
def _audit_blocked(*args, **kwargs):
    raise OSError('NETWORK_BLOCKED_BY_INDEPENDENT_AUDIT')
socket.create_connection = _audit_blocked
socket.socket.connect = _audit_blocked
urllib.request.urlopen = _audit_blocked
"""
SCHEMA_VERSION = 1
ANALYSIS_SNAPSHOT_AT = "2026-12-19T00:03:00Z"
PINNED_COMMITS = {
    "branch_base": "296af07f8da426307cf68755f1eb9b7ed2fb225e",
    "pr_135_merge": "9a2f0cc67924427a3b5df39ea8b68d3f43e92d17",
    "pr_138_merge": "4d093e105e35560559e104901719a8b1340d46ba",
    "previous_main": "324725ee4fe780fee25078c0d328a585d661e40f",
    "main_at_analysis": "64eaef4de3aa081d9f03ffdd4b770d02edf74708",
}
INPUT_SNAPSHOT_COMMIT = PINNED_COMMITS["previous_main"]
ANALYSIS_HEAD_COMMIT = "12cfedb6d6d17373332d7123e28160410b03b0ac"
PINNED_INPUTS = {
    "data/demo/ticks.jsonl": "4e9fbea35d0ccede2bd43a5843e64b3135b0f0d4c57439ffe89c502c056902ad",
    "src/shadow_trader.py": "c441268a385d3d35e2331db517da1077d616c3023b82945236da9a699a74b201",
    "tools/time_edge.py": "b00467f6c9546bfa25166d5cf0063ec93555734b01951e91a5904212f7355ce5",
    "tools/time_edge_forward.py": "c86603f320ca7130d86772bbebc9f4b68ad801bc97a3b08e79eb992d294b0faa",
    "tests/test_time_edge.py": "aaebda509a895c5f993fa4ae4116b45f31b4b9fb9840a6e6d1ea34712b302c81",
    "docs/time-edge.md": "5387f5908230558a6cf28904ee91d7d97a363bb93892db139baef66471ed3120",
    "research/time-edge/protocol.md": "2815a5126dc7bac20a63c7e2acbc2517ad65bcd9d373374e6d85db5a1a7d6748",
    "research/time-edge/report.template": "0c03d35d6df4606bda75013203dcd5e92bbec040fd6920682edb2e0ff7d4a6b3",
    ".github/workflows/time-edge.yml": "cae54c8e6877666c3c58e81a1a441c6e60d731626ac458c37abf06afc9570317",
    "multisport/engine/props.py": "e23576e8f429a96ca1cc211ebc9e08056f9108daab6adf22897ad65ae88f4088",
    "multisport/engine/build.py": "637f81cb2f602384b691759e03e5f7bb58fd258c20c6f62005e8397e74bda094",
    "multisport/engine/hypothesis.py": "3677c620d1849b985bd7a80e1f744d44590b0acdf5f41c89cceb0c4d2d50fa1a",
    "multisport/engine/paper.py": "20b5062f627e90cd3447298b6815e2755b7953babb92939bbb3a3120425a8e0d",
    "multisport/engine/time_price.py": "9765b5fbcbad4c02dc3c5fafd480ff26837e291c9cc14279709968133119e69c",
    "multisport/engine/series_registry.py": "295921bb37745e94e678d0f5ec6d4dbe0d9145dad685ae48301e0525a03208ec",
    "multisport/engine/kalshi_client.py": "fa41f294fa85802df821092e3a91bd36a0aaec637d656cc577cc06eda59ab7a8",
    "multisport/app.js": "2ea1a96e049fe3004f480688b6c4796285bd861e56e1eec6d06e3c3a3dc83f10",
    "multisport/index.html": "3ca149e09054ad482a3425b9c567dfb3b711362c5f763667cf1a3159211f9f38",
    "multisport/live.html": "486d21f4e15f307f646a4d77fa360e35b5620a0bfcb13d188f670293d4ecf1b9",
    "multisport/props.html": "bd2558047e0a504eae9f4839bce1ae58230a4d6efa9920dfd74f0ee1b4afe94b",
    "multisport/hypothesis.html": "46a8bce328c8a348b749fd9fa6317f70fee665966aec829d0d9549da238d8e50",
    "multisport/portfolio.html": "f96830123bfece35a791826d96b2cb6edde883f69458513c16ef6a679e825b24",
    "multisport/review.html": "a1de0254c8b73630fdd550b9189b9727560b5099ab0c15bf77946edeea2a8ae6",
    "multisport/data/dashboard.json": "9b2e81417ad2b1600b6e33fab93ee8ad0bbaac1fd8149aceb5e769485d27b309",
    "multisport/data/series_registry.json": "c6a3d0be30d5e38d4c106140fe6cbb709d6a85c33131c0b76d1a5fd1a351772d",
    "multisport/data/time_price.json": "e91ee5f5ecde2a6cb30c0f8bb0fbed0fdd3b37608710664d1ef9f897eae2b819",
    "multisport/data/props.json": "e674f3039717bfefc3ee6befa6170b4980cffe90d7fe95808eb7867b11033582",
    "multisport/data/hypothesis.json": "0cefa0beef5ef1536ccf4e06e45dffb3dd83dab17b0db513083c477423e14bd5",
    "multisport/tests/test_multisport.py": "2339b704618c2e8f654caed64c8100cfcead495291f27b4a680d528a8f02110c",
    ".github/workflows/multisport.yml": "b59d1b87a488c50f455b037cfe7438e2ad0eae946b19124b20545d5780b6d0e7",
    ".github/workflows/kalshi-auth-check.yml": "f570ef3ef82ac3625b98bc5e6cb2449a1352877f08467dd87cdc867d5fa7ace1",
    "nbaref/data/player_logs.csv": "87f4b893199f523ccee83f9557f81560ff429b06396fa37f55276db0ac3ac21d",
    "nbaref/data/prop_correlations.json": "07c125b919adc083cecd86f15496c473abd0fb3c285ba9aec91c57646df16a9e",
    "nbaref/data/injury_report.json": "c782fad9e132e3a29244a8245d3df7c8a9d6dd2d1afe14283adfe41522a7155d",
    "nbaref/data/status.json": "24d0285d21c1c12f1d8e63a2483d2ad57339918269af895f1e97df09c8baead9",
    "nbaref/analysis.py": "cab980116dc46d48a577f8cca357fb3587a770333e41fde8fb88479edf0346b9",
    "desk/data/markets.json": "6097b301d645c692877fe15986342dbcfdd4f71cde5431f9e548efd93e9372af",
    "desk/data/series.json": "13aa9f0c789aa7bd799726d9be8d80afb3f7e73df86722ee9db566b75e4339d7",
    "desk/engine/site_data.py": "f61959d2dab19973779383362df2ef70ef226585ce0515f7191b82c60237e750",
    "desk/engine/parlay.py": "0220efeeaa91929b078069e259fdd88de52b454906e4b0b44d96cc3b12868c6b",
    "mission/data/dashboard.json": "17d8002a6145ad2509797f86583cbabd6830244087540a7aefdf45defe4945af",
    "data/origination/board.json": "ce59c9cc4f032d37a54c3679339546589479802ded823cbce52954534554dd50",
    "multisport/auth_check.py": "3e987bec90757124ae1ffda9e3dcfb6807213ee5b310c0be819712fa9717325d",
    "multisport/engine/__init__.py": "b1dab2d1ff05d15046d3bb7db76681a5cb852ec9dd7a13ec33532b0ed05331bd",
    "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "tools/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
}

EXTERNAL_SOURCES = [
    {"id": "SRC-KALSHI-ENV", "url": "https://docs.kalshi.com/getting_started/api_environments", "use": "Both documented demo hosts are supported; demo/prod credentials are separate.", "limit": "Documentation review, not a credential test."},
    {"id": "SRC-KALSHI-KEYS", "url": "https://docs.kalshi.com/getting_started/api_keys", "use": "Signature pre-image and timestamp tolerance.", "limit": "No key or signature was generated for a live request."},
    {"id": "SRC-KALSHI-ORDER", "url": "https://docs.kalshi.com/api-reference/orders/create-order-v2", "use": "V2 order path and time_in_force enum; HTTP 201 is acceptance, not proof of a resting order.", "limit": "No order was sent."},
    {"id": "SRC-KALSHI-LIFECYCLE", "url": "https://docs.kalshi.com/getting_started/market_lifecycle.md", "use": "close_time is trading stop and may move; finalized is terminal.", "limit": "No current market state was fetched."},
    {"id": "SRC-KALSHI-SETTLEMENT", "url": "https://docs.kalshi.com/getting_started/market_settlement.md", "use": "Binary YES/NO and scalar settlement are different.", "limit": "No official result was joined to a synthetic fill."},
    {"id": "SRC-KALSHI-FEES", "url": "https://docs.kalshi.com/getting_started/fee_rounding.md", "use": "Trade-fee ceil-6dp is followed by account-precision rounding/rebate mechanics.", "limit": "Exact market/series multipliers and account precision remain unjoined."},
    {"id": "SRC-KALSHI-FEE-SCHEDULE", "url": "https://kalshi.com/fee-schedule", "use": "Official fee schedule starting point.", "limit": "No current fee quote was obtained."},
    {"id": "SRC-KALSHI-SERIES-FEES", "url": "https://docs.kalshi.com/api-reference/exchange/get-series-fee-changes.md", "use": "Series fee changes require exact series/market evidence.", "limit": "No current series fee response was fetched."},
    {"id": "SRC-KALSHI-TRADES", "url": "https://docs.kalshi.com/api-reference/market/get-trades", "use": "Trade object contains created_time; min_ts/max_ts use seconds.", "limit": "Does not resolve this tape's duplicate-timestamp conflicts."},
    {"id": "SRC-KALSHI-HISTORY", "url": "https://docs.kalshi.com/getting_started/historical_data", "use": "trades_created_ts is documented as trade fill time; live/historical tiers differ.", "limit": "Does not establish tape completeness or conflict ordering."},
    {"id": "SRC-DK-GENERAL", "url": "https://sportsbook.draftkings.com/help/general-betting-rules/general-rules", "use": "General push and participation language; fetched page was West Virginia-specific.", "limit": "Exact offered player-prop/bet-slip rules were not joined."},
    {"id": "SRC-DK-BASKETBALL", "url": "https://sportsbook.draftkings.com/help/sport-rules/basketball", "use": "Basketball participation, official statistics, injury/void rules.", "limit": "Market-specific language can control."},
    {"id": "SRC-DK-PROPS", "url": "https://sportsbook.draftkings.com/page/nba-player-props", "use": "Categories/event links were retrieved.", "limit": "No usable player line/price join was extracted."},
    {"id": "SRC-NBA-INJURY", "url": "https://www.nba.com/players/injury-report", "use": "Official injury-report page and update cadence.", "limit": "The committed PDF snapshot was not independently re-read."},
    {"id": "SRC-NBA-BOX", "url": "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json", "use": "One official sample matched Aaron Wiggins and ATL/DEN final/quarter scores.", "limit": "One game is not blanket verification of all 13,954 rows."},
]


class InputDrift(RuntimeError):
    """Raised when evidence would no longer be bound to the reviewed inputs."""

    def __init__(self, integrity: dict):
        self.integrity = integrity
        super().__init__("Pinned input/commit drift; refusing to label results as reviewed-snapshot evidence")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_module(root: Path, relative: str, alias: str):
    """Execute an audited module for pure/stubbed probes; no main() is called."""
    path = root / relative
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {relative}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_audited_modules(root: Path) -> dict:
    names = {
        "props": "multisport/engine/props.py",
        "hypothesis": "multisport/engine/hypothesis.py",
        "paper": "multisport/engine/paper.py",
        "time_price": "multisport/engine/time_price.py",
        "kalshi_client": "multisport/engine/kalshi_client.py",
        "time_edge": "tools/time_edge.py",
        "time_edge_forward": "tools/time_edge_forward.py",
    }
    return {name: load_module(root, path, f"_independent_audit_{name}") for name, path in names.items()}


def git(root: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, check=check)


def git_bytes(root: Path, revision: str, relative: str) -> bytes | None:
    result = subprocess.run(["git", "show", f"{revision}:{relative}"], cwd=root, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def verify_integrity(root: Path) -> dict:
    """Verify the fixed input snapshot, never silently substitute the current worktree."""
    git_available = (root / ".git").exists() and git(root, "rev-parse", "--git-dir").returncode == 0
    snapshot_object = git_available and git(root, "cat-file", "-e", f"{INPUT_SNAPSHOT_COMMIT}^{{commit}}").returncode == 0
    snapshot_mode = "git-object" if snapshot_object else "worktree-fallback"
    files = []
    for relative, expected in PINNED_INPUTS.items():
        if snapshot_mode == "git-object":
            data = git_bytes(root, INPUT_SNAPSHOT_COMMIT, relative)
            actual = sha256_bytes(data) if data is not None else None
        else:
            path = root / relative
            actual = sha256_file(path) if path.is_file() else None
        files.append({"path": relative, "expected_sha256": expected, "actual_sha256": actual,
                      "status": "match" if actual == expected else "DRIFT"})
    inputs_ok = all(row["status"] == "match" for row in files)
    commits = []
    if git_available:
        for label, expected in PINNED_COMMITS.items():
            resolved = git(root, "rev-parse", f"{expected}^{{commit}}")
            exists = resolved.returncode == 0
            ancestor = git(root, "merge-base", "--is-ancestor", expected, "HEAD").returncode == 0 if exists else False
            ancestry_required = label in {"branch_base", "pr_135_merge", "pr_138_merge"}
            commits.append({"label": label, "pinned": expected, "object_present": exists,
                            "ancestor_of_HEAD": ancestor if ancestry_required else None,
                            "ancestry_required": ancestry_required,
                            "status": "match" if exists and (ancestor or not ancestry_required) else "DRIFT"})
        tape_blobs = {}
        for label, rev in (("branch_base", PINNED_COMMITS["branch_base"]),
                           ("pr_135_merge", PINNED_COMMITS["pr_135_merge"]),
                           ("pr_138_merge", PINNED_COMMITS["pr_138_merge"]),
                           ("input_snapshot", INPUT_SNAPSHOT_COMMIT), ("analysis_head", ANALYSIS_HEAD_COMMIT)):
            result = git(root, "rev-parse", f"{rev}:data/demo/ticks.jsonl")
            tape_blobs[label] = result.stdout.strip() if result.returncode == 0 else None
        changed = git(root, "diff", "--name-only", PINNED_COMMITS["previous_main"],
                      PINNED_COMMITS["main_at_analysis"], "--", *PINNED_INPUTS)
        main_audited_changes = changed.stdout.splitlines() if changed.returncode == 0 else []
        tape_result = git(root, "rev-parse", f"{INPUT_SNAPSHOT_COMMIT}:data/demo/ticks.jsonl")
        injury_result = git(root, "rev-parse", f"{INPUT_SNAPSHOT_COMMIT}:nbaref/data/injury_report.json")
        snapshot_tape_blob = tape_result.stdout.strip() if tape_result.returncode == 0 else None
        snapshot_injury_blob = injury_result.stdout.strip() if injury_result.returncode == 0 else None
    else:
        tape_blobs, main_audited_changes = {}, []
        snapshot_tape_blob = snapshot_injury_blob = None
    commits_ok = all(row["status"] == "match" for row in commits) if git_available else True
    return {
        "ok": inputs_ok and commits_ok,
        "inputs_ok": inputs_ok,
        "git_available": git_available,
        "snapshot_mode": snapshot_mode,
        "input_snapshot_commit": INPUT_SNAPSHOT_COMMIT if snapshot_mode == "git-object" else None,
        "analysis_head_commit": ANALYSIS_HEAD_COMMIT,
        "commits_ok_verified": commits_ok if git_available else None,
        "files": files,
        "commits": commits,
        "tape_blob_by_commit": tape_blobs,
        "snapshot_tape_blob": snapshot_tape_blob,
        "snapshot_injury_blob": snapshot_injury_blob,
        "main_audited_changes_between_pinned_main_commits": main_audited_changes,
        "scope": "SHA-256 and Git object identity establish fixed-snapshot integrity only, not current-worktree identity, feed completeness, or current truth.",
    }


def current_worktree_status(root: Path) -> dict:
    """Informational current drift; deliberately excluded from deterministic historical evidence."""
    drifted = []
    for relative, expected in PINNED_INPUTS.items():
        path = root / relative
        actual = sha256_file(path) if path.is_file() else None
        if actual != expected:
            drifted.append({"path": relative, "expected_sha256": expected, "actual_sha256": actual})
    return {"input_snapshot_commit": INPUT_SNAPSHOT_COMMIT, "matches_pinned_snapshot": not drifted,
            "drifted_files": drifted, "historical_evidence_affected": False,
            "note": "Current files are separate from the pinned reproduction. Review new changes independently; do not relabel this old evidence as current verification."}


@contextlib.contextmanager
def snapshot_workspace(root: Path):
    """Materialize pinned Git objects in a temporary directory; never edit the checkout."""
    integrity = verify_integrity(root)
    if not integrity["ok"]:
        raise InputDrift(integrity)
    if integrity["snapshot_mode"] != "git-object":
        yield root, integrity
        return
    with tempfile.TemporaryDirectory(prefix="independent-audit-snapshot-") as temporary:
        workspace = Path(temporary)
        for relative in PINNED_INPUTS:
            data = git_bytes(root, INPUT_SNAPSHOT_COMMIT, relative)
            if data is None:
                raise InputDrift(integrity)
            destination = workspace / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        yield workspace, integrity


def number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def reference_prop_candidates(rows: list[dict], key: str = "player", window: int = 10, hit: int = 9) -> list[dict]:
    """Independent reconstruction, including non-positive lines for eligibility counts."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[str(row[key])].append(row)
    out = []
    for group_key, original in groups.items():
        games = sorted(original, key=lambda row: row["date_et"])
        if len(games) < window:
            continue
        last = games[-window:]
        minutes = [number(game.get("min")) for game in last]
        minutes = [value for value in minutes if value is not None]
        if not minutes or statistics.mean(minutes) < 15.0:
            continue
        for stat in ("pts", "reb", "ast"):
            values = [number(game.get(stat)) for game in last]
            if any(value is None for value in values):
                continue
            values = [float(value) for value in values]
            line = sorted(values)[window - hit]
            clears = sum(value >= line for value in values)
            out.append({
                "player": group_key if key == "player" else last[-1].get("player", group_key),
                "team": last[-1].get("team", ""), "stat": stat.upper(), "line": line,
                "clears": clears, "window": window, "hit_rate": clears / window,
                "last10": values, "mean": round(statistics.mean(values), 2),
                "median": round(statistics.median(values), 2),
                "avg_min": round(statistics.mean(minutes), 1),
                "source_url": last[-1].get("box_url", ""),
            })
    out.sort(key=lambda row: (-row["hit_rate"], row["player"]))
    return out


def normalise_name(value: str) -> str:
    import unicodedata
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_folded = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(ascii_folded.casefold().replace(".", "").split())


def market_prop_joins(markets: Iterable[dict], screen: list[dict], ticker_key: str = "ticker") -> list[dict]:
    """Join only explicit player + PTS + strike; never infer a game or current price."""
    joins = []
    for market in markets:
        title = market.get("title") or ""
        player = title.split(":", 1)[0].strip()
        match = re.search(r":\s*(\d+(?:\.\d+)?)\s*\+", title)
        if not match or not player:
            continue
        strike = float(match.group(1))
        matched = [row for row in screen if row["stat"] == "PTS" and float(row["line"]) == strike
                   and normalise_name(row["player"]) == normalise_name(player)]
        if matched:
            joins.append({"ticker": market.get(ticker_key), "title": title, "player": player,
                          "strike": strike, "retrieved_at": market.get("retrieved_at"),
                          "yes_bid": market.get("yes_bid"), "yes_ask": market.get("yes_ask"),
                          "matches": [{"player": row["player"], "stat": row["stat"], "line": row["line"],
                                       "clears": row["clears"]} for row in matched]})
    return joins


def analyse_props(root: Path, modules: dict) -> dict:
    rows = load_csv(root / "nbaref/data/player_logs.csv")
    published = load_json(root / "multisport/data/props.json")
    candidates = reference_prop_candidates(rows)
    qualifiers = [row for row in candidates if row["line"] > 0]
    audited = modules["props"].screen(rows)
    displayed = published["screened"]

    by_name: dict[str, list[dict]] = defaultdict(list)
    by_id: dict[str, list[dict]] = defaultdict(list)
    name_ids: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        by_name[row["player"]].append(row)
        by_id[str(row["player_id"])].append(row)
        name_ids[row["player"]].add(str(row["player_id"]))
    displayed_cells = 0
    displayed_mismatches = []
    for row in displayed:
        games = sorted(by_name[row["player"]], key=lambda item: item["date_et"])[-10:]
        expected = [number(game.get(row["stat"].lower())) for game in games]
        for index, (actual, wanted) in enumerate(zip(row["last10"], expected)):
            displayed_cells += 1
            if actual != wanted:
                displayed_mismatches.append({"player": row["player"], "stat": row["stat"], "index": index,
                                             "published": actual, "csv": wanted})

    id_qualifiers = [row for row in reference_prop_candidates(rows, key="player_id") if row["line"] > 0]
    split_ids = [{"player_id": pid, "names": sorted({row["player"] for row in games})}
                 for pid, games in by_id.items() if len({row["player"] for row in games}) > 1]
    multi_id_names = {name: sorted(ids) for name, ids in name_ids.items() if len(ids) > 1}
    luka_id = "1629029"
    luka_rows = sorted(by_id[luka_id], key=lambda row: row["date_et"])
    luka_name_rows = [row for row in qualifiers if normalise_name(row["player"]) == normalise_name("Luka Dončić")]
    luka = {
        "player_id": luka_id,
        "rows_by_name": {name: len(games) for name, games in defaultdict(list, {
            name: [row for row in luka_rows if row["player"] == name] for name in {row["player"] for row in luka_rows}
        }).items()},
        "inactive_rows_by_name": {name: sum(not row.get("min") for row in luka_rows if row["player"] == name)
                                  for name in {row["player"] for row in luka_rows}},
        "last10": [{"date_et": row["date_et"], "player": row["player"], "min": row.get("min"),
                    "pts": row.get("pts"), "reb": row.get("reb"), "ast": row.get("ast")} for row in luka_rows[-10:]],
        "name_grouped_qualifiers": [{key: row[key] for key in ("player", "stat", "line", "clears")} for row in luka_name_rows],
        "id_grouped_qualifier_count": sum(normalise_name(row["player"]) == normalise_name("Luka Dončić") for row in id_qualifiers),
        "caution": "The 336 ID-grouped count is a sensitivity diagnostic, not an authoritative correction until played-game and missing-data semantics are decided.",
    }

    injury = load_json(root / "nbaref/data/injury_report.json")
    out_ids = {str(row.get("player_id")) for row in injury.get("rows", [])
               if str(row.get("status", "")).casefold() == "out" and row.get("player_id") is not None}
    unique_name_id = {name: next(iter(ids)) for name, ids in name_ids.items() if len(ids) == 1}
    injury_associations = []
    for row in qualifiers:
        pid = unique_name_id.get(row["player"])
        if pid in out_ids:
            injury_associations.append({"player_id": pid, "player": row["player"], "team": row["team"],
                                        "stat": row["stat"], "line": row["line"]})
    displayed_injury = []
    for row in displayed:
        pid = unique_name_id.get(row["player"])
        if pid in out_ids:
            displayed_injury.append({"player_id": pid, "player": row["player"], "stat": row["stat"], "line": row["line"]})

    synthetic_rows = []
    for index in range(9):
        synthetic_rows.append({"date_et": f"2026-01-{index + 1:02}", "game_id": str(index), "player_id": "synthetic",
                               "player": "Synthetic Future OUT", "team": "SYN", "min": "20", "pts": "10",
                               "reb": "0", "ast": "0", "comment": "", "box_url": "https://example.invalid/synthetic"})
    synthetic_rows.append({"date_et": "2099-01-01", "game_id": "future", "player_id": "synthetic",
                           "player": "Synthetic Future OUT", "team": "SYN", "min": "20", "pts": "10",
                           "reb": "0", "ast": "0", "comment": "OUT", "box_url": "https://example.invalid/future"})
    synthetic_screen = modules["props"].screen(synthetic_rows)

    strict = [dict(row, strict_clears=sum(value > row["line"] for value in row["last10"])) for row in qualifiers]
    markets = load_json(root / "desk/data/markets.json")["markets"]
    current_props = [row for row in markets if row.get("series_ticker") == "KXNBAPTS"]
    board = load_json(root / "data/origination/board.json")
    board_props = board["topics"].get("KXNBAPTS", [])
    current_all = market_prop_joins(current_props, qualifiers)
    current_displayed = market_prop_joins(current_props, displayed)
    board_all = market_prop_joins(board_props, qualifiers, "market_ticker")
    board_displayed = market_prop_joins(board_props, displayed, "market_ticker")
    return {
        "raw_rows": len(rows), "eligible_player_stat_histories": len(candidates),
        "qualifier_count": len(qualifiers), "published_count": published["count"],
        "independent_equals_audited": qualifiers == audited,
        "independent_top100_equals_published": qualifiers[:100] == displayed,
        "displayed_rows": len(displayed), "displayed_cells_checked": displayed_cells,
        "displayed_mismatches": displayed_mismatches,
        "strict_over": {"qualifiers_with_9_strict_clears": sum(row["strict_clears"] >= 9 for row in strict),
                        "total": len(strict), "displayed_with_9_strict_clears": sum(
                            sum(value > row["line"] for value in row["last10"]) >= 9 for row in displayed),
                        "displayed_total": len(displayed),
                        "interpretation": "All constructed second-smallest lines fail strict value>line 9/10. Kalshi X+ rules may instead make >= correct; exact offered rules must be joined."},
        "identity": {"name_grouped_qualifiers": len(qualifiers), "id_grouped_qualifiers": len(id_qualifiers),
                     "split_name_id_count": len(split_ids), "split_name_ids": split_ids,
                     "names_mapping_to_multiple_ids": multi_id_names, "luka": luka},
        "injury": {"snapshot_revision_et": injury.get("revision_et"), "snapshot_rows": len(injury.get("rows", [])),
                   "out_associated_qualifiers": len(injury_associations), "associations": injury_associations,
                   "displayed_associations": displayed_injury,
                   "engine_reads_injury_file": False,
                   "synthetic_future_out_screen": synthetic_screen,
                   "limit": "Snapshot association by stable player ID only; output lacks slate/game dates, so no precise historical exclusion is claimed."},
        "market_join": {
            "current_desk_kxnbapts_rows": len(current_props),
            "current_x_plus_rule_rows": sum("+" in (row.get("title") or "") and "+" in (row.get("rules_primary") or "") for row in current_props),
            "current_all_qualifier_matches": len(current_all), "current_displayed_matches": len(current_displayed),
            "historical_board_kxnbapts_rows": len(board_props),
            "historical_board_all_qualifier_matches": len(board_all), "historical_board_displayed_matches": len(board_displayed),
            "historical_board_matches": board_all,
            "current_rules_sample": [{key: row.get(key) for key in ("ticker", "title", "rules_primary", "yes_bid", "yes_ask", "close_time")}
                                     for row in current_props[:2]],
            "warning": "Historical board matches are not current executable prices. No live market/API response was fetched.",
        },
        "output_identity_fields": {field: any(field in row for row in displayed) for field in
                                   ("player_id", "game_id", "market_ticker", "slate_date", "yes_bid", "yes_ask")},
        "qualifiers_for_downstream": qualifiers,
    }


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx, my = math.fsum(xs) / len(xs), math.fsum(ys) / len(ys)
    xx = [x - mx for x in xs]
    yy = [y - my for y in ys]
    denominator = math.sqrt(math.fsum(x * x for x in xx) * math.fsum(y * y for y in yy))
    return math.fsum(x * y for x, y in zip(xx, yy)) / denominator if denominator else None


def reference_correlation(rows: list[dict]) -> dict:
    """Rebuild the published raw-stat, within-group z-score Pearson coefficient."""
    played = [row for row in rows if row.get("min") and row.get("season_type") == "Regular Season"]
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in played:
        groups[(str(row["player_id"]), row["team"])].append(row)
    eligible = {key: games for key, games in groups.items() if len(games) >= 8
                and statistics.fmean(float(row["min"]) for row in games) >= 15.0}
    xs, ys = [], []
    used_groups = 0
    for games in eligible.values():
        raw_x = [float(row["pts"]) for row in games]
        raw_y = [float(row["reb"]) for row in games]
        if len(games) < 3:
            continue
        mean_x, mean_y = statistics.fmean(raw_x), statistics.fmean(raw_y)
        sd_x, sd_y = statistics.pstdev(raw_x), statistics.pstdev(raw_y)
        if not sd_x or not sd_y:
            continue
        xs.extend((value - mean_x) / sd_x for value in raw_x)
        ys.extend((value - mean_y) / sd_y for value in raw_y)
        used_groups += 1
    rho = pearson(xs, ys)
    return {"transform": "Regular Season played rows; eligible (player_id, team) groups; within-group population z-scores of raw PTS and REB; pooled Pearson",
            "eligible_groups": len(eligible), "groups_used": used_groups, "n": len(xs),
            "rho_unrounded": rho, "rho_rounded_4dp": round(rho, 4) if rho is not None else None,
            "validation_limit": "This is not a strike-specific binary/tetrachoric outcome correlation."}


def reference_bivariate_copula(p1: float, p2: float, rho: float) -> float:
    """Independent Simpson integration using statistics.NormalDist, not target quadrature."""
    normal = statistics.NormalDist()
    t1, t2 = normal.inv_cdf(1.0 - p1), normal.inv_cdf(1.0 - p2)
    lower, upper, intervals = t1, 10.0, 4096
    width = (upper - lower) / intervals
    conditional_sd = math.sqrt(1.0 - rho * rho)

    def integrand(z: float) -> float:
        phi = math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
        conditional = 1.0 - normal.cdf((t2 - rho * z) / conditional_sd)
        return phi * conditional

    total = integrand(lower) + integrand(upper)
    total += 4.0 * math.fsum(integrand(lower + index * width) for index in range(1, intervals, 2))
    total += 2.0 * math.fsum(integrand(lower + index * width) for index in range(2, intervals, 2))
    return total * width / 3.0


def analyse_parlays(root: Path, modules: dict, prop_result: dict, logs: list[dict]) -> dict:
    qualifiers = prop_result["qualifiers_for_downstream"]
    published = load_json(root / "multisport/data/props.json")
    correlations = load_json(root / "nbaref/data/prop_correlations.json")
    pooled = {row["pair"]: row for row in correlations["pooled"]}
    rho = pooled["same player, same game: PTS vs REB"]["rho"]
    by_team: dict[str, list[dict]] = defaultdict(list)
    for row in qualifiers:
        by_team[row["team"]].append(row)
    selected = []
    for team, legs in list(by_team.items())[:5]:
        if len(legs) >= 2:
            selected.append({"team": team, "legs": legs[:2]})

    def signature(rows: list[dict]) -> list[dict]:
        return [{"team": row["team"], "legs": [{key: leg[key] for key in ("player", "stat", "line")} for leg in row["legs"]]}
                for row in rows]

    selection_exact = signature(selected) == signature(published["parlays"])
    copula_checks = []
    for row in selected:
        marginals = [min(float(leg["hit_rate"]), 0.95) for leg in row["legs"]]
        target = modules["props"]._bivariate_copula(marginals[0], marginals[1], rho)
        reference = reference_bivariate_copula(marginals[0], marginals[1], rho)
        copula_checks.append({"team": row["team"], "marginals": marginals, "target_unrounded": target,
                              "independent_unrounded": reference, "absolute_difference": abs(target - reference)})
    same_player_pairs = sum(len(row["legs"]) == 2 and row["legs"][0]["player"] == row["legs"][1]["player"]
                            and {row["legs"][0]["stat"], row["legs"][1]["stat"]} == {"PTS", "REB"} for row in selected)
    three_leg = modules["props"].parlay_price([{"hit_rate": 0.9}] * 3, rho)
    correlation = reference_correlation(logs)
    return {
        "published_rows": len(published["parlays"]), "selection_exact": selection_exact,
        "selected_signature": signature(selected), "same_player_pts_reb_pairs": same_player_pairs,
        "game_id_present_in_any_leg": any("game_id" in leg for row in selected for leg in row["legs"]),
        "all_use_pooled_rho": all(row["pricing"]["rho"] == rho for row in published["parlays"]),
        "published_pricing": [row["pricing"] for row in published["parlays"]],
        "pooled_rho": rho, "copula_checks": copula_checks,
        "max_copula_absolute_difference": max(row["absolute_difference"] for row in copula_checks),
        "three_leg_probe": three_leg,
        "selection_rule": "First two qualifiers from each of the first five teams; no game_id or same-player constraint.",
        "correlation_reproduction": correlation,
        "published_correlation_row": pooled["same player, same game: PTS vs REB"],
    }


def epoch(value: Any) -> int:
    return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())


def load_price_series(root: Path) -> tuple[dict[str, list[tuple[int, float]]], list[dict]]:
    desk = load_json(root / "desk/data/series.json")
    series: dict[str, list[tuple[int, float]]] = {}
    for ticker, payload in (desk.get("series") or {}).items():
        points = [(int(row[0]), float(row[1])) for row in payload.get("points") or []
                  if len(row) >= 2 and row[0] is not None and row[1] is not None]
        if points:
            series[ticker] = sorted(points)
    mission = load_json(root / "mission/data/dashboard.json")
    for ticker, points in (mission.get("series_points") or {}).items():
        if ticker not in series and points:
            series[ticker] = sorted((int(row[0]), float(row[1])) for row in points
                                    if row[0] is not None and row[1] is not None)
    markets = load_json(root / "desk/data/markets.json").get("markets") or []
    return series, markets


def reference_price_buckets(series: dict, closes: dict[str, int], buckets=(0.5, 2, 6, 24, 72, 168)) -> list[dict]:
    values: dict[float, list[float]] = {bucket: [] for bucket in buckets}
    for ticker, points in series.items():
        if ticker not in closes:
            continue
        for timestamp, price in points:
            hours = (closes[ticker] - timestamp) / 3600.0
            if hours < 0:
                continue
            for bucket in buckets:
                if hours <= bucket:
                    values[bucket].append(price)
                    break
    return [{"bucket_hours": bucket, "n": len(values[bucket]),
             "mean_price": round(statistics.mean(values[bucket]), 4) if values[bucket] else None,
             "median_price": round(statistics.median(values[bucket]), 4) if values[bucket] else None}
            for bucket in buckets]


def reference_volatility_buckets(series: dict, closes: dict[str, int], buckets=(0.5, 2, 6, 24, 72, 168)) -> list[dict]:
    returns: dict[float, list[float]] = {bucket: [] for bucket in buckets}
    for ticker, points in series.items():
        if ticker not in closes:
            continue
        for first, second in zip(points, points[1:]):
            hours = (closes[ticker] - second[0]) / 3600.0
            if hours < 0:
                continue
            for bucket in buckets:
                if hours <= bucket:
                    returns[bucket].append(second[1] - first[1])
                    break
    return [{"bucket_hours": bucket, "n": len(returns[bucket]),
             "mean_abs": round(statistics.mean(abs(value) for value in returns[bucket]), 5) if returns[bucket] else None,
             "stdev": round(statistics.pstdev(returns[bucket]), 5) if len(returns[bucket]) > 1 else (0.0 if returns[bucket] else None)}
            for bucket in buckets]


def reference_pooled_autocorr(series: dict) -> dict:
    pairs = []
    for points in series.values():
        prices = [price for _, price in points]
        returns = [second - first for first, second in zip(prices, prices[1:])]
        pairs.extend(zip(returns[:-1], returns[1:]))
    rho = pearson([pair[0] for pair in pairs], [pair[1] for pair in pairs]) if len(pairs) >= 10 else None
    return {"n_pairs": len(pairs), "pooled": round(rho, 4) if rho is not None else None,
            "pooled_unrounded": rho}


def analyse_time_price(root: Path, modules: dict) -> dict:
    series, markets = load_price_series(root)
    occurrence = {row["ticker"]: epoch(row["occurrence_datetime"]) for row in markets
                  if row.get("ticker") and row.get("occurrence_datetime")}
    actual_close = {row["ticker"]: epoch(row["close_time"]) for row in markets
                    if row.get("ticker") and row.get("close_time")}
    both = [row for row in markets if row.get("occurrence_datetime") and row.get("close_time")]
    deltas = Counter(epoch(row["close_time"]) - epoch(row["occurrence_datetime"]) for row in both)
    published = load_json(root / "multisport/data/time_price.json")
    occurrence_prices = reference_price_buckets(series, occurrence)
    close_prices = reference_price_buckets(series, actual_close)
    occurrence_volatility = reference_volatility_buckets(series, occurrence)
    target_prices = modules["time_price"].price_by_bucket(series, occurrence)
    target_volatility = modules["time_price"].volatility_by_bucket(series, occurrence)
    autocorr = reference_pooled_autocorr(series)
    target_autocorr = modules["time_price"].pooled_autocorr(series)
    intervals = Counter()
    nonpositive = 0
    for points in series.values():
        for first, second in zip(points, points[1:]):
            delta = second[0] - first[0]
            intervals[delta] += 1
            nonpositive += delta <= 0
    assigned = {}
    for label, closes in (("occurrence_datetime", occurrence), ("close_time", actual_close)):
        tickers = {ticker for ticker in series if ticker in closes}
        assigned[label] = {"market_timestamps": len(closes), "assigned_series": len(tickers),
                           "unassigned_series": len(series) - len(tickers),
                           "covered_points": sum(len(series[ticker]) for ticker in tickers)}

    prices = [0.50, 0.52, 0.51, 0.54, 0.49, 0.53, 0.48, 0.55, 0.47, 0.56, 0.46, 0.57, 0.45, 0.58]
    one_second = {"SYNTH": [(index, price) for index, price in enumerate(prices)]}
    one_hour = {"SYNTH": [(index * 3600, price) for index, price in enumerate(prices)]}
    autocorr_one_second = modules["time_price"].pooled_autocorr(one_second)
    autocorr_one_hour = modules["time_price"].pooled_autocorr(one_hour)
    alternating = [0.5 + 0.1 * (index % 2) for index in range(12)]
    volatility_probes = {}
    for step in (60, 3600):
        points = [(index * step, price) for index, price in enumerate(alternating)]
        close = points[-1][0] + step
        volatility_probes[str(step)] = modules["time_price"].volatility_by_bucket(
            {"SYNTH": points}, {"SYNTH": close}, (168,))
    return {
        "series_count": len(series), "point_count": sum(len(points) for points in series.values()),
        "market_count": len(markets), "both_timestamp_rows": len(both),
        "close_minus_occurrence_seconds": {str(key): value for key, value in sorted(deltas.items())},
        "coverage": assigned,
        "occurrence_price_buckets": occurrence_prices, "actual_close_price_buckets": close_prices,
        "occurrence_price_matches_target": occurrence_prices == target_prices,
        "occurrence_price_matches_published": occurrence_prices == published["price_by_bucket"],
        "occurrence_volatility_matches_target": occurrence_volatility == target_volatility,
        "occurrence_volatility_matches_published": occurrence_volatility == published["volatility_by_bucket"],
        "bucket_semantics": "Disjoint first matching upper bound, not cumulative buckets.",
        "autocorr": autocorr, "target_autocorr_pooled": target_autocorr["pooled"],
        "target_autocorr_n_pairs": target_autocorr["n_pairs"],
        "published_autocorr_pooled": published["autocorr"]["pooled"],
        "published_autocorr_n_pairs": published["autocorr"]["n_pairs"],
        "adjacent_pairs": sum(intervals.values()), "distinct_intervals": len(intervals),
        "interval_counts": [{"seconds": key, "count": intervals[key]} for key in sorted(intervals)],
        "most_common_intervals": [{"seconds": key, "count": value} for key, value in intervals.most_common(10)],
        "nonpositive_intervals": nonpositive,
        "elapsed_time_probe": {"prices": prices, "one_second": autocorr_one_second["pooled"],
                               "one_hour": autocorr_one_hour["pooled"],
                               "identical": autocorr_one_second == autocorr_one_hour},
        "volatility_elapsed_time_probe": {"prices": alternating, "bucket_hours": 168,
                                          "one_minute": volatility_probes["60"],
                                          "one_hour": volatility_probes["3600"],
                                          "identical": volatility_probes["60"] == volatility_probes["3600"]},
    }


def reference_time_edge_study(rows: Iterable[dict]) -> dict:
    """Separate implementation of the historical print/markout arithmetic."""
    tape: dict[str, dict[datetime, list[Decimal]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row.get("src") != "trade-print" or not str(row.get("ticker", "")).startswith("KXNBAGAME-"):
            continue
        timestamp = datetime.fromisoformat(row["quoted_at"].replace("Z", "+00:00"))
        price = Decimal(str(row["price"])) * 100
        if not timestamp.tzinfo or not 0 <= price <= 100:
            raise ValueError("Invalid trade")
        tape[row["ticker"]][timestamp].append(price)
    events: dict[str, list[float]] = defaultdict(list)
    signals = 0
    for ticker, observations in tape.items():
        points = [(timestamp, values[0] if len(set(values)) == 1 else None)
                  for timestamp, values in sorted(observations.items())]
        for (first_t, first_p), (second_t, second_p) in zip(points, points[1:]):
            if first_p is None or second_p is None:
                continue
            elapsed = (second_t - first_t).total_seconds()
            if elapsed > 60 or abs(second_p - first_p) < 10:
                continue
            signals += 1
            marks = [price for timestamp, price in points
                     if 300 <= (timestamp - second_t).total_seconds() <= 360]
            if marks and marks[0] is not None:
                direction = 1 if second_p > first_p else -1
                events[ticker.rsplit("-", 1)[0]].append(float((marks[0] - second_p) * direction))
            break
    scores = [statistics.mean(values) for values in events.values()]
    return {"signals": signals, "paired": sum(len(values) for values in events.values()),
            "games": len(scores), "continuation_cents": statistics.mean(scores) if scores else None,
            "without_best": statistics.mean(sorted(scores)[:-1]) if len(scores) > 1 else None}


def analyse_time_edge(root: Path, modules: dict) -> dict:
    tape_rows = [json.loads(line) for line in (root / "data/demo/ticks.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    prints = [row for row in tape_rows if row.get("src") == "trade-print"]
    reference = reference_time_edge_study(tape_rows)
    target = modules["time_edge"].study(tape_rows)
    groups: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in prints:
        groups[(row["ticker"], row["quoted_at"])].add(str(row["price"]))
    conflicts = [{"ticker": ticker, "quoted_at": timestamp, "prices": sorted(prices)}
                 for (ticker, timestamp), prices in groups.items() if len(prices) > 1]
    collector = (root / "src/shadow_trader.py").read_text(encoding="utf-8").splitlines()
    mapping_lines = [index + 1 for index, line in enumerate(collector) if '"quoted_at": tr.get("created_time")' in line]
    fractional = sum(bool(re.search(r"T\d\d:\d\d:\d\d\.\d+", row["quoted_at"])) for row in prints)

    forward = modules["time_edge_forward"]
    def book(timestamp: int, bid: float, spread: float = 2, size: float = 1) -> dict:
        return {"t": timestamp, "ticker": "A", "event": "E", "bid": bid, "ask": bid + spread,
                "bidSize": size, "askSize": size}
    valid_rows = [book(0, 40), book(15, 50), book(30, 51), book(330, 60)]
    valid_trades = forward.simulate(valid_rows)
    wide_rows = [book(0, 40), book(15, 50, spread=5), book(30, 51), book(330, 60)]
    thin_rows = [book(0, 40), book(15, 50, size=0.5), book(30, 51), book(330, 60)]
    wide_market = {"status": "active", "ticker": "KXNBAGAME-SYNTH-A", "event_ticker": "KXNBAGAME-SYNTH",
                   "yes_bid_dollars": "0.40", "yes_ask_dollars": "0.45",
                   "yes_bid_size_fp": "0.5", "yes_ask_size_fp": "0.5"}
    retained_quote = forward.quote(wide_market, 123)
    workflow = (root / ".github/workflows/time-edge.yml").read_text(encoding="utf-8")
    return {
        "tape_rows": len(tape_rows), "trade_prints": len(prints),
        "snapshots": sum(row.get("src") == "snapshot" for row in tape_rows),
        "print_tickers": len({row["ticker"] for row in prints}),
        "print_event_groups": len({row["ticker"].rsplit("-", 1)[0] for row in prints}),
        "same_ticker_timestamp_conflict_groups": len(conflicts), "conflict_examples": conflicts[:10],
        "fractional_second_prints": fractional,
        "collector_created_time_mapping_lines": mapping_lines,
        "reference_study": reference, "target_study": target, "exact_match": reference == target,
        "documented_abstain_reproduced": reference == {"signals": 4, "paired": 2, "games": 1,
                                                         "continuation_cents": -13.5, "without_best": None},
        "forward_valid_probe": valid_trades,
        "forward_valid_expected": [{"ticker": "A", "signal": 15, "jump": 10.0, "entry": 30,
                                    "yes": 53.0, "no": 49.0, "exit": 330, "trend": 3.0, "fade": -15.0}],
        "forward_wide_trade_count": len(forward.simulate(wide_rows)),
        "forward_thin_trade_count": len(forward.simulate(thin_rows)),
        "quote_retains_wide_thin_book": retained_quote is not None,
        "filter_reconciliation": "quote() retains observations; simulate() rejects spread>4 cents or depth<1. This matches the protocol's simulated-trade gate and is not reported as a defect.",
        "workflow_public_get_only": "urlopen(URL" in (root / "tools/time_edge_forward.py").read_text(encoding="utf-8")
                                      and "secrets." not in workflow and "place_order" not in workflow,
        "workflow_artifact_retention_days_90": "retention-days: 90" in workflow,
        "committed_forward_quotes_exist": (root / "research/time-edge/quotes.json").exists(),
        "committed_forward_report_exist": (root / "research/time-edge/report.html").exists(),
    }


def reference_step_up_bh(pvalues: list[float], alpha: float = 0.05) -> list[bool]:
    """Standard Benjamini-Hochberg step-up: reject through the largest passing rank."""
    count = len(pvalues)
    ordered = sorted(range(count), key=lambda index: pvalues[index])
    passing_ranks = [rank for rank, index in enumerate(ordered, 1) if pvalues[index] <= rank / count * alpha]
    if not passing_ranks:
        return [False] * count
    cutoff = pvalues[ordered[max(passing_ranks) - 1]]
    return [value <= cutoff for value in pvalues]


def analyse_robustness(root: Path, modules: dict) -> dict:
    hypothesis = modules["hypothesis"]
    pvalues = [0.01, 0.04, 0.04]
    target_bh = hypothesis.benjamini_hochberg(pvalues, 0.05)
    reference_bh = reference_step_up_bh(pvalues, 0.05)
    alternating = [0.01, 0.02] * 20
    critique = hypothesis.critique("SYNTHETIC-ALTERNATING", alternating, n_hypotheses=5)
    published = load_json(root / "multisport/data/hypothesis.json")
    frozen = {}
    for spec in hypothesis.HYPOTHESES:
        canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        frozen[spec["id"]] = sha256_bytes(canonical)
    build_source = (root / "multisport/engine/build.py").read_text(encoding="utf-8")
    return {
        "bh_probe": {"pvalues": pvalues, "alpha": 0.05, "target": target_bh,
                     "reference_step_up": reference_bh, "matches_reference": target_bh == reference_bh},
        "critique_probe": critique,
        "critique_has_preregistration_gate": "preregistration_frozen" in critique["gates"],
        "critique_has_walk_forward_gate": any("walk" in key for key in critique["gates"]),
        "multiple_testing_gate": critique["gates"]["multiple_testing"],
        "frozen_hashes": frozen, "published_frozen_hashes": published["frozen_hashes"],
        "frozen_hashes_match_current_specs": frozen == published["frozen_hashes"],
        "build_recomputes_hashes": "hypothesis.freeze" in build_source,
        "hash_limit": "A hash of the current spec does not prove that the spec was immutable before tips or bets.",
    }


def independent_ledger_check(ledger) -> dict:
    previous = "GENESIS"
    valid = True
    for index, entry in enumerate(ledger.entries):
        body = {key: value for key, value in entry.items() if key != "hash"}
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        valid &= entry.get("seq") == index and entry.get("prev_hash") == previous
        valid &= sha256_bytes(canonical) == entry.get("hash")
        previous = entry.get("hash")
    return {"valid": bool(valid), "entries": len(ledger.entries)}


def analyse_paper(root: Path, modules: dict) -> dict:
    paper = modules["paper"]
    zero = paper.paper_fill("SYNTH-ZERO", "yes", 0.0, 10, "audit", {"synthetic": True})
    zero_settlement = paper.settle(zero, "yes")
    negative_price = paper.paper_fill("SYNTH-NEG-PRICE", "yes", -0.5, 1, "audit", {"synthetic": True})
    negative_contracts = paper.paper_fill("SYNTH-NEG-COUNT", "yes", 0.5, -2, "audit", {"synthetic": True})
    arbitrary_side = paper.paper_fill("SYNTH-SIDE", "sideways", 0.5, 1, "audit", {"synthetic": True})
    valid = paper.paper_fill("SYNTH-SETTLE", "yes", 0.5, 2, "audit", {"synthetic": True})
    arbitrary_result = paper.settle(valid, "perhaps")
    push = paper.settle(valid, "push")

    with tempfile.TemporaryDirectory(prefix="independent-audit-ledger-") as temporary:
        ledger = paper.PaperLedger(Path(temporary) / "ledger.jsonl")
        ledger.append({"kind": "synthetic", "value": 1, "signal": {"audit": True}})
        ledger.append({"kind": "synthetic", "value": 2, "signal": {"audit": True}})
        independent_before = independent_ledger_check(ledger)
        target_before = ledger.verify()
        ledger.entries[0]["value"] = 999
        independent_after = independent_ledger_check(ledger)
        target_after = ledger.verify()
    ledger_probe = {"independent_before": independent_before, "target_before_ok": target_before["ok"],
                    "independent_detects_tamper": not independent_after["valid"],
                    "target_detects_tamper": not target_after["ok"]}

    client = modules["kalshi_client"]
    captured = {}
    def fake_http(method, path, body=None, headers=None, timeout=25):
        captured.update({"method": method, "path": path, "body": body})
        return 201, {"synthetic": True}
    with mock.patch.object(client, "signed_headers", return_value={}), mock.patch.object(client, "http_json", fake_http):
        client.place_order("SYNTH-NO-NETWORK", "yes", "1", "50", "AUDIT-NO-NETWORK")

    calls = []
    targets = {"paper_fill", "PaperLedger", "settle", "place_order"}
    for path in sorted((root / "multisport").rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
            if name in targets:
                calls.append({"path": str(path.relative_to(root)), "line": node.lineno, "call": name})
    workflow = (root / ".github/workflows/multisport.yml").read_text(encoding="utf-8")
    fee_price, fee_contracts = 0.33, 3
    raw_fee = Decimal("0.07") * Decimal(str(fee_contracts)) * Decimal(str(fee_price)) * (1 - Decimal(str(fee_price)))
    expected_fee = float(raw_fee.quantize(Decimal("0.000001"), rounding="ROUND_CEILING"))
    return {
        "zero_price_fill": {key: zero[key] for key in ("side", "price", "contracts", "notional", "fee", "cost", "status")},
        "zero_price_yes_settlement": zero_settlement,
        "negative_price_fill": {key: negative_price[key] for key in ("price", "contracts", "notional", "cost", "status")},
        "negative_contract_fill": {key: negative_contracts[key] for key in ("price", "contracts", "notional", "cost", "status")},
        "arbitrary_side_fill": {key: arbitrary_side[key] for key in ("side", "price", "contracts", "status")},
        "arbitrary_result_settlement": arbitrary_result, "push_settlement": push,
        "settlement_limit": "All fills/results are synthetic. No official final/status matching exists in settle(); scalar and market-specific push semantics are not established.",
        "ledger_probe": ledger_probe,
        "production_call_sites": calls,
        "workflow_contains_fill_or_settlement_calls": any(token in workflow for token in ("paper_fill", "PaperLedger", "settle(", "place_order(")),
        "advertised_ledger_exists": (root / "multisport/data/paper_ledger.jsonl").exists(),
        "order_capture": captured,
        "order_capture_network": "fully stubbed; signed_headers and http_json replaced; no credentials read",
        "official_time_in_force_enum": ["fill_or_kill", "good_till_canceled", "immediate_or_cancel"],
        "fee_probe": {"price": fee_price, "contracts": fee_contracts, "independent_raw_quadratic_ceil_6dp": expected_fee,
                      "target": paper.taker_fee(fee_price, fee_contracts),
                      "matches": expected_fee == paper.taker_fee(fee_price, fee_contracts),
                      "limit": "Official account-precision rounding fees, per-order rebate accumulation, and exact market/series multipliers are not modeled here."},
        "all_probes_synthetic": True,
    }


def sanitise_text(value: str) -> str:
    value = re.sub(r"(KALSHI-ACCESS-(?:KEY|SIGNATURE|TIMESTAMP)|KALSHI_(?:KEY_ID|PRIVATE_KEY)|Authorization)\s*[:=]\s*[^\s]+",
                   r"\1=[REDACTED]", value, flags=re.IGNORECASE)
    value = re.sub(r"-----BEGIN [^-]+-----.*?-----END [^-]+-----", "[REDACTED KEY]", value, flags=re.DOTALL)
    return value[-4000:]


def auth_workflow_probe(root: Path) -> dict:
    """Run only the missing-credential branch with imports stubbed and network blocked."""
    import textwrap
    workflow = (root / ".github/workflows/kalshi-auth-check.yml").read_text(encoding="utf-8")
    marker = "python3 - <<'PY'\n"
    if marker not in workflow:
        return {"extracted": False}
    code = textwrap.dedent(workflow.split(marker, 1)[1].split("\n          PY", 1)[0])
    with tempfile.TemporaryDirectory(prefix="independent-audit-auth-") as temporary:
        temp = Path(temporary)
        primitives = temp / "cryptography/hazmat/primitives"
        primitives.mkdir(parents=True)
        for package in (temp / "cryptography", temp / "cryptography/hazmat", primitives):
            (package / "__init__.py").write_text("", encoding="utf-8")
        (primitives / "serialization.py").write_text(
            "def load_pem_private_key(*args, **kwargs):\n    raise RuntimeError('cryptography stub called')\n", encoding="utf-8")
        (temp / "sitecustomize.py").write_text(NETWORK_BLOCK_SNIPPET, encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONPATH": str(temp),
               "PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C"}
        result = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, text=True,
                                capture_output=True, timeout=15)
    output = sanitise_text(result.stdout + result.stderr)
    return {"extracted": True, "returncode": result.returncode, "output": output,
            "missing_credentials_skip_exit_zero": result.returncode == 0 and "AUTH_CHECK: SKIPPED" in result.stdout,
            "network_block_was_installed": True, "network_block_was_triggered": "NETWORK_BLOCKED_BY_INDEPENDENT_AUDIT" in output,
            "credential_environment_supplied": False, "cryptography_stubbed": True,
            "interpretation": "SKIPPED with exit 0 is not authentication success; no current auth outcome is inferred."}


def run_existing_tests(root: Path) -> list[dict]:
    commands = [
        ["python3", "-m", "unittest", "discover", "-s", "multisport/tests", "-v"],
        ["python3", "-m", "unittest", "tests.test_time_edge", "-v"],
    ]
    results = []
    with tempfile.TemporaryDirectory(prefix="independent-audit-tests-") as temporary:
        Path(temporary, "sitecustomize.py").write_text(NETWORK_BLOCK_SNIPPET, encoding="utf-8")
        env = {key: value for key, value in os.environ.items() if not key.startswith("KALSHI")}
        env.update({"PYTHONPATH": temporary, "PYTHONDONTWRITEBYTECODE": "1"})
        for command in commands:
            result = subprocess.run(command, cwd=root, env=env, text=True, capture_output=True, timeout=120)
            output = sanitise_text(result.stdout + result.stderr)
            match = re.search(r"Ran (\d+) tests?", output)
            row = {"command": " ".join(command), "returncode": result.returncode,
                   "tests_run": int(match.group(1)) if match else None,
                   "network_block_installed": True, "credential_variables_removed": True,
                   "status": "pass" if result.returncode == 0 else "fail"}
            if result.returncode:
                row["sanitised_tail"] = output
            results.append(row)
    return results


def analyse_ui(root: Path) -> dict:
    app = (root / "multisport/app.js").read_text(encoding="utf-8")
    live = (root / "multisport/live.html").read_text(encoding="utf-8")
    props_page = (root / "multisport/props.html").read_text(encoding="utf-8")
    dashboard = load_json(root / "multisport/data/dashboard.json")
    published_props = load_json(root / "multisport/data/props.json")
    time_price = load_json(root / "multisport/data/time_price.json")
    registry_source = (root / "multisport/engine/series_registry.py").read_text(encoding="utf-8")
    markets = load_json(root / "desk/data/markets.json")["markets"]
    board = load_json(root / "data/origination/board.json")
    sharp_moves = time_price.get("sharp_moves") or []
    html = "\n".join(path.read_text(encoding="utf-8") for path in (root / "multisport").glob("*.html"))
    return {
        "sharp_move_count": time_price.get("sharp_moves_ge_0_10"), "sharp_move_rows": len(sharp_moves),
        "sharp_moves_with_source_url": sum(bool(row.get("source_url") or row.get("official_source_url")) for row in sharp_moves),
        "sharp_move_cause_label_unverified_in_app": "cause UNVERIFIED" in app and "UNVERIFIED" in app,
        "chart_uses_bucket_means": "DATA.time_price.price_by_bucket" in app,
        "chart_uses_raw_series": bool(re.search(r"DATA\.series(?![A-Za-z0-9_])", app)) or "DATA.time_price.raw_series" in app,
        "ticker_selector_elements": len(re.findall(r"<select\b", html, flags=re.IGNORECASE)),
        "live_claims_all_history": "seconds → all history" in live,
        "live_claims_topic_grouping": "events grouped by topic" in live,
        "live_claims_resolution_tracking": "resolution tracked until YES/NO" in live,
        "resolution_table_present": "resolution-table" in live or "resolution-table" in app,
        "depth_ladder_present": "depth-ladder" in live or "depth-ladder" in app,
        "dashboard_top_level_keys": sorted(dashboard),
        "props_page_render_slice": 60 if "DATA.props.screened.slice(0, 60)" in app else None,
        "published_props_rows": len(published_props["screened"]), "full_qualifier_count": published_props["count"],
        "props_page_claims_full_list": "ranked list below is the full screen" in props_page,
        "draftkings_unverified_label": "DraftKings lines UNVERIFIED" in props_page,
        "unverified_registry_series": [row["series"] for row in dashboard.get("series_registry", []) if row.get("status") == "UNVERIFIED"],
        "registry_claims_281": "281 open NBA contracts" in registry_source,
        "current_desk_market_rows": len(markets),
        "board_declared_markets": board.get("market_count"), "board_actual_topic_rows": sum(len(rows) for rows in board["topics"].values()),
        "board_declared_topics": board.get("topic_count"), "board_actual_topics": len(board["topics"]),
        "board_generated_at": board.get("generated_at"),
        "verified_definition_is_committed_snapshot": "VERIFIED only when a\ncommitted snapshot" in registry_source or "VERIFIED only when a committed snapshot" in registry_source,
    }


def finding(identifier: str, title: str, severity: str, summary: str, pointer: str,
            request: str | None = None, sources: list[str] | None = None, owner: str | None = None) -> dict:
    return {"id": identifier, "title": title, "severity": severity, "summary": summary,
            "evidence_pointer": pointer, "requested_change": request,
            "source_ids": sources or [], "owner": owner}


def build_findings(a: dict, integrity: dict) -> tuple[dict, list[dict]]:
    props, parlays = a["props"], a["parlays"]
    tp, te, paper = a["time_price"], a["time_edge"], a["paper"]
    robustness, auth, ui = a["robustness"], a["auth_probe"], a["ui"]
    defects = [
        finding("D-01", "Prop screen is self-constructed and is not joined to exact offered markets, rules, prices, or slate dates", "high",
                f"Independent reconstruction gives {props['qualifier_count']} positive lines; strict value>line 9/10 passes {props['strict_over']['qualifiers_with_9_strict_clears']}/{props['strict_over']['total']} (displayed {props['strict_over']['displayed_with_9_strict_clears']}/{props['strict_over']['displayed_total']}). Current desk KXNBAPTS has {props['market_join']['current_desk_kxnbapts_rows']} rows and {props['market_join']['current_all_qualifier_matches']} exact player/PTS/strike joins; the historical board has {props['market_join']['historical_board_all_qualifier_matches']} all-qualifier joins and {props['market_join']['historical_board_displayed_matches']} displayed join. Committed Kalshi rules say X+, so >= may be valid there; strict-over failure is a semantics sensitivity, not a universal loss rule.",
                "/analysis/props/market_join",
                "Join every candidate to market/event ticker, game ID, slate date, exact strike and rules, and timestamped bid/ask. Define equality/push behavior per offered market before claiming a 9/10 edge; label historical board joins as non-current.",
                ["SRC-KALSHI-LIFECYCLE", "SRC-DK-GENERAL", "SRC-DK-BASKETBALL"], "PR #138 owner"),
        finding("D-02", "The prop engine has no as-of or injury eligibility gate", "high",
                f"A synthetic 2099 row marked OUT still qualifies. The unchanged injury snapshot has {props['injury']['out_associated_qualifiers']} OUT-associated constructed rows by stable player ID, including {len(props['injury']['displayed_associations'])} displayed rows (Aaron Wiggins AST; Coby White REB/AST). The engine does not read the injury file. No precise historical game exclusion is inferred because slate/game dates are absent.",
                "/analysis/props/injury",
                "Add an explicit as-of timestamp, stable player/game IDs, played-game/missing-data semantics, and a dated injury-status join; add future-row and OUT regression tests.",
                ["SRC-NBA-INJURY"], "PR #138 owner"),
        finding("D-03", "Name-based identity grouping changes the prop population", "medium",
                f"Name grouping yields {props['identity']['name_grouped_qualifiers']} qualifiers versus {props['identity']['id_grouped_qualifiers']} in the stable-ID sensitivity diagnostic; {props['identity']['split_name_id_count']} IDs have multiple name spellings. Luka Dončić (1629029) has played/inactive rows split across accented/unaccented names and changes qualifier behavior. The 336 figure is not an authoritative correction until missing-data semantics are decided.",
                "/analysis/props/identity",
                "Group by stable player ID, preserve name variants as aliases, and decide whether inactive/blank rows end a played-game window rather than silently dropping or qualifying them.",
                ["SRC-NBA-BOX"], "PR #138 owner"),
        finding("D-04", "Published parlay legs and the pooled rho do not establish the advertised same-game dependence model", "high",
                f"All {parlays['published_rows']} selections reproduce, but {parlays['same_player_pts_reb_pairs']}/{parlays['published_rows']} are same-player PTS/REB pairs; selection is same-team only and game_id is absent. Every row uses pooled rho={parlays['pooled_rho']}, independently reproduced from within-group z-scored raw PTS/REB Pearson input (n={parlays['correlation_reproduction']['n']}), not strike-specific binary outcomes.",
                "/analysis/parlays",
                "Select explicit same-game legs with game/market IDs and estimate the dependence parameter for the actual binary strike outcomes on leakage-free training data; otherwise withhold rho-adjusted prices.",
                ["SRC-NBA-BOX"], "PR #138 owner"),
        finding("D-05", "Three-or-more-leg pricing labels the naive product as rho-adjusted", "medium",
                f"Synthetic three-leg probe returns naive={parlays['three_leg_probe']['naive']}, rho_adjusted={parlays['three_leg_probe']['rho_adjusted']}, rho={parlays['three_leg_probe']['rho']}; no approximation warning is present in the returned pricing object.",
                "/analysis/parlays/three_leg_probe",
                "Return rho_adjusted=null with an explicit unsupported-leg-count flag for 3+ legs, or implement and validate the multivariate model.",
                [], "PR #138 owner"),
        finding("D-06", "Robustness/publication gates fail open", "high",
                f"BH probe target={robustness['bh_probe']['target']} versus step-up reference={robustness['bh_probe']['reference_step_up']}. critique() hard-codes multiple_testing pass and has no preregistration or walk-forward gate; 40 alternating PnLs [0.01,0.02] produce net=${robustness['critique_probe']['net']}, z={robustness['critique_probe']['z']}, publishable={robustness['critique_probe']['publishable']}.",
                "/analysis/robustness",
                "Implement true BH step-up and fail closed on missing preregistration, multiple-testing, walk-forward, and freshness evidence; add the alternating-PnL and tied-pvalue counterexamples as tests.",
                [], "PR #138 owner"),
        finding("D-07", "Synthetic paper fills and settlement accept invalid economic inputs without official-result binding", "high",
                f"A zero-price 10-contract YES fill costs ${paper['zero_price_fill']['cost']} and synthetic YES settlement produces +${paper['zero_price_yes_settlement']['pnl']} PnL. Negative prices/counts, arbitrary sides, and arbitrary results are accepted. push returns notional but leaves PnL={paper['push_settlement']['pnl']} after fees. These are synthetic probes, not executed trades.",
                "/analysis/paper",
                "Validate finite 0<price<1, positive integer contracts, yes/no sides and recognized results; bind settlement to official market/status/result IDs and define binary versus scalar/push behavior before use.",
                ["SRC-KALSHI-SETTLEMENT", "SRC-NBA-BOX"], "PR #138 owner"),
        finding("D-08", "The latent order client sends an invalid time_in_force value", "high",
                f"Fully stubbed capture shows POST {paper['order_capture']['path']} with time_in_force={paper['order_capture']['body']['time_in_force']!r}; the official enum is {paper['official_time_in_force_enum']}. No network or order was used, and no production caller was found.",
                "/analysis/paper/order_capture",
                "Use the exact official enum (good_till_canceled for GTC), validate the response/remaining_count, and keep the path disabled until an owned, capped, read-only-reviewed execution workflow exists.",
                ["SRC-KALSHI-ORDER"], "PR #138 owner"),
        finding("D-09", "Portfolio execution/settlement documentation is not wired to the workflow", "high",
                f"AST scan found {len(paper['production_call_sites'])} production calls to paper_fill/PaperLedger/settle/place_order; advertised ledger exists={paper['advertised_ledger_exists']}; multisport workflow contains fill/settlement calls={paper['workflow_contains_fill_or_settlement_calls']}. The workflow only tests/builds/commits snapshots. This is a latent documentation/wiring gap, not evidence that an order ran.",
                "/analysis/paper/production_call_sites",
                "Either implement an owned, explicitly dispatched, capped paper-only evaluation/append/settlement path with evidence, or remove the claims until it exists; never imply signed orders from the auth-check workflow.",
                ["SRC-KALSHI-ORDER"], "PR #138 owner"),
        finding("D-10", "occurrence_datetime is used as trading close and materially changes time-price buckets", "high",
                f"All {tp['both_timestamp_rows']} markets with both timestamps have close_time-occurrence_datetime values {tp['close_minus_occurrence_seconds']} seconds (45 hours). Using actual close_time changes 6h n {tp['occurrence_price_buckets'][2]['n']}→{tp['actual_close_price_buckets'][2]['n']}, 24h {tp['occurrence_price_buckets'][3]['n']}→{tp['actual_close_price_buckets'][3]['n']}, 72h {tp['occurrence_price_buckets'][4]['n']}→{tp['actual_close_price_buckets'][4]['n']}, and 168h {tp['occurrence_price_buckets'][5]['n']}→{tp['actual_close_price_buckets'][5]['n']}.",
                "/analysis/time_price",
                "Use the officially defined trading close_time (with revision history), keep occurrence/start time as a separate field, and regenerate all time-to-close claims from the corrected timestamp.",
                ["SRC-KALSHI-LIFECYCLE"], "PR #138 owner"),
        finding("D-11", "Pooled autocorrelation and volatility are not elapsed-time normalized", "medium",
                f"{tp['adjacent_pairs']} adjacent pairs span {tp['distinct_intervals']} distinct intervals; autocorr pools {tp['autocorr']['n_pairs']} return pairs. Identical synthetic prices one second versus one hour apart both return {tp['elapsed_time_probe']['one_second']}; raw 0.10 alternating moves over one versus 60 minutes produce identical bucket volatility={tp['volatility_elapsed_time_probe']['one_minute']}.",
                "/analysis/time_price/elapsed_time_probe",
                "Stratify by observed sampling interval, use elapsed-time returns/volatility per minute, and avoid a single pooled fixed-interval interpretation across mixed cadences.",
                [], "PR #138 owner"),
        finding("D-12", "Missing auth credentials produce a successful SKIPPED workflow result", "medium",
                f"Network-blocked, credential-free probe returned exit {auth['returncode']} with {auth['output'].strip()!r}. SKIPPED/exit 0 is not authentication success; the current PR #138 auth outcome remains unknown.",
                "/analysis/auth_probe",
                "Exit nonzero (or a distinct blocked status) when secrets are absent and require an explicit AUTH_CHECK: SUCCEEDED log tied to run ID, commit, and timestamp before reporting auth success.",
                ["SRC-KALSHI-KEYS", "SRC-KALSHI-ENV"], "PR #138 owner"),
        finding("D-13", "The Live view does not implement its advertised raw-history/topic/resolution/depth views", "medium",
                f"Chart uses bucket means={ui['chart_uses_bucket_means']}, raw series={ui['chart_uses_raw_series']}; ticker selectors={ui['ticker_selector_elements']}; all-history/topic/resolution claims={ui['live_claims_all_history']}/{ui['live_claims_topic_grouping']}/{ui['live_claims_resolution_tracking']}; resolution table={ui['resolution_table_present']}, depth ladder={ui['depth_ladder_present']}.",
                "/analysis/ui",
                "Wire selectable raw timestamp/close histories and the advertised topic/resolution/depth data, or narrow the page text to the bucket aggregates actually rendered.",
                [], "PR #138 owner"),
        finding("D-14", "The props page claims a full auditable list but truncates both snapshot and rendering", "low",
                f"Full qualifiers={ui['full_qualifier_count']}, published snapshot rows={ui['published_props_rows']}, browser slice={ui['props_page_render_slice']}; page claims full list={ui['props_page_claims_full_list']}. Displayed rows also lack player_id/game_id/market_ticker/slate_date/yes_bid/yes_ask fields.",
                "/analysis/ui",
                "Publish the complete snapshot or a documented paginated export with stable IDs and market joins; correct the full-list wording and add count reconciliation tests.",
                [], "PR #138 owner"),
        finding("D-15", "Registry evidence contains a stale desk-market count", "low",
                f"Registry text claims 281 open NBA contracts while the pinned desk file has {ui['current_desk_market_rows']} market rows. The separate older board does reconcile to {ui['board_actual_topic_rows']} rows/{ui['board_actual_topics']} topics generated {ui['board_generated_at']}; VERIFIED is defined from committed snapshots, not fresh current metadata.",
                "/analysis/ui",
                "Generate registry evidence counts from the pinned files, record each snapshot timestamp, and rename current-looking VERIFIED labels to committed-snapshot verification unless a fresh fetch is joined.",
                ["SRC-KALSHI-LIFECYCLE"], "PR #138 owner"),
        finding("D-16", "Historical tape timestamp conflicts prevent a unique print sequence", "medium",
                f"The tape has {te['trade_prints']} prints, {te['fractional_second_prints']} with fractional seconds, and {te['same_ticker_timestamp_conflict_groups']} same-ticker/quoted_at groups with conflicting prices; study suppresses ambiguous points. Collector maps created_time to quoted_at at lines {te['collector_created_time_mapping_lines']}. This is a provenance/data-quality finding, not proof of fabricated trades.",
                "/analysis/time_edge",
                "Preserve exchange trade IDs, raw timestamps and ingestion sequence; define duplicate/conflict resolution and verify completeness against public trade history before interpreting markouts.",
                ["SRC-KALSHI-TRADES", "SRC-KALSHI-HISTORY"], "PR #135 owner"),
        finding("D-17", "The fee implementation stops before documented account-level rounding/rebate mechanics", "medium",
                f"The raw quadratic ceil-6dp probe matches ({paper['fee_probe']['independent_raw_quadratic_ceil_6dp']}), but account-precision rounding fees, per-order rebate accumulation, and exact market/series multipliers are not modeled. Exact dollar impact is unverified without the specific account/market fee evidence.",
                "/analysis/paper/fee_probe",
                "Join exact series/market fee rules and account precision, model rounding/rebates per order, and reconcile simulated fees to official fee responses before calling PnL fee-complete.",
                ["SRC-KALSHI-FEES", "SRC-KALSHI-FEE-SCHEDULE", "SRC-KALSHI-SERIES-FEES"], "PR #138 owner"),
    ]

    tape_blobs = set(integrity["tape_blob_by_commit"].values())
    passes = [
        finding("P-01", "PR #135 historical arithmetic independently reproduces", "info",
                f"Separate reference implementation exactly matches target and documented abstain: {te['reference_study']}. This validates arithmetic only, not executable quotes, causation, or forward profitability.", "/analysis/time_edge/reference_study", sources=["SRC-KALSHI-TRADES"]),
        finding("P-02", "Pinned snapshot integrity and tape identity reproduce", "info",
                f"All {len(integrity['files'])} pinned input hashes match; reviewed merge commits are ancestors. Tape blob set across base/PR #135/PR #138/input snapshot/analysis HEAD has {len(tape_blobs)} unique value(s): {sorted(tape_blobs)}. No pinned audited file changed between the two main comparison commits.", "/integrity"),
        finding("P-03", "Prop counts and displayed raw values independently reproduce", "info",
                f"Raw rows={props['raw_rows']}, eligible player-stat histories={props['eligible_player_stat_histories']}, positive qualifiers={props['qualifier_count']}; independent full output equals audited={props['independent_equals_audited']} and top100 equals published={props['independent_top100_equals_published']}. Displayed CSV cells matched={props['displayed_cells_checked'] - len(props['displayed_mismatches'])}/{props['displayed_cells_checked']}.", "/analysis/props"),
        finding("P-04", "One official NBA box-score spot check matched", "info",
                "Separate external fetch of game 0022600383 matched Aaron Wiggins 2 PTS/0 REB/1 AST/11:18, ATL 122–DEN 115, final status and quarter sums. This is one-row/one-game verification, not blanket validation of all logs; the offline auditor does not rerun the fetch.", "/analysis/manual_observations/nba_box_sample", sources=["SRC-NBA-BOX"]),
        finding("P-05", "Parlay selection and two-leg copula arithmetic reproduce", "info",
                f"Selection exact={parlays['selection_exact']} for all {parlays['published_rows']} rows; maximum independent Simpson versus target two-leg copula absolute difference={parlays['max_copula_absolute_difference']:.10g}. This numerical pass does not validate leg assignment or rho provenance.", "/analysis/parlays/copula_checks"),
        finding("P-06", "Published raw-stat correlation arithmetic reproduces", "info",
                f"Independent within-(player_id,team) z-score Pearson gives rho={parlays['correlation_reproduction']['rho_rounded_4dp']}, n={parlays['correlation_reproduction']['n']}, groups={parlays['correlation_reproduction']['groups_used']}, matching the published row. It remains raw-stat correlation, not binary strike dependence.", "/analysis/parlays/correlation_reproduction"),
        finding("P-07", "Committed occurrence-based time-price arithmetic reproduces", "info",
                f"Independent series load gives {tp['series_count']} series/{tp['point_count']} points; occurrence price and volatility buckets match target/published={tp['occurrence_price_matches_published']}/{tp['occurrence_volatility_matches_published']}; pooled autocorr={tp['autocorr']['pooled']} on {tp['autocorr']['n_pairs']} pairs matches target/published={tp['target_autocorr_pooled']}/{tp['published_autocorr_pooled']}. The timestamp defect is separate.", "/analysis/time_price"),
        finding("P-08", "Synthetic ledger hash chaining and tamper detection work", "info",
                f"Independent chain valid before tamper={paper['ledger_probe']['independent_before']['valid']}; independent and target both detect tamper={paper['ledger_probe']['independent_detects_tamper']}/{paper['ledger_probe']['target_detects_tamper']}. No production ledger is implied.", "/analysis/paper/ledger_probe"),
        finding("P-09", "Published hypothesis hashes match current canonical specs", "info",
                f"Independent SHA-256 recomputation matches={robustness['frozen_hashes_match_current_specs']}; build recomputes hashes={robustness['build_recomputes_hashes']}. This does not prove pre-tip immutability.", "/analysis/robustness/frozen_hashes"),
        finding("P-10", "Forward simulation's controlled price/cost/filter arithmetic passes", "info",
                f"Valid book probe returns {te['forward_valid_probe']} with trend=3/fade=-15 as independently calculated; wide and thin simulations produce {te['forward_wide_trade_count']}/{te['forward_thin_trade_count']} trades. quote() retains wide/thin observations while simulate() rejects them, reconciled with the protocol rather than reported as a defect. Workflow uses public GETs and 90-day artifacts.", "/analysis/time_edge/forward_valid_probe"),
        finding("P-11", "Existing audited unit suites pass", "info",
                "; ".join(f"{row['command']}: {row['status']} ({row['tests_run']} tests)" for row in a["existing_tests"]) + ". These tests do not cover the counterexamples above.", "/analysis/existing_tests"),
        finding("P-12", "Adversarial non-findings were explicitly reconciled", "info",
                "Desk candlestick point index 1 is close; time-price buckets are disjoint first-upper-bound buckets, not cumulative; both Kalshi demo hosts are officially supported; subsecond/conflicting timestamps are provenance concerns rather than proof of fabrication; quote retention versus simulate filtering is not called a defect.", "/analysis/non_findings", sources=["SRC-KALSHI-ENV"]),
        finding("P-13", "Several uncertain labels are honestly exposed in the UI", "info",
                f"All {ui['sharp_move_rows']} sharp-move rows lack contemporaneous source links, but the app labels causes UNVERIFIED={ui['sharp_move_cause_label_unverified_in_app']}; DraftKings lines and NFL/NCAA game series are also labeled UNVERIFIED in the audited pages. Missing evidence remains missing.", "/analysis/ui"),
    ]

    missing = [
        finding("M-01", "Current PR #138 authentication outcome is unverified", "evidence-gap",
                "Sanitized Actions log retrieval for run 50413584411 failed with GitHub HTTP 403 API rate limiting at 2026-12-19T00:01:56Z. No success/failure inference is made; connector enablement and historical auth_ok artifacts are not credentials validation.",
                "/analysis/manual_observations/actions_auth", "Provide a sanitized log with explicit AUTH_CHECK: SUCCEEDED, run ID, commit and timestamp; SKIPPED is insufficient.", ["SRC-KALSHI-KEYS"]),
        finding("M-02", "No committed prospective Q1 quotes/report exists", "evidence-gap",
                f"Committed forward quotes={te['committed_forward_quotes_exist']}, report={te['committed_forward_report_exist']}; workflow artifacts expire after 90 days. Forward performance is therefore unaudited even though controlled simulation arithmetic passes.",
                "/analysis/time_edge", "Attach an immutable prospective quotes/report snapshot with protocol hash, collection timestamps, errors and event-clustered holdout results.", []),
        finding("M-03", "Exact offered player-prop market/price/rule evidence is absent", "evidence-gap",
                f"Current desk exact joins={props['market_join']['current_all_qualifier_matches']}; historical board joins={props['market_join']['historical_board_all_qualifier_matches']} are not live prices. No current DraftKings bet-slip price or live Kalshi market/API response was fetched.",
                "/analysis/props/market_join", "Add timestamped exact market/bet-slip responses and rule text joined by stable player/game/strike IDs.", ["SRC-DK-PROPS", "SRC-KALSHI-LIFECYCLE"]),
        finding("M-04", "As-of injury and played-game history cannot be reconstructed from displayed props", "evidence-gap",
                "Displayed rows lack slate/game dates and player IDs; the committed injury PDF was not independently re-read. Stable-ID snapshot associations do not prove what status was known before any historical game.",
                "/analysis/props/injury", "Preserve slate/as-of timestamps, stable IDs, injury PDF hash/revision and played/inactive semantics for each screened row.", ["SRC-NBA-INJURY"]),
        finding("M-05", "Pre-tip preregistration and walk-forward evidence is absent", "evidence-gap",
                "Current-spec hashes match, but no immutable pre-tip timestamp, prospective settled-trade ledger, walk-forward input, or strike-specific binary dependence study was found.",
                "/analysis/robustness", "Supply timestamped frozen specs before data/tips, versioned training/holdout splits, and settled official-result evidence.", []),
        finding("M-06", "No production paper fill/settlement ledger evidence exists", "evidence-gap",
                f"Advertised ledger exists={paper['advertised_ledger_exists']}; no production call sites were found. Synthetic ledger and settlement probes are not account history.",
                "/analysis/paper", "If paper trading is claimed, provide the append-only ledger, signal/spec hashes, official result IDs, fee evidence and independent chain verification.", []),
        finding("M-07", "Sharp-move catalysts lack contemporaneous official evidence", "evidence-gap",
                f"{ui['sharp_move_rows']} sharp moves have {ui['sharp_moves_with_source_url']} contemporaneous source links. UNVERIFIED labels are appropriate; no causal story is supported.",
                "/analysis/ui", "Join timestamped official game/injury/market artifacts inside each move window, or leave cause null/UNVERIFIED.", ["SRC-NBA-INJURY"]),
        finding("M-08", "Committed VERIFIED snapshots are not current live verification", "evidence-gap",
                f"Registry explicitly uses committed snapshots; desk has {ui['current_desk_market_rows']} rows and the older board was generated {ui['board_generated_at']}. No fresh competition metadata, close_time revision, finalized state or result was fetched.",
                "/analysis/ui", "Record a fresh public GET response and retrieval timestamp before using VERIFIED as a current/live claim.", ["SRC-KALSHI-LIFECYCLE"]),
        finding("M-09", "Official NBA log verification is only a spot check", "evidence-gap",
                "One official box score matched; all 13,954 committed rows were not independently re-fetched. URL presence and matching displayed last-10 cells do not prove source completeness or accuracy.",
                "/analysis/manual_observations/nba_box_sample", "Retain official response hashes and verification status per game; expand independent box-score checks before calling the full log verified.", ["SRC-NBA-BOX"]),
        finding("M-10", "External connector state is not audit evidence", "evidence-gap",
                "Eight named connectors reported enabled and GitHub reported unsupported during tool discovery; no connector objects were read or written and no connector credentials were validated.",
                "/analysis/manual_observations/connectors", "Use only explicitly authorized, relevant source objects with recorded IDs and timestamps; do not treat enablement as verification.", []),
    ]

    unverified = [
        finding("U-01", "Exact DraftKings offered player-prop rules remain unverified", "unverified-rule",
                "General pages support push-not-win/loss language and official-box-score participation, but the fetched general page was West Virginia-specific and market/bet-slip language can control. No exact offered player line/price/rule was joined.",
                "/analysis/manual_observations/official_rule_reviews", "Retrieve the exact event/market/bet-slip rules for equality, participation, injury, voiding and settlement.", ["SRC-DK-GENERAL", "SRC-DK-BASKETBALL", "SRC-DK-PROPS"]),
        finding("U-02", "Exact Kalshi fee amounts for any proposed order remain unverified", "unverified-rule",
                "Official rounding mechanics are documented, but exact market/series multipliers, account precision and rebates were not joined to a current order/market response.",
                "/analysis/paper/fee_probe", "Fetch public series/market fee data and account-specific precision through an authorized read-only path; never infer exact fees from the quadratic alone.", ["SRC-KALSHI-FEES", "SRC-KALSHI-FEE-SCHEDULE", "SRC-KALSHI-SERIES-FEES"]),
        finding("U-03", "Current offered Kalshi rules, prices and lifecycle states remain unverified", "unverified-rule",
                "Committed X+ prop rules show why >= may be valid for those snapshot markets; they do not establish current rules or prices. Official docs say close_time may move and finalized is terminal, but no current ticker state was fetched.",
                "/analysis/props/market_join", "Join current public market/rule/response snapshots by ticker and retrieval time; inspect remaining_count after any future authorized order, though none is requested here.", ["SRC-KALSHI-LIFECYCLE", "SRC-KALSHI-ORDER"]),
        finding("U-04", "Tape conflict ordering and completeness remain unresolved", "unverified-rule",
                "Official docs identify trades_created_ts as trade fill time and created_time as a trade timestamp, but do not resolve this tape's 100 conflicting same-ticker/timestamp groups, fractional-second ordering, or live/historical completeness.",
                "/analysis/time_edge", "Obtain raw trade IDs/public trade history and document exchange/collector ordering and duplicate semantics; do not infer fabrication.", ["SRC-KALSHI-TRADES", "SRC-KALSHI-HISTORY"]),
        finding("U-05", "Generic push/scalar settlement mapping is not established for the synthetic engine", "unverified-rule",
                "Official binary YES/NO winners receive $1 per contract and scalar settlement differs. The engine's generic push branch and arbitrary result strings have no official market/result binding; no exact scalar or market-specific push rule was joined.",
                "/analysis/paper", "Define settlement per official market type/result and reject unsupported results rather than applying a generic push payout.", ["SRC-KALSHI-SETTLEMENT"]),
    ]
    categories = {"reproduced_defects": defects, "independent_passes": passes,
                  "missing_evidence": missing, "unverified_official_rules": unverified}
    evidence_owners = {
        "M-01": "PR #138 owner", "M-02": "PR #135 owner", "M-03": "PR #138 owner",
        "M-04": "PR #138 owner", "M-05": "PR #138 owner", "M-06": "PR #138 owner",
        "M-07": "PR #138 owner", "M-08": "PR #138 owner", "M-09": "shared nbaref owner",
        "M-10": "shared owner", "U-01": "PR #138 owner", "U-02": "PR #138 owner",
        "U-03": "PR #138 owner", "U-04": "PR #135 owner", "U-05": "PR #138 owner",
    }
    for row in missing + unverified:
        row["owner"] = evidence_owners[row["id"]]
    requests = [{"id": row["id"], "owner": row["owner"] or "shared owner", "request": row["requested_change"],
                 "source_finding": row["id"]} for row in defects + missing + unverified if row["requested_change"]]
    return categories, requests


def _run_audit_at_snapshot(root: Path, integrity: dict) -> dict:
    modules = load_audited_modules(root)
    logs = load_csv(root / "nbaref/data/player_logs.csv")
    prop_full = analyse_props(root, modules)
    qualifiers = prop_full.pop("qualifiers_for_downstream")
    prop_full["qualifiers_for_downstream"] = {"omitted_from_json": True, "count": len(qualifiers),
                                               "reason": "Full rows remain reproducible from pinned CSV; downstream parlay analysis used them in memory."}
    # analyse_parlays expects the in-memory rows, so attach temporarily under a private key.
    prop_for_parlays = dict(prop_full)
    prop_for_parlays["qualifiers_for_downstream"] = qualifiers
    parlays = analyse_parlays(root, modules, prop_for_parlays, logs)
    analysis = {
        "props": prop_full,
        "parlays": parlays,
        "time_price": analyse_time_price(root, modules),
        "time_edge": analyse_time_edge(root, modules),
        "robustness": analyse_robustness(root, modules),
        "paper": analyse_paper(root, modules),
        "auth_probe": auth_workflow_probe(root),
        "ui": analyse_ui(root),
        "manual_observations": {
            "actions_auth": {"run_id": "50413584411", "url": "https://github.com/itchywonton558-del/Zencoryx2/actions/runs/50413584411",
                             "last_attempt_at": "2026-12-19T00:01:56Z", "result": "HTTP 403 API rate limit", "outcome": "unknown"},
            "nba_box_sample": {"mode": "separate external fetch; not rerun offline", "game_id": "0022600383",
                               "url": "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_0022600383.json",
                               "matched": {"player": "Aaron Wiggins", "pts": 2, "reb": 0, "ast": 1, "minutes": "11:18",
                                           "away": "ATL", "home": "DEN", "away_score": 122, "home_score": 115,
                                           "final_status": True, "quarter_sums": True},
                               "blanket_log_verification": False},
            "connectors": {"enabled": ["google_docs", "google_drive", "google_sheets", "google_slides", "linear", "notion", "supabase", "vercel"],
                           "github": "unsupported", "objects_read": 0, "objects_written": 0, "credentials_validated": False},
            "official_rule_reviews": {"mode": "external documentation reviewed 2026-12-18/19; offline tool does not rerun", "source_ids": [row["id"] for row in EXTERNAL_SOURCES]},
        },
        "non_findings": {
            "desk_series_point_index_1": "candlestick close (confirmed in desk/engine/site_data.py)",
            "time_price_buckets": "disjoint first matching upper bound",
            "demo_hosts": "both official demo hosts supported; host difference is not a defect",
            "timestamp_conflicts": "provenance concern, not proof of fabrication",
            "forward_quote_filter": "quote retention and simulate rejection reconciled with protocol",
        },
    }
    analysis["existing_tests"] = run_existing_tests(root)
    categories, requests = build_findings(analysis, integrity)
    return {
        "schema_version": SCHEMA_VERSION,
        "audit": {"title": "Independent adversarial audit of merged PRs #135 and #138",
                  "analysis_snapshot_at": ANALYSIS_SNAPSHOT_AT, "mode": "committed-snapshot/offline",
                  "input_snapshot_commit": INPUT_SNAPSHOT_COMMIT, "analysis_head_commit": ANALYSIS_HEAD_COMMIT,
                  "input_reading": "Pinned Git objects materialized in a temporary directory; current-worktree files are not substituted",
                  "live_or_current_verification": False, "deterministic_evidence": True,
                  "reviewed_prs": {"135": {"merge_commit": PINNED_COMMITS["pr_135_merge"]},
                                   "138": {"merge_commit": PINNED_COMMITS["pr_138_merge"]}},
                  "safety": {"credentials_read": False, "orders_placed": False, "network_calls_by_auditor": False,
                             "audited_engines_edited": False, "shared_navigation_or_generated_outputs_touched": False,
                             "order_probe": "stubbed", "auth_probe": "credential-free, cryptography-stubbed, network-blocked"}},
        "integrity": integrity,
        **categories,
        "requested_changes": requests,
        "analysis": analysis,
        "external_sources": EXTERNAL_SOURCES,
        "reproducibility": {
            "generate": "python3 tools/independent_audit.py",
            "check": "python3 tools/independent_audit.py --check",
            "current_status": "python3 tools/independent_audit.py --current-status",
            "new_tests": "python3 -m unittest tests.test_independent_audit -v",
            "existing_tests": [row["command"] for row in analysis["existing_tests"]],
            "notes": "No wall-clock value, random ID, temporary path, ledger head, or credential value is emitted; evidence is deterministic for pinned inputs.",
        },
    }


def run_audit(root: Path) -> dict:
    """Reproduce only the pinned snapshot, even when the integration worktree has advanced."""
    with snapshot_workspace(root) as (workspace, integrity):
        return _run_audit_at_snapshot(workspace, integrity)


def render_report(evidence: dict) -> str:
    audit = evidence["audit"]
    integrity = evidence["integrity"]
    lines = [
        "# Independent adversarial audit — PRs #135 and #138", "",
        f"**Snapshot:** `{audit['analysis_snapshot_at']}` · **Mode:** {audit['mode']}",
        "**Live/current verification:** **NO**. This report recomputes pinned committed inputs; it does not assert current prices, credentials, market states, or prospective performance.", "",
        "> Safety: no credentials read, no orders placed, no auditor network calls, no audited engine edits, and no shared navigation/generated-output edits. Order capture was stubbed; the auth branch was credential-free and network-blocked. External documentation and the single NBA box-score check were performed separately and are not rerun by the offline tool.", "",
        f"Machine-readable evidence: [`evidence.json`](evidence.json). Counts: **{len(evidence['reproduced_defects'])} reproduced defects**, **{len(evidence['independent_passes'])} independent passes**, **{len(evidence['missing_evidence'])} missing-evidence items**, **{len(evidence['unverified_official_rules'])} unverified official-rule items**.", "",
        "## Scope and commit pins", "",
        "| Label | Pinned commit | Object present | Ancestor of HEAD | Ancestry required |",
        "|---|---|---:|---:|---:|",
    ]
    for row in integrity["commits"]:
        lines.append(f"| {row['label']} | `{row['pinned']}` | {row['object_present']} | {row['ancestor_of_HEAD']} | {row['ancestry_required']} |")
    lines += ["", f"Pinned main comparison changed audited files: `{integrity['main_audited_changes_between_pinned_main_commits']}`.", "",
              f"**Input snapshot:** `{audit['input_snapshot_commit']}` · **Analysis worktree HEAD:** `{audit['analysis_head_commit']}`",
              f"Input reading: {audit['input_reading']}. Integration HEAD and current-worktree drift are separate; use `--current-status` for an informational current comparison.", "",
              "Git blob/SHA identity proves fixed-snapshot integrity only, not source-feed completeness or current truth. `main_at_analysis` is a comparison object and need not already be an ancestor before integration.", "",
              "## Input SHA-256 pins", "", "| File | SHA-256 | Status |", "|---|---|---|"]
    for row in integrity["files"]:
        lines.append(f"| `{row['path']}` | `{row['expected_sha256']}` | {row['status']} |")
    lines += ["", "## Findings", ""]
    source_map = {row["id"]: row["url"] for row in evidence["external_sources"]}
    sections = [("reproduced_defects", "Reproduced defects"),
                ("independent_passes", "Independent passes (narrow scope)"),
                ("missing_evidence", "Missing evidence"),
                ("unverified_official_rules", "Unverified official rules")]
    for key, title in sections:
        lines += [f"### {title}", ""]
        for row in evidence[key]:
            lines += [f"#### {row['id']} — {row['title']}", "", f"- **Class:** {row['severity']}", f"- **Result:** {row['summary']}",
                      f"- **Machine evidence:** `{row['evidence_pointer']}`"]
            if row["requested_change"]:
                lines.append(f"- **Requested owner change / evidence needed:** {row['requested_change']}")
            if row["owner"]:
                lines.append(f"- **Owner lane:** {row['owner']}")
            if row["source_ids"]:
                links = ", ".join(f"[{source}]({source_map[source]})" for source in row["source_ids"])
                lines.append(f"- **Sources:** {links}")
            lines.append("")
    lines += ["## Requested changes logged for owners", "", "No audited implementation was edited in this lane. These are requests, not applied fixes.", "",
              "| Finding | Owner | Request |", "|---|---|---|"]
    for row in evidence["requested_changes"]:
        request = row["request"].replace("|", "\\|")
        lines.append(f"| {row['id']} | {row['owner']} | {request} |")
    lines += ["", "## Existing test execution", "", "| Command | Result | Tests |", "|---|---|---:|"]
    for row in evidence["analysis"]["existing_tests"]:
        lines.append(f"| `{row['command']}` | {row['status']} | {row['tests_run']} |")
    lines += ["", "The new independent regression suite is run separately with `python3 -m unittest tests.test_independent_audit -v`. Passing legacy tests do not negate the synthetic counterexamples.", "",
              "## External source register", "",
              "External pages were reviewed on 2026-12-18/19. They are evidence about documented rules or the single stated spot check, not live responses rerun by this tool.", "",
              "| ID | Official/source URL | Use | Limit |", "|---|---|---|---|"]
    for row in evidence["external_sources"]:
        lines.append(f"| {row['id']} | [{row['url']}]({row['url']}) | {row['use']} | {row['limit']} |")
    lines += ["", "## Reproduce", "", "```bash",
              evidence["reproducibility"]["generate"], evidence["reproducibility"]["check"],
              evidence["reproducibility"]["current_status"], evidence["reproducibility"]["new_tests"],
              *evidence["reproducibility"]["existing_tests"], "```", "",
              "`--check` is read-only and fails on pinned snapshot/commit drift or evidence mismatch. `--current-status` separately reports current-worktree drift without relabeling historical evidence. Full numerical details, all 293 sampling intervals, conflict examples, identity diagnostics, synthetic outputs, and test statuses are in `evidence.json`.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root (default: script's repository)")
    parser.add_argument("--output", type=Path, default=Path("audit/independent"), help="Evidence directory, relative to root unless absolute")
    parser.add_argument("--check", action="store_true", help="Recompute pinned-snapshot evidence without writing")
    parser.add_argument("--current-status", action="store_true", help="Report informational current-worktree drift without changing evidence")
    args = parser.parse_args(argv)
    if args.check and args.current_status:
        parser.error("--check and --current-status are separate modes")
    root = args.root.resolve()
    output = args.output if args.output.is_absolute() else root / args.output
    if args.current_status:
        status = current_worktree_status(root)
        print(json.dumps(status, indent=2, sort_keys=True))
        return 0 if status["matches_pinned_snapshot"] else 2
    try:
        evidence = run_audit(root)
    except InputDrift as exc:
        drift = {"message": str(exc),
                 "files": [row for row in exc.integrity["files"] if row["status"] != "match"],
                 "commits": [row for row in exc.integrity["commits"] if row["status"] != "match"]}
        print(json.dumps(drift, indent=2), file=sys.stderr)
        return 2
    evidence_bytes = (json.dumps(evidence, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    report_bytes = render_report(evidence).encode("utf-8")
    expected = {"evidence.json": evidence_bytes, "report.md": report_bytes}
    if args.check:
        mismatches = [name for name, content in expected.items()
                      if not (output / name).is_file() or (output / name).read_bytes() != content]
        if mismatches:
            print("Evidence mismatch: " + ", ".join(mismatches), file=sys.stderr)
            return 1
        print(f"Independent audit evidence OK: {output}")
    else:
        output.mkdir(parents=True, exist_ok=True)
        for name, content in expected.items():
            (output / name).write_bytes(content)
        print(f"Wrote {output / 'evidence.json'} and {output / 'report.md'}")
        print(f"Findings: {len(evidence['reproduced_defects'])} defects; {len(evidence['independent_passes'])} passes; "
              f"{len(evidence['missing_evidence'])} missing evidence; {len(evidence['unverified_official_rules'])} unverified rules")
    failed = [row for row in evidence["analysis"]["existing_tests"] if row["returncode"] != 0]
    if failed:
        print("Existing audited test suite failure", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
