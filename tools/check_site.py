"""Local-link + HTML sanity check for the generated site (CI gate)."""
import re, sys
from html.parser import HTMLParser
from pathlib import Path
ROOT = Path(__file__).parent.parent
PAGES = ["index.html","live.html","projection.html","picks.html","slate.html","injuries.html","strategy.html","portfolio.html","data.html","suggestions.html","review.html","charts.html","questions.html","kalshi-live.html","register.html","connections.html","directory.html"]
class P(HTMLParser):
    def __init__(self): super().__init__(); self.links=[]; self.rows=0; self.rows_with_link=0; self._in_row=False; self._row_link=False
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "a" and d.get("href"): self.links.append(d["href"])
        if tag == "tr": self._in_row=True; self._row_link=False
    def handle_data(self, data):
        if self._in_row and data.strip(): pass
    def handle_endtag(self, tag):
        if tag == "tr" and self._in_row:
            self.rows += 1; self._in_row=False
failures = []
for name in PAGES:
    f = ROOT/name
    if not f.exists(): failures.append(f"{name}: missing"); continue
    p = P(); p.feed(f.read_text())
    for href in p.links:
        if href.startswith(("http://","https://","mailto:","#")): continue
        target = href.split("#")[0]
        if target and not (ROOT/target).exists(): failures.append(f"{name}: broken local link {href}")
print(f"checked {len(PAGES)} pages, failures={len(failures)}")
for x in failures: print(" FAIL:", x)
sys.exit(1 if failures else 0)
