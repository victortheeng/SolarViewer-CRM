from datetime import timedelta
from helpers_v5 import test_account as account
from test_v17 import record
import server


def metrics(c):
    r=c.get('/api/module-summary/proposals');assert r.status_code==200,r.text
    return [(x['label'],x['value']) for x in r.json()['metrics']]


def test_proposal_metrics_count_whole_company_and_distinguish_sale():
    c,oid,_=account();other,_,_=account()
    labels=['Total de propostas','Enviadas','Visualizadas','Vencidas','Vendidas']
    assert metrics(c)==list(zip(labels,[0]*5))
    lead=record(c,'leads',{'name':'Cliente'});eq=record(c,'equipment',{'name':'Módulo','price':500,'stock':20})
    def quote():
        r=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':2,'items':[{'equipmentId':eq,'quantity':4}]});assert r.status_code==201,r.text;return r.json()['id']
    q=quote();old=quote();sold=quote();record(other,'leads',{'name':'Outro'})
    with server.SessionLocal() as d:
        # Expiration is stored independently from creation to support renewal.
        from sqlalchemy import text
        d.execute(text('UPDATE v23_quote_activity SET expires=:expiry WHERE id=:id AND org_id=:org'),{'expiry':server.utc()-timedelta(days=1),'id':old,'org':oid})
        d.commit()
    assert metrics(c)==list(zip(labels,[3,0,0,1,0]))
    link=c.post('/api/v17/quotes/'+q+'/share',json={}).json()['path'];h={'x-quote-token':link.split('#')[1]}
    assert c.post('/api/v23/public/quote/activity?first=true',headers=h).status_code==200
    assert metrics(c)==list(zip(labels,[3,0,1,1,0]))
    assert c.post('/api/v23/proposals/'+q+'/delivered',json={}).status_code==200
    assert c.post('/api/v23/proposals/'+sold+'/sold',json={}).status_code==200
    assert metrics(c)==list(zip(labels,[3,1,1,1,1]))
    assert metrics(other)==list(zip(labels,[0]*5))
    assert c.post('/api/v23/proposals/'+old+'/renew',json={}).status_code==200
    assert metrics(c)==list(zip(labels,[3,1,1,0,1]))
