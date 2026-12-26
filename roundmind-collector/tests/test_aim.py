import pytest

pytest.importorskip('demoparser2')

from collector.aim import aim_report


def shot(event_id, tick, weapon='ak47', round_number=1):
    return dict(id=event_id, tick=tick, round=round_number, actor_id='a', side='T',
                weapon=weapon, position=[0, 0, 0], speed=80)


def hit(event_id, tick, actor='a', victim='b', weapon='ak47', round_number=1):
    side = 'CT' if actor == 'b' else 'T'
    return dict(id=event_id, tick=tick, round=round_number, actor_id=actor, victim_id=victim,
                side=side, victim_side='T' if side == 'CT' else 'CT', enemy=True, weapon=weapon,
                position=[0, 0, 0], victim_position=[3, 4, 12], hp=25, armor=10, hitgroup='chest')


def test_first_shot_speed_bands_combine_with_association_and_pagination():
    speeds = [0, 9.9, 10, 99.9, 100, None]
    match = {
        'rounds': [{'number': 1}], 'kills': [],
        'shots': [{**shot(i, 100 + 20 * i), 'speed': speed} for i, speed in enumerate(speeds, 1)],
        'damage': [hit(1, 140), hit(2, 200)],
    }
    report = aim_report(match, player='a', shot_speed='under_10', shot_status='unlinked')
    assert report['first_shot_total'] == 1
    assert report['first_shots'][0]['shot']['speed'] == 0
    assert [(row['band'], row['shots'], row['linked_shots']) for row in report['first_shot_speed']] == [
        ('under_10', 2, 1), ('10_to_99', 2, 0), ('100_plus', 1, 1), ('unknown', 1, 0),
    ]
    page = aim_report(match, shot_speed='10_to_99', shot_offset=1, shot_limit=1)
    assert page['first_shot_total'] == 2 and page['first_shots'][0]['shot']['speed'] == 99.9


def test_shot_pairing_counts_unique_shots_and_preserves_raw_alias_evidence():
    match = {
        'rounds': [{'number': 1}], 'kills': [],
        'shots': [shot(1, 100, 'm4a1_silencer'), shot(2, 115, 'm4a1_silencer'),
                  shot(3, 132, 'm4a1_silencer'), shot(4, 132, 'm4a1'),
                  shot(5, 148, 'm4a1_silencer')],
        'damage': [hit(1, 100, weapon='m4a1'), hit(2, 100, victim='c', weapon='m4a1'),
                   hit(3, 132, weapon='m4a1'), hit(4, 151, weapon='m4a1')],
    }
    report = aim_report(match)
    total = report['weapons'][0]
    assert (total['shots'], total['linked_shots'], total['damage_events'], total['linked_damage']) == (5, 1, 4, 2)
    assert (total['alias_damage'], total['ambiguous_damage'], total['unlinked_damage']) == (2, 1, 1)
    row, = [row for row in report['weapons'] if row['weapon'] == 'm4a1_silencer']
    assert (row['shots'], row['damage_events'], row['first_shots'], row['first_speed_median']) == (4, 2, 3, 80)
    linked = aim_report(match, weapon='m4a1_silencer', shot_status='linked')['first_shots']
    first, = linked
    assert first['shot']['weapon'] == 'm4a1_silencer'
    assert [event['weapon'] for event in first['damage']] == ['m4a1', 'm4a1']
    assert all(event['association'] == 'alias' for event in first['damage'])
    unlinked = aim_report(match, weapon='m4a1_silencer', shot_status='unlinked', shot_offset=1, shot_limit=1)
    assert unlinked['first_shot_total'] == 2
    assert unlinked['first_shots'][0]['shot']['tick'] == 148


def test_exchanges_split_on_inactivity_and_keep_same_tick_and_third_party_results():
    match = {
        'rounds': [{'number': 1}, {'number': 2}], 'shots': [shot(1, 100)],
        'damage': [hit(1, 100), hit(2, 100, actor='b', victim='a'), hit(3, 293)],
        'kills': [hit(1, 300, actor='c', victim='b', weapon='hegrenade'),
                  hit(2, 900, round_number=2)],
    }
    report = aim_report(match, player='a')
    first, second, third = report['exchanges']
    assert first['start_tick'] == first['end_tick'] == 100
    assert first['roles'][0]['opening'] == 'same_tick'
    assert first['roles'][0]['result'] == 'damage_only'
    assert first['first_hits'][0]['shot']['tick'] == 100
    assert first['distance'] == 13
    assert second['roles'][0]['result'] == 'interrupted'
    assert second['deaths'][0]['actor_id'] == 'c'
    assert third['roles'][0]['result'] == 'won'
    assert third['roles'][0]['opening'] == 'unobserved'
    assert third['first_hits'] == []
    assert report['players'][0]['exchanges'] == 3
    assert aim_report(match, player='b', weapon='ak47', round_number=1)['exchanges'][0]['start_tick'] == 100


def test_weapon_filter_includes_losing_players_observed_fire_only_inside_exchange():
    match = {'rounds': [{'number': 1}], 'damage': [hit(1, 100)], 'kills': [hit(2, 105)],
             'shots': [{**shot(1, 105, 'awp'), 'actor_id': 'b', 'side': 'CT'}]}
    report = aim_report(match, player='b', weapon='awp')
    assert report['exchanges'][0]['roles'][0]['result'] == 'lost'
    match['shots'][0]['tick'] = 99
    assert not aim_report(match, player='b', weapon='awp')['exchanges']
