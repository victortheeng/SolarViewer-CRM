"""Customer-safe financing attachment. Original proposal pages are not regenerated."""
import io,re,base64
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether,Image
from reportlab.lib.utils import ImageReader

def make_report(x,offers,snap,brand,org_name,title):
    color=brand.get('color','#4B287D')
    primary=colors.HexColor(color if re.fullmatch(r'#[0-9a-fA-F]{6}',str(color)) else '#4B287D')
    muted=colors.HexColor('#596579');ink=colors.HexColor('#152032');line=colors.HexColor('#E3E8EF');light=colors.HexColor('#F3F6FA')
    heading=ParagraphStyle('heading',fontSize=22,leading=26,textColor=primary,fontName='Helvetica-Bold')
    section=ParagraphStyle('section',fontSize=13,leading=17,textColor=ink,fontName='Helvetica-Bold')
    body=ParagraphStyle('body',fontSize=10,leading=14,textColor=ink)
    small=ParagraphStyle('small',fontSize=9,leading=12,textColor=muted)
    white=ParagraphStyle('white',fontSize=10,leading=14,textColor=colors.white,fontName='Helvetica-Bold')
    p=lambda v,style=body:Paragraph(escape(str(v if v is not None else '—')),style)
    money=lambda v:'R$ '+f'{float(v or 0):,.2f}'.replace(',','_').replace('.',',').replace('_','.')
    def table(rows,widths,header=False):
        t=Table(rows,colWidths=widths,repeatRows=1 if header else 0,hAlign='LEFT')
        rules=[('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,0),(-1,-1),[light,colors.white]),('LINEBELOW',(0,-1),(-1,-1),.5,line)]
        if header:rules.append(('BACKGROUND',(0,0),(-1,0),primary))
        t.setStyle(TableStyle(rules));return t
    width=495
    story=[]
    logo=brand.get('logo')
    if isinstance(logo,str) and logo.startswith('data:image/') and ',' in logo:
        try:
            data=base64.b64decode(logo.split(',',1)[1],validate=True)
            if len(data)<5*1024*1024:
                w,h=ImageReader(io.BytesIO(data)).getSize();scale=min(150/w,48/h)
                img=Image(io.BytesIO(data),width=w*scale,height=h*scale);img.hAlign='LEFT';story.extend([img,Spacer(1,8)])
        except Exception:pass
    story.extend([p(brand.get('displayName') or org_name,small),Spacer(1,8),p(title or 'Relatório de financiamento solar',heading),Spacer(1,6),p('Condições aprovadas • '+str(x.get('clientName','Cliente')),section),Spacer(1,16)])
    story.append(table([[p('Valor da proposta',small),p('Potência',small),p('Módulos',small)],[p(money(x.get('requestedAmount')),section),p(f"{float(snap.get('kwp') or 0):.2f} kWp".replace('.',','),section),p(str(snap.get('panels') or 0)+' placas',section)]],[195,150,150]))
    story.append(Spacer(1,18))
    for o in offers:
        rows=[[p('Parcelamento',white),p('Valor mensal',white)]]
        for t in o.get('terms',[]):rows.append([p(str(t['installments'])+'x'),p(money(t['installmentValue']),section)])
        facts=table([[p('Crédito aprovado',small),p('Entrada líquida',small),p('Carência',small)],[p(money(o['amount']),section),p(money(o['entry']),section),p(str(o['graceDays'])+' dias',section)]],[175,175,145])
        block=[p(o['bank'],section),Spacer(1,7),facts]
        if o.get('entryDiscount'):block.extend([Spacer(1,5),p('Desconto na entrada: '+money(o['entryDiscount']),small)])
        block.extend([Spacer(1,7),table(rows,[220,275],True),Spacer(1,15)])
        story.append(KeepTogether(block))
    # Internal free-text can contain personal data. Do not include it in customer documents.
    story.extend([p('Condições informadas pelas instituições financeiras, sujeitas à validade e confirmação do banco. Este relatório não substitui o contrato bancário.',small)])
    def footer(canvas,doc):
        canvas.saveState();canvas.setStrokeColor(line);canvas.line(50,45,545,45);canvas.setFillColor(muted);canvas.setFont('Helvetica',8);canvas.drawString(50,32,'Condições de financiamento solar');canvas.drawRightString(545,32,str(doc.page));canvas.restoreState()
    buf=io.BytesIO();SimpleDocTemplate(buf,pagesize=A4,rightMargin=50,leftMargin=50,topMargin=45,bottomMargin=60).build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()
