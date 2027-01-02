"""Contract checks for both loopback adapters and the browser L1 record."""
import copy
import gzip
import json
import shutil
import subprocess
import sys
import threading
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from studio_http import mount_studio
from studio_observe import MAX_QUERY, ObservationError, ObservationStore
from studio_server import Studio, WEB, web_files

PATH = '/api/observation'
QUERY = dict(match_id='match-a', round_number=15, requested_tick=12846,
             observer_id='p1', observation_mode='player_observation')


def data():
    frames = [[12840, [
        ['p8', 'CT', True, 999.5, 888.25, 121, 120, 0, 100, 'secret', 0],
        ['p1', 'T', True, 11, 0, 13, 0, 0, 37, 'p250', 0.0],
        ['p2', 'T', True, 3, 4, 5, 6, 7, 90, 'ak47', 0],
    ]], [12848, [['p1', 'T', False, 50, 51, 15, 9, -2, 0, None, 1]]]]
    events = dict(flashCoverage=True, flashes=[['p1', 12842, 12853], ['p8', 12840, 12900]],
                  throws=[[12845, 'CT', 'hidden', 'p8'], [12846, 'T', 'flashbang', 'p2'],
                          [12846, 'T', 'hegrenade', 'p2'], [12847, 'T', 'future', 'p1']],
                  smokes=[[12842, 14000, [91, 92, 93]]])
    return dict(match_id='match-a', map='de_inferno', rate=64,
                names={'p8':'secret-name'}, training={'rounds':{15:events}},
                rounds=[dict(n=15, start=12840, end=12848, frames=frames,
                             kills=[[12848, 'p8', 'p1', 'secret']], winner='CT')])


def request(store, **changes):
    return store.query(json.dumps({**QUERY, **changes}).encode())


def indexed(dto):
    store = ObservationStore({})
    store.remember(dto)
    return store


def test_preceding_pose_and_event_time_are_independent():
    dto = data()
    store = indexed(dto)
    result = request(store)
    r = result['record']
    assert r['round_id'] == 'match-a:15'
    assert (r['source_tick'], r['requested_tick'], r['tick_rate']) == (12840, 12846, 64)
    assert r['player'] == dict(player_id='p1', side='T', slot=None, alive=True,
                               position=[11, 0, 13], yaw_deg=0, pitch_deg=0, health=37,
                               weapon_id='p250', duck=0)
    assert r['blind'] == dict(status='recorded', source_tick=12842,
                              duration_s=11/64, remaining_s=7/64)
    assert [x['kind'] for x in r['throws']] == ['flashbang', 'hegrenade']
    refs = result['provenance']['evidence_refs']
    assert len(set(e['event_id'] for e in refs)) == len(refs) == 4
    assert max(e['source_tick'] for e in refs) <= 12846
    assert all(x['status'] == 'unknown' for x in result['estimates'].values())
    for key in ('p8', 'secret', 'kills', 'winner', 'end_tick', '12853', '14000', 'hidden', 'future'):
        assert key not in json.dumps(result)
    # Neither a result nor the original mutable DTO is a writable world reference.
    r['player']['position'][0] = -4
    dto['rounds'][0]['frames'][0][1][1][3] = -5
    assert request(store)['record']['player']['position'][0] == 11


def test_subtick_flash_duration_is_not_rounded_up_or_projected_as_screen_alpha():
    dto = data()
    rd = dto['training']['rounds'][15]
    rd['flashes'] = [['p1',12840,12849,.13]]
    rd['flashSamples'] = {'p1':[{'tick':12840, 'max_alpha':255, 'burst':[111,222,333]}]}
    r = request(indexed(dto))['record']
    assert r['blind'] == dict(status='recorded', source_tick=12840, duration_s=.13,
                              remaining_s=.13-6/64)
    assert 'max_alpha' not in json.dumps(r) and 'burst' not in json.dumps(r)
    rd['flashes'] = [['p1',12840,12846,.08]]
    assert request(indexed(dto))['record']['blind']['status'] == 'no_record'


def test_hidden_and_future_changes_leave_current_projection_unchanged():
    dto = data()
    reference = request(indexed(dto))
    changed = copy.deepcopy(dto)
    r = changed['rounds'][0]
    r['frames'][0][1][0][3] = 12345
    r['frames'][0][1].append(['p7', 'CT', True, 6, 6, 6])
    r['frames'][1][1][0][8] = 99
    r['winner'], r['kills'] = 'T', []
    rd = changed['training']['rounds'][15]
    rd['flashes'].extend([['p1',12847,12999], ['p7',12843,14000]])
    rd['smokes'][0][1] = 13999
    rd['throws'].insert(0, [12846, 'CT', 'smokegrenade', 'p7'])
    assert request(indexed(changed)) == reference


def test_dead_missing_observer_missing_history_and_side_switch():
    dto = data()
    r = copy.deepcopy(dto['rounds'][0])
    r.update(n=16, start=12900, end=12910,
             frames=[[12900, [['p1', 'CT', True, 0, 0, 0, 0, 0, 100, 'knife', 0]]]])
    dto['rounds'].append(r)
    store = indexed(dto)
    early = request(store, requested_tick=12839)['record']
    assert early['status'] == 'unknown' and early['reason'] == 'no_history'
    assert early['player'] is None and early['source_tick'] is None
    absent = request(store, observer_id='p4')['record']
    assert absent['reason'] == 'missing_observer' and absent['player'] is None
    dead = request(store, requested_tick=12848)['record']['player']
    assert dead['alive'] is False and dead['health'] == 0
    assert request(store, round_number=16, requested_tick=12900)['record']['player']['side'] == 'CT'
    assert request(store)['record']['player']['side'] == 'T'


@pytest.mark.parametrize('coverage,rows,reason,duration,remaining', [
    (False, [], 'missing_player_blind', None, None),
    (True, [], 'no_current_player_blind', None, None),
    (True, [['p1',12845,None]], 'missing_duration', None, None),
    (True, [['p1',12842,12846]], None, 4/64, 0),
    (True, [['p1',12842,12853],['p1',12844,12860]], None, 16/64, 14/64),
])
def test_flash_direct_duration_missing_overlap_and_real_zero(coverage, rows, reason, duration, remaining):
    dto = data()
    dto['training']['rounds'][15].update(flashCoverage=coverage, flashes=rows)
    blind = request(indexed(dto))['record']['blind']
    assert (blind.get('reason'), blind['duration_s'], blind['remaining_s']) == (reason, duration, remaining)
    assert blind['status'] == ('no_record' if reason else 'recorded')


@pytest.mark.parametrize('changes,status', [
    ({'observer_id':None},400), ({'round_number':True},400), ({'requested_tick':12846.25},400),
    ({'requested_tick':-1},400), ({'round_number':16},404), ({'requested_tick':12849},422),
    ({'match_id':'other'},404), ({'observation_mode':'omniscient'},403),
    ({'observation_mode':'player_observation','include_hidden':True},400),
    ({'player':{}},400),
])
def test_query_scope(changes, status):
    with pytest.raises(ObservationError) as exc:
        request(indexed(data()), **changes)
    assert exc.value.code == status


@pytest.fixture(params=['desktop', 'fastapi'])
def client(request):
    if request.param == 'fastapi':
        app = FastAPI()
        mount_studio(app)
        with TestClient(app, base_url='http://localhost') as client:
            yield client
    else:
        with Studio(0) as studio:
            thread = threading.Thread(target=studio.serve_forever, daemon=True)
            thread.start()
            try:
                with httpx.Client(base_url=f'http://127.0.0.1:{studio.server_port}', trust_env=False) as client:
                    yield client
            finally:
                studio.shutdown()
                thread.join()


def test_both_servers_allow_only_current_success(client, monkeypatch):
    dto = data()
    monkeypatch.setitem(sys.modules, 'studio_build', SimpleNamespace(build_data=lambda path:dto))
    sample = b'PBDEMS2\0' + b'12345678'
    assert client.post('/import', content=sample).status_code == 200
    reply = client.post(PATH, json=QUERY)
    assert reply.status_code == 200 and reply.json() == request(indexed(dto))
    assert reply.headers['cache-control'] == 'no-store'
    assert client.post('/import', content=b'invalid').status_code == 422
    assert client.post(PATH, json=QUERY).json() == reply.json()
    dto['match_id'] = 'match-b'
    assert client.post('/import', content=sample).status_code == 200
    assert client.post(PATH, json=QUERY).status_code == 404
    assert client.post(PATH, json={**QUERY,'match_id':'match-b'}).status_code == 200


def test_both_servers_enforce_request_shape(client):
    assert client.get(PATH).status_code in (404,405)
    assert client.post(PATH, json={**QUERY,'observation_mode':'omniscient'}).status_code == 403
    assert client.post(PATH, json=QUERY, headers={'Origin':'https://example.com'}).status_code == 403
    assert client.post(PATH, json=QUERY, headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403
    assert client.post(PATH, content=b'{}').status_code == 415
    headers = {'Content-Type':'application/json; charset=UTF-8'}
    assert client.post(PATH, content=b'x'*(MAX_QUERY+1), headers=headers).status_code == 413
    for body in (b'{}', b'[]', b'{"a":1,"a":2}', b'\xff', b'bad'):
        assert client.post(PATH, content=body, headers=headers).status_code == 400


def test_missing_blind_duration_yields_to_valid_current_observation():
    from studio_observe import _blind
    items = [('p1', 100, None), ('p1', 110, 174), ('p1', 119, None), ('p1', 999, 1100)]
    result = _blind(items, 'p1', 120, 64)
    assert result['status'] == 'recorded' and result['source_tick'] == 110
    assert _blind(items, 'p1', 200, 64)['source_tick'] == 119
    assert _blind(items, 'p1', 90, 64)['reason'] == 'no_current_player_blind'


def test_bundled_browser_and_server_records_agree():
    if not shutil.which('node'):
        pytest.skip('Node required for browser parity test')
    script = """
    import {readFileSync} from 'node:fs';
    import {gunzipSync} from 'node:zlib';
    import {queryObservation} from './studio-observation.mjs';
    const out=[];
    for(const file of ['studio','pro']){
      const d=JSON.parse(gunzipSync(readFileSync('assets/'+file+'.json.gz')));
      for(const r of d.rounds){
        const times=[[r.start,'p1'],[Math.floor((r.start+r.end)/2),'p2'],[r.end,'p3']];
        if(file==='studio'&&r.n===1)times.push([3086,'p8'],[3325,'p2'],[4214,'p3']);
        const rd=d.training?.rounds?.[r.n];
        const events=new Set([...r.kills.map(e=>e[0]),...(rd?.throws??[]).map(e=>e[0]),
                              ...(rd?.flashes??[]).map(e=>e[1])]);
        for(const t of events)if(t>=r.start&&t<=r.end)
          for(const id of Object.keys(d.names))times.push([t,id]);
        for(const [tick,focusId] of times)out.push(queryObservation({
          datasetId:d.match_id,mapId:d.map,replay:r,data:d.training,hz:d.rate,tick,focusId
        }).record);
      }
    }
    console.log(JSON.stringify(out));
    """
    records = json.loads(subprocess.check_output(['node','--input-type=module','-e',script], cwd=WEB))
    assert len(records) > 3000
    store = ObservationStore(web_files())
    for reference in records:
        projected = request(store, **{k: reference[k] for k in QUERY})['record']
        assert projected == reference


def test_inferno_15_converted_legacy_fields_match_source():
    with gzip.open(WEB/'assets/demo-sample.json.gz', 'rt', encoding='utf8') as f:
        original = json.load(f)
    r = next(r for r in original['rounds'] if r['number'] == 15)
    t, rows = next((t, rows) for t, rows in r['frames'] if r['live'] <= t <= r['end'])
    # The raw source uses slot / numeric side / HP / ... / duck / weapon.
    # Its normalized RBDS view has separate boolean alive, health and duck.
    with gzip.open(WEB/'assets/pro.json.gz', 'rt', encoding='utf8') as f:
        match = json.load(f)['match_id']
    store = ObservationStore(web_files())
    for row in rows:
        if row[1] not in (2, 3):
            continue
        record = request(store, match_id=match, requested_tick=t, observer_id=f'p{row[0]+1}')['record']
        assert record['source_tick'] == t
        p = record['player']
        assert p['alive'] == (row[2] > 0) and p['health'] == row[2]
        assert p['duck'] == row[8] and p['weapon_id'] == row[9]
        assert p['position'] == row[3:6] and p['side'] == {2:'T', 3:'CT'}[row[1]]
        assert record['blind']['status'] == 'no_record' and record['throws'] is None
