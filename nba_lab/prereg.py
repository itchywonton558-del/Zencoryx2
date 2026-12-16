"""Strategy pre-registration: freeze signal, thresholds, universe, settlement rule before the first bet.

A frozen file is written once to data/prereg/<strategy_id>.json with its sha256. Any later
change to the file makes verify_frozen() fail, and the bet gate refuses to trade the strategy.
"""
import json
from pathlib import Path

from .canon import sha256_obj, utc_now_iso

REQUIRED = ["strategy_id", "hypothesis", "signal", "thresholds", "universe", "settlement_rule",
            "bet_types", "min_oos_bets", "sources"]
ALLOWED_BET_TYPES = {"single", "parlay", "player_prop_combo"}


def validate(spec: dict) -> list:
    problems = [f"missing field: {k}" for k in REQUIRED if not spec.get(k)]
    if spec.get("bet_types") and not set(spec["bet_types"]) <= ALLOWED_BET_TYPES:
        problems.append("bet_types must be subset of " + ", ".join(sorted(ALLOWED_BET_TYPES)))
    if spec.get("settlement_rule") and "official" not in str(spec["settlement_rule"]).lower():
        problems.append("settlement_rule must reference the official final score / market result")
    return problems


def freeze(spec: dict, prereg_dir: Path) -> dict:
    problems = validate(spec)
    if problems:
        raise ValueError("; ".join(problems))
    path = Path(prereg_dir) / f"{spec['strategy_id']}.json"
    if path.exists():
        raise FileExistsError(f"{path} already frozen; create a new strategy_id instead of editing")
    record = {"spec": spec, "frozen_at": utc_now_iso(), "spec_sha256": sha256_obj(spec)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record


def verify_frozen(path: Path) -> bool:
    rec = json.loads(Path(path).read_text(encoding="utf-8"))
    return sha256_obj(rec["spec"]) == rec["spec_sha256"]


def may_bet(strategy_id: str, prereg_dir: Path, gates_passed: bool) -> tuple:
    """The bet surface requires a verified, frozen pre-registration AND passing validation gates."""
    path = Path(prereg_dir) / f"{strategy_id}.json"
    if not path.exists():
        return False, "no pre-registration file"
    if not verify_frozen(path):
        return False, "pre-registration hash mismatch (edited after freeze)"
    if not gates_passed:
        return False, "validation gates not passed"
    return True, "ok"
