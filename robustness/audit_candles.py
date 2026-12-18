#!/usr/bin/env python3
"""Audit a frozen local stratlab candlestick export; never fetch or place orders."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    provenance = data['provenance']
    if provenance.get('period_interval_minutes') != 1:
        raise ValueError('expected one-minute candlesticks')
    series = data['series']
    counts = dict(markets=0, rows=0, adjacent_pairs=0, gaps_over_one_minute=0,
                  missing_periods_within_recorded_span=0, invalid_time_steps=0,
                  close_equals_bid_and_mean_missing=0, positive_spread_rows=0,
                  no_valid_two_sided_quote_rows=0, candidate_index_windows=0,
                  index_windows_with_inexact_elapsed_time=0, jump_signal_windows=0,
                  jump_signal_windows_with_inexact_elapsed_time=0)
    examples = []
    for ticker, payload in series.items():
        pts = payload['points']
        counts['markets'] += 1
        previous = None
        for p in pts:
            if not isinstance(p, list) or len(p) < 8 or type(p[0]) is not int:
                raise ValueError('unexpected point shape or timestamp')
            ts, close, mid, bid, ask, mean = p[:6]
            for x in (close, mid, bid, ask, mean):
                if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not 0 <= x <= 1):
                    raise ValueError('invalid price')
            if close is None:
                raise ValueError('missing normalized close')
            counts['rows'] += 1
            if mean is None and bid is not None and close == bid:
                counts['close_equals_bid_and_mean_missing'] += 1
            if bid is None or ask is None or ask < bid:
                counts['no_valid_two_sided_quote_rows'] += 1
            elif ask > bid:
                counts['positive_spread_rows'] += 1
            if previous is not None:
                delta = ts - previous
                counts['adjacent_pairs'] += 1
                if delta <= 0 or delta % 60:
                    counts['invalid_time_steps'] += 1
                elif delta > 60:
                    counts['gaps_over_one_minute'] += 1
                    counts['missing_periods_within_recorded_span'] += delta // 60 - 1
                    if len(examples) < 5:
                        examples.append({'ticker': ticker, 'previous_end_ts': previous,
                                         'next_end_ts': ts, 'gap_seconds': delta})
            previous = ts
        # Mirror the existing H-Z2 index arithmetic without treating it as a valid fill.
        for i in range(5, len(pts) - 30):
            counts['candidate_index_windows'] += 1
            inexact = pts[i][0] - pts[i-5][0] != 300 or pts[i+30][0] - pts[i][0] != 1800
            counts['index_windows_with_inexact_elapsed_time'] += int(inexact)
            if abs(pts[i][1] - pts[i-5][1]) >= 0.10:
                counts['jump_signal_windows'] += 1
                counts['jump_signal_windows_with_inexact_elapsed_time'] += int(inexact)
    return {
        'input_path': str(path), 'input_sha256': digest(path),
        'retrieved_at_as_recorded': provenance.get('retrieved_at'),
        'market_requests_as_recorded': provenance.get('markets_requested'),
        'fetch_errors_as_recorded': provenance.get('error_count'),
        'counts': counts, 'first_gap_examples': examples,
        'interpretation': [
            'Normalized close may be a bid fallback; the export does not retain a flag identifying which.',
            'A missing mean and a close equal to bid are not proof of a fallback.',
            'Positive quoted spread means midpoint execution is not an immediately executable taker price.',
            'Index windows are not necessarily the same as five and thirty elapsed minutes.',
            'Values are a local snapshot audit, not independent verification of exchange records or evidence of profitability.'
        ],
        'official_candlestick_docs': 'https://docs.kalshi.com/api-reference/market/get-market-candlesticks',
        'official_orderbook_docs': 'https://docs.kalshi.com/api-reference/market/get-market-orderbook'
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.input), indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(2, f'audit blocked: {exc}\n')


if __name__ == '__main__':
    main()
