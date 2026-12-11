"""V17: internal visual catalog, immutable quotations and explicit workflow handoff."""
import base64, hashlib, io, json, secrets, warnings, re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from fastapi import Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Column, String, Text, DateTime, Integer, LargeBinary, select, update, delete
from sqlalchemy.exc import IntegrityError
from PIL import Image, ImageOps, UnidentifiedImageError
from pdf_templates import Generate
class ShareDocument(Generate):
    templateId:str|None=Field(default=None,min_length=1,max_length=80)


class Item(BaseModel):
    equipmentId:str=Field(min_length=1,max_length=80)
    quantity:int=Field(gt=0,le=10000)
class ServiceLine(BaseModel):
    name:str=Field(min_length=1,max_length=150)
    quantity:int=Field(gt=0,le=10000)
class ExternalServiceQuote(BaseModel):
    name:str=Field(min_length=1,max_length=160)
    company:str=Field(default='',max_length=160)
    services:list[ServiceLine]=Field(min_length=1,max_length=30)
    paymentTerms:str=Field(default='',max_length=500)
    notes:str=Field(default='',max_length=1000)

class QuickClient(BaseModel):
    name:str=Field(min_length=1,max_length=160)
    phone:str=Field(min_length=8,max_length=40)
class Quote(BaseModel):
    requestId:str|None=Field(default=None,min_length=16,max_length=100)
    revisesId:str|None=Field(default=None,min_length=1,max_length=80)
    leadId:str|None=Field(default=None,min_length=1,max_length=80)
    quickClient:QuickClient|None=None
    kwp:float=Field(ge=0,le=100000)
    consumption:float=Field(default=0,ge=0,le=1e9)
    tariff:float=Field(default=0,ge=0,le=100)
    hsp:float=Field(default=4.3,gt=0,le=10)
    losses:float=Field(default=.2,ge=0,le=.8)
    items:list[Item]=Field(default_factory=list,max_length=30)
    services:list[ServiceLine]=Field(default_factory=list,max_length=30)
    labor:float=Field(default=0,ge=0,le=1e8)
    expenses:float=Field(default=0,ge=0,le=1e8)
    marginPct:float=Field(default=0,ge=0,le=90)
    discount:float=Field(default=0,ge=0,le=1e8)
    sellerName:str=Field(default='',max_length=160)
    moduleWarranty:str=Field(default='',max_length=80)
    inverterWarranty:str=Field(default='',max_length=80)
    installationArea:float|None=Field(default=None,gt=0,le=1000000)
    paymentTerms:str=Field(default='',max_length=500)
    notes:str=Field(default='',max_length=1000)
    pricingMode:str|None=Field(default=None,pattern='^(cash|finance|custom|card)$')
    commercialVersion:int=Field(default=1,ge=1,le=2)
    discountPct:float=Field(default=0,ge=0,le=90)
    deferredFinance:bool=False
    customerPricing:bool=False
    bank:str=Field(default='',max_length=80)
    entry:float=Field(default=0,ge=0,le=1e9)
    bankRate:float=Field(default=0,ge=0,le=20)
    bankMonths:int=Field(default=60,ge=12,le=84)
    cardBrand:str=Field(default='Visa',pattern='^(Visa|Mastercard|Elo|Amex)$')
    cardMonths:int=Field(default=12,ge=1,le=12)
    passCardFee:bool=True
    criticalKwhDay:float=Field(default=0,ge=0,le=100000)
    autonomyDays:float=Field(default=1,gt=0,le=30)
    batteryDod:float=Field(default=80,gt=0,le=100)
    batteryEfficiency:float=Field(default=90,gt=0,le=100)
    extraDiscount:float=Field(default=0,ge=0,le=1e8)
    systemType:str=Field(default='On-grid',pattern='^(On-grid|Off-grid / Híbrido|Off-grid|Híbrido)$')
    sizingMode:str=Field(default='kwp',pattern='^(kwp|kwh)$')
    phases:str=Field(default='',pattern='^(|Monofásico|Bifásico|Trifásico|Monofásico 127 V|Monofásico 220 V|Bifásico 127/220 V|Bifásico 220/380 V|Trifásico 127/220 V|Trifásico 220/380 V|Trifásico 380/660 V)$')
    deliveryCity:str=Field(default='',max_length=160)
    roofType:str=Field(default='',pattern='^(|Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)$')
    fortlevSurface:str|None=Field(default=None,max_length=100)
    fortlevReference:str=Field(default='',max_length=150)
class DiscountInput(BaseModel):
    fortlevReference:str=Field(default='',max_length=150)
    percent:float=Field(gt=0,le=90)
    reason:str=Field(min_length=3,max_length=500)
class DiscountDecision(BaseModel):
    approve:bool
    reason:str=Field(default='',max_length=500)
class PricePreview(BaseModel):
    items:list[Item]=Field(default_factory=list,max_length=30)
    services:list[ServiceLine]=Field(default_factory=list,max_length=30)
    roofType:str=Field(default='',pattern='^(|Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)$')
    discountPct:float=Field(default=0,ge=0,le=90)
    pricingMode:str=Field(default='cash',pattern='^(cash|finance|card)$')
    cardBrand:str=Field(default='Visa',pattern='^(Visa|Mastercard|Elo|Amex)$')
    cardMonths:int=Field(default=12,ge=1,le=12)
class ProposalCredit(BaseModel):
    bank:str=Field(min_length=1,max_length=80)
    amount:float=Field(gt=0,le=1e9)
    installments:int=Field(default=60,ge=1,le=360)
    rate:float=Field(default=0,ge=0,le=20)
class Accept(BaseModel):
    name:str=Field(min_length=3,max_length=120)
    agree:bool

def cent(x):return Decimal(str(x)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
def service_lines(policy,requested):
    from proposal_policy import norm
    catalog={norm(s.name):s for s in policy.services if s.active}
    quantities={}
    for line in requested:
        k=norm(line.name);quantities[k]=quantities.get(k,0)+line.quantity
    result=[]
    for k,q in quantities.items():
        s=catalog.get(k)
        if not s or s.price<=0 or q>10000:raise HTTPException(422,'Serviço indisponível, sem preço cadastrado ou quantidade inválida.')
        result.append({'name':s.name,'unit':s.unit,'quantity':q,'saleUnitPrice':float(cent(s.price)),'total':float(cent(s.price)*q)})
    return result

def labor_cost(rules, panels, roof):
    """Keep legacy fixed values until the company explicitly selects per-panel pricing."""
    qty=max(0,int(panels or 0))
    rate=rules.labor
    if rules.laborMode=='perPanel':
        rate=Decimal(str(rate))
        if rules.laborBelowRate is not None:
            if qty<rules.laborSmallBelow:rate=Decimal(str(rules.laborBelowRate))
        elif rules.laborSmallPct is not None:
            if qty<rules.laborSmallBelow:rate*=1+Decimal(str(rules.laborSmallPct))/100
        elif rules.laborSmallMax and qty<=rules.laborSmallMax:rate=Decimal(str(rules.laborSmallRate))
        value=rate*qty
    else:value=Decimal(str(rate))
    return cent(value*(1+Decimal(str(rules.roofLaborPct.get(roof,0)))/100))

def commercial_cash_totals(total, panels, roof, rules, commission, service_total, service_only, discount_pct):
    D=lambda x:Decimal(str(x))
    infra=cent(total*D(rules.infraPct)/100)
    engineering=cent(0 if service_only else rules.engineeringCost)
    logistics=cent(0 if service_only else rules.logisticsCost)
    labor=Decimal(0) if service_only else labor_cost(rules,panels,roof)
    direct=total+infra+engineering+logistics+labor
    tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
    if tax+com+margin>=1:raise HTTPException(422,'Revise os percentuais comerciais.')
    base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))+service_total
    price=cent(base*(1-D(discount_pct)/100))
    tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax)
    commission_value=cent(price*com)
    return base,price,direct+tax_value+commission_value,infra,engineering,logistics,labor,tax_value,commission_value

def commercial_customer_price(price, material, rules, mode, brand='Visa', months=12):
    if mode=='finance':
        return price+cent(max(Decimal(0),price-material)*Decimal(str(rules.financeServicePct))/100)
    if mode=='card':
        return cent(price/(1-Decimal(str(rules.cardRates[brand][months-1]))/100))
    return price

def safe_image(raw):
    if len(raw)>5*1024*1024:raise HTTPException(413,'Imagem de até 5 MB.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('JPEG','PNG') or im.width*im.height>16_000_000:raise ValueError()
                im=ImageOps.exif_transpose(im);im.thumbnail((800,800));im=im.convert('RGB');buf=io.BytesIO();im.save(buf,'JPEG',quality=80,optimize=True);return buf.getvalue()
    except (ValueError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning):raise HTTPException(422,'Envie uma imagem JPEG ou PNG válida.') from None

def install(app,g):
    Base,Record=g['Base'],g['Record'];ctx,db=g['context'],g['db'];get=g['get_record'];utc=g['utc'];role=g['req_role'];audit=g['add_audit'];serial=g['serialize'];ident=g['ident']
    class Photo(Base):
        __tablename__='v17_equipment_photos';id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);data=Column(Text,nullable=False)
    class Snapshot(Base):
        __tablename__='v17_quote_snapshots';id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);body=Column(Text,nullable=False)
    class QuoteRequest(Base):
        __tablename__='v19_quote_requests';id=Column(String,primary_key=True);fingerprint=Column(String,nullable=False);quote_id=Column(String,nullable=False,default='')
    class DiscountRequest(Base):
        __tablename__='sv351_discount_requests'
        id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True,nullable=False);proposal_id=Column(String,index=True,nullable=False);seller_id=Column(String,index=True,nullable=False);supervisor_id=Column(String,index=True,nullable=False);body=Column(Text,nullable=False);state=Column(String,nullable=False,default='pending');created=Column(DateTime,default=utc)
    class Handoff(Base):
        __tablename__='v17_handoffs';id=Column(String,primary_key=True);org_id=Column(String,nullable=False);body=Column(Text,nullable=False)
    class Link(Base):
        __tablename__='v17_quote_links';digest=Column(String,primary_key=True);org_id=Column(String,index=True);quote_id=Column(String,index=True);expires=Column(DateTime);used=Column(Integer,default=0,nullable=False);revoked=Column(Integer,default=0,nullable=False);accepted=Column(Text,default='')
    class SharedPDF(Base):
        __tablename__='sv299_shared_pdfs'
        digest=Column(String,primary_key=True)
        org_id=Column(String,index=True,nullable=False)
        quote_id=Column(String,index=True,nullable=False)
        content=Column(LargeBinary,nullable=False)
    class Activity(Base):
        __tablename__="v23_quote_activity";id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);expires=Column(DateTime,nullable=False);shared=Column(DateTime);delivered=Column(DateTime);last_view=Column(DateTime);last_active=Column(DateTime);views=Column(Integer,default=0,nullable=False)
    class ValidityWindow(Base):
        __tablename__='v250_quote_validity';id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);days=Column(Integer,nullable=False)
    class IssuedPDF(Base):
        __tablename__="v238_issued_pdfs";id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);content=Column(LargeBinary,nullable=False)
    class WorkPhoto(Base):
        __tablename__='v17_work_photos';id=Column(String,primary_key=True,default=ident);org_id=Column(String,index=True);order_id=Column(String,index=True);data=Column(Text);created=Column(DateTime,default=utc)
    Base.metadata.create_all(g['engine'])
    def snapshot(d,oid,rid):
        s=d.get(Snapshot,rid);return json.loads(s.body) if s and s.org_id==oid else None
    g['v17_snapshot']=snapshot
    g['sv_ops_handoffs']=lambda d,oid:{x.id:json.loads(x.body) for x in d.scalars(select(Handoff).where(Handoff.org_id==oid))}
    def safe_quote(d,u,rid):
        p=get(d,u.org_id,'proposals',rid);s=snapshot(d,u.org_id,rid)
        if s is None:raise HTTPException(404,'Proposta não criada no construtor V17.')
        return p,s
    def is_sold(d,p):
        h=d.get(Handoff,p.id)
        return json.loads(p.body).get('status')=='Vendida' or bool(h and h.org_id==p.org_id)
    g['sv_cf_is_sold']=is_sold
    def locked(d,p):
        return is_sold(d,p) or json.loads(p.body).get('status')=='Aprovada'
    def ensure_editable(d,p):
        if locked(d,p):raise HTTPException(409,'Proposta aprovada ou vendida. Documento bloqueado para alterações.')
    g['v238_locked']=locked
    g['v238_editable']=ensure_editable
    def pdf_bytes(d,p,freeze=False,auto_template=True):
        existing=d.get(IssuedPDF,p.id)
        if existing and existing.org_id==p.org_id:return existing.content
        from branded_pdf import proposal_document
        data=json.loads(p.body);snap=snapshot(d,p.org_id,p.id)
        client={'name':data.get('clientName','')} if data.get('externalService') else json.loads(get(d,p.org_id,'leads',data['leadId']).body)
        org=d.get(g['Org'],p.org_id)
        a=d.get(Activity,p.id);expiry=a.expires if a else p.created+timedelta(days=10)
        template=g['sv_default_template'](d,p.org_id) if auto_template and not data.get('externalService') else None
        raw=None
        if auto_template and (freeze or locked(d,p)):
            latest=d.scalar(select(Link).where(Link.org_id==p.org_id,Link.quote_id==p.id,Link.revoked==0).order_by(Link.expires.desc()).limit(1))
            shared=d.get(SharedPDF,latest.digest) if latest else None
            if shared:raw=shared.content
        if raw is None and template:
            raw=g['sv_render_company_template'](d,template,p,{})
        if raw is None:raw=proposal_document(g['v16_brand'](d,p.org_id),org.name,data,client,snap,p.id,p.created.strftime('%d/%m/%Y'),valid_until=expiry.strftime('%d/%m/%Y')).getvalue()
        if freeze or locked(d,p):
            d.add(IssuedPDF(id=p.id,org_id=p.org_id,content=raw));d.flush()
        return raw
    g['v238_pdf_bytes']=pdf_bytes
    def revoke_links(d,oid,rid):
        d.execute(update(Link).where(Link.org_id==oid,Link.quote_id==rid,Link.used==0).values(revoked=1))
        revoked=select(Link.digest).where(Link.org_id==oid,Link.quote_id==rid,Link.revoked==1)
        d.execute(delete(SharedPDF).where(SharedPDF.org_id==oid,SharedPDF.quote_id==rid,SharedPDF.digest.in_(revoked)))
    def validity_days(d,oid):
        return g['v250_proposal_timing'](d,oid).validityDays
    def init_validity(d,p):
        days=validity_days(d,p.org_id)
        a=Activity(id=p.id,org_id=p.org_id,expires=p.created+timedelta(days=days),views=0);d.add(a)
        d.add(ValidityWindow(id=p.id,org_id=p.org_id,days=days));d.flush()
    g['v250_init_validity']=init_validity
    def activity(d,p):
        a=d.get(Activity,p.id)
        if not a:
            a=Activity(id=p.id,org_id=p.org_id,expires=p.created+timedelta(days=10),views=0);d.add(a);d.flush()
        return a
    def quote_stats(p,a,timing=None,window=None):
        expiry=a.expires if a else p.created+timedelta(days=10)
        stamp=lambda x:x.isoformat()+"Z" if x else None
        now=utc();active=bool(a and a.last_active and (now-a.last_active).total_seconds()<45)
        recent=max((t for t in (a.last_view,a.last_active) if t is not None),default=None) if a else None
        hours=max(0,(now-recent).total_seconds()/3600) if recent else None
        heat='hot' if active else 'unseen' if hours is None else 'hot' if hours<max(1/60,timing.hotHours if timing else 1) else 'warm' if hours<(timing.warmHours if timing else 24) else 'cold' if hours<(timing.coldHours if timing else 72) else 'frozen'
        return {"id":p.id,"expires":stamp(expiry),"expired":expiry<=now,"sharedAt":stamp(a.shared) if a else None,"deliveredAt":stamp(a.delivered) if a else None,"lastView":stamp(recent),"views":a.views if a else 0,"active":active,"heat":heat,"validityDays":window.days if window else 10,"renewalDays":timing.validityDays if timing else 10}
    @app.get("/api/v23/proposal-activity")
    def stats(c=Depends(ctx)):
        d,u,_=c;role(u,{"owner","admin","manager","seller"});out=[]
        timing=g['v250_proposal_timing'](d,u.org_id)
        windows={w.id:w for w in d.scalars(select(ValidityWindow).where(ValidityWindow.org_id==u.org_id))}
        acts={a.id:a for a in d.scalars(select(Activity).where(Activity.org_id==u.org_id))}
        for p in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=="proposals").order_by(Record.updated.desc()).limit(1500)):
            out.append({**quote_stats(p,acts.get(p.id),timing,windows.get(p.id)),"sold":is_sold(d,p),"locked":locked(d,p),"status":json.loads(p.body).get("status")})
        return out
    def proposal_summary(d,oid):
        from module_summary import card
        total=expired=sold=completed=0
        now=utc()
        rows=select(Record,Activity,Handoff.id).outerjoin(Activity,(Activity.id==Record.id)&(Activity.org_id==oid)).outerjoin(Handoff,(Handoff.id==Record.id)&(Handoff.org_id==oid)).where(Record.org_id==oid,Record.kind=='proposals').execution_options(yield_per=250)
        for p,a,handoff_id in d.execute(rows):
            data=json.loads(p.body);status=data.get('status')
            total+=1
            is_sold=bool(handoff_id or status=='Vendida')
            sold+=is_sold
            is_expired=not is_sold and status not in ('Aprovada','Recusada','Cancelada') and (a.expires if a else p.created+timedelta(days=10))<=now
            expired+=is_expired
            completed+=bool(is_sold or is_expired or status in ('Aprovada','Recusada','Cancelada','Concluída','Concluído') or data.get('externalService'))
        return [card(k,v) for k,v in zip(('Total de propostas','Vencidas','Vendidas','Concluídas'),(total,expired,sold,completed))]
    g['v237_proposal_summary']=proposal_summary
    def proposal_filter_ids(d,oid,kind):
        now=utc()
        rows=select(Record,Activity,Handoff.id).outerjoin(Activity,(Activity.id==Record.id)&(Activity.org_id==oid)).outerjoin(Handoff,(Handoff.id==Record.id)&(Handoff.org_id==oid)).where(Record.org_id==oid,Record.kind=='proposals')
        result=set()
        for p,a,handoff_id in d.execute(rows):
            status=json.loads(p.body).get('status')
            sold=bool(handoff_id or status=='Vendida')
            expired=not sold and status not in ('Aprovada','Recusada','Cancelada') and (a.expires if a else p.created+timedelta(days=10))<=now
            if {'sent':bool(a and a.delivered),'viewed':bool(a and a.views),'expired':expired,'sold':sold,'completed':bool(sold or expired or status in ('Aprovada','Recusada','Cancelada','Concluída','Concluído') or json.loads(p.body).get('externalService')),'services':bool(json.loads(p.body).get('externalService'))}.get(kind):result.add(p.id)
        return result
    g['sv_proposal_filter_ids']=proposal_filter_ids
    def delivered_leads(d,oid):
        ids=set(d.scalars(select(Activity.id).where(Activity.org_id==oid,Activity.delivered.is_not(None))))
        if not ids:return set()
        return {x.get('leadId') for p in d.scalars(select(Record).where(Record.org_id==oid,Record.kind=='proposals')) if p.id in ids and (x:=json.loads(p.body)).get('leadId')}
    g['v235_delivered_leads']=delivered_leads
    @app.post("/api/v23/proposals/{rid}/delivered")
    def delivered(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{"owner","admin","manager","seller"});p=get(d,u.org_id,"proposals",rid);ensure_editable(d,p);ensure_no_pending_discount(d,p);a=activity(d,p)
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para envio.')
        if not a.delivered and a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de confirmar o envio.')
        first=not a.delivered;a.delivered=a.delivered or utc()
        lid=json.loads(p.body).get('leadId')
        if first and lid:
            lead=d.scalar(select(Record).where(Record.id==lid,Record.org_id==u.org_id,Record.kind=='leads'))
            if lead:
                ld=json.loads(lead.body)
                if ld.get('stage') not in ('Perdido','Fechado','Ganho','Venda fechada') and ld.get('pipelinePhase') not in ('finance-approved','finance-rejected'):
                    ld.update(stage='Proposta',pipelinePhase='sent',leadBoard='converted');lead.body=json.dumps(ld,ensure_ascii=False);lead.updated=utc()
        audit(d,u,u.org_id,"quote.delivered",{"id":rid});d.commit();return quote_stats(p,a)
    @app.post("/api/v23/proposals/{rid}/renew")
    def renew(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{"owner","admin","manager","seller"});p,s=safe_quote(d,u,rid);ensure_editable(d,p)
        if json.loads(p.body).get("status") not in {"Rascunho","Enviada","Pendente","Em negociação"}:raise HTTPException(409,"Proposta não disponível para renovação.")
        a=activity(d,p);days=validity_days(d,u.org_id);a.expires=utc()+timedelta(days=days);a.last_active=None;d.merge(ValidityWindow(id=p.id,org_id=u.org_id,days=days));issued=d.get(IssuedPDF,rid);
        if issued and issued.org_id==u.org_id:d.delete(issued)
        revoke_links(d,u.org_id,rid);audit(d,u,u.org_id,"quote.renew",{"id":rid});d.commit();return quote_stats(p,a)
    def photo(d,oid,rid):
        x=d.get(Photo,rid);return x if x and x.org_id==oid else None
    @app.get('/api/v17/catalog')
    def catalog(c=Depends(ctx)):
        d,u,_=c;g['read_kind']('equipment',u)
        suppliers={r.id:json.loads(r.body).get('name','') for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='suppliers'))}
        photos=set(d.scalars(select(Photo.id).where(Photo.org_id==u.org_id)))
        from proposal_policy import allowed_brand
        excluded=g['sv_proposal_policy'](d,u.org_id).excludedBrands
        out=[]
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='equipment').order_by(Record.updated.desc()).execution_options(yield_per=250)):
            s=serial(r)
            if not allowed_brand(s,excluded):continue
            if len(out)>=1500:break
            out.append({**{k:s.get(k) for k in ('id','name','kind','brand','model','power','price','stock','sku','updated')},'supplier':suppliers.get(s.get('supplierId'),'Catálogo próprio'),'hasPhoto':r.id in photos,'source':'local'})
        return out if g['sv351_can_cost'](u) else g['sv351_redact'](out,True)
    @app.post('/api/v17/catalog/demo')
    def seed_demo(c=Depends(ctx)):
        from demo_catalog import PRODUCTS, illustration
        import uuid
        d,u,_=c;g['write_kind']('equipment',u);g['write_kind']('suppliers',u)
        def demo_id(code):return str(uuid.uuid5(uuid.NAMESPACE_URL,'solarviewer-demo-v1:'+u.org_id+':'+code))
        supplier_id=demo_id('supplier')
        supplier=d.get(Record,supplier_id)
        if supplier and (supplier.org_id!=u.org_id or supplier.kind!='suppliers'):
            raise HTTPException(409,'Conflito no identificador do fornecedor de demonstração.')
        trashed=set(d.scalars(select(g['TrashV16'].id).where(g['TrashV16'].org_id==u.org_id)))
        if supplier_id in trashed:raise HTTPException(409,'Restaure o fornecedor de demonstração na lixeira antes de adicionar produtos.')
        existing={str(json.loads(r.body).get('sku','')).casefold() for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='equipment'))}
        added=0
        try:
            if not supplier:
                data=g['clean']('suppliers',{'name':'[DEMO] Fornecedor fictício SolarViewer','notes':'Somente para testes. Não representa distribuidor real.'})
                d.add(Record(id=supplier_id,org_id=u.org_id,kind='suppliers',body=json.dumps(data,ensure_ascii=False)))
            for code,kind,name,power,price,cost,stock in PRODUCTS:
                sku='SV-DEMO-'+code;rid=demo_id(code)
                if sku.casefold() in existing or rid in trashed or d.get(Record,rid):continue
                data={'name':'[DEMO] '+name,'kind':kind,'brand':'SolarViewer Demo','model':code,'sku':sku,'price':price,'cost':cost,'stock':stock,'supplierId':supplier_id,'description':'Dados fictícios e ilustração genérica. Não utilizar em propostas comerciais reais.'}
                if power is not None:data['power']=power
                data=g['clean']('equipment',data)
                d.add(Record(id=rid,org_id=u.org_id,kind='equipment',body=json.dumps(data,ensure_ascii=False)))
                p=photo(d,u.org_id,rid)
                if not p:d.add(Photo(id=rid,org_id=u.org_id,data=base64.b64encode(illustration(kind,code)).decode()))
                added+=1
            audit(d,u,u.org_id,'catalog.demo',{'added':added});d.commit()
        except IntegrityError:
            d.rollback();raise HTTPException(409,'Importação simultânea ou conflito. Atualize o catálogo e tente novamente.') from None
        return {'added':added,'skipped':len(PRODUCTS)-added,'source':'demo'}
    @app.post('/api/v17/catalog/{rid}/photo')
    async def upload(rid:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;g['write_kind']('equipment',u);get(d,u.org_id,'equipment',rid)
        data=base64.b64encode(safe_image(await file.read(5*1024*1024+1))).decode();p=photo(d,u.org_id,rid)
        if not p:p=Photo(id=rid,org_id=u.org_id);d.add(p)
        p.data=data;audit(d,u,u.org_id,'equipment.photo',{'id':rid});d.commit();return {'ok':True}
    @app.get('/api/v17/catalog/{rid}/photo')
    def download(rid:str,c=Depends(ctx)):
        d,u,_=c;g['read_kind']('equipment',u);item=serial(get(d,u.org_id,'equipment',rid))
        if not g['sv_catalog_allowed'](d,u.org_id,item):raise HTTPException(404,'Equipamento indisponível.')
        p=photo(d,u.org_id,rid)
        if not p:raise HTTPException(404,'Sem imagem')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
