import unittest
from unittest.mock import patch

from sports_slate.pipeline.http import draftkings_robots_allows, fetch_url, validate_url
from sports_slate.pipeline.models import utc_now


class HttpTests(unittest.TestCase):
    def test_only_https_allowlisted_hosts(self):
        validate_url("https://cdn.nba.com/static/json/test.json")
        for url in (
            "http://cdn.nba.com/test",
            "https://example.com/test",
            "https://user:pass@cdn.nba.com/test",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url)

    def test_robots_rules(self):
        rules = "User-agent: *\nDisallow:/private\n"
        self.assertTrue(draftkings_robots_allows("https://sportsbook.draftkings.com/leagues/basketball/nba", rules))
        self.assertFalse(draftkings_robots_allows("https://sportsbook.draftkings.com/private", rules))

    @patch("sports_slate.pipeline.http.build_opener")
    def test_http_error_has_status_but_no_response_content(self, opener_factory):
        from urllib.error import HTTPError
        from io import BytesIO

        opener_factory.return_value.open.side_effect = HTTPError(
            "https://cdn.nba.com/test", 503, "unavailable", {}, BytesIO(b"secret response text")
        )
        result = fetch_url("https://cdn.nba.com/test")
        self.assertFalse(result.ok)
        self.assertEqual(result.status, 503)
        self.assertEqual(result.error, "HTTP 503")
        self.assertNotIn("secret", result.error)
        self.assertEqual(result.body, b"")


if __name__ == "__main__":
    unittest.main()
