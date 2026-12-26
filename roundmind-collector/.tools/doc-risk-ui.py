import pathlib
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
old = "`GET /api/analysis/{id}/player-awareness?player=<id>` 返回完整结构，含每类局面的次数、占比、阵亡数、阵亡率和一句可直接用的判语。"
new = """`GET /api/analysis/{id}/player-awareness?player=<id>` 返回单人结构；**省略 `player` 参数则返回全部选手**并按"风险局面里的阵亡率"排序——同一类局面里谁更容易死，才是可操作的差异。

战术识别页右侧选手栏顶部已经接了这块「个人风险画像」，用一次请求拿全员数据，按风险阵亡率置顶排列。实测渲染结果（FURIA vs Falcons Inferno）：

| 选手 | 整体五秒阵亡率 | 队伍 | 最该练的局面 |
|---|---|---|---|
| YEKINDAR | 7.0% | 4.1% | 人数劣势且敌人近 104 次 · **40.4%** 阵亡 |
| FalleN | 5.0% | 4.1% | 同上 181 次 · 19.9% |
| kyousuke | 5.3% | 4.1% | 同上 162 次 · 16.7% |
| karrigan | 4.5% | 4.1% | 同上 123 次 · 15.4% |"""
assert doc.count(old) == 1
doc = doc.replace(old, new)
r.write_text(doc, encoding='utf-8')
print('README updated')
