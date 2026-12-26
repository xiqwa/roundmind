import pathlib
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
anchor = '**复合判断。**'
add = '''**复合判断的预测力实测。** 五条复合规则不是拍脑袋加的，用无偏采样（每 2 秒、每名存活玩家，9702 个时刻，基线 3.99% 五秒内阵亡）测过：

| 复合判断 | 命中 | 五秒内阵亡率 | 相对基线 |
|---|---|---|---|
| 刚少一人 + 敌人近 | 525 | 28.95% | **7.26x** |
| 队友刚倒下 + 孤立 | 223 | 8.97% | **2.25x** |
| 刚拿到人头 + 人数占优 | 840 | 7.14% | 1.79x |
| 包已下 + CT | 316 | 5.06% | 1.27x |
| 受闪 + 敌人近 | 0 | — | 本机录像无 `player_blind` 事件，无法验证 |

权重直接按这张表设定：最强那条 55 分，偏弱的"包已下"降到 20。**"受闪"这条没验证过**——这份职业 demo 的 1309 条道具事件只有投掷、爆开、结束，没有致盲记录。规则保留（换一份记录受闪的录像就能验证），但它的置信度确实低于其它四条。

'''
assert doc.count(anchor) == 1
doc = doc.replace(anchor, add + anchor)
r.write_text(doc, encoding='utf-8')
print('README updated,', len(doc.splitlines()), 'lines')
