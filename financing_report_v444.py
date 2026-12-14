"""Customer-safe financing attachment. Original proposal pages are not regenerated."""
import io,re,base64
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether,Image
from reportlab.lib.utils import ImageReader

def make_report(x,offers,snap,brand,org_name,title):
    def col(value,default):
        return colors.HexColor(value if re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)) else default)
    # Use the document identity first, then company CRM identity if no document brand was set.
    primary=col(brand.get('color') or brand.get('crmColor'),'#4B287D')
    secondary=col(brand.get('secondaryColor') or brand.get('crmSecondaryColor'),primary.hexval().replace('0x','#'))
    def tint(c,f=.08):
        return colors.Color(1-f+f*c.red,1-f+f*c.green,1-f+f*c.blue)
    def lum(c):
        def linear(v):return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
        return sum(w*linear(v) for w,v in zip((.2126,.7152,.0722),(c.red,c.green,c.blue)))
    header_ink=colors.HexColor('#152032') if lum(primary)>.179 else colors.white
    accent_text=primary if lum(primary)<.18 else colors.Color(primary.red*.45,primary.green*.45,primary.blue*.45)
    muted=colors.HexColor('#596579');ink=colors.HexColor('#152032');line=tint(primary,.24);light=tint(primary,.055)
    heading=ParagraphStyle('heading',fontSize=23,leading=28,textColor=ink,fontName='Helvetica-Bold')
    section=ParagraphStyle('section',fontSize=13,leading=17,textColor=accent_text,fontName='Helvetica-Bold')
    body=ParagraphStyle('body',fontSize=10,leading=14,textColor=ink)
    small=ParagraphStyle('small',fontSize=9,leading=12,textColor=muted)
    white=ParagraphStyle('white',fontSize=10,leading=14,textColor=header_ink,fontName='Helvetica-Bold')
    p=lambda v,style=body:Paragraph(escape(str(v if v is not None else '—')),style)
    money=lambda v:'R$ '+f'{float(v or 0):,.2f}'.replace(',','_').replace('.',',').replace('_','.')
    def table(rows,widths,header=False):
        t=Table(rows,colWidths=widths,repeatRows=1 if header else 0,hAlign='LEFT')
        rules=[('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,0),(-1,-1),[light,colors.white]),('BOX',(0,0),(-1,-1),.6,line)]
        if header:rules.extend([('BACKGROUND',(0,0),(-1,0),primary),('LINEBELOW',(0,0),(-1,0),2,secondary)])
        else:rules.extend([('BACKGROUND',(0,0),(-1,-1),tint(primary,.075)),('TOPPADDING',(0,0),(-1,0),12),('BOTTOMPADDING',(0,0),(-1,0),2),('TOPPADDING',(0,1),(-1,1),2),('BOTTOMPADDING',(0,-1),(-1,-1),12)])
        t.setStyle(TableStyle(rules));return t
    width=483
    story=[]
    name=brand.get('displayName') or brand.get('crmDisplayName') or org_name
    logo=brand.get('logo') or brand.get('crmLogo')
    if isinstance(logo,str) and logo:
        try:
            # The saved brand normally stores raw base64, not a data URL.
            data=base64.b64decode(logo.split(',',1)[1] if logo.startswith('data:image/') and ',' in logo else logo,validate=True)
            if len(data)<5*1024*1024:
                w,h=ImageReader(io.BytesIO(data)).getSize();scale=min(140/w,44/h)
                img=Image(io.BytesIO(data),width=w*scale,height=h*scale);img.hAlign='LEFT';story.extend([img,Spacer(1,9)])
        except Exception:pass
    story.extend([p(name,small),Spacer(1,7),p(title or 'Relatório de financiamento solar',heading),Spacer(1,7),p('Condições aprovadas • '+str(x.get('clientName','Cliente')),section),Spacer(1,18)])
    story.append(table([[p('Valor da proposta',small),p('Potência',small),p('Módulos',small)],[p(money(x.get('requestedAmount')),section),p(f"{float(snap.get('kwp') or 0):.2f} kWp".replace('.',','),section),p(str(snap.get('panels') or 0)+' placas',section)]],[193,145,145]))
    story.append(Spacer(1,20))
    for o in offers:
        rows=[[p('Parcelamento',white),p('Valor mensal',white)]]
        for t in o.get('terms',[]):rows.append([p(str(t['installments'])+'x'),p(money(t['installmentValue']),section)])
        facts=table([[p('Crédito aprovado',small),p('Entrada líquida',small),p('Carência',small)],[p(money(o['amount']),section),p(money(o['entry']),section),p(str(o['graceDays'])+' dias',section)]],[174,174,135])
        block=[p(o['bank'],section),Spacer(1,8),facts]
        if o.get('entryDiscount'):block.extend([Spacer(1,5),p('Desconto na entrada: '+money(o['entryDiscount']),small)])
        block.extend([Spacer(1,10),table(rows,[220,263],True),Spacer(1,18)])
        story.append(KeepTogether(block))
    # Internal free-text can contain personal data. Do not include it in customer documents.
    story.extend([p('Condições informadas pelas instituições financeiras, sujeitas à validade e confirmação do banco. Este relatório não substitui o contrato bancário.',small)])
    def footer(canvas,doc):
        canvas.saveState();w,h=A4
        canvas.setFillColor(primary);canvas.rect(0,h-8,w,8,stroke=0,fill=1)
        canvas.setFillColor(secondary);canvas.rect(w*.72,h-8,w*.28,8,stroke=0,fill=1)
        canvas.setStrokeColor(line);canvas.line(50,45,w-50,45)
        canvas.setFillColor(muted);canvas.setFont('Helvetica',8);canvas.drawString(50,32,'Condições de financiamento solar');canvas.drawRightString(w-50,32,str(doc.page));canvas.restoreState()
    buf=io.BytesIO();SimpleDocTemplate(buf,pagesize=A4,rightMargin=50,leftMargin=50,topMargin=40,bottomMargin=60,title=title or 'Relatório de financiamento solar',author=name).build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()
