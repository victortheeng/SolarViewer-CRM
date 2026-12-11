from helpers_v5 import test_account as account
import server
from module_summary import summarize

def test_summary_uses_all_company_records_and_updates():
    c,oid,_=account();other,otherid,_=account()
    with server.SessionLocal() as d:
        import json
        for i in range(510):d.add(server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Lead','stage':'Novo lead','value':10,'source':'Internet'})))
        d.add(server.Record(org_id=otherid,kind='leads',body=json.dumps({'name':'Other','value':999999,'source':'Internet'})));d.add(server.Record(org_id=oid,kind='leads',body=json.dumps({'name':'Porta a porta','source':'Porta a porta'})));d.commit()
    assert len(c.get('/api/r/leads').json())==500
    response=c.get('/api/module-summary/leads');assert response.status_code==200,response.text
    assert response.json()['metrics'][0]['value']==510
    assert response.json()['metrics'][1]['value']==510
    r=c.post('/api/r/leads',json={'data':{'name':'Fechado','stage':'Fechado','value':500,'source':'Internet'}});assert r.status_code==201,r.text
    assert c.get('/api/module-summary/leads').json()['metrics'][0]['value']==511
    assert c.get('/api/module-summary/leads').json()['metrics'][2]['value']==0
    c.delete('/api/r/leads/'+r.json()['id']);assert c.get('/api/module-summary/leads').json()['metrics'][0]['value']==510
    assert other.get('/api/module-summary/leads').json()['metrics'][0]['value']==1

def test_every_module_and_paywall():
    c,_,_=account();blocked,_,_=account(active=False)
    for kind in [*server.RESOURCE_CONFIG,'pipeline','team','assistant','monitoring','settings','audit']:
        r=c.get('/api/module-summary/'+kind);assert r.status_code==200,(kind,r.text)
        assert len(r.json()['metrics'])==(6 if kind=='proposals' else 5 if kind=='leads' else 4),kind
    assert blocked.get('/api/module-summary/leads').status_code==402
    assert c.get('/api/module-summary/fake').status_code==404

def test_finance_is_restricted():
    c,oid,_=account()
    with server.SessionLocal() as d:
        u=d.query(server.User).filter_by(org_id=oid).one();u.role='seller';d.commit()
    assert c.get('/api/module-summary/transactions').status_code==403
    assert c.get('/api/module-summary/audit').status_code==403

def test_tasks_and_finance_calculations():
    r=summarize('tasks',[{'done':True,'due':'2026-01-01'},{'done':False,'due':'2026-01-01'}],'2026-11-25')
    assert [m['value'] for m in r]==[2,1,1,1]
    r=summarize('transactions',[{'type':'Entrada','amount':100},{'type':'Saída','amount':40}],'2026-11-25')
    assert [m['value'] for m in r]==[2,100,40,60]
