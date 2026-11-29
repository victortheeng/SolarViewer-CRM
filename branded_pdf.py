"""Tenant-scoped proposal renderer. No internal costs or live supplier claims."""
import base64,io,math,re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image,KeepTogether
from PIL import Image as PILImage

def proposal_document(brand,company,p,client,snapshot,rid,day,demo=False,valid_until=None):
    def hexcolor(v,default):return colors.HexColor(v if isinstance(v,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',v) else default)
    primary=hexcolor(brand.get('color'),'#392263');secondary=hexcolor(brand.get('secondaryColor'),'#7652AC')
    def ink(c):
        lum=sum(w*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for w,x in zip((.2126,.7152,.0722),(c.red,c.green,c.blue)))
        return colors.black if lum>.179 else colors.white
    dark=colors.HexColor('#172238');muted=colors.HexColor('#526073');light=colors.HexColor('#EEF1F6')
    buf=io.BytesIO();w,h=A4;name=brand.get('displayName') or company;classic=brand.get('pdfStyle')=='classic'
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=100,bottomMargin=72,title=brand.get('pdfTitle') or 'Proposta comercial de energia solar',author=name)
    width=doc.width;story=[]
    def para(value,size=11,color=dark,bold=False,space=0,keep=False):
        style=ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.35,textColor=color,spaceAfter=space,splitLongWords=True,keepWithNext=keep)
        return Paragraph(escape(str(value if value is not None else '')).replace('\n','<br/>'),style)
    def sec(title):story.extend([Spacer(1,15),para(title,15,dark,True,7,True)])
    def number(v,default=0):
        try:
            n=float(v);return n if math.isfinite(n) else default
        except (TypeError,ValueError):return default
    def fmt(v,d=2):return f'{number(v):,.{d}f}'.translate(str.maketrans(',.','.,'))
    def brl(v):return 'R$ '+fmt(v)
    def table(rows,widths):
        t=Table(rows,colWidths=widths,hAlign='LEFT',repeatRows=0)
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,0),(-1,-1),[light,colors.white]),('LINEBELOW',(0,0),(-1,-1),.4,colors.HexColor('#DDE2EA'))]));story.append(t)
    def header(cv,doc):
        cv.saveState();cv.setFillColor(colors.white if classic else primary);cv.rect(0,h-78,w,78,fill=1,stroke=0);cv.setFillColor(secondary);cv.rect(0,h-80,w,3,fill=1,stroke=0)
        maxw=w-84;logo=brand.get('logo')
        if logo:
            try:cv.drawImage(ImageReader(io.BytesIO(base64.b64decode(logo))),w-132,h-65,width=90,height=47,preserveAspectRatio=True,anchor='c',mask='auto');maxw-=105
            except Exception:pass
        label=para(name,16,dark if classic else ink(primary),True);_,lh=label.wrap(maxw,55)
        if lh>49:label=para(name,11,dark if classic else ink(primary),True);_,lh=label.wrap(maxw,55)
        label.drawOn(cv,42,h-16-lh)
        cv.setStrokeColor(secondary);cv.line(42,59,w-42,59)
        cv.setFont('Helvetica',8);cv.setFillColor(muted);cv.drawString(42,44,('DEMONSTRAÇÃO' if demo else 'Proposta '+rid[:8])+'  |  '+day);cv.drawRightString(w-42,44,str(doc.page))
        cv.restoreState()
    if demo:story.append(para('DEMONSTRAÇÃO — dados fictícios, não enviar ao cliente.',10,muted,True,8))
    story.append(para(brand.get('pdfTitle') or 'Proposta comercial de energia solar',25,dark,True,10))
    story.append(para('Preparada para '+str(client.get('name') or 'Cliente'),14,muted,False,5))
    if valid_until:story.append(para('Emitida em '+day+'  |  Válida até '+valid_until,10,muted,False,12))
    if brand.get('intro'):story.append(para(brand['intro'],11,dark,False,12))
    hero=Table([[para('INVESTIMENTO',10,ink(primary),True),para('POTÊNCIA DO SISTEMA',10,ink(primary),True)],[para(brl(p.get('price')),23,ink(primary),True),para(fmt(p.get('kwp'))+' kWp',23,ink(primary),True)]],colWidths=[width/2]*2)
    hero.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),primary),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),14),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]));story.append(hero)
    if snapshot and any(snapshot.get(k) for k in ('systemType','phases','deliveryCity','roofType')):
        sec('Características do projeto');table([[para(k,10,muted),para(snapshot[key],11,dark,True)] for k,key in [('Sistema','systemType'),('Rede elétrica','phases'),('Local de instalação','deliveryCity'),('Estrutura','roofType')] if snapshot.get(key)], [width*.35,width*.65])
    sec('Seu sistema fotovoltaico');table([[para(k,10,muted),para(v,11,dark,True)] for k,v in [('Quantidade de módulos',p.get('panels') or 'Não informado'),('Modelo de módulo',p.get('moduleModel') or 'Não informado'),('Inversor',p.get('inverter') or 'Não informado')]], [width*.35,width*.65])
    if brand.get('showGeneration',True):
        gen=max(0,number(p.get('kwp')))*max(0,min(10,number(p.get('hsp'),4.3)))*30*(1-max(0,min(.8,number(p.get('losses'),.2))))
        consumption=max(0,number(p.get('consumption')));savings=min(gen,consumption)*max(0,number(p.get('tariff')))
        sec('Estimativas de desempenho');rows=[('Geração mensal indicativa',fmt(gen,0)+' kWh'),('Economia bruta indicativa',brl(savings)+'/mês' if consumption else 'Consumo não informado')]
        if savings>0:rows.append(('Retorno simples indicativo',fmt(number(p.get('price'))/savings/12,1)+' anos'))
        metrics=Table([[para(k,10,muted,True) for k,v in rows],[para(v,16,dark,True) for k,v in rows]],colWidths=[width/len(rows)]*len(rows),hAlign='LEFT');metrics.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),light),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10),('LINEBEFORE',(1,0),(-1,-1),1,colors.white)]));story.append(metrics)
    if brand.get('showEquipment',True) and snapshot and snapshot.get('items'):
        sec('Equipamentos selecionados')
        for item in snapshot['items']:
            content=[para(item.get('name','Equipamento'),12,dark,True),para('Quantidade: '+str(item.get('quantity',''))+'  |  '+str(item.get('model') or ''),10,muted)]
            image=None
            if brand.get('showPhotos',True) and item.get('photo'):
                try:
                    raw=io.BytesIO(base64.b64decode(item['photo']));im=PILImage.open(raw);iw,ih=im.size;raw.seek(0);scale=min(65/iw,55/ih);image=Image(raw,iw*scale,ih*scale)
                except Exception:pass
            row=Table([[image,content]] if image else [[content]],colWidths=[80,width-80] if image else [width]);row.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'MIDDLE'),('BOTTOMPADDING',(0,0),(-1,-1),10),('LINEBELOW',(0,0),(-1,-1),.5,light)]));story.append(row)
        story.append(para('Disponibilidade sujeita a confirmação. A proposta não reserva estoque.',9,muted,False,6))
    if brand.get('showPayment',True) and p.get('paymentTerms'):
        sec('Condições de pagamento');table([[para(p['paymentTerms'],12,dark,True)]],[width])
    if brand.get('guarantees'):
        sec('Garantias e informações adicionais');story.append(para(brand['guarantees']))
    if p.get('notes'):sec('Observações comerciais');story.append(para(p['notes']))
    sec('Informações importantes');story.append(para('Estimativas comerciais simplificadas, sujeitas à irradiação, consumo, tarifa, regras de compensação e validação técnica. Não constituem garantia de geração ou economia.',9,muted))
    if brand.get('contact') or brand.get('footer'):
        sec('Contato');story.append(para(brand.get('contact','')));story.append(para(brand.get('footer',''),10,muted))
    doc.build(story,onFirstPage=header,onLaterPages=header);buf.seek(0);return buf
