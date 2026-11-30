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
class QuickClient(BaseModel):
    name:str=Field(min_length=3,max_length=160)
    phone:str=Field(min_length=8,max_length=40)
class Quote(BaseModel):
    requestId:str|None=Field(default=None,min_length=16,max_length=100)
    revisesId:str|None=Field(default=None,min_length=1,max_length=80)
    leadId:str|None=Field(default=None,min_length=1,max_length=80)
    quickClient:QuickClient|None=None
    kwp:float=Field(gt=0,le=100000)
    consumption:float=Field(default=0,ge=0,le=1e9)
    tariff:float=Field(default=0,ge=0,le=100)
    hsp:float=Field(default=4.3,gt=0,le=10)
    losses:float=Field(default=.2,ge=0,le=.8)
    items:list[Item]=Field(min_length=1,max_length=30)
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
    roofType:str=Field(default='',pattern='^(|Fibrocimento|Cerâmico|Metálico|Laje|Solo|Outro)
class Accept(BaseModel):
    name:str=Field(min_length=3,max_length=120)
    agree:bool

def cent(x):return Decimal(str(x)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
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
    def safe_quote(d,u,rid):
        p=get(d,u.org_id,'proposals',rid);s=snapshot(d,u.org_id,rid)
        if s is None:raise HTTPException(404,'Proposta não criada no construtor V17.')
        return p,s
    def is_sold(d,p):
        h=d.get(Handoff,p.id)
        return json.loads(p.body).get('status')=='Vendida' or bool(h and h.org_id==p.org_id)
    def locked(d,p):
        return is_sold(d,p) or json.loads(p.body).get('status')=='Aprovada'
    def ensure_editable(d,p):
        if locked(d,p):raise HTTPException(409,'Proposta aprovada ou vendida. Documento bloqueado para alterações.')
    g['v238_locked']=locked
    g['v238_editable']=ensure_editable
    def pdf_bytes(d,p,freeze=False):
        existing=d.get(IssuedPDF,p.id)
        if existing and existing.org_id==p.org_id:return existing.content
        from branded_pdf import proposal_document
        data=json.loads(p.body);snap=snapshot(d,p.org_id,p.id)
        client=json.loads(get(d,p.org_id,'leads',data['leadId']).body)
        org=d.get(g['Org'],p.org_id)
        a=d.get(Activity,p.id);expiry=a.expires if a else p.created+timedelta(days=10)
        raw=proposal_document(g['v16_brand'](d,p.org_id),org.name,data,client,snap,p.id,p.created.strftime('%d/%m/%Y'),valid_until=expiry.strftime('%d/%m/%Y')).getvalue()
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
        total=sent=viewed=expired=sold=0
        now=utc()
        rows=select(Record,Activity,Handoff.id).outerjoin(Activity,(Activity.id==Record.id)&(Activity.org_id==oid)).outerjoin(Handoff,(Handoff.id==Record.id)&(Handoff.org_id==oid)).where(Record.org_id==oid,Record.kind=='proposals').execution_options(yield_per=250)
        for p,a,handoff_id in d.execute(rows):
            status=json.loads(p.body).get('status')
            total+=1
            sent+=bool(a and a.delivered)
            viewed+=bool(a and a.views)
            is_sold=bool(handoff_id or status=='Vendida')
            sold+=is_sold
            expired+=not is_sold and status not in ('Aprovada','Recusada','Cancelada') and (a.expires if a else p.created+timedelta(days=10))<=now
        return [card(k,v) for k,v in zip(('Total de propostas','Enviadas','Visualizadas','Vencidas','Vendidas'),(total,sent,viewed,expired,sold))]
    g['v237_proposal_summary']=proposal_summary
    def delivered_leads(d,oid):
        ids=set(d.scalars(select(Activity.id).where(Activity.org_id==oid,Activity.delivered.is_not(None))))
        if not ids:return set()
        return {x.get('leadId') for p in d.scalars(select(Record).where(Record.org_id==oid,Record.kind=='proposals')) if p.id in ids and (x:=json.loads(p.body)).get('leadId')}
    g['v235_delivered_leads']=delivered_leads
    @app.post("/api/v23/proposals/{rid}/delivered")
    def delivered(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{"owner","admin","manager","seller"});p=get(d,u.org_id,"proposals",rid);ensure_editable(d,p);a=activity(d,p);first=not a.delivered;a.delivered=a.delivered or utc()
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
        out=[]
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='equipment').order_by(Record.updated.desc()).limit(1500)):
            s=serial(r);out.append({**{k:s.get(k) for k in ('id','name','kind','brand','model','power','price','stock','sku','updated')},'supplier':suppliers.get(s.get('supplierId'),'Catálogo próprio'),'hasPhoto':r.id in photos,'source':'local'})
        return out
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
        d,u,_=c;g['read_kind']('equipment',u);get(d,u.org_id,'equipment',rid);p=photo(d,u.org_id,rid)
        if not p:raise HTTPException(404,'Sem imagem')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
    @app.post('/api/v17/quotes',status_code=201)
    def create(body:Quote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if bool(body.leadId)==bool(body.quickClient):raise HTTPException(422,'Selecione um lead existente ou informe nome e telefone do novo cliente.')
        if body.quickClient:
            if body.revisesId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
            name=' '.join(body.quickClient.name.split());phone=body.quickClient.phone.strip()
            if len(name.split())<2 or len(name)<3 or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe nome completo e telefone válido com DDD.')
        claim=None
        if body.requestId:
            key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
            excluded={'requestId'} if body.revisesId else {'requestId','revisesId'}
            if not body.quickClient:excluded.add('quickClient')
            if not body.fortlevSurface:excluded.add('fortlevSurface')
            if not body.pricingMode:excluded|={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType'}
            fingerprint=hashlib.sha256(json.dumps(body.model_dump(exclude=excluded),sort_keys=True).encode()).hexdigest()
            def existing_response(row):
                if row.fingerprint!=fingerprint:raise HTTPException(409,'A solicitação já foi utilizada com outros dados.')
                return serial(get(d,u.org_id,'proposals',row.quote_id))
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
        total=Decimal(0);items=[];panels=0;models=[];inverters=[];fortlev_power=None
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):
                if q!=1 or fortlev_power is not None:raise HTTPException(422,'Selecione apenas um kit Fortlev por proposta.')
                x=g['fortlev_quote_item'](d,u.org_id,rid)
                selected=x['selection']
                phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}.get(body.phases.split(' ')[0])
                voltage=body.phases.split(' ')[-2].split('/')[-1] if ' V' in body.phases else ''
                if selected['phase']!=phase or selected['voltage']!=voltage or selected['system']!=body.systemType or selected['city']!=body.deliveryCity.strip() or selected['surface']!=body.fortlevSurface or abs(selected['power']-body.kwp)>1e-6:
                    raise HTTPException(422,'Dimensionamento alterado. Gere novamente o kit Fortlev.')
                fortlev_power=x['power']/1000;total+=cent(x['price']);panels+=x['panels'];models.append(x['module']);inverters.append(x['inverter'])
                items.append({'equipmentId':rid,'name':x['name']+' • '+x['module']+' • '+x['inverter'],'quantity':1,'unitPrice':x['price'],'supplier':'Fortlev Solar','photo':None,'brand':'','model':'','power':x['power'],'kind':x['kind'],'kitComponents':x['components'],'fortlevSelection':selected})
                continue
            imported=rid.startswith('xls-')
            x=g['sv272_excel_item'](d,u.org_id,rid) if imported else serial(get(d,u.org_id,'equipment',rid))
            try:
                price=cent(x['price']);stock=Decimal(str(x['stock']))
                if not price.is_finite() or not stock.is_finite() or price<0 or stock<q or q>10000:raise ValueError()
            except (ValueError,TypeError,KeyError,ArithmeticError):raise HTTPException(422,'Preço ou estoque insuficiente/indisponível: '+str(x.get('name','Equipamento'))[:100]) from None
            total+=price*q;p=None if imported else photo(d,u.org_id,rid);supplier='Planilha de fornecedor' if imported else 'Catálogo próprio'
            if x.get('supplierId'):
                supplier=json.loads(get(d,u.org_id,'suppliers',x['supplierId']).body).get('name',supplier)
            item={'equipmentId':rid,'name':x.get('name',''),'quantity':q,'unitPrice':float(price),'supplier':supplier,'photo':p.data if p else None,'brand':x.get('brand',''),'model':x.get('model',''),'power':x.get('power'),'kind':x.get('kind','')};items.append(item)
            kind=str(x.get('kind','')).lower()
            if 'módulo' in kind or 'modulo' in kind or 'painel' in kind:panels+=q;models.append(x.get('name',''))
            if 'inversor' in kind:inverters.append(x.get('name',''))
        breakdown={}
        if body.commercialVersion==2:
            if not body.phases or not body.deliveryCity.strip() or not body.roofType or not body.pricingMode:raise HTTPException(422,'Complete dimensionamento e pagamento.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            if body.discountPct>rules.maxDiscountPct and u.role not in {'owner','admin'}:raise HTTPException(403,'Desconto acima do teto da direção.')
            D=lambda x:Decimal(str(x))
            infra=cent(total*D(rules.infraPct)/100);engineering=cent(rules.engineeringCost);body.labor=rules.labor
            direct=total+infra+engineering+cent(body.labor)
            tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
            if tax+com+margin>=1:raise HTTPException(422,'Revise os percentuais comerciais.')
            base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))
            price=cent(base*(1-D(body.discountPct)/100))
            if price<=0:raise HTTPException(422,'Preço final inválido.')
            tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax)
            commission_value=cent(price*com);cost=direct+tax_value+commission_value
            body.expenses=float(infra+engineering+tax_value+commission_value);body.marginPct=rules.marginPct;body.discount=float(base-price)
            watts=sum(D(i.get('power') or 0)*i['quantity'] for i in items if 'modulo' in str(i['kind']).lower() or 'módulo' in str(i['kind']).lower() or 'painel' in str(i['kind']).lower())
            if fortlev_power is not None:body.kwp=fortlev_power+float(watts/1000)
            elif watts>0:body.kwp=float(watts/1000)
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            if body.pricingMode=='cash':body.paymentTerms=f'À vista: R$ {price:.2f} (desconto {body.discountPct:g}%).'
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
                if not body.phases or not body.deliveryCity.strip() or not body.roofType:raise HTTPException(422,'Informe fases, cidade de entrega e estrutura.')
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
            data={'name':name,'phone':phone,'owner':u.name,'stage':'Novo lead','pipelinePhase':'initial'}
            lead=Record(org_id=u.org_id,kind='leads',body=json.dumps(data,ensure_ascii=False));d.add(lead);d.flush();body.leadId=lead.id
            audit(d,u,u.org_id,'leads.create_from_quote',{'id':lead.id})
        p={'sellerName':body.sellerName.strip(),'moduleWarranty':body.moduleWarranty.strip(),'inverterWarranty':body.inverterWarranty.strip(),'installationArea':body.installationArea,'leadId':body.leadId,'kwp':body.kwp,'consumption':body.consumption,'tariff':body.tariff,'hsp':body.hsp,'losses':body.losses,'price':float(price),'cost':float(cost),'status':'Rascunho','panels':panels,'moduleModel':', '.join(models)[:300],'inverter':', '.join(inverters)[:300],'paymentTerms':body.paymentTerms,'notes':body.notes}
        r=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();init_validity(d,r)
        s={**p,'id':r.id,'items':items,'equipmentTotal':float(total),'labor':body.labor,'expenses':body.expenses,'marginPct':body.marginPct,'discount':body.discount,'quotedAt':utc().isoformat()+'Z','revisesId':body.revisesId,'costBreakdown':breakdown,**body.model_dump(include={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType','commercialVersion','discountPct','bank','entry','bankRate','bankMonths','cardBrand','cardMonths','passCardFee','criticalKwhDay','autonomyDays','batteryDod','batteryEfficiency','fortlevSurface'})}
        d.add(Snapshot(id=r.id,org_id=u.org_id,body=json.dumps(s,ensure_ascii=False)))
        if claim:claim.quote_id=r.id
        audit(d,u,u.org_id,'quote.build',{'id':r.id});d.commit();return {**p,'id':r.id}
    @app.get('/api/v17/quotes/{rid}')
    def quote(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid);accepted=d.scalar(select(Link).where(Link.org_id==u.org_id,Link.quote_id==rid,Link.used==1).order_by(Link.expires.desc()).limit(1));return {**s,'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'acceptance':json.loads(accepted.accepted) if accepted and accepted.accepted else None,'status':('Vendida' if is_sold(d,p) else json.loads(p.body).get('status')),'locked':locked(d,p),'items':[{k:v for k,v in i.items() if k!='photo'} for i in s['items']]}
    @app.post('/api/v17/quotes/{rid}/handoff')
    def handoff(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid)
        prev=d.get(Handoff,rid)
        if prev:return json.loads(prev.body)
        if json.loads(p.body).get('status')!='Aprovada':raise HTTPException(409,'Aprove a proposta antes de encaminhar.')
        pdf_bytes(d,p,True)
        lead=serial(get(d,u.org_id,'leads',s['leadId']));claim=Handoff(id=rid,org_id=u.org_id,body='{}');d.add(claim)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Encaminhamento concorrente; atualize.') from None
        result={};name=lead['name'];lid=s['leadId']
        for kind,data in [('contracts',{'name':'Contrato — '+name,'proposalId':rid,'value':s['price'],'status':'Rascunho','terms':s['paymentTerms']}),('installations',{'name':'Instalação — '+name,'kwp':s['kwp'],'status':'Pendente','progress':0}),('engineering',{'name':'Projeto — '+name,'status':'Pendente'}),('transactions',{'name':'Recebimento previsto — '+name,'type':'Entrada','amount':s['price'],'status':'Previsto','paid':False,'category':'Proposta aprovada','proposalId':rid}),('tasks',{'title':'Validar contrato e cronograma — '+name,'status':'Pendente'})]:
            r=Record(org_id=u.org_id,kind=kind,body=json.dumps({'leadId':lid,**data},ensure_ascii=False));d.add(r);d.flush();result[kind]=r.id
        
        pct=g['v23_prefs'](d,u.org_id).commissionPct if 'v23_prefs' in g else 0
        seller=lead.get('owner','');staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==seller).limit(1)) if seller else None
        commission_amount=s.get('costBreakdown',{}).get('commission',float(cent(Decimal(str(s['price']))*Decimal(str(pct))/100)))
        if commission_amount and staff:
            comm=Record(org_id=u.org_id,kind='commissions',body=json.dumps({'name':'Comissão — '+name,'leadId':lid,'sellerId':staff.name,'amount':commission_amount,'status':'Pendente'},ensure_ascii=False));d.add(comm);d.flush();result['commissions']=comm.id
        g['sv26_admin_init'](d,u.org_id,result['contracts'],lid)
        claim.body=json.dumps(result);audit(d,u,u.org_id,'quote.handoff',{'id':rid,'records':result});d.commit();return result
    @app.post('/api/v23/proposals/{rid}/sold')
    def sold(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid);x=json.loads(p.body);a=activity(d,p)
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
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para compartilhamento.')
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de compartilhar.')
        # Render before revoking an existing link: a bad mapping must not invalidate it.
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,rid,body) if body and body.templateId else pdf_bytes(d,p,True)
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
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id):raise HTTPException(401,'Link inválido ou expirado.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        if not s:raise HTTPException(404,'Proposta indisponível.')
        return l,p,s
    @app.get('/api/v17/public/quote')
    def public(req:Request,d=Depends(db)):
        l,p,s=access(d,req);org=d.get(g['Org'],l.org_id)
        return {'company':org.name,'price':s['price'],'kwp':s['kwp'],'paymentTerms':s['paymentTerms'],'notes':s['notes'],'items':[{k:i[k] for k in ('name','quantity','brand','model')} for i in s['items']],'accepted':bool(l.used),'expires':l.expires.isoformat()+'Z','status':json.loads(p.body).get('status')}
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
    fortlevSurface:str|None=Field(default=None,max_length=100)
class Accept(BaseModel):
    name:str=Field(min_length=3,max_length=120)
    agree:bool

def cent(x):return Decimal(str(x)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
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
    def safe_quote(d,u,rid):
        p=get(d,u.org_id,'proposals',rid);s=snapshot(d,u.org_id,rid)
        if s is None:raise HTTPException(404,'Proposta não criada no construtor V17.')
        return p,s
    def is_sold(d,p):
        h=d.get(Handoff,p.id)
        return json.loads(p.body).get('status')=='Vendida' or bool(h and h.org_id==p.org_id)
    def locked(d,p):
        return is_sold(d,p) or json.loads(p.body).get('status')=='Aprovada'
    def ensure_editable(d,p):
        if locked(d,p):raise HTTPException(409,'Proposta aprovada ou vendida. Documento bloqueado para alterações.')
    g['v238_locked']=locked
    g['v238_editable']=ensure_editable
    def pdf_bytes(d,p,freeze=False):
        existing=d.get(IssuedPDF,p.id)
        if existing and existing.org_id==p.org_id:return existing.content
        from branded_pdf import proposal_document
        data=json.loads(p.body);snap=snapshot(d,p.org_id,p.id)
        client=json.loads(get(d,p.org_id,'leads',data['leadId']).body)
        org=d.get(g['Org'],p.org_id)
        a=d.get(Activity,p.id);expiry=a.expires if a else p.created+timedelta(days=10)
        raw=proposal_document(g['v16_brand'](d,p.org_id),org.name,data,client,snap,p.id,p.created.strftime('%d/%m/%Y'),valid_until=expiry.strftime('%d/%m/%Y')).getvalue()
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
        total=sent=viewed=expired=sold=0
        now=utc()
        rows=select(Record,Activity,Handoff.id).outerjoin(Activity,(Activity.id==Record.id)&(Activity.org_id==oid)).outerjoin(Handoff,(Handoff.id==Record.id)&(Handoff.org_id==oid)).where(Record.org_id==oid,Record.kind=='proposals').execution_options(yield_per=250)
        for p,a,handoff_id in d.execute(rows):
            status=json.loads(p.body).get('status')
            total+=1
            sent+=bool(a and a.delivered)
            viewed+=bool(a and a.views)
            is_sold=bool(handoff_id or status=='Vendida')
            sold+=is_sold
            expired+=not is_sold and status not in ('Aprovada','Recusada','Cancelada') and (a.expires if a else p.created+timedelta(days=10))<=now
        return [card(k,v) for k,v in zip(('Total de propostas','Enviadas','Visualizadas','Vencidas','Vendidas'),(total,sent,viewed,expired,sold))]
    g['v237_proposal_summary']=proposal_summary
    def delivered_leads(d,oid):
        ids=set(d.scalars(select(Activity.id).where(Activity.org_id==oid,Activity.delivered.is_not(None))))
        if not ids:return set()
        return {x.get('leadId') for p in d.scalars(select(Record).where(Record.org_id==oid,Record.kind=='proposals')) if p.id in ids and (x:=json.loads(p.body)).get('leadId')}
    g['v235_delivered_leads']=delivered_leads
    @app.post("/api/v23/proposals/{rid}/delivered")
    def delivered(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{"owner","admin","manager","seller"});p=get(d,u.org_id,"proposals",rid);ensure_editable(d,p);a=activity(d,p);first=not a.delivered;a.delivered=a.delivered or utc()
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
        out=[]
        for r in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='equipment').order_by(Record.updated.desc()).limit(1500)):
            s=serial(r);out.append({**{k:s.get(k) for k in ('id','name','kind','brand','model','power','price','stock','sku','updated')},'supplier':suppliers.get(s.get('supplierId'),'Catálogo próprio'),'hasPhoto':r.id in photos,'source':'local'})
        return out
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
        d,u,_=c;g['read_kind']('equipment',u);get(d,u.org_id,'equipment',rid);p=photo(d,u.org_id,rid)
        if not p:raise HTTPException(404,'Sem imagem')
        return Response(base64.b64decode(p.data),media_type='image/jpeg')
    @app.post('/api/v17/quotes',status_code=201)
    def create(body:Quote,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'})
        if bool(body.leadId)==bool(body.quickClient):raise HTTPException(422,'Selecione um lead existente ou informe nome e telefone do novo cliente.')
        if body.quickClient:
            if body.revisesId:raise HTTPException(422,'Uma revisão deve manter o cliente original.')
            name=' '.join(body.quickClient.name.split());phone=body.quickClient.phone.strip()
            if len(name.split())<2 or len(name)<3 or not re.fullmatch(r'[+0-9() .-]+',phone) or not 10<=len(re.sub(r'\D','',phone))<=15:raise HTTPException(422,'Informe nome completo e telefone válido com DDD.')
        claim=None
        if body.requestId:
            key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
            excluded={'requestId'} if body.revisesId else {'requestId','revisesId'}
            if not body.quickClient:excluded.add('quickClient')
            if not body.pricingMode:excluded|={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType'}
            fingerprint=hashlib.sha256(json.dumps(body.model_dump(exclude=excluded),sort_keys=True).encode()).hexdigest()
            def existing_response(row):
                if row.fingerprint!=fingerprint:raise HTTPException(409,'A solicitação já foi utilizada com outros dados.')
                return serial(get(d,u.org_id,'proposals',row.quote_id))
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
        total=Decimal(0);items=[];panels=0;models=[];inverters=[];fortlev_power=None
        for rid,q in quantities.items():
            if rid.startswith('ftk-'):
                if q!=1 or fortlev_power is not None:raise HTTPException(422,'Selecione apenas um kit Fortlev por proposta.')
                x=g['fortlev_quote_item'](d,u.org_id,rid)
                selected=x['selection']
                phase={'Monofásico':1,'Bifásico':2,'Trifásico':3}.get(body.phases.split(' ')[0])
                voltage=body.phases.split(' ')[-2].split('/')[-1] if ' V' in body.phases else ''
                if selected['phase']!=phase or selected['voltage']!=voltage or selected['system']!=body.systemType or selected['city']!=body.deliveryCity.strip():
                    raise HTTPException(422,'Dimensionamento alterado. Gere novamente o kit Fortlev.')
                fortlev_power=x['power']/1000;total+=cent(x['price']);panels+=x['panels'];models.append(x['module']);inverters.append(x['inverter'])
                items.append({'equipmentId':rid,'name':x['name']+' • '+x['module']+' • '+x['inverter'],'quantity':1,'unitPrice':x['price'],'supplier':'Fortlev Solar','photo':None,'brand':'','model':'','power':x['power'],'kind':x['kind'],'kitComponents':x['components']})
                continue
            imported=rid.startswith('xls-')
            x=g['sv272_excel_item'](d,u.org_id,rid) if imported else serial(get(d,u.org_id,'equipment',rid))
            try:
                price=cent(x['price']);stock=Decimal(str(x['stock']))
                if not price.is_finite() or not stock.is_finite() or price<0 or stock<q or q>10000:raise ValueError()
            except (ValueError,TypeError,KeyError,ArithmeticError):raise HTTPException(422,'Preço ou estoque insuficiente/indisponível: '+str(x.get('name','Equipamento'))[:100]) from None
            total+=price*q;p=None if imported else photo(d,u.org_id,rid);supplier='Planilha de fornecedor' if imported else 'Catálogo próprio'
            if x.get('supplierId'):
                supplier=json.loads(get(d,u.org_id,'suppliers',x['supplierId']).body).get('name',supplier)
            item={'equipmentId':rid,'name':x.get('name',''),'quantity':q,'unitPrice':float(price),'supplier':supplier,'photo':p.data if p else None,'brand':x.get('brand',''),'model':x.get('model',''),'power':x.get('power'),'kind':x.get('kind','')};items.append(item)
            kind=str(x.get('kind','')).lower()
            if 'módulo' in kind or 'modulo' in kind or 'painel' in kind:panels+=q;models.append(x.get('name',''))
            if 'inversor' in kind:inverters.append(x.get('name',''))
        breakdown={}
        if body.commercialVersion==2:
            if not body.phases or not body.deliveryCity.strip() or not body.roofType or not body.pricingMode:raise HTTPException(422,'Complete dimensionamento e pagamento.')
            rules=g['v236_quote_rules'](d,u.org_id);commission=g['v23_prefs'](d,u.org_id).commissionPct
            if body.discountPct>rules.maxDiscountPct and u.role not in {'owner','admin'}:raise HTTPException(403,'Desconto acima do teto da direção.')
            D=lambda x:Decimal(str(x))
            infra=cent(total*D(rules.infraPct)/100);engineering=cent(rules.engineeringCost);body.labor=rules.labor
            direct=total+infra+engineering+cent(body.labor)
            tax=D(rules.taxPct)/100;com=D(commission)/100;margin=D(rules.marginPct)/100
            if tax+com+margin>=1:raise HTTPException(422,'Revise os percentuais comerciais.')
            base=cent((direct-(total*tax if rules.taxBase=='service' else 0))/(1-tax-com-margin))
            price=cent(base*(1-D(body.discountPct)/100))
            if price<=0:raise HTTPException(422,'Preço final inválido.')
            tax_value=cent(max(Decimal(0),price-total if rules.taxBase=='service' else price)*tax)
            commission_value=cent(price*com);cost=direct+tax_value+commission_value
            body.expenses=float(infra+engineering+tax_value+commission_value);body.marginPct=rules.marginPct;body.discount=float(base-price)
            watts=sum(D(i.get('power') or 0)*i['quantity'] for i in items if 'modulo' in str(i['kind']).lower() or 'módulo' in str(i['kind']).lower() or 'painel' in str(i['kind']).lower())
            if fortlev_power is not None:body.kwp=fortlev_power+float(watts/1000)
            elif watts>0:body.kwp=float(watts/1000)
            breakdown={'material':float(total),'infrastructure':float(infra),'engineering':float(engineering),'tax':float(tax_value),'commission':float(commission_value),'basePrice':float(base),'netProfit':float(price-cost),'taxBase':rules.taxBase}
            if body.pricingMode=='cash':body.paymentTerms=f'À vista: R$ {price:.2f} (desconto {body.discountPct:g}%).'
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
                if not body.phases or not body.deliveryCity.strip() or not body.roofType:raise HTTPException(422,'Informe fases, cidade de entrega e estrutura.')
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
            data={'name':name,'phone':phone,'owner':u.name,'stage':'Novo lead','pipelinePhase':'initial'}
            lead=Record(org_id=u.org_id,kind='leads',body=json.dumps(data,ensure_ascii=False));d.add(lead);d.flush();body.leadId=lead.id
            audit(d,u,u.org_id,'leads.create_from_quote',{'id':lead.id})
        p={'sellerName':body.sellerName.strip(),'moduleWarranty':body.moduleWarranty.strip(),'inverterWarranty':body.inverterWarranty.strip(),'installationArea':body.installationArea,'leadId':body.leadId,'kwp':body.kwp,'consumption':body.consumption,'tariff':body.tariff,'hsp':body.hsp,'losses':body.losses,'price':float(price),'cost':float(cost),'status':'Rascunho','panels':panels,'moduleModel':', '.join(models)[:300],'inverter':', '.join(inverters)[:300],'paymentTerms':body.paymentTerms,'notes':body.notes}
        r=Record(org_id=u.org_id,kind='proposals',body=json.dumps(p,ensure_ascii=False));d.add(r);d.flush();init_validity(d,r)
        s={**p,'id':r.id,'items':items,'equipmentTotal':float(total),'labor':body.labor,'expenses':body.expenses,'marginPct':body.marginPct,'discount':body.discount,'quotedAt':utc().isoformat()+'Z','revisesId':body.revisesId,'costBreakdown':breakdown,**body.model_dump(include={'pricingMode','extraDiscount','systemType','sizingMode','phases','deliveryCity','roofType','commercialVersion','discountPct','bank','entry','bankRate','bankMonths','cardBrand','cardMonths','passCardFee','criticalKwhDay','autonomyDays','batteryDod','batteryEfficiency'})}
        d.add(Snapshot(id=r.id,org_id=u.org_id,body=json.dumps(s,ensure_ascii=False)))
        if claim:claim.quote_id=r.id
        audit(d,u,u.org_id,'quote.build',{'id':r.id});d.commit();return {**p,'id':r.id}
    @app.get('/api/v17/quotes/{rid}')
    def quote(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager','seller'});p,s=safe_quote(d,u,rid);accepted=d.scalar(select(Link).where(Link.org_id==u.org_id,Link.quote_id==rid,Link.used==1).order_by(Link.expires.desc()).limit(1));return {**s,'activity':quote_stats(p,d.get(Activity,p.id),g['v250_proposal_timing'](d,u.org_id),d.get(ValidityWindow,p.id)),'acceptance':json.loads(accepted.accepted) if accepted and accepted.accepted else None,'status':('Vendida' if is_sold(d,p) else json.loads(p.body).get('status')),'locked':locked(d,p),'items':[{k:v for k,v in i.items() if k!='photo'} for i in s['items']]}
    @app.post('/api/v17/quotes/{rid}/handoff')
    def handoff(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid)
        prev=d.get(Handoff,rid)
        if prev:return json.loads(prev.body)
        if json.loads(p.body).get('status')!='Aprovada':raise HTTPException(409,'Aprove a proposta antes de encaminhar.')
        pdf_bytes(d,p,True)
        lead=serial(get(d,u.org_id,'leads',s['leadId']));claim=Handoff(id=rid,org_id=u.org_id,body='{}');d.add(claim)
        try:d.flush()
        except IntegrityError:d.rollback();raise HTTPException(409,'Encaminhamento concorrente; atualize.') from None
        result={};name=lead['name'];lid=s['leadId']
        for kind,data in [('contracts',{'name':'Contrato — '+name,'proposalId':rid,'value':s['price'],'status':'Rascunho','terms':s['paymentTerms']}),('installations',{'name':'Instalação — '+name,'kwp':s['kwp'],'status':'Pendente','progress':0}),('engineering',{'name':'Projeto — '+name,'status':'Pendente'}),('transactions',{'name':'Recebimento previsto — '+name,'type':'Entrada','amount':s['price'],'status':'Previsto','paid':False,'category':'Proposta aprovada','proposalId':rid}),('tasks',{'title':'Validar contrato e cronograma — '+name,'status':'Pendente'})]:
            r=Record(org_id=u.org_id,kind=kind,body=json.dumps({'leadId':lid,**data},ensure_ascii=False));d.add(r);d.flush();result[kind]=r.id
        
        pct=g['v23_prefs'](d,u.org_id).commissionPct if 'v23_prefs' in g else 0
        seller=lead.get('owner','');staff=d.scalar(select(g['User']).where(g['User'].org_id==u.org_id,g['User'].active=='true',g['User'].name==seller).limit(1)) if seller else None
        commission_amount=s.get('costBreakdown',{}).get('commission',float(cent(Decimal(str(s['price']))*Decimal(str(pct))/100)))
        if commission_amount and staff:
            comm=Record(org_id=u.org_id,kind='commissions',body=json.dumps({'name':'Comissão — '+name,'leadId':lid,'sellerId':staff.name,'amount':commission_amount,'status':'Pendente'},ensure_ascii=False));d.add(comm);d.flush();result['commissions']=comm.id
        g['sv26_admin_init'](d,u.org_id,result['contracts'],lid)
        claim.body=json.dumps(result);audit(d,u,u.org_id,'quote.handoff',{'id':rid,'records':result});d.commit();return result
    @app.post('/api/v23/proposals/{rid}/sold')
    def sold(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});p,s=safe_quote(d,u,rid);x=json.loads(p.body);a=activity(d,p)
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
        if json.loads(p.body).get('status') not in {'Rascunho','Enviada','Pendente','Em negociação'}:raise HTTPException(409,'Proposta não disponível para compartilhamento.')
        a=activity(d,p)
        if a.expires<=utc():raise HTTPException(409,'Proposta vencida. Renove antes de compartilhar.')
        # Render before revoking an existing link: a bad mapping must not invalidate it.
        raw=g['sv299_render_proposal_template'](d,u,body.templateId,rid,body) if body and body.templateId else pdf_bytes(d,p,True)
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
        if not l or l.revoked or l.expires<=utc() or not g['paid_access'](d,l.org_id):raise HTTPException(401,'Link inválido ou expirado.')
        p=get(d,l.org_id,'proposals',l.quote_id);s=snapshot(d,l.org_id,l.quote_id)
        if not s:raise HTTPException(404,'Proposta indisponível.')
        return l,p,s
    @app.get('/api/v17/public/quote')
    def public(req:Request,d=Depends(db)):
        l,p,s=access(d,req);org=d.get(g['Org'],l.org_id)
        return {'company':org.name,'price':s['price'],'kwp':s['kwp'],'paymentTerms':s['paymentTerms'],'notes':s['notes'],'items':[{k:i[k] for k in ('name','quantity','brand','model')} for i in s['items']],'accepted':bool(l.used),'expires':l.expires.isoformat()+'Z','status':json.loads(p.body).get('status')}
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
