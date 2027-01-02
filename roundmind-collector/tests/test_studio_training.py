"""Offline studio adapters: event-time observations, uncertainty, first-fire linkage."""
from studio_training import _first_fire, _fire_rows, _signals, _source_events


def gun(t=100, position=(100,0,0), speed=75):
    return dict(id=t, round=1, tick=t, actor_id='enemy', side='CT',
                weapon='ak47', speed=speed, position=list(position))


def match(*shots):
    return dict(rounds=[dict(number=1, players={'ear':'T','enemy':'CT'})],
                shots=list(shots), damage=[], utility=[])


def listener(t,x=0,yaw=0,alive=True):
    return [t,[['ear','T',alive,x,0,0,yaw]]]


def cues(m,*frames):
    return _signals(m,[dict(round=1,frames=frames)])[1]['ear']['cues']


def test_sound_uses_listener_at_event_not_future_position():
    m=match(gun())
    prior=cues(m,listener(95))
    assert prior and prior[0][:3]==[100,'gun',0]
    assert prior==cues(m,listener(95),listener(101,x=5000,yaw=90))
    assert not cues(m,listener(92,x=5000),listener(101))
    assert not cues(m,listener(91))  # stale sample
    assert not cues(m,listener(100,alive=False))
    assert not cues(m,listener(101))


def test_silent_inaudible_and_friendly_do_not_create_cues():
    m=match(gun(position=(3000,0,0)))
    m['shots'].append({**gun(), 'side':'T'})
    m['shots'].append({**gun(), 'weapon':'knife'})
    assert cues(m,listener(100))==[]


def test_observer_projection_never_exposes_source_cell_or_exact_range():
    # Across the 650u boundary, two sources still have the same coarse
    # bearing and loudness. A truth-cell pass-through would change the bytes.
    a = cues(match(gun(position=(630, 0, 0))), listener(100))
    b = cues(match(gun(position=(700, 0, 0))), listener(100))
    assert a == b == [[100, 'gun', 0, 68, 0, None, 'gunshot']]
    assert cues(match(gun(position=(0, 700, 0))), listener(100))[0][2] == 6


def test_bounce_evidence_never_backdated():
    m=match()
    m['trajectories']={'tracks':[dict(round=1,side='CT',samples=[
        [97,0,0,0],[98,15,0,0],[99,15,20,0]])]}
    m['utility']=[dict(round=1,tick=102,side='CT',action='throw',position=[12,0,0])]
    assert sorted((s[4],s[1]) for s in _source_events(m))==[('bounce',99),('throw',102)]


def test_first_shot_gaps_threshold_and_missing_speed():
    rows=list(_first_fire(match(gun(),gun(115),gun(131,speed=None),gun(147,speed=75.01))))
    assert [(s['t'],s['low']) for s in rows]==[(100,True),(131,None),(147,False)]


def test_ambiguous_and_opponent_damage_never_double_counted():
    m=match(gun())
    m['damage']=[{**gun(),'hp':26,'armor':0,'hitgroup':'chest','enemy':True,'victim_id':'ear'}]
    assert list(_first_fire(m))[0]['hits']==[['ear','chest',26,'exact']]
    m['shots'].append({**gun(),'id':2})
    assert not list(_first_fire(m))


def test_every_weapon_event_is_kept_but_only_unique_same_tick_damage_counts():
    m=match(gun(),gun(110),gun(126))
    m['damage']=[{**gun(110),'hp':17,'armor':0,'hitgroup':'chest','enemy':True,'victim_id':'ear'}]
    seq=list(_fire_rows(m))
    assert [initial for initial,_ in seq]==[True,False,True]
    assert seq[1][1]['hits']==[['ear','chest',17,'exact']]
    m['shots'].append({**gun(110),'id':2})
    assert len(list(_fire_rows(m)))==4
    assert all(not x['hits'] for _,x in _fire_rows(m))


def test_missing_speed_stays_unknown_even_if_later_fire_has_valid_velocity():
    seq=list(_fire_rows(match(gun(100,speed=float('nan')),gun(110,speed=0))))
    assert seq[0][1]['v'] is None and seq[0][1]['low'] is None
    assert seq[1][1]['v']==0 and seq[1][1]['low'] is True
