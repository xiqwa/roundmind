"""Read local Awpy-format radar assets without a runtime download."""
import json
import math
import os
import re
from pathlib import Path


def _asset_roots():
    if configured := os.getenv('ROUNDMIND_MAPS'):
        yield Path(configured)
        return
    for cache in (Path('data/map-assets'), Path.home() / '.awpy'):
        if not cache.is_dir():
            continue
        if (cache / 'map_data.json').is_file():
            yield cache
        releases = [path for path in cache.iterdir() if path.name.isascii() and path.name.isdigit()]
        yield from sorted(releases, key=lambda path: int(path.name), reverse=True)


def radar_map_names():
    names = set()
    for root in _asset_roots():
        try:
            metadata = json.loads((root / 'map_data.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(metadata, dict):
            names.update(name for name in metadata if re.fullmatch(r'[a-z0-9_]{1,64}', name))
    return names


def radar_for(map_name):
    if not isinstance(map_name, str) or not re.fullmatch(r'[a-z0-9_]{1,64}', map_name):
        return None, {}
    for root in _asset_roots():
        try:
            entry = json.loads((root / 'map_data.json').read_text(encoding='utf-8')).get(map_name)
            if not entry:
                continue
            x, y, scale = (float(entry[key]) for key in ('pos_x', 'pos_y', 'scale'))
            if not all(math.isfinite(value) for value in (x, y, scale)) or scale <= 0:
                continue
            sections = entry.get('verticalsections') or {'default': {}}
            images = {}
            layers = []
            for name, section in sections.items():
                if not re.fullmatch(r'[a-z0-9_]{1,32}', name):
                    continue
                suffix = '' if name == 'default' else '_' + name
                image = root / 'radars' / f'{map_name}{suffix}.png'
                if not image.is_file():
                    continue
                lower = float(section['AltitudeMin']) if 'AltitudeMin' in section else None
                upper = float(section['AltitudeMax']) if 'AltitudeMax' in section else None
                if any(value is not None and not math.isfinite(value) for value in (lower, upper)):
                    continue
                layers.append({'id': name, 'url': f'/api/maps/{map_name}/radar/{name}',
                               'z_min': lower, 'z_max': upper})
                images[name] = image
            if not images:
                continue
            return {'pos_x': x, 'pos_y': y, 'scale': scale, 'layers': layers,
                    'asset_version': root.name if root.name.isdigit() else None}, images
        except (OSError, AttributeError, KeyError, TypeError, ValueError):
            continue
    return None, {}
