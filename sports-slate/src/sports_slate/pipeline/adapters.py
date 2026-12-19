"""Strict adapters for observed public response formats.

Unknown layouts fail with a explicit parse error. Fixtures contain only small,
representative structures; live responses are hashed before parsing. No adapter
uses editorial text, search snippets, or displayed category labels as prices.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urljoin, urlparse

from .models import new_game, new_prop_observation, finish_prop_observation, optional_float, parse_timestamp
from .sources import SOURCE_BY_KEY


class ParseError(ValueError):
    pass


def _required(mapping: dict, key: str) -> Any:
    if key not in mapping or mapping[key] is None:
        raise ParseError(f"missing required field: {key}")
    return mapping[key]


def _score(value: Any, allow_zero: bool) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or (number == 0 and not allow_zero):
        return None
    return number


def _iso_utc(value: str) -> str:
    return parse_timestamp(value).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_nba_scoreboard(payload: dict, source_url: str, retrieved_at: str) -> Tuple[List[dict], List[dict]]:
    if not isinstance(payload, dict):
        raise ParseError("NBA payload must be an object")
    scoreboard = _required(payload, "scoreboard")
    games = _required(scoreboard, "games")
    if not isinstance(games, list):
        raise ParseError("NBA games must be a list")
    output: List[dict] = []
    flags: List[dict] = []
    game_date = scoreboard.get("gameDate")
    for raw in games:
        game_id = str(_required(raw, "gameId"))
        game = new_game("nba", game_id, source_url, retrieved_at)
        game["game_date"] = game_date if isinstance(game_date, str) else None
        try:
            game["start_at_utc"] = _iso_utc(_required(raw, "gameTimeUTC"))
        except (ParseError, ValueError) as exc:
            game["verification_notes"].append(f"start time unverified: {exc}")
        away = _required(raw, "awayTeam")
        home = _required(raw, "homeTeam")
        for side, team in (("away", away), ("home", home)):
            game[f"{side}_team"] = " ".join(
                part for part in (team.get("teamCity"), team.get("teamName")) if isinstance(part, str) and part
            ) or None
            game[f"{side}_abbr"] = team.get("teamTricode") if isinstance(team.get("teamTricode"), str) else None
        status_code = raw.get("gameStatus")
        status_text = raw.get("gameStatusText")
        game["status_text"] = status_text if isinstance(status_text, str) else None
        game["status"] = {1: "scheduled", 2: "live", 3: "final"}.get(status_code, "unverified")
        if game["status"] == "unverified":
            game["verification_notes"].append(f"unrecognized NBA gameStatus: {status_code!r}")

        # NBA pregame placeholders are zero. They are not observed results.
        for side, team in (("away", away), ("home", home)):
            allow_zero = game["status"] == "live"
            score = _score(team.get("score"), allow_zero=allow_zero)
            if game["status"] == "final":
                score = _score(team.get("score"), allow_zero=True)
            game[f"{side}_score"] = score
            periods: List[Optional[int]] = []
            raw_periods = team.get("periods")
            if isinstance(raw_periods, list):
                for period in raw_periods:
                    if not isinstance(period, dict) or "score" not in period:
                        game["verification_notes"].append(f"invalid {side} period record")
                        periods = []
                        break
                    period_number = period.get("period")
                    if game["status"] == "scheduled" and (period_number == 0 or period_number is None):
                        continue
                    value = _score(period.get("score"), allow_zero=game["status"] != "scheduled")
                    periods.append(value)
            game["period_scores"][side] = periods

        if game["status"] == "final":
            if game["away_score"] is None or game["home_score"] is None:
                game["verification_notes"].append("final status lacks numeric scores")
            else:
                game["score_provenance"] = "nba_official_single_source_final"
                for side in ("away", "home"):
                    periods = game["period_scores"][side]
                    if periods and any(value is None for value in periods):
                        game["verification_notes"].append(f"{side} period scores incomplete")
                    elif periods and sum(periods) != game[f"{side}_score"]:
                        game["verification_notes"].append(f"{side} period scores do not sum to final score")
        output.append(game)
    return output, flags


class _ScoreboardParser(HTMLParser):
    """Parse only explicit NCAA game/team class hooks, not flattened page text."""

    TEAM_CLASSES = {"scoreboard-team", "game-card-team", "casablanca-game-card__team"}
    GAME_CLASSES = {"scoreboard-game", "game-card", "casablanca-game-card"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.games: List[dict] = []
        self._game: Optional[dict] = None
        self._game_depth = 0
        self._team: Optional[dict] = None
        self._team_depth = 0
        self._capture: Optional[str] = None
        self._capture_depth = 0
        self._text: List[str] = []
        self.current_date: Optional[str] = None
        self._date_depth = 0
        self.flags: List[str] = []

    @staticmethod
    def _classes(attrs: Sequence[Tuple[str, Optional[str]]]) -> set:
        values = dict(attrs).get("class") or ""
        return set(values.split())

    def handle_starttag(self, tag: str, attrs: Sequence[Tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        classes = self._classes(attrs)
        # HTML void elements have no end tag and must not alter nesting depth.
        void = tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
        if not void:
            if self._game is not None:
                self._game_depth += 1
            if self._team is not None:
                self._team_depth += 1
            if self._capture is not None:
                self._capture_depth += 1
            if self._date_depth:
                self._date_depth += 1

        is_date = tag in {"h4", "h5", "h6"} and bool(classes & {"scoreboard__date", "scoreboard-date", "game-date"})
        if is_date and self._game is None:
            self._capture = "date"
            self._capture_depth = 1
            self._text = []
            self._date_depth = 1
            return

        if self._game is None and (classes & self.GAME_CLASSES or attributes.get("data-game-id")):
            href = attributes.get("href") or ""
            game_id = attributes.get("data-game-id")
            self._game = {
                "game_id": game_id,
                "href": href,
                "date": self.current_date,
                "status_parts": [],
                "teams": [],
            }
            self._game_depth = 1
            return

        if self._game is not None and self._team is None:
            if tag == "a" and attributes.get("href") and not self._game.get("href"):
                self._game["href"] = attributes["href"]
                match = re.search(r"/game/(\d+)", attributes["href"])
                if match:
                    self._game["game_id"] = match.group(1)
            team_classes = classes & self.TEAM_CLASSES
            side = None
            if "scoreboard-team--away" in classes or "game-card-team--away" in classes or "away" in classes:
                side = "away"
            elif "scoreboard-team--home" in classes or "game-card-team--home" in classes or "home" in classes:
                side = "home"
            if team_classes and side:
                self._team = {"side": side, "name_parts": [], "rank": None, "score": None, "alt": None}
                self._team_depth = 1
                image_alt = attributes.get("alt")
                if image_alt:
                    self._team["alt"] = image_alt
                return
            status_classes = classes & {
                "scoreboard-game__status",
                "game-card__status",
                "casablanca-game-card__status",
                "game-status",
            }
            if status_classes:
                self._capture = "status"
                self._capture_depth = 1
                self._text = []
                return

        if self._team is not None:
            if tag == "img" and attributes.get("alt") and not self._team.get("alt"):
                self._team["alt"] = attributes["alt"]
            field_classes = {
                "scoreboard-team__name": "name",
                "game-card-team__name": "name",
                "scoreboard-team__score": "score",
                "game-card-team__score": "score",
                "scoreboard-team__rank": "rank",
                "game-card-team__rank": "rank",
            }
            for class_name, field in field_classes.items():
                if class_name in classes:
                    self._capture = f"team_{field}"
                    self._capture_depth = 1
                    self._text = []
                    break

    def handle_endtag(self, tag: str) -> None:
        if self._capture is not None:
            self._capture_depth -= 1
            if self._capture_depth == 0:
                # Separate parser chunks so <br> and adjacent spans cannot glue
                # a time to a timezone or a round label to a clock.
                text = " ".join(" ".join(self._text).split())
                if self._capture == "date":
                    self.current_date = text or None
                elif self._capture == "status" and self._game is not None:
                    if text:
                        self._game["status_parts"].append(text)
                elif self._capture.startswith("team_") and self._team is not None:
                    field = self._capture.split("_", 1)[1]
                    if field == "name" and text:
                        self._team["name_parts"].append(text)
                    elif field in {"score", "rank"}:
                        self._team[field] = text or None
                self._capture = None
                self._text = []
        if self._date_depth:
            self._date_depth -= 1
        if self._team is not None:
            self._team_depth -= 1
            if self._team_depth == 0:
                if self._game is not None:
                    self._game["teams"].append(self._team)
                self._team = None
        if self._game is not None:
            self._game_depth -= 1
            if self._game_depth == 0:
                self.games.append(self._game)
                self._game = None

    def handle_data(self, data: str) -> None:
        if self._capture is not None:
            self._text.append(data)
        elif self._team is not None and data.strip():
            # Only direct team text is a fallback; explicit name fields win.
            if not self._team["name_parts"]:
                self._team["name_parts"].append(data.strip())


def _parse_ncaa_date(value: Optional[str], retrieved_at: str) -> Tuple[Optional[str], Optional[str]]:
    if not value:
        return None, None
    match = re.search(
        r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})",
        value,
    )
    if not match:
        return None, None
    month, day, year = match.groups()
    try:
        date = datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date().isoformat()
    except ValueError:
        return None, None
    return date, None


def _ncaa_start(date: Optional[str], status_text: str, retrieved_at: str) -> Tuple[Optional[str], Optional[str]]:
    match = re.search(r"\b(\d{1,2}:\d{2})\s*(AM|PM)\s*(EST|EDT|ET|CST|CDT|CT|MST|MDT|MT|PST|PDT|PT)\b", status_text, re.I)
    if not match or not date:
        return None, None
    clock, meridiem, zone = match.groups()
    offsets = {
        "EST": -5, "EDT": -4, "ET": -5,  # ET outside DST is flagged below when ambiguous.
        "CST": -6, "CDT": -5, "CT": -6,
        "MST": -7, "MDT": -6, "MT": -7,
        "PST": -8, "PDT": -7, "PT": -8,
    }
    try:
        local = datetime.strptime(f"{date} {clock} {meridiem.upper()}", "%Y-%m-%d %I:%M %p")
    except ValueError:
        return None, None
    zone_upper = zone.upper()
    if zone_upper in {"ET", "CT", "MT", "PT"}:
        # Generic zones are retained as text; UTC is not guessed across DST.
        return None, f"generic timezone {zone_upper} requires explicit offset"
    utc = local.replace(tzinfo=timezone(timedelta(hours=offsets[zone_upper]))).astimezone(timezone.utc)
    return utc.isoformat(timespec="seconds").replace("+00:00", "Z"), None


def parse_ncaa_scoreboard(html: str, source_url: str, retrieved_at: str, sport: str) -> Tuple[List[dict], List[dict]]:
    if sport not in {"ncaa_football", "ncaa_mens_basketball", "ncaa_womens_basketball"}:
        raise ParseError("not an NCAA sport key")
    parser = _ScoreboardParser()
    parser.feed(html)
    parser.close()
    if not parser.games:
        raise ParseError("no recognized NCAA game cards; layout may have changed")
    games: List[dict] = []
    flags: List[dict] = []
    for raw in parser.games:
        game_id = raw.get("game_id")
        if not game_id:
            flags.append({"sport": sport, "reason": "game card missing id", "source_url": source_url})
            continue
        game = new_game(sport, str(game_id), urljoin(source_url, raw.get("href") or "/game/" + str(game_id)), retrieved_at)
        game["source_url"] = source_url
        game["review_url"] = urljoin(source_url, raw.get("href") or "/game/" + str(game_id))
        game["game_date"], _ = _parse_ncaa_date(raw.get("date"), retrieved_at)
        status_text = " ".join(raw.get("status_parts") or [])
        game["status_text"] = status_text or None
        game["start_text"] = status_text or None
        upper = status_text.upper()
        if "FINAL" in upper:
            game["status"] = "final"
        elif "LIVE" in upper or re.search(r"\b(?:1ST|2ND|3RD|4TH|HALFTIME|Q[1-4])\b", upper):
            game["status"] = "live"
        elif re.search(r"\d{1,2}:\d{2}\s*(?:AM|PM)", upper):
            game["status"] = "scheduled"
        else:
            game["verification_notes"].append("unrecognized NCAA status")
        start, start_flag = _ncaa_start(game["game_date"], status_text, retrieved_at)
        game["start_at_utc"] = start
        if start_flag:
            game["verification_notes"].append(start_flag)
        teams = raw.get("teams") or []
        if len(teams) != 2 or {team.get("side") for team in teams} != {"away", "home"}:
            game["verification_notes"].append("expected exactly one away and one home team")
        for team in teams:
            side = team.get("side")
            if side not in {"away", "home"}:
                continue
            name = " ".join(team.get("name_parts") or []) or team.get("alt")
            game[f"{side}_team"] = " ".join(name.split()) if name else None
            rank = _score(team.get("rank"), allow_zero=False)
            game[f"{side}_rank"] = rank
            # NCAA listing order is away then home only when explicit side hooks exist.
            allow_zero = game["status"] in {"live", "final"}
            game[f"{side}_score"] = _score(team.get("score"), allow_zero=allow_zero)
        if game["status"] == "final":
            if game["away_score"] is None or game["home_score"] is None:
                game["verification_notes"].append("final card lacks numeric scores")
            else:
                game["score_provenance"] = "ncaa_official_single_source_final"
        games.append(game)
    return games, flags


class _DraftKingsParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: List[Tuple[str, str]] = []
        self._href: Optional[str] = None
        self._text: List[str] = []
        self.next_data: Optional[str] = None
        self._in_next = False
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: Sequence[Tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self._href = attributes["href"]
            self._text = []
        if tag == "script" and attributes.get("id") == "__NEXT_DATA__" and attributes.get("type") == "application/json":
            self._in_next = True
            self._text = []
        if tag == "title":
            self._in_title = True
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None
            self._text = []
        if tag == "script" and self._in_next:
            self.next_data = "".join(self._text).strip()
            self._in_next = False
            self._text = []
        if tag == "title" and self._in_title:
            self.title = " ".join("".join(self._text).split())
            self._in_title = False
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None or self._in_next or self._in_title:
            self._text.append(data)


def _walk_markets(value: Any, context: Optional[dict] = None) -> Iterable[Tuple[dict, dict]]:
    """Walk embedded JSON while inheriting participant/event/market context.

    Sportsbook payloads commonly place ``participants`` beside a list of offer
    objects rather than inside each outcome. Context inheritance handles that
    layout without associating a player with a neighboring event.
    """

    inherited = dict(context or {})
    if isinstance(value, dict):
        local = dict(inherited)
        participants = value.get("participants")
        if isinstance(participants, list) and participants and isinstance(participants[0], dict):
            participant = participants[0]
            local["player_name"] = participant.get("name") or participant.get("fullName") or local.get("player_name")
            local["player_id"] = participant.get("id") or participant.get("participantId") or local.get("player_id")
            local["team"] = participant.get("team") or participant.get("teamAbbreviation") or local.get("team")
        if "startEventDate" in value or "eventId" in value or "event_id" in value:
            local["event_id"] = value.get("eventId") or value.get("event_id") or value.get("id") or local.get("event_id")
        if "offers" in value and value.get("name"):
            local["stat"] = value["name"]
        elif "offerSubcategory" in value and value.get("name"):
            local["stat"] = value["name"]
        if isinstance(value.get("outcomes"), list):
            yield value, local
        for child in value.values():
            yield from _walk_markets(child, local)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_markets(child, inherited)


def _outcome_price(outcome: dict) -> Tuple[Optional[float], Optional[int]]:
    price = outcome.get("price")
    if not isinstance(price, dict):
        # Also accept a directly embedded flat outcome only when both keys exist.
        price = outcome
    line = optional_float(price.get("line"))
    raw_odds = price.get("oddsAmerican", price.get("americanOdds", price.get("odds")))
    try:
        odds = int(raw_odds) if raw_odds is not None and not isinstance(raw_odds, bool) else None
    except (TypeError, ValueError):
        odds = None
    if odds is not None and (odds == 0 or abs(odds) < 100):
        odds = None
    return line, odds


def parse_draftkings_props(html: str, source_url: str, retrieved_at: str, sport: str) -> Tuple[List[dict], dict]:
    """Extract numeric props only from typed JSON, never from visible labels.

    Returns observations and a coverage report. If the expected embedded data is
    absent, the report says so and observations remain empty/null.
    """

    parser = _DraftKingsParser()
    parser.feed(html)
    parser.close()
    report = {
        "sport": sport,
        "source_url": source_url,
        "retrieved_at": retrieved_at,
        "title": parser.title,
        "embedded_json_present": bool(parser.next_data),
        "numeric_prices_found": 0,
        "player_prop_links": [],
        "prop_category_labels": [],
        "parse_status": "no_embedded_json",
        "warnings": [],
    }
    for href, text in parser.links:
        absolute = urljoin(source_url, href)
        if "/players/" in absolute and text:
            report["player_prop_links"].append({"url": absolute, "label": text})
        if "subcategory=" in absolute:
            report["prop_category_labels"].append(text or absolute)
    report["player_prop_links"] = report["player_prop_links"][:100]
    report["prop_category_labels"] = sorted(set(filter(None, report["prop_category_labels"])))
    if not parser.next_data:
        report["warnings"].append("No numeric line/price inferred from rendered labels")
        return [], report
    try:
        payload = json.loads(parser.next_data)
    except json.JSONDecodeError as exc:
        report["parse_status"] = "invalid_embedded_json"
        report["warnings"].append(f"embedded JSON invalid: {exc.msg}")
        return [], report

    observations: List[dict] = []
    seen = set()
    for node, context in _walk_markets(payload):
        outcomes = node.get("outcomes")
        if not isinstance(outcomes, list) or not outcomes:
            continue
        # Event game lines are not player props; retain only participant markets.
        player_name = context.get("player_name")
        player_id = context.get("player_id")
        if not player_name:
            continue
        stat = context.get("stat") or node.get("name") or node.get("offerSubcategoryName") or node.get("marketName")
        event_id = context.get("event_id") or node.get("eventId") or node.get("event_id")
        for outcome in outcomes:
            if not isinstance(outcome, dict):
                continue
            line, odds = _outcome_price(outcome)
            selection = outcome.get("label") or outcome.get("type") or outcome.get("description")
            if line is None and odds is None:
                continue
            market_id = str(outcome.get("id") or f"{event_id}:{player_id}:{stat}:{selection}:{line}:{odds}")
            if market_id in seen:
                continue
            seen.add(market_id)
            row = new_prop_observation(sport, market_id, source_url, retrieved_at)
            row.update(
                event_id=str(event_id) if event_id is not None else None,
                player_id=str(player_id) if player_id is not None else None,
                player_name=str(player_name),
                team=context.get("team"),
                stat=str(stat) if stat is not None else None,
                selection=str(selection) if selection is not None else None,
                line=line,
                american_odds=odds,
            )
            if line is None or odds is None:
                row["notes"].append("embedded outcome has incomplete numeric line/price")
            try:
                finish_prop_observation(row)
            except ValueError as exc:
                row["price_complete"] = False
                row["verification"] = "flagged"
                row["notes"].append(str(exc))
            observations.append(row)
    report["numeric_prices_found"] = len(observations)
    report["parse_status"] = "parsed" if observations else "no_numeric_participant_outcomes"
    if not observations:
        report["warnings"].append("Embedded JSON did not yield a complete participant outcome structure")
    return observations, report


def parse_draftkings_coverage(html: str, source_url: str, retrieved_at: str, sport: str) -> dict:
    """Record public navigation/coverage without manufacturing prop prices."""

    _, report = parse_draftkings_props(html, source_url, retrieved_at, sport)
    return report


def normalize_team_name(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = value.casefold().replace("&", " and ")
    text = re.sub(r"\[[Ww]\]", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    # Do not collapse "State" into another school's name. Abbreviations are
    # resolved only by explicit aliases below; ambiguous matches fail closed.
    tokens = [token for token in text.split() if token != "the"]
    return " ".join(tokens) or None


TEAM_ALIASES = {
    "nba": {
        "ny knicks": "nyk", "new york knicks": "nyk",
        "was wizards": "was", "washington wizards": "was",
        "okc thunder": "okc", "oklahoma city thunder": "okc",
        "cha hornets": "cha", "charlotte hornets": "cha",
        "gs warriors": "gsw", "golden state warriors": "gsw",
        "tor raptors": "tor", "toronto raptors": "tor",
    },
    "nfl": {
        "sea seahawks": "sea", "seattle seahawks": "sea",
        "phi eagles": "phi", "philadelphia eagles": "phi",
        "chi bears": "chi", "chicago bears": "chi",
        "buf bills": "buf", "buffalo bills": "buf",
        "cin bengals": "cin", "cincinnati bengals": "cin",
        "car panthers": "car", "carolina panthers": "car",
        "mia dolphins": "mia", "miami dolphins": "mia",
        "gb packers": "gb", "green bay packers": "gb",
    },
    "ncaa_football": {
        "boise st": "boise state", "app state": "appalachian state",
        "western mich": "western michigan", "miami": "miami fl", "miami fl": "miami fl",
    },
    "ncaa_mens_basketball": {},
    "ncaa_womens_basketball": {},
}


def canonical_team_name(sport: str, value: Optional[str]) -> Optional[str]:
    normalized = normalize_team_name(value)
    if normalized is None:
        return None
    return TEAM_ALIASES.get(sport, {}).get(normalized, normalized)


def match_key(game: dict) -> Optional[str]:
    sport = game.get("sport", "")
    away = canonical_team_name(sport, game.get("away_team"))
    home = canonical_team_name(sport, game.get("home_team"))
    date = game.get("game_date")
    if not away or not home or not date:
        return None
    return f"{date}|{away}|{home}"


def reconcile_games(primary: Sequence[dict], secondary: Sequence[dict], max_start_delta_minutes: int = 360) -> Tuple[List[dict], List[dict]]:
    """Conservatively match games and flag, never repair, source discrepancies."""

    flags: List[dict] = []
    reconciliations: List[dict] = []
    used_secondary = set()
    for left in primary:
        left_key = match_key(left)
        candidates = []
        if left_key:
            for index, right in enumerate(secondary):
                if index not in used_secondary and match_key(right) == left_key and right.get("sport") == left.get("sport"):
                    candidates.append((index, right))
        if len(candidates) != 1:
            if left.get("status") == "final":
                flags.append({
                    "sport": left.get("sport"), "game_id": left.get("game_id"),
                    "reason": "final has no unique normalized cross-source match", "candidates": len(candidates),
                })
            continue
        index, right = candidates[0]
        used_secondary.add(index)
        record = {
            "sport": left.get("sport"),
            "primary_game_id": left.get("game_id"),
            "secondary_game_id": right.get("game_id"),
            "primary_source": left.get("source_url"),
            "secondary_source": right.get("source_url"),
            "match_key": left_key,
            "scores_equal": None,
            "start_delta_seconds": None,
            "settlement_eligible": False,
            "flags": [],
        }
        if left.get("status") == "final" or right.get("status") == "final":
            if left.get("status") != "final" or right.get("status") != "final":
                record["flags"].append("final status disagreement")
            else:
                record["scores_equal"] = (
                    left.get("away_score") == right.get("away_score")
                    and left.get("home_score") == right.get("home_score")
                    and left.get("away_score") is not None
                    and left.get("home_score") is not None
                )
                record["settlement_eligible"] = bool(record["scores_equal"])
                if not record["scores_equal"]:
                    record["flags"].append("final score disagreement or missing score")
        try:
            if left.get("start_at_utc") and right.get("start_at_utc"):
                delta = (parse_timestamp(left["start_at_utc"]) - parse_timestamp(right["start_at_utc"])).total_seconds()
                record["start_delta_seconds"] = delta
                if abs(delta) > max_start_delta_minutes * 60:
                    record["flags"].append("start time difference exceeds gate")
                    record["settlement_eligible"] = False
                elif delta != 0:
                    record["flags"].append("start time differs; both source values retained")
                    record["settlement_eligible"] = False
        except ValueError as exc:
            record["flags"].append(f"start time parse failure: {exc}")
            record["settlement_eligible"] = False
        reconciliations.append(record)
        for flag in record["flags"]:
            flags.append({"sport": left.get("sport"), "game_id": left.get("game_id"), "reason": flag})
    return reconciliations, flags
