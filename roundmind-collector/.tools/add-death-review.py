"""Add death-review tests, the API route, and documentation."""
import pathlib

root = pathlib.Path(__file__).resolve().parents[1]

(root / 'tests' / 'test_death_review.py').write_text('''"""Tests for the death review."""
from collector import death_review

HZ = 64
LIVE = 1000


def frame(tick, rows):
    return [tick, [[pid, side, alive, x, y, z, yaw, 0.0, hp, 'ak47', 0.0]
                   for pid, side, alive, x, y, z, yaw, hp in rows]]


def match(kills=()):
    return {'players': [{'id': 'v1', 'name': 'Victim'}, {'id': 'k1', 'name': 'Killer'},
                        {'id': 'm1', 'name': 'Mate'}],
            'kills': list(kills), 'rounds': [{'number': 1, 'live_tick': LIVE}],
            'map': 'de_inferno', 'header': {}}


def kill(**kwargs):
    base = {'round': 1, 'tick': LIVE + 1000, 'victim_id': 'v1', 'actor_id': 'k1',
            'weapon': 'ak47', 'headshot': True, 'enemy': True, 'side': 'CT', 'victim_side': 'T'}
    base.update(kwargs)
    return base


def test_review_lists_core_factors():
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 180.0, 100),
                                 ('k1', 'CT', True, 800, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    names = [factor['factor'] for factor in review['factors']]
    assert '距离' in names and '朝向' in names and '支援' in names and '补枪' in names
    assert review['story'].startswith('第 15.6 秒')
    assert 'Victim' in review['story'] and 'Killer' in review['story']


def test_facing_away_is_described_as_back_turned():
    # 玩家朝 -X（yaw 180），凶手在 +X：夹角 180
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 180.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    assert '背对凶手' in review['story']


def test_trade_is_detected():
    kills = [kill(), kill(tick=LIVE + 1000 + 2 * HZ, victim_id='k1', actor_id='m1',
                          side='T', victim_side='CT')]
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 600, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match(kills), {'round': 1, 'live_tick': LIVE,
                                                      'frames': frames}, kills[0])
    traded = next(f for f in review['factors'] if f['factor'] == '补枪')
    assert '反杀凶手' in traded['value']
    assert '打成了' in review['story']


def test_missing_trade_is_stated():
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 600, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    traded = next(f for f in review['factors'] if f['factor'] == '补枪')
    assert '没有人替他反杀' in traded['value']


def test_contradictory_line_of_sight_is_marked_unreliable(monkeypatch):
    monkeypatch.setattr(death_review, '_line_of_sight', lambda *a, **k: 'blocked')
    frames = [frame(LIVE + 900, [('v1', 'T', True, 0, 0, 0, 0.0, 100),
                                 ('k1', 'CT', True, 500, 0, 0, 0.0, 100),
                                 ('m1', 'T', True, 3000, 0, 0, 0.0, 100)])]
    review = death_review.review_death(match([kill()]), {'round': 1, 'live_tick': LIVE,
                                                         'frames': frames}, kill())
    los = next((f for f in review['factors'] if f['factor'] == '视线'), None)
    assert los is not None
    assert los['kind'] == 'geometry-unreliable'
    assert '不可靠' in los['value']
''', encoding='utf-8')
print('tests written')

# --- API -------------------------------------------------------------------
p = root / 'collector' / 'analysis_web.py'
s = p.read_text(encoding='utf-8')
anchor = "@app.get('/api/analysis/{digest}/narrative')"
route = '''@app.get('/api/analysis/{digest}/deaths')
def death_reviews(digest: str, round_number: int = Query(..., ge=1)):
    """Causal review of every death in one round."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    names = {p['id']: p['name'] for p in match.get('players', ())}
    from .death_review import review_death
    reviews = [review_death(match, replay, kill, names=names)
               for kill in match.get('kills', ())
               if kill.get('round') == round_number and kill.get('enemy')]
    reviews.sort(key=lambda item: item['tick'])
    return {'round': round_number, 'deaths': reviews}


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, route)
p.write_text(s, encoding='utf-8')
print('route added')

# --- README ----------------------------------------------------------------
r = root / 'README.md'
doc = r.read_text(encoding='utf-8')
anchor2 = '### 个人意识画像'
section = '''### 死亡回看

教练复盘时最先问的不是"死了几次"，而是"这一枪怎么死的"。`collector/death_review.py` 对每次阵亡给出四个维度的记录事实 + 一句人话，位置取**中弹前 0.25 秒**（中弹那一帧本人坐标已为空）。

实测输出：

> 第 70.5 秒，NiKo 被 molodoy 用 glock 爆头击杀。他当时正对着凶手（偏 3.1°），这是一次正面对枪。交火距离 701 单位。最近的队友在 2306 单位外，这一枪没人能替他挡。五秒内没有人替他反杀凶手。
>
> · 距离 701 单位 ｜ · 朝向 正对着凶手（偏 3.1°）｜ · 血量 95
> · 支援 2306 单位 · 孤立（无队友在 1200 内）｜ · 补枪 五秒内没有人替他反杀凶手

**一个必须处理的矛盾**：几何视线判断有时会说"视线被挡"，但人被子弹打死说明线一定是通的。这种情况不再当成事实输出，而是明确标注「几何估计显示视线受阻，但子弹确实命中，这条估计不可靠（可能是网格版本或采样问题）」。

`GET /api/analysis/{id}/deaths?round_number=` 返回该回合全部阵亡的回看。

'''
assert doc.count(anchor2) == 1
doc = doc.replace(anchor2, section + anchor2)
r.write_text(doc, encoding='utf-8')
print('README updated')
