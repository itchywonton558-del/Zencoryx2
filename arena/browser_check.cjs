#!/usr/bin/env node
/* Optional headless UI regression: NODE_PATH can point to temporary npm dependencies. */
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright-core');

async function browserBinary() {
  if (process.env.CHROMIUM_EXECUTABLE) return process.env.CHROMIUM_EXECUTABLE;
  const path = require.resolve('@sparticuz/chromium');
  const module = await import(pathToFileURL(path).href);
  return module.default.executablePath();
}

async function main() {
  const base = process.env.BASE_URL || 'http://127.0.0.1:4173';
  const executablePath = await browserBinary();
  const browser = await chromium.launch({executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
  const page = await browser.newPage({viewport:{width:1365,height:900}});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(`${base}/dashboard.html?offline=1#overview`,{waitUntil:'networkidle'});
  await page.getByRole('heading',{name:'Decision cockpit.'}).waitFor();
  assert.equal(await page.locator('#market-chart .chart-point').count(),1);
  for(const view of ['projections','bets','markets','injuries','strategy','portfolio','data','review']) {
    await page.locator(`[data-view="${view}"]`).click();
    await page.waitForTimeout(60);
    const heading=await page.locator('h1').textContent();
    assert.ok(heading.length>3,`${view} heading`);
    const bad=await page.locator('tbody tr').evaluateAll(rows=>rows.filter(row=>row.querySelectorAll('td').length>1&&!row.querySelector('a[href^="https://"]')).map(row=>row.textContent));
    assert.deepEqual(bad,[],`${view} source links`);
  }
  await page.locator('[data-view="bets"]').click();
  await page.getByText('VALID · 3 records').waitFor();
  await page.locator('[data-view="markets"]').click();
  await page.getByRole('button',{name:'Seconds'}).click();
  assert.equal(await page.getByRole('button',{name:'Seconds'}).getAttribute('aria-pressed'),'true');
  assert.ok((await page.locator('#market-chart svg > title').textContent()).includes('seconds'));
  await page.getByRole('button',{name:'Hours'}).click();
  assert.equal(await page.getByRole('button',{name:'Hours'}).getAttribute('aria-pressed'),'true');
  await page.locator('[data-view="portfolio"]').click();
  await page.getByRole('button',{name:'Run deterministic replay again'}).click();
  await page.getByText('Replayed 6 fixture fills; no API call.').waitFor();
  const functions=await page.evaluate(()=>({jumps:ArenaCockpit.detectJumps([{price:.50,time:'2026-01-01T00:00:00Z'},{price:.60,time:'2026-01-01T00:01:00Z'}]),small:ArenaCockpit.detectJumps([{price:.50,time:'2026-01-01T00:00:00Z'},{price:.599,time:'2026-01-01T00:01:00Z'}]),fixture:ArenaCockpit.simulate(ArenaCockpit.state.sources.finals,ArenaCockpit.state.research.paper_fixture)}));
  assert.equal(functions.jumps.length,1);assert.equal(functions.jumps[0].context,null);assert.equal(functions.small.length,0);assert.equal(functions.fixture.trades.length,6);assert.ok(Math.abs(functions.fixture.net+.105)<1e-10);
  await page.setViewportSize({width:390,height:844});
  await page.locator('#menu-button').click();
  assert.equal(await page.locator('#menu-button').getAttribute('aria-expanded'),'true');
  await page.locator('[data-view="overview"]').click();
  assert.equal(await page.locator('#menu-button').getAttribute('aria-expanded'),'false');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  assert.deepEqual(errors,[]);
  if(process.env.SCREENSHOT) await page.screenshot({path:process.env.SCREENSHOT,fullPage:true});
  await browser.close();
  console.log('browser cockpit: 9 views, source rows, hash ledger, chart controls, replay and mobile navigation passed');
}

main().catch(error=>{console.error(error);process.exit(1);});
