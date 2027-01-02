"""Local demo adapter for RoundMind Studio. No raw server header or Steam ID is served."""
import gzip
import hashlib
import json
import math
from bisect import bisect_right
from pathlib import Path

from collector.demo import parse_demo, GUNS
from collector.replay import _round_payloads
from studio_training import build_training
from studio_actions import attach_actions

SUPPORTED = {'de_mirage', 'de_inferno', 'de_dust2', 'de_nuke'}
ALIASES = 'Echo Atlas Kite Pulse Iris Nova Drift Volt Flint Sage'.split()

def dataset_id(path):
    with open(path,'rb') as f:
        return 'rm-'+hashlib.file_digest(f,'sha256').hexdigest()[:20]

def _flash_ceilings(path, ticks):
    """Read the networked *ceiling* at the event tick, never screen opacity."""
    if not ticks:
        return {}
    from demoparser2 import DemoParser
    attr = 'CCSPlayerPawn.m_flFlashMaxAlpha'
    try:
        frame = DemoParser(str(path)).parse_ticks([attr], ticks=sorted(ticks))
        return {(str(pid), t): float(alpha)
                for t, pid, alpha in frame[['tick','steamid',attr]].itertuples(index=False, name=None)
                if isinstance(pid, int) and isinstance(alpha, (int, float)) and 0 <= alpha <= 255}
    except (KeyError, RuntimeError, TypeError, ValueError, OSError, OverflowError):
        # Older demos and parser versions can lack this optional property.
        return {}


def _attach_flash_samples(path, bundle, replays, ids):
    """Build one observer-local snapshot per player_blind, not a roster view.

    Keep only this player's pose at onset and one prior sample for the turn.
    No attacker, path or later pose is copied into the listener's projection.
    """
    rounds = bundle['rounds']
    ticks = {e['tick'] for rd in rounds.values() for e in rd.get('utilityEvents', ())
             if e['action'] == 'blind' and e.get('victim_id') in ids}
    ceilings = _flash_ceilings(path, ticks)
    for replay in replays:
        rd = rounds[replay['round']]
        rd['flashSamples'] = {}
        if rd.get('flashCoverage') is not True:
            continue
        frames = {at: rows for at, rows in replay['frames'] if at >= rd['live']}
        timeline = sorted(frames)

        def pose(t, pid):
            row = next((p for p in frames.get(t, ()) if p[0] == pid and p[2]), None)
            return row[3:8] + [row[10]] if row and len(row) > 10 else None

        # The existing first three fields remain stable for old replay consumers.
        # The optional fourth field avoids rounding short records up to a whole tick.
        events = [e for e in rd['utilityEvents'] if e['action'] == 'blind']
        for i, event in enumerate(events):
            tick, pid, seconds = event['tick'], event.get('victim_id'), event.get('blind_seconds')
            if pid not in ids:
                continue
            if not isinstance(seconds, (int,float)) or not math.isfinite(seconds) or seconds < 0:
                seconds = None
            row = rd['flashes'][i]
            if row[:2] != [pid,tick]:
                raise ValueError('受闪记录与事件顺序不一致')
            row[3:] = [seconds]
            if seconds == 0:
                row[2] = tick
            # Entity indices are reused. Require one detonation at exactly this
            # tick, with the same entity and owner, before measuring a direction.
            blasts = [e for e in rd['utilityEffects']
                      if e['tick'] == tick and e['type'] == 'flashbang' and e['action'] == 'detonate'
                      and event.get('entity_id') is not None and e.get('entity_id') == event['entity_id']
                      and event.get('actor_id') and e.get('actor_id') == event['actor_id']]
            previous = bisect_right(timeline, tick - 16) - 1
            at = timeline[previous] if previous >= 0 and tick - timeline[previous] <= 24 else None
            rd['flashSamples'].setdefault(pid, []).append(dict(
                tick=tick, event_id=event['id'], pose=pose(tick, pid),
                prior_tick=at, prior=pose(at, pid), max_alpha=ceilings.get((pid, tick)),
                burst=blasts[0].get('position') if len(blasts) == 1 else None))


def build_data(path: Path, *, sample=False):
    match = parse_demo(path)
    if match['map'] not in SUPPORTED:
        raise ValueError('当前沙盘支持 Mirage、Inferno、Dust II 和 Nuke。')
    if not match.get('rounds'):
        raise ValueError('没有找到有效回合，请选完整的 CS2 比赛录像。')
    replays = list(_round_payloads(path,match,include_shots=True))
    if not replays:
        raise ValueError('没有可读取的位置记录。')
    # Stable replacement keys for all player references, even as dict keys.
    ids = {p['id']:f'p{i+1}' for i,p in enumerate(match['players'])}
    for r in replays:
        for pid in r['players']:
            ids.setdefault(pid, f'p{len(ids)+1}')
    names = {}
    for i,p in enumerate(match['players']):
        if sample:
            p['name'] = ALIASES[i] if i<len(ALIASES) else f'P{i+1}'
        names[ids[p['id']]] = p['name'] or ids[p['id']]
    for new in ids.values():
        names.setdefault(new,new)
    bundle = build_training(path,match,replays)
    attach_actions(path,replays,bundle)
    _attach_flash_samples(path, bundle, replays, ids)
    def rekey(x):
        if isinstance(x,dict):
            return {ids.get(k,k):rekey(v) for k,v in x.items()}
        if isinstance(x,(tuple,list)):
            return [rekey(v) for v in x]
        if isinstance(x,str):
            return ids.get(x,x)
        return x
    results={r['number']:r.get('winner_side') for r in match['rounds']}
    reasons={r['number']:r.get('end_reason') for r in match['rounds']}
    for n, row in bundle['rounds'].items():
        row['gunfire']=[[s['tick'],s['actor_id'],s['weapon']] for s in match['shots']
                        if s['round']==n and s.get('actor_id') in ids and s.get('weapon') in GUNS]
    rounds=[]
    for r in replays:
        n = r['round']
        frames=[]
        for t,rows in r['frames']:
            if r['live_tick'] <= t <= r['end_tick']:
                frames.append([t, [[ids[p[0]],p[1],p[2],*[round(v,2) if isinstance(v,float) else v for v in p[3:]]] for p in rows]])
        if not frames:
            continue
        kills = [[e['tick'],ids.get(e['actor_id']),ids.get(e['victim_id']),e['weapon'],bool(e.get('headshot'))]
                 for e in match['kills'] if e['round']==n]
        plant=next((e['tick'] for e in match['c4'] if e['round']==n and e['action']=='bomb_planted'),None)
        bomb=[dict(tick=e['tick'],action=e['action'],player=ids.get(e.get('actor_id')),
                   position=e.get('position')) for e in match['c4'] if e['round']==n
                   and e['action'] in ('bomb_planted','bomb_defused','bomb_exploded')]
        rounds.append(dict(n=n,start=frames[0][0],end=frames[-1][0],frames=frames,kills=kills,
                           plant=plant,winner=results.get(n),reason=reasons.get(n),bomb=bomb))
    if not rounds:
        raise ValueError('没有可回放的回合。')
    try:
        from studio_camera import attach_camera
        attach_camera(path,rounds,ids)
    except (AttributeError,RuntimeError,TypeError,KeyError,ValueError,OSError,OverflowError):
        # Existing recordings without this optional channel retain the base sampler.
        pass
    return dict(schema=1,match_id=dataset_id(path),map=match['map'],source='sample' if sample else 'local',rate=64,
                names=names,rounds=rounds,training=rekey(bundle))

def pro_data(source):
    with gzip.open(source,'rt',encoding='utf8') as f:
        data=json.load(f)
    ids={p['id']:f'p{i+1}' for i,p in enumerate(data['players'])}
    names={ids[p['id']]:p['name'] for p in data['players']}
    out=[]
    for r in data['rounds']:
        frames=[]
        for t,players in r['frames']:
            if not r['live']<=t<=r['end']:
                continue
            frame=[[f'p{p[0]+1}','T' if p[1]==2 else 'CT',p[2]>0,*p[3:8],p[2],p[9],p[8]] for p in players if p[1] in (2,3)]
            frames.append([t,frame])
        kills=[[t,ids.get(a),ids.get(v),w,None] for t,a,v,w,*_ in r['kills']]
        out.append(dict(n=r['number'],start=frames[0][0],end=frames[-1][0],frames=frames,kills=kills,plant=r.get('plant'),winner=r.get('winner')))
    return dict(schema=1,match_id=dataset_id(source),map=data['map'],source='pro',rate=data['tickRate'],names=names,rounds=out,training=None)

if __name__=='__main__':
    base=Path(__file__).resolve().parents[1]
    assets=base/'RoundMind-Inferno'/'assets'
    for name,data in [('studio',build_data(base/'demos'/'test_demo.dem',sample=True)),('pro',pro_data(assets/'demo-sample.json.gz'))]:
        raw=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
        path=assets/(name+'.json.gz')
        path.write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
        print(name,data['map'],len(data['rounds']),path.stat().st_size)
