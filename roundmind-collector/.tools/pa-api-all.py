import pathlib
p = pathlib.Path('collector/analysis_web.py')
s = p.read_text(encoding='utf-8')

old = """@app.get('/api/analysis/{digest}/player-awareness')
def player_awareness_report(digest: str, player: str = Query(..., min_length=1)):
    \"\"\"Per-player risk profile: how often the validated risk situations happen to him.\"\"\"
    match = load_match(digest)
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player not in names:
        raise HTTPException(404, '这场没有该玩家')"""
new = """@app.get('/api/analysis/{digest}/player-awareness')
def player_awareness_report(digest: str, player: str | None = Query(None, min_length=1)):
    \"\"\"Per-player risk profile. Omit `player` to get every player at once.\"\"\"
    match = load_match(digest)
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player is not None and player not in names:
        raise HTTPException(404, '这场没有该玩家')"""
assert s.count(old) == 1
s = s.replace(old, new)

old2 = """    from .player_awareness import player_report
    return player_report(match, frames, player)"""
new2 = """    from .player_awareness import player_report
    if player is not None:
        return player_report(match, frames, player)
    reports = [player_report(match, frames, pid) for pid in names]
    reports.sort(key=lambda item: -(item['death_rate_pct'] or 0))
    return {'map': match.get('map'), 'players': reports}"""
assert s.count(old2) == 1
s = s.replace(old2, new2)
p.write_text(s, encoding='utf-8')
print('API now returns all players when player is omitted')
