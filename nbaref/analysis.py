"""Derived tables from verified official finals.

A final is *verified* only when (1) both teams' official schedules agree on teams, venue flag and
score, (2) the official box score is final with the same teams and score, and (3) each team's
quarter (period) scores sum to its final score. Every derived table uses verified finals only.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict

from .fetch import BOX_URL, TEAM_URL
from .parse import COUNTS_FOR_STANDINGS

Z95 = 1.959963984540054


# ---------- helpers ----------
def wilson(k: int, n: int) -> tuple[float | None, float | None]:
    if not n:
        return None, None
    p = k / n
    den = 1 + Z95 ** 2 / n
    mid = (p + Z95 ** 2 / (2 * n)) / den
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95 ** 2 / (4 * n * n)) / den
    return round(mid - half, 4), round(mid + half, 4)


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def fisher_ci(r: float | None, n_eff: int) -> tuple[float | None, float | None]:
    if r is None or n_eff <= 3 or abs(r) >= 1:
        return None, None
    z, se = math.atanh(r), 1 / math.sqrt(n_eff - 3)
    return round(math.tanh(z - Z95 * se), 4), round(math.tanh(z + Z95 * se), 4)


def corr_row(label: str, xs, ys, n_groups: int = 0, **extra) -> dict:
    r = pearson(xs, ys)
    n_eff = len(xs) - n_groups
    lo, hi = fisher_ci(r, n_eff)
    return {"pair": label, "n": len(xs), "groups": n_groups or None, "rho": None if r is None else round(r, 4),
            "ci95_low": lo, "ci95_high": hi, "low_n": n_eff < 30, **extra}


def zscores(vals: list[float]) -> list[float] | None:
    if len(vals) < 3:
        return None
    m, s = statistics.fmean(vals), statistics.pstdev(vals)
    if s == 0:
        return None
    return [(v - m) / s for v in vals]


def team_minutes(box: dict) -> float:
    """Team minutes by definition: 5 players x (48 + 5 per overtime period), from the official period list."""
    n = max(len(box["home"].get("periods") or []), len(box["away"].get("periods") or []))
    return 5.0 * (48 + 5 * max(0, n - 4))


def minutes_flags(verified: list, boxes: dict) -> list:
    """Official box scores whose team-total 'minutes' field disagrees with the period count."""
    out = []
    for r in verified:
        b = boxes[r["game_id"]]
        exp = team_minutes(b)
        for side in ("home", "away"):
            m = b[side]["stats"].get("min")
            pm = round(sum(p["min"] or 0 for p in b[side]["players"]), 2)
            if m is None or abs(m - exp) > 0.01:
                out.append({"area": "official box score irregularity", "item": f"{b[side]['tricode']} in {r['away']} @ {r['home']} {r['date_et']} ({r['game_id']})",
                            "issue": f"team-total minutes field reads {m}, but {len(b[side].get('periods') or [])} periods imply {exp} and player minutes sum to {pm}; "
                                     "period-based minutes used for pace",
                            "source_url": r["box_url"]})
    return out


def team_url(teams: dict, tid) -> str:
    t = teams.get(tid) or {}
    return TEAM_URL.format(team_id=tid, slug=t.get("slug", "")) if t else "https://www.nba.com/teams"


# ---------- verification ----------
def merge_schedules(team_pages: dict) -> tuple[dict, list]:
    """Union of all 30 official team schedules -> one row per game + consistency flags."""
    games, seen_by, flags = {}, defaultdict(list), []
    keys = ("home_id", "away_id", "date_et", "is_neutral", "status", "home_score", "away_score", "arena_city")
    for tid, tp in team_pages.items():
        for g in tp["schedule"]:
            gid = g["game_id"]
            seen_by[gid].append(tid)
            if gid not in games:
                games[gid] = dict(g)
                continue
            for k in keys:
                if games[gid].get(k) != g.get(k):
                    flags.append({"area": "schedule consistency", "item": gid,
                                  "issue": f"field {k}: {games[gid].get(k)!r} vs {g.get(k)!r} on team {tid}'s schedule",
                                  "source_url": BOX_URL.format(game_id=gid)})
    for gid, g in games.items():
        g["seen_on_team_pages"] = sorted(seen_by[gid])
    return games, flags


def verify_final(g: dict, box: dict | None) -> list[str]:
    problems = []
    nba_ids = set(range(1610612737, 1610612767))
    expected = {g["home_id"], g["away_id"]} & nba_ids
    if not expected.issubset(set(g.get("seen_on_team_pages", []))):
        problems.append("not present on both teams' official schedules")
    if box is None:
        return problems + ["official box score not retrieved"]
    if box.get("status") != 3:
        problems.append(f"box score status {box.get('status')} (not final)")
    for side in ("home", "away"):
        b = box[side]
        if b.get("team_id") != g[f"{side}_id"]:
            problems.append(f"{side} team mismatch: schedule {g[f'{side}_id']} vs box {b.get('team_id')}")
        if b.get("score") != g.get(f"{side}_score"):
            problems.append(f"{side} score mismatch: schedule {g.get(f'{side}_score')} vs box {b.get('score')}")
        per = [p.get("score") for p in b.get("periods", [])]
        if not per or any(p is None for p in per) or sum(per) != b.get("score"):
            problems.append(f"{side} period scores {per} do not sum to final {b.get('score')}")
    return problems


def results(games: dict, boxes: dict, teams: dict) -> tuple[list, list]:
    verified, unverified = [], []
    for gid, g in sorted(games.items(), key=lambda kv: (kv[1].get("datetime_utc") or "", kv[0])):
        if g.get("status") != 3 or g.get("season_type") in ("Preseason", "All-Star", None):
            continue
        box = boxes.get(gid)
        problems = verify_final(g, box)
        row = {"game_id": gid, "date_et": g["date_et"], "season_type": g["season_type"], "label": g["label"],
               "sub_label": g["sub_label"], "away": g["away"], "home": g["home"], "away_id": g["away_id"],
               "home_id": g["home_id"], "away_score": g.get("away_score"), "home_score": g.get("home_score"),
               "is_neutral": g["is_neutral"], "arena_city": g.get("arena_city"), "arena_state": g.get("arena_state"),
               "box_url": BOX_URL.format(game_id=gid)}
        if box:
            row["away_periods"] = [p["score"] for p in box["away"]["periods"]]
            row["home_periods"] = [p["score"] for p in box["home"]["periods"]]
            row["overtimes"] = max(0, len(row["home_periods"]) - 4)
        if problems:
            row["problems"] = problems
            unverified.append(row)
        else:
            row["verified"] = True
            verified.append(row)
    return verified, unverified


# ---------- standings ----------
def standings(verified: list, teams: dict) -> tuple[list, list]:
    """Official W-L (team page) vs W-L recomputed from verified finals. The team page can lag the
    latest final; when the official W+L equals the first N verified games and those N games give the
    same record, the row is marked 'lag' (official page not yet updated), not a mismatch."""
    seqs = defaultdict(list)
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        home_won = r["home_score"] > r["away_score"]
        for side, won in (("home", home_won), ("away", not home_won)):
            k = "n" if r["is_neutral"] else ("h" if side == "home" else "r")
            seqs[r[f"{side}_id"]].append((won, k))
    rows, flags = [], []
    for tid, t in teams.items():
        seq = seqs[tid]
        w = sum(1 for x, _ in seq if x)
        rec = lambda k: f"{sum(1 for x, kk in seq if kk == k and x)}-{sum(1 for x, kk in seq if kk == k and not x)}"
        last10 = [x for x, _ in seq[-10:]]
        streak = ""
        if seq:
            last, n = seq[-1][0], 0
            for x, _ in reversed(seq):
                if x != last:
                    break
                n += 1
            streak = f"{'W' if last else 'L'} {n}"
        row = {"team_id": tid, "tricode": t["tricode"], "team": f"{t['city']} {t['name']}",
               "conference": t["conference"], "division": t["division"],
               "official_w": t["w"], "official_l": t["l"], "official_pct": t["pct"],
               "official_conf_rank": t["conf_rank"], "official_div_rank": t["div_rank"],
               "derived_w": w, "derived_l": len(seq) - w, "home": rec("h"), "road": rec("r"), "neutral": rec("n"),
               "last10": f"{sum(last10)}-{len(last10) - sum(last10)}", "streak": streak, "source_url": team_url(teams, tid)}
        ow, ol = t["w"], t["l"]
        if (ow, ol) == (row["derived_w"], row["derived_l"]):
            row["check"] = "match"
        elif ow is not None and ol is not None and ow + ol < len(seq) and sum(1 for x, _ in seq[: ow + ol] if x) == ow:
            row["check"] = f"lag: official page reflects {ow + ol} of {len(seq)} verified games"
        else:
            row["check"] = "mismatch"
            flags.append({"area": "standings", "item": row["tricode"],
                          "issue": f"official team page W-L {ow}-{ol} vs W-L from verified finals {row['derived_w']}-{row['derived_l']}",
                          "source_url": row["source_url"]})
        row["match"] = row["check"] == "match"
        rows.append(row)
    rows.sort(key=lambda r: (r["conference"] or "", r["official_conf_rank"] or 99))
    return rows, flags


# ---------- team statistics re-cut ----------
def _poss(s: dict) -> float:
    return s["fga"] - s["oreb"] + s["tov"] + 0.44 * s["fta"]


def team_stats(verified: list, boxes: dict, teams: dict) -> tuple[list, list]:
    agg = defaultdict(lambda: defaultdict(float))
    per_game = defaultdict(list)  # chronological (pts, reb, ast, opp_pts) for the official cross-check
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        b = boxes[r["game_id"]]
        for side, opp in (("home", "away"), ("away", "home")):
            s, o = b[side]["stats"], b[opp]["stats"]
            if any(s.get(k) is None for k in ("fga", "oreb", "tov", "fta", "pts")):
                continue
            a = agg[b[side]["team_id"]]
            per_game[b[side]["team_id"]].append({"pts": s["pts"], "reb": s.get("reb"), "ast": s.get("ast"), "opp_pts": o["pts"]})
            a["gp"] += 1
            a["w"] += 1 if s["pts"] > o["pts"] else 0
            a["min"] += team_minutes(b)
            poss = (_poss(s) + _poss(o)) / 2
            a["poss"] += poss
            for k in ("pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "reb", "ast", "tov", "stl", "blk", "pf"):
                a[k] += s.get(k) or 0
                a["opp_" + k] += o.get(k) or 0
    rows, flags = [], []
    for tid, a in agg.items():
        t = teams.get(tid, {})
        gp = a["gp"]
        pg = lambda k: round(a[k] / gp, 1)
        row = {"team_id": tid, "tricode": t.get("tricode"), "gp": int(gp), "w": int(a["w"]), "l": int(gp - a["w"]),
               "pts": pg("pts"), "opp_pts": pg("opp_pts"), "fgm": pg("fgm"), "fga": pg("fga"),
               "fg_pct": round(a["fgm"] / a["fga"], 3), "fg3m": pg("fg3m"), "fg3a": pg("fg3a"),
               "fg3_pct": round(a["fg3m"] / a["fg3a"], 3) if a["fg3a"] else None, "ftm": pg("ftm"), "fta": pg("fta"),
               "ft_pct": round(a["ftm"] / a["fta"], 3) if a["fta"] else None, "oreb": pg("oreb"), "dreb": pg("dreb"),
               "reb": pg("reb"), "ast": pg("ast"), "tov": pg("tov"), "stl": pg("stl"), "blk": pg("blk"), "pf": pg("pf"),
               "opp_reb": pg("opp_reb"), "opp_ast": pg("opp_ast"), "opp_fg_pct": round(a["opp_fgm"] / a["opp_fga"], 3),
               "opp_fg3_pct": round(a["opp_fg3m"] / a["opp_fg3a"], 3) if a["opp_fg3a"] else None,
               "opp_tov": pg("opp_tov"),
               "poss_pg": round(a["poss"] / gp, 1), "pace": round(48 * a["poss"] / (a["min"] / 5), 1) if a["min"] else None,
               "ortg": round(100 * a["pts"] / a["poss"], 1), "drtg": round(100 * a["opp_pts"] / a["poss"], 1),
               "efg": round((a["fgm"] + 0.5 * a["fg3m"]) / a["fga"], 3), "tov_pct": round(a["tov"] / a["poss"], 3),
               "oreb_pct": round(a["oreb"] / (a["oreb"] + a["opp_dreb"]), 3), "ftr": round(a["fta"] / a["fga"], 3),
               "opp_efg": round((a["opp_fgm"] + 0.5 * a["opp_fg3m"]) / a["opp_fga"], 3),
               "opp_tov_pct": round(a["opp_tov"] / a["poss"], 3),
               "dreb_pct": round(a["dreb"] / (a["dreb"] + a["opp_oreb"]), 3), "opp_ftr": round(a["opp_fta"] / a["opp_fga"], 3),
               "official_pts_pg": t.get("pts_pg"), "official_reb_pg": t.get("reb_pg"),
               "official_ast_pg": t.get("ast_pg"), "official_opp_pts_pg": t.get("opp_pts_pg"),
               "source_url": team_url(teams, tid)}
        row["net"] = round(row["ortg"] - row["drtg"], 1)
        checks, n_off = [], (t.get("w") or 0) + (t.get("l") or 0)
        games = per_game[tid][:n_off] if 0 < n_off <= len(per_game[tid]) else per_game[tid]
        if len(games) < len(per_game[tid]):
            row["official_window"] = f"official page reflects {len(games)} of {len(per_game[tid])} games; compared on those {len(games)}"
        for mine, off in (("pts", "official_pts_pg"), ("reb", "official_reb_pg"), ("ast", "official_ast_pg"),
                          ("opp_pts", "official_opp_pts_pg")):
            vals = [g[mine] for g in games if g[mine] is not None]
            exact = sum(vals) / len(vals) if vals else None
            if row[off] is None:
                checks.append(f"{off}: official value missing")
            elif exact is None or abs(exact - row[off]) > 0.05 + 1e-9:
                checks.append(f"{mine} {None if exact is None else round(exact, 3)} vs official {row[off]}")
        row["official_check"] = ("match" if not checks else "; ".join(checks)) + (
            f" ({row['official_window']})" if row.get("official_window") else "")
        if checks:
            flags.append({"area": "team stats cross-check", "item": row["tricode"], "issue": row["official_check"],
                          "source_url": row["source_url"]})
        rows.append(row)
    rows.sort(key=lambda r: -r["net"])
    return rows, flags


# ---------- league / home court ----------
def home_court(verified: list) -> dict:
    g = [r for r in verified if r["game_id"][:3] in COUNTS_FOR_STANDINGS and not r["is_neutral"]]
    n = len(g)
    hw = sum(1 for r in g if r["home_score"] > r["away_score"])
    margins = [r["home_score"] - r["away_score"] for r in g]
    lo, hi = wilson(hw, n)
    se = statistics.stdev(margins) / math.sqrt(n) if n > 1 else None
    return {"games": n, "home_wins": hw, "home_win_rate": round(hw / n, 4) if n else None,
            "ci95_low": lo, "ci95_high": hi, "mean_home_margin": round(statistics.fmean(margins), 2) if n else None,
            "margin_se": round(se, 2) if se else None,
            "neutral_site_games_excluded": sum(1 for r in verified if r["is_neutral"] and r["game_id"][:3] in COUNTS_FOR_STANDINGS)}


# ---------- game flow ----------
def _cum(periods: list, upto: int) -> int:
    return sum(periods[:upto])


def game_flow(verified: list, teams: dict) -> dict:
    g = [r for r in verified if r["game_id"][:3] in COUNTS_FOR_STANDINGS and r.get("home_periods")]
    n = len(g)
    out = {"games": n}
    if not n:
        return out
    finals = [(r["home_score"] - r["away_score"]) for r in g]
    totals = [r["home_score"] + r["away_score"] for r in g]
    out["overtime_games"] = sum(1 for r in g if r.get("overtimes"))
    out["mean_total"] = round(statistics.fmean(totals), 2)
    out["sd_total"] = round(statistics.stdev(totals), 2)
    out["mean_abs_margin"] = round(statistics.fmean(abs(m) for m in finals), 2)
    out["margin_buckets"] = {k: sum(1 for m in finals if f(abs(m))) for k, f in
                             (("1-3", lambda x: 1 <= x <= 3), ("4-6", lambda x: 4 <= x <= 6), ("7-10", lambda x: 7 <= x <= 10),
                              ("11-19", lambda x: 11 <= x <= 19), ("20+", lambda x: x >= 20))}
    leaders = []
    for q, label in ((1, "after Q1"), (2, "at halftime"), (3, "after Q3")):
        led = won = tied = 0
        for r, fm in zip(g, finals):
            m = _cum(r["home_periods"], q) - _cum(r["away_periods"], q)
            if m == 0:
                tied += 1
                continue
            led += 1
            won += 1 if (m > 0) == (fm > 0) else 0
        lo, hi = wilson(won, led)
        leaders.append({"checkpoint": label, "games_with_leader": led, "leader_won": won, "tied": tied,
                        "leader_win_rate": round(won / led, 4) if led else None, "ci95_low": lo, "ci95_high": hi})
    out["leader_conversion"] = leaders
    comebacks = []
    for thr in (10, 15, 20):
        trail = [(r, fm) for r, fm in zip(g, finals)
                 if abs(_cum(r["home_periods"], 2) - _cum(r["away_periods"], 2)) >= thr]
        won = sum(1 for r, fm in trail if ((_cum(r["home_periods"], 2) - _cum(r["away_periods"], 2)) > 0) != (fm > 0))
        comebacks.append({"halftime_deficit_at_least": thr, "games": len(trail), "trailing_team_won": won,
                          "rate": round(won / len(trail), 4) if trail else None})
    out["halftime_comebacks"] = comebacks
    out["quarter_means"] = [{"quarter": f"Q{q}", "home": round(statistics.fmean(r["home_periods"][q - 1] for r in g), 2),
                             "away": round(statistics.fmean(r["away_periods"][q - 1] for r in g), 2)} for q in (1, 2, 3, 4)]
    q1m = [r["home_periods"][0] - r["away_periods"][0] for r in g]
    h1t = [_cum(r["home_periods"], 2) + _cum(r["away_periods"], 2) for r in g]
    h2t = [t - h for t, h in zip(totals, h1t)]
    out["correlations"] = [
        corr_row("home final margin vs game total (moneyline/spread x total parlays)", finals, totals),
        corr_row("Q1 margin vs final margin", q1m, finals),
        corr_row("1st-half total vs 2nd-half total (incl. OT)", h1t, h2t),
        corr_row("halftime margin vs 2nd-half margin", [_cum(r["home_periods"], 2) - _cum(r["away_periods"], 2) for r in g],
                 [fm - (_cum(r["home_periods"], 2) - _cum(r["away_periods"], 2)) for r, fm in zip(g, finals)]),
    ]
    team = defaultdict(lambda: {"gp": 0, "q": [0, 0, 0, 0], "h1": 0, "h2": 0, "lead_half": [0, 0], "trail_half": [0, 0],
                                "close_q4": [0, 0]})
    for r, fm in zip(g, finals):
        for side, sign in (("home", 1), ("away", -1)):
            t = team[r[f"{side}_id"]]
            mine, theirs = r[f"{side}_periods"], r["away_periods" if side == "home" else "home_periods"]
            won = sign * fm > 0
            t["gp"] += 1
            for q in range(4):
                t["q"][q] += mine[q] - theirs[q]
            half = _cum(mine, 2) - _cum(theirs, 2)
            t["h1"] += half
            t["h2"] += (sum(mine) - sum(theirs)) - half
            if half > 0:
                t["lead_half"][0 if won else 1] += 1
            elif half < 0:
                t["trail_half"][0 if won else 1] += 1
            if abs(_cum(mine, 3) - _cum(theirs, 3)) <= 5:
                t["close_q4"][0 if won else 1] += 1
    rows = []
    for tid, t in team.items():
        gp = t["gp"]
        rows.append({"team_id": tid, "tricode": teams.get(tid, {}).get("tricode"), "gp": gp,
                     **{f"q{q + 1}_margin": round(t["q"][q] / gp, 2) for q in range(4)},
                     "h1_margin": round(t["h1"] / gp, 2), "h2_margin": round(t["h2"] / gp, 2),
                     "when_leading_at_half": f"{t['lead_half'][0]}-{t['lead_half'][1]}",
                     "when_trailing_at_half": f"{t['trail_half'][0]}-{t['trail_half'][1]}",
                     "within_5_entering_q4": f"{t['close_q4'][0]}-{t['close_q4'][1]}",
                     "source_url": team_url(teams, tid)})
    rows.sort(key=lambda r: -(r["h2_margin"] - r["h1_margin"]))
    out["teams"] = rows
    return out


# ---------- player game logs & correlations ----------
def player_logs(verified: list, boxes: dict, teams: dict) -> list:
    rows = []
    for r in verified:
        b = boxes[r["game_id"]]
        for side, opp in (("home", "away"), ("away", "home")):
            for p in b[side]["players"]:
                rows.append({"date_et": r["date_et"], "game_id": r["game_id"], "season_type": r["season_type"],
                             "player_id": p["player_id"], "player": f"{p['first']} {p['last']}".strip(),
                             "team": b[side]["tricode"], "opponent": b[opp]["tricode"], "home_away": side,
                             "starter": p["starter"], "comment": p["comment"], "min": p["min"], "pts": p["pts"],
                             "reb": p["reb"], "ast": p["ast"], "fg3m": p["fg3m"], "stl": p["stl"], "blk": p["blk"],
                             "tov": p["tov"], "team_pts": b[side]["score"], "opp_pts": b[opp]["score"],
                             "box_url": r["box_url"]})
            for p in b[side]["inactives"]:
                rows.append({"date_et": r["date_et"], "game_id": r["game_id"], "season_type": r["season_type"],
                             "player_id": p["player_id"], "player": f"{p['first']} {p['last']}".strip(),
                             "team": b[side]["tricode"], "opponent": b[opp]["tricode"], "home_away": side,
                             "starter": False, "comment": "Inactive", "min": None, "pts": None, "reb": None, "ast": None,
                             "fg3m": None, "stl": None, "blk": None, "tov": None, "team_pts": b[side]["score"],
                             "opp_pts": b[opp]["score"], "box_url": r["box_url"]})
    return rows


def prop_correlations(logs: list, teams: dict, min_games: int = 8, min_mpg: float = 15.0) -> dict:
    played = [r for r in logs if r["min"] and r["season_type"] == "Regular Season"]
    by_player = defaultdict(list)
    for r in played:
        by_player[(r["player_id"], r["team"])].append(r)
    eligible = {k: v for k, v in by_player.items()
                if len(v) >= min_games and statistics.fmean(x["min"] for x in v) >= min_mpg}
    pooled = []
    stat_pairs = (("pts", "reb"), ("pts", "ast"), ("reb", "ast"), ("pts", "fg3m"), ("pts", "min"), ("pts", "team_pts"),
                  ("pts", "game_total"))
    for a, b in stat_pairs:
        xs, ys, groups = [], [], 0
        for v in eligible.values():
            get = (lambda r, k: r["team_pts"] + r["opp_pts"] if k == "game_total" else r[k])
            za, zb = zscores([get(r, a) for r in v]), zscores([get(r, b) for r in v])
            if za and zb:
                xs += za
                ys += zb
                groups += 1
        label = {"game_total": "game total points", "team_pts": "team points"}
        pooled.append(corr_row(f"same player, same game: {a.upper()} vs {label.get(b, b.upper())}", xs, ys, groups))
    # teammate pairs: top-5 minutes per team, games where both played
    pairs, pool_x, pool_y, pool_groups = [], [], [], 0
    team_players = defaultdict(list)
    for (pid, team), v in eligible.items():
        team_players[team].append((sum(x["min"] for x in v), pid, v[0]["player"], {x["game_id"]: x for x in v}))
    for team, plist in team_players.items():
        top = sorted(plist, reverse=True)[:5]
        for i in range(len(top)):
            for j in range(i + 1, len(top)):
                gi, gj = top[i][3], top[j][3]
                common = sorted(set(gi) & set(gj))
                xs = [gi[g]["pts"] for g in common]
                ys = [gj[g]["pts"] for g in common]
                row = corr_row(f"{top[i][2]} PTS vs {top[j][2]} PTS", xs, ys, team=team,
                               source_url=team_url(teams, next((k for k, t in teams.items() if t.get("tricode") == team), None)))
                pairs.append(row)
                za, zb = zscores(xs), zscores(ys)
                if za and zb:
                    pool_x += za
                    pool_y += zb
                    pool_groups += 1
    pooled.append(corr_row("teammates (top-5 minutes), same game: PTS vs PTS", pool_x, pool_y, pool_groups))
    pairs.sort(key=lambda r: (r["team"], r["pair"]))
    return {"eligibility": {"min_games": min_games, "min_mpg": min_mpg, "players": len(eligible)},
            "pooled": pooled, "teammate_pairs": pairs}


def with_without(logs: list, focus: list, teams: dict, top_n: int = 8, min_mpg: float = 15.0) -> list:
    """For each focus player (player_id, team) who averaged >= min_mpg when playing: teammates' MIN/PTS
    in games the player played vs missed (inactive or did not play)."""
    by_team_game = defaultdict(dict)
    for r in logs:
        if r["season_type"] == "Regular Season":
            by_team_game[(r["team"], r["game_id"])][r["player_id"]] = r
    rows = []
    for pid, team in focus:
        games = [(k[1], v) for k, v in by_team_game.items() if k[0] == team and pid in v]
        played = [g for g, v in games if v[pid]["min"]]
        missed = [g for g, v in games if not v[pid]["min"]]
        if not played or not missed:
            continue
        if statistics.fmean(by_team_game[(team, g)][pid]["min"] for g in played) < min_mpg:
            continue
        mins = defaultdict(float)
        for g, v in games:
            for q, r in v.items():
                if q != pid and r["min"]:
                    mins[q] += r["min"]
        mates = sorted(mins, key=lambda q: -mins[q])[:top_n]
        name = next(v[pid]["player"] for g, v in games)
        for q in mates:
            # a teammate listed in the box score but not playing counts as 0 minutes / 0 points
            w_min = [by_team_game[(team, g)][q]["min"] or 0.0 for g in played if q in by_team_game[(team, g)]]
            wo_min = [by_team_game[(team, g)][q]["min"] or 0.0 for g in missed if q in by_team_game[(team, g)]]
            w_pts = [by_team_game[(team, g)][q]["pts"] or 0 for g in played if q in by_team_game[(team, g)]]
            wo_pts = [by_team_game[(team, g)][q]["pts"] or 0 for g in missed if q in by_team_game[(team, g)]]
            if not w_min or not wo_min:
                continue
            mate = next(by_team_game[(team, g)][q]["player"] for g in played + missed if q in by_team_game[(team, g)])
            rows.append({"absent_player": name, "absent_player_id": pid, "team": team, "teammate": mate,
                         "games_with": len(w_min), "games_without": len(wo_min),
                         "min_with": round(statistics.fmean(w_min), 1), "min_without": round(statistics.fmean(wo_min), 1),
                         "pts_with": round(statistics.fmean(w_pts), 1), "pts_without": round(statistics.fmean(wo_pts), 1),
                         "low_n": len(wo_min) < 3,
                         "source_url": team_url(teams, next((k for k, t in teams.items() if t.get("tricode") == team), None))})
            rows[-1]["min_delta"] = round(rows[-1]["min_without"] - rows[-1]["min_with"], 1)
    return rows


# ---------- luck ----------
PYTH_EXP = 13.91  # Pythagorean exponent for the NBA (convention attributed to Daryl Morey)


def luck(verified: list, teams: dict) -> list:
    """Actual wins vs points-based expected wins, as a z-score under a binomial noise model.
    |z| <= 1.96 = inside the 95% noise band. Close games: final margin <= 3 or overtime."""
    agg = defaultdict(lambda: {"gp": 0, "w": 0, "pf": 0, "pa": 0, "cw": 0, "cl": 0})
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        close = abs(r["home_score"] - r["away_score"]) <= 3 or bool(r.get("overtimes"))
        for side, opp in (("home", "away"), ("away", "home")):
            a = agg[r[f"{side}_id"]]
            won = r[f"{side}_score"] > r[f"{opp}_score"]
            a["gp"] += 1
            a["w"] += won
            a["pf"] += r[f"{side}_score"]
            a["pa"] += r[f"{opp}_score"]
            if close:
                a["cw" if won else "cl"] += 1
    rows = []
    for tid, a in agg.items():
        p = a["pf"] ** PYTH_EXP / (a["pf"] ** PYTH_EXP + a["pa"] ** PYTH_EXP)
        exp_w = p * a["gp"]
        sd = math.sqrt(a["gp"] * p * (1 - p))
        z = (a["w"] - exp_w) / sd if sd else None
        rows.append({"team_id": tid, "tricode": teams.get(tid, {}).get("tricode"), "gp": a["gp"], "w": a["w"],
                     "l": a["gp"] - a["w"], "pf_pg": round(a["pf"] / a["gp"], 1), "pa_pg": round(a["pa"] / a["gp"], 1),
                     "margin_pg": round((a["pf"] - a["pa"]) / a["gp"], 2), "pyth_win_pct": round(p, 4),
                     "expected_w": round(exp_w, 1), "luck_wins": round(a["w"] - exp_w, 1),
                     "luck_z": None if z is None else round(z, 2),
                     "noise_band": None if z is None else ("inside" if abs(z) <= Z95 else "OUTSIDE"),
                     "close_record": f"{a['cw']}-{a['cl']}", "source_url": team_url(teams, tid)})
    rows.sort(key=lambda r: -(r["luck_z"] or 0))
    return rows


# ---------- walk-forward test: total = possessions x points per possession ----------
def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def totals_walkforward(verified: list, boxes: dict, teams: dict, min_games: int = 5, min_resid: int = 50) -> dict:
    """For each verified regular-season final, predict from games strictly before it:
    possessions = pace_home x pace_away / league pace; PPP_team = ORtg_team x DRtg_opp / league PPP;
    total = possessions x (PPP_home + PPP_away); margin = possessions x (PPP_home - PPP_away) + measured HCA.
    Win probability uses a normal margin model whose SD is the SD of earlier residuals."""
    team = defaultdict(lambda: defaultdict(float))
    lg = defaultdict(float)
    preds, resid = [], []
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        b = boxes.get(r["game_id"])
        if not b:
            continue
        h, a = b["home"]["stats"], b["away"]["stats"]
        if any(x.get(k) is None for x in (h, a) for k in ("fga", "oreb", "tov", "fta", "pts")):
            continue
        tm = team_minutes(b)
        hid, aid = r["home_id"], r["away_id"]
        th, ta = team[hid], team[aid]
        if th["gp"] >= min_games and ta["gp"] >= min_games and lg["poss"]:
            pace = lambda t: 48 * t["poss"] / (t["min"] / 5)
            lg_pace, lg_ppp = 48 * lg["poss"] / (lg["min"] / 5), lg["pts"] / lg["poss"]
            poss = pace(th) * pace(ta) / lg_pace
            ppp_h = (th["pts"] / th["poss"]) * (ta["opp"] / ta["poss"]) / lg_ppp
            ppp_a = (ta["pts"] / ta["poss"]) * (th["opp"] / th["poss"]) / lg_ppp
            hca = 0.0 if r["is_neutral"] or not lg["hg"] else lg["hmargin"] / lg["hg"]
            p_total, p_margin = poss * (ppp_h + ppp_a), poss * (ppp_h - ppp_a) + hca
            actual_total = r["home_score"] + r["away_score"]
            reg_total = sum(r["home_periods"][:4]) + sum(r["away_periods"][:4]) if r.get("home_periods") else None
            margin = r["home_score"] - r["away_score"]
            row = {"game_id": r["game_id"], "date_et": r["date_et"], "away": r["away"], "home": r["home"],
                   "pred_poss": round(poss, 2), "pred_total": round(p_total, 1), "actual_total": actual_total,
                   "regulation_total": reg_total, "baseline_total": round(lg["pts"] / lg["games"], 1),
                   "pred_margin": round(p_margin, 1), "actual_margin": margin, "box_url": r["box_url"]}
            if len(resid) >= min_resid:
                sd = statistics.stdev(resid)
                p = min(max(_ncdf(p_margin / sd), 1e-6), 1 - 1e-6)
                base = min(max((lg["hw"] / lg["hg"]) if (lg["hg"] and not r["is_neutral"]) else 0.5, 1e-6), 1 - 1e-6)
                y = 1 if margin > 0 else 0
                row.update({"p_home": round(p, 4), "p_base": round(base, 4),
                            "ll": -(y * math.log(p) + (1 - y) * math.log(1 - p)),
                            "ll_base": -(y * math.log(base) + (1 - y) * math.log(1 - base)),
                            "brier": (p - y) ** 2, "brier_base": (base - y) ** 2, "hit": (p > 0.5) == bool(y)})
            preds.append(row)
            resid.append(margin - p_margin)
        for tid, s, o in ((hid, h, a), (aid, a, h)):
            poss_g = (_poss(s) + _poss(o)) / 2
            t = team[tid]
            t["gp"] += 1
            t["poss"] += poss_g
            t["min"] += tm
            t["pts"] += s["pts"]
            t["opp"] += o["pts"]
            lg["poss"] += poss_g
            lg["min"] += tm
            lg["pts"] += s["pts"]  # both teams' points: lg["pts"] / lg["games"] = league mean game total
        lg["games"] += 1
        if not r["is_neutral"]:
            lg["hg"] += 1
            lg["hw"] += 1 if r["home_score"] > r["away_score"] else 0
            lg["hmargin"] += r["home_score"] - r["away_score"]
    out = {"method": totals_walkforward.__doc__.strip(), "min_prior_games_each_team": min_games, "n": len(preds)}
    if preds:
        mae = lambda k1, k2, rows: round(statistics.fmean(abs(x[k1] - x[k2]) for x in rows), 2)
        out["total"] = {"n": len(preds), "mae_model": mae("pred_total", "actual_total", preds),
                        "mae_baseline_league_avg": mae("baseline_total", "actual_total", preds),
                        "bias_model": round(statistics.fmean(x["actual_total"] - x["pred_total"] for x in preds), 2)}
        reg = [x for x in preds if x["regulation_total"] is not None]
        out["total"]["mae_model_vs_regulation"] = mae("pred_total", "regulation_total", reg) if reg else None
        out["margin"] = {"n": len(preds), "mae_model": mae("pred_margin", "actual_margin", preds)}
        scored = [x for x in preds if "ll" in x]
        if scored:
            f = lambda k: round(statistics.fmean(x[k] for x in scored), 4)
            out["win_prob"] = {"n": len(scored), "log_loss_model": f("ll"), "log_loss_baseline_home_rate": f("ll_base"),
                               "brier_model": f("brier"), "brier_baseline": f("brier_base"),
                               "accuracy_model": round(sum(x["hit"] for x in scored) / len(scored), 4)}
            k = sum(x["hit"] for x in scored)
            out["win_prob"]["accuracy_ci95"] = wilson(k, len(scored))
    out["recent"] = [{k: v for k, v in x.items() if k not in ("ll", "ll_base", "brier", "brier_base")} for x in preds[-40:]]
    return out


def projections(upcoming: list, verified: list, boxes: dict, teams: dict) -> list:
    """Same formula as the walk-forward test, applied to scheduled games with all verified finals."""
    wf_team = defaultdict(lambda: defaultdict(float))
    lg = defaultdict(float)
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS or r["game_id"] not in boxes:
            continue
        b = boxes[r["game_id"]]
        h, a = b["home"]["stats"], b["away"]["stats"]
        if any(x.get(k) is None for x in (h, a) for k in ("fga", "oreb", "tov", "fta", "pts")):
            continue
        tm = team_minutes(b)
        for tid, s, o in ((r["home_id"], h, a), (r["away_id"], a, h)):
            pg = (_poss(s) + _poss(o)) / 2
            t = wf_team[tid]
            t["gp"] += 1
            t["poss"] += pg
            t["min"] += tm
            t["pts"] += s["pts"]
            t["opp"] += o["pts"]
            lg["poss"] += pg
            lg["min"] += tm
            lg["pts"] += s["pts"]
        if not r["is_neutral"]:
            lg["hg"] += 1
            lg["hmargin"] += r["home_score"] - r["away_score"]
    out = []
    if not lg["poss"]:
        return out
    lg_pace, lg_ppp = 48 * lg["poss"] / (lg["min"] / 5), lg["pts"] / lg["poss"]
    for g in upcoming:
        th, ta = wf_team.get(g["home_id"]), wf_team.get(g["away_id"])
        if not th or not ta or th["gp"] < 5 or ta["gp"] < 5:
            continue
        pace = lambda t: 48 * t["poss"] / (t["min"] / 5)
        poss = pace(th) * pace(ta) / lg_pace
        ppp_h = (th["pts"] / th["poss"]) * (ta["opp"] / ta["poss"]) / lg_ppp
        ppp_a = (ta["pts"] / ta["poss"]) * (th["opp"] / th["poss"]) / lg_ppp
        hca = 0.0 if g["is_neutral"] else lg["hmargin"] / lg["hg"]
        out.append({"game_id": g["game_id"], "date_et": g["date_et"], "away": g["away"], "home": g["home"],
                    "poss": round(poss, 1), "ppp_away": round(ppp_a, 3), "ppp_home": round(ppp_h, 3),
                    "total": round(poss * (ppp_h + ppp_a), 1), "home_margin": round(poss * (ppp_h - ppp_a) + hca, 1),
                    "hca_used": round(hca, 2)})
    return out


# ---------- rotation shares ----------
def rotation(logs: list, teams: dict, inj_rows: list, last_n: int = 10) -> list:
    """Top-8 minutes shares over each team's last `last_n` verified games, joined to the latest
    official injury-report status (matched by official player id)."""
    status = {}
    for r in inj_rows:
        if r.get("player_id"):
            status[(r["team"], r["player_id"])] = r["status"]
    by_team = defaultdict(lambda: defaultdict(list))
    for r in logs:
        if r["season_type"] == "Preseason":
            continue
        by_team[r["team"]][r["game_id"]].append(r)
    out = []
    for team, games in by_team.items():
        recent = sorted(games, key=lambda gid: games[gid][0]["date_et"])[-last_n:]
        mins, names, team_min = defaultdict(float), {}, 0.0
        for gid in recent:
            for r in games[gid]:
                names[r["player_id"]] = r["player"]
                if r["min"]:
                    mins[r["player_id"]] += r["min"]
                    team_min += r["min"]
        if not team_min:
            continue
        top = sorted(mins, key=lambda p: -mins[p])[:8]
        players = [{"player_id": p, "player": names[p], "min_share": round(mins[p] / team_min, 4),
                    "mpg": round(mins[p] / len(recent), 1), "status": status.get((team, p), "")} for p in top]
        share = lambda sts: round(sum(x["min_share"] for x in players if x["status"] in sts), 4)
        top8 = round(sum(x["min_share"] for x in players), 4)
        tid = next((k for k, t in teams.items() if t.get("tricode") == team), None)
        out.append({"team": team, "games": len(recent), "top8_share": top8, "out_share": share(("Out",)),
                    "doubtful_share": share(("Doubtful",)), "questionable_share": share(("Questionable",)),
                    "available_share_of_top8": round((top8 - share(("Out",)) - share(("Doubtful",))) / top8, 4) if top8 else None,
                    "players": players, "source_url": team_url(teams, tid)})
    out.sort(key=lambda r: r["available_share_of_top8"] if r["available_share_of_top8"] is not None else 9)
    return out


def official_comparison(tstats: list, snapshot: dict) -> list:
    """Automated re-cut vs the official advanced page (manual in-session snapshot), same games only."""
    adv = {r["tricode"]: r for r in (snapshot or {}).get("team_advanced", {}).get("rows", [])}
    url = (snapshot or {}).get("team_advanced", {}).get("source_url")
    out = []
    for r in tstats:
        o = adv.get(r["tricode"])
        if not o:
            continue
        same = o["gp"] == r["gp"]
        d = lambda mine, off: round(mine - off, 2) if same and mine is not None and off is not None else None
        out.append({"tricode": r["tricode"], "gp": r["gp"], "official_gp": o["gp"], "same_games": same,
                    "pace": r["pace"], "official_pace": o["pace"], "pace_diff": d(r["pace"], o["pace"]),
                    "ortg": r["ortg"], "official_ortg": o["off_rtg"], "ortg_diff": d(r["ortg"], o["off_rtg"]),
                    "drtg": r["drtg"], "official_drtg": o["def_rtg"], "drtg_diff": d(r["drtg"], o["def_rtg"]),
                    "efg_pct": round(100 * r["efg"], 1), "official_efg_pct": o["efg_pct"],
                    "efg_diff": d(round(100 * r["efg"], 1), o["efg_pct"]),
                    "oreb_pct": round(100 * r["oreb_pct"], 1), "official_oreb_pct": o["oreb_pct"],
                    "oreb_diff": d(round(100 * r["oreb_pct"], 1), o["oreb_pct"]),
                    "poss": round(r["poss_pg"] * r["gp"]), "official_poss": o["poss"],
                    "poss_diff_pct": round(100 * (r["poss_pg"] * r["gp"] - o["poss"]) / o["poss"], 2) if same else None,
                    "source_url": url, "retrieved_at": (snapshot or {}).get("team_advanced", {}).get("retrieved_at_approx")})
    return out
