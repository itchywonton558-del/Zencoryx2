"""NCAAB line-origination engine — two estimators, fail-closed gates, sealed ledger.

All model formulas below are PRE-REGISTERED ASSUMPTIONS of this desk (published
on ncaab/methods.html and frozen in data/ncaab/preregistration.json); only the
INPUT DATA is sourced from official pages (NCAA scoreboards/stats, Kalshi demo
public API). Nothing here invents a data value: when an input is missing the
candidate is published as blocked with the gate named.

Estimators (each produces an expected total and an expected margin):

  E1 "window form"  — recent-form combined-score totals (mean of each team's
      combined scores over the captured window, leave-one-out residuals for σ)
      and ridge margin ratings (margin = pinned HCA·home + r_home − r_away,
      λ = 10, ratings pulled to zero).
  E2 "season scoring means" — from the official season Scoring Offense /
      Scoring Defense tables: E_pts_team = (own PPG + opponent PPG allowed)/2,
      total = E_pts_home + E_pts_away, neutral margin = E_pts_home − E_pts_away,
      plus the pinned HCA for the home side.

Home-court advantage is PINNED, never fitted: hca = Φ⁻¹(measured home-win rate
over the captured window) × (measured sd of window margins), clamped to [0, 6].

Gates (all must pass before a pick is sealed): data_freshness, quote_freshness,
market_mapped, estimator_coverage, estimator_agreement (≤3.0 pp on the over
probability), luck_noise_band (window Pythagorean luck |z| ≤ 2.0 both teams),
edge_threshold (≥ 0.05 after the Kalshi taker fee), top_of_book_depth (≥ 50
contracts at the touch).

Settlement requires two independent official readings of the final score to
agree (NCAA GraphQL scoreboard vs www.ncaa.com HTML scoreboard, or a captured
box score); a single-source final stays unsettled and is flagged.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ncaab"
LEDGER = OUT / "ledger" / "picks.jsonl"
PREREG = OUT / "preregistration.json"
PREREG_SHA = OUT / "preregistration.sha256"

# ---- frozen thresholds (mirrors the NBA origination desk where comparable) ---
THRESHOLDS = {
    "edge_min": 0.05,                # after taker fee, moneyline/total sides
    "max_disagreement_pp": 3.0,      # estimator agreement gate
    "max_luck_abs_z": 2.0,           # luck noise band
    "min_depth_contracts": 50,       # top-of-book depth at touch
    "data_freshness_hours": 48.0,    # captured scoreboards/stats must be fresh
    "quote_freshness_hours": 4.5,    # demo totals quotes refresh each sync
    "min_window_finals": 10,         # minimum finals to measure HCA/σ
    "min_team_window_games": 3,      # E1 rating needs ≥3 window games
    "min_team_combined_obs": 3,      # E1 total needs ≥3 combined-score obs
    "ridge_lambda": 10.0,            # E1 rating shrinkage (frozen)
    "pythag_exponent": 13.9,         # luck-z Pythag exponent (assumption)
    "luck_shrink_tau": 20.0,         # empirical-Bayes shrink of p_pyth toward 0.5
                                     # (n/(n+tau)); keeps z finite for saturated p
    "min_sealed_for_publication": 10,  # leaderboard gate (n)
    "min_publication_z": 2.0,        # leaderboard gate (|z|)
    "contracts_per_pick": 10,        # paper sizing cap
    "taker_base_rate": 0.07,         # Kalshi fee schedule
    "blend_weight_e1": 0.5,          # equal-weight blend, never fitted
    "blend_weight_e2": 0.5,
}
FEE_SCHEDULE_URL = "https://kalshi.com/docs/kalshi-fee-schedule.pdf"
NCAA_SCOREBOARD_URL = ("https://www.ncaa.com/scoreboard/{sport}/d1/{Y}/{M}/{DD}/all-conf")


# ------------------------------------------------------------------ utils ---
def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.timezone.utc)
    except ValueError:
        try:
            return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return None


def hours_since(ts: str | None) -> float | None:
    t = parse_utc(ts)
    if t is None:
        return None
    return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600.0


def norm_name(name: str) -> str:
    s = name.casefold()
    s = re.sub(r"\([^)]*\)", " ", s)          # drop parentheticals
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\bst\b", "state", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def taker_fee(contracts: int, price: float) -> float:
    """ceil(0.07 · C · P · (1−P)) in dollars, centicent rounding (Kalshi schedule)."""
    raw = THRESHOLDS["taker_base_rate"] * contracts * price * (1.0 - price)
    return math.ceil(round(raw * 10000, 9)) / 10000.0


def phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def phinv(p: float) -> float:
    from statistics import NormalDist
    p = min(max(p, 1e-6), 1 - 1e-6)
    return NormalDist().inv_cdf(p)


# ------------------------------------------------------------------ inputs ---
def load_json(name: str) -> dict | None:
    path = OUT / name
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def load_inputs() -> dict[str, Any]:
    games_doc = load_json("games.json") or {"games": []}
    scoring = load_json("team_scoring.json") or {"men": {}, "women": {}}
    markets = load_json("markets_latest.json")
    return {"games": games_doc, "scoring": scoring, "markets": markets}


def window_finals(games: list[dict]) -> list[dict]:
    out = []
    for g in games:
        if g.get("status") != "final":
            continue
        hs, as_ = (g.get("home") or {}).get("score"), (g.get("away") or {}).get("score")
        if not isinstance(hs, int) or not isinstance(as_, int):
            continue
        if not (g.get("home") or {}).get("name") or not (g.get("away") or {}).get("name"):
            continue
        out.append(g)
    return out


# ------------------------------------------------------------------- HCA -----
def measure_hca(finals: list[dict]) -> dict[str, Any]:
    """Pin HCA to the measured home-win rate (never fitted)."""
    n = len(finals)
    if n < THRESHOLDS["min_window_finals"]:
        return {"available": False, "n": n,
                "reason": f"only {n} finals (need {THRESHOLDS['min_window_finals']})"}
    home_wins = sum(1 for g in finals if g["home"]["score"] > g["away"]["score"])
    # count OT/neutral? window has no neutral flag → measured rate includes them
    rate = home_wins / n
    margins = [g["home"]["score"] - g["away"]["score"] for g in finals]
    sd = statistics.pstdev(margins)
    hca = phinv(rate) * sd if 0 < rate < 1 else 0.0
    hca = min(max(hca, 0.0), 6.0)
    return {"available": True, "n": n, "home_wins": home_wins,
            "home_win_rate": round(rate, 4), "margin_sd": round(sd, 3),
            "hca_points": round(hca, 3),
            "formula": "Phi^-1(measured home-win rate) * sd(window margins), clamp [0,6]"}


# ------------------------------------------------------------------- E1 -----
def solve_ridge(rows: list[tuple[str, str, float, float]], teams: list[str],
                lam: float) -> dict[str, float] | None:
    """Solve r via Gaussian elimination on (X'X + λI) r = X'y with fixed HCA removed.

    rows: (home, away, y_minus_hca, weight) — y is margin minus pinned HCA term.
    """
    idx = {t: i for i, t in enumerate(teams)}
    k = len(teams)
    if k == 0:
        return None
    a = [[0.0] * (k + 1) for _ in range(k)]
    for home, away, y, _w in rows:
        if home not in idx or away not in idx:
            continue
        i, j = idx[home], idx[away]
        # residual y - (r_h - r_a): normal equations accumulate
        # row vector x has +1 at home, -1 at away
        for (ci, si) in ((i, 1.0), (j, -1.0)):
            for (cj, sj) in ((i, 1.0), (j, -1.0)):
                a[ci][cj] += si * sj
        a[i][k] += 1.0 * y
        a[j][k] += -1.0 * y
    for i in range(k):
        a[i][i] += lam
    # Gaussian elimination with partial pivoting
    for col in range(k):
        pivot = max(range(col, k), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        a[col], a[pivot] = a[pivot], a[col]
        for r in range(k):
            if r == col:
                continue
            f = a[r][col] / a[col][col]
            if f == 0.0:
                continue
            for c in range(col, k + 1):
                a[r][c] -= f * a[col][c]
    ratings = {}
    for i, t in enumerate(teams):
        ratings[t] = a[i][k] / a[i][i]
    mean = statistics.fmean(ratings.values()) if ratings else 0.0
    return {t: v - mean for t, v in ratings.items()}


def estimate_e1(finals: list[dict], hca: dict) -> dict[str, Any]:
    """Window-form: ridge margin ratings + rolling combined-score totals."""
    out: dict[str, Any] = {"hca_available": bool(hca.get("available"))}
    if not hca.get("available"):
        out.update({"ratings": {}, "sigma_margin": None, "combined": {}})
        return out
    hca_pts = hca["hca_points"]
    rows: list[tuple[str, str, float, float]] = []
    for g in finals:
        y = (g["home"]["score"] - g["away"]["score"]) - hca_pts
        rows.append((norm_name(g["home"]["name"]), norm_name(g["away"]["name"]), y, 1.0))
    teams = sorted({t for r in rows for t in (r[0], r[1])})
    games_count = {t: 0 for t in teams}
    for h, a, _y, _w in rows:
        games_count[h] += 1
        games_count[a] += 1
    eligible = [t for t in teams if games_count[t] >= THRESHOLDS["min_team_window_games"]]
    ratings = solve_ridge(rows, eligible, THRESHOLDS["ridge_lambda"]) or {}
    # residuals for sigma
    resid = []
    for h, a, y, _w in rows:
        if h in ratings and a in ratings:
            resid.append(y - (ratings[h] - ratings[a]))
    sigma = math.sqrt(statistics.fmean([r * r for r in resid])) if resid else None
    # combined-score means per team (for totals)
    combined: dict[str, list[int]] = {t: [] for t in teams}
    for g in finals:
        ct = g["home"]["score"] + g["away"]["score"]
        combined[norm_name(g["home"]["name"])].append(ct)
        combined[norm_name(g["away"]["name"])].append(ct)
    combined_mean = {
        t: (statistics.fmean(v) if len(v) >= THRESHOLDS["min_team_combined_obs"] else None)
        for t, v in combined.items()
    }
    # leave-one-out residual sigma for combined totals: predict each window game
    # from each team's OTHER window games (no leakage of the game itself)
    combined_by_team: dict[str, list[tuple[str, int]]] = {t: [] for t in teams}
    for g in finals:
        ct = g["home"]["score"] + g["away"]["score"]
        for side in ("home", "away"):
            combined_by_team[norm_name(g[side]["name"])].append((g["contest_id"], ct))
    loo_resid = []
    for g in finals:
        h, a = norm_name(g["home"]["name"]), norm_name(g["away"]["name"])
        ct = g["home"]["score"] + g["away"]["score"]
        h_obs = [v for cid, v in combined_by_team.get(h, []) if cid != g["contest_id"]]
        a_obs = [v for cid, v in combined_by_team.get(a, []) if cid != g["contest_id"]]
        if len(h_obs) >= 2 and len(a_obs) >= 2:
            pred = statistics.fmean(h_obs) / 2 + statistics.fmean(a_obs) / 2
            loo_resid.append(ct - pred)
    sigma_ct = math.sqrt(statistics.fmean([r * r for r in loo_resid])) if loo_resid else None
    out.update({
        "ratings": {t: round(v, 3) for t, v in ratings.items()},
        "sigma_margin": round(sigma, 3) if sigma else None,
        "combined_mean": {t: round(v, 1) if v is not None else None
                          for t, v in combined_mean.items()},
        "sigma_combined": round(sigma_ct, 3) if sigma_ct else None,
        "window_games_by_team": games_count,
        "n_finals": len(finals),
    })
    return out


# ------------------------------------------------------------------- E2 -----
def estimate_e2(scoring: dict, gender: str) -> dict[str, Any]:
    """Season scoring means from official Scoring Offense/Defense tables."""
    gdoc = scoring.get(gender) or {}
    off = {norm_name(r["team"]): r for r in gdoc.get("offense", []) if r.get("team")}
    deff = {norm_name(r["team"]): r for r in gdoc.get("defense", []) if r.get("team")}
    teams: dict[str, dict] = {}
    for key, row in off.items():
        teams.setdefault(key, {"team": row["team"], "slug": row.get("slug")})
        teams[key].update({"ppg": row.get("ppg"), "gm": row.get("gm"),
                           "source_off": row.get("source_url")})
    for key, row in deff.items():
        teams.setdefault(key, {"team": row["team"], "slug": row.get("slug")})
        teams[key].update({"opp_ppg": row.get("ppg"), "gm_def": row.get("gm"),
                           "source_def": row.get("source_url")})
    complete = {k: v for k, v in teams.items()
                if v.get("ppg") is not None and v.get("opp_ppg") is not None}
    return {"teams": complete, "n_offense": len(off), "n_defense": len(deff),
            "n_complete": len(complete)}


# --------------------------------------------------------------- luck z -----
def luck_z(finals: list[dict], e2: dict[str, Any]) -> dict[str, dict]:
    """Window Pythagorean luck z per team: (wins − expected)/sqrt(np(1-p))."""
    k = THRESHOLDS["pythag_exponent"]
    stats: dict[str, dict] = {}
    for g in finals:
        for side, opp in (("home", "away"), ("away", "home")):
            name = norm_name(g[side]["name"])
            s = stats.setdefault(name, {"name": g[side]["name"], "n": 0, "wins": 0,
                                        "pf": 0, "pa": 0})
            s["n"] += 1
            s["pf"] += g[side]["score"]
            s["pa"] += g[opp]["score"]
            if g[side]["score"] > g[opp]["score"]:
                s["wins"] += 1
    out = {}
    for name, s in stats.items():
        season = e2["teams"].get(name)
        ppg = (season or {}).get("ppg")
        opp = (season or {}).get("opp_ppg")
        if ppg and opp:
            exp_p = ppg ** k / (ppg ** k + opp ** k)
            source = "season scoring tables"
        else:
            # window fallback (flagged as small-sample assumption)
            if s["n"] == 0:
                out[name] = {"z_score": None, "reason": "no window games"}
                continue
            exp_p = (s["pf"] ** k) / ((s["pf"] ** k) + (s["pa"] ** k)) if (s["pf"] or s["pa"]) else 0.5
            source = "window totals (small sample, assumption)"
        # shrink p toward 0.5 by sample size so a saturated season ratio
        # (p ~ 1) cannot manufacture a |z| of dozens on a small window
        tau = THRESHOLDS["luck_shrink_tau"]
        p_raw = exp_p
        exp_p = (s["n"] * exp_p + tau * 0.5) / (s["n"] + tau)
        exp_w = s["n"] * exp_p
        var = s["n"] * exp_p * (1 - exp_p)
        z = (s["wins"] - exp_w) / math.sqrt(var) if var > 0 else 0.0
        out[name] = {"z_score": round(z, 3), "n": s["n"], "wins": s["wins"],
                     "expected_wins": round(exp_w, 2),
                     "p_raw": round(p_raw, 4), "p_shrunk": round(exp_p, 4),
                     "source": source}
    return out


# -------------------------------------------------------- market mapping ----
# Codes are variable length on Kalshi (BING+NIAG, GASO+ARST, CSU+NEV...), so
# the ticker carries one code blob; map_markets resolves the split by unique
# game match (pre-registered, no fuzzy guessing).
TOTAL_TICKER_RE = re.compile(
    r"^KXNCAAMBTOTAL-(\d{2})([A-Z]{3})(\d{2})([A-Z0-9]{3,16})-(\d+)$")


def parse_total_ticker(ticker: str) -> dict | None:
    m = TOTAL_TICKER_RE.match(ticker or "")
    if not m:
        return None
    yy, mon, dd, codes, strike = m.groups()
    months = {mth: i + 1 for i, mth in enumerate(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
    if mon not in months:
        return None
    year = 2000 + int(yy)
    try:
        date = dt.date(year, months[mon], int(dd))
    except ValueError:
        return None
    return {"date": date.isoformat(), "codes": codes, "strike": int(strike)}


def code_splits(codes: str) -> list[tuple[str, str]]:
    """All (away, home) splits of a Kalshi code blob with both sides >= 3 chars."""
    return [(codes[:i], codes[i:]) for i in range(3, len(codes) - 2)]


def code_matches(code: str, team_name: str) -> bool:
    """Pre-registered matchers: 3-char code == first-3 alnum of the name, or
    word initials (up to 4 letters). No fuzzy guessing beyond these two rules."""
    n = norm_name(team_name).replace(" ", "")
    if code == n[:3].upper():
        return True
    initials = "".join(w[0] for w in norm_name(team_name).split() if w)[:4]
    return code == initials.upper()


def map_markets(markets: dict | None, games: list[dict],
                events: list[dict] | None = None) -> tuple[dict, list[dict]]:
    """Map open totals markets to upcoming games.

    Evidence order (each recorded, never guessed):
      1. Kalshi event/market title contains both team names (official Kalshi text).
      2. Pre-registered code matchers + same date, unique on both sides.
    Returns {ticker: mapping} plus a list of unmapped markets for review.
    """
    mapping: dict[str, dict] = {}
    unmapped: list[dict] = []
    if not markets:
        return mapping, unmapped
    title_by_event = {}
    for ev in events or []:
        title_by_event[ev.get("event_ticker")] = (ev.get("title") or "")
    upcoming = [g for g in games if g.get("status") in ("pre", "live") and g.get("contest_id")]
    for m in markets:
        parsed = parse_total_ticker(m.get("ticker") or "")
        if not parsed:
            unmapped.append({"ticker": m.get("ticker"), "reason": "ticker_unparsed"})
            continue
        same_date = [g for g in upcoming if g["date"] == parsed["date"]]
        title = title_by_event.get(m.get("event_ticker"), "") or m.get("title") or ""
        # normalize BOTH sides: NCAA "St." vs Kalshi "State" spellings etc.
        title_l = norm_name(title)
        # evidence 1: both team names inside the official Kalshi title
        named = []
        for g in same_date:
            h = norm_name(g["home"]["name"])
            a = norm_name(g["away"]["name"])
            if h and a and h in title_l and a in title_l:
                named.append(g)
        if len(named) == 1:
            g = named[0]
            mapping[m["ticker"]] = {
                "contest_id": g["contest_id"], "gender": g["gender"],
                "evidence": "kalshi_title_contains_both_team_names",
                "evidence_text": title[:200]}
            continue
        # evidence 2: pre-registered code matchers over every legal split of
        # the variable-length code blob, unique on both sides
        cand: list[dict] = []
        used_split: tuple[str, str] | None = None
        for away_code, home_code in code_splits(parsed["codes"]):
            for g in same_date:
                if (code_matches(away_code, g["away"]["name"])
                        and code_matches(home_code, g["home"]["name"])
                        and g not in cand):
                    cand.append(g)
                    used_split = (away_code, home_code)
        if len(cand) == 1:
            g = cand[0]
            mapping[m["ticker"]] = {
                "contest_id": g["contest_id"], "gender": g["gender"],
                "evidence": "code_matchers_unique",
                "evidence_text": f"{used_split[0]}@{used_split[1]} "
                                 f"vs {g['away']['name']}@{g['home']['name']}"}
        else:
            unmapped.append({
                "ticker": m.get("ticker"),
                "reason": "title_ambiguous" if named else "no_unique_match",
                "codes": parsed["codes"],
                "date": parsed["date"], "candidates": len(cand),
                "event_title": title[:120] or None})
    return mapping, unmapped


# ------------------------------------------------------------------ gates ---
def orderbook_depth(ob: dict | None, side: str) -> float | None:
    """Contracts available at the touch for YES (side='yes') or NO (side='no')."""
    if not ob:
        return None
    try:
        if side == "yes":
            asks = ob.get("orderbook", ob).get("yes") or []
            if not asks:
                return None
            best = min(int(r.get("price", 0)) for r in asks)
            return sum(float(r.get("quantity", 0)) for r in asks
                       if int(r.get("price", 0)) == best)
        bids = ob.get("orderbook", ob).get("no") or []
        if not bids:
            return None
        best = max(int(r.get("price", 0)) for r in bids)
        return sum(float(r.get("quantity", 0)) for r in bids
                   if int(r.get("price", 0)) == best)
    except (ValueError, TypeError, AttributeError):
        return None


def build_candidate(game: dict, e1: dict, e2doc: dict, luck: dict,
                    hca: dict, market: dict | None, mapping: dict,
                    markets_doc: dict | None, strategy: str) -> dict:
    """One candidate row per (game, strategy) with every gate named."""
    th = THRESHOLDS
    gates: list[dict] = []
    home_n, away_n = norm_name(game["home"]["name"]), norm_name(game["away"]["name"])

    def gate(name: str, passed: bool, detail: str, source: str = "") -> None:
        gates.append({"gate": name, "passed": bool(passed), "detail": detail,
                      "source": source})

    # 1. data freshness
    games_age = hours_since(_GAMES_RETRIEVED_AT)
    gate("data_freshness",
         games_age is not None and games_age <= th["data_freshness_hours"],
         f"scoreboard capture {games_age:.1f}h old" if games_age is not None
         else "scoreboard capture time unknown",
         "data/ncaab/games.json")

    # 2. estimator coverage
    e2 = e2doc["teams"].get(home_n), e2doc["teams"].get(away_n)
    e1_rating_ok = (home_n in e1.get("ratings", {}) and away_n in e1.get("ratings", {}))
    e1_total_ok = (e1.get("combined_mean", {}).get(home_n) is not None
                   and e1.get("combined_mean", {}).get(away_n) is not None)
    coverage_ok = bool(e2[0] and e2[1] and e1_rating_ok and e1_total_ok
                       and e1.get("sigma_margin") and e1.get("sigma_combined"))
    missing = []
    if not e2[0]:
        missing.append(f"season table: {game['home']['name']}")
    if not e2[1]:
        missing.append(f"season table: {game['away']['name']}")
    if not e1_rating_ok:
        missing.append(f"E1 rating: window games < {th['min_team_window_games']}")
    if not e1_total_ok:
        missing.append(f"E1 total: combined obs < {th['min_team_combined_obs']}")
    gate("estimator_coverage", coverage_ok,
         "both estimators available" if coverage_ok else "; ".join(missing),
         "www.ncaa.com/stats + NCAA scoreboards")

    # estimators (compute only when covered — but always show numbers we have)
    total_e1 = total_e2 = None
    margin_e1 = margin_e2 = None
    p_over_e1 = p_over_e2 = p_over_blend = None
    if coverage_ok:
        h_ppg, h_opp = e2[0]["ppg"], e2[0]["opp_ppg"]
        a_ppg, a_opp = e2[1]["ppg"], e2[1]["opp_ppg"]
        e_pts_h = (h_ppg + a_opp) / 2.0
        e_pts_a = (a_ppg + h_opp) / 2.0
        total_e2 = e_pts_h + e_pts_a
        margin_e2 = (e_pts_h - e_pts_a) + hca["hca_points"]
        total_e1 = (e1["combined_mean"][home_n] + e1["combined_mean"][away_n]) / 2.0
        margin_e1 = hca["hca_points"] + e1["ratings"].get(home_n, 0.0) - e1["ratings"].get(away_n, 0.0)
        strike = market.get("strike") if market else None
        if strike is not None:
            p_over_e1 = phi((total_e1 - strike) / e1["sigma_combined"])
            # E2 sigma: walk-forward-ish residual on window finals (recomputed here
            # by build with e2 residuals — passed in via e1 doc if present)
            sigma_e2 = _E2_SIGMA.get(game["gender"])
            p_over_e2 = phi((total_e2 - strike) / sigma_e2) if sigma_e2 else None
            if p_over_e1 is not None and p_over_e2 is not None:
                w1, w2 = th["blend_weight_e1"], th["blend_weight_e2"]
                p_over_blend = w1 * p_over_e1 + w2 * p_over_e2

    # 3. estimator agreement (percentage points on the over probability)
    disagree_pp = None
    if p_over_e1 is not None and p_over_e2 is not None:
        disagree_pp = round(abs(p_over_e1 - p_over_e2) * 100.0, 2)
    gate("estimator_agreement",
         disagree_pp is not None and disagree_pp <= th["max_disagreement_pp"],
         f"disagreement {disagree_pp} pp (limit {th['max_disagreement_pp']} pp)"
         if disagree_pp is not None else "disagreement unavailable",
         "E1 window form vs E2 season scoring means")

    # 4. luck band
    lz_h, lz_a = luck.get(home_n, {}), luck.get(away_n, {})
    worst = None
    if lz_h.get("z_score") is not None and lz_a.get("z_score") is not None:
        worst = max(abs(lz_h["z_score"]), abs(lz_a["z_score"]))
    gate("luck_noise_band",
         worst is not None and worst <= th["max_luck_abs_z"],
         f"max |z| {worst} (limit {th['max_luck_abs_z']})" if worst is not None
         else "luck z unavailable",
         "window Pythagorean expectation (assumption flagged)")

    # 5. market mapping + quote freshness
    mapped = mapping is not None
    gate("market_mapped", mapped,
         f"mapped {market.get('ticker')}" if mapped else "no verified market mapping",
         "Kalshi demo public API")
    q_age = hours_since((markets_doc or {}).get("retrieved_at")) if markets_doc else None
    gate("quote_freshness",
         market is not None and q_age is not None
         and q_age <= th["quote_freshness_hours"],
         f"quote age {q_age:.1f}h (limit {th['quote_freshness_hours']}h)"
         if market is not None and q_age is not None
         else "no quote captured for this game",
         "data/ncaab/markets_latest.json")

    # 6. edge after fees (strategy-specific probability)
    p_use = {"NCAAB_TOT_BLEND": p_over_blend,
             "NCAAB_TOT_E2": p_over_e2}.get(strategy, p_over_blend)
    side = None
    price = None
    fee_rate = None
    edge = None
    depth = None
    if market and p_use is not None:
        yes_ask = market.get("yes_ask")
        yes_bid = market.get("yes_bid")
        if yes_ask is not None and (1 - (p_use or 0)) >= 0 and yes_bid is not None:
            over_edge = p_use - yes_ask - taker_fee(th["contracts_per_pick"], yes_ask) / th["contracts_per_pick"]
            no_ask = round(1 - yes_bid, 4)
            under_edge = (1 - p_use) - no_ask - taker_fee(th["contracts_per_pick"], no_ask) / th["contracts_per_pick"]
            if over_edge >= under_edge:
                side, price, edge = "over", yes_ask, round(over_edge, 4)
                fee_rate = round(taker_fee(th["contracts_per_pick"], yes_ask), 4)
                depth = orderbook_depth(market.get("orderbook"), "yes")
            else:
                side, price, edge = "under", no_ask, round(under_edge, 4)
                fee_rate = round(taker_fee(th["contracts_per_pick"], no_ask), 4)
                depth = orderbook_depth(market.get("orderbook"), "no")
    gate("edge_threshold",
         edge is not None and edge >= th["edge_min"],
         f"{side} edge {edge} at price {price} (need ≥ {th['edge_min']}, "
         f"fee ${fee_rate} on {th['contracts_per_pick']} contracts)"
         if edge is not None else "no quote or probability to price against",
         FEE_SCHEDULE_URL)
    gate("top_of_book_depth",
         depth is not None and depth >= th["min_depth_contracts"],
         f"depth at touch {depth} (need ≥ {th['min_depth_contracts']})"
         if depth is not None else "order book unavailable",
         "Kalshi demo /orderbook")

    all_pass = all(g["passed"] for g in gates)
    p_over_for_side = (p_use if side == "over" else (1 - p_use)) if p_use is not None else None
    return {
        "strategy": strategy,
        "contest_id": game["contest_id"],
        "gender": game["gender"],
        "date": game["date"],
        "matchup": f"{game['away']['name']} @ {game['home']['name']}",
        "source_url": game["source_url"],
        "status": game["status"],
        "start_time": game.get("start_time"),
        "strike": market.get("strike") if market else None,
        "ticker": market.get("ticker") if market else None,
        "estimators": {
            "e1_total": round(total_e1, 1) if total_e1 is not None else None,
            "e2_total": round(total_e2, 1) if total_e2 is not None else None,
            "blend_total": (round(th["blend_weight_e1"] * total_e1 + th["blend_weight_e2"] * total_e2, 1)
                            if total_e1 is not None and total_e2 is not None else None),
            "e1_margin": round(margin_e1, 2) if margin_e1 is not None else None,
            "e2_margin": round(margin_e2, 2) if margin_e2 is not None else None,
            "p_over_e1": round(p_over_e1, 4) if p_over_e1 is not None else None,
            "p_over_e2": round(p_over_e2, 4) if p_over_e2 is not None else None,
            "p_over_blend": round(p_over_blend, 4) if p_over_blend is not None else None,
            "disagreement_pp": disagree_pp,
        },
        "hca": hca,
        "luck": {"home": lz_h, "away": lz_a},
        "market": {
            "yes_bid": market.get("yes_bid") if market else None,
            "yes_ask": market.get("yes_ask") if market else None,
            "last_price": market.get("last_price") if market else None,
            "volume": market.get("volume") if market else None,
            "source_url": market.get("source_url") if market else None,
        } if market else None,
        "paper": {"side": side, "fill_price": price, "fee_total": fee_rate,
                  "contracts": th["contracts_per_pick"],
                  "model_prob_for_side": round(p_over_for_side, 4)
                  if p_over_for_side is not None else None,
                  "edge_after_fee": edge, "depth_at_touch": depth},
        "gates": gates,
        "eligible": all_pass,
    }


_GAMES_RETRIEVED_AT: str | None = None
_E2_SIGMA: dict[str, float] = {}


def _e2_sigma(finals: list[dict], e2doc: dict, hca: dict) -> float | None:
    """Residual sd of E2 margins on the window (walk-forward-ish, in-sample)."""
    if not hca.get("available"):
        return None
    resid = []
    for g in finals:
        h = e2doc["teams"].get(norm_name(g["home"]["name"]))
        a = e2doc["teams"].get(norm_name(g["away"]["name"]))
        if not h or not a:
            continue
        e_pts_h = (h["ppg"] + a["opp_ppg"]) / 2.0
        e_pts_a = (a["ppg"] + h["opp_ppg"]) / 2.0
        pred = (e_pts_h - e_pts_a) + hca["hca_points"]
        resid.append((g["home"]["score"] - g["away"]["score"]) - pred)
    if len(resid) < THRESHOLDS["min_window_finals"]:
        return None
    return math.sqrt(statistics.fmean([r * r for r in resid]))


# ----------------------------------------------------------- prereg / ledger --
def prereg_status() -> dict[str, Any]:
    if not PREREG.exists():
        return {"exists": False, "hash": None, "matches": None}
    blob = PREREG.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    recorded = None
    if PREREG_SHA.exists():
        recorded = PREREG_SHA.read_text(encoding="utf-8").strip().split()[0]
    return {"exists": True, "hash": digest, "recorded": recorded,
            "matches": recorded is None or recorded == digest}


def load_ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    out = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            out.append({"type": "corrupt", "raw": line[:80]})
    return out


def _entry_hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k != "hash"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def append_ledger(records: list[dict]) -> None:
    if not records:
        return
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")


def seal_picks(candidates: list[dict], ledger: list[dict]) -> list[dict]:
    """Seal eligible picks pre-tip (paper only). Idempotent per (game, strategy)."""
    existing = {(r.get("contest_id"), r.get("strategy")) for r in ledger
                if r.get("type") == "seal"}
    seals = []
    prev = ledger[-1]["hash"] if ledger and "hash" in ledger[-1] else "GENESIS"
    seq = sum(1 for r in ledger if r.get("type") == "seal") + 1
    for c in candidates:
        if not c.get("eligible"):
            continue
        key = (c["contest_id"], c["strategy"])
        if key in existing:
            continue
        rec = {
            "type": "seal", "seq": seq, "sealed_at": utcnow(),
            "contest_id": c["contest_id"], "strategy": c["strategy"],
            "gender": c["gender"], "date": c["date"], "matchup": c["matchup"],
            "source_url": c["source_url"], "ticker": c["ticker"],
            "strike": c["strike"], "side": c["paper"]["side"],
            "fill_price": c["paper"]["fill_price"],
            "model_prob_for_side": c["paper"]["model_prob_for_side"],
            "edge_after_fee": c["paper"]["edge_after_fee"],
            "contracts": c["paper"]["contracts"],
            "fee_total": c["paper"]["fee_total"],
            "preregistration_sha256": prereg_status().get("hash"),
            "gates_passed": [g["gate"] for g in c["gates"] if g["passed"]],
            "prev_hash": prev,
        }
        rec["hash"] = _entry_hash(rec)
        seals.append(rec)
        prev = rec["hash"]
        seq += 1
        existing.add(key)
    return seals


def settle_picks(ledger: list[dict], games: list[dict],
                 html_finals: dict[str, dict] | None,
                 boxscores: dict[str, dict] | None) -> tuple[list[dict], list[dict]]:
    """Settle sealed picks from verified finals; require two agreeing sources."""
    by_id = {g["contest_id"]: g for g in games if g.get("contest_id")}
    sealed = [r for r in ledger if r.get("type") == "seal"]
    settled_keys = {(r.get("contest_id"), r.get("strategy"))
                    for r in ledger if r.get("type") == "settle"}
    settles: list[dict] = []
    flags: list[dict] = []
    prev = (ledger[-1].get("hash") if ledger else None) or "GENESIS"
    for s in sealed:
        key = (s.get("contest_id"), s.get("strategy"))
        if key in settled_keys or s.get("type") != "seal":
            continue
        g = by_id.get(s.get("contest_id"))
        if not g or g.get("status") != "final":
            continue
        hs, as_ = g["home"]["score"], g["away"]["score"]
        if not isinstance(hs, int) or not isinstance(as_, int):
            continue
        # source A: GraphQL (games.json). source B: HTML scoreboard parse, or boxscore.
        agree_sources = ["ncaa_graphql_scoreboard"]
        conflict = None
        html = (html_finals or {}).get(s["contest_id"])
        if html:
            if html.get("home_score") == hs and html.get("away_score") == as_:
                agree_sources.append("ncaa_html_scoreboard")
            else:
                conflict = {"html": html, "graphql": {"home": hs, "away": as_}}
        box = (boxscores or {}).get(s["contest_id"])
        if box and not conflict:
            if box.get("home_score") == hs and box.get("away_score") == as_:
                agree_sources.append("ncaa_boxscore")
            elif box:
                conflict = {"boxscore": box, "graphql": {"home": hs, "away": as_}}
        if conflict:
            flags.append({"type": "settlement_conflict", "contest_id": s["contest_id"],
                          "strategy": s.get("strategy"), "conflict": conflict})
            continue
        if len(agree_sources) < 2:
            flags.append({"type": "settlement_single_source",
                          "contest_id": s["contest_id"], "strategy": s.get("strategy"),
                          "sources": agree_sources})
            continue  # fail closed: one official reading is not enough
        total = hs + as_
        strike = s.get("strike")
        if strike is None or total is None:
            continue
        if total > strike:
            outcome, won = "over", s.get("side") == "over"
        elif total < strike:
            outcome, won = "under", s.get("side") == "under"
        else:
            outcome, won = "push", None
        contracts = int(s.get("contracts") or THRESHOLDS["contracts_per_pick"])
        price = float(s.get("fill_price") or 0)
        fee = float(s.get("fee_total") or 0)
        if outcome == "push":
            pnl = -fee
        elif won:
            pnl = contracts * (1.0 - price) - fee
        else:
            pnl = -contracts * price - fee
        rec = {
            "type": "settle", "settled_at": utcnow(), "contest_id": s["contest_id"],
            "strategy": s.get("strategy"), "home": g["home"]["name"],
            "away": g["away"]["name"], "final": f"{as_} @ {hs}",
            "home_score": hs, "away_score": as_, "total": total, "strike": strike,
            "side": s.get("side"), "outcome": outcome, "won": won,
            "pnl_usd": round(pnl, 4), "contracts": contracts,
            "settlement_sources": agree_sources,
            "settlement_source_url": g["source_url"],
            "sealed_hash": s.get("hash"),
            "prev_hash": prev,
        }
        rec["hash"] = _entry_hash(rec)
        settles.append(rec)
        prev = rec["hash"]
    return settles, flags


def leaderboard(ledger: list[dict]) -> list[dict]:
    settles = [r for r in ledger if r.get("type") == "settle"]
    by_strat: dict[str, list[dict]] = {}
    for r in settles:
        by_strat.setdefault(r.get("strategy") or "UNKNOWN", []).append(r)
    rows = []
    for strat, rs in sorted(by_strat.items()):
        n = len(rs)
        wins = sum(1 for r in rs if r.get("won") is True)
        losses = sum(1 for r in rs if r.get("won") is False)
        pushes = sum(1 for r in rs if r.get("won") is None)
        net = round(sum(float(r.get("pnl_usd") or 0) for r in rs), 4)
        # calibration z under the sealed model probability as null
        num, den = 0.0, 0.0
        for r in rs:
            p = r.get("model_prob_for_side")
            if p is None or r.get("won") is None:
                continue
            o = 1.0 if r.get("won") else 0.0
            num += o - p
            den += p * (1 - p)
        z = round(num / math.sqrt(den), 3) if den > 0 else None
        passing = (n >= THRESHOLDS["min_sealed_for_publication"]
                   and net > 0 and z is not None and abs(z) >= THRESHOLDS["min_publication_z"])
        rows.append({
            "strategy": strat, "n_settled": n, "wins": wins, "losses": losses,
            "pushes": pushes, "net_pnl_usd": net, "calibration_z": z,
            "status": "PASSING" if passing else "TESTING",
            "gate": f"n≥{THRESHOLDS['min_sealed_for_publication']}, net>0, "
                    f"|z|≥{THRESHOLDS['min_publication_z']}",
        })
    return rows


def portfolio(ledger: list[dict]) -> dict[str, Any]:
    seals = [r for r in ledger if r.get("type") == "seal"]
    settles = [r for r in ledger if r.get("type") == "settle"]
    open_keys = {(r.get("contest_id"), r.get("strategy")) for r in settles}
    open_picks = [r for r in seals if (r.get("contest_id"), r.get("strategy")) not in open_keys]
    cost = sum(float(r.get("fill_price") or 0) * int(r.get("contracts") or 0)
               + float(r.get("fee_total") or 0) for r in open_picks)
    realized = sum(float(r.get("pnl_usd") or 0) for r in settles)
    return {"open_picks": len(open_picks), "open_cost_usd": round(cost, 4),
            "realized_pnl_usd": round(realized, 4),
            "settled": len(settles), "sealed_total": len(seals)}


# ------------------------------------------------------------------ run -----
def evaluate(sources: dict[str, Any] | None = None) -> dict[str, Any]:
    """Full evaluation pass: returns dashboard dict (no file writes except ledger)."""
    global _GAMES_RETRIEVED_AT, _E2_SIGMA
    data = sources or load_inputs()
    games_doc = data["games"]
    games = games_doc.get("games") or []
    _GAMES_RETRIEVED_AT = games_doc.get("retrieved_at")
    scoring = data["scoring"]
    markets_doc = data["markets"]

    finals = window_finals(games)
    hca = measure_hca(finals)
    e1 = estimate_e1(finals, hca)
    e2doc = {g: estimate_e2(scoring, g) for g in ("men", "women")}
    _E2_SIGMA = {}
    for g in ("men", "women"):
        sig = _e2_sigma([f for f in finals if f["gender"] == g], e2doc[g], hca)
        if sig:
            _E2_SIGMA[g] = sig
    luck = luck_z(finals, _luck_merge(e2doc))

    # markets + events → mapping
    events = (markets_doc or {}).get("events") or []
    mapping, unmapped = map_markets(
        ((markets_doc or {}).get("series") or {}).get("KXNCAAMBTOTAL"),
        games, events)
    market_by_ticker = {m["ticker"]: m for m in
                        ((markets_doc or {}).get("series") or {}).get("KXNCAAMBTOTAL", [])}

    upcoming = [g for g in games if g.get("status") == "pre" and g.get("contest_id")]
    strategies = ("NCAAB_TOT_BLEND", "NCAAB_TOT_E2")
    candidates = []
    for game in sorted(upcoming, key=lambda g: (g["date"], g["home"]["name"], g["away"]["name"])):
        # find mapped market for this game
        mk = None
        mp = None
        for ticker, m in mapping.items():
            if m["contest_id"] == game["contest_id"]:
                mk = market_by_ticker.get(ticker)
                mp = m
                if mk:
                    break
        for strat in strategies:
            candidates.append(build_candidate(
                game, e1, e2doc[game["gender"]], luck, hca,
                mk, mp, markets_doc, strat))

    ledger = load_ledger()
    unsettled_flags: list[dict] = []
    settles, flags = settle_picks(ledger, games,
                                  data.get("html_finals"), data.get("boxscores"))
    unsettled_flags.extend(flags)
    seals = []
    if prereg_status().get("matches"):
        seals = seal_picks(candidates, ledger + settles)
    # disk append order must equal chain order: settles first (chained from the
    # previous disk tail), then seals (chained from disk + these settles)
    append_ledger(settles + seals)
    ledger = load_ledger()

    lb = leaderboard(ledger)
    pf = portfolio(ledger)

    return {
        "generated_at": utcnow(),
        "preregistration": prereg_status(),
        "hca": hca,
        "window": {"finals": len(finals),
                   "dates": games_doc.get("dates"),
                   "retrieved_at": games_doc.get("retrieved_at")},
        "estimators": {
            "e1": {k: v for k, v in e1.items() if k != "window_games_by_team"},
            "e2": {g: {"n_complete": e2doc[g]["n_complete"],
                       "n_offense": e2doc[g]["n_offense"],
                       "n_defense": e2doc[g]["n_defense"]} for g in e2doc},
            "sigma_e2_margin": _E2_SIGMA,
        },
        "luck_z": luck,
        "candidates": candidates,
        "market_mapping": {"mapped": mapping, "unmapped": unmapped},
        "leaderboard": lb,
        "portfolio": pf,
        "settlement_flags": unsettled_flags,
        "gates_thresholds": THRESHOLDS,
        "sync_status": load_json("sync_status.json"),
    }


def _luck_merge(e2doc: dict) -> dict:
    merged = dict(e2doc.get("men", {}).get("teams", {}))
    merged.update(e2doc.get("women", {}).get("teams", {}))
    return {"teams": merged}


def html_scoreboard_finals(html_dir: Path | None = None) -> dict[str, dict]:
    """Parse committed HTML scoreboards into final-score readings (source B).

    Conservative: only FINAL blocks whose text yields two unambiguous trailing
    integers for the two teams are accepted; everything else is skipped.
    """
    d = html_dir or (OUT / "raw")
    out: dict[str, dict] = {}
    if not d.exists():
        return out
    import html as html_mod
    for path in d.glob("html_scoreboard_*.html"):
        text = path.read_text(encoding="utf-8", errors="replace")
        # anchors to /game/{id}
        for m in re.finditer(r'<a[^>]+href="(?:https?://www\.ncaa\.com)?/game/(\d+)"[^>]*>(.*?)</a>',
                             text, re.S | re.I):
            cid, inner = m.group(1), m.group(2)
            plain = re.sub(r"<[^>]+>", " ", inner)
            plain = html_mod.unescape(" ".join(plain.split()))
            if not re.search(r"\bFINAL\b", plain, re.I):
                continue
            # scores: integers that follow a team-name run; take the last two
            # integers in the anchor (page order: away score, home score shown
            # after each name — validated against GraphQL in tests/CI)
            nums = [int(x) for x in re.findall(r"(?<![\d.:])\d{1,3}(?![\d.:])", plain)]
            if len(nums) < 2:
                continue
            # strip clock-like values already excluded by regex; last two ints
            # are the two final scores in this page's ordering (away then home)
            away_s, home_s = nums[-2], nums[-1]
            out[cid] = {"home_score": home_s, "away_score": away_s,
                        "raw_excerpt": plain[:200],
                        "source_file": f"data/ncaab/raw/{path.name}"}
    return out


def boxscore_finals() -> dict[str, dict]:
    """Read captured box scores for final-score cross-check (source C)."""
    out: dict[str, dict] = {}
    d = OUT / "raw"
    if not d.exists():
        return out
    for path in d.glob("boxscore_*.json"):
        cid = path.stem.split("_", 1)[1]
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        teams = (doc or {}).get("teamBoxscore") or []
        scores = []
        for t in teams:
            stats = t.get("teamStats") or {}
            val = None
            for key in stats:
                if key.lower() in ("points", "pts", "score", "totalpoints"):
                    val = stats[key]
                    break
            try:
                scores.append(int(float(val))) if val is not None else scores.append(None)
            except (TypeError, ValueError):
                scores.append(None)
        if len(scores) == 2 and all(isinstance(s, int) for s in scores):
            out[cid] = {"home_score": scores[0], "away_score": scores[1],
                        "source_file": f"data/ncaab/raw/{path.name}"}
    return out
