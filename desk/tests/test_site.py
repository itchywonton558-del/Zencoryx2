"""Static checks for the published site: links, bundles, and the no-secrets rule."""
from __future__ import annotations

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML_PAGES = sorted(p for p in ROOT.glob("*.html"))
REQUIRED_BUNDLES = [
    "status", "markets", "series", "jumps", "results", "projections", "strategies", "portfolio",
    "backtests", "luck", "injuries", "ledger", "questions", "suggestions", "limitations", "sources",
    "exec-summary", "slate", "manifest",
]


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.scripts: list[str] = []
        self.styles: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag == "script" and attrs.get("src"):
            self.scripts.append(attrs["src"])
        if tag == "link" and attrs.get("href", "").endswith(".css"):
            self.styles.append(attrs["href"])


class TestSite(unittest.TestCase):
    def test_pages_exist_and_have_required_elements(self):
        self.assertGreaterEqual(len(HTML_PAGES), 14)
        for page in HTML_PAGES:
            text = page.read_text()
            self.assertIn('data-page="', text, f"{page.name} missing data-page")
            self.assertIn("app.js", text, f"{page.name} missing app.js")
            self.assertIn('id="app"', text, f"{page.name} missing render root")

    def test_local_links_resolve(self):
        broken = []
        for page in HTML_PAGES:
            parser = LinkParser()
            parser.feed(page.read_text())
            for href in parser.links + parser.scripts + parser.styles:
                if href.startswith(("http://", "https://", "#", "mailto:", "data:")):
                    continue
                target = (page.parent / href.split("#")[0]).resolve()
                if not target.exists():
                    broken.append(f"{page.name} -> {href}")
        self.assertEqual(broken, [], f"broken local links: {broken}")

    def test_data_page_keys_are_rendered_pages(self):
        app = (ROOT / "app.js").read_text()
        nav_keys = set(re.findall(r'\["[a-z]+\.html",\s*"[^"]+",\s*"([a-z]+)"\]', app))
        page_keys = set()
        for page in HTML_PAGES:
            m = re.search(r'data-page="([a-z]+)"', page.read_text())
            if m:
                page_keys.add(m.group(1))
        missing = nav_keys - page_keys
        self.assertEqual(missing, set(), f"nav points at pages that do not exist: {missing}")

    def test_every_loaded_bundle_exists(self):
        app = (ROOT / "app.js").read_text()
        names = set(re.findall(r'load\("([a-z\-]+)"\)', app))
        self.assertTrue(names)
        missing = [n for n in names if not (ROOT / "data" / f"{n}.json").exists()]
        self.assertEqual(missing, [], f"app.js loads bundles that are not committed: {missing}")

    def test_bundles_parse_and_have_provenance(self):
        for name in REQUIRED_BUNDLES:
            path = ROOT / "data" / f"{name}.json"
            self.assertTrue(path.exists(), f"missing bundle data/{name}.json")
            payload = json.loads(path.read_text())
            self.assertIsInstance(payload, dict, f"data/{name}.json should be an object")
        status = json.loads((ROOT / "data" / "status.json").read_text())
        self.assertIn("gates", status)
        self.assertIn("surfaces", status)
        self.assertIn("feeds", status)
        for gate in status["gates"]:
            for key in ("id", "label", "passed", "detail"):
                self.assertIn(key, gate)

    def test_no_private_key_material(self):
        needle = "PRIVATE" + " KEY"
        offenders = []
        for path in ROOT.rglob("*"):
            if path.is_dir() or ".git" in path.parts or path.suffix in {".pdf", ".pyc", ".png", ".jpg"}:
                continue
            try:
                if needle in path.read_text(errors="ignore"):
                    offenders.append(str(path.relative_to(ROOT)))
            except Exception:
                continue
        self.assertEqual(offenders, [], f"key material found in: {offenders}")

    def test_no_production_kalshi_host_in_code(self):
        allowed = "https://external-api.kalshi.com/trade-api/v2"  # documented, non-default, unused
        for path in list((ROOT / "engine").glob("*.py")) + [ROOT / "app.js"]:
            text = path.read_text()
            self.assertNotIn("api.elections.kalshi.com", text.replace(allowed, ""))
        config_text = (ROOT / "engine" / "config.py").read_text()
        self.assertIn('KALSHI_ENV = os.environ.get("KALSHI_ENV", "demo")', config_text)

    def test_pages_do_not_execute_trades(self):
        for page in HTML_PAGES:
            text = page.read_text()
            for forbidden in ("fetch(\"https://", "XMLHttpRequest", "eval("):
                self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
