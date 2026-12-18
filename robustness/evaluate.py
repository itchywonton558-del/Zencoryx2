#!/usr/bin/env python3
"""Offline, fail-closed evaluator for settled binary predictions. No network or orders."""
import argparse
import datetime as dt
import json
import math
import random
from collections import defaultdict
from urllib.parse import urlparse


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('timestamp must be an ISO 8601 string with timezone')
    try:
        t = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValueError('invalid timestamp') from exc
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError('timestamp must have a timezone')
    return t.astimezone(dt.timezone.utc)


def number(v, name, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
        raise ValueError(f'{name} outside valid range')
    return float(v)


def source(url):
    parsed = urlparse(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('source must be an https URL without credentials')


def evaluate(doc):
    """Evaluate only complete, pre-event, filled and officially settled observations.

    URLs, source claims, and timestamps are not independently authenticated by this
    offline tool. No inferred fills, prices, fees, final results, or event links.
    """
    strategy = doc['strategy']
    frozen = timestamp(strategy['frozen_at'])
    test_start = timestamp(strategy['test_start'])
    if frozen >= test_start:
        raise ValueError('registration must precede test start')
    for field in ('id', 'signal', 'universe', 'settlement_rule', 'freeze_evidence_url'):
        if not isinstance(strategy.get(field), str) or not strategy[field].strip():
            raise ValueError(f'missing strategy {field}')
    source(strategy['freeze_evidence_url'])
    rows = doc['observations']
    if not isinstance(rows, list) or not rows:
        raise ValueError('no observations')
    seen = set()
    days = defaultdict(list)
    losses, baselines, pnl = [], [], []
    for r in rows:
        rid = r['id']
        if not isinstance(rid, str) or not rid or rid in seen:
            raise ValueError('missing or duplicate observation id')
        seen.add(rid)
        observed, start, settled = map(timestamp, (r['observed_at'], r['event_start'], r['settled_at']))
        baseline_at = timestamp(r['baseline_at'])
        if not (frozen < test_start <= observed < start < settled and baseline_at <= observed):
            raise ValueError('invalid chronology')
        for field in ('quote_source', 'fill_source', 'fee_source', 'settlement_source'):
            source(r[field])
        p = number(r['probability'], 'probability', 0, 1)
        baseline = number(r['baseline_probability'], 'baseline_probability', 0, 1)
        price = number(r['fill_price'], 'fill_price', 0, 1)
        fee = number(r['fee_per_contract'], 'fee_per_contract', 0, 1)
        if p in (0, 1) or baseline in (0, 1):
            raise ValueError('probabilities must be strictly between zero and one')
        y = r['outcome']
        if type(y) is not int or y not in (0, 1):
            raise ValueError('outcome must be integer 0 or 1')
        loss = -(y * math.log(p) + (1-y) * math.log1p(-p))
        base_loss = -(y * math.log(baseline) + (1-y) * math.log1p(-baseline))
        result = y - price - fee
        losses.append(loss)
        baselines.append(base_loss)
        pnl.append(result)
        days[start.date().isoformat()].append((result, base_loss-loss))
    # Resampling complete UTC event-day clusters preserves same-day dependence.
    rng = random.Random(1729)
    blocks = list(days.values())
    bootstrap_pnl, bootstrap_skill = [], []
    for _ in range(5000):
        sample = [pair for _ in blocks for pair in rng.choice(blocks)]
        bootstrap_pnl.append(sum(x for x, _ in sample) / len(sample))
        bootstrap_skill.append(sum(y for _, y in sample) / len(sample))
    bootstrap_pnl.sort()
    bootstrap_skill.sort()
    mean = lambda a: sum(a) / len(a)
    lower_pnl, upper_pnl = bootstrap_pnl[125], bootstrap_pnl[4874]
    lower_skill, upper_skill = bootstrap_skill[125], bootstrap_skill[4874]
    failures = []
    if len(rows) < 100:
        failures.append('fewer than 100 settled observations')
    if len(blocks) < 30:
        failures.append('fewer than 30 UTC event-day clusters')
    if lower_pnl <= 0:
        failures.append('95% day-cluster bootstrap lower mean net P&L is not positive')
    if lower_skill <= 0:
        failures.append('95% day-cluster bootstrap lower log-loss improvement is not positive')
    failures.append('independent verification of registration, sources, complete fills, selection and untouched holdout is required')
    return {'strategy_id': strategy['id'], 'observations': len(rows), 'event_day_clusters': len(blocks),
            'mean_net_pnl_per_contract': mean(pnl), 'total_net_pnl_per_contract': sum(pnl),
            'model_log_loss': mean(losses), 'baseline_log_loss': mean(baselines),
            'day_cluster_bootstrap_95_percentile_mean_pnl': [lower_pnl, upper_pnl],
            'day_cluster_bootstrap_95_percentile_log_loss_improvement': [lower_skill, upper_skill],
            'publication_gate': 'blocked', 'gate_reasons': failures,
            'caveat': 'Exploratory statistics, not proof of skill or profitability. Input provenance is not verified.'}


def pair_correlation(pairs):
    """Pearson phi and empirical joint frequency; input must be matched binary pairs."""
    if len(pairs) < 30:
        raise ValueError('at least 30 matched pairs required; no correlation estimate')
    if any(not isinstance(p, list) or len(p) != 2 or any(type(x) is not int or x not in (0, 1) for x in p) for p in pairs):
        raise ValueError('pairs must contain only integer binary outcomes')
    n = len(pairs)
    a = sum(x for x, _ in pairs) / n
    b = sum(y for _, y in pairs) / n
    joint = sum(x*y for x, y in pairs) / n
    denom = math.sqrt(a*(1-a)*b*(1-b))
    if not denom:
        raise ValueError('correlation undefined when a leg has no variation')
    return {'n': n, 'leg_a_rate': a, 'leg_b_rate': b, 'naive_product': a*b,
            'observed_joint_rate': joint, 'rho_implied_joint_probability': a*b + ((joint-a*b)/denom)*denom,
            'fair_unit_payout_price_before_costs': joint, 'pearson_phi': (joint-a*b)/denom,
            'caveat': 'Descriptive in-sample matched pairs only; not a reliable future parlay price.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', help='JSON input file')
    parser.add_argument('--pairs', action='store_true', help='evaluate matched binary outcome pairs instead')
    args = parser.parse_args()
    try:
        with open(args.input, encoding='utf-8') as f:
            data = json.load(f)
        print(json.dumps(pair_correlation(data['pairs']) if args.pairs else evaluate(data), indent=2, allow_nan=False))
    except (KeyError, ValueError, TypeError, OSError, json.JSONDecodeError) as exc:
        parser.exit(2, f'blocked: {exc}\n')


if __name__ == '__main__':
    main()
