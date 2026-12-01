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

def test_released_project_financial_link_and_documents(monkeypatch):
    import server
    from io import BytesIO
    from reportlab.pdfgen import canvas
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Cliente'})
    eid=record(c,'equipment',{'name':'Painel','price':500,'stock':10})
    pid,ids=sale(c,lid,eid)
    monkeypatch.setattr(server,'sv_ops_admin_released',lambda d,oid,rid: rid==ids['contracts'])
    assert c.get('/api/operations/'+pid).json()['released']
    assert c.patch('/api/r/engineering/'+ids['engineering'],json={'data':{'status':'Concluído','strings':'2 strings'}}).status_code==200
    purchase=record(c,'purchases',{'name':'Kit','proposalId':pid,'leadId':lid,'amount':800,'status':'Comprado'})
    url=f'/api/operations/{pid}/purchase/{purchase}/payable'
    a=c.post(url,json={});assert a.status_code==200,a.text
    assert c.post(url,json={}).json()==a.json()
    assert other.post(url,json={}).status_code==404
    tx=a.json()['transactionId']
    p=c.get('/api/operations/'+pid).json()
    assert p['finance']['expensesRecorded']==800
    assert p['finance']['purchaseTotal']==800
    assert c.patch('/api/r/purchases/'+purchase,json={'data':{'amount':1}}).status_code==409
    assert c.delete('/api/r/transactions/'+tx).status_code==409
    assert c.post('/api/r/plants',json={'data':{'name':'Usina','proposalId':pid,'status':'Ativa'}}).status_code==409
    b=BytesIO();cv=canvas.Canvas(b);cv.drawString(30,700,'Projeto elétrico');cv.save()
    r=c.post('/api/operations/'+pid+'/documents',data={'category':'Projeto elétrico'},files={'file':('projeto.pdf',b.getvalue(),'application/pdf')})
    assert r.status_code==201,r.text
    url='/api/operations/'+pid+'/documents/'+r.json()['id']
    assert other.get(url).status_code==404 and c.get(url).content==b.getvalue()

def test_field_evidence_and_progress():
    c,_,_=account()
    oid=record(c,'workorders',{'name':'OS teste','status':'Pendente'})
    result=c.post('/api/advanced/field/'+oid,json={'checklist':['Conferência de materiais'],'result':'Conferido','serialNumbers':'INV-123','measurements':'Tensão conferida','extraMaterials':'Conector','incidents':'Sem ocorrências'})
    assert result.status_code==200,result.text
    order=c.get('/api/r/workorders/'+oid).json()
    assert order['status']=='Em execução' and order['serialNumbers']=='INV-123'
    assert order['measurements']=='Tensão conferida'
    assert c.post('/api/advanced/field/'+oid,json={'checklist':[],'result':'OK','complete':True}).status_code==422
