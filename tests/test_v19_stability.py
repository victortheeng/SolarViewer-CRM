"""Regression tests added before the V19 fixes; always use disposable DB."""
from helpers_v5 import test_account as account
import server


def create(c, kind, data):
    r=c.post('/api/r/'+kind,json={'data':data});assert r.status_code==201,r.text
    return r.json()['id']


def test_cashflow_separates_paid_and_pending():
    c,_,_=account(); other,_,_=account()
    incoming=create(c,'transactions',{'name':'Recebido','type':'Entrada','amount':100,'paid':True})
    pending=create(c,'transactions',{'name':'Previsto','type':'Entrada','amount':500,'paid':False,'status':'Previsto'})
    create(c,'transactions',{'name':'Despesa paga','type':'Saída','amount':40,'paid':True})
    create(c,'transactions',{'name':'Despesa prevista','type':'Saída','amount':70,'paid':False})
    create(c,'transactions',{'name':'Cancelado','type':'Entrada','amount':900,'status':'Cancelado'})
    d=c.get('/api/dashboard').json();assert (d['financeIn'],d['financeOut'],d['financePendingIn'],d['financePendingOut'])==(100,40,500,70)
    assert other.get('/api/dashboard').json()['financeIn']==0
    assert c.patch('/api/r/transactions/'+pending,json={'data':{'paid':True}}).status_code==200
    d=c.get('/api/dashboard').json();assert (d['financeIn'],d['financePendingIn'])==(600,0)


def test_tasks_status_consistent():
    c,_,_=account()
    create(c,'tasks',{'title':'Concluída pelo status','status':'Concluída','due':'2020-01-01'})
    create(c,'tasks',{'title':'Cancelada','status':'Cancelada','due':'2020-01-01'})
    create(c,'tasks',{'title':'Concluída pela caixa','done':True,'due':'2020-01-01'})
    create(c,'tasks',{'title':'Pendente','done':False,'due':'2020-01-01'})
    d=c.get('/api/dashboard').json();assert (d['pendingTasks'],d['tasksDone'],d['tasksCancelled'])==(1,2,1)
    assert [t['title'] for t in d['recentTasks']]==['Pendente']
    assert c.get('/api/advanced/overview').json()['counts']['pendingTasks']==1
    m=c.get('/api/module-summary/tasks').json()['metrics'];assert [x['value'] for x in m]==[4,1,2,1]


def test_invalid_values_rejected_without_saving():
    c,_,_=account()
    for kind,data in [('equipment',{'name':'Negativo','stock':-2}),('equipment',{'name':'Fracionário','stock':1.5}),('equipment',{'name':'Preço inválido','price':-5}),('leads',{'name':'Consumo negativo','consumption':-1}),('tasks',{'title':'Data inválida','due':'2026-02-30'}),('installations',{'name':'Progresso inválido','progress':101}),('leads',{'name':{'bad':'object'}}),('transactions',{'name':'Valor negativo','amount':-100})]:
        r=c.post('/api/r/'+kind,json={'data':data});assert r.status_code==422,(kind,r.text)
    assert c.get('/api/r/equipment').json()==[]


def test_quote_retry_idempotent():
    c,_,_=account();other,_,_=account()
    lead=create(c,'leads',{'name':'Lead'});eq=create(c,'equipment',{'name':'Painel','price':500,'stock':10})
    p={'leadId':lead,'kwp':3,'items':[{'equipmentId':eq,'quantity':2}], 'requestId':'retry-quote-example-0001'}
    a=c.post('/api/v17/quotes',json=p);b=c.post('/api/v17/quotes',json=p)
    assert a.status_code==201 and b.status_code==201 and a.json()['id']==b.json()['id']
    assert len(c.get('/api/r/proposals').json())==1
    assert c.post('/api/v17/quotes',json={**p,'kwp':4}).status_code==409
    assert other.post('/api/v17/quotes',json=p).status_code==404


def test_links_scope_and_webhook_secret():
    c,oid,_=account();other,_,_=account()
    kit=create(other,'kits',{'name':'Kit de outra empresa'});lead=create(c,'leads',{'name':'Lead'})
    assert c.post('/api/r/proposals',json={'data':{'leadId':lead,'kwp':3,'price':100,'kitId':kit}}).status_code==404
    create(c,'webhooks',{'name':'Teste','url':'https://example.org/hook','secret':'test-secret-not-real'})
    assert 'test-secret-not-real' not in c.get('/api/export/my-data.json').text
    assert 'test-secret-not-real' not in c.get('/api/exports/webhooks.csv').text
    with server.SessionLocal() as d:
        d.query(server.User).filter_by(org_id=oid).one().role='seller';d.commit()
    assert c.get('/api/r/webhooks').status_code==403
    assert c.get('/api/module-summary/webhooks').status_code==403
    assert 'webhooks' not in c.get('/api/dashboard').json()['moduleCounts']
    d=c.get('/api/dashboard').json();assert d['financeIn']==d['financePendingIn']==0


def test_plan_limit_on_reactivation_and_owner_protected():
    import uuid
    c,_,_=account()
    def member():
        r=c.post('/api/team',json={'name':'Colaborador','email':uuid.uuid4().hex+'@example.org','password':'Senha-segura-2026!','role':'seller'});assert r.status_code==201,r.text;return r.json()['id']
    first=member();member()
    assert c.patch('/api/team/'+first,json={'active':False}).status_code==200
    member()
    assert c.patch('/api/team/'+first,json={'active':True}).status_code==403
    owner=c.get('/api/auth/me').json()['user']['id']
    assert c.patch('/api/team/'+owner,json={'role':'seller'}).status_code==403


def test_all_resource_crud_and_trash():
    c,_,_=account();other,_,_=account()
    lead=create(c,'leads',{'name':'Cliente teste'})
    for kind,config in server.RESOURCE_CONFIG.items():
        values={'name':'Registro teste','title':'Registro teste','content':'Registro teste','amount':10,'type':'Entrada','leadId':lead,'kwp':5,'price':100,'url':'https://example.org/hook'}
        data={k:values[k] for k in config['required']}
        rid=create(c,kind,data)
        assert c.get('/api/r/'+kind+'/'+rid).status_code==200,kind
        assert other.get('/api/r/'+kind+'/'+rid).status_code==404,kind
        assert c.patch('/api/r/'+kind+'/'+rid,json={'data':data}).status_code==200,kind
        assert c.get('/api/module-summary/'+kind).status_code==200,kind
        assert c.delete('/api/r/'+kind+'/'+rid).status_code==200,kind
        assert c.get('/api/r/'+kind+'/'+rid).status_code==404,kind
        assert c.post('/api/v16/trash/'+rid,json={}).status_code==200,kind
