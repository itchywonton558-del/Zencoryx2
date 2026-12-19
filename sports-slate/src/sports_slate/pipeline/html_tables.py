"""Official HTML table extraction for NCAA box scores, stats, and period flow."""

from __future__ import annotations

from html.parser import HTMLParser
import math
import re
from typing import Optional

from .adapters import ParseError


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._table = None
        self._row = None
        self._cell = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "table":
            if self._table is not None:
                raise ParseError("nested HTML tables are not supported")
            self._table = []
            self._depth = 1
            return
        if self._table is None:
            return
        if tag not in {"img", "br", "input", "meta", "link", "hr", "source", "wbr"}:
            self._depth += 1
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = {"text": [], "hrefs": []}
        elif tag == "a" and self._cell is not None and attributes.get("href"):
            self._cell["hrefs"].append(attributes["href"])
        elif tag == "img" and self._cell is not None and attributes.get("alt"):
            self._cell["text"].append(attributes["alt"])
        elif tag == "br" and self._cell is not None:
            self._cell["text"].append(" ")

    def handle_endtag(self, tag):
        if self._table is None:
            return
        if tag in {"td", "th"} and self._cell is not None:
            self._cell["text"] = " ".join(" ".join(self._cell["text"]).split())
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        self._depth -= 1
        if tag == "table" or self._depth <= 0:
            self.tables.append(self._table)
            self._table = None
            self._row = None
            self._cell = None
            self._depth = 0

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"].append(data)


def extract_tables(html: str) -> list[list[list[dict]]]:
    parser = _TableParser()
    parser.feed(html)
    parser.close()
    if parser._table is not None:
        raise ParseError("unclosed HTML table")
    return parser.tables


def _header_map(row: list[dict]) -> dict[str, int]:
    return {" ".join(cell["text"].upper().split()): index for index, cell in enumerate(row) if cell["text"]}


def extract_records(html: str, required_headers: set[str]) -> list[dict]:
    """Extract rows only from a table with an explicit matching header row."""

    required = {header.upper() for header in required_headers}
    records = []
    for table_index, table in enumerate(extract_tables(html)):
        for header_index, row in enumerate(table):
            headers = _header_map(row)
            if not required <= set(headers):
                continue
            for values in table[header_index + 1 :]:
                if len(values) != len(row):
                    continue
                record = {header: values[index] for header, index in headers.items()}
                record["_table_index"] = table_index
                record["_row_index"] = header_index + 1
                records.append(record)
            break
    if not records:
        raise ParseError(f"no table with required headers: {sorted(required)}")
    return records


def _integer(value: str) -> Optional[int]:
    if not re.fullmatch(r"-?\d+", value.strip()):
        return None
    return int(value)


def _minutes(value: str) -> Optional[float]:
    value = value.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        result = float(value)
        return result if math.isfinite(result) else None
    match = re.fullmatch(r"(\d+):([0-5]\d)", value)
    if match:
        return int(match.group(1)) + int(match.group(2)) / 60
    return None


def parse_ncaa_player_boxscore(html: str, source_url: str, retrieved_at: str) -> dict:
    records = extract_records(html, {"NAME", "MIN", "PTS"})
    players = []
    flags = []
    for record in records:
        name = record["NAME"]["text"].strip()
        if not name or name.upper() in {"TOTAL", "TEAM TOTAL"}:
            continue
        points = _integer(record["PTS"]["text"])
        minutes_raw = record["MIN"]["text"].strip()
        minutes = _minutes(minutes_raw)
        if points is None:
            flags.append({"player": name, "reason": "points are not an integer"})
        if minutes is None and minutes_raw not in {"", "--", "DNP"}:
            flags.append({"player": name, "reason": "unrecognized minutes format"})
        players.append({
            "player_name": name,
            "player_id": None,
            "team": None,
            "team_verified": False,
            "jersey": record.get("NO", {}).get("text") or None,
            "position": record.get("POS", {}).get("text") or None,
            "minutes_raw": minutes_raw or None,
            "minutes": minutes,
            "points": points,
            "rebounds": _integer(record.get("REB", {}).get("text", "")),
            "assists": _integer(record.get("AST", {}).get("text", "")),
            "starter": None,
            "source_url": source_url,
            "retrieved_at": retrieved_at,
            "review_url": (record["NAME"].get("hrefs") or [None])[0],
        })
    if not players:
        raise ParseError("box-score table contained no player rows")
    known_minutes = [player["minutes"] for player in players if player["minutes"] is not None]
    return {
        "status": "descriptive_official_boxscore",
        "players": players,
        "flags": flags,
        "rotation": {
            "players_listed": len(players),
            "players_with_parseable_minutes": len(known_minutes),
            "sum_listed_minutes": sum(known_minutes) if known_minutes else None,
            "starters": None,
            "projected_rotation": None,
            "limitation": "Team labels and starter flags are not inferred from table order; this is not a pregame projection.",
        },
        "source_url": source_url,
        "retrieved_at": retrieved_at,
    }


def period_level_game_flow(away_periods: list[int], home_periods: list[int]) -> dict:
    """Compute lead changes only at period boundaries, not within periods."""

    if not away_periods or len(away_periods) != len(home_periods):
        raise ValueError("equal non-empty period arrays are required")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in away_periods + home_periods):
        raise ValueError("period scores must be non-negative integers")
    away_total = home_total = 0
    leaders = []
    margins = []
    for away, home in zip(away_periods, home_periods):
        away_total += away
        home_total += home
        leaders.append("away" if away_total > home_total else "home" if home_total > away_total else "tied")
        margins.append(away_total - home_total)
    non_tied_leaders = [leader for leader in leaders if leader != "tied"]
    lead_changes = sum(1 for previous, current in zip(non_tied_leaders, non_tied_leaders[1:]) if previous != current)
    return {
        "granularity": "period_boundaries_only",
        "leaders_after_period": leaders,
        "margins_after_period": margins,
        "lead_changes": lead_changes,
        "largest_away_lead": max(0, max(margins)),
        "largest_home_lead": max(0, -min(margins)),
        "final_margin_away_minus_home": margins[-1],
        "within_period_game_flow": None,
        "limitation": "Play-by-play is required for within-period runs, momentum, or rotation effects.",
    }
