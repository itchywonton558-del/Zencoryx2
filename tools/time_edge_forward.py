"""Q1: public GETs only. Monetary values in cents."""
import argparse
import json
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen

URL = 'https://external-api.demo.kalshi.co/trade-api/v2/markets?limit=200&series_ticker=KXNBAGAME&status=open'


def quote(m, ts):
    if m['status'] != 'active' or not m['ticker'].startswith('KXNBAGAME-'):
        return None
    b, a, bs, az = [Decimal(m[k]) for k in ('yes_bid_dollars', 'yes_ask_dollars',
                                          'yes_bid_size_fp', 'yes_ask_size_fp')]
    if not (0 < b < a < 1 and bs.is_finite() and az.is_finite() and min(bs, az) > 0):
        return None
    return dict(t=ts, ticker=m['ticker'], event=m['event_ticker'], bid=float(b*100),
                ask=float(a*100), bidSize=float(bs), askSize=float(az))


def simulate(rows):
    history = defaultdict(list)
    trades = {}
    for q in sorted(rows, key=lambda r: (r['t'], r['ticker'])):
        b, a = Decimal(str(q['bid'])), Decimal(str(q['ask']))
        if a-b > 4 or min(q['bidSize'], q['askSize']) < 1:
            continue
        series = history[q['ticker']]
        t = q['t']
        mid = (a+b)/2
        event = q['event']
        if series and event not in trades:
            prev, price = series[-1]
            if 0 < t-prev <= 25 and abs(mid-price) >= 10:
                trades[event] = dict(ticker=q['ticker'], signal=t, jump=float(mid-price))
        series.append((t, mid))
        trade = trades.get(event)
        if not trade or trade['ticker'] != q['ticker'] or 'exit' in trade:
            continue
        if 'entry' not in trade:
            if 10 <= t-trade['signal'] <= 25:
                trade.update(entry=t, yes=float(a), no=float(100-b))
        elif 300 <= t-trade['entry'] <= 330:
            yes = b - Decimal(str(trade['yes'])) - 4
            no = 100 - a - Decimal(str(trade['no'])) - 4
            trend, fade = (yes, no) if trade['jump'] > 0 else (no, yes)
            trade.update(exit=t, trend=float(trend), fade=float(fade))
    return list(trades.values())


def capture(count):
    rows, errors, universe = [], [], None
    start = time.monotonic()
    for i in range(count):
        if i:
            time.sleep(max(0, start + 15*i - time.monotonic()))
        try:
            with urlopen(URL, timeout=8) as response:
                markets = json.load(response)['markets'][:200]
            ts = time.time()
            if universe is None:
                universe = {m['ticker'] for m in markets}
            for m in markets:
                if m['ticker'] in universe:
                    try:
                        row = quote(m, ts)
                        if row:
                            rows.append(row)
                    except (KeyError, ArithmeticError, TypeError, ValueError):
                        errors.append([i, 'invalid quote'])
        except (OSError, ValueError, KeyError) as exc:
            errors.append([i, type(exc).__name__])
    return dict(source=URL, rows=rows, errors=errors, trades=simulate(rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples', type=int, default=49)
    data = capture(parser.parse_args().samples)
    raw = json.dumps(data, allow_nan=False)
    Path('quotes.json').write_text(raw)
    template = Path('research/time-edge/report.template').read_text()
    Path('report.html').write_text(template.replace('DATA_HERE', raw.replace('<', r'\u003c')))
    print(len(data['rows']), 'quotes;', len(data['trades']), 'signals;', len(data['errors']), 'errors')
    if not data['rows']:
        raise SystemExit('No usable quotes')
