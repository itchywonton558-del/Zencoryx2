from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "coverage.html", "methods.html", "review.html"]


class CollegeResearchPages(unittest.TestCase):
    def test_all_pages_and_local_navigation_exist(self):
        for page in PAGES:
            with self.subTest(page=page):
                path = ROOT / "college" / page
                self.assertTrue(path.is_file())
                text = path.read_text(encoding="utf-8")
                for target in re.findall(r'href="([^"]+)"', text):
                    if target.startswith(("https://", "mailto:", "#")):
                        continue
                    self.assertTrue((path.parent / target.split("#", 1)[0]).is_file(), target)

    def test_no_pick_claim_without_prices(self):
        text = (ROOT / "college" / "index.html").read_text(encoding="utf-8")
        self.assertIn("no picks are published", text.lower())
        self.assertIn("does not currently establish", text.lower())

    def test_coverage_has_all_five_universes_and_sources(self):
        text = (ROOT / "college" / "coverage.html").read_text(encoding="utf-8")
        for label in ["NBA", "NFL", "NCAA football", "NCAA men’s basketball", "NCAA women’s basketball"]:
            self.assertIn(label, text)
        for host in ["nba.com", "nfl.com", "ncaa.com", "draftkings.com", "kalshi.co"]:
            self.assertIn(host, text)

    def test_auth_workflow_is_dispatch_only_and_secret_safe(self):
        workflow = (ROOT / ".github" / "workflows" / "kalshi-readonly-auth.yml").read_text()
        script = (ROOT / "scripts" / "read_only_kalshi_auth.py").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertIn("secrets.KALSHI_KEY_ID", workflow)
        self.assertIn("secrets.KALSHI_PRIVATE_KEY", workflow)
        self.assertIn("client.get_balance()", script)
        self.assertNotIn("create_order", script)
        self.assertNotIn("print(key_id", script)
        self.assertNotIn("print(private_key", script)


if __name__ == "__main__":
    unittest.main()
