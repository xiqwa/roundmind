import pathlib
# 1) API 测试
p = pathlib.Path('tests/test_report_integration.py')
s = p.read_text(encoding='utf-8')
s = s.rstrip() + '''

def test_insight_route_is_wired_and_validates_input(temp_cache):
    write_cache(temp_cache, sample_match())
    client = TestClient(analysis_web.app, base_url='http://localhost')

    # 缺少参数 -> 422，说明路由已挂载
    assert client.get(f'/api/analysis/{DIGEST}/insight').status_code == 422
    # 未知玩家或没有回放缓存 -> 404，不得 500
    for query in ('round_number=1&tick=1500&player=nobody',
                  'round_number=9&tick=1500&player=x'):
        response = client.get(f'/api/analysis/{DIGEST}/insight?{query}')
        assert response.status_code in (404,), response.text
'''
p.write_text(s, encoding='utf-8')
print('insight route test appended')

# 2) README
r = pathlib.Path('README.md')
t = r.read_text(encoding='utf-8')
anchor = "**排序与成文。**"
add = """**接口与界面。** `GET /api/analysis/{id}/insight?round_number=&tick=&player=` 返回上面的完整结构。意识回放页（`/awareness?match=`）右侧已经接了这块：选中一个击杀时刻，会显示「教练视角 · 阵亡前 2 秒」——故事、排序后的推断（带影响分与替代解释）、一句追问、以及明确列出的未知项，并标出分析的 tick 和雷达当前 tick，避免两边数字对不上。

"""
assert t.count(anchor) == 1
t = t.replace(anchor, add + anchor)
r.write_text(t, encoding='utf-8')
print('README updated')
