#!/usr/bin/env python3
"""Offline regression tests for the Arena cockpit and source audit."""
from __future__ import annotations

import copy
from decimal import Decimal
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import collect
import engine


class HTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.links=[]; self.scripts=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='script' and a.get('src'): self.scripts.append(a['src'])
        if tag=='link' and a.get('href'): self.links.append(a['href'])


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources=engine.read_json(engine.HERE/'sources.json')
        cls.config=engine.read_json(engine.HERE/'research.json')
        cls.output=engine.read_json(engine.HERE/'experiment.json')

    def test_six_finals_and_quarter_sums(self):
        self.assertEqual(len(self.sources['finals']),6)
        self.assertTrue(all(engine.official_final(g) for g in self.sources['finals']))
        self.assertEqual(self.sources['finals'][-1]['final_away'],120)
        self.assertEqual(self.sources['finals'][-1]['final_home'],111)

    def test_unfinal_or_quarter_mismatch_refused(self):
        g=copy.deepcopy(self.sources['finals'][0]); g['status']='IN_PROGRESS'
        self.assertFalse(engine.official_final(g)); g['status']='FINAL'; g['quarters_away'][0]+=1
        self.assertFalse(engine.official_final(g)); g=copy.deepcopy(self.sources['finals'][0]);g['quarters_away']=None
        self.assertFalse(engine.official_final(g));g=copy.deepcopy(self.sources['finals'][0]);g['final_home']=g['final_away']
        self.assertFalse(engine.official_final(g))

    def test_scores_are_reproducible(self):
        self.assertEqual(engine.score(self.sources['finals'],.60),self.output['single']['A-HOME-60'])
        self.assertEqual(engine.score(self.sources['finals'],.50),self.output['single']['A-HOME-50'])
        self.assertEqual(self.output['single']['A-HOME-60']['home_wins'],3)
        self.assertEqual(self.output['single']['A-HOME-60']['brier'],.26)
        self.assertEqual(self.output['single']['A-HOME-50']['brier'],.25)

    def test_fixture_fee_and_portfolio(self):
        self.assertEqual(engine.fee_cents(1,.50),Decimal('0.0175'))
        self.assertEqual(engine.fee_cents(100,.50),Decimal('1.7500'))
        replay=engine.paper(self.sources['finals'],self.config['paper_fixture'])
        self.assertEqual(replay,self.output['paper'])
        self.assertEqual(replay['net'],-.105)
        self.assertEqual(replay['ending_balance'],99.895)
        self.assertEqual(len(replay['trades']),6)
        self.assertTrue(all(t['status']=='SETTLED_FIXTURE' for t in replay['trades']))

    def test_pairs_are_disjoint_and_rho_blank(self):
        pairs=engine.pairs(self.sources['finals'])
        self.assertEqual([p['outcomes'] for p in pairs],[[1,1],[0,1],[0,0]])
        self.assertTrue(all(p['rho'] is None and p['naive_probability']==.36 for p in pairs))
        self.assertTrue(all(p['source_url']!=p['extra_source'] for p in pairs))

    def test_hash_chain_and_research_hash(self):
        self.assertEqual(engine.digest(self.config),self.output['research_hash'])
        self.assertEqual(engine.digest(self.sources),self.output['source_hash'])
        self.assertEqual(engine.verify(self.output['ledger']),self.output['ledger_verification'])
        self.assertTrue(engine.verify(self.output['ledger'])['valid'])
        for row in self.output['ledger']:
            self.assertLess(row['payload']['published_at_utc'],row['payload']['tip_utc'])
        damaged=copy.deepcopy(self.output['ledger']); damaged[1]['payload']['home_probability']=.61
        self.assertFalse(engine.verify(damaged)['valid'])

    def test_forward_publication_fails_after_tip(self):
        with self.assertRaisesRegex(ValueError,'not before tip'):
            engine.records(self.config,self.sources,'2026-12-18T00:00:00Z')

    def test_sources_and_rows_have_official_links(self):
        for row in self.sources['finals']+self.sources['team_stats']+self.sources['injury_examples']+self.sources['review']+self.sources['player_logs']:
            self.assertTrue(row['source_url'].startswith('https://'))
        self.assertEqual(len(self.sources['player_logs']),6)
        self.assertTrue(all(r['injury_source'].startswith('https://') for r in self.sources['player_logs']))
        self.assertEqual(len(self.sources['injury_reports']),7)
        self.assertEqual(sum(bool(r['upstream_json']) for r in self.sources['injury_reports']),3)
        self.assertEqual(self.sources['market']['occurrence_datetime'],'2026-12-17T05:30:00Z')
        self.assertEqual(self.sources['schedule_examples'][0]['tip_utc'],'2026-12-17T02:30:00Z')
        self.assertFalse(self.sources['market']['executable'])

    def test_static_page_links_and_assets_exist(self):
        parser=HTML();parser.feed((engine.ROOT/'dashboard.html').read_text())
        self.assertTrue(parser.scripts)
        for link in parser.links+parser.scripts:
            if link.startswith(('https://','#','mailto:')): continue
            self.assertTrue((engine.ROOT/link.split('#')[0]).exists(),link)
        self.assertTrue((engine.ROOT/'assets/arena.css').exists())

    def test_pdf_url_allowlist_and_revision(self):
        url=self.sources['injury_reports'][2]['url']
        self.assertEqual(collect.revision(url),'2026-12-16T00:30:00-05:00')
        self.assertEqual(collect.links(f'<a href="{url}">PDF</a>'),[url])
        with self.assertRaisesRegex(ValueError,'allowlisted'):
            collect.read('https://example.com/private',1)

    def test_collector_archives_all_links_and_hashes(self):
        urls=[row['url'] for row in self.sources['injury_reports']]
        html=''.join(f'<a href="{u}">PDF</a>' for u in urls)
        def fake(url,timeout): return html.encode() if url==collect.INDEX else b'%PDF-1.7 fixture'
        with tempfile.TemporaryDirectory() as tmp, patch.object(collect,'read',side_effect=fake), patch.object(collect,'extract',side_effect=RuntimeError('fixture extraction unavailable')):
            output=collect.collect(Path(tmp),1)
            self.assertEqual(output['pdf_count'],7)
            self.assertEqual(len(list(Path(tmp).glob('*.pdf'))),7)
            self.assertTrue(all(len(r['sha256'])==64 for r in output['archive']))
            self.assertIn('fixture extraction unavailable',output['diff_status'])

    def test_collector_rejects_empty_index_and_non_pdf(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(collect,'read',return_value=b'<html></html>'):
            with self.assertRaisesRegex(RuntimeError,'no timestamped'):
                collect.collect(Path(tmp),1)
        with tempfile.TemporaryDirectory() as tmp, patch.object(collect,'read',side_effect=[f'<a href="{self.sources["injury_reports"][0]["url"]}">PDF</a>'.encode(),b'not a PDF']):
            with self.assertRaisesRegex(RuntimeError,'not a PDF'):
                collect.collect(Path(tmp),1)


if __name__=='__main__': unittest.main()
