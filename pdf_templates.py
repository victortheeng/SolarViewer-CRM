"""Modelos PDF próprios por empresa. Importação rasterizada, campos explicitamente mapeados."""
import base64, io, json, math, re, threading, textwrap
from fastapi import Depends, File, Form, UploadFile, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from sqlalchemy import Column, String, Text, select, func
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from PIL import Image
from smart_pdf_v300 import infer_and_scrub

FIELDS = {'client':'Cliente','phone':'Telefone / WhatsApp','email':'E-mail','seller':'Vendedor responsável','company':'Empresa','city':'Cidade / UF','address':'Endereço','consumption':'Consumo mensal','kwp':'Potência instalada','generation':'Geração mensal estimada','panels':'Quantidade de módulos','modules':'Módulos selecionados','inverters':'Inversores selecionados','roof':'Tipo de telhado','price':'Valor da proposta','payment':'Condições de pagamento','date':'Data da proposta','custom':'Campo personalizado','review':'Campo a conferir','connection':'Tipo de conexão','moduleWarranty':'Garantia dos módulos','inverterWarranty':'Garantia dos inversores','area':'Área necessária','cpf':'CPF'}
LOCK=threading.Lock()
MAX_PAGES=10
MAX_FILE=12*1024*1024-65536

class Slot(BaseModel):
    page:int=Field(ge=1,le=MAX_PAGES)
    key:str=Field(max_length=40)
    label:str=Field(default='',max_length=80)
    x:float=Field(ge=0,lt=100); y:float=Field(ge=0,lt=100)
    w:float=Field(gt=0,le=100); h:float=Field(gt=0,le=100)
    size:float=Field(default=14,ge=6,le=72)
    color:str=Field(default='#05132f',pattern=r'^#[0-9a-fA-F]{6}$')
    fill:str=Field(default='',pattern=r'^(#[0-9a-fA-F]{6})?$')
    align:Literal['left','center','right']='left'
    baseline:float|None=Field(default=None,ge=0,le=100)
    anchor:float|None=Field(default=None,ge=0,lt=100)
    bold:bool=True
    family:Literal['Helvetica','Times','Courier']='Helvetica'
    @model_validator(mode='after')
    def valid(self):
        if self.key not in FIELDS or self.x+self.w>100.00001 or self.y+self.h>100.00001:raise ValueError('Campo ou posição inválida')
        if self.key=='custom' and not self.label.strip():raise ValueError('Informe o nome do campo personalizado')
        return self
class Mapping(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    slots:list[Slot]=Field(max_length=100)
class Generate(BaseModel):
    custom:dict[str,str]=Field(default_factory=dict,max_length=100)
    @model_validator(mode='after')
    def validate_custom(self):
        if any(len(k)>80 or len(v)>500 for k,v in self.custom.items()):raise ValueError('Campo personalizado muito longo')
        return self

PLACEHOLDERS={'cliente':'client','vendedor':'seller','telefone':'phone','email':'email','empresa':'company','cidade':'city','endereco':'address','cpf':'cpf','consumo':'consumption','conexao':'connection','potencia':'kwp','geracao':'generation','qtd_placas':'panels','modulos':'modules','inversores':'inverters','garantia_mod':'moduleWarranty','garantia_inv':'inverterWarranty','telhado':'roof','area':'area','valor_total':'price','pagamento':'payment','data':'date'}

PLACEHOLDERS.update({"bairro":"district","cep":"cep","cnpj":"cnpj","estado":"state","origem":"source","observacoes":"notes","qtd_inversores":"inverterCount","marca_modulo":"moduleBrand","potencia_modulo":"modulePower","marca_inversor":"inverterBrand","potencia_inversor":"inverterPower","sistema":"systemType","tarifa":"tariff","irradiacao":"hsp","perdas":"losses","numero":"addressNumber","complemento":"addressComplement","qtd_modulos":"panels","garantia_modulos":"moduleWarranty","garantia_inversores":"inverterWarranty","modelo_modulo":"moduleModel","modelo_inversor":"inverterModel","desconto":"discountPct","banco":"bank","entrada":"entry","parcelas":"bankMonths","cidade_entrega":"deliveryCity"})
FIELDS.update({v:k.replace('_',' ').capitalize() for k,v in PLACEHOLDERS.items() if v not in FIELDS})

def placeholder_pdf(raw):
    import fitz
    slots=[]
    try:
        with fitz.open(stream=raw,filetype='pdf') as doc:
            if doc.needs_pass or not 1<=len(doc)<=MAX_PAGES:raise ValueError('PDF inválido ou protegido.')
            for n,page in enumerate(doc,1):
                w,h=page.rect.width,page.rect.height
                records=[]
                for block in page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
                    for line in block.get('lines',[]):
                        chars=[(ch,sp) for sp in line['spans'] for ch in sp['chars']]
                        if chars:records.append((line,chars))
                for line,chars in records:
                    text=''.join(ch['c'] for ch,sp in chars)
                    for match in re.finditer(r'\[([a-zA-Z_][a-zA-Z_0-9]*)\]',text):
                        token=match.group(1)
                        if token not in PLACEHOLDERS:raise ValueError('Variável desconhecida: ['+token+'].')
                        if abs(line['dir'][0]-1)>.01:raise ValueError('Variável rotacionada: '+token)
                        glyphs=chars[match.start():match.end()]
                        ch,span=glyphs[0];r=fitz.Rect(ch['bbox'])
                        for g,_ in glyphs:r|=fitz.Rect(g['bbox'])
                        ax,by=ch['origin'];size=span['size'];font=span['font'].lower()
                        right=w-12
                        for _,others in records:
                            for g,_ in others:
                                box=fitz.Rect(g['bbox'])
                                if g['c'].strip() and box.x0>=r.x1-.01 and box.y0<r.y1 and box.y1>r.y0:
                                    right=min(right,box.x0-2)
                        # Respect vertical card edges and horizontal rules in vector layouts.
                        for drawing in page.get_drawings():
                            box=drawing['rect']
                            if box.x0<=ax<box.x1 and box.y0<=by<=box.y1 and box.width<w*.95 and box.x1>=r.x1:
                                right=min(right,box.x1-3)
                        if token in ('potencia','telhado') and ax<w*.46 and r.x1<w*.46:right=min(right,w*.46)
                        if token in ('geracao','area') and r.x1<w*.93:right=min(right,w*.93)
                        right=min(w,max(r.x1,right))
                        top=max(0,r.y0);bottom=min(h,r.y1)
                        slots.append(dict(page=n,key=PLACEHOLDERS[token],x=ax/w*100,y=top/h*100,w=(right-ax)/w*100,h=(bottom-top)/h*100,anchor=ax/w*100,baseline=by/h*100,size=size,color='#%06x'%span['color'],bold=bool(span['flags']&16) or any(k in font for k in ('bold','black')),family='Times' if 'times' in font else 'Courier' if 'courier' in font else 'Helvetica',align='left'))
                        page.add_redact_annot(fitz.Rect(r.x0+.02,r.y0+.02,r.x1-.02,r.y1-.02),fill=False,cross_out=False)
                if any(s['page']==n for s in slots):page.apply_redactions(images=0,graphics=0,text=0)
            if not slots:raise ValueError('Nenhuma variável encontrada. Insira campos de texto como [cliente] e [valor_total] no PDF.')
            return doc.tobytes(garbage=4,deflate=True),slots
    except ValueError as e:raise HTTPException(422,str(e)) from None
    except Exception:raise HTTPException(422,'Não foi possível ler as variáveis do PDF.') from None

def rasterize(raw):
    """Never preserve original PDF objects/attachments/scripts. Only compressed page images."""
    import pypdfium2 as pdfium
    if not raw.startswith(b'%PDF-') or len(raw)>MAX_FILE:raise HTTPException(422,'Envie um PDF válido de até 11,9 MB.')
    pages=[];total=0
    try:
        with LOCK:
            doc=pdfium.PdfDocument(raw)
            try:
                if not 1<=len(doc)<=MAX_PAGES:raise ValueError('Páginas')
                for i in range(len(doc)):
                    page=doc[i]
                    try:
                        w,h=page.get_size()
                        if not (72<=w<=1440 and 72<=h<=1440):raise ValueError('Dimensões')
                        bm=page.render(scale=min(2.2,1800/max(w,h)))
                        try:
                            image=bm.to_pil().convert('RGB');out=io.BytesIO();image.save(out,'JPEG',quality=92,optimize=True);data=out.getvalue()
                        finally:bm.close()
                        total+=len(data)
                        if total>12*1024*1024:raise ValueError('Tamanho')
                        pages.append({'w':w,'h':h,'jpeg':base64.b64encode(data).decode()})
                    finally:page.close()
            finally:doc.close()
    except Exception:
        raise HTTPException(422,'Não foi possível importar: PDF protegido, inválido ou acima de 10 páginas / limites de dimensão.') from None
    return pages

def num(v,d=2):
    try:
        f=float(v)
        if not math.isfinite(f):return 'Não informado'
        return f'{f:,.{d}f}'.translate(str.maketrans(',.','.,'))
    except (TypeError,ValueError):return 'Não informado'
def unit(v,u,d=2):return num(v,d)+' '+u if v is not None and v!='' else 'Não informado'
def proposal_values(p,client,brand,org,seller,day,snapshot):
    from proposal_policy import equipment_rows,short_equipment
    items=equipment_rows((snapshot or {}).get('items',[]))
    def equipment(kind,legacy):
        match=[i for i in items if any(k in str(i.get('kind','')).lower() for k in kind)]
        return '; '.join(f"{i['quantity']} × {short_equipment(i)}" for i in match) or p.get(legacy) or 'Não informado'
    gen=None
    try:
        kwp,hsp,loss=float(p['kwp']),float(p['hsp']),float(p['losses'])
        if all(map(math.isfinite,(kwp,hsp,loss))) and kwp>=0 and 0<hsp<=10 and 0<=loss<1:gen=kwp*hsp*30*(1-loss)
    except (KeyError,TypeError,ValueError):pass
    if p.get('estimatedGeneration') is not None:gen=p['estimatedGeneration']
    values={'client':client.get('name'),'phone':client.get('phone'),'email':client.get('email'),'seller':p.get('sellerName') or seller,'connection':(snapshot or {}).get('phases'),'moduleWarranty':p.get('moduleWarranty'),'inverterWarranty':p.get('inverterWarranty'),'area':unit(p.get('installationArea'),'m²',1),'cpf':client.get('cpf'),'company':brand.get('displayName') or org,'city':' / '.join(filter(None,[client.get('city'),client.get('state')])) or (snapshot or {}).get('deliveryCity'),'address':client.get('address'),'consumption':unit(p.get('consumption') or client.get('consumption'),'kWh/mês',0),'kwp':unit(p.get('kwp'),'kWp',2),'generation':unit(gen,'kWh/mês',0),'panels':num(p.get('panels'),0),'modules':equipment(('módulo','modulo','painel'),'moduleModel'),'inverters':equipment(('inversor',),'inverter'),'roof':(snapshot or {}).get('roofType') or p.get('roof'),'price':'R$ '+num(p.get('customerTotal',p.get('price'))),'payment':p.get('paymentTerms'),'date':day}

    snap=snapshot or {}
    for k in ('district','cep','cnpj','state','source','addressNumber','addressComplement'):values[k]=client.get(k)
    for k in ('systemType','discountPct','bank','entry','bankMonths','deliveryCity'):values[k]=snap.get(k)
    for k in ('notes','tariff','hsp','losses'):values[k]=p.get(k)
    for prefix,kind in [('module',('módulo','modulo','painel')),('inverter',('inversor',))]:
        group=[i for i in items if any(k in str(i.get('kind','')).lower() for k in kind)]
        values[prefix+'Count']=str(sum(i.get('quantity',0) for i in group)) if group else None
        for field,suffix in [('brand','Brand'),('model','Model'),('power','Power')]:
            values[prefix+suffix]='; '.join(dict.fromkeys(str(i[field]) for i in group if i.get(field))) or None
    return values

def lines_for(text,font,size,width):
    lines=[]
    for paragraph in text.splitlines() or ['']:
        line=''
        for word in paragraph.split():
            while stringWidth(word,font,size)>width:
                if line:lines.append(line);line=''
                j=1
                while j<len(word) and stringWidth(word[:j+1],font,size)<=width:j+=1
                lines.append(word[:j]);word=word[j:]
            attempt=(line+' '+word).strip()
            if line and stringWidth(attempt,font,size)>width:lines.append(line);line=word
            else:line=attempt
        lines.append(line)
    return lines

def underline_from_background(image, x, baseline, width, size, w, h):
    """Find a long dark horizontal rule in the actual template background.
    Search only near the original baseline; require a continuous segment to
    avoid mistaking letters, photographs or isolated decorations for rules.
    """
    from PIL import ImageOps
    im=ImageOps.grayscale(image)
    sx,sy=im.width/w,im.height/h
    left=max(0,int(x*sx)); right=min(im.width,int((x+width)*sx))
    if right-left<max(20,int(size*3*sx)):return None
    center=int(baseline*sy)
    y0=max(0,int((baseline-size*.60)*sy))
    y1=min(im.height,int((baseline+size*.28)*sy)+1)
    candidates=[]
    for yy in range(y0,y1):
        row=im.crop((left,yy,right,yy+1)).tobytes()
        longest=run=0;end=0
        for i,v in enumerate(row):
            if v<115:
                run+=1
                if run>longest:longest=run;end=i
            else:run=0
        if longest>=max(int(size*3*sx),int((right-left)*.42)) and end-longest+1<=max(int(size*sx),int((right-left)*.35)):
            candidates.append((yy,longest,end))
    if not candidates:return None
    yy,longest,end=min(candidates,key=lambda p:(abs(p[0]-center),-p[1]))
    # Select the upper edge of the stroke rather than its center.
    ys={p[0] for p in candidates}
    while yy-1 in ys:yy-=1
    return yy/sy,(left+end+1)/sx

def render(pages,slots,values,custom,demo=False):
    if any(s.key=='review' for s in slots) or (any(p.get('reviewMode') for p in pages) and not {'client','price'}<={s.key for s in slots}):
        raise HTTPException(422,'Conclua a revisão do modelo em Configurações antes de gerar ou compartilhar.')
    if not slots:raise HTTPException(422,'Mapeie e salve pelo menos um campo antes de gerar.')
    out=io.BytesIO();cv=canvas.Canvas(out);cv.setTitle('Proposta comercial personalizada')
    for n,page in enumerate(pages,1):
        w,h=page['w'],page['h'];cv.setPageSize((w,h));background=Image.open(io.BytesIO(base64.b64decode(page['jpeg'])));cv.drawImage(ImageReader(background),0,0,w,h)
        for s in slots:
            if s.page!=n:continue
            value=custom.get(s.label,'') if s.key=='custom' else values.get(s.key)
            if s.key=='custom' and not str(value).strip():raise HTTPException(422,'Preencha: '+s.label)
            value=str(value if value not in (None,'') else 'Não informado').strip()
            # ReportLab built-in fonts support Latin-1, and the multiplication sign. Reject rather than silently corrupt other scripts.
            try:value.encode('cp1252')
            except UnicodeEncodeError:raise HTTPException(422,'Use caracteres compatíveis com o PDF no campo '+(s.label or FIELDS[s.key])) from None
            x,y,ww,hh=s.x*w/100,h-(s.y+s.h)*h/100,s.w*w/100,s.h*h/100
            if s.fill:cv.setFillColor(s.fill);cv.rect(x,y,ww,hh,fill=1,stroke=0)
            font=('Times-Bold' if s.bold else 'Times-Roman') if s.family=='Times' else s.family+('-Bold' if s.bold else '');size=s.size;pad=1.5
            if s.baseline is not None:
                if value=='Não informado' and s.key not in ('client','seller','price'):continue
                if value=='Não informado':raise HTTPException(422,'Preencha: '+FIELDS[s.key])
                value=' '.join(value.split())
                ax=(s.anchor if s.anchor is not None else s.x)*w/100
                by=s.baseline*h/100
                rule=underline_from_background(background,ax,by,ww,size,w,h) if s.key in ('client','seller') else None
                if rule:
                    rule_y,rule_end=rule
                    ww=min(ww,rule_end-ax-2)
                    by=min(by,rule_y-max(2.5,size*.28))
                width=stringWidth(value,font,size)
                if width>ww:size*=ww/width
                if size<6:raise HTTPException(422,'Texto não cabe no campo '+FIELDS[s.key]+'. Aumente o espaço no PDF original.')
                cv.setFillColor(s.color);cv.setFont(font,size)
                cv.drawString(ax,h-by,value)
                continue
            if ww<=2*pad or hh<=2*pad:raise HTTPException(422,'Área pequena demais: '+(s.label or FIELDS[s.key]))
            while size>=6:
                lines=lines_for(value,font,size,ww-2*pad)
                if len(lines)*size*1.14<=hh-2*pad and all(stringWidth(t,font,size)<=ww-2*pad for t in lines):break
                size-=.5
            else:raise HTTPException(422,'Texto não cabe na área: '+(s.label or FIELDS[s.key])+'. Aumente a área no modelo.')
            cv.setFillColor(s.color);cv.setFont(font,size);baseline=y+(hh+len(lines)*size*1.14)/2-size
            draw={'left':cv.drawString,'center':cv.drawCentredString,'right':cv.drawRightString}[s.align];xx=x+pad if s.align=='left' else x+ww/2 if s.align=='center' else x+ww-pad
            for line in lines:draw(xx,baseline,line);baseline-=size*1.14
        if demo:
            cv.setFillColor('#ffffff');cv.rect(0,0,w,16,fill=1,stroke=0);cv.setFillColor('#8b1515');cv.setFont('Helvetica-Bold',9);cv.drawCentredString(w/2,4,'DEMONSTRAÇÃO - dados fictícios')
        cv.showPage()
    cv.save();return out.getvalue()

def install(app,g):
    Base=g['Base'];ctx=g['context'];role=g['req_role'];get=g['get_record'];audit=g['add_audit'];admin={'owner','admin'};commercial=admin|{'manager','seller'}
    class Template(Base):
        __tablename__='sv_pdf_templates'
        id=Column(String,primary_key=True,default=g['ident']);org_id=Column(String,index=True,nullable=False);name=Column(String(100),nullable=False);pages=Column(Text,nullable=False);slots=Column(Text,nullable=False,default='[]');count=Column(String,nullable=False)
    Base.metadata.create_all(g['engine'])
    def find(d,u,tid):
        t=d.scalar(select(Template).where(Template.id==tid,Template.org_id==u.org_id))
        if not t:raise HTTPException(404,'Modelo não encontrado')
        return t
    def fixed_pages(t):return [i for i,p in enumerate(json.loads(t.pages),1) if p.get('fixed')]
    def review_required(slots,pages):
        keys={s['key'] for s in slots}
        return 'review' in keys or (any(p.get('reviewMode') for p in pages) and not {'client','price'}<=keys)
    def meta(t):
        slots=json.loads(t.slots);pages=json.loads(t.pages)
        return {'id':t.id,'name':t.name,'pageCount':int(t.count),'slots':slots,'fields':FIELDS,'fixedPages':fixed_pages(t),'reviewRequired':review_required(slots,pages)}
    def validated_slots(raw,count):
        try:slots=[Slot.model_validate(s) for s in raw]
        except Exception:raise HTTPException(422,'Mapeamento inválido.') from None
        if len(slots)>100 or any(s.page>count for s in slots):raise HTTPException(422,'Mapeamento fora das páginas disponíveis.')
        return slots
    def is_mapped(d,oid,tid):
        t=d.scalar(select(Template).where(Template.org_id==oid,Template.id==tid))
        return bool(t and json.loads(t.slots) and not review_required(json.loads(t.slots),json.loads(t.pages)))
    g['sv_template_is_mapped']=is_mapped
    def default_template(d,oid):
        policy=g['sv_proposal_policy'](d,oid)
        rows=d.scalars(select(Template).where(Template.org_id==oid).order_by(Template.name,Template.id)).all()
        ready=[t for t in rows if json.loads(t.slots) and not review_required(json.loads(t.slots),json.loads(t.pages))]
        return next((t for t in ready if t.id==policy.templateId),ready[0] if ready else None)
    g['sv_default_template']=default_template
    @app.get('/api/pdf-templates')
    def listing(c=Depends(ctx)):
        d,u,_=c;role(u,commercial)
        return [{'id':i,'name':n,'pageCount':int(p),'mapped':bool(json.loads(s)) and not review_required(json.loads(s),json.loads(pg)),'reviewRequired':review_required(json.loads(s),json.loads(pg))} for i,n,p,s,pg in d.execute(select(Template.id,Template.name,Template.count,Template.slots,Template.pages).where(Template.org_id==u.org_id).order_by(Template.name))]
    @app.post('/api/pdf-templates/inspect')
    def inspect(file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;role(u,admin)
        raw=file.file.read(MAX_FILE+1)
        pages=rasterize(raw)
        thumbs=[]
        for n,p in enumerate(pages,1):
            with Image.open(io.BytesIO(base64.b64decode(p['jpeg']))) as im:
                im.thumbnail((320,400))
                out=io.BytesIO();im.convert('RGB').save(out,'JPEG',quality=78)
                thumbs.append({'page':n,'jpeg':base64.b64encode(out.getvalue()).decode()})
        return Response(json.dumps({'pageCount':len(pages),'pages':thumbs}),media_type='application/json',headers={'Cache-Control':'private, no-store'})
    @app.post('/api/pdf-templates')
    def upload(file:UploadFile=File(...),name:str=Form(...),mapping:str=Form('[]'),mode:Literal['manual','smart','placeholders']=Form('manual'),selectedPages:str|None=Form(None),confirmFixed:bool=Form(False),reviewUnknown:bool=Form(False),c=Depends(ctx)):
        d,u,_=c;role(u,admin)
        if not name.strip() or len(name)>100:raise HTTPException(422,'Informe um nome de até 100 caracteres.')
        if d.scalar(select(func.count()).select_from(Template).where(Template.org_id==u.org_id))>=5:raise HTTPException(409,'Limite de cinco modelos por empresa.')
        raw=file.file.read(MAX_FILE+1)
        if not raw.startswith(b'%PDF-') or len(raw)>MAX_FILE:raise HTTPException(422,'Envie um PDF válido de até 11,9 MB.')
        selected=None
        review_items=[] if mode=='smart' and reviewUnknown else None
        if mode=='smart':
            if mapping!='[]':raise HTTPException(422,'Importação inteligente não usa mapeamento externo.')
            if selectedPages is not None:
                try:selected=json.loads(selectedPages)
                except (ValueError,TypeError):raise HTTPException(422,'Seleção de páginas inválida.') from None
                if not isinstance(selected,list):raise HTTPException(422,'Seleção de páginas inválida.')
            raw,suggested=infer_and_scrub(raw,selected,confirmFixed,review_items);mapping=json.dumps(suggested)
        if mode=='placeholders':
            raw,suggested=placeholder_pdf(raw);mapping=json.dumps(suggested)
        pages=rasterize(raw)
        if review_items is not None:
            pages[0]['reviewMode']=True
        if mode in ('smart','placeholders'):
            variable_pages={s['page'] for s in suggested}
            for n,p in enumerate(pages,1):
                if (selected is not None and n not in selected) or (selected is None and n not in variable_pages):p['fixed']=True
        try:slots=validated_slots(json.loads(mapping),len(pages))
        except (ValueError,TypeError):raise HTTPException(422,'Arquivo de mapeamento inválido.') from None
        t=Template(org_id=u.org_id,name=name.strip(),pages=json.dumps(pages),count=str(len(pages)),slots=json.dumps([s.model_dump() for s in slots]));d.add(t);d.flush();audit(d,u,u.org_id,'pdf_template.create',{'id':t.id});d.commit();result=meta(t)
        if review_items is not None:result['reviewItems']=review_items
        return Response(json.dumps(result,ensure_ascii=False),media_type='application/json',headers={'Cache-Control':'private, no-store'})
    @app.get('/api/pdf-templates/variables')
    def variables(c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return {k:FIELDS[v] for k,v in PLACEHOLDERS.items()}
    @app.get('/api/pdf-templates/{tid}')
    def details(tid:str,c=Depends(ctx)):
        d,u,_=c;role(u,commercial);return meta(find(d,u,tid))
    @app.get('/api/pdf-templates/{tid}/page/{n}')
    def page_image(tid:str,n:int,c=Depends(ctx)):
        d,u,_=c;role(u,admin);t=find(d,u,tid)
        if not 1<=n<=int(t.count):raise HTTPException(404,'Página não encontrada')
        return Response(base64.b64decode(json.loads(t.pages)[n-1]['jpeg']),media_type='image/jpeg',headers={'Cache-Control':'private, no-store'})
    @app.put('/api/pdf-templates/{tid}')
    def save(tid:str,body:Mapping,c=Depends(ctx)):
        d,u,_=c;role(u,admin);t=find(d,u,tid)
        slots=validated_slots([s.model_dump() for s in body.slots],int(t.count))
        if any(s.page in fixed_pages(t) for s in slots):raise HTTPException(422,'As páginas fixas não podem receber campos. Reimporte o PDF para alterar a seleção.')
        t.name=body.name.strip() or t.name;t.slots=json.dumps([s.model_dump() for s in slots]);audit(d,u,u.org_id,'pdf_template.update',{'id':t.id});d.commit();return meta(t)
    @app.delete('/api/pdf-templates/{tid}')
    def remove(tid:str,c=Depends(ctx)):
        d,u,_=c;role(u,admin);t=find(d,u,tid);d.delete(t);audit(d,u,u.org_id,'pdf_template.delete',{'id':tid});d.commit();return {'ok':True}
    def document(t,values,body,demo=False):
        return Response(render(json.loads(t.pages),[Slot.model_validate(s) for s in json.loads(t.slots)],values,body.custom,demo),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="proposta-personalizada.pdf"','Cache-Control':'private, no-store'})
    @app.post('/api/pdf-templates/{tid}/preview')
    def preview(tid:str,body:Generate,c=Depends(ctx)):
        d,u,_=c;role(u,admin);t=find(d,u,tid)
        values={'client':'Cliente de exemplo','phone':'(81) 99999-0000','email':'cliente@exemplo.com','seller':'Vendedor exemplo','connection':'Monofásico','moduleWarranty':'10 anos','inverterWarranty':'10 anos','area':'28 m²','company':'Empresa exemplo','city':'Recife / PE','address':'Rua de exemplo, 100','consumption':'600 kWh/mês','kwp':'5,50 kWp','generation':'594 kWh/mês','panels':'10','modules':'10 × Módulo 550 W','inverters':'1 × Inversor 5 kW','roof':'Cerâmico','price':'R$ 25.000,00','payment':'Condições ilustrativas','date':'01/01/2026'}
        return document(t,values,body,True)
    def render_company(d,t,rec,custom):
        oid=rec.org_id;rid=rec.id;p=json.loads(rec.body);client={'name':p.get('clientName'),'phone':p.get('recipientPhone')} if p.get('externalService') else json.loads(get(d,oid,'leads',p['leadId']).body);org=d.get(g['Org'],oid)
        owner=client.get('owner');seller=''
        if owner:
            User=g['User'];match=d.scalar(select(User).where(User.org_id==oid, (User.id==str(owner))|(User.email==str(owner))|(User.name==str(owner))).limit(1));seller=match.name if match else ''
        values=proposal_values(p,client,g['v16_brand'](d,oid),org.name,seller,rec.created.strftime('%d/%m/%Y'),g['v17_snapshot'](d,oid,rid))
        return render(json.loads(t.pages),[Slot.model_validate(s) for s in json.loads(t.slots)],values,custom)
    g['sv_render_company_template']=render_company
    def render_proposal(d,u,tid,rid,body):
        role(u,commercial);t=find(d,u,tid);rec=get(d,u.org_id,'proposals',rid);g['v238_editable'](d,rec)
        return render_company(d,t,rec,body.custom)
    g['sv299_render_proposal_template']=render_proposal
    @app.post('/api/pdf-templates/{tid}/proposal/{rid}')
    def generate(tid:str,rid:str,body:Generate,original:bool=False,c=Depends(ctx)):
        d,u,_=c;raw=render_proposal(d,u,tid,rid,body)
        if not original:raw=g['sv444_append_finance'](d,u.org_id,rid,raw)
        return Response(raw,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="proposta-personalizada.pdf"','Cache-Control':'private, no-store'})
