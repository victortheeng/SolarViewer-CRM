"""Compact tenant-scoped commercial PDF. No internal costs."""
import base64,io,math,re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,Image,KeepTogether,Flowable
from PIL import Image as PILImage

def proposal_document(brand,company,p,client,snapshot,rid,day,demo=False,valid_until=None):
    def col(v,default):return colors.HexColor(v if isinstance(v,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',v) else default)
    primary=col(brand.get('color'),'#4B287D');secondary=col(brand.get('secondaryColor'),'#9570DE')
    def ink(c):
        lum=sum(a*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for a,x in zip((.2126,.7152,.0722),(c.red,c.green,c.blue)))
        return colors.black if lum>.179 else colors.white
    dark=colors.HexColor('#231C32');muted=colors.HexColor('#655D73');line=colors.HexColor('#E8E3EF')
    tint=colors.Color(.93+.07*primary.red,.93+.07*primary.green,.93+.07*primary.blue)
    buf=io.BytesIO();w,h=A4;name=brand.get('displayName') or company;snapshot=snapshot or {};service_only=snapshot.get('proposalType')=='services'
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=34,rightMargin=34,topMargin=85,bottomMargin=46,title=brand.get('pdfTitle') or 'Proposta comercial de energia solar',author=name)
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
    def title(t):story.extend([Spacer(1,13),para(t,13,dark,True),Spacer(1,5)])
    def table(rows,widths,style=(),radius=None):
        t=Table(rows,colWidths=widths,hAlign='LEFT',cornerRadii=radius)
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),*style]))
        return t
    def card(label,value,c=primary):
        return [para(label,8,muted,True),Spacer(1,6),para(value,20,c,True)]
    class SolarMark(Flowable):
        def __init__(self):super().__init__();self.width=75;self.height=52
        def draw(self):
            cv=self.canv;cv.setStrokeColor(ink(primary));cv.setLineWidth(.8);cv.saveState();cv.translate(9,4);cv.transform(1,0,.35,1,0,0)
            cv.roundRect(0,0,47,28,2,fill=0,stroke=1)
            for x in (12,24,36):cv.line(x,0,x,28)
            for y in (9,18):cv.line(0,y,47,y)
            cv.restoreState();cv.setStrokeColor(ink(primary));cv.circle(59,40,6,stroke=1,fill=0)
            for j in range(8):
                a=j*math.pi/4;cv.line(59+9*math.cos(a),40+9*math.sin(a),59+12*math.cos(a),40+12*math.sin(a))
    def header(cv,d):
        cv.saveState()
        cv.setFillColor(primary);cv.rect(0,h-5,w,5,fill=1,stroke=0);cv.setFillColor(secondary);cv.rect(w-112,h-5,112,5,fill=1,stroke=0)
        x=34
        if brand.get('logo'):
            try:
                img=ImageReader(io.BytesIO(base64.b64decode(brand['logo'])));iw,ih=img.getSize()
                scale=min(64/iw,34/ih);cv.drawImage(img,34+(64-iw*scale)/2,h-55+(34-ih*scale)/2,iw*scale,ih*scale,mask='auto');x=110
            except Exception:pass
        label=para(name,18,dark,True);_,lh=label.wrap(w-x-145,45)
        if lh>42:label=para(name,12,dark,True);_,lh=label.wrap(w-x-145,45)
        label.drawOn(cv,x,h-39-lh/2)
        cv.setFillColor(tint);cv.roundRect(w-140,h-52,106,25,12,fill=1,stroke=0)
        cv.setFillColor(primary);cv.setFont('Helvetica-Bold',8);cv.drawCentredString(w-87,h-43,'ENERGIA SOLAR')
        cv.setStrokeColor(line);cv.line(34,h-68,w-34,h-68);cv.line(34,35,w-34,35);cv.setFillColor(muted);cv.setFont('Helvetica',8)
        cv.drawString(34,23,('DEMONSTRAÇÃO' if demo else 'Proposta '+rid[:8])+'  |  '+day);cv.drawRightString(w-34,23,str(d.page));cv.restoreState()
    if demo:story.append(para('DEMONSTRAÇÃO — dados fictícios',8,muted,True));gap(4)
    story.append(para('PROPOSTA COMERCIAL',8,primary,True));gap(5)
    story.append(para(('Proposta de serviços' if service_only else (brand.get('pdfTitle') or 'Sua energia. Seu próximo passo.')),27,dark,True));gap(4)
    story.append(para(('Escopo e condições comerciais' if service_only else (brand.get('pdfSubtitle') or 'Solução fotovoltaica personalizada')),10,muted));gap(10)
    story.append(table([[ [para('PREPARADA PARA',8,muted,True),Spacer(1,3),para(client.get('name') or 'Cliente',14,dark,True)], [para('CONSULTOR COMERCIAL',8,muted,True),Spacer(1,3),para(p.get('sellerName') or snapshot.get('sellerName') or 'Não informado',11,dark,True)] ]],[width*.55,width*.45],[('LINEBELOW',(0,0),(-1,-1),.6,line)]))
    if client.get('phone'):story.append(para('Contato: '+str(client['phone']),8,muted))
    if service_only and client.get('city'):story.append(para('Cidade: '+str(client['city']),8,muted))
    if valid_until:story.append(para('Válida até '+valid_until,8,muted))
    if brand.get('intro'):gap(5);story.append(para(brand['intro'],9))
    gap(13)
    price_content=[para('INVESTIMENTO TOTAL',9,ink(primary),True),Spacer(1,5),para(brl(p.get('customerTotal',p.get('price'))),34,ink(primary),True)]
    if brand.get('showPayment',True) and p.get('paymentTerms'):price_content.extend([Spacer(1,7),para(p['paymentTerms'],10,ink(primary))])
    story.append(table([[price_content,SolarMark()]],[width-100,100],[('BACKGROUND',(0,0),(-1,-1),primary),('TOPPADDING',(0,0),(-1,-1),15),('BOTTOMPADDING',(0,0),(-1,-1),15),('LEFTPADDING',(0,0),(0,0),17),('VALIGN',(0,0),(-1,-1),'MIDDLE')],[13,13,13,13]))
    gap(10)
    if not service_only:
        from proposal_policy import proposal_technical_values
        kwp,gen=proposal_technical_values(p,snapshot)
        metrics=[card('POTÊNCIA INSTALADA',fmt(kwp)+' kWp' if kwp is not None else '—'),card('CONSUMO MENSAL',fmt(p.get('consumption'),0)+' kWh' if p.get('consumption') is not None else '—')]
        if brand.get('showGeneration',True):metrics.append(card('Geração mensal estimada',fmt(gen,0)+' kWh' if gen is not None else '—'))
        widths=[width/len(metrics)]*len(metrics)
        story.append(table([metrics],widths,[('BACKGROUND',(0,0),(-1,-1),tint),('INNERGRID',(0,0),(-1,-1),2,colors.white),('TOPPADDING',(0,0),(-1,-1),12),('BOTTOMPADDING',(0,0),(-1,-1),12)],[10,10,10,10]))
        title(brand.get('systemTitle') or 'Dados do sistema')
        details=[('Sistema',snapshot.get('systemType')),('Conexão',snapshot.get('phases')),('Local',snapshot.get('deliveryCity')),('Telhado',snapshot.get('roofType')),('Área necessária',fmt(p['installationArea'],1)+' m²' if p.get('installationArea') else None)]
        details=[(k,v) for k,v in details if v]
        if details:
            cells=[[para(k.upper(),8,muted,True),Spacer(1,3),para(v,10,dark,True)] for k,v in details]
            rows=[cells[i:i+2]+([''] if len(cells[i:i+2])==1 else []) for i in range(0,len(cells),2)]
            story.append(table(rows,[width/2]*2,[('LINEBELOW',(0,0),(-1,-1),.5,line)]))
        title('Equipamentos fornecidos')
        from proposal_policy import equipment_rows,short_equipment
        items=equipment_rows(snapshot.get('items') or [])
        if brand.get('showEquipment',True) and items:
            for item in items:
                content=[para(short_equipment(item),10,dark,True)]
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
        if p.get('technicalReviewRequired'):story.append(para('Kit próprio informado pelo emissor. Dimensionamento e compatibilidade sujeitos à validação técnica antes da instalação.',8,muted))
        if brand.get('showIncluded',True):
            title('Itens inclusos');story.append(table([[para(brand.get('includedText') or 'Estrutura, materiais elétricos, projeto, homologação e instalação, conforme escopo contratado.',10)]],[width],[('BACKGROUND',(0,0),(-1,-1),tint),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)],[8,8,8,8]))
    if snapshot.get('services'):
        title('Serviços contratados')
        for s in snapshot['services']:
            story.append(table([[para(s['name'],10,dark,True),para(str(s['quantity'])+' × '+s['unit'],9),para(brl(s['total']),10,primary,True)]],[width*.55,width*.22,width*.23],[('LINEBELOW',(0,0),(-1,-1),.5,line)]))
    if service_only and snapshot.get('materials'):
        title('Materiais específicos')
        for s in snapshot['materials']:
            story.append(table([[para(s['name'],10,dark,True),para(str(s['quantity'])+' × '+s['unit'],9),para(brl(s['total']),10,primary,True)]],[width*.55,width*.22,width*.23],[('LINEBELOW',(0,0),(-1,-1),.5,line)]))
    if brand.get('showNextSteps',True) and brand.get('nextSteps'):
        title(brand.get('investmentTitle') or 'Próximos passos');story.append(para(brand['nextSteps'],9))
    if p.get('notes'):title('Observações');story.append(para(p['notes'],9))
    if brand.get('contact') or brand.get('footer'):
        gap(8);story.append(para(' · '.join(filter(None,[brand.get('contact'),brand.get('footer')])),9,muted))
    gap(6);story.append(para(('Disponibilidade e condições conforme proposta e contrato.' if service_only else 'Geração estimada sujeita às condições locais e à validação técnica. Disponibilidade e condições conforme proposta e contrato.'),8,muted))
    doc.build(story,onFirstPage=header,onLaterPages=header);buf.seek(0);return buf
