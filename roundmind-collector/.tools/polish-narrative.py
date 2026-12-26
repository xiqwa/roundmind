import pathlib
# 1) 措辞
p = pathlib.Path('collector/narrative.py')
s = p.read_text(encoding='utf-8')
old = """    if points:
        latest = points[-1]
        lessons.append(f"回看时先看第 {_seconds(latest['tick'], live)} 秒的 {latest['title']}，"
                       '它决定了后面还剩多少可用的人和空间。')"""
new = """    if points:
        latest = points[-1]
        if len(points) > 1:
            latest = points[1]
            lessons.append(f"回看时最值得先看第 {_seconds(latest['tick'], live)} 秒的 {latest['title']}，"
                           '它决定了后面还剩多少可用的人和空间。')
        else:
            lessons.append(f"这一回合只有一个转折点：第 {_seconds(latest['tick'], live)} 秒的 {latest['title']}。")"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')

# 2) 文档示例对齐真实输出
r = pathlib.Path('README.md')
doc = r.read_text(encoding='utf-8')
doc = doc.replace(
  '> 第 5 回合，T 方满装开局，打法为默认展开。第 81.0 秒，首杀——NiKo 用 m4a1 击杀 molodoy。紧接着，集中执行——4 人集中在 B 点、在 82.0 秒进场（路线 香蕉道）。又过了 12 秒，下包——安放 C4，站位 B。',
  '> 第 5 回合，T 方满装开局，打法为默认展开。第 81.0 秒，首杀——NiKo 用 m4a1 击杀 molodoy。紧接着，集中执行——4 人集中在 B 点，第 82.0 秒进场，路线 香蕉道。又过了 12 秒，下包——安放 C4，站位 B。')
doc = doc.replace(
  '> → 回看时先看第 93.9 秒的下包，它决定了后面还剩多少可用的人和空间。',
  '> → 回看时最值得先看第 82.0 秒的集中执行，它决定了后面还剩多少可用的人和空间。')
r.write_text(doc, encoding='utf-8')
print('wording + docs aligned')
