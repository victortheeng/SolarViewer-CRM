"""Compact tenant-scoped commercial PDF. No internal costs."""
import base64,io,math,re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image,KeepTogether
from PIL import Image as PILImage

def proposal_document(brand,company,p,client,snapshot,rid,day,demo=False,valid_until=None):
    def col(v,default):return colors.HexColor(v if isinstance(v,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',v) else default)
    primary=col(brand.get('color'),'#4B287D');secondary=col(brand.get('secondaryColor'),'#9570DE')
    def ink(c):
        lum=sum(a*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for a,x in zip((.2126,.7152,.0722),(c.red,c.green,c.blue)))
        return colors.black if lum>.179 else colors.white
    dark=colors.HexColor('#231C32');muted=colors.HexColor('#655D73');line=colors.HexColor('#E8E3EF')
    tint=colors.Color(.96+.04*primary.red,.96+.04*primary.green,.96+.04*primary.blue)
    buf=io.BytesIO();w,h=A4;name=brand.get('displayName') or company;snapshot=snapshot or {}
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=34,rightMargin=34,topMargin=83,bottomMargin=45,title=brand.get('pdfTitle') or 'Proposta comercial de energia solar',author=name)
    width=doc.width;story=[]
    def para(v,size=10,c=dark,bold=False):
        return Paragraph(escape(str(v if v is not None else '')).replace('\n','<br/>'),ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.24,textColor=c,splitLongWords=True))
    def number(v,default=0):
        try:
            n=float(v);return n if math.isfinite(n) else default
        except (ValueError,TypeError):return default
    def fmt(v,d=2):return f'{number(v):,.{d}f}'.translate(str.maketrans(',.','.,'))
    def brl(v):return 'R$ '+fmt(v)
    def gap(n=8):story.append(Spacer(1,n))
    def title(t):story.extend([Spacer(1,10),para(t,12,primary,True),Spacer(1,5)])
    def table(rows,widths,style=()):
        t=Table(rows,colWidths=widths,hAlign='LEFT')
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),*style]))
        return t
    def card(label,value,c=primary):
        return [para(label,8,muted,True),Spacer(1,4),para(value,17,c,True)]
    def header(cv,d):
        cv.saveState()
        cv.setFillColor(primary);cv.rect(0,h-67,w,67,fill=1,stroke=0)
        cv.setFillColor(secondary);path=cv.beginPath();path.moveTo(w-150,h);path.lineTo(w,h);path.lineTo(w,h-67);path.lineTo(w-95,h-67);path.close();cv.drawPath(path,fill=1,stroke=0)
        x=34
        if brand.get('logo'):
            try:
                img=ImageReader(io.BytesIO(base64.b64decode(brand['logo'])));iw,ih=img.getSize()
                scale=min(72/iw,36/ih);cv.setFillColor(colors.white);cv.roundRect(34,h-53,80,40,6,fill=1,stroke=0);cv.drawImage(img,38+(72-iw*scale)/2,h-51+(36-ih*scale)/2,iw*scale,ih*scale,mask='auto');x=124
            except Exception:pass
        label=para(name,17,ink(primary),True);_,lh=label.wrap(w-x-125,45)
        if lh>42:label=para(name,11,ink(primary),True);_,lh=label.wrap(w-x-125,45)
        label.drawOn(cv,x,h-33-lh/2)
        cv.setFillColor(ink(secondary));cv.setFont('Helvetica-Bold',8);cv.drawRightString(w-24,h-35,'PROPOSTA SOLAR')
        cv.setStrokeColor(line);cv.line(34,35,w-34,35);cv.setFillColor(muted);cv.setFont('Helvetica',8)
        cv.drawString(34,23,('DEMONSTRAÇÃO' if demo else 'Proposta '+rid[:8])+'  |  '+day);cv.drawRightString(w-34,23,str(d.page));cv.restoreState()
    if demo:story.append(para('DEMONSTRAÇÃO — dados fictícios',8,muted,True));gap(4)
    story.append(para(brand.get('pdfTitle') or 'Sua proposta de energia solar',23,dark,True))
    story.append(para(brand.get('pdfSubtitle') or 'Solução fotovoltaica personalizada',10,muted));gap(10)
    story.append(table([[ [para('PREPARADA PARA',8,muted,True),para(client.get('name') or 'Cliente',14,dark,True)], [para('CONSULTOR COMERCIAL',8,muted,True),para(p.get('sellerName') or snapshot.get('sellerName') or 'Não informado',11,dark,True)] ]],[width*.55,width*.45],[('BACKGROUND',(0,0),(-1,-1),tint),('LINEBEFORE',(1,0),(1,0),1,line)]))
    if valid_until:story.append(para('Validade da proposta: '+valid_until,8,muted))
    if brand.get('intro'):gap(5);story.append(para(brand['intro'],9))
    gap(10)
    metrics=[card('POTÊNCIA INSTALADA',fmt(p.get('kwp'))+' kWp'),card('CONSUMO MENSAL',fmt(p.get('consumption'),0)+' kWh' if p.get('consumption') is not None else '—')]
    gen=max(0,number(p.get('kwp')))*max(0,min(10,number(p.get('hsp'),4.3)))*30*(1-max(0,min(.8,number(p.get('losses'),.2))))
    if brand.get('showGeneration',True):metrics.append(card('Geração mensal estimada',fmt(gen,0)+' kWh'))
    story.append(table([metrics],[width/len(metrics)]*len(metrics),[('BACKGROUND',(0,0),(-1,-1),tint),('BOX',(0,0),(-1,-1),.6,line),('INNERGRID',(0,0),(-1,-1),.6,line)]))
    title(brand.get('systemTitle') or 'Dados do sistema')
    details=[('Sistema',snapshot.get('systemType')),('Conexão',snapshot.get('phases')),('Local',snapshot.get('deliveryCity')),('Telhado',snapshot.get('roofType')),('Área necessária',fmt(p['installationArea'],1)+' m²' if p.get('installationArea') else None)]
    details=[(k,v) for k,v in details if v]
    if details:
        story.append(table([[para(k,8,muted,True),para(v,10,dark,True)] for k,v in details],[width*.29,width*.71],[('LINEBELOW',(0,0),(-1,-1),.4,line)]))
    title('Equipamentos fornecidos')
    items=snapshot.get('items') or []
    if brand.get('showEquipment',True) and items:
        for item in items:
            content=[para(item.get('name') or 'Equipamento',10,dark,True),para(str(item.get('model') or ''),8,muted)]
            photo=None
            if brand.get('showPhotos',True) and item.get('photo'):
                try:
                    raw=io.BytesIO(base64.b64decode(item['photo']));iw,ih=PILImage.open(raw).size;raw.seek(0);scale=min(42/iw,34/ih);photo=Image(raw,iw*scale,ih*scale)
                except Exception:pass
            qty=para(str(item.get('quantity',''))+' un.',10,primary,True)
            story.append(table([[photo,content,qty]] if photo else [[content,qty]],[50,width-110,60] if photo else [width-60,60],[('LINEBELOW',(0,0),(-1,-1),.4,line),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
    else:
        for k,v in [('Módulos',p.get('moduleModel')),('Quantidade de módulos',p.get('panels')),('Inversor',p.get('inverter'))]:
            if v:story.append(table([[para(k,9,muted),para(v,10,dark,True)]],[width*.35,width*.65],[('LINEBELOW',(0,0),(-1,-1),.4,line)]))
    if brand.get('showIncluded',True):
        title('Itens inclusos');story.append(para(brand.get('includedText') or 'Estrutura, materiais elétricos, projeto, homologação e instalação, conforme escopo contratado.',9))
    gap(12)
    price=table([[ [para('INVESTIMENTO TOTAL',9,ink(primary),True),Spacer(1,5),para(brl(p.get('price')),29,ink(primary),True)], [para('CONDIÇÕES DE PAGAMENTO',9,ink(primary),True),Spacer(1,5),para(p.get('paymentTerms') or 'A combinar',11,ink(primary))] if brand.get('showPayment',True) else '']],[width*.52,width*.48],[('BACKGROUND',(0,0),(-1,-1),primary),('TOPPADDING',(0,0),(-1,-1),13),('BOTTOMPADDING',(0,0),(-1,-1),13)])
    story.append(KeepTogether([price]))
    if brand.get('showNextSteps',True) and brand.get('nextSteps'):
        title(brand.get('investmentTitle') or 'Próximos passos');story.append(para(brand['nextSteps'],9))
    if p.get('notes'):title('Observações');story.append(para(p['notes'],9))
    if brand.get('contact') or brand.get('footer'):
        gap(8);story.append(para(' · '.join(filter(None,[brand.get('contact'),brand.get('footer')])),9,muted))
    gap(6);story.append(para('Geração estimada sujeita às condições locais e à validação técnica. Disponibilidade e condições conforme proposta e contrato.',8,muted))
    doc.build(story,onFirstPage=header,onLaterPages=header);buf.seek(0);return buf
