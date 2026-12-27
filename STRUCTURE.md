# RoundMind 代码结构（按手稿七大块分类）

## 枪法 gunplay
collector/aim.py、combat.py、m1_micro.py、m1_trade.py、weapon_names.py

## 意识 awareness
awareness.py、awareness_template.html、collector/player_awareness.py、insight.py、death_review.py、narrative.py、pov.py、RoundMind-Inferno/（POV 引擎）

## 信息 info
collector/m2_info.py、vision.py、radar.py、position.py、maps_pool.py

## 道具 utility
collector/utility.py、effects.py

## 经济 economy
collector/economy.py

## 团队 team
collector/coordination.py、tactics.py、tactic_patterns.py、tactic_book.py、m3_tactics.py

## 个人表现 profile
collector/profile.py、professional.py、pro_baselines.json

## 基础设施 infra
collector/demo.py、replay.py、import_manifest.py、analysis_web.py、app.py、desktop.py、browser.py、viewer_bridge.py、build_info.py、client/、tools/、deploy/、examples/

## 整理计划
1. 先分类（本文档），再逐分类移动模块并同步改 import 与测试，一次一个分类。
2. 删除候选（archive/、demos/ 大文件、promo/、外接AI/）逐项确认后再删，不直接动手。
3. 理论口径见 THEORY.md，推断方法与文献见 REFERENCES.md。
