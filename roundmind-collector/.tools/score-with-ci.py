import pathlib
# 用区间版本演示三份比赛
p = pathlib.Path('.tools/score-profile.py')
s = p.read_text(encoding='utf-8')
old = """        metrics = profile.moment_metrics(match, frames)
        result = profile.similarity(metrics, map_name=match.get('map'))"""
new = """        result = profile.score_interval(match, frames, map_name=match.get('map'))
        result['dimensions'] = profile.similarity(
            profile.aggregate_metrics(profile.per_round_metrics(match, frames)),
            map_name=match.get('map'))['dimensions']"""
assert s.count(old) == 1
s = s.replace(old, new)
s = s.replace("""        print(f"  职业相似度: {result['score']} / 100 — {profile.verdict(result['score'])}")""",
              """        span = ''
        if result.get('low') is not None:
            span = f"（95% 区间 {result['low']}–{result['high']}，{result['rounds']} 回合重采样）"
        print(f"  职业相似度: {result['score']} / 100{span} — {profile.verdict(result['score'])}")""")
p.write_text(s, encoding='utf-8')
print('score script now prints intervals')
