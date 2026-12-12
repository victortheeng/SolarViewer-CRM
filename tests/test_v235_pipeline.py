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
    assert c.post(f'/api/v23/leads/{lid}/reactivate',json={}).status_code==409
    assert c.post(f'/api/v23/leads/{lid}/lost',json={'reason':'Teste'}).status_code==409
    assert c.patch(f'/api/r/leads/{lid}',json={'data':{'stage':'Novo lead'}}).status_code==409
    assert phase()=='sold'
    assert c.get('/api/v23/finance').json()['receivable']==2000
    assert c.get('/api/dashboard').json()['pipeline']['Fechado']==1

def test_origin_routes_only_digital_channels_to_traffic():
    c,_,_=account()
    door=record(c,'leads',{'name':'Visita presencial','source':'Porta a porta'})
    normal=[record(c,'leads',{'name':'Lead '+origin,'source':origin}) for origin in ('Instagram','Internet','Site','WhatsApp','Google Ads')]
    board={x['id'] for x in c.get('/api/r/leads?trafficOnly=true').json()}
    pipeline={x['id']:x['pipelineStage'] for x in c.get('/api/v23/pipeline').json()['rows']}
    assert door not in board
    assert pipeline[door]=='initial'
    for origin in ('Indicação','Prospecção presencial','Cliente recorrente','Outros'):
        direct=record(c,'leads',{'name':'Direto '+origin,'source':origin})
        assert direct not in {x['id'] for x in c.get('/api/r/leads?trafficOnly=true').json()}
        assert any(x['id']==direct for x in c.get('/api/v23/pipeline').json()['rows'])
    assert set(normal)<=board
    assert not set(normal)&pipeline.keys()


def test_cannot_confirm_delivery_of_cancelled_or_expired_quote():
    from datetime import timedelta
    from sqlalchemy import text
    import server
    c,oid,_=account()
    lid=record(c,'leads',{'name':'Cliente que não recebeu'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    def quote():
        q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]})
        assert q.status_code==201,q.text
        return q.json()['id']
    cancelled=record(c,'proposals',{'leadId':lid,'kwp':3,'price':2000,'status':'Cancelada'})
    assert c.post(f'/api/v23/proposals/{cancelled}/delivered',json={}).status_code==409
    expired=quote()
    with server.SessionLocal() as d:
        d.execute(text('UPDATE v23_quote_activity SET expires=:expiry WHERE id=:id AND org_id=:org'),{'expiry':server.utc()-timedelta(days=1),'id':expired,'org':oid})
        d.commit()
    assert c.post(f'/api/v23/proposals/{expired}/delivered',json={}).status_code==409
    assert next(x for x in c.get('/api/v23/pipeline').json()['rows'] if x['id']==lid)['pipelineStage']=='initial'
    assert c.post(f'/api/v23/proposals/{expired}/renew',json={}).status_code==200
    assert c.post(f'/api/v23/proposals/{expired}/delivered',json={}).status_code==200


def test_traffic_lead_without_meeting_converts_when_quote_saved():
    c,_,_=account()
    lid=record(c,'leads',{'name':'Contato do site','source':'Site'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    assert lid in {x['id'] for x in c.get('/api/r/leads?trafficOnly=true&leadFilter=active').json()}
    q=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]})
    assert q.status_code==201,q.text
    assert lid not in {x['id'] for x in c.get('/api/r/leads?trafficOnly=true&leadFilter=active').json()}
    assert lid in {x['id'] for x in c.get('/api/r/leads?trafficOnly=true&leadFilter=won').json()}
    assert next(x for x in c.get('/api/v23/pipeline').json()['rows'] if x['id']==lid)['pipelineStage']=='initial'
    assert q.json()['id'] in {x['id'] for x in c.get(f'/api/v23/pipeline/{lid}/proposals').json()}
