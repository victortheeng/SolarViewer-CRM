from helpers_v5 import test_account as account
from test_v17 import record
from io import BytesIO
from pypdf import PdfReader

def test_locked_proposal_and_public_pdf():
    c,_,_=account(); other,_,_=account(); lead=record(c,'leads',{'name':'Cliente original'}); eq=record(c,'equipment',{'name':'Módulo','price':500,'stock':20})
    payload={'leadId':lead,'kwp':5.5,'items':[{'equipmentId':eq,'quantity':10}],'pricingMode':'cash','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Cerâmico'}
    r=c.post('/api/v17/quotes',json=payload);assert r.status_code==201,r.text;rid=r.json()['id'];url='/api/v17/quotes/'+rid;generic='/api/r/proposals/'+rid
    path=c.post(url+'/share',json={}).json()['path'];headers={'x-quote-token':path.rsplit('/',1)[1].removesuffix('.pdf')};public='/api/v17/public/quote/pdf'
    assert other.get(public).status_code==401
    pdf=c.get(public,headers=headers);assert pdf.status_code==200 and pdf.content==c.get('/api/proposals/'+rid+'/pdf').content
    text=' '.join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages);assert 'Monofásico 220 V' in text and 'Válida até' in text
    assert c.post('/api/v17/public/quote/accept',headers=headers,json={'name':'Cliente','agree':True}).status_code==410
    assert c.post('/api/v23/public/quote/activity?first=true',headers=headers).status_code==200
    # Generic approval is no longer supported: the explicit sale endpoint freezes the proposal.
    assert c.patch(generic,json={'data':{'status':'Aprovada'}}).status_code==422
    sold=c.post('/api/v23/proposals/'+rid+'/sold',json={});assert sold.status_code==200,sold.text
    assert c.get(url).json()['locked'] is True
    for status in ['Rascunho','Aprovada','Recusada']:
        assert c.patch(generic,json={'data':{'status':status}}).status_code==409
    assert c.delete(generic).status_code==409
    assert c.post('/api/v17/quotes',json={**payload,'revisesId':rid}).status_code==409
    assert c.post('/api/v23/proposals/'+rid+'/renew',json={}).status_code==409
    assert c.post(url+'/share',json={}).status_code==409
    assert c.patch('/api/r/leads/'+lead,json={'data':{'name':'Novo nome'}}).status_code==200
    assert c.post('/api/v16/brand',json={'displayName':'Nova marca'}).status_code==200
    assert c.get('/api/proposals/'+rid+'/pdf').content==pdf.content
    assert c.get(url).json()['status']=='Vendida'
    assert c.post('/api/v23/proposals/'+rid+'/sold',json={}).json()==sold.json()
    assert c.delete(generic).status_code==409
    assert c.get(public,headers=headers).content==pdf.content
    assert c.delete(url+'/share').status_code==200
    assert c.get(public,headers=headers).status_code==401


def test_sold_proposal_can_be_removed_from_commercial_list_and_restored():
    c,_,_=account();other,_,_=account()
    lead=record(c,'leads',{'name':'Cliente'})
    eq=record(c,'equipment',{'name':'Painel','price':500,'stock':20})
    r=c.post('/api/v17/quotes',json={'leadId':lead,'kwp':5.5,'items':[{'equipmentId':eq,'quantity':10}],'pricingMode':'cash','phases':'Monofásico 220 V','roofType':'Laje'})
    assert r.status_code==201,r.text
    rid=r.json()['id'];base='/api/v23/proposals/'+rid
    assert c.post(base+'/remove-sold',json={}).status_code==409
    sale=c.post(base+'/sold',json={});assert sale.status_code==200,sale.text
    assert other.post(base+'/remove-sold',json={}).status_code==404
    assert c.post(base+'/remove-sold',json={}).status_code==200
    assert c.post(base+'/remove-sold',json={}).status_code==200
    assert rid not in [x['id'] for x in c.get('/api/r/proposals').json()]
    assert rid not in [x['id'] for x in c.get('/api/r/proposals?proposalFilter=sold').json()]
    assert c.get('/api/v17/quotes/'+rid).json()['locked']
    assert c.post(base+'/sold',json={}).json()==sale.json()
    assert rid in [x['id'] for x in c.get('/api/v16/trash').json()]
    restored=c.post('/api/v16/trash/'+rid,json={});assert restored.status_code==200,restored.text
    assert rid in [x['id'] for x in c.get('/api/r/proposals?proposalFilter=sold').json()]
