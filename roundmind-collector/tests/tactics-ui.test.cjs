'use strict';
/*
 * Contract tests for collector/tactics.html.
 *
 * Two layers:
 *   1. static checks on the served HTML (no innerHTML, required endpoints and
 *      selectors, link clamps, neutral wording) — always run, no dependencies;
 *   2. an optional live render check through Chrome + playwright-core, enabled
 *      by pointing ROUNDMIND_LIVE_URL / ROUNDMIND_409_URL at a running service.
 *
 *   node --test tests/tactics-ui.test.cjs
 *   ROUNDMIND_LIVE_URL='http://127.0.0.1:8766/tactics?match=<id>&round=5' \
 *   ROUNDMIND_409_URL='http://127.0.0.1:8766/tactics?match=<old-id>' \
 *   node --test tests/tactics-ui.test.cjs
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const HTML_PATH = path.join(__dirname, '..', 'collector', 'tactics.html');
const html = fs.readFileSync(HTML_PATH, 'utf8');
const script = html.slice(html.indexOf('<script>') + 8, html.lastIndexOf('</script>'));

test('page is self-contained: inline style and script, no external dependencies', () => {
  assert.match(html, /^<!doctype html>/i);
  assert.match(html, /<html lang="zh-CN">/);
  assert.match(html, /<style>[\s\S]*<\/style>/);
  assert.match(html, /<script>[\s\S]*<\/script>/);
  assert.equal(/<script[^>]+src=/.test(html), false, 'no external script');
  assert.equal(/<link[^>]+stylesheet/.test(html), false, 'no external stylesheet');
  assert.match(html, /<link rel="icon" href="\/assets\/roundmind-icon\.png">/);
  assert.match(html, /RoundMind/);
});

test('renders through DOM APIs only: no innerHTML / insertAdjacentHTML / document.write', () => {
  assert.equal(/\.innerHTML\s*=/.test(script), false, 'no innerHTML assignment');
  assert.equal(/insertAdjacentHTML/.test(script), false, 'no insertAdjacentHTML');
  assert.equal(/document\.write/.test(script), false, 'no document.write');
  assert.equal(/outerHTML\s*=/.test(script), false, 'no outerHTML assignment');
  assert.match(script, /createTextNode/);
});

test('entry contract: /tactics?match=<64 hex>&round=N', () => {
  assert.match(script, /const HEX = \/\^\[a-f0-9\]\{64\}\$\//);
  assert.match(script, /params\.get\('match'\)/);
  assert.match(script, /params\.get\('round'\)/);
  assert.match(script, /\/api\/analysis\/' \+ id \+ '\/tactics'/);
});

test('upload contract: octet-stream body, encoded filename header, real progress, 1 GiB cap', () => {
  assert.match(script, /xhr\.open\('POST', '\/api\/tactics', true\)/);
  assert.match(script, /setRequestHeader\('Content-Type', 'application\/octet-stream'\)/);
  assert.match(script, /setRequestHeader\('X-RoundMind-Filename', encodeURIComponent\(file\.name\)\)/);
  assert.match(script, /xhr\.upload\.onprogress/);
  assert.match(script, /xhr\.upload\.onload/);
  assert.match(script, /MAX_BYTES = 1024 \* 1024 \* 1024/);
  assert.match(script, /超过 1 GiB 上限/);
  assert.match(script, /\.dem\$\/i\.test\(file\.name\)/);
});

test('upload states and in-place retry', () => {
  assert.match(script, /'uploading'/);
  assert.match(script, /'parsing'/);
  assert.match(script, /'error'/);
  assert.match(script, /重试这次导入/);
  assert.match(script, /换一个文件/);
  assert.match(script, /ST\.pending/);
});

test('keeps the report URL after upload via replaceState(?match=)', () => {
  assert.match(script, /history\.replaceState/);
  assert.match(script, /fromUpload && ST\.id\) syncUrl\(\)/);
});

test('409 shows the server detail verbatim and offers a paste/select fallback', () => {
  assert.match(script, /res\.status === 409/);
  assert.match(script, /errorText\(body\.detail\)/);
  assert.match(script, /recoveryBlock\('reimport', detail\)/);
  assert.match(script, /粘贴 64 位比赛 ID/);
  assert.match(script, /选择一场近期比赛/);
  assert.match(script, /if \(typeof detail === 'string'\) return detail;/);
  assert.match(script, /res\.status === 404/);
});

test('never invents data: no follow-up GET after import, no fallback map', () => {
  assert.equal(/refreshEnvelope/.test(script), false, 'POST payload is used directly');
  assert.match(script, /const MAP_KEY = \{de_inferno:'inferno', de_mirage:'mirage', de_dust2:'dust2'\}/);
  assert.match(script, /if \(!key \|\| !ST\.id \|\| n == null \|\| t == null\) return null;/);
  assert.match(script, /ST\.env\.viewer_available && key \? key : null/);
});

test('every deep link tick is clamped into its own round', () => {
  assert.match(script, /function clampTick\(round, value\)/);
  assert.match(script, /Math\.min\(Math\.max\(out, Math\.round\(live\)\), Math\.round\(end\)\)/);
  assert.match(script, /const href = awarenessHref\(round, value, pid\);/);
  assert.match(script, /params\.set\('round', String\(n\)\);/);
  assert.match(script, /params\.set\('tick', String\(t\)\);/);
  // steamid is optional
  assert.match(script, /if \(pid != null && pid !== ''\) params\.set\('steamid', String\(pid\)\);/);
  // viewer deep link keeps the documented parameter order
  assert.match(script, /params\.set\('official', '1'\)/);
  assert.match(script, /params\.set\('analysis', '1'\)/);
  assert.match(script, /'\/viewer\/Inferno\.html\?' \+ params\.toString\(\)/);
  assert.match(script, /'\/awareness\?' \+ params\.toString\(\)/);
});

test('required regions and selectors exist', () => {
  for (const id of ['landing', 'loading', 'noticewrap', 'notice', 'report', 'strip',
    'roundsearch', 'roundlist', 'stage', 'playerlist', 'roundcount', 'playercount',
    'mapchip', 'filechip', 'cachechip', 'viewchip', 'reimport', 'overlay', 'landingDrop']){
    assert.match(html, new RegExp('id="' + id + '"'), 'missing #' + id);
  }
  assert.match(script, /#roundlist \.rrow/);
  assert.match(script, /'pcard op'/);
  assert.match(script, /'plcard'/);
  assert.match(script, /'mk split'/);
  assert.match(script, /'mk rot'/);
});

test('three phase cards plus a chronological phase timeline', () => {
  assert.match(script, /phaseHead\('开局'\)/);
  assert.match(script, /phaseHead\('中段'\)/);
  assert.match(script, /phaseHead\('最终执行'\)/);
  assert.match(script, /function timelineBlock\(round\)/);
  assert.match(script, /\.sort\(function\(a, b\)\{/);
  assert.match(script, /Number\(a\.tick\) \|\| 0\) - \(Number\(b\.tick\) \|\| 0\)/);
  assert.match(script, /分期时间线/);
});

test('optional engine fields degrade gracefully', () => {
  for (const field of ['opening_label', 'opening_zones_cn', 'review', 'phases', 'player_evidence']){
    assert.match(script, new RegExp(field), 'never reads ' + field);
  }
  assert.match(script, /Array\.isArray\(round\.phases\)/);
  assert.match(script, /Array\.isArray\(round\.player_evidence\)/);
  assert.match(script, /phasesOf\(round\)/);
});

test('summary strip covers rounds, executes, splits+median, entry median, A/B, openings', () => {
  assert.match(script, /stat\('回合'/);
  assert.match(script, /stat\('打出执行'/);
  assert.match(script, /stat\('两路夹击'/);
  assert.match(script, /进场相差中位/);
  assert.match(script, /stat\('进点中位'/);
  assert.match(script, /stat\('A \/ B'/);
  assert.match(script, /stat\('开局分布'/);
});

test('player panel shows records, not grades', () => {
  assert.match(script, /晚于 4 秒进场/);
  assert.match(script, /滞后中位/);
  assert.match(script, /首发 /);
  assert.match(script, /全部为录像记录值，不是评价/);
  for (const blame of ['失误', '错误操作', '应该', '不该', '锅']){
    assert.equal(script.includes(blame), false, 'blaming wording: ' + blame);
  }
  assert.match(script, /不推断语音沟通|不含语音沟通/);
});

test('responsive down to about 420px', () => {
  assert.match(html, /@media \(max-width:560px\)/);
  assert.match(html, /@media \(max-width:820px\)/);
  assert.match(html, /@media \(max-width:1060px\)/);
  assert.match(html, /\.hide-xs\{display:none\}/);
});

/* ── optional live render check ─────────────────────────────────────────── */
const LIVE_URL = process.env.ROUNDMIND_LIVE_URL || '';
const NO_TACTICS_URL = process.env.ROUNDMIND_409_URL || '';
const UPLOAD_DEMO = process.env.ROUNDMIND_UPLOAD_DEMO || '';
const BASE_URL = process.env.ROUNDMIND_BASE || 'http://127.0.0.1:8766';
const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PLAYWRIGHT = process.env.PLAYWRIGHT_PATH || 'C:/csdemo分析/.tools/node_modules/playwright-core';

async function withPage(run){
  const {chromium} = require(PLAYWRIGHT);
  const browser = await chromium.launch({executablePath: CHROME, headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 900}});
    const problems = [];
    page.on('pageerror', (err) => problems.push('pageerror: ' + String(err && err.message || err)));
    page.on('console', (msg) => {
      if (msg.type() !== 'error') return;
      /* Chrome logs expected non-2xx responses itself; only JS errors matter here. */
      if (/Failed to load resource/.test(msg.text())) return;
      problems.push('console.error: ' + msg.text());
    });
    await run(page, problems);
  } finally {
    await browser.close();
  }
}

test('live: report renders real cached data', {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL' : false},
  async () => {
    await withPage(async (page, problems) => {
      const response = await page.goto(LIVE_URL, {waitUntil: 'domcontentloaded'});
      assert.equal(response.status(), 200);
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      await page.waitForSelector('#roundlist .rrow', {timeout: 10000});
      await page.waitForSelector('#stage .pcard', {timeout: 10000});

      const url = new URL(LIVE_URL);
      const wantRound = Number(url.searchParams.get('round') || 1);
      const digest = url.searchParams.get('match');
      const api = await page.evaluate(async (pathname) =>
        (await (await fetch(pathname)).json()), '/api/analysis/' + digest + '/tactics');
      const rounds = await page.locator('#roundlist .rrow').count();
      const players = await page.locator('#playerlist .plcard').count();
      const cards = await page.locator('#stage .pcard').count();
      const entryRows = await page.locator('#stage table tbody tr').count();
      const selected = (await page.locator('#roundlist .rrow.on .rnum').innerText()).trim();
      const strip = await page.locator('#strip .stat').count();
      const cacheChip = (await page.locator('#cachechip').innerText()).trim();
      const mapChip = (await page.locator('#mapchip').innerText()).trim();

      assert.equal(rounds, api.rounds.length, 'round list matches payload');
      assert.equal(players, api.players.length, 'player cards match payload');
      assert.equal(cards, 3, 'three phase cards');
      assert.equal(String(selected), String(wantRound), 'requested round is selected');
      const hasBook = Array.isArray(api.book) && api.book.length > 0;
      const hasEconomy = Boolean((api.summary || {}).economy);
      const expectedStrip = 6 + (hasBook ? 2 : 0) + (hasEconomy ? 1 : 0);
      assert.equal(strip, expectedStrip,
        'summary strip has ' + expectedStrip + ' stats (got ' + strip + ')');
      assert.equal(await page.locator('#econrow').count() > 0, hasEconomy,
        'economy chips only when the payload carries economy');
      if (hasEconomy){
        assert.equal(await page.locator('.stat.clickable').count(), (hasBook ? 2 : 0) + 1,
          'economy tile joins the pattern tiles');
        const liveRound = api.rounds.find((item) => Number(item.number) === wantRound) || api.rounds[0];
        const liveEcon = liveRound.economy || {};
        for (const side of ['T', 'CT']){
          if (!liveEcon[side]) continue;
          const chip = page.locator('#econrow .econ').filter({hasText: side === 'T' ? 'T' : 'CT'}).first();
          assert.ok(await chip.count() > 0, 'chip for side ' + side);
          const label = liveEcon[side].label || '经济未知';
          assert.match(await chip.innerText(), new RegExp(label));
          if (liveEcon[side].equipment_average == null){
            assert.doesNotMatch(await chip.innerText(), /\$0(?!\d)/, 'unknown economy never shows $0');
            assert.match(await chip.innerText(), /装备未记录|经济未知/);
          } else {
            assert.match(await chip.innerText(), /人均 \$\d+/);
          }
        }
        const liveNote = typeof liveEcon.note === 'string' ? liveEcon.note.trim() : '';
        if (liveNote){
          assert.equal((await page.locator('#econnote .ent').innerText()).trim(), liveNote);
          const stageText = await page.locator('#stage').innerText();
          assert.equal(stageText.split(liveNote).length - 1, 1,
            'the economy note appears exactly once (not duplicated in 判读依据)');
        }
      }
      assert.equal(await page.locator('#booksec').count(), hasBook ? 1 : 0,
        'book section only when the payload carries the catalogue');
      assert.equal(await page.locator('.stat.clickable').count(),
        (hasBook ? 2 : 0) + (hasEconomy ? 1 : 0), 'tiles match the payload dimensions');
      if (hasBook){
        const selectedRound = api.rounds.find((item) => Number(item.number) === wantRound) || api.rounds[0];
        const livePatterns = Array.isArray(selectedRound.patterns) ? selectedRound.patterns : [];
        assert.equal(await page.locator('#booksec .bp').count(), livePatterns.length,
          'one chip per live pattern');
        assert.equal(await page.locator('#booksec .bp.baseline').count(),
          livePatterns.filter((p) => p.baseline).length, 'baseline chips marked secondary');
        if (selectedRound.primary){
          assert.equal((await page.locator('#booksec .bp.primary').innerText()).trim()
            .startsWith(selectedRound.primary), true, 'primary chip highlighted');
        }
        if (Array.isArray(api.unclaimed) && api.unclaimed.length){
          const unclaimedText = await page.locator('#booksec .unclaimed').innerText();
          assert.match(unclaimedText, new RegExp('本场无法判定：' + api.unclaimed[0].label));
        }
        const distinctCount = Object.keys((api.summary || {}).distinctive_patterns || {}).length;
        const baselineCount = ((api.summary || {}).baseline_patterns || []).length;
        const expectedTiles = [String(distinctCount), String(baselineCount)];
        const econRows = Object.entries((api.summary || {}).economy || {});
        if (econRows.length){
          const order = ['手枪局', '经济局', '强起', '满装', '经济未知'];
          const rank = (label) => (order.indexOf(label) < 0 ? 99 : order.indexOf(label));
          econRows.sort((a, b) => (b[1] - a[1]) || (rank(a[0]) - rank(b[0])));
          expectedTiles.push(econRows[0][0]);
        }
        assert.deepEqual(await page.locator('.stat.clickable .val').allInnerTexts(),
          expectedTiles, 'tile values follow the summary dimensions');
        await page.locator('.stat.clickable', {hasText: '背景特征'}).click();
        await page.waitForSelector('#stripmore:not([hidden])');
        assert.equal(await page.locator('#stripmore .sditem').count(), baselineCount,
          'baseline listing lists every baseline label');
        await page.locator('.stat.clickable', {hasText: '背景特征'}).click();
      }
      assert.equal(cacheChip, '缓存读取');
      assert.ok(mapChip.length > 0);
      const selectedIndex = api.rounds.findIndex((item) => Number(item.number) === wantRound);
      const round = api.rounds[selectedIndex];
      if (round.execute && Array.isArray(round.execute.entries) && round.execute.entries.length){
        assert.ok(entryRows >= round.execute.entries.length, 'entry rows rendered');
      }

      /* out-of-book signals: rendered only when the round carries them */
      const liveSignals = Array.isArray(round.signals) ? round.signals : [];
      assert.equal(await page.locator('#sigblock').count(), liveSignals.length ? 1 : 0,
        'signal block only when the round has signals');
      if (liveSignals.length){
        assert.equal(await page.locator('#sigblock .sig').count(), liveSignals.length,
          'one chip per signal');
        const labels = await page.locator('#sigblock .sig .sigl').allInnerTexts();
        assert.deepEqual(labels, liveSignals.map((item) => item.label));
        const hints = await page.locator('#sigblock .sighint').innerText();
        assert.match(hints, /不在战术库里/);
      }

      /* every rendered tick link must point at this round and stay in bounds */
      const links = await page.locator('#stage a.tick').evaluateAll((nodes) =>
        nodes.map((node) => node.getAttribute('href')));
      assert.ok(links.length > 0, 'tick links rendered');
      for (const href of links){
        const params = new URL(href, LIVE_URL).searchParams;
        assert.equal(params.get('match'), api.id);
        assert.equal(Number(params.get('round')), wantRound);
        const tick = Number(params.get('tick'));
        assert.ok(Number.isFinite(tick), 'tick is numeric: ' + href);
        assert.ok(tick >= round.live_tick && tick <= round.end_tick,
          'tick ' + tick + ' inside ' + round.live_tick + '-' + round.end_tick);
      }

      /* 3D links only when the service says the viewer is usable for this map */
      const deep3d = await page.locator('a.tick3d').evaluateAll((nodes) =>
        nodes.map((node) => node.getAttribute('href')));
      const KEYED = {de_inferno: 'inferno', de_mirage: 'mirage', de_dust2: 'dust2'};
      if (api.viewer_available && KEYED[api.map]){
        assert.ok(deep3d.length > 0, '3D links offered when viewer_available');
        for (const href of deep3d){
          const params = new URL(href, LIVE_URL).searchParams;
          assert.equal(params.get('official'), '1');
          assert.equal(params.get('analysis'), '1');
          assert.equal(params.get('map'), KEYED[api.map]);
          assert.equal(Number(params.get('round')), wantRound);
          const tick = Number(params.get('tick'));
          assert.ok(tick >= round.live_tick && tick <= round.end_tick, '3D tick in bounds');
        }
      } else {
        assert.equal(deep3d.length, 0, 'no 3D link without a supported map');
      }

      await page.locator('#roundsearch').fill('1');
      const filtered = await page.locator('#roundlist .rrow').count();
      assert.ok(filtered >= 1 && filtered <= rounds, 'round search filters the list');
      await page.locator('#roundsearch').fill('');

      const second = page.locator('#roundlist .rrow').nth(1);
      await second.click();
      assert.match(page.url(), /round=2/);
      assert.equal((await page.locator('#roundlist .rrow.on .rnum').innerText()).trim(), '2');

      await page.setViewportSize({width: 420, height: 900});
      await page.waitForTimeout(250);
      const overflow = await page.evaluate(() =>
        document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(overflow <= 2, 'no horizontal overflow at 420px (got ' + overflow + ')');

      const shot = path.join(os.tmpdir(), 'roundmind-tactics-report.png');
      await page.setViewportSize({width: 1440, height: 900});
      await page.locator('#roundlist .rrow').nth(wantRound - 1).click();
      await page.screenshot({path: shot, fullPage: false});
      await page.locator('#strip').screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-strip.png')});
      await page.locator('.col-rounds').screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-rounds.png')});
      await page.setViewportSize({width: 420, height: 900});
      await page.waitForTimeout(200);
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-mobile.png')});
      await page.setViewportSize({width: 1024, height: 900});
      await page.waitForTimeout(200);
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-wide.png')});
      console.log('screenshot:', shot);
      console.log('rendered rounds/players/cards/entries:', rounds, players, cards, entryRows);
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

test('live: old cache shows the 409 re-import panel', {skip: !NO_TACTICS_URL ? 'set ROUNDMIND_409_URL' : false},
  async () => {
    await withPage(async (page, problems) => {
      await page.goto(NO_TACTICS_URL, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#noticewrap:not([hidden])', {timeout: 30000});
      const title = (await page.locator('#notice h2').innerText()).trim();
      assert.match(title, /还没有战术数据/);
      const text = await page.locator('#notice').innerText();
      assert.match(text, /这场比赛的旧缓存里没有战术字段/);
      assert.match(text, /服务端说明：这场比赛的缓存里没有战术报告/);
      assert.equal(await page.locator('#notice .drop').count(), 1, 'recovery drop zone');
      assert.equal(await page.locator('#notice .idin').count(), 1, 'paste fallback');
      assert.equal(await page.locator('#notice .sel').count(), 1, 'select fallback');
      await page.waitForFunction(
        () => document.querySelectorAll('#notice .sel option').length > 1,
        {timeout: 20000});
      const options = await page.locator('#notice .sel option').count();
      assert.ok(options > 1, 'recent matches listed in the fallback select');
      assert.equal(await page.locator('#report').isVisible(), false, 'no stale report shown');
      const shot = path.join(os.tmpdir(), 'roundmind-tactics-409.png');
      await page.screenshot({path: shot, fullPage: false});
      console.log('screenshot:', shot);

      if (UPLOAD_DEMO){
        /* The recovery drop zone uses the same import path: drop a demo here and
           the page must switch to the freshly imported report. */
        await page.setInputFiles('#notice input[type=file]', UPLOAD_DEMO);
        await page.waitForSelector('#report:not([hidden])', {timeout: 300000});
        assert.match(page.url(), /\/tactics\?match=[a-f0-9]{64}$/);
        assert.equal(await page.locator('#stage .pcard').count(), 3);
      }
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });


test('live: dropping one demo imports it and keeps ?match= in the URL',
  {skip: !UPLOAD_DEMO ? 'set ROUNDMIND_UPLOAD_DEMO' : false},
  async () => {
    await withPage(async (page, problems) => {
      await page.goto(BASE_URL + '/tactics', {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#landing:not([hidden])', {timeout: 20000});
      await page.waitForSelector('#landingDrop input[type=file]', {state: 'attached'});
      await page.setInputFiles('#landingDrop input[type=file]', UPLOAD_DEMO);
      await page.waitForSelector('#report:not([hidden])', {timeout: 300000});

      const url = new URL(page.url());
      const digest = url.searchParams.get('match') || '';
      assert.match(digest, /^[a-f0-9]{64}$/, 'URL keeps the imported match id');
      assert.equal(url.searchParams.get('round'), null, 'upload URL is exactly ?match=<id>');
      assert.equal(url.pathname, '/tactics');

      const rounds = await page.locator('#roundlist .rrow').count();
      assert.ok(rounds >= 1, 'rounds rendered after import');
      assert.equal(await page.locator('#stage .pcard').count(), 3, 'phase cards after import');
      const file = (await page.locator('#filechip').innerText()).trim();
      assert.ok(file.length > 0 && file.length < 80, 'filename chip shown: ' + file);
      const cache = (await page.locator('#cachechip').innerText()).trim();
      assert.ok(['命中已有缓存', '本次导入生成'].includes(cache), 'cache label: ' + cache);

      /* reloading the URL must render the same cached report without another upload */
      await page.goto(BASE_URL + '/tactics?match=' + digest, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      assert.equal(await page.locator('#roundlist .rrow').count(), rounds);
      assert.equal((await page.locator('#cachechip').innerText()).trim(), '缓存读取');

      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-upload.png'),
        fullPage: false});
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

/* Renders the engine additions (opening_label / opening_zones_cn / review /
   phases / player_evidence) from a stubbed response, without touching the
   service or its cache. */
test('live page renders engine-added fields when the payload carries them',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    const digest = 'b'.repeat(64);
    const mock = {
      id: digest, filename: 'mock-inferno.dem', cached: true, map: 'de_inferno',
      viewer_available: true, viewer_exact: true, replay_rounds: [1, 2],
      summary: {rounds: 2, executed_rounds: 1, split_rounds: 1, split_gap_median: 2.5,
        entry_seconds_median: 28.4, rotations: 1, site_mix: {A: 1, B: 0},
        opening: {'默认展开': 1, '快攻': 1}},
      players: [
        {id: '76561190000000001', name: 'Alpha', entries: 2, first_in: 1, late: 0,
          delay_median: 1.5, lanes: {'拱门': 1, '公寓': 1}, sites: {A: 2, B: 0}},
        {id: '76561190000000002', name: 'Bravo', entries: 1, first_in: 0, late: 1,
          delay_median: 6, lanes: {'香蕉道': 1}, sites: {B: 1}}
      ],
      rounds: [
        {number: 1, opening: 'default', opening_label: '默认展开 → 拱门',
          opening_zones: ['Arch', 'Apartments'], opening_zones_cn: ['拱门', '公寓'],
          live_tick: 6400, end_tick: 10000, winner_side: 'T', entry_seconds: 28.4,
          split_gap: 2.5, label: '默认展开 → 拱门 打 A',
          execute: {site: 'A', tick: 8200, count: 2,
            lanes: {'拱门': ['76561190000000001'], '公寓': ['76561190000000002']},
            entries: [{pid: '76561190000000001', tick: 8200, lane: '拱门', delay: 0},
              {pid: '76561190000000002', tick: 8360, lane: '公寓', delay: 2.5}],
            players: ['76561190000000001', '76561190000000002']},
          transition: {from: 'A', to: 'B', tick: 9000, players: ['76561190000000001'], shared: 1},
          notes: ['两路夹击同步良好'],
          review: '默认展开后在 28 秒由拱门与公寓同时进点，两路相差 2.5 秒。',
          phases: [
            {kind: 'opening', tick: 6600, title: '默认展开', evidence: '前 25 秒控住拱门与公寓',
              players: ['76561190000000001', '76561190000000002']},
            {kind: 'execute', tick: 8200, title: '进入 A 点', evidence: '2 人进点', players: ['76561190000000001']},
            {kind: 'rotate', tick: 9000, title: '转向 B 点', evidence: '1 人转移', players: ['76561190000000001']}
          ],
          player_evidence: [
            {pid: '76561190000000001', tick: 8200, title: '首个进点', evidence: '从拱门进入 A 点'},
            {pid: '76561190000000002', tick: 8360, title: '第二进点', evidence: '从公寓进入 A 点，晚 2.5 秒'}
          ]},
        {number: 2, opening: 'no_site', label: '未进点', live_tick: 10100, end_tick: 12000,
          winner_side: 'CT', notes: [], execute: null, player_evidence: []}
      ]
    };

    await withPage(async (page, problems) => {
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(mock)}));
      await page.route('**/api/matches', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({matches: [], unreadable: 0})}));

      const base = new URL(LIVE_URL).origin;
      await page.goto(base + '/tactics?match=' + digest + '&round=1', {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      await page.waitForSelector('#stage .pcard');

      const titles = await page.locator('#stage .pcard .pt').allInnerTexts();
      assert.deepEqual(titles, ['默认展开 → 拱门', '转 B 点', '打 A 点']);

      const zones = await page.locator('#stage .pcard .zn').allInnerTexts();
      assert.deepEqual(zones, ['拱门', '公寓'], 'opening_zones_cn preferred over raw names');

      const timeline = await page.locator('#stage .trow').count();
      assert.equal(timeline, 3, 'engine phases drive the timeline');
      const firstPhase = await page.locator('#stage .trow').first().innerText();
      assert.match(firstPhase, /开局/);
      assert.match(firstPhase, /6600/);

      assert.match(await page.locator('#stage .callout').innerText(), /两路相差 2.5 秒/);
      const evidence = await page.locator('#playerlist .evrow').count();
      assert.equal(evidence, 2, 'per-player evidence rows rendered');
      const evidenceTick = await page.locator('#playerlist .evrow a.tick').first().getAttribute('href');
      assert.match(evidenceTick, /round=1&tick=8200/);

      await page.locator('.col-rounds').screenshot({
        path: path.join(os.tmpdir(), 'roundmind-tactics-engine-rounds.png')});
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-engine-fields.png'),
        fullPage: false});

      await page.locator('#roundlist .rrow').nth(1).click();
      assert.match(await page.locator('#stage').innerText(), /没有形成多人进点执行/);
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-engine-empty.png'),
        fullPage: false});
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

/* ── task-6: tactic-book section, baseline marking, unclaimed line ──────── */
test('tactic-book markup: section, grouped chips, detail, unclaimed line, tiles', () => {
  assert.match(script, /id:'booksec'/);
  assert.match(script, /text:'战术库判定'/);
  assert.match(script, /class:'bookgroups'/);
  assert.match(script, /class:'bchips'/);
  assert.match(script, /'data-open':'false'/);
  assert.match(script, /class:'bdetail', hidden:true/);
  assert.match(script, /text:'怎么认'/);
  assert.match(script, /text:'录像局限'/);
  assert.match(script, /text:'本回合记录'/);
  assert.match(script, /text:'本场多数回合都成立'/);
  assert.match(script, /classes.push\('baseline'\)/);
  assert.match(script, /classes.push\('primary'\)/);
  assert.match(script, /text:'本场无法判定：'/);
  assert.match(html, /id="stripmore"/);
  assert.match(script, /tile\('战术库命中'/);
  assert.match(script, /tile\('背景特征'/);
  assert.match(script, /function jumpToPattern\(label\)/);
});

test('tactic-book reads book entries by label and degrades without them', () => {
  assert.match(script, /function bookOf\(label\)/);
  assert.match(script, /function patternsOf\(round\)/);
  assert.match(script,
    /if \(!book\.length && !patterns\.length && !unclaimed\.length && !signalRows\.length\) return null;/);
  assert.match(script, /const book = bookSection\(round\);/);
  assert.match(script, /entry\.meaning/);
  assert.match(script, /entry\.limit/);
  assert.match(script, /const stripTotal = 6 \+ tileCount;/);
  assert.match(script, /root\.classList\.toggle\('eight', stripTotal === 8\)/);
  assert.match(script, /root\.classList\.toggle\('nine', stripTotal === 9\)/);
});

const BOOK_DIGEST = 'c'.repeat(64);
const BOOK_PAYLOAD = {
  id: BOOK_DIGEST, filename: 'book-mirage.dem', cached: true, map: 'de_mirage',
  viewer_available: false, viewer_exact: false, replay_rounds: [1, 2], version: 3,
  book: [
    {family: '进攻', label: '夹 A', short: 'A split',
      meaning: '队伍分路接近 A，在后段形成配合。', limit: '两侧随后确实向 A 汇合，判断才更有把握。'},
    {family: '阵型', label: '默认展开', short: 'Default',
      meaning: '队员在不同区域分工，保留不止一个后续选择。', limit: '分散的开局可以有严密安排。'},
    {family: '转变', label: '回收转点', short: 'Regroup & rotate',
      meaning: '已经散开的队员重新聚拢，团队重心转到另一侧。', limit: '转点说的是发生过的变化。'},
    {family: '防守', label: '分区防守', short: 'Spread defense',
      meaning: '队友分处不同区域，分别提供消息。', limit: '各区人数看似相同，提供消息的人也不同。'}
  ],
  unclaimed: [{label: '假打转点', family: '转变', short: 'Fake',
    reason: '另一边出现过人或烟，只能证明发生过活动。', limit: '无法确认是有意制造误判。'}],
  summary: {
    version: 3, rounds: 2, executed_rounds: 1, split_rounds: 0, split_gap_median: null,
    entry_seconds_median: 28.4, rotations: 0, site_mix: {A: 1},
    opening: {'夹 A': 1, '未判定': 1},
    patterns: {'默认展开': 2, '分区防守': 2, '夹 A': 1, '回收转点': 1},
    baseline_patterns: ['默认展开', '分区防守'],
    distinctive_patterns: {'夹 A': 1, '回收转点': 1},
    pattern_families: {'阵型': 2, '防守': 2, '进攻': 1, '转变': 1},
    primary_patterns: {'夹 A': 1}
  },
  players: [
    {id: '76561190000000001', name: 'Alpha', entries: 1, first_in: 1, late: 0,
      delay_median: 0, lanes: {'拱门': 1}, sites: {A: 1}},
    {id: '76561190000000002', name: 'Bravo', entries: 1, first_in: 0, late: 1,
      delay_median: 2.5, lanes: {'公寓': 1}, sites: {A: 1}}
  ],
  rounds: [
    {number: 1, opening: 'default', opening_label: '夹 A', primary: '夹 A',
      opening_zones: ['Arch', 'Apartments'], opening_zones_cn: ['拱门', '公寓'],
      live_tick: 6400, end_tick: 10000, winner_side: 'T', entry_seconds: 28.4,
      label: '夹 A · 2 人进 A 点', notes: ['两路在 8 秒内先后进点'],
      execute: {site: 'A', tick: 8200, count: 2, lanes: {'拱门': ['76561190000000001']},
        entries: [{pid: '76561190000000001', tick: 8200, lane: '拱门', delay: 0},
          {pid: '76561190000000002', tick: 8360, lane: '公寓', delay: 2.5}],
        players: ['76561190000000001', '76561190000000002']},
      review: '夹 A 的两路在 8 秒内先后进入 A 点。',
      phases: [{kind: 'opening', tick: 6600, title: '默认展开', evidence: '控住拱门与公寓', players: []}],
      player_evidence: [{pid: '76561190000000001', tick: 8200, title: '首个进点',
        evidence: '从拱门进入 A 点'}],
      patterns: [
        {label: '默认展开', family: '阵型', short: 'Default', tick: 6600,
          evidence: '前 25 秒分布在拱门与公寓', players: ['76561190000000001'], baseline: true},
        {label: '分区防守', family: '防守', short: 'Spread defense', tick: 7000,
          evidence: '防守方分散在两个包点', players: ['76561190000000002'], baseline: true},
        {label: '夹 A', family: '进攻', short: 'A split', tick: 8200,
          evidence: '两路在 8 秒内先后进入 A 点',
          players: ['76561190000000001', '76561190000000002'], baseline: false},
        {label: '回收转点', family: '转变', short: 'Regroup & rotate', tick: 9000,
          evidence: '1 人从 A 转向 B', players: ['76561190000000001'], baseline: false}
      ]},
    {number: 2, opening: 'no_site', opening_label: '未判定', primary: null,
      live_tick: 10100, end_tick: 12000, winner_side: 'CT', notes: [],
      execute: null, phases: [], player_evidence: [], patterns: []}
  ]
};

test('live page renders the tactic book from a stubbed v3 payload',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(BOOK_PAYLOAD)}));
      await page.route('**/api/matches', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({matches: [], unreadable: 0})}));

      await page.goto(base + '/tactics?match=' + BOOK_DIGEST + '&round=1', {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      await page.waitForSelector('#booksec', {timeout: 10000});

      assert.equal(await page.locator('#booksec h3').innerText(), '战术库判定');
      assert.match(await page.locator('#booksec .sechead').innerText(), /主判定 夹 A/);

      const families = await page.locator('#booksec .bfam span:first-child').allInnerTexts();
      assert.deepEqual(families, ['进攻', '阵型', '转变', '防守'], 'groups follow catalogue order');
      assert.equal(await page.locator('#booksec .bp').count(), 4, 'one chip per pattern');
      assert.equal(await page.locator('#booksec .bp.baseline').count(), 2, 'baseline marked secondary');
      const primary = page.locator('#booksec .bp.primary');
      assert.equal((await primary.innerText()).trim().startsWith('夹 A'), true, 'primary chip highlighted');

      const tickLink = await page.locator('#booksec .bp.primary .tick').getAttribute('href');
      assert.match(tickLink, /\/awareness\?match=c{64}&round=1&tick=8200$/);

      await page.locator('#booksec .bp.primary .bpmain').click();
      const detail = page.locator('#booksec .bdetail');
      assert.equal(await detail.isVisible(), true);
      const text = await detail.innerText();
      assert.match(text, /队伍分路接近 A/);
      assert.match(text, /录像局限/);
      assert.match(text, /两侧随后确实向 A 汇合/);
      assert.match(text, /本回合记录/);
      assert.match(text, /两路在 8 秒内先后进入 A 点/);
      assert.equal(await page.locator('#booksec .bp.primary .bpmain').getAttribute('aria-expanded'), 'true');
      await page.locator('#booksec .bp.primary .bpmain').click();
      assert.equal(await detail.isVisible(), false, 'second click collapses the detail');

      const unclaimed = await page.locator('#booksec .unclaimed').innerText();
      assert.match(unclaimed, /本场无法判定：假打转点 — 另一边出现过人或烟/);

      assert.equal(await page.locator('.stat.clickable').count(), 2);
      await page.locator('.stat.clickable', {hasText: '战术库命中'}).click();
      await page.waitForSelector('#stripmore:not([hidden])');
      let items = await page.locator('#stripmore .sditem').allInnerTexts();
      assert.deepEqual(items.map((t) => t.replace(/\s+/g, '')),
        ['夹A×1', '回收转点×1'], 'distinctive labels with round counts');
      await page.locator('.stat.clickable', {hasText: '背景特征'}).click();
      items = await page.locator('#stripmore .sditem').allInnerTexts();
      assert.deepEqual(items.map((t) => t.replace(/\s+/g, '')),
        ['默认展开×2', '分区防守×2'], 'baseline labels with round counts');
    });
  });

test('live: book section survives an empty round, tile jump and 420px',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(BOOK_PAYLOAD)}));
      await page.route('**/api/matches', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({matches: [], unreadable: 0})}));
      await page.goto(base + '/tactics?match=' + BOOK_DIGEST + '&round=2', {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#booksec', {timeout: 30000});

      assert.match(await page.locator('#booksec').innerText(),
        /本回合的录像没有命中战术库里的条目/);
      assert.match(await page.locator('#booksec .unclaimed').innerText(), /本场无法判定：假打转点/);
      assert.equal(await page.locator('#booksec .bp').count(), 0, 'no chips on a round without patterns');

      /* tile listing jumps back to the first round that matched the label */
      await page.locator('.stat.clickable', {hasText: '战术库命中'}).click();
      await page.locator('#stripmore .sditem', {hasText: '夹 A'}).click();
      await page.waitForTimeout(150);
      assert.equal((await page.locator('#roundlist .rrow.on .rnum').innerText()).trim(), '1');
      assert.match(page.url(), /round=1/);

      await page.locator('#booksec .bp.primary .bpmain').click();
      await page.waitForTimeout(100);
      await page.setViewportSize({width: 420, height: 900});
      await page.waitForTimeout(220);
      const overflow = await page.evaluate(() =>
        document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(overflow <= 2, 'no horizontal overflow at 420px with the book section (' + overflow + ')');
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-book-mobile.png')});

      await page.setViewportSize({width: 1440, height: 900});
      await page.waitForTimeout(180);
      if (!(await page.locator('#booksec .bdetail').isVisible())){
        await page.locator('#booksec .bp.primary .bpmain').click();
      }
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-book.png')});
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

test('page keeps working when the payload has no tactic book (older shape)',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    const legacy = {
      id: 'd'.repeat(64), filename: 'legacy.dem', cached: true, map: 'de_mirage',
      viewer_available: false, viewer_exact: false, replay_rounds: [],
      summary: {rounds: 1, executed_rounds: 0, split_rounds: 0, entry_seconds_median: null,
        rotations: 0, site_mix: {}, opening: {'未进点': 1}},
      players: [],
      rounds: [{number: 1, opening: 'no_site', opening_label: '未判定', live_tick: 100,
        end_tick: 500, winner_side: 'CT', notes: [], execute: null, phases: [],
        player_evidence: []}]
    };
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(legacy)}));
      await page.goto(base + '/tactics?match=' + legacy.id, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      assert.equal(await page.locator('#booksec').count(), 0, 'no book section without a catalogue');
      assert.equal(await page.locator('.stat.clickable').count(), 0, 'no pattern tiles');
      assert.equal(await page.locator('#stripmore').isVisible(), false);
      assert.equal(await page.locator('#strip .stat').count(), 6, 'strip keeps its six stats');
      assert.equal(await page.locator('#stage .pcard').count(), 3, 'phase cards still render');
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

/* ── economy: round chips, the note, and the economy × tactic cross-tab ─── */
test('economy markup: chips, note block, unknown handling, cross-tab', () => {
  assert.match(script, /const ECON_KIND_CN = \{pistol:'手枪局', eco:'经济局', force:'强起', full:'满装', unknown:'经济未知'\}/);
  assert.match(script, /function money\(value\)/);
  assert.match(script, /function economyOf\(round\)/);
  assert.match(script, /function economyRow\(round\)/);
  assert.match(script, /id:'econrow'/);
  assert.match(script, /function economyNoteBlock\(round\)/);
  assert.match(script, /id:'econnote'/);
  assert.match(script, /'装备未记录'/);
  assert.match(script, /function economyStats\(report\)/);
  assert.match(script, /function jumpToEconomyPattern\(economyLabel, tacticLabel\)/);
  assert.match(script, /tile\('经济分布'/);
  assert.match(script, /class:'ecolist'/);
  assert.match(script, /class:'ecorow'/);
  assert.match(script, /class:'ecolabel'/);
  assert.match(script, /class:'ecotactics'/);
  // the note is rendered once: dropped from the notes list when it is the same sentence
  assert.match(script, /const econNote = econ \? econ\.note : '';/);
  assert.match(script, /return !econNote \|\| note\.trim\(\) !== econNote;/);
});

const ECON_PAYLOAD = (() => {
  const payload = JSON.parse(JSON.stringify(BOOK_PAYLOAD));
  const note = 'T 满装（每人装备约 $4300） · CT 经济局（每人装备约 $740） · T 方装备领先约 $3560';
  payload.rounds[0].economy = {
    T: {kind: 'full', label: '满装', equipment_average: 4300, equipment_total: 21500,
      balance_average: 800, spend: 20000, players: 5, sampled: 5},
    CT: {kind: 'eco', label: '经济局', equipment_average: 740, equipment_total: 3700,
      balance_average: 2600, spend: 900, players: 5, sampled: 5},
    note: note
  };
  payload.rounds[0].notes = ['两路在 8 秒内先后进点', note];
  payload.rounds[1].economy = {
    T: {kind: 'force', label: '强起', equipment_average: 2970, equipment_total: 14850,
      balance_average: 300, spend: 14500, players: 5, sampled: 5},
    CT: {kind: 'unknown', label: '经济未知', equipment_average: null, equipment_total: null,
      balance_average: null, spend: null, players: 5, sampled: 0},
    note: null
  };
  payload.rounds[1].primary = '默认展开';
  payload.rounds[1].patterns = [{label: '默认展开', family: '阵型', short: 'Default',
    tick: 10150, evidence: '前 25 秒分区活动', players: [], baseline: false}];
  payload.summary.economy = {'满装': 1, '强起': 1};
  payload.summary.economy_by_pattern = {'满装': {'夹 A': 1}, '强起': {'默认展开': 1}};
  payload.version = 4;
  return payload;
})();

test('live page renders economy chips, one note, and the economy × tactic list',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(ECON_PAYLOAD)}));
      await page.route('**/api/matches', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({matches: [], unreadable: 0})}));
      await page.goto(base + '/tactics?match=' + ECON_PAYLOAD.id + '&round=1',
        {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#econrow', {timeout: 30000});

      const chips = page.locator('#econrow .econ');
      assert.equal(await chips.count(), 2, 'one chip per side');
      const t = (await chips.nth(0).innerText()).replace(/\s+/g, ' ');
      const ct = (await chips.nth(1).innerText()).replace(/\s+/g, ' ');
      assert.match(t, /T/);
      assert.match(t, /满装/);
      assert.match(t, /人均 \$4300/);
      assert.match(ct, /CT/);
      assert.match(ct, /经济局/);
      assert.match(ct, /人均 \$740/);

      const note = 'T 满装（每人装备约 $4300） · CT 经济局（每人装备约 $740） · T 方装备领先约 $3560';
      assert.equal((await page.locator('#econnote .ent').innerText()).trim(), note);
      const stageText = await page.locator('#stage').innerText();
      assert.equal(stageText.split(note).length - 1, 1, 'the economy note appears exactly once');

      assert.equal(await page.locator('#strip .stat').count(), 9, 'nine tiles with book + economy');
      assert.equal(await page.locator('.stat.clickable').count(), 3);
      const econTile = page.locator('.stat.clickable', {hasText: '经济分布'});
      assert.equal((await econTile.innerText()).includes('强起'), true, 'dominant economy shown');

      await econTile.click();
      await page.waitForSelector('#stripmore:not([hidden])');
      assert.equal(await page.locator('#stripmore .ecorow').count(), 2, 'one row per economy');
      const firstRow = (await page.locator('#stripmore .ecorow').first().innerText()).replace(/\s+/g, ' ');
      assert.match(firstRow, /强起/);
      assert.match(firstRow, /默认展开/);
      await page.locator('#stripmore .sditem', {hasText: '默认展开'}).click();
      await page.waitForTimeout(150);
      assert.equal((await page.locator('#roundlist .rrow.on .rnum').innerText()).trim(), '2');
      assert.match(page.url(), /round=2/);

      /* unknown economy is labelled, never priced at $0 */
      const secondChips = page.locator('#econrow .econ');
      const ctSecond = (await secondChips.nth(1).innerText()).replace(/\s+/g, ' ');
      assert.match(ctSecond, /经济未知/);
      assert.match(ctSecond, /装备未记录/);
      assert.doesNotMatch(ctSecond, /\$0(?!\d)/);
      assert.match((await chips.first().innerText()).replace(/\s+/g, ' '), /强起/);
      assert.equal(await page.locator('#econnote').count(), 0, 'no note block when the note is null');

      await page.setViewportSize({width: 420, height: 900});
      await page.waitForTimeout(220);
      const overflow = await page.evaluate(() =>
        document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(overflow <= 2, 'economy row keeps 420px free of horizontal overflow (' + overflow + ')');
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-economy-mobile.png')});
      await page.setViewportSize({width: 1440, height: 900});
      await page.waitForTimeout(150);
      await page.locator('.stat.clickable', {hasText: '经济分布'}).click();
      await page.locator('#roundlist .rrow').nth(0).click();
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-economy.png')});
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

test('economy disappears silently when the payload has none',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(BOOK_PAYLOAD)}));
      await page.goto(base + '/tactics?match=' + BOOK_PAYLOAD.id, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#report:not([hidden])', {timeout: 30000});
      assert.equal(await page.locator('#econrow').count(), 0, 'no economy chips without the field');
      assert.equal(await page.locator('#econnote').count(), 0, 'no note block without the field');
      assert.equal(await page.locator('.stat.clickable', {hasText: '经济分布'}).count(), 0,
        'no economy tile without the field');
      assert.equal(await page.locator('#strip .stat').count(), 8, 'strip keeps book tiles only');
      assert.equal(await page.locator('#strip').isVisible(), true);
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

/* ── out-of-book signals: 前压 / 快速进点 ───────────────────────────────── */
test('signal markup: muted block after the book groups, no empty header', () => {
  assert.match(script, /function signalsOf\(round\)/);
  assert.match(script, /function signalStatsOf\(report\)/);
  assert.match(script, /function signalBlock\(round\)/);
  assert.match(script, /function jumpToSignal\(label\)/);
  assert.match(script, /function appendSignalsRow\(box\)/);
  assert.match(script, /id:'sigblock'/);
  assert.match(script, /class:'sigblock'/);
  assert.match(script, /text:'补充信号'/);
  assert.match(script, /不在战术库里 · 录像里的额外观察/);
  assert.match(script, /class:'sigchips'/);
  assert.match(script, /'data-open':'false'/);
  assert.match(script, /class:'sigdetail', hidden:true/);
  assert.match(script, /补充信号 · 不在战术库/);
  assert.match(script, /class:'sdsigrow'/);
  assert.match(script, /class:'sditem sigitem'/);
  // no empty block: the block element is only built when signals exist
  assert.match(script, /const signals = signalsOf\(round\);\n  if \(!signals\.length\) return null;/);
  // shared footer is appended by every panel branch
  assert.match(script, /box\.append\(list\);\n  appendSignalsRow\(box\);\n}\n\nfunction renderEconomyMore/);
  assert.match(script, /box\.append\(list\);\n  appendSignalsRow\(box\);\n}\n\nfunction jumpToPattern/);
});

const SIGNAL_PAYLOAD = (() => {
  const payload = JSON.parse(JSON.stringify(ECON_PAYLOAD));
  payload.rounds[0].patterns.push({label: '单路快 B', family: '进攻', short: 'Fast B',
    tick: 7000, evidence: '4 人沿同一路线在 20 秒内进 B', players: [], baseline: false});
  payload.rounds[0].signals = [
    {label: '前压', kind: 'out_of_book', tick: 6900,
      evidence: 'CT 在开局 8 秒内前压到 T 侧走廊', players: ['76561190000000002']},
    {label: '快速进点', kind: 'out_of_book', tick: 8200,
      evidence: '3 人同一路线 25 秒内进入 A 点',
      players: ['76561190000000001', '76561190000000002']}
  ];
  payload.rounds[1].signals = [];
  payload.summary.signals = {'前压': 1, '快速进点': 1};
  return payload;
})();

test('live page renders out-of-book signals next to the book, with a shared strip row',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(SIGNAL_PAYLOAD)}));
      await page.route('**/api/matches', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({matches: [], unreadable: 0})}));
      await page.goto(base + '/tactics?match=' + SIGNAL_PAYLOAD.id + '&round=1',
        {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#sigblock', {timeout: 30000});

      /* same round carries the book entry and the out-of-book signal */
      const bookLabels = await page.locator('#booksec .bookgroups .bp .bpl').allInnerTexts();
      assert.ok(bookLabels.includes('单路快 B'), 'book chip present');
      const signalLabels = await page.locator('#sigblock .sig .sigl').allInnerTexts();
      assert.deepEqual(signalLabels, ['前压', '快速进点'], 'signals sorted by tick');
      assert.equal(await page.locator('#booksec .bookgroups .sig').count(), 0,
        'signals are not mixed into the book groups');
      assert.match(await page.locator('#sigblock .sighint').innerText(), /不在战术库里/);

      const tickHrefs = await page.locator('#sigblock .sig .tick').evaluateAll((nodes) =>
        nodes.map((node) => node.getAttribute('href')));
      assert.match(tickHrefs[0], /\/awareness\?match=[a-f0-9]{64}&round=1&tick=6900$/);
      assert.match(tickHrefs[1], /\/awareness\?match=[a-f0-9]{64}&round=1&tick=8200$/);

      await page.locator('#sigblock .sig .sigmain').first().click();
      const detail = page.locator('#sigblock .sigdetail');
      assert.equal(await detail.isVisible(), true);
      const detailText = await detail.innerText();
      assert.match(detailText, /前压/);
      assert.match(detailText, /不在战术库/);
      assert.match(detailText, /CT 在开局 8 秒内前压/);
      assert.match(detailText, /Bravo/);
      assert.equal(await page.locator('#sigblock .sig .sigmain').first()
        .getAttribute('aria-expanded'), 'true');
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-signals-desktop.png')});
      await page.locator('#sigblock .sig .sigmain').first().click();
      assert.equal(await detail.isVisible(), false);

      /* summary.signals appears as a row group inside the shared strip panel */
      await page.locator('.stat.clickable', {hasText: '战术库命中'}).click();
      await page.waitForSelector('#stripmore:not([hidden])');
      assert.equal(await page.locator('#stripmore .sdsigrow').count(), 1);
      const sigItems = (await page.locator('#stripmore .sditem.sigitem').allInnerTexts())
        .map((text) => text.replace(/\s+/g, ''));
      assert.deepEqual(sigItems, ['快速进点×1', '前压×1'], 'count desc, then pinyin');
      await page.locator('#stripmore .sditem.sigitem', {hasText: '前压'}).click();
      await page.waitForTimeout(150);
      assert.equal((await page.locator('#roundlist .rrow.on .rnum').innerText()).trim(), '1');

      /* the economy panel shares the same footer */
      await page.locator('.stat.clickable', {hasText: '经济分布'}).click();
      assert.equal(await page.locator('#stripmore .sdsigrow').count(), 1);

      /* a round without signals renders no block at all */
      await page.locator('#roundlist .rrow').nth(1).click();
      assert.equal(await page.locator('#sigblock').count(), 0, 'no empty signal header');
      assert.equal(await page.locator('#booksec').count(), 1, 'book section still there');

      await page.locator('#roundlist .rrow').nth(0).click();
      await page.setViewportSize({width: 420, height: 900});
      await page.waitForTimeout(220);
      const overflow = await page.evaluate(() =>
        document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(overflow <= 2, 'signal chips keep 420px free of horizontal overflow (' + overflow + ')');
      await page.screenshot({path: path.join(os.tmpdir(), 'roundmind-tactics-signals.png')});
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });

test('a payload without signals adds no block and no strip row',
  {skip: !LIVE_URL ? 'set ROUNDMIND_LIVE_URL (only the page is fetched live)' : false},
  async () => {
    await withPage(async (page, problems) => {
      const base = new URL(LIVE_URL).origin;
      await page.route('**/api/analysis/*/tactics', (route) => route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify(BOOK_PAYLOAD)}));
      await page.goto(base + '/tactics?match=' + BOOK_PAYLOAD.id, {waitUntil: 'domcontentloaded'});
      await page.waitForSelector('#booksec', {timeout: 30000});
      assert.equal(await page.locator('#sigblock').count(), 0);
      await page.locator('.stat.clickable', {hasText: '战术库命中'}).click();
      await page.waitForSelector('#stripmore:not([hidden])');
      assert.equal(await page.locator('#stripmore .sdsigrow').count(), 0);
      assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
    });
  });
