from helpers_v5 import test_account as account
from regional_grid import grid_reference, municipalities, distributor_candidates
import regional_grid as rg

def test_reference_is_advisory_and_unknown_has_all_choices():
    pe=grid_reference('Paulista','PE',[])
    assert pe['distributors']==['Neoenergia Pernambuco']
    assert pe['recommended']==['Monofásico 220 V','Trifásico 220/380 V']
    assert 'Monofásico 127 V' in pe['options']
    unknown=grid_reference('Cidade','SP',['Distribuidora A','Distribuidora B'])
    assert unknown['recommended']==[] and len(unknown['distributors'])==2
    assert len(unknown['options'])==6

def test_municipality_search_and_grid_api(monkeypatch):
    c,_,_=account()
    monkeypatch.setattr(rg,'municipalities',lambda uf:[{'city':'Paulista','uf':'PE','id':'2610707'},{'city':'Recife','uf':'PE','id':'2611606'}])
    monkeypatch.setattr(rg,'distributor_candidates',lambda code: ['Neoenergia Pernambuco'])
    r=c.get('/api/proposal-grid/municipalities',params={'uf':'PE','q':'paul'})
    assert r.status_code==200 and r.json()['cities'][0]['city']=='Paulista'
    r=c.get('/api/proposal-grid/reference',params={'uf':'PE','city':'Paulista'})
    assert r.status_code==200 and r.json()['recommended']==['Monofásico 220 V','Trifásico 220/380 V']
    assert c.get('/api/proposal-grid/municipalities',params={'uf':'XX'}).status_code==422
    assert c.get('/api/proposal-grid/reference',params={'uf':'PE','city':'Inexistente'}).status_code==200

def test_legacy_regional_preferences_no_longer_saved():
    c,_,_=account()
    r=c.put('/api/proposal-policy',json={'excludedBrands':['Ronma'],'regionalPhases':{'PE':['Monofásico 127 V']}})
    assert r.status_code==200 and r.json()['regionalPhases']=={}
    assert c.get('/api/proposal-policy').json()['excludedBrands']==['Ronma']
