"""Opt-in fictional catalogue for testing, never an external stock feed."""
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO

# SKU suffix, category, display name, nominal W (modules/inverters only), price, cost, stock
PRODUCTS = [
 ('MOD450','Módulo','Módulo monocristalino 450 W',450,390,315,160),
 ('MOD550','Módulo','Módulo monocristalino 550 W',550,480,380,220),
 ('MOD580','Módulo','Módulo bifacial 580 W',580,525,420,140),
 ('MOD610','Módulo','Módulo bifacial 610 W',610,570,450,100),
 ('INV3K','Inversor','Inversor on-grid 3 kW',3000,2150,1750,20),
 ('INV5K','Inversor','Inversor on-grid 5 kW',5000,3190,2550,30),
 ('INV8K','Inversor','Inversor on-grid 8 kW',8000,4950,3990,12),
 ('INV10K','Inversor','Inversor on-grid 10 kW',10000,5990,4790,10),
 ('HYB5K','Inversor','Inversor híbrido 5 kW',5000,7490,5990,8),
 ('MIC2K','Microinversor','Microinversor 2 kW',2000,1890,1490,24),
 ('BAT512','Bateria','Bateria LiFePO4 5,12 kWh',None,7990,6300,10),
 ('EST4','Estrutura','Estrutura para 4 módulos - telha cerâmica',None,590,450,80),
 ('CAB50','Cabo','Cabo solar 6 mm² - rolo 50 m',None,285,215,50),
 ('CON','Conector','Par de conectores solares',None,32,20,300),
 ('PROT','Proteção','Kit de proteção CC/CA',None,420,310,40),
 ('ATERR','Outro','Kit de aterramento',None,160,110,60),
]

def illustration(kind, code):
    """Generic product-category illustration, explicitly not a manufacturer's photo."""
    im=Image.new('RGB',(600,420),'#f5f3fa');d=ImageDraw.Draw(im)
    font=ImageFont.load_default(size=19);small=ImageFont.load_default(size=15)
    d.rounded_rectangle((20,20,580,400),radius=24,fill='#ffffff',outline='#dfd7ed',width=2)
    d.ellipse((130,300,470,335),fill='#eee9f4')
    if kind=='Módulo':
        d.rounded_rectangle((205,65,395,310),radius=5,fill='#b7becd',outline='#8794aa',width=3)
        for y in range(6):
            for x in range(4):
                a,b=214+x*44,74+y*38
                d.rounded_rectangle((a,b,a+41,b+35),radius=3,fill='#243c66',outline='#6686af')
    elif kind in ('Inversor','Microinversor','Bateria','Proteção'):
        w,h=(190,220) if kind!='Microinversor' else (260,125)
        a,b=300-w//2,180-h//2
        d.rounded_rectangle((a,b,a+w,b+h),radius=15,fill='#e2e5eb',outline='#8794a8',width=3)
        d.rounded_rectangle((a+25,b+28,a+w-25,b+66),radius=5,fill='#26384c')
        d.ellipse((290,b+43,298,b+51),fill='#8edcb2')
        for x in range(a+30,a+w-25,23):d.line((x,b+h-42,x,b+h-20),fill='#a4afbd',width=4)
        if kind in ('Inversor','Microinversor'):
            for x in (a+35,a+w-35):d.line((x,b+h,x,318),fill='#344257',width=9)
    elif kind=='Estrutura':
        for y in (125,200,275):
            d.line((155,y,440,y-45),fill='#8393a8',width=16);d.line((155,y-4,440,y-49),fill='#cbd3de',width=6)
        for x in (195,365):d.line((x,100,x,300),fill='#8d9bb0',width=12)
    elif kind=='Cabo':
        for j in range(6):d.ellipse((165+j*8,80+j*8,435-j*8,310-j*8),outline='#343d51',width=7)
        d.line((410,253,480,285),fill='#343d51',width=8)
    elif kind=='Conector':
        for x in (185,325):
            d.rounded_rectangle((x,145,x+90,235),radius=12,fill='#364354');d.rectangle((x+15,130,x+75,155),fill='#8592a2');d.line((x+45,235,x+45,300),fill='#293343',width=8)
    else:
        for x in (190,260,330):d.line((x,90,x,310),fill='#a87951',width=13)
        d.line((180,120,420,270),fill='#5f8864',width=8)
    d.text((300,42),'SOLARVIEWER | DEMO',font=small,fill='#654f93',anchor='mm')
    d.text((300,355),code,font=font,fill='#312744',anchor='mm')
    d.text((300,380),'ILUSTRACAO GENERICA - SEM FOTO REAL',font=small,fill='#625972',anchor='mm')
    out=BytesIO();im.save(out,'JPEG',quality=85,optimize=True);return out.getvalue()
