import asyncio
import httpx
import pytest
from fastapi import HTTPException
import v16
CFG={'region':'am','appId':'app-test','appSecret':'secret-test','email':'test@example.com','password':'pass-test','companyId':''}

def test_station_rejection_discovers_company(monkeypatch):
    async def fake(client,cfg,path,body,token=None,params=None):
        if path=='account/token':return {'accessToken':'token-test'}
        if path=='station/list':raise HTTPException(502,'Deye [lista de usinas]: HTTP 403.')
        if path=='account/info':return {'orgInfoList':[{'companyId':12345}]}
    monkeypatch.setattr(v16,'deye_call',fake)
    with pytest.raises(HTTPException,match='Company ID: 12345'):asyncio.run(v16.fetch_stations(CFG))

def test_diagnostic_preserves_stage_and_hides_secrets():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(403,json={'success':False,'code':'1234567','msg':'secret-test token-test'}))) as c:
            with pytest.raises(HTTPException) as e:await v16.deye_call(c,CFG,'account/token',{},params={'appId':'app-test'})
            assert 'autenticação' in e.value.detail and 'HTTP 403' in e.value.detail and '1234567' in e.value.detail
            assert 'secret-test' not in e.value.detail and 'token-test' not in e.value.detail and 'app-test' not in e.value.detail
    asyncio.run(run())

def test_company_id_sent_as_integer(monkeypatch):
    async def fake(client,cfg,path,body,token=None,params=None):
        assert body['companyId']==12345 and type(body['companyId']) is int
        return {'accessToken':'token-test'}
    monkeypatch.setattr(v16,'deye_call',fake)
    assert asyncio.run(v16.deye_auth(None,{**CFG,'companyId':'12345'}))=='token-test'

def test_rate_limit_no_company_lookup(monkeypatch):
    async def fake(client,cfg,path,body,token=None,params=None):
        if path=='account/token':return {'accessToken':'token-test'}
        if path=='station/list':raise HTTPException(429,'limite')
        raise AssertionError(path)
    monkeypatch.setattr(v16,'deye_call',fake)
    with pytest.raises(HTTPException) as e:asyncio.run(v16.fetch_stations(CFG))
    assert e.value.status_code==429
