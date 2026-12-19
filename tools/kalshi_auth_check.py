"""Read-only Kalshi demo authentication check (GitHub Actions entry point).

Contract (operator requirement, 2026-12-19 session arena/bfdad559-zencoryx2):

* authenticates to the Kalshi DEMO Trade API v2 with the repository secrets
  ``KALSHI_KEY_ID`` / ``KALSHI_PRIVATE_KEY`` (older secret names are accepted
  as a fallback and the *name* used is reported — never the value);
* performs exactly one class of network call: ``GET /portfolio/balance``
  (read-only). This script contains no POST/DELETE path and never places,
  cancels, or modifies an order;
* reports ONLY whether authentication succeeded (plus the HTTP status code and
  base URL). It never prints, saves, or commits secret values, key ids,
  signatures, response bodies, or balance figures.

Exit code 0 = authentication succeeded, 1 = failed (or secrets missing).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kalshi.client import DEFAULT_BASES, KalshiClient, KalshiAuthError, KalshiHTTPError  # noqa: E402

# Which env var names may carry the credentials (names only; values never reported).
KEY_ID_VARS = ("KALSHI_KEY_ID", "KALSHI_API_KEY_ID", "KALSHI_DEMO_KEY_ID")
PEM_VARS = ("KALSHI_PRIVATE_KEY", "KALSHI_DEMO_PRIVATE_KEY")


def _first_set(names: Tuple[str, ...]) -> Tuple[Optional[str], Optional[str]]:
    """Return (value, env_var_name) for the first non-empty variable."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value, name
    return None, None


def report(status: str, detail: str, annotation: str = "") -> None:
    """Print the verdict only; mirror it into the Actions step summary + annotation.

    ``annotation`` is a short machine class (e.g. ``MISSING_SECRETS``,
    ``AUTH_OK``, ``HTTP_401``) emitted as a GitHub workflow command so the run
    shows the failure class without downloading logs. Names and status codes
    only — never values.
    """
    line = f"KALSHI DEMO AUTH CHECK: {status} — {detail}"
    print(line)
    if annotation:
        # Workflow command -> run annotation, readable via the Actions API.
        print(f"::notice title=Kalshi auth check::{status}: {annotation}")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(f"### Kalshi demo auth check (read-only)\n\n**{status}** — {detail}\n")


def run_check(client_cls=KalshiClient) -> int:
    key_id, key_id_var = _first_set(KEY_ID_VARS)
    pem, pem_var = _first_set(PEM_VARS)
    if not key_id or not pem:
        missing = [n for n, v in ((KEY_ID_VARS[0], key_id), (PEM_VARS[0], pem)) if not v]
        report(
            "FAILED",
            "secrets not configured — missing "
            + " / ".join(missing)
            + " (authentication not attempted; no values printed)",
            annotation="MISSING_SECRETS " + " ".join(missing),
        )
        return 1

    try:
        client = client_cls(api_key_id=key_id, private_key_pem=pem, base_url=DEFAULT_BASES[0])
    except KalshiAuthError:
        # Exception text can echo parse fragments; class name only.
        report("FAILED", "key material invalid (Ed25519 PEM could not be loaded)",
               annotation="INVALID_KEY")
        return 1
    except Exception:  # noqa: BLE001 - never leak loader internals
        report("FAILED", "key material invalid (unexpected loader error)",
               annotation="INVALID_KEY")
        return 1

    used = f"key-id env: {key_id_var}, pem env: {pem_var}"
    last = "no base attempted"
    annotation = "UNREACHABLE"
    for base in DEFAULT_BASES:
        try:
            _data, prov = client.get("/portfolio/balance", base_url=base)
            # Read-only GET succeeded: report success only — no balance figure.
            report(
                "SUCCESS",
                f"authenticated read-only GET /portfolio/balance "
                f"(HTTP {prov.status}) on {base} · {used}",
                annotation=f"AUTH_OK http={prov.status}",
            )
            return 0
        except KalshiHTTPError as exc:
            # Status code only: response bodies and messages may echo material.
            last = f"HTTP {exc.status} on {base}"
            annotation = f"HTTP_{exc.status}"
            if exc.status in (401, 403):
                # Credentials rejected — same backend behind both bases.
                break
        except Exception:  # noqa: BLE001 - connectivity/loader surprises
            last = f"connection error on {base}"
            annotation = "UNREACHABLE"
    report("FAILED", f"authentication rejected or unreachable — {last} · {used}",
           annotation=annotation)
    return 1


def main() -> int:
    return run_check()


if __name__ == "__main__":
    sys.exit(main())
