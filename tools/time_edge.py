"""Exploratory paired markouts; never treat prints as executable quotes."""
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from statistics import mean


def study(rows):
    tape = defaultdict(dict)
    for r in rows:
        if r['src'] != 'trade-print' or not r['ticker'].startswith('KXNBAGAME-'):
            continue
        t = datetime.fromisoformat(r['quoted_at'].replace('Z', '+00:00'))
        p = Decimal(str(r['price'])) * 100
        if not t.tzinfo or not 0 <= p <= 100:
            raise ValueError('Invalid trade')
        series = tape[r['ticker']]
        series[t] = p if series.get(t, p) == p else None
    events = defaultdict(list)
    signals = 0
    for ticker, series in tape.items():
        points = sorted(series.items())
        for (a, x), (b, y) in zip(points, points[1:]):
            if None in (x, y) or (b-a).total_seconds() > 60 or abs(y-x) < 10:
                continue
            signals += 1
            marks = [p for t, p in points if 300 <= (t-b).total_seconds() <= 360]
            if marks and marks[0] is not None:
                events[ticker.rsplit('-', 1)[0]].append(float((marks[0]-y) * (1 if y>x else -1)))
            break
    scores = [mean(v) for v in events.values()]
    return dict(signals=signals, paired=sum(map(len, events.values())), games=len(scores),
                continuation_cents=mean(scores) if scores else None,
                without_best=mean(sorted(scores)[:-1]) if len(scores)>1 else None)


if __name__ == '__main__':
    with open('data/demo/ticks.jsonl') as f:
        print(json.dumps(study(map(json.loads, f))))
