#!/usr/bin/env python3
"""Validate internal navigation and table-source links for the static Pages site."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, unquote
import sys

ROOT = Path(__file__).resolve().parents[1]

class AuditParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()
        self.table_rows = []
        self.row_links = 0
        self.row_has_data = False
        self.in_row = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.ids.add(attrs['id'])
        if tag == 'a' and attrs.get('href'):
            self.links.append(attrs['href'])
            if self.in_row:
                self.row_links += 1
        if tag == 'td' and self.in_row:
            self.row_has_data = True
        if tag == 'tr':
            self.in_row = True
            self.row_links = 0
            self.row_has_data = False
    def handle_endtag(self, tag):
        if tag == 'tr' and self.in_row:
            if self.row_has_data:
                self.table_rows.append(self.row_links)
            self.in_row = False

errors = []
html_files = sorted(ROOT.rglob('*.html'))
if not html_files:
    errors.append('No HTML files found')
for file in html_files:
    parser = AuditParser()
    parser.feed(file.read_text(encoding='utf-8'))
    rel = file.relative_to(ROOT)
    for href in parser.links:
        parsed = urlparse(href)
        if parsed.scheme or href.startswith('//'):
            if parsed.scheme and parsed.scheme not in ('https', 'mailto'):
                errors.append(f'{rel}: non-HTTPS external link: {href}')
            continue
        target_path = unquote(parsed.path)
        target = (file.parent / target_path).resolve() if target_path else file.resolve()
        if not target.exists() or ROOT not in target.parents and target != ROOT:
            errors.append(f'{rel}: broken or escaping local link: {href}')
            continue
        if parsed.fragment and target.suffix.lower() == '.html':
            target_parser = AuditParser()
            target_parser.feed(target.read_text(encoding='utf-8'))
            if unquote(parsed.fragment) not in target_parser.ids:
                errors.append(f'{rel}: missing fragment #{parsed.fragment} in {target.relative_to(ROOT)}')
    for number, count in enumerate(parser.table_rows, 1):
        if count == 0:
            errors.append(f'{rel}: table row {number} has no source/reference link')

# Guard deployable client files against accidentally adding credentials or local API calls.
key_marker = '-----BEGIN ' + 'PRIVATE KEY-----'
for file in [p for p in ROOT.rglob('*') if p.is_file() and p.suffix.lower() in ('.html', '.js')]:
    try:
        text = file.read_text(encoding='utf-8')
    except (UnicodeDecodeError, OSError):
        continue
    lower = text.lower()
    if key_marker.lower() in lower or ('-----begin ' + 'ed25519 private key-----') in lower:
        errors.append(f'{file.relative_to(ROOT)}: private key PEM marker found')
    if 'localhost' + ':' in lower or '127.0.0.1' + ':' in lower:
        errors.append(f'{file.relative_to(ROOT)}: browser-local host reference found')

if errors:
    print('\n'.join(f'ERROR: {e}' for e in errors))
    sys.exit(1)
print(f'OK: checked {len(html_files)} HTML pages; internal links, fragments, table references and secret/local-host guards pass.')
