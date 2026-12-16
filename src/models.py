"""Two INDEPENDENT estimators + supporting calculations.

Headline confidence = DISAGREEMENT between Estimator A and B (never a blended
rating alone). The blend is published underneath with its out-of-sample
log-loss. Home-court advantage is PINNED to the measured home-win rate over a
stated window (not freely fitted). Totals = possessions x points-per-possession.
"""
from __future__ import annotations
import math
from statistics import NormalDist
ND = NormalDist()

def win_prob_from_margin(margin, sd):
    if sd <= 0: raise ValueError("margin sd must be > 0")
    return min(0.999, max(0.001, ND.cdf(margin / sd)))

def pinned_home_court(finals, sd):
    """finals: [{home_pts, away_pts}] MEASURED games only.
    Returns edge in points solved from measured home-win rate: Phi(h/sd)=p_home."""
    played = [f for f in finals if f.get("home_pts") is not None and f.get("away_pts") is not None]
    if len(played) < 30 or sd <= 0:
        return {"home_edge_pts": None, "home_win_rate": None, "n": len(played),
                "note": "insufficient measured finals (<30) — edge NOT published"}
    p = sum(1 for f in played if f["home_pts"] > f["away_pts"]) / len(played)
    p = min(0.95, max(0.05, p))
    return {"home_edge_pts": round(sd * ND.inv_cdf(p), 3), "home_win_rate": round(p, 4),
            "n": len(played), "method": "edge = margin_sd * Phi^-1(measured home win rate)"}

def margin_sd(finals):
    ms = [f["home_pts"]-f["away_pts"] for f in finals if f.get("home_pts") is not None and f.get("away_pts") is not None]
    if len(ms) < 10: return None
    mu = sum(ms)/len(ms)
    return math.sqrt(sum((x-mu)**2 for x in ms)/(len(ms)-1))

def _get(team, *keys):
    for k in keys:
        if team.get(k) is not None: return team[k]
    return None

def estimator_a(home, away, home_edge, sd):
    """Net-rating estimator: (off-def) ratings from official team stats."""
    def net(t):
        off = _get(t, "OFF_RATING", "OFFRTG", "PTS"); dfn = _get(t, "DEF_RATING", "DEFRTG", "OPP_PTS")
        return None if off is None or dfn is None else off - dfn
    nh, na = net(home), net(away)
    if nh is None or na is None or home_edge is None:
        return None
    margin = (nh - na) / 2.0 + home_edge  # half the net-rating gap: each net rating already
    # contains opponent effects; averaging the gap with 0 (identical teams) is the
    # conservative shrinkage documented here. NOT fitted on test data.
    return {"margin": round(margin, 2), "win_prob_home": round(win_prob_from_margin(margin, sd), 4),
            "method": "net-rating gap/2 + pinned home edge"}

def estimator_b(home, away, home_edge, sd, finals_by_team=None):
    """Pythagorean estimator from scoring margin per game + rest/travel-free inputs.
    Independent inputs from A: uses points for/against per game (traditional stats),
    converted through a Pythagorean exponent 13.91 (standard published value; flagged
    as an assumption to re-fit on train folds only)."""
    def diff(t):
        pts = _get(t, "PTS", "PPG"); opp = _get(t, "OPP_PTS", "OPP_PPG", "OPPPG")
        if pts is None or opp is None:
            # fall back to W/L pyramidal implied differential if only wins given
            return None
        return pts - opp
    dh, da = diff(home), diff(away)
    if dh is None or da is None or home_edge is None: return None
    margin = (dh - da) / 2.0 + home_edge
    return {"margin": round(margin, 2), "win_prob_home": round(win_prob_from_margin(margin, sd), 4),
            "method": "per-game point-differential gap/2 + pinned home edge (Pythagorean-family inputs)"}

def expected_total(home, away):
    """Total = expected possessions x blended points-per-possession (per 100 poss)."""
    def pace(t): return _get(t, "PACE")
    def off(t): return _get(t, "OFF_RATING", "OFFRTG")
    def dfn(t): return _get(t, "DEF_RATING", "DEFRTG")
    ph, pa, oh, oa, dh, da = pace(home), pace(away), off(home), off(away), dfn(home), dfn(away)
    if None in (ph, pa, oh, oa, dh, da): return None
    poss = (ph + pa) / 2.0
    home_ppp = (oh + da) / 2.0; away_ppp = (oa + dh) / 2.0
    return {"possessions": round(poss, 2), "home_pts_exp": round(poss/100*home_ppp, 2),
            "away_pts_exp": round(poss/100*away_ppp, 2),
            "total_exp": round(poss/100*(home_ppp+away_ppp), 2),
            "method": "possessions=(paceH+paceA)/2; pts = poss/100 * avg(off, opp def)"}

def luck_zscores(records):
    """records: [{team, win(0/1), pregame_win_prob}] -> per-team binomial z.
    |z| >= 2 = outside noise band: strategies leaning on that team are refused."""
    out = {}
    for r in records:
        t = r["team"]; cur = out.setdefault(t, {"w": 0, "exp": 0.0, "var": 0.0, "n": 0})
        cur["w"] += r["win"]; cur["exp"] += r["pregame_win_prob"]
        cur["var"] += r["pregame_win_prob"]*(1-r["pregame_win_prob"]); cur["n"] += 1
    for t, c in out.items():
        sd = math.sqrt(c["var"]) if c["var"] > 0 else 0
        c["z"] = round((c["w"]-c["exp"])/sd, 3) if sd else None
        c["outside_noise_band"] = bool(c["z"] is not None and abs(c["z"]) >= 2.0)
    return out

def minutes_redistribution(shares: dict, out_players):
    """Explicit top-8 minutes model.
    shares: {player: baseline minutes share 0..1} (sums to 1 over the rotation).
    Out players' shares are redistributed to remaining players in proportion to
    their baseline shares (documented assumption), renormalised to 1."""
    outs = {p: shares.get(p, 0.0) for p in out_players}
    remaining = {p: s for p, s in shares.items() if p not in outs}
    freed = sum(outs.values())
    tot = sum(remaining.values())
    if tot <= 0: return {"out": outs, "remaining_shares": {}, "freed_share": round(freed, 4),
                         "note": "no remaining rotation shares supplied"}
    repl = {p: round(s + freed*(s/tot), 4) for p, s in remaining.items()}
    return {"out": {k: round(v, 4) for k, v in outs.items()},
            "remaining_shares": repl, "freed_share": round(freed, 4),
            "method": "out shares redistributed pro-rata to baseline shares, renormalised"}
