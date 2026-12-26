"""M2: Strict Observation-Only Information & Fog-of-War Layer.

Iron Rules enforced structurally in code:
  1. STRICT OBSERVATION ONLY: outputs physical/geometric observables (acoustics,
     utility density, vulnerability windows, POV sight cones, decaying coarse belief).
     NEVER outputs subjective tactical guesses such as 'fake' or player intent.
  2. ZERO LEAKAGE: `observe_at_tick()` ignores all ticks > target_tick and never reads
     out-of-FOV, silent enemy positions.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from .demo import GUNS
from .replay import TICK_RATE, read_frames

# Physical acoustic propagation radii in CS2 units
ACOUSTIC_RADIUS = {
    'gunshot': 2400.0,
    'detonate': 2000.0,
    'bounce': 900.0,
    'pin_pull': 650.0,
}

# Thrower draw/throw recovery vulnerability window in ticks (~0.25s pre, ~0.38s post)
VULNERABILITY_PRE_TICKS = 16
VULNERABILITY_POST_TICKS = 24

# Utility concurrency density sliding window (seconds)
DENSITY_WINDOW_SEC = 3.0

# Half-life (seconds) for information freshness decay, bucketed by (side, economy_tier)
BELIEF_HALF_LIFE = {
    ('T', 'eco'): 6.5,
    ('T', 'force'): 7.5,
    ('T', 'full_buy'): 9.5,
    ('CT', 'eco'): 8.0,
    ('CT', 'force'): 9.5,
    ('CT', 'full_buy'): 11.5,
}
DEFAULT_HALF_LIFE = 9.0

POV_HALF_FOV_DEG = 45.0
POV_MAX_DIST = 2600.0


def _wrap_deg(angle: float) -> float:
    return ((angle + 180.0) % 360.0) - 180.0


def _azimuth_deg(listener_pos, listener_yaw: float | None, source_pos) -> float | None:
    if not listener_pos or not source_pos or listener_yaw is None:
        return None
    dx = source_pos[0] - listener_pos[0]
    dy = source_pos[1] - listener_pos[1]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 0.0
    world_angle = math.degrees(math.atan2(dy, dx))
    return round(_wrap_deg(world_angle - listener_yaw), 1)


def _audibility(distance: float, radius: float) -> tuple[str, float]:
    """Return (audibility_tier, normalized_strength in [0,1])."""
    if distance > radius * 1.15:
        return 'inaudible', 0.0
    strength = 1.0 / (1.0 + (distance / max(radius * 0.55, 1.0)) ** 2)
    if distance <= radius * 0.72:
        return 'audible', round(strength, 3)
    return 'faint', round(strength, 3)


def _coarse_sector(pos, cell_size: float = 650.0) -> str:
    """Map-agnostic coarse spatial sector (avoids over-precision per spec)."""
    gx = int(math.floor(pos[0] / cell_size))
    gy = int(math.floor(pos[1] / cell_size))
    return f'S({gx},{gy})'


def _in_fov(observer_pos, observer_yaw: float | None, target_pos, max_dist: float = POV_MAX_DIST) -> bool:
    if not observer_pos or not target_pos or observer_yaw is None:
        return False
    dist = math.dist(observer_pos, target_pos)
    if dist > max_dist:
        return False
    az = _azimuth_deg(observer_pos, observer_yaw, target_pos)
    return az is not None and abs(az) <= POV_HALF_FOV_DEG


def _acoustic_sources(match, round_number: int, up_to_tick: int, lookback_ticks: int) -> list[dict]:
    """Collect objective sound-producing events strictly at ticks <= up_to_tick."""
    min_tick = up_to_tick - lookback_ticks
    sources = []

    for shot in match.get('shots', []):
        if shot['round'] != round_number or not (min_tick <= shot['tick'] <= up_to_tick):
            continue
        if shot.get('weapon') in GUNS and shot.get('position'):
            sources.append({
                'tick': shot['tick'], 'kind': 'gunshot', 'weapon': shot['weapon'],
                'actor_id': shot.get('actor_id'), 'side': shot.get('side'),
                'position': shot['position'], 'radius': ACOUSTIC_RADIUS['gunshot'],
            })

    for ev in match.get('utility', []):
        if ev['round'] != round_number or not (min_tick <= ev['tick'] <= up_to_tick):
            continue
        pos = ev.get('position')
        if not pos:
            continue
        if ev['action'] == 'throw':
            # Implicit acoustic cue: pin-pull right before throw
            sources.append({
                'tick': max(min_tick, ev['tick'] - 12), 'kind': 'pin_pull', 'weapon': ev['type'],
                'actor_id': ev.get('actor_id'), 'side': ev.get('side'),
                'position': pos, 'radius': ACOUSTIC_RADIUS['pin_pull'],
            })
        elif ev['action'] in ('start', 'detonate'):
            sources.append({
                'tick': ev['tick'], 'kind': 'detonate', 'weapon': ev['type'],
                'actor_id': ev.get('actor_id'), 'side': ev.get('side'),
                'position': pos, 'radius': ACOUSTIC_RADIUS['detonate'],
            })

    # Implicit bounce acoustics from grenade trajectory direction changes (strictly <= up_to_tick)
    for track in match.get('trajectories', {}).get('tracks', []):
        if track.get('round') != round_number:
            continue
        samples = [s for s in track.get('samples', []) if min_tick <= s[0] <= up_to_tick]
        for i in range(1, len(samples) - 1):
            p0, p1, p2 = samples[i - 1][1:4], samples[i][1:4], samples[i + 1][1:4]
            v1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            v2 = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
            n1 = math.sqrt(sum(c * c for c in v1))
            n2 = math.sqrt(sum(c * c for c in v2))
            if n1 > 5.0 and n2 > 5.0:
                cos_a = sum(a * b for a, b in zip(v1, v2)) / (n1 * n2)
                if cos_a < 0.35:
                    sources.append({
                        'tick': samples[i][0], 'kind': 'bounce', 'weapon': track.get('type'),
                        'actor_id': track.get('actor_id'), 'side': track.get('side'),
                        'position': list(p1), 'radius': ACOUSTIC_RADIUS['bounce'],
                    })
                    break  # first major bounce per track

    sources.sort(key=lambda item: item['tick'])
    return sources


def utility_density_report(match, round_number: int, up_to_tick: int, *, side_filter: str | None = None) -> dict:
    """Strictly objective utility density & thrower vulnerability windows (no 'fake' inference)."""
    win_ticks = int(DENSITY_WINDOW_SEC * TICK_RATE)
    throws = [
        ev for ev in match.get('utility', [])
        if ev['round'] == round_number and ev['action'] == 'throw'
        and up_to_tick - win_ticks <= ev['tick'] <= up_to_tick
        and (side_filter is None or ev.get('side') == side_filter)
    ]
    by_type = Counter(ev['type'] for ev in throws)
    vuln_windows = [
        {
            'player_id': ev.get('actor_id'),
            'side': ev.get('side'),
            'type': ev['type'],
            'throw_tick': ev['tick'],
            'vulnerable_start_tick': ev['tick'] - VULNERABILITY_PRE_TICKS,
            'vulnerable_end_tick': ev['tick'] + VULNERABILITY_POST_TICKS,
            'active_at_query': (ev['tick'] - VULNERABILITY_PRE_TICKS <= up_to_tick <= ev['tick'] + VULNERABILITY_POST_TICKS),
        }
        for ev in throws
    ]
    return {
        'window_seconds': DENSITY_WINDOW_SEC,
        'concurrent_throws': len(throws),
        'same_type_counts': dict(by_type),
        'max_same_type_stack': max(by_type.values(), default=0),
        'vulnerability_windows': vuln_windows,
        'inference_disclaimer': '仅输出客观道具并发数与出手前后摇窗口，不作假打或战术意图推断。',
    }


def observe_at_tick(
    match,
    round_frames: dict[int, list],
    round_number: int,
    tick: int,
    listener_id: str,
    *,
    economy_tier: str = 'full_buy',
    lookback_sec: float = 15.0,
) -> dict:
    """Fog-of-War observation bundle for `listener_id` strictly using ticks <= `tick`.

    Any enemy who is neither inside an ally/self FOV cone nor emits an audible sound
    within acoustic propagation radius has ZERO effect on the returned structure.
    """
    rnd = next((r for r in match['rounds'] if r['number'] == round_number), None)
    if rnd is None or listener_id not in rnd['players']:
        return {'status': 'unavailable', 'reason': 'invalid_round_or_player', 'observation_only': True}

    my_side = rnd['players'][listener_id]
    enemy_side = 'CT' if my_side == 'T' else 'T'

    # Strictly filter replay frames to ticks <= tick
    past_ticks = sorted(t for t in round_frames if t <= tick)
    snap = round_frames[past_ticks[-1]] if past_ticks else []

    own_states = {st[0]: st for st in snap if st[1] == my_side and st[2] and None not in st[3:6]}
    listener = own_states.get(listener_id)
    listener_pos = listener[3:6] if listener else None
    listener_yaw = listener[6] if listener and len(listener) > 6 else None

    # 1. Acoustic reachability (strictly events <= tick and audible/faint to listener)
    lookback_ticks = int(lookback_sec * TICK_RATE)
    raw_sounds = _acoustic_sources(match, round_number, tick, lookback_ticks)
    heard_events = []
    if listener_pos is not None:
        for src in raw_sounds:
            if src.get('side') == my_side:
                continue  # focus on non-ally acoustic cues for enemy tracking
            dist = math.dist(listener_pos, src['position'])
            tier, strength = _audibility(dist, src['radius'])
            if tier == 'inaudible':
                continue
            heard_events.append({
                'tick': src['tick'],
                'age_sec': round((tick - src['tick']) / TICK_RATE, 2),
                'kind': src['kind'],
                'weapon': src['weapon'],
                'audibility': tier,
                'strength': strength,
                'distance': round(dist, 1),
                'azimuth_deg': _azimuth_deg(listener_pos, listener_yaw, src['position']),
                'sector': _coarse_sector(src['position']),
            })

    # 2. Utility density strictly from audible enemy throws + own-team throws (no silent out-of-range enemy leaks!)
    audible_enemy_throws = [
        ev for ev in match.get('utility', [])
        if ev['round'] == round_number and ev['action'] == 'throw'
        and tick - int(DENSITY_WINDOW_SEC * TICK_RATE) <= ev['tick'] <= tick
        and ev.get('side') == enemy_side and ev.get('position')
        and listener_pos is not None
        and _audibility(math.dist(listener_pos, ev['position']), ACOUSTIC_RADIUS['pin_pull'])[0] != 'inaudible'
    ]
    own_density = utility_density_report(match, round_number, tick, side_filter=my_side)
    observed_enemy_density = {
        'window_seconds': DENSITY_WINDOW_SEC,
        'audible_throws': len(audible_enemy_throws),
        'same_type_counts': dict(Counter(ev['type'] for ev in audible_enemy_throws)),
    }

    # 3. Strict First-Person & Teammate FOV Visibility (NO X-Ray!)
    pov_sightings = []
    for st in snap:
        if st[1] != enemy_side or not st[2] or None in st[3:6]:
            continue
        enemy_pos = st[3:6]
        seen_by = []
        for ally_id, ally_st in own_states.items():
            ally_yaw = ally_st[6] if len(ally_st) > 6 else None
            if _in_fov(ally_st[3:6], ally_yaw, enemy_pos):
                seen_by.append(ally_id)
        if seen_by:
            pov_sightings.append({
                'tick': past_ticks[-1],
                'age_sec': round((tick - past_ticks[-1]) / TICK_RATE, 2),
                'sector': _coarse_sector(enemy_pos),
                'seen_by_count': len(seen_by),
                'seen_by_self': listener_id in seen_by,
                'distance_from_self': round(math.dist(listener_pos, enemy_pos), 1) if listener_pos else None,
            })

    # 4. Coarse Decaying Enemy Belief (updated ONLY by heard_events & pov_sightings)
    half_life = BELIEF_HALF_LIFE.get((my_side, economy_tier), DEFAULT_HALF_LIFE)
    sector_signals = defaultdict(list)
    for h in heard_events:
        decay = math.exp(-math.log(2.0) * h['age_sec'] / half_life)
        weight = h['strength'] * decay * (1.0 if h['kind'] == 'gunshot' else 0.75)
        sector_signals[h['sector']].append((weight, h['age_sec'], h['kind']))
    for s in pov_sightings:
        decay = math.exp(-math.log(2.0) * s['age_sec'] / half_life)
        sector_signals[s['sector']].append((1.0 * decay, s['age_sec'], 'pov_sight'))

    belief_sectors = []
    for sec, sigs in sorted(sector_signals.items()):
        total_w = sum(w for w, _, _ in sigs)
        freshest = min(age for _, age, _ in sigs)
        freshness = round(math.exp(-math.log(2.0) * freshest / half_life), 3)
        # Coarse count interval (never pretends exact enemy count from noisy cues)
        min_est = 1 if freshness >= 0.45 else 0
        max_est = min(5, max(1, int(math.ceil(total_w * 1.15))))
        belief_sectors.append({
            'sector': sec,
            'estimated_count_range': [min_est, max_est],
            'freshness': freshness,
            'last_signal_age_sec': freshest,
            'signal_sources': sorted({kind for _, _, kind in sigs}),
        })
    belief_sectors.sort(key=lambda row: (-row['freshness'], row['sector']))

    return {
        'module': 'M2',
        'observation_only': True,
        'status': 'ok' if listener_pos is not None else 'listener_not_sampled',
        'round': round_number,
        'tick': tick,
        'listener_id': listener_id,
        'side': my_side,
        'economy_tier': economy_tier,
        'half_life_sec': half_life,
        'acoustics': heard_events,
        'own_utility_density': own_density,
        'observed_enemy_utility_density': observed_enemy_density,
        'pov_sightings': pov_sightings,
        'coarse_enemy_belief': belief_sectors,
        'boundary_note': '严格遵循战争迷雾：仅汇总当前及此前己方视锥可见与听觉可达信号，无 X-Ray、无未来帧、无主观假打推断。',
    }


def _infer_economy_tier(match, rnd, player: str | None) -> str:
    """Derive the listener's team economy tier from recorded equipment, not a default."""
    if not player or player not in rnd.get('players', {}):
        return 'unknown'
    economy = match.get('economy')
    if not economy:
        return 'unknown'
    wallets = economy.get(str(rnd['number']), {})
    side = rnd['players'][player]
    roster = [pid for pid, s in rnd['players'].items() if s == side]
    equips = [wallets.get(pid, {}).get('equipment') for pid in roster]
    if len(roster) != 5 or any(v is None for v in equips):
        return 'unknown'
    from .m1_micro import classify_economy_tier
    return classify_economy_tier(rnd['number'], sum(equips))


def m2_report(match, archive=None, *, round_number: int | None = None, tick: int | None = None,
              player: str | None = None, economy_tier: str | None = None) -> dict:
    """Entry point for API and CLI inspection of M2 observations."""
    rounds = match.get('rounds', [])
    if not rounds:
        return {'module': 'M2', 'observation_only': True, 'status': 'no_rounds'}
    if round_number is not None and not any(r['number'] == round_number for r in rounds):
        return {'module': 'M2', 'observation_only': True, 'status': 'unknown_round'}
    rnd = next((r for r in rounds if r['number'] == round_number), rounds[0])
    rnum = rnd['number']
    target_tick = tick if tick is not None else (rnd['live_tick'] + 20 * TICK_RATE)
    if player is not None and player not in rnd['players']:
        return {'module': 'M2', 'observation_only': True, 'status': 'unknown_player'}
    target_player = player if player is not None else next(iter(rnd['players']), None)
    if target_player is None:
        return {'module': 'M2', 'observation_only': True, 'status': 'no_player'}
    if economy_tier is None:
        economy_tier = _infer_economy_tier(match, rnd, target_player)
    frames_by_round = read_frames(archive, {rnum: None}) if archive is not None else {}
    return observe_at_tick(
        match, frames_by_round.get(rnum, {}), rnum, target_tick, target_player,
        economy_tier=economy_tier,
    )
