"""Canonical SHA-256 registration and verification for frozen TP hypotheses."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "timepanel_src" / "preregistrations.json"
REGISTER = ROOT / "timepanel" / "preregistration_register.json"


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def spec_sha256(spec: dict) -> str:
    return hashlib.sha256(canonical(spec)).hexdigest()


def build_register(source: Path = SOURCE) -> dict:
    payload = json.loads(source.read_text(encoding="utf-8"))
    rows = []
    for registration in payload["registrations"]:
        rows.append({
            "id": registration["id"],
            "sha256": spec_sha256(registration),
            "source": "timepanel_src/preregistrations.json",
        })
    descriptive = [{"id": row["id"], "sha256": spec_sha256(row)} for row in payload.get("descriptive_only", [])]
    return {
        "schema": "timepanel-prereg-register-v1",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "registrations": rows,
        "descriptive_only": descriptive,
        "note": "Hashes freeze the specification; they do not prove profitability or pre-tip publication of retrospective simulations.",
    }


def verify(source: Path = SOURCE, register: Path = REGISTER) -> list[str]:
    expected = build_register(source)
    actual = json.loads(register.read_text(encoding="utf-8"))
    errors = []
    if actual.get("source_sha256") != expected["source_sha256"]:
        errors.append("source_sha256 mismatch")
    for key in ("registrations", "descriptive_only"):
        if actual.get(key) != expected[key]:
            errors.append(f"{key} mismatch")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        errors = verify()
        if errors:
            for error in errors:
                print(error)
            return 1
        print("preregistration hashes verified")
        return 0
    register = build_register()
    REGISTER.parent.mkdir(parents=True, exist_ok=True)
    REGISTER.write_text(json.dumps(register, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for row in register["registrations"]:
        print(row["id"], row["sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
