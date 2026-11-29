from helpers_v5 import test_account as account

def test_demo_catalog():
    c,_,_=account(); other,_,_=account()
    real=c.post('/api/r/equipment',json={'data':{'name':'Equipamento real','price':123,'stock':1}}).json()
    r=c.post('/api/v17/catalog/demo',json={});assert r.status_code==200,r.text
    assert r.json()['added']==16
    catalog=c.get('/api/v17/catalog').json()
    demo=[p for p in catalog if p['name'].startswith('[DEMO]')]
    assert len(demo)==16 and all(p['hasPhoto'] for p in demo)
    assert all(p['price']>0 and p['stock']>0 for p in demo)
    assert not other.get('/api/v17/catalog').json()
    panel=next(p for p in demo if p['kind']=='Módulo' and p['power']==550)
    assert c.get('/api/v17/catalog/'+panel['id']+'/photo').headers['content-type']=='image/jpeg'
    assert other.get('/api/v17/catalog/'+panel['id']+'/photo').status_code==404
    assert c.patch('/api/r/equipment/'+panel['id'],json={'data':{'price':599}}).status_code==200
    assert c.post('/api/v17/catalog/demo',json={}).json()['added']==0
    assert c.get('/api/r/equipment/'+panel['id']).json()['price']==599
    assert c.get('/api/r/equipment/'+real['id']).json()['price']==123
    lead=c.post('/api/r/leads',json={'data':{'name':'Cliente teste'}}).json()
    r=c.post('/api/v17/quotes',json={'leadId':lead['id'],'kwp':5.5,'items':[{'equipmentId':panel['id'],'quantity':10}]})
    assert r.status_code==201,r.text
    assert r.json()['price']==5990
    assert c.get('/api/proposals/'+r.json()['id']+'/pdf').content.startswith(b'%PDF')

    spare=next(p for p in demo if p['kind']=='Cabo')
    assert c.delete('/api/r/equipment/'+spare['id']).status_code==200
    assert c.post('/api/v17/catalog/demo',json={}).json()['added']==0
    assert c.post('/api/v16/trash/'+spare['id'],json={}).status_code==200
