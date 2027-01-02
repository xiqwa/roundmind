from fastapi.testclient import TestClient
from collector.analysis_web import app

def test_studio_routes_and_samples():
    with TestClient(app,base_url='http://localhost') as client:
        assert 'studio.mjs' in client.get('/').text
        assert client.get('/studio-optics.mjs').status_code==200
        assert client.get('/alive').status_code==204
        for name,n in (('studio',9),('pro',21)):
            data=client.get('/assets/'+name+'.json.gz')
            assert data.headers['content-encoding']=='gzip'
            assert len(data.json()['rounds'])==n
        assert client.post('/import',content=b'bad file').status_code==422
