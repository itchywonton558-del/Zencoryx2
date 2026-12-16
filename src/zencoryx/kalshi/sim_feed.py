"""Clearly-labeled SIMULATED market feed.

Used ONLY when the live Kalshi API is unreachable (offline sandbox, tests).
Every structure it produces carries `"simulated": True` so no simulated value
can ever be published as a real market value.

Deterministic given `seed`, so tests and backtests are reproducible.
"""
from __future__ import annotations

import datetime as dt
import random
import string
from typing import Any

TEAMS = [
    ("ATL", "Hawks"), ("BOS", "Celtics"), ("BKN", "Nets"), ("CHA", "Hornets"),
    ("CHI", "Bulls"), ("CLE", "Cavaliers"), ("DAL", "Mavericks"), ("DEN", "Nuggets"),
    ("DET", "Pistons"), ("GSW", "Warriors"), ("HOU", "Rockets"), ("IND", "Pacers"),
    ("LAC", "Clippers"), ("LAL", "Lakers"), ("MEM", "Grizzlies"), ("MIA", "Heat"),
    ("MIL", "Bucks"), ("MIN", "Timberwolves"), ("NOP", "Pelicans"), ("NYK", "Knicks"),
    ("OKC", "Thunder"), ("ORL", "Magic"), ("PHI", "76ers"), ("PHX", "Suns"),
    ("POR", "Trail Blazers"), ("SAC", "Kings"), ("SAS", "Spurs"), ("TOR", "Raptors"),
    ("UTA", "Jazz"), ("WAS", "Wizards"),
]

# League-average home win rate is a *measured* input pinned by the model; the
# simulator uses a placeholder so synthetic games look realistic. It is NOT a
# published fact — see model/estimators.py for how it is measured from data.
SIM_HOME_WIN_RATE = 0.585


def _ticker(rng: random.Random, prefix: str) -> str:
    return prefix + "".join(rng.choices(string.ascii_uppercase + string.digits, k=6))


class SimFeed:
    """Synthetic NBA market universe: events, markets, books, candlesticks."""

    def __init__(self, seed: int = 42, now: dt.datetime | None = None):
        self.seed = seed
        self.rng = random.Random(seed)
        self.now = now or dt.datetime(2026, 12, 16, 12, 0, 0, tzinfo=dt.timezone.utc)
        self._events: dict[str, dict] = {}
        self._markets: dict[str, dict] = {}
        self._books: dict[str, dict] = {}
        self._series: dict[str, list[tuple[int, int]]] = {}  # ticker -> [(ts, price_cents)]
        self._build()

    # ------------------------------------------------------------- build
    def _build(self) -> None:
        topics = ["NBA", "NBA-GAMES", "NBA-PLAYER-PROPS"]
        n_games = 8
        for i in range(n_games):
            home, away = self.rng.sample(TEAMS, 2)
            day = self.now + dt.timedelta(days=self.rng.choice([0, 0, 1, 1, 2, 3]))
            day = day.replace(hour=0, minute=0, second=0, microsecond=0)
            ev_ticker = f"NBA-{day:%Y%m%d}-{home[0]}-{away[0]}"
            self._events[ev_ticker] = {
                "event_ticker": ev_ticker,
                "title": f"{away[1]} at {home[1]}",
                "series_ticker": "NBA-GAMES",
                "status": "active",
                "event_type": "single_game",
                "category": "basketball",
                "sub_category": "nba",
                "open_time": int((day - dt.timedelta(days=3)).timestamp()),
                "close_time": int((day + dt.timedelta(hours=5)).timestamp()),
                "results": None,
                "simulated": True,
            }
            # moneyline-style yes/no market: YES = home wins
            ml = _ticker(self.rng, "HOMEREF")
            p_home = SIM_HOME_WIN_RATE + self.rng.uniform(-0.15, 0.30)
            self._add_market(ml, ev_ticker, f"{home[1]} ML (home)",
                             base_price=p_home, kind="moneyline",
                             topic=f"NBA/{home[0]}@{away[0]}", day=day)
            # spread market: YES = home covers listed margin
            sp = _ticker(self.rng, "HOMECOVER")
            margin = self.rng.choice([-11.5, -7.5, -3.5, 3.5, 7.5, 11.5])
            self._add_market(sp, ev_ticker, f"{home[1]} {margin:+.1f}",
                             base_price=self.rng.uniform(0.40, 0.60), kind="spread",
                             topic=f"NBA/{home[0]}@{away[0]}", day=day,
                             meta={"margin": margin})
            # total market
            tot = _ticker(self.rng, "TOTALOVER")
            line = self.rng.choice([213.5, 217.5, 221.5, 225.5, 229.5])
            self._add_market(tot, ev_ticker, f"Over {line}",
                             base_price=self.rng.uniform(0.42, 0.58), kind="total",
                             topic=f"NBA/{home[0]}@{away[0]}", day=day,
                             meta={"line": line})
            # player prop markets
            player = self.rng.choice(TEAMS)[1].split()[0] + " Player"
            for stat in ("Points", "Rebounds", "Assists"):
                pm = _ticker(self.rng, "PROP")
                self._add_market(pm, ev_ticker, f"{player} {stat} O/U",
                                 base_price=self.rng.uniform(0.35, 0.65),
                                 kind="player_prop",
                                 topic=f"NBA/PROPS/{stat.upper()}",
                                 day=day, meta={"stat": stat.lower()})

        # history for backtests: resolved markets over previous ~90 days
        # (every 2 days -> ~45 events, enough joint history for rho >= 30)
        for d in range(90, 0, -2):
            day = self.now - dt.timedelta(days=d)
            home, away = self.rng.sample(TEAMS, 2)
            ev_ticker = f"NBA-{day:%Y%m%d}-{home[0]}-{away[0]}-HIST"
            resolved = self.rng.random() < SIM_HOME_WIN_RATE
            self._events[ev_ticker] = {
                "event_ticker": ev_ticker,
                "title": f"{away[1]} at {home[1]}",
                "series_ticker": "NBA-GAMES",
                "status": "closed",
                "event_type": "single_game",
                "category": "basketball",
                "sub_category": "nba",
                "open_time": int((day - dt.timedelta(days=3)).timestamp()),
                "close_time": int((day + dt.timedelta(hours=5)).timestamp()),
                "results": {"home_won": resolved},
                "simulated": True,
            }
            topic = f"NBA/{home[0]}@{away[0]}"
            ml = _ticker(self.rng, "HISTREF")
            base = SIM_HOME_WIN_RATE + self.rng.uniform(-0.1, 0.1)
            m = self._add_market(ml, ev_ticker, f"{home[1]} ML (home)",
                                 base_price=base, kind="moneyline",
                                 topic=topic, day=day, resolved=True)
            m["result"] = "yes" if resolved else "no"
            m["result_price"] = 100 if resolved else 0
            # spread outcome: home covers more often when home wins (rho > 0)
            sp_t = _ticker(self.rng, "HISTCOVER")
            sp_m = self._add_market(sp_t, ev_ticker, f"{home[1]} cover",
                                    base_price=self.rng.uniform(0.4, 0.6),
                                    kind="spread", topic=topic, day=day,
                                    resolved=True)
            p_cover = 0.62 if resolved else 0.35
            sp_res = self.rng.random() < p_cover
            sp_m["result"] = "yes" if sp_res else "no"
            sp_m["result_price"] = 100 if sp_res else 0
            # total outcome: mildly independent of winner
            tot_t = _ticker(self.rng, "HISTOVER")
            tot_m = self._add_market(tot_t, ev_ticker, "Over",
                                     base_price=self.rng.uniform(0.4, 0.6),
                                     kind="total", topic=topic, day=day,
                                     resolved=True)
            tot_res = self.rng.random() < 0.5
            tot_m["result"] = "yes" if tot_res else "no"
            tot_m["result_price"] = 100 if tot_res else 0

    def _add_market(self, ticker: str, ev: str, title: str, base_price: float,
                    kind: str, topic: str, day: dt.datetime, meta: dict | None = None,
                    resolved: bool = False) -> dict:
        cents = max(1, min(99, int(round(base_price * 100))))
        m = {
            "ticker": ticker,
            "event_ticker": ev,
            "title": title,
            "yes_bid": max(1, cents - self.rng.randint(1, 3)),
            "yes_ask": min(99, cents + self.rng.randint(1, 3)),
            "last_price": cents,
            "volume": self.rng.randint(50, 5000),
            "open_interest": self.rng.randint(100, 9000),
            "status": "resolved" if resolved else "active",
            "kind": kind,
            "topic": topic,
            "close_time": int((day + dt.timedelta(hours=5)).timestamp()),
            "meta": meta or {},
            "simulated": True,
        }
        self._markets[ticker] = m
        self._books[ticker] = self._make_book(cents)
        self._series[ticker] = self._make_series(cents, day)
        return m

    def _make_book(self, mid: int) -> dict:
        bids, asks = [], []
        for i in range(1, 12):
            bp = mid - i
            ap = mid + i
            if bp >= 1:
                bids.append([bp, self.rng.randint(20, 800)])
            if ap <= 99:
                asks.append([ap, self.rng.randint(20, 800)])
        return {"yes_bids": bids, "yes_asks": asks, "simulated": True}

    def _make_series(self, mid: int, day: dt.datetime) -> list[tuple[int, int]]:
        """1-minute candles for 6 hours ending at `now`, with occasional jumps."""
        pts: list[tuple[int, int]] = []
        price = mid
        start = int(self.now.timestamp()) - 6 * 3600
        for i in range(6 * 60):
            ts = start + i * 60
            if self.rng.random() < 0.02:  # ~1% of minutes jump >= 10 cents
                price += self.rng.choice([-1, 1]) * self.rng.randint(10, 18)
            else:
                price += self.rng.choice([-1, 0, 0, 1])
            price = max(1, min(99, price))
            pts.append((ts, price))
        return pts

    # -------------------------------------------------------- API surface
    def get_markets(self, status: str | None = None, series_ticker: str | None = None,
                    event_ticker: str | None = None, limit: int = 100,
                    cursor: str | None = None) -> dict:
        rows = list(self._markets.values())
        if status and status != "resolved":
            rows = [m for m in rows if m["status"] == status]
        if event_ticker:
            rows = [m for m in rows if m["event_ticker"] == event_ticker]
        rows.sort(key=lambda m: -m["volume"])
        return {"markets": rows[:limit], "simulated": True,
                "source": "SIMULATED FEED (not real market data)"}

    def get_event(self, event_ticker: str) -> dict:
        ev = self._events.get(event_ticker)
        if not ev:
            raise KeyError(event_ticker)
        ev = dict(ev)
        ev["markets"] = [m for m in self._markets.values()
                         if m["event_ticker"] == event_ticker]
        return ev

    def get_events(self, limit: int = 50) -> dict:
        return {"events": list(self._events.values())[:limit], "simulated": True}

    def get_orderbook(self, ticker: str, depth: int | None = None) -> dict:
        book = dict(self._books[ticker])
        if depth:
            book["yes_bids"] = book["yes_bids"][:depth]
            book["yes_asks"] = book["yes_asks"][:depth]
        book["ticker"] = ticker
        return book

    def get_candlesticks(self, ticker: str, start_ts: int, end_ts: int,
                         period_interval: str = "1m") -> dict:
        pts = [(ts, p) for ts, p in self._series[ticker]
               if start_ts <= ts <= end_ts]
        if period_interval == "1h":
            buckets: dict[int, list[int]] = {}
            for ts, p in pts:
                b = ts - ts % 3600
                buckets.setdefault(b, []).append(p)
            pts = [(b, vs[-1]) for b, vs in sorted(buckets.items())]
        return {"ticker": ticker, "period_interval": period_interval,
                "candles": [{"ts": ts, "price": p} for ts, p in pts],
                "simulated": True}

    def get_ticker(self, ticker: str) -> dict:
        return dict(self._markets[ticker])

    def get_balances(self) -> dict:
        return {"cash_cents": 1_000_000, "simulated": True}

    def get_positions(self, limit: int = 200) -> dict:
        return {"positions": [], "simulated": True}

    def get_trades(self, limit: int = 200) -> dict:
        return {"trades": [], "simulated": True}

    # ------------------------------------------------------- sharp moves
    def sharp_moves(self, threshold_cents: int = 10) -> list[dict]:
        """Minutes where |Δprice| >= threshold (default $0.10)."""
        out = []
        for ticker, pts in self._series.items():
            for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
                if abs(p1 - p0) >= threshold_cents:
                    out.append({
                        "ticker": ticker,
                        "ts": t1,
                        "from_price": p0 / 100.0,
                        "to_price": p1 / 100.0,
                        "delta": (p1 - p0) / 100.0,
                        "topic": self._markets[ticker]["topic"],
                        "market_title": self._markets[ticker]["title"],
                        # Causal news links can never be auto-verified here:
                        "cause_url": None,
                        "cause_status": "UNVERIFIED — needs manual review",
                        "simulated": True,
                    })
        out.sort(key=lambda r: -abs(r["delta"]))
        return out[:50]
