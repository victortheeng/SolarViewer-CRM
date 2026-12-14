"""Customer-safe financing attachment. Original proposal pages are not regenerated."""
import io,re,base64
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image,ImageChops

def _logo_image(value):
    """Trim only outer transparent or near-white padding; preserve aspect ratio."""
    if not isinstance(value,str) or not value:return None
    try:
        raw=base64.b64decode(value.split(',',1)[1] if value.startswith('data:image/') and ',' in value else value,validate=True)
        if len(raw)>5*1024*1024:return None
        with Image.open(io.BytesIO(raw)) as src:
            if src.width*src.height>4000000:return None
            im=src.convert('RGBA')
        alpha=im.getchannel('A')
        if alpha.getextrema()[0]<250:
            bounds=alpha.point(lambda v:255 if v>12 else 0).getbbox()
        else:
            rgb=im.convert('RGB')
            # Only crop a white canvas; don't remove an intentional colored background.
            w,h=rgb.size
            corners=[rgb.getpixel(p) for p in ((0,0),(w-1,0),(0,h-1),(w-1,h-1))]
            bounds=None
            if all(min(p)>240 for p in corners):
                diff=ImageChops.difference(rgb,Image.new('RGB',rgb.size,'white'))
                r,g,b=diff.split()
                mask=ImageChops.lighter(ImageChops.lighter(r,g),b).point(lambda v:255 if v>18 else 0)
                bounds=mask.getbbox()
        if bounds:im=im.crop(bounds)
        return ImageReader(im)
    except Exception:return None

def make_report(x,offers,snap,brand,org_name,title):
    def col(value,default):
        return colors.HexColor(value if re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)) else default)
    primary=col(brand.get('color') or brand.get('crmColor'),'#4B287D')
    secondary=col(brand.get('secondaryColor') or brand.get('crmSecondaryColor'),primary.hexval().replace('0x','#'))
    ink=colors.HexColor('#17232E');muted=colors.HexColor('#586674')
    line=colors.HexColor('#DFE4EA');neutral=colors.HexColor('#F4F6F8')
    pale=colors.Color(.96+.04*primary.red,.96+.04*primary.green,.96+.04*primary.blue)
    name=brand.get('displayName') or brand.get('crmDisplayName') or org_name
    title=title or 'Relatório de financiamento solar'
    logo=_logo_image(brand.get('logo') or brand.get('crmLogo'))
    money=lambda v:'R$ '+f'{float(v or 0):,.2f}'.replace(',','_').replace('.',',').replace('_','.')
    W,H=A4;M=38;CW=W-2*M;BOTTOM=61
    buf=io.BytesIO();c=canvas.Canvas(buf,pagesize=A4)
    c.setTitle(title);c.setAuthor(name)
    styles={}
    def para(value,size=10,bold=False,color=ink,align=0):
        k=(size,bold,color.hexval(),align)
        if k not in styles:styles[k]=ParagraphStyle('s'+str(len(styles)),fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.22,textColor=color,alignment=align,spaceBefore=0,spaceAfter=0)
        return Paragraph(escape(str(value if value is not None else '—')),styles[k])
    def height(value,width,size=10,bold=False,color=ink,align=0):
        return para(value,size,bold,color,align).wrap(width,H)[1]
    def text(value,left,top,width,size=10,bold=False,color=ink,align=0):
        p=para(value,size,bold,color,align);_,h=p.wrap(width,H);p.drawOn(c,left,top-h);return h
    def box(left,top,width,h,fill=colors.white,stroke=line,r=9):
        c.setFillColor(fill);c.setStrokeColor(stroke or fill);c.setLineWidth(.7)
        c.roundRect(left,top-h,width,h,r,stroke=int(stroke is not None),fill=1)
    def rule(left,right,y):
        c.setStrokeColor(line);c.setLineWidth(.65);c.line(left,y,right,y)
    def accent(left,top,width,color):
        c.setFillColor(color);c.roundRect(left,top-3,width,3,1.5,stroke=0,fill=1)
    def metric(label,value,left,top,width,size=13):
        text(label,left,top,width,9,color=muted)
        return text(value,left,top-15,width,size,True)
    def footer(page):
        rule(M,W-M,47)
        text(name,M,36,CW-60,8,color=muted)
        text(f'{page:02d}',W-M-42,36,42,8,color=muted,align=2)
    page=0
    def start():
        nonlocal page
        if page:
            footer(page);c.showPage()
        page+=1
        top=H-34
        if logo:
            lw,lh=logo.getSize();scale=min(164/lw,49/lh)
            c.drawImage(logo,M,top-lh*scale,width=lw*scale,height=lh*scale,mask='auto')
            name_h=text(name,M,top-lh*scale-5,300,9,color=muted)
            header_bottom=top-lh*scale-5-name_h-3
        else:
            header_bottom=top-text(name,M,top,300,19,True)-8
        text('CRÉDITO SOLAR',W-M-165,top-3,165,10,True,align=2)
        text('Condições comerciais',W-M-165,top-18,165,9,color=muted,align=2)
        y=min(header_bottom,top-39)-9
        rule(M,W-M,y);accent(M,y+1,57,primary);accent(M+61,y+1,17,secondary)
        return y-17
    y=start()
    y-=text(title,M,y,CW,23,True)+5
    y-=text('Condições aprovadas para o seu projeto fotovoltaico',M,y,CW,10,color=muted)+15
    client=x.get('clientName','Cliente')
    ch=height(client,CW-28,15,True)
    summary_h=14+12+ch+12+1+12+34+12
    box(M,y,CW,summary_h,neutral,None)
    text('CLIENTE',M+14,y-12,CW-28,8,True,muted)
    text(client,M+14,y-26,CW-28,15,True)
    sep=y-26-ch-10
    rule(M+14,W-M-14,sep)
    a=CW-28;cols=(a*.40,a*.30,a*.30)
    left=M+14
    for (label,val),width in zip((('Valor da proposta',money(x.get('requestedAmount'))),('Potência',f"{float(snap.get('kwp') or 0):.2f} kWp".replace('.',',')),('Módulos',str(snap.get('panels') or 0)+' placas')),cols):
        metric(label,val,left,sep-12,width-8);left+=width
    y-=summary_h+20
    section='Condições de financiamento'
    y-=text(section,M,y,CW,15,True)+10
    for o in offers:
        terms=o.get('terms',[])
        inner=CW-28;gap=8;cell=(inner-2*gap)/3
        bank_h=max(18,height(o['bank'],inner-120,15,True))
        discount_h=height('Desconto na entrada: '+money(o['entryDiscount']),inner,9,color=muted)+8 if o.get('entryDiscount') else 0
        rows=(len(terms)+2)//3
        # Each bank is a self-contained block; continue on the next page if necessary.
        block_h=14+bank_h+10+62+10+35+discount_h+10+1+10+12+8+rows*52+max(0,rows-1)*gap+14
        if y-block_h<BOTTOM:
            y=start()
            y-=text(section,M,y,CW,15,True)+10
        box(M,y,CW,block_h)
        left=M+14;top=y-14
        text(o['bank'],left,top,inner-120,15,True)
        box(W-M-100,top+1,86,19,neutral,None,9)
        c.setFillColor(primary);c.circle(W-M-90,top-8,3,stroke=0,fill=1)
        text('Aprovado',W-M-82,top-3,64,9,True)
        top-=bank_h+10
        box(left,top,inner,62,pale,None,7)
        c.setFillColor(primary);c.roundRect(left,top-62,3,62,1.5,stroke=0,fill=1)
        metric('Crédito aprovado',money(o['amount']),left+13,top-10,inner-26,21)
        top-=72
        metric('Entrada líquida',money(o['entry']),left,top,inner*.5-8)
        metric('Carência',str(o['graceDays'])+' dias',left+inner*.5,top,inner*.5-8)
        top-=35
        if discount_h:
            text('Desconto na entrada: '+money(o['entryDiscount']),left,top-3,inner,9,color=muted)
            top-=discount_h
        top-=10;rule(left,W-M-14,top);top-=11
        text('Opções de parcelamento',left,top,inner,10,True);top-=20
        for i,t in enumerate(terms):
            cx=left+(i%3)*(cell+gap);ct=top-(i//3)*(52+gap)
            box(cx,ct,cell,52,colors.white,line,6)
            text(str(t['installments'])+' parcelas',cx+9,ct-6,cell-18,8,color=muted)
            text(money(t['installmentValue']),cx+9,ct-17,cell-18,13,True)
            text('por mês',cx+9,ct-35,cell-18,8,color=muted)
        y-=block_h+13
    note='Condições informadas pelas instituições financeiras, sujeitas à validade e confirmação do banco. Este relatório não substitui o contrato bancário.'
    # Internal notes can contain personal data; never include them here.
    if y-height(note,CW,9,color=muted)<BOTTOM:y=start()
    text(note,M,y,CW,9,color=muted)
    footer(page);c.save()
    return buf.getvalue()
