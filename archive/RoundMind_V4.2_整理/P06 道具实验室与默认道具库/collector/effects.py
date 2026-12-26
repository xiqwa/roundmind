"""Observed utility intervals and an explicitly approximate smoke model."""
import math

from .replay import TICK_RATE

# Match the defaults documented by Awpy's map-control model.
SMOKE_RADIUS = 144
SMOKE_CENTER_HEIGHT = 60
FIRE_RADIUS = 150
VOLUME_TYPES = {'smokegrenade': SMOKE_RADIUS, 'fire': FIRE_RADIUS}


def valid_point(point):
    return isinstance(point, (list, tuple)) and len(point) == 3 and all(
        isinstance(value, (int, float)) and math.isfinite(value) for value in point)


def flash_end(event):
    seconds = event.get('blind_seconds')
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
        return None
    return event['tick'] + math.ceil(seconds * TICK_RATE)


def volume_end(event):
    duration = event.get('duration_ticks')
    return event['tick'] + duration if isinstance(duration, int) and duration > 0 else None


def round_effects(match, number):
    effects = []
    for event in match.get('utility', ()):
        if event['round'] != number:
            continue
        kind, action = event['type'], event['action']
        end, radius = None, None
        if kind in VOLUME_TYPES and action == 'start':
            end, radius = volume_end(event), VOLUME_TYPES[kind]
            source = 'start_end' if end is not None else 'start_only'
        elif kind == 'flashbang' and action == 'blind':
            end = flash_end(event)
            source = 'blind_duration' if end is not None else 'instant'
        elif kind in ('flashbang', 'hegrenade') and action == 'detonate':
            source = 'instant'
        else:
            continue
        effects.append({'id': event['id'], 'type': kind, 'action': action, 'round': number, 'tick': event['tick'],
                        'end_tick': end, 'time_source': source, 'radius': radius,
                        'center_height': SMOKE_CENTER_HEIGHT if kind == 'smokegrenade' else None,
                        'position': event.get('position'), 'side': event.get('side'),
                        'actor_id': event.get('actor_id'), 'victim_id': event.get('victim_id')})
    return effects


def active_smokes(match, number, tick):
    return [effect for effect in round_effects(match, number)
            if effect['type'] == 'smokegrenade' and effect['end_tick'] is not None
            and effect['tick'] <= tick < effect['end_tick'] and valid_point(effect['position'])]


def smoke_intersects(source, target, smoke):
    """Test the finite segment against Awpy's approximate smoke sphere."""
    center = tuple(smoke['position'])
    center = (center[0], center[1], center[2] + SMOKE_CENTER_HEIGHT)
    direction = tuple(b - a for a, b in zip(source, target))
    length_squared = sum(value * value for value in direction)
    if not length_squared:
        return math.dist(source, center) <= SMOKE_RADIUS
    closest = sum((c - a) * d for c, a, d in zip(center, source, direction)) / length_squared
    closest = min(1, max(0, closest))
    point = tuple(a + closest * d for a, d in zip(source, direction))
    return math.dist(point, center) <= SMOKE_RADIUS
