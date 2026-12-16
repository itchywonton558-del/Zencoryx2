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
    rec = defaultdict(lambda: {"w": 0, "l": 0, "hw": 0, "hl": 0, "rw": 0, "rl": 0, "nw": 0, "nl": 0, "seq": []})
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        home_won = r["home_score"] > r["away_score"]
        for side, won in (("home", home_won), ("away", not home_won)):
            t = rec[r[f"{side}_id"]]
            t["w" if won else "l"] += 1
            k = "n" if r["is_neutral"] else ("h" if side == "home" else "r")
            t[k + ("w" if won else "l")] += 1
            t["seq"].append(won)
    rows, flags = [], []
    for tid, t in teams.items():
        d = rec[tid]
        last10 = d["seq"][-10:]
        streak = ""
        if d["seq"]:
            last = d["seq"][-1]
            n = 0
            for x in reversed(d["seq"]):
                if x != last:
                    break
                n += 1
            streak = f"{'W' if last else 'L'} {n}"
        row = {"team_id": tid, "tricode": t["tricode"], "team": f"{t['city']} {t['name']}",
               "conference": t["conference"], "division": t["division"],
               "official_w": t["w"], "official_l": t["l"], "official_pct": t["pct"],
               "official_conf_rank": t["conf_rank"], "official_div_rank": t["div_rank"],
               "derived_w": d["w"], "derived_l": d["l"], "home": f"{d['hw']}-{d['hl']}", "road": f"{d['rw']}-{d['rl']}",
               "neutral": f"{d['nw']}-{d['nl']}", "last10": f"{sum(last10)}-{len(last10) - sum(last10)}",
               "streak": streak, "source_url": team_url(teams, tid)}
        row["match"] = (row["official_w"], row["official_l"]) == (d["w"], d["l"])
        if not row["match"]:
            flags.append({"area": "standings", "item": row["tricode"],
                          "issue": f"official team page W-L {t['w']}-{t['l']} vs W-L from verified finals {d['w']}-{d['l']}",
                          "source_url": row["source_url"]})
        rows.append(row)
    rows.sort(key=lambda r: (r["conference"] or "", r["official_conf_rank"] or 99))
    return rows, flags


# ---------- team statistics re-cut ----------
def _poss(s: dict) -> float:
    return s["fga"] - s["oreb"] + s["tov"] + 0.44 * s["fta"]


def team_stats(verified: list, boxes: dict, teams: dict) -> tuple[list, list]:
    agg = defaultdict(lambda: defaultdict(float))
    for r in verified:
        if r["game_id"][:3] not in COUNTS_FOR_STANDINGS:
            continue
        b = boxes[r["game_id"]]
        for side, opp in (("home", "away"), ("away", "home")):
            s, o = b[side]["stats"], b[opp]["stats"]
            if any(s.get(k) is None for k in ("fga", "oreb", "tov", "fta", "pts")):
                continue
            a = agg[b[side]["team_id"]]
            a["gp"] += 1
            a["w"] += 1 if s["pts"] > o["pts"] else 0
            a["min"] += s.get("min") or 0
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
        checks = []
        for mine, off in (("pts", "official_pts_pg"), ("reb", "official_reb_pg"), ("ast", "official_ast_pg"),
                          ("opp_pts", "official_opp_pts_pg")):
            if row[off] is None:
                checks.append(f"{off}: official value missing")
            elif abs(row[mine] - row[off]) > 0.051:
                checks.append(f"{mine} {row[mine]} vs official {row[off]}")
        row["official_check"] = "match" if not checks else "; ".join(checks)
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


def with_without(logs: list, focus: list, teams: dict, top_n: int = 8) -> list:
    """For each focus player (player_id, team): teammates' MIN/PTS in games the player played vs missed."""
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
