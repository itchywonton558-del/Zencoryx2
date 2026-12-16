"""Render the nbaref static pages from nbaref/data (no external scripts, fonts or styles)."""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPO_BLOB = "https://github.com/itchywonton558-del/Zencoryx2/blob/main/nbaref/"
GAME_URL = "https://www.nba.com/game/{gid}"
NBA_GAMES = "https://www.nba.com/games"
PAGES = [("index.html", "Overview"), ("results.html", "Results"), ("standings.html", "Standings"),
         ("teamstats.html", "Team inputs"), ("situational.html", "Rest & travel"), ("gameflow.html", "Game flow"),
         ("props.html", "Prop correlations"), ("rotation.html", "Rotation availability"),
         ("gamelogs.html", "Injury report"), ("sources.html", "Sources & flags")]


def e(v) -> str:
    return "" if v is None else html.escape(str(v))


def link(url: str, text: str = "source") -> str:
    return f'<a href="{e(url)}" rel="noopener">{e(text)}</a>'


def num(v, fmt="{:.1f}") -> str:
    if v is None:
        return ""
    try:
        return fmt.format(v)
    except (ValueError, TypeError):
        return e(v)


def pct(v) -> str:
    return "" if v is None else f"{100 * v:.1f}%"


def table(headers: list, rows: list, cls: str = "") -> str:
    th = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    if not rows:
        return '<p class="empty">No rows passed verification for this table yet.</p>'
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def load(name, default=None):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def page(fname: str, title: str, body: str, status: dict) -> None:
    nav = " ".join(f'<a href="{f}"{" class=on" if f == fname else ""}>{e(t)}</a>' for f, t in PAGES)
    inj = (status or {}).get("injury") or {}
    failed = str(status.get("result", "")).startswith("FAILED")
    banner = ((f'<b>Latest refresh FAILED CLOSED at {e(status.get("started_at"))} UTC</b> (tables below are from the last successful '
               f'build {e(status.get("last_successful_build"))} UTC) · ') if failed else "") + (
              f'Last rebuilt with new official data {e(status.get("built_at"))} UTC · official team pages retrieved '
              f'{e((status.get("team_pages_retrieved") or ["", ""])[0])} – {e((status.get("team_pages_retrieved") or ["", ""])[-1])} UTC · '
              f'latest official injury report revision <b>{e(inj.get("revision_et") or "not retrieved")}</b>, retrieved '
              f'{e(inj.get("pdf_retrieved_at") or "—")} UTC')
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} · NBA reference data</title><link rel="stylesheet" href="nbaref.css"></head>
<body><header><div class="brand"><a href="../index.html">NBA Decision Lab</a> / <a href="index.html">Reference data</a></div>
<nav>{nav}</nav><p class="banner">{banner}</p></header>
<main><h1>{e(title)}</h1>{body}</main>
<footer>Official sources only; every row links to the page it came from. Blank = not confirmed from an official source (see
<a href="sources.html">Sources &amp; flags</a>). Projection-only reference data; this section never places or sizes bets.</footer>
</body></html>
"""
    (ROOT / fname).write_text(doc, encoding="utf-8")


def render() -> None:
    status = load("status.json", {}) or {}
    res = load("results.json", {"verified": [], "unverified": []})
    teams = load("teams.json", {}) or {}
    flags = load("flags.json", []) or []
    hca = load("home_court.json", {}) or {}
    flow = load("game_flow.json", {}) or {}
    stand = load("standings.json", []) or []
    tstats = load("team_stats.json", []) or []
    sit = load("situational.json", {}) or {}
    venues = load("venues.json", []) or []
    inj = load("injury_report.json", {}) or {}
    ww = load("with_without.json", []) or []
    corr = load("prop_correlations.json", {}) or {}
    luck = load("luck.json", []) or []
    wf = load("totals_walkforward.json", {}) or {}
    proj = load("projections_inputs.json", {}) or {}
    rot = load("rotation.json", []) or []
    cmp_rows = load("official_comparison.json", []) or []
    c = status.get("counts", {})

    # ---------- overview ----------
    gates = table(["Gate", "Pass", "Detail", "Source"],
                  [[e(g["gate"]), "yes" if g["pass"] else "<b>NO</b>", e(g.get("detail")), link(NBA_GAMES)] for g in status.get("gates", [])])
    ds = [["Results (one row per verified final, quarter scores)", e(c.get("verified_finals")), '<a href="results.html">open</a>', link(NBA_GAMES, "nba.com/games")],
          ["Standings check (official W-L vs verified finals)", e(len(stand)), '<a href="standings.html">open</a>', link("https://www.nba.com/standings", "nba.com/standings")],
          ["Team model inputs (pace, ratings, four factors)", e(len(tstats)), '<a href="teamstats.html">open</a>', link("https://www.nba.com/stats/teams/traditional", "nba.com/stats")],
          ["Rest / back-to-back / 3-in-4 / travel (next 7 days)", e(len(sit.get("upcoming", []))), '<a href="situational.html">open</a>', link("https://www.nba.com/schedule", "nba.com/schedule")],
          ["Game-flow analysis", e(flow.get("games")), '<a href="gameflow.html">open</a>', link(NBA_GAMES, "nba.com/games")],
          ["Player-prop correlations", e(len(corr.get("teammate_pairs", []))), '<a href="props.html">open</a>', link("https://www.nba.com/stats/players/boxscores", "nba.com/stats")],
          ["Luck z-scores and walk-forward test of total = possessions × PPP", e(len(luck)), '<a href="teamstats.html">open</a>', link(NBA_GAMES, "nba.com box scores")],
          ["Rotation availability (top-8 minutes vs latest injury report)", e(len(rot)), '<a href="rotation.html">open</a>', link(inj.get("latest_url") or "https://www.nba.com/players/injury-report", "official report")],
          ["Injury report: latest rows, status changes, stored revisions", e(len(inj.get("rows", []))), '<a href="gamelogs.html">open</a>', link(inj.get("latest_url") or "https://www.nba.com/players/injury-report", "official report")],
          ["Raw player game logs (CSV, all players)", e(c.get("player_game_rows")), link(REPO_BLOB + "data/player_logs.csv", "CSV"), link(NBA_GAMES, "nba.com box scores")]]
    hca_rows = [["Home win rate, regular season, neutral sites excluded", e(hca.get("games")), pct(hca.get("home_win_rate")),
                 f"{pct(hca.get('ci95_low'))} – {pct(hca.get('ci95_high'))}", num(hca.get("mean_home_margin"), "{:+.2f}"), link(NBA_GAMES)]]
    body = f"""
<section class="cards"><div><b>{e(c.get('verified_finals', 0))}</b><span>verified finals</span></div>
<div><b>{e(c.get('unverified_finals', 0))}</b><span>finals withheld (unverified)</span></div>
<div><b>{pct(hca.get('home_win_rate'))}</b><span>measured home win rate</span></div>
<div><b>{e(c.get('flags', 0))}</b><span>flags for review</span></div></section>
<h2>Data sets</h2>{table(["Data set", "Rows", "Page", "Official source"], ds)}
<h2>Measured home-court advantage</h2>{table(["Measure", "Games", "Rate", "95% CI", "Mean home margin", "Source"], hca_rows)}
<p class="note">Use this measured rate (with its interval) to pin home-court advantage; neutral-site games are excluded.</p>
<h2>Freshness and provenance gates</h2>{gates}
<p class="note">If any official team page fails to load, the build fails closed: no table is rebuilt and the previous
verified tables stay up. Results are published only when the schedule, box score and quarter sums agree.</p>"""
    page("index.html", "NBA official reference data", body, status)

    # ---------- results ----------
    def qcols(p):
        p = p or []
        return [e(x) for x in p[:4]] + [e("+".join(str(x) for x in p[4:]) if len(p) > 4 else "")]
    rows = []
    for r in reversed(res.get("verified", [])):
        rows.append([e(r["date_et"]), f"{e(r['away'])} @ {e(r['home'])}", f"{e(r['away_score'])}–{e(r['home_score'])}",
                     *qcols(r.get("away_periods")), *qcols(r.get("home_periods")),
                     e(r["season_type"] if not r["label"] else f"{r['label']} {r['sub_label']}".strip()),
                     e(f"{r['arena_city']}, {r['arena_state']}") + (" (neutral)" if r["is_neutral"] else ""),
                     link(r["box_url"], "box score")])
    unv = [[e(r["date_et"]), f"{e(r['away'])} @ {e(r['home'])}", e("; ".join(r.get("problems", []))), link(r["box_url"], "box score")]
           for r in res.get("unverified", [])]
    body = f"""<p>One row per game. A row appears only after the official schedules of both teams, the official box score and the
quarter sums agree. Away team listed first.</p>
{table(["Date (ET)", "Game", "Final", "Away Q1", "Q2", "Q3", "Q4", "OT", "Home Q1", "Q2", "Q3", "Q4", "OT", "Type", "Venue", "Official source"], rows, "dense")}
<h2>Withheld finals (failed verification)</h2>{table(["Date (ET)", "Game", "Problem", "Official source"], unv)}"""
    page("results.html", "Verified results", body, status)

    # ---------- standings ----------
    parts = []
    for conf in ("East", "West"):
        rr = [[e(r["official_conf_rank"]), e(r["team"]), f"{e(r['official_w'])}-{e(r['official_l'])}", num(r["official_pct"], "{:.3f}"),
               f"{e(r['derived_w'])}-{e(r['derived_l'])}", e(r["check"]) if r["check"] != "mismatch" else "<b>MISMATCH</b>", e(r["home"]), e(r["road"]),
               e(r["neutral"]), e(r["last10"]), e(r["streak"]), link(r["source_url"], "team page")]
              for r in stand if r["conference"] == conf]
        parts.append(f"<h2>{conf}ern Conference</h2>" + table(
            ["Rank", "Team", "W-L (official)", "PCT", "W-L from verified finals", "Check", "Home", "Road", "Neutral", "Last 10", "Streak", "Official source"], rr))
    page("standings.html", "Standings check", "<p>Official record and conference rank from each team's nba.com page, recomputed from verified "
         "finals (regular season only; the NBA Cup championship game does not count).</p>" + "".join(parts), status)

    # ---------- team inputs ----------
    mi = [[e(r["tricode"]), e(r["gp"]), num(r["pace"]), num(r["poss_pg"]), num(r["ortg"]), num(r["drtg"]), num(r["net"], "{:+.1f}"),
           pct(r["efg"]), pct(r["tov_pct"]), pct(r["oreb_pct"]), num(r["ftr"], "{:.3f}"), pct(r["opp_efg"]), pct(r["opp_tov_pct"]),
           pct(r["dreb_pct"]), num(r["opp_ftr"], "{:.3f}"), link(r["source_url"], "team page")] for r in tstats]
    tr = [[e(r["tricode"]), f"{e(r['w'])}-{e(r['l'])}", num(r["pts"]), num(r["official_pts_pg"]), num(r["opp_pts"]), num(r["official_opp_pts_pg"]),
           num(r["reb"]), num(r["official_reb_pg"]), num(r["ast"]), num(r["official_ast_pg"]), pct(r["fg_pct"]), pct(r["fg3_pct"]),
           pct(r["ft_pct"]), num(r["tov"]), e(r["official_check"]), link(r["source_url"], "team page")] for r in tstats]
    body = f"""<p>Re-cut from the official box score of every verified regular-season final. Possessions use the box-score estimate
FGA − OREB + TOV + 0.44·FTA averaged over both teams (official nba.com possessions come from play-by-play, so small
differences are expected). Pace = 48 × possessions ÷ (team minutes ÷ 5). Ratings are per 100 possessions.
For a totals model: expected possessions × (points per possession of each team).</p>
<h2>Model inputs</h2>{table(["Team", "GP", "Pace", "Poss/G", "ORtg", "DRtg", "Net", "eFG%", "TOV%", "OREB%", "FTr", "Opp eFG%", "Opp TOV%", "DREB%", "Opp FTr", "Official source"], mi, "dense")}
<h2>Traditional and opponent per game, with official cross-check</h2>
<p class="note">"Official" columns are the per-game values printed on each team's nba.com page; any difference above rounding is flagged.</p>
{table(["Team", "W-L", "PTS", "PTS official", "OPP PTS", "OPP official", "REB", "REB official", "AST", "AST official", "FG%", "3P%", "FT%", "TOV", "Check", "Official source"], tr, "dense")}"""
    lk = [[e(r["tricode"]), f"{e(r['w'])}-{e(r['l'])}", num(r["pf_pg"]), num(r["pa_pg"]), num(r["margin_pg"], "{:+.2f}"),
           pct(r["pyth_win_pct"]), num(r["expected_w"]), num(r["luck_wins"], "{:+.1f}"), num(r["luck_z"], "{:+.2f}"),
           e(r["noise_band"]) if r["noise_band"] != "OUTSIDE" else "<b>OUTSIDE</b>", e(r["close_record"]), link(r["source_url"], "team page")]
          for r in luck]
    t_, m_, w_ = wf.get("total") or {}, wf.get("margin") or {}, wf.get("win_prob") or {}
    wft = [["Game total", e(t_.get("n")), num(t_.get("mae_model"), "{:.2f}"), num(t_.get("mae_baseline_league_avg"), "{:.2f}"),
            f"bias (actual − model) {num(t_.get('bias_model'), '{:+.2f}')}; MAE vs regulation-only total {num(t_.get('mae_model_vs_regulation'), '{:.2f}')}", link(NBA_GAMES)],
           ["Home margin", e(m_.get("n")), num(m_.get("mae_model"), "{:.2f}"), "", "", link(NBA_GAMES)],
           ["Home win probability (log-loss)", e(w_.get("n")), num(w_.get("log_loss_model"), "{:.4f}"), num(w_.get("log_loss_baseline_home_rate"), "{:.4f}"),
            f"Brier {num(w_.get('brier_model'), '{:.4f}')} vs {num(w_.get('brier_baseline'), '{:.4f}')}; accuracy {pct(w_.get('accuracy_model'))} "
            f"(95% CI {pct((w_.get('accuracy_ci95') or [None, None])[0])} – {pct((w_.get('accuracy_ci95') or [None, None])[1])})", link(NBA_GAMES)]]
    pj = [[e(g["date_et"]), f"{e(g['away'])} @ {e(g['home'])}", num(g["poss"]), num(g["ppp_away"], "{:.3f}"), num(g["ppp_home"], "{:.3f}"),
           num(g["total"]), num(g["home_margin"], "{:+.1f}"), num(g["hca_used"], "{:+.2f}"), link(GAME_URL.format(gid=g["game_id"]), "game page")]
          for g in proj.get("games", [])]
    import statistics as _st
    same = [r for r in cmp_rows if r["same_games"]]
    avg = lambda k: num(_st.fmean(r[k] for r in same), "{:+.2f}") if same else ""
    cm = [[e(r["tricode"]), f"{e(r['gp'])} / {e(r['official_gp'])}", num(r["pace"]), num(r["official_pace"], "{:.2f}"), num(r["pace_diff"], "{:+.2f}"),
           num(r["ortg"]), num(r["official_ortg"]), num(r["ortg_diff"], "{:+.2f}"), num(r["drtg"]), num(r["official_drtg"]), num(r["drtg_diff"], "{:+.2f}"),
           num(r["efg_pct"]), num(r["official_efg_pct"]), num(r["efg_diff"], "{:+.1f}"), num(r["oreb_pct"]), num(r["official_oreb_pct"]),
           num(r["oreb_diff"], "{:+.1f}"), num(r["poss_diff_pct"], "{:+.2f}%"), link(r["source_url"], "official advanced")] for r in cmp_rows]
    body += f"""<h2>Line-by-line check against the official advanced page</h2>
<p class="note">Official values transcribed from {link(cmp_rows[0]["source_url"] if cmp_rows else "https://www.nba.com/stats/teams/advanced", "nba.com/stats/teams/advanced")}
at about {e(cmp_rows[0]["retrieved_at"] if cmp_rows else "")} UTC (that page is client-rendered from stats.nba.com, which the scheduled job cannot reach, so it is a
manual snapshot; rows with a different games count are not compared). Mean differences on matching rows: pace {avg("pace_diff")}, ORtg {avg("ortg_diff")},
DRtg {avg("drtg_diff")}, eFG% {avg("efg_diff")}, OREB% {avg("oreb_diff")}, possessions {avg("poss_diff_pct")}%. eFG% matches exactly (same box-score
inputs). The box-score possession estimate runs about 1% above the official play-by-play count, so pace reads high and ratings read low by
a similar amount; OREB% reads about 4–5 points low because the box-score payload has no team (non-player) rebounds. Use relative
values across teams, or apply these measured offsets.</p>
{table(["Team", "GP ours / official", "Pace", "Official", "Δ", "ORtg", "Official", "Δ", "DRtg", "Official", "Δ", "eFG%", "Official", "Δ", "OREB%", "Official", "Δ", "Poss Δ", "Official source"], cm, "dense")}
<h2>Luck check (per-team z-score)</h2>
<p class="note">Expected wins from points scored/allowed (Pythagorean, exponent {e(13.91)}); z = (wins − expected) ÷ binomial SD.
Strategies should not lean on teams OUTSIDE the 95% noise band (|z| &gt; 1.96). Close games = final margin ≤ 3 or overtime.</p>
{table(["Team", "W-L", "PF/G", "PA/G", "Margin/G", "Expected win%", "Expected W", "Luck (W)", "Luck z", "Noise band", "Close games W-L", "Official source"], lk, "dense")}
<h2>Walk-forward test: total = possessions × points per possession</h2>
<p class="note">Each game is predicted only from verified games played before it (both teams ≥ {e(wf.get('min_prior_games_each_team'))} games).
Expected possessions = pace(home) × pace(away) ÷ league pace; PPP = team ORtg × opponent DRtg ÷ league PPP; margin adds the
measured home edge to date. Win probability is normal in the margin with SD of earlier residuals. Baselines: league-average
total to date; measured home win rate to date. A model that cannot beat these baselines out of sample should not be used.</p>
{table(["Target", "n", "Model", "Baseline", "Notes", "Source"], wft)}
<h2>Projection inputs for scheduled games (next 7 days)</h2>
<p class="note">Same formula applied to all verified finals to date. Projection surface only: not a bet signal, no market prices used.</p>
{table(["Date (ET)", "Game", "Exp. possessions", "PPP away", "PPP home", "Total (poss × PPP)", "Home margin", "Home edge used", "Official source"], pj, "dense")}"""
    page("teamstats.html", "Team statistics and model inputs", body, status)

    # ---------- situational ----------
    up = [[e(r["date_et"]), e(r["team"]), e(r["opponent"]), e(r["venue"]), e(r["rest_days"]),
           "yes" if r["back_to_back"] else ("" if r["back_to_back"] is None else "no"),
           "yes" if r["three_in_four"] else "no", "yes" if r["four_in_six"] else "no",
           e(f"{r['prev_city'] or ''} → {r['arena_city'] or ''}"), num(r["travel_miles"], "{:,.0f}"), e(r["games_last_7_days"]),
           link(GAME_URL.format(gid=r["game_id"]), "game page")] for r in sit.get("upcoming", [])]
    ft = [[e(f["team"]), e(f["games"]), e(f["b2b"]), e(f["three_in_four"]), e(f["four_in_six"]), num(f["travel_miles"], "{:,.0f}"),
           e(f["travel_legs_blank"]), link(next((analysis_team_url(t) for t in teams.values() if t.get("tricode") == f["team"]), NBA_GAMES), "team page")]
          for f in sit.get("fatigue_to_date", [])]
    vt = [[e(v["arena_city"]), e(v["arena_state"]), e(v["name"]), e(v.get("geoid")), num(v["lat"], "{:.6f}"), num(v["lon"], "{:.6f}"),
           e(v["source"]), link(v["source_url"], "official gazetteer")] for v in venues]
    body = f"""<p>Computed from the official schedule on each team's nba.com page (preseason and All-Star games excluded). Rest days =
full days off between games (ET dates); back-to-back = 0 rest days; 3-in-4 / 4-in-6 = this game is the 3rd (4th) within 4 (6) calendar
days. Travel = great-circle miles between consecutive venue cities.</p>
<h2>Upcoming games (next 7 days from {e(sit.get('as_of_et'))} ET)</h2>
{table(["Date (ET)", "Team", "Opp", "Venue", "Rest days", "B2B", "3-in-4", "4-in-6", "Previous → this city", "Travel mi", "Games last 7d", "Official source"], up, "dense")}
<h2>Fatigue to date (completed games)</h2>
{table(["Team", "Games", "Back-to-backs", "3-in-4", "4-in-6", "Travel miles", "Legs with blank distance", "Official source"], ft)}
<h2>Venue coordinate table</h2>
<p class="note">City internal points from official government gazetteers, matched exactly on the venue city/state in the official
schedule (city-level, not arena rooftops). Venues without an exact official match are left blank and listed on Sources &amp; flags.</p>
{table(["Venue city", "State/prov.", "Gazetteer name", "GEOID / id", "Lat", "Lon", "Gazetteer", "Official source"], vt)}"""
    page("situational.html", "Rest, back-to-backs and travel", body, status)

    # ---------- game flow ----------
    lc = [[e(x["checkpoint"]), e(x["games_with_leader"]), e(x["leader_won"]), pct(x["leader_win_rate"]),
           f"{pct(x['ci95_low'])} – {pct(x['ci95_high'])}", e(x["tied"]), link(NBA_GAMES)] for x in flow.get("leader_conversion", [])]
    cb = [[e(f"≥ {x['halftime_deficit_at_least']}"), e(x["games"]), e(x["trailing_team_won"]), pct(x["rate"]), link(NBA_GAMES)]
          for x in flow.get("halftime_comebacks", [])]
    qm = [[e(x["quarter"]), num(x["home"], "{:.2f}"), num(x["away"], "{:.2f}"), num(x["home"] - x["away"], "{:+.2f}"), link(NBA_GAMES)]
          for x in flow.get("quarter_means", [])]
    cr = [[e(x["pair"]), e(x["n"]), num(x["rho"], "{:+.3f}"), f"{num(x['ci95_low'], '{:+.3f}')} – {num(x['ci95_high'], '{:+.3f}')}", link(NBA_GAMES)]
          for x in flow.get("correlations", [])]
    mb = [[e(k), e(v), pct(v / flow["games"]) if flow.get("games") else "", link(NBA_GAMES)] for k, v in (flow.get("margin_buckets") or {}).items()]
    tm = [[e(r["tricode"]), e(r["gp"]), num(r["q1_margin"], "{:+.2f}"), num(r["q2_margin"], "{:+.2f}"), num(r["q3_margin"], "{:+.2f}"),
           num(r["q4_margin"], "{:+.2f}"), num(r["h1_margin"], "{:+.2f}"), num(r["h2_margin"], "{:+.2f}"), e(r["when_leading_at_half"]),
           e(r["when_trailing_at_half"]), e(r["within_5_entering_q4"]), link(r["source_url"], "team page")] for r in flow.get("teams", [])]
    body = f"""<p>From quarter scores of {e(flow.get('games'))} verified regular-season finals ({e(flow.get('overtime_games'))} went to overtime;
mean total {e(flow.get('mean_total'))}, SD {e(flow.get('sd_total'))}; mean absolute margin {e(flow.get('mean_abs_margin'))}).</p>
<h2>How often the leader wins</h2>{table(["Checkpoint", "Games with a leader", "Leader won", "Rate", "95% CI", "Tied", "Source"], lc)}
<h2>Halftime comebacks</h2>{table(["Halftime deficit", "Games", "Trailing team won", "Rate", "Source"], cb)}
<h2>Final-margin distribution</h2>{table(["Margin", "Games", "Share", "Source"], mb)}
<h2>Average points by quarter</h2>{table(["Quarter", "Home", "Away", "Home edge", "Source"], qm)}
<h2>Game-level correlations</h2>{table(["Pair", "n", "rho", "95% CI", "Source"], cr)}
<h2>Team quarter profile</h2><p class="note">Average margin by quarter; sorted by 2nd-half minus 1st-half margin.</p>
{table(["Team", "GP", "Q1", "Q2", "Q3", "Q4", "1st half", "2nd half", "Led at half (W-L)", "Trailed at half (W-L)", "Within 5 after Q3 (W-L)", "Official source"], tm, "dense")}"""
    page("gameflow.html", "Game-flow analysis", body, status)

    # ---------- props ----------
    el = corr.get("eligibility", {})
    pl = [[e(x["pair"]), e(x["n"]), e(x["groups"]), num(x["rho"], "{:+.3f}"), f"{num(x['ci95_low'], '{:+.3f}')} – {num(x['ci95_high'], '{:+.3f}')}",
           link("https://www.nba.com/stats/players/boxscores")] for x in corr.get("pooled", [])]
    tp = [[e(x["team"]), e(x["pair"]), e(x["n"]), num(x["rho"], "{:+.3f}"), f"{num(x['ci95_low'], '{:+.3f}')} – {num(x['ci95_high'], '{:+.3f}')}",
           "low n" if x["low_n"] else "", link(x["source_url"], "team page")] for x in corr.get("teammate_pairs", [])]
    body = f"""<p>Measured from official box scores (regular season). Eligible players: at least {e(el.get('min_games'))} games and
{e(el.get('min_mpg'))} minutes per game ({e(el.get('players'))} players). Pooled rows z-score each player's games first, so they measure
same-game co-movement, not differences between players. Use the measured rho (not independence) when pricing a combo; with
~25 games per player most single-pair intervals are wide.</p>
<h2>Pooled same-game correlations</h2>{table(["Pair", "Player-games", "Players / pairs", "rho", "95% CI", "Source"], pl)}
<h2>Teammate scoring correlations (top-5 minutes per team)</h2>
{table(["Team", "Pair", "Games both played", "rho", "95% CI", "Note", "Official source"], tp, "dense")}"""
    page("props.html", "Player-prop correlations", body, status)

    # ---------- rotation availability ----------
    rr = [[e(r["team"]), e(r["games"]), pct(r["top8_share"]), pct(r["out_share"]), pct(r["doubtful_share"]), pct(r["questionable_share"]),
           pct(r["available_share_of_top8"]), e(", ".join(f"{p['player']} ({p['status']})" for p in r["players"] if p["status"])),
           link(r["source_url"], "team page")] for r in rot]
    pr = [[e(r["team"]), e(p["player"]), pct(p["min_share"]), num(p["mpg"]), e(p["status"] or "not listed"),
           link(r["source_url"], "team page")] for r in rot for p in r["players"]]
    body = f"""<p>Top-8 players by minutes over each team's last {e(rot[0]['games'] if rot else 10)} verified games, as a share of team minutes,
joined by official player id to the latest official injury report (revision {e(inj.get('revision_et') or 'not retrieved')}). Available share =
top-8 minutes not held by players listed Out or Doubtful. Teams are sorted from least to most available.</p>
<h2>Rotation availability by team</h2>{table(["Team", "Games", "Top-8 share", "Out", "Doubtful", "Questionable", "Available share of top-8", "Listed players", "Official source"], rr, "dense")}
<h2>Top-8 detail</h2>{table(["Team", "Player", "Share of team minutes", "MPG", "Latest report status", "Official source"], pr, "dense")}"""
    page("rotation.html", "Rotation availability", body, status)

    # ---------- injury-report players ----------
    logs_by_pid = {}
    try:
        import csv
        with open(DATA / "player_logs.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                logs_by_pid.setdefault(r["player_id"], []).append(r)
    except OSError:
        pass
    pdf = inj.get("latest_url") or "https://www.nba.com/players/injury-report"
    ir = [[e(f"{r.get('game_date') or ''} {r.get('matchup') or ''}"), e(r["team"]),
           e(f"{r['first']} {r['last']}" if r.get("last") else "—"), e(r["status"]), e(r["reason"]),
           e(r["player_id"] or ("unmatched" if r.get("last") else "")), link(pdf, "official PDF")] for r in inj.get("rows", [])]
    dif = [[e(d["from_revision"]), e(d["to_revision"]), e(d["team"]), e(d["player"]), e(d["from"]), e(d["to"]), e(d.get("reason")),
            link(d["url"], "official PDF")] for d in reversed(inj.get("diffs", []))]
    revs = [[e(r["revision_et"]), e(r["retrieved_at"]), e(r["rows"]), "yes" if r["parsed"] else "no", f"<code>{e((r['sha256'] or '')[:16])}</code>",
             link(r["url"], "official PDF")] for r in reversed(inj.get("revisions", []))]
    gl = []
    for r in inj.get("rows", []):
        if not r.get("player_id"):
            continue
        for g in (logs_by_pid.get(str(r["player_id"])) or [])[-5:]:
            gl.append([e(f"{r['first']} {r['last']}"), e(g["team"]), e(g["date_et"]), e(("vs " if g["home_away"] == "home" else "@ ") + g["opponent"]),
                       num(float(g["min"]) if g["min"] else None), e(g["pts"]), e(g["reb"]), e(g["ast"]), e(g["comment"]),
                       link(g["box_url"], "box score")])
    wwr = [[e(x["team"]), e(x["absent_player"]), e(x["teammate"]), e(x["games_with"]), e(x["games_without"]), num(x["min_with"]),
            num(x["min_without"]), num(x["min_delta"], "{:+.1f}"), num(x["pts_with"]), num(x["pts_without"]), "low n" if x["low_n"] else "",
            link(x["source_url"], "team page")] for x in ww]
    body = f"""<p class="banner2">Official report revision <b>{e(inj.get('revision_et') or 'not retrieved')}</b> ·
retrieved {e(inj.get('pdf_retrieved_at') or '—')} UTC · index lastUpdated {e(inj.get('index_last_updated') or '—')} ·
{link(pdf, 'official PDF')} · PDF SHA-256 <code>{e((inj.get('pdf_sha256') or '')[:16])}…</code></p>
<h2>Players on the latest official report</h2>{table(["Game", "Team", "Player", "Status", "Reason (as printed)", "nba.com player id", "Official source"], ir)}
<h2>Status changes between consecutive official reports</h2>{table(["From revision", "To revision", "Team", "Player", "From", "To", "Reason", "Official source"], dif, "dense")}
<h2>Stored report revisions</h2>{table(["Revision (ET)", "Retrieved (UTC)", "Rows", "Parsed", "SHA-256", "Official source"], revs)}
<h2>Recent game logs (last 5 listed games)</h2>{table(["Player", "Team", "Date (ET)", "Opp", "MIN", "PTS", "REB", "AST", "Note", "Official source"], gl, "dense")}
<h2>Rotation impact: teammates with vs without the player</h2>
<p class="note">For players listed Out / Doubtful / Questionable: teammates' average minutes and points in games the player played vs
games he was inactive or did not play (regular season). Few "without" games make these noisy; they are descriptive, not a forecast.</p>
{table(["Team", "Absent player", "Teammate", "G with", "G without", "MIN with", "MIN without", "Δ MIN", "PTS with", "PTS without", "Note", "Official source"], wwr, "dense")}"""
    page("gamelogs.html", "Injury-report players: logs and rotation impact", body, status)

    # ---------- sources ----------
    src = [["Team pages (schedule, record, rank, roster, per-game PTS/REB/AST/OPP PTS)", link("https://www.nba.com/team/1610612738/celtics", "nba.com/team/<id>/<slug>")],
           ["Box scores (quarter scores, team totals, player lines, inactives)", link("https://www.nba.com/game/0022600366/box-score", "nba.com/game/<id>/box-score")],
           ["Official injury report index and PDFs", link("https://www.nba.com/players/injury-report", "nba.com/players/injury-report")],
           ["Standings page (manual cross-check)", link("https://www.nba.com/standings", "nba.com/standings")],
           ["Team stats pages (manual cross-check: traditional / opponent / advanced)", link("https://www.nba.com/stats/teams/traditional", "nba.com/stats/teams")],
           ["U.S. Census Bureau Gazetteer files (venue city coordinates)", link("https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html", "census.gov")],
           ["Natural Resources Canada geographical names (Toronto)", link("https://natural-resources.canada.ca/earth-sciences/geography/download-geographical-names-data/9245", "nrcan.gc.ca")],
           ["Actions egress evidence (why stats.nba.com / cdn.nba.com are not used)", link(REPO_BLOB + "evidence/egress/ubuntu-latest-hosts.jsonl", "probe results")]]
    fl = [[e(f.get("area")), e(f.get("item")), e(f.get("issue")), link(f.get("source_url") or NBA_GAMES)] for f in flags]
    body = f"""<h2>Source register</h2>{table(["What", "Official source"], src)}
<h2>Flagged for review ({len(flags)})</h2>{table(["Area", "Item", "Issue", "Source"], fl, "dense")}
<h2>Method notes and limits</h2><ul>
<li>All numbers come from nba.com server-rendered pages read by a scheduled GitHub Actions job; the raw HTML is not stored, but every fetch's
URL, HTTP status, retrieval time and SHA-256 are in <a href="{REPO_BLOB}data/manifest.json">data/manifest.json</a>.</li>
<li>stats.nba.com times out and cdn.nba.com returns 403 from GitHub-hosted runners, so official advanced-stat values (official
possessions, pace, ratings) cannot be read automatically; the re-cut uses box-score possession estimates and is checked against
the official per-game values that the team pages do print.</li>
<li>Venue coordinates are city-level internal points from official gazetteers, not arena rooftops.</li>
<li>Injury-report rows are parsed from the PDF text; names are matched to official player ids by team + exact normalized name. Unmatched
names are flagged and never guessed.</li></ul>"""
    page("sources.html", "Sources, flags and limits", body, status)


def analysis_team_url(t: dict) -> str:
    return f"https://www.nba.com/team/{t.get('team_id')}/{t.get('slug')}"


if __name__ == "__main__":
    render()
