"""Fortlev Partner API: read-only catalogue and non-persistent kit generation."""
import io, json, math, os, re, time, unicodedata, uuid, zipfile
from threading import Lock
from urllib.parse import urlsplit, urljoin
import logging
from hashlib import sha256
from decimal import Decimal
import httpx
from fastapi import Depends, HTTPException, UploadFile, File, Form, Request
from pydantic import BaseModel, Field, model_validator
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
def image_url(value):
    path=value if isinstance(value,str) else obj(value).get("path")
    if not isinstance(path,str) or not path.strip():return None
    path=path.strip()
    if any(ord(x)<32 for x in path) or "\\" in path:return None
    if path.startswith("/") and not path.startswith("//"):
        path=urljoin("https://fortlevsolar.app/",path)
    try:
        u=urlsplit(path)
        if u.scheme!="https" or not u.hostname or u.username or u.password:return None
        return path
    except ValueError:return None

def erp_for_center(c,center,scoped=False):
    raw=c.get("erp_infos")
    entries=[x for x in raw if isinstance(x,dict)] if isinstance(raw,list) else [raw] if isinstance(raw,dict) and raw else []
    matches=[x for x in entries if center and ident(x.get("distribution_center"))==center]
    if matches:
        # A matching explicit centre takes precedence, including inactive stock.
        return next((x for x in matches if x.get("is_active") is True),matches[0])
    if scoped and center:
        if len(entries)==1 and not ident(entries[0].get("distribution_center")):
            return entries[0]
        if not entries and not ident(c.get("distribution_center")):
            return c
        if not entries and ident(c.get("distribution_center"))==center:return c
    return {}

def normalize_component(c,center,manufacturers=None,scoped=False):
    t=obj(c.get("tech_data"));out=obj(t.get("output"));inp=obj(t.get("input"))
    e=erp_for_center(c,center,scoped)
    manufacturer=c.get("manufacturer");brand=obj(manufacturer).get("name") or (manufacturers or {}).get(ident(manufacturer),"")
    power=numeric(out.get("nominal_power"),True) if c.get("family")=="inverter" else numeric(obj(t.get("stc")).get("p_max"),True)
    if c.get("family")=="inverter" and power is None:power=numeric(t.get("catalog_power"),True)
    photo=image_url(c.get("image"))
    active=e.get("is_active")
    return {"id":"ft-"+ident(c),"externalId":ident(c),"name":str(c.get("name") or c.get("code") or "Componente"),"sku":str(c.get("code") or ""),"brand":str(brand or ""),"model":str(c.get("code") or ""),"kind":KINDS.get(c.get("family"),"Outros"),"power":power,"capacityWh":numeric(t.get("capacity_wh"),True),"price":numeric(e.get("single_price"),True),"stock":numeric(e.get("available_to_reserve")),"inventory":numeric(e.get("inventory")),"futureStock":numeric(e.get("inventory_future")),"futureDate":e.get("inventory_future_expected_date"),"active":active if isinstance(active,bool) else None,"phases":out.get("ac_phases") or [],"voltages":out.get("ac_nominal_voltages") or [],"maxPvPower":numeric(inp.get("max_pv_power"),True),"batteryInput":bool(t.get("battery_input")),"technology":str(t.get("technology") or ""),"supplier":"Fortlev Solar","source":"fortlev","hasPhoto":bool(photo),"imageUrl":photo,"updated":c.get("updated_at"),"stockCenter":center}

def merge_catalog(scoped_rows,all_rows,center,manufacturers):
    by_id={ident(p):p for p in all_rows if isinstance(p,dict) and ident(p)}
    result=[];seen=set()
    for raw in scoped_rows:
        if not isinstance(raw,dict) or not ident(raw) or ident(raw) in seen:continue
        rid=ident(raw);seen.add(rid)
        extra=by_id.get(rid,{})
        merged={**extra,**{k:v for k,v in raw.items() if v not in (None,"",[],{})}}
        # Do not copy another centre's ERP data into a centre-scoped result.
        merged["erp_infos"]=raw.get("erp_infos")
        for field in ("single_price","available_to_reserve","inventory","inventory_future","inventory_future_expected_date","is_active","distribution_center"):
            if field in raw:merged[field]=raw[field]
            else:merged.pop(field,None)
        p=normalize_component(merged,center,manufacturers,True)
        fallback=normalize_component(extra,center,manufacturers,False)
        # Supplement only the exact same component and explicitly matching centre.
        for key in ("price","stock","inventory","futureStock","futureDate","active"):
            if p[key] is None:p[key]=fallback[key]
        result.append(p)
    for rid,raw in by_id.items():
        if rid not in seen:result.append(normalize_component(raw,center,manufacturers,False))
    return result
def merge_single_products(products,rows,center,manufacturers):
    """Join the official commercial listing by component ID, never by name.
    A serialized line's quantity is an order quantity, not inventory.
    """
    products=[dict(p) for p in products]
    by_id={p["externalId"]:p for p in products}
    for raw in rows:
        if not isinstance(raw,dict):continue
        component=obj(raw.get("component")) or raw
        rid=ident(component)
        if not rid:continue
        source=ident(raw.get("source_distribution_center") or raw.get("distribution_center"))
        if source and source!=center:continue
        if rid not in by_id:
            p=normalize_component(component,center,manufacturers,True)
            products.append(p);by_id[rid]=p
        p=by_id[rid]
        p["commercialListed"]=True
        line=normalize_component(component,center,manufacturers,True)
        erp=erp_for_center(raw,center,True)
        for key,field in (("price","single_price"),("stock","available_to_reserve"),("inventory","inventory"),("futureStock","inventory_future")):
            value=numeric(erp.get(field),key=="price")
            if value is None:value=line.get(key)
            if value is not None:p[key]=value
        # The documented serialized line supplies total final_price and quantity.
        q=numeric(raw.get("quantity"),True);total=numeric(raw.get("final_price"),True)
        if q and total is not None and isinstance(raw.get("component"),dict):
            p["price"]=round(total/q,2)
        if p.get("price") is None:
            # A listing can explicitly expose a unit price rather than a serialized line.
            p["price"]=numeric(raw.get("single_price"),True) or numeric(raw.get("unit_price"),True)
        if p.get("stock") is None:p["stock"]=numeric(raw.get("available_to_reserve"))
        if not p.get("futureDate"):p["futureDate"]=raw.get("inventory_future_expected_date") or line.get("futureDate")
        for key in ("imageUrl","brand","power","capacityWh"):
            if not p.get(key) and line.get(key):p[key]=line[key]
        p["hasPhoto"]=bool(p.get("imageUrl"))
    return products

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
    def candidates(self,power,phase,voltage,city,surface,consume=None):
        sizing={"target_power":power} if power is not None else {"consume":consume}
        return self.call("POST","/order/",json={**sizing,"phase":phase,"voltage":voltage,**({"brazilian_city":city} if city else {}),**({"surface":surface} if surface else {})})

def upstream_reason(response):
    # Classify business errors without logging arbitrary upstream payloads.
    try:
        detail=response.json().get("detail")
        value=re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKD",detail.lower()).encode("ascii","ignore").decode()) if isinstance(detail,str) else ""
    except (ValueError,AttributeError):value=""
    if any(x in value for x in ("nenhumkit","kitsnaoencontrados","kitnaoencontrado","nokits","nokitfound","nosystems","nenhumsistema","semkits","noorders","nenhumpedido","naofoiencontradonenhum","noinverter","nenhuminversor","nosuitable","nocompatible")):return "no_match"
    if any(x in value for x in ("cidade","municipio","city")):return "city"
    if any(x in value for x in ("estrutura","surface")):return "surface"
    return "unknown"

def query_kits(a,power,phase,voltage,city,surface,consume=None):
    """Never change electrical configuration to obtain a result."""
    logger=logging.getLogger("fortlev")
    def invoke(city_id):
        return a.candidates(power,phase,voltage,city_id,surface) if power is not None else a.candidates(None,phase,voltage,city_id,surface,consume=consume)
    try:
        orders=invoke(city)
    except httpx.HTTPStatusError as first:
        code=first.response.status_code
        reason=upstream_reason(first.response)
        logger.warning("Fortlev kit upstream reason=%s",reason)
        logger.warning("Fortlev kit upstream error: status=%s phase=%s voltage=%s power=%s consume=%s city_present=%s surface_present=%s",code,phase,voltage,power,consume,bool(city),bool(surface))
        # Some accounts require an explicit city despite the documented default.
        default_city=ident(a.city) or None
        if not city and default_city and code in (400,404,422,500,502,503):
            try:
                orders=invoke(default_city)
            except httpx.HTTPStatusError as second:
                code=second.response.status_code
                reason=upstream_reason(second.response)
                logger.warning("Fortlev kit upstream retry reason=%s",reason)
                logger.warning("Fortlev kit upstream retry: status=%s phase=%s voltage=%s",code,phase,voltage)
                if code==404 and reason=="no_match":return []
                raise kit_upstream_error(code,reason) from None
            except (httpx.RequestError,ValueError,KeyError,TypeError) as exc:
                logger.warning("Fortlev kit retry failed: %s",type(exc).__name__)
                raise HTTPException(502,"Não foi possível concluir a consulta à Fortlev. Tente novamente.") from None
        else:
            if code==404 and reason=="no_match":return []
            raise kit_upstream_error(code,reason) from None
    except (httpx.RequestError,ValueError,KeyError,TypeError) as exc:
        logger.warning("Fortlev kit request failed: type=%s phase=%s voltage=%s",type(exc).__name__,phase,voltage)
        raise HTTPException(502,"Não foi possível concluir a consulta à Fortlev. Tente novamente.") from None
    if not isinstance(orders,list):
        logger.warning("Fortlev kit response unexpected: type=%s",type(orders).__name__)
        raise HTTPException(502,"A Fortlev retornou um formato de kits inesperado.")
    return orders

class SurfaceRejected(HTTPException):
    pass

def kit_upstream_error(code,reason="unknown"):
    if code==404:
        if reason=="city":return HTTPException(422,"A Fortlev não localizou a cidade vinculada à consulta. Confira a cidade cadastrada na conta.")
        if reason=="surface":return SurfaceRejected(422,"A Fortlev não localizou ou não aceitou a estrutura selecionada. Escolha outra estrutura compatível.")
        return HTTPException(422,"A Fortlev retornou 404 para esta combinação. Não foi possível confirmar um kit compatível. Ajuste a potência ou confira a estrutura, mantendo a fase e tensão reais da instalação.")
    if code in (400,422):return HTTPException(422,f"A Fortlev recusou os parâmetros (HTTP {code}). Confira potência, fase, tensão e estrutura; nenhuma configuração foi alterada automaticamente.")
    if code in (401,403):return HTTPException(502,f"A Fortlev recusou a autorização (HTTP {code}). Confira a conexão da conta.")
    if code==429:return HTTPException(503,"Limite de consultas da Fortlev atingido. Tente novamente mais tarde.")
    return HTTPException(502,f"O gerador de kits da Fortlev respondeu HTTP {code}. Tente novamente; a configuração elétrica foi preservada.")

ROOF_GROUPS={
    "group:fibro-madeira":("Fibrocimento - madeira","Fibrocimento"),
    "group:fibro-metal":("Fibrocimento - metal","Fibrocimento"),
    "group:laje":("Laje","Laje"),
    "group:solo":("Solo","Solo"),
    "group:metalico":("Telhado metálico","Metálico"),
}
def surface_group(s):
    n=unicodedata.normalize("NFKD",str(s.get("name") or "").lower()).encode("ascii","ignore").decode()
    family=str(s.get("family") or "").lower()
    if "fibrocimento" in n or "amianto" in n:
        if "madeira" in n:return "group:fibro-madeira"
        if any(x in n for x in ("metal","aco","ferro")):return "group:fibro-metal"
        return None
    if "solo" in n or family=="ground":
        return "group:solo" if "lastro" in n or family=="lastro" else None
    if "laje" in n or family in ("slab","slab lastro"):return "group:laje"
    if any(x in n for x in ("metalico","metalica","trapezoidal","telha metal","telhado metal","zipado")) or family=="zip":return "group:metalico"
    return None

def group_surfaces(rows,group,center):
    return sorted((s for s in rows if surface_available(s,center) and surface_group(s)==group),key=lambda s:(0 if "200" in str(s.get("name")) else 1 if "300" in str(s.get("name")) else 2,str(s.get("name")),ident(s)))

def surface_available(surface,center):
    if not isinstance(surface,dict) or not ident(surface) or not surface.get("name") or surface.get("is_active") is False:return False
    centers={ident(x) for x in (surface.get("distribution_centers") or []) if ident(x)}
    return not center or not centers or center in centers

def surface_module_compatible(surface,kit):
    excluded={ident(x) for x in (surface.get("incompatibilities") or []) if ident(x)}
    return not any(x["id"] in excluded for x in kit["components"] if x["kind"]=="Módulo")

def high_power_module(c):
    from proposal_policy import brand_category
    if brand_category(c)!='module':return False
    power=numeric(c.get('power'),True)
    if power is None:
        match=re.search(r'(?<!\d)(\d{3,4}(?:[.,]\d+)?)\s*(?:wp?|watts?)\b',c.get('name',''),re.I)
        power=float(match.group(1).replace(',','.')) if match else None
    return power is not None and power>=700

def kit_electrical_compatible(kit,phase,voltage):
    """700 Wp and above: commercial rule permits only three-phase or microinverters."""
    from proposal_policy import brand_category
    components=kit.get('components') or kit.get('kitComponents') or []
    inverters=[c for c in components if brand_category(c) in ('inverter','micro')]
    for c in inverters:
        phases=c.get('phases') or [];volts=c.get('voltages') or []
        if phases and str(phase) not in {str(x) for x in phases}:return False
        if volts and str(voltage) not in {str(x) for x in volts}:return False
    if any(high_power_module(c) for c in components):
        if phase!=3 and not (inverters and all(brand_category(c)=='micro' for c in inverters)):return False
    return True

def kit_candidate(order,catalog_images=None):
    catalog_images=catalog_images or {}
    kits=order.get("pv_kits") or []
    if len(kits)!=1:return None
    k=obj(kits[0]);price=numeric(order.get("final_price"),True);power=numeric(k.get("power") or order.get("power"),True)
    if price is None or power is None:return None
    components=[]
    for line in k.get("pv_kit_components") or []:
        c=obj(line.get("component"));q=numeric(line.get("quantity"),True)
        if not c.get("id") or not c.get("name") or q is None or q!=int(q):return None
        unit=numeric(line.get('unit_price'),True) or numeric(line.get('single_price'),True)
        line_total=numeric(line.get('final_price'),True)
        if unit is None and line_total is not None:unit=round(line_total/q,2)
        components.append({"unitPrice":unit,"id":ident(c),"name":str(c["name"]),"kind":KINDS.get(c.get("family"),"Outros"),"quantity":int(q),"brand":str(obj(c.get("manufacturer")).get("name") or ""),"imageUrl":image_url(c.get("image")) or image_url(catalog_images.get(ident(c)))})
    if not components or not any(x["kind"]=="Inversor" for x in components) or not any(x["kind"]=="Módulo" for x in components):return None
    for component,line in zip(components,k.get("pv_kit_components") or []):
        tech=obj(obj(line.get("component")).get("tech_data"));output=obj(tech.get("output"))
        if component['kind']=='Inversor':
            component['phases']=output.get('ac_phases') or []
            component['voltages']=output.get('ac_nominal_voltages') or []
        elif component['kind']=='Módulo':
            component['power']=numeric(obj(tech.get('stc')).get('p_max'),True)
    photos=[]
    for kind,label in (("Inversor","Foto do inversor"),("Módulo","Foto do módulo")):
        photos.extend((x["imageUrl"],label) for x in components if x["kind"]==kind and x["imageUrl"])
    photos.extend((url,"Imagem oficial do kit") for v in (k.get("display_images") or []) if (url:=image_url(v)))
    photos.extend((x["imageUrl"],"Foto de componente") for x in components if x["imageUrl"])
    image_urls=list(dict.fromkeys(url for url,label in photos))
    # The order total is authoritative. Component unit_price is not in all schema versions.
    return {"name":"Kit Fortlev • "+str(power)+" kWp","kind":"Kit fotovoltaico","supplier":"Fortlev Solar","source":"fortlev-kit","power":power*1000,"price":price,"stock":1,"hasPhoto":bool(photos),"imageUrl":image_urls[0] if image_urls else None,"imageLabel":photos[0][1] if photos else None,"imageUrls":image_urls,"components":components,"inverter":", ".join(x["name"] for x in components if x["kind"]=="Inversor"),"module":", ".join(x["name"] for x in components if x["kind"]=="Módulo"),"panels":sum(x["quantity"] for x in components if x["kind"]=="Módulo"),"freight":numeric(order.get("freight_value")),"validUntil":order.get("expiring_date"),"stockVerified":False,"fortlevReference":str(order.get("reference") or order.get("code") or order.get("id") or k.get("id") or "")}

class Credentials(BaseModel):
    username:str=Field(min_length=3,max_length=200)
    password:str=Field(min_length=1,max_length=2000)

class KitRequest(BaseModel):
    power:float|None=Field(default=None,gt=0,le=1000)
    consume:float|None=Field(default=None,gt=0,le=1e9)
    phase:int=Field(ge=1,le=3)
    voltage:str=Field(pattern="^(127|220|380)$")
    city:str=Field(default="",max_length=160)
    surface:str=Field(default="",max_length=100)
    system:str=Field(pattern="^(On-grid|Híbrido|Off-grid)$")
    comparison:bool=False
    roofType:str=Field(default='',pattern='^(|Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)    @model_validator(mode="after")
    def validate_sizing(self):
        if self.power is None and self.consume is None:raise ValueError("Informe potência alvo ou consumo mensal.")
        return self

def kit_meets_consumption(candidate, consume):
    # Commercial reference: 620 Wp corresponds to 80 kWh/month.
    return consume is None or float(candidate['power']) / 620 * 80 + 1e-8 >= float(consume)


def matches_sizing(selection,mode,power,consume):
    if mode=="kwh":return selection.get("consume") is not None and abs(selection["consume"]-consume)<1e-6 and (selection.get("power") is None or abs(selection["power"]-power)<1e-6)
    return selection.get("power") is not None and abs(selection["power"]-power)<1e-6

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
        if not g['sv_catalog_allowed'](d,oid,p):raise HTTPException(422,'Kit contém marca não autorizada pela empresa.')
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
    @app.get("/api/fortlev/brands")
    def brands(c=Depends(ctx)):
        from proposal_policy import unique_brands,brand_groups
        d,u,_=c;g["req_role"](u,{"owner","admin","manager"})
        if not configured(d,u):return {"brands":[],"status":"not_configured"}
        a=client(d,u)
        values=[];products=[]
        for key,entry in list(cache.items()):
            if key.startswith(u.org_id+":catalog:"):
                products.extend(entry[1]);values.extend(p.get("brand") for p in entry[1])
        try:
            rows=cached(u.org_id+":manufacturers",lambda:a.pages("/manufacturer/"),3600)
            values.extend(m.get("name") for m in rows if isinstance(m,dict))
            if not products:
                try:
                    manufacturers={ident(m):m.get("name") for m in rows if isinstance(m,dict)}
                    raw=cached(u.org_id+":brand-components",lambda:remote(lambda:a.pages("/component/all")),600)
                    products=[normalize_component(x,None,manufacturers) for x in raw if isinstance(x,dict)]
                except (HTTPException,httpx.HTTPError,ValueError,TypeError,KeyError):pass
            return {"brands":unique_brands(values),"groups":brand_groups(products),"status":"ok"}
        except HTTPException:
            return {"brands":unique_brands(values),"groups":brand_groups(products),"status":"unavailable"}
    @app.get("/api/fortlev/catalog")
    def catalogue(refresh:bool=False,c=Depends(ctx)):
        d,u,_=c;g["read_kind"]("equipment",u);a=client(d,u)
        remote(a.login)
        center=(os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==u.org_id else None) or ident(a.city.get("distribution_center"))
        if not center and a.city.get("id"):
            city=remote(lambda:a.call("GET","/brazilian-city/"+str(a.city["id"])))
            center=ident(obj(city).get("distribution_center"))
        if not center:raise HTTPException(503,"Centro de distribuição Fortlev não identificado.")
        key=u.org_id+":catalog:"+center
        def fetch_catalog():
            rows=a.pages("/component/",{"distribution_center":center})
            def optional(path):
                try:return a.pages(path)
                except (httpx.HTTPError,ValueError,KeyError,TypeError):
                    logging.getLogger("fortlev").warning("Fortlev catalog enrichment unavailable: %s",path)
                    return []
            all_rows=optional("/component/all")
            manufacturers={ident(m):str(m["name"]) for m in optional("/manufacturer/") if isinstance(m,dict) and ident(m) and m.get("name")}
            products=merge_catalog(rows,all_rows,center,manufacturers)
            city_id=ident(a.city)
            commercial=[]
            if city_id:
                try:
                    commercial=a.pages("/order/single/list-products",{"distribution_center":center,"city_id":city_id})
                    products=merge_single_products(products,commercial,center,manufacturers)
                except (httpx.HTTPError,ValueError,KeyError,TypeError):
                    logging.getLogger("fortlev").warning("Fortlev commercial listing unavailable")
            else:logging.getLogger("fortlev").warning("Fortlev commercial listing: city ID absent from login")
            commercial_fields=sorted({k for r in commercial if isinstance(r,dict) for k in r})[:60]
            nested_fields=sorted({k for r in commercial if isinstance(r,dict) for k in obj(r.get("component"))})[:60]
            logging.getLogger("fortlev").warning("Fortlev commercial listing: rows=%d fields=%s component_fields=%s prices=%d stocks=%d",len(commercial),commercial_fields,nested_fields,sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products))
            # Log coverage and field names only; never raw payloads, credentials or tokens.
            fields=sorted({k for r in rows if isinstance(r,dict) for k in r.keys()})[:60]
            erp_fields=sorted({k for r in rows if isinstance(r,dict) for e in ([r["erp_infos"]] if isinstance(r.get("erp_infos"),dict) else r.get("erp_infos") or []) if isinstance(e,dict) for k in e.keys()})[:50]
            logging.getLogger("fortlev").warning("Fortlev catalogue: scoped=%d all=%d manufacturers=%d products=%d prices=%d stocks=%d photos=%d fields=%s erp_fields=%s",len(rows),len(all_rows),len(manufacturers),len(products),sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products),sum(p["hasPhoto"] for p in products),fields,erp_fields)
            return products
        if refresh:cache.pop(key,None)
        products=cached(key,fetch_catalog)
        from proposal_policy import allowed_brand
        excluded=g['sv_proposal_policy'](d,u.org_id).excludedBrands
        products=[p for p in products if allowed_brand(p,excluded)]
        return products if g['sv351_can_cost'](u) else g['sv351_redact'](products,True)
    @app.on_event("startup")
    def warm_connected_catalog():
        # Read-only cache warmup for a uniquely connected account. Never enumerate
        # or disclose commercial data across organizations; skip ambiguous setups.
        if os.getenv("FORTLEV_CATALOG_WARMUP","1")!="1":return
        from threading import Thread
        def run():
            try:
                with g["SessionLocal"]() as d:
                    Secret=g["SecretSetting"]
                    orgs=set(d.scalars(select(Secret.org_id).where(Secret.key=="fortlev_username")))
                    if os.getenv("FORTLEV_ORG_ID") and os.getenv("FORTLEV_USERNAME") and os.getenv("FORTLEV_PASSWORD"):
                        orgs.add(os.getenv("FORTLEV_ORG_ID"))
                    if len(orgs)!=1:return
                    oid=next(iter(orgs))
                    User=g["User"]
                    u=d.scalar(select(User).where(User.org_id==oid,User.role=="owner").limit(1))
                    if not u or not configured(d,u):return
                    products=catalogue(refresh=True,c=(d,u,None))
                    logging.getLogger("fortlev").warning("Fortlev live warmup completed: products=%d prices=%d stocks=%d photos=%d",len(products),sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products),sum(p["hasPhoto"] for p in products))
                    # Read-only provider probe, exactly the reported failing configuration.
                    try:
                        a=client(d,u)
                        probe_surfaces=remote(lambda:a.pages("/surface/"))
                        center=region_center(a,oid)
                        eligible=[s for s in probe_surfaces if surface_available(s,center)]
                        logging.getLogger("fortlev").warning("Fortlev roof groups: %s",[(s.get("name"),surface_group(s)) for s in eligible])
                        logging.getLogger("fortlev").warning("Fortlev surface coverage: total=%d eligible=%d center_known=%s",len(probe_surfaces),len(eligible),bool(center))
                        # Representative valid Brazilian service combinations, not an exhaustive power grid.
                        probes=[(4.85,p,v,None) for p,v in ((1,"127"),(1,"220"),(2,"220"),(2,"380"),(3,"220"),(3,"380"))]
                        probes.extend((1.94,2,"220",ident(s)) for group in ROOF_GROUPS for s in group_surfaces(eligible,group,center)[:1])
                        for power,phase,voltage,sid in probes:
                            try:
                                result=query_kits(a,power,phase,voltage,None,sid)
                                logging.getLogger("fortlev").warning("Fortlev live matrix: power=%s phase=%s voltage=%s structure=%s returned=%d normalized=%d",power,phase,voltage,bool(sid),len(result),sum(kit_candidate(x) is not None for x in result if isinstance(x,dict)))
                            except HTTPException as err:
                                logging.getLogger("fortlev").warning("Fortlev live matrix failed: power=%s phase=%s voltage=%s structure=%s status=%s",power,phase,voltage,bool(sid),err.status_code)
                    except HTTPException as exc:
                        logging.getLogger("fortlev").warning("Fortlev live kit probe failed: status=%s",exc.status_code)
            except Exception as exc:
                logging.getLogger("fortlev").warning("Fortlev live warmup unavailable: %s",type(exc).__name__)
        Thread(target=run,name="fortlev-catalog-warmup",daemon=True).start()
    def resolve_city(a,oid,raw):
        if not raw.strip():return None,None
        parts=re.split(r"\s*[-/,]\s*([A-Za-z]{2})$",raw.strip())
        city=parts[0].strip();uf=parts[1].upper() if len(parts)>1 else ""
        try:
            cities=cached(oid+":cities",lambda:a.pages("/brazilian-city/"),3600)
            matches=[x for x in cities if norm(x.get("name"))==norm(city) and (not uf or str(x.get("state_abbreviation") or obj(x.get("state")).get("abbreviation") or "").upper()==uf)]
            if len(matches)==1:return ident(matches[0]) or None,ident(matches[0].get("distribution_center")) or None
        except (httpx.HTTPError,HTTPException,ValueError,KeyError,TypeError):
            logging.getLogger("fortlev").warning("Fortlev city lookup unavailable; using account city")
        return None,None
    def region_center(a,oid,city_id=None,city_center=None):
        if city_center:return city_center
        if city_id and city_id!=ident(a.city):return None
        return (os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==oid else None) or ident(a.city.get("distribution_center")) or None
    def eligible_surfaces(a,oid,center):
        return [s for s in cached(oid+":surfaces",lambda:a.pages("/surface/"),3600) if surface_available(s,center)]
    @app.get("/api/fortlev/surfaces")
    def surfaces(city:str="",c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        city_id,city_center=resolve_city(a,u.org_id,city)
        rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
        center=region_center(a,u.org_id,city_id,city_center)
        return [{"id":ident(s),"name":s["name"],"family":s.get("family")} for s in rows if surface_available(s,center)]
    @app.post("/api/fortlev/surfaces/check")
    def check_surfaces(body:KitRequest,offset:int=0,c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        if body.system!="On-grid":raise HTTPException(422,"A API não documenta geração específica de kits híbridos ou off-grid.")
        if offset<0:raise HTTPException(422,"Página inválida.")
        city_id,city_center=resolve_city(a,u.org_id,body.city)
        rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
        center=region_center(a,u.org_id,city_id,city_center)
        rows=[s for s in rows if surface_available(s,center)]
        rows.sort(key=lambda s:(ident(s)!=body.surface,str(s.get("name",""))))
        result=[]
        for s in rows[offset:offset+8]:
            sid=ident(s);count=0;status="unknown"
            try:
                orders=query_kits(a,body.power,body.phase,body.voltage,city_id,sid,body.consume)
                count=sum(1 for o in orders if isinstance(o,dict) and (p:=kit_candidate(o)) and surface_module_compatible(s,p) and kit_meets_consumption(p,body.consume))
                status="compatible" if count else "no_match"
            except SurfaceRejected:status="rejected"
            except HTTPException as err:
                if err.status_code==503:break
            result.append({"id":sid,"name":s["name"],"family":s.get("family"),"status":status,"count":count})
        return {"items":result,"total":len(rows),"nextOffset":offset+len(result) if result and offset+len(result)<len(rows) else None}

    @app.get("/api/fortlev/candidates/{rid}")
    def candidate(rid:str,c=Depends(ctx)):
        g["req_role"](c[1],roles);item=lookup(c[0],c[1].org_id,rid);return item if g['sv351_can_cost'](c[1]) else g['sv351_redact'](item,True)
    @app.post("/api/fortlev/kits")
    def generate(body:KitRequest,c=Depends(ctx)):
        from proposal_policy import allowed_brand
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        policy=g['sv_proposal_policy'](d,u.org_id)
        if body.system!="On-grid":raise HTTPException(422,"O gerador Fortlev ainda não documenta seleção de híbrido/off-grid. Não será sugerido kit incompatível.")
        city_id,city_center=resolve_city(a,u.org_id,body.city)
        selected_surface=None
        group=body.surface if body.surface in ROOF_GROUPS else None
        choices=[None]
        if body.surface:
            rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
            center=region_center(a,u.org_id,city_id,city_center)
            choices=group_surfaces(rows,group,center) if group else [s for s in rows if ident(s)==body.surface and surface_available(s,center)]
            if not choices:raise HTTPException(422,"Não há estrutura deste tipo disponível no centro de distribuição da Fortlev.")
        orders=[];effective_power=body.power;rejected=False
        targets=[body.power]
        if body.power is not None:
            targets.extend(t for t in sorted({round(math.ceil(body.power*2)/2,2),round(math.ceil(body.power*1.25*2)/2,2)}) if body.power<t<=min(1000,body.power*1.5))
        elif body.consume is not None:
            minimum=round(math.ceil(body.consume/80)*.62,3)
            targets.extend(t for t in sorted({minimum,round(math.ceil(minimum*1.25*2)/2,2)}) if 0<t<=1000)
        for target in targets:
            for s in choices:
                try:
                    raw_orders=query_kits(a,target,body.phase,body.voltage,city_id,ident(s) or None,body.consume)
                except SurfaceRejected:
                    if not group:raise
                    rejected=True;continue
                valid=[]
                for order in raw_orders:
                    if not isinstance(order,dict):continue
                    p=kit_candidate(order)
                    if p is None or not allowed_brand(p,policy.excludedBrands) or not kit_electrical_compatible(p,body.phase,body.voltage) or (s and not surface_module_compatible(s,p)):continue
                    if not kit_meets_consumption(p,body.consume):continue
                    if body.power is not None and target!=body.power and p["power"]<body.power*1000:continue
                    valid.append(order)
                if valid:
                    orders=valid;selected_surface=s;effective_power=target;break
            if orders:break
        if not orders and rejected and group:
            logging.getLogger("fortlev").warning("Fortlev grouped roof yielded no compatible kit: group=%s",group)
        if not isinstance(orders,list):raise HTTPException(502,"Resposta de kits inesperada.")
        result=[]
        catalog_images={}
        # Cached catalog belongs to this organization; image matching is by component ID.
        for key,entry in list(cache.items()):
            if key.startswith(u.org_id+":catalog:"):
                catalog_images.update({p["externalId"]:p["imageUrl"] for p in entry[1] if p.get("imageUrl")})
        from v17 import commercial_cash_totals, cent
        from decimal import Decimal
        rules=g['v236_quote_rules'](d,u.org_id) if body.comparison else None
        commission=g['v23_prefs'](d,u.org_id).commissionPct if body.comparison else 0
        roof=ROOF_GROUPS[group][1] if group else body.roofType
        for order in sorted((o for o in orders if isinstance(o,dict)),key=lambda o:numeric(o.get('final_price'),True) or float('inf')):
            if not body.comparison and len(result)>=6:break
            p=kit_candidate(order,catalog_images)
            if p is None or not allowed_brand(p,policy.excludedBrands) or not kit_electrical_compatible(p,body.phase,body.voltage) or (selected_surface and not surface_module_compatible(selected_surface,p)):continue
            if not kit_meets_consumption(p,body.consume):continue
            p.update(id="ftk-"+uuid.uuid4().hex,expiresAt=time.time()+900,selection=body.model_dump(),requestedPower=body.power,queryPower=effective_power,alternativePower=effective_power!=body.power,surfaceName=selected_surface["name"] if selected_surface else None,resolvedSurface=ident(selected_surface) or None,roofGroup=group)
            if body.comparison:
                _,sale,*_=commercial_cash_totals(cent(p['price']),p['panels'],roof,rules,commission,Decimal(0),False,0)
                p['salePrice']=float(sale)
            d.add(Candidate(id=p["id"],org_id=u.org_id,body=json.dumps(p,ensure_ascii=False)));result.append(p)
        result.sort(key=lambda x:x['salePrice'] if body.comparison else x['price'])
        d.commit();logging.getLogger("fortlev").warning("Fortlev kit generation: returned=%d normalized=%d",len(orders),len(result));return result if g['sv351_can_cost'](u) else g['sv351_redact'](result,True)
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
)
    @model_validator(mode="after")
    def validate_sizing(self):
        if self.power is None and self.consume is None:raise ValueError("Informe potência alvo ou consumo mensal.")
        return self

def kit_meets_consumption(candidate, consume):
    # Commercial reference: 620 Wp corresponds to 80 kWh/month.
    return consume is None or float(candidate['power']) / 620 * 80 + 1e-8 >= float(consume)


def matches_sizing(selection,mode,power,consume):
    if mode=="kwh":return selection.get("consume") is not None and abs(selection["consume"]-consume)<1e-6 and (selection.get("power") is None or abs(selection["power"]-power)<1e-6)
    return selection.get("power") is not None and abs(selection["power"]-power)<1e-6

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
        if not g['sv_catalog_allowed'](d,oid,p):raise HTTPException(422,'Kit contém marca não autorizada pela empresa.')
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
    @app.get("/api/fortlev/brands")
    def brands(c=Depends(ctx)):
        from proposal_policy import unique_brands,brand_groups
        d,u,_=c;g["req_role"](u,{"owner","admin","manager"})
        if not configured(d,u):return {"brands":[],"status":"not_configured"}
        a=client(d,u)
        values=[];products=[]
        for key,entry in list(cache.items()):
            if key.startswith(u.org_id+":catalog:"):
                products.extend(entry[1]);values.extend(p.get("brand") for p in entry[1])
        try:
            rows=cached(u.org_id+":manufacturers",lambda:a.pages("/manufacturer/"),3600)
            values.extend(m.get("name") for m in rows if isinstance(m,dict))
            if not products:
                try:
                    manufacturers={ident(m):m.get("name") for m in rows if isinstance(m,dict)}
                    raw=cached(u.org_id+":brand-components",lambda:remote(lambda:a.pages("/component/all")),600)
                    products=[normalize_component(x,None,manufacturers) for x in raw if isinstance(x,dict)]
                except (HTTPException,httpx.HTTPError,ValueError,TypeError,KeyError):pass
            return {"brands":unique_brands(values),"groups":brand_groups(products),"status":"ok"}
        except HTTPException:
            return {"brands":unique_brands(values),"groups":brand_groups(products),"status":"unavailable"}
    @app.get("/api/fortlev/catalog")
    def catalogue(refresh:bool=False,c=Depends(ctx)):
        d,u,_=c;g["read_kind"]("equipment",u);a=client(d,u)
        remote(a.login)
        center=(os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==u.org_id else None) or ident(a.city.get("distribution_center"))
        if not center and a.city.get("id"):
            city=remote(lambda:a.call("GET","/brazilian-city/"+str(a.city["id"])))
            center=ident(obj(city).get("distribution_center"))
        if not center:raise HTTPException(503,"Centro de distribuição Fortlev não identificado.")
        key=u.org_id+":catalog:"+center
        def fetch_catalog():
            rows=a.pages("/component/",{"distribution_center":center})
            def optional(path):
                try:return a.pages(path)
                except (httpx.HTTPError,ValueError,KeyError,TypeError):
                    logging.getLogger("fortlev").warning("Fortlev catalog enrichment unavailable: %s",path)
                    return []
            all_rows=optional("/component/all")
            manufacturers={ident(m):str(m["name"]) for m in optional("/manufacturer/") if isinstance(m,dict) and ident(m) and m.get("name")}
            products=merge_catalog(rows,all_rows,center,manufacturers)
            city_id=ident(a.city)
            commercial=[]
            if city_id:
                try:
                    commercial=a.pages("/order/single/list-products",{"distribution_center":center,"city_id":city_id})
                    products=merge_single_products(products,commercial,center,manufacturers)
                except (httpx.HTTPError,ValueError,KeyError,TypeError):
                    logging.getLogger("fortlev").warning("Fortlev commercial listing unavailable")
            else:logging.getLogger("fortlev").warning("Fortlev commercial listing: city ID absent from login")
            commercial_fields=sorted({k for r in commercial if isinstance(r,dict) for k in r})[:60]
            nested_fields=sorted({k for r in commercial if isinstance(r,dict) for k in obj(r.get("component"))})[:60]
            logging.getLogger("fortlev").warning("Fortlev commercial listing: rows=%d fields=%s component_fields=%s prices=%d stocks=%d",len(commercial),commercial_fields,nested_fields,sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products))
            # Log coverage and field names only; never raw payloads, credentials or tokens.
            fields=sorted({k for r in rows if isinstance(r,dict) for k in r.keys()})[:60]
            erp_fields=sorted({k for r in rows if isinstance(r,dict) for e in ([r["erp_infos"]] if isinstance(r.get("erp_infos"),dict) else r.get("erp_infos") or []) if isinstance(e,dict) for k in e.keys()})[:50]
            logging.getLogger("fortlev").warning("Fortlev catalogue: scoped=%d all=%d manufacturers=%d products=%d prices=%d stocks=%d photos=%d fields=%s erp_fields=%s",len(rows),len(all_rows),len(manufacturers),len(products),sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products),sum(p["hasPhoto"] for p in products),fields,erp_fields)
            return products
        if refresh:cache.pop(key,None)
        products=cached(key,fetch_catalog)
        from proposal_policy import allowed_brand
        excluded=g['sv_proposal_policy'](d,u.org_id).excludedBrands
        products=[p for p in products if allowed_brand(p,excluded)]
        return products if g['sv351_can_cost'](u) else g['sv351_redact'](products,True)
    @app.on_event("startup")
    def warm_connected_catalog():
        # Read-only cache warmup for a uniquely connected account. Never enumerate
        # or disclose commercial data across organizations; skip ambiguous setups.
        if os.getenv("FORTLEV_CATALOG_WARMUP","1")!="1":return
        from threading import Thread
        def run():
            try:
                with g["SessionLocal"]() as d:
                    Secret=g["SecretSetting"]
                    orgs=set(d.scalars(select(Secret.org_id).where(Secret.key=="fortlev_username")))
                    if os.getenv("FORTLEV_ORG_ID") and os.getenv("FORTLEV_USERNAME") and os.getenv("FORTLEV_PASSWORD"):
                        orgs.add(os.getenv("FORTLEV_ORG_ID"))
                    if len(orgs)!=1:return
                    oid=next(iter(orgs))
                    User=g["User"]
                    u=d.scalar(select(User).where(User.org_id==oid,User.role=="owner").limit(1))
                    if not u or not configured(d,u):return
                    products=catalogue(refresh=True,c=(d,u,None))
                    logging.getLogger("fortlev").warning("Fortlev live warmup completed: products=%d prices=%d stocks=%d photos=%d",len(products),sum(p["price"] is not None for p in products),sum(p["stock"] is not None for p in products),sum(p["hasPhoto"] for p in products))
                    # Read-only provider probe, exactly the reported failing configuration.
                    try:
                        a=client(d,u)
                        probe_surfaces=remote(lambda:a.pages("/surface/"))
                        center=region_center(a,oid)
                        eligible=[s for s in probe_surfaces if surface_available(s,center)]
                        logging.getLogger("fortlev").warning("Fortlev roof groups: %s",[(s.get("name"),surface_group(s)) for s in eligible])
                        logging.getLogger("fortlev").warning("Fortlev surface coverage: total=%d eligible=%d center_known=%s",len(probe_surfaces),len(eligible),bool(center))
                        # Representative valid Brazilian service combinations, not an exhaustive power grid.
                        probes=[(4.85,p,v,None) for p,v in ((1,"127"),(1,"220"),(2,"220"),(2,"380"),(3,"220"),(3,"380"))]
                        probes.extend((1.94,2,"220",ident(s)) for group in ROOF_GROUPS for s in group_surfaces(eligible,group,center)[:1])
                        for power,phase,voltage,sid in probes:
                            try:
                                result=query_kits(a,power,phase,voltage,None,sid)
                                logging.getLogger("fortlev").warning("Fortlev live matrix: power=%s phase=%s voltage=%s structure=%s returned=%d normalized=%d",power,phase,voltage,bool(sid),len(result),sum(kit_candidate(x) is not None for x in result if isinstance(x,dict)))
                            except HTTPException as err:
                                logging.getLogger("fortlev").warning("Fortlev live matrix failed: power=%s phase=%s voltage=%s structure=%s status=%s",power,phase,voltage,bool(sid),err.status_code)
                    except HTTPException as exc:
                        logging.getLogger("fortlev").warning("Fortlev live kit probe failed: status=%s",exc.status_code)
            except Exception as exc:
                logging.getLogger("fortlev").warning("Fortlev live warmup unavailable: %s",type(exc).__name__)
        Thread(target=run,name="fortlev-catalog-warmup",daemon=True).start()
    def resolve_city(a,oid,raw):
        if not raw.strip():return None,None
        parts=re.split(r"\s*[-/,]\s*([A-Za-z]{2})$",raw.strip())
        city=parts[0].strip();uf=parts[1].upper() if len(parts)>1 else ""
        try:
            cities=cached(oid+":cities",lambda:a.pages("/brazilian-city/"),3600)
            matches=[x for x in cities if norm(x.get("name"))==norm(city) and (not uf or str(x.get("state_abbreviation") or obj(x.get("state")).get("abbreviation") or "").upper()==uf)]
            if len(matches)==1:return ident(matches[0]) or None,ident(matches[0].get("distribution_center")) or None
        except (httpx.HTTPError,HTTPException,ValueError,KeyError,TypeError):
            logging.getLogger("fortlev").warning("Fortlev city lookup unavailable; using account city")
        return None,None
    def region_center(a,oid,city_id=None,city_center=None):
        if city_center:return city_center
        if city_id and city_id!=ident(a.city):return None
        return (os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==oid else None) or ident(a.city.get("distribution_center")) or None
    def eligible_surfaces(a,oid,center):
        return [s for s in cached(oid+":surfaces",lambda:a.pages("/surface/"),3600) if surface_available(s,center)]
    @app.get("/api/fortlev/surfaces")
    def surfaces(city:str="",c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        city_id,city_center=resolve_city(a,u.org_id,city)
        rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
        center=region_center(a,u.org_id,city_id,city_center)
        return [{"id":ident(s),"name":s["name"],"family":s.get("family")} for s in rows if surface_available(s,center)]
    @app.post("/api/fortlev/surfaces/check")
    def check_surfaces(body:KitRequest,offset:int=0,c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        if body.system!="On-grid":raise HTTPException(422,"A API não documenta geração específica de kits híbridos ou off-grid.")
        if offset<0:raise HTTPException(422,"Página inválida.")
        city_id,city_center=resolve_city(a,u.org_id,body.city)
        rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
        center=region_center(a,u.org_id,city_id,city_center)
        rows=[s for s in rows if surface_available(s,center)]
        rows.sort(key=lambda s:(ident(s)!=body.surface,str(s.get("name",""))))
        result=[]
        for s in rows[offset:offset+8]:
            sid=ident(s);count=0;status="unknown"
            try:
                orders=query_kits(a,body.power,body.phase,body.voltage,city_id,sid,body.consume)
                count=sum(1 for o in orders if isinstance(o,dict) and (p:=kit_candidate(o)) and surface_module_compatible(s,p) and kit_meets_consumption(p,body.consume))
                status="compatible" if count else "no_match"
            except SurfaceRejected:status="rejected"
            except HTTPException as err:
                if err.status_code==503:break
            result.append({"id":sid,"name":s["name"],"family":s.get("family"),"status":status,"count":count})
        return {"items":result,"total":len(rows),"nextOffset":offset+len(result) if result and offset+len(result)<len(rows) else None}

    @app.get("/api/fortlev/candidates/{rid}")
    def candidate(rid:str,c=Depends(ctx)):
        g["req_role"](c[1],roles);item=lookup(c[0],c[1].org_id,rid);return item if g['sv351_can_cost'](c[1]) else g['sv351_redact'](item,True)
    @app.post("/api/fortlev/kits")
    def generate(body:KitRequest,c=Depends(ctx)):
        from proposal_policy import allowed_brand
        d,u,_=c;g["req_role"](u,roles);a=client(d,u)
        policy=g['sv_proposal_policy'](d,u.org_id)
        if body.system!="On-grid":raise HTTPException(422,"O gerador Fortlev ainda não documenta seleção de híbrido/off-grid. Não será sugerido kit incompatível.")
        city_id,city_center=resolve_city(a,u.org_id,body.city)
        selected_surface=None
        group=body.surface if body.surface in ROOF_GROUPS else None
        choices=[None]
        if body.surface:
            rows=cached(u.org_id+":surfaces",lambda:a.pages("/surface/"),3600)
            center=region_center(a,u.org_id,city_id,city_center)
            choices=group_surfaces(rows,group,center) if group else [s for s in rows if ident(s)==body.surface and surface_available(s,center)]
            if not choices:raise HTTPException(422,"Não há estrutura deste tipo disponível no centro de distribuição da Fortlev.")
        orders=[];effective_power=body.power;rejected=False
        targets=[body.power]
        if body.power is not None:
            targets.extend(t for t in sorted({round(math.ceil(body.power*2)/2,2),round(math.ceil(body.power*1.25*2)/2,2)}) if body.power<t<=min(1000,body.power*1.5))
        elif body.consume is not None:
            minimum=round(math.ceil(body.consume/80)*.62,3)
            targets.extend(t for t in sorted({minimum,round(math.ceil(minimum*1.25*2)/2,2)}) if 0<t<=1000)
        for target in targets:
            for s in choices:
                try:
                    raw_orders=query_kits(a,target,body.phase,body.voltage,city_id,ident(s) or None,body.consume)
                except SurfaceRejected:
                    if not group:raise
                    rejected=True;continue
                valid=[]
                for order in raw_orders:
                    if not isinstance(order,dict):continue
                    p=kit_candidate(order)
                    if p is None or not allowed_brand(p,policy.excludedBrands) or not kit_electrical_compatible(p,body.phase,body.voltage) or (s and not surface_module_compatible(s,p)):continue
                    if not kit_meets_consumption(p,body.consume):continue
                    if body.power is not None and target!=body.power and p["power"]<body.power*1000:continue
                    valid.append(order)
                if valid:
                    orders=valid;selected_surface=s;effective_power=target;break
            if orders:break
        if not orders and rejected and group:
            logging.getLogger("fortlev").warning("Fortlev grouped roof yielded no compatible kit: group=%s",group)
        if not isinstance(orders,list):raise HTTPException(502,"Resposta de kits inesperada.")
        result=[]
        catalog_images={}
        # Cached catalog belongs to this organization; image matching is by component ID.
        for key,entry in list(cache.items()):
            if key.startswith(u.org_id+":catalog:"):
                catalog_images.update({p["externalId"]:p["imageUrl"] for p in entry[1] if p.get("imageUrl")})
        from v17 import commercial_cash_totals, cent
        from decimal import Decimal
        rules=g['v236_quote_rules'](d,u.org_id) if body.comparison else None
        commission=g['v23_prefs'](d,u.org_id).commissionPct if body.comparison else 0
        roof=ROOF_GROUPS[group][1] if group else ''
        for order in sorted((o for o in orders if isinstance(o,dict)),key=lambda o:numeric(o.get('final_price'),True) or float('inf')):
            if not body.comparison and len(result)>=6:break
            p=kit_candidate(order,catalog_images)
            if p is None or not allowed_brand(p,policy.excludedBrands) or not kit_electrical_compatible(p,body.phase,body.voltage) or (selected_surface and not surface_module_compatible(selected_surface,p)):continue
            if not kit_meets_consumption(p,body.consume):continue
            p.update(id="ftk-"+uuid.uuid4().hex,expiresAt=time.time()+900,selection=body.model_dump(),requestedPower=body.power,queryPower=effective_power,alternativePower=effective_power!=body.power,surfaceName=selected_surface["name"] if selected_surface else None,resolvedSurface=ident(selected_surface) or None,roofGroup=group)
            if body.comparison:
                _,sale,*_=commercial_cash_totals(cent(p['price']),p['panels'],roof,rules,commission,Decimal(0),False,0)
                p['salePrice']=float(sale)
            d.add(Candidate(id=p["id"],org_id=u.org_id,body=json.dumps(p,ensure_ascii=False)));result.append(p)
        result.sort(key=lambda x:x['salePrice'] if body.comparison else x['price'])
        d.commit();logging.getLogger("fortlev").warning("Fortlev kit generation: returned=%d normalized=%d",len(orders),len(result));return result if g['sv351_can_cost'](u) else g['sv351_redact'](result,True)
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
