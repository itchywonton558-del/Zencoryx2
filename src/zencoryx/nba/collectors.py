"""Collectors for official NBA data feeds.

Every collector:
  * fetches from the official source registered in provenance.SOURCES,
  * records a ProvenanceRecord (status, sha256, freshness),
  * returns None + failure record when unreachable — NEVER invents values.

Final results settle only after the final score is verified across two official
endpoints (schedule AND boxscore must agree).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from .provenance import (ProvenanceRecord, SOURCES, make_record, sha256_of)

SEASON = "2026-27"

HEADERS = {
    # stats.nba.com and cdn.nba.com require browser-like headers
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36"),
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


class CollectorError(RuntimeError):
    pass


class NbaCollector:
    def __init__(self, timeout: float = 15.0, store_dir: Path | None = None):
        self.timeout = timeout
        try:
            import requests  # lazy: CI test steps run without network deps
        except ImportError as e:
            raise RuntimeError(
                "requests not installed — collectors need "
                "`pip install requests`") from e
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.store_dir = store_dir or (DATA_DIR / "nba")
        self.records: list[ProvenanceRecord] = []

    # ------------------------------------------------------------- helpers
    def _fetch(self, url: str) -> Any:
        try:
            resp = self.session.get(url, timeout=self.timeout)
        except Exception as e:  # noqa: BLE001
            raise CollectorError(f"network: {e}") from e
        if resp.status_code != 200:
            raise CollectorError(f"HTTP {resp.status_code} for {url}")
        try:
            return resp.json()
        except Exception as e:  # noqa: BLE001
            raise CollectorError(f"non-JSON response from {url}: {e}") from e

    def _record(self, feed: str, payload: Any | None, error: str | None = None,
                http_status: int | None = None, notes: str = "") -> ProvenanceRecord:
        now = dt.datetime.now(dt.timezone.utc)
        rec = make_record(feed, payload, now, http_status=http_status,
                          error=error, notes=notes)
        self.records.append(rec)
        return rec

    def _save(self, name: str, payload: Any) -> Path:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        p = self.store_dir / name
        p.write_text(json.dumps(payload, indent=1, default=str))
        return p

    # ---------------------------------------------------------- schedule
    def collect_schedule(self) -> dict | None:
        url = SOURCES["schedule"]["json"]
        try:
            payload = self._fetch(url)
        except CollectorError as e:
            self._record("schedule", None, error=str(e))
            return None
        games = []
        for s in payload.get("league", {}).get("standard", []):
            for g in s.get("games", []):
                ht, vt = g.get("homeTeam", {}), g.get("visitorTeam", {})
                games.append({
                    "game_id": g.get("gameId"),
                    "game_date": g.get("gameDate"),
                    "start_time_utc": g.get("startTimeUtc"),
                    "status": g.get("gameStatus"),          # 1 scheduled, 3 final
                    "status_text": g.get("gameStatusText"),
                    "home": ht.get("teamTricode"),
                    "visitor": vt.get("teamTricode"),
                    "home_score": ht.get("score") or None,
                    "visitor_score": vt.get("score") or None,
                    "home_series": ht.get("seriesWin"),
                    "visitor_series": vt.get("seriesWin"),
                })
        out = {"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "season": SEASON, "source": SOURCES["schedule"]["page"],
               "games": games}
        self._record("schedule", out, http_status=200)
        self._save("schedule.json", out)
        return out

    # ---------------------------------------------------------- standings
    def collect_standings(self) -> dict | None:
        url = (SOURCES["standings"]["json"]
               + "?Season=" + SEASON + "&SeasonType=Regular+Season")
        try:
            payload = self._fetch(url)
        except CollectorError as e:
            self._record("standings", None, error=str(e))
            return None
        rows = []
        try:
            result = payload["resultSets"][0]
            headers = [h.lower() for h in result["headers"]]
            for r in result["rowSet"]:
                row = dict(zip(headers, r))
                rows.append({
                    "team": row.get("teamtricode") or row.get("teamname"),
                    "team_id": row.get("teamid"),
                    "w": row.get("w"),
                    "l": row.get("l"),
                    "pct": row.get("winpct"),
                    "conf": row.get("conference"),
                    "conf_record": row.get("confrecord"),
                    "home_record": row.get("homerecord"),
                    "away_record": row.get("roadrecord"),
                })
        except (KeyError, IndexError) as e:
            self._record("standings", None, error=f"parse error: {e}")
            return None
        out = {"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "season": SEASON, "source": SOURCES["standings"]["page"],
               "rows": rows}
        self._record("standings", out, http_status=200)
        self._save("standings.json", out)
        return out

    # ------------------------------------------------- team stats (3 pages)
    def collect_team_stats(self) -> dict | None:
        feeds = {
            "traditional": ("team_stats_traditional", "Base"),
            "opponent": ("team_stats_opponent", "Opponent"),
            "advanced": ("team_stats_advanced", "Advanced"),
        }
        out: dict[str, Any] = {
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "season": SEASON, "pages": {},
        }
        ok = 0
        for label, (feed, measure) in feeds.items():
            url = (f"https://stats.nba.com/stats/leaguedashteamstats"
                   f"?MeasureType={measure}&Season={SEASON}"
                   f"&SeasonType=Regular+Season&PerMode=PerGame")
            try:
                payload = self._fetch(url)
                result = payload["resultSets"][0]
                headers = [h.lower() for h in result["headers"]]
                rows = [dict(zip(headers, r)) for r in result["rowSet"]]
                page = {"source": SOURCES[feed]["page"], "rows": rows}
                out["pages"][label] = page
                self._record(feed, {"retrieved_at": out["retrieved_at"],
                                    "rows": rows}, http_status=200)
                ok += 1
            except CollectorError as e:
                self._record(feed, None, error=str(e))
            except (KeyError, IndexError) as e:
                self._record(feed, None, error=f"parse error: {e}")
        if ok == 0:
            return None
        self._save("team_stats.json", out)
        return out

    # ---------------------------------------------------------- injuries
    def collect_injuries(self) -> dict | None:
        """Fetch official injury report JSON + PDF, store PDF with timestamp,
        and diff consecutive reports to detect status changes."""
        url = SOURCES["injury_report"]["json"]
        try:
            payload = self._fetch(url)
        except CollectorError as e:
            self._record("injury_report", None, error=str(e))
            return None
        rows = []
        meta = payload.get("meta", {}) or {}
        for inj in payload.get("injuries", []):
            team = inj.get("team", {}) or {}
            players = inj.get("players", []) or []
            for p in players:
                rows.append({
                    "player": p.get("fullName") or p.get("name"),
                    "team": team.get("triCode") or team.get("name"),
                    "status": p.get("status"),
                    "reason": p.get("reason") or p.get("injury"),
                    "report_date": meta.get("date") or inj.get("date"),
                })
        report = {
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "source": SOURCES["injury_report"]["page"],
            "report_date": meta.get("date"),
            "rows": rows,
        }
        # PDF archive + diff (best effort: PDF URL discovered from JSON meta
        # when present; the official page is the human-readable source).
        pdf_url = meta.get("pdfUrl") or payload.get("pdfUrl")
        pdf_diff = None
        if pdf_url:
            pdf_diff = self._archive_and_diff_pdf(pdf_url, rows)
            report["pdf"] = pdf_diff
        self._record("injury_report", report, http_status=200)
        self._save("injuries.json", report)
        return report

    def _archive_and_diff_pdf(self, pdf_url: str, current_rows: list[dict]) -> dict:
        pdf_dir = self.store_dir / "injury_pdfs"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        try:
            resp = self.session.get(pdf_url, timeout=self.timeout)
            resp.raise_for_status()
        except Exception as e:  # noqa: BLE001
            return {"status": "failed", "error": str(e), "url": pdf_url}
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = pdf_dir / f"injury_report_{stamp}.pdf"
        path.write_bytes(resp.content)
        out: dict[str, Any] = {
            "status": "stored", "url": pdf_url, "path": str(path.relative_to(
                path.parents[3] if len(path.parents) > 3 else path.parent)),
            "stored_at": stamp, "sha256": sha256_of(resp.content.hex()),
        }
        # Diff vs previous archived report (text-level status changes)
        pdfs = sorted(pdf_dir.glob("injury_report_*.pdf"))
        if len(pdfs) >= 2:
            prev = pdfs[-2]
            try:
                from pypdf import PdfReader
                def statuses(p: Path) -> dict[str, str]:
                    text = "\n".join((pg.extract_text() or "")
                                     for pg in PdfReader(str(p)).pages)
                    d = {}
                    for line in text.splitlines():
                        m = re.match(r"\s*([A-Z][a-zA-Z.'\- ]{2,40}?)\s{2,}"
                                     r"(Out|Questionable|Probable|Doubtful)"
                                     r"(.*)$", line)
                        if m:
                            d[m.group(1).strip()] = (m.group(2) + m.group(3)).strip()
                    return d
                prev_s, cur_s = statuses(prev), statuses(path)
                changes = []
                for player, st in cur_s.items():
                    old = prev_s.get(player)
                    if old is not None and old != st:
                        changes.append({"player": player, "from": old, "to": st})
                for player, old in prev_s.items():
                    if player not in cur_s:
                        changes.append({"player": player, "from": old,
                                        "to": "REMOVED FROM REPORT"})
                out["diff"] = {"prev": prev.name, "changes": changes}
            except Exception as e:  # noqa: BLE001
                out["diff_error"] = str(e)
        return out

    # ------------------------------------------------------ player gamelogs
    def collect_player_gamelogs(self, player_ids: list[int],
                                limit_per_player: int = 10) -> dict | None:
        """Game logs (minutes, points, rebounds, assists, opponent) for the
        players who appear on the injury report — the required universe."""
        logs: dict[str, Any] = {"retrieved_at": dt.datetime.now(
            dt.timezone.utc).isoformat(),
            "source": SOURCES["player_gamelog"]["page"], "players": {}}
        ok = 0
        for pid in player_ids[:20]:  # bounded work per run
            url = (f"https://stats.nba.com/stats/playergamelog"
                   f"?PlayerID={pid}&Season={SEASON}&SeasonType=Regular+Season")
            try:
                payload = self._fetch(url)
                result = payload["resultSets"][0]
                headers = [h.lower() for h in result["headers"]]
                rows = [dict(zip(headers, r)) for r in result["rowSet"]]
                logs["players"][str(pid)] = rows[:limit_per_player]
                ok += 1
            except CollectorError:
                continue
        if ok == 0:
            self._record("player_gamelog", None,
                         error="all playergamelog requests failed (blocked or offline)")
            return None
        self._record("player_gamelog",
                     {"retrieved_at": logs["retrieved_at"],
                      "n_players": ok}, http_status=200)
        self._save("player_gamelogs.json", logs)
        return logs

    # ------------------------------------------- finals / results feed
    def collect_results(self) -> dict | None:
        """One row per finalized game: date, teams, final score, quarter
        scores. Settlement requires schedule AND boxscore to agree."""
        sched = self.collect_schedule()
        if sched is None:
            return None
        rows = []
        unverified = []
        finals = [g for g in sched["games"] if str(g["status"]) == "3"]
        for g in finals:
            row = {
                "game_id": g["game_id"],
                "date": g["game_date"],
                "visitor": g["visitor"], "home": g["home"],
                "visitor_score": g["visitor_score"],
                "home_score": g["home_score"],
                "quarters": None,
                "verified": False,
                "source_schedule": SOURCES["schedule"]["page"],
                "source_boxscore": SOURCES["boxscore"]["page"].replace(
                    "{gameId}", str(g["game_id"])),
            }
            # Cross-verify with boxscore (also yields quarter scores)
            if g["game_id"]:
                url = ("https://cdn.nba.com/static/json/liveData/boxscore/"
                       f"boxscore_{g['game_id']}.json")
                try:
                    bs = self._fetch(url)
                    game = bs.get("game", {})
                    line = {s.get("teamTricode"): [q.get("score")
                            for q in s.get("linescore", [])]
                            for s in (game.get("visitorTeam", {}),
                                      game.get("homeTeam", {}))}
                    hs = game.get("homeTeam", {}).get("score")
                    vs = game.get("visitorTeam", {}).get("score")
                    if str(hs) == str(g["home_score"]) and \
                            str(vs) == str(g["visitor_score"]):
                        row["verified"] = True
                        row["quarters"] = {
                            "home": line.get(g["home"]),
                            "visitor": line.get(g["visitor"]),
                        }
                        row["boxscore_sha256"] = sha256_of(bs)
                    else:
                        row["mismatch"] = {"boxscore": {"home": hs, "visitor": vs},
                                           "schedule": {"home": g["home_score"],
                                                        "visitor": g["visitor_score"]}}
                except CollectorError as e:
                    row["boxscore_error"] = str(e)
            if row["verified"]:
                rows.append(row)
            else:
                unverified.append(row)
        out = {"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "source": SOURCES["scoreboard"]["page"],
               "verified_finals": rows,
               "unverified_finals": unverified,
               "settlement_rule": ("A game settles only when the schedule feed "
                                   "and the official boxscore agree on both "
                                   "final scores.")}
        self._record("scoreboard",
                     {"retrieved_at": out["retrieved_at"],
                      "n_verified": len(rows), "n_unverified": len(unverified)},
                     http_status=200, notes="boxscore cross-verified per game")
        self._save("results.json", out)
        return out

    # ------------------------------------------------------------- all
    def collect_all(self) -> dict:
        schedule = self.collect_schedule()
        standings = self.collect_standings()
        team_stats = self.collect_team_stats()
        injuries = self.collect_injuries()
        results = self.collect_results()
        return {
            "schedule": schedule, "standings": standings,
            "team_stats": team_stats, "injuries": injuries,
            "results": results, "records": [r.to_dict() for r in self.records],
        }
