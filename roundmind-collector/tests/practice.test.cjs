/**
 * RoundMind · 训练助手离线测试（不采集真实桌面）
 *
 * 运行： node roundmind-collector/tests/practice.test.cjs
 *
 * 做法：
 *   - 用 playwright-core + 本机 Chrome 打开 practice.html（file:// 直接打开，不起服务）；
 *   - 所有“画面”都是测试自己用 canvas 画出来的合成时钟；
 *   - 屏幕分享入口被替换成 canvas.captureStream()，因此全程不会触发系统级采集。
 */
'use strict';

const path = require('path');
const { pathToFileURL } = require('url');

const PW_PATH = 'C:/csdemo分析/.tools/node_modules/playwright-core';
const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PAGE_URL = pathToFileURL(path.join(__dirname, '..', 'collector', 'practice.html')).href;

let chromium;
try {
  chromium = require(PW_PATH).chromium;
} catch (err) {
  chromium = require(path.resolve(__dirname, '..', '..', '.tools', 'node_modules', 'playwright-core')).chromium;
}

// ---------------------------------------------------------------- 断言与报告
const results = [];
let failures = 0;

async function test(name, fn) {
  const started = Date.now();
  try {
    await fn();
    results.push({ name, ok: true, ms: Date.now() - started });
    console.log('  \u2713 ' + name + '  (' + (Date.now() - started) + 'ms)');
  } catch (err) {
    failures++;
    results.push({ name, ok: false, ms: Date.now() - started, error: err && err.message });
    console.log('  \u2717 ' + name + '  (' + (Date.now() - started) + 'ms)');
    console.log('      ' + String((err && err.stack) || err).split('\n').slice(0, 6).join('\n      '));
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error('断言失败：' + msg);
}
function assertEqual(actual, expected, msg) {
  if (actual !== expected) throw new Error('断言失败：' + msg + '（期望 ' + JSON.stringify(expected) + '，实际 ' + JSON.stringify(actual) + '）');
}

// ---------------------------------------------------------------- 页面辅助
/** 在页面里注入合成时钟绘制工具，返回一个可复用的函数名。 */
const PAGE_HELPERS = `
window.__t = {
  fontSpec(px, face, weight) { return (weight || 'bold') + ' ' + px + 'px ' + (face || 'Arial'); },
  clock(text, px, opt) {
    opt = opt || {};
    const c = document.createElement('canvas');
    c.width = opt.w || 460; c.height = opt.h || 170;
    const x = c.getContext('2d');
    x.fillStyle = opt.bg || '#0b1220';
    x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = opt.fg || '#ffffff';
    x.font = __t.fontSpec(px, opt.face, opt.weight);
    x.textBaseline = 'middle';
    if (opt.blur) x.filter = 'blur(' + opt.blur + 'px)';
    x.fillText(text, opt.x == null ? 18 : opt.x, opt.y == null ? c.height / 2 : opt.y);
    x.filter = 'none';
    return c;
  },
  noise(w, h, seed) {
    const c = document.createElement('canvas');
    c.width = w || 240; c.height = h || 80;
    const x = c.getContext('2d');
    const img = x.createImageData(c.width, c.height);
    let s = seed || 12345;
    const rnd = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; };
    for (let i = 0; i < img.data.length; i += 4) {
      const v = rnd() > 0.5 ? 240 : 20;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
    x.putImageData(img, 0, 0);
    return c;
  },
  sleep(ms) { return new Promise((r) => setTimeout(r, ms)); },
  async videoFromCanvas(canvas, fps) {
    const stream = canvas.captureStream(fps || 0);
    const track = stream.getVideoTracks()[0];
    const v = document.createElement('video');
    v.muted = true; v.playsInline = true;
    v.style.cssText = 'position:fixed;left:-9999px;width:2px;height:2px';
    document.body.appendChild(v);
    v.srcObject = stream;
    await v.play();
    if (track.requestFrame) track.requestFrame();
    for (let i = 0; i < 60 && !v.videoWidth; i++) await __t.sleep(50);
    return { video: v, stream: stream, track: track };
  }
};
`;

(async function main() {
  console.log('RoundMind 训练助手 · 离线测试');
  console.log('  页面: ' + PAGE_URL);
  console.log('  浏览器: ' + CHROME + '\n');

  const browser = await chromium.launch({
    executablePath: CHROME,
    headless: true,
    args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required']
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'zh-CN' });

  // 用 canvas 流替换系统屏幕分享：测试永远不会采集真实桌面。
  await context.addInitScript(() => {
    window.__gdmCalls = [];
    window.__makeFakeScreen = function () {
      const c = document.createElement('canvas');
      c.width = 1280; c.height = 720;
      const x = c.getContext('2d');
      x.fillStyle = '#141b24'; x.fillRect(0, 0, c.width, c.height);
      x.fillStyle = '#f2f7ff';
      x.font = 'bold 44px Arial';
      x.textBaseline = 'middle';
      x.fillText('1:47', 980, 64);
      // 一点背景噪声，避免整幅纯色
      x.fillStyle = 'rgba(94,234,212,.10)';
      for (let i = 0; i < 40; i++) x.fillRect(40 + i * 30, 300 + (i % 7) * 20, 22, 120);
      const stream = c.captureStream(0);
      const track = stream.getVideoTracks()[0];
      if (track.requestFrame) {
        track.requestFrame();
        window.__fakeTimer = setInterval(() => track.requestFrame(), 120);
      }
      window.__fakeStream = stream;
      window.__fakeTrack = track;
      return stream;
    };
    const md = navigator.mediaDevices || (navigator.mediaDevices = {});
    Object.defineProperty(md, 'getDisplayMedia', {
      configurable: true,
      value: async function (constraints) {
        window.__gdmCalls.push(JSON.parse(JSON.stringify(constraints || {})));
        return window.__makeFakeScreen();
      }
    });
  });

  const page = await context.newPage();
  const pageErrors = [];
  const externalRequests = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  page.on('request', (req) => {
    const url = req.url();
    if (/^https?:/i.test(url)) externalRequests.push(url);
  });

  await page.goto(PAGE_URL, { waitUntil: 'load' });
  await page.evaluate(PAGE_HELPERS);

  // ============================================================ A. 页面骨架
  await test('页面骨架：品牌、图标、返回入口、中文 UI', async () => {
    const info = await page.evaluate(() => {
      const icon = document.querySelector('.icon');
      const links = [...document.querySelectorAll('a')].map((a) => ({ href: a.getAttribute('href'), text: a.textContent.trim() }));
      return {
        title: document.title,
        lang: document.documentElement.lang,
        hasIcon: !!icon,
        icon: icon && icon.getAttribute('src'),
        links,
        api: !!window.RoundMindPractice,
        liveState: !!document.getElementById('st-status'),
        hudNote: (document.body.innerText || '').includes('支持的 HUD 样式') && (document.body.innerText || '').includes('MM:SS'),
        style: getComputedStyle(document.body).backgroundColor
      };
    });
    assert(info.hasIcon, '页面应使用 RoundMind 图标');
    assertEqual(info.icon, '/assets/roundmind-icon.png', '图标路径');
    assert(info.links.some((l) => l.href === '/' && l.text.includes('比赛中心')), '应有返回 / 的入口');
    assert(info.links.some((l) => l.href === '/tactics' && l.text.includes('战术')), '应有返回 /tactics 的入口');
    assertEqual(info.lang, 'zh-CN', '页面语言');
    assert(info.title.includes('RoundMind'), '标题应带品牌');
    assert(info.api, '应暴露 RoundMindPractice 命名空间');
    assert(info.liveState, '应有状态显示');
    assert(info.hudNote, 'UI 应明确写出支持的 HUD 样式');
  });

  await test('页面不发任何外部网络请求', async () => {
    assertEqual(externalRequests.length, 0, '不应有 http(s) 请求，实际：' + externalRequests.join(', '));
    assertEqual(pageErrors.length, 0, '不应有脚本错误：' + pageErrors.join(' | '));
  });

  // ============================================================ B. 采集入口
  await test('getDisplayMedia 只在点击后调用，且只请求画面', async () => {
    const before = await page.evaluate(() => window.__gdmCalls.length);
    assertEqual(before, 0, '页面加载后不应自动请求分享');

    await page.click('#btn-share');
    await page.waitForFunction(() => window.__practice.session.hasSource(), null, { timeout: 10000 });

    const after = await page.evaluate(() => ({
      calls: window.__gdmCalls,
      hasSource: window.__practice.session.hasSource(),
      overlayEnabled: !document.getElementById('pv-overlay').classList.contains('disabled'),
      msg: (document.getElementById('msg') || {}).textContent || ''
    }));
    assertEqual(after.calls.length, 1, '点击后应恰好请求一次分享');
    assertEqual(after.calls[0].video, true, '应请求视频');
    assertEqual(after.calls[0].audio, false, '不应请求音频');
    assert(after.hasSource, '分享后应接到画面');
    assert(after.overlayEnabled, '有画面后应允许框选');
  });

  // ============================================================ C. 解码器
  await test('解码：多种 MM:SS 值与字号都能读对', async () => {
    const cases = [
      ['1:55', 64], ['0:38', 64], ['0:07', 64], ['2:00', 64], ['1:03', 64], ['0:00', 64],
      ['1:55', 40], ['1:47', 36], ['0:47', 32], ['2:00', 28], ['0:59', 34], ['9:59', 30],
      ['1:55', 56, { face: 'Consolas' }], ['0:38', 56, { face: '"Segoe UI"' }], ['1:03', 56, { face: '"Microsoft YaHei"' }],
      ['1:47', 96]
    ];
    const out = await page.evaluate((list) => {
      const RM = window.RoundMindPractice;
      return list.map(([text, px, opt]) => {
        const d = RM.decodeClock(__t.clock(text, px, opt));
        return { text, px, ok: d.ok, got: d.text, conf: d.confidence, reason: d.reason };
      });
    }, cases);
    for (const r of out) {
      assert(r.ok, r.text + '@' + r.px + ' 应能识别，实际 ' + (r.reason || '') + '（猜 ' + r.got + '）');
      assertEqual(r.got, r.text, r.text + '@' + r.px + ' 识别结果');
      assert(r.conf >= 0.62, r.text + '@' + r.px + ' 置信度应达标，实际 ' + r.conf.toFixed(3));
    }
  });

  await test('解码：兼容反色与轻微模糊', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const inv = RM.decodeClock(__t.clock('0:52', 44, { fg: '#101720', bg: '#e9eef6' }));
      const soft = RM.decodeClock(__t.clock('1:47', 40, { fg: '#d8f5ff', blur: 0.8 }));
      return { inv, soft };
    });
    assert(out.inv.ok && out.inv.text === '0:52', '反色应能识别，实际 ' + JSON.stringify(out.inv.text || out.inv.reason));
    assert(out.soft.ok && out.soft.text === '1:47', '轻微模糊应能识别，实际 ' + JSON.stringify(out.soft.text || out.soft.reason));
  });

  await test('解码：垃圾输入只给低置信度，不给结论', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      // 纯噪声
      const n = RM.decodeClock(__t.noise(240, 80, 12345));
      // 纯色（无字）
      const flat = document.createElement('canvas'); flat.width = 220; flat.height = 80;
      const fx = flat.getContext('2d'); fx.fillStyle = '#0b1220'; fx.fillRect(0, 0, 220, 80);
      const f = RM.decodeClock(flat);
      // 低对比
      const lc = document.createElement('canvas'); lc.width = 300; lc.height = 100;
      const lx = lc.getContext('2d'); lx.fillStyle = '#141a24'; lx.fillRect(0, 0, 300, 100);
      lx.fillStyle = '#252f3d'; lx.font = 'bold 54px Arial'; lx.textBaseline = 'middle'; lx.fillText('1:47', 12, 50);
      const l = RM.decodeClock(lc);
      // 严重模糊
      const b = RM.decodeClock(__t.clock('1:47', 40, { blur: 5 }));
      return {
        noise: { ok: n.ok, conf: n.confidence, reason: n.reason },
        flat: { ok: f.ok, conf: f.confidence, reason: f.reason },
        lowContrast: { ok: l.ok, conf: l.confidence, reason: l.reason },
        blur: { ok: b.ok, conf: b.confidence, reason: b.reason }
      };
    });
    assert(!out.noise.ok, '噪声不应给出结论');
    assert(!out.flat.ok, '纯色不应给出结论');
    assert(!out.lowContrast.ok, '低对比不应给出结论');
    assert(!out.blur.ok, '严重模糊不应给出结论（实际 ' + out.blur.conf.toFixed(3) + '）');
    for (const key of Object.keys(out)) {
      if (!out[key].ok) assert(out[key].conf < 0.62, key + ' 失败时置信度也应低');
    }
  });

  await test('解码：只读传入的选区矩形', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const c = document.createElement('canvas'); c.width = 620; c.height = 220;
      const x = c.getContext('2d');
      x.fillStyle = '#0b1220'; x.fillRect(0, 0, c.width, c.height);
      x.fillStyle = '#fff'; x.font = 'bold 60px Arial'; x.textBaseline = 'middle';
      x.fillText('0:12', 20, 90);   // 左半
      x.fillText('1:47', 350, 90);  // 右半
      const left = RM.decodeClock(c, { crop: { x: 8, y: 20, w: 250, h: 130 } });
      const right = RM.decodeClock(c, { crop: { x: 340, y: 20, w: 250, h: 130 } });
      const empty = RM.decodeClock(c, { crop: { x: 240, y: 180, w: 90, h: 30 } });
      return { left: left.text, leftOk: left.ok, right: right.text, rightOk: right.ok, empty: { ok: empty.ok, text: empty.text } };
    });
    assertEqual(out.left, '0:12', '左选区应只读到左边时钟');
    assertEqual(out.right, '1:47', '右选区应只读到右边时钟');
    assert(!out.empty.ok, '空选区不应读出任何时钟');
  });

  // ============================================================ D. 状态机
  await test('状态机：阶段提醒按回合去重，每阶段只说一次', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const coach = RM.createCoach();
      const reminders = [];
      const phases = [];
      let t = 1000;
      for (let sec = 115; sec >= 0; sec--) {
        const r = coach.push({ ok: true, seconds: sec, confidence: 0.9, tMs: t });
        t += 1000;
        for (const item of r.reminders) reminders.push({ at: sec, phase: item.phase, id: item.id, text: item.text });
        phases.push(r.status);
      }
      // 归零后多喂两帧，让“时间到”阶段也满足连续确认
      for (let i = 0; i < 2; i++) {
        const r = coach.push({ ok: true, seconds: 0, confidence: 0.9, tMs: t });
        t += 1000;
        for (const item of r.reminders) reminders.push({ at: 0, phase: item.phase, id: item.id, text: item.text });
      }
      const counts = {};
      reminders.forEach((r) => { counts[r.phase] = (counts[r.phase] || 0) + 1; });
      return { reminders, counts, statuses: [...new Set(phases)], phases: reminders.map((r) => r.phase), ids: reminders.map((r) => r.id) };
    });
    assertEqual(out.statuses.join(','), 'running', '稳定推进时状态应一直是运行中');
    assertEqual(out.counts.opening, 1, '开局提醒应只出现一次');
    assertEqual(out.counts.mid, 1, '中盘提醒应只出现一次');
    assertEqual(out.counts.late, 1, '后期提醒应只出现一次');
    assertEqual(out.counts.clutch, 1, '残局提醒应只出现一次');
    assertEqual(out.counts.zero, 1, '时间到提醒应只出现一次');
    assertEqual(out.reminders.length, 5, '整段只应有 5 条提醒，实际 ' + out.reminders.length);
    assertEqual(new Set(out.ids).size, out.ids.length, '提醒 id 不应重复');
    const late = out.reminders.find((r) => r.phase === 'late');
    assert(late.text.includes('道具') && late.text.includes('轮转'), '后期提醒应包含叫道具/轮转');
  });

  await test('状态机：低置信度一律未确认且不发提醒', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const coach = RM.createCoach();
      const events = [];
      let t = 0;
      // 先稳定建立 context
      for (let i = 0; i < 5; i++) {
        const r = coach.push({ ok: true, seconds: 100 - i, confidence: 0.9, tMs: t }); t += 500;
        events.push({ status: r.status, n: r.reminders.length });
      }
      // 连续低置信度
      for (let i = 0; i < 5; i++) {
        const r = coach.push({ ok: true, seconds: 90 - i, confidence: 0.3, tMs: t }); t += 500;
        events.push({ status: r.status, n: r.reminders.length });
      }
      // 解码失败
      const failRes = coach.push({ ok: false, seconds: null, confidence: 0, tMs: t, reason: 'ambiguous' });
      return { low: events.filter((e) => e.status === 'uncertain').map((e) => e.n), fail: { status: failRes.status, n: failRes.reminders.length } };
    });
    assertEqual(out.low.length, 5, '5 帧低置信度都应显示未确认');
    assert(out.low.every((n) => n === 0), '未确认时不应发提醒');
    assertEqual(out.fail.status, 'uncertain', '解码失败应显示未确认');
    assertEqual(out.fail.n, 0, '解码失败不应发提醒');
  });

  await test('状态机：阶段切换需要连续确认，不会一闪就切', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const coach = RM.createCoach();
      let t = 0;
      const feed = (sec) => { const r = coach.push({ ok: true, seconds: sec, confidence: 0.9, tMs: t }); t += 1000; return r; };
      // 稳定在中盘（1:00 ~ 0:36）
      for (let sec = 55; sec >= 36; sec--) feed(sec);
      const basePhase = coach.snapshot().phase;
      const dip = feed(34);          // 单帧越过 35s 边界
      const dipPhase = coach.snapshot().phase;
      const dipReminders = dip.reminders.length;
      const back = feed(36);         // 立刻回到中盘
      const backPhase = coach.snapshot().phase;
      // 真正的后期：连续三帧
      const a = feed(34);
      const b = feed(33);
      const c = feed(32);
      return {
        basePhase, dipPhase, dipReminders, backPhase,
        backReminders: back.reminders.length,
        aPhase: a.phase, bPhase: b.phase, cPhase: c.phase,
        lateReminders: c.reminders.length,
        finalPhase: coach.snapshot().phase
      };
    });
    assertEqual(out.basePhase, 'mid', '初始应处于中盘');
    assertEqual(out.dipPhase, 'mid', '单帧越界不应立刻切换阶段');
    assertEqual(out.dipReminders, 0, '未确认切换前不应发提醒');
    assertEqual(out.backPhase, 'mid', '回到中盘后阶段不变');
    assertEqual(out.aPhase, 'mid', '第 1 帧后期候选');
    assertEqual(out.bPhase, 'mid', '第 2 帧仍在确认中');
    assertEqual(out.cPhase, 'late', '连续 3 帧后才切到后期');
    assertEqual(out.lateReminders, 1, '切换成功后才发一条后期提醒');
    assertEqual(out.finalPhase, 'late', '最终阶段应为后期');
  });

  await test('状态机：时钟跳变 -> 未确认，连续一致后恢复', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const coach = RM.createCoach();
      let t = 0;
      const feed = (sec) => { const r = coach.push({ ok: true, seconds: sec, confidence: 0.9, tMs: t }); t += 1000; return r; };
      for (let i = 0; i < 10; i++) feed(110 - i);      // 稳定在 1:50 左右
      const jump1 = feed(20);                           // 突然跳到 0:20
      const jump2 = feed(20);
      const jump3 = feed(19);
      const back = coach.snapshot();
      return {
        s1: jump1.status, n1: jump1.reminders.length,
        s2: jump2.status, n2: jump2.reminders.length,
        s3: jump3.status,
        finalStatus: back.status, phase: back.phase, clock: back.clock
      };
    });
    assertEqual(out.s1, 'uncertain', '单帧跳变应显示未确认');
    assertEqual(out.n1, 0, '跳变时不应发提醒');
    assertEqual(out.s2, 'uncertain', '第二帧仍应未确认');
    assertEqual(out.n2, 0, '仍未确认时不应发提醒');
    assertEqual(out.s3, 'running', '连续三帧一致后应恢复运行中');
  });

  await test('状态机：新回合（倒计时回升）会重新启用提醒', async () => {
    const out = await page.evaluate(() => {
      const RM = window.RoundMindPractice;
      const coach = RM.createCoach();
      let t = 0;
      const feed = (sec) => { const r = coach.push({ ok: true, seconds: sec, confidence: 0.9, tMs: t }); t += 1000; return r; };
      // 打完一回合：1:55 -> 0
      let all = [];
      for (let sec = 115; sec >= 0; sec--) all = all.concat(feed(sec).reminders);
      for (let i = 0; i < 2; i++) all = all.concat(feed(0).reminders);
      const firstRound = all.length;
      // 新回合重新回到 1:55
      let second = [];
      for (let sec = 115; sec >= 100; sec--) second = second.concat(feed(sec).reminders);
      const snap = coach.snapshot();
      return { firstRound, second: second.map((r) => ({ kind: r.kind, phase: r.phase, text: r.text })), round: snap.round, status: snap.status };
    });
    assertEqual(out.firstRound, 5, '第一回合应有 5 条提醒');
    assert(out.second.some((r) => r.kind === 'round'), '应提示检测到新回合');
    assertEqual(out.round, 2, '回合号应递增');
    assertEqual(out.status, 'running', '新回合应回到运行中');
  });

  // ============================================================ E. 会话与释放
  await test('会话：合成画面 -> 采样 -> 识别 -> 停止释放', async () => {
    const out = await page.evaluate(async () => {
      const RM = window.RoundMindPractice;
      const canvas = __t.clock('1:47', 44, { w: 520, h: 180, x: 30 });
      const src = await __t.videoFromCanvas(canvas, 0);
      const session = RM.createPracticeSession({ video: src.video, manual: true, minInterval: 0 });
      session.setSelection({ x: 0, y: 0, w: 1, h: 1 });
      const started = session.start();
      let t = 1000;
      let last = null;
      for (let i = 0; i < 4; i++) {
        src.track.requestFrame();
        await __t.sleep(80);
        last = session.tick(t);
        t += 500;
      }
      const snapBefore = session.snapshot();
      const clockBefore = snapBefore.clockText;
      const statusBefore = snapBefore.status;
      const samplesBefore = snapBefore.samples;
      // 停止
      const stopped = session.stop('user');
      const afterStop = session.snapshot();
      const tickAfterStop = session.tick(t);
      const trackState = src.track.readyState;
      const srcObject = src.video.srcObject;
      const running = session.running;
      src.video.remove();
      return {
        started, clockBefore, statusBefore, samplesBefore,
        afterStatus: afterStop.status, tickAfterStop,
        trackState, srcObjectNull: srcObject === null, running,
        stoppedReason: stopped.stopReason,
        coachClock: stopped.clockText
      };
    });
    assert(out.started.ok, 'start() 应成功');
    assertEqual(out.clockBefore, '1:47', '应识别出 1:47');
    assertEqual(out.statusBefore, 'running', '采样稳定后应为运行中');
    assert(out.samplesBefore >= 2, '应采样了多帧');
    assertEqual(out.afterStatus, 'stopped', '停止后状态应为已停止');
    assertEqual(out.tickAfterStop, null, '停止后不应继续采样');
    assertEqual(out.trackState, 'ended', '停止后所有轨道应为 ended');
    assert(out.srcObjectNull, '停止后应清空 video.srcObject');
    assertEqual(out.running, false, '停止后 running 应为 false');
    assertEqual(out.stoppedReason, 'user', '应记录停止原因');
  });

  await test('会话：垃圾画面进入未确认，且不覆盖上一次识别', async () => {
    const out = await page.evaluate(async () => {
      const RM = window.RoundMindPractice;
      const canvas = __t.clock('1:47', 44, { w: 520, h: 180, x: 30 });
      const src = await __t.videoFromCanvas(canvas, 0);
      const session = RM.createPracticeSession({ video: src.video, manual: true, minInterval: 0 });
      session.setSelection({ x: 0, y: 0, w: 1, h: 1 });
      session.start();
      let t = 1000, pushed = null;
      for (let i = 0; i < 3; i++) {
        src.track.requestFrame();
        await __t.sleep(70);
        pushed = session.tick(t); t += 500;
      }
      const good = session.snapshot();
      const goodReminders = (pushed && pushed.reminders || []).length;
      // 把画面换成噪声（用户看到的仍是同一个“屏幕”，只是内容变了）
      const x = canvas.getContext('2d');
      x.fillStyle = '#0b1220'; x.fillRect(0, 0, canvas.width, canvas.height);
      const noise = __t.noise(520, 180, 999);
      x.drawImage(noise, 0, 0);
      let noiseReminders = 0;
      let last = null;
      for (let i = 0; i < 4; i++) {
        src.track.requestFrame();
        await __t.sleep(70);
        const res = session.tick(t);
        if (res) noiseReminders += res.reminders.length;
        t += 500;
        last = session.snapshot();
      }
      const result = {
        goodStatus: good.status, goodClock: good.clockText,
        goodReminders,
        noiseStatus: last.status, noiseClock: last.clockText,
        noiseReminders, samples: last.samples
      };
      session.stop('user');
      src.video.remove();
      return result;
    });
    assertEqual(out.goodStatus, 'running', '正常画面应为运行中');
    assertEqual(out.goodClock, '1:47', '正常画面应识别出 1:47');
    assertEqual(out.noiseStatus, 'uncertain', '垃圾画面应显示未确认');
    assertEqual(out.noiseClock, '1:47', '未确认时保留上一次识别到的时钟');
    assertEqual(out.noiseReminders, 0, '垃圾画面不应产生任何提醒');
  });

  await test('会话：本地文件载入后停止会释放 ObjectURL', async () => {
    const out = await page.evaluate(async () => {
      const RM = window.RoundMindPractice;
      const v = document.createElement('video');
      v.muted = true; v.playsInline = true;
      v.style.cssText = 'position:fixed;left:-9999px;width:2px;height:2px';
      document.body.appendChild(v);
      const session = RM.createPracticeSession({ video: v, manual: true });
      const file = new File([new Uint8Array([0, 1, 2, 3])], 'demo.webm', { type: 'video/webm' });
      const loaded = session.loadFile(file);
      const srcAfterLoad = v.getAttribute('src') || '';
      const objectUrlSet = !!session.objectUrl && srcAfterLoad.startsWith('blob:');
      session.stop('user');
      const srcAfterStop = v.getAttribute('src');
      const urlCleared = session.objectUrl === null;
      v.remove();
      return { loaded, objectUrlSet, srcAfterStop, urlCleared };
    });
    assert(out.loaded.ok, 'loadFile 应成功');
    assert(out.objectUrlSet, '载入后应使用 blob: URL');
    assertEqual(out.srcAfterStop, null, '停止后应移除 src 属性');
    assert(out.urlCleared, '停止后应释放 ObjectURL');
  });

  await test('页面卸载（pagehide）会停掉轨道', async () => {
    const out = await page.evaluate(async () => {
      const RM = window.RoundMindPractice;
      const canvas = __t.clock('1:47', 44, { w: 520, h: 180, x: 30 });
      const src = await __t.videoFromCanvas(canvas, 0);
      const session = window.__practice.session;
      await session.attachStream(src.stream);
      const before = src.track.readyState;
      window.dispatchEvent(new Event('pagehide'));
      await __t.sleep(120);
      const after = src.track.readyState;
      src.video.remove();
      return { before, after, status: session.snapshot().status };
    });
    assertEqual(out.before, 'live', '挂载后轨道应为 live');
    assertEqual(out.after, 'ended', 'pagehide 后轨道应为 ended');
    assertEqual(out.status, 'stopped', 'pagehide 后状态应为已停止');
  });

  // ============================================================ F. 页面交互
  await test('页面：拖拽框选 -> 开始 -> 运行中显示时钟与置信度 -> 停止', async () => {
    // 先用合成流重新挂到页面预览上（getDisplayMedia 已被替换）
    await page.evaluate(async () => {
      window.__gdmCalls.length = 0;
    });
    await page.click('#btn-share');
    await page.waitForTimeout(700);

    const stageBox = await page.locator('#pv-stage').boundingBox();
    assert(stageBox && stageBox.width > 100, '预览区域应可见');

    // 在预览上拖一个框（计时数字在右上角）
    const x1 = stageBox.x + stageBox.width * 0.72;
    const y1 = stageBox.y + stageBox.height * 0.03;
    const x2 = stageBox.x + stageBox.width * 0.99;
    const y2 = stageBox.y + stageBox.height * 0.15;
    await page.mouse.move(x1, y1);
    await page.mouse.down();
    await page.mouse.move(x2, y2, { steps: 8 });
    await page.mouse.up();

    const sel = await page.evaluate(() => ({
      selection: window.__practice.session.selection,
      meta: document.getElementById('sel-meta').textContent,
      startDisabled: document.getElementById('btn-start').disabled
    }));
    assert(sel.selection && sel.selection.w > 0.1 && sel.selection.h > 0.05, '拖拽应产生选区，实际 ' + JSON.stringify(sel.selection));
    assert(sel.meta.includes('%'), '应显示选区信息');
    assertEqual(sel.startDisabled, false, '有选区后应可开始');

    await page.click('#btn-start');
    // 等到至少一帧稳定识别
    await page.waitForFunction(() => {
      const s = window.__practice.session.snapshot();
      return s.status === 'running' && s.clock != null;
    }, null, { timeout: 10000 }).catch(() => {});

    const live = await page.evaluate(() => {
      const s = window.__practice.session.snapshot();
      return {
        status: s.status,
        clock: s.clockText,
        badge: document.getElementById('st-status').textContent,
        clockUi: document.getElementById('st-clock').textContent,
        confUi: document.getElementById('st-conf').textContent,
        conf: s.confidence
      };
    });
    assertEqual(live.status, 'running', '应进入运行中');
    assertEqual(live.badge, '运行中', '状态标签应为运行中');
    assertEqual(live.clockUi, '1:47', '应显示识别到的 1:47，实际 ' + live.clockUi);
    assert(live.confUi !== '--' && parseFloat(live.confUi) > 50, '应显示置信度，实际 ' + live.confUi);

    await page.click('#btn-stop');
    const stopped = await page.evaluate(() => ({
      status: window.__practice.session.snapshot().status,
      badge: document.getElementById('st-status').textContent,
      track: window.__fakeTrack && window.__fakeTrack.readyState,
      srcNull: document.getElementById('pv-video').srcObject === null
    }));
    assertEqual(stopped.status, 'stopped', '停止后应为已停止');
    assertEqual(stopped.badge, '已停止', '状态标签应为已停止');
    assertEqual(stopped.track, 'ended', '停止后画面轨道应结束');
    assert(stopped.srcNull, '停止后应清空预览的 srcObject');
  });

  await test('页面：未框选时不能开始', async () => {
    const out = await page.evaluate(async () => {
      const session = window.__practice.session;
      session.stop('user');
      session.setSelection(null);
      const snap = session.snapshot();
      document.getElementById('btn-clear').click();
      const startBtn = document.getElementById('btn-start');
      const res = session.start();
      return { hasSelection: snap.hasSelection, startDisabled: startBtn.disabled, res };
    });
    assertEqual(out.hasSelection, false, '清除后不应有选区');
    assertEqual(out.startDisabled, true, '没有选区时开始按钮应禁用');
    assertEqual(out.res.ok, false, '没有选区时 start() 应失败');
  });

  // ============================================================ 收尾
  await browser.close();

  const passed = results.filter((r) => r.ok).length;
  console.log('\n' + '='.repeat(64));
  console.log('通过 ' + passed + '/' + results.length + ' 项');
  if (failures) {
    console.log('失败 ' + failures + ' 项：');
    results.filter((r) => !r.ok).forEach((r) => console.log('  - ' + r.name + '：' + r.error));
    process.exit(1);
  }
  console.log('全部通过');
})().catch((err) => {
  console.error('\n测试运行失败：', err);
  process.exit(1);
});
