import pathlib
p = pathlib.Path('collector/death_review.py')
s = p.read_text(encoding='utf-8')

# 1) 措辞：爆头 击杀 -> 爆头击杀
s = s.replace("""    head = f"第 {seconds} 秒，{name} 被 {killer_name} 用 {weapon}{' 爆头' if headshot else ''} 击杀。\"""",
              """    head = f"第 {seconds} 秒，{name} 被 {killer_name} 用 {weapon}{' 爆头' if headshot else ''}击杀。\"""")

# 2) 视线与结果矛盾时，不硬报"被挡"
old = """        if los is not None:
            label = {'clear': '交火瞬间视线是通的', 'blocked': '交火瞬间视线被挡（几何判断）',
                     'mixed': '交火瞬间视线部分被挡'}.get(los, los)
            factors.append({'factor': '视线', 'value': label, 'kind': 'geometry'})"""
new = """        if los is not None:
            if los == 'clear':
                factors.append({'factor': '视线', 'value': '交火瞬间视线是通的', 'kind': 'geometry'})
            else:
                # 人已经被打死，说明子弹是通的；此时几何说"被挡"多半是网格版本或采样高度的问题，
                # 把它当成不可靠的估计如实标注，而不是给出与结果矛盾的结论。
                factors.append({
                    'factor': '视线',
                    'value': '几何估计显示视线受阻，但子弹确实命中，这条估计不可靠（可能是网格版本或采样问题）',
                    'kind': 'geometry-unreliable'})"""
assert s.count(old) == 1
s = s.replace(old, new)
p.write_text(s, encoding='utf-8')
print('death review: contradictory LOS no longer reported as fact')
