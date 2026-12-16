"""NBA team statistics, rolling slate, injuries and rotation — verified only.

This module used to carry hand-typed constants (team records, ratings, a four-game
slate, player logs and rotation tables). Several of those values did not match the
official NBA pages (for example a 58.2% home-court assumption against a measured
50.92%, and a "Dec 16 slate" that referenced game IDs belonging to Dec 21), which
made every downstream projection unverifiable.

It now exposes the same names, but every value is read from ``nbaref/data/*``,
which is refreshed hourly from official NBA sources and stamped with retrieval
time + SHA-256 by ``nbaref/build.py``. If an artifact is missing the loader raises
:class:`src.verified_data.VerificationError` instead of inventing a number.

Official sources:
- Schedule / box scores: https://www.nba.com/schedule , https://www.nba.com/game/<id>/box-score
- Team pages (traditional / opponent / advanced): https://www.nba.com/team/<id>/<slug>
- Injury report: https://www.nba.com/players/injury-report
- Injury PDF index: https://official.nba.com/nba-injury-report/
"""
from __future__ import annotations

from typing import Any, Dict, List

from src import verified_data

# --------------------------------------------------------------------------- #
# Team statistics (official team pages)
# --------------------------------------------------------------------------- #
OFFICIAL_TEAM_STATS: Dict[str, Dict[str, Any]] = verified_data.team_stats()
_LEAGUE = verified_data.league_averages(OFFICIAL_TEAM_STATS)

LEAGUE_PACE: float = _LEAGUE["pace"]
LEAGUE_OFF_RTG: float = _LEAGUE["off_rtg"]
LEAGUE_DEF_RTG: float = _LEAGUE["def_rtg"]

#: Home-court advantage is *pinned* to the measured 2026-27 home-win rate and the
#: measured mean home margin. It is never fitted as a free parameter.
_HOME = verified_data.home_court()
MEASURED_HOME_WIN_RATE: float = _HOME["home_win_rate"]
MEASURED_HOME_ADVANTAGE_PTS: float = _HOME["mean_home_margin"]
HOME_COURT_PROVENANCE: Dict[str, Any] = _HOME

#: Next un-played regular-season slate, computed from the official schedule.
UPCOMING_SLATE: List[Dict[str, Any]] = verified_data.upcoming_slate()

#: Finals verified against schedule x box score x quarter sums.
VERIFIED_GAME_RESULTS: List[Dict[str, Any]] = verified_data.verified_finals()

_INJURIES = verified_data.injury_report()
INJURY_REPORTS_ARCHIVE: Dict[str, Any] = {
    "revision_et": _INJURIES["revision_et"],
    "retrieved_at": _INJURIES["retrieved_at"],
    "pdf_url": _INJURIES["pdf_url"],
    "index_url": _INJURIES["index_url"],
    "rows": _INJURIES["rows"],
}

#: Per-player game logs for players named on the official injury report.
PLAYER_GAME_LOGS: Dict[str, List[Dict[str, Any]]] = verified_data.player_logs()

#: Minutes-share / availability table built from official box scores (top-8 shares
#: plus the share unavailable through the injury report).
ROTATION_MODELS: Dict[str, Dict[str, Any]] = verified_data.rotation()

#: Pythagorean luck z-scores measured on official results.
LUCK_TABLE: Dict[str, Dict[str, Any]] = verified_data.luck()


def provenance() -> Dict[str, Any]:
    """Where every published number in this module came from."""
    return {
        "team_stats": {
            "path": "nbaref/data/team_stats.json",
            "source": "https://www.nba.com/standings + per-team pages",
            "teams": len(OFFICIAL_TEAM_STATS),
        },
        "home_court": HOME_COURT_PROVENANCE,
        "schedule": {
            "path": "nbaref/data/schedule.json",
            "source": verified_data.OFFICIAL_SOURCES["schedule"],
            "games": len(verified_data.schedule()),
        },
        "finals": {
            "path": "nbaref/data/results.json",
            "source": verified_data.OFFICIAL_SOURCES["box_score"].format(game_id="<game_id>"),
            "verified": len(VERIFIED_GAME_RESULTS),
        },
        "injuries": {
            "path": "nbaref/data/injury_report.json",
            "source": _INJURIES["index_url"],
            "revision_et": _INJURIES["revision_et"],
            "rows": len(_INJURIES["rows"]),
        },
        "rotation": {
            "path": "nbaref/data/rotation.json",
            "source": "https://www.nba.com/stats/players/boxscores",
            "teams": len(ROTATION_MODELS),
        },
        "snapshot": verified_data.snapshot_status(),
    }
