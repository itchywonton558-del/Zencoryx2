#!/usr/bin/env python3
"""Offline links, pages, strategy hashes and snapshot integrity for terminal/."""
from __future__ import annotations

import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from terminal import engine

ROOT = Path(__file__).resolve().parent


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.scripts = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'a' and a.get('href'): self.links.append(a['href'])
        if tag == 'link' and a.get('href'): self.links.append(a['href'])
        if tag == 'script' and a.get('src'): self.scripts.append(a['src'])


def main():
    errors = []
    pages = sorted(ROOT.glob('*.html'))
    for page in pages:
        parser = Links(); parser.feed(page.read_text())
        for href in parser.links + parser.scripts:
            if href.startswith(('http://', 'https://', '#', 'mailto:')): continue
            if not (page.parent / urlsplit(href).path).exists(): errors.append(f'{page.name}: missing {href}')
        if page.name != 'index.html' and not any('index.html' in h for h in parser.links): errors.append(f'{page.name}: no overview link')
    if len(pages) != 12: errors.append(f'expected 12 terminal pages; found {len(pages)}')
    snapshot = json.loads((ROOT/'data/snapshot.json').read_text())
    if not snapshot.get('markets'): errors.append('snapshot has no markets')
    if not snapshot.get('games'): errors.append('snapshot has no official game rows')
    if not snapshot.get('replay', {}).get('ledger_verify', {}).get('valid'): errors.append('snapshot replay ledger invalid')
    if not engine.verify_records(snapshot.get('replay', {}).get('ledger', []))['valid']: errors.append('replay ledger does not verify')
    if not engine.prereg_integrity()['valid']: errors.append('pre-registration hash changed')
    for game in snapshot.get('games', []):
        if game.get('verified') and (not game.get('source_url', '').startswith('https://www.nba.com/') or sum(game.get('away_quarters') or []) != game.get('away_score') or sum(game.get('home_quarters') or []) != game.get('home_score')): errors.append(f'invalid verified game {game.get("game_id")}')
    if errors:
        print('\n'.join(errors)); return 1
    print(f'Terminal site checks: {len(pages)} pages, {len(snapshot["markets"])} markets, {len(snapshot["games"])} games, ledger valid, prereg hash valid')
    return 0


if __name__ == '__main__': raise SystemExit(main())
