"""Terminal, provenance and demo-execution safety tests (no network required)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from tools import market_terminal as terminal
from tools import paper_trade as paper

ROOT = Path(__file__).resolve().parents[1]


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag in ('a', 'link', 'script'):
            self.links.append(d.get('href') or d.get('src') or '')


class TerminalTests(unittest.TestCase):
    def test_fixed_point_and_missing_values(self):
        row = terminal.normalize({'ticker':'KXNBAGAME-26DEC16SACOKC-SAC','yes_bid_dollars':'0.1200','yes_ask_fp':'1300','volume_fp':'1250','status':'active'}, '2026-12-16T08:00:00Z')
        self.assertEqual(row['yes_bid'], .12)
        self.assertIsNone(row['yes_ask'])  # undocumented price fixed-point field is not guessed
        self.assertEqual(row['volume'], 1250.0)
        self.assertIsNone(row['no_bid'])
        self.assertEqual(row['topic'], 'Game winner')

    def test_orderbook_complement_and_empty(self):
        b = terminal.orderbook({'orderbook_fp': {'yes_dollars':[['0.1000','50.25']], 'no_dollars':[['0.8000','12.50']]}}, 'X')
        self.assertEqual(b['yes_bids'], [[.1,50.25]])
        self.assertEqual(b['no_bids'], [[.8,12.5]])
        self.assertEqual(terminal.orderbook({}, 'X')['yes_bids'], [])

    def test_jump_threshold_and_source_kind(self):
        history = {'X': [terminal.point('X','2026-12-16T08:00:00Z',.20,'https://example.invalid','trade-print'), terminal.point('X','2026-12-16T08:00:01Z',.30,'https://example.invalid','trade-print'), terminal.point('X','2026-12-16T08:00:02Z',.80,'https://example.invalid','candle')]}
        jumps = terminal.detect_jumps(history, {'X': {'title':'X'}})
        self.assertEqual(len(jumps), 1)
        self.assertEqual(jumps[0]['delta'], .1)
        self.assertEqual(jumps[0]['interval_seconds'], 1)
        self.assertEqual(jumps[0]['cause_status'], 'unverified')

    def test_history_dedupes_same_timestamp_kind_source(self):
        history = {}
        p = terminal.point('X','2026-12-16T08:00:00Z',.2,'https://example.invalid','quote')
        terminal.merge_points(history,'X',[p,p])
        self.assertEqual(len(history['X']), 1)

    def test_live_retains_resolved_and_reads_nested_events(self):
        old_ticker='KXNBAGAME-26DEC15SASCLE-SAS'
        old={'markets':[{'ticker':old_ticker,'event_ticker':'KXNBAGAME-26DEC15SASCLE','series_ticker':'KXNBAGAME','status':'finalized','result':'yes','retrieved_at':'2026-12-16T08:00:00Z'}], 'events':[]}
        nested='KXNBAGAME-26DEC16MILHOU-MIL'
        class FakeAPI:
            def __init__(self,base=terminal.BASE): self.base=base; self.calls=[]
            def call(self,path,params=None,method='GET',body=None):
                rec={'url':self.base+path,'status':200,'retrieved_at':'2026-12-16T16:00:00Z'}; self.calls.append(rec)
                if path=='/events' and params.get('status')=='unopened':
                    return {'events':[{'event_ticker':'KXNBAGAME-26DEC16MILHOU','title':'MIL @ HOU','markets':[{'ticker':nested,'status':'active','yes_bid_dollars':'0.11','yes_ask_dollars':'0.12','yes_bid_size_fp':'292.51'}]}]},rec
                return {},rec
        with patch.object(terminal,'API',FakeAPI), patch.object(terminal.time,'sleep',return_value=None):
            markets,events,books,sources,calls,mode=terminal.live_sources({},old)
        self.assertEqual(mode,'live'); self.assertEqual(markets[old_ticker]['result'],'yes')
        self.assertEqual(markets[nested]['yes_bid_size'],292.51); self.assertIn('KXNBAGAME-26DEC16MILHOU',events)

    def test_html_local_links_exist(self):
        parser = Links(); parser.feed((ROOT/'market-terminal.html').read_text())
        for href in parser.links:
            if href and not href.startswith(('http://','https://','#','mailto:')):
                self.assertTrue((ROOT/href.split('#')[0]).exists(), href)


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.old_dir, self.old_ledger = paper.OUT_DIR, paper.LEDGER
        paper.OUT_DIR = self.tmp.name; paper.LEDGER = str(Path(self.tmp.name)/'ledger.jsonl')
        self.addCleanup(self.restore)
    def restore(self):
        paper.OUT_DIR, paper.LEDGER = self.old_dir, self.old_ledger

    def test_snapshot_selection_uses_game_row_retrieval(self):
        now = datetime.now(timezone.utc)
        terminal = {'generated_at': now.isoformat(), 'latest_market_retrieved_at': now.isoformat(),
                    'markets': [{'ticker': 'KXNBAGAME-A',
                                 'retrieved_at': (now - timedelta(hours=4)).isoformat()}]}
        legacy = {'generated_at': (now - timedelta(minutes=30)).isoformat(),
                  'latest_market_retrieved_at': (now - timedelta(minutes=20)).isoformat(),
                  'markets': [{'ticker': 'KXNBAGAME-B',
                               'retrieved_at': (now - timedelta(minutes=10)).isoformat()}]}
        with patch.object(paper, 'load_json', side_effect=lambda path: terminal if path == paper.TERMINAL else legacy):
            self.assertIs(paper.snapshot_for_signals(), legacy)

    def test_ticker_orientation_and_yes_suffix(self):
        d = paper.ticker_details('KXNBAGAME-26DEC16SACOKC-SAC')
        self.assertEqual((d['away'],d['home'],d['yes_team']),('SAC','OKC','SAC'))
        self.assertEqual(paper.ticker_details('KXNBAGAME-26DEC16SACOKC-BOS'),{})

    def test_official_result_requires_quarter_verification(self):
        row={'date':'12/16/2026','home':{'tri':'OKC','score':110},'away':{'tri':'SAC','score':100},'home_sum_matches_final':True,'away_sum_matches_final':True}
        self.assertIs(paper.official_result_for('26DEC16','SAC','OKC',[row]),row)
        row['away_sum_matches_final']=False
        self.assertIsNone(paper.official_result_for('26DEC16','SAC','OKC',[row]))

    def test_ledger_hash_matches_verifier_and_detects_tamper(self):
        h=paper.append_ledger({'seq':1,'kind':'pick','data':{'x':1}})
        self.assertEqual(h,hashlib.sha256(paper.canonical({'seq':1,'kind':'pick','data':{'x':1}})).hexdigest())
        paper.append_ledger({'seq':2,'kind':'settlement','data':{'x':2}})
        rows,problems=paper.verify_ledger(); self.assertEqual(len(rows),2); self.assertEqual(problems,[])
        rows[1]['data']['x']=3
        Path(paper.LEDGER).write_text('\n'.join(json.dumps(r) for r in rows)+'\n')
        self.assertTrue(paper.verify_ledger()[1])

    def test_settlement_waits_for_official_and_detects_mismatch(self):
        trade={'pick_id':'P','ticker':'KXNBAGAME-26DEC16SACOKC-SAC','side':'no','price_cents':88,'count':5,'fee_cents':2,'status':'open'}
        Path(paper.OUT_DIR,'trades.json').write_text(json.dumps({'trades':[trade]}))
        class Client:
            def get_market(self,ticker): return {'market':{'result':'yes'}},None
        rows,settled=paper.settle_open_picks(Client(),[],[])
        self.assertEqual(rows[0]['status'],'pending_official'); self.assertEqual(settled,[])
        official={'date':'12/16/2026','home':{'tri':'OKC','score':110},'away':{'tri':'SAC','score':100},'home_sum_matches_final':True,'away_sum_matches_final':True,'settled_from':'https://www.nba.com/game/0022600001/box-score'}
        Path(paper.OUT_DIR,'trades.json').write_text(json.dumps({'trades':[trade]}))
        rows,settled=paper.settle_open_picks(Client(),[],[official])
        self.assertEqual(rows[0]['status'],'settlement_mismatch'); self.assertEqual(settled,[])
        official['home']['score']=90
        Path(paper.OUT_DIR,'trades.json').write_text(json.dumps({'trades':[trade]}))
        rows,settled=paper.settle_open_picks(Client(),[],[official])
        self.assertEqual(rows[0]['status'],'settled'); self.assertEqual(rows[0]['pnl_cents'],-442); self.assertEqual(len(settled),1)

    def test_snapshot_selection_uses_game_row_retrieval(self):
        now=datetime.now(timezone.utc)
        docs={'data/market-terminal/live.json':{'latest_market_retrieved_at':(now-timedelta(minutes=2)).isoformat(),'markets':[{'ticker':'KXNBAGAME-X','retrieved_at':(now-timedelta(minutes=2)).isoformat()}]},
              'data/kalshi/latest_snapshot.json':{'generated_at':now.isoformat(),'markets':[{'ticker':'KXNBAGAME-Y','retrieved_at':(now-timedelta(minutes=10)).isoformat()}]}}
        with patch.object(paper,'load_json',side_effect=lambda p: docs.get(p)):
            self.assertIs(paper.snapshot_for_signals(),docs['data/market-terminal/live.json'])

    def test_h1_uses_yes_suffix_and_requires_tip_luck_and_freshness(self):
        prereg=json.loads((ROOT/'strategies/prereg/H1_fav_longshot.json').read_text())
        now=datetime.now(timezone.utc)
        snapshot={'latest_market_retrieved_at':now.isoformat(),'markets':[{'ticker':'KXNBAGAME-26DEC16SACOKC-SAC','status':'active','yes_ask':.10,'no_ask':.88,'yes_bid':.12,'yes_bid_size':100,'close_time':(now+timedelta(hours=4)).isoformat(),'retrieved_at':now.isoformat()}]}
        est={'disagreement_pp':2,'blend':{'p':.95},'headline':'ok'}
        with patch.object(paper,'game_tip',return_value=now+timedelta(hours=3)), patch.object(paper,'team_luck',return_value=.5), patch.object(paper,'estimate_game',return_value=est), patch.object(paper,'load_json',side_effect=lambda p: {'built_at':now.isoformat()} if p.endswith('status.json') else None):
            signals,_=paper.h1_signals(None,{'H1':prereg},[],snapshot)
        self.assertEqual(len(signals),1); self.assertAlmostEqual(signals[0]['p_fair_yes'],.05); self.assertEqual(signals[0]['yes_team'],'SAC')
        with patch.object(paper,'game_tip',return_value=None), patch.object(paper,'team_luck',return_value=.5), patch.object(paper,'load_json',side_effect=lambda p: {'built_at':now.isoformat()} if p.endswith('status.json') else None):
            signals,_=paper.h1_signals(None,{'H1':prereg},[],snapshot)
        self.assertEqual(signals,[])


class ClientTests(unittest.TestCase):
    def test_official_signing_excludes_body_and_query(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except ImportError:
            self.skipTest('cryptography unavailable')
        from kalshi.client import sign_message
        key=Ed25519PrivateKey.generate(); ts='1765881600000'; path='/trade-api/v2/portfolio/events/orders'
        sig=sign_message(key,ts,'POST',path+'?limit=1','{"a":1}')
        self.assertEqual(sig,sign_message(key,ts,'POST',path,'{"b":2}'))
        key.public_key().verify(base64.b64decode(sig),f'{ts}POST{path}'.encode())

    def test_demo_host_and_exposed_key_fail_closed(self):
        from kalshi.client import KalshiAuthError, KalshiClient, demo_base_only
        with self.assertRaises(KalshiAuthError): demo_base_only('https://api.elections.kalshi.com/trade-api/v2')
        client=KalshiClient(api_key_id='6a77cab2-a10a-41ff-a364-14c9a32fee8d')
        self.assertIsNone(client.private_key)
        self.assertIn('exposed',client.auth_reason)

    def test_unauthenticated_order_fails_before_network(self):
        from kalshi.client import KalshiAuthError, KalshiClient
        client = KalshiClient(api_key_id='rotated-test-id',
                              base_url='https://external-api.demo.kalshi.co/trade-api/v2')
        with patch.object(client.session, 'request', side_effect=AssertionError('network must not be called')):
            with self.assertRaises(KalshiAuthError):
                client.create_order('KXNBAGAME-26DEC16SACOKC-SAC', 'buy', 'yes', 1, 50)

    def test_v2_order_payload_complements_no_price(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization
        except ImportError:
            self.skipTest('cryptography unavailable')
        from kalshi.client import KalshiClient
        key=Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()
        client=KalshiClient(api_key_id='rotated-test-id',private_key_pem=key)
        captured={}
        def post(path,payload): captured.update(path=path,payload=payload); return {},None
        client.post=post
        client.create_order('KXNBAGAME-26DEC16SACOKC-SAC','buy','no',5,88,client_order_id='P-test')
        self.assertEqual(captured['path'],'/portfolio/events/orders')
        self.assertEqual(captured['payload']['side'],'ask')
        self.assertEqual(captured['payload']['price'],'0.1200')
        self.assertEqual(captured['payload']['count'],'5.00')
        self.assertEqual(captured['payload']['self_trade_prevention_type'],'taker_at_cross')


if __name__ == '__main__':
    unittest.main()
