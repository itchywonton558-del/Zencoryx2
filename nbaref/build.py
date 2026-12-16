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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import SEASON, analysis, features, injury, parse
from .fetch import BOX_URL, INJURY_INDEX_URL, TEAM_URL, fetch_page_props, http_get, utc_now

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BOX_DIR = DATA / "box"
BOOTSTRAP_TEAM = (1610612738, "celtics")  # any team page lists all 29 opponents
REFETCH_RECENT_DAYS = 3  # re-read recent box scores to pick up official stat corrections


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
        f = fetch_page_props(TEAM_URL.format(team_id=tid, slug=slug))
        return tid, slug, f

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


def venue_coords(games: list, manifest: list) -> tuple[dict, list]:
    cached = features.load_coords(read_json(DATA / "venues.json", []) or [])
    needed = {features.venue_key(g) for g in games if g.get("arena_city")}
    missing = [k for k in needed if k not in cached]
    places = cousubs = None
    ca = {}
    if any(k[1] not in features.CA_PROVINCE_CODES for k in missing):
        for url, name in ((features.CENSUS_PLACES_URL, "places"), (features.CENSUS_COUSUB_URL, "cousubs")):
            f = http_get(url, timeout=90)
            manifest.append({"kind": f"census gazetteer {name}", **{k: v for k, v in f.provenance().items()}})
            if f.ok:
                tbl = features.read_gazetteer(f.body)
                if name == "places":
                    places = tbl
                else:
                    cousubs = tbl
    for city, st in missing:
        if st in features.CA_PROVINCE_CODES:
            f = http_get(features.NRCAN_URL.format(q=city), timeout=40)
            manifest.append({"kind": "nrcan geonames", **f.provenance()})
            if f.ok:
                try:
                    ca[city] = json.loads(f.body)
                except ValueError:
                    pass
    fresh, flags = features.coords_table([g for g in games if features.venue_key(g) in missing], places, cousubs, ca)
    stamp = utc_now()
    for v in fresh.values():
        v["retrieved_at"] = stamp
    cached.update(fresh)
    return cached, flags


def focus_players(inj_rows: list, logs: list) -> list:
    keep = [r for r in inj_rows if r.get("player_id") and r["status"] in ("Out", "Doubtful", "Questionable")]
    seen, out = set(), []
    for r in keep:
        k = (r["player_id"], r["team"])
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-box", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-site", action="store_true")
    args = ap.parse_args(argv)
    started = utc_now()
    status = {"built_at": None, "started_at": started, "season": SEASON, "gates": [], "counts": {}}

    team_pages, manifest, flags = fetch_teams(args.workers)
    gate_teams = len(team_pages) == 30
    status["gates"].append({"gate": "all 30 official team pages fetched and parsed this run", "pass": gate_teams,
                            "detail": f"{len(team_pages)}/30"})
    if not gate_teams:
        status["result"] = "FAILED CLOSED: tables not rebuilt; previous published tables remain"
        write_json(DATA / "status.json", status)
        write_json(DATA / "manifest_last_failed.json", manifest)
        print(json.dumps(status, indent=1))
        return 3

    teams = {tid: {k: v for k, v in tp.items() if k not in ("schedule", "roster")} for tid, tp in team_pages.items()}
    games, sched_flags = analysis.merge_schedules(team_pages)
    flags += sched_flags

    cached = load_boxes()
    recent_cut = (today_et().date() - timedelta(days=REFETCH_RECENT_DAYS)).isoformat()
    need = [gid for gid, g in sorted(games.items(), key=lambda kv: kv[1].get("datetime_utc") or "")
            if g.get("status") == 3 and g.get("season_type") not in ("Preseason", "All-Star", None)
            and (gid not in cached or cached[gid].get("status") != 3 or (g.get("date_et") or "") >= recent_cut)]
    need = need[: args.max_box]
    fresh, box_manifest = fetch_boxes(need, args.workers)
    manifest += box_manifest
    for gid, b in fresh.items():
        write_json(BOX_DIR / f"{gid}.json", b, compact=True)
    boxes = {**cached, **fresh}
    for gid in need:
        if gid not in fresh:
            flags.append({"area": "fetch", "item": gid, "issue": "official box score not retrieved this run",
                          "source_url": BOX_URL.format(game_id=gid)})

    verified, unverified = analysis.results(games, boxes, teams)
    for r in unverified:
        flags.append({"area": "final verification", "item": f"{r['away']} @ {r['home']} {r['date_et']} ({r['game_id']})",
                      "issue": "; ".join(r["problems"]), "source_url": r["box_url"]})
    stand, st_flags = analysis.standings(verified, teams)
    tstats, ts_flags = analysis.team_stats(verified, boxes, teams)
    flags += st_flags + ts_flags
    hca = analysis.home_court(verified)
    flow = analysis.game_flow(verified, teams)

    all_games = list(games.values())
    coords, geo_flags = venue_coords(all_games, manifest)
    flags += geo_flags
    rest = features.rest_rows(all_games, coords)

    logs = analysis.player_logs(verified, boxes, teams)
    roster_index = {}
    for r in logs:
        first, _, last = r["player"].partition(" ")
        roster_index[(r["team"], injury.norm(last), injury.norm(first))] = r["player_id"]
    for tp in team_pages.values():  # official rosters cover players without a box-score line yet
        for p in tp["roster"]:
            first, _, last = (p["player"] or "").partition(" ")
            roster_index.setdefault((tp["tricode"], injury.norm(last), injury.norm(first)), p["player_id"])

    inj = {"index_url": INJURY_INDEX_URL}
    fi = fetch_page_props(INJURY_INDEX_URL)
    manifest.append({"kind": "injury report index", **fi.provenance()})
    inj_rows = []
    if fi.ok:
        idx = parse.injury_index(fi.page_props)
        inj.update({"index_last_updated": idx["last_updated"], "index_retrieved_at": fi.retrieved_at,
                    "reports_listed": len(idx["reports"])})
        latest = injury.latest_report(idx)
        if latest:
            fp = http_get(latest["url"], timeout=60)
            manifest.append({"kind": "injury report pdf", **fp.provenance()})
            inj.update({"latest_url": latest["url"], "latest_label": latest["label"],
                        "revision_et": injury.revision_from_url(latest["url"]),
                        "pdf_retrieved_at": fp.retrieved_at, "pdf_sha256": fp.sha256, "pdf_ok": fp.ok})
            if fp.ok:
                text = injury.pdf_text(fp.body)
                inj["parsed"] = text is not None
                if text:
                    (DATA / "injury_latest.txt").write_text(text, encoding="utf-8")
                    names = {f"{t['city']} {t['name']}": t["tricode"] for t in teams.values()}
                    inj_rows = injury.match_players(injury.parse_report(text, names), roster_index)
    else:
        flags.append({"area": "fetch", "item": INJURY_INDEX_URL, "issue": fi.error, "source_url": INJURY_INDEX_URL})
    for r in inj_rows:
        if not r["player_id"]:
            flags.append({"area": "injury report", "item": f"{r['first']} {r['last']} ({r['team']})",
                          "issue": "name on official injury report not matched to an official box-score/roster player id",
                          "source_url": inj.get("latest_url", INJURY_INDEX_URL)})
    focus = focus_players(inj_rows, logs)
    ww = analysis.with_without(logs, focus, teams)
    corr = analysis.prop_correlations(logs, teams)

    today = today_et().date()
    horizon = (today + timedelta(days=7)).isoformat()
    upcoming = [r for r in rest if r["status"] in (1, 2) and today.isoformat() <= r["date_et"] <= horizon]
    played = [r for r in rest if r["status"] == 3]
    fatigue = {}
    for r in played:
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
    write_json(DATA / "home_court.json", hca)
    write_json(DATA / "game_flow.json", flow)
    write_json(DATA / "venues.json", features.dump_coords(coords))
    write_json(DATA / "situational.json", {"as_of_et": today.isoformat(), "upcoming": upcoming,
                                           "fatigue_to_date": sorted(fatigue.values(), key=lambda f: -f["travel_miles"])})
    write_json(DATA / "situational_all.json", rest, compact=True)
    write_json(DATA / "injury_report.json", {**inj, "rows": inj_rows})
    write_json(DATA / "with_without.json", ww)
    write_json(DATA / "prop_correlations.json", corr)
    with open(DATA / "player_logs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(logs[0].keys()) if logs else ["game_id"])
        w.writeheader()
        w.writerows(logs)
    write_json(DATA / "manifest.json", manifest, compact=True)
    write_json(DATA / "flags.json", flags)
    status.update({
        "built_at": utc_now(), "result": "rebuilt",
        "team_pages_retrieved": [min(t["retrieved_at"] for t in team_pages.values()),
                                 max(t["retrieved_at"] for t in team_pages.values())],
        "injury": {k: inj.get(k) for k in ("revision_et", "pdf_retrieved_at", "latest_url", "index_last_updated", "parsed")},
        "counts": {"games_in_schedule": len(games), "verified_finals": len(verified), "unverified_finals": len(unverified),
                   "box_scores_cached": len(boxes), "box_scores_fetched_this_run": len(fresh),
                   "player_game_rows": len(logs), "injury_rows": len(inj_rows), "flags": len(flags),
                   "venues_with_coordinates": len(coords)},
    })
    status["gates"] += [
        {"gate": "every published final verified (schedule x box score x quarter sums)", "pass": True,
         "detail": f"{len(verified)} verified published; {len(unverified)} unverified withheld and flagged"},
        {"gate": "official injury report index fetched", "pass": fi.ok, "detail": inj.get("index_last_updated")},
    ]
    write_json(DATA / "status.json", status)
    if not args.no_site:
        from . import site
        site.render()
    print(json.dumps(status, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
