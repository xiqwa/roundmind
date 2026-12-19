"""Provenance-checked local catalog and spatial lookup for professional scenes."""
import hashlib
import json
import math
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from .combat import identify_teams
from .demo import GUNS
from .effects import round_effects
from .replay import read_frames, readable_replay_path

POSITION_RADIUS = 500
DISTANCE_DELTA = 250


def scene_flashes(match, kill):
    if 'utility' not in match:
        return {'actor': 'unknown', 'victim': 'unknown'}
    effects = [event for event in round_effects(match, kill['round'])
               if event['action'] == 'blind' and event['tick'] <= kill['tick']]
    result = {}
    for role in ('actor', 'victim'):
        player = kill.get(f'{role}_id')
        flashes = [event for event in effects if event['victim_id'] == player]
        if not player:
            result[role] = 'unknown'
        elif any(event['end_tick'] is not None and kill['tick'] < event['end_tick'] for event in flashes):
            result[role] = 'active'
        elif any(event['end_tick'] is None for event in flashes):
            result[role] = 'unknown'
        else:
            result[role] = 'no_overlap'
    return result


def scene_population(cache, digest, round_number, tick):
    """Count observed living players at the event tick, without undoing deaths."""
    return scene_populations(cache, digest, round_number, {tick}).get(tick)


def scene_populations(cache, digest, round_number, ticks):
    frames = read_frames(readable_replay_path(cache, digest), {round_number: ticks}).get(round_number, {})
    return {tick: _population(states) for tick, states in frames.items()}


def _population(states):
    if not states or len(states) != 10 or len({state[0] for state in states}) != 10:
        return None
    if any(sum(state[1] == side for state in states) != 5 for side in ('T', 'CT')):
        return None
    if any(type(state[2]) is not bool for state in states):
        return None
    return {side: sum(state[1] == side and state[2] for state in states) for side in ('T', 'CT')}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _https(url, hosts=None):
    parsed = urlsplit(url)
    return (parsed.scheme == 'https' and parsed.hostname and parsed.username is None
            and (hosts is None or parsed.hostname in hosts))


def _hltv(url, prefix):
    return (_https(url, {'hltv.org', 'www.hltv.org'})
            and urlsplit(url).path.startswith(prefix))


def validate_manifest(manifest):
    """Validate operator-supplied evidence fields; this performs no HTTP requests."""
    match_id = manifest['source_match_id']
    _require(isinstance(match_id, str) and re.fullmatch(r'[0-9]+', match_id)
             and _hltv(manifest['match_url'], f'/matches/{match_id}/'), '需要对应的 HLTV 比赛链接')
    played = date.fromisoformat(manifest['played_on'])
    ranked = date.fromisoformat(manifest['team_rank_on'])
    _require(0 <= (played - ranked).days <= 7
             and _hltv(manifest['team_rank_url'], ranked.strftime('/ranking/teams/%Y/'))
             and tuple(part.lower() for part in urlsplit(manifest['team_rank_url']).path.strip('/').split('/')[3:5])
             == (ranked.strftime('%B').lower(), str(ranked.day)), '需要比赛当天或前七天的 HLTV 排名存档')
    rights = manifest['rights']
    _require(rights['scope'] == 'local_analysis' and _https(rights['evidence_url'])
             and bool(rights['attestation'].strip()), '需要确认本地解析和对照用途的录像授权')
    _require(_https(manifest['demo_source_url']), '需要录像来源')
    _require(re.fullmatch(r'[a-f0-9]{64}', manifest['sha256']), '需要录像 SHA-256')
    _require(bool(re.fullmatch(r'[a-zA-Z0-9_]+', manifest['map'])), '地图名称无效')
    teams = manifest['teams']
    _require(len(teams) == 2 and len({team['name'].strip().casefold() for team in teams}) == 2,
             '需要两支不同队伍')
    ranks = []
    rosters = []
    for team in teams:
        rank, score, players = team['rank'], team['score'], team['players']
        _require(bool(team['name'].strip()) and type(rank) is int and 1 <= rank <= 20,
                 '两支队伍都必须是赛前前 20')
        _require(type(score) is int and score >= 0, '比分必须为非负整数')
        _require(len(players) == 5 and all(re.fullmatch(r'[0-9]{17}', pid) for pid in players),
                 '每队需要五个字符串格式的 SteamID64')
        ranks.append(rank)
        rosters.extend(players)
    _require(len(set(ranks)) == 2 and len(set(rosters)) == 10
             and teams[0]['score'] != teams[1]['score'], '排名、阵容或比分冲突')
    awards = manifest.get('player_ranks', {})
    _require(awards.keys() <= set(rosters), '选手排名只适用于本场阵容')
    for award in awards.values():
        year, rank = award['year'], award['rank']
        _require(type(year) is int and 2013 <= year < played.year and type(rank) is int and 1 <= rank <= 20
                 and _hltv(award['url'], '/news/'), '需要赛前已公布的 HLTV 年度选手排名及来源')


def _verify_match(manifest, match):
    _require(match['map'] == manifest['map'], '录像地图与清单不一致')
    _, lineups, identities = identify_teams(match['rounds'])
    _require(lineups and len(identities) == len(match['rounds']), '录像没有完整且可追踪的比赛阵容')
    expected = {frozenset(team['players']): team['score'] for team in manifest['teams']}
    actual = dict.fromkeys(lineups, 0)
    for rnd in match['rounds']:
        winner = identities[rnd['number']].get(rnd['winner_side'])
        _require(winner in actual, '录像缺少回合胜方')
        actual[winner] += 1
    _require({frozenset(players): actual[key] for key, players in lineups.items()} == expected,
             '录像的 SteamID 阵容或比分与清单不一致')


def _scene(kill, rnd):
    if not (kill['enemy'] and kill['actor_id'] and kill['victim_id']
            and kill['weapon'] in GUNS and kill['side'] in ('T', 'CT') and rnd):
        return None
    positions = (kill.get('position'), kill.get('victim_position'))
    if not all(isinstance(p, (list, tuple)) and len(p) == 3
               and all(type(v) in (int, float) and math.isfinite(v) for v in p) for p in positions):
        return None
    return kill['side'], kill['weapon'], kill['id'] == rnd['opening_kill'], *positions


def _connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def register(path, manifest, match, replay_rounds):
    validate_manifest(manifest)
    return _index_match(path, manifest, match, replay_rounds)


def _index_match(path, manifest, match, replay_rounds):
    _verify_match(manifest, match)
    rounds = {rnd['number']: rnd for rnd in match['rounds']}
    _require(rounds.keys() <= set(replay_rounds), '录像回放采样不完整')
    digest = manifest['sha256']
    names = {player['id']: player['name'] for player in match['players']}
    roster = {pid for team in manifest['teams'] for pid in team['players']}
    rows = []
    for kill in match['kills']:
        scene = _scene(kill, rounds.get(kill['round']))
        if scene and kill['actor_id'] in roster and kill['victim_id'] in roster:
            side, weapon, opening, shooter, target = scene
            rows.append((digest, kill['id'], kill['round'], kill['tick'], kill['actor_id'],
                         names[kill['actor_id']],
                         match['map'], side, weapon, opening, *shooter, *target))
    _require(rows, '录像没有具备双方坐标的敌方枪械击杀')
    with closing(_connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS professional_matches (
                digest TEXT PRIMARY KEY, source_match_id TEXT NOT NULL, map TEXT NOT NULL,
                patch TEXT, manifest TEXT NOT NULL, UNIQUE(source_match_id, map)
            );
            CREATE TABLE IF NOT EXISTS professional_scenes (
                digest TEXT REFERENCES professional_matches(digest) ON DELETE CASCADE,
                kill_id INTEGER, round_number INTEGER, tick INTEGER, actor_id TEXT, player TEXT,
                map TEXT, side TEXT, weapon TEXT, opening INTEGER,
                x REAL, y REAL, z REAL, target_x REAL, target_y REAL, target_z REAL,
                PRIMARY KEY(digest, kill_id)
            );
            CREATE INDEX IF NOT EXISTS professional_scene_filter
                ON professional_scenes(map, side, weapon, opening, x);
        """)
        db.execute('BEGIN IMMEDIATE')
        awards = manifest.get('player_ranks', {})
        if awards:
            for stored in db.execute('SELECT manifest FROM professional_matches WHERE digest != ?', (digest,)):
                previous = json.loads(stored['manifest']).get('player_ranks', {})
                for player in awards.keys() & previous.keys():
                    current, old = awards[player], previous[player]
                    _require(current['year'] != old['year'] or current['rank'] == old['rank'],
                             f'选手 {player} 的 {current["year"]} 年排名与已登记证据冲突')
        existing = db.execute('SELECT digest, source_match_id, map FROM professional_matches WHERE digest = ? OR '
                              '(source_match_id = ? AND map = ?)',
                              (digest, manifest['source_match_id'], match['map'])).fetchall()
        _require(all(tuple(row) == (digest, manifest['source_match_id'], match['map']) for row in existing),
                 '该录像或比赛地图已被其他记录占用')
        db.execute('DELETE FROM professional_matches WHERE digest = ?', (digest,))
        db.execute('INSERT INTO professional_matches VALUES (?, ?, ?, ?, ?)',
                   (digest, manifest['source_match_id'], match['map'],
                    match.get('header', {}).get('patch_version'), json.dumps(manifest, ensure_ascii=False)))
        db.executemany('INSERT INTO professional_scenes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
    return len(rows)


def remove(path, digest):
    if not path.is_file():
        return False
    with closing(_connect(path)) as db, db:
        return bool(db.execute('DELETE FROM professional_matches WHERE digest = ?', (digest,)).rowcount)


def catalog(path, map_name=None):
    if not path.is_file():
        return []
    with closing(_connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'professional_matches'").fetchone():
            return []
        rows = db.execute("SELECT * FROM professional_matches WHERE (? IS NULL OR map = ?)",
                          (map_name, map_name))
        matches = []
        for row in rows:
            entry = json.loads(row['manifest'])
            matches.append({key: entry[key] for key in
                            ('sha256', 'source_match_id', 'played_on', 'match_url', 'teams', 'rights')} |
                           {'map': row['map'], 'patch': row['patch'], 'pov_status': 'unindexed'})
    return sorted(matches, key=lambda row: (row['played_on'], row['source_match_id']), reverse=True)


def compare(path, digest, match, kill, *, available, limit=8, population_at=None, same_patch=False):
    rnd = next((rnd for rnd in match['rounds'] if rnd['number'] == kill['round']), None)
    scene = _scene(kill, rnd)
    if scene is None:
        return {'status': 'unsupported_scene', 'scenes': []}
    population = population_at(digest, kill['round'], kill['tick']) if population_at else None
    if population_at and population is None:
        return {'status': 'missing_population', 'scenes': []}
    if not path.is_file():
        return {'status': 'no_catalog', 'scenes': []}
    side, weapon, opening, shooter, target = scene
    patch = match.get('header', {}).get('patch_version')
    if same_patch and not patch:
        return {'status': 'missing_patch', 'scenes': []}
    distance = math.dist(shooter, target)
    candidates = {}
    per_demo = {}
    with closing(_connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'professional_matches'").fetchone():
            return {'status': 'no_catalog', 'scenes': []}
        has_map = db.execute('SELECT 1 FROM professional_matches WHERE map = ? LIMIT 1',
                             (match['map'],)).fetchone()
        if has_map is None:
            return {'status': 'no_map_samples', 'scenes': []}
        for row in db.execute("""
            SELECT s.*, m.patch, m.manifest FROM professional_scenes s
            JOIN professional_matches m USING(digest)
            WHERE s.map = ? AND s.side = ? AND s.weapon = ? AND s.opening = ?
            AND s.x BETWEEN ? AND ? AND s.digest != ?
        """, (match['map'], side, weapon, opening,
              shooter[0] - POSITION_RADIUS, shooter[0] + POSITION_RADIUS, digest)):
            if same_patch and row['patch'] != patch:
                continue
            position = (row['x'], row['y'], row['z'])
            victim = (row['target_x'], row['target_y'], row['target_z'])
            shooter_gap = math.dist(shooter, position)
            target_gap = math.dist(target, victim)
            range_gap = abs(distance - math.dist(position, victim))
            if max(shooter_gap, target_gap) > POSITION_RADIUS or range_gap > DISTANCE_DELTA:
                continue
            key = row['digest']
            if key not in per_demo:
                per_demo[key] = (set(available(key) or []), json.loads(row['manifest']))
            rounds, manifest = per_demo[key]
            if row['round_number'] not in rounds:
                continue
            if population_at and population_at(key, row['round_number'], row['tick']) != population:
                continue
            award = manifest.get('player_ranks', {}).get(row['actor_id'])
            rank = award['rank'] if award else None
            weight = 2 if rank and rank <= 3 else 1.5 if rank and rank <= 10 else 1.2 if rank else 1
            version = 'same' if patch and patch == row['patch'] else 'different' if patch and row['patch'] else 'unknown'
            similarity = (shooter_gap + target_gap) / POSITION_RADIUS + range_gap / DISTANCE_DELTA
            score = similarity / weight
            actor = row['actor_id']
            candidate = (version != 'same', score, -weight, key, row['kill_id'])
            if actor in candidates and candidates[actor][0] <= candidate:
                continue
            team, opponent = sorted(manifest['teams'], key=lambda team: actor not in team['players'])
            candidates[actor] = (candidate, {
                'digest': key, 'kill_id': row['kill_id'], 'round': row['round_number'], 'tick': row['tick'],
                'player_id': actor, 'player': row['player'],
                'team': team['name'], 'team_rank': team['rank'],
                'opponent': opponent['name'], 'opponent_rank': opponent['rank'], 'played_on': manifest['played_on'],
                'match_url': manifest['match_url'], 'version': version, 'player_rank': award,
                'shooter_gap': shooter_gap, 'target_gap': target_gap, 'range_gap': range_gap,
                'matched_fields': ['map', 'side', 'weapon', 'opening'],
                'rank_weight': weight, 'position_similarity_cost': similarity,
                'missing_context': ['team_routes', 'economy', 'intent'],
            })
    results = [result for _, result in sorted(candidates.values())[:limit]]
    return {'status': 'ok' if results else 'no_similar_scenes', 'scenes': results}


def main():
    import argparse

    from . import analysis_web
    from .replay import replay_rounds

    parser = argparse.ArgumentParser(description='管理本机授权职业 Demo')
    actions = parser.add_subparsers(dest='action', required=True)
    add = actions.add_parser('import')
    add.add_argument('demo', type=Path)
    add.add_argument('manifest', type=Path)
    drop = actions.add_parser('remove')
    drop.add_argument('sha256')
    args = parser.parse_args()
    catalog = analysis_web.CACHE.parent / 'professional.sqlite3'
    try:
        if args.action == 'remove':
            print('已移除' if remove(catalog, args.sha256) else '未登记该录像')
            return
        manifest = json.loads(args.manifest.read_text(encoding='utf-8-sig'))
        validate_manifest(manifest)
        _require(args.demo.suffix.lower() == '.dem' and 0 < args.demo.stat().st_size <= analysis_web.MAX_BYTES,
                 '需要一个不超过 1 GiB 的 .dem 文件')
        analysis_web.CACHE.mkdir(parents=True, exist_ok=True)
        digest_builder = hashlib.sha256()
        size = 0
        # Parse the exact bytes that were hashed, even if the original file is replaced.
        with tempfile.NamedTemporaryFile(dir=analysis_web.CACHE, suffix='.dem', delete=False) as staged:
            path = Path(staged.name)
        try:
            with args.demo.open('rb') as stream, path.open('wb') as staged:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    _require(size <= analysis_web.MAX_BYTES, '录像超过 1 GiB')
                    digest_builder.update(chunk)
                    staged.write(chunk)
            digest = digest_builder.hexdigest()
            _require(digest == manifest['sha256'], '录像 SHA-256 与清单不一致')
            match, _ = analysis_web.analyze(path, digest)
            count = register(catalog, manifest, match, replay_rounds(readable_replay_path(analysis_web.CACHE, digest)) or [])
        finally:
            path.unlink(missing_ok=True)
        print(f'已登记 {match["map"]} · {count} 个职业对照片段 · {digest}')
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    except analysis_web.HTTPException as exc:
        parser.error(exc.detail)


if __name__ == '__main__':
    main()
