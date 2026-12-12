from helpers_v5 import test_account as account
from test_v17 import record

def test_free_address_archive_conversion_and_map():
    c,_,_=account();other,_,_=account()
    lid=record(c,'leads',{'name':'Lead 232','source':'Internet','address':'Rua A, 25, Recife - PE','city':'Recife','state':'PE','latitude':-8.05,'longitude':-34.9})
    assert c.patch('/api/r/leads/'+lid,json={'data':{'address':'Rua B, 77, Recife - PE'}}).json()['address']=='Rua B, 77, Recife - PE'
    eq=record(c,'equipment',{'name':'Módulo','price':500,'stock':10})
    quote=c.post('/api/v17/quotes',json={'leadId':lid,'kwp':3,'items':[{'equipmentId':eq,'quantity':4}]})
    assert quote.status_code==201,quote.text
    # Creating a proposal converts the lead, but does not confirm delivery.
    assert c.get('/api/r/leads',params={'leadFilter':'won'}).json()[0]['id']==lid
    assert c.get('/api/r/leads',params={'leadFilter':'active'}).json()==[]
    assert next(x for x in c.get('/api/v23/pipeline').json()['rows'] if x['id']==lid)['pipelineStage']=='initial'
    assert c.post('/api/v23/proposals/'+quote.json()['id']+'/delivered',json={}).status_code==200
    assert c.get('/api/r/leads',params={'leadFilter':'won'}).json()[0]['id']==lid
    assert c.get('/api/r/leads/'+lid).json()['stage']!='Fechado'
    assert c.post('/api/v23/leads/'+lid+'/lost',json={'reason':'Mudança de planos'}).status_code==200
    assert c.get('/api/r/leads',params={'leadFilter':'lost'}).json()[0]['lossReason']=='Mudança de planos'
    metrics=c.get('/api/module-summary/leads').json()['metrics'];assert [(m['label'],m['value']) for m in metrics]==[('Total de leads',1),('Ativos',0),('Agendados',0),('Arquivados',1),('Convertidos',0)]
    assert c.get('/api/v23/lead-map').json()['leads'][0]['id']==lid
    assert other.get('/api/v23/lead-map').json()['leads']==[]
    assert c.post('/api/v23/leads/'+lid+'/reactivate',json={}).status_code==200
    assert c.get('/api/r/leads',params={'leadFilter':'active'}).json()[0]['id']==lid
