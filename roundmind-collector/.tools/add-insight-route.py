import pathlib
p = pathlib.Path('collector/analysis_web.py')
s = p.read_text(encoding='utf-8')

anchor = "@app.get('/awareness')"
route = '''@app.get('/api/analysis/{digest}/insight')
def insight_report(digest: str, round_number: int = Query(..., ge=1), tick: int = Query(..., ge=0),
                   player: str = Query(..., min_length=1)):
    """Coach-style read for one player at one tick: facts, ranked reads, gaps."""
    match = load_match(digest)
    if not any(rnd.get('number') == round_number for rnd in match.get('rounds', ())):
        raise HTTPException(404, '没有这个回合')
    try:
        with ZipFile(readable_replay_path(CACHE, digest)) as archive:
            replay = json.loads(gzip.decompress(archive.read(f'{round_number}.json.gz')))
    except (FileNotFoundError, KeyError, BadZipFile) as exc:
        raise HTTPException(404, '没有该回合的回放缓存，请重新导入原 Demo') from exc
    tactics_report = match.get('tactics') or {}
    tactics_round = next((r for r in tactics_report.get('rounds', ()) if r.get('number') == round_number), None)
    from .insight import explain_from_match
    names = {p['id']: p['name'] for p in match.get('players', ())}
    if player not in names:
        raise HTTPException(404, '这场没有该玩家')
    return explain_from_match(match, replay, tick, player, names=names, tactics_round=tactics_round)


''' + anchor
assert s.count(anchor) == 1
s = s.replace(anchor, route)
p.write_text(s, encoding='utf-8')
print('route added')
