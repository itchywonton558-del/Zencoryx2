"""Tamper-evident SHA-256 hash-chained pick ledger and official-final settlement verifier."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


def _normalize_jcs(val: Any) -> Any:
    """Normalize finite whole-number floats to int so Python matches JS JSON.stringify (RFC 8785-style)."""
    if isinstance(val, bool) or val is None:
        return val
    if isinstance(val, float) and val.is_integer() and abs(val) < 1e15:
        return int(val)
    if isinstance(val, dict):
        return {k: _normalize_jcs(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_normalize_jcs(v) for v in val]
    return val


def canonical_json(obj: dict[str, Any]) -> str:
    return json.dumps(_normalize_jcs(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_record(body: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def _parse_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone: {ts!r}")
    return dt.astimezone(timezone.utc)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def append_sealed_record(path: Path, payload: dict[str, Any], *, require_pre_tip: bool = True) -> dict[str, Any]:
    """Append a SHA-256 hash-chained sealed record. Enforces published_at_utc < tip_utc when required."""
    if require_pre_tip:
        pub = _parse_utc(payload["published_at_utc"])
        tip = _parse_utc(payload["tip_utc"])
        if pub >= tip:
            raise ValueError(f"Pre-tip rule violated: published_at_utc ({pub.isoformat()}) >= tip_utc ({tip.isoformat()})")

    existing = read_jsonl(path)
    seq = len(existing) + 1
    prev_hash = existing[-1]["record_hash"] if existing else GENESIS_HASH

    body = {
        "seq": seq,
        "prev_hash": prev_hash,
        "payload": payload,
    }
    record = {**body, "record_hash": sha256_record(body)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json(record) + "\n")
    return record


def verify_chain(path: Path) -> dict[str, Any]:
    """Verify full SHA-256 chain integrity from genesis hash to tip. Fails on any 1-byte tamper."""
    rows = read_jsonl(path)
    expected_prev = GENESIS_HASH
    for idx, row in enumerate(rows, start=1):
        if row.get("seq") != idx:
            return {"valid": False, "error": f"Sequence mismatch at row {idx}: got {row.get('seq')}", "count": len(rows)}
        if row.get("prev_hash") != expected_prev:
            return {"valid": False, "error": f"Broken prev_hash link at seq {idx}", "count": len(rows)}
        body = {"seq": row["seq"], "prev_hash": row["prev_hash"], "payload": row["payload"]}
        recomputed = sha256_record(body)
        if row.get("record_hash") != recomputed:
            return {"valid": False, "error": f"Hash mismatch (tampered record) at seq {idx}", "count": len(rows)}
        expected_prev = recomputed
    return {"valid": True, "count": len(rows), "head_hash": expected_prev if rows else GENESIS_HASH}


def settle_from_official_finals(
    sealed_path: Path,
    settlements_path: Path,
    game_results: list[dict[str, Any]],
    *,
    settled_at_utc: str | None = None,
) -> dict[str, Any]:
    """Settle ONLY records matching a verified FINAL official result (never live/in-progress games)."""
    chain_check = verify_chain(sealed_path)
    if not chain_check["valid"]:
        raise ValueError(f"Refusing to settle corrupted ledger: {chain_check['error']}")

    finals_by_gid = {
        g["game_id"]: g
        for g in game_results
        if g.get("verified_final") is True and g.get("status") == "FINAL"
    }
    sealed = read_jsonl(sealed_path)
    already_settled = {r["sealed_record_hash"] for r in read_jsonl(settlements_path)}
    stamp = settled_at_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    newly_settled: list[dict[str, Any]] = []
    skipped_unfinal = 0
    for rec in sealed:
        rhash = rec["record_hash"]
        if rhash in already_settled:
            continue
        payload = rec["payload"]
        gid = payload.get("game_id")
        res = finals_by_gid.get(gid)
        if not res:
            skipped_unfinal += 1
            continue
        actual_total = res["final_away"] + res["final_home"]
        actual_home_margin = res["final_home"] - res["final_away"]
        proj_total = payload.get("blend_total")
        proj_margin = payload.get("blend_home_margin")
        entry = {
            "game_id": gid,
            "matchup": payload.get("matchup"),
            "surface": payload.get("surface"),
            "sealed_record_hash": rhash,
            "pre_tip_published_at_utc": payload.get("published_at_utc"),
            "settled_at_utc": stamp,
            "status": "SETTLED_OFFICIAL_FINAL",
            "final_away": res["final_away"],
            "final_home": res["final_home"],
            "actual_total": actual_total,
            "actual_home_margin": actual_home_margin,
            "total_error_pts": round(proj_total - actual_total, 2) if proj_total is not None else None,
            "margin_error_pts": round(proj_margin - actual_home_margin, 2) if proj_margin is not None else None,
            "result_source_url": res["source_url"],
        }
        entry["settlement_hash"] = sha256_record(entry)
        newly_settled.append(entry)

    settlements_path.parent.mkdir(parents=True, exist_ok=True)
    if newly_settled:
        with settlements_path.open("a", encoding="utf-8") as fh:
            for e in newly_settled:
                fh.write(canonical_json(e) + "\n")
    elif not settlements_path.exists():
        settlements_path.write_text("", encoding="utf-8")

    return {
        "newly_settled": len(newly_settled),
        "skipped_unfinal": skipped_unfinal,
        "total_settlements": len(read_jsonl(settlements_path)),
    }
