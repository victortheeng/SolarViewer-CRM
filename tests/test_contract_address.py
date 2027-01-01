"""Endereço do cliente obrigatório na documentação do contrato, e pacote da extensão em dia."""
import json, zipfile
from pathlib import Path
import server
from test_v17 import record

LABELS={'Endereço do cliente','CEP do cliente','Cidade e estado do cliente'}
def case(c,oid,**lead):
    lid=record(c,'leads',{'name':'Maria Teste',**lead})
    with server.SessionLocal() as d:
        r=server.Record(org_id=oid,kind='contracts',body=json.dumps({'name':'Contrato','leadId':lid,'value':1000}));d.add(r);d.commit();rid=r.id
    return lid,'/api/sv26/admin/'+rid
def missing(c,base):
    r=c.get(base);assert r.status_code==200,r.text
    return LABELS&set(r.json()['stepPending'][0])

def test_address_required_and_saved_on_lead():
    from helpers_v5 import test_account as account
    c,oid,_=account();other,_,_=account()
    lid,base=case(c,oid)
    assert missing(c,base)==LABELS
    assert c.put(base+'/address',json={'cep':'123'}).status_code==422
    assert c.put(base+'/address',json={'state':'XX'}).status_code==422
    assert c.put(base+'/address',json={'address':'Rua A, 10, Centro'}).status_code==200
    assert missing(c,base)=={'CEP do cliente','Cidade e estado do cliente'}
    full={'address':'Rua A, 10, Centro','cep':'50030230','city':'Recife','state':'pe'}
    assert other.put(base+'/address',json=full).status_code==404
    assert c.put(base+'/address',json=full).status_code==200
    assert missing(c,base)==set() and c.get(base).json()['address']=={**full,'cep':'50030-230','state':'PE'}
    lead=c.get('/api/r/leads/'+lid).json()
    assert lead['address']=='Rua A, 10, Centro' and lead['name']=='Maria Teste'

def test_existing_address_is_enough():
    from helpers_v5 import test_account as account
    c,oid,_=account()
    _,base=case(c,oid,address='Rua B, 20',cep='50030-230',city='Recife',state='PE')
    assert missing(c,base)==set()

def test_extension_package_is_current():
    root=Path(__file__).resolve().parents[1]
    with zipfile.ZipFile(root/'static/extensao-solfacil.zip') as z:
        packed={n.split('/',1)[1]:z.read(n) for n in z.namelist()}
    assert packed=={p.name:p.read_bytes() for p in (root/'extensao-solfacil').iterdir()},'Rode scripts/build_extension.py'
