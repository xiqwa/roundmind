"""Add narrative tests, the narrative API route, and documentation."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

# --- tests -----------------------------------------------------------------
(root / 'tests' / 'test_narrative.py').write_text('''"""Tests for the round narrative."""
from collector import narrative

HZ = 64
LIVE = 1000


def frames(entries_per_tick):
    """entries_per_tick: list of (tick, [(pid, side, alive)])"""
    out = []
    for tick, rows in entries_per_tick:
        out.append([tick, [[pid, side, alive, 0.0, 0.0, 0.0, 0.0, 0.0, 100, 'ak47', 0.0]
                           for pid, side, alive in rows]])
    return out


def match(kills=(), c4=()):
    return {'rounds': [{'number': 1, 'live_tick': LIVE, 'end_tick': 9000,
                        'winner_side': 'T', 'end_reason': 'bomb_exploded'}],
            'players': [{'id': 't1', 'name': 'T1'}, {'id': 'c1', 'name': 'C1'}],
            'kills': list(kills), 'c4': list(c4)}


def test_first_blood_uses_player_names():
    f = frames([
        (LIVE, [('t1', 'T', True), ('c1', 'CT', True)]),
        (LIVE + 2000, [('t1', 'T', True), ('c1', 'CT', False)]),
    ])
    kills = [{'round': 1, 'tick': LIVE + 1200, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'headshot': True, 'enemy': True}]
    result = narrative.analyze_round(match(kills), 1, f)
    point = result['turning_points'][0]
    assert point['title'] == '首杀'
    assert 'T1' in point['evidence'] and 'C1' in point['evidence']
    assert 'AK47' in point['evidence'] or 'ak47' in point['evidence']


def test_story_connects_events_with_time_gaps():
    f = frames([
        (LIVE, [('t1', 'T', True), ('c1', 'CT', True)]),
        (LIVE + 3000, [('t1', 'T', True), ('c1', 'CT', False)]),
    ])
    kills = [{'round': 1, 'tick': LIVE + 600, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'enemy': True}]
    c4 = [{'action': 'bomb_planted', 'round': 1, 'tick': LIVE + 2400}]
    result = narrative.analyze_round(match(kills, c4), 1, f)
    story = result['story']
    assert '首杀' in story and '下包' in story
    assert '又过了' in story or '紧接着' in story


def test_plant_site_comes_from_the_tactic_report():
    f = frames([(LIVE, [('t1', 'T', True), ('c1', 'CT', True)])])
    c4 = [{'action': 'bomb_planted', 'round': 1, 'tick': LIVE + 1500}]
    tactics_round = {'plant': {'site': 'B'}, 'opening_label': '默认展开', 'phases': []}
    result = narrative.analyze_round(match(c4=c4), 1, f, tactics_round=tactics_round)
    assert any('站位 B' in point['evidence'] for point in result['turning_points'])


def test_empty_round_says_so_instead_of_inventing():
    result = narrative.analyze_round(match(), 1, [])
    assert result['turning_points'] == []
    assert '没有记录到明显的转折点' in result['story']


def test_narrative_is_deterministic():
    kills = [{'round': 1, 'tick': LIVE + 600, 'actor_id': 't1', 'victim_id': 'c1',
              'weapon': 'ak47', 'enemy': True}]
    f = frames([(LIVE, [('t1', 'T', True), ('c1', 'CT', True)])])
    first = narrative.analyze_round(match(kills), 1, f)
    second = narrative.analyze_round(match(kills), 1, f)
    assert first == second
''', encoding='utf-8')
print('tests written')

# --- API route -------------------------------------------------------------
p = root / 'collector' / 'analysis_web.py'
s = p.read_text(encoding='utf-8')
anchor = "@app.get('/api/analysis/{digest}/profile')"
route = '''@app.get('/api/analysis/{digest}/narrative')
def round_narrative(digest: str, round_number: int = Query(..., ge=1)):
    """The round as a coach would summarise it: phases, turning points, story."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    tactics_report = match.get('tactics') or {}
    tactics_round = next((r for r in tactics_report.get('rounds', ()) if r.get('number') == round_number), None)
    round_info = next(r for r in match['rounds'] if r['number'] == round_number)
    from . import economy as economy_module
    from .narrative import analyze_round
    try:
        economy = economy_module.round_economy(match, round_info)
    except Exception:
        economy = {}
    return analyze_round(match, round_number, replay.get('frames') or [],
                         tactics_round=tactics_round, economy=economy)


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, route)
p.write_text(s, encoding='utf-8')
print('narrative route added')

# --- README ----------------------------------------------------------------
r = root / 'README.md'
doc = r.read_text(encoding='utf-8')
anchor2 = '### 职业相似度评分'
section = '''### 回合叙事（把碎片讲成一段话）

`collector/narrative.py` 把一个回合写成教练会讲的那段话：开局、转折点、以及一句"回看时先看哪里"。转折点只认记录到的事件——首杀、人数优势易手、下包、战术库里的执行/转点、第一次进入残局，每条都带 tick。

实测输出（FURIA vs Falcons Inferno 第 5 回合）：

> 第 5 回合，T 方满装开局，打法为默认展开。第 81.0 秒，首杀——NiKo 用 m4a1 击杀 molodoy。紧接着，集中执行——4 人集中在 B 点、在 82.0 秒进场（路线 香蕉道）。又过了 12 秒，下包——安放 C4，站位 B。
>
> → 回看时先看第 93.9 秒的下包，它决定了后面还剩多少可用的人和空间。
> → 第 81.0 秒到 82.0 秒之间只隔 1.0 秒，两件事要一起看。

句子之间用时间差连接（"紧接着" / "又过了 N 秒"），不是流水账。`GET /api/analysis/{id}/narrative?round_number=` 直接返回。

'''
assert doc.count(anchor2) == 1
doc = doc.replace(anchor2, section + anchor2)
r.write_text(doc, encoding='utf-8')
print('README updated')
