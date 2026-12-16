#!/usr/bin/env python3
"""Reproducible, offline diagnostics for the additive Arena cockpit (stdlib only)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "arena"
GENESIS = "0" * 64


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def canonical(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, dict):
        value = {key: canonical_value(item) for key, item in value.items()}
    elif isinstance(value, list):
        value = [canonical_value(item) for item in value]
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_value(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: canonical_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonical_value(item) for item in value]
    return value


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def official_final(game: dict[str, Any]) -> bool:
    if game.get("status") != "FINAL":
        return False
    for side in ("away", "home"):
        final = game.get(f"final_{side}")
        quarters = game.get(f"quarters_{side}")
        if type(final) is not int or not isinstance(quarters, list) or len(quarters) < 4:
            return False
        if any(type(q) is not int or q < 0 for q in quarters) or sum(quarters) != final:
            return False
    return game["final_away"] != game["final_home"]


def score(games: list[dict[str, Any]], p: float) -> dict[str, Any]:
    if not 0 < p < 1:
        raise ValueError("Probability must be strictly between 0 and 1")
    if not games or not all(official_final(g) for g in games):
        raise ValueError("Scoring requires nonempty, quarter-verified official finals")
    outcomes = [int(g["final_home"] > g["final_away"]) for g in games]
    n = len(outcomes)
    return {
        "n": n,
        "home_wins": sum(outcomes),
        "probability": p,
        "log_loss": round(sum(-math.log(p if y else 1 - p) for y in outcomes) / n, 6),
        "brier": round(sum((p - y) ** 2 for y in outcomes) / n, 6),
    }


def fee_cents(contracts: int, price: float, multiplier: float = 1, rate: float = 0.07) -> Decimal:
    if contracts < 1 or not 0 < price < 1 or multiplier < 0 or rate < 0:
        raise ValueError("Invalid fee fixture")
    amount = Decimal(str(multiplier)) * Decimal(str(rate)) * Decimal(contracts) * Decimal(str(price)) * (1 - Decimal(str(price)))
    return (amount * 10000).to_integral_value(rounding=ROUND_CEILING) / 10000


def paper(games: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    if not games or not all(official_final(g) for g in games):
        raise ValueError("Paper replay requires quarter-verified official finals")
    price = Decimal(str(config["quote"]))
    if not 0 < price < 1:
        raise ValueError("Quote must be between 0 and 1")
    fee = fee_cents(config["contracts"], float(price), config["fee_multiplier"], config["fee_rate"])
    balance = Decimal(str(config["starting_balance"]))
    trades = []
    for game in games:
        won = game["final_home"] > game["final_away"]
        payout = Decimal(config["contracts"]) if won else Decimal(0)
        gross = payout - price * config["contracts"]
        net = gross - fee
        balance += net
        trades.append({
            "game_id": game["game_id"], "matchup": f"{game['away']}@{game['home']}",
            "category": "single", "selection": f"{game['home']} YES (fixture)",
            "outcome": "WIN" if won else "LOSS", "contracts": config["contracts"],
            "quote": float(price), "fee": float(fee), "gross": float(gross), "net": float(net),
            "balance": float(balance), "source_url": game["source_url"], "status": "SETTLED_FIXTURE",
        })
    return {"starting_balance": float(Decimal(str(config["starting_balance"]))), "ending_balance": float(balance), "net": float(balance - Decimal(str(config["starting_balance"]))), "trades": trades}


def pairs(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(games) % 2 or not all(official_final(g) for g in games):
        raise ValueError("Pairs require an even number of verified finals")
    result = []
    for left, right in zip(games[::2], games[1::2]):
        if left["game_id"] == right["game_id"]:
            raise ValueError("Duplicate leg")
        result.append({
            "legs": [f"{left['away']}@{left['home']}", f"{right['away']}@{right['home']}"],
            "outcomes": [int(left["final_home"] > left["final_away"]), int(right["final_home"] > right["final_away"])],
            "source_url": left["source_url"], "extra_source": right["source_url"],
            "naive_probability": 0.36, "rho": None,
        })
    return result


def records(config: dict[str, Any], sources: dict[str, Any], published_at: str) -> list[dict[str, Any]]:
    games = {row["game_id"]: row for row in sources["schedule_examples"]}
    games["0022600368"] = {"game_id":"0022600368","date":"2026-12-16","away":"WAS","home":"BOS","tip_et":"19:00","tip_utc":"2026-12-17T00:00:00Z","source_url":"https://www.nba.com/game/was-vs-bos-0022600368"}
    output = []
    previous = GENESIS
    for seq, gid in enumerate(config["forward_game_ids"], 1):
        game = games[gid]
        if datetime.fromisoformat(published_at.replace("Z", "+00:00")) >= datetime.fromisoformat(game["tip_utc"].replace("Z", "+00:00")):
            raise ValueError(f"Forward publication is not before tip: {gid}")
        payload = {
            "game_id": gid, "matchup": f"{game['away']}@{game['home']}", "published_at_utc": published_at,
            "tip_utc": game["tip_utc"], "strategy_id": "A-HOME-60", "strategy_hash": digest(config["strategies"][0]),
            "home_probability": 0.60, "benchmark_probability": 0.50, "surface": "research_only", "source_url": game["source_url"],
        }
        body = {"seq": seq, "prev_hash": previous, "payload": payload}
        previous = digest(body)
        output.append({**body, "record_hash": previous})
    return output


def verify(records_list: list[dict[str, Any]]) -> dict[str, Any]:
    previous = GENESIS
    for index, row in enumerate(records_list, 1):
        if row.get("seq") != index or row.get("prev_hash") != previous:
            return {"valid": False, "error": f"Invalid sequence/link at {index}"}
        body = {"seq": row["seq"], "prev_hash": row["prev_hash"], "payload": row["payload"]}
        if digest(body) != row.get("record_hash"):
            return {"valid": False, "error": f"Hash mismatch at {index}"}
        previous = row["record_hash"]
    return {"valid": True, "count": len(records_list), "head_hash": previous}


def build(published_at: str | None = None) -> dict[str, Any]:
    sources = read_json(HERE / "sources.json")
    config = read_json(HERE / "research.json")
    games = sources["finals"]
    ledger = records(config, sources, published_at or stamp())
    return {
        "generated_at_utc": stamp(), "kind": "OFFICIAL_FINAL_RETROSPECTIVE_AND_FORWARD_RESEARCH_ONLY",
        "source_hash": digest(sources), "research_hash": digest(config), "strategies": [{"id": x["id"], "hash": digest(x)} for x in config["strategies"]],
        "single": {"A-HOME-60": score(games, 0.60), "A-HOME-50": score(games, 0.50)},
        "pairs": pairs(games), "paper": paper(games, config["paper_fixture"]), "ledger": ledger,
        "ledger_verification": verify(ledger), "market_validation": None,
        "warning": "The six audited finals are retrospective. No market baseline, live/demo trades, out-of-sample market edge, player-prop evaluation, or reliable parlay rho is claimed. Forward records are research only; no betting picks.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write arena/experiment.json")
    parser.add_argument("--published-at", help="explicit UTC publication timestamp, for reproducibility")
    parser.add_argument("--verify", action="store_true", help="verify existing output and hashes")
    args = parser.parse_args()
    existing_path = HERE / "experiment.json"
    existing = read_json(existing_path) if existing_path.exists() else None
    if args.verify:
        output = existing
        if not output:
            raise SystemExit("No generated experiment exists")
        config = read_json(HERE / "research.json")
        sources = read_json(HERE / "sources.json")
        if digest(config) != output["research_hash"] or digest(sources) != output.get("source_hash") or not verify(output["ledger"])["valid"]:
            raise SystemExit("Source/research hash or forward ledger verification failed")
        if output["ledger_verification"] != verify(output["ledger"]):
            raise SystemExit("Stored chain verification differs from recomputed verification")
        print(f"verified {len(output['ledger'])} forward research records; {output['single']['A-HOME-60']['n']} official finals")
        return 0
    published_at = args.published_at or (existing["ledger"][0]["payload"]["published_at_utc"] if existing and existing.get("ledger") else None)
    output = build(published_at)
    if existing and existing.get("source_hash") == output["source_hash"] and existing.get("research_hash") == output["research_hash"]:
        output["generated_at_utc"] = existing["generated_at_utc"]
    if args.write:
        existing_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
