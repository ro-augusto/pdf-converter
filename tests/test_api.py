import io, os, time, zipfile, json
from PIL import Image
from fastapi.testclient import TestClient

def test_batch(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path)); monkeypatch.setenv('API_KEY','test-key')
    import app
    monkeypatch.setattr(app,'ROOT',tmp_path); monkeypatch.setattr(app,'KEY','test-key')
    b=io.BytesIO(); Image.new('RGB',(10,10),'white').save(b,format='PNG'); data=b.getvalue()
    h={'X-API-Key':'test-key'}
    with TestClient(app.app) as c:
        assert c.get('/batches/no').status_code==401
        r=c.post('/batches',headers=h,files=[('files',('Pagamento.png',data,'image/png')) for _ in range(99)]+[('files',('bad.png',b'bad','image/png'))]); assert r.status_code==202,r.text
        ident=r.json()['id']; deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            j=c.get('/batches/'+ident,headers=h).json()
            if j['status'] in ('concluido','concluido_com_erros','erro_lote'): break
            time.sleep(.1)
        assert j['converted']==99 and j['failed']==1
        r=c.get('/batches/'+ident+'/download',headers=h); assert r.status_code==200
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            assert z.testzip() is None and len(z.namelist())==100
            assert 'Pagamento (99).pdf' in z.namelist()
            assert json.loads(z.read('relatorio.json'))['failed']==1
