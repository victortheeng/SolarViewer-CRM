from helpers_v5 import test_account as account
from test_v17 import record
from fortlev_catalog import PartnerAPI

def test_available_brands_are_tenant_scoped_and_deduplicated(monkeypatch):
    c,oid,_=account();other,_,_=account()
    record(c,'equipment',{'name':'Módulo A','brand':'Ronma','kind':'Módulo','price':500,'stock':10})
    record(c,'equipment',{'name':'Módulo B','brand':'RONMA','kind':'Módulo','price':500,'stock':10})
    record(other,'equipment',{'name':'Outro','brand':'Privada','price':500,'stock':10})
    r=c.put('/api/proposal-policy',json={'excludedBrands':['Marca antiga','marca antiga']})
    assert r.status_code==200,r.text
    assert len(r.json()['excludedBrands'])==1
    brands=c.get('/api/proposal-policy/brands').json()['brands']
    assert {b.casefold() for b in brands}=={'ronma','marca antiga'}
    assert other.get('/api/proposal-policy/brands').json()['brands']==['Privada']
    monkeypatch.setenv('FORTLEV_ORG_ID',oid)
    monkeypatch.setenv('FORTLEV_USERNAME','fake')
    monkeypatch.setenv('FORTLEV_PASSWORD','fake')
    monkeypatch.setattr(PartnerAPI,'pages',lambda self,path,params=None:[{'id':'a','name':'Growatt'},{'id':'b','name':'RONMA'}] if path=='/manufacturer/' else [])
    data=c.get('/api/fortlev/brands').json()
    assert data['status']=='ok' and {b.casefold() for b in data['brands']}=={'growatt','ronma'}
    assert other.get('/api/fortlev/brands').json()=={'brands':[],'status':'not_configured'}
