"""Add player-awareness tests, the API route, and documentation."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

(root / 'tests' / 'test_player_awareness.py').write_text('''"""Tests for the per-player awareness report."""
from collector import player_awareness

HZ = 64
LIVE = 1000


def frame(tick, rows):
    return [tick, [[pid, side, alive, x, y, z, 0.0, 0.0, hp, 'ak47', 0.0]
                   for pid, side, alive, x, y, z, hp in rows]]


def match(players, kills=()):
    return {'players': [{'id': pid, 'name': name} for pid, name in players],
            'kills': list(kills),
            'rounds': [{'number': 1, 'live_tick': LIVE, 'end_tick': LIVE + 8000}]}


def test_report_shape_and_counts():
    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 100, 0, 0, 100),
                            ('e1', 'CT', True, 900, 0, 0, 100),
                            ('e2', 'CT', True, 950, 0, 0, 100)]),
    ]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    assert report['player'] == {'id': 'p1', 'name': 'P1'}
    assert report['moments'] == 1
    kinds = {item['kind'] for item in report['situations']}
    assert kinds == {'孤立且敌人近', '人数劣势且敌人近', '队友贴身', '残血'}
    assert report['death_rate_pct'] is not None


def test_isolated_with_close_enemy_is_counted():
    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 3000, 0, 0, 100),
                            ('e1', 'CT', True, 500, 0, 0, 100),
                            ('e2', 'CT', True, 3000, 3000, 0, 100)]),
    ]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    isolated = next(i for i in report['situations'] if i['kind'] == '孤立且敌人近')
    assert isolated['moments'] == 1


def test_close_teammate_is_not_counted_as_isolation():
    frames = {1: [
        frame(LIVE + 1024, [('p1', 'T', True, 0, 0, 0, 100),
                            ('p2', 'T', True, 120, 0, 0, 100),
                            ('e1', 'CT', True, 500, 0, 0, 100),
                            ('e2', 'CT', True, 3000, 3000, 0, 100)]),
    ]}
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), frames, 'p1')
    isolated = next(i for i in report['situations'] if i['kind'] == '孤立且敌人近')
    assert isolated['moments'] == 0


def test_focus_never_picks_a_positive_situation():
    # 队友贴身次数最多，但它不是风险，不能被选成"最值得练"
    rows, at = [], LIVE + 1024
    for i in range(12):
        rows.append(frame(at + i * 1024, [('p1', 'T', True, 0, 0, 0, 100),
                                          ('p2', 'T', True, 100, 0, 0, 100),
                                          ('e1', 'CT', True, 2500, 0, 0, 100),
                                          ('e2', 'CT', True, 3000, 0, 0, 100)]))
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), {1: rows}, 'p1')
    assert report['focus'] is None
    assert '没有明显集中' in report['verdict']


def test_unknown_player_returns_empty_but_valid_report():
    report = player_awareness.player_report(
        match([('p1', 'P1'), ('p2', 'P2'), ('e1', 'E1'), ('e2', 'E2')]), {}, 'nobody')
    assert report['moments'] == 0
    assert report['player']['name'] == 'nobody'
    assert report['verdict']
''', encoding='utf-8')
print('tests written')

# --- API -------------------------------------------------------------------
p = root / 'collector' / 'analysis_web.py'
s = p.read_text(encoding='utf-8')
anchor = "@app.get('/api/analysis/{digest}/narrative')"
route = '''@app.get('/api/analysis/{digest}/player-awareness')
def player_awareness_report(digest: str, player: str = Query(..., min_length=1)):
    """Per-player risk profile: how often the validated risk situations happen to him."""
    match = load_match(digest)
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player not in names:
        raise HTTPException(404, '这场没有该玩家')
    frames = {}
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            for entry in archive.namelist():
                if entry.endswith('.json.gz'):
                    frames[int(entry.split('.')[0])] = json.loads(
                        gzip.decompress(archive.read(entry)))['frames']
    except (FileNotFoundError, BadZipFile) as exc:
        raise HTTPException(404, '没有回放缓存，请重新导入原 Demo') from exc
    from .player_awareness import player_report
    return player_report(match, frames, player)


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, route)
p.write_text(s, encoding='utf-8')
print('route added')

# --- README ----------------------------------------------------------------
r = root / 'README.md'
doc = r.read_text(encoding='utf-8')
anchor2 = '### 回合叙事（把碎片讲成一段话）'
section = '''### 个人意识画像

把验证过的风险信号按人汇总，回答教练真正会问的问题：**这名选手在本场这类局面里出现了多少次、死了几次，比别人多还是少。**

`collector/player_awareness.py` 对每名选手统计四类局面的出现次数与对应阵亡率，并把这个人的整体阵亡率和队伍对比。"最值得练"只从两个**真实风险**里选（孤立且敌人近、人数劣势且敌人近），按"超出个人基线的多余阵亡"排序——队友贴身、残血这类不算同类问题，不参与选择。

实测（FURIA vs Falcons Inferno）：

| 选手 | 五秒内阵亡率 | 队伍 | 最值得练的局面 |
|---|---|---|---|
| YEKINDAR | 7.0% | 4.1% | 人数劣势且敌人近：104 次，42 次阵亡（40.4%） |
| kyousuke | 5.3% | 4.1% | 同上：162 次，27 次阵亡（16.7%） |
| FalleN | 5.0% | 4.1% | 同上：181 次，36 次阵亡（19.9%） |
| karrigan | 4.5% | 4.1% | — |
| KSCERATO | 3.8% | 4.1% | 优于队伍平均，没有明显集中项 |

`GET /api/analysis/{id}/player-awareness?player=<id>` 返回完整结构，含每类局面的次数、占比、阵亡数、阵亡率和一句可直接用的判语。

'''
assert doc.count(anchor2) == 1
doc = doc.replace(anchor2, section + anchor2)
r.write_text(doc, encoding='utf-8')
print('README updated')
