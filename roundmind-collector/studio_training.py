"""Compact offline evidence for the studio. No files or network calls.

M1 describes the recorded match. M2 materializes per-listener observations at
event time, independently of the outcome.
"""
from __future__ import annotations

import gzip
import io
import json
import math
from bisect import bisect_right
from collections import defaultdict
from zipfile import ZipFile

from collector.aim import FIRST_SHOT_GAP, _enemy_gun_damage, _first_shots, aim_report, link_gun_damage
from collector.demo import GUNS
from collector.effects import flash_end, valid_point, volume_end, round_effects
from collector.m1_micro import STOP_SPEED_LIMITS, m1_report, weapon_class
from collector.m1_trade import trade_quality_report
from collector.m2_info import (
    ACOUSTIC_RADIUS, BELIEF_HALF_LIFE, DEFAULT_HALF_LIFE,
    VULNERABILITY_POST_TICKS, VULNERABILITY_PRE_TICKS, _audibility, _azimuth_deg,
    _infer_economy_tier,
)
from collector.replay import SAMPLE_STEP, TICK_RATE


def _kill_frames(match, replays):
    """Feed the unmodified archive-based M1 engines only the frames they need."""
    ticks = defaultdict(set)
    for kill in match['kills']:
        ticks[kill['round']].add(kill['tick'])
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as z:
        for replay in replays:
            n = replay['round']
            frames = [f for f in replay['frames'] if f[0] in ticks[n]]
            body = json.dumps({'frames': frames}, separators=(',', ':'), allow_nan=False)
            z.writestr(f'{n}.json.gz', gzip.compress(body.encode(), compresslevel=1))
    return stream


def _source_events(match):
    """Yield (round, earliest known tick, side, position, kind, model radius).

    Throw-time evidence is not backdated to an invented pin-pull. A trajectory
    turn is known only when the third sample has arrived. A footstep event is
    a movement cue, not a recording of what the player actually heard.
    """
    for e in match['shots']:
        if e['weapon'] in GUNS:
            yield e['round'], e['tick'], e['side'], e.get('position'), 'gun', ACOUSTIC_RADIUS['gunshot']
    for e in match.get('footsteps', []):
        if e.get('walking') is False:
            yield e['round'], e['tick'], e['side'], e.get('position'), 'step', 1100
    for e in match.get('utility', []):
        if e['action'] == 'throw':
            yield e['round'], e['tick'], e['side'], e.get('position'), 'throw', ACOUSTIC_RADIUS['pin_pull']
        elif e['action'] in ('start', 'detonate'):
            yield e['round'], e['tick'], e['side'], e.get('position'), 'blast', ACOUSTIC_RADIUS['detonate']
    for track in match.get('trajectories', {}).get('tracks', []):
        points = track.get('samples', [])
        for a, b, c in zip(points, points[1:], points[2:]):
            if not (a[0] < b[0] < c[0]) or not all(valid_point(p[1:4]) for p in (a,b,c)):
                continue
            u = [b[i]-a[i] for i in (1,2,3)]
            v = [c[i]-b[i] for i in (1,2,3)]
            x, y = math.hypot(*u), math.hypot(*v)
            if min(x, y) > 5 and sum(i*j for i,j in zip(u,v)) < .35*x*y:
                yield track['round'], c[0], track.get('side'), b[1:4], 'bounce', ACOUSTIC_RADIUS['bounce']
                break


def _signals(match, replays):
    """Only update from current or earlier listener samples. No source IDs/XYZ."""
    result = {}
    samples = {}
    for replay in replays:
        frames = {tick: rows for tick,rows in replay['frames']}
        samples[replay['round']] = sorted(frames), frames
    for r in match['rounds']:
        roster = {}
        for pid, side in r['players'].items():
            tier = _infer_economy_tier(match, r, pid)
            half = BELIEF_HALF_LIFE.get((side, tier), DEFAULT_HALF_LIFE)
            roster[pid] = {'tier':tier, 'half':half, 'cues':[]}
        result[r['number']] = roster
    for n,t,side,pos,kind,radius in sorted(_source_events(match),key=lambda e:(e[0],e[1])):
        if n not in samples or side not in ('T','CT') or not valid_point(pos):
            continue
        ticks, frames = samples[n]
        i = bisect_right(ticks,t)-1
        if i < 0 or t-ticks[i] > SAMPLE_STEP:
            continue
        for st in frames[ticks[i]]:
            pid = st[0]
            if (st[1] == side or st[1] not in ('T','CT') or not st[2] or
                    pid not in result[n] or not valid_point(st[3:6])):
                continue
            tier, strength = _audibility(math.dist(st[3:6],pos),radius)
            if tier == 'inaudible':
                continue
            angle = _azimuth_deg(st[3:6],st[6],pos)
            # Keep only octant and five coarse loudness levels. Slot 5 used
            # to carry the source's actual cell, which is post-match truth.
            sector = None if angle is None else int(math.floor((-angle+22.5)/45)) % 8
            source = {'gun':'gunshot','blast':'detonate','throw':'pin_pull'}.get(kind,kind)
            level = round(strength * 100)
            band = 94 if level >= 83 else 68 if level >= 55 else 45 if level >= 37 else 30 if level >= 25 else 22
            result[n][pid]['cues'].append([t,kind,sector,band,int(tier=='faint'),None,source])
    return result


def _fire_rows(match):
    """All gun events. An ambiguous same-tick event is never a first shot."""
    shots = [s for s in match['shots'] if s.get('actor_id') and s.get('weapon') in GUNS]
    damage = [d for d in match['damage'] if d.get('actor_id') and _enemy_gun_damage(d)]
    by_shot, links = link_gun_damage(shots,damage)
    first = _first_shots(shots)
    for s in shots:
        speed = s.get('speed')
        if speed is not None and (not math.isfinite(speed) or speed < 0):
            speed = None
        limit = STOP_SPEED_LIMITS.get(weapon_class(s['weapon']),STOP_SPEED_LIMITS['other'])
        hits = by_shot.get(s['id'],[])
        yield s['id'] in first, {
            'id':s['actor_id'], 'r':s['round'], 't':s['tick'], 'w':s['weapon'],
            'v':round(speed,2) if speed is not None else None,
            'limit':limit, 'low':speed <= limit if speed is not None else None,
            'hits':[[d['victim_id'],d.get('hitgroup'),d['hp'],links[d['id']][0]] for d in hits],
        }


def _first_fire(match):
    for initial, row in _fire_rows(match):
        if initial:
            yield row


def _motion_samples(path, rounds):
    """Native pre-shot velocity and pre-contact poses, post-match M1 only.

    Do not infer button presses or a line of sight from a damage event. Keep
    one origin for the shot speed (weapon_fire), an explicit interval for
    earlier movement, and never insert inferred samples in world state.
    """
    from demoparser2 import DemoParser
    requests = defaultdict(set)
    ticks = set()
    for rd in rounds.values():
        for s in rd['first']:
            t = s['t']
            for i in range(max(rd['live'], t-16), t+1):
                requests[i].add(s['id'])
            # Parse the adjacent ticks too. Some readers need two preceding
            # samples to populate velocity and return NaN after a gap.
            ticks.update(range(max(0,t-19),t+1))
        for d in rd['duels']:
            t = d['t']
            for i in range(max(rd['live'],t-TICK_RATE//2), t):
                requests[i].update(d['pair'])
    ticks.update(requests)
    if not ticks:
        return
    fields=['X','Y','Z','yaw','pitch','duck_amount','velocity_X','velocity_Y','is_alive']
    def rounded(v):
        return round(v,4) if v is not None and math.isfinite(v) else None
    try:
        df=DemoParser(str(path)).parse_ticks(fields,ticks=sorted(ticks))
        sampled={}
        for t,pid,*values in df[['tick','steamid',*fields]].itertuples(index=False,name=None):
            p=str(pid)
            if p in requests.get(t,()) and values[-1]==True:
                sampled[t,p]=[rounded(v) for v in values[:-1]]
    except (ValueError,KeyError,RuntimeError,TypeError,OverflowError):
        # A missing field on older demos leaves this optional trace absent.
        return
    for rd in rounds.values():
        for s in rd['first']:
            t=s['t']
            s['motion']=[[i,*sampled[i,s['id']][6:8]] for i in range(max(rd['live'],t-16),t+1)
                         if (i,s['id']) in sampled and None not in sampled[i,s['id']][6:8]]
        for d in rd['duels']:
            t=d['t']
            # Missing actors are omitted together. No substitution from a
            # later tick or an interpolated display pose.
            d['lead']=[[i,*[sampled[i,p][:6] for p in d['pair']]]
                       for i in range(max(rd['live'],t-TICK_RATE//2),t)
                       if all((i,p) in sampled and None not in sampled[i,p][:6] for p in d['pair'])]


def _place_names(path,rounds):
    # Preserve the recorded nav place, not a hand-drawn zone guessed from XY.
    from demoparser2 import DemoParser
    wanted={}
    for n,rd in rounds.items():
        for e in rd['duels']:
            wanted.setdefault(e['t'],(n,set()))[1].update(e['pair'])
    if not wanted:
        return
    try:
        df=DemoParser(str(path)).parse_ticks(['last_place_name'],ticks=sorted(wanted))
        for t,pid,area in df[['tick','steamid','last_place_name']].itertuples(index=False,name=None):
            if t not in wanted or not isinstance(area,str) or not area:
                continue
            n,actors=wanted[t]
            if str(pid) in actors:
                rounds[n]['places'].setdefault(str(t),{})[str(pid)]=area
    except (ValueError,KeyError,RuntimeError,TypeError):
        # Some demo versions do not expose nav place labels.
        return

def build_training(path, match, replays):
    """Build a JSON-compatible bundle from the *same* parse as the sandbox."""
    stream = _kill_frames(match,replays)
    report = m1_report(match,stream)
    trades = trade_quality_report(match,stream)
    aim = aim_report(match,shot_limit=0)
    # Never expose or order players by the legacy role rating.
    profiles = {p['id']:{key:p[key] for key in ('name','kda','kast','opening','mechanics','rounds',
                     'context_counts')}
                for p in sorted(report['players'], key=lambda p:p['id'])}
    rounds = {r['number']:{
        'live':r['live_tick'], 'end':r['end_tick'], 'flashes':[], 'smokes':[], 'throws':[],
        'first':[], 'gunEvents':[], 'trades':[], 'duels':[], 'clutch':[], 'cross':[], 'entries':[], 'contexts':[],
        'economy':{}, 'damage':{pid:0 for pid in r['players']},
        'places':{}, 'tracks':[], 'utilityEffects':[], 'utilityEvents':[], 'utilityActions':[],
        'impacts':[], 'assists':[], 'flashCoverage':bool(match.get('flash_channel_available')),
    } for r in match['rounds']}
    for n, channels in _signals(match,replays).items():
        rounds[n]['channels'] = channels
    utility_index = {}
    def roster(pid):
        return pid if pid in profiles else None
    for e in match['utility']:
        rd = rounds[e['round']]
        # A blind event's position belongs to the thrower, not the flash.
        row = {key:e.get(key) for key in ('id','tick','side','type','action','entity_id',
               'projectile_id','projectile_link','blind_seconds','relationship','source_event')}
        row.update(actor_id=roster(e.get('actor_id')),victim_id=roster(e.get('victim_id')),
                   position=e.get('position') if e['action'] in ('start','detonate','throw') else None,
                   end_tick=flash_end(e) if e['action']=='blind' else volume_end(e))
        rd['utilityEvents'].append(row)
        utility_index[e['id']] = row
        if e['action']=='blind':
            rd['flashes'].append([e['victim_id'],e['tick'],flash_end(e)])
        if e['action']=='start' and e['type']=='smokegrenade':
            rd['smokes'].append([e['tick'],volume_end(e),e.get('position')])
        if e['action']=='throw':
            rd['throws'].append([e['tick'],e['side'],e['type'],e.get('actor_id')])
    for initial, shot in _fire_rows(match):
        rd=rounds[shot['r']]
        rd['gunEvents'].append([shot[k] for k in ('id','t','w','v','hits')])
        if initial:
            rd['first'].append(shot)
    for e in trades['events']:
        rounds[e['round']]['trades'].append(e)
    for e in aim['exchanges']:
        rounds[e['round']]['duels'].append({
            't':e['start_tick'], 'end':e['end_tick'], 'pair':e['players'], 'roles':e['roles'],
            'hp':e['damage_by_player'], 'dist':round(e['distance']) if e['distance'] is not None else None,
        })
    for e in match.get('damage',[]):
        if e.get('enemy') and e.get('actor_id') and e['round'] in rounds:
            dmg = rounds[e['round']]['damage']
            dmg[e['actor_id']] = dmg.get(e['actor_id'],0)+(e.get('hp') or 0)
            event={key:e.get(key) for key in ('id','tick','weapon','hp','hitgroup')}
            event.update(actor_id=roster(e['actor_id']),victim_id=roster(e.get('victim_id')),
                         gun=_enemy_gun_damage(e))
            rounds[e['round']]['impacts'].append(event)
    for e in match['kills']:
        if (e.get('enemy') and roster(e.get('assister_id')) and e['round'] in rounds
                and e.get('assister_id') != e.get('actor_id')
                and e.get('assister_side') == e.get('side') in ('T', 'CT')):
            rounds[e['round']]['assists'].append(dict(tick=e['tick'],actor_id=roster(e['assister_id']),
                victim_id=roster(e.get('victim_id')),flash=e.get('flash_assist')))
    for e in report['economy']['rounds']:
        rounds[e['round']]['economy'][e['side']] = [e['tier'],e['equipment_total']]
    for k, out in [('clutches','clutch'),('crossfires','cross'),('entries','entries'),('trades','contexts')]:
        for e in report['evidence'][k]:
            rounds[e['round']][out].append(e)
    _place_names(path,rounds)
    _motion_samples(path,rounds)
    for n, rd in rounds.items():
        for e in round_effects(match,n):
            if e['action']!='blind':
                rd['utilityEffects'].append({**utility_index[e['id']], 'time_source':e['time_source'],
                    'radius':e['radius'], 'end_tick':e['end_tick']})
    for tr in match.get('trajectories',{}).get('tracks',[]):
        points=tr['samples']
        if points and tr['round'] in rounds:
            chosen=points[::4]
            if chosen[-1]!=points[-1]:
                chosen.append(points[-1])
            rounds[tr['round']]['tracks'].append({'id':tr['id'],'kind':tr['type'],'side':tr['side'],
                'entity_id':tr.get('entity_id'),'actor_id':roster(tr.get('actor_id')),
                'points':[[int(t),round(x,1),round(y,1),round(z,1)] for t,x,y,z in chosen]})
    utility = report['utility_dual_track']
    for track in ('structured','reactive'):
        for e in utility.get(track,[]):
            # The legacy report weighted blind duration and omitted events
            # shorter than 0.6 s. Never treat that score as proof of intensity.
            if e['kind'] in ('enemy_flash','flash_assist'):
                continue
            if e['round'] in rounds and roster(e['player_id']):
                rounds[e['round']]['utilityActions'].append({'track':track, **{
                    k:v for k,v in e.items() if k not in ('round','value')}})
    for rd in rounds.values():
        for e in rd['utilityEvents']:
            if e['action']=='blind' and e['relationship']=='enemy' and e['actor_id']:
                rd['utilityActions'].append(dict(track='structured',kind='enemy_flash',
                    tick=e['tick'],player_id=e['actor_id'],victim_id=e['victim_id'],
                    blind_seconds=e['blind_seconds'],source_event_id=e['id']))
        for e in rd['assists']:
            if e['flash']:
                rd['utilityActions'].append(dict(track='structured',kind='flash_assist',
                    tick=e['tick'],player_id=e['actor_id'],victim_id=e['victim_id']))
        rd['utilityActions'].sort(key=lambda a:a['tick'])
    return {'version':2, 'hz':TICK_RATE, 'gap':FIRST_SHOT_GAP, 'profiles':profiles,
            'preThrow':VULNERABILITY_PRE_TICKS,'postThrow':VULNERABILITY_POST_TICKS,
            'unused':utility.get('unused_on_death'), 'rounds':rounds}
