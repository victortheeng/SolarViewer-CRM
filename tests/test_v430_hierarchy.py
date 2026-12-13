import json
import uuid
from fastapi.testclient import TestClient
import server
from helpers_v5 import test_account
from test_v17 import record

def test_v430_commercial_hierarchy():
    owner,oid,_=test_account()
    def actor(role,name):
        email=uuid.uuid4().hex+"@example.com";password="Hierarchy-test-2026!"
        with server.SessionLocal() as db:
            u=server.User(org_id=oid,name=name,email=email,password=server.PH.hash(password),role=role);db.add(u);db.flush();uid=u.id;db.commit()
        c=TestClient(server.app);r=c.post("/api/auth/login",json={"email":email,"password":password});assert r.status_code==200,r.text;c.headers["x-csrf-token"]=r.json()["csrf"];return c,uid
    gerente,gid=actor("admin","Gerente A")
    peer,peerid=actor("admin","Gerente B")
    sup,sid=actor("manager","Supervisor A")
    other_sup,osid=actor("manager","Supervisor B")
    a,aid=actor("seller","Vendedor A")
    b,bid=actor("seller","Vendedor B")
    c,cid=actor("seller","Vendedor C")
    solo,uid=actor("seller","Vendedor sem supervisor")
    for seller,supervisor in ((aid,sid),(bid,sid),(cid,osid)):
        r=owner.patch("/api/team/"+seller,json={"supervisorId":supervisor});assert r.status_code==200,r.text
    assert gerente.patch("/api/team/"+peerid,json={"role":"seller"}).status_code==403
    assert gerente.patch("/api/team/"+aid,json={"role":"admin"}).status_code==403
    assert next(x for x in owner.get("/api/team").json() if x["id"]==uid)["supervisorId"] is None
    selection={"power":4.96,"consume":640,"phase":1,"voltage":"220","city":"Recife - PE","surface":"","system":"On-grid","roofType":"Cerâmico"}
    kit=owner.post("/api/fortlev/custom-kit",json={"external":True,"selection":selection,"items":[{"id":"external-m","name":"Painel 620 Wp","kind":"Módulo","quantity":8,"manualPrice":320},{"id":"external-i","name":"Inversor 5 kW","kind":"Inversor","quantity":1,"manualPrice":1400}]})
    assert kit.status_code==200,kit.text
    # Four distinct authors on one salesperson's lead: the lead owner must
    # not inherit access to the proposals created by their superiors.
    lead=record(a,"leads",{"name":"Cliente compartilhado"})
    base={"kwp":4.96,"consumption":640,"items":[{"equipmentId":kit.json()["id"],"quantity":1}],"commercialVersion":2,"pricingMode":"cash","systemType":"On-grid","sizingMode":"kwh","phases":"Monofásico 220 V","deliveryCity":"Recife - PE","roofType":"Cerâmico"}
    def quote(who,lead):
        r=who.post("/api/v17/quotes",json={**base,"leadId":lead});assert r.status_code==201,r.text;return r.json()["id"]
    ids={"owner":quote(owner,lead),"gerente":quote(gerente,lead),"peer":quote(peer,lead),"sup":quote(sup,lead),"a":quote(a,lead)}
    ids["b"]=quote(b,record(b,"leads",{"name":"Cliente B"}))
    other_lead=record(c,"leads",{"name":"Cliente C"})
    ids["c"]=quote(c,other_lead);ids["other_sup"]=quote(other_sup,other_lead)
    ids["solo"]=quote(solo,record(solo,"leads",{"name":"Cliente independente"}))
    def check(who,keys):
        visible={ids[k] for k in keys};all_ids=set(ids.values())
        r=who.get("/api/r/proposals");assert r.status_code==200,r.text
        assert {x["id"] for x in r.json()}==visible
        for rid in all_ids:
            assert who.get("/api/r/proposals/"+rid).status_code==(200 if rid in visible else 404)
            detail=who.get("/api/v17/quotes/"+rid)
            assert detail.status_code==(200 if rid in visible else 404),detail.text
        activity=who.get("/api/v23/proposal-activity");assert activity.status_code==200,activity.text
        assert {x["id"] for x in activity.json()}==visible
        csv=who.get("/api/exports/proposals.csv");assert csv.status_code==200,csv.text
        assert all((rid in csv.text)==(rid in visible) for rid in all_ids)
        dash=who.get("/api/dashboard");assert dash.status_code==200,dash.text
        assert dash.json()["proposals"]==len(visible)
    check(owner,ids)
    check(gerente,("gerente","sup","a","b","c","other_sup","solo"))
    check(peer,("peer","sup","a","b","c","other_sup","solo"))
    check(sup,("sup","a","b"))
    check(other_sup,("other_sup","c"))
    check(a,("a",));check(b,("b",));check(c,("c",));check(solo,("solo",))
    assert a.post("/api/v23/proposals/"+ids["sup"]+"/sold",json={}).status_code==404
    assert b.post("/api/v23/proposals/"+ids["a"]+"/sold",json={}).status_code==404

    # A historical proposal from a supervisor must not supply fields to a seller
    # who can read the lead but cannot read that proposal.
    assert a.patch("/api/r/leads/"+lead,json={"data":{"city":"","state":"","consumption":0}}).status_code==200
    with server.SessionLocal() as d:
        table=server.Base.metadata.tables["v17_quote_snapshots"]
        snapshot=d.execute(table.select().where(table.c.id==ids["a"])).mappings().one()
        body=json.loads(snapshot["body"]);body.update(deliveryCity="",consumption=0)
        d.execute(table.update().where(table.c.id==ids["a"]).values(body=json.dumps(body)))
        d.commit()
    assert not a.get("/api/r/leads/"+lead).json().get("city")
    assert sup.get("/api/r/leads/"+lead).json()["city"]=="Recife"
    # The seller is free to request a discount without a supervisor.
    assert owner.put("/api/v23/quote-rules",json={"maxDiscountPct":10}).status_code==200
    request=solo.post("/api/v17/quotes/"+ids["solo"]+"/discount-request",json={"percent":1,"reason":"Negociação do cliente"})
    assert request.status_code==201,request.text
    assert request.json()["supervisorId"] in (gid,peerid)
    assert sup.get("/api/v17/discount-requests").json()==[]
    assert any(x["id"]==request.json()["id"] for x in gerente.get("/api/v17/discount-requests").json())
    assert solo.post("/api/v23/proposals/"+ids["solo"]+"/sold",json={}).status_code==409
    # Reassign a seller and verify the previous supervisor loses access.
    r=owner.patch("/api/team/"+bid,json={"supervisorId":osid});assert r.status_code==200,r.text
    check(sup,("sup","a"));check(other_sup,("other_sup","b","c"))
