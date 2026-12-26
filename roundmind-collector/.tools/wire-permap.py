import pathlib

# 1) API 用按图基线
p = pathlib.Path('collector/analysis_web.py')
s = p.read_text(encoding='utf-8')
old = "    metrics = moment_metrics(match, frames)\n    result = similarity(metrics)"
new = "    metrics = moment_metrics(match, frames)\n    result = similarity(metrics, map_name=match.get('map'))"
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('route uses per-map baseline')

# 2) 评分脚本按图
q = pathlib.Path('.tools/score-profile.py')
t = q.read_text(encoding='utf-8')
t = t.replace("        result = profile.similarity(metrics)",
              "        result = profile.similarity(metrics, map_name=match.get('map'))")
t = t.replace("        print(f\"\\n=== {label}（{result['moments']} 个时刻）===\")",
              "        print(f\"\\n=== {label}（{match.get('map')} · {result['moments']} 个时刻）===\")")
q.write_text(t, encoding='utf-8')
print('score script uses per-map baseline')
