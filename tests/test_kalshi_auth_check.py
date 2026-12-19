"""Read-only Kalshi auth check: verdict-only reporting, zero secret leakage.

All tests are offline — the client is stubbed, so no network call is made and
no repository secret (or its fake stand-in) can leave the process.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from kalshi.client import KalshiHTTPError  # noqa: E402

    auth_check = importlib.import_module("tools.kalshi_auth_check")
except ImportError:
    # Minimal CI runners (mission-ci/validate) install only pytest+cryptography;
    # kalshi.client needs `requests`, absent there. The module must still import
    # so test discovery stays green — dependent tests skip explicitly, and the
    # source-scan test below (pure file read) still runs everywhere.
    KalshiHTTPError = None
    auth_check = None

needs_client = pytest.mark.skipif(
    auth_check is None,
    reason="kalshi.client dependencies (requests) not installed on this runner",
)

KEY_VARS = ("KALSHI_KEY_ID", "KALSHI_API_KEY_ID", "KALSHI_DEMO_KEY_ID")
PEM_VARS = ("KALSHI_PRIVATE_KEY", "KALSHI_DEMO_PRIVATE_KEY")
FAKE_KEY_ID = "FAKE-KEY-ID-DO-NOT-LEAK-0001"
FAKE_PEM = "-----BEGIN FAKE-PRIVATE-KEY-MARKER-DO-NOT-LEAK-----"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in KEY_VARS + PEM_VARS + ("GITHUB_STEP_SUMMARY",):
        monkeypatch.delenv(name, raising=False)


def _set_secrets(monkeypatch, key_var="KALSHI_KEY_ID", pem_var="KALSHI_PRIVATE_KEY"):
    monkeypatch.setenv(key_var, FAKE_KEY_ID)
    monkeypatch.setenv(pem_var, FAKE_PEM)


def _run(capsys, client_cls):
    code = auth_check.run_check(client_cls=client_cls)
    return code, capsys.readouterr().out


@needs_client
def test_missing_secrets_report_failure_without_values(capsys):
    code, out = _run(capsys, client_cls=object)
    assert code == 1
    assert "FAILED" in out
    assert "secrets not configured" in out
    assert "KALSHI_KEY_ID" in out and "KALSHI_PRIVATE_KEY" in out
    # nothing secret-shaped may appear
    assert "FAKE" not in out


@needs_client
def test_success_reports_verdict_only(capsys, monkeypatch):
    _set_secrets(monkeypatch)

    class StubOk:
        def __init__(self, **kw):
            self.kw = kw

        def get(self, path, base_url=None, **kw):
            assert path == "/portfolio/balance"  # the only endpoint used
            assert base_url.startswith("https://")

            class Prov:
                status = 200

            # a balance figure the report must never echo
            return {"balance_dollars": 4983.0122}, Prov()

    code, out = _run(capsys, StubOk)
    assert code == 0
    assert "SUCCESS" in out
    assert "4983" not in out and "balance_dollars" not in out
    assert FAKE_KEY_ID not in out and FAKE_PEM not in out


@needs_client
def test_rejected_credentials_report_status_only(capsys, monkeypatch):
    _set_secrets(monkeypatch)

    class Stub401:
        def __init__(self, **kw):
            pass

        def get(self, path, base_url=None, **kw):
            raise KalshiHTTPError(401, "response body that must not leak", base_url, "GET")

    code, out = _run(capsys, Stub401)
    assert code == 1
    assert "FAILED" in out
    assert "HTTP 401" in out
    assert "must not leak" not in out
    assert FAKE_KEY_ID not in out and FAKE_PEM not in out


@needs_client
def test_fallback_secret_names_are_accepted_and_only_names_reported(capsys, monkeypatch):
    _set_secrets(monkeypatch, key_var="KALSHI_DEMO_KEY_ID", pem_var="KALSHI_PRIVATE_KEY")

    class StubOk:
        def __init__(self, **kw):
            pass

        def get(self, path, base_url=None, **kw):
            class Prov:
                status = 200

            return {}, Prov()

    code, out = _run(capsys, StubOk)
    assert code == 0
    assert "KALSHI_DEMO_KEY_ID" in out  # env var NAME is reported
    assert FAKE_KEY_ID not in out  # value never is


def test_check_module_contains_no_order_writes():
    source = (ROOT / "tools" / "kalshi_auth_check.py").read_text(encoding="utf-8")
    for pattern in ('.post(', '.delete(', '.put(', '"POST"', "'POST'",
                    '"DELETE"', "'DELETE'", '"PUT"', "'PUT'"):
        assert pattern not in source, f"write verb {pattern} found in read-only check"
