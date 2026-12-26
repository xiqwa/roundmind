import importlib
import os
import tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient


def setup_module():
    global appmod, client
    os.environ['COLLECTOR_DB']=tempfile.mktemp(suffix='.sqlite3')
    os.environ['COLLECTOR_TOKEN']='test-secret'
    os.environ['ALLOWED_DOWNLOAD_HOSTS']='downloads.example.org'
    import collector.app as module
    appmod=importlib.reload(module)
    appmod.init_db()
    client=TestClient(appmod.app)


def auth():
    return {'Authorization':'Bearer test-secret'}


def sample():
    return {'source':'test','source_id':'map-001','url':'https://downloads.example.org/a.dem','filename':'a.dem'}


def test_auth_and_health():
    assert client.get('/health').status_code==200
    assert client.get('/api/jobs').status_code==401


def test_url_restrictions():
    assert client.post('/api/jobs',headers=auth(),json={**sample(),'url':'http://127.0.0.1/x'}).status_code==400
    assert client.post('/api/jobs',headers=auth(),json={**sample(),'url':'https://evil.example/a'}).status_code==400
    assert client.post('/api/jobs',headers=auth(),json={**sample(),'filename':'../bad.dem'}).status_code==400


def test_queue_lifecycle():
    with patch.object(appmod.socket,'getaddrinfo',return_value=[(None,None,None,None,('8.8.8.8',443))]):
        created=client.post('/api/jobs',headers=auth(),json=sample())
        assert created.status_code==200,created.text
        jid=created.json()['id']
        duplicate=client.post('/api/jobs',headers=auth(),json=sample()).json()
        assert duplicate['duplicate'] is True
    claim=client.post('/api/jobs/claim',headers=auth(),json={'worker':'windows-1'}).json()['job']
    assert claim['id']==jid
    assert client.post('/api/jobs/claim',headers=auth(),json={'worker':'windows-2'}).json()['job'] is None
    assert client.post(f'/api/jobs/{jid}/complete',headers=auth(),json={'lease_token':'wrong','sha256':'0'*64,'bytes':5}).status_code==409
    assert client.post(f'/api/jobs/{jid}/complete',headers=auth(),json={'lease_token':claim['lease_token'],'sha256':'0'*64,'bytes':5}).json()['status']=='done'
    assert client.get('/api/jobs',headers=auth()).json()[0]['status']=='done'
