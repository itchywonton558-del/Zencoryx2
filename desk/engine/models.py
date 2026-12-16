"""Two independent NBA estimators, pinned home-court advantage, minutes redistribution.

Design decisions (all policy, documented on the site):

1. **Two estimators, never one blend as the headline.**
   * Estimator A ("component") fits team offense and defense separately against opponent defense
     and offense. It is a points-decomposition model.
   * Estimator B ("margin/SRS") fits a single team power rating from home-adjusted point margins with
     recency weights. Different objective, different parameters, different failure modes.
   The published confidence signal is ``|pA - pB|``. The blend is shown underneath.

2. **Home-court advantage is pinned, not fitted.** ``hca_points`` is derived from the measured home
   win rate in the sample via ``sigma * Phi^-1(p_home)`` with ``sigma = HCA_SIGMA_POINTS``. It is
   then removed from the training targets so no free HCA parameter exists to overfit.

3. **Totals are possessions x points-per-possession** when possession data is present; the fallback
   (no possession inputs) is explicitly labelled so a reviewer can see which path produced a number.

4. **Minutes redistribution is explicit** for the top-8 rotation: an unavailable player's minute
   share moves to replacement shares at a stated efficiency ratio, and the team point delta is the
   area between the two. Nothing is imputed silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .config import HCA_SIGMA_POINTS
from .util import clamp, normal_cdf, normal_ppf, mean


# --------------------------------------------------------------------------------------------
# Tiny linear algebra (no numpy in the runtime)
# --------------------------------------------------------------------------------------------
def solve_linear(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting. Raises on singular systems."""
    n = len(a)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise ValueError("singular matrix")
        m[col], m[pivot] = m[pivot], m[col]
        pv = m[col][col]
        for j in range(col, n + 1):
            m[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            factor = m[r][col]
            if factor == 0:
                continue
            for j in range(col, n + 1):
                m[r][j] -= factor * m[col][j]
    return [m[i][n] for i in range(n)]


def ridge_fit(x: Sequence[Sequence[float]], y: Sequence[float], lam: float = 1.0,
              penalize_intercept: bool = False) -> list[float]:
    """Closed-form ridge regression on the normal equations."""
    if not x:
        raise ValueError("empty design matrix")
    k = len(x[0])
    xtx = [[0.0] * k for _ in range(k)]
    xty = [0.0] * k
    for row, target in zip(x, y):
        for i in range(k):
            xty[i] += row[i] * target
            for j in range(k):
                xtx[i][j] += row[i] * row[j]
    for i in range(k):
        if i == 0 and not penalize_intercept:
            continue
        xtx[i][i] += lam
    return solve_linear(xtx, xty)


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


# --------------------------------------------------------------------------------------------
# Home-court advantage pinned to the measured home win rate
# --------------------------------------------------------------------------------------------
def measured_home_win_rate(games: Iterable[dict]) -> tuple[float | None, int]:
    wins = 0
    total = 0
    for g in games:
        hs, as_ = g.get("home_score"), g.get("away_score")
        if hs is None or as_ is None or hs == as_:
            continue
        total += 1
        if hs > as_:
            wins += 1
    return (wins / total if total else None), total


def pinned_hca_points(games: Iterable[dict], sigma: float = HCA_SIGMA_POINTS) -> dict:
    rate, n = measured_home_win_rate(games)
    if rate is None or n < 30:
        return {"home_win_rate": rate, "games": n, "hca_points": None,
                "method": "insufficient sample (needs >= 30 decided games)"}
    hca = sigma * normal_ppf(clamp(rate, 0.01, 0.99))
    return {"home_win_rate": rate, "games": n, "hca_points": round(hca, 3),
            "method": "sigma * Phi^-1(measured home win rate)"}


# --------------------------------------------------------------------------------------------
# Estimator A: component model (offense / defense)
# --------------------------------------------------------------------------------------------
@dataclass
class ComponentModel:
    teams: list[str]
    hca: float
    intercept: float
    offense: dict[str, float]
    defense: dict[str, float]
    residual_sd: float
    games: int
    lam: float = 4.0

    def project(self, home: str, away: str) -> dict:
        if self.hca is None:
            raise ValueError("component model has no pinned HCA")
        off_h = self.offense.get(home)
        def_h = self.defense.get(home)
        off_a = self.offense.get(away)
        def_a = self.defense.get(away)
        if None in (off_h, def_h, off_a, def_a):
            raise KeyError("unknown team in component model")
        half = self.hca / 2.0
        home_pts = self.intercept + half + off_h - def_a
        away_pts = self.intercept - half + off_a - def_h
        margin = home_pts - away_pts
        total = home_pts + away_pts
        return {
            "home_points": round(home_pts, 2),
            "away_points": round(away_pts, 2),
            "margin": round(margin, 2),
            "total": round(total, 2),
            "home_win_prob": round(normal_cdf(margin / max(self.residual_sd, 1e-6)), 4),
            "estimator": "A: component (offense/defense)",
        }


def fit_component(games: Sequence[dict], hca: float, lam: float = 4.0) -> ComponentModel:
    """Fit offense/defense per team with HCA removed from the targets."""
    decided = [g for g in games if g.get("home_score") is not None
               and g.get("away_score") is not None]
    if len(decided) < 2:
        raise ValueError("need at least two games")
    teams = sorted({g["home"] for g in decided} | {g["away"] for g in decided})
    index = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    rows: list[list[float]] = []
    targets: list[float] = []
    for g in decided:
        h, a = g["home"], g["away"]
        # home score: intercept + hca/2 + off[h] - def[a]
        row = [0.0] * (2 * n + 1)
        row[0] = 1.0
        row[1 + index[h]] = 1.0
        row[1 + n + index[a]] = -1.0
        rows.append(row)
        targets.append(g["home_score"] - hca / 2.0)
        # away score: intercept - hca/2 + off[a] - def[h]
        row = [0.0] * (2 * n + 1)
        row[0] = 1.0
        row[1 + index[a]] = 1.0
        row[1 + n + index[h]] = -1.0
        rows.append(row)
        targets.append(g["away_score"] + hca / 2.0)
    beta = ridge_fit(rows, targets, lam=lam)
    offense = {t: beta[1 + i] for t, i in index.items()}
    defense = {t: beta[1 + n + i] for t, i in index.items()}
    model = ComponentModel(teams=teams, hca=hca, intercept=beta[0], offense=offense,
                           defense=defense, residual_sd=12.0, games=len(decided), lam=lam)
    residuals = []
    for g in decided:
        proj = model.project(g["home"], g["away"])
        residuals.append(((g["home_score"] - g["away_score"]) - proj["margin"]) ** 2)
    model.residual_sd = max(4.0, (sum(residuals) / len(residuals)) ** 0.5)
    # Normalise so the league average is zero (keeps ratings interpretable, no free intercept).
    off_mean = mean(offense.values()) or 0.0
    def_mean = mean(defense.values()) or 0.0
    model.intercept += off_mean - def_mean
    model.offense = {t: v - off_mean for t, v in offense.items()}
    model.defense = {t: v - def_mean for t, v in defense.items()}
    return model


# --------------------------------------------------------------------------------------------
# Estimator B: margin/power model with recency weights
# --------------------------------------------------------------------------------------------
@dataclass
class MarginModel:
    teams: list[str]
    hca: float
    power: dict[str, float]
    residual_sd: float
    games: int
    half_life_games: float = 12.0

    def project(self, home: str, away: str) -> dict:
        if self.hca is None:
            raise ValueError("margin model has no pinned HCA")
        if home not in self.power or away not in self.power:
            raise KeyError("unknown team in margin model")
        margin = self.power[home] - self.power[away] + self.hca
        # Totals are not this model's job; it deliberately reports only a margin.
        return {
            "margin": round(margin, 2),
            "home_win_prob": round(normal_cdf(margin / max(self.residual_sd, 1e-6)), 4),
            "total": None,
            "estimator": "B: margin/power (recency-weighted)",
        }


def fit_margin(games: Sequence[dict], hca: float, lam: float = 2.0,
               half_life_games: float = 12.0) -> MarginModel:
    decided = [g for g in games if g.get("home_score") is not None
               and g.get("away_score") is not None]
    if len(decided) < 2:
        raise ValueError("need at least two games")
    teams = sorted({g["home"] for g in decided} | {g["away"] for g in decided})
    index = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    ordered = sorted(decided, key=lambda g: g.get("date") or "")
    rows: list[list[float]] = []
    targets: list[float] = []
    weights: list[float] = []
    for i, g in enumerate(ordered):
        age = len(ordered) - 1 - i
        w = 0.5 ** (age / max(half_life_games, 1e-6))
        row = [0.0] * n
        row[index[g["home"]]] = w ** 0.5
        row[index[g["away"]]] = -(w ** 0.5)
        rows.append(row)
        targets.append((g["home_score"] - g["away_score"] - hca) * (w ** 0.5))
        weights.append(w)
    beta = ridge_fit(rows, targets, lam=lam)
    model = MarginModel(teams=teams, hca=hca, power={t: beta[i] for t, i in index.items()},
                        residual_sd=12.0, games=len(decided), half_life_games=half_life_games)
    residuals = []
    for g in decided:
        proj = model.project(g["home"], g["away"])
        residuals.append(((g["home_score"] - g["away_score"]) - proj["margin"]) ** 2)
    model.residual_sd = max(4.0, (sum(residuals) / len(residuals)) ** 0.5)
    return model


# --------------------------------------------------------------------------------------------
# Possession-based total and rotations
# --------------------------------------------------------------------------------------------
def project_total_from_possessions(possessions: float, home_ppp: float,
                                   away_ppp: float) -> dict:
    """Total = possessions x combined points per possession (explicit, not an average of averages)."""
    if possessions is None or possessions <= 0:
        raise ValueError("possessions must be positive")
    total = possessions * (home_ppp + away_ppp)
    return {
        "possessions": round(possessions, 2),
        "home_ppp": round(home_ppp, 4),
        "away_ppp": round(away_ppp, 4),
        "total": round(total, 2),
        "method": "possessions x (home_ppp + away_ppp)",
    }


@dataclass
class Rotation:
    team: str
    players: list[dict] = field(default_factory=list)
    replacement_ratio: float = 0.85

    def shares(self) -> list[dict]:
        return sorted(self.players, key=lambda p: p.get("minute_share", 0), reverse=True)[:8]

    def redistribute(self, out_players: Iterable[str]) -> dict:
        """Move unavailable players' minute shares to replacements at ``replacement_ratio``.

        ``impact_per_min`` is points added per minute above a replacement-level player. The team
        delta is therefore ``-(impact) * minutes * (1 - replacement_ratio)`` per unavailable player.
        """
        out = {p.lower() for p in out_players}
        top8 = self.shares()
        removed = [p for p in top8 if p["player"].lower() in out]
        remaining = [p for p in top8 if p["player"].lower() not in out]
        freed_share = sum(p.get("minute_share", 0) for p in removed)
        delta_points = 0.0
        details = []
        for p in removed:
            minutes = p.get("minute_share", 0) * 240.0
            impact = p.get("impact_per_min", 0.0)
            delta = -impact * minutes * (1 - self.replacement_ratio)
            delta_points += delta
            details.append({"player": p["player"], "minutes": round(minutes, 1),
                            "impact_per_min": impact, "delta_points": round(delta, 2)})
        # Redistribute freed minutes proportionally to survivors' shares.
        survivor_total = sum(p.get("minute_share", 0) for p in remaining) or 1.0
        new_shares = {p["player"]: round(p.get("minute_share", 0) + freed_share *
                                         (p.get("minute_share", 0) / survivor_total), 4)
                      for p in remaining}
        return {
            "team": self.team,
            "available": [p["player"] for p in remaining],
            "out": [p["player"] for p in removed],
            "freed_minute_share": round(freed_share, 4),
            "delta_points": round(delta_points, 2),
            "replacement_ratio": self.replacement_ratio,
            "new_shares": new_shares,
            "details": details,
        }


def blend_with_market(model_prob: float | None, market_prob: float | None,
                      model_weight: float) -> float | None:
    """Market-anchored prior: weight comes from measured out-of-sample log-loss."""
    if model_prob is None or market_prob is None:
        return None
    w = clamp(model_weight, 0.0, 1.0)
    return w * model_prob + (1.0 - w) * market_prob


def best_blend_weight(pairs: Sequence[tuple[float, float, int]],
                      grid: Sequence[float] | None = None) -> dict:
    """Pick the blend weight minimising log-loss on ``pairs`` of (model_p, market_p, outcome).

    This is how the market-anchored weight is *measured*, not chosen by intuition.
    """
    grid = list(grid or [i / 20 for i in range(21)])
    import math
    best = None
    for w in grid:
        loss = 0.0
        for mp, kp, y in pairs:
            p = clamp(w * mp + (1 - w) * kp, 1e-9, 1 - 1e-9)
            loss += -(y * math.log(p) + (1 - y) * math.log(1 - p))
        loss /= max(len(pairs), 1)
        if best is None or loss < best[1]:
            best = (w, loss)
    return {"weight": round(best[0], 3), "log_loss": round(best[1], 6),
            "n": len(pairs), "method": "grid search on out-of-sample log-loss"}
