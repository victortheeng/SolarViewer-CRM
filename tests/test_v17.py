from helpers_v5 import test_account as account
import io
from PIL import Image

def record(c,k,data):
    r=c.post('/api/r/'+k,json={'data':data});assert r.status_code==201,r.text;return r.json()['id']

def test_catalog_quote_workflow():
    c,_,_=account();other,_,_=account()
    lead=record(c,'leads',{'name':'Cliente solar'})
    eq=record(c,'equipment',{'name':'Painel 550W','price':500,'stock':20,'power':550})
    img=io.BytesIO();Image.new('RGB',(40,40),'purple').save(img,format='PNG')
    assert c.post('/api/v17/catalog/'+eq+'/photo',files={'file':('p.png',img.getvalue(),'image/png')}).status_code==200
    assert other.get('/api/v17/catalog/'+eq+'/photo').status_code==404
    assert c.post('/api/v17/catalog/'+eq+'/photo',files={'file':('p.png',b'invalid','image/png')}).status_code==422
    item=c.get('/api/v17/catalog').json()[0];assert item['hasPhoto'] and item['stock']==20
    payload={'leadId':lead,'kwp':5.5,'items':[{'equipmentId':eq,'quantity':10}], 'labor':1000,'expenses':200,'marginPct':20,'discount':0}
    assert other.post('/api/v17/quotes',json=payload).status_code==404
    assert c.post('/api/v17/quotes',json={**payload,'items':[{'equipmentId':eq,'quantity':21}]}).status_code==422
    r=c.post('/api/v17/quotes',json=payload);assert r.status_code==201,r.text; q=r.json();assert q['price']==7750
    assert c.patch('/api/r/equipment/'+eq,json={'data':{'price':900}}).status_code==200
    assert c.get('/api/v17/quotes/'+q['id']).json()['items'][0]['unitPrice']==500
    assert c.get('/api/proposals/'+q['id']+'/pdf').content.startswith(b'%PDF')
    assert other.get('/api/v17/quotes/'+q['id']).status_code==404
    assert c.post('/api/v17/quotes/'+q['id']+'/handoff',json={}).status_code==409
    assert c.post('/api/v23/proposals/'+q['id']+'/sold',json={}).status_code==200
    r=c.post('/api/v17/quotes/'+q['id']+'/handoff',json={});assert r.status_code==200,r.text
    assert c.post('/api/v17/quotes/'+q['id']+'/handoff',json={}).json()==r.json()
    assert len(c.get('/api/r/contracts').json())==1
    assert len(c.get('/api/r/installations').json())==1
    assert c.get('/api/r/transactions').json()[0]['paid'] is False

def test_readonly_proposal_link():
    c,_,_=account(); lead=record(c,'leads',{'name':'Cliente'});eq=record(c,'equipment',{'name':'Inversor','price':1000,'stock':1})
    q=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':1}]}).json()
    link=c.post('/api/v17/quotes/'+q['id']+'/share',json={}).json()['path']; token=link.rsplit('/',1)[1].removesuffix('.pdf'); headers={'x-quote-token':token}
    assert c.get('/api/v17/public/quote',headers=headers).json()['price']==1000
    assert c.post('/api/v17/public/quote/accept',headers=headers,json={'name':'Cliente','agree':True}).status_code==410
    assert c.get('/api/v17/public/quote/pdf',headers=headers).content.startswith(b'%PDF')
    direct=c.get(link)
    assert direct.status_code==200 and direct.content.startswith(b'%PDF')
    assert direct.headers['content-type']=='application/pdf'
    assert direct.headers['content-disposition'].startswith('inline')
    assert direct.headers['cache-control']=='private, no-store'
    assert c.get('/proposta/'+'x'*48+'.pdf').status_code==401
    assert c.get('/api/r/proposals/'+q['id']).json()['status']=='Enviada'

def test_customer_account():
    c,_,_=account();other,_,_=account();lead=record(c,'leads',{'name':'Cliente','email':'cliente@example.com'});record(c,'installations',{'name':'Instalação privada','leadId':lead})
    r=c.post('/api/v17/client-accounts/'+lead+'/invite',json={});assert r.status_code==200,r.text
    assert other.post('/api/v17/client-accounts/'+lead+'/invite',json={}).status_code==404
    token=r.json()['path'].split('#')[1];password='Senha cliente exemplo 123!'
    r=c.post('/api/v17/client/enroll',json={'token':token,'password':password});assert r.status_code==200,r.text
    assert c.post('/api/v17/client/enroll',json={'token':token,'password':password}).status_code==409
    r=c.post('/api/v17/client/login',json={'code':r.json()['code'],'password':password});assert r.status_code==200,r.text
    headers={'x-client-token':r.json()['token']};assert c.get('/api/v17/client/view',headers=headers).json()['installations'][0]['name']=='Instalação privada'
    assert c.post('/api/v17/client-accounts/'+lead+'/revoke',json={}).status_code==200
    assert c.get('/api/v17/client/view',headers=headers).status_code==401

def test_backup_restore(tmp_path):
    import sqlite3
    from backup_v17 import copy_verified
    src=tmp_path/'source.db';dst=tmp_path/'restored.db'
    with sqlite3.connect(src) as c:c.execute('create table demo (x integer)');c.execute('insert into demo values (123)')
    copy_verified(src,dst)
    with sqlite3.connect(dst) as c:assert c.execute('select x from demo').fetchone()==(123,)
    import pytest
    with pytest.raises(ValueError):copy_verified(src,dst)

def test_work_photo_scope():
    c,_,_=account();other,_,_=account();rid=record(c,'workorders',{'name':'OS exemplo'})
    img=io.BytesIO();Image.new('RGB',(32,32),'blue').save(img,format='PNG')
    r=c.post('/api/v17/work/'+rid+'/photos',files={'file':('ok.png',img.getvalue(),'image/png')});assert r.status_code==200,r.text
    assert c.get('/api/v17/work/'+rid+'/photos/'+r.json()['id']).headers['content-type']=='image/jpeg'
    assert other.get('/api/v17/work/'+rid+'/photos').status_code==404

def test_quote_with_basic_customer_is_atomic_and_idempotent():
    c,_,_=account()
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    payload={'requestId':'quick-customer-test-0001','quickClient':{'name':'Cliente Exemplo','phone':'(81) 99999-1234'},'kwp':3,'consumption':420,'deliveryCity':'Recife - PE','items':[{'equipmentId':eq,'quantity':2}]}
    assert c.post('/api/v17/quotes',json={**payload,'items':[{'equipmentId':eq,'quantity':11}]}).status_code==422
    assert c.get('/api/r/leads').json()==[]
    first=c.post('/api/v17/quotes',json=payload);assert first.status_code==201,first.text
    q=first.json();assert c.post('/api/v17/quotes',json=payload).json()['id']==q['id']
    leads=c.get('/api/r/leads').json();assert len(leads)==1 and leads[0]['id']==q['leadId']
    assert leads[0]['name']=='Cliente Exemplo' and leads[0]['phone']=='(81) 99999-1234'
    assert (leads[0]['city'],leads[0]['state'],leads[0]['consumption'])==('Recife','PE',420)
    assert 'source' not in leads[0]
    assert c.post('/api/v17/quotes',json={**payload,'requestId':'quick-customer-test-0002','leadId':q['leadId']}).status_code==422

def test_linked_proposal_fills_missing_lead_data_and_supports_existing_quotes():
    c,_,_=account()
    lead=record(c,'leads',{'name':'Cliente solar','city':'Olinda','address':'Rua da Aurora'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    payload={'leadId':lead,'kwp':3,'consumption':420,'deliveryCity':'Recife - PE','items':[{'equipmentId':eq,'quantity':2}]}
    r=c.post('/api/v17/quotes',json=payload)
    assert r.status_code==201,r.text
    path='/api/r/leads/'+lead
    profile=c.get(path).json()
    assert profile['city']=='Olinda' and profile['address']=='Rua da Aurora'
    assert not profile.get('state') and profile['consumption']==420
    assert c.get('/api/v17/quotes/'+r.json()['id']).json()['deliveryCity']=='Recife - PE'

    # Simulate a lead saved before the constructor copied fields from proposals.
    assert c.patch(path,json={'data':{'city':'','address':'','consumption':0}}).status_code==200
    profile=c.get(path).json()
    assert (profile['city'],profile['state'],profile['consumption'])==('Recife','PE',420)
    assert c.patch(path,json={'data':{'city':'Olinda','state':'PE','consumption':550}}).status_code==200
    r=c.post('/api/v17/quotes',json=payload)
    assert r.status_code==201,r.text
    profile=c.get(path).json()
    assert (profile['city'],profile['state'],profile['consumption'])==('Olinda','PE',550)
