"""Fix the duplicated wording and document the ranking/framing layer."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

# --- wording ---------------------------------------------------------------
p = root / 'collector' / 'insight.py'
s = p.read_text(encoding='utf-8')
old = """                reads.append({'claim': '盯着的那条线被挡住了，这一刻他拿不到那边的情报',"""
new = """                reads.append({'claim': '他正在看的方向被截断了，这一刻拿不到那边的情报',"""
assert s.count(old) == 1
s = s.replace(old, new)
s = s.replace("    ('盯着的那条线', '问题出在他盯的那条线：'),",
              "    ('正在看的方向', '视线的问题在于：'),")
p.write_text(s, encoding='utf-8')
print('insight.py: duplicated wording fixed')

# --- README ----------------------------------------------------------------
r = root / 'README.md'
t = r.read_text(encoding='utf-8')
anchor = "局限：几何用的是本机网格版本，和录像补丁不一致时 README 上方已经说明；烟按模型估算；**几何可见不等于画面里真的出现**，所以措辞一律用\"按几何判断\"。"
addition = """

**排序与成文。** 每条推断带一个 0–100 的 `impact`（按"会不会改变这一次的判断"打分，不是按好不好算）。高影响的是受闪、孤立、人数劣势、视野里真有敌人；"身边有烟"这类属于背景。返回里：

- `focus`：影响最高的 3 条，`other` 是其余
- `story`：两三句话的人话叙述，不同处境用不同起句（"先看队友在哪：……" / "画面里有人了：……" / "血量决定了他还能做什么：……"），不是同一段模板
- `question`：一句追问，把判断交回选手，不给"应该怎么做"

比上一版"平铺 8 条观察"的差别是实测出来的：最初"被挡住"这一条占了 55% 的时刻，因为地图上随便一堵墙都满足。收紧成"距离 ≤900 且正在看那个方向"之后，分布变成视野内有敌人 16.7%、孤立 15.0%、人数劣势 6.7%、血量 5.0%，才算真的在区分时刻。"""
assert t.count(anchor) == 1
t = t.replace(anchor, anchor + addition)
r.write_text(t, encoding='utf-8')
print('README: ranking/framing documented')
