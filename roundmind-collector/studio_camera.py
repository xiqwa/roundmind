"""Compact per-tick view track. Separate from authoritative observation snapshots."""
from base64 import b64encode
from demoparser2 import DemoParser
import numpy as np
from studio_actions import FIELDS
from collector.demo import player_id

FOV = 'CCSPlayerPawn.CCSPlayer_CameraServices.m_iFOV'
CLIP = 'Weapon.m_iClip1'
PIN = 'Grenade.m_bPinPulled'
# Little endian, 26 bytes. XYZ units 1/32, angles 1/128 degree, crouch 1/255.
PACK = np.dtype([('dt','<u2'),('X','<i4'),('Y','<i4'),('Z','<i4'),('yaw','<i2'),('pitch','<i2'),
                 ('duck','u1'),('hp','u1'),('gun','u1'),('clip','u1'),('fov','u1'),
                 ('flags','u1'),('known','u1'),('pin','u1')])
BASE = ['X','Y','Z','yaw','pitch','duck_amount','health','active_weapon_name','is_alive']

def pack_group(g,start,book):
    a=np.zeros(len(g),dtype=PACK)
    a['dt']=g['tick'].to_numpy(dtype=np.int64)-start
    def col(k,missing=0):
        if k not in g:return np.full(len(g),missing)
        return g[k].to_numpy(dtype=float,na_value=missing)
    for k in ('X','Y','Z'):
        a[k]=np.rint(col(k)*32)
    a['yaw']=np.rint(((col('yaw')+180)%360-180)*128)
    a['pitch']=np.rint(col('pitch').clip(-90,90)*128)
    a['duck']=np.rint(col('duck_amount').clip(0,1)*255)
    a['hp']=col('health',255).clip(0,255)
    a['gun']=g['active_weapon_name'].map(book).fillna(0).to_numpy(dtype=np.uint8)
    for k,key in (('clip',CLIP),('fov',FOV),('pin',PIN)):
        v=col(key,255)
        a[k]=np.where((v>=0)&(v<255),v,255)
    for i,key in enumerate(FIELDS):
        if key not in g:continue
        v=col(key,-1).astype(np.int64)
        known=v>=0 if i==5 else (v==0)|(v==1)
        on=(v&1)==0 if i==5 else v==1
        a['flags']|=(known&on).astype('u1')<<i
        a['known']|=known.astype('u1')<<i
    return b64encode(a.tobytes()).decode('ascii')

def attach_camera(path,rounds,ids):
    # Optional channel. Older parsers may omit weapon/camera properties.
    parser=DemoParser(str(path))
    updated=set(parser.list_updated_fields())
    props=BASE+[k for k in (*FIELDS,FOV,CLIP,PIN) if k in updated]
    ticks=[t for r in rounds if r['end']-r['start']<65536 for t in range(r['start'],r['end']+1)]
    if not ticks or len(ticks)>360000:return
    frame=parser.parse_ticks(props,ticks=ticks)
    if not set(BASE+['tick','steamid']).issubset(frame.columns):return
    frame=frame[frame.is_alive.eq(True)].dropna(subset=['X','Y','Z','yaw','pitch','steamid']).copy()
    if frame.steamid.dtype.kind not in 'iu':return
    frame['uid']=frame.steamid.map({int(k):v for k,v in ids.items() if player_id(k)})
    frame=frame.dropna(subset=['uid']).sort_values('tick',kind='stable').drop_duplicates(['uid','tick'],keep='last')
    times=frame.tick.to_numpy()
    sounds=[]
    for ev,sig in [('player_footstep','step'),('weapon_reload','reload'),('weapon_zoom','zoom')]:
        try:
            rows=parser.parse_event(ev)
            for t,raw in rows[['tick','user_steamid']].itertuples(index=False,name=None):
                who=ids.get(player_id(str(raw)))
                if who:sounds.append([int(t),who,sig])
        except (AttributeError,ValueError,TypeError,KeyError,RuntimeError):continue
    sounds.sort()
    for r in rounds:
        start,end=r['start'],r['end']
        if end-start>=65536:continue
        subset=frame.iloc[np.searchsorted(times,start):np.searchsorted(times,end,side='right')]
        if subset.empty:continue
        guns=[None]+sorted(x for x in subset.active_weapon_name.dropna().unique() if isinstance(x,str))[:254]
        book={w:i for i,w in enumerate(guns) if w}
        actors={pid:pack_group(g,start,book) for pid,g in subset.groupby('uid',sort=True)}
        r['camera']={'v':1,'guns':guns,'actors':actors,'sounds':[s for s in sounds if start<=s[0]<=end]}
