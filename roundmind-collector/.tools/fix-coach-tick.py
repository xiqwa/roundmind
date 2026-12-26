import pathlib
p = pathlib.Path('collector/awareness.html')
s = p.read_text(encoding='utf-8')
old = """    const round = cur.kill.round;
    const at = Math.round(tick);"""
new = """    const round = cur.kill.round;
    // 教练看的是决策时刻：取阵亡前 2 秒，而不是倒下之后。
    const live = ROUND ? (ROUND.live_tick || 0) : 0;
    const at = Math.max(live, cur.kill.tick - 128);"""
assert s.count(old) == 1
s = s.replace(old, new)
# 标题写明分析的时刻
s = s.replace("""    box.innerHTML = '<h3>教练视角</h3>'
        + `<p class="story">`""", """    box.innerHTML = '<h3>教练视角 · 阵亡前 2 秒</h3>'
        + `<p class="story">`""")
s = s.replace("""box.innerHTML = '<h3>教练视角</h3><p class="hint">这一刻没有可用的分析：'""",
              """box.innerHTML = '<h3>教练视角</h3><p class="hint">这一刻没有可用的分析：'""")
p.write_text(s, encoding='utf-8')
print('panel now analyses 2s before the death')
