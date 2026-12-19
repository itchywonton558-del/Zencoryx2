"""Conservative NFL HTML and DraftKings embedded-event adapters."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import re
from typing import Any, Optional, Sequence
from urllib.parse import unquote, urljoin

from .adapters import ParseError, normalize_team_name
from .models import new_game, parse_timestamp


class _AnchorParser(HTMLParser):
    def __init__(self, href_predicate) -> None:
        super().__init__(convert_charrefs=True)
        self.href_predicate = href_predicate
        self.anchors = []
        self._href = None
        self._text = []
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a" and self._href is None and self.href_predicate(attributes.get("href", "")):
            self._href = attributes["href"]
            self._text = []
            self._depth = 1
            return
        if self._href is not None and tag not in {"br", "img", "input", "meta", "link", "hr", "source", "wbr"}:
            self._depth += 1
        if self._href is not None and tag == "br":
            self._text.append(" ")
        if self._href is not None and tag == "img" and attributes.get("alt"):
            self._text.append(attributes["alt"])

    def handle_endtag(self, tag):
        if self._href is None:
            return
        self._depth -= 1
        if tag == "a" or self._depth <= 0:
            self.anchors.append((self._href, " ".join(" ".join(self._text).split())))
            self._href = None
            self._text = []
            self._depth = 0

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)


NFL_SLUG = re.compile(
    r"/(?P<away>[a-z0-9-]+)-at-(?P<home>[a-z0-9-]+)-(?P<year>\d{4})-(?P<season>reg|post)-(?P<week>\d+)/?$"
)


def _slug_label(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("-") if part)


def _slug_matches_text(slug: str, text: str) -> bool:
    slug_tokens = set((normalize_team_name(_slug_label(slug)) or "").split())
    text_tokens = set((normalize_team_name(text) or "").split())
    aliases = {"ny": {"new", "york"}, "la": {"los", "angeles"}, "tb": {"tampa", "bay"}, "no": {"new", "orleans"}, "sf": {"san", "francisco"}, "kc": {"kansas", "city"}, "lv": {"las", "vegas"}, "ne": {"new", "england"}}
    expanded = set(slug_tokens)
    for token in slug_tokens:
        expanded.update(aliases.get(token, set()))
    return bool(slug_tokens) and (slug_tokens <= text_tokens or expanded <= text_tokens)


def _parse_date(text: str, year: int) -> Optional[str]:
    patterns = (
        r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?",
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            month, day = match.groups()
            try:
                return datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date().isoformat()
            except ValueError:
                try:
                    return datetime.strptime(f"{month} {day} {year}", "%b %d %Y").date().isoformat()
                except ValueError:
                    return None
    return None


def _parse_start(text: str, date: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    match = re.search(r"\b(\d{1,2}:\d{2})\s*(AM|PM)\s*(EST|EDT|CST|CDT|MST|MDT|PST|PDT)\b", text, re.I)
    if not match:
        return None, "start timezone is not explicit; UTC start left null" if re.search(r"\d{1,2}:\d{2}\s*(AM|PM)", text, re.I) else None
    if not date:
        return None, "start date is unavailable"
    clock, meridiem, zone = match.groups()
    offsets = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7}
    try:
        local = datetime.strptime(f"{date} {clock} {meridiem.upper()}", "%Y-%m-%d %I:%M %p")
    except ValueError:
        return None, "invalid displayed start time"
    utc = local.replace(tzinfo=timezone(timedelta(hours=offsets[zone.upper()]))).astimezone(timezone.utc)
    return utc.isoformat(timespec="seconds").replace("+00:00", "Z"), None


def _final_scores(text: str, away_slug: str, home_slug: str) -> tuple[Optional[int], Optional[int], Optional[str]]:
    if not re.search(r"\bFINAL\b", text, re.I):
        return None, None, None
    pattern = re.compile(
        r"([A-Za-z0-9 .'-]+?)\s+(\d+)\s*,\s*([A-Za-z0-9 .'-]+?)\s+(\d+)\s*,?\s*FINAL\b",
        re.I,
    )
    matches = []
    for match in pattern.finditer(text):
        away_name, away_score, home_name, home_score = match.groups()
        if _slug_matches_text(away_slug, away_name) and _slug_matches_text(home_slug, home_name):
            matches.append((int(away_score), int(home_score)))
    unique = sorted(set(matches))
    if len(unique) == 1:
        return unique[0][0], unique[0][1], None
    if len(unique) > 1:
        return None, None, "conflicting final scores in official page anchors"
    return None, None, "FINAL label found but explicit team-linked scores were not parsed"


def parse_nfl_schedule(html: str, source_url: str, retrieved_at: str) -> tuple[list[dict], list[dict]]:
    parser = _AnchorParser(lambda href: bool(re.search(r"/games/[a-z0-9-]+-at-[a-z0-9-]+-\d{4}-(?:reg|post)-\d+", href)))
    parser.feed(html)
    parser.close()
    grouped = {}
    for href, text in parser.anchors:
        absolute = urljoin(source_url, href)
        match = NFL_SLUG.search(absolute)
        if not match:
            continue
        slug = absolute.rstrip("/").rsplit("/", 1)[-1]
        grouped.setdefault(slug, {"href": absolute, "match": match, "texts": []})["texts"].append(text)
    if not grouped:
        raise ParseError("no recognized official NFL game links; layout may have changed")
    games = []
    flags = []
    for slug, group in sorted(grouped.items()):
        match = group["match"]
        game = new_game("nfl", slug, source_url, retrieved_at)
        game["review_url"] = group["href"]
        game["away_team"] = _slug_label(match.group("away"))
        game["home_team"] = _slug_label(match.group("home"))
        game["team_name_basis"] = "official_game_url_slug"
        game["season"] = match.group("season")
        game["week"] = int(match.group("week"))
        year = int(match.group("year"))
        texts = [text for text in group["texts"] if text]
        combined = " ".join(texts)
        dates = sorted({date for date in (_parse_date(text, year) for text in texts) if date})
        if len(dates) == 1:
            game["game_date"] = dates[0]
        elif len(dates) > 1:
            game["verification_notes"].append("conflicting dates in official anchors")
        starts = [_parse_start(text, game["game_date"]) for text in texts]
        utc_starts = sorted({start for start, _ in starts if start})
        if len(utc_starts) == 1:
            game["start_at_utc"] = utc_starts[0]
        elif len(utc_starts) > 1:
            game["verification_notes"].append("conflicting explicit UTC starts in official anchors")
        start_flags = sorted({flag for _, flag in starts if flag})
        game["verification_notes"].extend(start_flags)
        game["start_text"] = combined[:500] or None
        final_scores = [_final_scores(text, match.group("away"), match.group("home")) for text in texts]
        score_pairs = sorted({(away, home) for away, home, _ in final_scores if away is not None and home is not None})
        if len(score_pairs) == 1:
            game["away_score"], game["home_score"] = score_pairs[0]
            game["status"] = "final"
            game["score_provenance"] = "nfl_official_single_source_final"
        elif len(score_pairs) > 1:
            game["status"] = "final"
            game["verification_notes"].append("conflicting final score pairs")
        elif any("FINAL" in text.upper() for text in texts):
            game["status"] = "final"
        elif re.search(r"\bLIVE\b|\b[1-4](?:ST|ND|RD|TH)\b", combined, re.I):
            game["status"] = "live"
        elif game["game_date"] or game["start_at_utc"]:
            game["status"] = "scheduled"
        for _, _, score_flag in final_scores:
            if score_flag:
                game["verification_notes"].append(score_flag)
        game["verification_notes"] = sorted(set(game["verification_notes"]))
        if game["verification_notes"]:
            flags.append({"sport": "nfl", "game_id": slug, "reasons": game["verification_notes"]})
        games.append(game)
    return games, flags


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _dk_status(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("state") or value.get("status")
    text = str(value or "").upper()
    if "FINAL" in text or "COMPLETE" in text:
        return "final"
    if "LIVE" in text or "IN_PROGRESS" in text:
        return "live"
    if "PRE" in text or "SCHED" in text or "OPEN" in text:
        return "scheduled"
    return "unverified"


def parse_draftkings_events(payload: Any, source_url: str, retrieved_at: str, sport: str) -> tuple[list[dict], list[dict]]:
    """Read explicit event objects; never infer scores from offer labels."""

    grouped = {}
    flags = []
    for node in _walk(payload):
        start = node.get("startEventDate") or node.get("startDate")
        name = node.get("name") or node.get("eventName")
        event_id = node.get("eventId") or node.get("id")
        if not start or not isinstance(name, str) or "@" not in name or event_id is None:
            continue
        try:
            start_utc = parse_timestamp(str(start)).isoformat(timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            flags.append({"sport": sport, "event_id": str(event_id), "reason": "invalid event start"})
            continue
        away_name, home_name = (part.strip() for part in name.split("@", 1))
        status = _dk_status(node.get("eventStatus") or node.get("status") or node.get("state"))
        away_score = home_score = None
        competitors = node.get("competitors")
        if isinstance(competitors, list):
            for competitor in competitors:
                if not isinstance(competitor, dict):
                    continue
                side = str(competitor.get("homeAway") or competitor.get("venue") or "").lower()
                score = competitor.get("score") or competitor.get("points")
                if isinstance(score, bool) or not isinstance(score, (int, float)):
                    continue
                if side in {"away", "a"}:
                    away_score = int(score)
                elif side in {"home", "h"}:
                    home_score = int(score)
        record = {
            "event_id": str(event_id), "away_team": away_name, "home_team": home_name,
            "start_at_utc": start_utc, "status": status, "away_score": away_score, "home_score": home_score,
        }
        grouped.setdefault(str(event_id), []).append(record)
    games = []
    for event_id, records in sorted(grouped.items()):
        unique = {tuple(sorted(record.items())) for record in records}
        first = records[0]
        game = new_game(sport, event_id, source_url, retrieved_at)
        game.update({
            "away_team": first["away_team"], "home_team": first["home_team"],
            "start_at_utc": first["start_at_utc"], "game_date": first["start_at_utc"][:10],
            "game_date_basis": "draftkings_start_event_date_utc", "status": first["status"],
            "away_score": first["away_score"] if first["status"] == "final" else None,
            "home_score": first["home_score"] if first["status"] == "final" else None,
        })
        if len(unique) > 1:
            game["status"] = "unverified"
            game["away_score"] = game["home_score"] = None
            game["verification_notes"].append("conflicting embedded event records")
            flags.append({"sport": sport, "game_id": event_id, "reason": "conflicting embedded event records"})
        elif game["status"] == "final":
            if game["away_score"] is None or game["home_score"] is None:
                game["verification_notes"].append("final event lacks explicit competitor scores")
            else:
                game["score_provenance"] = "draftkings_single_source_final"
        games.append(game)
    return games, flags
