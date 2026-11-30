"""Detect labeled commercial fields and redact their original glyphs before rasterization.
No external AI, no transfer of old customer information. Unsupported layouts fail closed.
"""
import re, unicodedata, statistics, subprocess, csv, io
import fitz
from fastapi import HTTPException

ALIASES={
 'client':('nome do cliente','nome completo','nome do contratante','cliente','contratante','proposta para','elaborada para'),
 'phone':('telefone / whatsapp','telefone','whatsapp','celular','contato'),
 'email':('e-mail','email','correio eletronico'),
 'city':('cidade / uf','cidade/uf','cidade','municipio','local da instalacao'),
 'address':('endereco de instalacao','endereco','logradouro'),
 'seller':('vendedor responsavel','consultor comercial','consultor','vendedor'),
 'consumption':('consumo medio mensal','consumo mensal','consumo medio','consumo'),
 'kwp':('potencia instalada dos modulos','potencia do sistema','potencia instalada','potencia fotovoltaica','potencia total','potencia do gerador'),
 'generation':('geracao mensal estimada','geracao media mensal','geracao estimada','geracao mensal','producao mensal'),
 'panels':('quantidade de modulos','quantidade de placas','numero de modulos','numero de placas'),
 'modules':('modulos fotovoltaicos','modulos solares','modelo dos modulos','modelo das placas','placas solares','modulos','placas'),
 'inverters':('modelo do inversor','inversores','inversor'),
 'roof':('tipo de estrutura','tipo de telhado','telhado','estrutura'),
 'price':('valor total da proposta','valor da proposta','valor total do projeto','valor total do investimento','investimento total','valor do sistema','investimento','valor total','preco total','valor a vista'),
 'payment':('condicoes de pagamento','condicao de pagamento','forma de pagamento','pagamento'),
 'date':('data da proposta','data de emissao','data'),
}
def normalized(s):
    return ''.join(c for c in unicodedata.normalize('NFD',s.casefold()) if not unicodedata.combining(c))
LABELS=sorted(((a,k) for k,aa in ALIASES.items() for a in aa),key=lambda z:-len(z[0]))
SUSPECT=re.compile(r'R\$\s*\d|\b\d[\d.,]*\s*(?:kWp|kWh|kW|Wp)\b|\b\d{2}/\d{2}/\d{2,4}\b|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b|(?:\(\d{2}\)|\b\d{2})\s*\d{4,5}[- ]?\d{4}\b|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|\b(?:CPF|CEP|RG|parcelas?|validade|economia mensal|economia anual|payback)\s*[:\-]|\b\d+\s*[xX]\s*(?:de\s*)?R\$',re.I)
def line_records(page):
    out=[]
    for block in page.get_text('rawdict',flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']:
        for line in block.get('lines',[]):
            if abs(line['dir'][0]-1)>0.01:raise ValueError('Não foi possível interpretar texto rotacionado nesta proposta.')
            chars=[(ch,sp) for sp in line['spans'] for ch in sp['chars']]
            if not chars:continue
            s=''.join(ch['c'] for ch,_ in chars)
            if s.strip():out.append((fitz.Rect(line['bbox']),s,chars))
    return sorted(out,key=lambda l:(round(l[0].y0,1),l[0].x0))
def label(s):
    n=normalized(s).strip()
    for a,k in LABELS:
        if n==a or re.fullmatch(re.escape(a)+r'\s*[:\-–—]\s*',n):return k,None
        m=re.match(re.escape(a)+r'\s*[:\-–—]\s*(?=\S)',n)
        if m:return k,m.end()+len(s)-len(s.lstrip())
    return None,None
def ocr_records(pix,w,h):
    """Recognize image words locally and map bounding boxes to PDF points."""
    result=subprocess.run(['tesseract','stdin','stdout','--dpi','200','-l','por+eng','--psm','3','tsv'],input=pix.tobytes('png'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25,check=True)
    sx,sy=w/pix.width,h/pix.height
    groups={}
    for row in csv.DictReader(io.StringIO(result.stdout.decode('utf-8-sig')),delimiter='\t'):
        word=(row.get('text') or '').strip()
        if row.get('level')!='5' or not word:continue
        x,y,ww,hh=(int(row[k]) for k in ('left','top','width','height'))
        if ww<=0 or hh<=0:continue
        rect=fitz.Rect(x*sx,y*sy,(x+ww)*sx,(y+hh)*sy)
        key=tuple(row[k] for k in ('block_num','par_num','line_num'))
        groups.setdefault(key,[]).append((word,rect))
    records=[]
    for words in groups.values():
        chars=[];pieces=[];bbox=fitz.Rect(words[0][1])
        for word,rect in words:
            size=max(6,min(72,rect.height*1.3))
            sp={'size':size,'color':0,'font':'Helvetica','flags':0}
            if chars:
                prev=fitz.Rect(chars[-1][0]['bbox'])
                chars.append(({'c':' ','bbox':(prev.x1,rect.y0,max(prev.x1,rect.x0),rect.y1)},sp))
            for i,ch in enumerate(word):
                x0=rect.x0+rect.width*i/len(word);x1=rect.x0+rect.width*(i+1)/len(word)
                chars.append(({'c':ch,'bbox':(x0,rect.y0,x1,rect.y1)},sp))
            pieces.append(word);bbox|=rect
        records.append((bbox,' '.join(pieces),chars))
    return sorted(records,key=lambda l:(round(l[0].y0,1),l[0].x0))

def bg_color(pix,rect,w,h):
    """Estimate the local paper color from a narrow ring around the value."""
    sx,sy=pix.width/w,pix.height/h
    x0=max(0,int(rect.x0*sx)-3);x1=min(pix.width-1,int(rect.x1*sx)+3)
    y0=max(0,int(rect.y0*sy)-3);y1=min(pix.height-1,int(rect.y1*sy)+3)
    points=[pix.pixel(x,y)[:3] for x in range(x0,x1+1,max(1,(x1-x0)//20)) for y in (y0,y1)]
    points += [pix.pixel(x,y)[:3] for y in range(y0,y1+1,max(1,(y1-y0)//12)) for x in (x0,x1)]
    return tuple(statistics.median(p[i] for p in points)/255 for i in range(3))

def infer_and_scrub(raw,selected=None,confirm_fixed=False,review_items=None):
    try:
        doc=fitz.open(stream=raw,filetype='pdf')
        with doc, fitz.open() as cleaned:
            if doc.needs_pass or not 1<=len(doc)<=10:raise ValueError('PDF protegido ou acima de 10 páginas.')
            if selected is None:selected=list(range(1,len(doc)+1))
            if not isinstance(selected,list) or not selected or any(type(n) is not int or not 1<=n<=len(doc) for n in selected) or len(set(selected))!=len(selected):raise ValueError('Selecione pelo menos uma página válida, sem duplicidades.')
            selected=set(selected)
            if len(selected)<len(doc) and not confirm_fixed:raise ValueError('Confirme que as páginas fixas não possuem dados de clientes antigos ou valores a atualizar.')
            slots=[]
            for n,page in enumerate(doc,1):
                if n not in selected:
                    # Do not inspect, OCR, redact or map static pages. Rasterization later strips active PDF objects.
                    cleaned.insert_pdf(doc,from_page=n-1,to_page=n-1)
                    continue
                if page.rotation or next(iter(page.widgets() or ()),None) is not None or page.first_annot:raise ValueError('PDF com rotação, formulário ou anotações não reconhecido. Exporte a proposta como PDF comum.')
                w,h=page.rect.width,page.rect.height
                if not 72<=w<=1440 or not 72<=h<=1440:raise ValueError('Dimensões fora do limite.')
                lines=line_records(page)
                scanned=not lines
                pix=None
                if scanned:
                    # Flatten image/vector-only pages so redactions remove their actual pixels.
                    pix=page.get_pixmap(dpi=200,alpha=False,colorspace=fitz.csRGB)
                    try:lines=ocr_records(pix,w,h)
                    except Exception:raise ValueError(f'Não foi possível reconhecer o texto da página {n} por OCR.') from None
                    if not lines or not any(label(t)[0] or SUSPECT.search(t) for _,t,_ in lines):
                        cleaned.insert_pdf(doc,from_page=n-1,to_page=n-1)
                        continue
                    page=cleaned.new_page(width=w,height=h)
                    page.insert_image(page.rect,pixmap=pix)
                targets={}
                for i,(rect,s,chars) in enumerate(lines):
                    k,start=label(s)
                    if not k:continue
                    if start is None:
                        candidates=[(j,l) for j,l in enumerate(lines) if j!=i and l[0].y0>=rect.y1-1 and l[0].y0-rect.y1<=max(18,rect.height*2) and abs(l[0].x0-rect.x0)<=max(14,rect.width*.15)]
                        if not candidates:
                            if review_items is not None:continue
                            raise ValueError(f'Não foi possível identificar o valor de {k} na página {n}.')
                        j,l=min(candidates,key=lambda a:a[1][0].y0)
                        if label(l[1])[0]:
                            if review_items is not None:continue
                            raise ValueError(f'Campo {k} sem valor na página {n}.')
                        targets[j]=(k,0)
                    else:targets[i]=(k,start)
                for i,(rect,s,chars) in enumerate(lines):
                    if i not in targets:
                        if not SUSPECT.search(s):continue
                        if review_items is None:raise ValueError(f'Dado comercial ou pessoal não identificado na página {n}. Confira se o PDF contém campos com rótulos claros.')
                        k,start='review',0
                    else:k,start=targets[i]
                    value=s[start:].strip()
                    if not value or start>=len(chars):raise ValueError(f'Campo vazio na página {n}.')
                    # Multiple labeled values on one line cannot safely be replaced as one field.
                    if any(re.search(r'\b'+re.escape(a)+r'\s*:',normalized(value)) for a,_ in LABELS) or re.search(r'\b(?:CPF|RG|CEP)\s*:',value,re.I):
                        if review_items is None:raise ValueError(f'Campos agrupados ou dados pessoais não mapeados na página {n}.')
                        k,start='review',0
                    if k=='review':
                        review_items.append({'index':len(slots),'page':n,'text':s[:500]})
                        targets[i]=(k,start)
                    glyphs=chars[start:]
                    r=fitz.Rect(glyphs[0][0]['bbox'])
                    for ch,_ in glyphs:r|=fitz.Rect(ch['bbox'])
                    sp=glyphs[0][1];size=float(sp['size'])
                    if not 6<=size<=72:raise ValueError(f'Fonte fora do limite na página {n}.')
                    # Reserve horizontal space up to the next text on the same row.
                    right=min(w-5,max(r.x1+4,w-24))
                    bottom=min(h-1,r.y1+max(3,size*.35))
                    for j,(other,_,__) in enumerate(lines):
                        if i==j:continue
                        if other.x0>=r.x1-0.5 and other.y0<r.y1 and other.y1>r.y0:right=min(right,other.x0-2)
                        if other.y0>=r.y1-0.5 and other.x1>r.x0 and other.x0<right:bottom=min(bottom,other.y0-1)
                    left=max(0,r.x0-1.5);top=max(0,r.y0-1.5)
                    if right-left<8 or bottom-top<8:raise ValueError(f'Área insuficiente na página {n}.')
                    color='#%06x'%int(sp['color']&0xffffff)
                    font=str(sp.get('font','')).lower()
                    family='Times' if any(x in font for x in ('times','bookman','serif','garamond')) and 'sans' not in font else 'Courier' if 'courier' in font else 'Helvetica'
                    slots.append(dict(page=n,key=k,label=('Campo a conferir · página '+str(n)) if k=='review' else '',x=left/w*100,y=top/h*100,w=(right-left)/w*100,h=(bottom-top)/h*100,size=size,color=color,bold=bool(sp.get('flags',0)&16),family=family,fill='',align='left'))
                    # Remove original glyphs, not a white rectangle: keep the background and graphics.
                    if scanned:
                        # OCR boxes may be a little tighter than the actual glyphs.
                        rr=fitz.Rect(max(0,r.x0-0.7),max(0,r.y0-1.5),min(w,r.x1+1.5),min(h,r.y1+1.5))
                        page.add_redact_annot(rr,fill=bg_color(pix,rr,w,h),cross_out=False)
                    else:
                        page.add_redact_annot(fitz.Rect(r.x0+.02,r.y0+.02,r.x1-.02,r.y1-.02),fill=False,cross_out=False)
                if targets:page.apply_redactions(images=2 if scanned else 0,graphics=0,text=0)
                if not scanned:cleaned.insert_pdf(doc,from_page=n-1,to_page=n-1)
            if review_items is None and not {'client','price'}<={s['key'] for s in slots}:raise ValueError('Não identifiquei nome do cliente e valor da proposta nas páginas selecionadas. Inclua as páginas que contêm esses dados.')
            if len(slots)>100:raise ValueError('Mais de 100 campos identificados.')
            return cleaned.tobytes(garbage=4,deflate=True),slots
    except HTTPException:raise
    except ValueError as e:raise HTTPException(422,str(e)) from None
    except Exception:raise HTTPException(422,'Não foi possível reconhecer o conteúdo da proposta. Confira a qualidade do PDF e tente novamente.') from None
