# Syte × awpy：把职业 demo 喂给 Syte-80M

目标：在某个决策瞬间，把职业选手当时能知道的信息喂给开源模型
[Syte-80M](https://huggingface.co/frisson-labs/Syte-80M)（Frisson Labs，MIT），
拿到它预测的走位 / 瞄准 / 按键 / 买枪 / 敌人位置判断，
在 RoundMind 里和职业选手的实际选择、用户的选择三方对比。

## 路线

```
.dem ──awpy──▶ 每 tick 玩家状态 ──诚实视角──▶ Syte 输入 ──模型──▶ 预测动作
```

- awpy 负责解析 demo（位置、视角、血量、武器、道具）和静态地图视线判定
  （`VisibilityChecker`）、导航网格（`NavMesh`）。
- 诚实视角（honest view）按 Syte 原文规则在 `syte_awpy_encoder.py` 里实现：
  眼睛到敌人头/胸的视线被墙和烟挡住就不算看见；队友盯住敌人满 24 tick
  才给粗雷达位置；敌人消失后只记最后位置 10 秒；敌人血量/护甲永不暴露；
  脚步只给方向和距离。烟/闪遮挡由 RoundMind 现有 POV 引擎叠加。
- 模型输入契约（公开文档）：251 tick 上下文（64 Hz 约 3.9 秒），
  `self_num` 197 维、`other_num` 9×44、`game_num` 20 维，
  输出 16 tick 动作计划和 buy/belief 等辅助判断。

## 当前状态

- [x] 诚实视角状态机（可见 / 雷达延迟 / 最后位置记忆）+ 单元测试
- [x] awpy 解析入口（列名需按本地 awpy 版本核对）
- [ ] 特征归一化、地点/武器 ID 表、脚步与道具轨道编码：
      对模型仓库 `syte_native.py` 的常量表逐项对齐
- [ ] 验证：拿一场职业 demo（如 NAVI vs FURIA 的 Inferno/Dust2），
      比较模型预测动作与职业选手实际动作，对得上才算通
- [ ] 接入 RoundMind 报告：决策点三方对比（你 / 职业选手 / Syte）

## 注意

- 模型只用于离线分析和私人服务器研究，不用于官方匹配、VAC 服务器或 FACEIT
  （模型卡明确限制）。
- 特征拼法对不齐时模型输出是乱的；验证通过前不要把预测当结论展示。
- 模型权重不进本仓库，运行时从 Hugging Face 拉取。
