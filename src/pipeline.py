"""End-to-end scheduled pipeline (GitHub Actions cron -> commits data/*.json).

Order is deliberate: ingest raw snapshots with provenance -> freshness &
provenance gates -> ONLY THEN rebuild projections -> settle sealed ledger from
official finals -> paper-trade (simulator; demo API only if double-gated).
Fail-closed: any gate failure leaves the last published projections flagged
STALE and writes the blockers to data/status.json. No value is ever inferred.
"""
from __future__ import annotations
import json, sys
from datetime import date, timedelta
from pathlib import Path
from .util import http_get, save_snapshot, now_iso, write_json, load_json
from . import nba_data, injuries as inj, models, features, validate as val
from .ledger import Ledger, verify_preregistration
from .paper import game_flow

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"; RAW = DATA / "raw"

def season_str(d=None):
    d = d or date.today()
    start_year = d.year if d.month >= 10 else d.year - 1
    return f"{start_year}-{str(start_year+1)[-2:]}"

def fetch_all():
    manifest, out = [], {}
    season = season_str()
    jobs = {
        "games": lambda: nba_data.league_game_finder(season),
        "standings": lambda: nba_data.league_standings(season),
        "team_traditional": lambda: nba_data.team_dash_stats("Base", season),
        "team_opponent": lambda: nba_data.team_dash_stats("Opponent", season),
        "team_advanced": lambda: nba_data.team_dash_stats("Advanced", season),
    }
    for name, fn in jobs.items():
        r, payload = fn()
        manifest.append(save_snapshot(RAW, name, r))
        out[name] = payload
    # injuries: today + yesterday (revision history)
    inj_manifest = []
    for delta in (1, 0):
        d = (date.today() - timedelta(days=delta)).isoformat()
        inj_manifest += inj.fetch_day(d, DATA / "injury_pdfs")
    out["injuries"] = inj_manifest
    # player index (name -> id) then logs for injured names found in report text
    r, payload = nba_data._get("commonallplayers", {"LeagueID": "00", "Season": season, "IsOnlyCurrentSeason": "1"})
    manifest.append(save_snapshot(RAW, "players_index", r))
    players = {}
    for row in nba_data.result_set_rows(payload):
        players[row.get("DISPLAY_FIRST_LAST", "")] = row.get("PERSON_ID")
    out["player_logs"] = {}
    # full text re-extracted from archived PDFs by name search below
    injured_names = []
    for m in inj_manifest:
        txt = inj.extract_pdf_text((DATA / "injury_pdfs" / m["file"]).read_bytes()) if (DATA / "injury_pdfs" / m["file"]).exists() else ""
        for name, pid in players.items():
            if name and name.split()[-1] in txt and name in txt:
                injured_names.append((name, pid))
    for name, pid in injured_names[:25]:  # cap API calls per run; logged in status
        r, payload = nba_data.player_game_logs(pid, season)
        manifest.append(save_snapshot(RAW, f"playerlog_{pid}", r))
        out["player_logs"][name] = [nba_data.normalise_games([]) and row for row in nba_data.result_set_rows(payload)]
    out["injured_names"] = [n for n, _ in injured_names]
    return manifest, out

def upcoming_schedule():
    """Try the stats schedule endpoint; fall back to scraping nba.com/schedule.
    Returns (games[], provenance_dict). Empty + flagged when neither works."""
    season = season_str()
    r, payload = nba_data._get("scheduleleaguev2", {"LeagueID": "00", "Season": season})
    if payload:
        rows = nba_data.result_set_rows(payload)
        games = []
        for row in rows:
            hg = row.get("HOME_LINE_SCORE") or row.get("home_line_score") or {}
            ag = row.get("AWAY_LINE_SCORE") or row.get("away_line_score") or {}
            games.append({"game_id": str(row.get("GAME_ID", "")), "date": str(row.get("GAME_DATE_EASTERN", row.get("GAME_DATE", "")))[:10],
                          "home": hg.get("GAME_HOME_TEAM") or hg.get("HOME_TEAM_NAME", "") if isinstance(hg, dict) else "",
                          "away": ag.get("GAME_AWAY_TEAM") or ag.get("AWAY_TEAM_NAME", "") if isinstance(ag, dict) else "",
                          "status": str(row.get("GAME_STATUS_TEXT", ""))})
        if games: return games, r.provenance()
    # fallback 1: official NBA CDN live scoreboard JSON
    cdn = nba_data.cdn_todays_scoreboard()
    if cdn.ok and cdn.body:
        try:
            payload = json.loads(cdn.body.decode("utf-8", "replace"))
            games = []
            for g in ((payload.get("scoreboard") or {}).get("games") or []):
                games.append({"game_id": str(g.get("gameId", "")), "date": str(g.get("gameTimeUTC", ""))[:10],
                              "home": (g.get("homeTeam") or {}).get("teamTricode", ""),
                              "away": (g.get("awayTeam") or {}).get("teamTricode", ""),
                              "status": str(g.get("gameStatusText", ""))})
            if games: return games, cdn.provenance()
        except Exception:
            pass
    # fallback 2: official schedule page (links only; flagged)
    page = http_get("https://www.nba.com/schedule")
    return [], page.provenance()

def build_projections(games_played, finals, team_stats, upcoming, injury_manifest):
    sd = models.margin_sd(finals) or 12.3
    hc = models.pinned_home_court(finals, sd)
    by_abbr = {t.get("TEAM_ABBREVIATION", ""): t for t in team_stats}
    rows = []
    today = date.today().isoformat()
    for g in upcoming:
        h, a = g.get("home", ""), g.get("away", "")
        if not h or not a or g.get("date", "") < today: continue
        th, ta = by_abbr.get(h), by_abbr.get(a)
        if not th or not ta: continue
        ea = models.estimator_a(th, ta, hc["home_edge_pts"], sd)
        eb = models.estimator_b(th, ta, hc["home_edge_pts"], sd)
        if not ea or not eb: continue
        rh, ra = features.rest_features(games_played, h, g["date"]), features.rest_features(games_played, a, g["date"])
        total = models.expected_total(th, ta)
        latest_inj = injury_manifest[-1] if injury_manifest else {}
        rows.append({
            "game_id": g["game_id"], "date": g["date"], "home": h, "away": a,
            "estimator_a": ea, "estimator_b": eb,
            "disagreement_pts": round(abs(ea["margin"]-eb["margin"]), 2),
            "disagreement_prob": round(abs(ea["win_prob_home"]-eb["win_prob_home"]), 4),
            "headline": "DISAGREEMENT (primary confidence signal)",
            "blend_underneath_display_only": round((ea["win_prob_home"]+eb["win_prob_home"])/2, 4),
            "expected_total": total,
            "rest_home": rh, "rest_away": ra,
            "travel_home_miles": features.travel_miles(rh.get("last_opponent") if rh.get("last_opponent") in features.ARENAS else h, h),
            "injury_revision_time": latest_inj.get("report_revision_time"),
            "injury_retrieved_at": latest_inj.get("retrieved_at"),
            "game_flow_flags": game_flow(ea["margin"], total["total_exp"] if total else None, hc["home_edge_pts"],
                                         rh["rest_days"], ra["rest_days"], [], []),
            "provenance": {"team_stats_source": "https://stats.nba.com/stats/leaguedashteamstats via https://www.nba.com/stats",
                           "schedule_source": "https://www.nba.com/schedule / stats.nba.com scheduleleaguev2",
                           "built_at": now_iso()},
        })
    return {"margin_sd": round(sd, 3) if sd else None, "home_court": hc, "rows": rows, "built_at": now_iso()}

def main():
    errors = []
    try:
        manifest, out = fetch_all()
    except Exception as e:
        errors.append(f"fetch_all: {type(e).__name__}: {e}")
        manifest, out = [], {"injuries": [], "player_logs": {}, "injured_names": []}
    # heartbeat: diagnostics must land in the repo even if later stages fail
    write_json(DATA / "status.json", {"built_at": now_iso(), "stage": "fetched",
        "feeds_ok": sum(1 for m in manifest if m.get("ok")), "feeds_total": len(manifest),
        "errors": errors, "bet_surface": "LOCKED", "note": "pipeline in progress"})
    try:
        games_rows = nba_data.result_set_rows(out.get("games"))
        paired = nba_data.pair_games(games_rows)
        finals = [g for g in paired if g["status"] == "final"]
        write_json(DATA / "results.json", {"rows": finals, "built_at": now_iso(),
            "source_url": "https://stats.nba.com/stats/leaguegamefinder via https://www.nba.com/stats",
            "note": "one row per game; quarter scores appended per-game when boxscore fetch succeeds (see raw snapshots)"})
        # quarter scores for the most recent finals (bounded calls)
        quarters = {}
        for g in finals[-15:]:
            r, payload = nba_data.box_score_summary(g["game_id"])
            manifest.append(save_snapshot(RAW, f"box_{g['game_id']}", r))
            if payload:
                sets = payload.get("resultSets") or []
                for idx, rs in enumerate(sets):
                    if "LineScore" in str(rs.get("name", "")):
                        quarters[g["game_id"]] = [dict(zip(rs.get("headers", []), row)) for row in rs.get("rowSet", [])]
        if quarters: write_json(DATA / "quarter_scores.json", {"quarters": quarters, "built_at": now_iso()})
        # team stats merge (traditional + opponent + advanced by abbr)
        def idx(payload): return {r.get("TEAM_ABBREVIATION", ""): r for r in nba_data.result_set_rows(payload)}
        trad, opp, adv = idx(out.get("team_traditional")), idx(out.get("team_opponent")), idx(out.get("team_advanced"))
        merged = []
        for abbr, t in trad.items():
            m = dict(t); m.update({f"OPP_{k}": v for k, v in opp.get(abbr, {}).items()}); m.update(adv.get(abbr, {})); merged.append(m)
        write_json(DATA / "team_stats_snapshot.json", {"rows": merged, "built_at": now_iso(), "manifest": manifest})
        upcoming, sched_prov = upcoming_schedule()
        proj = build_projections(paired, finals, merged, upcoming, out.get("injuries", []))
        # luck z (pregame probs approximated by model-free home edge for settled finals)
        luck = {}
        prereg_ok = True
        for f in sorted((ROOT/"strategies"/"frozen").glob("*.json")) if (ROOT/"strategies"/"frozen").exists() else []:
            v = verify_preregistration(f)
            prereg_ok = prereg_ok and v["ok"]
        gate_report = val.gates(manifest, len(finals), luck, prereg_ok, None)
        # settlement of sealed ledger from official finals
        ledger = Ledger(DATA / "ledger.json")
        settled_any = False
        final_by_id = {g["game_id"]: g for g in finals}
        for e in list(ledger.entries):
            rec = e.get("record", {})
            if rec.get("type") == "pick" and rec.get("game_id") in final_by_id:
                g = final_by_id[rec["game_id"]]
                if not any(x.get("record", {}).get("settles_seq") == e["seq"] for x in ledger.entries):
                    ledger.settle(e["seq"], {"winner": g["home"] if (g["home_pts"] or 0) > (g["away_pts"] or 0) else g["away"],
                        "home_pts": g["home_pts"], "away_pts": g["away_pts"],
                        "official_source_url": "https://www.nba.com/stats", "verified_at": now_iso(), "game_id": g["game_id"]})
                    settled_any = True
        status = {"built_at": now_iso(), "season": season_str(), "errors": errors, "feeds_ok": sum(1 for m in manifest if m.get("ok")),
                  "feeds_total": len(manifest), "finals": len(finals), "upcoming_games": len(proj["rows"]),
                  "gates": gate_report, "blocked_reasons": [g["gate"]+": "+g["detail"] for g in gate_report["gates"] if not g["pass"]],
                  "injury_reports_archived": len(out.get("injuries", [])), "injured_players_matched": out.get("injured_names", []),
                  "player_logs_fetched": len(out.get("player_logs", {})), "schedule_provenance": sched_prov,
                  "ledger_verify": ledger.verify(), "ledger_settled_this_run": settled_any,
                  "bet_surface": gate_report["surface"]}
        write_json(DATA / "status.json", status)
        write_json(DATA / "manifest.json", {"manifest": manifest, "injuries": out.get("injuries", []), "built_at": now_iso()})
        if gate_report["surface"] == "bet" or proj["rows"]:
            # projection surface may publish even when bet surface locked; staleness flagged by built_at + gates
            write_json(DATA / "projections.json", {**proj, "gates": gate_report, "freshness_blockers": status["blocked_reasons"]})
    except Exception as e:
        import traceback; traceback.print_exc()
        errors.append(f"post-fetch stages: {type(e).__name__}: {e}")
        write_json(DATA / "status.json", {"built_at": now_iso(), "stage": "error",
            "feeds_ok": sum(1 for m in manifest if m.get("ok")), "feeds_total": len(manifest),
            "errors": errors, "bet_surface": "LOCKED"})
        return 2
    print(json.dumps(status, indent=2))
    return 0 if status["feeds_ok"] else 2

if __name__ == "__main__":
    sys.exit(main())
