import pytest

pytest.importorskip('demoparser2')

from collector.coordination import coordination_report
from collector.effects import active_smokes, round_effects, smoke_intersects


def event(event_id, tick, kind, action, actor='a', **extras):
    return dict(id=event_id, tick=tick, round=1, type=kind, action=action, actor_id=actor, side='T',
                position=[0, 0, 0]) | extras


def blind(event_id, tick, actor, seconds, **extras):
    return event(event_id, tick, 'flashbang', 'blind', actor, victim_id='enemy',
                 relationship='enemy', blind_seconds=seconds, **extras)


def hit(event_id, tick, actor, weapon='ak47', hp=10):
    return dict(id=event_id, tick=tick, round=1, actor_id=actor, side='T', victim_id='enemy',
                victim_side='CT', enemy=True, weapon=weapon, hp=hp, armor=0)


def test_effect_windows_keep_unknown_end_and_bound_the_smoke_segment():
    match = {'utility': [event(1, 100, 'smokegrenade', 'start', duration_ticks=50),
                         event(2, 110, 'smokegrenade', 'start'),
                         event(3, 105, 'fire', 'start', duration_ticks=25),
                         blind(4, 110, 'a', 0.11),
                         event(5, 120, 'hegrenade', 'detonate')]}
    recorded = {e['id']: e for e in round_effects(match, 1)}
    assert recorded[2]['time_source'] == 'start_only' and recorded[2]['end_tick'] is None
    assert recorded[4]['end_tick'] == 118  # 7.04 ticks includes tick 117.
    assert recorded[5]['end_tick'] is None
    assert [e['id'] for e in active_smokes(match, 1, 149)] == [1]
    assert active_smokes(match, 1, 150) == []
    assert smoke_intersects((-500, 0, 60), (500, 0, 60), recorded[1])
    assert not smoke_intersects((-500, 0, 60), (-200, 0, 60), recorded[1])
    assert not smoke_intersects((-500, 0, 205), (500, 0, 205), recorded[1])


def test_flash_chains_preserve_two_teammates_and_latest_window():
    match = {'rounds': [{'number': 1}], 'shots': [hit(1, 112, 'b'), hit(2, 116, 'c')],
             'damage': [hit(1, 112, 'b'), hit(2, 116, 'c'), hit(3, 120, 'b', hp=20), hit(4, 174, 'b')],
             'kills': [hit(1, 120, 'b')],
             'utility': [event(1, 20, 'flashbang', 'throw', projectile_id=10, projectile_link='launch_window'),
                         event(2, 90, 'flashbang', 'detonate', projectile_id=10),
                         blind(3, 90, 'a', 0.25, projectile_id=10),
                         blind(4, 110, 'd', 1.0, projectile_id=11)]}
    report = coordination_report(match)
    dual = next(row for row in report['sequences'] if row['kind'] == 'double_flash')
    assert (dual['delta_ticks'], dual['overlap_ticks'], dual['gap_ticks']) == (20, 0, 4)
    follow = next(row for row in report['sequences'] if row['kind'] == 'flash_contact')
    assert follow['actors'] == ['d', 'b', 'c']
    assert follow['followups'] == [
        {'id': 'b', 'delay_ticks': 2, 'hp': 30, 'killed': True},
        {'id': 'c', 'delay_ticks': 6, 'hp': 10, 'killed': False}
    ]
    assert sum(e['role'] == 'followup_shot' for e in follow['evidence']) == 2
    assert coordination_report(match, player='c')['sequences'] == [follow]


def test_area_pairs_require_a_known_overlap_and_unique_he_damage():
    match = {'rounds': [{'number': 1}], 'shots': [], 'kills': [],
             'damage': [hit(1, 205, 'a', 'hegrenade', 25), hit(2, 240, 'b', 'hegrenade', 30),
                        hit(3, 241, 'b', 'hegrenade', 15)],
             'utility': [event(1, 100, 'smokegrenade', 'start', duration_ticks=100),
                         event(2, 135, 'fire', 'start', 'b', duration_ticks=60, position=[0, 100, 0]),
                         event(3, 140, 'fire', 'start', 'c'),
                         event(4, 205, 'hegrenade', 'detonate'),
                         event(5, 240, 'hegrenade', 'detonate', 'b', position=[30, 0, 0])]}
    report = coordination_report(match)
    smoke, he = report['sequences']
    assert smoke['kind'] == 'smoke_fire' and smoke['overlap_ticks'] == 60
    assert smoke['actors'] == ['a', 'b']
    assert he['kind'] == 'double_he' and he['linked_hp'] == 55 and he['shared_targets'] == ['enemy']
    assert report['he_coverage'] == {'damage': 3, 'linked': 2}
