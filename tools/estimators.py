#!/usr/bin/env python3
"""Two INDEPENDENT estimators for NBA game-win probability.

E1 — schedule/Elo estimator: results-feed only.
E2 — possessions x PPP estimator: box-score efficiency only.

They share no features by design (gate: estimators_independent). Their
DISAGREEMENT is the published confidence signal (H4) — a single blended rating
is never the headline. Home-court advantage is PINNED to the measured home-win
rate from the official results feed (never fitted):

    H_elo  = 400 * log10(hw / (1 - hw))            [Elo home constant]
    margin = sd * sqrt(2) * Phi^-1(hw)             [points, E2]

Inputs (both optional; missing inputs => estimator unavailable, never guessed):
  data/nba/results.json        one row per verified final (quarter sums checked)
  data/nba/boxscores/*.json    raw official box scores (cache, 7-day retention)

Source links are carried through to the outputs for the site's tables.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Optional

RESULTS_PATH = os.environ.get("NBA_RESULTS", "data/nba/results.json")
BOX_DIR = os.environ.get("NBA_BOX_DIR", "data/nba/boxscores")
NBA_MARGIN_SD = 11.3  # historical NBA final-margin sd (pts) — fixed constant,
# documented as a modeling assumption, not fitted in-session.


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _phi_inv(p: float) -> float:
    # Acklam's rational approximation (adequate for pinning, not for tails).
    p = min(max(p, 1e-9), 1 - 1e-9)
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > 1 - pl:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


NBAREF_RESULTS = os.environ.get("NBAREF_RESULTS", "nbaref/data/results.json")
NBAREF_BOX_DIR = os.environ.get("NBAREF_BOX_DIR", "nbaref/data/box")


def load_results() -> list[dict]:
    """Verified finals: own pipeline first, then the nbaref official feed
    (session arena/ccf111af-zencoryx2 — read-only consumption; its gate is
    'schedule x box score x quarter sums' all agree)."""
    rows: list[dict] = []
    source = None
    if os.path.exists(RESULTS_PATH):
        with open(RESULTS_PATH, encoding="utf-8") as fh:
            data = json.load(fh).get("data") or {}
        rows = [r for r in (data.get("games") or [])
                if r and r.get("home", {}).get("score") is not None
                and r.get("away", {}).get("score") is not None]
        rows = [r for r in rows
                if r.get("home_sum_matches_final") and r.get("away_sum_matches_final")]
        if rows:
            source = RESULTS_PATH
    if not rows and os.path.exists(NBAREF_RESULTS):
        with open(NBAREF_RESULTS, encoding="utf-8") as fh:
            nb = json.load(fh)
        for g in nb.get("verified") or []:
            if not g.get("verified"):
                continue
            # quarter-sum check independently re-verified here (no trust blind)
            hp = sum(g.get("home_periods") or []); ap = sum(g.get("away_periods") or [])
            if hp != g.get("home_score") or ap != g.get("away_score"):
                continue
            try:
                yr, mon, day = g["date_et"].split("-")
                date = f"{mon}/{day}/{yr}"
            except (KeyError, ValueError):
                continue
            rows.append({
                "game_id": g.get("game_id"), "date": date, "date_iso": g.get("date_et"),
                "home": {"tri": g.get("home"), "score": g.get("home_score")},
                "away": {"tri": g.get("away"), "score": g.get("away_score")},
                "home_sum_matches_final": True, "away_sum_matches_final": True,
                "settled_from": g.get("box_url"),
            })
        if rows:
            source = NBAREF_RESULTS
    load_results.last_source = source  # type: ignore[attr-defined]
    return rows


def measured_home_win_rate(results: list[dict]) -> Optional[float]:
    if not results:
        return None
    hw = sum(1 for r in results if int(r["home"]["score"]) > int(r["away"]["score"]))
    return hw / len(results)


# --------------------------------------------------------------------- E1 Elo
def estimator_elo(results: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": "E1", "name": "Schedule/Elo (results feed)",
                           "available": False, "reason": ""}
    if len(results) < 8:
        out["reason"] = f"need >= 8 verified finals, have {len(results)}"
        return out
    hw = measured_home_win_rate(results)
    h_const = 400.0 * math.log10(hw / (1 - hw)) if 0 < hw < 1 else 0.0
    ratings: dict[str, float] = {}
    K = 20.0
    def date_key(row):
        if row.get("date_iso"):
            return row["date_iso"]
        try:
            mon, day, yr = (row.get("date") or "").split("/")
            return f"{yr}-{mon.zfill(2)}-{day.zfill(2)}"
        except ValueError:
            return ""
    for r in sorted(results, key=date_key):
        h = str(r["home"]["tri"]); a = str(r["away"]["tri"])
        rh = ratings.get(h, 1500.0); ra = ratings.get(a, 1500.0)
        exp_h = 1.0 / (1.0 + 10 ** (-(rh - ra + h_const) / 400.0))
        sh = 1.0 if int(r["home"]["score"]) > int(r["away"]["score"]) else 0.0
        ratings[h] = rh + K * (sh - exp_h)
        ratings[a] = ra + K * ((1 - sh) - (1 - exp_h))
    out.update({
        "available": True,
        "home_win_rate_measured": round(hw, 4),
        "home_elo_constant": round(h_const, 2),
        "home_court_pinned": True,
        "n_games": len(results),
        "ratings": {k: round(v, 1) for k, v in sorted(ratings.items())},
        "source": getattr(load_results, "last_source", RESULTS_PATH),
        "source_url": ("https://www.nba.com/game/<gameId>/box-score"
                        if (getattr(load_results, "last_source", "") or "").startswith("nbaref")
                        else "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_<id>.0.json"),
    })
    return out


def elo_win_prob(elo: dict, home: str, away: str) -> Optional[float]:
    if not elo.get("available"):
        return None
    ratings = elo["ratings"]
    if home not in ratings or away not in ratings:
        return None
    h_const = elo.get("home_elo_constant", 0.0)
    return 1.0 / (1.0 + 10 ** (-(ratings[home] - ratings[away] + h_const) / 400.0))


# ------------------------------------------------------------- E2 poss x PPP
def _iter_box_games():
    """Yield normalized (tri, fga, fta, oreb, tov, pts) tuples from whichever
    official box-score cache exists: own (cdn/ www mirror) first, then the
    nbaref official feed."""
    sources = []
    if os.path.isdir(BOX_DIR):
        sources.append(("cdn", BOX_DIR, "game"))
    if os.path.isdir(NBAREF_BOX_DIR):
        sources.append(("nbaref", NBAREF_BOX_DIR, None))
    for kind, d, wrapper in sources:
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (ValueError, OSError):
                continue
            game = (doc.get("game") or doc) if wrapper == "game" else doc
            if (game.get("gameStatus") or game.get("status")) != 3:
                continue
            for side in ("homeTeam", "awayTeam", "home", "away"):
                team = game.get(side) or {}
                if not isinstance(team, dict) or ("tricode" not in team and "teamTricode" not in team):
                    continue
                tri = team.get("teamTricode") or team.get("tricode")
                st = team.get("statistics") or team.get("stats") or {}
                try:
                    fga = float(st.get("fieldGoalsAttempted") or st.get("fga") or 0)
                    fta = float(st.get("freeThrowsAttempted") or st.get("fta") or 0)
                    oreb = float(st.get("offensiveRebounds") or st.get("oreb") or 0)
                    tov = float(st.get("turnovers") or st.get("tov") or 0)
                    pts = float(st.get("points") or st.get("pts") or 0)
                except (TypeError, ValueError):
                    continue
                if tri and fga > 0:
                    yield kind, tri, fga, fta, oreb, tov, pts


def _team_aggregates() -> dict[str, dict]:
    """Aggregate per-team pace & PPP from cached official box scores."""
    agg: dict[str, dict] = {}
    kinds = set()
    for kind, tri, fga, fta, oreb, tov, pts in _iter_box_games():
        kinds.add(kind)
        poss = fga + 0.44 * fta - oreb + tov
        if poss <= 0:
            continue
        a = agg.setdefault(tri, {"poss": 0.0, "pts": 0.0, "n": 0})
        a["poss"] += poss
        a["pts"] += pts
        a["n"] += 1
    _team_aggregates.last_sources = sorted(kinds)  # type: ignore[attr-defined]
    return agg


def estimator_poss_ppp(results: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": "E2", "name": "Possessions x PPP (box scores)",
                           "available": False, "reason": ""}
    agg = _team_aggregates()
    if not agg:
        out["reason"] = "no cached official box scores"
        return out
    hw = measured_home_win_rate(results)
    if hw is None:
        out["reason"] = "no verified finals to pin home-court advantage"
        return out
    # Pin home court as points: margin such that Phi(margin/(sd*sqrt2)) = hw.
    h_pts = NBA_MARGIN_SD * math.sqrt(2.0) * _phi_inv(hw)
    teams = {}
    for tri, a in agg.items():
        if a["n"] < 1:
            continue
        teams[tri] = {"poss_per_g": a["poss"] / a["n"],
                      "ppp": a["pts"] / a["poss"],
                      "n_box": a["n"]}
    if len(teams) < 4:
        out["reason"] = f"only {len(teams)} teams with box-score aggregates"
        return out
    out.update({
        "available": True,
        "teams": {k: {"poss_per_g": round(v["poss_per_g"], 1),
                      "ppp": round(v["ppp"], 3), "n_box": v["n_box"]}
                  for k, v in sorted(teams.items())},
        "home_court_pinned_pts": round(h_pts, 2),
        "home_win_rate_measured": round(hw, 4),
        "margin_sd_fixed": NBA_MARGIN_SD,
        "home_court_pinned": True,
        "source": BOX_DIR,
        "source_box_kinds": getattr(_team_aggregates, "last_sources", []),
        "source_url": ("https://www.nba.com/game/<gameId>/box-score"
                        if "nbaref" in getattr(_team_aggregates, "last_sources", [])
                        else "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_<id>.0.json"),
    })
    return out


def poss_ppp_win_prob(e2: dict, home: str, away: str) -> Optional[float]:
    if not e2.get("available"):
        return None
    th = e2["teams"].get(home); ta = e2["teams"].get(away)
    if not th or not ta:
        return None
    pace = (th["poss_per_g"] + ta["poss_per_g"]) / 2.0
    exp_h = pace * th["ppp"]
    exp_a = pace * ta["ppp"]
    margin = (exp_h - exp_a) + e2.get("home_court_pinned_pts", 0.0)
    sd2 = e2.get("margin_sd_fixed", NBA_MARGIN_SD) * math.sqrt(2.0)
    return _phi(margin / sd2)


# -------------------------------------------------------------- disagreement
def estimate_game(home: str, away: str, results: Optional[list[dict]] = None) -> dict:
    results = results if results is not None else load_results()
    e1 = estimator_elo(results)
    e2 = estimator_poss_ppp(results)
    p1 = elo_win_prob(e1, home, away)
    p2 = poss_ppp_win_prob(e2, home, away)
    out = {"home": home, "away": away,
           "E1": {"available": e1.get("available"), "p": round(p1, 4) if p1 is not None else None,
                  "reason": e1.get("reason", "")},
           "E2": {"available": e2.get("available"), "p": round(p2, 4) if p2 is not None else None,
                  "reason": e2.get("reason", "")},
           "estimators": {"E1_meta": {k: e1.get(k) for k in
                                      ("name", "n_games", "home_win_rate_measured",
                                       "home_court_pinned", "source_url")},
                          "E2_meta": {k: e2.get(k) for k in
                                      ("name", "home_win_rate_measured",
                                       "home_court_pinned", "source_url")}}}
    if p1 is not None and p2 is not None:
        out["disagreement_pp"] = round(abs(p1 - p2) * 100, 2)
        # Blend sits UNDER the disagreement headline; weight unmeasured OOS ->
        # placeholder flagged (never used as headline, per requirements).
        out["blend"] = {"p": round((p1 + p2) / 2, 4),
                        "weight": "0.5/0.5 placeholder — OOS log-loss weight "
                                  "unmeasured (flagged)"}
        out["headline"] = f"estimator disagreement {out['disagreement_pp']}pp"
    else:
        out["disagreement_pp"] = None
        out["headline"] = "estimators unavailable — no publish"
    return out


if __name__ == "__main__":
    print(json.dumps(estimate_game("BOS", "NYK"), indent=1))
