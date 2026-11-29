from helpers_v5 import test_account as account
from test_v19_stability import create
from datetime import date
import server


def test_bill_candidates_no_automatic_write():
    c,_,_=account()
    r=c.post('/api/v21/bill/text',json={'text':'CONTA DE ENERGIA\nConsumo faturado: 650 kWh\nCEP: 53401-000\nTarifa unitária: R$ 0,95\nConsumo anterior: 500 kWh'})
    assert r.status_code==200,r.text
    x=r.json();assert x['candidates']['consumption']==[650] and x['candidates']['cep']==['53401000']
    assert c.get('/api/r/leads').json()==[]
    assert c.post('/api/v21/bill/text',json={'text':'Consumo faturado: 100 kWh\nConsumo faturado: 200 kWh'}).json()['candidates']['consumption']==[100,200]


def test_kit_stock_and_scope():
    c,_,_=account();other,_,_=account()
    a=create(c,'equipment',{'name':'Módulo','kind':'Módulo','power':550,'price':500,'stock':30})
    b=create(c,'equipment',{'name':'Inversor','kind':'Inversor','power':5000,'price':3000,'stock':2})
    create(other,'equipment',{'name':'Outro','kind':'Módulo','power':550,'price':1,'stock':100})
    r=c.post('/api/v21/kits/suggest',json={'kwp':5.5});assert r.status_code==200,r.text
    x=r.json()['options'][0];assert x['items']==[{'equipmentId':a,'quantity':10},{'equipmentId':b,'quantity':1}] and x['equipmentTotal']==8000
    assert other.post('/api/v21/kits/suggest',json={'kwp':5.5}).json()['options']==[]
    assert c.post('/api/v21/kits/suggest',json={'kwp':500}).json()['options']==[]


def test_finance_price_zero_interest_and_projection():
    c,_,_=account();r=c.post('/api/v21/finance/simulate',json={'investment':12000,'downPayment':2000,'months':10,'monthlyInterestPct':0,'monthlySavings':300,'years':5,'tariffGrowthPct':0,'degradationPct':0,'annualMaintenance':0})
    assert r.status_code==200,r.text
    x=r.json();assert x['installment']==1000 and x['totalPaid']==12000 and x['paybackYears']==3.33 and x['projection'][-1]['net']==6000
    assert c.post('/api/v21/finance/simulate',json={'investment':100,'downPayment':101}).status_code==422


def test_report_filter_and_scope():
    c,_,_=account();other,_,_=account();create(c,'leads',{'name':'A','owner':'Vendedor A'});create(c,'leads',{'name':'B','owner':'Vendedor B'});create(other,'leads',{'name':'C'})
    today=date.today().isoformat();r=c.get('/api/v21/report',params={'start':today,'end':today,'seller':'Vendedor A'});assert r.status_code==200,r.text
    assert r.json()['leads']==1
    assert c.get('/api/v21/report',params={'start':'2020-02-01','end':'2020-01-01'}).status_code==422


def test_solar_provider_failure_and_valid(monkeypatch):
    import v21
    c,_,_=account()
    monkeypatch.setattr(v21,'fetch_power',lambda lat,lon: {'ANN':5.2,**{m:5 for m in v21.MONTHS}})
    r=c.post('/api/v21/irradiance',json={'latitude':-8,'longitude':-35});assert r.status_code==200,r.text
    assert r.json()['hsp']==5.2 and len(r.json()['monthly'])==12
    monkeypatch.setattr(v21,'fetch_power',lambda lat,lon: {'ANN':-999})
    assert c.post('/api/v21/irradiance',json={'latitude':-9,'longitude':-35}).status_code==502


def test_pdf_bill_and_report_exports():
    import io,base64
    from reportlab.pdfgen.canvas import Canvas
    from openpyxl import load_workbook
    from pypdf import PdfReader
    c,_,_=account();b=io.BytesIO();cv=Canvas(b);cv.drawString(50,700,'Consumo faturado: 725 kWh');cv.save()
    r=c.post('/api/v21/bill/file',json={'fileType':'pdf','content':base64.b64encode(b.getvalue()).decode()});assert r.status_code==200,r.text
    assert r.json()['candidates']['consumption']==[725]
    r=c.post('/api/v21/bill/file',json={'fileType':'pdf','content':'YWJjZA=='});assert r.status_code==422
    params={'start':date.today().isoformat(),'end':date.today().isoformat()}
    x=c.get('/api/v21/report/export',params={**params,'format':'xlsx'});assert x.status_code==200;assert load_workbook(io.BytesIO(x.content)).active['A1'].value=='Indicador'
    p=c.get('/api/v21/report/export',params={**params,'format':'pdf'});assert p.status_code==200;assert 'SolarViewer' in PdfReader(io.BytesIO(p.content)).pages[0].extract_text()


def test_revision_preserves_original_and_company():
    c,_,_=account();other,_,_=account();lead=create(c,'leads',{'name':'A'});eq=create(c,'equipment',{'name':'Módulo','price':500,'stock':30})
    payload={'leadId':lead,'kwp':5.5,'items':[{'equipmentId':eq,'quantity':10}]}
    first=c.post('/api/v17/quotes',json=payload);assert first.status_code==201,first.text
    old=first.json()['id'];rev=c.post('/api/v17/quotes',json={**payload,'labor':1000,'revisesId':old});assert rev.status_code==201,rev.text
    assert c.get('/api/v17/quotes/'+rev.json()['id']).json()['revisesId']==old
    assert c.get('/api/v17/quotes/'+old).json()['price']==5000
    otherlead=create(other,'leads',{'name':'B'});othereq=create(other,'equipment',{'name':'Outro','price':10,'stock':30})
    assert other.post('/api/v17/quotes',json={'leadId':otherlead,'kwp':5,'items':[{'equipmentId':othereq,'quantity':1}],'revisesId':old}).status_code==404
    lead2=create(c,'leads',{'name':'C'});assert c.post('/api/v17/quotes',json={**payload,'leadId':lead2,'revisesId':old}).status_code==422


def test_municipality_lookup(monkeypatch,tmp_path):
    import municipios_v21
    p=tmp_path/'municipios.csv';p.write_text('codigo_ibge,nome,latitude,longitude,capital,codigo_uf\n2611606,Recife,-8.05,-34.9,1,26\n',encoding='utf-8')
    x=municipios_v21.find_city('recife','pe',p);assert x[0]['latitude']==-8.05
    c,_,_=account();monkeypatch.setattr(municipios_v21,'find_city',lambda city,uf:x)
    assert c.get('/api/v21/municipality',params={'city':'Recife','uf':'PE'}).json()['uf']=='PE'


def test_stock_adjustment_audit_and_retry():
    c,_,_=account();other,_,_=account();eq=create(c,'equipment',{'name':'Painel','price':100,'stock':10})
    p={'delta':-4,'reason':'Saída para obra','requestId':'stock-operation-00001'}
    a=c.post('/api/v21/stock/'+eq,json=p);b=c.post('/api/v21/stock/'+eq,json=p)
    assert a.status_code==200 and b.status_code==200 and a.json()['stock']==6 and b.json()['stock']==6
    assert c.get('/api/r/equipment/'+eq).json()['stock']==6
    assert c.post('/api/v21/stock/'+eq,json={**p,'delta':-5}).status_code==409
    assert c.post('/api/v21/stock/'+eq,json={**p,'delta':-7,'requestId':'stock-operation-00002'}).status_code==422
    assert other.get('/api/v21/stock/'+eq).status_code==404
    assert len(c.get('/api/v21/stock/'+eq).json())==1


def test_supplier_csv_accepts_power_and_kind():
    c,_,_=account();s=create(c,'suppliers',{'name':'Fornecedor'})
    r=c.post('/api/import/supplier-catalog',json={'supplierId':s,'csvText':'SKU;Nome;Categoria;Potencia;Preco;Estoque\nA;Painel;Módulo;550;450;12\n'})
    assert r.status_code==200,r.text
    x=c.get('/api/r/equipment').json()[0];assert x['power']==550 and x['kind']=='Módulo'


def test_validation_does_not_echo_upload_or_secret():
    c,_,_=account();secret='DO_NOT_RETURN_THIS_VALUE_123456'
    r=c.post('/api/v21/bill/file',json={'fileType':secret,'content':'YWJjZA=='})
    assert r.status_code==422 and secret not in r.text


def test_ambiguous_consumption_not_guessed():
    from v21 import bill_candidates
    assert bill_candidates('Consumo faturado: 1.234 kWh')['consumption']==[1.234,1234]
