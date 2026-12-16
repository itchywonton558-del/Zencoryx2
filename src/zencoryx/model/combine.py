"""Combine the two estimators: disagreement is the headline signal.

Rules (from project requirements):
  * Publish disagreement between the two estimators as the PRIMARY confidence
    signal; the blend goes underneath — never a single blended rating headline.
  * Blend weights come from measured out-of-sample log-loss of each estimator
    (lower log-loss -> higher weight), not hand-tuned.
  * Market-anchored prior: final line = w*model + (1-w)*market where w is set
    by measured OOS log-loss of the model vs the market's closing line.
"""
from __future__ import annotations

import math
from typing import Any


def log_loss(p: float, outcome: int) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(outcome * math.log(p) + (1 - outcome) * math.log(1 - p))


def weights_from_log_loss(loss_a: float, loss_b: float) -> dict:
    """Inverse-loss weights: w_a = L_b / (L_a + L_b)."""
    total = loss_a + loss_b
    if total <= 0:
        return {"w_a": 0.5, "w_b": 0.5, "method": "degenerate-equal"}
    return {"w_a": loss_b / total, "w_a_source": "oos_log_loss",
            "w_b": loss_a / total}


def blend_estimators(p_a: float | None, p_b: float | None,
                     loss_a: float | None, loss_b: float | None) -> dict:
    if p_a is None and p_b is None:
        return {"p_blend": None, "disagreement": None,
                "headline": "no estimator available",
                "note": "both estimators unavailable — nothing published"}
    if p_a is None or p_b is None:
        p = p_a if p_a is not None else p_b
        return {"p_blend": p, "disagreement": None,
                "headline": "single estimator only — NOT publishable",
                "note": "requires two independent estimators; disagreement "
                        "cannot be computed"}
    dis = abs(p_a - p_b)
    if loss_a is not None and loss_b is not None:
        w = weights_from_log_loss(loss_a, loss_b)
        p_blend = w["w_a"] * p_a + w["w_b"] * p_b
    else:
        w = {"w_a": 0.5, "w_b": 0.5,
             "method": "equal — OOS log-loss not yet measured"}
        p_blend = 0.5 * (p_a + p_b)
    return {
        "p_blend": p_blend,
        "disagreement": dis,
        # Headline = disagreement (confidence proxy); blend underneath.
        "headline": f"estimator disagreement {dis:.3f}",
        "weights": w,
        "p_elo": p_a, "p_poss": p_b,
    }


def market_anchor(model_p: float, market_p: float,
                  model_oos_log_loss: float | None,
                  market_oos_log_loss: float | None) -> dict:
    """Blend the model line with the market (closing) line; weight by measured
    out-of-sample log-loss of each side. Lower loss -> higher weight."""
    if model_oos_log_loss is None or market_oos_log_loss is None:
        return {"p_anchored": None,
                "note": "OOS log-loss not measured for both sides — anchor "
                        "NOT computed (never hand-weight)",
                "model_p": model_p, "market_p": market_p}
    w_model = market_oos_log_loss / (model_oos_log_loss + market_oos_log_loss)
    p = w_model * model_p + (1 - w_model) * market_p
    return {"p_anchored": p, "w_model": w_model,
            "w_market": 1 - w_model,
            "model_oos_log_loss": model_oos_log_loss,
            "market_oos_log_loss": market_oos_log_loss,
            "model_p": model_p, "market_p": market_p}
