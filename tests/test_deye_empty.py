import asyncio
import pytest
from fastapi import HTTPException
import v16

CFG={'region':'am','appId':'a','appSecret':'s','email':'e','password':'p','companyId':''}

def run_case(monkeypatch,response,orgs=None,cfg=None):
    async def fake(client,cfg,path,body,token=None,params=None):
        if path=='account/token':return {'success':True,'accessToken':'test-token'}
        if path=='station/list':return response
        if path=='account/info':return {'success':True,'orgInfoList':orgs or []}
        raise AssertionError(path)
    monkeypatch.setattr(v16,'deye_call',fake)
    return asyncio.run(v16.fetch_stations(cfg or CFG.copy()))

def test_empty_explicit_zero(monkeypatch):
    assert run_case(monkeypatch,{'success':True,'total':0})==[]

def test_business_id_hint(monkeypatch):
    with pytest.raises(HTTPException,match='Company ID: 12345'):
        run_case(monkeypatch,{'success':True,'total':0},[{'companyId':12345}])

def test_missing_list_not_assumed_empty(monkeypatch):
    with pytest.raises(HTTPException,match='sem uma lista válida'):
        run_case(monkeypatch,{'success':True,'total':7},cfg={**CFG,'companyId':'12345'})

def test_valid_station_list(monkeypatch):
    assert run_case(monkeypatch,{'success':True,'total':1,'stationList':[{'id':1,'name':'Usina'}]})[0]['id']==1

def test_conflicting_empty_list(monkeypatch):
    with pytest.raises(HTTPException,match='sem uma lista válida'):
        run_case(monkeypatch,{'success':True,'total':5,'stationList':[]})
