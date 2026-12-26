// Requires Node.js with WebSocket and a Chromium tab opened to the local app.
import assert from 'node:assert/strict';

const debugPort = process.argv[2] || '9222';
const tabs = await fetch(`http://127.0.0.1:${debugPort}/json/list`).then(r => r.json());
const tab = tabs.find(item => item.type === 'page' && item.url.startsWith('http://127.0.0.1:8766/'));
assert.ok(tab, 'Open the local analysis app in the debugging browser first');
const socket = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = reject;
});
let id = 0;
const requests = new Map();
socket.onmessage = ({data}) => {
  const message = JSON.parse(data);
  requests.get(message.id)?.(message.result);
  requests.delete(message.id);
};
function call(method, params) {
  return new Promise(resolve => {
    requests.set(++id, resolve);
    socket.send(JSON.stringify({id, method, params}));
  });
}
async function evaluate(expression) {
  const result = await call('Runtime.evaluate', {expression, returnByValue: true});
  assert.ok(!result.exceptionDetails, expression);
  return result.result.value;
}
async function until(expression) {
  for (let i = 0; i < 200; i++) {
    if (await evaluate(expression)) return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error('Timed out: ' + expression);
}
try {
  await call('Page.navigate', {url: 'http://127.0.0.1:8766/'});
  await until("location.href === 'http://127.0.0.1:8766/' && document.querySelector('#results')?.hidden");
  await until("document.querySelector('.match-card')");
  if (process.argv[3] === '--lineups') {
    await until("document.querySelectorAll('#lineup-library-rows article').length === 2");
    for (const site of ['A', 'B']) {
      const card = await evaluate(`(() => {
        const control = document.querySelector('#lineup-site');
        control.value = '${site}';
        control.dispatchEvent(new Event('input'));
        const matching = lineupCards.filter(card => card.site === '${site}');
        return matching.length === 1 ? matching[0] : null;
      })()`);
      assert.ok(card);
      assert.equal(await evaluate("document.querySelectorAll('#lineup-library-rows article').length"), 1);
      await evaluate("document.querySelectorAll('#lineup-library-rows article button')[1].click()");
      await until("document.querySelector('#lineup-library-rows svg.trajectory-plot')");
      await evaluate("document.querySelector('#lineup-library-rows article button').click()");
      await until(`matchId === '${card.match_id}' && replay.data?.round === ${card.event.round}
        && replay.event?.id === ${card.event.id} && Number(replay.tick.value) === ${card.event.tick}`);
      assert.equal(await evaluate("replay.el('replay-player').value"), card.event.actor_id);
      console.log(`${site}: loaded ${card.match_id.slice(0, 12)}, round ${card.event.round}, throw tick ${card.event.tick}`);
    }
  } else if (process.argv[3] === '--cologne') {
    const fixtures = [
      ['Mirage', '04f26f0f092f24fd13e7939dc56e72a3783a61872500b97b09810ed5a2363697', 73, 82583],
      ['Anubis', '89907025d5d5c3d05ef7859d8437303cc83ff1be0be8bb3c92e14c6a774c5fa8', 74, 93414],
      ['Inferno', '374b2f600880e2f8b0437314924b3745c2b0d32e63d53abbedd8bfd52ab8b0b8', 75, 102606]
    ];
    for (const [map, digest, kill, tick] of fixtures) {
      const open = `document.querySelector('[data-match="${digest}"]')`;
      await until(open);
      await evaluate(`${open}.click()`);
      await until(`matchId === '${digest}' && !document.querySelector('#results').hidden`);
      await evaluate("void showTimeline({focus: 'kills', round_number: 12}, true)");
      await until("document.querySelector('#timeline-round').value === '12' && document.querySelector('#timeline-events button.replay-jump')");
      await evaluate("document.querySelector('#timeline-events button.replay-jump').click()");
      const evidence = `replay.data?.round === 12 && replay.event?.kind === 'kills' &&
        replay.event.id === ${kill} && Number(replay.tick.value) === ${tick}`;
      await until(evidence);
      const player = await evaluate("document.querySelector('#replay-player').value");
      assert.match(player, /^\d{17}$/);
      for (const view of ['orbit', 'pov', '2d']) {
        await evaluate(`replay.el('replay-view').value = '${view}'; void replay.changeView()`);
        await until(view === '2d' ? "!replay.canvas.hidden" : "!replay.el('replay-3d-host').hidden");
        assert.equal(await evaluate(evidence), true);
        assert.equal(await evaluate("document.querySelector('#replay-player').value"), player);
        assert.equal(await evaluate(`replay.frameAt(${tick})[0]`), tick);
      }
      console.log(`${map}: round 12, kill ${kill}, player ${player}, tick ${tick} across 2D/3D/POV`);
      await evaluate("document.querySelector('#open-c4').click()");
      await until("document.querySelector('#timeline-events button.replay-jump') && timelineRounds.some(r => r.events.some(e => e.action === 'bomb_planted'))");
      const plant = await evaluate(`(() => {
        const round = timelineRounds.find(r => r.events.some(e => e.action === 'bomb_planted'));
        const control = document.querySelector('#timeline-round');
        control.value = round.number;
        control.dispatchEvent(new Event('change', {bubbles: true}));
        const item = Array.from(document.querySelectorAll('#timeline-events details'))
          .find(row => row.querySelector('summary')?.textContent.includes('安装 C4'));
        item.querySelector('button.replay-jump').click();
        return round.events.find(e => e.action === 'bomb_planted').tick;
      })()`);
      await until(`replay.event?.action === 'bomb_planted' && Number(replay.tick.value) === ${plant}`);
      assert.equal(await evaluate(`replay.frameAt(${plant})[0]`), plant);
      console.log(`${map}: C4 plant loaded at exact sample tick ${plant}`);
    }
  } else if (process.argv[3] === '--restored-server') {
    await evaluate("document.querySelector('.match-card button').click()");
    await until("matchId === '84a1a4191302bdd2a3bbb5a727842093744b1fb1a228aeec630369e44b622cb2'");
    await evaluate("void replay.open(1, null, true, 1)");
    await until("replay.data?.round === 1 && replay.event?.id === 1 && Number(replay.tick.value) === 3086");
    await evaluate("replay.el('replay-view').value='orbit'; void replay.changeView()");
    await until("!document.querySelector('#replay-3d-host').hidden");
    assert.equal(await evaluate("Number(replay.tick.value)"), 3086);
    console.log('Restored server Mirage: kill 1, round 1, 2D and 3D at tick 3086');
    process.exitCode = 0;
  } else {
  const select = (id, value) => evaluate(`(() => {
    const control = document.getElementById(${JSON.stringify(id)});
    control.value = ${JSON.stringify(value)};
    control.dispatchEvent(new Event('input', {bubbles: true}));
    control.dispatchEvent(new Event('change', {bubbles: true}));
    return control.value;
  })()`);
  assert.equal(await select('match-map', 'de_inferno'), 'de_inferno');
  await evaluate("document.querySelector('[data-match=d38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a]').click()");
  await until("!document.querySelector('#results').hidden && matchId === 'd38abdf7595cb5714a8a2dea42df9d07ea81cf16f64e39c2e7a65f314d01eb1a'");
  assert.equal(await select('round_number', '12'), '12');
  await evaluate("void showTimeline({focus: 'kills', round_number: 12}, true)");
  await until("document.querySelector('#timeline-round').value === '12' && document.querySelector('#timeline-events button.replay-jump')");
  await evaluate("document.querySelector('#timeline-events button.replay-jump').click()");
  await until("replay.data?.round === 12 && replay.event?.kind === 'kills' && Number(replay.tick.value) === replay.event.tick");
  const playerAndTick = "[replay.el('replay-player').value, Number(replay.tick.value)]";
  const evidence = await evaluate(playerAndTick);
  assert.equal(await select('replay-view', 'orbit'), 'orbit');
  await until("!document.querySelector('#replay-3d-host').hidden || !document.querySelector('#replay-3d-status').textContent.includes('加载')");
  assert.equal(await evaluate("document.querySelector('#replay-3d-host').hidden ? document.querySelector('#replay-3d-status').textContent : ''"), '');
  const rendered3d = await evaluate("!document.querySelector('#replay-3d-host').hidden");
  assert.equal(rendered3d, true);
  assert.deepEqual(await evaluate(playerAndTick), evidence);
  await evaluate("document.querySelector('#quality').open = true");
  await until("document.querySelector('#quality-status').textContent.includes('23/23')");
  await evaluate("document.querySelector('#open-aim').click()");
  await until("!document.querySelector('#aim-report').hidden");
  await select('aim-distance', 'unknown');
  assert.equal(await evaluate(
    "document.querySelectorAll('#aim-exchanges tr').length === aim.data.distance_bands.unknown"), true);
  await evaluate("document.querySelector('#open-combat').click()");
  await until("!document.querySelector('#combat-report').hidden");
  assert.ok(await evaluate("combat.data.formations.length > 0 && combat.data.clutches.length > 0"));
  await evaluate("document.querySelector('#combat-context button').click()");
  await until("replay.event?.kind === 'context' && Number(replay.tick.value) === replay.data.live_tick");
  assert.ok(['T', 'CT'].includes(await evaluate("document.querySelector('#replay-trails').value")));
  // Use the existing Inferno fixture to exercise the three opening-death replay links.
  assert.equal(await select('combat-round', ''), '');
  await until("!document.querySelector('#combat-report').hidden");
  const opening = await evaluate(`(() => {
    const records = combat.data.evidence.filter(row => row.opening_death_in_scope);
    const lines = document.querySelectorAll('#opening-review-rows > p');
    const index = records.findIndex(row => row.trade && replay.available(row.kill.round)
      && replay.available(row.trade.round));
    if (index < 0 || !lines[index]) return null;
    const {kill, trade, review_tick} = records[index];
    return {index, kill, trade, review_tick, records: records.length, lines: lines.length,
      text: lines[index].textContent};
  })()`);
  assert.ok(opening, 'Inferno fixture must show a replayable opening death with a recorded trade');
  assert.equal(opening.lines, opening.records);
  assert.ok(opening.text.includes(`tick ${opening.kill.tick}`));
  assert.ok(opening.review_tick < opening.kill.tick);
  const openingLine = `document.querySelectorAll('#opening-review-rows > p')[${opening.index}]`;
  const clickOpeningAction = action => evaluate(
    `${openingLine}.querySelector('[data-opening-action="${action}"]').click()`);
  await clickOpeningAction('before');
  await until(`replay.data?.round === ${opening.kill.round} && replay.event?.kind === 'context'
    && Number(replay.tick.value) === ${opening.review_tick}`);
  assert.equal(await evaluate("replay.el('replay-player').value"), opening.kill.victim_id);
  assert.ok(await evaluate("document.querySelector('#replay-status').textContent.includes('阵亡前回看起点')"));
  await clickOpeningAction('death');
  await until(`replay.data?.round === ${opening.kill.round} && replay.event?.kind === 'kills'
    && replay.event.id === ${opening.kill.id} && Number(replay.tick.value) === ${opening.kill.tick}`);
  assert.equal(await evaluate("replay.el('replay-player').value"), opening.kill.victim_id);
  assert.equal(await evaluate(`replay.frameAt(${opening.kill.tick})?.[0]`), opening.kill.tick);
  await clickOpeningAction('trade');
  await until(`replay.data?.round === ${opening.trade.round} && replay.event?.kind === 'kills'
    && replay.event.id === ${opening.trade.id} && Number(replay.tick.value) === ${opening.trade.tick}`);
  assert.equal(await evaluate("replay.el('replay-player').value"), opening.trade.actor_id);
  assert.equal(await evaluate(`replay.frameAt(${opening.trade.tick})?.[0]`), opening.trade.tick);
  console.log(`Inferno opening death: round ${opening.kill.round}, review tick ${opening.review_tick}, death tick ${opening.kill.tick}, trade tick ${opening.trade.tick}`);
  const miragePath = process.argv[3];
  if (miragePath) {
    const {root} = await call('DOM.getDocument');
    const {nodeId} = await call('DOM.querySelector', {nodeId: root.nodeId, selector: '#demo'});
    await call('DOM.setFileInputFiles', {nodeId, files: [miragePath]});
    await evaluate("pendingDemos.unshift(new File(['broken'], 'broken.dem')); document.querySelector('#submit').click()");
    await until("document.querySelector('#submit').textContent === '重试失败文件' && matchId === '84a1a4191302bdd2a3bbb5a727842093744b1fb1a228aeec630369e44b622cb2'");
    assert.equal(await evaluate("pendingDemos.length === 1 && pendingDemos[0].name === 'broken.dem'"), true);
    await evaluate("document.querySelector('#open-c4').click()");
    await until("document.querySelector('#timeline-events').textContent.includes('C4')");
    await select('player', '76561198265366770');
    await evaluate("document.querySelector('#history').open = true");
    await until("document.querySelector('#history-rows tr')");
    await evaluate("document.querySelector('#open-combat').click()");
    await until("document.querySelector('#combat-economy').textContent.includes('装备')");
    await evaluate("document.querySelector('[data-module=coach]').click()");
    await until("document.querySelector('#coach-rows button')");
    await evaluate("document.querySelector('#coach-rows button').click()");
    await until("replay.event?.kind === 'kills' && Number(replay.tick.value) === replay.event.tick");
    const before = await evaluate('Number(replay.tick.value)');
    if (before < await evaluate('Number(replay.tick.max)')) {
      await evaluate("document.querySelector('#replay-next-tick').click()");
      assert.equal(await evaluate('Number(replay.tick.value)'), before + 1);
    }
    await evaluate("document.querySelector('#open-throws').click()");
    await until("document.querySelector('#throws-rows button')");
    await until("!document.querySelector('#catalog-status').textContent.includes('正在')");
    console.log('Mirage: invalid file isolated in batch; C4, history, and team economy rendered');
  }
  await call('Emulation.setDeviceMetricsOverride', {width: 700, height: 680, deviceScaleFactor: 2, mobile: false});
  assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'), true);
  console.log(JSON.stringify({map: 'de_inferno', round: 12, player: evidence[0], tick: evidence[1],
    rendered3d, viewport: '700x680 DPR 2'}));
  }
} finally {
  socket.close();
}
