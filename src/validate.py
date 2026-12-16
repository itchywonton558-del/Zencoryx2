"""Validation gates. A strategy may publish BET-surface picks ONLY if every gate
passes. Projection surface stays safe regardless (estimates + disagreement)."""
from __future__ import annotations
from datetime import datetime, timezone
import math

def _age_hours(iso_ts, now=None):
    try:
        t = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return ((now or datetime.now(timezone.utc)) - t).total_seconds()/3600
    except Exception: return None

def gates(snapshot_manifest, finals_count, luck_z, prereg_ok, eval_report, cfg=None):
    cfg = cfg or {"max_snapshot_age_h": 36, "min_finals": 20, "z_band": 2.0, "min_n": 30}
    g = []
    def add(name, ok, detail): g.append({"gate": name, "pass": bool(ok), "detail": str(detail)})
    fetched = [m for m in snapshot_manifest if m.get("ok")]
    stale = [m.get("source_url", "?") for m in snapshot_manifest if not m.get("ok")]
    ages = [_age_hours(m.get("retrieved_at", "")) for m in fetched]
    add("freshness", fetched and all(a is not None and a <= cfg["max_snapshot_age_h"] for a in ages),
        f"{len(fetched)} ok / {len(snapshot_manifest)} feeds; max age h={max([a for a in ages if a is not None], default=None)} (limit {cfg['max_snapshot_age_h']})")
    # Fail closed: an empty manifest proves nothing, so it must not pass.
    add("provenance", bool(snapshot_manifest) and all(m.get("source_url") and m.get("retrieved_at") for m in snapshot_manifest),
        "every snapshot carries source_url + retrieved_at" if snapshot_manifest else "no snapshots yet — cannot verify provenance")
    add("finals_verified", finals_count >= cfg["min_finals"], f"{finals_count} verified finals (need >={cfg['min_finals']})")
    add("preregistration_frozen", prereg_ok, "frozen hash matches" if prereg_ok else "missing/mismatched preregistration")
    # Missing or malformed team z-scores are unknown, not evidence that every
    # team is inside the noise band. Fail closed and recompute the band from z.
    luck_rows = luck_z if isinstance(luck_z, dict) else {}
    valid_luck = {}
    invalid_luck = []
    for team, values in luck_rows.items():
        z = values.get("z") if isinstance(values, dict) else None
        if isinstance(z, bool) or not isinstance(z, (int, float)) or not math.isfinite(z):
            invalid_luck.append(team)
        else:
            valid_luck[team] = float(z)
    required_teams = cfg.get("required_luck_teams", [])
    missing_luck = sorted(set(required_teams) - set(valid_luck))
    outside = sorted(team for team, z in valid_luck.items() if abs(z) >= cfg["z_band"])
    if not valid_luck:
        luck_detail = "unavailable: no finite per-team luck z-scores"
    elif invalid_luck or missing_luck:
        luck_detail = f"unavailable: invalid z-scores={sorted(invalid_luck)}, missing required teams={missing_luck}"
    elif outside:
        luck_detail = f"teams outside |z|>={cfg['z_band']}: {outside}"
    else:
        luck_detail = f"{len(valid_luck)} finite team z-scores within |z|<{cfg['z_band']}"
    add("luck_band", bool(valid_luck) and not invalid_luck and not missing_luck and not outside, luck_detail)
    add("sample_size", (eval_report or {}).get("n", 0) >= cfg["min_n"], f"OOS n={(eval_report or {}).get('n', 0)} (need >={cfg['min_n']})")
    beats = (eval_report or {}).get("beats_market_logloss")
    add("beats_market_oos", beats is True, f"model logloss vs market: beats_market={beats} (None = market baseline unavailable)")
    add("net_profitable_after_fees", (eval_report or {}).get("net_pnl", -1) > 0, f"net pnl after taker fees = {(eval_report or {}).get('net_pnl')}")
    return {"surface": "bet" if all(x["pass"] for x in g) else "LOCKED",
            "gates": g, "passed": sum(1 for x in g if x["pass"]), "total": len(g)}
