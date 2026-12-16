"""Pipeline entry point.

Commands
--------
``ingest``   public Kalshi market data + official NBA feeds -> data/*.json snapshots
``settle``   verified official finals -> results, paper positions, sealed ledger
``project``  two estimators + pinned HCA -> projections.json
``paper``    pre-registration, pick sealing, demo/simulated execution, mark to market
``build``    render bundles consumed by the dashboard
``all``      ingest -> settle -> project -> paper -> build  (what the schedule runs)
``seed``     replay the payloads captured in data/snapshots (offline; proves the parsers)
``verify``   re-verify the ledger hash chain
``demo``     write a clearly-labelled synthetic UI fixture to data/demo/

Every step records its outcome in data/runlog.json. A failed step never fabricates a value: it
writes the failure into the status bundle so the dashboard shows the gap.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import backtest, config, editorial, gates, http, kalshi, ledger, models, nba, paper, parlay
from . import settle as settle_mod
from . import site_data, strategies
from .util import (age_seconds, epoch_s, iso, now_iso, parse_iso, parse_nba_time,
                   read_json, sha256_hex, sha256_obj, write_json)

DATA = config.DATA
RUNLOG = DATA / "runlog.json"
PROVENANCE = DATA / "provenance.json"
LEDGER_LOG = DATA / "ledger.jsonl"
RESULTS = DATA / "results.json"
PORTFOLIO = DATA / "portfolio.json"
SERIES = DATA / "series.json"
MARKETS = DATA / "markets.json"
SLATE = DATA / "slate.json"
INJURIES = DATA / "injuries.json"
PROJECTIONS = DATA / "projections.json"
STATS = DATA / "stats.json"
BACKTESTS = DATA / "backtests.json"
LUCK = DATA / "luck.json"


class Run:
    def __init__(self, command: str) -> None:
        self.command = command
        self.steps: list[dict] = []
        self.prov = read_json(PROVENANCE) or {}
        self.started = now_iso()

    def step(self, name: str, ok: bool, detail: str, source: str | None = None,
             error: str | None = None) -> dict:
        row = {"step": name, "ok": bool(ok), "detail": detail,
               "source": source, "error": error, "ts": now_iso()}
        self.steps.append(row)
        flag = "OK " if ok else "ERR"
        print(f"[{flag}] {name}: {detail}" + (f" ({error})" if error else ""))
        return row

    def guard(self, name: str, fn, *, source: str | None = None):
        try:
            detail = fn()
            self.step(name, True, str(detail or "done"), source=source)
            return True
        except Exception as exc:
            self.step(name, False, f"{type(exc).__name__}", source=source,
                      error=str(exc)[:500])
            if "--debug" in sys.argv:
                traceback.print_exc()
            return False

    def finish(self) -> dict:
        log = read_json(RUNLOG) or {"runs": []}
        entry = {"command": self.command, "started_at": self.started, "finished_at": now_iso(),
                 "ok": all(s["ok"] for s in self.steps) if self.steps else False,
                 "steps": self.steps}
        log["runs"] = ([entry] + (log.get("runs") or []))[:40]
        write_json(RUNLOG, log)
        write_json(PROVENANCE, self.prov)
        return entry


# --------------------------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------------------------
def snapshot(name: str, payload) -> dict:
    config.SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = config.SNAPSHOTS / f"{name}-{stamp}.json"
    write_json(path, payload)
    for old in sorted(config.SNAPSHOTS.glob(f"{name}-*.json"))[:-5]:
        old.unlink(missing_ok=True)
    return {"path": str(path.relative_to(config.ROOT)), "sha256": sha256_obj(payload)}


def meta_for(label: str, url: str, status: int, retrieved_at: str | None, payload) -> dict:
    return {
        "name": label,
        "url": url,
        "http_status": status,
        "retrieved_at": retrieved_at or now_iso(),
        "sha256": sha256_obj(payload),
        "error": None if status and 200 <= int(status) < 300 else f"HTTP {status}",
    }


def training_games() -> list[dict]:
    """Completed regular-season games from the official feeds, deduped by game id."""
    games: dict[str, dict] = {}
    slate = read_json(SLATE) or {}
    for g in slate.get("completed", []):
        if not g.get("home_tricode") or not g.get("away_tricode"):
            continue
        if g.get("home_score") in (None, 0) or g.get("away_score") in (None, 0):
            continue
        if not str(g.get("game_id", "")).startswith("002"):
            continue
        games[g["game_id"]] = {
            "game_id": g["game_id"],
            "date": g.get("game_date"),
            "home": g["home_tricode"],
            "away": g["away_tricode"],
            "home_score": g["home_score"],
            "away_score": g["away_score"],
            "source": "official schedule",
        }
    results = read_json(RESULTS) or {}
    for g in results.get("games", []):
        if not g.get("verified"):
            continue
        games[g["game_id"]] = {
            "game_id": g["game_id"],
            "date": g.get("date"),
            "home": g["home_team"],
            "away": g["away_team"],
            "home_score": g.get("home_score"),
            "away_score": g.get("away_score"),
            "source": "official scoreboard (quarter-verified)",
        }
    return sorted(games.values(), key=lambda g: (g.get("date") or "", g["game_id"]))


def markets_by_event() -> dict:
    payload = read_json(MARKETS) or {}
    out: dict[str, list] = {}
    for m in payload.get("markets", []):
        event = m.get("event_ticker")
        if not event:
            continue
        row = dict(m)
        if row.get("implied_probability") is None:
            row["implied_probability"] = row.get("mid") or row.get("last_price")
        out.setdefault(event, []).append(row)
    return out


def rest_features(games: list[dict], team: str, on_date: str) -> dict:
    """Rest, back-to-back and 3-in-4 computed from official schedule timestamps only."""
    try:
        target = datetime.fromisoformat(on_date).date()
    except Exception:
        return {"available": False, "reason": "unparseable date"}
    prior: list = []
    for g in games:
        if team not in (g.get("home_tricode"), g.get("away_tricode")):
            continue
        try:
            d = datetime.fromisoformat((g.get("game_date") or "")[:10]).date()
        except Exception:
            continue
        if d < target:
            prior.append(d)
    if not prior:
        return {"available": False, "reason": "no prior games in the stored schedule window"}
    last = max(prior)
    rest_days = (target - last).days - 1
    three_in_four = sum(1 for d in prior
                        if 0 <= (target - d).days <= 3) >= 3
    return {
        "available": True,
        "rest_days": rest_days,
        "back_to_back": rest_days == 0,
        "three_in_four": three_in_four,
        "prior_game_date": last.isoformat(),
        "travel": "not computed: no sourced arena-coordinate table is present",
    }


# --------------------------------------------------------------------------------------------
# ingest
# --------------------------------------------------------------------------------------------
def cmd_ingest(args) -> dict:
    run = Run("ingest")
    raw_series = read_json(SERIES) or {}
    series = raw_series.get("series") if isinstance(raw_series.get("series"), dict) else raw_series
    series = {k: v for k, v in (series or {}).items() if isinstance(v, dict)}
    client = kalshi.KalshiClient()

    market_rows: list[dict] = []

    def _markets() -> str:
        raw = client.nba_markets(max_pages=getattr(args, "pages", 4))
        if not raw:
            market_rows.clear()
            snapshot("kalshi-markets", {"markets": [], "note": "no open KXNBA markets found"})
            run.prov["kalshi markets"] = meta_for(
                "kalshi markets", f"{client.base}/markets", 200, now_iso(),
                {"markets": []})
            return "no open KXNBA* markets in this environment right now"
        # Candles only exist for markets that actually trade; prop markets are usually empty,
        # so prioritise the most active contracts instead of the first page order.
        def _activity(m: dict) -> float:
            return float(m.get("volume") or 0) + float(m.get("open_interest") or 0)

        by_activity = sorted(raw, key=_activity, reverse=True)
        books = {}
        for m in by_activity[:10]:
            try:
                books[m["ticker"]] = client.orderbook(m["ticker"], depth=5)
            except Exception as exc:
                run.step(f"orderbook {m['ticker']}", False, "unavailable", error=str(exc)[:200])
        now = epoch_s()
        tracked = 0
        # Minute candles exist only where contracts traded; a market with no prints still has
        # hourly candles from quote updates, so fall back before giving up on it.
        windows = ((6 * 3600, 1), (7 * 86400, 60))
        for m in by_activity[:14]:
            points: list[list] = []
            for span, interval in windows:
                try:
                    candles = client.candlesticks(m["series_ticker"], m["ticker"],
                                                  now - span, now, interval)
                except Exception as exc:
                    run.step(f"candlesticks {m['ticker']}", False, "unavailable",
                             error=str(exc)[:200])
                    continue
                points = site_data.to_series_points(candles)
                if points:
                    break
            if points:
                site_data.upsert_series(series, m["ticker"], points)
                tracked += 1
            else:
                run.step(f"candlesticks {m['ticker']}", True, "no prints in window")
        market_rows.extend(site_data.market_row(m, book=books.get(m["ticker"])) for m in raw)
        snapshot("kalshi-markets", {"markets": raw})
        last = client.calls[-1] if client.calls else {}
        run.prov["kalshi markets"] = meta_for(
            "kalshi markets", f"{client.base}/markets", last.get("status", 200),
            last.get("retrieved_at"), {"markets": market_rows})
        points = sum(len(v.get("points") or []) for v in series.values())
        return (f"{len(market_rows)} open NBA markets, {len(books)} books, "
                f"{tracked} series with candles ({points} points)")

    run.guard("kalshi markets + books + candles", _markets, source="https://docs.kalshi.com/api-reference/market/get-markets")

    def _scoreboard() -> str:
        board, meta = nba.fetch_scoreboard()
        run.prov["nba scoreboard"] = meta
        if not board:
            raise RuntimeError(meta.get("error") or "empty scoreboard")
        merged = settle_mod.merge_results(RESULTS, board["games"], source=config.NBA_SCOREBOARD)
        snapshot("nba-scoreboard", board)
        write_json(DATA / "scoreboard.json", {"generated_at": now_iso(), "board": board,
                                              "source": config.NBA_SCOREBOARD})
        return (f"{len(board['games'])} games on {board.get('game_date')}; "
                f"{len(merged['rejected'])} withheld from verification")

    run.guard("nba scoreboard + results", _scoreboard, source=config.NBA_SCOREBOARD)

    def _schedule() -> str:
        games, meta = nba.fetch_schedule()
        run.prov["nba schedule"] = meta
        if not games:
            raise RuntimeError(meta.get("error") or "empty schedule")
        today = datetime.now(timezone.utc).date()
        window_end = today + timedelta(days=getattr(args, "days", 3))
        upcoming = []
        completed = []
        for g in games:
            if not nba.is_regular_season(g):
                continue
            try:
                d = datetime.fromisoformat((g.get("game_date") or "")[:10]).date()
            except Exception:
                continue
            if g.get("status_code") == 3 and g.get("home_score") and g.get("away_score"):
                completed.append(g)
            elif today <= d <= window_end:
                upcoming.append(g)
        write_json(SLATE, {
            "generated_at": now_iso(),
            "source": config.NBA_SCHEDULE,
            "upcoming": upcoming,
            "completed": completed,
            "counts": {"upcoming": len(upcoming), "completed_regular_season": len(completed)},
            "note": "regular season only (game id prefix 002); preseason and playoffs excluded",
        })
        return f"{len(upcoming)} upcoming, {len(completed)} completed regular-season games"

    run.guard("nba schedule + slate", _schedule, source=config.NBA_SCHEDULE)

    def _injuries() -> str:
        links, meta = nba.injury_index()
        run.prov["nba injury report index"] = meta
        if not links:
            raise RuntimeError(meta.get("error") or "no injury-report links found")
        existing = injury_state()
        known = {(r.get("url"), r.get("sha256")) for r in existing.get("reports", [])}
        stored = 0
        parsed_rows: list[dict] = []
        prev_parse = existing.get("latest_parse") or []
        for link in links[-4:]:
            resp = http.get(link["url"], timeout=30, retries=1)
            if not resp.ok or not resp.body.startswith(b"%PDF"):
                run.step(f"injury pdf {link['label']}", False, f"HTTP {resp.status}",
                         source=link["url"], error=resp.error)
                continue
            digest = sha256_hex(resp.body)
            day_dir = config.INJURY_PDFS / link["report_date"]
            day_dir.mkdir(parents=True, exist_ok=True)
            filename = link["url"].rsplit("/", 1)[-1]
            path = day_dir / filename
            if not path.exists():
                path.write_bytes(resp.body)
                stored += 1
            if (link["url"], digest) not in known:
                existing["reports"].append({
                    "url": link["url"], "date": link["report_date"], "label": link["label"],
                    "sha256": digest, "bytes": len(resp.body),
                    "retrieved_at": resp.retrieved_at, "path": str(path.relative_to(config.ROOT)),
                })
                known.add((link["url"], digest))
            text, err = nba.extract_pdf_text(resp.body)
            if text:
                parsed_rows = nba.parse_injury_text(text)
                existing["parse_error"] = None
            else:
                existing["parse_error"] = err
        existing["reports"] = sorted(existing["reports"], key=lambda r: (r["date"], r["label"]))[-80:]
        existing["latest_parse"] = parsed_rows
        existing["changes"] = nba.diff_injury_rows(prev_parse, parsed_rows)
        existing["updated_at"] = now_iso()
        existing["source"] = config.NBA_INJURY_PAGE
        existing["verification"] = ("PDF existence and hash are verified; parsed status rows are "
                                    "machine-extracted and excluded from the bet gate")
        write_json(INJURIES, existing)
        return (f"{len(links)} links, {stored} new PDFs stored, {len(parsed_rows)} parsed rows, "
                f"{len(existing['changes'])} changes")

    run.guard("nba injury reports", _injuries, source=config.NBA_INJURY_PAGE)

    def _stats() -> str:
        probes = {}
        for measure in ("Base", "Opponent", "Advanced"):
            rows, meta = nba.fetch_team_stats(measure)
            probes[measure] = {"meta": meta, "rows": len(rows or [])}
            run.prov[f"nba team stats {measure}"] = meta
        write_json(STATS, {"generated_at": now_iso(), "probes": probes,
                           "note": "endpoint shape unverified at authoring time; probe status is a gate"})
        ok = sum(1 for p in probes.values() if p["meta"].get("http_status") == 200)
        return f"{ok}/3 team-stat probes returned 200"

    run.guard("nba team stats probe", _stats, source="https://www.nba.com/stats")

    jumps = site_data.detect_jumps(series)
    jumps = site_data.attach_jump_context(
        jumps, scoreboard=run.prov.get("nba scoreboard"),
        injury_meta=run.prov.get("nba injury report index"),
        market_url_base="https://kalshi.com/markets/")
    write_json(SERIES, series)
    write_json(MARKETS, {"generated_at": now_iso(), "environment": client.env,
                         "markets": market_rows, "jumps": len(jumps),
                         "source": f"{client.base}/markets"})
    write_json(DATA / "jumps.json", {"generated_at": now_iso(), "threshold": site_data.JUMP_THRESHOLD,
                                     "jumps": jumps,
                                     "note": "context links are candidate references, not causes"})
    run.step("write market bundles", True, f"{len(market_rows)} markets, {len(jumps)} jumps >= $0.10")
    entry = run.finish()
    return entry


# --------------------------------------------------------------------------------------------
# seed (offline replay of captured payloads)
# --------------------------------------------------------------------------------------------
def cmd_seed(args) -> dict:
    """Replay the exact payloads stored in data/snapshots. No network, no invention."""
    run = Run("seed")
    snaps = {p.name: json.loads(p.read_text()) for p in sorted(config.SNAPSHOTS.glob("*.json"))}
    if not snaps:
        run.step("load snapshots", False, "no snapshots present")
        return run.finish()
    market_payload = None
    book_payload = None
    for name, payload in snaps.items():
        if name.startswith("kalshi-markets"):
            market_payload = payload
        if name.startswith("kalshi-orderbook"):
            book_payload = payload
        if name.startswith("nba-scoreboard"):
            board = nba.parse_scoreboard(payload)
            run.prov["nba scoreboard"] = {
                "name": "nba scoreboard (offline replay)", "url": config.NBA_SCOREBOARD,
                "http_status": 200,
                "retrieved_at": parse_nba_time((payload.get("meta") or {}).get("time")),
                "sha256": sha256_obj(payload), "error": None,
                "note": "captured during the authoring session; replayed offline",
            }
            merged = settle_mod.merge_results(RESULTS, board.get("games", []),
                                              source=config.NBA_SCOREBOARD)
            run.step("replay scoreboard", True,
                     f"{len(board.get('games', []))} games, {merged['total']} verified results stored")
    if market_payload:
        rows = []
        book = None
        if book_payload:
            book = kalshi.parse_orderbook(book_payload)
            book["retrieved_at"] = now_iso()
        for raw in market_payload.get("markets", []):
            norm = kalshi.normalize_market(raw)
            row = site_data.market_row(norm, book=book if book else None)
            rows.append(row)
        write_json(MARKETS, {"generated_at": now_iso(), "environment": "demo",
                             "markets": rows, "jumps": 0,
                             "source": "captured /markets?event_ticker=KXNBAGAME-26DEC16SACOKC",
                             "note": "replayed from a stored payload captured 2026-12-16"})
        run.prov["kalshi markets"] = {
            "name": "kalshi markets (offline replay)", "url": f"{config.KALSHI_REST['demo']}/markets",
            "http_status": 200, "retrieved_at": "2026-12-16T01:49:00Z",
            "sha256": sha256_obj(market_payload),
            "error": None, "note": "captured 2026-12-16, replayed offline",
        }
        run.step("replay markets", True, f"{len(rows)} markets normalised from a captured payload")
    run.finish()
    return {"seeded": True}


# --------------------------------------------------------------------------------------------
# project
# --------------------------------------------------------------------------------------------
def cmd_project(args) -> dict:
    run = Run("project")
    games = training_games()
    run.step("training sample", len(games) > 0, f"{len(games)} completed regular-season games")

    hca = models.pinned_hca_points(games)
    if hca.get("hca_points") is None or len(games) < config.MIN_GAMES_FOR_RATING:
        payload = {"status": "blocked", "generated_at": now_iso(), "training_games": len(games),
                   "hca": hca, "reason": (
                       f"need >= {config.MIN_GAMES_FOR_RATING} completed games and >= 30 decided games "
                       "to pin home-court advantage; the official schedule feed supplies them over time"),
                   "projections": []}
        write_json(PROJECTIONS, payload)
        run.step("ratings", False, payload["reason"])
        run.finish()
        return payload

    try:
        est_a = models.fit_component(games, hca["hca_points"])
        est_b = models.fit_margin(games, hca["hca_points"])
    except Exception as exc:
        payload = {"status": "blocked", "generated_at": now_iso(), "training_games": len(games),
                   "hca": hca, "reason": f"fit failed: {exc}", "projections": []}
        write_json(PROJECTIONS, payload)
        run.step("fit estimators", False, str(exc))
        run.finish()
        return payload

    oos = walk_forward_ratings(games, hca["hca_points"], refit_every=getattr(args, "refit", 5))
    probs = {row["game_id"]: row["p_model"] for row in oos if row.get("p_model") is not None}
    luck_payload = {}
    if probs:
        luck_payload = models_luck(games, probs)

    metrics = backtest.evaluate_predictions(
        [{"ts": g["date"], "p_model": r["p_model"], "p_market": None,
          "outcome": 1 if r["home_win"] else 0, "price": None}
         for g, r in zip([g for g in games if g["game_id"] in probs],
                         [r for r in oos if r.get("p_model") is not None])],
        min_edge=99)  # no bets: this run measures calibration only
    metrics["market_baseline_note"] = ("No stored historical Kalshi price series exists yet, so the "
                                       "market baseline log-loss cannot be computed. The bet gate stays "
                                       "closed until it can.")
    write_json(BACKTESTS, {
        "generated_at": now_iso(), "status": "model-only",
        "walk_forward": {"folds": 0, "method": "expanding window, refit every %d games" % getattr(args, "refit", 5)},
        "metrics": metrics, "oos_rows": len(oos),
        "note": "out-of-sample probabilities from official completed games; no market prices",
    })
    write_json(LUCK, luck_payload or {"teams": [], "reason": "no out-of-sample probabilities"})

    slate = read_json(SLATE) or {}
    by_event = markets_by_event()
    results = read_json(RESULTS) or {"games": []}
    verified_ids = {g["game_id"] for g in results.get("games", []) if g.get("verified")}
    projections = []
    for game in slate.get("upcoming", []):
        if game.get("game_id") in verified_ids:
            continue
        try:
            a = est_a.project(game["home_tricode"], game["away_tricode"])
            b = est_b.project(game["home_tricode"], game["away_tricode"])
        except KeyError:
            continue
        disagreement = abs(a["home_win_prob"] - b["home_win_prob"])
        market = _match_market(by_event, game)
        implied = market.get("implied_probability") if market else None
        blend = models.blend_with_market(
            (a["home_win_prob"] + b["home_win_prob"]) / 2, implied,
            model_weight=0.0) if implied is not None else None
        projections.append({
            "game_id": game["game_id"],
            "date": game.get("game_date"),
            "tip_utc": game.get("game_datetime_utc"),
            "arena": game.get("arena"),
            "home": game["home_tricode"],
            "away": game["away_tricode"],
            "event_ticker": market.get("event_ticker") if market else None,
            "team_tricode": game["home_tricode"],
            "estimate_a": a,
            "estimate_b": b,
            "disagreement": round(disagreement, 4),
            "blend": blend,
            "blend_weight": 0.0,
            "blend_note": ("market-anchored weight must be measured on stored out-of-sample market "
                           "prices; until then the blend is the price itself (weight 0.0 on the model)"),
            "market": market,
            "edge_vs_market": (round(blend - implied, 4) if blend is not None and implied is not None else None),
            "rest_home": rest_features(slate.get("completed", []) + slate.get("upcoming", []),
                                       game["home_tricode"], game.get("game_date", "")),
            "rest_away": rest_features(slate.get("completed", []) + slate.get("upcoming", []),
                                       game["away_tricode"], game.get("game_date", "")),
        })
    payload = {
        "status": "projection-ready",
        "generated_at": now_iso(),
        "training_games": len(games),
        "hca": hca,
        "estimators": {
            "a": {"kind": "component (offense/defense)", "residual_sd": round(est_a.residual_sd, 2),
                  "teams": len(est_a.teams)},
            "b": {"kind": "margin/power (recency-weighted)", "residual_sd": round(est_b.residual_sd, 2),
                  "teams": len(est_b.teams)},
        },
        "disagreement_headline": ("confidence = |p_estimator_a - p_estimator_b|; the blend is shown "
                                  "underneath and never replaces the disagreement"),
        "projections": projections,
    }
    write_json(PROJECTIONS, payload)
    run.step("projections", True, f"{len(projections)} slate games projected")
    run.finish()
    return payload


def models_luck(games: list[dict], probs: dict[str, float]) -> dict:
    from .luck import team_luck
    rows = [{"game_id": g["game_id"], "date": g["date"], "home": g["home"], "away": g["away"],
             "home_score": g["home_score"], "away_score": g["away_score"]} for g in games]
    return team_luck(rows, probs, band=config.LUCK_BAND_Z)


def walk_forward_ratings(games: list[dict], hca: float, *, refit_every: int = 5) -> list[dict]:
    """Out-of-sample home-win probabilities: fit only on games before each prediction."""
    rows: list[dict] = []
    model = None
    for i, game in enumerate(games):
        if i < config.MIN_GAMES_FOR_RATING:
            rows.append({"game_id": game["game_id"], "p_model": None})
            continue
        if model is None or i % refit_every == 0:
            history = games[:i]
            try:
                model = models.fit_margin(history, hca)
            except Exception:
                rows.append({"game_id": game["game_id"], "p_model": None})
                continue
        try:
            proj = model.project(game["home"], game["away"])
            p = proj["home_win_prob"]
        except Exception:
            p = None
        rows.append({"game_id": game["game_id"], "p_model": p,
                     "home_win": game["home_score"] > game["away_score"],
                     "margin": game["home_score"] - game["away_score"]})
    return rows


def _match_market(by_event: dict, game: dict) -> dict | None:
    for event, markets in by_event.items():
        parsed = settle_mod.parse_event_ticker(event)
        if not parsed:
            continue
        if parsed["date"] != (game.get("game_date") or "")[:10]:
            continue
        if {parsed["home"], parsed["away"]} != {game["home_tricode"], game["away_tricode"]}:
            continue
        for m in markets:
            side = parsed.get("side")
            title = f"{m.get('title','')} {m.get('yes_sub_title','')}".lower()
            home_name = (game.get("home_team") or "").lower()
            if side == game["home_tricode"] or (home_name and home_name in title):
                row = dict(m)
                row["side_team"] = game["home_tricode"]
                return row
    return None


# --------------------------------------------------------------------------------------------
# settle
# --------------------------------------------------------------------------------------------
def cmd_settle(args) -> dict:
    run = Run("settle")

    def _results() -> str:
        board, meta = nba.fetch_scoreboard()
        run.prov["nba scoreboard"] = meta
        if not board:
            raise RuntimeError(meta.get("error") or "scoreboard unavailable")
        merged = settle_mod.merge_results(RESULTS, board["games"], source=config.NBA_SCOREBOARD)
        return f"{merged['total']} verified games stored, {len(merged['rejected'])} withheld"

    run.guard("refresh official finals", _results, source=config.NBA_SCOREBOARD)

    results = (read_json(RESULTS) or {}).get("games", [])
    markets = (read_json(MARKETS) or {}).get("markets", [])
    market_results: dict[str, dict] = {}
    for m in markets:
        info = settle_mod.resolve_market_settlement(m, results)
        if m.get("result") in ("yes", "no"):
            info = {**info, "kalshi_result": m["result"],
                    "cross_check": ("agrees" if info.get("result") == m["result"] else
                                    "MISMATCH between Kalshi result and official final")}
            if info.get("result") is None:
                info["result"] = m["result"]
                info["verified"] = False
        if info.get("result"):
            market_results[m["ticker"]] = info
    write_json(DATA / "settlements.json", {
        "generated_at": now_iso(),
        "markets": market_results,
        "note": ("official_box_score = quarter-verified NBA final; exchange_resolution = Kalshi's own "
                 "settlement, which resolves on the official final but is not independently "
                 "re-verified here")})

    state = paper.load_state(PORTFOLIO)
    settled = paper.settle_state(state, market_results)
    paper.save_state(PORTFOLIO, state)
    run.step("paper settlement", True, f"{settled['count']} positions settled")

    entries = ledger.load_chain(LEDGER_LOG)
    settled_picks = 0
    for entry in entries:
        if entry.get("kind") != "pick":
            continue
        ticker = entry["record"].get("market_ticker")
        info = market_results.get(ticker)
        if not info:
            continue
        truth_source = "official_box_score" if info.get("verified") else "exchange_resolution"
        if not info.get("verified") and info.get("kalshi_result") not in ("yes", "no"):
            continue
        already = any(e.get("kind") == "settle" and e["record"].get("pick_id") == entry["record"]["pick_id"]
                      for e in entries)
        if already:
            continue
        # A YES pick wins when the market resolved yes; a NO pick wins when it resolved no.
        ledger.settle_pick(LEDGER_LOG, pick_id=entry["record"]["pick_id"],
                           result=info["result"],
                           official_score={"game_id": info.get("game_id"),
                                           "home_team": info.get("home_team"),
                                           "away_team": info.get("away_team"),
                                           "home_score": info.get("home_score"),
                                           "away_score": info.get("away_score"),
                                           "home_quarters": info.get("home_quarters"),
                                           "away_quarters": info.get("away_quarters")},
                           note=(info.get("rule") if info.get("verified")
                                 else "settled from the exchange resolution; official box score not re-fetched"),
                           truth_source=truth_source)
        settled_picks += 1
    entries = ledger.load_chain(LEDGER_LOG)
    verification = ledger.verify_chain(entries)
    write_json(DATA / "ledger.json", {
        "generated_at": now_iso(),
        "verification": verification,
        "entries": entries[-200:],
        "picks": list(ledger.pick_state(entries).values()),
        "note": "each pick hash was published before tip; settlement entries follow their pick",
    })
    run.step("ledger settlement", True, f"{settled_picks} picks settled; chain ok={verification['ok']}")
    run.finish()
    return {"settled": settled["count"], "chain_ok": verification["ok"]}


# --------------------------------------------------------------------------------------------
# paper
# --------------------------------------------------------------------------------------------
def cmd_paper(args) -> dict:
    run = Run("paper")
    state = paper.load_state(PORTFOLIO)
    if not state.get("created_at") or "starting_cash_cents" not in state:
        state = paper.new_state()

    specs = strategies.STRATEGY_SPECS
    frozen = []
    for spec in specs:
        frozen.append(strategies.preregister(spec))
    run.step("pre-registration", all(f["status"] in ("frozen", "already frozen") for f in frozen),
             f"{sum(1 for f in frozen if f['status'] == 'frozen')} newly frozen, "
             f"{sum(1 for f in frozen if f['status'] == 'already frozen')} already frozen",
             source="data/preregistrations/*.json")

    projections = (read_json(PROJECTIONS) or {}).get("projections", [])
    luck = read_json(LUCK) or {}
    context = {
        "projections": projections,
        "markets_by_event": markets_by_event(),
        "luck": luck,
        "bankroll_cents": state.get("cash_cents", 0),
        "decision_time": now_iso(),
    }
    generated = strategies.generated_picks(context)
    all_picks = [p for g in generated.values() for p in g["picks"]]
    run.step("signal generation", True,
             f"{len(all_picks)} candidates across {len(generated)} strategies")

    # Seal every pick before any order is attempted.
    published = 0
    for pick in all_picks:
        entries = ledger.load_chain(LEDGER_LOG)
        if any(e.get("kind") == "pick" and e["record"].get("pick_id") == pick["pick_id"]
               for e in entries):
            continue
        spec = strategies.spec_by_id(pick["strategy_id"]) or {}
        pre = strategies.preregistration_status(spec) if spec else {"hash": None}
        pick = {**pick, "settlement_rule": spec.get("settlement_rule"),
                "preregistration_hash": pre.get("hash")}
        try:
            ledger.publish_pick(LEDGER_LOG, pick)
            published += 1
        except Exception as exc:
            run.step(f"seal pick {pick.get('pick_id')}", False, "refused", error=str(exc))
    run.step("ledger sealing", True, f"{published} picks sealed before execution")

    intents = paper.plan_orders(all_picks, state)
    broker, note = paper.broker_from_env()
    if broker is not None:
        try:
            preflight = broker.preflight()
            paper.reconcile_with_account(state, preflight["balance"])
            run.step("demo account preflight", True,
                     f"balance ${(preflight['balance'].get('balance_dollars') or 0):.2f}")
        except Exception as exc:
            run.step("demo account preflight", False, "account unavailable", error=str(exc)[:300])
            broker = None
    if broker is not None:
        outcome = paper.execute_intents(state, intents, broker)
        state["mode"] = "paper-demo"
        state["reason"] = note
    else:
        quotes = {}
        for m in (read_json(MARKETS) or {}).get("markets", []):
            quotes[m["ticker"]] = {"yes_ask": m.get("yes_ask"), "yes_bid": m.get("yes_bid"),
                                   "no_bid": m.get("no_bid"),
                                   "retrieved_at": m.get("updated_time"),
                                   "source": "stored market snapshot"}
        outcome = paper.execute_intents(state, intents, paper.QuoteBroker(quotes))
        state["mode"] = "simulation"
        state["status"] = "simulation"
        state["reason"] = note + "; simulated fills are labelled and never pooled with demo fills"
    paper.mark_to_market(state, {m["ticker"]: m for m in
                                 (read_json(MARKETS) or {}).get("markets", [])})
    paper.save_state(PORTFOLIO, state)
    run.step("execution", True,
             f"{outcome['filled']} filled / {outcome['rejected']} rejected via {outcome['broker']}; "
             f"mode={state['mode']}")

    perf = paper.performance(state)
    write_json(PORTFOLIO, {**state, "performance": perf})
    entries = ledger.load_chain(LEDGER_LOG)
    write_json(DATA / "ledger.json", {
        "generated_at": now_iso(),
        "verification": ledger.verify_chain(entries),
        "entries": entries[-200:],
        "picks": list(ledger.pick_state(entries).values()),
        "note": "each pick hash was published before tip; settlement entries follow their pick",
    })
    write_json(DATA / "picks.json", {"generated_at": now_iso(), "by_strategy": generated,
                                     "total": len(all_picks)})
    run.finish()
    return {"picks": len(all_picks), "filled": outcome["filled"], "mode": state["mode"]}


# --------------------------------------------------------------------------------------------
# build (site bundles)
# --------------------------------------------------------------------------------------------
def cmd_build(args) -> dict:
    run = Run("build")
    prov = read_json(PROVENANCE) or {}
    results = read_json(RESULTS) or {"games": []}
    markets = read_json(MARKETS) or {"markets": []}
    portfolio = read_json(PORTFOLIO) or paper.new_state()
    perf = paper.performance(portfolio)
    ledger_data = read_json(DATA / "ledger.json") or {"verification": {"ok": None, "entries": 0}}
    entries = ledger.load_chain(LEDGER_LOG)
    prereg = [strategies.preregistration_status(s) for s in strategies.STRATEGY_SPECS]
    stats = read_json(STATS) or {}
    slate = read_json(SLATE) or {}
    injuries = read_json(INJURIES) or {}
    games = training_games()

    stats_probe = None
    for measure in ("Base", "Opponent", "Advanced"):
        meta = (stats or {}).get("probes", {}).get(measure, {}).get("meta")
        if meta:
            stats_probe = meta
            break
    bundle = gates.default_gate_bundle(
        market_meta=prov.get("kalshi markets"),
        scoreboard_meta=prov.get("nba scoreboard"),
        schedule_meta=prov.get("nba schedule"),
        injury_meta=prov.get("nba injury report index"),
        stats_meta=stats_probe,
        results=results.get("games", []),
        portfolio=({"status": "ok", "cash_drift_cents": portfolio.get("cash_drift_cents")}
                   if (portfolio.get("account") and portfolio.get("status") == "ok")
                   else {"status": "blocked",
                         "reason": portfolio.get("reason") or "no demo-account snapshot on this runner"}),
        has_key_id=bool(config.KALSHI_KEY_ID), has_key=bool(config.KALSHI_KEY_PEM),
        ratings_n=len(games),
        bets_n=perf.get("resolved_trades", 0),
    )
    runlog = read_json(RUNLOG) or {"runs": []}
    status = {
        "generated_at": now_iso(),
        "environment": config.KALSHI_ENV,
        "gates": bundle["gates"],
        "surfaces": bundle["surfaces"],
        "gates_passed": bundle["passed"],
        "gates_total": bundle["total"],
        "thresholds": bundle["thresholds"],
        "feeds": site_data.feed_rows(prov),
        "last_run": (runlog.get("runs") or [None])[0],
        "runs": runlog.get("runs", [])[:8],
        "counts": {
            "markets": len(markets.get("markets", [])),
            "verified_results": len([g for g in results.get("games", []) if g.get("verified")]),
            "training_games": len(games),
            "injury_reports_stored": len(injuries.get("reports", [])),
            "injury_rows_parsed": len(injuries.get("latest_parse", [])),
            "preregistered": sum(1 for p in prereg if p.get("frozen")),
            "ledger_entries": len(entries),
            "resolved_trades": perf.get("resolved_trades", 0),
            "upcoming_games": slate.get("counts", {}).get("upcoming", 0),
        },
        "policy": config.POLICY_NOTES,
        "environment_notes": [
            "Kalshi demo only. No production key is used anywhere in this repository.",
            "The demo private key pasted into the request must be rotated; it is not stored in the repo.",
            "Authenticated steps require KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY repository secrets.",
        ],
    }
    site_data.write_site(DATA, "status.json", status)

    # strategy board with per-strategy gates and evidence
    gates_by_strategy: dict[str, list] = {}
    evidence_by_strategy: dict[str, dict] = {}
    for spec in strategies.STRATEGY_SPECS:
        pre = strategies.preregistration_status(spec)
        ev = (perf.get("by_strategy") or {}).get(spec["id"], {})
        evidence_by_strategy[spec["id"]] = ev
        chain_ok = bool((ledger_data.get("verification") or {}).get("ok"))
        gates_by_strategy[spec["id"]] = [
            {"id": f"{spec['id']}:prereg", "label": "pre-registered before first bet",
             "passed": bool(pre.get("frozen")), "detail": pre.get("hash") or "no freeze file",
             "sources": ["data/preregistrations/"], "blocks": []},
            {"id": f"{spec['id']}:freeze", "label": "frozen definition matches code",
             "passed": pre.get("matches_code") is True,
             "detail": "freeze hash matches current definition" if pre.get("matches_code")
             else "definition changed after freeze: requires a new strategy id",
             "sources": [], "blocks": []},
            {"id": f"{spec['id']}:ledger", "label": "ledger chain intact",
             "passed": chain_ok, "detail": f"{len(entries)} entries verified" if chain_ok
             else "chain verification failed or empty", "sources": ["data/ledger.json"], "blocks": []},
            {"id": f"{spec['id']}:sample", "label": "resolved bets >= promotion gate",
             "passed": ev.get("n", 0) >= config.MIN_BETS_FOR_PROMOTION,
             "detail": f"{ev.get('n', 0)} resolved (need {config.MIN_BETS_FOR_PROMOTION})",
             "sources": [], "blocks": []},
            {"id": f"{spec['id']}:market-baseline", "label": "market baseline measured",
             "passed": False,
             "detail": "no stored historical Kalshi price series yet, so no market log-loss baseline",
             "sources": ["https://docs.kalshi.com/api-reference/market/get-market-candlesticks"],
             "blocks": []},
        ]
    board = strategies.build_strategy_board(gates_by_strategy=gates_by_strategy,
                                            evidence_by_strategy=evidence_by_strategy)
    board["preregistrations"] = [
        {"spec": s["id"], **strategies.preregistration_status(s)} for s in strategies.STRATEGY_SPECS]
    site_data.write_site(DATA, "strategies.json", board)

    site_data.write_site(DATA, "questions.json", site_data.questions_payload(status))
    site_data.write_site(DATA, "suggestions.json", site_data.suggestions_payload())
    site_data.write_site(DATA, "limitations.json", site_data.limitations_payload())
    site_data.write_site(DATA, "sources.json", site_data.sources_payload(prov))
    site_data.write_site(DATA, "exec-summary.json", site_data.exec_summary_payload(status))
    site_data.write_site(DATA, "ledger.json", {
        "generated_at": now_iso(),
        "verification": ledger_data.get("verification"),
        "picks": ledger_data.get("picks", []),
        "entries": ledger_data.get("entries", []),
        "note": ledger_data.get("note"),
    })
    site_data.write_site(DATA, "portfolio.json", {**portfolio, "performance": perf})
    site_data.write_site(DATA, "results.json", results)
    site_data.write_site(DATA, "slate.json", slate)
    site_data.write_site(DATA, "injuries.json", injuries)
    site_data.write_site(DATA, "markets.json", markets)
    series_payload = read_json(SERIES) or {}
    if isinstance(series_payload.get("series"), dict):
        series_payload = series_payload["series"]
    series_payload = {k: v for k, v in series_payload.items() if isinstance(v, dict)}
    site_data.write_site(DATA, "series.json", {"series": series_payload,
                                               "note": "one point per tracked contract per minute"})
    site_data.write_site(DATA, "jumps.json", read_json(DATA / "jumps.json") or
                         {"jumps": [], "threshold": site_data.JUMP_THRESHOLD})
    site_data.write_site(DATA, "backtests.json", read_json(BACKTESTS) or
                         {"status": "not run", "reason": "no completed-game history yet"})
    site_data.write_site(DATA, "luck.json", read_json(LUCK) or
                         {"teams": [], "reason": "no out-of-sample probabilities yet"})
    site_data.write_site(DATA, "projections.json", read_json(PROJECTIONS) or
                         {"status": "not run", "projections": []})
    site_data.write_site(DATA, "settlements.json", read_json(DATA / "settlements.json") or
                         {"markets": {}, "note": "no settled markets yet"})
    write_json(DATA / "manifest.json", site_data.manifest(DATA))
    run.step("site bundles", True,
             f"status, strategies, questions, sources, portfolio, results and 8 more written")
    run.finish()
    return status


# --------------------------------------------------------------------------------------------
# verify / demo / all
# --------------------------------------------------------------------------------------------
def cmd_verify(args) -> dict:
    entries = ledger.load_chain(LEDGER_LOG)
    report = ledger.verify_chain(entries)
    write_json(DATA / "ledger-verification.json", report)
    print(json.dumps(report, indent=2))
    return report


def cmd_demo(args) -> dict:
    """Synthetic UI fixture. Lives in data/demo/ and is never read by the live pages."""
    import math
    import random
    rng = random.Random(7)
    demo_dir = DATA / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)
    now = epoch_s()
    series = {}
    for i, (ticker, start) in enumerate((("DEMO-SYNTHETIC-OKC", 0.85), ("DEMO-SYNTHETIC-SAC", 0.13))):
        pts = []
        price = start
        for t in range(now - 6 * 3600, now, 60):
            price = max(0.02, min(0.98, price + rng.gauss(0, 0.004)))
            if t % 7200 < 60:
                price = max(0.02, min(0.98, price + rng.choice([-0.12, 0.11])))
            pts.append([t, round(price, 4), round(price, 4)])
        series[ticker] = {"points": pts, "synthetic": True}
    jumps = site_data.detect_jumps(series)
    write_json(demo_dir / "series.json", {"synthetic": True, "fixture": "data/demo/series.json",
                                          "series": series})
    write_json(demo_dir / "jumps.json", {
        "synthetic": True,
        "warning": "SYNTHETIC DATA — generated by engine.cli demo for interface testing only. "
                   "Not market data. Not a quote. Never trade from this.",
        "jumps": jumps})
    write_json(demo_dir / "status.json", {"synthetic": True, "note": "synthetic UI fixture"})
    print(f"wrote synthetic fixture: {len(series)} series, {len(jumps)} jumps")
    return {"series": len(series), "jumps": len(jumps)}


def injury_state() -> dict:
    """Load data/injuries.json and guarantee the keys the ingest path appends to."""
    state = read_json(INJURIES)
    if not isinstance(state, dict):
        state = {}
    state.setdefault("reports", [])
    state.setdefault("latest_parse", [])
    state.setdefault("changes", [])
    state["reports"] = [r for r in state["reports"] if isinstance(r, dict)]
    state["latest_parse"] = [r for r in state["latest_parse"] if isinstance(r, dict)]
    state["changes"] = [c for c in state["changes"] if isinstance(c, dict)]
    return state


def _record_stage_failure(stage: str, exc: BaseException) -> None:
    """Publish a failing run instead of leaving the last green record in place."""
    trace = traceback.format_exc()[-4000:]
    entry = {"stage": stage, "type": type(exc).__name__, "message": str(exc)[:500],
             "traceback": trace, "at": now_iso()}
    write_json(DATA / "last_error.json", entry)
    log = read_json(RUNLOG) or {"runs": []}
    log["runs"] = ([{"command": f"all:{stage}", "started_at": now_iso(), "finished_at": now_iso(),
                     "ok": False, "steps": [{"step": stage, "ok": False, "detail": type(exc).__name__,
                                             "source": None, "error": str(exc)[:500],
                                             "ts": now_iso()}], "fatal": entry}]
                   + (log.get("runs") or []))[:40]
    write_json(RUNLOG, log)
    status = read_json(DATA / "status.json") or {}
    status["last_error"] = entry
    write_json(DATA / "status.json", status)


def cmd_all(args) -> dict:
    """Run every stage; on a fatal stage, publish the failure and then exit non-zero."""
    stages = [("ingest", cmd_ingest), ("settle", cmd_settle), ("project", cmd_project),
              ("paper", cmd_paper), ("build", cmd_build)]
    result: dict = {}
    for name, fn in stages:
        try:
            out = fn(args)
            if isinstance(out, dict):
                result = out
        except Exception as exc:
            if args.debug:
                traceback.print_exc()
            _record_stage_failure(name, exc)
            raise SystemExit(f"stage {name} failed: {type(exc).__name__}: {exc}")
    return result


COMMANDS = {
    "ingest": cmd_ingest,
    "seed": cmd_seed,
    "settle": cmd_settle,
    "project": cmd_project,
    "paper": cmd_paper,
    "build": cmd_build,
    "all": cmd_all,
    "verify": cmd_verify,
    "demo": cmd_demo,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="engine.cli", description=__doc__)
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--pages", type=int, default=4, help="max market listing pages to scan")
    parser.add_argument("--days", type=int, default=3, help="slate window in days")
    parser.add_argument("--refit", type=int, default=5, help="walk-forward refit interval (games)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    DATA.mkdir(parents=True, exist_ok=True)
    result = COMMANDS[args.command](args)
    if isinstance(result, dict) and args.command in ("all", "build"):
        print(json.dumps({k: result.get(k) for k in ("gates_passed", "gates_total")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
