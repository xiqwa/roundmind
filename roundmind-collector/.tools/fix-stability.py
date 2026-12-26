import pathlib
p = pathlib.Path('.tools/stability-check.py')
s = p.read_text(encoding='utf-8')
s = s.replace("""    print('每个维度的"比赛间波动" vs "职业/普通差距"\\n')
    for map_name, items in sorted(by_map.items()):
        print(f'=== {map_name}（{len(items)} 场职业）===')
        ords = [o for o in ordinary if o['map'] == map_name]
        for key in KEYS:
            values = [item['metrics'][key] for item in items]
            spread = max(values) - min(values)
            avg = mean(values)
            line = f'  {key:<22} 职业均值 {avg:8.1f}  比赛间极差 {spread:7.1f}'
            if ords:
                oavg = mean(o['metrics'][key] for o in ords)
                gap = abs(avg - oavg)
                flag = '⚠ 波动≥差距' if spread >= gap else '  可分辨'
                line += f'  与普通差 {gap:7.1f}  {flag}'
            print(line)
        print()""",
"""    print('每个维度的"比赛间波动" vs "职业/普通差距"\\n')
    for map_name, items in sorted(by_map.items()):
        ords = [o for o in ordinary if o['map'] == map_name]
        print(f'=== {map_name}（{len(items)} 场职业）===')
        for key in KEYS:
            values = [item['metrics'][key] for item in items]
            avg = mean(values)
            line = f'  {key:<22} 职业均值 {avg:8.1f}'
            if len(values) >= 2:
                spread = max(values) - min(values)
                line += f'  比赛间极差 {spread:7.1f}'
                if ords:
                    gap = abs(avg - mean(o['metrics'][key] for o in ords))
                    line += f'  与普通差 {gap:7.1f}  ' + ('⚠ 波动≥差距' if spread >= gap else '  可分辨')
            else:
                line += '  单场，波动无法评估'
                if ords:
                    line += f'  与普通差 {abs(avg - mean(o["metrics"][key] for o in ords)):7.1f}'
            print(line)
        print()

    print('=== 跨地图差异（说明为什么必须按图分基线）===')
    for key in KEYS:
        vals = [mean(item['metrics'][key] for item in items) for items in by_map.values()]
        print(f'  {key:<22} 最低 {min(vals):7.1f}  最高 {max(vals):7.1f}  跨度 {max(vals)-min(vals):7.1f}')""")
p.write_text(s, encoding='utf-8')
print('stability script updated')
