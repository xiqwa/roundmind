// 个人视角影响引擎（离线、纯函数、无 DOM）。
//
// 回答的问题只有一个：在某个 tick，某名选手自己的画面被烟雾 / 闪光改变了多少。
// 只读取：本人相机（位置、朝向、蹲姿）、地图碰撞网格、当时存在的烟雾、本人受闪记录。
// 不读取也不接受任何对手坐标。多余字段一律忽略，见 tests/pov-effects.test.mjs 的信息边界测试。
//
// 复用查看器的原函数：
//   collision.mjs  CollisionWorld.raycast / blocked、decodeMesh
//   smoke.mjs      fillSmoke（体素扩散）、VOXEL
// 以下常量与公式照抄自 smoke.mjs 的着色器和 SmokeSystem.update，因为那些没有导出：
//   BLOOM 1.15 秒、DISSIPATE 2.6 秒、消光系数 0.17、步长 max(5, 段长/90)、最多 90 步、透射率 < 0.01 提前结束。
//
// 【估算声明】查看器的密度里有随时间滚动的 fbm 噪声（uTime 是浏览器挂钟，不由 tick 决定），
// 离线无法逐像素复现某一帧。centerTransmittance 仍把噪声项 n 换成平均值 NOISE_MEAN（旧口径）；
// 新增的 centerTransmittanceExpectation 对噪声场做固定种子的确定性平均，回答“噪声平均下的期望透射率”，
// 不是游戏真实值，也不是置信区间。HE 炸开的洞、子弹打出的通道也没有计入。meta.estimate 会重复这一点。

import { readFileSync, existsSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import { Vector3 } from './vendor/three.module.min.js';
import { CollisionWorld, decodeMesh } from './collision.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const HERE_URL = pathToFileURL(HERE + path.sep).href;
const THREE_URL = pathToFileURL(path.join(HERE, 'vendor', 'three.module.min.js')).href;

// smoke.mjs 用裸包名 three。只对本目录里的模块做映射，不影响宿主进程别处的 three。
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === 'three' && context.parentURL?.startsWith(HERE_URL)) {
      return { url: THREE_URL, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});
const { fillSmoke, VOXEL } = await import('./smoke.mjs');

// ---- 与查看器一致的常量 -------------------------------------------------------------------------

export const BLOOM_SECONDS = 1.15; // smoke.mjs BLOOM
export const DISSIPATE_SECONDS = 2.6; // smoke.mjs DISSIPATE
export const SMOKE_FALLBACK_SECONDS = 22; // parse-demo.py LASTING.smoke 的回退时长
export const FLASH_FULL_WHITE_SECONDS = 2.5; // replay.mjs blindAt
const EXTINCTION = 0.17;
const MAX_STEPS = 90;
const MIN_STEP = 5;
const PITCH_LIMIT = 1.553; // scene.mjs 对相机俯仰的夹取（弧度）

// 噪声项 n = fbm(a) + 0.5·fbm(b) 的统计量。用 JS 复刻着色器的 hash/noise/fbm，
// 在 20 万个随机点上实测（见 measureNoise，可重跑）。均值作主估计，p10/p90 只用于中心视线的粗略包络。
export const NOISE_MEAN = 0.6814;
export const NOISE_P10 = 0.5165;
export const NOISE_P90 = 0.8467;
// 噪声平均期望的确定性抽样：在 measureNoise 的同一抽样域里取固定种子的
// 空间平移 + 时间相位，共 NOISE_EXPECTATION_SAMPLES 个噪声场样本。种子固定，故可复现。
export const NOISE_EXPECTATION_SAMPLES = 512;
export const NOISE_EXPECTATION_SEED = 20261227;

// 查看器第一人称相机：水平 90°（4:3 基准）换算成垂直视场，宽高比取窗口实际比例。
// viewmodel.mjs verticalFov(90) = 2·atan(tan(45°)·0.75) ≈ 73.74°。离线没有窗口，默认按 16:9。
export const DEFAULT_VERTICAL_FOV = 2 * Math.atan(Math.tan(Math.PI / 4) * 0.75) * 180 / Math.PI;
export const DEFAULT_ASPECT = 16 / 9;
export const DEFAULT_GRID = Object.freeze({ cols: 15, rows: 9 });
export const DEFAULT_THRESHOLDS = Object.freeze({ affected: 0.5, blocked: 0.1 });

// ---- 视野采样的立体角权重 -----------------------------------------------------------------------
// 理想针孔相机，焦距归一为 1：切平面坐标 (u,v) 的方向为 normalize(forward + u·right + v·up)。
// 立体角元 dΩ = du dv / (1 + u² + v²)^(3/2)。矩形 [u0,u1]×[v0,v1] 的立体角有闭式：
//   F(x,y) = atan2(x·y, sqrt(1+x²+y²))
//   Ω = F(u1,v1) − F(u0,v1) − F(u1,v0) + F(u0,v0)
// 这里直接取每格的精确立体角（不是格心密度×格面积），格心的透射率只决定该格落在阈值的哪一侧。
// 权重只修正“屏幕面积 → 立体角”的测度，不改变射线方向、透射率积分或中心射线。
const tangentPlaneAntiderivative = (x, y) => Math.atan2(x * y, Math.sqrt(1 + x * x + y * y));

/** 针孔相机切平面矩形 [u0,u1]×[v0,v1] 的精确立体角（球面度，焦距归一为 1）。 */
export function solidAngleOfTangentRect(u0, u1, v0, v1) {
  return tangentPlaneAntiderivative(u1, v1) - tangentPlaneAntiderivative(u0, v1)
    - tangentPlaneAntiderivative(u1, v0) + tangentPlaneAntiderivative(u0, v0);
}

const MESH_FILES = {
  de_inferno: 'assets/de_inferno.mesh',
  de_mirage: 'assets/de_mirage.mesh',
  de_nuke: 'assets/de_nuke.mesh',
  de_dust2: 'assets/de_dust2.mesh',
};

// ---- 地图 ---------------------------------------------------------------------------------------

/** 读碰撞网格并建 CollisionWorld。文件有问题时抛错。 */
export function loadWorld(meshPath) {
  const file = readFileSync(meshPath);
  const buffer = file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
  const { vertices, indices } = decodeMesh(buffer);
  return new CollisionWorld(vertices, indices);
}

const worldCache = new Map();

/**
 * 按地图名取世界。没有对应网格时返回 { world: null, reason }，由调用方显示“无法核实场景遮挡”。
 * 同一进程内同一张图只加载一次。
 */
export function worldForMap(map, meshPath) {
  const file = meshPath ?? (MESH_FILES[map] ? path.join(HERE, MESH_FILES[map]) : null);
  if (!file) return { world: null, reason: `地图 ${map ?? '未指定'} 没有碰撞网格，无法核实场景遮挡` };
  if (worldCache.has(file)) return worldCache.get(file);
  let entry;
  if (!existsSync(file)) entry = { world: null, reason: `找不到碰撞网格文件 ${file}，无法核实场景遮挡` };
  else {
    try {
      entry = { world: loadWorld(file), reason: null };
    } catch (error) {
      entry = { world: null, reason: `碰撞网格读取失败：${error.message}` };
    }
  }
  worldCache.set(file, entry);
  return entry;
}

// ---- 烟雾体积 -----------------------------------------------------------------------------------

const volumeCache = new WeakMap();

/** 同一张图同一个落点的烟只扩散一次。直接调用原 fillSmoke。 */
export function smokeVolume(world, center) {
  let perWorld = volumeCache.get(world);
  if (!perWorld) volumeCache.set(world, perWorld = new Map());
  const key = `${center.x},${center.y},${center.z}`;
  let volume = perWorld.get(key);
  if (!volume) {
    const fill = fillSmoke(world, new Vector3(center.x, center.y, center.z));
    const [nx, ny, nz] = fill.size;
    volume = {
      data: fill.data, nx, ny, nz, count: fill.count,
      min: [fill.origin.x, fill.origin.y, fill.origin.z],
      size: [nx * VOXEL, ny * VOXEL, nz * VOXEL],
    };
    perWorld.set(key, volume);
  }
  return volume;
}

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const smoothstep = (low, high, value) => {
  const t = clamp((value - low) / (high - low), 0, 1);
  return t * t * (3 - 2 * t);
};

/** 三线性采样（等价于查看器的 LinearFilter + ClampToEdge）。写入 out[0]=密度、out[1]=到达顺序，均为 0..1。 */
function sampleVolume(volume, x, y, z, out) {
  const { data, nx, ny, nz, min } = volume;
  const fx = clamp((x - min[0]) / VOXEL - .5, 0, nx - 1);
  const fy = clamp((y - min[1]) / VOXEL - .5, 0, ny - 1);
  const fz = clamp((z - min[2]) / VOXEL - .5, 0, nz - 1);
  const x0 = Math.min(nx - 2, Math.floor(fx)), y0 = Math.min(ny - 2, Math.floor(fy)), z0 = Math.min(nz - 2, Math.floor(fz));
  const tx = fx - x0, ty = fy - y0, tz = fz - z0;
  let r = 0, g = 0;
  for (let dz = 0; dz < 2; dz++) {
    for (let dy = 0; dy < 2; dy++) {
      for (let dx = 0; dx < 2; dx++) {
        const weight = (dx ? tx : 1 - tx) * (dy ? ty : 1 - ty) * (dz ? tz : 1 - tz);
        if (!weight) continue;
        const id = (x0 + dx + nx * (y0 + dy + ny * (z0 + dz))) * 2;
        r += data[id] * weight;
        g += data[id + 1] * weight;
      }
    }
  }
  out[0] = r / 255;
  out[1] = g / 255;
}

/** 着色器 density() 去掉 HE 洞与子弹通道、噪声 n 取常数后的版本。 */
function shapeDensity(raw, arrival, grow, fade, n) {
  let d = raw;
  if (d < 0.01) return 0;
  d *= 1 - smoothstep(grow - 0.12, grow, arrival);
  const erosion = 0.35 + 0.6 * fade + (1 - d) * 0.5;
  d *= smoothstep(erosion - 0.35, erosion + 0.15, n + d * 0.6);
  d *= 0.3 + 0.95 * n;
  d *= 1 - fade * 0.85;
  return d;
}

/** SmokeSystem.update 的生长 / 淡出口径。 */
export function smokeTiming(startTick, endTick, tick, tickRate) {
  const age = (tick - startTick) / tickRate;
  const remaining = (endTick - tick) / tickRate;
  return {
    age, remaining,
    grow: Math.min(1.15, Math.max(0, age / BLOOM_SECONDS) ** .6 * 1.15),
    fade: clamp(1 - remaining / DISSIPATE_SECONDS, 0, 1),
  };
}

const scratch = [0, 0];

/**
 * 沿一条视线积累一颗烟的透射率。只积分到 limit（首个场景表面的距离）为止，墙后的烟不计入。
 * 步长与查看器相同；起点抖动用固定的半步代替着色器里的随机 hash。
 */
function marchSmoke(volume, timing, eye, dir, limit, n) {
  let enter = 0, leave = Infinity;
  for (let axis = 0; axis < 3; axis++) {
    const low = volume.min[axis], high = low + volume.size[axis];
    if (Math.abs(dir[axis]) < 1e-12) {
      if (eye[axis] < low || eye[axis] > high) return 1;
      continue;
    }
    let a = (low - eye[axis]) / dir[axis], b = (high - eye[axis]) / dir[axis];
    if (a > b) [a, b] = [b, a];
    enter = Math.max(enter, a);
    leave = Math.min(leave, b);
  }
  leave = Math.min(leave, limit);
  if (!(leave > enter)) return 1;
  const step = Math.max(MIN_STEP, (leave - enter) / MAX_STEPS);
  let t = enter + step * .5;
  let transmittance = 1;
  for (let i = 0; i < MAX_STEPS && t < leave; i++, t += step) {
    sampleVolume(volume, eye[0] + dir[0] * t, eye[1] + dir[1] * t, eye[2] + dir[2] * t, scratch);
    const d = shapeDensity(scratch[0], scratch[1], timing.grow, timing.fade, n);
    if (d > 0.002) {
      transmittance *= Math.exp(-d * EXTINCTION * step);
      if (transmittance < 0.01) break;
    }
  }
  return transmittance;
}

// ---- 噪声场与期望透射率 -------------------------------------------------------------------------

// 与 smoke.mjs 着色器的 hash / noise / fbm 一致；measureNoise 与期望透射率共用。
const fract = value => value - Math.floor(value);
const noiseMix = (a, b, t) => a + (b - a) * t;
const noiseHash = (x, y, z) => {
  x = fract(x * 0.3183099 + 0.1) * 17; y = fract(y * 0.3183099 + 0.1) * 17; z = fract(z * 0.3183099 + 0.1) * 17;
  return fract(x * y * z * (x + y + z));
};
const valueNoise = (x, y, z) => {
  const ix = Math.floor(x), iy = Math.floor(y), iz = Math.floor(z);
  let fx = x - ix, fy = y - iy, fz = z - iz;
  fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy); fz = fz * fz * (3 - 2 * fz);
  return noiseMix(
    noiseMix(
      noiseMix(noiseHash(ix, iy, iz), noiseHash(ix + 1, iy, iz), fx),
      noiseMix(noiseHash(ix, iy + 1, iz), noiseHash(ix + 1, iy + 1, iz), fx), fy),
    noiseMix(
      noiseMix(noiseHash(ix, iy, iz + 1), noiseHash(ix + 1, iy, iz + 1), fx),
      noiseMix(noiseHash(ix, iy + 1, iz + 1), noiseHash(ix + 1, iy + 1, iz + 1), fx), fy), fz);
};
const fbmField = (x, y, z) => {
  let value = 0, amplitude = 0.55;
  for (let i = 0; i < 3; i++) {
    value += amplitude * valueNoise(x, y, z);
    x = x * 2.07 + 11.3; y = y * 2.07 + 7.1; z = z * 2.07 + 3.7;
    amplitude *= 0.45;
  }
  return value;
};
/** smoke.mjs density() 里的 n = fbm(p·0.018 + (0,0,−uTime·0.05)) + 0.5·fbm(p·0.05 + uTime·0.04)。 */
const shaderNoiseAt = (x, y, z, time) =>
  fbmField(x * 0.018, y * 0.018, z * 0.018 - time * 0.05)
  + 0.5 * fbmField(x * 0.05 + time * 0.04, y * 0.05 + time * 0.04, z * 0.05 + time * 0.04);

// 抽样域与 measureNoise 相同：x,y ~ U(−3000,3000)，z ~ U(0,600)，time ~ U(0,600)。
// 偏移量同样用 measureNoise 的 LCG（固定种子），一次生成、所有场景共用。
function noiseExpectationOffsets(count, seed) {
  let state = seed >>> 0;
  const random = () => ((state = (state * 1664525 + 1013904223) >>> 0) / 4294967296);
  const offsets = new Float64Array(count * 4);
  for (let k = 0; k < count; k++) {
    offsets[k * 4] = (random() - .5) * 6000;
    offsets[k * 4 + 1] = (random() - .5) * 6000;
    offsets[k * 4 + 2] = random() * 600;
    offsets[k * 4 + 3] = random() * 600;
  }
  return offsets;
}
const NOISE_EXPECTATION_OFFSETS = noiseExpectationOffsets(NOISE_EXPECTATION_SAMPLES, NOISE_EXPECTATION_SEED);

/**
 * 中心视线的“噪声平均下的期望透射率”E[T] 的确定性估计。
 *
 * 对每个固定种子的 (Δx,Δy,Δz,uTime) 噪声场样本，沿与 marchSmoke 相同的步长积分同一个密度公式，
 * 得到 T_k；返回均值、均值标准误（样本标准差 / √samples）和 T_k 数组。
 * 与 measureNoise 一样，把噪声场看作在抽样域内平移/相位后的平稳随机场；同一条视线的相邻采样点
 * 共享同一个场（有相关性），不是独立抽样。早停（T<0.01）与中心透射率的数值约定一致，
 * 所以这是“引擎报出的 T”的期望，不是无截断 Beer–Lambert 积分的严格期望。
 * 视线不穿过烟盒时返回 null（T 恒为 1）。
 */
function marchSmokeExpectation(volume, timing, eye, dir, limit) {
  let enter = 0, leave = Infinity;
  for (let axis = 0; axis < 3; axis++) {
    const low = volume.min[axis], high = low + volume.size[axis];
    if (Math.abs(dir[axis]) < 1e-12) {
      if (eye[axis] < low || eye[axis] > high) return null;
      continue;
    }
    let a = (low - eye[axis]) / dir[axis], b = (high - eye[axis]) / dir[axis];
    if (a > b) [a, b] = [b, a];
    enter = Math.max(enter, a);
    leave = Math.min(leave, b);
  }
  leave = Math.min(leave, limit);
  if (!(leave > enter)) return null;
  const step = Math.max(MIN_STEP, (leave - enter) / MAX_STEPS);
  const points = [];
  const sample = [0, 0];
  for (let i = 0, t = enter + step * .5; i < MAX_STEPS && t < leave; i++, t += step) {
    const x = eye[0] + dir[0] * t, y = eye[1] + dir[1] * t, z = eye[2] + dir[2] * t;
    sampleVolume(volume, x, y, z, sample);
    points.push([x, y, z, sample[0], sample[1]]);
  }
  if (!points.length) return null;

  const count = NOISE_EXPECTATION_SAMPLES;
  const samples = new Float64Array(count);
  const offsets = NOISE_EXPECTATION_OFFSETS;
  let sum = 0, sumSquares = 0;
  for (let k = 0; k < count; k++) {
    const ox = offsets[k * 4], oy = offsets[k * 4 + 1], oz = offsets[k * 4 + 2], ot = offsets[k * 4 + 3];
    let transmittance = 1;
    for (let i = 0; i < points.length; i++) {
      const point = points[i];
      const n = shaderNoiseAt(point[0] + ox, point[1] + oy, point[2] + oz, ot);
      const d = shapeDensity(point[3], point[4], timing.grow, timing.fade, n);
      if (d > 0.002) {
        transmittance *= Math.exp(-d * EXTINCTION * step);
        if (transmittance < 0.01) break;
      }
    }
    samples[k] = transmittance;
    sum += transmittance;
    sumSquares += transmittance * transmittance;
  }
  const expectation = sum / count;
  const variance = Math.max(0, (sumSquares - count * expectation * expectation) / (count - 1));
  return { expectation, standardError: Math.sqrt(variance / count), samples };
}

// ---- 相机 ---------------------------------------------------------------------------------------

const finite = (...values) => values.every(value => typeof value === 'number' && Number.isFinite(value));
const unknown = (reason, detail) => ({ status: 'unknown', reason, detail });
const round = (value, digits = 4) => value === null || !Number.isFinite(value) ? value : Number(value.toFixed(digits));

/**
 * 录像帧里的一行 → sampleView 用的姿态。行格式见 parse-demo.py：
 * [slot, team, hp, x, y, z, yaw(度), pitch(度), duck(0..1), ...]。阵亡者的行是全 0，alive 为 false。
 */
export function poseFromFrameRow(row) {
  if (!Array.isArray(row) || row.length < 9) return { alive: null, eye: null, yaw: null, pitch: null };
  const alive = row[2] > 0;
  return {
    slot: row[0], alive,
    eye: alive ? { x: row[3], y: row[4], z: row[5], duck: row[8] } : null,
    yaw: alive ? row[6] : null, pitch: alive ? row[7] : null,
  };
}

function cameraBasis(yawDeg, pitchDeg) {
  const yaw = yawDeg * Math.PI / 180;
  const pitch = clamp(pitchDeg * Math.PI / 180, -PITCH_LIMIT, PITCH_LIMIT);
  // scene.mjs: forward = (cos yaw·cos pitch, sin yaw·cos pitch, −sin pitch)，pitch 为正是低头。
  const forward = [Math.cos(yaw) * Math.cos(pitch), Math.sin(yaw) * Math.cos(pitch), -Math.sin(pitch)];
  const right = [Math.sin(yaw), -Math.cos(yaw), 0];
  const up = [
    right[1] * forward[2] - right[2] * forward[1],
    right[2] * forward[0] - right[0] * forward[2],
    right[0] * forward[1] - right[1] * forward[0],
  ];
  return { forward, right, up };
}

const CENTER_LEVELS = [
  ['clear', '中心方向基本不受烟雾影响'],
  ['thin', '中心方向有薄烟'],
  ['affected', '中心方向受影响'],
  ['blocked', '中心方向被烟雾遮住'],
];
const centerLevel = (t, thresholds) => t >= 0.9 ? 0 : t >= thresholds.affected ? 1 : t >= thresholds.blocked ? 2 : 3;
const PERIPHERY_LEVELS = [
  ['none', '周边视野未受影响'],
  ['small', '周边小部分方向受影响'],
  ['partial', '周边仍有部分视野'],
  ['most', '周边大部分方向受影响'],
  ['all', '周边几乎全部方向受影响'],
];
const peripheryLevel = fraction => fraction === 0 ? 0 : fraction < .34 ? 1 : fraction < .67 ? 2 : fraction < .95 ? 3 : 4;

/**
 * 估算某一 tick 本人画面受烟雾影响的程度。
 *
 * 入参（只读这些字段，其余忽略；不接受对手坐标）：
 *   world      CollisionWorld，缺失时返回 unknown
 *   eye        { x, y, z, duck }：z 是脚底坐标，眼高 = z + 64 − 18×duck
 *   yaw,pitch  角度制（录像帧原值）。yaw 逆时针为正，0° 朝 +X；pitch 为正是低头
 *   alive      false 时返回 unknown（阵亡后的镜头不是本人视角）
 *   smokes     [{ id?, center:{x,y,z}, startTick, endTick|null, endMeasured }]
 *   tick, tickRate
 *   fov        垂直视场（度），默认 73.74（查看器第一人称未开镜）
 *   aspect     宽高比，默认 16:9（查看器取窗口比例，离线没有窗口）
 *   grid       { cols, rows } 采样网格，默认 15×9；取奇数时正中一条就是相机中心视线
 *   thresholds { affected, blocked } 透射率阈值，默认 0.5 / 0.1
 */
export function sampleView({
  world, eye, yaw, pitch, alive, smokes = [], tick, tickRate = 64,
  fov = DEFAULT_VERTICAL_FOV, aspect = DEFAULT_ASPECT, grid = DEFAULT_GRID, thresholds = DEFAULT_THRESHOLDS,
} = {}) {
  if (!world) return unknown('no_map_mesh', '缺少地图碰撞网格，无法核实场景遮挡');
  if (alive === false) return unknown('player_dead', '该选手此刻已阵亡，没有本人视角');
  if (!eye || !finite(eye.x, eye.y, eye.z) || !finite(yaw, pitch)) return unknown('no_pose', '缺少位置或朝向');
  if (!finite(tick, tickRate) || tickRate <= 0) return unknown('no_tick', '缺少 tick 或 tickRate');
  const duck = finite(eye.duck) ? clamp(eye.duck, 0, 1) : 0;
  const cols = Math.max(1, Math.floor(grid?.cols ?? DEFAULT_GRID.cols));
  const rows = Math.max(1, Math.floor(grid?.rows ?? DEFAULT_GRID.rows));
  const limits = { affected: thresholds?.affected ?? DEFAULT_THRESHOLDS.affected, blocked: thresholds?.blocked ?? DEFAULT_THRESHOLDS.blocked };

  const origin = [eye.x, eye.y, eye.z + 64 - 18 * duck];
  const { forward, right, up } = cameraBasis(yaw, pitch);
  const tanV = Math.tan(fov * Math.PI / 360);
  const tanH = tanV * aspect;

  // 1. 采样方向。第 0 条固定是相机中心视线，其余按屏幕空间均匀网格取格心，并带该格的立体角权重。
  const centerIndex = cols % 2 && rows % 2 ? ((rows - 1) / 2) * cols + (cols - 1) / 2 : -1;
  const rays = [{ dir: forward, center: true, solidAngle: 0 }];
  let centerCellSolidAngle = 0, minCellSolidAngle = Infinity, maxCellSolidAngle = 0;
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      const u0 = (2 * col / cols - 1) * tanH, u1 = (2 * (col + 1) / cols - 1) * tanH;
      const v1 = (1 - 2 * row / rows) * tanV, v0 = (1 - 2 * (row + 1) / rows) * tanV;
      const solidAngle = solidAngleOfTangentRect(u0, u1, v0, v1);
      if (solidAngle > 0) {
        minCellSolidAngle = Math.min(minCellSolidAngle, solidAngle);
        maxCellSolidAngle = Math.max(maxCellSolidAngle, solidAngle);
      }
      if (row * cols + col === centerIndex) {
        centerCellSolidAngle = solidAngle;
        continue;
      }
      const u = (u0 + u1) / 2;
      const v = (v0 + v1) / 2;
      const dir = [0, 1, 2].map(axis => forward[axis] + right[axis] * u + up[axis] * v);
      const length = Math.hypot(...dir);
      rays.push({ dir: dir.map(value => value / length), center: false, solidAngle });
    }
  }
  const peripherySolidAngle = rays.reduce((sum, ray) => sum + (ray.center ? 0 : ray.solidAngle), 0);
  const totalSolidAngle = 4 * Math.atan(tanH * tanV / Math.sqrt(1 + tanH * tanH + tanV * tanV));

  // 2. 每条视线先打到首个场景表面，后面的积分都截断在这里。
  const from = new Vector3(...origin);
  const direction = new Vector3();
  for (const ray of rays) {
    ray.surface = world.raycast(from, direction.set(...ray.dir), 8192);
    ray.combined = 1;
  }

  // 3. 逐颗烟分层。
  const periphery = rays.length - 1;
  // 各层中心透射率在同一组噪声场样本下的 T_k，用于合并时的 E[Π T_j]。
  let expectationSamples = null;
  const layers = smokes.map((smoke, index) => {
    const base = { index, id: smoke?.id ?? null };
    const center = smoke?.center;
    if (!center || !finite(center.x, center.y, center.z) || !finite(smoke.startTick)) {
      return { ...base, status: 'unknown', reason: 'bad_smoke', detail: '烟雾缺少落点或起始 tick' };
    }
    const measured = finite(smoke.endTick) && smoke.endMeasured === true;
    const endTick = finite(smoke.endTick) ? smoke.endTick : smoke.startTick + Math.round(SMOKE_FALLBACK_SECONDS * tickRate);
    const endKind = measured ? 'measured' : 'fallback_estimate';
    const endKindLabel = measured ? '实测结束' : `${SMOKE_FALLBACK_SECONDS} 秒回退估计`;
    const exists = smoke.startTick <= tick && tick < endTick;
    if (!exists) {
      return {
        ...base, status: 'ok', exists: false, phase: tick < smoke.startTick ? 'not_started' : 'ended',
        phaseLabel: tick < smoke.startTick ? '尚未爆开' : '已结束', endKind, endKindLabel,
        inFov: null, beforeSurface: null, centerTransmittance: null, affectedFraction: null,
        solidAngleAffectedFraction: null, solidAngleBlockedFraction: null,
        centerTransmittanceExpectation: null, centerTransmittanceExpectationStandardError: null,
      };
    }
    const timing = smokeTiming(smoke.startTick, endTick, tick, tickRate);
    const phase = timing.remaining <= DISSIPATE_SECONDS ? 'dissipating' : timing.age < BLOOM_SECONDS ? 'blooming' : 'stable';
    const phaseLabel = { dissipating: '临近消散', blooming: '扩散中', stable: '稳定' }[phase];
    const volume = smokeVolume(world, center);

    // 3a. 烟体是否在视锥方向内、是否在场景表面之前：逐体素看，不依赖采样网格的疏密。
    let bodyVoxels = 0, fovVoxels = 0, checked = 0, visible = 0;
    const candidates = [];
    for (let z = 0; z < volume.nz; z++) {
      for (let y = 0; y < volume.ny; y++) {
        for (let x = 0; x < volume.nx; x++) {
          const id = (x + volume.nx * (y + volume.ny * z)) * 2;
          if (shapeDensity(volume.data[id] / 255, volume.data[id + 1] / 255, timing.grow, timing.fade, NOISE_MEAN) <= 0.002) continue;
          bodyVoxels++;
          const dx = volume.min[0] + (x + .5) * VOXEL - origin[0];
          const dy = volume.min[1] + (y + .5) * VOXEL - origin[1];
          const dz = volume.min[2] + (z + .5) * VOXEL - origin[2];
          const depth = dx * forward[0] + dy * forward[1] + dz * forward[2];
          const distance = Math.hypot(dx, dy, dz);
          // 眼睛就在这个体素里：算在视野内。
          const inside = distance < VOXEL;
          if (!inside) {
            if (depth <= 0) continue;
            if (Math.abs(dx * right[0] + dy * right[1] + dz * right[2]) > depth * tanH) continue;
            if (Math.abs(dx * up[0] + dy * up[1] + dz * up[2]) > depth * tanV) continue;
          }
          fovVoxels++;
          candidates.push([dx, dy, dz, distance]);
        }
      }
    }
    // 视线检查最多做约 600 次，均匀抽样。
    const stride = Math.max(1, Math.ceil(candidates.length / 600));
    for (let i = 0; i < candidates.length; i += stride) {
      const [dx, dy, dz, distance] = candidates[i];
      checked++;
      if (distance < VOXEL || world.raycast(from, direction.set(dx, dy, dz), distance) >= distance) visible++;
    }

    // 3b. 沿每条采样视线积累这颗烟的透射率。
    let affected = 0, blocked = 0, weightedAffected = 0, weightedBlocked = 0, touched = 0, centerT = 1;
    for (const ray of rays) {
      const t = marchSmoke(volume, timing, origin, ray.dir, ray.surface, NOISE_MEAN);
      ray.combined *= t;
      if (ray.center) centerT = t;
      else {
        if (t < limits.affected) { affected++; weightedAffected += ray.solidAngle; }
        if (t < limits.blocked) { blocked++; weightedBlocked += ray.solidAngle; }
      }
      if (t < 0.999) touched++;
    }
    const centerRay = rays[0];
    // 中心视线的噪声平均期望：与中心透射率同一个 march（同样的步长与 T<0.01 早停），
    // 只是 n 走噪声场样本而不是常数 NOISE_MEAN。逐层输出，并按同一个 k 相乘后合并。
    const centerExpectation = marchSmokeExpectation(volume, timing, origin, centerRay.dir, centerRay.surface);
    if (centerExpectation) {
      if (!expectationSamples) expectationSamples = centerExpectation.samples.slice();
      else for (let i = 0; i < expectationSamples.length; i++) expectationSamples[i] *= centerExpectation.samples[i];
    }
    return {
      ...base, status: 'ok', exists: true,
      inFov: fovVoxels > 0,
      beforeSurface: visible > 0 || touched > 0,
      centerTransmittance: round(centerT),
      // 噪声取 p90 / p10 时的中心透射率，只是粗略包络，不是置信区间。
      centerTransmittanceRange: [
        round(marchSmoke(volume, timing, origin, centerRay.dir, centerRay.surface, NOISE_P90)),
        round(marchSmoke(volume, timing, origin, centerRay.dir, centerRay.surface, NOISE_P10)),
      ],
      // E[T]：噪声场平均下的期望（固定种子），不是游戏真实值、不是置信区间。
      centerTransmittanceExpectation: centerExpectation ? round(centerExpectation.expectation) : 1,
      centerTransmittanceExpectationStandardError: centerExpectation ? round(centerExpectation.standardError, 5) : 0,
      affectedFraction: round(periphery ? affected / periphery : 0),
      blockedFraction: round(periphery ? blocked / periphery : 0),
      solidAngleAffectedFraction: round(peripherySolidAngle ? weightedAffected / peripherySolidAngle : 0),
      solidAngleBlockedFraction: round(peripherySolidAngle ? weightedBlocked / peripherySolidAngle : 0),
      fractionNote: 'affectedFraction / blockedFraction 是周边采样视线中透射率低于阈值的计数占比；' +
        'solidAngleAffectedFraction / solidAngleBlockedFraction 是同一判定按各格针孔立体角加权的占比，' +
        '分母为周边格立体角之和（不含中心格）。两者都不是看见对手的概率',
      phase, phaseLabel, endKind, endKindLabel,
      ageSeconds: round(timing.age, 3), remainingSeconds: round(timing.remaining, 3),
      detail: {
        filledVoxels: volume.count, bodyVoxels, fovVoxels,
        sightChecked: checked, sightVisible: visible, raysTouched: touched,
      },
    };
  });

  // 4. 合并：各颗烟的透射率相乘（与查看器的预乘 alpha 叠加等价）。
  const centerT = rays[0].combined;
  let affected = 0, blocked = 0, weightedAffected = 0, weightedBlocked = 0;
  for (let i = 1; i < rays.length; i++) {
    if (rays[i].combined < limits.affected) { affected++; weightedAffected += rays[i].solidAngle; }
    if (rays[i].combined < limits.blocked) { blocked++; weightedBlocked += rays[i].solidAngle; }
  }
  const affectedFraction = periphery ? affected / periphery : 0;
  const center = CENTER_LEVELS[centerLevel(centerT, limits)];
  const side = PERIPHERY_LEVELS[peripheryLevel(affectedFraction)];
  let centerExpectation = 1, centerExpectationStandardError = 0;
  if (expectationSamples) {
    centerExpectation = expectationSamples.reduce((total, value) => total + value, 0) / expectationSamples.length;
    let squared = 0;
    for (const value of expectationSamples) squared += (value - centerExpectation) ** 2;
    centerExpectationStandardError = Math.sqrt(squared / (expectationSamples.length - 1) / expectationSamples.length);
  }
  return {
    status: 'ok',
    tick,
    smokes: layers,
    combined: {
      center: {
        level: center[0], label: center[1], transmittance: round(centerT),
        transmittanceExpectation: round(centerExpectation),
        transmittanceExpectationStandardError: round(centerExpectationStandardError, 5),
        surfaceDistance: Number.isFinite(rays[0].surface) ? round(rays[0].surface, 1) : null,
      },
      periphery: {
        level: side[0], label: side[1], affectedFraction: round(affectedFraction),
        blockedFraction: round(periphery ? blocked / periphery : 0),
        solidAngleAffectedFraction: round(peripherySolidAngle ? weightedAffected / peripherySolidAngle : 0),
        solidAngleBlockedFraction: round(peripherySolidAngle ? weightedBlocked / peripherySolidAngle : 0),
        solidAngleSteradians: round(peripherySolidAngle, 6),
        samples: periphery,
      },
      summary: `${center[1]}，${side[1]}`,
    },
    meta: {
      estimate: true,
      estimateNote: '估算：centerTransmittance 的噪声项取常数平均值；centerTransmittanceExpectation 是固定种子噪声场平均下的期望（不是游戏真实值）；均未计 HE 炸洞与子弹通道，场景遮挡用碰撞网格而非渲染网格；不是逐像素还原',
      angleUnit: '度（录像帧原值；查看器内部转成弧度）',
      yawConvention: 'yaw 0° 朝 +X，逆时针为正',
      pitchConvention: 'pitch 为正是低头，夹取到 ±1.553 弧度',
      eyeHeight: 'z + 64 − 18×duck',
      eye: origin.map(value => round(value, 2)), duck,
      fovVerticalDeg: round(fov, 2),
      fovHorizontalDeg: round(2 * Math.atan(tanH) * 180 / Math.PI, 2),
      aspect: round(aspect, 4),
      fovSource: fov === DEFAULT_VERTICAL_FOV ? '查看器第一人称未开镜：verticalFov(90)' : '调用方指定',
      aspectSource: aspect === DEFAULT_ASPECT ? '离线默认 16:9（查看器取窗口实际比例）' : '调用方指定',
      grid: { cols, rows }, samples: rays.length, centerSample: '第 0 条为相机中心视线，其余为屏幕空间均匀网格格心',
      sampling: {
        model: '理想针孔相机：焦距归一为 1，无镜头畸变，方向 = normalize(forward + u·right + v·up)',
        solidAngleElement: 'dΩ = du dv / (1 + u² + v²)^(3/2)',
        cellWeight: 'F(x,y)=atan2(xy, sqrt(1+x²+y²))；Ω_cell = F(u1,v1) − F(u0,v1) − F(u1,v0) + F(u0,v0)（闭式积分）',
        weightedFraction: 'Σᵢ wᵢ·[Tᵢ<threshold] / Σᵢ wᵢ，i 只取周边射线；wᵢ 是所在格的精确立体角，分母不含中心格',
        directionRule: '格心方向；奇数×奇数的中心格由第 0 条中心视线单独代表，整格不计入周边',
        corrects: '旧 fraction 把每格按屏幕面积等权；加权口径按每格实际张开的立体角计，抵消针孔相机 cos³θ 的边缘压缩',
        notCorrected: '不是真实视觉，也不是看见对手的概率：仍是几何 + 烟模型、噪声取均值、每格只用格心判定、中心射线独立；未做感知校准，不声称更准',
        totalFovSolidAngleSteradians: round(totalSolidAngle, 6),
        peripherySolidAngleSteradians: round(peripherySolidAngle, 6),
        centerCellSolidAngleSteradians: round(centerCellSolidAngle, 6),
        minCellSolidAngleSteradians: round(minCellSolidAngle, 6),
        maxCellSolidAngleSteradians: round(maxCellSolidAngle, 6),
        maxOverMinCellWeight: minCellSolidAngle > 0 ? round(maxCellSolidAngle / minCellSolidAngle, 3) : null,
        assumptions: [
          'fov 是垂直全视场、aspect = 宽/高；整个屏幕矩形映射到切平面矩形，离线默认 16:9',
          '每格透射率阈值判定用格心射线代表整格（格内指示函数取常数），不解析格内边界',
          '只对“受影响/被遮方向占比”加权；中心透射率、射线方向、透射率积分与 level 分档均不变',
        ],
      },
      thresholds: limits,
      noise: {
        treatment: 'centerTransmittance 用常数平均值；centerTransmittanceExpectation 用固定种子噪声场抽样',
        mean: NOISE_MEAN, p10: NOISE_P10, p90: NOISE_P90,
        expectation: {
          fields: 'centerTransmittanceExpectation（逐颗烟）/ combined.center.transmittanceExpectation',
          definition: 'E[T]：噪声场 n(p,uTime) 的期望；不是游戏真实值，不是置信区间',
          estimator: '固定种子 LCG 采样噪声场的空间平移与时间相位，沿同一条 march（含 T<0.01 提前终止）求均值',
          samples: NOISE_EXPECTATION_SAMPLES,
          seed: NOISE_EXPECTATION_SEED,
          domain: '与 measureNoise 相同：x,y∈[−3000,3000]（宽 6000），z∈[0,600]，uTime∈[0,600]',
          standardError: '*StandardError 是样本标准差/√samples，只表示固定噪声场抽样带来的数值误差，不含模型误差',
          assumptions: '噪声场在抽样域内平稳；未知的 uTime 当作随机相位；同一条视线各采样点共享同一个场（相关，不独立）；不含 HE 洞 / 子弹通道',
          note: '对噪声求期望，不是某个 tick 或 uTime 下的游戏真实值；centerTransmittance 仍是旧的平均值代入口径',
        },
      },
      march: { extinction: EXTINCTION, maxSteps: MAX_STEPS, minStep: MIN_STEP, jitter: '固定半步' },
      aliveAssumed: alive === undefined,
      futureNote: 'phase / remainingSeconds / endKind 用到了烟的结束 tick，属于答后复盘信息，不能写进暂停题面',
    },
  };
}

// ---- 受闪 ---------------------------------------------------------------------------------------

/** 接受 { tick, playerId, duration } 或录像里的 [tick, victim, duration, attacker]。 */
function normaliseBlind(event) {
  if (Array.isArray(event)) return { tick: event[0], playerId: event[1], duration: event[2] };
  return { tick: event?.tick, playerId: event?.playerId ?? event?.victim, duration: event?.duration ?? event?.blind_seconds };
}

function blindIntervals(events, playerId, tickRate) {
  const result = [];
  for (const raw of events) {
    const event = normaliseBlind(raw);
    if (event.playerId !== playerId || !finite(event.tick, event.duration) || event.duration <= 0) continue;
    // 左闭右开：start ≤ t < start + ceil(tickRate × blind_seconds)
    result.push({ startTick: event.tick, endTick: event.tick + Math.ceil(tickRate * event.duration), recordedSeconds: event.duration });
  }
  return result;
}

const NO_RECORD = Object.freeze({ status: 'no_record', label: '无可用记录', detail: '没有受闪事件数据，不能当作没有被闪' });

/**
 * 某名选手在 tick 时的本人受闪状态。
 * events 为 null / undefined 表示这份数据没有受闪记录来源 → “无可用记录”；空数组表示有来源但没有事件。
 * 重叠的记录取最大值，不相加。三个量分开给：
 *   recordedSeconds  事件里写的时长（记录事实）
 *   remainingSeconds 按记录推算的剩余秒数（分析口径，不等于选手真正看不见的时长）
 *   whiteIntensity   replay.mjs 口径的白屏强度 max(clamp(剩余秒 / 2.5, 0, 1))
 */
export function blindAt(events, playerId, tick, tickRate = 64) {
  if (!Array.isArray(events) || playerId === undefined || playerId === null) return { ...NO_RECORD };
  if (!finite(tick, tickRate)) return { status: 'unknown', reason: 'no_tick', label: '缺少 tick' };
  let best = null;
  const active = [];
  for (const interval of blindIntervals(events, playerId, tickRate)) {
    if (!(interval.startTick <= tick && tick < interval.endTick)) continue;
    const remaining = interval.recordedSeconds - (tick - interval.startTick) / tickRate;
    const entry = {
      ...interval, remainingSeconds: round(remaining, 3),
      whiteIntensity: round(clamp(remaining / FLASH_FULL_WHITE_SECONDS, 0, 1)),
      sameTick: interval.startTick === tick,
    };
    active.push(entry);
    if (!best || remaining > best.remainingSeconds) best = entry;
  }
  if (!best) {
    return { status: 'ok', active: false, label: '此刻不在受闪记录区间内', overlapCount: 0, recordedSeconds: null, remainingSeconds: 0, whiteIntensity: 0, intervals: [] };
  }
  return {
    status: 'ok', active: true,
    label: best.sameTick ? '受闪记录与此 tick 同时发生' : '处于受闪记录区间内',
    overlapCount: active.length,
    overlapRule: '重叠取最大值，不相加',
    startTick: best.startTick, endTick: best.endTick,
    recordedSeconds: best.recordedSeconds,
    remainingSeconds: best.remainingSeconds,
    remainingTicks: Math.max(...active.map(entry => entry.endTick)) - tick,
    whiteIntensity: best.whiteIntensity,
    // 同 tick 出现的效果不能解释成此前动作的原因。
    sameTick: active.some(entry => entry.sameTick),
    intervals: active,
    note: '记录区间是分析口径，不等于选手实际完全看不见的时长',
  };
}

/** 受闪记录是否在此前 withinSeconds 秒内刚结束（此刻已不在任何区间内）。 */
export function recentlyEnded(events, playerId, tick, tickRate = 64, withinSeconds = 1) {
  if (!Array.isArray(events) || playerId === undefined || playerId === null) return { ...NO_RECORD };
  if (!finite(tick, tickRate)) return { status: 'unknown', reason: 'no_tick', label: '缺少 tick' };
  const intervals = blindIntervals(events, playerId, tickRate);
  if (intervals.some(interval => interval.startTick <= tick && tick < interval.endTick)) {
    return { status: 'ok', recentlyEnded: false, stillActive: true, withinSeconds };
  }
  let latest = null;
  for (const interval of intervals) {
    if (interval.endTick <= tick && (!latest || interval.endTick > latest.endTick)) latest = interval;
  }
  const ticksAgo = latest ? tick - latest.endTick : null;
  const recent = latest !== null && ticksAgo < withinSeconds * tickRate;
  return {
    status: 'ok', recentlyEnded: recent, stillActive: false, withinSeconds,
    endedTick: recent ? latest.endTick : null,
    ticksAgo: recent ? ticksAgo : null,
    secondsAgo: recent ? round(ticksAgo / tickRate, 3) : null,
    recordedSeconds: recent ? latest.recordedSeconds : null,
  };
}

// ---- 噪声统计（复核 NOISE_* 常数用） ------------------------------------------------------------

/** 用 JS 复刻着色器的 hash / noise / fbm，返回 n = fbm(a) + 0.5·fbm(b) 的均值与分位数。 */
export function measureNoise(samples = 200000, seed = 12345) {
  let state = seed >>> 0;
  const random = () => ((state = (state * 1664525 + 1013904223) >>> 0) / 4294967296);
  const values = new Float64Array(samples);
  let sum = 0;
  for (let i = 0; i < samples; i++) {
    const x = (random() - .5) * 6000, y = (random() - .5) * 6000, z = random() * 600, time = random() * 600;
    values[i] = shaderNoiseAt(x, y, z, time);
    sum += values[i];
  }
  values.sort();
  return { mean: sum / samples, p10: values[Math.floor(samples * .1)], p90: values[Math.floor(samples * .9)] };
}
