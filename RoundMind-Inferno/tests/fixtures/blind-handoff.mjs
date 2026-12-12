// 受闪边界夹具。
//
// 【来源】数值取自交接文档 RoundMind-Fabo-Handoff.md 第五节（9z vs PARIVISION · Inferno，64 tick/s），
// 待真实 Demo 复核。本仓库里没有那份带 effects/blinds 的解析文件，也没有原始 .dem，
// 所以这里只能证明“引擎按文档口径算出文档里的数”，不能证明文档里的数与录像一致。
//
// 每条事件标了 source：
//   handoff  文档直接给出的数
//   derived  文档只给了区间端点或剩余时长，这里反推出一个能复现它的起点 / 时长（不唯一）
// 选手用名字当 id，仅供测试。

export const TICK_RATE = 64;

export const cases = {
  // R9 · 83545：Jame 本回合截至此时没有本人受闪记录；xiELO 在 83358 有约 3.976 秒记录，估计到 83613，尚余约 1.05 秒。
  r9: {
    tick: 83545,
    events: [
      { tick: 83358, playerId: 'xiELO', duration: 3.976, source: 'handoff' },
    ],
    expect: { xiELOEndTick: 83613, xiELORemaining: 1.05 },
  },
  // R14 · 142978：暂停与实体 83 的 6 条受闪记录同 tick。文档只列了其中 4 人的时长，另外 2 条没给，这里不编。
  r14: {
    tick: 142978,
    events: [
      { tick: 142978, playerId: 'xiELO', duration: 3.42, source: 'handoff' },
      { tick: 142978, playerId: 'Jame', duration: 0.98, source: 'handoff' },
      { tick: 142978, playerId: 'zweih', duration: 0.94, source: 'handoff' },
      { tick: 142978, playerId: 'slaxejezzz', duration: 0.79, source: 'handoff' },
    ],
  },
  // R20 · 206659：zweih 同时处于 206528–206736 和 206557–206803 两段记录内。
  // 文档没给时长；3.25 秒 → ceil(64×3.25)=208 tick，3.84 秒 → ceil(64×3.84)=246 tick，正好复现两个端点。
  r20: {
    tick: 206659,
    events: [
      { tick: 206528, playerId: 'zweih', duration: 3.25, source: 'derived' },
      { tick: 206557, playerId: 'zweih', duration: 3.84, source: 'derived' },
    ],
    expect: { intervals: [[206528, 206736], [206557, 206803]] },
  },
  // R3 · 22845：dgt 的区间恰好结束，HUASOPEEK 的区间仍余约 0.59 秒。
  // 文档没给起点；这里让两人同在 22717 被闪：dgt 2.0 秒 → 22717+128=22845 结束；HUASOPEEK 2.59 秒 → 余 0.59 秒。
  r3: {
    tick: 22845,
    events: [
      { tick: 22717, playerId: 'dgt', duration: 2.0, source: 'derived' },
      { tick: 22717, playerId: 'HUASOPEEK', duration: 2.59, source: 'derived' },
    ],
    expect: { huasopeekRemaining: 0.59 },
  },
};
