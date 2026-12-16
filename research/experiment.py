#!/usr/bin/env python3
"""Offline, research-only binary-contract experiment. Never submits orders."""
import argparse
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def instant(value):
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('timestamps must include timezone')
    return d.astimezone(timezone.utc)


def probability(value, name):
    x = float(value)
    if not math.isfinite(x) or not 0 <= x <= 1:
        raise ValueError(f'{name} must be finite and in [0, 1]')
    return x


def validate_spec(spec):
    required = {'strategy_id', 'created_at', 'universe', 'signal', 'min_edge', 'max_disagreement',
                'fee_per_contract', 'settlement_rule', 'max_contracts_per_pick'}
    if set(spec) != required or any(not isinstance(spec[k], str) or not spec[k].strip() for k in ('strategy_id', 'universe', 'signal', 'settlement_rule')):
        raise ValueError('spec must contain exactly the documented fields and nonempty descriptions')
    instant(spec['created_at'])
    for k in ('min_edge', 'max_disagreement', 'fee_per_contract'):
        probability(spec[k], k)
    n = spec['max_contracts_per_pick']
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError('max_contracts_per_pick must be a positive integer')


def simulate(spec, rows):
    validate_spec(spec)
    seen = set()
    picks = []
    for row in rows:
        ticker = row['ticker'].strip()
        if not ticker or ticker in seen:
            raise ValueError('ticker must be nonempty and unique')
        seen.add(ticker)
        created, observed, tip, resolved = map(instant, (spec['created_at'], row['observed_at'], row['tip_at'], row['resolved_at']))
        if not created <= observed < tip < resolved:
            raise ValueError(f'{ticker}: require preregistration <= observation < tip < resolution')
        p1 = probability(row['estimator_1'], 'estimator_1')
        p2 = probability(row['estimator_2'], 'estimator_2')
        price = probability(row['yes_ask'], 'yes_ask')
        if row['result'] not in ('YES', 'NO'):
            raise ValueError(f'{ticker}: result must be YES or NO')
        # A link is provenance metadata, not evidence that the source was checked.
        source = urlparse(row['result_source'])
        if source.scheme != 'https' or not source.netloc:
            raise ValueError(f'{ticker}: result_source must be an HTTPS URL')
        edge = (p1 + p2) / 2 - price - float(spec['fee_per_contract'])
        disagreement = abs(p1 - p2)
        if edge >= float(spec['min_edge']) and disagreement <= float(spec['max_disagreement']):
            count = spec['max_contracts_per_pick']
            pnl = count * ((1 if row['result'] == 'YES' else 0) - price - float(spec['fee_per_contract']))
            picks.append({'ticker': ticker, 'observed_at': row['observed_at'], 'tip_at': row['tip_at'],
                          'yes_ask': price, 'estimator_1': p1, 'estimator_2': p2,
                          'disagreement': disagreement, 'edge_after_fee': edge, 'contracts': count,
                          'result': row['result'], 'resolved_at': row['resolved_at'],
                          'result_source': row['result_source'], 'pnl': pnl})
    return picks


def make_ledger(spec, picks):
    entries = []
    previous = '0' * 64
    # Research record only: creating this after outcomes is NOT pre-tip publication.
    for pick in picks:
        entry = {'previous_hash': previous, 'spec_hash': digest(spec), 'pick': pick}
        entry['hash'] = digest(entry)
        previous = entry['hash']
        entries.append(entry)
    return entries


def verify_ledger(spec, entries):
    previous = '0' * 64
    for entry in entries:
        if set(entry) != {'previous_hash', 'spec_hash', 'pick', 'hash'}:
            return False
        body = {k: entry[k] for k in ('previous_hash', 'spec_hash', 'pick')}
        if entry['previous_hash'] != previous or entry['spec_hash'] != digest(spec) or entry['hash'] != digest(body):
            return False
        previous = entry['hash']
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spec', type=Path)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--output', type=Path, required=True, help='new file; refuses to overwrite')
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    with args.csv.open(newline='', encoding='utf-8') as f:
        picks = simulate(spec, csv.DictReader(f))
    report = {'warning': 'OFFLINE RESEARCH ONLY: not verified, not live, not orders, not proof of pre-tip publication',
              'spec': spec, 'spec_hash': digest(spec), 'picks': picks,
              'total_pnl': sum(p['pnl'] for p in picks), 'ledger': make_ledger(spec, picks)}
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print(f"{len(picks)} research picks; output {args.output}")


if __name__ == '__main__':
    main()
