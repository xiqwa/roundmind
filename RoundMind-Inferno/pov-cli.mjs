#!/usr/bin/env node
// 个人视角影响引擎的命令行入口。供 Python（awareness.py）用 subprocess 调用。
//
// 用法：node pov-cli.mjs < request.json > response.json
// 一次进程处理一整批查询：10MB 的碰撞网格只加载一次，同一落点的烟雾体积只扩散一次。
//
// ── 请求（stdin，UTF-8 JSON）───────────────────────────────────────────────────────────────────
// {
//   "map": "de_inferno",            // 必填。没有碰撞网格的地图 → 每条 view 都是 unknown / no_map_mesh
//   "meshPath": null,               // 可选。自带网格文件路径，覆盖内置映射
//   "tickRate": 64,                 // 可选，默认 64
//   "options": {                    // 可选，对整批生效
//     "fov": 73.74,                 //   垂直视场（度）。默认是查看器第一人称未开镜的值
//     "aspect": 1.7778,             //   宽高比，默认 16:9
//     "grid": { "cols": 15, "rows": 9 },
//     "thresholds": { "affected": 0.5, "blocked": 0.1 },
//     "recentWithinSeconds": 1      //   “刚结束受闪”的回看窗口
//   },
//   "queries": [{
//     "id": "r9-jame-0",            // 可选，原样带回
//     "tick": 83545,                // 必填
//     "eye": { "x": 0, "y": 0, "z": 0 },   // 脚底坐标（录像帧里的 X/Y/Z），眼高由引擎按 z + 64 − 18×duck 计算
//     "yaw": 90.0, "pitch": 2.5,    // 度，录像帧原值。pitch 为正是低头
//     "duck": 0,                    // 0..1，可省略（按 0）
//     "alive": true,                // false → view 为 unknown / player_dead
//     "smokes": [{                  // 此回合的烟。只需传 startTick ≤ tick 的；传了未来的烟也只会得到 exists:false
//       "id": 804, "center": { "x": 0, "y": 0, "z": 0 },
//       "startTick": 4883, "endTick": 6291,   // endTick 可为 null → 按 22 秒回退
//       "endMeasured": true         // true 才算“实测结束”；false / 省略 → “22 秒回退估计”
//     }],
//     "playerId": "Jame",           // 可选。省略时 blindEvents 全部视为本人的记录
//     "blindEvents": [{ "tick": 83358, "playerId": "Jame", "duration": 3.976 }]
//                                   // 也接受录像里的 [tick, victim, duration, attacker]。
//                                   // null / 省略 = 这份数据没有受闪记录来源 → blind.status 为 no_record
//   }]
// }
// 请求里不需要、也不应该放对手坐标。引擎只读上面列出的字段，其余一律忽略。
//
// ── 响应（stdout，单行 JSON）───────────────────────────────────────────────────────────────────
// {
//   "ok": true, "schema": "roundmind.pov-effects/1",
//   "map": "de_inferno", "mapStatus": { "available": true, "reason": null }, "tickRate": 64,
//   "results": [{
//     "id": "r9-jame-0", "tick": 83545,
//     "view":  { "status": "ok", "smokes": [...逐颗烟分层...], "combined": { "center", "periphery", "summary" }, "meta": {...} }
//              或 { "status": "unknown", "reason": "no_map_mesh" | "player_dead" | "no_pose" | "no_tick", "detail": "..." },
//     "blind": { "status": "ok", "active", "recordedSeconds", "remainingSeconds", "whiteIntensity", "sameTick", "overlapCount", ... }
//              或 { "status": "no_record", "label": "无可用记录" },
//     "blindRecentlyEnded": { "status": "ok", "recentlyEnded", "ticksAgo", "secondsAgo", ... } 或 no_record
//   }]
// }
// 出错（JSON 坏了、缺 queries 等）：stdout 输出 { "ok": false, "error": "..." }，退出码 1。
// 字段含义见 pov-effects.mjs 的 sampleView / blindAt / recentlyEnded。

import { sampleView, blindAt, recentlyEnded, worldForMap } from './pov-effects.mjs';

const SELF = '__self__';

export function handle(request) {
  if (!request || typeof request !== 'object' || !Array.isArray(request.queries)) {
    throw new Error('请求必须是对象，并带有 queries 数组');
  }
  const tickRate = request.tickRate ?? 64;
  const options = request.options ?? {};
  const { world, reason } = worldForMap(request.map, request.meshPath ?? undefined);
  const results = request.queries.map(query => {
    const eye = query.eye ? { ...query.eye, duck: query.duck ?? query.eye.duck ?? 0 } : null;
    const view = sampleView({
      world, eye, yaw: query.yaw, pitch: query.pitch, alive: query.alive, smokes: query.smokes ?? [],
      tick: query.tick, tickRate,
      ...(options.fov !== undefined && { fov: options.fov }),
      ...(options.aspect !== undefined && { aspect: options.aspect }),
      ...(options.grid !== undefined && { grid: options.grid }),
      ...(options.thresholds !== undefined && { thresholds: options.thresholds }),
    });
    if (view.status === 'unknown' && view.reason === 'no_map_mesh' && reason) view.detail = reason;
    let events = query.blindEvents;
    let playerId = query.playerId;
    if (Array.isArray(events) && (playerId === undefined || playerId === null)) {
      // 没给 playerId：这批事件全部当作本人的记录。
      playerId = SELF;
      events = events.map(event => Array.isArray(event)
        ? [event[0], SELF, event[2]]
        : { tick: event.tick, playerId: SELF, duration: event.duration ?? event.blind_seconds });
    }
    return {
      id: query.id ?? null, tick: query.tick ?? null, view,
      blind: blindAt(events, playerId, query.tick, tickRate),
      blindRecentlyEnded: recentlyEnded(events, playerId, query.tick, tickRate, options.recentWithinSeconds ?? 1),
    };
  });
  return {
    ok: true, schema: 'roundmind.pov-effects/1', map: request.map ?? null,
    mapStatus: { available: !!world, reason }, tickRate, results,
  };
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  let response;
  try {
    response = handle(JSON.parse(Buffer.concat(chunks).toString('utf8')));
  } catch (error) {
    response = { ok: false, error: String(error?.message ?? error) };
    process.exitCode = 1;
  }
  process.stdout.write(JSON.stringify(response) + '\n');
}

if (process.argv[1] && import.meta.filename === (await import('node:fs')).realpathSync(process.argv[1])) await main();
