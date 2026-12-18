import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.rows = []
        self.current_row = None
        self.body_row = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'tr': self.current_row = []
        if tag == 'td': self.body_row = True
        if tag == 'a' and 'href' in attrs:
            self.links.append(attrs['href'])
            if self.current_row is not None: self.current_row.append(attrs['href'])

    def handle_endtag(self, tag):
        if tag == 'tr':
            if self.body_row: self.rows.append(self.current_row)
            self.current_row = None
            self.body_row = False

class ReviewPageTest(unittest.TestCase):
    def test_local_links_and_official_links_per_row(self):
        page = ROOT / 'robustness' / 'index.html'
        parser = Links()
        parser.feed(page.read_text(encoding='utf-8'))
        for link in parser.links:
            if not link.startswith('https://'):
                self.assertTrue((page.parent / link).resolve().is_file(), link)
        self.assertTrue(parser.rows)
        for row in parser.rows:
            self.assertTrue(any(x.startswith(('https://docs.kalshi.com/', 'https://www.nist.gov/')) for x in row), row)

if __name__ == '__main__': unittest.main()
