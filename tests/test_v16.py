from helpers_v5 import test_account as account, admin_account
import server
from cryptography.fernet import Fernet

def test_trash_restore_isolated():
    c,oid,_=account(); other,_,_=account()
    row=c.post('/api/r/leads',json={'data':{'name':'Lixeira teste'}}).json()
    assert c.delete('/api/r/leads/'+row['id']).status_code==200
    assert c.get('/api/r/leads/'+row['id']).status_code==404
    assert c.get('/api/v16/trash').json()[0]['id']==row['id']
    assert other.post('/api/v16/trash/'+row['id'],json={}).status_code==404
    assert c.post('/api/v16/trash/'+row['id'],json={}).status_code==200
    assert c.get('/api/r/leads/'+row['id']).json()['name']=='Lixeira teste'

def test_branding_and_support():
    c,_,_=account();other,_,_=account();adm=admin_account()
    assert c.post('/api/v16/brand',json={'color':'#7652AC','displayName':'Sol A'}).status_code==200
    assert other.get('/api/v16/brand').json().get('displayName','')!='Sol A'
    t=c.post('/api/v16/support',json={'subject':'Teste','message':'Preciso de ajuda'}).json()
    assert other.get('/api/v16/support').json()==[]
    assert adm.post('/api/platform/v16/support/'+t['id'],json={'reply':'Olá, resolvido','closed':True}).status_code==200
    assert c.get('/api/v16/support').json()[0]['reply']=='Olá, resolvido'

def test_deye_mock(monkeypatch):
    import v16
    monkeypatch.setattr(server,'FERNET',Fernet(Fernet.generate_key()))
    c,_,_=account(); other,_,_=account();adm=admin_account()
    assert adm.post('/api/platform/v16/integrations',json={'deyeEnabled':True}).status_code==200
    async def fake(config):
        assert config['appSecret']=='secret-test'
        return [{'id':'123','name':'Usina teste','connectionStatus':'ONLINE','generationPower':1234}]
    monkeypatch.setattr(v16,'fetch_stations',fake)
    assert c.post('/api/v16/deye/connect',json={'appId':'123','appSecret':'secret-test','email':'test@example.com','password':'pass-test','region':'am'}).status_code==200
    assert c.get('/api/v16/deye').json()['stations'][0]['name']=='Usina teste'
    assert 'secret-test' not in c.get('/api/v16/deye').text
    assert other.get('/api/v16/deye').json()['stations']==[]
    assert c.post('/api/v16/deye/disconnect',json={}).status_code==200
    assert c.get('/api/v16/deye').json()['stations']==[]
