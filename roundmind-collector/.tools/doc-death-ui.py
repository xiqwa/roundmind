import pathlib
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
old = "`GET /api/analysis/{id}/deaths?round_number=` 返回该回合全部阵亡的回看。"
new = """`GET /api/analysis/{id}/deaths?round_number=` 返回该回合全部阵亡的回看。

意识回放页（`/awareness?match=`）右侧已经接了这块：选中任意一次击杀，教练视角下方会显示「这一枪怎么死的」——一句人话叙述加六个维度，几何不可靠的那条用橙色标出。实测渲染（m0NESY 在 Inferno 第 1 回合）：

> 第 45.7 秒，m0NESY 被 KSCERATO 用 glock 爆头击杀。他当时正对着凶手（偏 1.5°），这是一次正面对枪。交火距离 392 单位。五秒内没有人替他反杀凶手。
>
> 距离 392 单位 ｜ 朝向 正对着凶手（偏 1.5°）｜ 血量 100
> 支援 761 单位 · 有队友但不在身边 ｜ 补枪 五秒内没有人替他反杀凶手
> 视线（橙色）几何估计显示视线受阻，但子弹确实命中，这条估计不可靠"""
assert doc.count(old) == 1
doc = doc.replace(old, new)
r.write_text(doc, encoding='utf-8')
print('README updated')
