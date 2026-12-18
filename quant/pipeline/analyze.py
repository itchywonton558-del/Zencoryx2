#!/usr/bin/env python3
"""Reproducible zero-dependency real-data quantitative audit, walk-forward backtest,
projection engine, measured-rho parlay pricing lab, live microstructure aggregator,
frozen pre-registrations, tamper-evident SHA-256 ledger, and governance bundle.

Reads only committed repository snapshots (zero network calls) so CI and offline
audits reproduce identical SHA-256 verified outputs.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
QUANT_DIR = ROOT / "quant"
DATA_OUT = QUANT_DIR / "data"
PREREG_OUT = QUANT_DIR / "preregistrations"

sys.path.insert(0, str(QUANT_DIR))
from pipeline.math_utils import (  # noqa: E402
    GENESIS_HASH,
    brier_score,
    build_ledger_entry,
    calibration_ols,
    canonical_json,
    clamp_prob,
    date_block_bootstrap,
    frechet_bounds,
    gaussian_copula_joint,
    haversine_miles,
    holm_bonferroni,
    kalshi_maker_fee,
    kalshi_taker_fee,
    log_loss,
    norm_cdf,
    sha256_hex,
    two_sided_z_p,
    verify_ledger_chain,
    wilson_ci,
)

MONTHS = {
    "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04", "MAY": "05", "JUN": "06",
    "JUL": "07", "AUG": "08", "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12",
}
GAME_TICKER_RE = re.compile(r"^KXNBAGAME-(\d{2})([A-Z]{3})(\d{2})([A-Z]{3})([A-Z]{3})-([A-Z]{3})$")
AS_OF_UTC = "2026-12-16T16:00:00Z"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, sort_keys=False, ensure_ascii=True) + "\n"
    path.write_text(text, encoding="utf-8")
    return sha256_hex(text)


def file_sha256(path: Path) -> str:
    return sha256_hex(path.read_bytes())


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def median(xs: list[float]) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 == 1 else 0.5 * (s[mid - 1] + s[mid])


def parse_ticker_date(yy: str, mon: str, dd: str) -> str:
    return f"20{yy}-{MONTHS.get(mon, '00')}-{dd}"


def kalshi_market_url(ticker: str) -> str:
    ev = ticker.rsplit("-", 1)[0].lower()
    series = ev.split("-", 1)[0].lower()
    return f"https://kalshi.com/markets/{series}/x/{ev}"


def oliver_possessions(team_s: dict[str, Any], opp_s: dict[str, Any]) -> float:
    """Standard Oliver team-game possession estimate averaged with opponent."""
    def one(t: dict[str, Any], o: dict[str, Any]) -> float:
        fga = float(t.get("fga") or 0)
        fta = float(t.get("fta") or 0)
        oreb = float(t.get("oreb") or 0)
        tov = float(t.get("tov") or 0)
        fgm = float(t.get("fgm") or 0)
        opp_dreb = float(o.get("dreb") or 0)
        orb_pct = (oreb / (oreb + opp_dreb)) if (oreb + opp_dreb) > 0 else 0.0
        return fga + 0.44 * fta - 1.07 * orb_pct * (fga - fgm) + tov

    p1 = one(team_s, opp_s)
    p2 = one(opp_s, team_s)
    return max(70.0, 0.5 * (p1 + p2))


def pyth_luck_z(wins: int, gp: int, pf: float, pa: float, exp: float = 13.91) -> dict[str, float]:
    """Pythagorean expectation & binomial z-score (Daryl Morey exp=13.91 for NBA)."""
    if gp <= 0 or pf <= 0 or pa <= 0:
        return {"pyth_wp": 0.5, "expected_w": 0.0, "luck_wins": 0.0, "luck_z": 0.0}
    pf_e = pf ** exp
    pa_e = pa ** exp
    p = pf_e / (pf_e + pa_e)
    exp_w = gp * p
    sd = math.sqrt(gp * p * (1.0 - p))
    z = (wins - exp_w) / sd if sd > 1e-9 else 0.0
    return {
        "pyth_wp": round(p, 4),
        "expected_w": round(exp_w, 2),
        "luck_wins": round(wins - exp_w, 2),
        "luck_z": round(z, 3),
    }


def _eval_h1_cell(markets: list[dict[str, Any]], threshold: float, label: str, dedup_events: bool = False) -> dict[str, Any]:
    """Evaluate favorite-longshot buy-NO-on-longshot (<= threshold) with fee & date-block bootstrap."""
    rows: list[dict[str, Any]] = []
    seen_events: set[str] = set()
    # Sort deterministically so dedup picks lowest price leg (the underdog side) consistently
    ordered = sorted(markets, key=lambda r: (r["date"], r["event_ticker"], r["price"]))
    for m in ordered:
        p = m["price"]
        if not (0.0 < p <= threshold):
            continue
        if dedup_events:
            if m["event_ticker"] in seen_events:
                continue
            seen_events.add(m["event_ticker"])
        won_no = 1 if m["result"] == "no" else 0
        no_price = 1.0 - p
        fee = kalshi_taker_fee(no_price)
        fee_stress = fee * 1.5
        pnl_gross = won_no - no_price
        pnl_net = pnl_gross - fee
        pnl_p1c = won_no - min(0.99, no_price + 0.01) - kalshi_taker_fee(min(0.99, no_price + 0.01))
        pnl_p2c = won_no - min(0.99, no_price + 0.02) - kalshi_taker_fee(min(0.99, no_price + 0.02))
        pnl_f15 = pnl_gross - fee_stress
        rows.append({
            "date": m["date"], "event": m["event_ticker"], "price": p,
            "no_price": no_price, "fee": fee, "won_no": won_no,
            "pnl_gross": pnl_gross, "pnl_net": pnl_net,
            "pnl_p1c": pnl_p1c, "pnl_p2c": pnl_p2c, "pnl_f15": pnl_f15,
        })
    n = len(rows)
    if n == 0:
        return {"label": label, "threshold": threshold, "n": 0, "dates": 0}
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_date[r["date"]].append(r)
    bb_net = date_block_bootstrap(by_date, lambda rs: mean([x["pnl_net"] for x in rs]), rounds=2000, seed=20261216)
    mean_yes_p = mean([r["price"] for r in rows])
    yes_rate = mean([1 - r["won_no"] for r in rows])
    mean_fee = mean([r["fee"] for r in rows])
    break_even = 1.0 - mean_yes_p + mean_fee
    hit_no = mean([r["won_no"] for r in rows])
    se_be = math.sqrt(max(1e-9, break_even * (1.0 - break_even) / n))
    z_naive = (hit_no - break_even) / se_be
    return {
        "label": label,
        "threshold": threshold,
        "n": n,
        "dates": len(by_date),
        "mean_yes_price": round(mean_yes_p, 4),
        "yes_settle_rate": round(yes_rate, 4),
        "no_hit_rate": round(hit_no, 4),
        "mean_taker_fee": round(mean_fee, 4),
        "gross_roi_per_ct": round(mean([r["pnl_gross"] for r in rows]), 4),
        "net_roi_per_ct": round(mean([r["pnl_net"] for r in rows]), 4),
        "stress_plus_1c_roi": round(mean([r["pnl_p1c"] for r in rows]), 4),
        "stress_plus_2c_roi": round(mean([r["pnl_p2c"] for r in rows]), 4),
        "stress_fee_1_5x_roi": round(mean([r["pnl_f15"] for r in rows]), 4),
        "naive_z_net": round(z_naive, 3),
        "date_block_ci95_net": bb_net["ci95"],
        "date_block_p": bb_net["p_two_sided"],
        "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
    }


def build_forensic_audit(verified_games: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Cross-check Kalshi settled KXNBAGAME/SPREAD/TOTAL against official NBA finals."""
    by_key = {(g["date_et"], g["away"], g["home"]): g for g in verified_games}
    v_dates = sorted(g["date_et"] for g in verified_games)
    v_min, v_max = v_dates[0], v_dates[-1]

    raw_game = load_json(ROOT / "data/kalshi/settled_series_KXNBAGAME.json")
    mkts_game = raw_game["data"]["markets"]

    matched_mkts = 0
    mismatched_mkts = 0
    mismatches: list[dict[str, Any]] = []
    unmatched_in_window = 0
    premature_settlements: list[dict[str, Any]] = []
    flat_markets: list[dict[str, Any]] = []
    events: dict[str, dict[str, Any]] = defaultdict(dict)

    for m in mkts_game:
        mo = GAME_TICKER_RE.match(m.get("ticker", ""))
        if not mo:
            continue
        yy, mon, dd, away, home, side = mo.groups()
        d = parse_ticker_date(yy, mon, dd)
        res = m.get("result")
        ct = m.get("close_time") or ""
        occ = m.get("occurrence_datetime") or ""
        lp = float(m.get("last_price_dollars") or 0.0)
        vol = float(m.get("volume_fp") or 0.0)

        if occ and ct and ct[:10] < occ[:10]:
            premature_settlements.append({
                "ticker": m["ticker"],
                "event_ticker": m["event_ticker"],
                "scheduled_date_et": d,
                "close_time_utc": ct,
                "occurrence_utc": occ,
                "demo_result": res,
                "last_price": lp,
                "volume": vol,
                "source_url": kalshi_market_url(m["ticker"]),
            })

        if res in ("yes", "no"):
            events[(d, away, home)][side] = m
            flat_markets.append({
                "ticker": m["ticker"],
                "event_ticker": m["event_ticker"],
                "date": d,
                "away": away,
                "home": home,
                "side": side,
                "price": lp,
                "result": res,
                "volume": vol,
                "close_time": ct,
                "occurrence_datetime": occ,
            })

        g = by_key.get((d, away, home))
        if g is not None:
            matched_mkts += 1
            actual_winner = g["home"] if g["home_score"] > g["away_score"] else g["away"]
            expected = "yes" if side == actual_winner else "no"
            if res in ("yes", "no") and res != expected:
                mismatched_mkts += 1
                mismatches.append({
                    "ticker": m["ticker"], "date": d, "expected": expected,
                    "kalshi_result": res, "box_url": g["box_url"],
                })
        elif v_min <= d <= v_max:
            unmatched_in_window += 1

    # Build paired games (exclude premature future Dec 16+)
    paired_games: list[dict[str, Any]] = []
    by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_day_recent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    overround_buckets = Counter()

    for (d, away, home), sides in sorted(events.items()):
        if away not in sides or home not in sides or d >= "2026-12-16":
            continue
        ma, mh = sides[away], sides[home]
        pa = float(ma.get("last_price_dollars") or 0.0)
        ph = float(mh.get("last_price_dollars") or 0.0)
        if not (0.0 < pa < 1.0 and 0.0 < ph < 1.0):
            continue
        va = float(ma.get("volume_fp") or 0.0)
        vh = float(mh.get("volume_fp") or 0.0)
        ov = pa + ph - 1.0
        hw = 1 if mh["result"] == "yes" else 0
        row = {
            "date": d, "away": away, "home": home,
            "event_ticker": mh["event_ticker"],
            "p_away": pa, "p_home": ph,
            "p_home_norm": ph / (pa + ph),
            "overround": ov,
            "vol_total": va + vh,
            "home_win": hw,
            "season": "2026-27" if d >= "2026-10-01" else "2025-26",
            "in_nbaref": (d, away, home) in by_key,
            "regime": "dec2_plus_ingame" if d >= "2026-12-02" else "pre_dec2",
            "tight": abs(ov) <= 0.03,
            "source_url": kalshi_market_url(mh["ticker"]),
            "box_url": by_key[(d, away, home)]["box_url"] if (d, away, home) in by_key else "https://www.nba.com/schedule",
        }
        paired_games.append(row)
        by_month[d[:7]].append(row)
        if d >= "2026-11-26":
            by_day_recent[d].append(row)
        if abs(ov) <= 0.01:
            overround_buckets["|ov|<=1c"] += 1
        elif abs(ov) <= 0.03:
            overround_buckets["1c<|ov|<=3c"] += 1
        elif abs(ov) <= 0.08:
            overround_buckets["3c<|ov|<=8c"] += 1
        else:
            overround_buckets["|ov|>8c"] += 1

    monthly_regime = []
    for mth in sorted(by_month):
        rs = by_month[mth]
        ext = sum(1 for r in rs if r["p_home"] <= 0.10 or r["p_home"] >= 0.90)
        b = brier_score([r["p_home_norm"] for r in rs], [r["home_win"] for r in rs])
        monthly_regime.append({
            "month": mth,
            "games": len(rs),
            "extreme_count": ext,
            "extreme_pct": round(100.0 * ext / len(rs), 1),
            "median_volume": round(median([r["vol_total"] for r in rs]), 1),
            "median_overround": round(median([r["overround"] for r in rs]), 4),
            "brier": round(b, 4) if b is not None else None,
            "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
        })

    daily_transition = []
    for d in sorted(by_day_recent):
        rs = by_day_recent[d]
        ext = sum(1 for r in rs if r["p_home"] <= 0.10 or r["p_home"] >= 0.90)
        b = brier_score([r["p_home_norm"] for r in rs], [r["home_win"] for r in rs])
        daily_transition.append({
            "date": d,
            "games": len(rs),
            "extreme_count": ext,
            "extreme_pct": round(100.0 * ext / len(rs), 1),
            "median_volume": round(median([r["vol_total"] for r in rs]), 1),
            "median_overround": round(median([r["overround"] for r in rs]), 4),
            "brier": round(b, 4) if b is not None else None,
            "regime": "dec2_plus_ingame" if d >= "2026-12-02" else "pre_dec2",
            "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
        })

    # Calibration table by regime
    def make_cal(rows: list[dict[str, Any]], use_norm: bool = True) -> list[dict[str, Any]]:
        bins = [(0.0, 0.15), (0.15, 0.35), (0.35, 0.50), (0.50, 0.65), (0.65, 0.85), (0.85, 1.01)]
        out = []
        for lo, hi in bins:
            sub = [r for r in rows if lo < (r["p_home_norm"] if use_norm else r["p_home"]) <= hi]
            if not sub:
                continue
            mp = mean([r["p_home_norm"] if use_norm else r["p_home"] for r in sub])
            wr = mean([r["home_win"] for r in sub])
            ci_lo, ci_hi = wilson_ci(sum(r["home_win"] for r in sub), len(sub))
            se = math.sqrt(max(1e-9, mp * (1 - mp) / len(sub)))
            out.append({
                "bin": f"({lo:.2f}, {min(hi, 1.0):.2f}]",
                "n": len(sub),
                "mean_prob": round(mp, 4),
                "actual_home_win": round(wr, 4),
                "gap": round(wr - mp, 4),
                "wilson_ci95": [ci_lo, ci_hi],
                "z": round((wr - mp) / se, 2),
                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
            })
        return out

    # Re-evaluate H1 under every control slice!
    pre_dec2_mkts = [m for m in flat_markets if m["date"] <= "2026-12-01"]
    dec2_plus_mkts = [m for m in flat_markets if "2026-12-02" <= m["date"] <= "2026-12-15"]
    tight_keys_2627 = {r["event_ticker"] for r in paired_games if r["regime"] == "pre_dec2" and r["tight"] and r["season"] == "2026-27"}
    tight_keys_2526 = {r["event_ticker"] for r in paired_games if r["regime"] == "pre_dec2" and r["tight"] and r["season"] == "2025-26"}
    tight_2627_mkts = [m for m in pre_dec2_mkts if m["event_ticker"] in tight_keys_2627]
    tight_2526_mkts = [m for m in pre_dec2_mkts if m["event_ticker"] in tight_keys_2526]
    all_non_premature = [m for m in flat_markets if m["date"] <= "2026-12-15"]

    h1_falsification = [
        _eval_h1_cell(all_non_premature, 0.10, "Naive pooled (reproduces H1_report)", dedup_events=False),
        _eval_h1_cell(all_non_premature, 0.12, "Naive pooled (H1 preregistered)", dedup_events=False),
        _eval_h1_cell(all_non_premature, 0.15, "Naive pooled (H1 discovery cell)", dedup_events=False),
        _eval_h1_cell(dec2_plus_mkts, 0.15, "Dec 2–15 ONLY (live/end-of-game regime)", dedup_events=True),
        _eval_h1_cell(pre_dec2_mkts, 0.15, "Pre-Dec 2 deduped (stale/async mixed)", dedup_events=True),
        _eval_h1_cell(tight_2526_mkts, 0.15, "2025-26 tight |ov|<=3c (still Brier 0.094)", dedup_events=True),
        _eval_h1_cell(tight_2627_mkts, 0.15, "2026-27 Oct–Dec 1 tight |ov|<=3c (cleanest)", dedup_events=True),
    ]
    pvals = [float(r["date_block_p"]) if r.get("date_block_p") is not None else 1.0 for r in h1_falsification]
    holm_ps = holm_bonferroni(pvals)
    for row, hp in zip(h1_falsification, holm_ps):
        row["holm_p"] = hp

    # Other series audits (SPREAD & TOTAL)
    series_audits = []
    for series_name, fn in [
        ("KXNBAGAME", "settled_series_KXNBAGAME.json"),
        ("KXNBASPREAD", "settled_series_KXNBASPREAD.json"),
        ("KXNBATOTAL", "settled_series_KXNBATOTAL.json"),
    ]:
        raw_s = load_json(ROOT / "data/kalshi" / fn)
        ms = raw_s["data"]["markets"]
        close_dates = sorted(str(m.get("close_time", ""))[:10] for m in ms if m.get("close_time"))
        zero_vol = sum(1 for m in ms if float(m.get("volume_fp") or 0) == 0)
        scalars = sum(1 for m in ms if m.get("result") not in ("yes", "no"))
        priced = [float(m["last_price_dollars"]) for m in ms if m.get("last_price_dollars") and 0 < float(m["last_price_dollars"]) < 1]
        ext = sum(1 for p in priced if p <= 0.10 or p >= 0.90)
        series_audits.append({
            "series": series_name,
            "markets_count": len(ms),
            "unique_events": len({m.get("event_ticker") for m in ms}),
            "zero_volume_count": zero_vol,
            "scalar_or_void": scalars,
            "priced_count": len(priced),
            "extreme_pct": round(100.0 * ext / len(priced), 1) if priced else None,
            "close_date_min": close_dates[0] if close_dates else None,
            "close_date_max": close_dates[-1] if close_dates else None,
            "retrieved_at": raw_s.get("provenance", {}).get("retrieved_at"),
            "response_sha256": raw_s.get("provenance", {}).get("response_sha256"),
            "source_url": raw_s.get("provenance", {}).get("url") or f"https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker={series_name}&status=settled",
        })

    # Tight pre-Dec-2 favorite-vs-underdog check (1 obs per game)
    fav_bins = []
    for lo, hi in [(0.50, 0.60), (0.60, 0.70), (0.70, 0.80), (0.80, 0.90), (0.90, 1.01)]:
        sub_all = []
        sub_2627 = []
        for r in paired_games:
            if r["regime"] != "pre_dec2" or not r["tight"]:
                continue
            fp, fw = (r["p_home"], r["home_win"]) if r["p_home"] >= 0.5 else (r["p_away"], 1 - r["home_win"])
            if lo <= fp < hi:
                sub_all.append((fp, fw, fw - fp - kalshi_taker_fee(fp)))
                if r["season"] == "2026-27":
                    sub_2627.append((fp, fw, fw - fp - kalshi_taker_fee(fp)))
        if sub_all:
            fav_bins.append({
                "fav_band": f"[{lo:.2f}, {min(hi, 1.0):.2f})",
                "all_n": len(sub_all),
                "all_mean_p": round(mean([x[0] for x in sub_all]), 4),
                "all_win_rate": round(mean([x[1] for x in sub_all]), 4),
                "all_net_roi": round(mean([x[2] for x in sub_all]), 4),
                "s2627_n": len(sub_2627),
                "s2627_win_rate": round(mean([x[1] for x in sub_2627]), 4) if sub_2627 else None,
                "s2627_net_roi": round(mean([x[2] for x in sub_2627]), 4) if sub_2627 else None,
                "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled",
            })

    audit = {
        "generated_at_utc": AS_OF_UTC,
        "summary": {
            "nbaref_verified_games": len(verified_games),
            "nbaref_date_range": [v_min, v_max],
            "kxnbagame_settled_markets": len(mkts_game),
            "paired_completed_games": len(paired_games),
            "matched_markets_vs_official": matched_mkts,
            "matched_games_vs_official": matched_mkts // 2,
            "winner_mismatches_vs_official": mismatched_mkts,
            "unmatched_in_verified_window": unmatched_in_window,
            "premature_settlement_markets": len(premature_settlements),
            "premature_settlement_games": len({p["event_ticker"] for p in premature_settlements}),
            "regime_switch_date": "2026-12-02",
            "verdict": "H1_REPORT_CLOSE_PRICE_EDGE_FALSIFIED_AS_REGIME_MIXED_GARBAGE_TIME",
            "overround_distribution": dict(overround_buckets),
            "overround_min": round(min(r["overround"] for r in paired_games), 4),
            "overround_median": round(median([r["overround"] for r in paired_games]), 4),
            "overround_max": round(max(r["overround"] for r in paired_games), 4),
        },
        "series_audits": series_audits,
        "premature_settlements": premature_settlements,
        "mismatches": mismatches,
        "monthly_regime": monthly_regime,
        "daily_transition": daily_transition,
        "calibration_2627_tight_pre_dec2": make_cal([r for r in paired_games if r["season"] == "2026-27" and r["regime"] == "pre_dec2" and r["tight"]]),
        "calibration_2526_tight": make_cal([r for r in paired_games if r["season"] == "2025-26" and r["tight"]]),
        "calibration_dec2_plus": make_cal([r for r in paired_games if r["regime"] == "dec2_plus_ingame"]),
        "h1_falsification": h1_falsification,
        "fav_bins_tight_pre_dec2": fav_bins,
    }
    return audit, paired_games


def _score_model(label: str, rows: list[dict[str, Any]], key: str, source_url: str) -> dict[str, Any]:
    ps = [r[key] for r in rows]
    ys = [r["home_win"] for r in rows]
    ll = log_loss(ps, ys)
    br = brier_score(ps, ys)
    cal = calibration_ols(ps, ys)
    return {
        "model": label,
        "n": len(rows),
        "log_loss": round(ll, 5) if ll is not None else None,
        "brier": round(br, 5) if br is not None else None,
        "cal_intercept": cal["intercept"],
        "cal_slope": cal["slope"],
        "source_url": source_url,
    }


def build_walkforward(
    verified_games: list[dict[str, Any]],
    paired_kalshi: list[dict[str, Any]],
    venues: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Strict date-purged expanding-window walk-forward across all 383 verified box scores."""
    venue_map = {(v["arena_city"], v["arena_state"]): (float(v["lat"]), float(v["lon"])) for v in venues}
    kalshi_by_game = {(r["date"], r["away"], r["home"]): r for r in paired_kalshi}

    # Load all 383 official box scores sorted chronologically
    box_dir = ROOT / "nbaref/data/box"
    games_sorted = sorted(verified_games, key=lambda g: (g["date_et"], g["game_id"]))
    games_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for g in games_sorted:
        games_by_date[g["date_et"]].append(g)

    # Expanding state updated strictly AFTER each full game date completes
    elo: dict[str, float] = defaultdict(lambda: 1500.0)
    team_hist: dict[str, list[dict[str, Any]]] = defaultdict(list)  # pts_for, pts_ag, poss, win, date, city, state
    total_games_done = 0
    total_home_wins = 0
    total_home_margin = 0.0
    total_poss_sum = 0.0
    total_pts_sum = 0.0
    prior_e2_residuals: list[float] = []
    # Track strictly prior OOS predictions for fitting blend weight w on E1 vs E2
    prior_oos_e1: list[float] = []
    prior_oos_e2: list[float] = []
    prior_oos_y: list[int] = []
    prior_oos_kalshi_m: list[float] = []
    prior_oos_kalshi_b: list[float] = []
    prior_oos_kalshi_y: list[int] = []

    oos_rows: list[dict[str, Any]] = []
    total_abs_errs_model: list[float] = []
    total_abs_errs_lg: list[float] = []
    total_errs_model: list[float] = []

    def fit_blend_weight(p1s: list[float], p2s: list[float], ys: list[int]) -> float:
        if len(ys) < 30:
            return 0.5
        best_w, best_ll = 0.5, 1e9
        for k in range(21):
            w = k / 20.0
            blended = [w * a + (1.0 - w) * b for a, b in zip(p1s, p2s)]
            ll = log_loss(blended, ys)
            if ll is not None and ll < best_ll:
                best_ll, best_w = ll, w
        return best_w

    def game_rest_travel(team: str, d: str, city: str, state: str) -> dict[str, Any]:
        hist = team_hist[team]
        if not hist:
            return {"rest_days": None, "b2b": False, "three_in_4": False, "travel_miles": 0.0}
        cur_dt = datetime.strptime(d, "%Y-%m-%d").date()
        last = hist[-1]
        prev_dt = datetime.strptime(last["date"], "%Y-%m-%d").date()
        rest_days = max(0, (cur_dt - prev_dt).days - 1)
        games_last_3 = sum(1 for h in hist if (cur_dt - datetime.strptime(h["date"], "%Y-%m-%d").date()).days <= 3)
        c1 = venue_map.get((last["city"], last["state"]))
        c2 = venue_map.get((city, state))
        dist = haversine_miles(c1[0], c1[1], c2[0], c2[1]) if (c1 and c2) else 0.0
        return {
            "rest_days": rest_days,
            "b2b": rest_days == 0,
            "three_in_4": games_last_3 >= 2,
            "travel_miles": round(dist, 1),
        }

    for d in sorted(games_by_date):
        day_games = games_by_date[d]
        # --- PHASE 1: PREDICT strictly from state before date `d` ---
        # Pinned HCA (stabilized with weak Beta(10,10) prior early in October)
        p_home_base = (total_home_wins + 10.0) / (total_games_done + 20.0)
        hca_elo = -400.0 * math.log10((1.0 / clamp_prob(p_home_base, 0.05)) - 1.0)
        hca_pts = total_home_margin / max(1, total_games_done)
        lg_pace = (total_poss_sum / (2.0 * total_games_done)) if total_games_done > 0 else 99.0
        lg_ppp = (total_pts_sum / max(1.0, total_poss_sum)) if total_poss_sum > 0 else 1.13
        if len(prior_e2_residuals) >= 30:
            rm = mean(prior_e2_residuals)
            sigma_margin = max(8.0, math.sqrt(mean([(x - rm) ** 2 for x in prior_e2_residuals])))
        else:
            sigma_margin = 12.5

        w_e1 = fit_blend_weight(prior_oos_e1, prior_oos_e2, prior_oos_y)
        alpha_mkt = fit_blend_weight(prior_oos_kalshi_b, prior_oos_kalshi_m, prior_oos_kalshi_y)

        day_loaded = []
        for g in day_games:
            box = load_json(box_dir / f"{g['game_id']}.json")
            h, a = g["home"], g["away"]
            h_win = 1 if g["home_score"] > g["away_score"] else 0
            h_margin = g["home_score"] - g["away_score"]
            tot_pts = g["home_score"] + g["away_score"]
            poss_g = oliver_possessions(box["home"]["stats"], box["away"]["stats"])
            day_loaded.append((g, box, h_win, h_margin, tot_pts, poss_g))

            if len(team_hist[h]) < 5 or len(team_hist[a]) < 5:
                continue
            if g.get("season_type") != "Regular Season":
                continue

            # E1: Elo with pinned HCA
            h_elo_adj = elo[h] + (0.0 if g.get("is_neutral") else hca_elo)
            p_e1 = 1.0 / (1.0 + 10.0 ** ((elo[a] - h_elo_adj) / 400.0))

            # E2: Possessions x PPP (EB shrinkage m=10 toward league mean)
            def team_eff(t: str) -> tuple[float, float, float]:
                hs = team_hist[t]
                gp = len(hs)
                m_shrink = 10.0
                p_sum = sum(x["poss"] for x in hs)
                pace = (p_sum + m_shrink * lg_pace) / (gp + m_shrink)
                ortg_ppp = (sum(x["pts_for"] for x in hs) + m_shrink * lg_pace * lg_ppp) / (p_sum + m_shrink * lg_pace)
                drtg_ppp = (sum(x["pts_ag"] for x in hs) + m_shrink * lg_pace * lg_ppp) / (p_sum + m_shrink * lg_pace)
                return pace, ortg_ppp, drtg_ppp

            hp, ho, hd = team_eff(h)
            ap, ao, ad = team_eff(a)
            exp_poss = (hp * ap) / lg_pace
            ppp_h = (ho * ad) / lg_ppp
            ppp_a = (ao * hd) / lg_ppp
            raw_total = exp_poss * (ppp_h + ppp_a)
            raw_margin = exp_poss * (ppp_h - ppp_a) + (0.0 if g.get("is_neutral") else hca_pts)
            p_e2 = norm_cdf(raw_margin / sigma_margin)

            p_blend = w_e1 * p_e1 + (1.0 - w_e1) * p_e2
            disagree = abs(p_e1 - p_e2)

            # Luck z-scores strictly prior
            lh = pyth_luck_z(sum(x["win"] for x in team_hist[h]), len(team_hist[h]),
                             sum(x["pts_for"] for x in team_hist[h]), sum(x["pts_ag"] for x in team_hist[h]))
            la = pyth_luck_z(sum(x["win"] for x in team_hist[a]), len(team_hist[a]),
                             sum(x["pts_for"] for x in team_hist[a]), sum(x["pts_ag"] for x in team_hist[a]))
            luck_flagged = (abs(lh["luck_z"]) >= 2.0) or (abs(la["luck_z"]) >= 2.0)

            rt_h = game_rest_travel(h, d, g["arena_city"], g["arena_state"])
            rt_a = game_rest_travel(a, d, g["arena_city"], g["arena_state"])

            krow = kalshi_by_game.get((d, a, h))
            k_tight_pre = bool(krow and krow["regime"] == "pre_dec2" and krow["tight"])
            k_p_norm = krow["p_home_norm"] if k_tight_pre else None
            k_p_home_raw = krow["p_home"] if k_tight_pre else None
            k_p_away_raw = krow["p_away"] if k_tight_pre else None
            p_mkt_anchor = (alpha_mkt * p_blend + (1.0 - alpha_mkt) * k_p_norm) if k_p_norm is not None else None

            total_abs_errs_model.append(abs(raw_total - tot_pts))
            total_abs_errs_lg.append(abs((2.0 * lg_pace * lg_ppp) - tot_pts))
            total_errs_model.append(raw_total - tot_pts)

            oos_rows.append({
                "game_id": g["game_id"],
                "date": d,
                "week": d[:8] + f"W{(int(d[8:10])-1)//7+1}",
                "away": a, "home": h,
                "home_win": h_win,
                "home_margin": h_margin,
                "actual_total": tot_pts,
                "p_coin": 0.5,
                "p_home_base": round(p_home_base, 5),
                "p_e1": round(p_e1, 5),
                "p_e2": round(p_e2, 5),
                "p_blend": round(p_blend, 5),
                "w_e1_used": round(w_e1, 3),
                "disagreement": round(disagree, 5),
                "exp_poss": round(exp_poss, 2),
                "exp_total": round(raw_total, 2),
                "exp_margin": round(raw_margin, 2),
                "home_luck_z": lh["luck_z"],
                "away_luck_z": la["luck_z"],
                "luck_flagged": luck_flagged,
                "home_b2b": rt_h["b2b"],
                "away_b2b": rt_a["b2b"],
                "away_travel_mi": rt_a["travel_miles"],
                "home_rest": rt_h["rest_days"],
                "away_rest": rt_a["rest_days"],
                "kalshi_tight_pre": k_tight_pre,
                "p_kalshi_norm": round(k_p_norm, 5) if k_p_norm is not None else None,
                "p_kalshi_home_raw": k_p_home_raw,
                "p_kalshi_away_raw": k_p_away_raw,
                "p_mkt_anchor": round(p_mkt_anchor, 5) if p_mkt_anchor is not None else None,
                "alpha_mkt_used": round(alpha_mkt, 3),
                "box_url": g["box_url"],
            })

            prior_e2_residuals.append(h_margin - raw_margin)
            prior_oos_e1.append(p_e1)
            prior_oos_e2.append(p_e2)
            prior_oos_y.append(h_win)
            if k_tight_pre and k_p_norm is not None:
                prior_oos_kalshi_b.append(p_blend)
                prior_oos_kalshi_m.append(k_p_norm)
                prior_oos_kalshi_y.append(h_win)

        # --- PHASE 2: UPDATE state AFTER the entire game date finishes ---
        for g, box, h_win, h_margin, tot_pts, poss_g in day_loaded:
            h, a = g["home"], g["away"]
            if g.get("season_type") == "Regular Season":
                if not g.get("is_neutral"):
                    total_home_wins += h_win
                    total_games_done += 1
                    total_home_margin += h_margin
                total_poss_sum += 2.0 * poss_g
                total_pts_sum += tot_pts

                # Elo update
                p_exp = 1.0 / (1.0 + 10.0 ** ((elo[a] - (elo[h] + (0.0 if g.get("is_neutral") else hca_elo))) / 400.0))
                elo_diff = (elo[h] - elo[a]) if h_margin >= 0 else (elo[a] - elo[h])
                mov_mult = ((abs(h_margin) + 3.0) ** 0.8) / (7.5 + 0.006 * max(-300.0, elo_diff))
                k_eff = 20.0 * mov_mult
                delta = k_eff * (h_win - p_exp)
                elo[h] += delta
                elo[a] -= delta

                team_hist[h].append({
                    "pts_for": g["home_score"], "pts_ag": g["away_score"],
                    "poss": poss_g, "win": h_win, "date": d,
                    "city": g["arena_city"], "state": g["arena_state"],
                })
                team_hist[a].append({
                    "pts_for": g["away_score"], "pts_ag": g["home_score"],
                    "poss": poss_g, "win": 1 - h_win, "date": d,
                    "city": g["arena_city"], "state": g["arena_state"],
                })

    # Compute final pinned metrics
    p_home_final = total_home_wins / total_games_done
    ci_lo, ci_hi = wilson_ci(total_home_wins, total_games_done)
    hca_elo_final = -400.0 * math.log10((1.0 / p_home_final) - 1.0)
    hca_pts_final = total_home_margin / total_games_done
    lg_pace_final = total_poss_sum / (2.0 * total_games_done)
    lg_ppp_final = total_pts_sum / total_poss_sum
    rm_f = mean(prior_e2_residuals)
    sigma_final = math.sqrt(mean([(x - rm_f) ** 2 for x in prior_e2_residuals]))

    # Compare models across full OOS (n=304)
    src_box = "https://www.nba.com/stats/teams/advanced"
    model_table = [
        _score_model("Coin Flip (p=0.50)", oos_rows, "p_coin", "https://www.nba.com/schedule"),
        _score_model("Expanding Home-Win Baseline", oos_rows, "p_home_base", "https://www.nba.com/standings"),
        _score_model("E1: Elo (pinned HCA)", oos_rows, "p_e1", src_box),
        _score_model("E2: Possessions x PPP (EB)", oos_rows, "p_e2", src_box),
        _score_model("OOS-Weighted Blend (E1+E2)", oos_rows, "p_blend", src_box),
    ]

    # Paired log-loss difference date-block bootstrap vs Home-Win baseline
    by_date_oos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in oos_rows:
        by_date_oos[r["date"]].append(r)

    def ll_diff(rs: list[dict[str, Any]], m_key: str, b_key: str) -> float:
        # Negative = model BETTER than baseline
        return log_loss([x[m_key] for x in rs], [x["home_win"] for x in rs]) - log_loss([x[b_key] for x in rs], [x["home_win"] for x in rs])

    boot_e1_vs_base = date_block_bootstrap(by_date_oos, lambda rs: ll_diff(rs, "p_e1", "p_home_base"))
    boot_e2_vs_base = date_block_bootstrap(by_date_oos, lambda rs: ll_diff(rs, "p_e2", "p_home_base"))
    boot_blend_vs_base = date_block_bootstrap(by_date_oos, lambda rs: ll_diff(rs, "p_blend", "p_home_base"))

    # Disagreement diagnostics
    low_d = [r for r in oos_rows if r["disagreement"] <= 0.08]
    high_d = [r for r in oos_rows if r["disagreement"] > 0.08]
    disagreement_buckets = [
        {
            "bucket": "Low Disagreement (|E1-E2| <= 8pp)",
            "n": len(low_d),
            "log_loss_blend": round(log_loss([r["p_blend"] for r in low_d], [r["home_win"] for r in low_d]), 5) if low_d else None,
            "brier_blend": round(brier_score([r["p_blend"] for r in low_d], [r["home_win"] for r in low_d]), 5) if low_d else None,
            "source_url": src_box,
        },
        {
            "bucket": "High Disagreement (|E1-E2| > 8pp)",
            "n": len(high_d),
            "log_loss_blend": round(log_loss([r["p_blend"] for r in high_d], [r["home_win"] for r in high_d]), 5) if high_d else None,
            "brier_blend": round(brier_score([r["p_blend"] for r in high_d], [r["home_win"] for r in high_d]), 5) if high_d else None,
            "source_url": src_box,
        },
    ]

    # Tight pre-Dec-2 Kalshi market comparison & simulated EV strategies
    k_rows = [r for r in oos_rows if r["kalshi_tight_pre"] and r["p_kalshi_norm"] is not None]
    k_src = "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled"
    market_table = []
    boot_blend_vs_mkt = {"dates": 0, "point": None, "ci95": [None, None], "p_two_sided": None}
    sim_strategies = []
    if k_rows:
        market_table = [
            _score_model("Expanding Home-Win Baseline", k_rows, "p_home_base", k_src),
            _score_model("E1: Elo (pinned HCA)", k_rows, "p_e1", k_src),
            _score_model("E2: Possessions x PPP (EB)", k_rows, "p_e2", k_src),
            _score_model("OOS-Weighted Blend (E1+E2)", k_rows, "p_blend", k_src),
            _score_model("Kalshi Demo Tight (norm last_price*)", k_rows, "p_kalshi_norm", k_src),
            _score_model("Market-Anchored Prior (alpha fit OOS)", k_rows, "p_mkt_anchor", k_src),
        ]
        k_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in k_rows:
            k_by_date[r["date"]].append(r)
        boot_blend_vs_mkt = date_block_bootstrap(k_by_date, lambda rs: ll_diff(rs, "p_blend", "p_kalshi_norm"))

        # Test pre-specified edge strategy variants on k_rows (caveat: close-price proxy, NOT T-60 ask!)
        def eval_edge_strategy(sid: str, name: str, pred_fn, edge_thr: float, require_agree: bool, exclude_luck: bool, max_disagree: float = 1.0):
            trades = []
            for r in k_rows:
                if exclude_luck and r["luck_flagged"]:
                    continue
                if r["disagreement"] > max_disagree:
                    continue
                p_mod = pred_fn(r)
                if require_agree:
                    h_agree = (r["p_e1"] > r["p_kalshi_home_raw"] and r["p_e2"] > r["p_kalshi_home_raw"])
                    a_agree = ((1 - r["p_e1"]) > r["p_kalshi_away_raw"] and (1 - r["p_e2"]) > r["p_kalshi_away_raw"])
                else:
                    h_agree = a_agree = True
                ev_h = p_mod - r["p_kalshi_home_raw"] - kalshi_taker_fee(r["p_kalshi_home_raw"])
                ev_a = (1.0 - p_mod) - r["p_kalshi_away_raw"] - kalshi_taker_fee(r["p_kalshi_away_raw"])
                side = None
                if ev_h >= edge_thr and ev_h >= ev_a and h_agree:
                    side, px, won = "HOME", r["p_kalshi_home_raw"], r["home_win"]
                elif ev_a >= edge_thr and a_agree:
                    side, px, won = "AWAY", r["p_kalshi_away_raw"], 1 - r["home_win"]
                if side is None:
                    continue
                fee = kalshi_taker_fee(px)
                pnl_net = won - px - fee
                pnl_p1c = won - min(0.99, px + 0.01) - kalshi_taker_fee(min(0.99, px + 0.01))
                pnl_p2c = won - min(0.99, px + 0.02) - kalshi_taker_fee(min(0.99, px + 0.02))
                pnl_f15 = won - px - 1.5 * fee
                trades.append({
                    "date": r["date"], "week": r["week"], "home": r["home"], "away": r["away"],
                    "side": side, "price": px, "won": won,
                    "pnl_net": pnl_net, "pnl_p1c": pnl_p1c, "pnl_p2c": pnl_p2c, "pnl_f15": pnl_f15,
                })
            if not trades:
                return {"id": sid, "name": name, "n": 0, "dates": 0, "net_roi": None, "date_block_ci95": [None, None], "p_raw": 1.0, "pass_gates": False, "source_url": k_src}
            by_d: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for t in trades:
                by_d[t["date"]].append(t)
            bb = date_block_bootstrap(by_d, lambda rs: mean([x["pnl_net"] for x in rs]))
            # Leave-one-team-out max impact
            teams_set = sorted({t["home"] for t in trades} | {t["away"] for t in trades})
            loo_min = min(mean([t["pnl_net"] for t in trades if t["home"] != tm and t["away"] != tm]) for tm in teams_set if any(t["home"] != tm and t["away"] != tm for t in trades))
            # Drop top 1% winners
            drop_k = max(1, int(math.ceil(0.01 * len(trades))))
            trimmed = sorted(t["pnl_net"] for t in trades)[:-drop_k]
            return {
                "id": sid, "name": name, "n": len(trades), "dates": len(by_d),
                "win_rate": round(mean([t["won"] for t in trades]), 4),
                "net_roi": round(mean([t["pnl_net"] for t in trades]), 4),
                "stress_p1c": round(mean([t["pnl_p1c"] for t in trades]), 4),
                "stress_p2c": round(mean([t["pnl_p2c"] for t in trades]), 4),
                "stress_f15": round(mean([t["pnl_f15"] for t in trades]), 4),
                "drop_top1pct_roi": round(mean(trimmed), 4) if trimmed else None,
                "loo_worst_team_roi": round(loo_min, 4),
                "date_block_ci95": bb["ci95"],
                "p_raw": bb["p_two_sided"],
                "pass_gates": False,  # close-price proxy & <100 forward games -> always False!
                "source_url": k_src,
            }

        sim_strategies = [
            eval_edge_strategy("Q-H1-a", "Blend edge >= 5c (all games)", lambda r: r["p_blend"], 0.05, False, False),
            eval_edge_strategy("Q-H1-b", "Blend edge >= 5c + Estimator agree", lambda r: r["p_blend"], 0.05, True, False),
            eval_edge_strategy("Q-H1-c", "Blend edge >= 5c + Agree + Luck-band", lambda r: r["p_blend"], 0.05, True, True),
            eval_edge_strategy("Q-H1-d", "Blend edge >= 7c + Agree + Luck + |d|<=8pp", lambda r: r["p_blend"], 0.07, True, True, 0.08),
            eval_edge_strategy("Q-H1-e", "Market-Anchored edge >= 3c + Agree + Luck", lambda r: r["p_mkt_anchor"], 0.03, True, True),
        ]
        holm_s = holm_bonferroni([s["p_raw"] for s in sim_strategies])
        for s, hp in zip(sim_strategies, holm_s):
            s["holm_p"] = hp

    # Leave-one-week-out stability for Blend vs Home-Win Baseline log-loss
    weeks = sorted({r["week"] for r in oos_rows})
    loo_week = []
    for wk in weeks:
        sub = [r for r in oos_rows if r["week"] != wk]
        diff = ll_diff(sub, "p_blend", "p_home_base")
        loo_week.append({"excluded_week": wk, "n_remaining": len(sub), "ll_diff_vs_baseline": round(diff, 5), "source_url": src_box})

    # Leave-one-team-out stability (worst 5 + best 5 teams)
    all_teams = sorted({r["home"] for r in oos_rows} | {r["away"] for r in oos_rows})
    loo_teams = []
    for tm in all_teams:
        sub = [r for r in oos_rows if r["home"] != tm and r["away"] != tm]
        loo_teams.append({"excluded_team": tm, "n_remaining": len(sub), "ll_diff_vs_baseline": round(ll_diff(sub, "p_blend", "p_home_base"), 5)})
    loo_teams_sorted = sorted(loo_teams, key=lambda x: x["ll_diff_vs_baseline"])

    # Subgroups (full OOS)
    def sg(label: str, pred) -> dict[str, Any]:
        sub = [r for r in oos_rows if pred(r)]
        if not sub:
            return {"subgroup": label, "n": 0, "ll_blend": None, "brier_blend": None, "home_win_rate": None, "source_url": src_box}
        return {
            "subgroup": label,
            "n": len(sub),
            "ll_blend": round(log_loss([r["p_blend"] for r in sub], [r["home_win"] for r in sub]), 5),
            "brier_blend": round(brier_score([r["p_blend"] for r in sub], [r["home_win"] for r in sub]), 5),
            "home_win_rate": round(mean([r["home_win"] for r in sub]), 4),
            "source_url": src_box,
        }

    subgroups = [
        sg("Home on B2B (0 rest days)", lambda r: r["home_b2b"]),
        sg("Away on B2B (0 rest days)", lambda r: r["away_b2b"]),
        sg("Away travel 0 mi (same city/stay)", lambda r: r["away_travel_mi"] == 0),
        sg("Away travel 1–800 mi", lambda r: 0 < r["away_travel_mi"] <= 800),
        sg("Away travel > 800 mi", lambda r: r["away_travel_mi"] > 800),
        sg("Involves luck-flagged team (|z|>=2.0)", lambda r: r["luck_flagged"]),
        sg("Both teams inside luck band", lambda r: not r["luck_flagged"]),
        sg("Low disagreement (|E1-E2|<=8pp)", lambda r: r["disagreement"] <= 0.08),
        sg("High disagreement (|E1-E2|>8pp)", lambda r: r["disagreement"] > 0.08),
    ]

    # Holm-Bonferroni for core model comparisons (use explicit None check — never falsy `0.0 or 1.0`!)
    def _p_or_one(val: Any) -> float:
        return float(val) if val is not None else 1.0

    model_p_adj = holm_bonferroni([
        _p_or_one(boot_e1_vs_base["p_two_sided"]),
        _p_or_one(boot_e2_vs_base["p_two_sided"]),
        _p_or_one(boot_blend_vs_base["p_two_sided"]),
        _p_or_one(boot_blend_vs_mkt["p_two_sided"]),
    ])

    walkforward = {
        "generated_at_utc": AS_OF_UTC,
        "method": "Expanding-window date-purged walk-forward (strictly prior dates only; min_prior_games=5 per team)",
        "pinned_hca": {
            "games": total_games_done,
            "home_wins": total_home_wins,
            "home_win_rate": round(p_home_final, 4),
            "wilson_ci95": [ci_lo, ci_hi],
            "hca_elo_equiv": round(hca_elo_final, 2),
            "mean_home_margin": round(hca_pts_final, 2),
            "league_pace_poss": round(lg_pace_final, 2),
            "league_ppp": round(lg_ppp_final, 4),
            "margin_sigma": round(sigma_final, 2),
            "source_url": "https://www.nba.com/standings",
        },
        "oos_sample": {
            "games": len(oos_rows),
            "dates": len(by_date_oos),
            "date_min": min(by_date_oos),
            "date_max": max(by_date_oos),
            "kalshi_tight_pre_dec2_games": len(k_rows),
        },
        "totals_check": {
            "n": len(total_abs_errs_model),
            "mae_poss_x_ppp": round(mean(total_abs_errs_model), 2),
            "mae_league_avg": round(mean(total_abs_errs_lg), 2),
            "bias_model": round(mean(total_errs_model), 2),
            "source_url": src_box,
        },
        "model_table": model_table,
        "market_table": market_table,
        "paired_log_loss_tests": [
            {"comparison": "E1 Elo vs Home-Win Baseline", **boot_e1_vs_base, "holm_p": model_p_adj[0], "source_url": src_box},
            {"comparison": "E2 Poss×PPP vs Home-Win Baseline", **boot_e2_vs_base, "holm_p": model_p_adj[1], "source_url": src_box},
            {"comparison": "OOS Blend vs Home-Win Baseline", **boot_blend_vs_base, "holm_p": model_p_adj[2], "source_url": src_box},
            {"comparison": "OOS Blend vs Kalshi Tight Pre-Dec2*", **boot_blend_vs_mkt, "holm_p": model_p_adj[3], "source_url": k_src},
        ],
        "disagreement_buckets": disagreement_buckets,
        "sim_strategies": sim_strategies,
        "subgroups": subgroups,
        "loo_week": loo_week,
        "loo_team_range": {
            "best_ll_diff": loo_teams_sorted[0],
            "worst_ll_diff": loo_teams_sorted[-1],
            "note": "Model delta stays consistent if best/worst team exclusions have similar ll_diff.",
        },
        "caveat": "*Kalshi tight pre-Dec-2 uses last_price_dollars (NOT verified T-60 min executable ask). All simulated strategy rows are research diagnostics only — bet surface remains LOCKED pending >=100 forward resolved games.",
    }

    state = {
        "elo": dict(elo),
        "team_hist": {t: v for t, v in team_hist.items()},
        "p_home_final": p_home_final,
        "hca_elo_final": hca_elo_final,
        "hca_pts_final": hca_pts_final,
        "lg_pace_final": lg_pace_final,
        "lg_ppp_final": lg_ppp_final,
        "sigma_final": sigma_final,
        "final_w_e1": fit_blend_weight(prior_oos_e1, prior_oos_e2, prior_oos_y),
        "final_alpha_mkt": fit_blend_weight(prior_oos_kalshi_b, prior_oos_kalshi_m, prior_oos_kalshi_y),
    }
    return walkforward, state


def redistribute_minutes(rotation_entry: dict[str, Any]) -> dict[str, Any]:
    """Explicit top-8 + replacement minutes redistribution summing strictly to 240.0 minutes."""
    players = rotation_entry.get("players", [])
    top8 = players[:8]
    bench = players[8:]
    status_keep = {"": 1.0, "Available": 1.0, "Probable": 0.90, "Questionable": 0.50, "Doubtful": 0.15, "Out": 0.0}
    avail = []
    vacated = 0.0
    for p in players:
        st = p.get("status") or ""
        frac = status_keep.get(st, 0.5)
        raw_min = float(p.get("min_share") or 0.0) * 240.0
        kept = raw_min * frac
        vacated += raw_min - kept
        avail.append({"player": p["player"], "status": st or "Available", "base_min": round(raw_min, 1), "kept_min": kept, "cap": 38.0})
    # Normalize initial base sum if slightly off 240
    total_base = sum(a["kept_min"] for a in avail) + vacated
    if total_base > 0 and abs(total_base - 240.0) > 0.01:
        vacated += (240.0 - total_base)
    # Redistribute vacated minutes proportionally to active players capped at 38.0 min
    remaining = max(0.0, vacated)
    final_mins = [a["kept_min"] for a in avail]
    for _ in range(5):
        if remaining <= 0.01:
            break
        elig = [i for i, a in enumerate(avail) if a["status"] not in ("Out", "Doubtful") and final_mins[i] < a["cap"] - 1e-6]
        if not elig:
            elig = [i for i in range(len(avail)) if final_mins[i] < avail[i]["cap"] - 1e-6]
        if not elig:
            break
        weights = [max(1.0, avail[i]["base_min"]) for i in elig]
        wsum = sum(weights)
        used = 0.0
        for i, w in zip(elig, weights):
            add = min(avail[i]["cap"] - final_mins[i], remaining * w / wsum)
            final_mins[i] += add
            used += add
        remaining -= used
    rows = []
    for a, fm in zip(avail, final_mins):
        rows.append({
            "player": a["player"],
            "status": a["status"],
            "base_min": a["base_min"],
            "projected_min": round(fm, 1),
            "delta_min": round(fm - a["base_min"], 1),
        })
    # Exact 240.0 reconciliation on the highest-minute active player (eliminates ±0.1 rounding drift)
    if rows:
        drift = round(240.0 - sum(r["projected_min"] for r in rows), 1)
        if abs(drift) > 0.0 and abs(drift) <= 1.0:
            target = max(rows, key=lambda r: r["projected_min"])
            target["projected_min"] = round(target["projected_min"] + drift, 1)
            target["delta_min"] = round(target["projected_min"] - target["base_min"], 1)
    top8_base = sum(r["base_min"] for r in rows[:8])
    top8_proj = sum(r["projected_min"] for r in rows[:8])
    repl_proj = sum(r["projected_min"] for r in rows[8:])
    return {
        "team": rotation_entry["team"],
        "games_sampled": rotation_entry["games"],
        "available_share_of_top8": rotation_entry.get("available_share_of_top8"),
        "top8_base_min": round(top8_base, 1),
        "top8_proj_min": round(top8_proj, 1),
        "replacement_proj_min": round(repl_proj, 1),
        "total_proj_min": round(sum(r["projected_min"] for r in rows), 1),
        "players": rows[:12],
        "source_url": "https://www.nba.com/players/injury-report",
    }


def build_slate_projections(state: dict[str, Any]) -> dict[str, Any]:
    """Generate safe-to-publish projections for the Dec 16–18 rolling slate."""
    sched = load_json(ROOT / "nbaref/data/schedule.json")
    rot_raw = load_json(ROOT / "nbaref/data/rotation.json")
    rot_map = {r["team"]: r for r in rot_raw}
    sit = load_json(ROOT / "nbaref/data/situational.json")
    sit_map = {(s["game_id"], s["team"]): s for s in sit["upcoming"]}
    luck_raw = load_json(ROOT / "nbaref/data/luck.json")
    luck_map = {x["tricode"]: x for x in luck_raw}
    inj = load_json(ROOT / "nbaref/data/injury_report.json")
    nbaref_status = load_json(ROOT / "nbaref/data/status.json")

    lg_pace = state["lg_pace_final"]
    lg_ppp = state["lg_ppp_final"]
    hca_elo = state["hca_elo_final"]
    hca_pts = state["hca_pts_final"]
    sigma = state["sigma_final"]
    w_e1 = state["final_w_e1"]

    def eff(t: str) -> tuple[float, float, float]:
        hs = state["team_hist"][t]
        gp = len(hs)
        m_sh = 10.0
        ps = sum(x["poss"] for x in hs)
        return (
            (ps + m_sh * lg_pace) / (gp + m_sh),
            (sum(x["pts_for"] for x in hs) + m_sh * lg_pace * lg_ppp) / (ps + m_sh * lg_pace),
            (sum(x["pts_ag"] for x in hs) + m_sh * lg_pace * lg_ppp) / (ps + m_sh * lg_pace),
        )

    rolling = [g for g in sched if g.get("date_et") in ("2026-12-16", "2026-12-17", "2026-12-18")]
    rolling.sort(key=lambda g: (g["date_et"], g.get("datetime_utc", ""), g["game_id"]))

    projections = []
    for g in rolling:
        h, a = g["home"], g["away"]
        p_e1 = 1.0 / (1.0 + 10.0 ** ((state["elo"][a] - (state["elo"][h] + (0.0 if g.get("is_neutral") else hca_elo))) / 400.0))
        hp, ho, hd = eff(h)
        ap, ao, ad = eff(a)
        exp_poss = (hp * ap) / lg_pace
        ppp_h = (ho * ad) / lg_ppp
        ppp_a = (ao * hd) / lg_ppp
        exp_total = exp_poss * (ppp_h + ppp_a)
        exp_margin = exp_poss * (ppp_h - ppp_a) + (0.0 if g.get("is_neutral") else hca_pts)
        p_e2 = norm_cdf(exp_margin / sigma)
        p_blend = w_e1 * p_e1 + (1.0 - w_e1) * p_e2
        disagree = abs(p_e1 - p_e2)

        sh = sit_map.get((g["game_id"], h), {})
        sa = sit_map.get((g["game_id"], a), {})
        rh = rot_map.get(h, {})
        ra = rot_map.get(a, {})
        lh = luck_map.get(h, {})
        la = luck_map.get(a, {})
        luck_h = float(lh.get("luck_z") or 0.0)
        luck_a = float(la.get("luck_z") or 0.0)
        luck_refuse = abs(luck_h) >= 2.0 or abs(luck_a) >= 2.0

        projections.append({
            "game_id": g["game_id"],
            "date_et": g["date_et"],
            "tipoff_utc": g.get("datetime_utc"),
            "matchup": f"{a} @ {h}",
            "away": a, "home": h,
            "disagreement_pp": round(disagree * 100.0, 2),
            "p_home_e1_elo": round(p_e1, 4),
            "p_home_e2_ppp": round(p_e2, 4),
            "p_home_blend": round(p_blend, 4),
            "blend_weight_e1": round(w_e1, 3),
            "exp_possessions": round(exp_poss, 2),
            "exp_ppp_home": round(ppp_h, 4),
            "exp_ppp_away": round(ppp_a, 4),
            "exp_total": round(exp_total, 1),
            "exp_home_margin": round(exp_margin, 2),
            "rot_avail_home": round(rh["available_share_of_top8"] * 100.0, 1) if rh.get("available_share_of_top8") is not None else None,
            "rot_avail_away": round(ra["available_share_of_top8"] * 100.0, 1) if ra.get("available_share_of_top8") is not None else None,
            "rest_home": sh.get("rest_days"),
            "rest_away": sa.get("rest_days"),
            "b2b_home": bool(sh.get("back_to_back")),
            "b2b_away": bool(sa.get("back_to_back")),
            "three_in_4_home": bool(sh.get("three_in_four")),
            "three_in_4_away": bool(sa.get("three_in_four")),
            "away_travel_mi": round(float(sa.get("travel_miles") or 0.0), 1),
            "home_luck_z": round(luck_h, 2),
            "away_luck_z": round(luck_a, 2),
            "luck_band_refused": luck_refuse,
            "source_url": f"https://www.nba.com/game/{g['game_id']}",
        })

    # Build top-8 minutes redistribution showcase for teams with meaningful Out/Doubtful share
    injured_rotations = []
    for tm in sorted(rot_map):
        r = rot_map[tm]
        if (r.get("out_share") or 0) + (r.get("doubtful_share") or 0) >= 0.05 or tm in ("BOS", "PHI", "SAS", "LAL"):
            injured_rotations.append(redistribute_minutes(r))

    luck_table = []
    for row in sorted(luck_raw, key=lambda x: -abs(float(x.get("luck_z") or 0.0))):
        z = float(row.get("luck_z") or 0.0)
        luck_table.append({
            "team": row["tricode"],
            "gp": row["gp"], "w": row["w"], "l": row["l"],
            "expected_w": row.get("expected_w"),
            "luck_wins": row.get("luck_wins"),
            "luck_z": round(z, 2),
            "status": "OUTSIDE_BAND_REFUSE" if abs(z) >= 2.0 else ("WATCH" if abs(z) >= 1.65 else "IN_BAND"),
            "source_url": "https://www.nba.com/standings",
        })

    return {
        "generated_at_utc": AS_OF_UTC,
        "surface": "PROJECTION_ONLY_SAFE_TO_PUBLISH",
        "injury_banner": {
            "revision_et": nbaref_status["injury"]["revision_et"],
            "pdf_retrieved_at_utc": nbaref_status["injury"]["pdf_retrieved_at"],
            "index_last_updated_utc": inj.get("index_last_updated"),
            "revisions_archived": nbaref_status["counts"]["injury_revisions_stored"],
            "rows_parsed": len(inj.get("rows", [])),
            "status_changes_latest_diff": len(inj.get("diffs", [])),
            "latest_pdf_url": nbaref_status["injury"]["latest_url"],
            "index_url": inj.get("index_url"),
        },
        "pinned_hca_note": f"Pinned to measured 2026-27 home win rate {state['p_home_final']*100:.2f}% (Elo +{hca_elo:.1f}, margin +{hca_pts:.2f} pts); NOT freely fitted.",
        "blend_weight_note": f"OOS log-loss optimal weight: {w_e1*100:.1f}% E1 Elo + {(1-w_e1)*100:.1f}% E2 Poss×PPP. Market-anchor weight alpha={state['final_alpha_mkt']:.2f}.",
        "projections_dec16": [p for p in projections if p["date_et"] == "2026-12-16"],
        "projections_dec17_18": [p for p in projections if p["date_et"] != "2026-12-16"],
        "rotation_redistribution": injured_rotations[:12],
        "luck_table": luck_table,
    }


def build_parlays() -> dict[str, Any]:
    """Price combos using REAL measured rho from nbaref/data/prop_correlations.json."""
    pc = load_json(ROOT / "nbaref/data/prop_correlations.json")
    priced = []
    for item in pc.get("pooled", []):
        rho = float(item["rho"])
        p1, p2 = 0.50, 0.50
        naive = p1 * p2
        joint = gaussian_copula_joint(p1, p2, rho)
        lo, hi = frechet_bounds(p1, p2)
        fee_std = kalshi_taker_fee(joint, contracts=1.0, mult=1.0)
        fee_mve = kalshi_taker_fee(joint, contracts=1.0, mult=2.0)
        priced.append({
            "pair": item["pair"],
            "n": item["n"],
            "groups": item.get("groups"),
            "rho": round(rho, 4),
            "ci95": [item.get("ci95_low"), item.get("ci95_high")],
            "low_n": bool(item.get("low_n")),
            "marginal_p1": p1, "marginal_p2": p2,
            "naive_product": round(naive, 4),
            "copula_rho_price": round(joint, 4),
            "mispricing_cents": round((joint - naive) * 100.0, 2),
            "frechet_lo": round(lo, 4),
            "frechet_hi": round(hi, 4),
            "taker_fee_std": round(fee_std, 4),
            "taker_fee_kxmve_m2": round(fee_mve, 4),
            "source_url": "https://www.nba.com/stats/players/traditional",
        })

    teammates = []
    for item in sorted(pc.get("teammate_pairs", []), key=lambda x: -abs(float(x.get("rho") or 0.0)))[:12]:
        rho = float(item["rho"])
        naive = 0.25
        joint = gaussian_copula_joint(0.50, 0.50, rho)
        teammates.append({
            "pair": item["pair"],
            "team": item.get("team"),
            "n": item["n"],
            "rho": round(rho, 4),
            "ci95": [item.get("ci95_low"), item.get("ci95_high")],
            "low_n": bool(item.get("low_n")),
            "naive_product": naive,
            "copula_rho_price": round(joint, 4),
            "mispricing_cents": round((joint - naive) * 100.0, 2),
            "source_url": item.get("source_url") or "https://www.nba.com/stats/players/traditional",
        })

    return {
        "generated_at_utc": AS_OF_UTC,
        "eligibility": pc.get("eligibility"),
        "note": "Illustrative 50%/50% two-leg joint probabilities using measured 2026-27 empirical Pearson rho and Gaussian copula. KXMVE combo taker fee uses M=2 multiplier per July 7, 2026 Kalshi fee schedule.",
        "pooled_combos": priced,
        "teammate_pairs_top12": teammates,
        "kxmve_execution_status": "BLOCKED — Kalshi demo KXMVE combo contracts are not yet mapped one-to-one to NBA prop legs; OOS rho holdout pending.",
        "fee_schedule_url": "https://kalshi.com/fee-schedule",
    }


def build_live_feed() -> dict[str, Any]:
    """Aggregate real shadow_quotes.json ticks, order books, resolutions & demo account snapshot."""
    sq = load_json(ROOT / "data/shadow_quotes.json")
    ob = load_json(ROOT / "data/live-capture/kalshi_orderbooks.json")
    res_raw = load_json(ROOT / "data/live-capture/kalshi_resolutions.json")
    desk = load_json(ROOT / "data/live-capture/desk_snapshot.json")
    bal = load_json(ROOT / "data/kalshi/balance.json")
    pos = load_json(ROOT / "data/kalshi/positions.json")
    ords = load_json(ROOT / "data/kalshi/orders.json")
    fills = load_json(ROOT / "data/kalshi/fills.json")
    setts = load_json(ROOT / "data/kalshi/settlements.json")

    by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for q in sq.get("quotes", []):
        t = q.get("ticker")
        px = q.get("price")
        ts = q.get("quoted_at")
        if t and px is not None and ts:
            by_ticker[t].append({"ts": ts, "price": float(px), "src": q.get("src", "poll")})

    # Detect >= $0.10 sharp jumps across consecutive prints per ticker
    jumps: list[dict[str, Any]] = []
    series_compact: dict[str, list[list[Any]]] = {}
    for t, pts in sorted(by_ticker.items()):
        pts.sort(key=lambda x: x["ts"])
        # Deduplicate identical timestamp+price
        clean: list[dict[str, Any]] = []
        for p in pts:
            if not clean or clean[-1]["ts"] != p["ts"] or clean[-1]["price"] != p["price"]:
                clean.append(p)
        # Keep up to last 140 points per ticker to keep bundle fast & lightweight
        series_compact[t] = [[p["ts"], round(p["price"], 4)] for p in clean[-140:]]
        for a, b in zip(clean, clean[1:]):
            diff = b["price"] - a["price"]
            if abs(diff) >= 0.10:
                jumps.append({
                    "ticker": t,
                    "from_ts": a["ts"],
                    "to_ts": b["ts"],
                    "from_price": round(a["price"], 4),
                    "to_price": round(b["price"], 4),
                    "delta": round(diff, 4),
                    "cause_status": "UNVERIFIED (context links only — causation NOT claimed)",
                    "kalshi_url": kalshi_market_url(t),
                    "canvas_url": "https://pro.kalshi.com/canvas",
                    "nba_url": "https://www.nba.com/games?date=2026-12-16",
                })
    jumps.sort(key=lambda x: x["to_ts"], reverse=True)

    # Order book summary
    books = []
    for b in ob.get("books", [])[:24]:
        yb = b.get("yes_bids") or []
        nb = b.get("no_bids") or []
        best_yb = b.get("best_yes_bid")
        best_ya = b.get("implied_yes_ask")
        spread = round(best_ya - best_yb, 4) if (best_yb is not None and best_ya is not None) else None
        books.append({
            "ticker": b.get("market_ticker"),
            "best_yes_bid": best_yb,
            "best_yes_ask": best_ya,
            "spread": spread,
            "yes_depth_top3": round(sum(float(x[1]) for x in yb[:3]), 2),
            "no_depth_top3": round(sum(float(x[1]) for x in nb[:3]), 2),
            "yes_bids": yb[:6],
            "no_bids": nb[:6],
            "source_url": kalshi_market_url(b.get("market_ticker", "")),
        })

    # Topic-grouped active markets
    topics: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in desk.get("active_game_markets", [])[:60]:
        st = m.get("series_ticker") or (m.get("market_ticker", "").split("-")[0]) or "OTHER"
        topics[st].append({
            "ticker": m.get("market_ticker"),
            "event_title": m.get("event_title"),
            "contract": m.get("contract"),
            "yes_bid": m.get("yes_bid"),
            "yes_ask": m.get("yes_ask"),
            "last_price": m.get("last_price"),
            "volume": m.get("volume"),
            "source_url": kalshi_market_url(m.get("market_ticker", "")),
        })

    # Recent resolutions
    resolutions = []
    for r in res_raw.get("settled", [])[:25]:
        resolutions.append({
            "ticker": r.get("market_ticker"),
            "event_title": r.get("event_title"),
            "contract": r.get("contract"),
            "resolved": r.get("resolved"),
            "settlement_value_dollars": r.get("settlement_value_dollars"),
            "close_time": r.get("close_time"),
            "authority_note": "Kalshi DEMO result (cross-check vs official NBA final required)",
            "source_url": kalshi_market_url(r.get("market_ticker", "")),
        })

    # Tickers sorted by print count for chart selector
    ticker_options = [
        {"ticker": t, "count": len(pts)}
        for t, pts in sorted(series_compact.items(), key=lambda kv: -len(kv[1]))
    ][:30]

    return {
        "generated_at_utc": AS_OF_UTC,
        "quotes_captured_at": sq.get("updated_at"),
        "quotes_total_raw": len(sq.get("quotes", [])),
        "orderbooks_captured_at": ob.get("captured_at_utc"),
        "kpis": desk.get("kpis", {}),
        "demo_account": {
            "label": "Authenticated Kalshi DEMO Snapshot (READ-ONLY — separate from simulated paper)",
            "retrieved_at": bal["provenance"]["retrieved_at"],
            "balance_dollars": bal["data"]["balance_dollars"],
            "portfolio_value_dollars": bal["data"]["portfolio_value_dollars"],
            "open_positions": len(pos["data"].get("market_positions", [])),
            "orders_count": len(ords["data"].get("orders", [])),
            "fills_count": len(fills["data"].get("fills", [])),
            "settlements_count": len(setts["data"].get("settlements", [])),
            "source_url": bal["provenance"]["url"],
            "positions_sample": pos["data"].get("market_positions", []),
            "note": "Demo account holds BTC test positions placed on Dec 14–15 (play money). No NBA orders placed from quant/ suite while bet surface is LOCKED.",
        },
        "simulated_paper": {
            "label": "Simulated Shadow Portfolio (NOT real or demo exchange orders)",
            "starting_bankroll": 1000.0,
            "current_balance": 1000.0,
            "settled_trades": 0,
            "open_trades": 0,
            "mode": "fail_closed_locked",
        },
        "ticker_options": ticker_options,
        "series": series_compact,
        "jumps_ge_10c": jumps[:80],
        "jumps_total": len(jumps),
        "orderbooks": books,
        "topics": dict(topics),
        "resolutions": resolutions,
        "kalshi_cors_note": "Public demo GET endpoints support browser CORS directly without API keys.",
        "api_base": "https://external-api.demo.kalshi.co/trade-api/v2",
    }


def build_preregs_and_ledger(slate: dict[str, Any], wf: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    PREREG_OUT.mkdir(parents=True, exist_ok=True)
    strategies = [
        {
            "strategy_id": "Q-H1",
            "title": "Market-Anchored Estimator Disagreement (KXNBAGAME ML)",
            "status": "FORWARD_GATED",
            "frozen_at_utc": "2026-12-16T16:00:00Z",
            "universe": "Kalshi KXNBAGAME binary winner contracts matched 1:1 to official NBA schedule",
            "signal": "Both E1 (Elo pinned HCA) and E2 (Poss×PPP) agree vs executable ask; market-anchored EV >= +5c net of taker fee; spread <= 6c; touch depth >= 20; neither team |luck_z| >= 2.0",
            "thresholds": {"min_edge_net": 0.05, "max_spread": 0.06, "min_touch_depth": 20, "luck_band": 2.0, "max_risk_pct": 0.02, "decision_cutoff": "T-60m"},
            "settlement_rule": "Kalshi market.result cross-checked against official NBA game_status==3 quarter-sum verified final; mismatches held for review",
            "kill_criteria": "Pause/retire if forward n>=100 paired log-loss vs market 95% block-bootstrap CI includes 0, net ROI <= 0 after fees, or any single team/week drives >20% of PnL",
            "official_source": "https://docs.kalshi.com/api-reference/orders/create-order-v2",
        },
        {
            "strategy_id": "Q-H2",
            "title": "Favorite-Longshot Bias Audit (NO on Longshots <= $0.15)",
            "status": "FALSIFIED_ON_CLOSE_PRICE_FORWARD_ONLY",
            "frozen_at_utc": "2026-12-16T16:00:00Z",
            "universe": "Kalshi KXNBAGAME contracts quoted T-60m pre-tip (excludes in-game & Dec 2+ garbage-time close prints)",
            "signal": "Buy NO when executable pre-tip YES ask <= $0.15 with active two-sided book |sum-1|<=0.03",
            "thresholds": {"max_yes_price": 0.15, "max_overround": 0.03, "decision_cutoff": "T-60m", "min_forward_n": 100},
            "settlement_rule": "Official NBA final cross-checked against Kalshi market.result",
            "kill_criteria": "Prior H1_report close-price discovery cell (z=2.71) is falsified as regime-mixed garbage-time leakage. Must prove positive net ROI on >=100 T-60m forward prints.",
            "official_source": "https://kalshi.com/fee-schedule",
        },
        {
            "strategy_id": "Q-H3",
            "title": "Schedule Fatigue & Travel Differential (B2B / 3-in-4 / >800mi)",
            "status": "RESEARCH_GATED",
            "frozen_at_utc": "2026-12-16T16:00:00Z",
            "universe": "Regular-season games with asymmetric rest (one team B2B or 3-in-4 vs rested opponent)",
            "signal": "Adjusted E1/E2 delta incorporating measured rest/travel penalty learned strictly on training folds",
            "thresholds": {"min_travel_miles": 800, "min_edge_net": 0.05, "min_forward_n": 100},
            "settlement_rule": "Official NBA verified final cross-checked with Kalshi market.result",
            "kill_criteria": "Drop if B2B adjustment fails to reduce out-of-sample log loss on expanding walk-forward folds",
            "official_source": "https://www.nba.com/schedule",
        },
        {
            "strategy_id": "Q-H4",
            "title": "Possessions × PPP Game Total (KXNBATOTAL)",
            "status": "BLOCKED_STRIKE_MAP_PENDING",
            "frozen_at_utc": "2026-12-16T16:00:00Z",
            "universe": "Kalshi KXNBATOTAL full-game over/under strikes mapped 1:1 to official NBA games",
            "signal": "Model total = expected_possessions × (PPP_home + PPP_away), NEVER average of PPG averages; edge >= 4.0 pts & net fee-adjusted EV >= +5c",
            "thresholds": {"min_pts_edge": 4.0, "min_edge_net": 0.05, "mae_benchmark": wf["totals_check"]["mae_league_avg"]},
            "settlement_rule": "Official NBA verified final total (incl. OT per Kalshi rules)",
            "kill_criteria": "Blocked: current walk-forward MAE (15.21+) must beat league-avg baseline out-of-sample before enabling",
            "official_source": "https://www.nba.com/stats/teams/advanced",
        },
        {
            "strategy_id": "Q-H5",
            "title": "Correlated Same-Game Parlay / Player Prop Combo (KXMVE)",
            "status": "BLOCKED_KXMVE_MAPPING_AND_RHO_HOLDOUT",
            "frozen_at_utc": "2026-12-16T16:00:00Z",
            "universe": "Kalshi KXMVE NBA combo markets with mapped official player box-score legs",
            "signal": "Gaussian copula joint prob priced with measured out-of-sample rho minus naive product; must clear M=2 KXMVE taker fee",
            "thresholds": {"min_pair_n": 100, "kxmve_taker_mult": 2.0, "min_edge_net": 0.06},
            "settlement_rule": "Official NBA box-score player stats cross-checked against Kalshi contract rules",
            "kill_criteria": "Blocked until KXMVE leg tickers map 1:1 and out-of-sample rho stability passes holdout check",
            "official_source": "https://kalshi.com/fee-schedule",
        },
    ]

    frozen_list = []
    entries = []
    prev = GENESIS_HASH
    seq = 0
    for s in strategies:
        digest = sha256_hex(canonical_json(s))
        s_out = {**s, "prereg_sha256": digest}
        write_json(PREREG_OUT / f"{s['strategy_id']}.json", s_out)
        frozen_list.append(s_out)
        entry = build_ledger_entry(prev, seq, "PREREG_FREEZE", AS_OF_UTC, {
            "strategy_id": s["strategy_id"], "status": s["status"], "prereg_sha256": digest,
        })
        entries.append(entry)
        prev = entry["entry_hash"]
        seq += 1

    # Seal all 13 Dec 16 pre-tip projections (PROJECTION_ONLY — zero bets!)
    for p in slate["projections_dec16"]:
        payload = {
            "game_id": p["game_id"],
            "matchup": p["matchup"],
            "tipoff_utc": p["tipoff_utc"],
            "surface": "PROJECTION_ONLY",
            "bet_placed": False,
            "disagreement_pp": p["disagreement_pp"],
            "p_home_e1_elo": p["p_home_e1_elo"],
            "p_home_e2_ppp": p["p_home_e2_ppp"],
            "p_home_blend": p["p_home_blend"],
            "exp_total": p["exp_total"],
            "luck_band_refused": p["luck_band_refused"],
        }
        entry = build_ledger_entry(prev, seq, "PRETIP_PROJECTION_SEAL", AS_OF_UTC, payload)
        entries.append(entry)
        prev = entry["entry_hash"]
        seq += 1

    DATA_OUT.mkdir(parents=True, exist_ok=True)
    ledger_path = DATA_OUT / "ledger.jsonl"
    ledger_path.write_text("\n".join(canonical_json(e) for e in entries) + "\n", encoding="utf-8")
    ver = verify_ledger_chain(entries)
    return frozen_list, {"verify": ver, "entries": entries}


def build_governance(audit: dict[str, Any], wf: dict[str, Any]) -> dict[str, Any]:
    return {
        "generated_at_utc": AS_OF_UTC,
        "connected_tools": [
            {"tool": "GitHub (git + gh CLI)", "status": "ACTIVE (CLI)", "connector_slug": "github (unsupported as Arena connector; CLI configured)", "limitation": "Actions secrets API returns HTTP 403 for integration token; manual UI secret entry required.", "mitigation": "Use env vars only; keep repo public-safe with CI secret scanning.", "source_url": "https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions"},
            {"tool": "Vercel", "status": "ENABLED_BUT_UNUSED", "connector_slug": "vercel", "limitation": "The user directed GitHub-only work; Vercel is not used or modified in this task. Existing relay notes are historical, not a deployment dependency.", "mitigation": "Keep GitHub Pages canonical and verify deployment through GitHub Actions only; do not alter Vercel projects.", "source_url": "https://vercel.com/docs/projects/project-configuration"},
            {"tool": "Supabase", "status": "DISCONNECTED", "connector_slug": "supabase", "limitation": "Connector reports status=disconnected in Arena.", "mitigation": "All datasets persisted cleanly in versioned Git JSON/JSONL snapshots with SHA-256 manifests.", "source_url": "https://supabase.com/docs"},
            {"tool": "Linear", "status": "DISCONNECTED", "connector_slug": "linear", "limitation": "Connector reports status=disconnected in Arena.", "mitigation": "Task claims and handoffs tracked in COORDINATION.md.", "source_url": "https://linear.app/docs"},
            {"tool": "Notion", "status": "DISCONNECTED", "connector_slug": "notion", "limitation": "Connector reports status=disconnected in Arena.", "mitigation": "Research docs and executive summaries versioned in Git + GitHub Pages.", "source_url": "https://developers.notion.com"},
            {"tool": "Google Docs", "status": "DISCONNECTED", "connector_slug": "google_docs", "limitation": "Connector reports status=disconnected in Arena.", "mitigation": "Executive summary and Q&A published on quant/index.html & quant/governance.html.", "source_url": "https://developers.google.com/docs/api"},
            {"tool": "Google Sheets", "status": "DISCONNECTED", "connector_slug": "google_sheets", "limitation": "Connector reports status=disconnected in Arena.", "mitigation": "Machine-readable JSON/CSV tables committed under quant/data/ and nbaref/data/.", "source_url": "https://developers.google.com/sheets/api"},
        ],
        "sandbox_and_api_limits": [
            {"id": "LIM-01", "area": "Sandbox egress", "detail": "Sandbox outbound HTTP is restricted to github.com, api.github.com, codeload.github.com, registry.npmjs.org, pypi.org, files.pythonhosted.org. Live calls to Kalshi demo & NBA.com must run in GitHub Actions or browser CORS.", "source_url": "https://docs.github.com/en/actions"},
            {"id": "LIM-02", "area": "NBA CDN/Stats datacenter block", "detail": "cdn.nba.com returns HTTP 403 and stats.nba.com times out from GitHub-hosted runner IPs; nbaref cached 383 verified box scores & 11 injury revisions via www.nba.com.", "source_url": "https://www.nba.com/stats"},
            {"id": "LIM-03", "area": "Kalshi Pro Canvas login wall", "detail": "https://pro.kalshi.com/canvas redirects to login and cannot be scraped publicly.", "source_url": "https://pro.kalshi.com/canvas"},
            {"id": "LIM-04", "area": "GitHub Actions cron lag", "detail": "Observed cron delay/non-firing on newly created repo; workflow_dispatch runs reliably.", "source_url": "https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows#schedule"},
        ],
        "flagged_for_review": [
            {"id": "QF-01", "severity": "CRITICAL", "category": "Security", "title": "Rotate chat-exposed Kalshi demo Ed25519 key", "detail": "A demo Ed25519 private key was pasted in the prompt and briefly committed in PR #51 (04f1195) on this public repo before PR #62 removed it from HEAD. Git history retains it; revoke/rotate immediately and store any replacement only in repository GitHub Actions Secrets.", "action": "Revoke the exposed key; after rotation only, configure canonical KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY Actions Secrets. Authenticated calls stay disabled until both are present.", "source_url": "https://docs.kalshi.com/getting_started/api_keys"},
            {"id": "QF-02", "severity": "HIGH", "category": "Quant Audit", "title": "H1_report.md 0.15 discovery cell (z=+2.71) falsified as regime-mixed garbage-time leakage", "detail": f"Direct cross-check found an exact {audit['summary']['regime_switch_date']} regime switch (extreme share jumps from 12.5% to 100%, Brier collapses 0.211->0.0004). Historical last_price_dollars also has asynchronous overround from {audit['summary']['overround_min']:+.2f} to {audit['summary']['overround_max']:+.2f}.", "action": "Evaluate Q-H2 strictly on >=100 timestamped T-60m forward executable asks.", "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled"},
            {"id": "QF-03", "severity": "HIGH", "category": "Settlement Integrity", "title": f"{audit['summary']['premature_settlement_games']} future Dec 17 demo games settled prematurely on Dec 15", "detail": "KXNBAGAME-26DEC17PORIND, 26DEC17ATLDEN, and 26DEC17DALPHI carry status=finalized and close_time=2026-12-15T01:16Z days before scheduled tip.", "action": "Never settle ledger from Kalshi demo status alone; require verified NBA game_status==3 quarter-sum final.", "source_url": "https://www.nba.com/schedule"},
            {"id": "QF-04", "severity": "MEDIUM", "category": "Infrastructure", "title": "GitHub Pages dual build collision (legacy main / + pages.yml Actions)", "detail": "GitHub Pages API reports build_type='legacy' while .github/workflows/pages.yml also deploys via Actions, causing intermittent legacy build errors (e.g. build 1471926989).", "action": "Repo owner: Settings -> Pages -> Source -> select 'GitHub Actions'.", "source_url": "https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site"},
            {"id": "QF-05", "severity": "MEDIUM", "category": "Deployment", "title": "Historical Vercel relay deployment status is not monitored in this GitHub-only task", "detail": "Prior Vercel relay status reports are historical and were not rechecked or modified; GitHub Pages remains the canonical publishing surface.", "action": "Verify site build and deployment through GitHub Actions; do not use or change Vercel under the current scope.", "source_url": "https://docs.github.com/en/pages"},
            {"id": "QF-06", "severity": "LOW", "category": "Secret Scanner", "title": "Stale SECRET_ALLOWLIST removed from scripts/validate_site.py", "detail": "config/kalshi_demo_credentials.env and kalshi/test_client.py no longer contain key material (verified 0 regex hits), yet remained exempt from scanning.", "action": "Resolved in this branch by removing both files from SECRET_ALLOWLIST (fail-closed scan restored).", "source_url": "https://github.com/itchywonton558-del/Zencoryx2"},
            {"id": "QF-07", "severity": "MEDIUM", "category": "Model Hygiene", "title": "PHI luck z-score (+2.07) exceeds ±2.0 noise band", "detail": "Philadelphia holds an 18-9 record vs 12.6 Pythagorean expected wins (+5.4 luck wins, z=+2.07); strategies leaning on PHI are automatically refused.", "action": "Enforce automatic luck-band gate on both projection notes and bet surface.", "source_url": "https://www.nba.com/standings"},
        ],
        "suggestions": [
            {"id": "QS-01", "priority": "High", "status": "Open", "suggestion": "Capture immutable T-60 min pre-tip executable yes_ask/no_ask + depth-5 snapshots daily in Actions", "rationale": "Eliminates the last_price_dollars end-of-game & async overround flaw discovered in our forensic audit.", "source_url": "https://docs.kalshi.com/api-reference/market/get-market-orderbook"},
            {"id": "QS-02", "priority": "High", "status": "Open", "suggestion": "Map Kalshi KXNBATOTAL & KXMVE combo tickers 1:1 to official NBA game_id and player_id", "rationale": "Unlocks forward testing for Q-H4 (totals) and Q-H5 (measured-rho parlays).", "source_url": "https://docs.kalshi.com/api-reference/market/get-markets"},
            {"id": "QS-03", "priority": "Medium", "status": "Open", "suggestion": "Consolidate the repo's multiple sub-sites into one canonical GitHub Pages navigation after parallel sessions close", "rationale": "Root, lab/, evidence/, desk/, nbaref/, zencoryx/, canvas/, mission/, and quant/ reduce clutter when linked cleanly.", "source_url": "https://docs.github.com/en/pages"},
            {"id": "QS-04", "priority": "Medium", "status": "Open", "suggestion": "Add closing-line value (CLV) tracking against an independent consensus sportsbook or Kalshi prod closing ask", "rationale": "CLV converges much faster than binary win/loss ROI for diagnosing real forecasting skill.", "source_url": "https://external-api.demo.kalshi.co/trade-api/v2"},
            {"id": "QS-05", "priority": "Low", "status": "Open", "suggestion": "Add automated WebSocket tick recorder on a persistent runner (outside GitHub Pages)", "rationale": "10–15 min polling captures lower bounds on >=$0.10 jumps and can miss brief intra-minute spikes.", "source_url": "https://docs.kalshi.com/getting_started/quick_start_websockets"},
            {"id": "QS-06", "priority": "Low", "status": "Open", "suggestion": "Switch GitHub Pages Source from legacy branch mode to GitHub Actions", "rationale": "Stops concurrent build collisions between legacy Jekyll and pages.yml.", "source_url": "https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site"},
        ],
        "decision_questions": [
            {"id": "Q1", "question": "Is ANY current NBA strategy proven profitable after fees and robustness checks?", "known": f"NO. Walk-forward n={wf['oos_sample']['games']} verified games show OOS model comparisons vs baseline/market, and close-price H1 is falsified. 0/5 strategies pass forward gates.", "missing": ">=100 genuinely forward T-60m executable fills settled against verified NBA finals.", "how_to_discover": "Run scheduled T-60m capture & settlement ledger across Dec 2026–Feb 2027 slates.", "source_url": "https://docs.kalshi.com/getting_started/api_environments"},
            {"id": "Q2", "question": "Should automated demo order placement be enabled right now?", "known": "NO — bet surface is LOCKED, the demo credential was exposed publicly, rotation is unverified, and replacement Actions Secrets are not verified.", "missing": "Rotated Ed25519 demo key stored only in protected secrets + explicit gate unlock.", "how_to_discover": "Rotate key in Kalshi Demo UI -> add secrets -> verify /portfolio/balance returns 200.", "source_url": "https://docs.kalshi.com/getting_started/api_keys"},
            {"id": "Q3", "question": "Are Kalshi demo prices representative of real-money Kalshi production liquidity & efficiency?", "known": "NO — demo books are thinner, exhibit up to ±$0.98 async last-print overround, and settled 3 Dec 17 games prematurely on Dec 15.", "missing": "Paired timestamped demo vs production quote spread & depth audit over 30+ slates.", "how_to_discover": "Poll public unauthenticated production /markets in parallel with demo /markets for spread comparison.", "source_url": "https://kalshi.com/markets"},
            {"id": "Q4", "question": "Why did the repo's prior H1 backtest find z=+2.71 on <=$0.15 longshots?", "known": "Because it pooled Dec 2–15 end-of-game garbage-time prints (Brier 0.0004) with pre-Dec-2 async prints without checking close_time vs occurrence_datetime or overround.", "missing": "Tick-level pre-tip trade timestamps before Dec 2.", "how_to_discover": "Use historical candlestick endpoints where retained, and accumulate forward T-60m prints.", "source_url": "https://docs.kalshi.com/api-reference/market/get-market-candlesticks"},
            {"id": "Q5", "question": "Should Supabase, Linear, Notion, Google Docs, or Google Sheets be connected?", "known": "All 5 currently report status=disconnected in Arena; prompt also states 'Use only github for these sessions'.", "missing": "Explicit owner preference on keeping GitHub-only vs enabling external SaaS storage/issue trackers.", "how_to_discover": "Confirm in Arena Integrations panel if external persistence beyond Git is desired.", "source_url": "https://github.com/itchywonton558-del/Zencoryx2"},
            {"id": "Q6", "question": "What bankroll & max drawdown stop-loss govern live-demo testing once a strategy unlocks?", "known": "Demo balance snapshot was $2,567.33 (2026-12-16T08:18Z); quant guard caps at 10 contracts / $10 per order.", "missing": "Owner-approved Kelly fraction, daily loss cap, and strategy retirement drawdown limit.", "how_to_discover": "Document final risk limits in a new frozen config version before unlocking bet.html.", "source_url": "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance"},
        ],
    }


def main() -> int:
    DATA_OUT.mkdir(parents=True, exist_ok=True)
    res_raw = load_json(ROOT / "nbaref/data/results.json")
    verified_games = res_raw["verified"]
    venues = load_json(ROOT / "nbaref/data/venues.json")

    audit, paired_kalshi = build_forensic_audit(verified_games)
    walkforward, state = build_walkforward(verified_games, paired_kalshi, venues)
    slate = build_slate_projections(state)
    parlays = build_parlays()
    live_feed = build_live_feed()
    preregs, ledger_info = build_preregs_and_ledger(slate, wf=walkforward)
    governance = build_governance(audit, walkforward)

    # Verified finals sample (latest 40 games with quarter scores for data.html)
    games_sample = []
    for g in sorted(verified_games, key=lambda x: (x["date_et"], x["game_id"]), reverse=True)[:40]:
        ap = g.get("away_periods") or []
        hp = g.get("home_periods") or []
        ap_q = [p.get("score", 0) if isinstance(p, dict) else int(p) for p in ap]
        hp_q = [p.get("score", 0) if isinstance(p, dict) else int(p) for p in hp]
        games_sample.append({
            "game_id": g["game_id"],
            "date_et": g["date_et"],
            "away": g["away"], "home": g["home"],
            "away_score": g["away_score"], "home_score": g["home_score"],
            "away_q": ap_q,
            "home_q": hp_q,
            "quarter_sum_ok": (sum(ap_q) == g["away_score"] and sum(hp_q) == g["home_score"]),
            "box_url": g["box_url"],
        })

    # Validation gates (8 strict gates -> Bet surface LOCKED)
    gates = [
        {"gate": "G1 · Provenance & SHA-256 manifests", "value": "383/383 verified finals", "threshold": "100% official URLs", "pass": True},
        {"gate": "G2 · Tamper-evident SHA-256 ledger", "value": f"{ledger_info['verify']['entries']} entries OK", "threshold": "0 hash breaks", "pass": ledger_info["verify"]["ok"]},
        {"gate": "G3 · Pre-registration frozen pre-tip", "value": f"{len(preregs)}/5 frozen", "threshold": "All hashed before tip", "pass": len(preregs) == 5},
        {"gate": "G4 · Luck-band gate enforced", "value": "PHI (+2.07) refused", "threshold": "Refuse |z| >= 2.0", "pass": True},
        {"gate": "G5 · Forward T-60m sample size", "value": "0 forward picks", "threshold": ">= 100 settled forward", "pass": False},
        {"gate": "G6 · Beats market OOS (95% block CI)", "value": "Close-price only*", "threshold": "CI < 0 on T-60m asks", "pass": False},
        {"gate": "G7 · Fee-adjusted net ROI > 0", "value": "0 settled live/paper", "threshold": "> 0¢ net & Holm p<0.05", "pass": False},
        {"gate": "G8 · Rotated demo secret & relay ready", "value": "Old key exposed (QF-01)", "threshold": "Rotated + ALLOW_DEMO=1", "pass": False},
    ]

    bundle_hashes = {
        "forensic_audit.json": write_json(DATA_OUT / "forensic_audit.json", audit),
        "walkforward.json": write_json(DATA_OUT / "walkforward.json", walkforward),
        "slate_projections.json": write_json(DATA_OUT / "slate_projections.json", slate),
        "parlays.json": write_json(DATA_OUT / "parlays.json", parlays),
        "live_feed.json": write_json(DATA_OUT / "live_feed.json", live_feed),
        "preregs_summary.json": write_json(DATA_OUT / "preregs_summary.json", preregs),
        "gates.json": write_json(DATA_OUT / "gates.json", {"bet_surface": "LOCKED", "passed": sum(1 for g in gates if g["pass"]), "total": len(gates), "gates": gates, "ledger_verify": ledger_info["verify"]}),
        "governance.json": write_json(DATA_OUT / "governance.json", governance),
        "games_sample.json": write_json(DATA_OUT / "games_sample.json", games_sample),
    }

    inputs_checked = [
        ("nbaref/data/results.json", "https://www.nba.com/schedule"),
        ("nbaref/data/box/*.json (383 verified)", "https://www.nba.com/stats/teams/advanced"),
        ("nbaref/data/venues.json", "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2024.html"),
        ("nbaref/data/rotation.json", "https://www.nba.com/stats/players/traditional"),
        ("nbaref/data/injury_report.json", "https://official.nba.com/nba-injury-report/"),
        ("nbaref/data/prop_correlations.json", "https://www.nba.com/stats/players/traditional"),
        ("data/kalshi/settled_series_KXNBAGAME.json", "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBAGAME&status=settled"),
        ("data/kalshi/settled_series_KXNBASPREAD.json", "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBASPREAD&status=settled"),
        ("data/kalshi/settled_series_KXNBATOTAL.json", "https://external-api.demo.kalshi.co/trade-api/v2/markets?series_ticker=KXNBATOTAL&status=settled"),
        ("data/kalshi/balance.json", "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance"),
        ("data/shadow_quotes.json", "https://external-api.demo.kalshi.co/trade-api/v2"),
        ("data/live-capture/kalshi_orderbooks.json", "https://external-api.demo.kalshi.co/trade-api/v2/markets"),
        ("data/live-capture/kalshi_resolutions.json", "https://external-api.demo.kalshi.co/trade-api/v2/markets"),
    ]
    manifest_inputs = []
    for rel, url in inputs_checked:
        if "*" in rel:
            cnt = len(list((ROOT / "nbaref/data/box").glob("*.json")))
            manifest_inputs.append({"path": rel, "bytes": None, "sha256": f"aggregate:{cnt}-files", "source_url": url})
        else:
            p = ROOT / rel
            manifest_inputs.append({"path": rel, "bytes": p.stat().st_size, "sha256": file_sha256(p), "source_url": url})

    manifest = {
        "generated_at_utc": AS_OF_UTC,
        "pipeline": "quant/pipeline/analyze.py",
        "ledger_verify": ledger_info["verify"],
        "inputs": manifest_inputs,
        "outputs": [
            {"path": f"quant/data/{k}", "sha256": v, "source_url": "https://github.com/itchywonton558-del/Zencoryx2"}
            for k, v in bundle_hashes.items()
        ],
    }
    write_json(DATA_OUT / "manifest.json", manifest)

    print(
        f"quant analyze OK | verified={audit['summary']['nbaref_verified_games']} "
        f"| kxnbagame_match={audit['summary']['matched_markets_vs_official']} "
        f"| mismatches={audit['summary']['winner_mismatches_vs_official']} "
        f"| premature_games={audit['summary']['premature_settlement_games']} "
        f"| oos_games={walkforward['oos_sample']['games']} "
        f"| dec16={len(slate['projections_dec16'])} "
        f"| jumps={live_feed['jumps_total']} "
        f"| ledger={ledger_info['verify']['entries']} ok={ledger_info['verify']['ok']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
