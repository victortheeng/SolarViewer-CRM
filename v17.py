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
class ImportedSolarQuote(BaseModel):
    name:str=Field(min_length=1,max_length=160)
    phone:str=Field(min_length=8,max_length=40)
    kwp:float=Field(gt=0,le=1000)
    consumption:float=Field(default=0,ge=0,le=1e9)
    panels:int=Field(gt=0,le=100000)
    moduleWatts:float=Field(gt=0,le=2000)
    moduleModel:str=Field(min_length=1,max_length=300)
    inverter:str=Field(min_length=1,max_length=300)
    inverterKw:float=Field(gt=0,le=1000)
    deliveryCity:str=Field(min_length=1,max_length=160)
    phases:str=Field(pattern='^(Monofásico 127 V|Monofásico 220 V|Bifásico 127/220 V|Bifásico 220/380 V|Trifásico 127/220 V|Trifásico 220/380 V|Trifásico 380/660 V)
    requestId:str|None=Field(default=None,min_length=16,max_length=100)
    revisesId:str|None=Field(default=None,min_length=1,max_length=80)
    leadId:str|None=Field(default=None,min_length=1,max_length=80)
    quickClient:QuickClient|None=None
    standalone:bool=False
    financePending:bool=False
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
        client={'name':data.get('clientName',''),'phone':data.get('recipientPhone','')} if data.get('externalService') else json.loads(get(d,p.org_id,'leads',data['leadId']).body)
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
    def external_pdf_link(d,u,p,body=None):
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de gerar um link.')
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,p.id,body) if body and body.templateId else pdf_bytes(d,p,not json.loads(p.body).get('standaloneSolar'),auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF acima de 16 MB.')
        token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=p.id,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=p.id,content=raw))
        a.shared=utc()
        return '/proposta-servico/'+token+'.pdf'

    @app.post('/api/v17/service-proposals',status_code=201)
    def create_external_service(body:ExternalServiceQuote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});g['write_kind']('proposals',u)
        name=' '.join(body.name.split())
        if not name:raise HTTPException(422,'Informe o nome do destinatário.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),body.services)
        total=sum((cent(s['total']) for s in services),Decimal(0))
        if total<=0 or total>Decimal('1000000000'):raise HTTPException(422,'Valor total inválido.')
        company=' '.join(body.company.split())
        p={'externalService':True,'proposalType':'services','recipientName':name,'recipientCompany':company,'clientName':name+(' — '+company if company else ''),'sellerName':u.name,'sellerUserId':u.id,'leadId':None,'kwp':0,'panels':0,'consumption':0,'price':float(total),'serviceTotal':float(total),'serviceCostPending':True,'status':'Rascunho','paymentTerms':body.paymentTerms.strip(),'notes':body.notes.strip()}
        row=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(row);d.flush();init_validity(d,row)
        snap={**p,'id':row.id,'items':[],'services':services,'equipmentTotal':0,'quotedAt':utc().isoformat()+'Z'}
        d.add(Snapshot(id=row.id,org_id=u.org_id,body=json.dumps(snap,ensure_ascii=False)));d.flush()
        path=external_pdf_link(d,u,row)
        audit(d,u,u.org_id,'quote.external_service',{'id':row.id});d.commit()
        return {'id':row.id,'path':path,'price':float(total)}

    @app.post('/api/v17/service-proposals/{rid}/link')
    def external_service_link(rid:str,body:ShareDocument|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if not s.get('externalService'):raise HTTPException(404,'Proposta avulsa não encontrada.')
        path=external_pdf_link(d,u,p,body);d.commit();return {'path':path}

    @app.get('/proposta-servico/{token}.pdf')
    def external_service_pdf(token:str,d=Depends(db)):
        l=d.get(Link,hashlib.sha256(token.encode()).hexdigest()) if 32<=len(token)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(404,'Link inválido ou vencido.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        stored=d.get(SharedPDF,l.digest)
        if not s or not s.get('externalService') or not stored or stored.org_id!=l.org_id or stored.quote_id!=p.id:raise HTTPException(404,'Documento indisponível.')
        a=activity(d,p);now=utc()
        if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
        a.last_view=now;a.last_active=now;d.commit()
        return Response(stored.content,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta-servicos.pdf"','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})

    @app.post('/api/v17/standalone/import')
    async def inspect_standalone(file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});g['write_kind']('proposals',u)
        from standalone_proposal import extract_fields
        raw=await file.read(12*1024*1024+1)
        try:return extract_fields(raw)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None

    @app.post('/api/v17/standalone/imported',status_code=201)
    def create_imported(body:ImportedSolarQuote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});g['write_kind']('proposals',u)
        from fortlev_catalog import kit_electrical_compatible,kit_dc_screen
        from proposal_policy import allowed_brand,estimate_area,estimate_generation
        if not body.reviewed:raise HTTPException(422,'Revise e confirme os dados da proposta importada.')
        name=' '.join(body.name.split());phone=body.phone.strip()
        if not name or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe nome e telefone válido com DDD.')
        watts=body.panels*body.moduleWatts
        if abs(watts-body.kwp*1000)>10:raise HTTPException(422,'Potência total não corresponde à quantidade e potência dos módulos.')
        if body.consumption and watts/620*80+1e-8<body.consumption:raise HTTPException(422,'Geração estimada abaixo do consumo informado.')
        phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}[body.phases.split()[0]]
        voltage=body.phases.split()[1].split('/')[-1]
        policy=g['sv_proposal_policy'](d,u.org_id)
        components=[{'kind':'Módulo','name':body.moduleModel,'power':body.moduleWatts,'quantity':body.panels},{'kind':'Inversor','name':body.inverter,'power':body.inverterKw*1000,'quantity':1}]
        kit={'components':components,'power':watts}
        if not allowed_brand(kit,policy.excludedBrands):raise HTTPException(422,'Equipamento de marca não autorizada.')
        if not kit_electrical_compatible(kit,phase,voltage,policy.maxOverloadPct) or kit_dc_screen(kit,policy.maxOverloadPct)!='ok':raise HTTPException(422,'Equipamentos incompatíveis com as restrições de potência e ligação da empresa.')
        price=float(cent(body.price))
        p={'externalService':True,'standaloneSolar':True,'importedProposal':True,'proposalType':'solar','recipientName':name,'recipientPhone':phone,'clientName':name,'sellerName':u.name,'sellerUserId':u.id,'leadId':None,'kwp':watts/1000,'panels':body.panels,'consumption':body.consumption,'estimatedGeneration':estimate_generation(watts/1000),'installationArea':estimate_area(body.panels),'moduleModel':body.moduleModel,'inverter':body.inverter,'price':price,'customerTotal':price,'status':'Rascunho','paymentTerms':body.paymentTerms.strip(),'notes':'Dados de proposta externa revisados pelo emissor; disponibilidade e compatibilidade elétrica completa a confirmar.'}
        row=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(row);d.flush();init_validity(d,row)
        snap={**p,'id':row.id,'items':[],'services':[],'systemType':'On-grid','deliveryCity':body.deliveryCity,'phases':body.phases,'roofType':body.roofType,'quotedAt':utc().isoformat()+'Z'}
        d.add(Snapshot(id=row.id,org_id=u.org_id,body=json.dumps(snap,ensure_ascii=False)));audit(d,u,u.org_id,'quote.imported_standalone',{'id':row.id});d.commit()
        return {'id':row.id,'price':price}

    @app.post('/api/v17/quotes',status_code=201)
    def create(body:Quote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        from proposal_policy import allowed_brand,estimate_area,estimate_generation,short_equipment
        policy=g['sv_proposal_policy'](d,u.org_id)
        body.sellerName=u.name
        if body.standalone:
            g['write_kind']('proposals',u)
            if not body.quickClient or body.leadId or body.revisesId or body.commercialVersion!=2 or body.services or len(body.items)!=1 or not body.items[0].equipmentId.startswith('ftk-') or body.items[0].quantity!=1:
                raise HTTPException(422,'Proposta solar avulsa requer destinatário e um kit oficial, sem vínculo com lead.')
        services=service_lines(policy,body.services);service_only=not body.items and bool(services)
        if not body.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        if not service_only and body.kwp<=0:raise HTTPException(422,'Informe a potência do sistema.')
        if services and body.commercialVersion!=2:raise HTTPException(422,'Use o construtor comercial atual para serviços.')
        if service_only:body.kwp=body.consumption=0;body.installationArea=None
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        if u.role in {'seller','manager'} and (body.discountPct>0 or body.commercialVersion!=2):raise HTTPException(403,'Desconto exige solicitação e aprovação do supervisor.')
        if bool(body.leadId)==bool(body.quickClient):raise HTTPException(422,'Selecione um lead existente ou informe nome e telefone do novo cliente.')
        if body.quickClient:
            if body.revisesId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
            name=' '.join(body.quickClient.name.split());phone=body.quickClient.phone.strip()
            if not name or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe o nome do cliente e telefone válido com DDD.')
        claim=None
        if body.requestId:
            key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
            excluded={'requestId'} if body.revisesId else {'requestId','revisesId'}
            if not body.quickClient:excluded.add('quickClient')
            if not body.fortlevSurface:excluded.add('fortlevSurface')
            if not body.services:excluded.add('services')
            if not body.pricingMode:excluded|={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType'}
            fingerprint=hashlib.sha256(json.dumps(body.model_dump(exclude=excluded),sort_keys=True).encode()).hexdigest()
            def existing_response(row):
                if row.fingerprint!=fingerprint:raise HTTPException(409,'A solicitação já foi utilizada com outros dados.')
                return g['sv351_public_record']('proposals',serial(get(d,u.org_id,'proposals',row.quote_id)),u)
            previous=d.get(QuoteRequest,key)
            if previous:return existing_response(previous)
            claim=QuoteRequest(id=key,fingerprint=fingerprint,quote_id='');d.add(claim)
            try:d.flush()
            except IntegrityError:
                d.rollback();previous=d.get(QuoteRequest,key)
                if previous:return existing_response(previous)
                raise HTTPException(409,'Solicitação em processamento. Tente novamente.') from None
        if body.leadId:get(d,u.org_id,'leads',body.leadId)
        if body.revisesId:
            previous,old=safe_quote(d,u,body.revisesId);ensure_editable(d,previous)
            if old['leadId']!=body.leadId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
        quantities={}
        for it in body.items:quantities[it.equipmentId]=quantities.get(it.equipmentId,0)+it.quantity
        total=Decimal(0);items=[];panels=0;models=[];inverters=[];fortlev_power=None;fortlev_reference='';selected_components=[]
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):
                if q!=1 or fortlev_power is not None:raise HTTPException(422,'Selecione apenas um kit Fortlev por proposta.')
                x=g['fortlev_quote_item'](d,u.org_id,rid)
                if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'O kit contém marca não autorizada pela empresa.')
                selected=x['selection'];fortlev_reference=str(x.get('fortlevReference') or '');selected_components.extend(x['components'])
                groups=__import__('fortlev_catalog').ROOF_GROUPS
                if selected.get('surface') in groups and body.roofType!=groups[selected['surface']][1]:raise HTTPException(422,'Tipo de telhado alterado. Gere novamente o kit Fortlev.')
                phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}.get(body.phases.split(' ')[0])
                voltage=body.phases.split(' ')[-2].split('/')[-1] if ' V' in body.phases else ''
                if selected['phase']!=phase or selected['voltage']!=voltage or selected['system']!=body.systemType or selected['city']!=body.deliveryCity.strip() or (selected.get('surface') or '')!=(body.fortlevSurface or '') or not __import__('fortlev_catalog').matches_sizing(selected,body.sizingMode,body.kwp,body.consumption):
                    raise HTTPException(422,'Dimensionamento alterado. Gere novamente o kit Fortlev.')
                if __import__('fortlev_catalog').kit_dc_screen(x,policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal do inversor ou o limite fotovoltaico do fabricante.')
                if not __import__('fortlev_catalog').kit_electrical_compatible(x,phase,voltage,policy.maxOverloadPct):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
                fortlev_power=x['power']/1000;total+=cent(x['price']);panels+=x['panels'];models.extend(short_equipment(z) for z in x['components'] if z['kind']=='Módulo');inverters.extend(short_equipment(z) for z in x['components'] if z['kind']=='Inversor')
                items.append({'equipmentId':rid,'name':x['name']+' • '+x['module']+' • '+x['inverter'],'quantity':1,'unitPrice':x['price'],'supplier':'Fortlev Solar','photo':None,'brand':'','model':'','power':x['power'],'kind':x['kind'],'kitComponents':[{**c,'shortName':short_equipment(c)} for c in x['components']],'fortlevSelection':selected,'fortlevResolvedSurface':x.get('resolvedSurface'),'fortlevSurfaceName':x.get('surfaceName'),'fortlevRoofGroup':x.get('roofGroup')})
                continue
            imported=rid.startswith('xls-')
            x=g['sv272_excel_item'](d,u.org_id,rid) if imported else serial(get(d,u.org_id,'equipment',rid))
            if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            try:
                price=cent(x['price']);stock=Decimal(str(x['stock']))
                if not price.is_finite() or not stock.is_finite() or price<0 or stock<q or q>10000:raise ValueError()
            except (ValueError,TypeError,KeyError,ArithmeticError):raise HTTPException(422,'Preço ou estoque insuficiente/indisponível: '+str(x.get('name','Equipamento'))[:100]) from None
            total+=price*q;p=None if imported else photo(d,u.org_id,rid);supplier='Planilha de fornecedor' if imported else 'Catálogo próprio'
            if x.get('supplierId'):
                supplier=json.loads(get(d,u.org_id,'suppliers',x['supplierId']).body).get('name',supplier)
            selected_components.append({**x,'quantity':q})
            item={'equipmentId':rid,'name':x.get('name',''),'shortName':short_equipment(x),'quantity':q,'unitPrice':float(price),'supplier':supplier,'photo':p.data if p else None,'brand':x.get('brand',''),'model':x.get('model',''),'power':x.get('power'),'kind':x.get('kind','')};items.append(item)
            kind=str(x.get('kind','')).lower()
            if 'módulo' in kind or 'modulo' in kind or 'painel' in kind:panels+=q;models.append(short_equipment(x))
            if 'inversor' in kind:inverters.append(short_equipment(x))
        from fortlev_catalog import high_power_module
        from proposal_policy import brand_category
        if any(high_power_module(x) for x in selected_components):
            inv=[x for x in selected_components if brand_category(x) in ('inverter','micro')]
            if not (body.phases.startswith('Trifásico') or (inv and all(brand_category(x)=='micro' for x in inv))):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
        from fortlev_catalog import kit_dc_screen
        if kit_dc_screen({'components':selected_components},policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal dos inversores ou o limite fotovoltaico do fabricante.')
        if fortlev_power is not None:
            body.fortlevReference=fortlev_reference or body.fortlevReference.strip()
            if (body.discountPct or body.discount or body.extraDiscount) and not body.fortlevReference:raise HTTPException(422,'Informe a referência do kit Fortlev para aplicar desconto.')
        else:body.fortlevReference=''
        breakdown={}
        if body.commercialVersion==2:
            if (not service_only and (not body.phases or not body.roofType)) or (not body.pricingMode and not body.standalone):raise HTTPException(422,'Complete dimensionamento e pagamento.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            if body.discountPct>rules.maxDiscountPct and u.role not in {'owner','admin'}:raise HTTPException(403,'Desconto acima do teto da direção.')
            D=lambda x:Decimal(str(x))
            base,price,cost,infra,engineering,logistics,labor,tax_value,commission_value=commercial_cash_totals(total,panels,body.roofType,rules,commission,service_total,service_only,body.discountPct)
            body.labor=float(labor)
            if price<=0:raise HTTPException(422,'Preço final inválido.')
            body.expenses=float(infra+engineering+logistics+tax_value+commission_value);body.marginPct=rules.marginPct;body.discount=float(base-price)
            watts=sum(D(i.get('power') or 0)*i['quantity'] for i in items if 'modulo' in str(i['kind']).lower() or 'módulo' in str(i['kind']).lower() or 'painel' in str(i['kind']).lower())
            if fortlev_power is not None:body.kwp=fortlev_power+float(watts/1000)
            elif watts>0:body.kwp=float(watts/1000)
            if not service_only and body.sizingMode=='kwh' and ((fortlev_power or 0)+float(watts/1000))*80/.62+1e-8<body.consumption:
                raise HTTPException(422,'Geração estimada abaixo do consumo solicitado. Selecione mais placas ou um kit maior.')
            if panels:body.installationArea=estimate_area(panels)
            if body.sizingMode=='kwp':body.consumption=estimate_generation(body.kwp)
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            if body.standalone and not body.pricingMode:body.paymentTerms=''
            elif body.pricingMode=='cash':body.paymentTerms=f'À vista: R$ {price:.2f} (desconto {body.discountPct:g}%).'
            elif body.pricingMode=='finance' and body.deferredFinance:
                if not body.financePending:price=commercial_customer_price(price,total,rules,'finance')
                body.bank='';body.entry=0;body.bankRate=0
                breakdown['netProfit']=float(price-cost)
                body.paymentTerms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif body.pricingMode=='finance':
                if not body.bank.strip() or body.bankMonths not in (12,24,36,48,60,72,84) or body.entry>=float(price):raise HTTPException(422,'Confira banco, entrada e prazo.')
                principal=float(price)-body.entry;rate=body.bankRate/100;n=body.bankMonths
                part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'{body.bank} • Entrada R$ {body.entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {body.bankRate:g}% a.m. • total R$ {cent(body.entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação.'
            elif body.pricingMode=='card':
                rate=D(rules.cardRates[body.cardBrand][body.cardMonths-1])/100
                body.passCardFee=True
                gross=cent(price/(1-rate))
                fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                body.paymentTerms=f'{body.cardBrand} • {body.cardMonths}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/body.cardMonths):.2f}).'
            else:raise HTTPException(422,'Forma de pagamento inválida.')
        else:
            if u.role=='seller':raise HTTPException(403,'Atualize a página para usar o novo construtor comercial.')
            if body.pricingMode:
                if not body.phases or not body.roofType:raise HTTPException(422,'Informe fases e estrutura.')
                rules=g['v236_quote_rules'](d,u.org_id)
                body.labor=rules.labor;body.expenses=rules.expenses;body.marginPct=rules.marginPct
                base=cent((total+cent(body.labor)+cent(body.expenses))/(1-Decimal(str(body.marginPct))/100))
                body.discount=float(cent(base*Decimal(str(rules.cashDiscount))/100 if body.pricingMode=='cash' else 0)+cent(body.extraDiscount))
            cost=total+cent(body.labor)+cent(body.expenses);price=cent(cost/(1-Decimal(str(body.marginPct))/100)-cent(body.discount))
            if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
            if body.pricingMode=='cash':body.paymentTerms='À vista • desconto padrão de '+str(rules.cashDiscount)+'%'
            if body.pricingMode=='finance':
                entry=cent(price*Decimal(str(rules.financeEntry))/100);principal=float(price-entry);rate=rules.financeRate/100;n=rules.financeMonths
                installment=principal/n if rate==0 else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'Entrada R$ {entry:.2f} + {n}x de R$ {cent(installment):.2f} (estimativa Price, juros {rules.financeRate}% a.m.; sem CET, IOF e tarifas). {rules.financeTerms}'
        if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
        if body.quickClient and not body.standalone:
            # Create only after quote validation, in the same transaction as the proposal.
            data={'name':name,'phone':phone,'owner':u.name,'ownerUserId':u.id,'stage':'Novo lead','pipelinePhase':'initial'}
            lead=Record(org_id=u.org_id,kind='leads',body=json.dumps(data,ensure_ascii=False));d.add(lead);d.flush();body.leadId=lead.id
            audit(d,u,u.org_id,'leads.create_from_quote',{'id':lead.id})
        p={'sellerName':body.sellerName.strip(),'sellerUserId':u.id,'moduleWarranty':body.moduleWarranty.strip(),'inverterWarranty':body.inverterWarranty.strip(),'installationArea':body.installationArea,'leadId':body.leadId,'kwp':body.kwp,'consumption':body.consumption,'tariff':body.tariff,'hsp':body.hsp,'losses':body.losses,'price':float(price),'cost':float(cost),'status':'Rascunho','panels':panels,'moduleModel':', '.join(models)[:300],'inverter':', '.join(inverters)[:300],'paymentTerms':body.paymentTerms,'notes':body.notes}
        if body.commercialVersion==2:
            p['estimatedGeneration']=estimate_generation(body.kwp)
            if body.customerPricing:p['customerTotal']=float(breakdown.get('cardGross',price))
            if body.deferredFinance and body.pricingMode=='finance':p['deferredFinance']=True
        if body.standalone:p.update(externalService=True,standaloneSolar=True,proposalType='solar',recipientName=name,recipientPhone=phone,clientName=name)
        if body.financePending and body.pricingMode=='finance' and body.deferredFinance:p['financePending']=True
        if services:p.update(proposalType='services' if service_only else 'combined',serviceTotal=float(service_total),serviceCostPending=True)
        r=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();init_validity(d,r)
        s={**p,'id':r.id,'items':items,'services':services,'equipmentTotal':float(total),'labor':body.labor,'expenses':body.expenses,'marginPct':body.marginPct,'discount':body.discount,'quotedAt':utc().isoformat()+'Z','revisesId':body.revisesId,'costBreakdown':breakdown,**body.model_dump(include={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType','commercialVersion','discountPct','bank','entry','bankRate','bankMonths','cardBrand','cardMonths','passCardFee','deferredFinance','customerPricing','criticalKwhDay','autonomyDays','batteryDod','batteryEfficiency','fortlevSurface','fortlevReference'})}
        d.add(Snapshot(id=r.id,org_id=u.org_id,body=json.dumps(s,ensure_ascii=False)))
        if claim:claim.quote_id=r.id
        audit(d,u,u.org_id,'quote.build',{'id':r.id});d.commit();return g['sv351_public_record']('proposals',{**p,'id':r.id},u)
    def discount_json(x):
        data=json.loads(x.body);data.pop('basePrice',None)
        return {'id':x.id,'proposalId':x.proposal_id,'sellerId':x.seller_id,'supervisorId':x.supervisor_id,'status':x.state,'created':x.created.isoformat()+'Z',**data}
    def ensure_no_pending_discount(d,p):
        if d.scalar(select(DiscountRequest.id).where(DiscountRequest.org_id==p.org_id,DiscountRequest.proposal_id==p.id,DiscountRequest.state=='pending').limit(1)):raise HTTPException(409,'Aguarde a análise do desconto antes de enviar ou fechar a proposta.')
    g['sv351_no_pending_discount']=ensure_no_pending_discount
    @app.post('/api/v17/quotes/{rid}/discount-request',status_code=201)
    def request_discount(rid:str,b:DiscountInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'seller'});p=d.scalar(select(Record).where(Record.id==rid,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        p,s=safe_quote(d,u,rid);ensure_editable(d,p)
        if s.get('sellerUserId')!=u.id:raise HTTPException(403,'Solicite desconto na sua própria proposta.')
        supervisor=g['sv351_supervisor'](d,u.id,u.org_id);m=d.get(g['User'],supervisor) if supervisor else None
        if not m or m.org_id!=u.org_id or m.role!='manager' or m.active!='true':raise HTTPException(422,'Solicite ao administrador o vínculo com um supervisor ativo.')
        rules=g['v236_quote_rules'](d,u.org_id)
        if b.percent>rules.maxDiscountPct:raise HTTPException(422,'Desconto acima do limite comercial.')
        a=d.get(Activity,rid)
        if a and (a.delivered or a.shared):raise HTTPException(409,'Crie uma revisão antes de solicitar desconto em proposta enviada.')
        if s.get('commercialVersion')!=2 or not s.get('costBreakdown',{}).get('basePrice'):raise HTTPException(409,'Crie uma nova proposta no construtor atual.')
        reference=str(s.get('fortlevReference') or b.fortlevReference or '').strip()
        if any(i.get('supplier')=='Fortlev Solar' or str(i.get('equipmentId','')).startswith('ftk-') for i in s['items']) and not reference:raise HTTPException(422,'Informe a referência do kit Fortlev para solicitar desconto.')
        # Proposal is locked; invalidate any earlier pending request.
        for old in d.scalars(select(DiscountRequest).where(DiscountRequest.org_id==u.org_id,DiscountRequest.proposal_id==rid,DiscountRequest.state=='pending')):old.state='superseded'
        x=DiscountRequest(org_id=u.org_id,proposal_id=rid,seller_id=u.id,supervisor_id=supervisor,body=json.dumps({'fortlevReference':reference,'percent':b.percent,'reason':b.reason.strip(),'priceBefore':s['price'],'basePrice':s['costBreakdown']['basePrice'],'sellerName':u.name,'clientName':serial(get(d,u.org_id,'leads',s['leadId'])).get('name','Cliente')}))
        d.add(x);d.flush();audit(d,u,u.org_id,'discount.request',{'id':x.id,'proposalId':rid});d.commit();return discount_json(x)
    @app.get('/api/v17/discount-requests')
    def discounts(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        stmt=select(DiscountRequest).where(DiscountRequest.org_id==u.org_id)
        if u.role=='seller':stmt=stmt.where(DiscountRequest.seller_id==u.id)
        elif u.role=='manager':stmt=stmt.where(DiscountRequest.supervisor_id==u.id,DiscountRequest.seller_id.in_(g['sv351_members'](d,u)))
        return [discount_json(x) for x in d.scalars(stmt.order_by(DiscountRequest.created.desc()).limit(500))]
    g['sv354_discount_notices']=discounts
    @app.post('/api/v17/discount-requests/{request_id}/decision')
    def decide_discount(request_id:str,b:DiscountDecision,c=Depends(ctx)):
        d,u,_=c;role(u,{'manager'})
        x=d.scalar(select(DiscountRequest).where(DiscountRequest.id==request_id,DiscountRequest.org_id==u.org_id))
        if not x or x.supervisor_id!=u.id or g['sv351_supervisor'](d,x.seller_id,u.org_id)!=u.id:raise HTTPException(404,'Solicitação não encontrada.')
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p=d.scalar(select(Record).where(Record.id==x.proposal_id,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        d.refresh(x,with_for_update=True)
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p,s=safe_quote(d,u,x.proposal_id);ensure_editable(d,p)
        data=json.loads(x.body);a=d.get(Activity,p.id)
        if b.approve:
            if a and (a.shared or a.delivered):raise HTTPException(409,'Proposta já compartilhada. Solicite uma revisão.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            D=lambda v:Decimal(str(v))
            pct=D(data['percent']);total=D(s['equipmentTotal']);service_only=s.get('proposalType')=='services';service_total=cent(s.get('serviceTotal',0));infra=cent(total*D(rules.infraPct)/100);engineering=cent(0 if service_only else rules.engineeringCost);logistics=cent(0 if service_only else rules.logisticsCost);labor=cent(0) if service_only else labor_cost(rules,s.get('panels',0),s.get('roofType',''));direct=total+infra+engineering+logistics+labor
            tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
            if tax+com+margin>=1 or pct>D(rules.maxDiscountPct):raise HTTPException(409,'Regras comerciais alteradas. Crie uma nova proposta.')
            base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))+service_total
            if base!=cent(data['basePrice']) or cent(s['price'])!=cent(data['priceBefore']):raise HTTPException(409,'Preço alterado. Solicite novamente.')
            price=cent(base*(1-pct/100));tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax);commission_value=cent(price*com);cost=direct+tax_value+commission_value
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            mode=s.get('pricingMode')
            if mode=='cash':terms=f'À vista: R$ {price:.2f} (desconto {pct:g}%).'
            elif mode=='finance' and s.get('deferredFinance'):
                if not s.get('financePending'):price=commercial_customer_price(price,total,rules,'finance')
                breakdown['netProfit']=float(price-cost)
                terms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif mode=='finance':
                entry=float(s['entry']);rate=float(s['bankRate'])/100;n=int(s['bankMonths'])
                if entry>=float(price):raise HTTPException(422,'Entrada maior que o preço com desconto.')
                principal=float(price)-entry;part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                terms=f"{s['bank']} • Entrada R$ {entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {s['bankRate']:g}% a.m. • total R$ {cent(entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação."
            elif mode=='card':
                n=int(s['cardMonths']);rate=D(rules.cardRates[s['cardBrand']][n-1])/100;gross=cent(price/(1-rate));fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                terms=f"{s['cardBrand']} • {n}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/n):.2f})."
            else:raise HTTPException(409,'Forma de pagamento inválida.')
            patch={'price':float(price),'cost':float(cost),'paymentTerms':terms}
            if s.get('customerPricing'):patch['customerTotal']=float(breakdown.get('cardGross',price))
            s.update(patch,fortlevReference=data.get('fortlevReference') or s.get('fortlevReference',''),discountPct=float(pct),discount=float(base-price),labor=float(labor),expenses=float(infra+engineering+logistics+tax_value+commission_value),marginPct=rules.marginPct,costBreakdown=breakdown)
            record=json.loads(p.body);record.update(patch);p.body=json.dumps(record,ensure_ascii=False);p.updated=utc();d.get(Snapshot,p.id).body=json.dumps(s,ensure_ascii=False)
            revoke_links(d,u.org_id,p.id)
            data['priceAfter']=float(price)
        x.state='approved' if b.approve else 'rejected';data.update(decidedBy=u.id,decidedByName=u.name,decidedAt=utc().isoformat()+'Z',decisionReason=b.reason.strip())
        x.body=json.dumps(data,ensure_ascii=False);audit(d,u,u.org_id,'discount.decision',{'id':x.id,'status':x.state});d.commit();return discount_json(x)
    @app.post('/api/v17/price-preview')
    def price_preview(b:PricePreview,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if b.discountPct and not g['sv351_can_cost'](u):raise HTTPException(403,'Desconto depende de aprovação.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),b.services);service_only=not b.items and bool(services)
        if not b.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        total=Decimal(0);quantities={};panels=0
        for i in b.items:quantities[i.equipmentId]=quantities.get(i.equipmentId,0)+i.quantity
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):item=g['fortlev_quote_item'](d,u.org_id,rid)
            elif rid.startswith('xls-'):item=g['sv272_excel_item'](d,u.org_id,rid)
            else:item=serial(get(d,u.org_id,'equipment',rid))
            if not g['sv_catalog_allowed'](d,u.org_id,item):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            if q>10000 or q>float(item.get('stock') or 0) or item.get('price') is None:raise HTTPException(422,'Material ou preço indisponível.')
            total+=cent(item['price'])*q
            kind=str(item.get('kind','')).lower()
            if rid.startswith('ftk-'):panels+=int(item.get('panels') or 0)*q
            elif any(k in kind for k in ('módulo','modulo','painel')):panels+=q
        rules=g['v236_quote_rules'](d,u.org_id)
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        base,price,cost,*_=commercial_cash_totals(total,panels,b.roofType,rules,g['v23_prefs'](d,u.org_id).commissionPct,service_total,service_only,b.discountPct)
        result={'price':float(commercial_customer_price(price,total,rules,b.pricingMode,b.cardBrand,b.cardMonths))}
        return result
    @app.get('/api/v17/quotes/{rid}')
    def quote(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid);from commercial_finance import financing_offer
        if s.get('externalService'):return g['sv351_public_record']('proposals',{**s,'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'locked':False},u)
        finance_total,finance_surcharge=financing_offer(s,g['v236_quote_rules'](d,u.org_id))
        accepted=d.scalar(select(Link).where(Link.org_id==u.org_id,Link.quote_id==rid,Link.used==1).order_by(Link.expires.desc()).limit(1));return g['sv351_public_record']('proposals',{**s,'financeOfferTotal':float(finance_total),'financeServiceSurcharge':float(finance_surcharge),'clientName':json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name',''),'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'acceptance':json.loads(accepted.accepted) if accepted and accepted.accepted else None,'status':('Vendida' if is_sold(d,p) else json.loads(p.body).get('status')),'locked':locked(d,p),'items':[{k:v for k,v in i.items() if k!='photo'} for i in s['items']]},u)
    @app.post('/api/v17/quotes/{rid}/financing',status_code=201)
    def request_financing(rid:str,b:ProposalCredit,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if not g['route_module_allowed'](getattr(u,'_sv_modules',None),'financings'):raise HTTPException(403,'Módulo financeiro não habilitado.')
        p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera financiamento.')
        data={'name':'Financiamento — '+json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name','Cliente'),'proposalId':rid,'leadId':s['leadId'],'status':'Pendente',**b.model_dump()}
        g['sv_cf_prepare_financing'](d,u,data)
        row=Record(org_id=u.org_id,kind='financings',body=json.dumps(data,ensure_ascii=False));d.add(row);d.flush()
        audit(d,u,u.org_id,'financing.request',{'id':row.id,'proposalId':rid});d.commit()
        return {'id':row.id,'status':'Pendente'}
    @app.post('/api/v17/quotes/{rid}/handoff')
    def handoff(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera encaminhamento.')
        prev=d.get(Handoff,rid)
        if prev:return json.loads(prev.body)
        if json.loads(p.body).get('status')!='Aprovada':raise HTTPException(409,'Aprove a proposta antes de encaminhar.')
        pdf_bytes(d,p,True)
        lead=serial(get(d,u.org_id,'leads',s['leadId']));claim=Handoff(id=rid,org_id=u.org_id,body='{}');d.add(claim)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Encaminhamento concorrente; atualize.') from None
        result={};name=lead['name'];lid=s['leadId']
        from commercial_finance import financing_parts
        funding=financing_parts(s,None)
        if s.get('deferredFinance') and not g['sv_cf_active_financing'](d,u.org_id,rid):raise HTTPException(409,'Registre e aprove a análise de financiamento antes de registrar a venda.')
        # A pre-sale credit application linked to this exact proposal is reused.
        existing=g['sv_cf_active_financing'](d,u.org_id,rid)
        if existing and not funding:
            fx=json.loads(existing.body)
            if g['sv_cf_state'](d,u.org_id,'financings',fx)!='Aprovado':raise HTTPException(409,'Conclua ou cancele a análise de financiamento antes de registrar a venda.')
            funding={'saleAmount':s['price'],'entry':0,'amount':0,'bank':'','installments':None,'rate':None}
        if existing:
            fx=json.loads(existing.body)
            if fx.get('transactionId') or g['sv_cf_state'](d,u.org_id,'financings',fx)=='Liberado':raise HTTPException(409,'Crédito já vinculado ou recebido. Revise o histórico financeiro.')
            principal=cent(fx.get('amount') or 0);sale=cent(fx.get('saleAmount') or s['price'])
            if not 0<principal<=sale:raise HTTPException(422,'Valor do crédito fora do valor da venda.')
            funding.update(saleAmount=float(sale),amount=float(principal),entry=float(sale-principal),bank=fx.get('bank') or funding['bank'],installments=fx.get('installments') or funding['installments'],rate=fx.get('rate') if fx.get('rate') is not None else funding['rate'])
        sale_value=funding['saleAmount'] if funding else s['price']
        for kind,data in [('contracts',{'name':'Contrato — '+name,'proposalId':rid,'value':sale_value if funding else s.get('customerTotal',sale_value),'status':'Rascunho','terms':(s['paymentTerms'] if not funding or sale_value==s['price'] else f"Financiamento: R$ {sale_value:.2f}; entrada R$ {funding['entry']:.2f}; crédito R$ {funding['amount']:.2f}.")}),('installations',{'name':'Instalação — '+name,'kwp':s['kwp'],'status':'Pendente','progress':0,'address':lead.get('address',''),'proposalId':rid}),('engineering',{'name':'Projeto — '+name,'status':'Pendente','proposalId':rid}),('transactions',{'name':'Recebimento previsto — '+name,'type':'Entrada','amount':s['price'],'status':'Previsto','paid':False,'category':'Proposta aprovada','proposalId':rid}),('tasks',{'title':'Validar contrato e cronograma — '+name,'status':'Pendente'})]:
            if kind=='transactions' and funding:continue
            if s.get('proposalType')=='services' and kind in ('installations','engineering'):continue
            r=Record(org_id=u.org_id,kind=kind,body=json.dumps({'leadId':lid,**data},ensure_ascii=False));d.add(r);d.flush();result[kind]=r.id
        if funding:
            fin={'name':'Financiamento — '+name,'leadId':lid,'proposalId':rid,**funding,'status':'Aprovado' if lead.get('pipelinePhase')=='finance-approved' else 'Pendente'}
            if existing:
                fin={**json.loads(existing.body),**funding}
                fr=existing
            else:
                fr=Record(org_id=u.org_id,kind='financings',body=json.dumps(fin,ensure_ascii=False));d.add(fr);d.flush()
            tx={'name':'Crédito bancário — '+name,'type':'Entrada','amount':funding['amount'],'status':'Previsto','paid':False,'category':'Venda solar','method':'Financiamento','leadId':lid,'proposalId':rid,'financingId':fr.id,'bankAccount':funding['bank']}
            if fin.get('due'):tx['due']=fin['due']
            tr=Record(org_id=u.org_id,kind='transactions',body=json.dumps(tx,ensure_ascii=False));d.add(tr);d.flush();fin['transactionId']=tr.id;fr.body=json.dumps(fin,ensure_ascii=False)
            result.update(financings=fr.id,transactions=tr.id)
            if funding['entry']:
                entry={'name':'Entrada do cliente — '+name,'type':'Entrada','amount':funding['entry'],'status':'Previsto','paid':False,'category':'Venda solar','leadId':lid,'proposalId':rid}
                er=Record(org_id=u.org_id,kind='transactions',body=json.dumps(entry,ensure_ascii=False));d.add(er);d.flush();result['entryTransaction']=er.id
        pct=g['v23_prefs'](d,u.org_id).commissionPct if 'v23_prefs' in g else 0
        seller=lead.get('owner','');staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].id==s['sellerUserId'])) if s.get('sellerUserId') else d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==seller).limit(1)) if seller else None
        commission_amount=s.get('costBreakdown',{}).get('commission',float(cent(Decimal(str(s['price']))*Decimal(str(pct))/100)))
        if staff:
            rule=g['sv_cf_rule_for'](d,u.org_id,staff.name) or {}
            mode=rule.get('mode','default');value=rule.get('value',0)
            if mode=='fixed':commission_amount=float(cent(value))
            elif mode=='percent':commission_amount=float(cent(Decimal(str(s['price']))*Decimal(str(value))/100))
            if commission_amount:
                comm=Record(org_id=u.org_id,kind='commissions',body=json.dumps({'name':'Comissão — '+name,'leadId':lid,'proposalId':rid,'sellerId':staff.name,'amount':commission_amount,'saleAmount':sale_value,'commissionMode':mode,'commissionValue':value if mode!='default' else round(100*commission_amount/s['price'],4),'releaseAfterReceipt':rule.get('releaseAfterReceipt',False),'status':'Pendente'},ensure_ascii=False));d.add(comm);d.flush();result['commissions']=comm.id
        g['sv26_admin_init'](d,u.org_id,result['contracts'],lid)
        claim.body=json.dumps(result);audit(d,u,u.org_id,'quote.handoff',{'id':rid,'records':result});d.commit();return result
    @app.post('/api/v23/proposals/{rid}/sold')
    def sold(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid);ensure_no_pending_discount(d,p);x=json.loads(p.body);a=activity(d,p)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera venda no funil.')
        if is_sold(d,p):
            prev=d.get(Handoff,rid)
            if prev:return json.loads(prev.body)
            raise HTTPException(409,'Venda já registrada.')
        if x.get('status')!='Aprovada' and a.expires<=utc():raise HTTPException(409,'Renove a proposta antes de registrar venda.')
        if x.get('status') not in {'Rascunho','Enviada','Pendente','Em negociação','Aprovada'}:raise HTTPException(409,'Proposta indisponível.')
        pdf_bytes(d,p,True);x['status']='Aprovada';p.body=json.dumps(x,ensure_ascii=False);p.updated=utc();lead=get(d,u.org_id,'leads',s['leadId']);ld=json.loads(lead.body);ld['stage']='Fechado';ld['leadBoard']='converted';ld['value']=s['price'];lead.body=json.dumps(ld,ensure_ascii=False);lead.updated=utc();d.flush();result=handoff(rid,c);d.commit();return result
    @app.post('/api/v17/quotes/{rid}/share')
    def share(rid:str,body:ShareDocument|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Use o link direto da proposta avulsa.')
        ensure_no_pending_discount(d,p)
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para compartilhamento.')
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de compartilhar.')
        # Render before revoking an existing link: a bad mapping must not invalidate it.
        template=g['sv_default_template'](d,u.org_id) if not (body and body.templateId) else None
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,rid,body) if body and body.templateId else g['sv_render_company_template'](d,template,p,body.custom if body else {}) if template else pdf_bytes(d,p,True,auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF gerado acima de 16 MB. Reduza o tamanho do modelo.')
        a.shared=utc();data=json.loads(p.body);data['status']='Enviada';p.body=json.dumps(data,ensure_ascii=False)
        revoke_links(d,u.org_id,rid);token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=rid,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=rid,content=raw))
        audit(d,u,u.org_id,'quote.share',{'id':rid,'templateId':body.templateId if body else None});d.commit();return {'path':'/proposta#'+token}
    @app.delete('/api/v17/quotes/{rid}/share')
    def revoke(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});safe_quote(d,u,rid);revoke_links(d,u.org_id,rid);d.commit();return {'ok':True}
    def access(d,req):
        t=req.headers.get('x-quote-token','');l=d.get(Link,hashlib.sha256(t.encode()).hexdigest()) if 32<=len(t)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(401,'Link inválido ou expirado.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        if not s:raise HTTPException(404,'Proposta indisponível.')
        return l,p,s
    @app.get('/api/v17/public/quote')
    def public(req:Request,d=Depends(db)):
        l,p,s=access(d,req);org=d.get(g['Org'],l.org_id)
        return {'company':org.name,'price':s.get('customerTotal',s['price']),'kwp':s['kwp'],'paymentTerms':s['paymentTerms'],'notes':s['notes'],'items':[{k:i[k] for k in ('name','quantity','brand','model')} for i in s['items']],'accepted':bool(l.used),'expires':l.expires.isoformat()+'Z','status':json.loads(p.body).get('status')}
    @app.post('/api/v23/public/quote/activity')
    def public_activity(req:Request,first:bool=False,d=Depends(db)):
        l,p,s=access(d,req);a=activity(d,p);now=utc()
        if first or not a.last_view:
            if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
            a.last_view=now
        if first or not a.last_active or (now-a.last_active).total_seconds()>=10:a.last_active=now
        d.commit();return {'ok':True}
    @app.get('/api/v17/public/quote/pdf')
    def public_pdf(req:Request,d=Depends(db)):
        l,p,s=access(d,req);stored=d.get(SharedPDF,l.digest)
        raw=stored.content if stored and stored.org_id==l.org_id and stored.quote_id==p.id else pdf_bytes(d,p,True)
        d.commit()
        return Response(raw,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta.pdf"','X-Content-Type-Options':'nosniff'})
    @app.post('/api/v17/public/quote/accept')
    def accept_disabled(req:Request,d=Depends(db)):
        access(d,req)
        raise HTTPException(410,'O link é somente para visualização. A aprovação é registrada pela integradora.')
    @app.get('/proposta')
    def proposal_page():return FileResponse(g['ROOT']/'static'/'quote.html',headers={'Cache-Control':'no-store'})
    def work(d,u,rid):
        role(u,{'owner','admin','manager','technician'});r=get(d,u.org_id,'workorders',rid);x=serial(r)
        if u.role=='technician' and x.get('technician') not in (u.id,u.name,u.email):raise HTTPException(404,'OS não atribuída.')
        return r
    @app.get('/api/v17/work/{rid}/photos')
    def work_list(rid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);return [{'id':p.id,'created':p.created.isoformat()+'Z'} for p in d.scalars(select(WorkPhoto).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))]
    @app.post('/api/v17/work/{rid}/photos')
    async def work_upload(rid:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;work(d,u,rid)
        if len(list(d.scalars(select(WorkPhoto.id).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))))>=20:raise HTTPException(422,'Limite de 20 fotos por OS.')
        p=WorkPhoto(org_id=u.org_id,order_id=rid,data=base64.b64encode(safe_image(await file.read(5*1024*1024+1))).decode());d.add(p);d.flush();audit(d,u,u.org_id,'work.photo',{'id':rid});d.commit();return {'id':p.id}
    @app.get('/api/v17/work/{rid}/photos/{pid}')
    def work_download(rid:str,pid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);p=d.get(WorkPhoto,pid)
        if not p or p.org_id!=u.org_id or p.order_id!=rid:raise HTTPException(404,'Foto indisponível.')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
)
    roofType:str=Field(pattern='^(Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)
    requestId:str|None=Field(default=None,min_length=16,max_length=100)
    revisesId:str|None=Field(default=None,min_length=1,max_length=80)
    leadId:str|None=Field(default=None,min_length=1,max_length=80)
    quickClient:QuickClient|None=None
    standalone:bool=False
    financePending:bool=False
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
    def external_pdf_link(d,u,p):
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de gerar um link.')
        raw=pdf_bytes(d,p,True,auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF acima de 16 MB.')
        token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=p.id,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=p.id,content=raw))
        a.shared=utc()
        return '/proposta-servico/'+token+'.pdf'

    @app.post('/api/v17/service-proposals',status_code=201)
    def create_external_service(body:ExternalServiceQuote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});g['write_kind']('proposals',u)
        name=' '.join(body.name.split())
        if not name:raise HTTPException(422,'Informe o nome do destinatário.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),body.services)
        total=sum((cent(s['total']) for s in services),Decimal(0))
        if total<=0 or total>Decimal('1000000000'):raise HTTPException(422,'Valor total inválido.')
        company=' '.join(body.company.split())
        p={'externalService':True,'proposalType':'services','recipientName':name,'recipientCompany':company,'clientName':name+(' — '+company if company else ''),'sellerName':u.name,'sellerUserId':u.id,'leadId':None,'kwp':0,'panels':0,'consumption':0,'price':float(total),'serviceTotal':float(total),'serviceCostPending':True,'status':'Rascunho','paymentTerms':body.paymentTerms.strip(),'notes':body.notes.strip()}
        row=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(row);d.flush();init_validity(d,row)
        snap={**p,'id':row.id,'items':[],'services':services,'equipmentTotal':0,'quotedAt':utc().isoformat()+'Z'}
        d.add(Snapshot(id=row.id,org_id=u.org_id,body=json.dumps(snap,ensure_ascii=False)));d.flush()
        path=external_pdf_link(d,u,row)
        audit(d,u,u.org_id,'quote.external_service',{'id':row.id});d.commit()
        return {'id':row.id,'path':path,'price':float(total)}

    @app.post('/api/v17/service-proposals/{rid}/link')
    def external_service_link(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if not s.get('externalService'):raise HTTPException(404,'Proposta avulsa não encontrada.')
        path=external_pdf_link(d,u,p);d.commit();return {'path':path}

    @app.get('/proposta-servico/{token}.pdf')
    def external_service_pdf(token:str,d=Depends(db)):
        l=d.get(Link,hashlib.sha256(token.encode()).hexdigest()) if 32<=len(token)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(404,'Link inválido ou vencido.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        stored=d.get(SharedPDF,l.digest)
        if not s or not s.get('externalService') or not stored or stored.org_id!=l.org_id or stored.quote_id!=p.id:raise HTTPException(404,'Documento indisponível.')
        a=activity(d,p);now=utc()
        if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
        a.last_view=now;a.last_active=now;d.commit()
        return Response(stored.content,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta-servicos.pdf"','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})

    @app.post('/api/v17/quotes',status_code=201)
    def create(body:Quote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        from proposal_policy import allowed_brand,estimate_area,estimate_generation,short_equipment
        policy=g['sv_proposal_policy'](d,u.org_id)
        body.sellerName=u.name
        services=service_lines(policy,body.services);service_only=not body.items and bool(services)
        if not body.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        if not service_only and body.kwp<=0:raise HTTPException(422,'Informe a potência do sistema.')
        if services and body.commercialVersion!=2:raise HTTPException(422,'Use o construtor comercial atual para serviços.')
        if service_only:body.kwp=body.consumption=0;body.installationArea=None
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        if u.role in {'seller','manager'} and (body.discountPct>0 or body.commercialVersion!=2):raise HTTPException(403,'Desconto exige solicitação e aprovação do supervisor.')
        if bool(body.leadId)==bool(body.quickClient):raise HTTPException(422,'Selecione um lead existente ou informe nome e telefone do novo cliente.')
        if body.quickClient:
            if body.revisesId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
            name=' '.join(body.quickClient.name.split());phone=body.quickClient.phone.strip()
            if not name or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe o nome do cliente e telefone válido com DDD.')
        claim=None
        if body.requestId:
            key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
            excluded={'requestId'} if body.revisesId else {'requestId','revisesId'}
            if not body.quickClient:excluded.add('quickClient')
            if not body.fortlevSurface:excluded.add('fortlevSurface')
            if not body.services:excluded.add('services')
            if not body.pricingMode:excluded|={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType'}
            fingerprint=hashlib.sha256(json.dumps(body.model_dump(exclude=excluded),sort_keys=True).encode()).hexdigest()
            def existing_response(row):
                if row.fingerprint!=fingerprint:raise HTTPException(409,'A solicitação já foi utilizada com outros dados.')
                return g['sv351_public_record']('proposals',serial(get(d,u.org_id,'proposals',row.quote_id)),u)
            previous=d.get(QuoteRequest,key)
            if previous:return existing_response(previous)
            claim=QuoteRequest(id=key,fingerprint=fingerprint,quote_id='');d.add(claim)
            try:d.flush()
            except IntegrityError:
                d.rollback();previous=d.get(QuoteRequest,key)
                if previous:return existing_response(previous)
                raise HTTPException(409,'Solicitação em processamento. Tente novamente.') from None
        if body.leadId:get(d,u.org_id,'leads',body.leadId)
        if body.revisesId:
            previous,old=safe_quote(d,u,body.revisesId);ensure_editable(d,previous)
            if old['leadId']!=body.leadId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
        quantities={}
        for it in body.items:quantities[it.equipmentId]=quantities.get(it.equipmentId,0)+it.quantity
        total=Decimal(0);items=[];panels=0;models=[];inverters=[];fortlev_power=None;fortlev_reference='';selected_components=[]
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):
                if q!=1 or fortlev_power is not None:raise HTTPException(422,'Selecione apenas um kit Fortlev por proposta.')
                x=g['fortlev_quote_item'](d,u.org_id,rid)
                if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'O kit contém marca não autorizada pela empresa.')
                selected=x['selection'];fortlev_reference=str(x.get('fortlevReference') or '');selected_components.extend(x['components'])
                groups=__import__('fortlev_catalog').ROOF_GROUPS
                if selected.get('surface') in groups and body.roofType!=groups[selected['surface']][1]:raise HTTPException(422,'Tipo de telhado alterado. Gere novamente o kit Fortlev.')
                phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}.get(body.phases.split(' ')[0])
                voltage=body.phases.split(' ')[-2].split('/')[-1] if ' V' in body.phases else ''
                if selected['phase']!=phase or selected['voltage']!=voltage or selected['system']!=body.systemType or selected['city']!=body.deliveryCity.strip() or (selected.get('surface') or '')!=(body.fortlevSurface or '') or not __import__('fortlev_catalog').matches_sizing(selected,body.sizingMode,body.kwp,body.consumption):
                    raise HTTPException(422,'Dimensionamento alterado. Gere novamente o kit Fortlev.')
                if __import__('fortlev_catalog').kit_dc_screen(x,policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal do inversor ou o limite fotovoltaico do fabricante.')
                if not __import__('fortlev_catalog').kit_electrical_compatible(x,phase,voltage,policy.maxOverloadPct):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
                fortlev_power=x['power']/1000;total+=cent(x['price']);panels+=x['panels'];models.extend(short_equipment(z) for z in x['components'] if z['kind']=='Módulo');inverters.extend(short_equipment(z) for z in x['components'] if z['kind']=='Inversor')
                items.append({'equipmentId':rid,'name':x['name']+' • '+x['module']+' • '+x['inverter'],'quantity':1,'unitPrice':x['price'],'supplier':'Fortlev Solar','photo':None,'brand':'','model':'','power':x['power'],'kind':x['kind'],'kitComponents':[{**c,'shortName':short_equipment(c)} for c in x['components']],'fortlevSelection':selected,'fortlevResolvedSurface':x.get('resolvedSurface'),'fortlevSurfaceName':x.get('surfaceName'),'fortlevRoofGroup':x.get('roofGroup')})
                continue
            imported=rid.startswith('xls-')
            x=g['sv272_excel_item'](d,u.org_id,rid) if imported else serial(get(d,u.org_id,'equipment',rid))
            if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            try:
                price=cent(x['price']);stock=Decimal(str(x['stock']))
                if not price.is_finite() or not stock.is_finite() or price<0 or stock<q or q>10000:raise ValueError()
            except (ValueError,TypeError,KeyError,ArithmeticError):raise HTTPException(422,'Preço ou estoque insuficiente/indisponível: '+str(x.get('name','Equipamento'))[:100]) from None
            total+=price*q;p=None if imported else photo(d,u.org_id,rid);supplier='Planilha de fornecedor' if imported else 'Catálogo próprio'
            if x.get('supplierId'):
                supplier=json.loads(get(d,u.org_id,'suppliers',x['supplierId']).body).get('name',supplier)
            selected_components.append({**x,'quantity':q})
            item={'equipmentId':rid,'name':x.get('name',''),'shortName':short_equipment(x),'quantity':q,'unitPrice':float(price),'supplier':supplier,'photo':p.data if p else None,'brand':x.get('brand',''),'model':x.get('model',''),'power':x.get('power'),'kind':x.get('kind','')};items.append(item)
            kind=str(x.get('kind','')).lower()
            if 'módulo' in kind or 'modulo' in kind or 'painel' in kind:panels+=q;models.append(short_equipment(x))
            if 'inversor' in kind:inverters.append(short_equipment(x))
        from fortlev_catalog import high_power_module
        from proposal_policy import brand_category
        if any(high_power_module(x) for x in selected_components):
            inv=[x for x in selected_components if brand_category(x) in ('inverter','micro')]
            if not (body.phases.startswith('Trifásico') or (inv and all(brand_category(x)=='micro' for x in inv))):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
        from fortlev_catalog import kit_dc_screen
        if kit_dc_screen({'components':selected_components},policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal dos inversores ou o limite fotovoltaico do fabricante.')
        if fortlev_power is not None:
            body.fortlevReference=fortlev_reference or body.fortlevReference.strip()
            if (body.discountPct or body.discount or body.extraDiscount) and not body.fortlevReference:raise HTTPException(422,'Informe a referência do kit Fortlev para aplicar desconto.')
        else:body.fortlevReference=''
        breakdown={}
        if body.commercialVersion==2:
            if (not service_only and (not body.phases or not body.roofType)) or not body.pricingMode:raise HTTPException(422,'Complete dimensionamento e pagamento.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            if body.discountPct>rules.maxDiscountPct and u.role not in {'owner','admin'}:raise HTTPException(403,'Desconto acima do teto da direção.')
            D=lambda x:Decimal(str(x))
            base,price,cost,infra,engineering,logistics,labor,tax_value,commission_value=commercial_cash_totals(total,panels,body.roofType,rules,commission,service_total,service_only,body.discountPct)
            body.labor=float(labor)
            if price<=0:raise HTTPException(422,'Preço final inválido.')
            body.expenses=float(infra+engineering+logistics+tax_value+commission_value);body.marginPct=rules.marginPct;body.discount=float(base-price)
            watts=sum(D(i.get('power') or 0)*i['quantity'] for i in items if 'modulo' in str(i['kind']).lower() or 'módulo' in str(i['kind']).lower() or 'painel' in str(i['kind']).lower())
            if fortlev_power is not None:body.kwp=fortlev_power+float(watts/1000)
            elif watts>0:body.kwp=float(watts/1000)
            if not service_only and body.sizingMode=='kwh' and ((fortlev_power or 0)+float(watts/1000))*80/.62+1e-8<body.consumption:
                raise HTTPException(422,'Geração estimada abaixo do consumo solicitado. Selecione mais placas ou um kit maior.')
            if panels:body.installationArea=estimate_area(panels)
            if body.sizingMode=='kwp':body.consumption=estimate_generation(body.kwp)
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            if body.pricingMode=='cash':body.paymentTerms=f'À vista: R$ {price:.2f} (desconto {body.discountPct:g}%).'
            elif body.pricingMode=='finance' and body.deferredFinance:
                price=commercial_customer_price(price,total,rules,'finance')
                body.bank='';body.entry=0;body.bankRate=0
                breakdown['netProfit']=float(price-cost)
                body.paymentTerms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif body.pricingMode=='finance':
                if not body.bank.strip() or body.bankMonths not in (12,24,36,48,60,72,84) or body.entry>=float(price):raise HTTPException(422,'Confira banco, entrada e prazo.')
                principal=float(price)-body.entry;rate=body.bankRate/100;n=body.bankMonths
                part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'{body.bank} • Entrada R$ {body.entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {body.bankRate:g}% a.m. • total R$ {cent(body.entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação.'
            elif body.pricingMode=='card':
                rate=D(rules.cardRates[body.cardBrand][body.cardMonths-1])/100
                body.passCardFee=True
                gross=cent(price/(1-rate))
                fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                body.paymentTerms=f'{body.cardBrand} • {body.cardMonths}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/body.cardMonths):.2f}).'
            else:raise HTTPException(422,'Forma de pagamento inválida.')
        else:
            if u.role=='seller':raise HTTPException(403,'Atualize a página para usar o novo construtor comercial.')
            if body.pricingMode:
                if not body.phases or not body.roofType:raise HTTPException(422,'Informe fases e estrutura.')
                rules=g['v236_quote_rules'](d,u.org_id)
                body.labor=rules.labor;body.expenses=rules.expenses;body.marginPct=rules.marginPct
                base=cent((total+cent(body.labor)+cent(body.expenses))/(1-Decimal(str(body.marginPct))/100))
                body.discount=float(cent(base*Decimal(str(rules.cashDiscount))/100 if body.pricingMode=='cash' else 0)+cent(body.extraDiscount))
            cost=total+cent(body.labor)+cent(body.expenses);price=cent(cost/(1-Decimal(str(body.marginPct))/100)-cent(body.discount))
            if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
            if body.pricingMode=='cash':body.paymentTerms='À vista • desconto padrão de '+str(rules.cashDiscount)+'%'
            if body.pricingMode=='finance':
                entry=cent(price*Decimal(str(rules.financeEntry))/100);principal=float(price-entry);rate=rules.financeRate/100;n=rules.financeMonths
                installment=principal/n if rate==0 else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'Entrada R$ {entry:.2f} + {n}x de R$ {cent(installment):.2f} (estimativa Price, juros {rules.financeRate}% a.m.; sem CET, IOF e tarifas). {rules.financeTerms}'
        if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
        if body.quickClient:
            # Create only after quote validation, in the same transaction as the proposal.
            data={'name':name,'phone':phone,'owner':u.name,'ownerUserId':u.id,'stage':'Novo lead','pipelinePhase':'initial'}
            lead=Record(org_id=u.org_id,kind='leads',body=json.dumps(data,ensure_ascii=False));d.add(lead);d.flush();body.leadId=lead.id
            audit(d,u,u.org_id,'leads.create_from_quote',{'id':lead.id})
        p={'sellerName':body.sellerName.strip(),'sellerUserId':u.id,'moduleWarranty':body.moduleWarranty.strip(),'inverterWarranty':body.inverterWarranty.strip(),'installationArea':body.installationArea,'leadId':body.leadId,'kwp':body.kwp,'consumption':body.consumption,'tariff':body.tariff,'hsp':body.hsp,'losses':body.losses,'price':float(price),'cost':float(cost),'status':'Rascunho','panels':panels,'moduleModel':', '.join(models)[:300],'inverter':', '.join(inverters)[:300],'paymentTerms':body.paymentTerms,'notes':body.notes}
        if body.commercialVersion==2:
            p['estimatedGeneration']=estimate_generation(body.kwp)
            if body.customerPricing:p['customerTotal']=float(breakdown.get('cardGross',price))
            if body.deferredFinance and body.pricingMode=='finance':p['deferredFinance']=True
        if services:p.update(proposalType='services' if service_only else 'combined',serviceTotal=float(service_total),serviceCostPending=True)
        r=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();init_validity(d,r)
        s={**p,'id':r.id,'items':items,'services':services,'equipmentTotal':float(total),'labor':body.labor,'expenses':body.expenses,'marginPct':body.marginPct,'discount':body.discount,'quotedAt':utc().isoformat()+'Z','revisesId':body.revisesId,'costBreakdown':breakdown,**body.model_dump(include={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType','commercialVersion','discountPct','bank','entry','bankRate','bankMonths','cardBrand','cardMonths','passCardFee','deferredFinance','customerPricing','criticalKwhDay','autonomyDays','batteryDod','batteryEfficiency','fortlevSurface','fortlevReference'})}
        d.add(Snapshot(id=r.id,org_id=u.org_id,body=json.dumps(s,ensure_ascii=False)))
        if claim:claim.quote_id=r.id
        audit(d,u,u.org_id,'quote.build',{'id':r.id});d.commit();return g['sv351_public_record']('proposals',{**p,'id':r.id},u)
    def discount_json(x):
        data=json.loads(x.body);data.pop('basePrice',None)
        return {'id':x.id,'proposalId':x.proposal_id,'sellerId':x.seller_id,'supervisorId':x.supervisor_id,'status':x.state,'created':x.created.isoformat()+'Z',**data}
    def ensure_no_pending_discount(d,p):
        if d.scalar(select(DiscountRequest.id).where(DiscountRequest.org_id==p.org_id,DiscountRequest.proposal_id==p.id,DiscountRequest.state=='pending').limit(1)):raise HTTPException(409,'Aguarde a análise do desconto antes de enviar ou fechar a proposta.')
    g['sv351_no_pending_discount']=ensure_no_pending_discount
    @app.post('/api/v17/quotes/{rid}/discount-request',status_code=201)
    def request_discount(rid:str,b:DiscountInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'seller'});p=d.scalar(select(Record).where(Record.id==rid,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        p,s=safe_quote(d,u,rid);ensure_editable(d,p)
        if s.get('sellerUserId')!=u.id:raise HTTPException(403,'Solicite desconto na sua própria proposta.')
        supervisor=g['sv351_supervisor'](d,u.id,u.org_id);m=d.get(g['User'],supervisor) if supervisor else None
        if not m or m.org_id!=u.org_id or m.role!='manager' or m.active!='true':raise HTTPException(422,'Solicite ao administrador o vínculo com um supervisor ativo.')
        rules=g['v236_quote_rules'](d,u.org_id)
        if b.percent>rules.maxDiscountPct:raise HTTPException(422,'Desconto acima do limite comercial.')
        a=d.get(Activity,rid)
        if a and (a.delivered or a.shared):raise HTTPException(409,'Crie uma revisão antes de solicitar desconto em proposta enviada.')
        if s.get('commercialVersion')!=2 or not s.get('costBreakdown',{}).get('basePrice'):raise HTTPException(409,'Crie uma nova proposta no construtor atual.')
        reference=str(s.get('fortlevReference') or b.fortlevReference or '').strip()
        if any(i.get('supplier')=='Fortlev Solar' or str(i.get('equipmentId','')).startswith('ftk-') for i in s['items']) and not reference:raise HTTPException(422,'Informe a referência do kit Fortlev para solicitar desconto.')
        # Proposal is locked; invalidate any earlier pending request.
        for old in d.scalars(select(DiscountRequest).where(DiscountRequest.org_id==u.org_id,DiscountRequest.proposal_id==rid,DiscountRequest.state=='pending')):old.state='superseded'
        x=DiscountRequest(org_id=u.org_id,proposal_id=rid,seller_id=u.id,supervisor_id=supervisor,body=json.dumps({'fortlevReference':reference,'percent':b.percent,'reason':b.reason.strip(),'priceBefore':s['price'],'basePrice':s['costBreakdown']['basePrice'],'sellerName':u.name,'clientName':serial(get(d,u.org_id,'leads',s['leadId'])).get('name','Cliente')}))
        d.add(x);d.flush();audit(d,u,u.org_id,'discount.request',{'id':x.id,'proposalId':rid});d.commit();return discount_json(x)
    @app.get('/api/v17/discount-requests')
    def discounts(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        stmt=select(DiscountRequest).where(DiscountRequest.org_id==u.org_id)
        if u.role=='seller':stmt=stmt.where(DiscountRequest.seller_id==u.id)
        elif u.role=='manager':stmt=stmt.where(DiscountRequest.supervisor_id==u.id,DiscountRequest.seller_id.in_(g['sv351_members'](d,u)))
        return [discount_json(x) for x in d.scalars(stmt.order_by(DiscountRequest.created.desc()).limit(500))]
    g['sv354_discount_notices']=discounts
    @app.post('/api/v17/discount-requests/{request_id}/decision')
    def decide_discount(request_id:str,b:DiscountDecision,c=Depends(ctx)):
        d,u,_=c;role(u,{'manager'})
        x=d.scalar(select(DiscountRequest).where(DiscountRequest.id==request_id,DiscountRequest.org_id==u.org_id))
        if not x or x.supervisor_id!=u.id or g['sv351_supervisor'](d,x.seller_id,u.org_id)!=u.id:raise HTTPException(404,'Solicitação não encontrada.')
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p=d.scalar(select(Record).where(Record.id==x.proposal_id,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        d.refresh(x,with_for_update=True)
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p,s=safe_quote(d,u,x.proposal_id);ensure_editable(d,p)
        data=json.loads(x.body);a=d.get(Activity,p.id)
        if b.approve:
            if a and (a.shared or a.delivered):raise HTTPException(409,'Proposta já compartilhada. Solicite uma revisão.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            D=lambda v:Decimal(str(v))
            pct=D(data['percent']);total=D(s['equipmentTotal']);service_only=s.get('proposalType')=='services';service_total=cent(s.get('serviceTotal',0));infra=cent(total*D(rules.infraPct)/100);engineering=cent(0 if service_only else rules.engineeringCost);logistics=cent(0 if service_only else rules.logisticsCost);labor=cent(0) if service_only else labor_cost(rules,s.get('panels',0),s.get('roofType',''));direct=total+infra+engineering+logistics+labor
            tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
            if tax+com+margin>=1 or pct>D(rules.maxDiscountPct):raise HTTPException(409,'Regras comerciais alteradas. Crie uma nova proposta.')
            base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))+service_total
            if base!=cent(data['basePrice']) or cent(s['price'])!=cent(data['priceBefore']):raise HTTPException(409,'Preço alterado. Solicite novamente.')
            price=cent(base*(1-pct/100));tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax);commission_value=cent(price*com);cost=direct+tax_value+commission_value
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            mode=s.get('pricingMode')
            if mode=='cash':terms=f'À vista: R$ {price:.2f} (desconto {pct:g}%).'
            elif mode=='finance' and s.get('deferredFinance'):
                price=commercial_customer_price(price,total,rules,'finance');breakdown['netProfit']=float(price-cost)
                terms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif mode=='finance':
                entry=float(s['entry']);rate=float(s['bankRate'])/100;n=int(s['bankMonths'])
                if entry>=float(price):raise HTTPException(422,'Entrada maior que o preço com desconto.')
                principal=float(price)-entry;part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                terms=f"{s['bank']} • Entrada R$ {entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {s['bankRate']:g}% a.m. • total R$ {cent(entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação."
            elif mode=='card':
                n=int(s['cardMonths']);rate=D(rules.cardRates[s['cardBrand']][n-1])/100;gross=cent(price/(1-rate));fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                terms=f"{s['cardBrand']} • {n}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/n):.2f})."
            else:raise HTTPException(409,'Forma de pagamento inválida.')
            patch={'price':float(price),'cost':float(cost),'paymentTerms':terms}
            if s.get('customerPricing'):patch['customerTotal']=float(breakdown.get('cardGross',price))
            s.update(patch,fortlevReference=data.get('fortlevReference') or s.get('fortlevReference',''),discountPct=float(pct),discount=float(base-price),labor=float(labor),expenses=float(infra+engineering+logistics+tax_value+commission_value),marginPct=rules.marginPct,costBreakdown=breakdown)
            record=json.loads(p.body);record.update(patch);p.body=json.dumps(record,ensure_ascii=False);p.updated=utc();d.get(Snapshot,p.id).body=json.dumps(s,ensure_ascii=False)
            revoke_links(d,u.org_id,p.id)
            data['priceAfter']=float(price)
        x.state='approved' if b.approve else 'rejected';data.update(decidedBy=u.id,decidedByName=u.name,decidedAt=utc().isoformat()+'Z',decisionReason=b.reason.strip())
        x.body=json.dumps(data,ensure_ascii=False);audit(d,u,u.org_id,'discount.decision',{'id':x.id,'status':x.state});d.commit();return discount_json(x)
    @app.post('/api/v17/price-preview')
    def price_preview(b:PricePreview,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if b.discountPct and not g['sv351_can_cost'](u):raise HTTPException(403,'Desconto depende de aprovação.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),b.services);service_only=not b.items and bool(services)
        if not b.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        total=Decimal(0);quantities={};panels=0
        for i in b.items:quantities[i.equipmentId]=quantities.get(i.equipmentId,0)+i.quantity
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):item=g['fortlev_quote_item'](d,u.org_id,rid)
            elif rid.startswith('xls-'):item=g['sv272_excel_item'](d,u.org_id,rid)
            else:item=serial(get(d,u.org_id,'equipment',rid))
            if not g['sv_catalog_allowed'](d,u.org_id,item):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            if q>10000 or q>float(item.get('stock') or 0) or item.get('price') is None:raise HTTPException(422,'Material ou preço indisponível.')
            total+=cent(item['price'])*q
            kind=str(item.get('kind','')).lower()
            if rid.startswith('ftk-'):panels+=int(item.get('panels') or 0)*q
            elif any(k in kind for k in ('módulo','modulo','painel')):panels+=q
        rules=g['v236_quote_rules'](d,u.org_id)
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        base,price,cost,*_=commercial_cash_totals(total,panels,b.roofType,rules,g['v23_prefs'](d,u.org_id).commissionPct,service_total,service_only,b.discountPct)
        result={'price':float(commercial_customer_price(price,total,rules,b.pricingMode,b.cardBrand,b.cardMonths))}
        return result
    @app.get('/api/v17/quotes/{rid}')
    def quote(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid);from commercial_finance import financing_offer
        if s.get('externalService'):return g['sv351_public_record']('proposals',{**s,'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'locked':False},u)
        finance_total,finance_surcharge=financing_offer(s,g['v236_quote_rules'](d,u.org_id))
        accepted=d.scalar(select(Link).where(Link.org_id==u.org_id,Link.quote_id==rid,Link.used==1).order_by(Link.expires.desc()).limit(1));return g['sv351_public_record']('proposals',{**s,'financeOfferTotal':float(finance_total),'financeServiceSurcharge':float(finance_surcharge),'clientName':json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name',''),'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'acceptance':json.loads(accepted.accepted) if accepted and accepted.accepted else None,'status':('Vendida' if is_sold(d,p) else json.loads(p.body).get('status')),'locked':locked(d,p),'items':[{k:v for k,v in i.items() if k!='photo'} for i in s['items']]},u)
    @app.post('/api/v17/quotes/{rid}/financing',status_code=201)
    def request_financing(rid:str,b:ProposalCredit,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if not g['route_module_allowed'](getattr(u,'_sv_modules',None),'financings'):raise HTTPException(403,'Módulo financeiro não habilitado.')
        p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera financiamento.')
        data={'name':'Financiamento — '+json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name','Cliente'),'proposalId':rid,'leadId':s['leadId'],'status':'Pendente',**b.model_dump()}
        g['sv_cf_prepare_financing'](d,u,data)
        row=Record(org_id=u.org_id,kind='financings',body=json.dumps(data,ensure_ascii=False));d.add(row);d.flush()
        audit(d,u,u.org_id,'financing.request',{'id':row.id,'proposalId':rid});d.commit()
        return {'id':row.id,'status':'Pendente'}
    @app.post('/api/v17/quotes/{rid}/handoff')
    def handoff(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera encaminhamento.')
        prev=d.get(Handoff,rid)
        if prev:return json.loads(prev.body)
        if json.loads(p.body).get('status')!='Aprovada':raise HTTPException(409,'Aprove a proposta antes de encaminhar.')
        pdf_bytes(d,p,True)
        lead=serial(get(d,u.org_id,'leads',s['leadId']));claim=Handoff(id=rid,org_id=u.org_id,body='{}');d.add(claim)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Encaminhamento concorrente; atualize.') from None
        result={};name=lead['name'];lid=s['leadId']
        from commercial_finance import financing_parts
        funding=financing_parts(s,None)
        if s.get('deferredFinance') and not g['sv_cf_active_financing'](d,u.org_id,rid):raise HTTPException(409,'Registre e aprove a análise de financiamento antes de registrar a venda.')
        # A pre-sale credit application linked to this exact proposal is reused.
        existing=g['sv_cf_active_financing'](d,u.org_id,rid)
        if existing and not funding:
            fx=json.loads(existing.body)
            if g['sv_cf_state'](d,u.org_id,'financings',fx)!='Aprovado':raise HTTPException(409,'Conclua ou cancele a análise de financiamento antes de registrar a venda.')
            funding={'saleAmount':s['price'],'entry':0,'amount':0,'bank':'','installments':None,'rate':None}
        if existing:
            fx=json.loads(existing.body)
            if fx.get('transactionId') or g['sv_cf_state'](d,u.org_id,'financings',fx)=='Liberado':raise HTTPException(409,'Crédito já vinculado ou recebido. Revise o histórico financeiro.')
            principal=cent(fx.get('amount') or 0);sale=cent(fx.get('saleAmount') or s['price'])
            if not 0<principal<=sale:raise HTTPException(422,'Valor do crédito fora do valor da venda.')
            funding.update(saleAmount=float(sale),amount=float(principal),entry=float(sale-principal),bank=fx.get('bank') or funding['bank'],installments=fx.get('installments') or funding['installments'],rate=fx.get('rate') if fx.get('rate') is not None else funding['rate'])
        sale_value=funding['saleAmount'] if funding else s['price']
        for kind,data in [('contracts',{'name':'Contrato — '+name,'proposalId':rid,'value':sale_value if funding else s.get('customerTotal',sale_value),'status':'Rascunho','terms':(s['paymentTerms'] if not funding or sale_value==s['price'] else f"Financiamento: R$ {sale_value:.2f}; entrada R$ {funding['entry']:.2f}; crédito R$ {funding['amount']:.2f}.")}),('installations',{'name':'Instalação — '+name,'kwp':s['kwp'],'status':'Pendente','progress':0,'address':lead.get('address',''),'proposalId':rid}),('engineering',{'name':'Projeto — '+name,'status':'Pendente','proposalId':rid}),('transactions',{'name':'Recebimento previsto — '+name,'type':'Entrada','amount':s['price'],'status':'Previsto','paid':False,'category':'Proposta aprovada','proposalId':rid}),('tasks',{'title':'Validar contrato e cronograma — '+name,'status':'Pendente'})]:
            if kind=='transactions' and funding:continue
            if s.get('proposalType')=='services' and kind in ('installations','engineering'):continue
            r=Record(org_id=u.org_id,kind=kind,body=json.dumps({'leadId':lid,**data},ensure_ascii=False));d.add(r);d.flush();result[kind]=r.id
        if funding:
            fin={'name':'Financiamento — '+name,'leadId':lid,'proposalId':rid,**funding,'status':'Aprovado' if lead.get('pipelinePhase')=='finance-approved' else 'Pendente'}
            if existing:
                fin={**json.loads(existing.body),**funding}
                fr=existing
            else:
                fr=Record(org_id=u.org_id,kind='financings',body=json.dumps(fin,ensure_ascii=False));d.add(fr);d.flush()
            tx={'name':'Crédito bancário — '+name,'type':'Entrada','amount':funding['amount'],'status':'Previsto','paid':False,'category':'Venda solar','method':'Financiamento','leadId':lid,'proposalId':rid,'financingId':fr.id,'bankAccount':funding['bank']}
            if fin.get('due'):tx['due']=fin['due']
            tr=Record(org_id=u.org_id,kind='transactions',body=json.dumps(tx,ensure_ascii=False));d.add(tr);d.flush();fin['transactionId']=tr.id;fr.body=json.dumps(fin,ensure_ascii=False)
            result.update(financings=fr.id,transactions=tr.id)
            if funding['entry']:
                entry={'name':'Entrada do cliente — '+name,'type':'Entrada','amount':funding['entry'],'status':'Previsto','paid':False,'category':'Venda solar','leadId':lid,'proposalId':rid}
                er=Record(org_id=u.org_id,kind='transactions',body=json.dumps(entry,ensure_ascii=False));d.add(er);d.flush();result['entryTransaction']=er.id
        pct=g['v23_prefs'](d,u.org_id).commissionPct if 'v23_prefs' in g else 0
        seller=lead.get('owner','');staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].id==s['sellerUserId'])) if s.get('sellerUserId') else d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==seller).limit(1)) if seller else None
        commission_amount=s.get('costBreakdown',{}).get('commission',float(cent(Decimal(str(s['price']))*Decimal(str(pct))/100)))
        if staff:
            rule=g['sv_cf_rule_for'](d,u.org_id,staff.name) or {}
            mode=rule.get('mode','default');value=rule.get('value',0)
            if mode=='fixed':commission_amount=float(cent(value))
            elif mode=='percent':commission_amount=float(cent(Decimal(str(s['price']))*Decimal(str(value))/100))
            if commission_amount:
                comm=Record(org_id=u.org_id,kind='commissions',body=json.dumps({'name':'Comissão — '+name,'leadId':lid,'proposalId':rid,'sellerId':staff.name,'amount':commission_amount,'saleAmount':sale_value,'commissionMode':mode,'commissionValue':value if mode!='default' else round(100*commission_amount/s['price'],4),'releaseAfterReceipt':rule.get('releaseAfterReceipt',False),'status':'Pendente'},ensure_ascii=False));d.add(comm);d.flush();result['commissions']=comm.id
        g['sv26_admin_init'](d,u.org_id,result['contracts'],lid)
        claim.body=json.dumps(result);audit(d,u,u.org_id,'quote.handoff',{'id':rid,'records':result});d.commit();return result
    @app.post('/api/v23/proposals/{rid}/sold')
    def sold(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid);ensure_no_pending_discount(d,p);x=json.loads(p.body);a=activity(d,p)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera venda no funil.')
        if is_sold(d,p):
            prev=d.get(Handoff,rid)
            if prev:return json.loads(prev.body)
            raise HTTPException(409,'Venda já registrada.')
        if x.get('status')!='Aprovada' and a.expires<=utc():raise HTTPException(409,'Renove a proposta antes de registrar venda.')
        if x.get('status') not in {'Rascunho','Enviada','Pendente','Em negociação','Aprovada'}:raise HTTPException(409,'Proposta indisponível.')
        pdf_bytes(d,p,True);x['status']='Aprovada';p.body=json.dumps(x,ensure_ascii=False);p.updated=utc();lead=get(d,u.org_id,'leads',s['leadId']);ld=json.loads(lead.body);ld['stage']='Fechado';ld['leadBoard']='converted';ld['value']=s['price'];lead.body=json.dumps(ld,ensure_ascii=False);lead.updated=utc();d.flush();result=handoff(rid,c);d.commit();return result
    @app.post('/api/v17/quotes/{rid}/share')
    def share(rid:str,body:ShareDocument|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Use o link direto da proposta avulsa.')
        ensure_no_pending_discount(d,p)
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para compartilhamento.')
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de compartilhar.')
        # Render before revoking an existing link: a bad mapping must not invalidate it.
        template=g['sv_default_template'](d,u.org_id) if not (body and body.templateId) else None
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,rid,body) if body and body.templateId else g['sv_render_company_template'](d,template,p,body.custom if body else {}) if template else pdf_bytes(d,p,True,auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF gerado acima de 16 MB. Reduza o tamanho do modelo.')
        a.shared=utc();data=json.loads(p.body);data['status']='Enviada';p.body=json.dumps(data,ensure_ascii=False)
        revoke_links(d,u.org_id,rid);token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=rid,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=rid,content=raw))
        audit(d,u,u.org_id,'quote.share',{'id':rid,'templateId':body.templateId if body else None});d.commit();return {'path':'/proposta#'+token}
    @app.delete('/api/v17/quotes/{rid}/share')
    def revoke(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});safe_quote(d,u,rid);revoke_links(d,u.org_id,rid);d.commit();return {'ok':True}
    def access(d,req):
        t=req.headers.get('x-quote-token','');l=d.get(Link,hashlib.sha256(t.encode()).hexdigest()) if 32<=len(t)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(401,'Link inválido ou expirado.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        if not s:raise HTTPException(404,'Proposta indisponível.')
        return l,p,s
    @app.get('/api/v17/public/quote')
    def public(req:Request,d=Depends(db)):
        l,p,s=access(d,req);org=d.get(g['Org'],l.org_id)
        return {'company':org.name,'price':s.get('customerTotal',s['price']),'kwp':s['kwp'],'paymentTerms':s['paymentTerms'],'notes':s['notes'],'items':[{k:i[k] for k in ('name','quantity','brand','model')} for i in s['items']],'accepted':bool(l.used),'expires':l.expires.isoformat()+'Z','status':json.loads(p.body).get('status')}
    @app.post('/api/v23/public/quote/activity')
    def public_activity(req:Request,first:bool=False,d=Depends(db)):
        l,p,s=access(d,req);a=activity(d,p);now=utc()
        if first or not a.last_view:
            if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
            a.last_view=now
        if first or not a.last_active or (now-a.last_active).total_seconds()>=10:a.last_active=now
        d.commit();return {'ok':True}
    @app.get('/api/v17/public/quote/pdf')
    def public_pdf(req:Request,d=Depends(db)):
        l,p,s=access(d,req);stored=d.get(SharedPDF,l.digest)
        raw=stored.content if stored and stored.org_id==l.org_id and stored.quote_id==p.id else pdf_bytes(d,p,True)
        d.commit()
        return Response(raw,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta.pdf"','X-Content-Type-Options':'nosniff'})
    @app.post('/api/v17/public/quote/accept')
    def accept_disabled(req:Request,d=Depends(db)):
        access(d,req)
        raise HTTPException(410,'O link é somente para visualização. A aprovação é registrada pela integradora.')
    @app.get('/proposta')
    def proposal_page():return FileResponse(g['ROOT']/'static'/'quote.html',headers={'Cache-Control':'no-store'})
    def work(d,u,rid):
        role(u,{'owner','admin','manager','technician'});r=get(d,u.org_id,'workorders',rid);x=serial(r)
        if u.role=='technician' and x.get('technician') not in (u.id,u.name,u.email):raise HTTPException(404,'OS não atribuída.')
        return r
    @app.get('/api/v17/work/{rid}/photos')
    def work_list(rid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);return [{'id':p.id,'created':p.created.isoformat()+'Z'} for p in d.scalars(select(WorkPhoto).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))]
    @app.post('/api/v17/work/{rid}/photos')
    async def work_upload(rid:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;work(d,u,rid)
        if len(list(d.scalars(select(WorkPhoto.id).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))))>=20:raise HTTPException(422,'Limite de 20 fotos por OS.')
        p=WorkPhoto(org_id=u.org_id,order_id=rid,data=base64.b64encode(safe_image(await file.read(5*1024*1024+1))).decode());d.add(p);d.flush();audit(d,u,u.org_id,'work.photo',{'id':rid});d.commit();return {'id':p.id}
    @app.get('/api/v17/work/{rid}/photos/{pid}')
    def work_download(rid:str,pid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);p=d.get(WorkPhoto,pid)
        if not p or p.org_id!=u.org_id or p.order_id!=rid:raise HTTPException(404,'Foto indisponível.')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
)
    price:float=Field(gt=0,le=1e9)
    paymentTerms:str=Field(default='',max_length=500)
    reviewed:bool=False

class Quote(BaseModel):
    requestId:str|None=Field(default=None,min_length=16,max_length=100)
    revisesId:str|None=Field(default=None,min_length=1,max_length=80)
    leadId:str|None=Field(default=None,min_length=1,max_length=80)
    quickClient:QuickClient|None=None
    standalone:bool=False
    financePending:bool=False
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
    def external_pdf_link(d,u,p):
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de gerar um link.')
        raw=pdf_bytes(d,p,True,auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF acima de 16 MB.')
        token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=p.id,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=p.id,content=raw))
        a.shared=utc()
        return '/proposta-servico/'+token+'.pdf'

    @app.post('/api/v17/service-proposals',status_code=201)
    def create_external_service(body:ExternalServiceQuote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});g['write_kind']('proposals',u)
        name=' '.join(body.name.split())
        if not name:raise HTTPException(422,'Informe o nome do destinatário.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),body.services)
        total=sum((cent(s['total']) for s in services),Decimal(0))
        if total<=0 or total>Decimal('1000000000'):raise HTTPException(422,'Valor total inválido.')
        company=' '.join(body.company.split())
        p={'externalService':True,'proposalType':'services','recipientName':name,'recipientCompany':company,'clientName':name+(' — '+company if company else ''),'sellerName':u.name,'sellerUserId':u.id,'leadId':None,'kwp':0,'panels':0,'consumption':0,'price':float(total),'serviceTotal':float(total),'serviceCostPending':True,'status':'Rascunho','paymentTerms':body.paymentTerms.strip(),'notes':body.notes.strip()}
        row=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(row);d.flush();init_validity(d,row)
        snap={**p,'id':row.id,'items':[],'services':services,'equipmentTotal':0,'quotedAt':utc().isoformat()+'Z'}
        d.add(Snapshot(id=row.id,org_id=u.org_id,body=json.dumps(snap,ensure_ascii=False)));d.flush()
        path=external_pdf_link(d,u,row)
        audit(d,u,u.org_id,'quote.external_service',{'id':row.id});d.commit()
        return {'id':row.id,'path':path,'price':float(total)}

    @app.post('/api/v17/service-proposals/{rid}/link')
    def external_service_link(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if not s.get('externalService'):raise HTTPException(404,'Proposta avulsa não encontrada.')
        path=external_pdf_link(d,u,p);d.commit();return {'path':path}

    @app.get('/proposta-servico/{token}.pdf')
    def external_service_pdf(token:str,d=Depends(db)):
        l=d.get(Link,hashlib.sha256(token.encode()).hexdigest()) if 32<=len(token)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(404,'Link inválido ou vencido.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        stored=d.get(SharedPDF,l.digest)
        if not s or not s.get('externalService') or not stored or stored.org_id!=l.org_id or stored.quote_id!=p.id:raise HTTPException(404,'Documento indisponível.')
        a=activity(d,p);now=utc()
        if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
        a.last_view=now;a.last_active=now;d.commit()
        return Response(stored.content,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta-servicos.pdf"','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})

    @app.post('/api/v17/quotes',status_code=201)
    def create(body:Quote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        from proposal_policy import allowed_brand,estimate_area,estimate_generation,short_equipment
        policy=g['sv_proposal_policy'](d,u.org_id)
        body.sellerName=u.name
        services=service_lines(policy,body.services);service_only=not body.items and bool(services)
        if not body.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        if not service_only and body.kwp<=0:raise HTTPException(422,'Informe a potência do sistema.')
        if services and body.commercialVersion!=2:raise HTTPException(422,'Use o construtor comercial atual para serviços.')
        if service_only:body.kwp=body.consumption=0;body.installationArea=None
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        if u.role in {'seller','manager'} and (body.discountPct>0 or body.commercialVersion!=2):raise HTTPException(403,'Desconto exige solicitação e aprovação do supervisor.')
        if bool(body.leadId)==bool(body.quickClient):raise HTTPException(422,'Selecione um lead existente ou informe nome e telefone do novo cliente.')
        if body.quickClient:
            if body.revisesId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
            name=' '.join(body.quickClient.name.split());phone=body.quickClient.phone.strip()
            if not name or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe o nome do cliente e telefone válido com DDD.')
        claim=None
        if body.requestId:
            key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
            excluded={'requestId'} if body.revisesId else {'requestId','revisesId'}
            if not body.quickClient:excluded.add('quickClient')
            if not body.fortlevSurface:excluded.add('fortlevSurface')
            if not body.services:excluded.add('services')
            if not body.pricingMode:excluded|={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType'}
            fingerprint=hashlib.sha256(json.dumps(body.model_dump(exclude=excluded),sort_keys=True).encode()).hexdigest()
            def existing_response(row):
                if row.fingerprint!=fingerprint:raise HTTPException(409,'A solicitação já foi utilizada com outros dados.')
                return g['sv351_public_record']('proposals',serial(get(d,u.org_id,'proposals',row.quote_id)),u)
            previous=d.get(QuoteRequest,key)
            if previous:return existing_response(previous)
            claim=QuoteRequest(id=key,fingerprint=fingerprint,quote_id='');d.add(claim)
            try:d.flush()
            except IntegrityError:
                d.rollback();previous=d.get(QuoteRequest,key)
                if previous:return existing_response(previous)
                raise HTTPException(409,'Solicitação em processamento. Tente novamente.') from None
        if body.leadId:get(d,u.org_id,'leads',body.leadId)
        if body.revisesId:
            previous,old=safe_quote(d,u,body.revisesId);ensure_editable(d,previous)
            if old['leadId']!=body.leadId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
        quantities={}
        for it in body.items:quantities[it.equipmentId]=quantities.get(it.equipmentId,0)+it.quantity
        total=Decimal(0);items=[];panels=0;models=[];inverters=[];fortlev_power=None;fortlev_reference='';selected_components=[]
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):
                if q!=1 or fortlev_power is not None:raise HTTPException(422,'Selecione apenas um kit Fortlev por proposta.')
                x=g['fortlev_quote_item'](d,u.org_id,rid)
                if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'O kit contém marca não autorizada pela empresa.')
                selected=x['selection'];fortlev_reference=str(x.get('fortlevReference') or '');selected_components.extend(x['components'])
                groups=__import__('fortlev_catalog').ROOF_GROUPS
                if selected.get('surface') in groups and body.roofType!=groups[selected['surface']][1]:raise HTTPException(422,'Tipo de telhado alterado. Gere novamente o kit Fortlev.')
                phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}.get(body.phases.split(' ')[0])
                voltage=body.phases.split(' ')[-2].split('/')[-1] if ' V' in body.phases else ''
                if selected['phase']!=phase or selected['voltage']!=voltage or selected['system']!=body.systemType or selected['city']!=body.deliveryCity.strip() or (selected.get('surface') or '')!=(body.fortlevSurface or '') or not __import__('fortlev_catalog').matches_sizing(selected,body.sizingMode,body.kwp,body.consumption):
                    raise HTTPException(422,'Dimensionamento alterado. Gere novamente o kit Fortlev.')
                if __import__('fortlev_catalog').kit_dc_screen(x,policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal do inversor ou o limite fotovoltaico do fabricante.')
                if not __import__('fortlev_catalog').kit_electrical_compatible(x,phase,voltage,policy.maxOverloadPct):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
                fortlev_power=x['power']/1000;total+=cent(x['price']);panels+=x['panels'];models.extend(short_equipment(z) for z in x['components'] if z['kind']=='Módulo');inverters.extend(short_equipment(z) for z in x['components'] if z['kind']=='Inversor')
                items.append({'equipmentId':rid,'name':x['name']+' • '+x['module']+' • '+x['inverter'],'quantity':1,'unitPrice':x['price'],'supplier':'Fortlev Solar','photo':None,'brand':'','model':'','power':x['power'],'kind':x['kind'],'kitComponents':[{**c,'shortName':short_equipment(c)} for c in x['components']],'fortlevSelection':selected,'fortlevResolvedSurface':x.get('resolvedSurface'),'fortlevSurfaceName':x.get('surfaceName'),'fortlevRoofGroup':x.get('roofGroup')})
                continue
            imported=rid.startswith('xls-')
            x=g['sv272_excel_item'](d,u.org_id,rid) if imported else serial(get(d,u.org_id,'equipment',rid))
            if not allowed_brand(x,policy.excludedBrands):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            try:
                price=cent(x['price']);stock=Decimal(str(x['stock']))
                if not price.is_finite() or not stock.is_finite() or price<0 or stock<q or q>10000:raise ValueError()
            except (ValueError,TypeError,KeyError,ArithmeticError):raise HTTPException(422,'Preço ou estoque insuficiente/indisponível: '+str(x.get('name','Equipamento'))[:100]) from None
            total+=price*q;p=None if imported else photo(d,u.org_id,rid);supplier='Planilha de fornecedor' if imported else 'Catálogo próprio'
            if x.get('supplierId'):
                supplier=json.loads(get(d,u.org_id,'suppliers',x['supplierId']).body).get('name',supplier)
            selected_components.append({**x,'quantity':q})
            item={'equipmentId':rid,'name':x.get('name',''),'shortName':short_equipment(x),'quantity':q,'unitPrice':float(price),'supplier':supplier,'photo':p.data if p else None,'brand':x.get('brand',''),'model':x.get('model',''),'power':x.get('power'),'kind':x.get('kind','')};items.append(item)
            kind=str(x.get('kind','')).lower()
            if 'módulo' in kind or 'modulo' in kind or 'painel' in kind:panels+=q;models.append(short_equipment(x))
            if 'inversor' in kind:inverters.append(short_equipment(x))
        from fortlev_catalog import high_power_module
        from proposal_policy import brand_category
        if any(high_power_module(x) for x in selected_components):
            inv=[x for x in selected_components if brand_category(x) in ('inverter','micro')]
            if not (body.phases.startswith('Trifásico') or (inv and all(brand_category(x)=='micro' for x in inv))):raise HTTPException(422,'Módulos de 700 Wp ou mais exigem inversor trifásico ou microinversor compatível.')
        from fortlev_catalog import kit_dc_screen
        if kit_dc_screen({'components':selected_components},policy.maxOverloadPct)=='exceeds':raise HTTPException(422,'Potência dos módulos excede o overload máximo configurado sobre a potência nominal dos inversores ou o limite fotovoltaico do fabricante.')
        if fortlev_power is not None:
            body.fortlevReference=fortlev_reference or body.fortlevReference.strip()
            if (body.discountPct or body.discount or body.extraDiscount) and not body.fortlevReference:raise HTTPException(422,'Informe a referência do kit Fortlev para aplicar desconto.')
        else:body.fortlevReference=''
        breakdown={}
        if body.commercialVersion==2:
            if (not service_only and (not body.phases or not body.roofType)) or not body.pricingMode:raise HTTPException(422,'Complete dimensionamento e pagamento.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            if body.discountPct>rules.maxDiscountPct and u.role not in {'owner','admin'}:raise HTTPException(403,'Desconto acima do teto da direção.')
            D=lambda x:Decimal(str(x))
            base,price,cost,infra,engineering,logistics,labor,tax_value,commission_value=commercial_cash_totals(total,panels,body.roofType,rules,commission,service_total,service_only,body.discountPct)
            body.labor=float(labor)
            if price<=0:raise HTTPException(422,'Preço final inválido.')
            body.expenses=float(infra+engineering+logistics+tax_value+commission_value);body.marginPct=rules.marginPct;body.discount=float(base-price)
            watts=sum(D(i.get('power') or 0)*i['quantity'] for i in items if 'modulo' in str(i['kind']).lower() or 'módulo' in str(i['kind']).lower() or 'painel' in str(i['kind']).lower())
            if fortlev_power is not None:body.kwp=fortlev_power+float(watts/1000)
            elif watts>0:body.kwp=float(watts/1000)
            if not service_only and body.sizingMode=='kwh' and ((fortlev_power or 0)+float(watts/1000))*80/.62+1e-8<body.consumption:
                raise HTTPException(422,'Geração estimada abaixo do consumo solicitado. Selecione mais placas ou um kit maior.')
            if panels:body.installationArea=estimate_area(panels)
            if body.sizingMode=='kwp':body.consumption=estimate_generation(body.kwp)
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            if body.pricingMode=='cash':body.paymentTerms=f'À vista: R$ {price:.2f} (desconto {body.discountPct:g}%).'
            elif body.pricingMode=='finance' and body.deferredFinance:
                price=commercial_customer_price(price,total,rules,'finance')
                body.bank='';body.entry=0;body.bankRate=0
                breakdown['netProfit']=float(price-cost)
                body.paymentTerms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif body.pricingMode=='finance':
                if not body.bank.strip() or body.bankMonths not in (12,24,36,48,60,72,84) or body.entry>=float(price):raise HTTPException(422,'Confira banco, entrada e prazo.')
                principal=float(price)-body.entry;rate=body.bankRate/100;n=body.bankMonths
                part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'{body.bank} • Entrada R$ {body.entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {body.bankRate:g}% a.m. • total R$ {cent(body.entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação.'
            elif body.pricingMode=='card':
                rate=D(rules.cardRates[body.cardBrand][body.cardMonths-1])/100
                body.passCardFee=True
                gross=cent(price/(1-rate))
                fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                body.paymentTerms=f'{body.cardBrand} • {body.cardMonths}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/body.cardMonths):.2f}).'
            else:raise HTTPException(422,'Forma de pagamento inválida.')
        else:
            if u.role=='seller':raise HTTPException(403,'Atualize a página para usar o novo construtor comercial.')
            if body.pricingMode:
                if not body.phases or not body.roofType:raise HTTPException(422,'Informe fases e estrutura.')
                rules=g['v236_quote_rules'](d,u.org_id)
                body.labor=rules.labor;body.expenses=rules.expenses;body.marginPct=rules.marginPct
                base=cent((total+cent(body.labor)+cent(body.expenses))/(1-Decimal(str(body.marginPct))/100))
                body.discount=float(cent(base*Decimal(str(rules.cashDiscount))/100 if body.pricingMode=='cash' else 0)+cent(body.extraDiscount))
            cost=total+cent(body.labor)+cent(body.expenses);price=cent(cost/(1-Decimal(str(body.marginPct))/100)-cent(body.discount))
            if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
            if body.pricingMode=='cash':body.paymentTerms='À vista • desconto padrão de '+str(rules.cashDiscount)+'%'
            if body.pricingMode=='finance':
                entry=cent(price*Decimal(str(rules.financeEntry))/100);principal=float(price-entry);rate=rules.financeRate/100;n=rules.financeMonths
                installment=principal/n if rate==0 else principal*rate/(1-(1+rate)**(-n))
                body.paymentTerms=f'Entrada R$ {entry:.2f} + {n}x de R$ {cent(installment):.2f} (estimativa Price, juros {rules.financeRate}% a.m.; sem CET, IOF e tarifas). {rules.financeTerms}'
        if price<=0 or price>Decimal('1000000000'):raise HTTPException(422,'Preço final inválido.')
        if body.quickClient:
            # Create only after quote validation, in the same transaction as the proposal.
            data={'name':name,'phone':phone,'owner':u.name,'ownerUserId':u.id,'stage':'Novo lead','pipelinePhase':'initial'}
            lead=Record(org_id=u.org_id,kind='leads',body=json.dumps(data,ensure_ascii=False));d.add(lead);d.flush();body.leadId=lead.id
            audit(d,u,u.org_id,'leads.create_from_quote',{'id':lead.id})
        p={'sellerName':body.sellerName.strip(),'sellerUserId':u.id,'moduleWarranty':body.moduleWarranty.strip(),'inverterWarranty':body.inverterWarranty.strip(),'installationArea':body.installationArea,'leadId':body.leadId,'kwp':body.kwp,'consumption':body.consumption,'tariff':body.tariff,'hsp':body.hsp,'losses':body.losses,'price':float(price),'cost':float(cost),'status':'Rascunho','panels':panels,'moduleModel':', '.join(models)[:300],'inverter':', '.join(inverters)[:300],'paymentTerms':body.paymentTerms,'notes':body.notes}
        if body.commercialVersion==2:
            p['estimatedGeneration']=estimate_generation(body.kwp)
            if body.customerPricing:p['customerTotal']=float(breakdown.get('cardGross',price))
            if body.deferredFinance and body.pricingMode=='finance':p['deferredFinance']=True
        if services:p.update(proposalType='services' if service_only else 'combined',serviceTotal=float(service_total),serviceCostPending=True)
        r=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();init_validity(d,r)
        s={**p,'id':r.id,'items':items,'services':services,'equipmentTotal':float(total),'labor':body.labor,'expenses':body.expenses,'marginPct':body.marginPct,'discount':body.discount,'quotedAt':utc().isoformat()+'Z','revisesId':body.revisesId,'costBreakdown':breakdown,**body.model_dump(include={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType','commercialVersion','discountPct','bank','entry','bankRate','bankMonths','cardBrand','cardMonths','passCardFee','deferredFinance','customerPricing','criticalKwhDay','autonomyDays','batteryDod','batteryEfficiency','fortlevSurface','fortlevReference'})}
        d.add(Snapshot(id=r.id,org_id=u.org_id,body=json.dumps(s,ensure_ascii=False)))
        if claim:claim.quote_id=r.id
        audit(d,u,u.org_id,'quote.build',{'id':r.id});d.commit();return g['sv351_public_record']('proposals',{**p,'id':r.id},u)
    def discount_json(x):
        data=json.loads(x.body);data.pop('basePrice',None)
        return {'id':x.id,'proposalId':x.proposal_id,'sellerId':x.seller_id,'supervisorId':x.supervisor_id,'status':x.state,'created':x.created.isoformat()+'Z',**data}
    def ensure_no_pending_discount(d,p):
        if d.scalar(select(DiscountRequest.id).where(DiscountRequest.org_id==p.org_id,DiscountRequest.proposal_id==p.id,DiscountRequest.state=='pending').limit(1)):raise HTTPException(409,'Aguarde a análise do desconto antes de enviar ou fechar a proposta.')
    g['sv351_no_pending_discount']=ensure_no_pending_discount
    @app.post('/api/v17/quotes/{rid}/discount-request',status_code=201)
    def request_discount(rid:str,b:DiscountInput,c=Depends(ctx)):
        d,u,_=c;role(u,{'seller'});p=d.scalar(select(Record).where(Record.id==rid,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        p,s=safe_quote(d,u,rid);ensure_editable(d,p)
        if s.get('sellerUserId')!=u.id:raise HTTPException(403,'Solicite desconto na sua própria proposta.')
        supervisor=g['sv351_supervisor'](d,u.id,u.org_id);m=d.get(g['User'],supervisor) if supervisor else None
        if not m or m.org_id!=u.org_id or m.role!='manager' or m.active!='true':raise HTTPException(422,'Solicite ao administrador o vínculo com um supervisor ativo.')
        rules=g['v236_quote_rules'](d,u.org_id)
        if b.percent>rules.maxDiscountPct:raise HTTPException(422,'Desconto acima do limite comercial.')
        a=d.get(Activity,rid)
        if a and (a.delivered or a.shared):raise HTTPException(409,'Crie uma revisão antes de solicitar desconto em proposta enviada.')
        if s.get('commercialVersion')!=2 or not s.get('costBreakdown',{}).get('basePrice'):raise HTTPException(409,'Crie uma nova proposta no construtor atual.')
        reference=str(s.get('fortlevReference') or b.fortlevReference or '').strip()
        if any(i.get('supplier')=='Fortlev Solar' or str(i.get('equipmentId','')).startswith('ftk-') for i in s['items']) and not reference:raise HTTPException(422,'Informe a referência do kit Fortlev para solicitar desconto.')
        # Proposal is locked; invalidate any earlier pending request.
        for old in d.scalars(select(DiscountRequest).where(DiscountRequest.org_id==u.org_id,DiscountRequest.proposal_id==rid,DiscountRequest.state=='pending')):old.state='superseded'
        x=DiscountRequest(org_id=u.org_id,proposal_id=rid,seller_id=u.id,supervisor_id=supervisor,body=json.dumps({'fortlevReference':reference,'percent':b.percent,'reason':b.reason.strip(),'priceBefore':s['price'],'basePrice':s['costBreakdown']['basePrice'],'sellerName':u.name,'clientName':serial(get(d,u.org_id,'leads',s['leadId'])).get('name','Cliente')}))
        d.add(x);d.flush();audit(d,u,u.org_id,'discount.request',{'id':x.id,'proposalId':rid});d.commit();return discount_json(x)
    @app.get('/api/v17/discount-requests')
    def discounts(c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        stmt=select(DiscountRequest).where(DiscountRequest.org_id==u.org_id)
        if u.role=='seller':stmt=stmt.where(DiscountRequest.seller_id==u.id)
        elif u.role=='manager':stmt=stmt.where(DiscountRequest.supervisor_id==u.id,DiscountRequest.seller_id.in_(g['sv351_members'](d,u)))
        return [discount_json(x) for x in d.scalars(stmt.order_by(DiscountRequest.created.desc()).limit(500))]
    g['sv354_discount_notices']=discounts
    @app.post('/api/v17/discount-requests/{request_id}/decision')
    def decide_discount(request_id:str,b:DiscountDecision,c=Depends(ctx)):
        d,u,_=c;role(u,{'manager'})
        x=d.scalar(select(DiscountRequest).where(DiscountRequest.id==request_id,DiscountRequest.org_id==u.org_id))
        if not x or x.supervisor_id!=u.id or g['sv351_supervisor'](d,x.seller_id,u.org_id)!=u.id:raise HTTPException(404,'Solicitação não encontrada.')
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p=d.scalar(select(Record).where(Record.id==x.proposal_id,Record.org_id==u.org_id,Record.kind=='proposals').with_for_update())
        if not p:raise HTTPException(404,'Proposta não encontrada.')
        d.refresh(x,with_for_update=True)
        if x.state!='pending':raise HTTPException(409,'Solicitação já analisada.')
        p,s=safe_quote(d,u,x.proposal_id);ensure_editable(d,p)
        data=json.loads(x.body);a=d.get(Activity,p.id)
        if b.approve:
            if a and (a.shared or a.delivered):raise HTTPException(409,'Proposta já compartilhada. Solicite uma revisão.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            D=lambda v:Decimal(str(v))
            pct=D(data['percent']);total=D(s['equipmentTotal']);service_only=s.get('proposalType')=='services';service_total=cent(s.get('serviceTotal',0));infra=cent(total*D(rules.infraPct)/100);engineering=cent(0 if service_only else rules.engineeringCost);logistics=cent(0 if service_only else rules.logisticsCost);labor=cent(0) if service_only else labor_cost(rules,s.get('panels',0),s.get('roofType',''));direct=total+infra+engineering+logistics+labor
            tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
            if tax+com+margin>=1 or pct>D(rules.maxDiscountPct):raise HTTPException(409,'Regras comerciais alteradas. Crie uma nova proposta.')
            base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))+service_total
            if base!=cent(data['basePrice']) or cent(s['price'])!=cent(data['priceBefore']):raise HTTPException(409,'Preço alterado. Solicite novamente.')
            price=cent(base*(1-pct/100));tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax);commission_value=cent(price*com);cost=direct+tax_value+commission_value
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'logistics':float(logistics),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            mode=s.get('pricingMode')
            if mode=='cash':terms=f'À vista: R$ {price:.2f} (desconto {pct:g}%).'
            elif mode=='finance' and s.get('deferredFinance'):
                price=commercial_customer_price(price,total,rules,'finance');breakdown['netProfit']=float(price-cost)
                terms=f'Financiamento: R$ {price:.2f}. Sujeito à análise e aprovação da instituição financeira.'
            elif mode=='finance':
                entry=float(s['entry']);rate=float(s['bankRate'])/100;n=int(s['bankMonths'])
                if entry>=float(price):raise HTTPException(422,'Entrada maior que o preço com desconto.')
                principal=float(price)-entry;part=principal/n if not rate else principal*rate/(1-(1+rate)**(-n))
                terms=f"{s['bank']} • Entrada R$ {entry:.2f} + {n}x de R$ {cent(part):.2f} • taxa {s['bankRate']:g}% a.m. • total R$ {cent(entry+part*n):.2f}. Estimativa Price sem CET, IOF e tarifas, sujeita à aprovação."
            elif mode=='card':
                n=int(s['cardMonths']);rate=D(rules.cardRates[s['cardBrand']][n-1])/100;gross=cent(price/(1-rate));fee=cent(gross*rate);net=gross-fee
                breakdown.update(cardGross=float(gross),cardFee=float(fee),cardNet=float(net),netProfit=float(net-cost))
                terms=f"{s['cardBrand']} • {n}x • total R$ {gross:.2f} (parcela média R$ {cent(gross/n):.2f})."
            else:raise HTTPException(409,'Forma de pagamento inválida.')
            patch={'price':float(price),'cost':float(cost),'paymentTerms':terms}
            if s.get('customerPricing'):patch['customerTotal']=float(breakdown.get('cardGross',price))
            s.update(patch,fortlevReference=data.get('fortlevReference') or s.get('fortlevReference',''),discountPct=float(pct),discount=float(base-price),labor=float(labor),expenses=float(infra+engineering+logistics+tax_value+commission_value),marginPct=rules.marginPct,costBreakdown=breakdown)
            record=json.loads(p.body);record.update(patch);p.body=json.dumps(record,ensure_ascii=False);p.updated=utc();d.get(Snapshot,p.id).body=json.dumps(s,ensure_ascii=False)
            revoke_links(d,u.org_id,p.id)
            data['priceAfter']=float(price)
        x.state='approved' if b.approve else 'rejected';data.update(decidedBy=u.id,decidedByName=u.name,decidedAt=utc().isoformat()+'Z',decisionReason=b.reason.strip())
        x.body=json.dumps(data,ensure_ascii=False);audit(d,u,u.org_id,'discount.decision',{'id':x.id,'status':x.state});d.commit();return discount_json(x)
    @app.post('/api/v17/price-preview')
    def price_preview(b:PricePreview,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if b.discountPct and not g['sv351_can_cost'](u):raise HTTPException(403,'Desconto depende de aprovação.')
        services=service_lines(g['sv_proposal_policy'](d,u.org_id),b.services);service_only=not b.items and bool(services)
        if not b.items and not services:raise HTTPException(422,'Selecione equipamentos ou serviços.')
        total=Decimal(0);quantities={};panels=0
        for i in b.items:quantities[i.equipmentId]=quantities.get(i.equipmentId,0)+i.quantity
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):item=g['fortlev_quote_item'](d,u.org_id,rid)
            elif rid.startswith('xls-'):item=g['sv272_excel_item'](d,u.org_id,rid)
            else:item=serial(get(d,u.org_id,'equipment',rid))
            if not g['sv_catalog_allowed'](d,u.org_id,item):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
            if q>10000 or q>float(item.get('stock') or 0) or item.get('price') is None:raise HTTPException(422,'Material ou preço indisponível.')
            total+=cent(item['price'])*q
            kind=str(item.get('kind','')).lower()
            if rid.startswith('ftk-'):panels+=int(item.get('panels') or 0)*q
            elif any(k in kind for k in ('módulo','modulo','painel')):panels+=q
        rules=g['v236_quote_rules'](d,u.org_id)
        service_total=sum((cent(x['total']) for x in services),Decimal(0))
        base,price,cost,*_=commercial_cash_totals(total,panels,b.roofType,rules,g['v23_prefs'](d,u.org_id).commissionPct,service_total,service_only,b.discountPct)
        result={'price':float(commercial_customer_price(price,total,rules,b.pricingMode,b.cardBrand,b.cardMonths))}
        return result
    @app.get('/api/v17/quotes/{rid}')
    def quote(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid);from commercial_finance import financing_offer
        if s.get('externalService'):return g['sv351_public_record']('proposals',{**s,'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'locked':False},u)
        finance_total,finance_surcharge=financing_offer(s,g['v236_quote_rules'](d,u.org_id))
        accepted=d.scalar(select(Link).where(Link.org_id==u.org_id,Link.quote_id==rid,Link.used==1).order_by(Link.expires.desc()).limit(1));return g['sv351_public_record']('proposals',{**s,'financeOfferTotal':float(finance_total),'financeServiceSurcharge':float(finance_surcharge),'clientName':json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name',''),'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'acceptance':json.loads(accepted.accepted) if accepted and accepted.accepted else None,'status':('Vendida' if is_sold(d,p) else json.loads(p.body).get('status')),'locked':locked(d,p),'items':[{k:v for k,v in i.items() if k!='photo'} for i in s['items']]},u)
    @app.post('/api/v17/quotes/{rid}/financing',status_code=201)
    def request_financing(rid:str,b:ProposalCredit,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if not g['route_module_allowed'](getattr(u,'_sv_modules',None),'financings'):raise HTTPException(403,'Módulo financeiro não habilitado.')
        p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera financiamento.')
        data={'name':'Financiamento — '+json.loads(get(d,u.org_id,'leads',s['leadId']).body).get('name','Cliente'),'proposalId':rid,'leadId':s['leadId'],'status':'Pendente',**b.model_dump()}
        g['sv_cf_prepare_financing'](d,u,data)
        row=Record(org_id=u.org_id,kind='financings',body=json.dumps(data,ensure_ascii=False));d.add(row);d.flush()
        audit(d,u,u.org_id,'financing.request',{'id':row.id,'proposalId':rid});d.commit()
        return {'id':row.id,'status':'Pendente'}
    @app.post('/api/v17/quotes/{rid}/handoff')
    def handoff(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera encaminhamento.')
        prev=d.get(Handoff,rid)
        if prev:return json.loads(prev.body)
        if json.loads(p.body).get('status')!='Aprovada':raise HTTPException(409,'Aprove a proposta antes de encaminhar.')
        pdf_bytes(d,p,True)
        lead=serial(get(d,u.org_id,'leads',s['leadId']));claim=Handoff(id=rid,org_id=u.org_id,body='{}');d.add(claim)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Encaminhamento concorrente; atualize.') from None
        result={};name=lead['name'];lid=s['leadId']
        from commercial_finance import financing_parts
        funding=financing_parts(s,None)
        if s.get('deferredFinance') and not g['sv_cf_active_financing'](d,u.org_id,rid):raise HTTPException(409,'Registre e aprove a análise de financiamento antes de registrar a venda.')
        # A pre-sale credit application linked to this exact proposal is reused.
        existing=g['sv_cf_active_financing'](d,u.org_id,rid)
        if existing and not funding:
            fx=json.loads(existing.body)
            if g['sv_cf_state'](d,u.org_id,'financings',fx)!='Aprovado':raise HTTPException(409,'Conclua ou cancele a análise de financiamento antes de registrar a venda.')
            funding={'saleAmount':s['price'],'entry':0,'amount':0,'bank':'','installments':None,'rate':None}
        if existing:
            fx=json.loads(existing.body)
            if fx.get('transactionId') or g['sv_cf_state'](d,u.org_id,'financings',fx)=='Liberado':raise HTTPException(409,'Crédito já vinculado ou recebido. Revise o histórico financeiro.')
            principal=cent(fx.get('amount') or 0);sale=cent(fx.get('saleAmount') or s['price'])
            if not 0<principal<=sale:raise HTTPException(422,'Valor do crédito fora do valor da venda.')
            funding.update(saleAmount=float(sale),amount=float(principal),entry=float(sale-principal),bank=fx.get('bank') or funding['bank'],installments=fx.get('installments') or funding['installments'],rate=fx.get('rate') if fx.get('rate') is not None else funding['rate'])
        sale_value=funding['saleAmount'] if funding else s['price']
        for kind,data in [('contracts',{'name':'Contrato — '+name,'proposalId':rid,'value':sale_value if funding else s.get('customerTotal',sale_value),'status':'Rascunho','terms':(s['paymentTerms'] if not funding or sale_value==s['price'] else f"Financiamento: R$ {sale_value:.2f}; entrada R$ {funding['entry']:.2f}; crédito R$ {funding['amount']:.2f}.")}),('installations',{'name':'Instalação — '+name,'kwp':s['kwp'],'status':'Pendente','progress':0,'address':lead.get('address',''),'proposalId':rid}),('engineering',{'name':'Projeto — '+name,'status':'Pendente','proposalId':rid}),('transactions',{'name':'Recebimento previsto — '+name,'type':'Entrada','amount':s['price'],'status':'Previsto','paid':False,'category':'Proposta aprovada','proposalId':rid}),('tasks',{'title':'Validar contrato e cronograma — '+name,'status':'Pendente'})]:
            if kind=='transactions' and funding:continue
            if s.get('proposalType')=='services' and kind in ('installations','engineering'):continue
            r=Record(org_id=u.org_id,kind=kind,body=json.dumps({'leadId':lid,**data},ensure_ascii=False));d.add(r);d.flush();result[kind]=r.id
        if funding:
            fin={'name':'Financiamento — '+name,'leadId':lid,'proposalId':rid,**funding,'status':'Aprovado' if lead.get('pipelinePhase')=='finance-approved' else 'Pendente'}
            if existing:
                fin={**json.loads(existing.body),**funding}
                fr=existing
            else:
                fr=Record(org_id=u.org_id,kind='financings',body=json.dumps(fin,ensure_ascii=False));d.add(fr);d.flush()
            tx={'name':'Crédito bancário — '+name,'type':'Entrada','amount':funding['amount'],'status':'Previsto','paid':False,'category':'Venda solar','method':'Financiamento','leadId':lid,'proposalId':rid,'financingId':fr.id,'bankAccount':funding['bank']}
            if fin.get('due'):tx['due']=fin['due']
            tr=Record(org_id=u.org_id,kind='transactions',body=json.dumps(tx,ensure_ascii=False));d.add(tr);d.flush();fin['transactionId']=tr.id;fr.body=json.dumps(fin,ensure_ascii=False)
            result.update(financings=fr.id,transactions=tr.id)
            if funding['entry']:
                entry={'name':'Entrada do cliente — '+name,'type':'Entrada','amount':funding['entry'],'status':'Previsto','paid':False,'category':'Venda solar','leadId':lid,'proposalId':rid}
                er=Record(org_id=u.org_id,kind='transactions',body=json.dumps(entry,ensure_ascii=False));d.add(er);d.flush();result['entryTransaction']=er.id
        pct=g['v23_prefs'](d,u.org_id).commissionPct if 'v23_prefs' in g else 0
        seller=lead.get('owner','');staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].id==s['sellerUserId'])) if s.get('sellerUserId') else d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==seller).limit(1)) if seller else None
        commission_amount=s.get('costBreakdown',{}).get('commission',float(cent(Decimal(str(s['price']))*Decimal(str(pct))/100)))
        if staff:
            rule=g['sv_cf_rule_for'](d,u.org_id,staff.name) or {}
            mode=rule.get('mode','default');value=rule.get('value',0)
            if mode=='fixed':commission_amount=float(cent(value))
            elif mode=='percent':commission_amount=float(cent(Decimal(str(s['price']))*Decimal(str(value))/100))
            if commission_amount:
                comm=Record(org_id=u.org_id,kind='commissions',body=json.dumps({'name':'Comissão — '+name,'leadId':lid,'proposalId':rid,'sellerId':staff.name,'amount':commission_amount,'saleAmount':sale_value,'commissionMode':mode,'commissionValue':value if mode!='default' else round(100*commission_amount/s['price'],4),'releaseAfterReceipt':rule.get('releaseAfterReceipt',False),'status':'Pendente'},ensure_ascii=False));d.add(comm);d.flush();result['commissions']=comm.id
        g['sv26_admin_init'](d,u.org_id,result['contracts'],lid)
        claim.body=json.dumps(result);audit(d,u,u.org_id,'quote.handoff',{'id':rid,'records':result});d.commit();return result
    @app.post('/api/v23/proposals/{rid}/sold')
    def sold(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid);ensure_no_pending_discount(d,p);x=json.loads(p.body);a=activity(d,p)
        if s.get('externalService'):raise HTTPException(409,'Proposta avulsa não gera venda no funil.')
        if is_sold(d,p):
            prev=d.get(Handoff,rid)
            if prev:return json.loads(prev.body)
            raise HTTPException(409,'Venda já registrada.')
        if x.get('status')!='Aprovada' and a.expires<=utc():raise HTTPException(409,'Renove a proposta antes de registrar venda.')
        if x.get('status') not in {'Rascunho','Enviada','Pendente','Em negociação','Aprovada'}:raise HTTPException(409,'Proposta indisponível.')
        pdf_bytes(d,p,True);x['status']='Aprovada';p.body=json.dumps(x,ensure_ascii=False);p.updated=utc();lead=get(d,u.org_id,'leads',s['leadId']);ld=json.loads(lead.body);ld['stage']='Fechado';ld['leadBoard']='converted';ld['value']=s['price'];lead.body=json.dumps(ld,ensure_ascii=False);lead.updated=utc();d.flush();result=handoff(rid,c);d.commit();return result
    @app.post('/api/v17/quotes/{rid}/share')
    def share(rid:str,body:ShareDocument|None=None,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid)
        if s.get('externalService'):raise HTTPException(409,'Use o link direto da proposta avulsa.')
        ensure_no_pending_discount(d,p)
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para compartilhamento.')
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de compartilhar.')
        # Render before revoking an existing link: a bad mapping must not invalidate it.
        template=g['sv_default_template'](d,u.org_id) if not (body and body.templateId) else None
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,rid,body) if body and body.templateId else g['sv_render_company_template'](d,template,p,body.custom if body else {}) if template else pdf_bytes(d,p,True,auto_template=False)
        if len(raw)>16*1024*1024:raise HTTPException(422,'PDF gerado acima de 16 MB. Reduza o tamanho do modelo.')
        a.shared=utc();data=json.loads(p.body);data['status']='Enviada';p.body=json.dumps(data,ensure_ascii=False)
        revoke_links(d,u.org_id,rid);token=secrets.token_urlsafe(36);digest=hashlib.sha256(token.encode()).hexdigest()
        d.add(Link(digest=digest,org_id=u.org_id,quote_id=rid,expires=a.expires))
        d.add(SharedPDF(digest=digest,org_id=u.org_id,quote_id=rid,content=raw))
        audit(d,u,u.org_id,'quote.share',{'id':rid,'templateId':body.templateId if body else None});d.commit();return {'path':'/proposta#'+token}
    @app.delete('/api/v17/quotes/{rid}/share')
    def revoke(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});safe_quote(d,u,rid);revoke_links(d,u.org_id,rid);d.commit();return {'ok':True}
    def access(d,req):
        t=req.headers.get('x-quote-token','');l=d.get(Link,hashlib.sha256(t.encode()).hexdigest()) if 32<=len(t)<=100 else None
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id) or not g['module_enabled'](d,l.org_id,'proposals'):raise HTTPException(401,'Link inválido ou expirado.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        if not s:raise HTTPException(404,'Proposta indisponível.')
        return l,p,s
    @app.get('/api/v17/public/quote')
    def public(req:Request,d=Depends(db)):
        l,p,s=access(d,req);org=d.get(g['Org'],l.org_id)
        return {'company':org.name,'price':s.get('customerTotal',s['price']),'kwp':s['kwp'],'paymentTerms':s['paymentTerms'],'notes':s['notes'],'items':[{k:i[k] for k in ('name','quantity','brand','model')} for i in s['items']],'accepted':bool(l.used),'expires':l.expires.isoformat()+'Z','status':json.loads(p.body).get('status')}
    @app.post('/api/v23/public/quote/activity')
    def public_activity(req:Request,first:bool=False,d=Depends(db)):
        l,p,s=access(d,req);a=activity(d,p);now=utc()
        if first or not a.last_view:
            if not a.last_view or (now-a.last_view).total_seconds()>5:a.views=(a.views or 0)+1
            a.last_view=now
        if first or not a.last_active or (now-a.last_active).total_seconds()>=10:a.last_active=now
        d.commit();return {'ok':True}
    @app.get('/api/v17/public/quote/pdf')
    def public_pdf(req:Request,d=Depends(db)):
        l,p,s=access(d,req);stored=d.get(SharedPDF,l.digest)
        raw=stored.content if stored and stored.org_id==l.org_id and stored.quote_id==p.id else pdf_bytes(d,p,True)
        d.commit()
        return Response(raw,media_type='application/pdf',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline; filename="proposta.pdf"','X-Content-Type-Options':'nosniff'})
    @app.post('/api/v17/public/quote/accept')
    def accept_disabled(req:Request,d=Depends(db)):
        access(d,req)
        raise HTTPException(410,'O link é somente para visualização. A aprovação é registrada pela integradora.')
    @app.get('/proposta')
    def proposal_page():return FileResponse(g['ROOT']/'static'/'quote.html',headers={'Cache-Control':'no-store'})
    def work(d,u,rid):
        role(u,{'owner','admin','manager','technician'});r=get(d,u.org_id,'workorders',rid);x=serial(r)
        if u.role=='technician' and x.get('technician') not in (u.id,u.name,u.email):raise HTTPException(404,'OS não atribuída.')
        return r
    @app.get('/api/v17/work/{rid}/photos')
    def work_list(rid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);return [{'id':p.id,'created':p.created.isoformat()+'Z'} for p in d.scalars(select(WorkPhoto).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))]
    @app.post('/api/v17/work/{rid}/photos')
    async def work_upload(rid:str,file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;work(d,u,rid)
        if len(list(d.scalars(select(WorkPhoto.id).where(WorkPhoto.org_id==u.org_id,WorkPhoto.order_id==rid))))>=20:raise HTTPException(422,'Limite de 20 fotos por OS.')
        p=WorkPhoto(org_id=u.org_id,order_id=rid,data=base64.b64encode(safe_image(await file.read(5*1024*1024+1))).decode());d.add(p);d.flush();audit(d,u,u.org_id,'work.photo',{'id':rid});d.commit();return {'id':p.id}
    @app.get('/api/v17/work/{rid}/photos/{pid}')
    def work_download(rid:str,pid:str,c=Depends(ctx)):
        d,u,_=c;work(d,u,rid);p=d.get(WorkPhoto,pid)
        if not p or p.org_id!=u.org_id or p.order_id!=rid:raise HTTPException(404,'Foto indisponível.')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
