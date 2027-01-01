"""Fortlev Partner API: read-only catalogue and non-persistent kit generation."""
import io, json, math, os, re, time, unicodedata, uuid, zipfile
from threading import Lock
from contextvars import ContextVar
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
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

def study_specs(family, tech):
    # Only scalar, unit-specific fields. Never infer missing thermal coefficients.
    stc, inp = obj(tech.get("stc")), obj(tech.get("input"))
    if family == 'module':
        pairs = {'voc': stc.get('v_oc'), 'vmp': stc.get('v_mp'), 'imp': stc.get('i_mp'),
                 'isc': stc.get('i_sc'), 'system': tech.get('max_system_voltage')}
        for field in ('width', 'height'):
            mm = numeric(tech.get(field + '_mm'), True)
            if mm and 300 <= mm <= 4000:
                pairs[field] = mm / 1000
    elif family == 'inverter':
        pairs = {'max': inp.get('max_dc_voltage'), 'start': inp.get('start_voltage'),
                 'lo': inp.get('min_mppt_voltage'), 'hi': inp.get('max_mppt_voltage'),
                 'tracks': inp.get('mppt_count'), 'ports': inp.get('inputs_per_mppt'),
                 'amps': inp.get('max_current_per_mppt'), 'short': inp.get('max_short_circuit_current_per_mppt')}
    else:
        return {}
    return {k: numeric(v) for k, v in pairs.items() if numeric(v, True) and numeric(v) <= 10000}


def normalize_component(c,center,manufacturers=None,scoped=False):
    t=obj(c.get("tech_data"));out=obj(t.get("output"));inp=obj(t.get("input"))
    e=erp_for_center(c,center,scoped)
    manufacturer=c.get("manufacturer");brand=obj(manufacturer).get("name") or (manufacturers or {}).get(ident(manufacturer),"")
    power=numeric(out.get("nominal_power"),True) if c.get("family")=="inverter" else numeric(obj(t.get("stc")).get("p_max"),True)
    if c.get("family")=="inverter" and power is None:power=numeric(t.get("catalog_power"),True)
    photo=image_url(c.get("image"))
    active=e.get("is_active")
    return {"studySpecs":study_specs(c.get("family"),t),"id":"ft-"+ident(c),"externalId":ident(c),"name":str(c.get("name") or c.get("code") or "Componente"),"sku":str(c.get("code") or ""),"brand":str(brand or ""),"model":str(c.get("code") or ""),"kind":KINDS.get(c.get("family"),"Outros"),"power":power,"capacityWh":numeric(t.get("capacity_wh"),True),"price":numeric(e.get("single_price"),True),"stock":numeric(e.get("available_to_reserve")),"inventory":numeric(e.get("inventory")),"futureStock":numeric(e.get("inventory_future")),"futureDate":e.get("inventory_future_expected_date"),"active":active if isinstance(active,bool) else None,"phases":out.get("ac_phases") or [],"voltages":out.get("ac_nominal_voltages") or [],"maxPvPower":numeric(inp.get("max_pv_power"),True),"batteryInput":bool(t.get("battery_input")),"technology":str(t.get("technology") or ""),"supplier":"Fortlev Solar","source":"fortlev","hasPhoto":bool(photo),"imageUrl":photo,"updated":c.get("updated_at"),"stockCenter":center}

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
        p["studySpecs"] = {**fallback["studySpecs"], **p["studySpecs"]}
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

# A single kit lookup must finish well before the reverse-proxy deadline.
KIT_SEARCH_SECONDS=22.0
KIT_AUTO_SEARCH_SECONDS=12.0
KIT_PROBE_SECONDS=6.0
KIT_COMPARISON_WORKERS=4
KIT_RECENT_SECONDS=120
KIT_DEADLINE=ContextVar("fortlev_kit_deadline",default=None)

def remaining_kit_time():
    deadline=KIT_DEADLINE.get()
    return float("inf") if deadline is None else max(0,deadline-time.monotonic())

def kit_request_timeout(maximum=20):
    remaining=remaining_kit_time()
    if remaining<=0:raise httpx.ReadTimeout("Kit search deadline exceeded")
    return min(maximum,remaining)

def bounded_comparison(combinations,query,deadline):
    # Never wait for a slow secondary supplier query before returning finished
    # official orders. Pending jobs are cancelled; running I/O has its own
    # remaining deadline and does not touch the database.
    pool=ThreadPoolExecutor(max_workers=KIT_COMPARISON_WORKERS)
    pending={};todo=iter(combinations);exhausted=False
    def invoke(target,surface):
        token=KIT_DEADLINE.set(deadline)
        try:return query(target,surface)
        finally:KIT_DEADLINE.reset(token)
    def fill():
        nonlocal exhausted
        while len(pending)<KIT_COMPARISON_WORKERS and not exhausted and time.monotonic()<deadline:
            try:target,surface=next(todo)
            except StopIteration:exhausted=True;break
            pending[pool.submit(invoke,target,surface)]=(target,surface)
    try:
        fill()
        while pending:
            done,_=wait(tuple(pending),timeout=max(0,deadline-time.monotonic()),return_when=FIRST_COMPLETED)
            if not done:break
            for future in done:
                target,surface=pending.pop(future)
                try:yield target,surface,future.result(),None
                except HTTPException as exc:yield target,surface,[],exc
            fill()
        if pending or not exhausted:
            yield None,None,[],HTTPException(503,"Tempo limite da consulta Fortlev. Tente novamente para ampliar a busca.")
    finally:
        pool.shutdown(wait=False,cancel_futures=True)

class PartnerAPI:
    def __init__(self,username,password,transport=None):
        self.username=username;self.password=password;self.token=None;self.expires=0;self.city={};self.lock=Lock()
        self.client=httpx.Client(base_url=BASE,timeout=20,transport=transport)
    def login(self):
        with self.lock:
            if self.token and time.monotonic()<self.expires:return
            r=self.client.post("/user/login",data={"username":self.username,"password":self.password},timeout=kit_request_timeout())
            r.raise_for_status();j=r.json()
            if not j.get("access_token"):raise ValueError("Token ausente")
            self.token=j["access_token"];self.city=obj(j.get("brazilian_city"));self.expires=time.monotonic()+59*3600
    def call(self,method,path,**kwargs):
        for attempt in range(2):
            self.login()
            r=self.client.request(method,path,headers={"Authorization":"Bearer "+self.token},timeout=kit_request_timeout(KIT_PROBE_SECONDS if path=="/order/" else 20),**kwargs)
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
        for attempt in range(2):
            try:
                return a.candidates(power,phase,voltage,city_id,surface) if power is not None else a.candidates(None,phase,voltage,city_id,surface,consume=consume)
            except httpx.HTTPStatusError as exc:
                if attempt or exc.response.status_code not in (502,503,504) or remaining_kit_time()<1:raise
            except (httpx.ConnectError,httpx.ReadError,httpx.RemoteProtocolError,httpx.TimeoutException):
                if attempt or remaining_kit_time()<1:raise
            time.sleep(.2)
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
                if code in (400,404,422) and reason=="no_match":return []
                raise kit_upstream_error(code,reason) from None
            except (httpx.RequestError,ValueError,KeyError,TypeError) as exc:
                logger.warning("Fortlev kit retry failed: %s",type(exc).__name__)
                raise HTTPException(502,"Não foi possível concluir a consulta à Fortlev. Tente novamente.") from None
        else:
            if code in (400,404,422) and reason=="no_match":return []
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

def component_watts(c):
    from proposal_policy import brand_category
    value=numeric(c.get('power'),True)
    if value is not None:return value
    name=str(c.get('name') or '')
    if brand_category(c) in ('inverter','micro'):
        match=re.search(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(kw|kva|k|w)\b',name,re.I)
        if match:
            value=float(match.group(1).replace(',','.'))
            return value*(1000 if match.group(2).lower() in ('kw','k') else 1) if match.group(2).lower()!='kva' else None
    else:
        match=re.search(r'(?<!\d)(\d{3,4}(?:[.,]\d+)?)\s*(?:wp?|watts?)\b',name,re.I)
        if match:return float(match.group(1).replace(',','.'))
    return None

def kit_dc_screen(kit,max_overload_pct=50):
    """Commercial aggregate DC/AC ceiling; not a string or MPPT calculation."""
    from proposal_policy import brand_category
    components=kit.get('components') or kit.get('kitComponents') or []
    modules=[c for c in components if brand_category(c)=='module']
    inverters=[c for c in components if brand_category(c) in ('inverter','micro')]
    if not modules or not inverters:return 'unknown'
    def watts(c):return component_watts(c)
    known_modules=all(watts(c) is not None for c in modules)
    dc=sum(watts(c)*c.get('quantity',1) for c in modules) if known_modules else numeric(kit.get('power'),True)
    if dc is None:return 'unknown'
    limits=[]
    for c in inverters:
        nominal=watts(c);manufacturer=numeric(c.get('maxPvPower'),True)
        if nominal is None:return 'unknown'
        ceiling=nominal*(1+max_overload_pct/100)
        limit=min(ceiling,manufacturer) if manufacturer is not None else ceiling
        limits.append(limit*c.get('quantity',1))
    return 'exceeds' if dc>sum(limits)+1e-6 else 'ok'

def high_power_module(c):
    from proposal_policy import brand_category
    if brand_category(c)!='module':return False
    power=numeric(c.get('power'),True)
    if power is None:
        match=re.search(r'(?<!\d)(\d{3,4}(?:[.,]\d+)?)\s*(?:wp?|watts?)\b',c.get('name',''),re.I)
        power=float(match.group(1).replace(',','.')) if match else None
    return power is not None and power>=700

def kit_electrical_compatible(kit,phase,voltage,max_overload_pct=50):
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
    return kit_dc_screen(kit,max_overload_pct)!='exceeds'

def kit_candidate(order,catalog_images=None,catalog_specs=None):
    catalog_images=catalog_images or {}
    catalog_specs=catalog_specs or {}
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
            component['power']=numeric(output.get('nominal_power'),True) or numeric(tech.get('catalog_power'),True)
            component['maxPvPower']=numeric(obj(tech.get('input')).get('max_pv_power'),True)
        elif component['kind']=='Módulo':
            component['power']=numeric(obj(tech.get('stc')).get('p_max'),True)
        # The order endpoint may return only a component summary. Supplement
        # technical metadata exclusively from the same official component ID.
        spec=catalog_specs.get(component['id'],{})
        for key in ('brand','model','power','maxPvPower','phases','voltages','imageUrl'):
            if not component.get(key) and spec.get(key):component[key]=spec[key]
        if component['kind'] in ('Módulo','Inversor') and not component.get('power'):
            component['power']=component_watts(component)
    modules=[c for c in components if c['kind']=='Módulo']
    # For a homogeneous module model only, the official kit DC power and
    # module quantity provide a cross-check/fallback when nameplate is absent.
    if len({c['id'] for c in modules})==1 and all(not c.get('power') for c in modules):
        watts=power*1000/sum(c['quantity'] for c in modules)
        if 100<=watts<=1000 and abs(watts-round(watts))<1e-6:
            for c in modules:c['power']=round(watts);c['powerSource']='kit_total'
    # Verify the advertised kit power against the actual module composition.
    # Allow only 10 W for rounding of the supplier's kWp field.
    if all(component_watts(c) is not None for c in modules):
        actual_watts=sum(component_watts(c)*c['quantity'] for c in modules)
        if abs(actual_watts-power*1000)>10+1e-6:return None
        power=actual_watts/1000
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
    reuseRecent:bool=False
    panelCount:int|None=Field(default=None,ge=1,le=1000)
    moduleQuery:str=Field(default='',max_length=200)
    inverterQuery:str=Field(default='',max_length=200)
    roofType:str=Field(default='',pattern='^(|Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)$')
    @model_validator(mode="after")
    def validate_sizing(self):
        if self.power is None and self.consume is None:raise ValueError("Informe potência alvo ou consumo mensal.")
        return self

class CustomKitLine(BaseModel):
    id:str=Field(min_length=1,max_length=150)
    quantity:int=Field(ge=1,le=10000)
    manualPrice:float|None=Field(default=None,gt=0,le=10000000)
    overridePrice:float|None=Field(default=None,gt=0,le=10000000)
    name:str|None=Field(default=None,min_length=1,max_length=200)
    kind:str|None=Field(default=None,pattern='^(Módulo|Inversor|Microinversor|Estrutura|Acessório|Bateria)$')
    power:float|None=Field(default=None,gt=0,le=1000000)

class CustomKitRequest(BaseModel):
    proposalId:str|None=Field(default=None,max_length=80)
    originalId:str=Field(default='',max_length=150)
    external:bool=False
    selection:KitRequest
    items:list[CustomKitLine]=Field(min_length=1,max_length=150)
    freight:float|None=Field(default=None,ge=0,le=10000000)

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
    ctx=g["context"];Record=g["Record"];apis={};cache={};lock=Lock();recent_lock=Lock();recent_orders={}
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
    def recent_query(a,oid,target,phase,voltage,city,surface,consume,reuse):
        # Reuse only recent successful raw responses from the same authenticated
        # account and exact electrical parameters. Policy and price calculations
        # are applied again on every request. Explicit refresh always calls upstream.
        key=(oid,a,target,phase,voltage,city,surface,consume if target is None else None)
        now=time.monotonic()
        with recent_lock:
            entry=recent_orders.get(key)
            if reuse and entry and entry[0]>now:return entry[1]
        result=query_kits(a,target,phase,voltage,city,surface,consume)
        if result:
            with recent_lock:
                for k,(expires,_) in list(recent_orders.items()):
                    if expires<=time.monotonic() or (k[0]==oid and k[1] is not a):recent_orders.pop(k,None)
                if len(recent_orders)>=128:recent_orders.pop(next(iter(recent_orders)))
                recent_orders[key]=(time.monotonic()+KIT_RECENT_SECONDS,result)
        return result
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
        if not p.get("externalKit") and p["expiresAt"]<time.time():raise HTTPException(409,"Cotação Fortlev expirada. Gere novamente o kit.")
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
                    # Expensive diagnostic matrix is opt-in; never compete with sales searches on every restart.
                    if os.getenv("FORTLEV_KIT_DIAGNOSTICS","0")!="1":return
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
    def custom_catalog(d,u,city):
        a=client(d,u);remote(a.login)
        city_id,city_center=resolve_city(a,u.org_id,city)
        if city_id and not city_center:
            try:
                detail=remote(lambda:a.call("GET","/brazilian-city/"+city_id))
                city_center=ident(obj(detail).get("distribution_center")) or None
            except HTTPException:pass
        center=region_center(a,u.org_id,city_id,city_center)
        regional=bool(city_id and center)
        if not regional:
            # Account-centre prices are useful estimates, not destination quotations.
            city_id=ident(a.city) or None
            center=(os.getenv("FORTLEV_DISTRIBUTION_CENTER") if os.getenv("FORTLEV_ORG_ID")==u.org_id else None) or ident(a.city.get("distribution_center")) or None
            if not center and city_id:
                try:center=ident(obj(remote(lambda:a.call("GET","/brazilian-city/"+city_id))).get("distribution_center")) or None
                except HTTPException:pass
        if not center:raise HTTPException(422,"Centro de distribuição da conta Fortlev indisponível. Confira a conexão com a distribuidora.")
        def load():
            rows=a.pages("/component/",{"distribution_center":center})
            def optional(path,params=None):
                try:return a.pages(path,params)
                except (httpx.HTTPError,HTTPException,ValueError,KeyError,TypeError):return []
            manufacturers={ident(m):str(m.get("name") or "") for m in optional("/manufacturer/") if isinstance(m,dict)}
            products=merge_catalog(rows,optional("/component/all"),center,manufacturers)
            commercial=optional("/order/single/list-products",{"distribution_center":center,"city_id":city_id}) if city_id else []
            return merge_single_products(products,commercial,center,manufacturers)
        products=cached(u.org_id+":custom-catalog:"+center+":"+(city_id or ""),load,120)
        from proposal_policy import allowed_brand
        policy=g['sv_proposal_policy'](d,u.org_id)
        return [{**p,"regionalConfirmed":regional} for p in products if allowed_brand(p,policy.excludedBrands)],a,center

    @app.get("/api/fortlev/custom-catalog")
    def custom_catalogue(city:str,c=Depends(ctx)):
        d,u,_=c;g["req_role"](u,roles)
        products,_,_=custom_catalog(d,u,city)
        return products if g["sv351_can_cost"](u) else g["sv351_redact"](products,True)

    @app.post("/api/fortlev/custom-kit")
    def custom_kit(body:CustomKitRequest,c=Depends(ctx)):
        from proposal_policy import allowed_brand,brand_category
        from decimal import Decimal
        from v17 import cent
        d,u,_=c;g["req_role"](u,roles)
        privileged=g["sv351_can_cost"](u)
        if not privileged and (not body.originalId or body.freight is not None or any(x.manualPrice is not None or x.overridePrice is not None or x.name is not None or x.kind is not None or x.power is not None for x in body.items)):
            raise HTTPException(403,"Somente proprietário e administrador podem montar do zero ou informar custos e equipamentos livres.")
        selection=body.selection
        original={}
        if body.originalId:
            if body.proposalId:original=g['sv449_saved_kit'](d,u,body.proposalId,body.originalId) or {}
            if not original:
                row=d.get(Candidate,body.originalId)
                if not row or row.org_id!=u.org_id:raise HTTPException(404,"Kit original não encontrado.")
                original=json.loads(row.body)
        if original.get('supplier')=='Solfácil':raise HTTPException(422,'Kit Solfácil não pode ser editado aqui. Consulte outro kit ou use a montagem própria.')
        external=body.external or bool(original.get('externalKit'))
        if not external and selection.system!='On-grid':raise HTTPException(422,'Montagem Fortlev disponível para sistemas on-grid.')
        if not privileged and external!=bool(original.get('externalKit')):raise HTTPException(403,'Origem do kit não pode ser alterada.')
        products,a,center=([],None,None) if external else custom_catalog(d,u,selection.city)
        catalog={p['externalId']:p for p in products}
        previous={str(p['id']):p for p in original.get('components',[])}
        seen=set();components=[];total=Decimal(0);stock_verified=bool(products) and all(p.get('regionalConfirmed') for p in products)
        for line in body.items:
            if line.id in seen:raise HTTPException(422,"Equipamentos duplicados. Some as quantidades.")
            seen.add(line.id)
            old=previous.get(line.id,{})
            if external:
                if not old and not privileged:raise HTTPException(403,"Adição de equipamento livre exclusiva do proprietário e administrador.")
                if not privileged or not line.name:
                    if not old:raise HTTPException(422,"Informe nome, tipo e valor do equipamento.")
                    comp={**old,"quantity":line.quantity}
                    price=old.get("unitPrice")
                    if privileged and line.overridePrice is not None:price=line.overridePrice;comp.update(priceSource="override",priceChangedBy=u.id)
                else:
                    name=line.name.strip()
                    if not name or not line.kind:raise HTTPException(422,"Informe nome e tipo do equipamento.")
                    comp={"id":line.id,"name":name,"kind":line.kind,"quantity":line.quantity,"power":line.power,"priceSource":"manual","priceChangedBy":u.id}
                    if brand_category(comp) in ("module","inverter","micro"):
                        comp["power"]=component_watts(comp)
                        if not comp["power"]:raise HTTPException(422,"Informe a potência nominal de "+name)
                    price=line.overridePrice if line.overridePrice is not None else line.manualPrice
                if price is None:raise HTTPException(422,"Valor unitário não informado.")
                comp["unitPrice"]=float(cent(price))
                if not allowed_brand(comp,g['sv_proposal_policy'](d,u.org_id).excludedBrands):raise HTTPException(422,"Marca não autorizada.")
                components.append(comp);total+=cent(price)*line.quantity;stock_verified=False
                continue
            p=catalog.get(line.id)
            if p is None:
                # An original, still-valid line can be retained/reduced even when
                # it is omitted from the component listing. Never invent a price.
                if not old or line.quantity>old.get('quantity',0) or (not original.get('savedKit') and original.get('expiresAt',0)<time.time()) or original.get('selection',{}).get('city')!=selection.city:raise HTTPException(422,"Equipamento não localizado no catálogo: "+str(old.get('name') or line.id))
                p={**old,"price":old.get("unitPrice"),"stock":None,"regionalConfirmed":False}
                stock_verified=False
            if p.get('active') is False:raise HTTPException(422,"Equipamento inativo: "+p['name'])
            stock=p.get('stock')
            if stock is not None and line.quantity>stock:raise HTTPException(422,"Estoque insuficiente: "+p['name'])
            if stock is None:
                if line.quantity>old.get('quantity',0) or (not original.get('savedKit') and original.get('expiresAt',0)<time.time()) or original.get('selection',{}).get('city')!=selection.city:raise HTTPException(422,"Estoque não confirmado para a quantidade de "+p['name'])
                stock_verified=False
            catalog_price=p.get('price')
            price=line.overridePrice if line.overridePrice is not None else (old.get('unitPrice') if old.get('priceSource')=='override' else catalog_price)
            if price is None:
                price=line.manualPrice if line.manualPrice is not None else old.get('unitPrice')
                if price is None:raise HTTPException(422,"Informe o preço unitário cotado de "+p['name'])
            # Prefer verified catalogue values; preserve technical metadata from the same component.
            comp={**old,**{k:v for k,v in p.items() if v not in (None,"",[],{})}}
            comp.update(id=line.id,quantity=line.quantity,unitPrice=float(cent(price)),catalogUnitPrice=catalog_price,priceSource='override' if line.overridePrice is not None else ('manual' if catalog_price is None else 'catalog'))
            if line.overridePrice is not None:comp['priceChangedBy']=u.id
            elif old.get('priceSource')=='override' and old.get('unitPrice') is not None:comp.update(priceSource='override',priceChangedBy=old.get('priceChangedBy'))
            else:comp.pop('priceChangedBy',None)
            comp.pop('price',None)
            if not allowed_brand(comp,g['sv_proposal_policy'](d,u.org_id).excludedBrands):raise HTTPException(422,"Marca não autorizada.")
            components.append(comp);total+=cent(price)*line.quantity
        modules=[p for p in components if brand_category(p)=='module']
        inverters=[p for p in components if brand_category(p) in ('inverter','micro')]
        if not modules or not inverters or any(component_watts(p) is None for p in modules+inverters):raise HTTPException(422,"Inclua módulos e inversores com potência identificada.")
        power=sum(component_watts(p)*p['quantity'] for p in modules)
        policy=g['sv_proposal_policy'](d,u.org_id)
        kit={'components':components,'power':power}
        if not external and any(high_power_module(p) for p in modules) and selection.phase!=3 and not all(brand_category(p)=='micro' for p in inverters):raise HTTPException(422,"Módulos de 700 Wp ou mais exigem microinversor compatível ou inversor trifásico.")
        if not external and kit_dc_screen(kit,policy.maxOverloadPct)=='exceeds':raise HTTPException(422,"Overload acima do limite configurado ou da potência FV admitida pelo fabricante. Confira os módulos e o inversor.")
        if not external and (not kit_electrical_compatible(kit,selection.phase,selection.voltage,policy.maxOverloadPct) or kit_dc_screen(kit,policy.maxOverloadPct)!='ok'):raise HTTPException(422,"Equipamentos incompatíveis com a ligação elétrica ou dados técnicos insuficientes. Confira fase, tensão e ficha técnica.")
        group=selection.surface if selection.surface in ROOF_GROUPS else None
        surfaces=eligible_surfaces(a,u.org_id,center) if selection.surface and not external else []
        choices=group_surfaces(surfaces,group,center) if group else [x for x in surfaces if ident(x)==selection.surface]
        if selection.surface and not external and not any(surface_module_compatible(x,kit) for x in choices):raise HTTPException(422,"Módulos incompatíveis com a estrutura selecionada.")
        # Preserve the supplier's original freight; do not require a manual estimate.
        # Legacy clients can still provide a freight value for a new kit.
        freight=original.get('freight') if original else body.freight
        freight=freight if freight is not None else 0
        if power>1000000:raise HTTPException(422,"Potência acima do limite de 1.000 kWp.")
        panels=sum(p['quantity'] for p in modules)
        kit.update(id='ftk-'+uuid.uuid4().hex,name='Kit personalizado • '+str(round(power/1000,3))+' kWp',kind='Kit fotovoltaico',supplier='Fornecedor externo' if external else 'Fortlev Solar',source='fortlev-kit',customKit=True,externalKit=external,stock=1,stockVerified=stock_verified,regionalConfirmed=bool(products) and all(p.get('regionalConfirmed') for p in products),price=float(total+cent(freight)),freight=float(cent(freight)),panels=panels,module=', '.join(p['name'] for p in modules),inverter=', '.join(p['name'] for p in inverters),fortlevReference='',selection=selection.model_dump(),expiresAt=time.time()+900,dcSizingStatus='manual_review' if external else 'ok',maxOverloadPct=policy.maxOverloadPct,roofGroup=group,generationWarning=not kit_meets_consumption(kit,selection.consume))
        from v17 import commercial_cash_totals
        rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
        _,sale,*_=commercial_cash_totals(cent(kit['price']),panels,selection.roofType,rules,commission,Decimal(0),False,0)
        kit['salePrice']=float(sale)
        d.add(Candidate(id=kit['id'],org_id=u.org_id,body=json.dumps(kit,ensure_ascii=False)));d.commit()
        return kit if privileged else g['sv351_redact'](kit,True)

    @app.post("/api/fortlev/kits")
    def generate(body:KitRequest,c=Depends(ctx)):
        fast=body.comparison and body.reuseRecent and not (body.panelCount or body.moduleQuery or body.inverterQuery)
        token=KIT_DEADLINE.set(time.monotonic()+(KIT_AUTO_SEARCH_SECONDS if fast else KIT_SEARCH_SECONDS))
        try:return generate_impl(body,c)
        finally:KIT_DEADLINE.reset(token)
    def generate_impl(body,c):
        from proposal_policy import allowed_brand
        d,u,_=c;g["req_role"](u,roles)
        if (body.panelCount is not None or body.moduleQuery or body.inverterQuery) and not g['sv351_can_cost'](u):raise HTTPException(403,'Seleção manual de quantidade exclusiva do proprietário e administrador.')
        a=client(d,u)
        policy=g['sv_proposal_policy'](d,u.org_id)
        if body.system!="On-grid":raise HTTPException(422,"O gerador Fortlev ainda não documenta seleção de híbrido/off-grid. Não será sugerido kit incompatível.")
        started=time.monotonic();oid=u.org_id
        # City and roof metadata are independent network reads; overlap cold-cache latency.
        if body.surface and body.city.strip() and body.comparison:
            deadline=KIT_DEADLINE.get()
            def fetch_surfaces():
                token=KIT_DEADLINE.set(deadline)
                try:return cached(oid+':surfaces',lambda:a.pages('/surface/'),3600)
                finally:KIT_DEADLINE.reset(token)
            with ThreadPoolExecutor(max_workers=1) as pool:
                surface_future=pool.submit(fetch_surfaces)
                city_id,city_center=resolve_city(a,u.org_id,body.city)
                rows=surface_future.result()
        else:
            city_id,city_center=resolve_city(a,u.org_id,body.city)
            rows=cached(u.org_id+':surfaces',lambda:a.pages('/surface/'),3600) if body.surface else []
        selected_surface=None
        group=body.surface if body.surface in ROOF_GROUPS else None
        choices=[None]
        if body.surface:
            center=region_center(a,u.org_id,city_id,city_center)
            choices=group_surfaces(rows,group,center) if group else [s for s in rows if ident(s)==body.surface and surface_available(s,center)]
            if not choices:raise HTTPException(422,"Não há estrutura deste tipo disponível no centro de distribuição da Fortlev.")
        rejected=False
        targets=[body.power]
        if body.power is not None:
            targets.extend(t for t in sorted({round(math.ceil(body.power*2)/2,2),round(math.ceil(body.power*1.25*2)/2,2)}) if body.power<t<=min(1000,body.power*1.5))
        elif body.consume is not None:
            minimum=round(math.ceil(body.consume/80)*.62,3)
            targets.extend(t for t in sorted({minimum,round(math.ceil(minimum*1.25*2)/2,2)}) if 0<t<=1000)
        # Comparison explores every allowed sizing/roof combination, not just
        # the first nonempty answer. Keep the legacy single-search contract.
        if body.comparison and body.consume is not None:
            # The 620 Wp reference rounds the panel count upward, but it is
            # not a minimum DC power for every other module model.
            minimum=math.ceil(body.consume*620/80)/1000
            if 0<minimum<=1000:
                for t in (minimum,round(math.ceil(minimum*2)/2,2)):
                    if 0<t<=1000 and t not in targets:targets.append(t)
            if None not in targets:targets.append(None)
        if body.comparison and body.power is not None:
            intermediate=round(math.ceil(body.power*1.1*2)/2,2)
            if body.power<intermediate<=min(1000,body.power*1.5) and intermediate not in targets:
                targets.append(intermediate)
        # The Fortlev SDK documents target_power=0 as catalog retrieval.
        # Keep it internal, scoped to the same phase, voltage, city and roof.
        # For comparison, combine it with targeted requests, not instead of them.
        if body.comparison:targets.append(0)
        # Interactive consumption search starts with the supplier's native kWh
        # query, then the reference power; keep all electrical filters intact.
        if body.comparison and body.reuseRecent and body.consume is not None:
            targets=[None]+[t for t in targets if t is not None]
        catalog_min=body.consume*620/80 if body.consume is not None else body.power*1000
        catalog_max=1000000 if body.panelCount else min(1000000,(body.power*1000 if body.power is not None else catalog_min)*1.5)
        catalog_images={};catalog_specs={}
        for key,entry in list(cache.items()):
            if key.startswith(u.org_id+":catalog:") and entry[0]>time.monotonic():
                for product in entry[1]:
                    if product.get('externalId'):catalog_specs[product['externalId']]=product
        if body.comparison:
            # Component enrichment is useful but must not consume the entire
            # interactive search budget when the supplier catalog is slow.
            enrich_token=KIT_DEADLINE.set(min(KIT_DEADLINE.get(),time.monotonic()+(1.5 if body.reuseRecent else 4)))
            try:
                def load_specs():
                    deadline=KIT_DEADLINE.get()
                    def load_manufacturers():
                        token=KIT_DEADLINE.set(deadline)
                        try:return {ident(m):m.get('name') for m in cached(oid+':manufacturers',lambda:a.pages('/manufacturer/'),3600) if isinstance(m,dict)}
                        except HTTPException:return {}
                        finally:KIT_DEADLINE.reset(token)
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        future=pool.submit(load_manufacturers)
                        raw=cached(u.org_id+':brand-components',lambda:a.pages('/component/all'),600)
                        manufacturers=future.result()
                    return {ident(c):normalize_component(c,None,manufacturers) for c in raw if isinstance(c,dict) and ident(c)}
                specs=cached(u.org_id+':normalized-kit-specs',load_specs,300)
                for cid,product in specs.items():
                    prior=catalog_specs.get(cid,{})
                    catalog_specs[cid]={**prior,**{k:v for k,v in product.items() if v not in (None,'',[],{})}}
            except HTTPException:
                logging.getLogger("fortlev").warning("Fortlev component specs unavailable; using order metadata")
            finally:KIT_DEADLINE.reset(enrich_token)
        if body.comparison:
            # Probe distinct minimum system powers for actual catalog modules.
            # No invented module IDs or unsupported supplier request fields.
            # Bound extra requests per roof to avoid overwhelming the supplier.
            from proposal_policy import brand_category
            extra=set()
            for spec in catalog_specs.values():
                if brand_category(spec)!='module' or not allowed_brand(spec,policy.excludedBrands):continue
                w=component_watts(spec)
                if w is None or not 100<=w<=1000:continue
                candidate=round(math.ceil(catalog_min/w-1e-10)*w/1000,3)
                if catalog_min-1e-6<=candidate*1000<=catalog_max+1e-6 and candidate not in targets:extra.add(candidate)
            targets.extend(sorted(extra,key=lambda t:(abs(t-catalog_min/1000),t))[:4])
        if body.panelCount and body.comparison:
            # Probe only real catalog module powers, within the requested consumption and sizing envelope.
            powers=set()
            for spec in catalog_specs.values():
                if brand_category(spec)!='module' or not allowed_brand(spec,policy.excludedBrands):continue
                w=component_watts(spec)
                if w and catalog_min-1e-6<=w*body.panelCount<=catalog_max+1e-6:
                    powers.add(round(w*body.panelCount/1000,3))
            targets=list(dict.fromkeys(sorted(powers,key=lambda x:abs(x-catalog_min/1000))[:6]+targets))
        catalog_images={cid:p['imageUrl'] for cid,p in catalog_specs.items() if p.get('imageUrl')}
        batches=[];failures=[];raw_count=0;org_id=u.org_id
        def query_one(target,surface):
            if body.comparison:return recent_query(a,org_id,target,body.phase,body.voltage,city_id,ident(surface) or None,body.consume,body.reuseRecent)
            return query_kits(a,target,body.phase,body.voltage,city_id,ident(surface) or None,body.consume)
        def search_results():
            combinations=[(target,surface) for target in targets for surface in choices]
            if body.comparison:
                # Limit concurrent supplier requests; database/session work
                # stays in the calling thread. Preserve deterministic order.
                yield from bounded_comparison(combinations,query_one,KIT_DEADLINE.get())
            else:
                for target,surface in combinations:
                    if remaining_kit_time()<=0:
                        yield target,surface,[],HTTPException(503,"Tempo limite da consulta Fortlev. Tente novamente.")
                        return
                    try:yield target,surface,query_one(target,surface),None
                    except HTTPException as exc:yield target,surface,[],exc
        fast_auto=body.comparison and body.reuseRecent and not (body.panelCount or body.moduleQuery or body.inverterQuery)
        early_partial=False
        searches=search_results()
        for target,s,raw_orders,error in searches:
            if isinstance(error,SurfaceRejected):
                if not group:
                    if not body.comparison:raise error
                    failures.append(error)
                rejected=True;continue
            if error is not None:
                if not body.comparison:raise error
                failures.append(error);continue
            raw_count+=len(raw_orders)
            valid=[];reasons={};raw_watts=set();accepted_watts=set();raw_modules=set();blocked_modules=set();blocked_rules=set();unknown_dc=0
            def rejected_as(reason):
                reasons[reason]=reasons.get(reason,0)+1
            def module_watts(p):
                return {round(w,3) for x in p['components'] if x['kind']=='Módulo' and (w:=numeric(x.get('power'),True)) is not None}
            for order in raw_orders:
                if not isinstance(order,dict):rejected_as('format');continue
                p=kit_candidate(order,catalog_images,catalog_specs)
                if p is None:rejected_as('format');continue
                raw_watts.update(module_watts(p))
                names={str(c['name'])[:120] for c in p['components'] if c['kind']=='Módulo'}
                raw_modules.update(names)
                if not allowed_brand(p,policy.excludedBrands):
                    blocked_modules.update(names)
                    blocked_rules.update(rule for rule in policy.excludedBrands if not allowed_brand(p,[rule]))
                    rejected_as('brand');continue
                if kit_dc_screen(p,policy.maxOverloadPct)=='exceeds':rejected_as('dc_ac_limit');continue
                if not kit_electrical_compatible(p,body.phase,body.voltage,policy.maxOverloadPct):rejected_as('electrical');continue
                if s and not surface_module_compatible(s,p):rejected_as('structure');continue
                if body.panelCount and (p['panels']!=body.panelCount or kit_dc_screen(p,policy.maxOverloadPct)!='ok'):rejected_as('panel_count_or_unverified_power');continue
                if body.moduleQuery or body.inverterQuery:
                    from proposal_policy import norm,brand_category
                    def matches(query,kinds):
                        return not query.strip() or any(norm(query) in norm(' '.join(str(c.get(k) or '') for k in ('name','model','brand'))) for c in p['components'] if brand_category(c) in kinds)
                    if not matches(body.moduleQuery,{'module'}) or not matches(body.inverterQuery,{'inverter','micro'}):rejected_as('manual_model_filter');continue
                if not kit_meets_consumption(p,body.consume):rejected_as('consumption');continue
                if body.comparison and not catalog_min-1e-6<=p['power']<=catalog_max+1e-6:rejected_as('catalog_size');continue
                if body.power is not None and target!=body.power and p["power"]<body.power*1000 and not (body.comparison and body.consume is not None):rejected_as('power');continue
                valid.append(p);accepted_watts.update(module_watts(p))
                if kit_dc_screen(p,policy.maxOverloadPct)=='unknown':unknown_dc+=1
            if body.comparison:
                logging.getLogger("fortlev").warning("Fortlev comparison: phase=%s voltage=%s target=%s consume=%s surface=%s raw=%d accepted=%d raw_wp=%s accepted_wp=%s rejected=%s",body.phase,body.voltage,target,body.consume,ident(s) or None,len(raw_orders),len(valid),sorted(raw_watts),sorted(accepted_watts),reasons)
                logging.getLogger("fortlev").warning("Fortlev component diagnostics: target=%s raw_modules=%s blocked_modules=%s blocked_rules=%s accepted_unknown_dc=%d",target,sorted(raw_modules)[:30],sorted(blocked_modules)[:30],sorted(blocked_rules)[:30],unknown_dc)
            if valid:
                batches.extend((p,s,target) for p in valid)
                if not body.comparison:break
                if fast_auto:
                    signatures={(round(p['power'],3),tuple(sorted((c['id'],c['quantity']) for c in p['components']))) for p,_,_ in batches}
                    # The automatic first view needs six valid distinct kits, not every
                    # slower alternative. Explicit refresh still explores all variants.
                    if len(signatures)>=6:
                        early_partial=True
                        break
        searches.close()
        if body.comparison and not batches and failures:
            if any(e.status_code in (502,503,504) for e in failures):
                raise HTTPException(503,'A busca não terminou no tempo limite. Nenhum kit compatível foi confirmado; atualize as sugestões para ampliar a consulta.')
            raise failures[0]
        if not batches and rejected and group:
            logging.getLogger("fortlev").warning("Fortlev grouped roof yielded no compatible kit: group=%s",group)
        result=[];unique={}
        from v17 import commercial_cash_totals, cent
        from decimal import Decimal
        rules=g['v236_quote_rules'](d,u.org_id) if body.comparison else None
        commission=g['v23_prefs'](d,u.org_id).commissionPct if body.comparison else 0
        roof=ROOF_GROUPS[group][1] if group else body.roofType
        for p,selected_surface,effective_power in sorted(batches,key=lambda row:row[0]['price']):
            if not body.comparison and len(result)>=6:break
            p.update(id="ftk-"+uuid.uuid4().hex,expiresAt=time.time()+900,selection=body.model_dump(),requestedPower=body.power,queryPower=effective_power,alternativePower=effective_power!=body.power,surfaceName=selected_surface["name"] if selected_surface else None,resolvedSurface=ident(selected_surface) or None,roofGroup=group)
            p['dcSizingStatus']=kit_dc_screen(p,policy.maxOverloadPct)
            from proposal_policy import brand_category
            inv=[c for c in p['components'] if brand_category(c) in ('inverter','micro')]
            if inv and all(component_watts(c) is not None for c in inv):
                nominal=sum(component_watts(c)*c['quantity'] for c in inv)
                if nominal>0:p['dcAcRatio']=p['power']/nominal
            p['maxOverloadPct']=policy.maxOverloadPct
            if body.comparison:
                _,sale,*_=commercial_cash_totals(cent(p['price']),p['panels'],roof,rules,commission,Decimal(0),False,0)
                p['salePrice']=float(sale)
            if body.comparison:
                # Identical component quantities are the same kit even when
                # returned by multiple power requests. Retain the cheapest
                # official order and its actual compatible roof selection.
                quantities={}
                for component in p['components']:
                    cid=component['id'];quantities[cid]=quantities.get(cid,0)+component['quantity']
                signature=(round(p['power'],3),tuple(sorted(quantities.items())))
                previous=unique.get(signature)
                if previous is None or p['salePrice']<previous['salePrice']:
                    p['comparisonPartial']=bool(failures) or early_partial
                    unique[signature]=p
            else:result.append(p)
        if body.comparison:result=list(unique.values())
        result.sort(key=lambda x:x['salePrice'] if body.comparison else x['price'])
        for p in result:d.add(Candidate(id=p["id"],org_id=u.org_id,body=json.dumps(p,ensure_ascii=False)))
        d.commit();logging.getLogger("fortlev").warning("Fortlev kit generation: phase=%s requests=%d returned=%d normalized=%d incomplete=%d",body.phase,len(targets)*len(choices) if body.comparison else 1,raw_count,len(result),len(failures));logging.getLogger('fortlev').info('Fortlev kit latency: %.3fs',time.monotonic()-started);return result if g['sv351_can_cost'](u) else g['sv351_redact'](result,True)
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
