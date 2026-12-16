"""Two INDEPENDENT estimators of home-win probability.

  A. EloEstimator         — rating differential mapped through the logistic
                            curve. Home-court advantage is PINNED to the
                            measured league home-win rate (never fitted freely).
  B. PossessionEstimator  — expected score = pace x (off + def ratings)/2/100,
                            margin mapped through a fixed logistic scale.

The disagreement |pA - pB| between them is the published headline confidence
signal (see combine.py); the blend is published underneath.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


def measured_home_elo_advantage(home_win_rate: float) -> float:
    """Pin HCA to the measured home-win rate h:
    at equal ratings, P(home) = 1/(1+10^(-H/400)) = h  =>  H = 400*log10(h/(1-h)).
    h must be measured from verified finals, not fitted."""
    if not (0.0 < home_win_rate < 1.0):
        raise ValueError("home_win_rate must be measured in (0,1)")
    return 400.0 * math.log10(home_win_rate / (1.0 - home_win_rate))


@dataclass
class GamePrediction:
    game_id: str
    home: str
    visitor: str
    p_home_elo: float | None = None
    p_home_poss: float | None = None
    p_home_blend: float | None = None
    disagreement: float | None = None
    hca_elo: float | None = None
    expected_margin: float | None = None
    expected_total: float | None = None
    features: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "game_id": self.game_id, "home": self.home, "visitor": self.visitor,
            "p_home_elo": self.p_home_elo, "p_home_poss": self.p_home_poss,
            "p_home_blend": self.p_home_blend,
            "disagreement": self.disagreement, "hca_elo": self.hca_elo,
            "expected_margin": self.expected_margin,
            "expected_total": self.expected_total,
            "features": self.features, "notes": self.notes,
        }


class EloEstimator:
    """Estimator A. State: team -> rating. K-factor configurable, default 20
    (typical for NBA-scale margins expressed in win probability)."""

    name = "elo"

    def __init__(self, ratings: dict[str, float] | None = None,
                 k: float = 20.0, home_win_rate: float | None = None):
        self.ratings = dict(ratings or {})
        self.k = k
        self.hca = (measured_home_elo_advantage(home_win_rate)
                    if home_win_rate else None)

    def predict(self, home: str, visitor: str) -> tuple[float | None, dict]:
        if self.hca is None:
            return None, {"error": "HCA not pinned: measured home-win rate "
                                   "unavailable (needs verified finals)"}
        rh = self.ratings.get(home, 1500.0)
        rv = self.ratings.get(visitor, 1500.0)
        p = 1.0 / (1.0 + 10 ** (-(rh - rv + self.hca) / 400.0))
        return p, {"rating_home": rh, "rating_visitor": rv,
                   "hca_elo": self.hca, "k": self.k}

    def update(self, home: str, visitor: str, home_won: bool) -> None:
        p, _ = self.predict(home, visitor)
        if p is None:
            return
        delta = self.k * ((1.0 if home_won else 0.0) - p)
        self.ratings[home] = self.ratings.get(home, 1500.0) + delta
        self.ratings[visitor] = self.ratings.get(visitor, 1500.0) - delta


class PossessionEstimator:
    """Estimator B. Inputs per team: offensive rating, defensive rating,
    pace. Expected score for home: pace * (ortg_home + drtg_visitor)/2/100.
    Total: sum of both expected scores. Margin -> win prob via logistic
    with fixed scale (NBA margin sd ~ 11.5 pts; flagged as prior constant)."""

    name = "possession"

    def __init__(self, team_stats: dict[str, dict] | None = None,
                 league_pace: float | None = None,
                 margin_scale: float = 11.5):
        # team_stats[tricode] = {"ortg": float, "drtg": float, "pace": float}
        self.team_stats = dict(team_stats or {})
        self.league_pace = league_pace
        self.margin_scale = margin_scale  # prior constant; see flag in report

    def predict(self, home: str, visitor: str) -> tuple[float | None, dict]:
        hs, vs = self.team_stats.get(home), self.team_stats.get(visitor)
        if not hs or not vs:
            return None, {"error": "missing team ratings (needs official "
                                   "advanced/opponent team-stats pages)"}
        pace = self.league_pace or (hs.get("pace", 100.0) + vs.get("pace", 100.0)) / 2
        exp_home = pace * (hs["ortg"] + vs["drtg"]) / 2 / 100.0
        exp_visitor = pace * (vs["ortg"] + hs["drtg"]) / 2 / 100.0
        margin = exp_home - exp_visitor
        p = 1.0 / (1.0 + math.exp(-margin / self.margin_scale))
        return p, {"expected_home_pts": round(exp_home, 2),
                   "expected_visitor_pts": round(exp_visitor, 2),
                   "expected_margin": round(margin, 2),
                   "expected_total": round(exp_home + exp_visitor, 2),
                   "pace": round(pace, 2),
                   "margin_scale": self.margin_scale}


def spread_prob(expected_margin: float, listed_margin: float,
                scale: float = 11.5) -> float:
    """P(home covers listed_margin): logistic on (model margin - listed)."""
    return 1.0 / (1.0 + math.exp(-(expected_margin - listed_margin) / scale))


# Declared prior — total-line dispersion not yet calibrated from official
# data; flagged for calibration before live use.
TOTAL_SCALE_PRIOR = 12.5


def total_prob(expected_total: float, line: float,
               scale: float = TOTAL_SCALE_PRIOR) -> float:
    """P(game total > line): logistic on (model total - line)."""
    return 1.0 / (1.0 + math.exp(-(expected_total - line) / scale))
