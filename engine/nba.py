"""NBA official-source collection, parsing and cross-verification; never infers values."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from zoneinfo import ZoneInfo

from .common import DATA, age_seconds, digest, dt, integer, now, number, official_url, read_json, write_bytes, write_json
from .http import FetchError, fetch, first

SCHEDULE = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"
SCOREBOARD = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"
INJURIES = "https://official.nba.com/nba-injury-report/"
STANDINGS = "https://www.nba.com/standings"
STATS = {"traditional": "https://www.nba.com/stats/teams/traditional", "opponent": "https://www.nba.com/stats/teams/opponent", "advanced": "https://www.nba.com/stats/teams/advanced"}
NBA_HOSTS = ("www.nba.com", "cdn.nba.com", "stats.nba.com", "official.nba.com", "ak-static.cms.nba.com")
NBA_HEADERS = {"Referer": "https://www.nba.com/", "Origin": "https://www.nba.com", "Accept": "application/json, text/html;q=0.9, */*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}


def season_for(day=None):
    day = day or datetime.now(timezone.utc).date()
    year = day.year if day.month >= 8 else day.year - 1
    return f"{year}-{str(year + 1)[-2:]}"


def boxscore_url(game_id):
    if not re.fullmatch(r"\d{10}", str(game_id)):
        raise ValueError("invalid_game_id")
    return f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json"


def scoreboard_url(day):
    return f"https://cdn.nba.com/static/json/liveData/scoreboard/scoreboard_{day.strftime('%Y%m%d')}.json"


def _team(team):
    return {"id": team.get("teamId"), "name": " ".join(x for x in (team.get("teamCity"), team.get("teamName")) if x).strip() or team.get("teamName"), "tricode": team.get("teamTricode"), "score": integer(team.get("score")), "periods": [integer(x.get("score")) for x in sorted(team.get("periods", []), key=lambda p: p.get("period", 0))] if team.get("periods") else None}


def normalize_game(game):
    game_date = game.get("gameDateEst") or game.get("gameEt") or game.get("gameDateTimeEst") or game.get("gameDateUTC")
    home, away = _team(game.get("homeTeam", {})), _team(game.get("awayTeam", {}))
    return {"id": str(game.get("gameId", "")), "date": str(game_date)[:10] if game_date else None, "tip": game.get("gameDateTimeUTC") or game.get("gameTimeUTC"), "status": "final" if game.get("gameStatus") == 3 else "live" if game.get("gameStatus") == 2 else "scheduled" if game.get("gameStatus") == 1 else "unknown", "status_text": game.get("gameStatusText"), "home": home, "away": away, "arena": game.get("arenaName") or (game.get("arena") or {}).get("arenaName"), "arena_id": (game.get("arena") or {}).get("arenaId"), "neutral": game.get("isNeutral"), "label": game.get("gameLabel")}


def schedule_games(payload):
    games = []
    for day in payload.get("leagueSchedule", {}).get("gameDates", []):
        for game in day.get("games", []):
            row = normalize_game(game)
            if row["id"] and row["date"]:
                games.append(row)
    return games


def cross_verify(scoreboard_game, box_game):
    a, b = normalize_game(scoreboard_game), normalize_game(box_game)
    if a["id"] != b["id"] or a["status"] != "final" or b["status"] != "final":
        return None
    if a["home"]["id"] != b["home"]["id"] or a["away"]["id"] != b["away"]["id"]:
        return None
    if a["home"]["score"] is None or a["away"]["score"] is None or a["home"]["score"] == a["away"]["score"]:
        return None
    if a["home"]["score"] != b["home"]["score"] or a["away"]["score"] != b["away"]["score"]:
        return None
    if a["home"]["periods"] != b["home"]["periods"] or a["away"]["periods"] != b["away"]["periods"]:
        return None
    if not a["home"]["periods"] or not a["away"]["periods"] or len(a["home"]["periods"]) < 4 or len(a["away"]["periods"]) < 4:
        return None
    if sum(a["home"]["periods"]) != a["home"]["score"] or sum(a["away"]["periods"]) != a["away"]["score"]:
        return None
    return {"id": a["id"], "date": a["date"], "home": a["home"]["name"], "away": a["away"]["name"], "home_id": a["home"]["id"], "away_id": a["away"]["id"], "home_score": a["home"]["score"], "away_score": a["away"]["score"], "home_quarters": a["home"]["periods"], "away_quarters": a["away"]["periods"], "status": "final", "verified": True, "neutral": a["neutral"], "sources": [SCOREBOARD, boxscore_url(a["id"])], "verified_at": now()}


class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.table, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = {"text": [], "links": []}
        elif tag == "a" and self.cell is not None and attrs.get("href"):
            self.cell["links"].append(attrs["href"])
        elif tag == "br" and self.cell is not None:
            self.cell["text"].append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.cell["text"] = " ".join("".join(self.cell["text"]).split())
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def normalize_header(text):
    return re.sub(r"[^A-Z0-9]+", "_", unicodedata.normalize("NFKD", text.upper())).strip("_")


def html_rows(html, kind):
    parser = Tables()
    parser.feed(html)
    rows = []
    for table in parser.tables:
        if not table:
            continue
        headers = [normalize_header(c["text"]) for c in table[0]]
        if not any(h in ("TEAM", "TEAM_NAME") for h in headers):
            continue
        if kind == "advanced" and "PACE" not in headers:
            continue
        if kind == "opponent" and not any("PTS" in h for h in headers):
            continue
        for row in table[1:]:
            if len(row) < 3:
                continue
            team_idx = headers.index("TEAM") if "TEAM" in headers else headers.index("TEAM_NAME")
            team_cell = row[team_idx]
            link = next((x for x in team_cell["links"] if re.search(r"/(?:stats/)?team/(\d+)", x)), None)
            if not link:
                continue
            team_id = re.search(r"/(?:stats/)?team/(\d+)", link).group(1)
            name = re.sub(r"^\d+\s*", "", team_cell["text"]).strip()
            item = {"id": team_id, "name": name, "source": urljoin("https://www.nba.com", link)}
            for index, header in enumerate(headers):
                if index >= len(row) or not header or header.endswith("_RANK"):
                    continue
                value = row[index]["text"]
                if header in ("GP", "W", "L", "PTS", "PACE", "OFFRTG", "DEFRTG", "NETRTG", "MIN", "WIN", "WIN_PCT", "WIN_PERCENT", "HOME", "ROAD", "LAST10", "STREAK", "GB", "CONF", "DIV", "NEUTRAL", "OT") or header.startswith("OPP_"):
                    key = {"GP": "games", "W": "wins", "L": "losses", "PTS": "points", "PACE": "pace", "OFFRTG": "off_rating", "DEFRTG": "def_rating", "NETRTG": "net_rating", "WIN": "win_pct", "WIN_PCT": "win_pct", "WIN_PERCENT": "win_pct", "OPP_PTS": "opponent_points", "HOME": "home", "ROAD": "road", "LAST10": "last10", "STREAK": "streak", "GB": "games_back", "CONF": "conference", "DIV": "division", "NEUTRAL": "neutral", "OT": "overtime"}.get(header, header.lower())
                    if key in ("games", "wins", "losses", "points", "pace", "off_rating", "def_rating", "net_rating", "win_pct", "opponent_points", "games_back"):
                        item[key] = number(value)
                    else:
                        item[key] = value or None
            if kind == "opponent" and "opponent_points" not in item and "points" in item:
                item["opponent_points"] = item.pop("points")
            rows.append(item)
    return rows


def stats_api_rows(payload):
    result = payload.get("resultSets") or payload.get("resultSet") or []
    if isinstance(result, dict):
        result = [result]
    rows = []
    for dataset in result:
        headers = dataset.get("headers", [])
        for values in dataset.get("rowSet", []):
            row = dict(zip(headers, values))
            if row.get("TEAM_ID"):
                rows.append({"id": str(row["TEAM_ID"]), "name": row.get("TEAM_NAME"), "games": number(row.get("GP")), "wins": number(row.get("W")), "losses": number(row.get("L")), "points": number(row.get("PTS")), "opponent_points": number(row.get("OPP_PTS")), "pace": number(row.get("PACE")), "off_rating": number(row.get("OFF_RATING")), "def_rating": number(row.get("DEF_RATING")), "net_rating": number(row.get("NET_RATING"))})
    return rows


def collect_stats(season):
    result = {}
    for kind, page in STATS.items():
        params = {"Season": season, "SeasonType": "Regular Season", "PerMode": "PerGame", "MeasureType": {"traditional": "Base", "opponent": "Opponent", "advanced": "Advanced"}[kind], "LeagueID": "00"}
        api = "https://stats.nba.com/stats/leaguedashteamstats?" + urlencode(params)
        try:
            response = fetch(api, headers=NBA_HEADERS, timeout=12)
            rows = stats_api_rows(response.json())
            if len(rows) < 30:
                raise ValueError("incomplete_stats")
            source = response.url
        except (FetchError, ValueError, KeyError):
            try:
                response = fetch(page + "?" + urlencode({"Season": season, "SeasonType": "Regular Season"}), headers=NBA_HEADERS, timeout=15)
                rows = html_rows(response.text(), kind)
                if len(rows) < 30:
                    raise ValueError("incomplete_stats")
                source = response.url
            except (FetchError, ValueError) as exc:
                result[kind] = {"status": "unavailable", "source": page, "error": str(exc), "rows": []}
                continue
        result[kind] = {"status": "verified", "source": source, "retrieved_at": now(), "sha256": digest(response.body), "season": season, "rows": rows}
    return result


def collect_standings(season):
    candidates = [STANDINGS + "?" + urlencode({"Season": season}), "https://stats.nba.com/stats/leaguestandingsv3?" + urlencode({"LeagueID": "00", "Season": season, "SeasonType": "Regular Season"})]
    errors = []
    for url in candidates:
        try:
            response = fetch(url, headers=NBA_HEADERS, timeout=15)
            if "json" in response.headers.get("Content-Type", "") or url.startswith("https://stats"):
                rows = stats_api_rows(response.json())
            else:
                rows = html_rows(response.text(), "standings")
            if len(rows) < 30:
                raise ValueError("incomplete_standings")
            return {"status": "verified", "source": response.url, "retrieved_at": now(), "sha256": digest(response.body), "season": season, "rows": rows}
        except (FetchError, ValueError, KeyError) as exc:
            errors.append(str(exc))
    return {"status": "unavailable", "source": STANDINGS, "error": "; ".join(errors), "rows": []}


class InjuryLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.link = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if href.lower().endswith(".pdf"):
                self.link = {"url": href, "text": []}

    def handle_data(self, data):
        if self.link is not None:
            self.link["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.link is not None:
            self.link["text"] = " ".join("".join(self.link["text"]).split())
            self.links.append(self.link)
            self.link = None


def injury_revision(url):
    match = re.search(r"(20\d{2})-(\d{2})-(\d{2})_(\d{2})_(\d{2})(AM|PM)", url, re.I)
    if not match:
        return None
    year, month, day, hour, minute, period = match.groups()
    hour = int(hour) % 12 + (12 if period.upper() == "PM" else 0)
    try:
        return datetime(int(year), int(month), int(day), hour, int(minute), tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except ValueError:
        return None


def pdf_text(data):
    try:
        from pypdf import PdfReader
        from io import BytesIO
        return "\n".join(page.extract_text(extraction_mode="layout") or "" for page in PdfReader(BytesIO(data)).pages)
    except (ImportError, Exception) as exc:
        return ""


def injury_rows(text):
    rows = []
    pattern = re.compile(r"^\s*(?:(?P<date>\d{1,2}/\d{1,2}/\d{2,4})\s+)?(?:(?P<time>\d{1,2}:\d{2}\s*\(ET\))\s+)?(?:(?P<match>[A-Z]{2,3}\s*@\s*[A-Z]{2,3})\s+)?(?:(?P<team>[^\n]+?)\s{2,})?(?P<player>[^\n,]+,\s*[^\n]+?)\s{2,}(?P<status>Out|Doubtful|Questionable|Probable|Available)\s{2,}(?P<reason>.+?)\s*$", re.I)
    for line in text.splitlines():
        match = pattern.match(line)
        if match:
            values = match.groupdict()
            rows.append({"date": values.get("date"), "time": values.get("time"), "matchup": values.get("match"), "team": values.get("team"), "player": values.get("player", "").strip(), "status": values.get("status", "").title(), "reason": values.get("reason", "").strip()})
    return rows


def diff_injuries(previous, current):
    def key(row):
        return (row.get("team"), row.get("player"), row.get("matchup"), row.get("date"))
    old = {key(r): r for r in previous}
    new = {key(r): r for r in current}
    changes = []
    for key in sorted(set(old) | set(new), key=str):
        a, b = old.get(key), new.get(key)
        if not a or not b or a.get("status") != b.get("status") or a.get("reason") != b.get("reason"):
            changes.append({"team": key[0], "player": key[1], "matchup": key[2], "date": key[3], "old_status": a.get("status") if a else None, "new_status": b.get("status") if b else None, "old_reason": a.get("reason") if a else None, "new_reason": b.get("reason") if b else None, "type": "removed" if not b else "added" if not a else "changed"})
    return changes


def collect_injuries(root=DATA):
    archive = root / "raw" / "injuries"
    index_path = root / "injuries.json"
    index = read_json(index_path, {"reports": [], "latest": None, "changes": []})
    known = {r["url"]: r for r in index.get("reports", [])}
    try:
        response = fetch(INJURIES, headers=NBA_HEADERS, timeout=15)
        parser = InjuryLinks()
        parser.feed(response.text())
        links = [urljoin(INJURIES, x["url"]) for x in parser.links if official_url(urljoin(INJURIES, x["url"]), NBA_HOSTS)]
        if not links:
            raise ValueError("no_official_pdf_links")
        for url in links:
            revision = injury_revision(url)
            if not revision or url in known:
                continue
            try:
                pdf = fetch(url, headers=NBA_HEADERS, timeout=15)
                if not pdf.body.startswith(b"%PDF"):
                    raise ValueError("not_pdf")
                file_hash = digest(pdf.body)
                filename = f"{revision.replace(':', '').replace('-', '')}_{file_hash[:12]}.pdf"
                write_bytes(archive / filename, pdf.body)
                text = pdf_text(pdf.body)
                rows = injury_rows(text)
                record = {"url": url, "revision_at": revision, "retrieved_at": now(), "sha256": file_hash, "file": f"data/raw/injuries/{filename}", "rows": rows, "parsed": bool(rows), "source": INJURIES}
                known[url] = record
            except (FetchError, ValueError) as exc:
                index.setdefault("errors", []).append({"url": url, "error": str(exc), "retrieved_at": now()})
        reports = sorted(known.values(), key=lambda r: r.get("revision_at", ""))
        index["reports"] = reports
        index["latest"] = reports[-1] if reports else None
        if len(reports) >= 2:
            index["changes"] = diff_injuries(reports[-2].get("rows", []), reports[-1].get("rows", []))
        index["status"] = "verified" if reports else "unavailable"
        index["source"] = INJURIES
        index["retrieved_at"] = now()
    except (FetchError, ValueError) as exc:
        index["status"] = "unavailable"
        index["error"] = str(exc)
        index["retrieved_at"] = now()
    write_json(index_path, index)
    return index


def collect_schedule(season):
    try:
        response = first([SCHEDULE, "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"], headers=NBA_HEADERS, timeout=15)
        payload = response.json()
        if payload.get("leagueSchedule", {}).get("seasonYear") != season:
            raise ValueError("season_mismatch")
        games = schedule_games(payload)
        if not games:
            raise ValueError("no_games")
        return {"status": "verified", "source": response.url, "retrieved_at": now(), "revision_at": payload.get("meta", {}).get("time"), "sha256": digest(response.body), "season": season, "games": games}
    except (FetchError, ValueError, KeyError) as exc:
        return {"status": "unavailable", "source": SCHEDULE, "error": str(exc), "games": []}


def collect_results(existing, schedule):
    rows = {r["id"]: r for r in existing if r.get("id")}
    errors = []
    try:
        response = fetch(SCOREBOARD, headers=NBA_HEADERS, timeout=15)
        board = response.json().get("scoreboard", {})
        for game in board.get("games", []):
            if game.get("gameStatus") != 3:
                continue
            try:
                box = fetch(boxscore_url(game["gameId"]), headers=NBA_HEADERS, timeout=15).json().get("game", {})
                row = cross_verify(game, box)
                if row:
                    rows[row["id"]] = row
                else:
                    errors.append({"game": game["gameId"], "reason": "cross_verification_failed"})
            except (FetchError, ValueError) as exc:
                errors.append({"game": game.get("gameId"), "reason": str(exc)})
    except (FetchError, ValueError) as exc:
        errors.append({"source": SCOREBOARD, "reason": str(exc)})
    return list(rows.values()), errors


def collect_player_logs(player_ids, season):
    logs = {}
    for player_id in player_ids:
        if not str(player_id).isdigit():
            continue
        params = {"PlayerID": player_id, "Season": season, "SeasonType": "Regular Season"}
        url = "https://stats.nba.com/stats/playergamelog?" + urlencode(params)
        try:
            response = fetch(url, headers=NBA_HEADERS, timeout=12)
            payload = response.json()
            datasets = payload.get("resultSets") or []
            dataset = next((d for d in datasets if d.get("name") == "PlayerGameLog"), datasets[0] if datasets else {})
            headers, values = dataset.get("headers", []), dataset.get("rowSet", [])
            rows = []
            for value in values:
                row = dict(zip(headers, value))
                rows.append({"game_id": row.get("Game_ID"), "date": row.get("GAME_DATE"), "opponent": row.get("MATCHUP"), "minutes": number(row.get("MIN")), "points": number(row.get("PTS")), "rebounds": number(row.get("REB")), "assists": number(row.get("AST")), "source": url})
            logs[str(player_id)] = {"status": "verified" if rows else "unavailable", "source": url, "retrieved_at": now(), "rows": rows}
        except (FetchError, ValueError, IndexError) as exc:
            logs[str(player_id)] = {"status": "unavailable", "source": url, "error": str(exc), "rows": []}
    return logs
