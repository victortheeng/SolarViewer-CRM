from helpers_v5 import test_account as account
from module_summary import summarize
import server
import pytest
from fastapi import HTTPException

def test_commission_metrics_exclude_cancelled():
    rows=[{'amount':100,'status':'Pendente','due':'2026-01-01'},
          {'amount':70,'status':'Pago'},{'amount':500,'status':'Cancelado'}]
    assert [x['value'] for x in summarize('commissions',rows,'2026-12-01')]==[3,100,70,1]

def test_financing_metrics_distinguish_approved_and_pending():
    rows=[{'amount':1000,'status':'Em análise'},{'amount':2000,'status':'Aprovado'},
          {'amount':3000,'status':'Liberado'},{'amount':4000,'status':'Recusado'}]
    assert [x['value'] for x in summarize('financings',rows,'2026-12-01')]==[4,1000,2000,3000]

def test_financial_fields_roundtrip():
    c,_,_=account()
    for kind,data in [
        ('commissions',{'name':'Venda A','amount':450,'commissionBase':15000,'commissionPct':3,'settledOn':'2026-12-01','notes':'Conferido'}),
        ('financings',{'name':'Crédito A','amount':10000,'saleAmount':15000,'downPayment':5000,'paymentAmount':300,'installments':60,'rate':2,'submitted':'2026-12-01','status':'Em análise'})]:
        response=c.post('/api/r/'+kind,json={'data':data})
        assert response.status_code==201,response.text
        rid=response.json()['id']
        saved=c.get('/api/r/'+kind+'/'+rid).json()
        for k,v in data.items():assert saved[k]==v

def test_commission_pct_rejects_out_of_range():
    with pytest.raises(HTTPException) as exc:
        server.clean('commissions',{'name':'Venda','amount':10,'commissionPct':101})
    assert exc.value.status_code==422
