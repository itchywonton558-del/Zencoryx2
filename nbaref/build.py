"""Refresh nbaref data from official pages, verify, derive tables, render the static site.

Usage: python -m nbaref.build [--max-box N] [--workers 4] [--no-site]

Gates (fail closed): all 30 official team pages must be fetched and parsed in this run; otherwise
no table is rebuilt and only status.json records the failure (previous tables stay published).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import SEASON, analysis, features, injury, parse
from .fetch import BOX_URL, INJURY_INDEX_URL, TEAM_URL, fetch_page_props, http_get, utc_now

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BOX_DIR = DATA / "box"
INJ_DIR = DATA / "injury"
BOOTSTRAP_TEAM = (1610612738, "celtics")  # any team page lists all 29 opponents
REFETCH_RECENT_DAYS = 2  # re-read recent box scores to pick up official stat corrections
VENUE_MATCHER_VERSION = 2


def write_json(path: Path, obj, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
        else:
            json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def today_et() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York"))
    except Exception:  # pragma: no cover - tzdata missing
        return datetime.now(timezone.utc) - timedelta(hours=5)


def fetch_teams(workers: int) -> tuple[dict, list, list]:
    manifest, flags = [], []
    boot = fetch_page_props(TEAM_URL.format(team_id=BOOTSTRAP_TEAM[0], slug=BOOTSTRAP_TEAM[1]))
    manifest.append({"kind": "team page (bootstrap)", **boot.provenance()})
    if not boot.ok:
        return {}, manifest, [{"area": "fetch", "item": boot.url, "issue": boot.error, "source_url": boot.url}]
    directory = parse.team_directory(parse.team_page(boot.page_props)["schedule"])
    directory[BOOTSTRAP_TEAM[0]] = BOOTSTRAP_TEAM[1]

    def one(item):
        tid, slug = item
        return tid, slug, fetch_page_props(TEAM_URL.format(team_id=tid, slug=slug))

    pages = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for tid, slug, f in ex.map(one, sorted(directory.items())):
            manifest.append({"kind": "team page", **f.provenance()})
            if not f.ok:
                flags.append({"area": "fetch", "item": f.url, "issue": f.error, "source_url": f.url})
                continue
            tp = parse.team_page(f.page_props)
            if tp["team_id"] != tid or not tp["schedule"]:
                flags.append({"area": "parse", "item": f.url, "issue": "team id mismatch or empty schedule", "source_url": f.url})
                continue
            tp["slug"] = slug
            tp["source_url"], tp["retrieved_at"], tp["sha256"] = f.url, f.retrieved_at, f.sha256
            pages[tid] = tp
    return pages, manifest, flags


def fetch_boxes(game_ids: list, workers: int) -> tuple[dict, list]:
    out, manifest = {}, []

    def one(gid):
        time.sleep(0.2)
        return gid, fetch_page_props(BOX_URL.format(game_id=gid))

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for gid, f in ex.map(one, game_ids):
            manifest.append({"kind": "box score", **f.provenance()})
            if f.ok:
                b = parse.box_score(f.page_props)
                if b:
                    b["provenance"] = f.provenance()
                    out[gid] = b
    return out, manifest


def load_boxes() -> dict:
    boxes = {}
    for p in sorted(BOX_DIR.glob("*.json")):
        b = read_json(p)
        if b and b.get("game_id"):
            boxes[b["game_id"]] = b
    return boxes


def strip_prov(b: dict) -> dict:
    return {k: v for k, v in b.items() if k != "provenance"}


def venue_coords(games: list, manifest: list) -> tuple[dict, list]:
    cached = features.load_coords(read_json(DATA / "venues.json", []) or [])
    unmatched = read_json(DATA / "venues_unmatched.json", {}) or {}
    if unmatched.get("matcher_version") != VENUE_MATCHER_VERSION:
        unmatched = {"matcher_version": VENUE_MATCHER_VERSION, "venues": []}
    known_bad = {(v["arena_city"], v["arena_state"]) for v in unmatched["venues"]}
    needed = {features.venue_key(g) for g in games if g.get("arena_city")}
    missing = sorted(k for k in needed if k not in cached and k not in known_bad)
    places = cousubs = None
    ca = {}
    if any(k[1] not in features.CA_PROVINCE_CODES for k in missing):
        for url, name in ((features.CENSUS_PLACES_URL, "places"), (features.CENSUS_COUSUB_URL, "cousubs")):
            f = http_get(url, timeout=90)
            manifest.append({"kind": f"census gazetteer {name}", **f.provenance()})
            if f.ok:
                tbl = features.read_gazetteer(f.body)
                places, cousubs = (tbl, cousubs) if name == "places" else (places, tbl)
    for city, st in missing:
        if st in features.CA_PROVINCE_CODES:
            f = http_get(features.NRCAN_URL.format(q=urllib.parse.quote(city)), timeout=40)
            manifest.append({"kind": "nrcan geonames", **f.provenance()})
            if f.ok:
                try:
                    ca[city] = json.loads(f.body)
                except ValueError:
                    pass
    fresh, new_flags = features.coords_table([g for g in games if features.venue_key(g) in set(missing)], places, cousubs, ca)
    stamp = utc_now()
    for v in fresh.values():
        v["retrieved_at"] = stamp
    cached.update(fresh)
    for fl in new_flags:
        city, _, st = fl["item"].rpartition(", ")
        unmatched["venues"].append({"arena_city": city, "arena_state": st, "checked_at": stamp, **fl})
    flags = [{k: v for k, v in u.items() if k in ("area", "item", "issue", "source_url")} for u in unmatched["venues"]
             if (u["arena_city"], u["arena_state"]) in needed]
    write_json(DATA / "venues_unmatched.json", unmatched)
    return cached, flags


def refresh_injury(teams: dict, roster_index: dict, manifest: list, flags: list, online: bool = True) -> dict:
    """Fetch the official index, store every listed report revision not yet stored (parsed rows +
    SHA-256 + retrieval time), and diff consecutive revisions."""
    inj = {"index_url": INJURY_INDEX_URL, "rows": [], "revisions": [], "diffs": []}
    reports = []
    if online:
        fi = fetch_page_props(INJURY_INDEX_URL)
        manifest.append({"kind": "injury report index", **fi.provenance()})
        if not fi.ok:
            flags.append({"area": "fetch", "item": INJURY_INDEX_URL, "issue": fi.error, "source_url": INJURY_INDEX_URL})
        else:
            idx = parse.injury_index(fi.page_props)
            reports = idx["reports"]
            inj.update({"index_last_updated": idx["last_updated"], "index_retrieved_at": fi.retrieved_at,
                        "index_date_label": idx["date_label"], "reports_listed": len(idx["reports"])})
    else:
        prev = read_json(DATA / "injury_report.json", {}) or {}
        inj.update({k: prev.get(k) for k in ("index_last_updated", "index_retrieved_at", "index_date_label", "reports_listed")})
    names = {f"{t['city']} {t['name']}": t["tricode"] for t in teams.values()}
    for rep in sorted(reports, key=lambda r: injury.revision_from_url(r["url"]) or ""):
        key = injury.revision_key(rep["url"])
        if not key or (INJ_DIR / f"{key}.json").exists():
            continue
        fp = http_get(rep["url"], timeout=60)
        manifest.append({"kind": "injury report pdf", **fp.provenance()})
        rec = {"revision_et": injury.revision_from_url(rep["url"]), "label": rep["label"], **fp.provenance(),
               "parsed": False, "rows": []}
        if fp.ok:
            text = injury.pdf_text(fp.body)
            if text is not None:
                rec["parsed"] = True
                rec["rows"] = injury.parse_report(text, names)
        if fp.ok:  # failed downloads are retried next run, not stored
            write_json(INJ_DIR / f"{key}.json", rec, compact=True)
    revs, last_rows, last_rev = [], None, None
    for p in sorted(INJ_DIR.glob("*.json")):  # identical consecutive revisions keep a pointer, not a copy
        r = read_json(p)
        if not r:
            continue
        if r.get("rows_same_as"):
            r["rows"] = [dict(x) for x in (last_rows or [])]
        elif r.get("parsed") and last_rows is not None and r.get("rows") == last_rows:
            slim = {k: v for k, v in r.items() if k != "rows"}
            slim.update({"rows_same_as": last_rev, "rows": []})
            write_json(p, slim, compact=True)
        if r.get("parsed"):
            last_rows, last_rev = [dict(x) for x in r["rows"]], r.get("rows_same_as") or r["revision_et"]
        revs.append(r)
    for r in revs:
        r["rows"] = injury.match_players(r.get("rows", []), roster_index)
    inj["revisions"] = [{"revision_et": r["revision_et"], "url": r["source_url"], "retrieved_at": r["retrieved_at"],
                         "sha256": r["sha256"], "rows": len(r["rows"]), "parsed": r["parsed"]} for r in revs][-60:]
    for a, b in zip(revs, revs[1:]):
        if a["parsed"] and b["parsed"]:
            for d in injury.diff_reports(a["rows"], b["rows"]):
                inj["diffs"].append({"from_revision": a["revision_et"], "to_revision": b["revision_et"], "url": b["source_url"], **d})
    inj["diffs"] = inj["diffs"][-400:]
    if revs:
        latest = revs[-1]
        inj.update({"latest_url": latest["source_url"], "latest_label": latest["label"], "revision_et": latest["revision_et"],
                    "pdf_retrieved_at": latest["retrieved_at"], "pdf_sha256": latest["sha256"], "parsed": latest["parsed"],
                    "rows": latest["rows"]})
        for r in latest["rows"]:
            if r.get("last") and not r["player_id"]:
                flags.append({"area": "injury report", "item": f"{r['first']} {r['last']} ({r['team']})",
                              "issue": "name on the official injury report not matched to an official nba.com player id (left blank)",
                              "source_url": latest["source_url"]})
    return inj


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-box", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-site", action="store_true")
    ap.add_argument("--offline", action="store_true", help="re-derive tables from cached official data (no network)")
    args = ap.parse_args(argv)
    status = {"built_at": None, "started_at": utc_now(), "season": SEASON, "gates": [], "counts": {}}

    if args.offline:
        return offline_rebuild(args)
    team_pages, manifest, flags = fetch_teams(args.workers)
    gate_teams = len(team_pages) == 30
    status["gates"].append({"gate": "all 30 official team pages fetched and parsed this run", "pass": gate_teams,
                            "detail": f"{len(team_pages)}/30"})
    if not gate_teams:
        prev = read_json(DATA / "status.json", {}) or {}
        status["result"] = "FAILED CLOSED: tables not rebuilt; previous published tables remain"
        status["last_successful_build"] = prev.get("built_at") or prev.get("last_successful_build")
        status["failures"] = flags
        write_json(DATA / "status.json", status)
        if not args.no_site:
            from . import site
            site.render()  # banner shows the failure; tables stay from the last successful build
        print(json.dumps(status, indent=1))
        return 3

    teams = {tid: {k: v for k, v in tp.items() if k not in ("schedule", "roster")} for tid, tp in team_pages.items()}
    games, sched_flags = analysis.merge_schedules(team_pages)
    flags += sched_flags
    rosters = {tp["tricode"]: tp["roster"] for tp in team_pages.values()}

    cached = load_boxes()
    recent_cut = (today_et().date() - timedelta(days=REFETCH_RECENT_DAYS)).isoformat()
    need = [gid for gid, g in sorted(games.items(), key=lambda kv: kv[1].get("datetime_utc") or "")
            if g.get("status") == 3 and g.get("season_type") not in ("Preseason", "All-Star", None)
            and (gid not in cached or cached[gid].get("status") != 3 or (g.get("date_et") or "") >= recent_cut)]
    need = need[: args.max_box]
    fresh, box_manifest = fetch_boxes(need, args.workers)
    manifest += box_manifest
    changed = 0
    for gid, b in fresh.items():
        if gid in cached and strip_prov(cached[gid]) == strip_prov(b):
            continue  # unchanged official content: keep the original provenance, avoid churn
        write_json(BOX_DIR / f"{gid}.json", b, compact=True)
        cached[gid] = b
        changed += 1
    boxes = cached
    for gid in need:
        if gid not in fresh:
            flags.append({"area": "fetch", "item": gid, "issue": "official box score not retrieved this run",
                          "source_url": BOX_URL.format(game_id=gid)})

    return derive(args, status, teams, games, boxes, rosters, manifest, flags, fresh_count=len(fresh), changed=changed,
                  team_pages_retrieved=[min(t["retrieved_at"] for t in team_pages.values()),
                                        max(t["retrieved_at"] for t in team_pages.values())], online=True)


def offline_rebuild(args) -> int:
    prev = read_json(DATA / "status.json", {}) or {}
    teams = {int(k): v for k, v in (read_json(DATA / "teams.json", {}) or {}).items()}
    games = {g["game_id"]: g for g in (read_json(DATA / "schedule.json", []) or [])}
    if len(teams) != 30 or not games:
        print("offline rebuild needs cached teams.json (30 teams) and schedule.json")
        return 3
    status = {"built_at": None, "started_at": utc_now(), "season": SEASON, "gates": [
        {"gate": "all 30 official team pages fetched and parsed this run", "pass": True,
         "detail": f"offline re-derivation from cached official pages retrieved {prev.get('team_pages_retrieved')}"}], "counts": {}}
    return derive(args, status, teams, games, load_boxes(), {}, [], [], fresh_count=0, changed=0,
                  team_pages_retrieved=prev.get("team_pages_retrieved") or ["", ""], online=False)


def derive(args, status, teams, games, boxes, rosters, manifest, flags, fresh_count, changed, team_pages_retrieved, online) -> int:
    verified, unverified = analysis.results(games, boxes, teams)
    for r in unverified:
        flags.append({"area": "final verification", "item": f"{r['away']} @ {r['home']} {r['date_et']} ({r['game_id']})",
                      "issue": "; ".join(r["problems"]), "source_url": r["box_url"]})
    stand, st_flags = analysis.standings(verified, teams)
    tstats, ts_flags = analysis.team_stats(verified, boxes, teams)
    flags += st_flags + ts_flags + analysis.minutes_flags(verified, boxes)
    hca = analysis.home_court(verified)
    flow = analysis.game_flow(verified, teams)
    luck = analysis.luck(verified, teams)
    for r in luck:
        if r["noise_band"] == "OUTSIDE":
            flags.append({"area": "luck gate", "item": r["tricode"],
                          "issue": f"record {r['w']}-{r['l']} vs {r['expected_w']} expected wins from points (luck z {r['luck_z']:+.2f}, outside the 95% noise band); "
                                   "strategies must not lean on this team until it re-enters the band",
                          "source_url": r["source_url"]})
    wf = analysis.totals_walkforward(verified, boxes, teams)
    snaps = sorted((ROOT / "evidence").glob("official_snapshot_*.json"))
    cmp_rows = analysis.official_comparison(tstats, read_json(snaps[-1], {}) if snaps else {})

    all_games = list(games.values())
    if online:
        coords, geo_flags = venue_coords(all_games, manifest)
    else:
        coords = features.load_coords(read_json(DATA / "venues.json", []) or [])
        geo_flags = [{k: v for k, v in u.items() if k in ("area", "item", "issue", "source_url")}
                     for u in (read_json(DATA / "venues_unmatched.json", {}) or {}).get("venues", [])]
    flags += geo_flags
    rest = features.rest_rows(all_games, coords)

    logs = analysis.player_logs(verified, boxes, teams)
    roster_index = {}

    def index_name(tricode, full, pid, overwrite):
        toks = (full or "").split()
        for k in range(1, len(toks)):  # every first/last split: 'Yanic Konan Niederhauser' -> first 'Yanic Konan'
            key = (tricode, injury.norm_last(" ".join(toks[k:])), injury.norm(" ".join(toks[:k])))
            if overwrite:
                roster_index[key] = pid
            else:
                roster_index.setdefault(key, pid)

    for tricode, roster in rosters.items():  # official rosters (current team) first, then box-score names
        for p in roster:
            index_name(tricode, p["player"], p["player_id"], True)
    for r in logs:
        index_name(r["team"], r["player"], r["player_id"], False)

    inj = refresh_injury(teams, roster_index, manifest, flags, online)
    inj_rows = inj.get("rows", [])
    seen, focus = set(), []
    for r in inj_rows:
        k = (r.get("player_id"), r.get("team"))
        if r.get("player_id") and r["status"] in ("Out", "Doubtful", "Questionable") and k not in seen:
            seen.add(k)
            focus.append(k)
    ww = analysis.with_without(logs, focus, teams)
    corr = analysis.prop_correlations(logs, teams)
    rot = analysis.rotation(logs, teams, inj_rows)

    today = today_et().date()
    horizon = (today + timedelta(days=7)).isoformat()
    upcoming = [r for r in rest if r["status"] in (1, 2) and today.isoformat() <= r["date_et"] <= horizon]
    up_games = [g for g in all_games if g.get("status") in (1, 2) and today.isoformat() <= (g.get("date_et") or "") <= horizon
                and str(g["game_id"])[:3] in ("002", "004", "005", "006")]
    proj = analysis.projections(sorted(up_games, key=lambda g: (g.get("datetime_utc") or "", g["game_id"])), verified, boxes, teams)
    fatigue = {}
    for r in rest:
        if r["status"] != 3:
            continue
        f = fatigue.setdefault(r["team"], {"team": r["team"], "games": 0, "b2b": 0, "three_in_four": 0, "four_in_six": 0,
                                           "travel_miles": 0.0, "travel_legs_blank": 0})
        f["games"] += 1
        f["b2b"] += 1 if r["back_to_back"] else 0
        f["three_in_four"] += 1 if r["three_in_four"] else 0
        f["four_in_six"] += 1 if r["four_in_six"] else 0
        if r["travel_miles"] is None and r["prev_game_id"]:
            f["travel_legs_blank"] += 1
        f["travel_miles"] = round(f["travel_miles"] + (r["travel_miles"] or 0.0), 1)

    write_json(DATA / "teams.json", teams)
    write_json(DATA / "schedule.json", sorted(all_games, key=lambda g: (g.get("datetime_utc") or "", g["game_id"])), compact=True)
    write_json(DATA / "results.json", {"verified": verified, "unverified": unverified}, compact=True)
    write_json(DATA / "standings.json", stand)
    write_json(DATA / "team_stats.json", tstats)
    write_json(DATA / "luck.json", luck)
    write_json(DATA / "official_comparison.json", cmp_rows)
    write_json(DATA / "totals_walkforward.json", wf)
    write_json(DATA / "projections_inputs.json", {"as_of_et": today.isoformat(), "games": proj})
    write_json(DATA / "home_court.json", hca)
    write_json(DATA / "game_flow.json", flow)
    write_json(DATA / "venues.json", features.dump_coords(coords))
    write_json(DATA / "situational.json", {"as_of_et": today.isoformat(), "upcoming": upcoming,
                                           "fatigue_to_date": sorted(fatigue.values(), key=lambda f: -f["travel_miles"])})
    write_json(DATA / "situational_all.json", rest, compact=True)
    write_json(DATA / "injury_report.json", inj)
    write_json(DATA / "with_without.json", ww)
    write_json(DATA / "rotation.json", rot)
    write_json(DATA / "prop_correlations.json", corr)
    with open(DATA / "player_logs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(logs[0].keys()) if logs else ["game_id"])
        w.writeheader()
        w.writerows(logs)
    if online:
        write_json(DATA / "manifest.json", manifest, compact=True)
    write_json(DATA / "flags.json", flags)
    status.update({
        "built_at": utc_now(), "result": "rebuilt",
        "team_pages_retrieved": team_pages_retrieved, "mode": "online" if online else "offline re-derivation",
        "injury": {k: inj.get(k) for k in ("revision_et", "pdf_retrieved_at", "latest_url", "index_last_updated", "parsed")},
        "counts": {"games_in_schedule": len(games), "verified_finals": len(verified), "unverified_finals": len(unverified),
                   "box_scores_cached": len(boxes), "box_scores_fetched_this_run": fresh_count,
                   "box_scores_changed_this_run": changed, "player_game_rows": len(logs),
                   "injury_rows": len(inj_rows), "injury_revisions_stored": len(inj.get("revisions", [])),
                   "flags": len(flags), "venues_with_coordinates": len(coords)},
    })
    status["gates"] += [
        {"gate": "every published final verified (schedule x box score x quarter sums)", "pass": True,
         "detail": f"{len(verified)} verified published; {len(unverified)} unverified withheld and flagged"},
        {"gate": "official injury report index fetched and latest report parsed", "pass": bool(inj.get("parsed")),
         "detail": f"index lastUpdated {inj.get('index_last_updated')}; latest revision {inj.get('revision_et')}"},
    ]
    write_json(DATA / "status.json", status)
    if not args.no_site:
        from . import site
        site.render()
    print(json.dumps(status, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
