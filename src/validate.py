"""Validation gates. A strategy may publish BET-surface picks ONLY if every gate
passes. Projection surface stays safe regardless (estimates + disagreement)."""
from __future__ import annotations
from datetime import datetime, timezone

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
    add("provenance", all(m.get("source_url") and m.get("retrieved_at") for m in snapshot_manifest),
        "every snapshot carries source_url + retrieved_at" if snapshot_manifest else "no snapshots yet")
    add("finals_verified", finals_count >= cfg["min_finals"], f"{finals_count} verified finals (need >={cfg['min_finals']})")
    add("preregistration_frozen", prereg_ok, "frozen hash matches" if prereg_ok else "missing/mismatched preregistration")
    outside = [t for t, v in (luck_z or {}).items() if v.get("outside_noise_band")]
    add("luck_band", not outside, f"teams outside |z|>={cfg['z_band']}: {outside or 'none'}")
    add("sample_size", (eval_report or {}).get("n", 0) >= cfg["min_n"], f"OOS n={(eval_report or {}).get('n', 0)} (need >={cfg['min_n']})")
    beats = (eval_report or {}).get("beats_market_logloss")
    add("beats_market_oos", beats is True, f"model logloss vs market: beats_market={beats} (None = market baseline unavailable)")
    add("net_profitable_after_fees", (eval_report or {}).get("net_pnl", -1) > 0, f"net pnl after taker fees = {(eval_report or {}).get('net_pnl')}")
    return {"surface": "bet" if all(x["pass"] for x in g) else "LOCKED",
            "gates": g, "passed": sum(1 for x in g if x["pass"]), "total": len(g)}
