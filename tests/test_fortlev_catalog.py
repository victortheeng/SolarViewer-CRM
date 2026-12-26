import pytest
from fortlev_catalog import normalize_component, compatible, parse_catalog

def component():
    return {"id":"abc","name":"Inversor","code":"SKU","family":"inverter","manufacturer":{"name":"Marca"},"tech_data":{"output":{"nominal_power":5000,"ac_phases":[1],"ac_nominal_voltages":[220]},"input":{"max_pv_power":7500},"technology":"string"},"erp_infos":[{"distribution_center":"wrong","single_price":1,"available_to_reserve":99,"is_active":True},{"distribution_center":"right","single_price":3000,"available_to_reserve":8,"is_active":True}]}

def test_center_and_price():
    p=normalize_component(component(),"right")
    assert p["price"]==3000 and p["stock"]==8 and p["power"]==5000
    assert p["brand"]=="Marca"

def test_unknown_stock_price_not_invented():
    p=normalize_component(component(),"missing")
    assert p["price"] is None and p["stock"] is None

def test_compatibility():
    p=normalize_component(component(),"right")
    assert compatible(p,1,220,"On-grid",7000)
    assert not compatible(p,3,220,"On-grid",7000)
    assert not compatible(p,1,380,"On-grid",7000)
    assert not compatible(p,1,220,"On-grid",8000)
    assert not compatible(p,1,220,"Híbrido",7000)

def test_excel_catalog():
    import io
    from openpyxl import Workbook
    w=Workbook(); w.active.append(["SKU","Nome","Tipo","Marca","Modelo","Potência W","Preço","Estoque"])
    w.active.append(["A1","Painel","Módulo","X","A",620,500,0])
    b=io.BytesIO();w.save(b)
    assert parse_catalog(b.getvalue())[0]["stock"]==0


def test_official_generation_never_saves_order():
    import httpx
    from fortlev_catalog import PartnerAPI
    seen=[]
    def handler(req):
        seen.append(req)
        if req.url.path.endswith("/user/login"):
            assert req.headers["content-type"].startswith("application/x-www-form-urlencoded")
            assert b"username=test%40example.com" in req.content
            return httpx.Response(200,json={"access_token":"fake-test-token"})
        assert req.headers["authorization"]=="Bearer fake-test-token"
        assert req.url.path=="/api/partner/order/"
        import json
        assert json.loads(req.content)=={"target_power":5,"phase":1,"voltage":"220","brazilian_city":"city","surface":"roof"}
        return httpx.Response(200,json=[])
    a=PartnerAPI("test@example.com","test-password",httpx.MockTransport(handler))
    assert a.candidates(5,1,"220","city","roof")==[]
    assert len(seen)==2 and all(not r.url.path.endswith("/save") for r in seen)

def test_pagination():
    import httpx
    from fortlev_catalog import PartnerAPI
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"fake"})
        page=int(req.url.params["current_page"])
        return httpx.Response(200,json={"docs":[{"id":str(page)}],"page_quantity":2})
    a=PartnerAPI("fake","fake",httpx.MockTransport(handler))
    assert a.pages("/component/",{"distribution_center":"center"})==[{"id":"1"},{"id":"2"}]

def test_kit_total_is_authoritative():
    from fortlev_catalog import kit_candidate
    order={"final_price":9200,"full_price":9500,"pv_kits":[{"power":5.58,"pv_kit_components":[{"component":{"id":"mod","name":"Painel","family":"module"},"quantity":9},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1},{"component":{"id":"rail","name":"Trilho","family":"structure"},"quantity":2}]}]}
    p=kit_candidate(order)
    assert p["price"]==9200 and p["panels"]==9 and len(p["components"])==3
    assert not p["stockVerified"]

def test_api_routes_and_excel_tenant_isolation(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    import io
    from openpyxl import Workbook
    from fortlev_catalog import PartnerAPI
    c,oid,_=account(); other,_,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid);monkeypatch.setenv("FORTLEV_USERNAME","fake");monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def fake_pages(self,path,params=None):
        return {"/brazilian-city/":[{"id":"city","name":"Recife","state_abbreviation":"PE"}],"/surface/":[{"id":"roof","name":"Cerâmico","is_active":True}]}.get(path,[])
    monkeypatch.setattr(PartnerAPI,"pages",fake_pages)
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[{"final_price":5000,"pv_kits":[{"power":5.58,"pv_kit_components":[{"component":{"id":"mod","name":"Painel","family":"module"},"quantity":9},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1}]}]}])
    assert c.get("/api/fortlev/status").json()["configured"]
    assert not other.get("/api/fortlev/status").json()["configured"]
    body={"power":5.5,"phase":1,"voltage":"220","city":"Recife - PE","surface":"roof","system":"On-grid"}
    response=c.post("/api/fortlev/kits",json=body);assert response.status_code==200,response.text
    rid=response.json()[0]["id"]
    for city in ("Recife","Recife/PE","Recife, PE","","endereço sem município"):
        res=c.post("/api/fortlev/kits",json={**body,"city":city})
        assert res.status_code==200,res.text

    assert other.get("/api/fortlev/candidates/"+rid).status_code==404
    assert c.post("/api/fortlev/kits",json={**body,"system":"Híbrido"}).status_code==422
    lead=record(c,"leads",{"name":"Cliente"})
    q={"leadId":lead,"kwp":5.5,"items":[{"equipmentId":rid,"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwp","phases":"Monofásico 220 V","deliveryCity":"Recife - PE","roofType":"Cerâmico","fortlevSurface":"roof"}
    assert c.post("/api/v17/quotes",json={**q,"kwp":8}).status_code==422
    response=c.post("/api/v17/quotes",json=q);assert response.status_code==201,response.text
    saved=c.get("/api/v17/quotes/"+response.json()["id"]).json()
    assert saved["equipmentTotal"]==5000 and saved["panels"]==9 and saved["kwp"]==5.58
    assert len(saved["items"][0]["kitComponents"])==2
    consumption_request={**body,"power":None,"consume":350}
    response=c.post("/api/fortlev/kits",json=consumption_request)
    assert response.status_code==200,response.text
    consumption_id=response.json()[0]["id"]
    cq={**q,"kwp":5.58,"sizingMode":"kwh","consumption":350,"items":[{"equipmentId":consumption_id,"quantity":1}]}
    assert c.post("/api/v17/quotes",json={**cq,"consumption":400}).status_code==422
    response=c.post("/api/v17/quotes",json=cq)
    assert response.status_code==201,response.text
    actual=c.get("/api/v17/quotes/"+response.json()["id"]).json()
    assert actual["kwp"]==5.58 and actual["consumption"]==350 and actual["equipmentTotal"]==5000

    w=Workbook();w.active.append(["SKU","Nome","Tipo","Preço","Estoque"]);w.active.append(["AA","Painel","Módulo",500,20]);b=io.BytesIO();w.save(b)
    files={"file":("catalog.xlsx",b.getvalue(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    response=c.post("/api/fortlev/import-catalog",data={"supplier":"Distribuidor X"},files=files);assert response.status_code==200,response.text
    assert response.json()["added"]==1
    assert c.post("/api/fortlev/import-catalog",data={"supplier":"Distribuidor X"},files=files).json()["updated"]==1
    assert any(x["sku"]=="AA" for x in c.get("/api/v17/catalog").json())
    assert not any(x["sku"]=="AA" for x in other.get("/api/v17/catalog").json())


def test_secure_connect_credentials(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    from cryptography.fernet import Fernet
    import server
    monkeypatch.setattr(server,"FERNET",Fernet(Fernet.generate_key()))
    monkeypatch.delenv("FORTLEV_ORG_ID",raising=False)
    c,oid,_=account();other,_,_=account()
    def login(self):
        self.token="test-only";self.city={"distribution_center":"cd"}
    monkeypatch.setattr(PartnerAPI,"login",login)
    monkeypatch.setattr(PartnerAPI,"pages",lambda self,path,params=None:[{"id":"abc","name":"Painel","code":"SKU","family":"module","erp_infos":[{"distribution_center":"cd","is_active":True,"single_price":123,"available_to_reserve":4}]}])
    response=c.post("/api/fortlev/connect",json={"username":"test@example.com","password":"mock-password"})
    assert response.status_code==200,response.text
    assert response.json()["configured"]
    assert "mock-password" not in response.text
    assert c.get("/api/fortlev/catalog").json()[0]["price"]==123
    assert c.put("/api/proposal-policy",json={"excludedBrands":["Painel"]}).status_code==200
    assert c.get("/api/fortlev/catalog").json()==[]  # existing provider cache must respect new policy
    assert c.put("/api/proposal-policy",json={"excludedBrands":[]}).status_code==200
    assert c.get("/api/fortlev/catalog").json()[0]["price"]==123
    assert not other.get("/api/fortlev/status").json()["configured"]
    with server.SessionLocal() as d:
        assert server.read_secret(d,oid,"fortlev_password")=="mock-password"
        from sqlalchemy import select
        row=d.scalar(select(server.SecretSetting).where(server.SecretSetting.org_id==oid,server.SecretSetting.key=="fortlev_password"))
        assert "mock-password" not in row.encrypted_value
    assert c.delete("/api/fortlev/connect").status_code==200
    assert not c.get("/api/fortlev/status").json()["configured"]


def test_scoped_erp_and_photo():
    p=normalize_component({"id":"m1","name":"Painel","code":"M1","family":"module","manufacturer":"brand-id","image":{"key":"panel.jpg","path":"https://cdn.example.com/panel.jpg"},"tech_data":{"stc":{"p_max":620}},"erp_infos":{"single_price":399.9,"available_to_reserve":0}},"cd",manufacturers={"brand-id":"Fabricante"},scoped=True)
    assert p["price"]==399.9 and p["stock"]==0 and p["power"]==620
    assert p["brand"]=="Fabricante" and p["imageUrl"]=="https://cdn.example.com/panel.jpg" and p["hasPhoto"]

def test_flat_scoped_erp_and_inactive():
    p=normalize_component({"id":"x","name":"Item","family":"dependency","single_price":10.5,"available_to_reserve":12,"is_active":False},"cd",scoped=True)
    assert p["price"]==10.5 and p["stock"]==12 and p["active"] is False
    assert normalize_component({"id":"x","single_price":10,"available_to_reserve":12},"cd")["price"] is None

def test_no_cross_center_or_cost_as_price():
    p=normalize_component({"id":"x","erp_infos":[{"distribution_center":"other","single_price":100,"available_to_reserve":12}],"single_price":10},"cd",scoped=True)
    assert p["price"] is None and p["stock"] is None
    p=normalize_component({"id":"x","erp_infos":{"distribution_center":"cd","cost_price":80,"inventory":15,"reserved":2}},"cd",scoped=True)
    assert p["price"] is None and p["stock"] is None and p["inventory"]==15

def test_merge_catalog_preserves_scoped_values():
    from fortlev_catalog import merge_catalog
    scoped=[{"id":"x","name":"Painel","erp_infos":{"single_price":120,"available_to_reserve":3}}]
    all_rows=[{"id":"x","image":{"path":"/media/photo.jpg","key":"photo"},"manufacturer":"m","erp_infos":[{"distribution_center":"wrong","single_price":1,"available_to_reserve":999}]},{"id":"y","name":"Outro","erp_infos":{"distribution_center":"cd","single_price":20,"available_to_reserve":0}}]
    products=merge_catalog(scoped,all_rows,"cd",{"m":"Marca"})
    assert products[0]["price"]==120 and products[0]["stock"]==3
    assert products[0]["imageUrl"]=="https://fortlevsolar.app/media/photo.jpg" and products[0]["brand"]=="Marca"
    assert products[1]["price"]==20 and products[1]["stock"]==0

def test_image_validation():
    from fortlev_catalog import image_url
    assert image_url({"path":"javascript:alert(1)"}) is None
    assert image_url({"path":"http://cdn.example.com/a.png"}) is None
    assert image_url({"path":"https://user:password@cdn.example.com/a.png"}) is None
    assert image_url({"path":"https://cdn.example.com/a.png"})=="https://cdn.example.com/a.png"


def test_single_products_commercial_join():
    from fortlev_catalog import merge_single_products
    products=[normalize_component({"id":"a","code":"A","name":"Painel"},"cd")]
    rows=[{"component":{"id":"a","code":"A"},"quantity":1,"final_price":345.67,"source_distribution_center":"cd","available_to_reserve":0}]
    result=merge_single_products(products,rows,"cd",{})
    assert result[0]["price"]==345.67 and result[0]["stock"]==0
    assert result[0]["commercialListed"] is True

def test_single_line_quantity_not_stock_and_no_other_cd():
    from fortlev_catalog import merge_single_products
    products=[normalize_component({"id":"a","code":"A","name":"Painel"},"cd")]
    result=merge_single_products(products,[{"component":{"id":"a"},"quantity":2,"final_price":500,"source_distribution_center":"cd"}],"cd",{})
    assert result[0]["price"]==250 and result[0]["stock"] is None
    result=merge_single_products(products,[{"component":{"id":"a"},"quantity":1,"final_price":1,"source_distribution_center":"other","available_to_reserve":99}],"cd",{})
    assert result[0]["price"] is None and result[0]["stock"] is None

def test_flat_single_product_price_and_available():
    from fortlev_catalog import merge_single_products
    p=normalize_component({"id":"a","code":"A","name":"Painel"},"cd")
    result=merge_single_products([p],[{"id":"a","name":"Painel","single_price":120,"available_to_reserve":7}],"cd",{})
    assert result[0]["price"]==120 and result[0]["stock"]==7


def test_catalog_calls_commercial_route_with_login_location(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setenv("FORTLEV_DISTRIBUTION_CENTER","cd")
    def login(self):
        self.token="test-only";self.city={"id":"city","distribution_center":"cd"}
    calls=[]
    def pages(self,path,params=None):
        calls.append((path,params))
        if path=="/component/":return [{"id":"a","name":"Painel","code":"A","family":"module"}]
        if path=="/order/single/list-products":
            assert params=={"distribution_center":"cd","city_id":"city"}
            return [{"component":{"id":"a","code":"A"},"quantity":1,"final_price":321.50,"available_to_reserve":6}]
        return []
    monkeypatch.setattr(PartnerAPI,"login",login)
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    response=c.get("/api/fortlev/catalog?refresh=true")
    assert response.status_code==200,response.text
    assert response.json()[0]["price"]==321.5 and response.json()[0]["stock"]==6
    assert ("/order/single/list-products",{"distribution_center":"cd","city_id":"city"}) in calls

def test_kit_optional_city_and_surface():
    import httpx
    from fortlev_catalog import PartnerAPI
    import json
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test"})
        assert req.url.path=="/api/partner/order/"
        assert json.loads(req.content)=={"target_power":5,"phase":1,"voltage":"127"}
        return httpx.Response(200,json=[])
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    assert a.candidates(5,1,"127",None,None)==[]


def test_kit_images_prefer_official_inverter_and_keep_composition():
    from fortlev_catalog import kit_candidate
    order={"final_price":12345,"freight_value":200,"expiring_date":"2026-12-03","pv_kits":[{"power":5.58,"display_images":[{"path":"https://cdn.example.com/kit.jpg"}],"pv_kit_components":[{"component":{"id":"mod","name":"Painel","family":"module","image":{"path":"https://cdn.example.com/mod.jpg"}},"quantity":9},{"component":{"id":"inv","name":"Inversor","family":"inverter","image":{"path":"https://cdn.example.com/inv.jpg"}},"quantity":1},{"component":{"id":"rail","name":"Trilho","family":"structure"},"quantity":2}]}]}
    p=kit_candidate(order)
    assert p["imageUrl"]=="https://cdn.example.com/inv.jpg"
    assert p["hasPhoto"] and p["imageLabel"]=="Foto do inversor"
    assert p["imageUrls"]==["https://cdn.example.com/inv.jpg","https://cdn.example.com/mod.jpg","https://cdn.example.com/kit.jpg"]
    assert len(p["components"])==3 and p["panels"]==9
    assert p["freight"]==200 and p["price"]==12345

def test_kit_image_fallback_catalogue_and_missing():
    from fortlev_catalog import kit_candidate
    order={"final_price":1000,"pv_kits":[{"power":2,"pv_kit_components":[{"component":{"id":"m","name":"Painel","family":"module"},"quantity":4},{"component":{"id":"i","name":"Inversor","family":"inverter"},"quantity":1}]}]}
    p=kit_candidate(order,{"m":"https://cdn.example.com/m.jpg","i":"javascript:alert(1)"})
    assert p["imageUrl"]=="https://cdn.example.com/m.jpg" and p["imageLabel"]=="Foto do módulo"
    p=kit_candidate(order)
    assert not p["hasPhoto"] and p["imageUrl"] is None


def test_consumption_mode_uses_real_api_consume_without_target_power():
    import httpx,json
    from fortlev_catalog import PartnerAPI,KitRequest
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test"})
        assert json.loads(req.content)=={"voltage":"220","phase":1,"consume":350}
        return httpx.Response(200,json=[])
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    assert a.candidates(None,1,"220",None,None,consume=350)==[]
    assert KitRequest(consume=350,phase=1,voltage="220",system="On-grid").consume==350
    with pytest.raises(ValueError):KitRequest(phase=1,voltage="220",system="On-grid")

def test_consumption_quote_candidate_selection():
    from fortlev_catalog import matches_sizing
    s={"power":None,"consume":350,"phase":1,"voltage":"220","system":"On-grid","city":"Recife - PE","surface":"roof"}
    assert matches_sizing(s,"kwh",5.58,350)
    assert not matches_sizing(s,"kwh",5.58,400)
    assert not matches_sizing(s,"kwp",5.58,350)
    assert matches_sizing({"power":5.5},"kwp",5.5,0)


def test_kit_query_retries_explicit_account_city_without_changing_electrical_config():
    import httpx
    from fortlev_catalog import PartnerAPI,query_kits,matches_sizing
    import json
    calls=[]
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test","brazilian_city":{"id":"account-city"}})
        payload=json.loads(req.content);calls.append(payload)
        if len(calls)==1:return httpx.Response(422,json={"detail":"city required"})
        return httpx.Response(200,json=[])
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    assert query_kits(a,4.85,3,"220",None,None,500)==[]
    assert calls==[{"target_power":4.85,"phase":3,"voltage":"220"},{"target_power":4.85,"phase":3,"voltage":"220","brazilian_city":"account-city"}]
    assert matches_sizing({"power":4.85,"consume":500},"kwh",4.85,500)
    assert not matches_sizing({"power":4.85,"consume":500},"kwh",5,500)

def test_kit_query_reports_upstream_failure():
    import httpx
    from fastapi import HTTPException
    from fortlev_catalog import PartnerAPI,query_kits
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test"})
        return httpx.Response(500,json={"detail":"internal"})
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    with pytest.raises(HTTPException) as err:query_kits(a,4.85,3,"220",None,None)
    assert err.value.status_code==502 and "HTTP 500" in err.value.detail


def test_kit_404_no_match_and_city_retry():
    import httpx,json
    from fortlev_catalog import PartnerAPI,query_kits
    calls=[]
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test","brazilian_city":{"id":"account-city"}})
        calls.append(json.loads(req.content))
        return httpx.Response(404,json={"detail":"Nenhum kit encontrado"})
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    assert query_kits(a,1.94,2,"220",None,"roof")==[]
    assert len(calls)==2
    assert calls[1]=={"target_power":1.94,"phase":2,"voltage":"220","surface":"roof","brazilian_city":"account-city"}

def test_kit_404_unknown_not_treated_as_no_match():
    import httpx
    from fastapi import HTTPException
    from fortlev_catalog import PartnerAPI,query_kits
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test"})
        return httpx.Response(404,json={"detail":"Not Found"})
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    with pytest.raises(HTTPException) as exc:query_kits(a,1.94,2,"220",None,"roof")
    assert exc.value.status_code==422 and "404" in exc.value.detail


def test_surface_scope_and_module_incompatibility():
    from fortlev_catalog import surface_available,surface_module_compatible
    s={"id":"roof","name":"Cerâmico","distribution_centers":["cd1"],"incompatibilities":["m1"]}
    assert surface_available(s,"cd1")
    assert not surface_available(s,"cd2")
    assert not surface_available({**s,"is_active":False},"cd1")
    assert not surface_module_compatible(s,{"components":[{"id":"m1","kind":"Módulo"}]})
    assert surface_module_compatible(s,{"components":[{"id":"m2","kind":"Módulo"}]})

def test_surface_checks_and_complete_proposal_flow(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    from fortlev_catalog import PartnerAPI
    import httpx
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def pages(self,path,params=None):
        self.city={"id":"city","distribution_center":"cd"}
        return [{"id":"good","name":"Cerâmico","distribution_centers":["cd"]},{"id":"wrong","name":"Outro CD","distribution_centers":["other"]},{"id":"bad","name":"Incompatível","distribution_centers":["cd"],"incompatibilities":["mod"]},{"id":"rejected","name":"Recusado","distribution_centers":["cd"]}] if path=="/surface/" else []
    def candidates(self,power,phase,voltage,city,surface,**kwargs):
        if surface=="rejected":
            req=httpx.Request("POST","https://fortlevsolar.app/api/partner/order/")
            raise httpx.HTTPStatusError("error",request=req,response=httpx.Response(404,request=req,json={"detail":"Estrutura não encontrada"}))
        return [{"final_price":5000,"pv_kits":[{"power":2.17,"pv_kit_components":[{"component":{"id":"mod","name":"Painel","family":"module"},"quantity":4},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1}]}]}]
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    monkeypatch.setattr(PartnerAPI,"candidates",candidates)
    body={"power":1.94,"consume":200,"phase":2,"voltage":"220","city":"","surface":"rejected","system":"On-grid"}
    assert {s["id"] for s in c.get("/api/fortlev/surfaces").json()}=={"good","bad","rejected"}
    checks=c.post("/api/fortlev/surfaces/check",json=body)
    assert checks.status_code==200,checks.text
    assert {s["id"]:s["status"] for s in checks.json()["items"]}=={"good":"compatible","bad":"no_match","rejected":"rejected"}
    assert c.post("/api/fortlev/kits",json={**body,"surface":"wrong"}).status_code==422
    assert c.post("/api/fortlev/kits",json={**body,"surface":"bad"}).json()==[]
    assert c.post("/api/fortlev/kits",json=body).status_code==422
    for phase,voltage in [(1,"127"),(1,"220"),(2,"220"),(2,"380"),(3,"220"),(3,"380")]:
        res=c.post("/api/fortlev/kits",json={**body,"surface":"good","phase":phase,"voltage":voltage})
        assert res.status_code==200 and res.json()[0]["selection"]["phase"]==phase and res.json()[0]["selection"]["voltage"]==voltage
    kit=c.post("/api/fortlev/kits",json={**body,"surface":"good"}).json()[0]
    lead=record(c,"leads",{"name":"Cliente fluxo completo","consumption":200})
    q={"leadId":lead,"kwp":1.94,"consumption":200,"items":[{"equipmentId":kit["id"],"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwh","phases":"Bifásico 127/220 V","deliveryCity":"","roofType":"Cerâmico","fortlevSurface":"good"}
    assert c.post("/api/v17/quotes",json={**q,"fortlevSurface":"bad"}).status_code==422
    assert c.post("/api/v17/quotes",json={**q,"phases":"Trifásico 127/220 V"}).status_code==422
    response=c.post("/api/v17/quotes",json=q)
    assert response.status_code==201,response.text
    rid=response.json()["id"]
    saved=c.get("/api/v17/quotes/"+rid).json()
    assert saved["equipmentTotal"]==5000 and saved["kwp"]==2.17 and saved["panels"]==4
    assert c.get("/api/proposals/"+rid+"/pdf").content.startswith(b"%PDF")
    share=c.post("/api/v17/quotes/"+rid+"/share",json={})
    assert share.status_code==200,share.text
    token=share.json()["path"].rsplit('/',1)[1].removesuffix('.pdf')
    assert c.get("/api/v17/public/quote",headers={"x-quote-token":token}).status_code==200
    assert c.get("/api/v17/public/quote/pdf",headers={"x-quote-token":token}).content.startswith(b"%PDF")


def test_roof_groups_no_cross_material_or_fixed_ground():
    from fortlev_catalog import surface_group,group_surfaces
    rows=[{"id":"w3","name":"Fibrocimento Madeira 300 mm"},{"id":"w2","name":"Fibrocimento Madeira 200 mm"},{"id":"m","name":"Fibrocimento Metal 200 mm"},{"id":"l","name":"Laje Lastro"},{"id":"s","name":"Solo Lastro"},{"id":"fixed","name":"Solo Fixo"},{"id":"metal","name":"Telhado Metálico"},{"id":"other","name":"Cerâmico"}]
    assert [surface_group(s) for s in rows]==["group:fibro-madeira","group:fibro-madeira","group:fibro-metal","group:laje","group:solo",None,"group:metalico",None]
    assert [s["id"] for s in group_surfaces(rows,"group:fibro-madeira","cd")]==["w2","w3"]
    assert [s["id"] for s in group_surfaces(rows,"group:solo","cd")]==["s"]

def test_grouped_kit_uses_same_roof_variant_and_persists_actual_surface(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    from fortlev_catalog import PartnerAPI,SurfaceRejected
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def pages(self,path,params=None):
        return [{"id":"w2","name":"Fibrocimento Madeira 200 mm"},{"id":"w3","name":"Fibrocimento Madeira 300 mm"},{"id":"m","name":"Fibrocimento Metal 200 mm"},{"id":"fixed","name":"Solo Fixo"},{"id":"s","name":"Solo Lastro"}] if path=="/surface/" else []
    calls=[]
    def candidates(self,power,phase,voltage,city,surface,**kw):
        calls.append(surface)
        if surface=="w2":raise SurfaceRejected(422,"Estrutura incompatível")
        return [{"final_price":5000,"pv_kits":[{"power":2.17,"pv_kit_components":[{"component":{"id":"mod","name":"Painel","family":"module"},"quantity":4},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1}]}]}]
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    monkeypatch.setattr(PartnerAPI,"candidates",candidates)
    body={"power":1.94,"phase":2,"voltage":"220","system":"On-grid","surface":"group:fibro-madeira"}
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    kit=res.json()[0]
    assert calls==["w2","w3"] and kit["resolvedSurface"]=="w3" and kit["selection"]["surface"]==body["surface"]
    calls.clear()
    assert c.post("/api/fortlev/kits",json={**body,"surface":"group:solo"}).json()[0]["resolvedSurface"]=="s"
    assert calls==["s"]
    lead=record(c,"leads",{"name":"Cliente"})
    q={"leadId":lead,"kwp":1.94,"items":[{"equipmentId":kit["id"],"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwp","phases":"Bifásico 127/220 V","deliveryCity":"","roofType":"Fibrocimento","fortlevSurface":body["surface"]}
    assert c.post("/api/v17/quotes",json={**q,"fortlevSurface":"group:fibro-metal"}).status_code==422
    res=c.post("/api/v17/quotes",json=q)
    assert res.status_code==201,res.text
    saved=c.get("/api/v17/quotes/"+res.json()["id"]).json()
    assert saved["items"][0]["fortlevResolvedSurface"]=="w3"


def test_kit_electrical_commercial_filter():
    from fortlev_catalog import kit_electrical_compatible
    kit={'components':[{'kind':'Inversor','phases':[1],'voltages':[220]},{'kind':'Módulo','power':715,'name':'Módulo 715 Wp'}]}
    assert not kit_electrical_compatible(kit,1,'220')
    kit['components'][1]['power']=620
    kit['components'][1]['name']='Módulo 620 Wp'
    assert kit_electrical_compatible(kit,1,'220')
    assert not kit_electrical_compatible(kit,3,'380')


def test_consumption_kit_never_below_requested_generation(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI, kit_meets_consumption
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def order(n):
        return {"final_price":1000*n,"pv_kits":[{"power":round(n*.62,3),"pv_kit_components":[{"component":{"id":"mod","name":"Painel 620 Wp","family":"module"},"quantity":n},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(12),order(13)])
    body={"power":8.06,"consume":1000,"phase":1,"voltage":"220","city":"","surface":"","system":"On-grid"}
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    assert [k["panels"] for k in res.json()]==[13]
    assert not kit_meets_consumption({"power":7440},1000)
    assert kit_meets_consumption({"power":8060},1000)
    assert kit_meets_consumption({"power":7440},960)
    assert not kit_meets_consumption({"power":7440},960.01)
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(12)])
    assert c.post("/api/fortlev/kits",json=body).json()==[]

def test_v401_comparison_keeps_candidates_beyond_first_six(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def order(i,watts):
        return {"final_price":5000+i*100,"pv_kits":[{"power":round(13*watts/1000,3),"pv_kit_components":[{"component":{"id":"mod-"+str(watts),"name":"Painel "+str(watts)+" Wp","family":"module","tech_data":{"stc":{"p_max":watts}}},"quantity":13},{"component":{"id":"inv-"+str(i),"name":"Inversor","family":"inverter"},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(i,620) for i in range(6)]+[order(6,650),order(7,710)])
    body={"power":8.06,"consume":1000,"phase":1,"voltage":"220","city":"","surface":"","system":"On-grid"}
    old=c.post("/api/fortlev/kits",json=body)
    assert old.status_code==200,old.text
    assert len(old.json())==6
    full=c.post("/api/fortlev/kits",json={**body,"comparison":True})
    assert full.status_code==200,full.text
    kits=full.json()
    assert len(kits)==7
    assert {z["power"] for k in kits for z in k["components"] if z["kind"]=="Módulo"}=={620,650}
    assert all(k["salePrice"]>0 for k in kits)
    from test_v17 import record
    from decimal import Decimal, ROUND_HALF_UP
    rules=c.get("/api/v23/quote-rules").json()
    rules.update(labor=100,laborMode="perPanel",infraPct=10,marginPct=20,financeServicePct=15,taxPct=0)
    res=c.put("/api/v23/quote-rules",json=rules);assert res.status_code==200,res.text
    response=c.post("/api/fortlev/kits",json={**body,"comparison":True,"roofType":"Fibrocimento"})
    assert response.status_code==200,response.text
    selected=response.json()[0];material=Decimal(str(selected["price"]))
    items=[{"equipmentId":selected["id"],"quantity":1}]
    common={"items":items,"roofType":"Fibrocimento"}
    def preview(mode,months=12):
        res=c.post("/api/v17/price-preview",json={**common,"pricingMode":mode,"cardBrand":"Visa","cardMonths":months})
        assert res.status_code==200,res.text
        return Decimal(str(res.json()["price"]))
    cash=preview("cash");assert cash>material and cash==Decimal(str(selected["salePrice"]))
    financed=preview("finance");assert financed==cash+((cash-material)*Decimal(".15")).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
    assert preview("card",12)>preview("card",1)>cash
    lead=record(c,"leads",{"name":"Cliente V401"})
    quote={"leadId":lead,"kwp":8.06,"consumption":1000,"sizingMode":"kwh","commercialVersion":2,"phases":"Monofásico 220 V","systemType":"On-grid","customerPricing":True,**common}
    for mode,expected in (("finance",financed),("card",preview("card",12))):
        res=c.post("/api/v17/quotes",json={**quote,"pricingMode":mode,"deferredFinance":mode=="finance","cardBrand":"Visa","cardMonths":12})
        assert res.status_code==201,res.text
        saved=c.get("/api/v17/quotes/"+res.json()["id"]).json()
        assert Decimal(str(saved["customerTotal"]))==expected
        if mode=="finance":assert Decimal(str(saved["financeOfferTotal"]))==expected



def test_v402_comparison_aggregates_all_power_and_roof_variants(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def pages(self,path,params=None):
        return [{"id":"w2","name":"Fibrocimento Madeira 200 mm"},{"id":"w3","name":"Fibrocimento Madeira 300 mm"},{"id":"m","name":"Fibrocimento Metal 200 mm"}] if path=="/surface/" else []
    def order(watts,phase,voltage,price=8000,variant=""):
        return {"final_price":price,"reference":"ref-"+str(watts)+variant,"pv_kits":[{"power":round(14*watts/1000,3),"pv_kit_components":[{"component":{"id":"module-"+str(watts),"name":"Painel "+str(watts)+" Wp","family":"module","tech_data":{"stc":{"p_max":watts}}},"quantity":14},{"component":{"id":"inv-"+str(phase),"name":"Inversor "+str(phase),"family":"inverter","tech_data":{"output":{"ac_phases":[phase],"ac_nominal_voltages":[int(voltage)]}}},"quantity":1}]}]}
    calls=[]
    def candidates(self,power,phase,voltage,city,surface,**kw):
        calls.append((power,phase,voltage,surface,kw.get("consume")))
        if power is None:return [order(650,phase,voltage,7800)]
        if surface=="w3":return [order(620,phase,voltage,7500,"-cheap"),order(715,phase,voltage,7900)]
        if power==8.06:return [order(600,phase,voltage),order(620,phase,voltage)]
        return [order(620,phase,voltage),order(690,phase,voltage,7600),order(735,phase,voltage,7700)]
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    monkeypatch.setattr(PartnerAPI,"candidates",candidates)
    body={"power":8.06,"consume":1000,"phase":3,"voltage":"380","city":"","surface":"group:fibro-madeira","system":"On-grid","comparison":True,"roofType":"Fibrocimento"}
    def powers(kits):return {z["power"] for k in kits for z in k["components"] if z["kind"]=="Módulo"}
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    kits=res.json()
    assert powers(kits)=={600,620,650,690,715,735}
    assert len(kits)==6
    assert [k["salePrice"] for k in kits]==sorted(k["salePrice"] for k in kits)
    assert {x[3] for x in calls}=={"w2","w3"}
    assert all(x[1:3]==(3,"380") for x in calls)
    assert any(x[0] is None and x[4]==1000 for x in calls)
    best620=next(k for k in kits if 620 in powers([k]))
    assert best620["price"]==7500 and best620["resolvedSurface"]=="w3"
    assert best620["fortlevReference"]=="ref-620-cheap"
    selected=next(k for k in kits if 735 in powers([k]))
    lead=record(c,"leads",{"name":"Cliente V402"})
    quote={"leadId":lead,"kwp":8.06,"consumption":1000,"sizingMode":"kwh","commercialVersion":2,"pricingMode":"cash","phases":"Trifásico 220/380 V","systemType":"On-grid","deliveryCity":"","roofType":"Fibrocimento","fortlevSurface":body["surface"],"items":[{"equipmentId":selected["id"],"quantity":1}]}
    res=c.post("/api/v17/quotes",json=quote)
    assert res.status_code==201,res.text
    saved=c.get("/api/v17/quotes/"+res.json()["id"]).json()
    assert saved["items"][0]["fortlevResolvedSurface"]=="w2"
    calls.clear()
    res=c.post("/api/fortlev/kits",json={**body,"phase":1,"voltage":"220"})
    assert res.status_code==200,res.text
    assert powers(res.json())=={600,620,650,690}
    assert all(x[1:3]==(1,"220") for x in calls)
    calls.clear()
    res=c.post("/api/fortlev/kits",json={**body,"comparison":False})
    assert res.status_code==200,res.text
    assert powers(res.json())=={600,620}
    assert len(calls)==1

def test_v402_partial_supplier_search_does_not_claim_full_availability(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    from fastapi import HTTPException
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    def candidates(self,power,phase,voltage,city,surface,**kw):
        if power!=8.06:raise HTTPException(502,"Consulta adicional indisponível")
        return [{"final_price":8000,"pv_kits":[{"power":8.06,"pv_kit_components":[{"component":{"id":"mod","name":"Painel 620 Wp","family":"module"},"quantity":13},{"component":{"id":"inv","name":"Inversor","family":"inverter"},"quantity":1}]}]}]
    monkeypatch.setattr(PartnerAPI,"candidates",candidates)
    body={"power":8.06,"consume":1000,"phase":1,"voltage":"220","system":"On-grid","comparison":True}
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    assert len(res.json())==1 and res.json()[0]["comparisonPartial"] is True


def test_v403_consumption_search_accepts_other_module_sizes_below_reference(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    from test_v17 import record
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setattr(PartnerAPI,"pages",lambda self,path,params=None:[{"id":"wood","name":"Fibrocimento Madeira 200 mm"}] if path=="/surface/" else [])
    calls=[]
    def order(w,n,phase,voltage):
        return {"final_price":5000+w,"pv_kits":[{"power":w*n/1000,"pv_kit_components":[{"component":{"id":"mod-"+str(w),"name":"Módulo "+str(w)+" Wp","family":"module","tech_data":{"stc":{"p_max":w}}},"quantity":n},{"component":{"id":"inv-"+str(phase),"name":"Inversor teste","family":"inverter","tech_data":{"output":{"ac_phases":[phase],"ac_nominal_voltages":[int(voltage)]}}},"quantity":1}]}]}
    def candidates(self,power,phase,voltage,city,surface,**kw):
        calls.append((power,phase,voltage,surface))
        if power==0:return [order(735,11,phase,voltage),order(620,40,phase,voltage),order(550,10,phase,voltage)]
        if power==7.75:return [order(710,11,phase,voltage),order(650,12,phase,voltage),order(700,11,phase,voltage)]
        if power==8.0:return [order(720,11,phase,voltage),order(670,12,phase,voltage)]
        if power==8.06:return [order(620,13,phase,voltage)]
        if power==8.5:return [order(600,13,phase,voltage)]
        return []
    monkeypatch.setattr(PartnerAPI,"candidates",candidates)
    body={"power":8.06,"consume":1000,"phase":3,"voltage":"380","city":"","surface":"group:fibro-madeira","system":"On-grid","comparison":True,"roofType":"Fibrocimento"}
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    kits=res.json()
    assert {z["power"] for k in kits for z in k["components"] if z["kind"]=="Módulo"}=={600,620,650,670,710,720,735}
    assert all(7750<=k["power"]<=12090 for k in kits)
    assert (0,3,"380","wood") in calls
    assert (7.75,3,"380","wood") in calls
    assert (8.0,3,"380","wood") in calls
    assert all(x[1:]==(3,"380","wood") for x in calls)
    selected=next(k for k in kits if k["power"]==7810)
    lead=record(c,"leads",{"name":"Cliente consumo V403"})
    quote={"leadId":lead,"kwp":8.06,"consumption":1000,"sizingMode":"kwh","commercialVersion":2,"pricingMode":"cash","phases":"Trifásico 220/380 V","systemType":"On-grid","deliveryCity":"","roofType":"Fibrocimento","fortlevSurface":body["surface"],"items":[{"equipmentId":selected["id"],"quantity":1}]}
    res=c.post("/api/v17/quotes",json=quote)
    assert res.status_code==201,res.text
    calls.clear()
    res=c.post("/api/fortlev/kits",json={**body,"phase":1,"voltage":"220"})
    assert res.status_code==200,res.text
    assert {z["power"] for k in res.json() for z in k["components"] if z["kind"]=="Módulo"}=={600,620,650,670}
    assert all(x[1:]==(1,"220","wood") for x in calls)
    calls.clear()
    res=c.post("/api/fortlev/kits",json={**body,"consume":None})
    assert res.status_code==200,res.text
    assert all(x[0] is not None and (x[0]==0 or x[0]>=8.06) for x in calls)
    assert {z["power"] for k in res.json() for z in k["components"] if z["kind"]=="Módulo"}=={620,735}


def test_v403_dc_ac_limit_applies_to_all_phases_and_microinverters():
    from fortlev_catalog import kit_dc_screen, kit_electrical_compatible
    for phase,voltage in ((1,'220'),(2,'220'),(3,'380')):
        module={'kind':'Módulo','name':'Ronma 620 Wp','power':620,'quantity':8}
        inv={'kind':'Inversor','name':'Inversor 3K','power':3000,'quantity':1,'phases':[phase],'voltages':[int(voltage)]}
        kit={'components':[module,inv]}
        assert kit_dc_screen(kit)=='exceeds'
        assert not kit_electrical_compatible(kit,phase,voltage)
        module['quantity']=7
        assert kit_dc_screen(kit)=='ok'
        assert kit_electrical_compatible(kit,phase,voltage)
        inv['maxPvPower']=4200
        assert kit_dc_screen(kit)=='exceeds'
        inv.pop('maxPvPower')
        module.update(power=600,quantity=8)
        inv.update(power=3200)
        assert kit_dc_screen(kit)=='ok'
        inv.update(power=3199)
        assert kit_dc_screen(kit)=='exceeds'
        inv.update(power=3000,quantity=2)
        assert kit_dc_screen(kit)=='ok'
    assert kit_dc_screen({'components':[{'kind':'Módulo','name':'620 Wp','quantity':8},{'kind':'Inversor','name':'Inversor 3 kW','quantity':1}]})=='exceeds'
    assert kit_dc_screen({'power':4960,'components':[{'kind':'Módulo','name':'Painel','quantity':8},{'kind':'Inversor','name':'Modelo sem potência','quantity':1}]})=='unknown'
    micro={'components':[{'kind':'Módulo','power':710,'quantity':4},{'kind':'Inversor','name':'Microinversor 2 kW','power':2000,'quantity':1,'phases':[2],'voltages':[220]}]}
    assert kit_electrical_compatible(micro,2,'220')
    micro['components'][1]['maxPvPower']=2800
    assert not kit_electrical_compatible(micro,2,'220')

def test_v403_supplier_rejects_8_panels_on_3kw(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    def order(n,inv_id,nominal,max_dc):
        return {"final_price":5000+n*100,"pv_kits":[{"power":n*.62,"pv_kit_components":[{"component":{"id":"mod","name":"Ronma 620 Wp","family":"module","tech_data":{"stc":{"p_max":620}}},"quantity":n},{"component":{"id":inv_id,"name":"Inversor","family":"inverter","tech_data":{"output":{"nominal_power":nominal,"ac_phases":[2],"ac_nominal_voltages":[220]},"input":{"max_pv_power":max_dc}}},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(8,"inv3",3000,4500),order(8,"inv4",4000,6000),order(8,"inv5",5000,4800),order(7,"inv3",3000,4500)])
    res=c.post("/api/fortlev/kits",json={"power":4.34,"phase":2,"voltage":"220","system":"On-grid","comparison":True})
    assert res.status_code==200,res.text
    kits=res.json()
    assert {(k["panels"],k["components"][1]["id"]) for k in kits}=={(7,"inv3"),(8,"inv4")}
    assert all(k["dcSizingStatus"]=="ok" for k in kits)
    body={"power":4.96,"consume":600,"phase":2,"voltage":"220","system":"On-grid","comparison":True}
    seven=c.post("/api/fortlev/kits",json={**body,"panelCount":7})
    assert seven.status_code==200,seven.text
    assert seven.json()==[]
    eight=c.post("/api/fortlev/kits",json={**body,"panelCount":8})
    assert eight.status_code==200,eight.text
    assert {(k["panels"],k["components"][1]["id"]) for k in eight.json()}=={(8,"inv4")}


def test_v404_enriches_sparse_orders_by_component_id():
    from fortlev_catalog import kit_candidate, kit_dc_screen, kit_electrical_compatible
    from proposal_policy import allowed_brand
    order={"final_price":5000,"pv_kits":[{"power":4.96,"pv_kit_components":[{"component":{"id":"module-real","name":"Painel","family":"module"},"quantity":8},{"component":{"id":"inv-real","name":"Inversor","family":"inverter"},"quantity":1}]}]}
    specs={"module-real":{"power":620,"brand":"Ronma","model":"R620"},"inv-real":{"power":3000,"brand":"Marca X","maxPvPower":4500,"phases":[1],"voltages":[220]},"different-id":{"power":735,"brand":"Outra marca"}}
    kit=kit_candidate(order,catalog_specs=specs)
    assert kit['components'][0]['power']==620
    assert kit['components'][0]['brand']=='Ronma'
    assert kit['components'][1]['power']==3000
    assert kit_dc_screen(kit)=='exceeds'
    assert not kit_electrical_compatible(kit,1,'220')
    assert not allowed_brand(kit,['module::Ronma'])
    inferred=kit_candidate(order)
    assert inferred['components'][0]['power']==620
    assert inferred['components'][0]['powerSource']=='kit_total'
    assert kit_dc_screen(inferred)=='unknown'

def test_v404_comparison_uses_enriched_specs_before_filtering(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def pages(self,path,params=None):
        if path=="/manufacturer/":return [{"id":"brand-id","name":"Marca oficial"}]
        if path=="/component/all":
            return [{"id":"m-"+str(w),"name":"Painel "+str(w),"family":"module","manufacturer":"brand-id","tech_data":{"stc":{"p_max":w}}} for w in (610,620,650,710)]+[{"id":"i-good","name":"Inversor","family":"inverter","tech_data":{"output":{"nominal_power":6000,"ac_phases":[3],"ac_nominal_voltages":[380]},"input":{"max_pv_power":9000}}},{"id":"i-bad","name":"Inversor","family":"inverter","tech_data":{"output":{"nominal_power":3000,"ac_phases":[3],"ac_nominal_voltages":[380]},"input":{"max_pv_power":4500}}}]
        return []
    def order(w,n,inv):
        return {"final_price":5000+w,"pv_kits":[{"power":w*n/1000,"pv_kit_components":[{"component":{"id":"m-"+str(w),"name":"Painel","family":"module"},"quantity":n},{"component":{"id":inv,"name":"Inversor","family":"inverter"},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(610,13,"i-good"),order(620,13,"i-good"),order(650,12,"i-good"),order(710,11,"i-good"),order(620,13,"i-bad")])
    res=c.post("/api/fortlev/kits",json={"power":8.06,"consume":1000,"phase":3,"voltage":"380","system":"On-grid","comparison":True})
    assert res.status_code==200,res.text
    kits=res.json()
    assert {k['components'][0]['power'] for k in kits}=={610,620,650,710}
    assert all(k['components'][0]['brand']=='Marca oficial' for k in kits)
    assert all(k['components'][1]['id']=='i-good' and k['dcSizingStatus']=='ok' for k in kits)


def test_v405_company_overload_config_and_manufacturer_limit(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    from test_v17 import record
    c,oid,_=account()
    assert c.get("/api/proposal-policy").json()["maxOverloadPct"]==50
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    def order(inv,limit):
        return {"final_price":5000,"pv_kits":[{"power":4.96,"pv_kit_components":[{"component":{"id":"mod","name":"Ronma 620 Wp","family":"module","tech_data":{"stc":{"p_max":620}}},"quantity":8},{"component":{"id":inv,"name":"Inversor 3 kW","family":"inverter","tech_data":{"output":{"nominal_power":3000,"ac_phases":[2],"ac_nominal_voltages":[220]},"input":{"max_pv_power":limit}}},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order("flexible",6000),order("restricted",4500)])
    body={"power":4.96,"consume":640,"phase":2,"voltage":"220","system":"On-grid","comparison":True,"roofType":"Fibrocimento"}
    assert c.post("/api/fortlev/kits",json=body).json()==[]
    for invalid in (-1,101):
        assert c.put("/api/proposal-policy",json={"maxOverloadPct":invalid}).status_code==422
    assert c.put("/api/proposal-policy",json={"maxOverloadPct":70}).status_code==200
    assert c.put("/api/proposal-policy",json={"excludedBrands":[]}).json()["maxOverloadPct"]==70
    res=c.post("/api/fortlev/kits",json=body)
    assert res.status_code==200,res.text
    kits=res.json()
    assert len(kits)==1
    assert kits[0]["components"][1]["id"]=="flexible"
    assert kits[0]["maxOverloadPct"]==70
    lead=record(c,"leads",{"name":"Cliente overload V405"})
    quote={"leadId":lead,"kwp":4.96,"consumption":640,"sizingMode":"kwh","commercialVersion":2,"pricingMode":"cash","phases":"Bifásico 127/220 V","systemType":"On-grid","deliveryCity":"","roofType":"Fibrocimento","items":[{"equipmentId":kits[0]["id"],"quantity":1}]}
    res=c.post("/api/v17/quotes",json=quote)
    assert res.status_code==201,res.text
    assert c.put("/api/proposal-policy",json={"maxOverloadPct":50}).status_code==200
    res=c.post("/api/v17/quotes",json=quote)
    assert res.status_code==422,res.text
    assert "overload" in res.text
    other,_,_=account()
    assert other.get("/api/proposal-policy").json()["maxOverloadPct"]==50


def test_v406_kit_power_must_match_module_composition():
    from fortlev_catalog import kit_candidate
    order={"final_price":7000,"pv_kits":[{"power":12.4,"pv_kit_components":[{"component":{"id":"m","name":"Ronma 620 Wp","family":"module","tech_data":{"stc":{"p_max":620}}},"quantity":20},{"component":{"id":"i","name":"Inversor 10 kW","family":"inverter"},"quantity":1}]}]}
    kit=kit_candidate(order)
    assert kit["power"]==12400 and kit["panels"]==20
    order["pv_kits"][0]["power"]=13.02
    assert kit_candidate(order) is None
    order["pv_kits"][0]["power"]=12.405
    assert kit_candidate(order)["power"]==12400


def test_v406_all_comparison_requests_respect_target_range_and_price(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    monkeypatch.setattr(PartnerAPI,"pages",lambda *a,**kw:[])
    def order(w,n,inv,price):
        return {"final_price":price,"pv_kits":[{"power":w*n/1000,"pv_kit_components":[{"component":{"id":"mod-"+str(w),"name":"Painel "+str(w)+" Wp","family":"module"},"quantity":n},{"component":{"id":"inv-"+str(inv),"name":"Inversor "+str(inv/1000)+" kW","family":"inverter","tech_data":{"output":{"nominal_power":inv,"ac_phases":[3],"ac_nominal_voltages":[380]}}},"quantity":1}]}]}
    monkeypatch.setattr(PartnerAPI,"candidates",lambda *a,**kw:[order(620,19,10000,10000),order(650,19,10000,10500),order(620,18,10000,9000),order(620,40,25000,8000),order(620,19,3000,7000)])
    body={"power":11.78,"consume":1500,"phase":3,"voltage":"380","system":"On-grid","comparison":True,"roofType":"Fibrocimento"}
    r=c.post("/api/fortlev/kits",json=body)
    assert r.status_code==200,r.text
    kits=r.json()
    assert {k["power"] for k in kits}=={11780,12350}
    for k in kits:
        assert k["dcSizingStatus"]=="ok"
        assert abs(k["dcAcRatio"]-k["power"]/10000)<1e-9
        preview=c.post("/api/v17/price-preview",json={"items":[{"equipmentId":k["id"],"quantity":1}],"roofType":"Fibrocimento"})
        assert preview.status_code==200,preview.text
        assert preview.json()["price"]==k["salePrice"]


def test_v413_transient_gateway_retries_identical_payload(monkeypatch):
    import httpx,json
    from fortlev_catalog import PartnerAPI,query_kits
    calls=[]
    def handler(req):
        if req.url.path.endswith("/login"):return httpx.Response(200,json={"access_token":"test"})
        calls.append(json.loads(req.content))
        return httpx.Response(502) if len(calls)==1 else httpx.Response(200,json=[])
    a=PartnerAPI("test","test",httpx.MockTransport(handler))
    monkeypatch.setattr("fortlev_catalog.time.sleep",lambda _:None)
    assert query_kits(a,8.06,1,"220","city","roof")==[]
    assert len(calls)==2 and calls[0]==calls[1]

def test_v413_slow_comparison_returns_finished_orders_without_waiting():
    from fortlev_catalog import bounded_comparison
    from threading import Event
    import time
    release=Event()
    def query(target,surface):
        if target==1:return [{"official":True}]
        release.wait(3)
        return []
    started=time.monotonic()
    try:
        result=list(bounded_comparison([(1,None),(2,None),(3,None)],query,started+.15))
        assert time.monotonic()-started<1
        assert any(row[2]==[{"official":True}] for row in result)
        assert any(row[3] and row[3].status_code==503 for row in result)
    finally:release.set()


def test_custom_kit_individual_prices_and_smaller_generation(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    from fortlev_catalog import PartnerAPI
    c,oid,_=account();other,_,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def login(self):
        self.city={"id":"city","distribution_center":{"id":"center"}}
    monkeypatch.setattr(PartnerAPI,"login",login)
    module={"id":"mod","name":"Painel 620 Wp","family":"module","tech_data":{"stc":{"p_max":620}},"erp_infos":[{"distribution_center":"center","single_price":450,"available_to_reserve":20,"is_active":True}]}
    inv={"id":"inv","name":"Inversor 5 kW","family":"inverter","tech_data":{"output":{"nominal_power":5000,"ac_phases":[1],"ac_nominal_voltages":[220]}},"erp_infos":[{"distribution_center":"center","single_price":1500,"available_to_reserve":5,"is_active":True}]}
    larger={**inv,"id":"inv6","name":"Inversor 6 kW","tech_data":{"output":{"nominal_power":6000,"ac_phases":[1],"ac_nominal_voltages":[220]}},"erp_infos":[{"distribution_center":"center","single_price":1800,"available_to_reserve":5,"is_active":True}]}
    def pages(self,path,params=None):
        return {"/brazilian-city/":[{"id":"city","name":"Recife","state_abbreviation":"PE","distribution_center":{"id":"center"}}],"/component/":[module,inv,larger],"/order/single/list-products":[],"/surface/":[{"id":"roof","name":"Cerâmico","is_active":True}]}.get(path,[])
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    selection={"power":5.58,"consume":720,"phase":1,"voltage":"220","city":"Recife - PE","surface":"","system":"On-grid","roofType":"Cerâmico"}
    lines=[{"id":"mod","quantity":8,"manualPrice":1},{"id":"inv","quantity":1}]
    req={"selection":selection,"items":lines,"freight":100}
    res=c.post("/api/fortlev/custom-kit",json=req);assert res.status_code==200,res.text
    kit=res.json()
    assert kit["customKit"] and kit["panels"]==8 and kit["power"]==4960
    assert kit["price"]==5200 and kit["generationWarning"] and kit["fortlevReference"]==""
    assert kit["components"][0]["unitPrice"]==450
    assert other.get("/api/fortlev/candidates/"+kit["id"]).status_code==404
    assert c.post("/api/fortlev/custom-kit",json={**req,"items":[{"id":"mod","quantity":21},lines[1]]}).status_code==422
    assert c.post("/api/fortlev/custom-kit",json={**req,"items":[{"id":"mod","quantity":0},lines[1]]}).status_code==422
    assert c.post("/api/fortlev/custom-kit",json={**req,"selection":{**selection,"phase":3,"voltage":"380"}}).status_code==422
    lead=record(c,"leads",{"name":"Cliente"})
    q={"leadId":lead,"kwp":5.58,"consumption":720,"items":[{"equipmentId":kit["id"],"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwh","phases":"Monofásico 220 V","deliveryCity":"Recife - PE","roofType":"Cerâmico"}
    res=c.post("/api/v17/quotes",json=q);assert res.status_code==201,res.text
    saved=c.get("/api/v17/quotes/"+res.json()["id"]).json()
    assert saved["panels"]==8 and saved["kwp"]==4.96 and saved["equipmentTotal"]==5200
    assert saved["items"][0]["customKit"] and saved["consumption"]==720

    # The customer's exact case: start with ten modules, then keep eight and
    # replace the inverter with a larger model without generating a new official kit.
    original=c.post("/api/fortlev/custom-kit",json={**req,"items":[{"id":"mod","quantity":10},{"id":"inv","quantity":1}]}).json()
    assert original["panels"]==10
    res=c.post("/api/fortlev/custom-kit",json={**req,"originalId":original["id"],"items":[{"id":"mod","quantity":8},{"id":"inv6","quantity":1}]})
    assert res.status_code==200,res.text
    edited=res.json()
    assert edited["panels"]==8 and edited["power"]==4960 and edited["price"]==5500
    assert [(x["id"],x["quantity"]) for x in edited["components"]]==[("mod",8),("inv6",1)]
    assert edited["generationWarning"] and edited["customKit"]
    res=c.post("/api/v17/quotes",json={**q,"items":[{"equipmentId":edited["id"],"quantity":1}]})
    assert res.status_code==201,res.text
    saved=c.get("/api/v17/quotes/"+res.json()["id"]).json()
    assert saved["panels"]==8 and saved["kwp"]==4.96 and saved["equipmentTotal"]==5500

    # Authorized custom unit costs override a real catalog price; freight is retained.
    edit={"selection":selection,"originalId":edited["id"],"items":[{"id":"mod","quantity":8,"overridePrice":400},{"id":"inv6","quantity":1}]}
    res=c.post("/api/fortlev/custom-kit",json=edit);assert res.status_code==200,res.text
    assert res.json()["price"]==5100 and res.json()["freight"]==100
    assert res.json()["components"][0]["catalogUnitPrice"]==450 and res.json()["components"][0]["priceSource"]=="override"
    assert c.post("/api/fortlev/custom-kit",json={**edit,"items":[{"id":"mod","quantity":8,"overridePrice":-5},edit["items"][1]]}).status_code==422

    from fastapi.testclient import TestClient
    import server,uuid
    own={"selection":selection,"external":True,"items":[{"id":"external-m","name":"Painel 620 Wp","kind":"Módulo","quantity":8,"manualPrice":320},{"id":"external-i","name":"Inversor 5 kW","kind":"Inversor","quantity":1,"manualPrice":1400}]}
    prior=c.post("/api/fortlev/custom-kit",json=own);assert prior.status_code==200,prior.text
    assert prior.json()["price"]==3960 and prior.json()["externalKit"] and prior.json()["supplier"]=="Fornecedor externo"
    for role in ("admin","seller","manager"):
        email=uuid.uuid4().hex+"@example.com";password="V429-test-password!"
        with server.SessionLocal() as d:
            d.add(server.User(org_id=oid,name=role,email=email,password=server.PH.hash(password),role=role));d.commit()
        actor=TestClient(server.app);login_response=actor.post("/api/auth/login",json={"email":email,"password":password});assert login_response.status_code==200,login_response.text
        actor.headers["x-csrf-token"]=login_response.json()["csrf"]
        result=actor.post("/api/fortlev/custom-kit",json=edit)
        if role=="admin":
            assert result.status_code==200,result.text
            assert result.json()["price"]==5100
            assert actor.post("/api/fortlev/custom-kit",json={**edit,"originalId":""}).status_code==200
            external=actor.post("/api/fortlev/custom-kit",json=own);assert external.status_code==200,external.text
            assert external.json()["price"]==3960
            admin_lead=record(actor,"leads",{"name":"Cliente do gerente"})
            saved_response=actor.post("/api/v17/quotes",json={**q,"leadId":admin_lead,"items":[{"equipmentId":external.json()["id"],"quantity":1}]})
            assert saved_response.status_code==201,saved_response.text
            snap=c.get("/api/v17/quotes/"+saved_response.json()["id"]).json()
            assert snap["items"][0]["externalKit"] and snap["equipmentTotal"]==3960
        else:
            assert result.status_code==403,result.text
            assert actor.post("/api/fortlev/custom-kit",json=own).status_code==403
            catalog=actor.get("/api/fortlev/custom-catalog",params={"city":"Recife - PE"})
            assert catalog.status_code==200,catalog.text
            assert all("price" not in p and "unitPrice" not in p and p["priced"] for p in catalog.json())
            own_lead=record(c,"leads",{"name":"Cliente da carteira "+role,"owner":role})
            assert actor.get("/api/r/leads/"+own_lead).status_code==200
            material={"selection":selection,"originalId":edited["id"],"items":[{"id":"mod","quantity":7},{"id":"inv6","quantity":1}]}
            changed=actor.post("/api/fortlev/custom-kit",json=material);assert changed.status_code==200,changed.text
            kit=changed.json()
            assert kit["panels"]==7 and kit["priced"] and "price" not in kit and "freight" not in kit
            assert all(not any(k in line for k in ("price","unitPrice","catalogUnitPrice","priceSource","priceChangedBy")) for line in kit["components"])
            assert c.get("/api/fortlev/candidates/"+kit["id"]).json()["price"]==5050
            assert actor.post("/api/fortlev/custom-kit",json={**material,"freight":0}).status_code==403
            assert actor.post("/api/fortlev/custom-kit",json={**material,"originalId":""}).status_code==403
            saved_response=actor.post("/api/v17/quotes",json={**q,"leadId":own_lead,"items":[{"equipmentId":kit["id"],"quantity":1}]})
            assert saved_response.status_code==201,saved_response.text
            assert c.get("/api/v17/quotes/"+saved_response.json()["id"]).json()["equipmentTotal"]==5050
            ext_edit={"selection":selection,"originalId":prior.json()["id"],"external":True,"items":[{"id":"external-m","quantity":7},{"id":"external-i","quantity":1}]}
            ext=actor.post("/api/fortlev/custom-kit",json=ext_edit);assert ext.status_code==200,ext.text
            assert ext.json()["panels"]==7 and "price" not in ext.json()
            assert c.get("/api/fortlev/candidates/"+ext.json()["id"]).json()["price"]==3640
            assert actor.post("/api/fortlev/custom-kit",json={**ext_edit,"items":ext_edit["items"]+[{"id":"unknown","quantity":1}]}).status_code==403


def test_v427_catalog_falls_back_to_account_center_when_destination_unresolved(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv("FORTLEV_ORG_ID",oid)
    monkeypatch.setenv("FORTLEV_USERNAME","fake")
    monkeypatch.setenv("FORTLEV_PASSWORD","fake")
    def login(self):
        self.city={"id":"account-city","distribution_center":{"id":"center"}}
    monkeypatch.setattr(PartnerAPI,"login",login)
    module={"id":"mod","name":"Painel 620 Wp","family":"module","tech_data":{"stc":{"p_max":620}},"erp_infos":[{"distribution_center":"center","single_price":450,"available_to_reserve":20}]}
    inv={"id":"inv","name":"Inversor 6 kW","family":"inverter","tech_data":{"output":{"nominal_power":6000,"ac_phases":[1],"ac_nominal_voltages":[220]}},"erp_infos":[{"distribution_center":"center","single_price":1800,"available_to_reserve":5}]}
    calls=[]
    def pages(self,path,params=None):
        calls.append((path,params))
        return {"/component/":[module,inv],"/brazilian-city/":[]}.get(path,[])
    monkeypatch.setattr(PartnerAPI,"pages",pages)
    res=c.get("/api/fortlev/custom-catalog",params={"city":"Recife - PE"})
    assert res.status_code==200,res.text
    assert len(res.json())==2 and all(p["regionalConfirmed"] is False for p in res.json())
    assert ("/order/single/list-products",{"distribution_center":"center","city_id":"account-city"}) in calls
    selection={"power":4.96,"phase":1,"voltage":"220","city":"Recife - PE","surface":"","system":"On-grid","roofType":"Cerâmico"}
    res=c.post("/api/fortlev/custom-kit",json={"selection":selection,"items":[{"id":"mod","quantity":8},{"id":"inv","quantity":1}],"freight":100})
    assert res.status_code==200,res.text
    assert res.json()["panels"]==8 and res.json()["price"]==5500
    assert res.json()["stockVerified"] is False and res.json()["regionalConfirmed"] is False


def test_v429_external_kit_without_fortlev_credentials(monkeypatch):
    from helpers_v5 import test_account as account
    from test_v17 import record
    from fortlev_catalog import PartnerAPI
    c,oid,_=account();other,_,_=account()
    monkeypatch.delenv("FORTLEV_ORG_ID",raising=False)
    def unavailable(*args,**kwargs):
        raise AssertionError("External kit must not call the Fortlev API")
    monkeypatch.setattr(PartnerAPI,"login",unavailable)
    assert c.get("/api/fortlev/status").json()["configured"] is False
    selection={"power":4.96,"consume":640,"phase":1,"voltage":"220","city":"Recife - PE","surface":"group:fibro-madeira","system":"On-grid","roofType":"Fibrocimento"}
    items=[{"id":"external-panel","name":"Painel 620 Wp","kind":"Módulo","quantity":8,"manualPrice":320},{"id":"external-inverter","name":"Inversor 5 kW","kind":"Inversor","quantity":1,"manualPrice":1400}]
    request={"external":True,"selection":selection,"items":items}
    res=c.post("/api/fortlev/custom-kit",json=request);assert res.status_code==200,res.text
    kit=res.json();assert kit["price"]==3960 and kit["externalKit"] and kit["stockVerified"] is False
    assert other.get("/api/fortlev/candidates/"+kit["id"]).status_code==404
    assert other.post("/api/fortlev/custom-kit",json={**request,"originalId":kit["id"]}).status_code==404
    lead=record(c,"leads",{"name":"Cliente sem integração"})
    q={"leadId":lead,"kwp":4.96,"consumption":640,"items":[{"equipmentId":kit["id"],"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwh","phases":"Monofásico 220 V","deliveryCity":"Recife - PE","roofType":"Fibrocimento","fortlevSurface":"group:fibro-madeira"}
    saved=c.post("/api/v17/quotes",json=q);assert saved.status_code==201,saved.text
    snap=c.get("/api/v17/quotes/"+saved.json()["id"]).json()
    assert snap["items"][0]["externalKit"] and snap["items"][0]["supplier"]=="Fornecedor externo"
    assert snap["equipmentTotal"]==3960
    # Once saved, the quote is independent of the temporary supplier candidate.
    import server
    with server.SessionLocal() as d:
        table=server.Base.metadata.tables['fortlev_quote_candidate']
        d.execute(table.delete().where(table.c.id==kit['id']));d.commit()
    rid=saved.json()['id']
    changed=c.post('/api/v17/quotes',json={**q,'revisesId':rid,'requestId':'v449-edit-manual-kit-0001','manualKwp':3.5,'manualGeneration':490,'manualPrice':9999})
    assert changed.status_code==201,changed.text
    assert changed.json()['id']==rid and changed.json()['kwp']==3.5 and changed.json()['estimatedGeneration']==490 and changed.json()['price']==9999
    assert len(c.get('/api/r/proposals').json())==1
    snap=c.get('/api/v17/quotes/'+rid).json()
    assert snap['items'][0]['kitComponents'][0]['quantity']==8
    reopened=c.post('/api/fortlev/custom-kit',json={**request,'proposalId':rid,'originalId':kit['id']})
    assert reopened.status_code==200,reopened.text
    discounted=c.post('/api/v17/quotes/'+rid+'/discount',json={'percent':5})
    assert discounted.status_code==200,discounted.text
    assert discounted.json()['id']==rid and discounted.json()['price']==9499.05
    assert len(c.get('/api/r/proposals').json())==1
    from pypdf import PdfReader
    from io import BytesIO
    pdf=c.get('/api/proposals/'+rid+'/pdf')
    assert pdf.status_code==200,pdf.text
    text=' '.join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    assert '3,50 kWp' in text and '490 kWh' in text



def test_v449_own_kit_manual_values_and_low_generation_do_not_block():
    from helpers_v5 import test_account as account
    from test_v17 import record
    from io import BytesIO
    from pypdf import PdfReader
    c,_,_=account()
    selection={'power':12.4,'consume':1600,'phase':1,'voltage':'220','city':'Recife - PE','surface':'group:fibro-madeira','system':'On-grid','roofType':'Fibrocimento'}
    items=[{'id':'own-module','name':'Modelo personalizado ABC','kind':'Módulo','quantity':2,'power':730,'manualPrice':321.5},
           {'id':'own-inverter','name':'Inversor escolhido XYZ','kind':'Inversor','quantity':1,'power':500,'manualPrice':456.7}]
    kit=c.post('/api/fortlev/custom-kit',json={'external':True,'selection':selection,'items':items})
    assert kit.status_code==200,kit.text
    k=kit.json()
    assert k['generationWarning'] and k['dcSizingStatus']=='manual_review' and k['power']==1460
    assert k['components'][0]['name']=='Modelo personalizado ABC'
    assert k['components'][1]['power']==500 and k['components'][1]['unitPrice']==456.7
    lead=record(c,'leads',{'name':'Cliente livre'})
    q={'leadId':lead,'kwp':12.4,'consumption':1600,'items':[{'equipmentId':k['id'],'quantity':1}],'commercialVersion':2,'pricingMode':'cash','systemType':'On-grid','sizingMode':'kwh','phases':'Monofásico 220 V','deliveryCity':'Recife - PE','roofType':'Fibrocimento','fortlevSurface':'group:fibro-madeira','manualKwp':1.46,'manualGeneration':188,'manualPrice':3499}
    r=c.post('/api/v17/quotes',json=q)
    assert r.status_code==201,r.text
    rid=r.json()['id']
    assert r.json()['kwp']==1.46 and r.json()['estimatedGeneration']==188 and r.json()['price']==3499
    assert c.get('/api/v17/quotes/'+rid).json()['technicalReviewRequired']
    pdf=c.get('/api/proposals/'+rid+'/pdf')
    assert pdf.status_code==200,pdf.text
    txt=' '.join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    assert '1,46 kWp' in txt and '188 kWh' in txt and 'Modelo personalizado ABC' in txt and 'Inversor escolhido XYZ' in txt


def test_v449_reuses_recent_supplier_queries_but_explicit_refresh_is_live(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    c,oid,_=account()
    monkeypatch.setenv('FORTLEV_ORG_ID',oid)
    monkeypatch.setenv('FORTLEV_USERNAME','fake')
    monkeypatch.setenv('FORTLEV_PASSWORD','fake')
    calls=[]
    monkeypatch.setattr(PartnerAPI,'pages',lambda *args,**kwargs:[])
    def candidates(self,power,phase,voltage,city,surface,**kwargs):
        calls.append((power,phase,voltage,city,surface,kwargs.get('consume')))
        return [{'final_price':8000,'pv_kits':[{'power':4.96,'pv_kit_components':[{'component':{'id':'mod','name':'Painel 620 Wp','family':'module','tech_data':{'stc':{'p_max':620}}},'quantity':8},{'component':{'id':'inv','name':'Inversor 5 kW','family':'inverter','tech_data':{'output':{'nominal_power':5000,'ac_phases':[phase],'ac_nominal_voltages':[int(voltage)]}}},'quantity':1}]}]}]
    monkeypatch.setattr(PartnerAPI,'candidates',candidates)
    body={'power':4.96,'phase':1,'voltage':'220','system':'On-grid','comparison':True,'reuseRecent':True}
    a=c.post('/api/fortlev/kits',json=body);assert a.status_code==200,a.text
    assert a.json() and calls
    count=len(calls)
    b=c.post('/api/fortlev/kits',json=body);assert b.status_code==200,b.text
    assert len(calls)==count
    assert a.json()[0]['price']==b.json()[0]['price']
    assert a.json()[0]['id']!=b.json()[0]['id']
    d=c.post('/api/fortlev/kits',json={**body,'reuseRecent':False});assert d.status_code==200,d.text
    assert len(calls)==2*count
    e=c.post('/api/fortlev/kits',json={**body,'voltage':'127'});assert e.status_code==200,e.text
    assert len(calls)>2*count


def test_v452_monophase_consumption_600_650_700_and_no_match(monkeypatch):
    from helpers_v5 import test_account as account
    from fortlev_catalog import PartnerAPI
    import math
    c,oid,_=account()
    monkeypatch.setenv('FORTLEV_ORG_ID',oid)
    monkeypatch.setenv('FORTLEV_USERNAME','fake')
    monkeypatch.setenv('FORTLEV_PASSWORD','fake')
    monkeypatch.setattr(PartnerAPI,'pages',lambda *a,**kw:[])
    calls=[]
    def order(watts,quantity):
        return {'final_price':8000,'pv_kits':[{'power':quantity*watts/1000,'pv_kit_components':[{'component':{'id':'mod-'+str(watts),'name':f'Painel {watts} Wp','family':'module','tech_data':{'stc':{'p_max':watts}}},'quantity':quantity},{'component':{'id':'inv','name':'Inversor string 5 kW','family':'inverter','tech_data':{'output':{'nominal_power':5000,'ac_phases':[1],'ac_nominal_voltages':[220]}}},'quantity':1}]}]}
    def candidates(self,power,phase,voltage,city,surface,**kw):
        calls.append((power,phase,voltage,kw.get('consume')))
        return [order(650,9),order(710,9)]
    monkeypatch.setattr(PartnerAPI,'candidates',candidates)
    for consumption in (600,650,700):
        body={'power':round(math.ceil(consumption/80)*.62,3),'consume':consumption,'phase':1,'voltage':'220','system':'On-grid','comparison':True,'reuseRecent':True}
        res=c.post('/api/fortlev/kits',json=body)
        assert res.status_code==200,res.text
        assert res.json()
        assert all(k['power']/620*80>=consumption for k in res.json())
        assert {z['power'] for k in res.json() for z in k['components'] if z['kind']=='Módulo'}=={650}
        assert (None,1,'220',consumption) in calls
    assert all(phase==1 and voltage=='220' for _,phase,voltage,_ in calls)
    monkeypatch.setattr(PartnerAPI,'candidates',lambda *a,**kw:[order(710,9)])
    res=c.post('/api/fortlev/kits',json={**body,'reuseRecent':False})
    assert res.status_code==200 and res.json()==[]

def test_study_technical_fields_are_explicit_and_scoped():
    from fortlev_catalog import study_specs
    assert study_specs('module', {'stc': {'v_oc': 51, 'i_mp': '15.5'}, 'height_mm': 2382,
                                  'width': 1134, 'max_system_voltage': -1}) == {'voc': 51, 'imp': 15.5, 'height': 2.382}
    assert study_specs('inverter', {'input': {'max_current_per_mppt': 32, 'start_voltage': None,
                                               'mppt_count': [2, 3]}}) == {'amps': 32}

