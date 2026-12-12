from datetime import timedelta
from helpers_v5 import test_account as account
from test_v17 import record
import server


def metrics(c):
    r=c.get('/api/module-summary/proposals');assert r.status_code==200,r.text
    return [(x['label'],x['value']) for x in r.json()['metrics']]


def test_proposal_metrics_count_whole_company_and_distinguish_sale():
    c,oid,_=account();other,_,_=account()
    labels=['Total de propostas','Vencidas','Vendidas','Concluídas']
    assert metrics(c)==list(zip(labels,[0]*4))
    lead=record(c,'leads',{'name':'Cliente'});eq=record(c,'equipment',{'name':'Módulo','price':500,'stock':20})
    def quote():
        r=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':2,'items':[{'equipmentId':eq,'quantity':4}]});assert r.status_code==201,r.text;return r.json()['id']
    q=quote();old=quote();sold=quote();record(other,'leads',{'name':'Outro'})
    with server.SessionLocal() as d:
        # Expiration is stored independently from creation to support renewal.
        from sqlalchemy import text
        d.execute(text('UPDATE v23_quote_activity SET expires=:expiry WHERE id=:id AND org_id=:org'),{'expiry':server.utc()-timedelta(days=1),'id':old,'org':oid})
        d.commit()
    assert metrics(c)==list(zip(labels,[3,1,0,1]))
    link=c.post('/api/v17/quotes/'+q+'/share',json={}).json()['path'];h={'x-quote-token':link.rsplit('/',1)[1].removesuffix('.pdf')}
    assert c.post('/api/v23/public/quote/activity?first=true',headers=h).status_code==200
    assert metrics(c)==list(zip(labels,[3,1,0,1]))
    assert c.post('/api/v23/proposals/'+q+'/delivered',json={}).status_code==200
    assert c.post('/api/v23/proposals/'+sold+'/sold',json={}).status_code==200
    assert metrics(c)==list(zip(labels,[3,1,1,2]))
    assert metrics(other)==list(zip(labels,[0]*4))
    assert {x['id'] for x in c.get('/api/r/proposals',params={'proposalFilter':'completed'}).json()}=={old,sold}
    assert c.post('/api/v23/proposals/'+old+'/renew',json={}).status_code==200
    assert metrics(c)==list(zip(labels,[3,0,1,1]))


def test_proposal_pagination_serializes_only_page_and_keeps_search_and_tenant(monkeypatch):
    import json
    c,oid,_=account();other,other_oid,_=account()
    now=server.utc()
    with server.SessionLocal() as d:
        lead=server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Cliente de teste'}));d.add(lead);d.flush()
        rows=[]
        for i in range(240):
            r=server.Record(org_id=oid,kind='proposals',body=json.dumps({'leadId':lead.id,'name':'Proposta especial' if i==0 else 'Proposta comum','status':'Vendida' if i%3==0 else 'Rascunho'}),updated=now+timedelta(seconds=i))
            d.add(r);rows.append(r)
        d.add(server.Record(org_id=other_oid,kind='proposals',body=json.dumps({'name':'Proposta externa','status':'Rascunho'}),updated=now+timedelta(days=1)))
        d.flush()
        expected=[r.id for i,r in sorted(enumerate(rows),key=lambda pair:(pair[0]%3==0,-pair[0]))]
        special=rows[0].id
        d.commit()
    original=server.serialize;calls=[]
    def counted(r):
        if r.kind=='proposals':calls.append(r.id)
        return original(r)
    monkeypatch.setattr(server,'serialize',counted)
    response=c.get('/api/r/proposals',params={'limit':10,'offset':155})
    assert response.status_code==200,response.text
    assert [x['id'] for x in response.json()]==expected[155:165]
    assert all(x['clientName']=='Cliente de teste' for x in response.json())
    assert len(calls)==10
    response=c.get('/api/r/proposals',params={'q':'proposta especial','limit':10})
    assert [x['id'] for x in response.json()]==[special]
    assert len(other.get('/api/r/proposals').json())==1
