from helpers_v5 import test_account as account
from test_v17 import record

def test_new_pipeline_lifecycle_and_isolation():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente funil'})
    def phase():return next(x['pipelineStage'] for x in c.get('/api/v23/pipeline').json()['rows'] if x['id']==lid)
    def move(p):return c.post(f'/api/v23/pipeline/{lid}/move',json={'phase':p})
    assert phase()=='initial'
    assert other.get('/api/v23/pipeline').json()['rows']==[]
    assert other.post(f'/api/v23/pipeline/{lid}/move',json={'phase':'finance-approved'}).status_code==404
    assert move('sold').status_code==422
    assert move('sent').status_code==409
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]});assert q.status_code==201,q.text
    rid=q.json()['id'];assert phase()=='initial'
    assert c.get(f'/api/v23/pipeline/{lid}/proposals').json()[0]['id']==rid
    assert c.post(f'/api/v17/quotes/{rid}/share',json={}).status_code==200;assert phase()=='initial'
    assert c.post(f'/api/v23/proposals/{rid}/delivered',json={}).status_code==200;assert phase()=='sent'
    assert move('finance-rejected').status_code==200;assert phase()=='finance-rejected'
    assert move('finance-approved').status_code==200;assert phase()=='finance-approved'
    assert c.post(f'/api/v23/proposals/{rid}/delivered',json={}).status_code==200;assert phase()=='finance-approved'
    assert c.post(f'/api/v23/leads/{lid}/lost',json={'reason':'Concorrência'}).status_code==200;assert phase()=='lost'
    assert c.post(f'/api/v23/leads/{lid}/reactivate',json={}).status_code==200;assert phase()=='initial'
    assert move('sent').status_code==200;assert phase()=='sent'
    assert c.post(f'/api/v23/proposals/{rid}/sold',json={}).status_code==200;assert phase()=='sold'
    assert move('initial').status_code==409
    assert c.get('/api/v23/finance').json()['receivable']==2000
    assert c.get('/api/dashboard').json()['pipeline']['Fechado']==1
