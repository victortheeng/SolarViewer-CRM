"""Ofertas no formato real da Loja Solfácil (consulta de 01/01/2027, kit de 6 kWp em PE)."""
import copy
import pytest
from solfacil_kits import brl, watts, network_matches

def offer(inverter='SOLIS', model='S6-GR1P5K', total='R$ 10.980,39', module_w='620 W', panels='10', network='Monofásico', kw='5 kW', inv_sku='600132', amount='1'):
    d=lambda **k:[{'label':a.replace('_',' '),'value':b} for a,b in k.items()]
    return {'description':'Kit de 6.2 kWp','inverter':inverter,'module':'RONMA','total':total,'pix':'R$ 10.321,57','network':network,'structure':'Fibrocimento',
        'items':[{'category':'Inversor','details':d(Quantidade=amount,Potência_nominal=kw,Modelo=model)+[{'label':'Potência máx. entrada','value':'9 kW'}]},
                 {'category':'Módulo','details':d(Quantidade=panels,Potência=module_w,Modelo='RM-620W-182R/132TB')}],
        'skus':[{'sku':'573528','amount':int(panels)},{'sku':inv_sku,'amount':int(amount)}]}
SEL={'power':6,'phase':1,'voltage':'220','city':'Recife - PE','surface':'group:fibro-madeira','system':'On-grid','roofType':'Fibrocimento'}

def test_parsers():
    assert brl('R$ 10.980,39')==10980.39 and brl('R$\xa0678,90')==678.9
    assert brl('10980.39') is None and brl('R$ 0,00') is None and brl(None) is None
    assert watts('720 W')==720 and watts('8.5 kW')==8500 and watts('x') is None

def test_network():
    assert network_matches('Monofásico',1,'220') and network_matches('Monofásico',2,'220')
    assert not network_matches('Monofásico',1,'127') and not network_matches('Monofásico',3,'220')
    assert network_matches('Trifásico 380V',3,'380') and not network_matches('Trifásico 380V',3,'220')

def test_kits_and_quote():
    from helpers_v5 import test_account as account
    from test_v17 import record
    c,_,_=account();other,_,_=account()
    cheap=offer('GOODWE','GW5K',total='R$ 9.000,00',inv_sku='600664')
    body={'selection':SEL,'offers':[offer(),offer(),cheap,offer(module_w='720 W',panels='9',inv_sku='1'),offer(panels='30',inv_sku='2'),offer(network='Trifásico 380V',inv_sku='3'),offer(total='consulte',inv_sku='4')]}
    r=c.post('/api/solfacil/kits',json=body);assert r.status_code==200,r.text
    kits=r.json()['kits'];assert len(kits)==2
    assert {k['supplier'] for k in kits}=={'Solfácil'} and kits[0]['price']==9000 and kits[0]['salePrice']>=9000
    assert kits[0]['power']==6200 and kits[0]['panels']==10
    assert r.json()['hidden']=={'module700':1,'overload':1,'electrical':1,'incomplete':1}
    kid=kits[0]['id'];lead=record(c,'leads',{'name':'Cliente'})
    q={'leadId':lead,'kwp':6,'items':[{'equipmentId':kid,'quantity':1}],'commercialVersion':2,'pricingMode':'cash','systemType':'On-grid','sizingMode':'kwp','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Fibrocimento','fortlevSurface':'group:fibro-madeira'}
    r=c.post('/api/v17/quotes',json=q);assert r.status_code==201,r.text
    saved=c.get('/api/v17/quotes/'+r.json()['id']).json()
    assert saved['equipmentTotal']==9000 and saved['items'][0]['supplier']=='Solfácil' and saved['kwp']==6.2
    r=c.post('/api/fortlev/custom-kit',json={'originalId':kid,'selection':SEL,'items':[{'id':'x','quantity':1}]})
    assert r.status_code==422 and 'Solfácil' in r.text
    lead2=record(other,'leads',{'name':'Outro'})
    assert other.post('/api/v17/quotes',json={**q,'leadId':lead2}).status_code==404

def test_micro_and_three_phase():
    from helpers_v5 import test_account as account
    c,_,_=account()
    micro=offer('ROCKCORE - MICROINVERSOR','MI2S',kw='2.5 kW',amount='2',module_w='720 W',panels='9')
    r=c.post('/api/solfacil/kits',json={'selection':SEL,'offers':[micro]}).json()
    assert r['kits'][0]['components'][0]['name'].startswith('Microinversor ROCKCORE')
    tri=offer(network='Trifásico 380V',module_w='720 W',panels='9')
    r=c.post('/api/solfacil/kits',json={'selection':{**SEL,'phase':3,'voltage':'380'},'offers':[tri]}).json()
    assert len(r['kits'])==1

def test_hybrid_refused():
    from helpers_v5 import test_account as account
    c,_,_=account()
    assert c.post('/api/solfacil/kits',json={'selection':{**SEL,'system':'Híbrido'},'offers':[]}).status_code==422
