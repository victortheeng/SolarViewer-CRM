from helpers_v5 import test_account as account
from test_v17 import record

def sale(c,lid,eid):
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eid,'quantity':2}]})
    assert q.status_code==201,q.text
    pid=q.json()['id']
    s=c.post('/api/v23/proposals/'+pid+'/sold',json={})
    assert s.status_code==200,s.text
    return pid,s.json()

def test_operations_keeps_two_sales_for_one_customer_separate():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente'})
    eid=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    a,ar=sale(c,lid,eid);b,br=sale(c,lid,eid)
    rows=c.get('/api/operations').json()['projects']
    assert len(rows)==2
    p=c.get('/api/operations/'+a).json()
    assert p['records']['engineering'][0]['id']==ar['engineering']
    assert p['records']['installations'][0]['id']==ar['installations']
    assert p['released'] is False
    assert p['materials'][0]['quantity']==2
    assert other.get('/api/operations/'+a).status_code==404
    assert c.patch('/api/r/engineering/'+ar['engineering'],json={'data':{'status':'Em elaboração'}}).status_code==409
    assert c.post('/api/r/purchases',json={'data':{'name':'Compra','proposalId':a,'leadId':lid,'amount':50,'status':'Comprado'}}).status_code==409
    assert c.delete('/api/r/engineering/'+ar['engineering']).status_code==409
    assert c.get('/api/operations/'+b).json()['records']['engineering'][0]['id']==br['engineering']

def test_manual_operations_remain_available():
    c,_,_=account()
    r=record(c,'engineering',{'name':'Projeto avulso','status':'Pendente'})
    assert c.patch('/api/r/engineering/'+r,json={'data':{'status':'Em elaboração'}}).status_code==200
    x=c.get('/api/operations').json()
    assert x['unlinked']['engineering'][0]['id']==r
