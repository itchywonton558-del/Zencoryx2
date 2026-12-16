"""Shared utilities: provenance-aware HTTP fetching, canonical JSON, hashing."""
from __future__ import annotations
import hashlib, json, time, urllib.request, urllib.error
from datetime import datetime, timezone
from pathlib import Path

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def canonical(obj) -> str:
    """Deterministic JSON for hashing (sorted keys, no whitespace variance)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

class FetchResult:
    def __init__(self, url, ok, body=None, error=None, retrieved_at=None, status=None):
        self.url, self.ok, self.body = url, ok, body
        self.error, self.retrieved_at, self.status = error, retrieved_at or now_iso(), status
    def provenance(self):
        return {"source_url": self.url, "retrieved_at": self.retrieved_at,
                "ok": self.ok, "http_status": self.status, "error": self.error}

def http_get(url: str, headers=None, timeout=30) -> FetchResult:
    """GET with provenance. Never raises; failure is data, not a crash."""
    hdrs = {"User-Agent": "Mozilla/5.0 (compatible; Zencoryx2-NBA-Decision-Lab/1.0)",
            "Accept": "application/json, text/html, */*"}
    if headers: hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return FetchResult(url, True, r.read(), None, now_iso(), r.status)
    except urllib.error.HTTPError as e:
        return FetchResult(url, False, None, f"HTTP {e.code}", now_iso(), e.code)
    except Exception as e:  # DNS, TLS, timeout, blocked egress, ...
        return FetchResult(url, False, None, f"{type(e).__name__}: {e}", now_iso(), None)

def save_snapshot(raw_dir: Path, name: str, result: FetchResult) -> dict:
    """Persist a raw snapshot + sidecar provenance. Returns manifest entry."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
    path = raw_dir / f"{safe}_{stamp}.bin"
    prov = result.provenance()
    if result.ok and result.body is not None:
        path.write_bytes(result.body)
        prov["sha256"] = sha256_bytes(result.body)
        prov["bytes"] = len(result.body)
        prov["file"] = str(path)
    return prov

def load_json(path):
    with open(path, encoding="utf-8") as f: return json.load(f)

def write_json(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=False)
        f.write("\n")
