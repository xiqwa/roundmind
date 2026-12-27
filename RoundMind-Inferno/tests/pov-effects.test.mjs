// 个人视角影响引擎的测试。运行：在 RoundMind-Inferno/ 下执行 `node --test`。
//
// 【全部烟雾场景都是合成测试】地图网格是真的（assets/de_inferno.mesh），烟的落点、时间和观察者朝向是自己摆的，
// 不对应任何一场比赛里真实扔出的烟。两个观察位取自 demo-sample.json.gz 里选手真实站过的坐标（保证能站人），
// 但“这个人在这一刻看这颗烟”是虚构的。受闪夹具的数字取自交接文档，待真实 Demo 复核。

import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { gunzipSync } from 'node:zlib';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { Vector3 } from '../vendor/three.module.min.js';
import {
  sampleView, blindAt, recentlyEnded, worldForMap, smokeVolume, poseFromFrameRow,
  solidAngleOfTangentRect,
  measureNoise, NOISE_MEAN, NOISE_P10, NOISE_P90, NOISE_EXPECTATION_SAMPLES, NOISE_EXPECTATION_SEED,
  DEFAULT_VERTICAL_FOV, DEFAULT_ASPECT, DEFAULT_GRID, SMOKE_FALLBACK_SECONDS,
} from '../pov-effects.mjs';
import { cases, TICK_RATE } from './fixtures/blind-handoff.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(HERE);
const { world } = worldForMap('de_inferno');

// ---- 合成场景：香蕉道一带（按坐标范围挑的，没有核对具体点位叫什么） -----------------------------
const SMOKE_CENTER = { x: 790.84, y: 2370.51, z: 136.03 };
const FRONT_EYE = { x: 877.6, y: 2662.25, z: 140.08, duck: 0 }; // 与烟之间没有墙，相距约 304
const WALL_EYE = { x: 443.33, y: 2468.13, z: 202.47, duck: 0 }; // 与烟之间隔着墙，相距约 361
const yawTo = (from, to) => Math.atan2(to.y - from.y, to.x - from.x) * 180 / Math.PI;
const START = 1000;
const END = START + SMOKE_FALLBACK_SECONDS * 64; // 2408
const STABLE_TICK = START + 10 * 64;
const smoke = { id: 'synthetic-1', center: SMOKE_CENTER, startTick: START, endTick: END, endMeasured: true };
const look = (eye, yaw, tick, extra = {}) =>
  sampleView({ world, eye, yaw, pitch: 0, alive: true, smokes: [smoke], tick, tickRate: 64, ...extra });

const scenarios = {
  front: () => look(FRONT_EYE, yawTo(FRONT_EYE, SMOKE_CENTER), STABLE_TICK),
  behindWall: () => look(WALL_EYE, yawTo(WALL_EYE, SMOKE_CENTER), STABLE_TICK),
  outOfView: () => look(FRONT_EYE, yawTo(FRONT_EYE, SMOKE_CENTER) + 180, STABLE_TICK),
  dissipating: () => look(FRONT_EYE, yawTo(FRONT_EYE, SMOKE_CENTER), END - 8),
};

test('地图网格可加载，fillSmoke 原函数可调用并被缓存', () => {
  assert.ok(world, '应能加载 de_inferno.mesh');
  const volume = smokeVolume(world, SMOKE_CENTER);
  assert.equal(volume.count, 2600); // 开阔处应填满预算
  assert.equal(volume.data.length, 41 * 41 * 19 * 2); // 63,878 字节，与交接文档一致
  assert.equal(smokeVolume(world, { ...SMOKE_CENTER }), volume, '同一落点应复用同一个体积');
});

test('合成场景的前提：用 raycast 确认一处无墙、一处有墙', () => {
  const target = new Vector3(SMOKE_CENTER.x, SMOKE_CENTER.y, SMOKE_CENTER.z + 48);
  const eyeOf = eye => new Vector3(eye.x, eye.y, eye.z + 64);
  assert.equal(world.blocked(eyeOf(FRONT_EYE), target), false, '眼前场景：眼睛到烟心应无遮挡');
  assert.equal(world.blocked(eyeOf(WALL_EYE), target), true, '墙后场景：眼睛到烟心应被墙挡住');
});

test('合成对照：眼前 / 墙后 / 视野外 / 临近消散 四种输出可区分', () => {
  const front = scenarios.front(), wall = scenarios.behindWall(), away = scenarios.outOfView(), late = scenarios.dissipating();
  for (const result of [front, wall, away, late]) {
    assert.equal(result.status, 'ok');
    assert.equal(result.smokes[0].exists, true);
    assert.equal(result.meta.estimate, true);
  }
  const [f, w, a, l] = [front, wall, away, late].map(result => result.smokes[0]);

  // 眼前：在视野内、在场景表面之前、中心被遮。
  assert.deepEqual([f.inFov, f.beforeSurface, f.phase], [true, true, 'stable']);
  assert.ok(f.centerTransmittance < 0.1);
  assert.ok(f.affectedFraction > 0.2 && f.affectedFraction < 1);
  assert.equal(front.combined.center.level, 'blocked');

  // 墙后：烟在视野方向内，但截断到墙之后一个体素都看不到，画面不受影响。
  assert.deepEqual([w.inFov, w.beforeSurface], [true, false]);
  assert.equal(w.centerTransmittance, 1);
  assert.equal(w.affectedFraction, 0);
  assert.equal(w.detail.sightVisible, 0);
  assert.equal(wall.combined.center.level, 'clear');
  assert.ok(wall.combined.center.surfaceDistance < 200, '中心视线应先撞到近处的墙');

  // 视野外：烟存在，但不在视锥方向内。
  assert.deepEqual([a.exists, a.inFov, a.beforeSurface], [true, false, false]);
  assert.equal(a.affectedFraction, 0);

  // 临近消散：阶段不同，周边被完全遮住的方向比稳定期少。
  assert.equal(l.phase, 'dissipating');
  assert.ok(l.remainingSeconds < 2.6);
  assert.ok(l.blockedFraction < f.blockedFraction, `消散期 ${l.blockedFraction} 应小于稳定期 ${f.blockedFraction}`);

  // 四种情况的分层签名互不相同。
  const signature = s => [s.inFov, s.beforeSurface, s.phase, s.centerTransmittance < 0.5].join('|');
  assert.equal(new Set([f, w, a, l].map(signature)).size, 4);
});

test('烟的有效期左闭右开，结束方式分实测与 22 秒回退', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  assert.equal(look(FRONT_EYE, yaw, START - 1).smokes[0].exists, false);
  assert.equal(look(FRONT_EYE, yaw, START - 1).smokes[0].phase, 'not_started');
  assert.equal(look(FRONT_EYE, yaw, START).smokes[0].exists, true);
  assert.equal(look(FRONT_EYE, yaw, START + 16).smokes[0].phase, 'blooming');
  assert.equal(look(FRONT_EYE, yaw, END - 1).smokes[0].exists, true);
  const ended = look(FRONT_EYE, yaw, END);
  assert.equal(ended.smokes[0].exists, false);
  assert.equal(ended.smokes[0].centerTransmittance, null, '不存在的烟不给 0 或 1，给 null');
  assert.equal(ended.combined.center.transmittance, 1);

  assert.equal(look(FRONT_EYE, yaw, STABLE_TICK).smokes[0].endKind, 'measured');
  const fallback = sampleView({
    world, eye: FRONT_EYE, yaw, pitch: 0, alive: true, tick: END - 1, tickRate: 64,
    smokes: [{ center: SMOKE_CENTER, startTick: START, endTick: null }],
  }).smokes[0];
  assert.equal(fallback.endKind, 'fallback_estimate');
  assert.equal(fallback.exists, true, '缺结束事件时按 22 秒回退，第 22 秒前仍在');
});

test('缺地图 / 缺姿态 / 已阵亡 一律返回 unknown，不填 0', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  const base = { world, eye: FRONT_EYE, yaw, pitch: 0, alive: true, smokes: [smoke], tick: STABLE_TICK, tickRate: 64 };
  const expectUnknown = (overrides, reason) => {
    const result = sampleView({ ...base, ...overrides });
    assert.equal(result.status, 'unknown');
    assert.equal(result.reason, reason);
    assert.equal(result.smokes, undefined);
    assert.equal(result.combined, undefined);
  };
  expectUnknown({ world: null }, 'no_map_mesh');
  expectUnknown({ alive: false }, 'player_dead');
  expectUnknown({ eye: null }, 'no_pose');
  expectUnknown({ yaw: undefined }, 'no_pose');
  expectUnknown({ pitch: NaN }, 'no_pose');
  assert.equal(worldForMap('de_ancient').world, null);
  assert.match(worldForMap('de_ancient').reason, /无法核实场景遮挡/);
});

test('meta 记录了角度单位、视场、宽高比、采样数与阈值', () => {
  const { meta } = scenarios.front();
  assert.match(meta.angleUnit, /度/);
  assert.equal(meta.fovVerticalDeg, 73.74);
  assert.equal(meta.fovHorizontalDeg, 106.26);
  assert.equal(meta.aspect, 1.7778);
  assert.deepEqual(meta.grid, { cols: 15, rows: 9 });
  assert.equal(meta.samples, 135);
  assert.deepEqual(meta.thresholds, { affected: 0.5, blocked: 0.1 });
  assert.equal(meta.eye[2], 204.08); // 140.08 + 64
  assert.ok(Math.abs(DEFAULT_VERTICAL_FOV - 73.7398) < 1e-3);
  // 蹲下时眼高降 18。
  const ducked = look({ ...FRONT_EYE, duck: 1 }, yawTo(FRONT_EYE, SMOKE_CENTER), STABLE_TICK);
  assert.equal(ducked.meta.eye[2], 186.08);
});

// ---- 视野采样的针孔立体角权重 -------------------------------------------------------------------

test('立体角权重：15×9 格权之和等于整个视锥立体角，角格只有中心格的 1/5.13', () => {
  const tanV = Math.tan(DEFAULT_VERTICAL_FOV * Math.PI / 360), tanH = tanV * DEFAULT_ASPECT;
  const { cols, rows } = DEFAULT_GRID;
  let sum = 0, min = Infinity, max = 0, center = 0;
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      const u0 = (2 * col / cols - 1) * tanH, u1 = (2 * (col + 1) / cols - 1) * tanH;
      const v1 = (1 - 2 * row / rows) * tanV, v0 = (1 - 2 * (row + 1) / rows) * tanV;
      const weight = solidAngleOfTangentRect(u0, u1, v0, v1);
      assert.ok(weight > 0, '每格都应张成正的立体角');
      sum += weight;
      min = Math.min(min, weight);
      max = Math.max(max, weight);
      if (row === (rows - 1) / 2 && col === (cols - 1) / 2) center = weight;
    }
  }
  const fovSolidAngle = 4 * Math.atan(tanH * tanV / Math.sqrt(1 + tanH * tanH + tanV * tanV));
  assert.ok(Math.abs(sum - fovSolidAngle) < 1e-12, '逐格立体角之和应等于整个视锥立体角');
  assert.ok(Math.abs(fovSolidAngle - 2.002619) < 1e-6, '默认 73.74°×16:9 视锥约 2.002619 球面度');
  assert.ok(Math.abs(center / min - 5.130878) < 1e-5, '屏幕格等权会高估角格：它的立体角只有中心格的 1/5.13');
  assert.ok(Math.abs(max - center) < 1e-15, '中心格是默认网格里立体角最大的一格');

  // 用 64×64 中点数值积分独立核对左上角格的闭式：∫∫ (1+u²+v²)^(−3/2) du dv，误差应小于 1e-7。
  {
    const u0 = -tanH, u1 = -tanH + 2 * tanH / cols;
    const v0 = tanV - 2 * tanV / rows, v1 = tanV;
    const du = (u1 - u0) / 64, dv = (v1 - v0) / 64;
    let numeric = 0;
    for (let i = 0; i < 64; i++) {
      for (let j = 0; j < 64; j++) {
        const u = u0 + (i + .5) * du, v = v0 + (j + .5) * dv;
        numeric += (1 + u * u + v * v) ** -1.5 * du * dv;
      }
    }
    assert.ok(Math.abs(numeric - solidAngleOfTangentRect(u0, u1, v0, v1)) < 1e-7);
    assert.ok(Math.abs(solidAngleOfTangentRect(u0, u1, v0, v1) - min) < 1e-15, '左上角格是最小权重的格子');
  }

  const { meta } = scenarios.front();
  assert.match(meta.sampling.model, /针孔/);
  assert.match(meta.sampling.solidAngleElement, /1 \+ u² \+ v²/);
  assert.match(meta.sampling.cellWeight, /F\(u1,v1\)/);
  assert.match(meta.sampling.notCorrected, /不是真实视觉/);
  assert.match(meta.sampling.corrects, /屏幕面积等权/);
  assert.equal(meta.sampling.totalFovSolidAngleSteradians, 2.002619);
  assert.equal(meta.sampling.peripherySolidAngleSteradians, 1.973207);
  assert.equal(meta.sampling.centerCellSolidAngleSteradians, 0.029412);
  assert.equal(meta.sampling.maxOverMinCellWeight, 5.131);
  assert.ok(Math.abs(meta.sampling.peripherySolidAngleSteradians + meta.sampling.centerCellSolidAngleSteradians - fovSolidAngle) < 1e-6);
});

test('立体角加权：合成烟景给出可复核数字，旧口径保持不变', () => {
  const front = scenarios.front();
  const f = front.smokes[0];
  // 旧口径 = 周边计数占比，逐字不变：56/134 与 50/134。
  assert.equal(f.affectedFraction, 0.4179);
  assert.equal(f.blockedFraction, 0.3731);
  // 新口径只把格心判定后的指标换成按针孔立体角加权。烟影响格子的平均
  // 单格立体角更大，所以加权后占比上升。
  assert.equal(f.solidAngleAffectedFraction, 0.5073);
  assert.equal(f.solidAngleBlockedFraction, 0.4534);
  assert.notEqual(f.solidAngleAffectedFraction, f.affectedFraction);
  assert.deepEqual(
    [front.combined.periphery.solidAngleAffectedFraction, front.combined.periphery.solidAngleBlockedFraction],
    [0.5073, 0.4534],
  );
  assert.equal(front.combined.periphery.samples, 134);
  assert.equal(front.combined.periphery.solidAngleSteradians, 1.973207);
  assert.match(f.fractionNote, /solidAngleAffectedFraction/);

  const late = scenarios.dissipating();
  const d = late.smokes[0];
  assert.equal(d.affectedFraction, 0.2985);
  assert.equal(d.solidAngleAffectedFraction, 0.3749);
  assert.equal(d.blockedFraction, 0.1493);
  assert.equal(d.solidAngleBlockedFraction, 0.2348);
  assert.ok(d.solidAngleBlockedFraction < f.solidAngleBlockedFraction);
  // level / summary 仍按旧的计数口径分档，不悄悄改旧字段的含义。
  assert.equal(late.combined.periphery.level, 'small');
  assert.ok(d.solidAngleAffectedFraction >= 0.34, '若按新口径分档会是 partial；现在仍是旧的 small');
});

test('立体角加权的边界：全清晰 0、全遮挡 1，中心格不进入周边分母', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  for (const result of [scenarios.behindWall(), scenarios.outOfView(), look(FRONT_EYE, yaw, STABLE_TICK, { smokes: [] })]) {
    assert.deepEqual(
      [result.combined.periphery.solidAngleAffectedFraction, result.combined.periphery.solidAngleBlockedFraction],
      [0, 0],
    );
  }

  // 把烟放在观察者脚下，眼在烟体里：周边 134 条全部 T<0.1。全遮挡时两种口径都必须是 1。
  const engulfing = {
    id: 'synthetic-engulfing', center: { x: FRONT_EYE.x, y: FRONT_EYE.y, z: FRONT_EYE.z },
    startTick: START, endTick: END, endMeasured: true,
  };
  const engulfed = look(FRONT_EYE, 45, STABLE_TICK, { smokes: [engulfing] });
  for (const key of ['affectedFraction', 'blockedFraction', 'solidAngleAffectedFraction', 'solidAngleBlockedFraction']) {
    assert.equal(engulfed.smokes[0][key], 1, `全遮挡时 ${key} 应为 1`);
  }
  assert.equal(engulfed.combined.center.level, 'blocked');

  // 默认 15×9 的加权分母 = 全视锥立体角 − 中心格（中心格由第 0 条中心视线单独代表）。
  const { sampling } = scenarios.front().meta;
  assert.ok(Math.abs(sampling.peripherySolidAngleSteradians + sampling.centerCellSolidAngleSteradians - sampling.totalFovSolidAngleSteradians) < 1e-6);

  // 未爆开 / 不存在的烟：新增字段同样是 null，不冒充 0。
  const future = look(FRONT_EYE, yaw, STABLE_TICK, { smokes: [{ ...smoke, startTick: STABLE_TICK + 1 }] });
  assert.deepEqual([future.smokes[0].solidAngleAffectedFraction, future.smokes[0].solidAngleBlockedFraction], [null, null]);
});

// ---- 噪声平均下的期望透射率 E[T] ---------------------------------------------------------------

test('噪声平均下的期望：front 与烟边缘 E[T] > T(均值噪声)，旧字段含义不变', () => {
  const front = scenarios.front();
  const f = front.smokes[0];
  // 旧口径原样保留（含 T<0.01 早停）：centerTransmittance 仍是 n=NOISE_MEAN 的确定性输出。
  assert.equal(f.centerTransmittance, 0.0036);
  assert.deepEqual(f.centerTransmittanceRange, [0.0041, 0.0049]);
  // 新字段是固定种子噪声场平均下的 E[T]；单颗烟时逐层与 combined.center 一致。
  assert.equal(f.centerTransmittanceExpectation, 0.0062);
  assert.equal(f.centerTransmittanceExpectationStandardError, 0.00008);
  assert.equal(front.combined.center.transmittance, 0.0036);
  assert.equal(front.combined.center.transmittanceExpectation, 0.0062);
  assert.equal(front.combined.center.transmittanceExpectationStandardError, 0.00008);
  assert.ok(f.centerTransmittanceExpectation > f.centerTransmittance);
  assert.ok((f.centerTransmittanceExpectation - f.centerTransmittance) / f.centerTransmittance > 0.5, '饱和烟上相对差 >50%');

  // 烟边缘（相机中心相对烟心偏开 18°）：T(均值噪声)=0.1804，中等遮挡，差更直观。
  const edge = look(FRONT_EYE, yawTo(FRONT_EYE, SMOKE_CENTER) + 18, STABLE_TICK).smokes[0];
  assert.equal(edge.centerTransmittance, 0.1804);
  assert.equal(edge.centerTransmittanceExpectation, 0.2097);
  assert.equal(edge.centerTransmittanceExpectationStandardError, 0.00417);
  assert.ok(edge.centerTransmittanceExpectation > edge.centerTransmittance);
  assert.ok(edge.centerTransmittanceExpectation - edge.centerTransmittance > 0.02, '绝对差 > 0.02');
  assert.ok(edge.centerTransmittanceExpectation > edge.centerTransmittanceRange[0]);
  assert.ok(edge.centerTransmittanceExpectation < edge.centerTransmittanceRange[1]);
  assert.ok(edge.centerTransmittanceExpectationStandardError > 0);
});

test('期望的边界：E[T] 不保证处处 ≥ 旧值，也不是置信区间或游戏真实值', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  // 烟边缘 +21.5°：d(n) 的 smoothstep 阈值/乘性项不是线性，均值点上 d 比 E[d] 大，整体反而略低。
  const fringe = look(FRONT_EYE, yaw + 21.5, STABLE_TICK).smokes[0];
  assert.equal(fringe.centerTransmittance, 0.9427);
  assert.equal(fringe.centerTransmittanceExpectation, 0.9386);
  assert.ok(fringe.centerTransmittanceExpectation < fringe.centerTransmittance, '这是实测的反例，不能把 Jensen 当普适不等式');
  // 现有 dissipating 夹具也是反例（0.0092 → 0.0089）。
  const late = scenarios.dissipating().smokes[0];
  assert.equal(late.centerTransmittance, 0.0092);
  assert.equal(late.centerTransmittanceExpectation, 0.0089);
  assert.ok(late.centerTransmittanceExpectation < late.centerTransmittance);

  const { meta } = scenarios.front();
  assert.match(meta.noise.expectation.definition, /不是置信区间/);
  assert.match(meta.noise.expectation.note, /不是.*游戏真实值/);
  assert.match(meta.noise.expectation.note, /centerTransmittance 仍是旧的平均值代入口径/);
  assert.equal(meta.noise.expectation.samples, NOISE_EXPECTATION_SAMPLES);
  assert.equal(meta.noise.expectation.seed, NOISE_EXPECTATION_SEED);
  assert.match(meta.noise.expectation.estimator, /固定种子/);
});

test('期望的退化与合并：无烟=1、未爆开=null，多颗烟按同一组噪声场样本相乘', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  const args = { world, eye: FRONT_EYE, yaw: yaw + 18, pitch: 0, alive: true, tick: STABLE_TICK, tickRate: 64 };
  const empty = sampleView({ ...args, smokes: [] }).combined.center;
  assert.equal(empty.transmittanceExpectation, 1);
  assert.equal(empty.transmittanceExpectationStandardError, 0);
  const future = look(FRONT_EYE, yaw, START - 1).smokes[0];
  assert.equal(future.centerTransmittanceExpectation, null);
  assert.equal(future.centerTransmittanceExpectationStandardError, null);

  const one = sampleView({ ...args, smokes: [smoke] });
  const two = sampleView({ ...args, smokes: [smoke, smoke] });
  const e = one.smokes[0].centerTransmittanceExpectation;
  assert.equal(two.combined.center.transmittanceExpectation, 0.0528);
  assert.ok(two.combined.center.transmittanceExpectation > e * e, 'E[T²] > (E[T])²：同一组噪声样本上相乘，不是把两个 E[T] 相乘');
  assert.ok(two.combined.center.transmittanceExpectation < e);
});

test('measureNoise 与 NOISE_* 常数一致（共享同一套噪声函数）', () => {
  const stats = measureNoise();
  assert.equal(Number(stats.mean.toFixed(4)), NOISE_MEAN);
  assert.equal(Number(stats.p10.toFixed(4)), NOISE_P10);
  assert.equal(Number(stats.p90.toFixed(4)), NOISE_P90);
});

// ---- 受闪：交接文档第五节的四个边界 -------------------------------------------------------------

test('受闪 R9·83545：本人无记录，队友另算', () => {
  const { tick, events, expect } = cases.r9;
  const jame = blindAt(events, 'Jame', tick, TICK_RATE);
  assert.equal(jame.status, 'ok');
  assert.equal(jame.active, false);
  assert.equal(jame.whiteIntensity, 0);
  const xielo = blindAt(events, 'xiELO', tick, TICK_RATE);
  assert.equal(xielo.active, true);
  assert.equal(xielo.endTick, expect.xiELOEndTick);
  assert.equal(xielo.recordedSeconds, 3.976);
  assert.ok(Math.abs(xielo.remainingSeconds - expect.xiELORemaining) < 0.01);
  assert.ok(Math.abs(xielo.whiteIntensity - 1.054 / 2.5) < 0.001, '剩余不足 2.5 秒时白屏强度已在衰减');
  assert.equal(xielo.sameTick, false);
});

test('受闪 R14·142978：同 tick，四人强度各不相同', () => {
  const { tick, events } = cases.r14;
  const result = Object.fromEntries(['xiELO', 'Jame', 'zweih', 'slaxejezzz'].map(id => [id, blindAt(events, id, tick, TICK_RATE)]));
  for (const entry of Object.values(result)) {
    assert.equal(entry.active, true, '区间左闭：起始 tick 当刻就算在内');
    assert.equal(entry.sameTick, true, '同 tick 要单独标出');
    assert.equal(entry.remainingSeconds, entry.recordedSeconds);
  }
  assert.equal(result.xiELO.whiteIntensity, 1);
  assert.equal(result.Jame.whiteIntensity, 0.392);
  assert.equal(result.zweih.whiteIntensity, 0.376);
  assert.equal(result.slaxejezzz.whiteIntensity, 0.316);
  // 记录时长、剩余秒、白屏强度是三个分开的量。
  assert.notEqual(result.xiELO.recordedSeconds, result.xiELO.whiteIntensity);
});

test('受闪 R20·206659：两段重叠取最大值，不相加', () => {
  const { tick, events, expect } = cases.r20;
  const zweih = blindAt(events, 'zweih', tick, TICK_RATE);
  assert.equal(zweih.overlapCount, 2);
  assert.deepEqual(zweih.intervals.map(interval => [interval.startTick, interval.endTick]), expect.intervals);
  const first = 3.25 - (tick - 206528) / 64, second = 3.84 - (tick - 206557) / 64;
  assert.ok(Math.abs(zweih.remainingSeconds - Math.max(first, second)) < 0.001);
  assert.ok(zweih.remainingSeconds < first + second - 1, '不是两段之和');
  assert.ok(Math.abs(zweih.whiteIntensity - Math.max(first, second) / 2.5) < 0.001);
  assert.ok(zweih.whiteIntensity <= 1);
  assert.equal(zweih.remainingTicks, 206803 - tick);
  assert.equal(zweih.recordedSeconds, 3.84);
});

test('受闪 R3·22845：区间恰好结束；同区域不同玩家单独计算', () => {
  const { tick, events, expect } = cases.r3;
  const dgt = blindAt(events, 'dgt', tick, TICK_RATE);
  assert.equal(dgt.active, false, '右开：结束 tick 当刻已不在区间内');
  assert.equal(blindAt(events, 'dgt', tick - 1, TICK_RATE).active, true);
  const ended = recentlyEnded(events, 'dgt', tick, TICK_RATE, 1);
  assert.equal(ended.recentlyEnded, true);
  assert.equal(ended.ticksAgo, 0);
  assert.equal(recentlyEnded(events, 'dgt', tick + 63, TICK_RATE, 1).recentlyEnded, true);
  assert.equal(recentlyEnded(events, 'dgt', tick + 64, TICK_RATE, 1).recentlyEnded, false);

  const huasopeek = blindAt(events, 'HUASOPEEK', tick, TICK_RATE);
  assert.equal(huasopeek.active, true);
  assert.ok(Math.abs(huasopeek.remainingSeconds - expect.huasopeekRemaining) < 0.001);
  const stillOn = recentlyEnded(events, 'HUASOPEEK', tick, TICK_RATE, 1);
  assert.deepEqual([stillOn.recentlyEnded, stillOn.stillActive], [false, true]);
});

test('没有受闪数据时返回“无可用记录”，不是 0', () => {
  for (const missing of [null, undefined]) {
    const result = blindAt(missing, 'Jame', 83545, 64);
    assert.equal(result.status, 'no_record');
    assert.equal(result.label, '无可用记录');
    assert.equal(result.whiteIntensity, undefined);
    assert.equal(recentlyEnded(missing, 'Jame', 83545, 64).status, 'no_record');
  }
  // 有数据来源但没有事件：是“记录显示没有”，与缺数据不同。
  assert.equal(blindAt([], 'Jame', 83545, 64).status, 'ok');
  // 也接受录像里的元组格式 [tick, victim, duration, attacker]。
  assert.equal(blindAt([[100, 3, 2.0, 7]], 3, 150, 64).active, true);
});

// ---- 真实帧格式 ---------------------------------------------------------------------------------

test('能吃 demo-sample.json.gz 的真实位置 / 朝向帧（烟是合成的）', () => {
  const demo = JSON.parse(gunzipSync(readFileSync(path.join(ROOT, 'assets', 'demo-sample.json.gz'))));
  assert.equal(demo.map, 'de_inferno');
  // 找一名视线前方至少 500 单位没有墙的真实选手，在他正前方 300 单位的地面上摆一颗合成烟。
  let picked = null;
  search: for (const round of demo.rounds) {
    for (const [tick, rows] of round.frames) {
      if (tick < round.live) continue;
      for (const row of rows) {
        const pose = poseFromFrameRow(row);
        if (!pose.alive || Math.abs(pose.pitch) > 5) continue;
        const clear = sampleView({ world, ...pose, smokes: [], tick, tickRate: demo.tickRate });
        if (clear.combined.center.surfaceDistance > 500) {
          picked = { round: round.number, tick, row, pose, clear };
          break search;
        }
      }
    }
  }
  assert.ok(picked, '样本里应能找到视线开阔的帧');
  const { pose, tick, clear } = picked;
  assert.equal(clear.status, 'ok');
  assert.equal(clear.combined.center.transmittance, 1);
  const yaw = pose.yaw * Math.PI / 180;
  const ahead = new Vector3(pose.eye.x + Math.cos(yaw) * 300, pose.eye.y + Math.sin(yaw) * 300, pose.eye.z + 64);
  const floor = world.floorAt(ahead, 300);
  assert.ok(Number.isFinite(floor), '前方 300 单位应有地面');
  const smokes = [{ center: { x: ahead.x, y: ahead.y, z: floor }, startTick: tick - 320, endTick: null }];
  const result = sampleView({ world, ...pose, smokes, tick, tickRate: demo.tickRate });
  assert.equal(result.status, 'ok');
  assert.deepEqual([result.smokes[0].inFov, result.smokes[0].beforeSurface], [true, true]);
  assert.ok(result.smokes[0].centerTransmittance < 0.5);
  assert.equal(result.smokes[0].endKind, 'fallback_estimate');

  // 同一份样本里阵亡者的行是全 0：必须得到 unknown，而不是从地图原点看出去的“视野”。
  const deadRow = demo.rounds.flatMap(round => round.frames).flatMap(([, rows]) => rows).find(row => row[2] === 0);
  assert.ok(deadRow, '样本里应有阵亡帧');
  const dead = sampleView({ world, ...poseFromFrameRow(deadRow), smokes, tick, tickRate: demo.tickRate });
  assert.deepEqual([dead.status, dead.reason], ['unknown', 'player_dead']);
});

// ---- 信息边界 -----------------------------------------------------------------------------------

test('信息边界：sampleView 只读约定的入参，不含对手坐标', () => {
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  const args = { world, eye: FRONT_EYE, yaw, pitch: 0, alive: true, smokes: [smoke], tick: STABLE_TICK, tickRate: 64 };
  const baseline = sampleView(args);

  // 1. 记录函数从入参对象上读了哪些键。
  const touched = new Set();
  sampleView(new Proxy({ ...args, enemies: [{ x: 1, y: 2, z: 3 }], winner: 'CT' }, {
    get(target, key) { touched.add(key); return target[key]; },
  }));
  const allowed = ['world', 'eye', 'yaw', 'pitch', 'alive', 'smokes', 'tick', 'tickRate', 'fov', 'aspect', 'grid', 'thresholds'];
  assert.deepEqual([...touched].filter(key => !allowed.includes(key)), []);

  // 2. 改动无关输入（对手轨迹、未来胜负、队友私人状态、烟是谁扔的）不改变输出。
  const noisy = variant => sampleView({
    ...args,
    enemies: variant ? [{ x: 800, y: 2400, z: 136 }] : [{ x: -1600, y: 400, z: -64 }],
    winner: variant ? 'T' : 'CT',
    teammateBlind: variant ? 3.9 : 0,
    futurePath: variant ? [[1, 2, 3]] : [],
    eye: { ...FRONT_EYE, enemyVisible: variant },
    smokes: [{ ...smoke, thrower: variant ? 4 : 9, team: variant ? 'T' : 'CT' }],
  });
  assert.deepEqual(noisy(true), baseline);
  assert.deepEqual(noisy(false), baseline);

  // 3. 还没爆开的烟（未来事件）不影响此刻的画面结论。
  const withFuture = sampleView({ ...args, smokes: [smoke, { center: { ...FRONT_EYE, z: FRONT_EYE.z }, startTick: STABLE_TICK + 1, endTick: null }] });
  assert.equal(withFuture.smokes[1].exists, false);
  assert.deepEqual(withFuture.combined, baseline.combined);
  assert.deepEqual(withFuture.smokes[0], baseline.smokes[0]);

  // 4. 结束时刻还远（超过 2.6 秒）时，把它再往后挪不改变任何画面量；只有标明“答后信息”的剩余时间会变。
  const laterEnd = sampleView({ ...args, smokes: [{ ...smoke, endTick: END + 640 }] });
  assert.deepEqual(laterEnd.combined, baseline.combined);
  const visual = s => [s.inFov, s.beforeSurface, s.centerTransmittance, s.affectedFraction, s.blockedFraction, s.phase];
  assert.deepEqual(visual(laterEnd.smokes[0]), visual(baseline.smokes[0]));
  assert.match(baseline.meta.futureNote, /答后/);

  // 5. 同样输入结果完全一致（没有随机数、没有挂钟）。
  assert.deepEqual(sampleView(args), baseline);
});

test('信息边界：别人的受闪记录不影响本人的结果', () => {
  const mine = [{ tick: 1000, playerId: 'me', duration: 2 }];
  const baseline = blindAt(mine, 'me', 1050, 64);
  const mixed = [...mine, { tick: 1000, playerId: 'teammate', duration: 5 }, { tick: 1040, playerId: 'enemy', duration: 4 }];
  assert.deepEqual(blindAt(mixed, 'me', 1050, 64), baseline);
  assert.deepEqual(recentlyEnded(mixed, 'me', 1200, 64), recentlyEnded(mine, 'me', 1200, 64));
});

// ---- 命令行 -------------------------------------------------------------------------------------

test('pov-cli：一次进程批量处理，缺图 / 阵亡 / 缺受闪数据各自有明确状态', () => {
  const run = request => {
    const child = spawnSync(process.execPath, [path.join(ROOT, 'pov-cli.mjs')], { input: JSON.stringify(request), encoding: 'utf8' });
    return { code: child.status, body: JSON.parse(child.stdout) };
  };
  const yaw = yawTo(FRONT_EYE, SMOKE_CENTER);
  const query = { tick: STABLE_TICK, eye: { x: FRONT_EYE.x, y: FRONT_EYE.y, z: FRONT_EYE.z }, yaw, pitch: 0, duck: 0, alive: true, smokes: [smoke] };
  const { code, body } = run({
    map: 'de_inferno', tickRate: 64,
    queries: [
      { ...query, id: 'front', playerId: 'xiELO', blindEvents: [{ tick: STABLE_TICK - 187, playerId: 'xiELO', duration: 3.976 }] },
      { ...query, id: 'dead', alive: false, blindEvents: null },
      { ...query, id: 'self-events', blindEvents: [{ tick: STABLE_TICK, duration: 1 }] },
    ],
  });
  assert.equal(code, 0);
  assert.equal(body.ok, true);
  assert.equal(body.schema, 'roundmind.pov-effects/1');
  assert.equal(body.results.length, 3);
  const [front, dead, self] = body.results;
  assert.equal(front.id, 'front');
  assert.deepEqual(front.view, JSON.parse(JSON.stringify(scenarios.front())), 'CLI 与直接调用结果一致');
  assert.equal(front.blind.active, true);
  assert.ok(Math.abs(front.blind.remainingSeconds - 1.054) < 0.001);
  assert.deepEqual([dead.view.status, dead.view.reason], ['unknown', 'player_dead']);
  assert.equal(dead.blind.status, 'no_record');
  assert.equal(dead.blindRecentlyEnded.status, 'no_record');
  assert.deepEqual([self.blind.active, self.blind.sameTick], [true, true]);

  const mirage = run({ map: 'de_ancient', queries: [{ ...query, id: 'm' }] });
  assert.equal(mirage.body.mapStatus.available, false);
  assert.deepEqual([mirage.body.results[0].view.status, mirage.body.results[0].view.reason], ['unknown', 'no_map_mesh']);
  assert.match(mirage.body.results[0].view.detail, /无法核实场景遮挡/);

  const broken = spawnSync(process.execPath, [path.join(ROOT, 'pov-cli.mjs')], { input: '{not json', encoding: 'utf8' });
  assert.equal(broken.status, 1);
  assert.equal(JSON.parse(broken.stdout).ok, false);
});

// ---- 产物：离线报告用的“合成测试”对照 -----------------------------------------------------------

test('导出 tests/out/smoke-contrast.json（眼前烟 vs 墙后烟，另附视野外与临近消散）', () => {
  // 这个已提交产物是旧口径快照：写出前删掉新增的期望字段并恢复旧说明，保持文件字节不变。
  // 新字段由上面的测试覆盖；否则每跑一次测试都会制造一个与本轮无关的产物 diff。
  const legacyView = result => {
    const copy = structuredClone(result);
    for (const layer of copy.smokes) {
      delete layer.centerTransmittanceExpectation;
      delete layer.centerTransmittanceExpectationStandardError;
    }
    delete copy.combined.center.transmittanceExpectation;
    delete copy.combined.center.transmittanceExpectationStandardError;
    delete copy.meta.noise.expectation;
    copy.meta.noise.treatment = '常数平均值';
    copy.meta.estimateNote = '估算：噪声项取平均值，未计 HE 炸洞与子弹通道，场景遮挡用碰撞网格而非渲染网格；不是逐像素还原';
    return copy;
  };
  const describe = (label, eye, yaw, tick, result) => {
    const view = legacyView(result);
    return {
      label, tick,
      feet: { x: eye.x, y: eye.y, z: eye.z }, duck: eye.duck, eye: view.meta.eye,
      yawDeg: Number(yaw.toFixed(2)), pitchDeg: 0,
      distanceToSmokeCenter: Number(Math.hypot(eye.x - SMOKE_CENTER.x, eye.y - SMOKE_CENTER.y).toFixed(1)),
      smoke: view.smokes[0], combined: view.combined,
    };
  };
  const frontYaw = yawTo(FRONT_EYE, SMOKE_CENTER), wallYaw = yawTo(WALL_EYE, SMOKE_CENTER);
  const front = scenarios.front();
  const output = {
    kind: '合成测试',
    note: '地图碰撞网格是真实的 de_inferno.mesh；烟的落点、时间与观察者朝向是人为摆放的，不对应任何真实比赛中的烟。' +
      '两个观察位取自 demo-sample.json.gz（FURIA vs Falcons）里选手真实站过的坐标，只为保证位置可站人。' +
      '透射率为估算（噪声取平均、未计 HE 洞与子弹通道）；affectedFraction / blockedFraction 是采样方向计数占比，' +
      'solidAngle* 是同一判定按针孔立体角加权的占比；都不是看见对手的概率。',
    map: 'de_inferno', tickRate: 64,
    smoke: { center: SMOKE_CENTER, startTick: START, endTick: END, endMeasured: true, filledVoxels: smokeVolume(world, SMOKE_CENTER).count },
    cases: {
      front: describe('眼前烟', FRONT_EYE, frontYaw, STABLE_TICK, front),
      behindWall: describe('墙后烟', WALL_EYE, wallYaw, STABLE_TICK, scenarios.behindWall()),
      outOfView: describe('视野外', FRONT_EYE, frontYaw + 180, STABLE_TICK, scenarios.outOfView()),
      dissipating: describe('临近消散', FRONT_EYE, frontYaw, END - 8, scenarios.dissipating()),
    },
    meta: legacyView(front).meta,
  };
  mkdirSync(path.join(HERE, 'out'), { recursive: true });
  const file = path.join(HERE, 'out', 'smoke-contrast.json');
  writeFileSync(file, JSON.stringify(output, null, 2) + '\n');
  const saved = JSON.parse(readFileSync(file, 'utf8'));
  assert.equal(saved.cases.front.smoke.beforeSurface, true);
  assert.equal(saved.cases.behindWall.smoke.beforeSurface, false);
  assert.equal(saved.cases.front.smoke.centerTransmittanceExpectation, undefined, '已跟踪产物只保留旧口径');
});
