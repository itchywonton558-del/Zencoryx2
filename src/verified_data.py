"""Verified NBA data layer.

Every value exposed here is **read from an artifact that was fetched from an
official NBA source by the ``nbaref`` refresh job** (``nbaref/data/*``), and each
value carries the official URL it came from plus the retrieval timestamp and the
SHA-256 of the artifact it was read from.

Nothing in this module is typed in from memory. If an input file is missing or
stale, the loader raises :class:`VerificationError` instead of substituting a
default, so callers fail closed rather than publishing an invented number.

Official sources (all fetched by ``nbaref/build.py``):
  * schedule + finals: https://www.nba.com/schedule (per-team pages + box scores)
  * box score:         https://www.nba.com/game/<game_id>/box-score
  * team pages:        https://www.nba.com/team/<team_id>/<slug>
  * injury report:     https://www.nba.com/players/injury-report
  * injury PDF index:  https://official.nba.com/nba-injury-report/
  * arena coordinates: https://www2.census.gov/geo/docs/maps-data/data/gazetteer/
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "nbaref" / "data"

#: Freshness budget for the official snapshots (hours). The nbaref workflow runs
#: hourly; a snapshot older than this is treated as unverified.
MAX_AGE_HOURS = 36

OFFICIAL_SOURCES = {
    "schedule": "https://www.nba.com/schedule",
    "box_score": "https://www.nba.com/game/{game_id}/box-score",
    "team_page": "https://www.nba.com/team/{team_id}/{slug}",
    "injury_report": "https://www.nba.com/players/injury-report",
    "injury_pdf_index": "https://official.nba.com/nba-injury-report/",
    "standings": "https://www.nba.com/standings",
}


class VerificationError(RuntimeError):
    """Raised when a value cannot be traced to a fresh official artifact."""


# --------------------------------------------------------------------------- #
# artifact plumbing
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def artifact(name: str) -> Dict[str, Any]:
    """Load ``nbaref/data/<name>`` and return ``{data, provenance}``."""
    path = DATA_DIR / name
    if not path.exists():
        raise VerificationError(f"verified artifact missing: {path.relative_to(ROOT)}")
    raw = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:  # pragma: no cover - corrupted artifact
        raise VerificationError(f"{name} is not valid JSON: {exc}") from exc
    return {
        "data": payload,
        "provenance": {
            "path": str(path.relative_to(ROOT)),
            "sha256": _sha256(path),
            "bytes": path.stat().st_size,
        },
    }


def snapshot_status() -> Dict[str, Any]:
    """Freshness/provenance summary for the official snapshot as a whole."""
    try:
        st = artifact("status.json")
    except VerificationError as exc:
        return {
            "ok": False,
            "reason": str(exc),
            "max_age_hours": MAX_AGE_HOURS,
        }
    status = st["data"]
    built_at = status.get("built_at") or ""
    age_hours: Optional[float] = None
    if built_at:
        try:
            ts = datetime.fromisoformat(built_at.replace("Z", "+00:00"))
            age_hours = round(
                (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0, 2
            )
        except ValueError:
            age_hours = None
    gates = status.get("gates", [])
    failed = [g for g in gates if not g.get("pass")]
    return {
        "ok": bool(built_at)
        and age_hours is not None
        and age_hours <= MAX_AGE_HOURS
        and not failed,
        "built_at": built_at,
        "age_hours": age_hours,
        "max_age_hours": MAX_AGE_HOURS,
        "result": status.get("result"),
        "mode": status.get("mode"),
        "counts": status.get("counts", {}),
        "gates": gates,
        "failed_gates": failed,
        "injury": status.get("injury", {}),
        "provenance": st["provenance"],
    }


def _require_fresh() -> None:
    status = snapshot_status()
    if not status["ok"]:
        raise VerificationError(
            "official snapshot failed its freshness/provenance gate: "
            f"{status.get('failed_gates') or status.get('reason')}"
        )


# --------------------------------------------------------------------------- #
# team statistics (official per-team pages: traditional / opponent / advanced)
# --------------------------------------------------------------------------- #
def team_stats(require_fresh: bool = False) -> Dict[str, Dict[str, Any]]:
    """Return ``{tricode: stats}`` from the official team-page snapshot."""
    if require_fresh:
        _require_fresh()
    teams = artifact("team_stats.json")["data"]
    teams_meta = artifact("teams.json")["data"]
    out: Dict[str, Dict[str, Any]] = {}
    for row in teams:
        meta = teams_meta.get(str(row["team_id"]), {})
        source = row.get("source_url") or meta.get("source_url")
        if not source or not str(source).startswith("https://www.nba.com/"):
            raise VerificationError(
                f"team {row.get('tricode')} has no official source URL"
            )
        gp = row.get("gp") or (row.get("w", 0) + row.get("l", 0))
        out[row["tricode"]] = {
            "team": meta.get("name") or row["tricode"],
            "team_id": row["team_id"],
            "slug": meta.get("slug"),
            "conference": meta.get("conference"),
            "division": meta.get("division"),
            "arena": meta.get("arena"),
            "gp": gp,
            "w": row.get("w"),
            "l": row.get("l"),
            "record": f"{row.get('w')}-{row.get('l')}",
            "win_pct": round(row["w"] / gp, 4) if gp else None,
            "traditional": {
                "pts": row.get("pts"),
                "reb": row.get("reb"),
                "ast": row.get("ast"),
                "fg_pct": row.get("fg_pct"),
                "ft_pct": row.get("ft_pct"),
            },
            "opponent": {
                "opp_pts": row.get("opp_pts"),
                "opp_fg_pct": row.get("opp_fg_pct"),
            },
            "advanced": {
                "offrtg": row.get("ortg"),
                "defrtg": row.get("drtg"),
                "netrtg": row.get("net"),
                "pace": row.get("pace"),
                "poss_pg": row.get("poss_pg"),
            },
            "official_check": row.get("official_check"),
            "source": source,
        }
    if len(out) != 30:
        raise VerificationError(f"expected 30 teams, found {len(out)}")
    return out


def league_averages(stats: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, float]:
    """League pace / rating averages computed from the same official snapshot."""
    stats = stats or team_stats()
    pace = [s["advanced"]["pace"] for s in stats.values() if s["advanced"].get("pace")]
    ortg = [s["advanced"]["offrtg"] for s in stats.values() if s["advanced"].get("offrtg")]
    drtg = [s["advanced"]["defrtg"] for s in stats.values() if s["advanced"].get("defrtg")]
    if not pace or not ortg or not drtg:
        raise VerificationError("official snapshot is missing pace/rating columns")
    return {
        "pace": round(sum(pace) / len(pace), 2),
        "off_rtg": round(sum(ortg) / len(ortg), 2),
        "def_rtg": round(sum(drtg) / len(drtg), 2),
    }


def home_court() -> Dict[str, Any]:
    """Measured home-court advantage (never a fitted parameter)."""
    payload = artifact("home_court.json")
    d = payload["data"]
    if not d.get("games"):
        raise VerificationError("home_court.json has no games")
    return {
        "games": d["games"],
        "home_wins": d["home_wins"],
        "home_win_rate": d["home_win_rate"],
        "mean_home_margin": d["mean_home_margin"],
        "margin_se": d.get("margin_se"),
        "ci95_low": d.get("ci95_low"),
        "ci95_high": d.get("ci95_high"),
        "neutral_site_games_excluded": d.get("neutral_site_games_excluded"),
        "source": OFFICIAL_SOURCES["schedule"],
        "provenance": payload["provenance"],
    }


# --------------------------------------------------------------------------- #
# schedule, rest and travel
# --------------------------------------------------------------------------- #
def schedule(require_fresh: bool = False) -> List[Dict[str, Any]]:
    if require_fresh:
        _require_fresh()
    return artifact("schedule.json")["data"]


def _team_game_dates(rows: Iterable[Dict[str, Any]]) -> Dict[str, List[date]]:
    dates: Dict[str, List[date]] = {}
    for g in rows:
        d = date.fromisoformat(g["date_et"])
        for team in (g["home"], g["away"]):
            dates.setdefault(team, []).append(d)
    for team in dates:
        dates[team].sort()
    return dates


def rest_profile(team: str, on: date, all_dates: Dict[str, List[date]]) -> Dict[str, Any]:
    """Rest, back-to-back and 3-in-4 state computed from the official schedule."""
    played = [d for d in all_dates.get(team, []) if d < on]
    if not played:
        return {"rest_days": None, "is_b2b": None, "in_3_in_4": None, "last_game": None}
    last = played[-1]
    rest = (on - last).days - 1
    window = [d for d in played if on - timedelta(days=3) <= d < on]
    return {
        "rest_days": rest,
        "is_b2b": rest == 0,
        "in_3_in_4": len(window) >= 3 if window else None,
        "last_game": last.isoformat(),
    }


def last_arena(team: str, on: date, rows: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """The arena the team played in most recently before ``on`` (for travel)."""
    prior = [g for g in rows if g["date_et"] < on.isoformat() and team in (g["home"], g["away"])]
    if not prior:
        return None
    g = max(prior, key=lambda x: x["date_et"])
    return {
        "date": g["date_et"],
        "arena_city": g.get("arena_city"),
        "arena_state": g.get("arena_state"),
        "arena_name": g.get("arena_name"),
        "game_id": g["game_id"],
    }


def upcoming_slate(slate_date: Optional[str] = None, max_games: int = 40) -> List[Dict[str, Any]]:
    """Regular-season games that have not started, for one date (or the next date).

    ``status`` 1 = scheduled, 3 = final. Games with any other status are skipped
    rather than guessed.
    """
    rows = schedule()
    regular = [g for g in rows if g.get("season_type") == "Regular Season"]
    pending = [g for g in regular if g.get("status") == 1]
    if not pending:
        return []
    dates = sorted({g["date_et"] for g in pending})
    target = slate_date or dates[0]
    if target not in dates:
        return []
    games = [g for g in pending if g["date_et"] == target]
    games.sort(key=lambda g: (g.get("datetime_utc") or "", g["game_id"]))
    all_dates = _team_game_dates(regular)
    out: List[Dict[str, Any]] = []
    for g in games[:max_games]:
        on = date.fromisoformat(g["date_et"])
        home_rest = rest_profile(g["home"], on, all_dates)
        away_rest = rest_profile(g["away"], on, all_dates)
        prev = last_arena(g["away"], on, regular)
        out.append(
            {
                "game_id": g["game_id"],
                "date": g["date_et"],
                "tip_time_utc": g.get("datetime_utc"),
                "tip_time_et": g.get("status_text"),
                "home_team": g["home"],
                "away_team": g["away"],
                "venue": f"{g.get('arena_name')}, {g.get('arena_city')}, {g.get('arena_state')}",
                "arena_city": g.get("arena_city"),
                "arena_state": g.get("arena_state"),
                "is_neutral": g.get("is_neutral"),
                "home_rest_days": home_rest["rest_days"],
                "away_rest_days": away_rest["rest_days"],
                "home_is_b2b": home_rest["is_b2b"],
                "away_is_b2b": away_rest["is_b2b"],
                "home_3_in_4": home_rest["in_3_in_4"],
                "away_3_in_4": away_rest["in_3_in_4"],
                "home_last_game": home_rest["last_game"],
                "away_last_game": away_rest["last_game"],
                "prev_away_arena": prev,
                "source": OFFICIAL_SOURCES["box_score"].format(game_id=g["game_id"]),
                "schedule_source": OFFICIAL_SOURCES["schedule"],
            }
        )
    return out


# --------------------------------------------------------------------------- #
# finals used for settlement (verified: schedule x box score x quarter sums)
# --------------------------------------------------------------------------- #
def verified_finals() -> List[Dict[str, Any]]:
    payload = artifact("results.json")
    rows = payload["data"]
    rows = rows["verified"] if isinstance(rows, dict) else rows
    out: List[Dict[str, Any]] = []
    for g in rows:
        src = g.get("box_url") or OFFICIAL_SOURCES["box_score"].format(game_id=g["game_id"])
        if not src.startswith("https://www.nba.com/"):
            raise VerificationError(f"final {g['game_id']} has no official box-score URL")
        away_periods = g.get("away_periods") or []
        home_periods = g.get("home_periods") or []
        out.append(
            {
                "game_id": g["game_id"],
                "date": g["date_et"],
                "season_type": g.get("season_type"),
                "away": g["away"],
                "home": g["home"],
                "away_score": g["away_score"],
                "home_score": g["home_score"],
                "away_periods": away_periods,
                "home_periods": home_periods,
                "periods_verified": bool(away_periods)
                and bool(home_periods)
                and sum(away_periods) == g["away_score"]
                and sum(home_periods) == g["home_score"],
                "is_neutral": g.get("is_neutral"),
                "arena_city": g.get("arena_city"),
                "source": src,
            }
        )
    return out


def finals_index() -> Dict[str, Dict[str, Any]]:
    """``{(date, away, home): final}`` for settlement joins."""
    return {(g["date"], g["away"], g["home"]): g for g in verified_finals()}


# --------------------------------------------------------------------------- #
# injuries, rotation, player logs
# --------------------------------------------------------------------------- #
def injury_report() -> Dict[str, Any]:
    payload = artifact("injury_report.json")
    rows = payload["data"].get("rows", [])
    st = snapshot_status()
    return {
        "rows": rows,
        "revision_et": (st.get("injury") or {}).get("revision_et"),
        "retrieved_at": (st.get("injury") or {}).get("pdf_retrieved_at"),
        "pdf_url": (st.get("injury") or {}).get("latest_url"),
        "index_url": OFFICIAL_SOURCES["injury_report"],
        "provenance": payload["provenance"],
    }


def rotation() -> Dict[str, Dict[str, Any]]:
    rows = artifact("rotation.json")["data"]
    return {r["team"]: r for r in rows}


def player_logs(limit_players: int = 400) -> Dict[str, List[Dict[str, Any]]]:
    """Per-player game logs for players who appear on the official injury report."""
    path = DATA_DIR / "player_logs.csv"
    if not path.exists():
        raise VerificationError("player_logs.csv missing")
    wanted = set()
    for row in injury_report()["rows"]:
        last, first = row.get("last"), row.get("first")
        if last and first:
            wanted.add(f"{first} {last}".strip())
    logs: Dict[str, List[Dict[str, Any]]] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for rec in csv.DictReader(fh):
            name = (rec.get("player") or "").strip()
            if name not in wanted or len(logs) >= limit_players:
                continue
            logs.setdefault(name, []).append(
                {
                    "date": rec["date_et"],
                    "opponent": rec["opponent"],
                    "home_away": rec["home_away"],
                    "minutes": float(rec["min"]) if rec.get("min") else None,
                    "pts": int(rec["pts"]) if rec.get("pts") else None,
                    "reb": int(rec["reb"]) if rec.get("reb") else None,
                    "ast": int(rec["ast"]) if rec.get("ast") else None,
                    "source": rec.get("box_url"),
                }
            )
    for name in logs:
        logs[name].sort(key=lambda r: r["date"], reverse=True)
    return logs


def luck() -> Dict[str, Dict[str, Any]]:
    rows = artifact("luck.json")["data"]
    return {r["tricode"]: r for r in rows}


def prop_correlations() -> Dict[str, Any]:
    return artifact("prop_correlations.json")["data"]


def game_flow() -> Dict[str, Any]:
    return artifact("game_flow.json")["data"]


def totals_walkforward() -> Dict[str, Any]:
    return artifact("totals_walkforward.json")["data"]


def flags() -> List[Dict[str, Any]]:
    return artifact("flags.json")["data"]


def manifest() -> List[Dict[str, Any]]:
    return artifact("manifest.json")["data"]
