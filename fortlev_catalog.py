"""Fortlev Partner API: read-only catalogue and non-persistent kit generation."""
import io, json, math, os, re, time, unicodedata, uuid, zipfile
from threading import Lock
from hashlib import sha256
from decimal import Decimal
import httpx
from fastapi import Depends, HTTPException, UploadFile, File, Form, Request
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, Text, select, delete
from openpyxl import load_workbook
from v272_excel import number, norm

BASE="https://fortlevsolar.app/api/partner"
KINDS={"inverter":"Inversor","module":"Módulo","structure":"Estrutura","battery":"Bateria","dependency":"Acessório","miscellaneous":"Acessório"}
def ident(v):
    return str(v.get("id") or "") if isinstance(v,dict) else str(v or "")
def obj(v):
    return v if isinstance(v,dict) else {}
def numeric(v, positive=False):
    if isinstance(v,bool):return None
    try:
        n=float(v)
        return n if math.isfinite(n) and (n>0 if positive else n>=0) else None
    except (ValueError,TypeError,OverflowError):return None
def normalize_component(c,center):
    t=obj(c.get("tech_data")); out=obj(t.get("output")); inp=obj(t.get("input"))
    erp=c.get("erp_infos"); erp=erp if isinstance(erp,list) else [erp] if isinstance(erp,dict) else []
    e=next((x for x in erp if isinstance(x,dict) and center and ident(x.get("distribution_center"))==center and x.get("is_active") is True),{})
    manufacturer=c.get("manufacturer")
    return {"id":"ft-"+ident(c),"externalId":ident(c),"name":str(c.get("name") or c.get("code") or "Componente"),"sku":str(c.get("code") or ""),"brand":str(obj(manufacturer).get("name") or (manufacturer if isinstance(manufacturer,str) else "")),"model":str(c.get("code") or ""),"kind":KINDS.get(c.get("family"),"Outros"),"power":numeric(out.get("nominal_power") if c.get("family")=="inverter" else obj(t.get("stc")).get("p_max"),True),"price":numeric(e.get("single_price"),True),"stock":numeric(e.get("available_to_reserve")),"phases":out.get("ac_phases") or [],"voltages":out.get("ac_nominal_voltages") or [],"maxPvPower":numeric(inp.get("max_pv_power"),True),"batteryInput":bool(t.get("battery_input")),"technology":str(t.get("technology") or ""),"supplier":"Fortlev Solar","source":"fortlev","hasPhoto":False,"updated":c.get("updated_at"),"stockCenter":center}
def compatible(p,phase,voltage,system,power_w):
    # A preliminary AC/DC screen, not a string or MPPT validation.
    if phase not in p.get("phases",[]) or voltage not in p.get("voltages",[]):return False
    if not p.get("maxPvPower") or power_w>p["maxPvPower"]:return False
    return system=="On-grid" and p.get("technology")=="string" and not p.get("batteryInput")
def parse_catalog(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>500 or sum(x.file_size for x in z.infolist())>30_000_000:raise ValueError("Planilha excessiva.")
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            ws=wb.active
            if (ws.max_row or 0)>5001:raise ValueError("Limite de 5.000 equipamentos.")
            rows=ws.iter_rows(min_row=1,max_row=min(ws.max_row or 5001,5001),max_col=40,values_only=True)
            aliases={"sku":{"sku","codigo"},"name":{"nome","produto","descricao","equipamento"},"kind":{"tipo","categoria"},"brand":{"marca"},"model":{"modelo"},"power":{"potenciaw","potenciawp","potencia"},"price":{"preco","precounitario","valorunitario"},"stock":{"estoque","quantidade","qtd","disponivel"}}
            header=next(rows,()); cols={k:i for i,x in enumerate(header) for k,a in aliases.items() if norm(x) in a}
            if not {"sku","name","kind","price","stock"}<=cols.keys():raise ValueError("Use SKU, Nome, Tipo, Preço e Estoque. Potência W, Marca e Modelo são opcionais.")
            result=[];seen=set()
            for i,row in enumerate(rows,2):
                if not any(v is not None and str(v).strip() for v in row):continue
                get=lambda k:row[cols[k]] if k in cols else None
                sku=str(get("sku") or "").strip();name=str(get("name") or "").strip();kind=str(get("kind") or "").strip()
                price=number(get("price"));stock=number(get("stock"));power=number(get("power")) if get("power") not in (None,"") else None
                if not sku or not name or not kind or sku.casefold() in seen or len(sku)>100 or not 0<price<=100000000 or stock!=int(stock) or not 0<=stock<=1000000 or (power is not None and not 0<power<=1000000):raise ValueError("Linha "+str(i)+": campos inválidos ou SKU duplicado.")
                seen.add(sku.casefold())
                result.append({"sku":sku,"name":name[:250],"kind":kind[:80],"brand":str(get("brand") or "")[:100],"model":str(get("model") or "")[:100],"power":float(power) if power is not None else None,"price":float(price.quantize(Decimal(".01"))),"stock":int(stock)})
            if not result:raise ValueError("Nenhum equipamento encontrado.")
            return result
        finally:wb.close()
    except Exception as exc:
        raise HTTPException(422,str(exc)[:200] if isinstance(exc,ValueError) else "Planilha inválida. Use um XLSX com valores numéricos.") from None

class PartnerAPI:
    def __init__(self,username,password,transport=None):
        self.username=username;self.password=password;self.token=None;self.expires=0;self.city={};self.lock=Lock()
        self.client=httpx.Client(base_url=BASE,timeout=20,transport=transport)
    def login(self):
        with self.lock:
            if self.token and time.monotonic()<self.expires:return
            r=self.client.post("/user/login",data={"username":self.username,"password":self.password})
            r.raise_for_status();j=r.json()
            if not j.get("access_token"):raise ValueError("Token ausente")
            self.token=j["access_token"];self.city=obj(j.get("brazilian_city"));self.expires=time.monotonic()+59*3600
    def call(self,method,path,**kwargs):
        for attempt in range(2):
            self.login()
            r=self.client.request(method,path,headers={"Authorization":"Bearer "+self.token},**kwargs)
            if r.status_code==401 and not attempt:
                with self.lock:self.expires=0
                continue
            r.raise_for_status();return r.json()
    def pages(self,path,params=None):
        result=[]
        for page in range(1,201):
            j=self.call("GET",path,params={**(params or {}),"current_page":page,"docs_per_page":100})
            if not isinstance(j,dict) or not isinstance(j.get("docs"),list):raise ValueError("Paginação inesperada")
            result.extend(j["docs"])
            if page>=int(j["page_quantity"]):return result
        raise ValueError("Limite de páginas excedido")
    def candidates(self,power,phase,voltage,city,surface):
        return self.call("POST","/order/",json={"target_power":power,"phase":phase,"voltage":voltage,"brazilian_city":city,"surface":surface})

def kit_candidate(order):
    kits=order.get("pv_kits") or []
    if len(kits)!=1:return None
    k=obj(kits[0]);price=numeric(order.get("final_price"),True);power=numeric(k.get("power") or order.get("power"),True)
    if price is None or power is None:return None
    components=[]
    for line in k.get("pv_kit_components") or []:
        c=obj(line.get("component"));q=numeric(line.get("quantity"),True)
        if not c.get("id") or not c.get("name") or q is None or q!=int(q):return None
        components.append({"id":ident(c),"name":str(c["name"]),"kind":KINDS.get(c.get("family"),"Outros"),"quantity":int(q),"brand":str(obj(c.get("manufacturer")).get("name") or "")})
    if not components or not any(x["kind"]=="Inversor" for x in components) or not any(x["kind"]=="Módulo" for x in components):return None
    # The order total is authoritative. Component unit_price is not in all schema versions.
    return {"name":"Kit Fortlev • "+str(power)+" kWp","kind":"Kit fotovoltaico","supplier":"Fortlev Solar","source":"fortlev-kit","power":power*1000,"price":price,"stock":1,"hasPhoto":False,"components":components,"inverter":", ".join(x["name"] for x in components if x["kind"]=="Inversor"),"module":", ".join(x["name"] for x in components if x["kind"]=="Módulo"),"panels":sum(x["quantity"] for x in components if x["kind"]=="Módulo"),"freight":numeric(order.get("freight_value")),"validUntil":order.get("expiring_date"),"stockVerified":False}

class Credentials(BaseModel):
    username:str=Field(min_length=3,max_length=200)
    password:str=Field(min_length=1,max_length=2000)

class KitRequest(BaseModel):
    power:float=Field(gt=0,le=1000)
    phase:int=Field(ge=1,le=3)
    voltage:str=Field(pattern="^(220|380)$")
    city:str=Field(min_length=3,max_length=160)
    surface:str=Field(min_length=1,max_length=100)
    system:str=Field(pattern="^(On-grid|Híbrido|Off-grid)$")

def install(app,g):
    class Candidate(g["Base"]):
        __tablename__="fortlev_quote_candidate"
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);body=Column(Text,nullable=False)
    g["Base"].metadata.create_all(g["engine"])
    ctx=g["context"];Record=g["Record"];apis={};cache={};lock=Lock()
    roles={"owner","admin","manager","seller"}
    def credentials(d,u):
        username=g["read_secret"](d,u.org_id,"fortlev_username")
        password=g["read_secret"](d,u.org_id,"fortlev_password")
        if username and password:return username,password
        if os.getenv("FORTLEV_ORG_ID") and u.org_id==os.getenv("FORTLEV_ORG_ID"):
            return os.getenv("FORTLEV_USERNAME"),os.getenv("FORTLEV_PASSWORD")
        return None,None
    def configured(d,u):
        return all(credentials(d,u))
    def client(d,u):
        username,password=credentials(d,u)
        if not username or not password:raise HTTPException(503,"Fortlev ainda não configurada para esta empresa.")
        fingerprint=sha256((username+"\0"+password).encode()).hexdigest()
        with lock:
            previous=apis.get(u.org_id)
            if previous and previous[0]==fingerprint:return previous[1]
            a=PartnerAPI(username,password);apis[u.org_id]=(fingerprint,a)
            for key in list(cache):
                if key.startswith(u.org_id+":"):cache.pop(key,None)
            return a
    def remote(fn):
        try:return fn()
        except (httpx.HTTPError,ValueError,KeyError,TypeError):raise HTTPException(502,"Fortlev indisponível ou resposta inesperada. Verifique autorização e tente novamente.") from None
    def cached(key,fn,ttl=300):
        old=cache.get(key)
        if old and old[0]>time.monotonic():return old[1]
        data=remote(fn);cache[key]=(time.monotonic()+ttl,data);return data
    def lookup(d,oid,rid):
        r=d.get(Candidate,rid)
        if not r or r.org_id!=oid:raise HTTPException(404,"Kit Fortlev não encontrado.")
        p=json.loads(r.body)
        if p["expiresAt"]<time.time():raise HTTPException(409,"Cotação Fortlev expirada. Gere novamente o kit.")
        return p
    g["fortlev_quote_item"]=lookup
    @app.get("/api/fortlev/status")
    def status(c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles)
        return {"configured":configured(d,u),"canConnect":bool(g["FERNET"] and u.role in {"owner","admin"}),"environmentManaged":bool(os.getenv("FORTLEV_ORG_ID")==u.org_id and os.getenv("FORTLEV_USERNAME") and os.getenv("FORTLEV_PASSWORD"))}
    @app.post("/api/fortlev/connect")
    def connect(body:Credentials,req:Request,c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,{"owner","admin"})
        g["throttle"](req,"fortlev-connect:"+u.id)
        if not g["FERNET"]:raise HTTPException(503,"Criptografia do CRM não configurada.")
        username=body.username.strip()
        if not username:raise HTTPException(422,"Informe o e-mail Fortlev.")
        a=PartnerAPI(username,body.password)
        try:a.login()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (400,401,403):raise HTTPException(422,"A Fortlev recusou o acesso. Confira credenciais e autorização Partner.") from None
            raise HTTPException(502,"Fortlev indisponível. Tente novamente.") from None
        except (httpx.HTTPError,ValueError,KeyError,TypeError):raise HTTPException(502,"Não foi possível autenticar na Fortlev.") from None
        finally:a.client.close()
        Secret=g["SecretSetting"]
        for key,value in (("fortlev_username",username),("fortlev_password",body.password)):
            row=d.scalar(select(Secret).where(Secret.org_id==u.org_id,Secret.key==key))
            encrypted=g["FERNET"].encrypt(value.encode()).decode()
            if row:row.encrypted_value=encrypted
            else:d.add(Secret(org_id=u.org_id,key=key,encrypted_value=encrypted))
        g["add_audit"](d,u,u.org_id,"fortlev.connect",{});d.commit()
        with lock:
            apis.pop(u.org_id,None)
            for key in list(cache):
                if key.startswith(u.org_id+":"):cache.pop(key,None)
        return {"configured":True}
    @app.delete("/api/fortlev/connect")
    def disconnect(c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,{"owner","admin"})
        if os.getenv("FORTLEV_ORG_ID")==u.org_id and os.getenv("FORTLEV_USERNAME") and os.getenv("FORTLEV_PASSWORD"):raise HTTPException(409,"Conexão gerenciada pelo ambiente do servidor.")
        Secret=g["SecretSetting"]
        d.execute(delete(Secret).where(Secret.org_id==u.org_id,Secret.key.in_(["fortlev_username","fortlev_password"])))
        g["add_audit"](d,u,u.org_id,"fortlev.disconnect",{});d.commit()
        with lock:
            apis.pop(u.org_id,None)
            for key in list(cache):
                if key.startswith(u.org_id+":"):cache.pop(key,None)
        return {"configured":False}
    @app.get("/api/fortlev/catalog")
    def catalogue(c=Depends(ctx)):
        d,u,_=c;g["read_kind"]("equipment",u);a=client(d,u)
        remote(a.login)
        center=(os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==u.org_id else None) or ident(a.city.get("distribution_center"))
        if not center and a.city.get("id"):
            city=remote(lambda:a.call("GET","/brazilian-city/"+str(a.city["id"])))
            center=ident(obj(city).get("distribution_center"))
        if not center:raise HTTPException(503,"Centro de distribuição Fortlev não identificado.")
        rows=cached(u.org_id+":catalog:"+center,lambda:a.pages("/component/",{"distribution_center":center}))
        return [normalize_component(p,center) for p in rows if isinstance(p,dict) and p.get("id")]
    @app.get("/api/fortlev/surfaces")
    def surfaces(c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        return [{"id":ident(s),"name":s["name"]} for s in cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600) if s.get("id") and s.get("name") and s.get("is_active",True)]
    @app.get("/api/fortlev/candidates/{rid}")
    def candidate(rid:str,c=Depends(ctx)):
        g["req_role"](c[1],roles);return lookup(c[0],c[1].org_id,rid)
    @app.post("/api/fortlev/kits")
    def generate(body:KitRequest,c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        if body.system!="On-grid":raise HTTPException(422,"O gerador Fortlev ainda não documenta seleção de híbrido/off-grid. Não será sugerido kit incompatível.")
        parts=body.city.rsplit(" - ",1)
        if len(parts)!=2:raise HTTPException(422,"Informe a cidade no formato Município - UF.")
        city,uf=parts
        cities=cached(u.org_id+":cities",lambda:a.pages("/brazilian-city/"),3600)
        matches=[x for x in cities if norm(x.get("name"))==norm(city) and str(x.get("state_abbreviation") or obj(x.get("state")).get("abbreviation") or "").upper()==uf.strip().upper()]
        if len(matches)!=1 or not matches[0].get("id"):raise HTTPException(422,"Município não identificado na Fortlev.")
        surfaces=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
        if not any(ident(x)==body.surface and x.get("is_active",True) for x in surfaces):raise HTTPException(422,"Estrutura indisponível na Fortlev.")
        orders=remote(lambda:a.candidates(body.power,body.phase,body.voltage,ident(matches[0]),body.surface))
        if not isinstance(orders,list):raise HTTPException(502,"Resposta de kits inesperada.")
        result=[]
        for order in orders[:100]:
            if not isinstance(order,dict):continue
            p=kit_candidate(order)
            if p is None:continue
            p.update(id="ftk-"+uuid.uuid4().hex,expiresAt=time.time()+900,selection=body.model_dump())
            d.add(Candidate(id=p["id"],org_id=u.org_id,body=json.dumps(p,ensure_ascii=False)));result.append(p)
        d.commit();return sorted(result,key=lambda x:x["price"])
    @app.post("/api/fortlev/import-catalog")
    async def import_catalog(supplier:str=Form(...),file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;g["write_kind"]("equipment",u);g["write_kind"]("suppliers",u)
        supplier=supplier.strip()
        if not supplier or len(supplier)>160 or norm(supplier) in {"fortlev","fortlevsolar"}:raise HTTPException(422,"Informe outro fornecedor; Fortlev é integrada por API.")
        raw=await file.read(2_000_001)
        if len(raw)>2_000_000:raise HTTPException(413,"Planilha até 2 MB.")
        items=parse_catalog(raw)
        def records(kind):return list(d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind==kind)))
        suppliers=[r for r in records("suppliers") if norm(json.loads(r.body).get("name"))==norm(supplier)]
        if len(suppliers)>1:raise HTTPException(409,"Fornecedores duplicados.")
        if suppliers:s=suppliers[0]
        else:
            s=Record(org_id=u.org_id,kind="suppliers",body=json.dumps({"name":supplier},ensure_ascii=False));d.add(s);d.flush()
        existing={str(x.get("sku","")).casefold():r for r in records("equipment") if (x:=json.loads(r.body)).get("supplierId")==s.id}
        added=updated=0
        for item in items:
            row=existing.get(item["sku"].casefold())
            data={**item,"supplierId":s.id}
            if row:
                row.body=json.dumps({**json.loads(row.body),**data},ensure_ascii=False);row.updated=g["utc"]();updated+=1
            else:
                d.add(Record(org_id=u.org_id,kind="equipment",body=json.dumps(data,ensure_ascii=False)));added+=1
        g["add_audit"](d,u,u.org_id,"catalog.xlsx_import",{"added":added,"updated":updated});d.commit();return {"added":added,"updated":updated}
