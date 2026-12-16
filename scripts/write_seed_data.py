#!/usr/bin/env python3
"""Writes the curated register files (sources, requirements, questions, etc.).
Every source row records whether it was fetched and verified in this session. Values that
could not be confirmed are left null and flagged; nothing is inferred."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
RET = "2026-12-16"

def w(rel, obj):
    p = D / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

SOURCES = [
 # id, category, item, value, official_url, verified, how
 ("S01","Kalshi API","Demo REST Trade API root (recommended)","https://external-api.demo.kalshi.co/trade-api/v2","https://docs.kalshi.com/getting_started/demo_env",True,"Fetched docs page 2026-12-16"),
 ("S02","Kalshi API","Demo REST root (also supported)","https://demo-api.kalshi.co/trade-api/v2","https://docs.kalshi.com/getting_started/demo_env",True,"Fetched docs page 2026-12-16"),
 ("S03","Kalshi API","Demo WebSocket (recommended)","wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2","https://docs.kalshi.com/getting_started/demo_env",True,"Fetched docs page 2026-12-16"),
 ("S04","Kalshi API","Demo WebSocket (also supported)","wss://demo-api.kalshi.co/trade-api/ws/v2","https://docs.kalshi.com/getting_started/demo_env",True,"Fetched docs page 2026-12-16"),
 ("S05","Kalshi API","Auth headers KALSHI-ACCESS-KEY / -TIMESTAMP / -SIGNATURE; sign timestamp+method+path (no query)","documented scheme","https://docs.kalshi.com/getting_started/quick_start_authenticated_requests",True,"Fetched docs page 2026-12-16"),
 ("S06","Kalshi API","Key types supported: RSA (PSS/SHA-256) and Ed25519 (signs message directly)","documented","https://docs.kalshi.com/getting_started/quick_start_authenticated_requests",True,"Fetched docs page 2026-12-16"),
 ("S07","Kalshi API","Demo markets may not reflect real market prices; demo funds are mock funds","documented","https://docs.kalshi.com/getting_started/demo_env",True,"Fetched docs page 2026-12-16"),
 ("S08","Kalshi API","Market object fields: status, result (yes/no), yes_bid_dollars, yes_ask_dollars, last_price_dollars, volume_fp, close_time, settlement_value_dollars","field names per schema","https://docs.kalshi.com/api-reference/market/get-market",True,"Fetched docs page 2026-12-16 (schema example; cached data may lag seconds)"),
 ("S09","Kalshi API","Order book returns yes bids and no bids only; yes bid X equals no ask 100-X; best bid is last element","documented","https://docs.kalshi.com/api-reference/market/get-market-orderbook",True,"Fetched docs page 2026-12-16"),
 ("S10","Kalshi API","GET /markets listing with status filter and cursor pagination (response shape)","UNVERIFIED","https://docs.kalshi.com/api-reference/market/get-markets",False,"Not fetched; code handles 'markets' and 'cursor' keys defensively. Verify on first live run."),
 ("S11","Kalshi API","Fee schedule per contract","UNVERIFIED - left blank","https://kalshi.com/fee-schedule",False,"Not fetched. Paper fills require an explicit fee parameter."),
 ("S12","Kalshi site","Kalshi Pro Canvas (trending events tracker)","link only","https://pro.kalshi.com/canvas",False,"Not fetched from this sandbox; no data taken from it"),
 ("S13","NBA","Official injury report rules (5 p.m. day-before, 11am-1pm game day, 1pm for second of back-to-back)","documented","https://official.nba.com/nba-injury-report-2025-26-season/",True,"Fetched page 2026-12-16; text confirms reporting rules"),
 ("S14","NBA","Injury report PDF naming: Injury-Report_YYYY-MM-DD_HH_MMAM.pdf on ak-static.cms.nba.com/referee/injury/","pattern observed on official page links","https://www.nba.com/players/injury-report",True,"Fetched official page links for 2026-12-16 (12:00-1:30 a.m. ET)"),
 ("S15","NBA","Injury report PDF content (player status, reason)","not yet parsed in a verified run","https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-15_04_15PM.pdf",False,"Sample PDF surfaced via search only; not downloaded/verified in this session"),
 ("S16","NBA","Official schedule, scores, standings","UNVERIFIED - endpoint not selected","https://www.nba.com/schedule",False,"Link not fetched; sandbox cannot reach nba.com/stats"),
 ("S17","NBA","Team stats pages: traditional, opponent, advanced","UNVERIFIED - not re-read","https://www.nba.com/stats/teams/traditional",False,"Not fetched; the three page names are from the request, not checked"),
 ("S18","NBA","Arena coordinates (for travel distance)","UNVERIFIED - left blank","https://www.nba.com/teams",False,"No sourced coordinate table has been verified; distances are not computed"),
 ("S19","Infrastructure","GitHub Pages site URL","https://itchywonton558-del.github.io/Zencoryx2/","https://docs.github.com/en/pages",True,"Confirmed via gh api pages endpoint"),
 ("S20","Python libs","cryptography (Ed25519 signing) 51.0.1 and pypdf 7.4.0","versions installed in sandbox","https://pypi.org/project/cryptography/",True,"Installed from pypi.org in sandbox"),
]

REQUIREMENTS = [
 ("R01","Kalshi","Dashboard tracking live events until resolution with yes/no result","Partial","Job captures open markets and settled results (code); not yet run live. Results shown on Live markets page.","S08"),
 ("R02","Kalshi","Simulated paper trades with demo-account key, portfolio tracking","Partial","Paper fill engine written and tested; no strategy is frozen, so no trades are placed.","S05,S09"),
 ("R03","Kalshi","Price chart (time x, contract price y) with selectable window","Done (UI)","Live markets page draws the chart from snapshots; resolution is the snapshot cadence.","S08"),
 ("R04","Kalshi","Current liquidity: contracts available at each price","Partial","Order-book depth parsed (yes bids, yes asks derived from no bids). Needs a live run.","S09"),
 ("R05","Kalshi","Flag moves >= $0.10 with linked cause","Partial","Moves detected. Cause attribution is left UNATTRIBUTED until a verified source is added.","S08"),
 ("R06","Kalshi","Events grouped by topic, topics kept separate","Partial","Group-by-event_ticker is implemented in the table layout; topic taxonomy not defined.",""),
 ("R07","NBA","Refresh official schedule, standings, team stats, injury report per slate","Blocked","Only the injury report archiver exists. Schedule/standings/stats ingestion not built; official endpoints not verified.","S13,S16,S17"),
 ("R08","NBA","Per-game official result feed; settle only after verified finals","Blocked","No feed. Results page shows an empty, labelled table.","S16"),
 ("R09","NBA","Store every injury PDF with timestamp; diff consecutive reports","Done (code), Unverified run","Archiver stores sha256, retrieval time and diffs text. Sandbox cannot reach ak-static.cms.nba.com; will run in GitHub Actions.","S13,S14"),
 ("R10","Model","Pre-registration file per strategy, frozen before first bet","Done (code)","Freeze + hash verification + bet refusal implemented and tested. No strategy registered yet.",""),
 ("R11","Model","Tamper-evident ledger; publish hash before tip; verify after settlement","Done (code)","Hash-chain ledger with verify; git history provides publish time. Verify output stored each run.",""),
 ("R12","Site","Split projection (publishable) and bet (gated) surfaces","Done","projection.html and bet.html are separate; bet.html stays locked until gates pass.",""),
 ("R13","Model","Two independent estimators; publish disagreement as headline","Partial","Disagreement function implemented. Estimators not built (no verified inputs).",""),
 ("R14","Model","Pin home-court advantage to measured home-win rate","Done (code)","pinned_home_win_rate implemented; measurement needs official results (R08).","S16"),
 ("R15","Model","Team luck as z-score; refuse strategies leaning on teams outside noise band","Done (code)","luck_z and gate implemented; no team data yet.",""),
 ("R16","Model","Rest, back-to-back, 3-in-4 from official schedule","Done (code)","rest_flags implemented and tested; needs official schedule (R07).","S16"),
 ("R17","Model","Travel distance from sourced arena coordinates","Blocked","Haversine implemented. Coordinate table left blank (unverified).","S18"),
 ("R18","Model","Minutes redistribution: top-8 shares and replacement shares","Done (code)","Implemented and tested; needs player minutes data.",""),
 ("R19","Site","Headline = estimator disagreement, blend underneath","Not started","Depends on R13.",""),
 ("R20","Model","Price parlays with measured rho; show naive product next to it","Done (code)","parlay_probability shows naive and correlated; rho withheld if unmeasured.",""),
 ("R21","Site","Rotation availability as its own column on picks page","Not started","Bet surface locked; column to be added when picks exist.",""),
 ("R22","Model","Market-anchored prior weighted by out-of-sample log-loss","Done (code)","market_blend_weight implemented; needs out-of-sample predictions and closing lines.",""),
 ("R23","Model","Total = possessions x points-per-possession","Done (code)","expected_total implemented and tested; inputs need official team stats.","S17"),
 ("R24","Site","Injury revision time and retrieval time in Injuries banner","Done (UI)","Injuries page banner shows both; empty until first archive.","S14"),
 ("R25","Model","Settle sealed ledger from official finals at end of game day","Blocked","Depends on R08.",""),
 ("R26","Data","Re-read the three official team-stat pages and re-cut inputs","Blocked","Pages not verified in this sandbox.","S17"),
 ("R27","Data","Per-player game logs for injury-listed players","Blocked","No official source verified.",""),
 ("R28","Research","Originate own NBA lines and signals; leaderboard of strategies","Partial","Validation gates and leaderboard ranking implemented. No strategies registered.",""),
 ("R29","Research","Single bets, parlays, player-prop combos as bet types","Partial","Bet types are in the pre-registration schema; no props data source verified.",""),
 ("R30","Research","Each strategy passes validation gates (CI, permutation, FDR, sample size)","Done (code)","validation.evaluate implemented and tested.",""),
 ("R31","Research","Determine correlation values","Partial","phi_correlation implemented; needs settled data.",""),
 ("R32","Research","Generate picks for every upcoming slate","Blocked","No slate data or passing strategy.",""),
 ("R33","Research","Track how injuries affect rotation minutes and production","Partial","Minutes redistribution implemented; production data not verified.",""),
 ("R34","Site","Executive summary","Done","summary.html; states what is and is not known.",""),
 ("R35","Site","Suggestions section with review status","Done","suggestions.html with status column.",""),
 ("R36","Site","Questions / information needed before decisions","Done","questions.html lists open questions and how to close each.",""),
 ("R37","Repo","Line-by-line review of repository with links; flag irregularities","Done","See review.html and COORDINATION.md.","S01-S20"),
 ("R38","Repo","Coordination board and handoff rules","Done","COORDINATION.md updated with claims, log, PR link.",""),
 ("R39","Repo","Use GitHub only (no Vercel/Supabase/Linear/Notion/Google connectors)","Done (policy)","Conflicts with the connector list in the request; logged in Limitations.",""),
 ("R40","Ops","Scheduled job: refresh, gates, rebuild only after freshness/provenance checks","Partial","run_job.py writes status per step; freshness gate not yet enforced for schedule data.",""),
]

QUESTIONS = [
 ("Q01","Does the Kalshi demo account key work from GitHub Actions (auth + market listing)?","Unknown: sandbox cannot reach external-api.demo.kalshi.co","Run the job once in Actions; read status.json kalshi.state","Actions run log"),
 ("Q02","What is the exact response shape of GET /markets (status filter, cursor)?","Unverified","First live run; compare to docs","S10"),
 ("Q03","Which Kalshi markets are NBA markets (series/event tickers)?","Keyword match only","Inspect market titles on first run; write data/config/kalshi_filter.json","S08"),
 ("Q04","What is the fee schedule for demo trades and for real trades?","Unverified; paper fills need a fee input","Read the official fee schedule and set fee_per_contract","S11"),
 ("Q05","Which official NBA endpoint gives the schedule, final scores and quarter scores?","Not selected or verified","Fetch nba.com schedule/scoreboard pages and record the exact URL + sample","S16"),
 ("Q06","Do official team stats (traditional, opponent, advanced) match what the model needs?","Not re-read","Fetch the three official pages; record column definitions","S17"),
 ("Q07","What are verified arena coordinates for each team?","Blank","Source a table from an official or primary reference; record URL per row","S18"),
 ("Q08","What are the injury PDF contents and can they be parsed reliably?","Only text extraction tested on the synthetic test; sample not downloaded","Archive first live PDFs; check parsed lines against the PDF visually","S14,S15"),
 ("Q09","What is the true out-of-sample edge of any signal vs the closing market?","No data","Accumulate paper bets under a frozen pre-registration","R10"),
 ("Q10","How strongly are NBA outcomes correlated across leg pairs (rho)?","Not measured","Measure from settled official results","R20"),
 ("Q11","Is the Pythagorean exponent (13.91) appropriate for this data?","Modelling assumption","Fit on held-out seasons; document the fit","data/config/model_assumptions.json"),
 ("Q12","Which events caused each >= $0.10 Kalshi price jump?","Unattributed","Manual or automated news/source linking with timestamps","S08"),
 ("Q13","Is the pasted demo private key still active, and should it be rotated?","Key was posted in chat","Owner to revoke/rotate in Kalshi account settings","COORDINATION.md"),
 ("Q14","Should the Vercel, Supabase, Linear, Notion and Google connectors be used?","Request conflicts (both 'use only GitHub' and connector list)","Owner decision","Request text"),
 ("Q15","Which other agent sessions claimed tasks on the other remote branches?","Branches exist on origin; contents not readable from this session","Check COORDINATION.md on those branches after they are rebased onto main","git ls-remote"),
]

SUGGESTIONS = [
 ("G01","Show a 'last verified' timestamp on every table row (not only in the banner).","Open","Trust and auditability"),
 ("G02","Add a per-market detail page: rules text, close time, settlement value, and the official source link.","Open","Decision support"),
 ("G03","Add WebSocket streaming for prices instead of 15-minute snapshots, so the chart is truly live.","Open","Live interactivity (needs demo WebSocket test)"),
 ("G04","Add email/Discord alert for moves >= $0.10 once attribution is in place.","Open","Live tracking"),
 ("G05","Add a reviewer column (accept / reject) to this table, editable via a GitHub issue template.","Open","Review workflow"),
 ("G06","Publish the ledger verify result on the home page with the chain head hash.","Open","Tamper evidence"),
 ("G07","Pin the chart to a fixed time-window selector with seconds/minutes/hours and a zoom reset.","Open","Usability"),
 ("G08","Split the nav into 'Trade' and 'Research' groups to keep topics separate.","Open","Simplicity"),
]

LIMITATIONS = [
 ("L01","Network allowlist","This sandbox can reach only github.com, api.github.com, codeload.github.com, registry.npmjs.org, pypi.org and files.pythonhosted.org. Kalshi demo hosts, nba.com, and cdn.nba.com returned no response (HTTP 000) during this session.","Live data was not pulled here; run in GitHub Actions instead."),
 ("L02","Connectors","The request asks for Vercel, Supabase, Linear, Notion, Google Docs and Sheets, and also 'use only GitHub'. This session follows 'use only GitHub'. Those connectors were not used.","Owner decision (Q14)."),
 ("L03","Credentials","A Kalshi demo private key was pasted in the request. It is not written to the repository. It must be rotated by the owner.","Owner action (Q13)."),
 ("L04","Branch model","The coordination text names session branches session-<id>/<task>; the platform requires the current branch only. Work is on the current branch.","Logged."),
 ("L05","Shared board","Other remote branches (arena/4675069f, arena/613405b1, arena/a11b940d) exist on origin; their contents could not be fetched, so claims there are unknown.","Check before merge."),
 ("L06","Official data","No official NBA schedule, scores, standings, stats or arena coordinates are verified in the repository yet.","Values left blank and flagged."),
 ("L07","Storage","Raw injury PDFs are not committed; they are uploaded as workflow artifacts. Snapshots are appended to git and will grow.","Consider external storage after a month."),
 ("L08","Model assumptions","Pythagorean exponent, validation thresholds, and move threshold are assumptions, listed in model_assumptions.json.","Review before any strategy is pre-registered."),
 ("L09","Chart resolution","Price snapshots come on a schedule (15 minutes), so the chart cannot show true seconds resolution yet.","Upgrade to WebSocket (G03)."),
 ("L10","Pages build","The static site is generated by scripts/build_site.py and committed. GitHub Pages is configured from the branch root.","Re-run the build after data changes."),
]

ASSUMPTIONS = [
 ("M01","PYTHAG_EXPONENT","13.91","Modelling assumption; not from an official source","Q11"),
 ("M02","LUCK_BAND (|z| threshold)","2.0","Modelling convention","Q11"),
 ("M03","Price move threshold","0.10 USD","Requested by user","R05"),
 ("M04","Validation: min out-of-sample bets","200 (set per pre-registration)","Modelling choice","R30"),
 ("M05","Validation: significance","alpha = 0.05; FDR q < 0.10","Modelling convention","R30"),
 ("M06","Fee per contract in paper trades","none (must be passed explicitly)","Fee schedule unverified","S11"),
]

FLAGGED = [
 ("F01","Security","Kalshi demo private key was pasted in the request. Treated as exposed. Not written to any file or secret.","Owner: rotate in Kalshi; do not reuse.","https://docs.kalshi.com/getting_started/quick_start_authenticated_requests","Open"),
 ("F02","Access","Kalshi demo host, nba.com and cdn.nba.com returned no response from the build sandbox (HTTP 000). No live values were verified.","First scheduled run in Actions must show kalshi.state = ok in data/status.json.","https://docs.kalshi.com/getting_started/demo_env","Open"),
 ("F03","Source","Kalshi GET /markets listing response shape was not fetched; code handles the documented keys defensively.","Verify on the first live run; log any difference.","https://docs.kalshi.com/api-reference/market/get-market","Open"),
 ("F04","Source","NBA schedule, scores, standings, team stats and arena coordinates have no verified endpoint in this repository.","Record exact URLs and a sample of each, with retrieval time.","https://www.nba.com/stats","Open"),
 ("F05","Scope","The request says 'use only GitHub' and also lists Vercel, Supabase, Linear, Notion, Google Docs and Google Sheets.","Owner decision (Q14).","","Open"),
 ("F06","Secrets","Writing KALSHI_API_KEY_ID / KALSHI_PRIVATE_KEY repository secrets failed with HTTP 403. The scheduled job cannot authenticate to Kalshi until the owner adds them.","Owner: add both secrets in repository settings. Nothing was committed as a workaround.","https://docs.github.com/en/actions/security-guides/encrypted-secrets","Open"),
 ("F07","Model","Pythagorean exponent 13.91 is a modelling assumption, not from an official source.","Fit and document on held-out seasons.","","Open"),
 ("F08","Chart","The live chart uses the job's snapshot cadence (15 minutes), not seconds.","WebSocket upgrade (suggestion G03).","https://docs.kalshi.com/getting_started/demo_env","Open"),
 ("F09","Pages","Pages is deployed by the upstream .github/workflows/pages.yml (Actions). The branch-source setting was observed as legacy on main earlier; the build type must be confirmed after this merge.","Confirm Pages build type and the deployed commit after merge.","https://docs.github.com/en/pages","Open"),
 ("F10","Overlap","nba_lab/prereg.py and nba_lab/ledger.py duplicate research/strategy_engine.py (freeze and ledger) with different formats.","Owner to pick one format; until then both are documented.","https://github.com/itchywonton558-del/Zencoryx2/blob/main/research/README.md","Open"),
 ("F11","Automation","The scheduled job (job.yml) pushes to main every 15 minutes. This can race with PRs and makes history noisy.","Review the cadence and add a bot branch if preferred.","https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule","Open"),
 ("F12","Connector scope","Vercel, Supabase, Linear, Notion and Google connectors were not used (GitHub-only instruction).","Owner decision.","","Open"),
]

SOURCES_OUT = [dict(zip(["id","category","item","value","official_url","verified","how_checked"], s)) for s in SOURCES]
w("sources.json", SOURCES_OUT)
w("requirements.json", [dict(zip(["id","area","requirement","status","notes","source_ids"], r)) for r in REQUIREMENTS])
w("questions.json", [dict(zip(["id","question","current_state","how_to_close","source_or_ref"], q)) for q in QUESTIONS])
w("suggestions.json", [dict(zip(["id","suggestion","review_status","rationale"], s)) for s in SUGGESTIONS])
w("limitations.json", [dict(zip(["id","area","detail","action"], l)) for l in LIMITATIONS])
w("config/model_assumptions.json", [dict(zip(["id","name","value","basis","ref"], m)) for m in ASSUMPTIONS])
w("flagged.json", [dict(zip(["id","type","detail","action","source_url","status"], f)) for f in FLAGGED])
w("config/kalshi_filter.json", {"keywords": ["NBA"], "note": "Keyword filter over title/subtitle/tickers. Refine after first live run (Q03)."})
w("config/arenas.json", {"note": "Coordinates intentionally blank: no sourced table verified (Q07).", "arenas": []})
w("games.json", {"note": "Official per-game result feed not yet connected (R08). No rows are invented.", "games": []})
w("retrieved_on.json", {"date": RET})
print("wrote seed data")
