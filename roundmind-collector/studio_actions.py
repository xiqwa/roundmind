"""Optional per-player weapon and movement flags, sampled at replay poses.

Two bit fields keep recorded false distinct from unknown. The resulting channel
is offline review data only. It never enters player observation or estimates.
"""
from collections import defaultdict
from numbers import Integral
from demoparser2 import DemoParser
from collector.demo import player_id

FIELDS = (
    'CCSPlayerPawn.CCSPlayer_WeaponServices.m_bIsLookingAtWeapon',
    'CCSPlayerPawn.m_bIsScoped',
    'Weapon.m_bInReload',
    'CCSPlayerPawn.m_bIsDefusing',
    'CCSPlayerPawn.m_bIsWalking',
    'CCSPlayerPawn.m_fFlags',
    'CCSPlayerPawn.CCSPlayer_WeaponServices.m_bIsHoldingLookAtWeapon',
)


def masks(values):
    bits = known = 0
    for i, value in enumerate(values):
        if not isinstance(value, Integral):
            continue
        if i == 5:
            value = (value & 1) == 0
        elif value not in (0, 1):
            continue
        known |= 1 << i
        if value:
            bits |= 1 << i
    return bits, known


def attach_actions(path, replays, bundle):
    live = {t: (r['round'], {row[0] for row in players if row[2]})
            for r in replays for t, players in r['frames']
            if r['live_tick'] <= t <= r['end_tick']}
    if not live:
        return
    parser = DemoParser(str(path))
    try:
        fields = set(parser.list_updated_fields())
        selected = [key for key in FIELDS if key in fields]
        if not selected:
            return
        frame = parser.parse_ticks(selected, ticks=sorted(live))
    except (RuntimeError, ValueError, TypeError, KeyError, AttributeError, OSError):
        # Some older recordings do not expose the weapon service.
        return
    if not {'tick','steamid'}.issubset(frame.columns):
        return
    columns = ['tick', 'steamid', *FIELDS]
    channels = defaultdict(lambda: defaultdict(list))
    for t, raw_id, *values in frame.reindex(columns=columns).itertuples(index=False, name=None):
        pid = player_id(str(raw_id)) if isinstance(raw_id, Integral) else None
        if t not in live or not pid:
            continue
        n, ids = live[t]
        if pid not in ids:
            continue
        bits, known = masks(values)
        if known:
            channels[n][pid].append([int(t), bits, known])
    for n, channel in channels.items():
        bundle['rounds'][n]['poseStates'] = {k: sorted(rows) for k, rows in channel.items()}
