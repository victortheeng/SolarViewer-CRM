"""Render marked PDF fields using the typeface and size of the original contract."""
import re
from pathlib import Path
import fitz

MARK = 'SV292'
FALLBACK = '/usr/share/fonts/opentype/urw-base35/URWBookman-Light.otf'

def render_original(page, key, rect, text, size, color):
    doc=page.parent
    font_data=None
    for ref,ext,kind,base,*_ in page.get_fonts(full=True):
        if base.split('+')[-1].lower()=='bookmanoldstyle':
            font_data=doc.extract_font(ref)[3]
            if font_data:break
    if not font_data:raise ValueError('Fonte Bookman Old Style não encontrada no PDF original.')
    primary=fitz.Font(fontbuffer=font_data)
    fallback=fitz.Font(fontfile=FALLBACK) if Path(FALLBACK).is_file() else None
    fonts=[primary,fallback]
    names=['SVBookmanOriginal','SVBookmanComplemento']
    page.insert_font(fontname=names[0],fontbuffer=font_data)
    def which(c):
        if primary.has_glyph(ord(c)):return 0
        if fallback and fallback.has_glyph(ord(c)):return 1
        raise ValueError('Caractere não suportado na fonte original: '+repr(c))
    def width(s):return sum(fonts[which(c)].glyph_advance(ord(c))*size for c in s)
    text=text.replace('\r','').replace('\t',' ')
    indent=0
    if key=='contratante_bloco':
        text=re.sub(r'^CONTRATANTE:\s*','',text);indent=91.80
    elif key in ('equipamentos_bloco','pagamento_bloco'):indent=33.96
    lines=[]
    def available():return rect.width-(indent if not lines else 0)-0.8
    for para in text.split('\n'):
        line=''
        for word in para.split():
            candidate=(line+' '+word).strip()
            if width(candidate)<=available():line=candidate;continue
            if line:lines.append(line);line=''
            while width(word)>available():
                n=1
                while n<len(word) and width(word[:n+1])<=available():n+=1
                lines.append(word[:n]);word=word[n:]
            line=word
        if line:lines.append(line)
    if not lines:return
    baseline=rect.y0+size*0.942
    last_allowed=rect.y1-size*0.25
    preferred=15.8 if key in ('contratante_bloco','equipamentos_bloco','pagamento_bloco') else 11.88 if key.startswith('resumo_') else size*1.35
    step=preferred if len(lines)==1 else min(preferred,(last_allowed-baseline)/(len(lines)-1))
    if baseline>last_allowed or (len(lines)>1 and step<size*1.22):
        raise ValueError('O conteúdo não cabe no campo '+key+' com o tamanho original da fonte. Revise o texto.')
    for i,line in enumerate(lines):
        x=rect.x0+(indent if i==0 else 0);y=baseline+i*step
        runs=[]
        for c in line:
            f=which(c)
            if runs and runs[-1][0]==f:runs[-1]=(f,runs[-1][1]+c)
            else:runs.append((f,c))
        for f,s in runs:
            if f==1:page.insert_font(fontname=names[1],fontfile=FALLBACK)
            page.insert_text((x,y),s,fontname=names[f],fontsize=size,color=color)
            x+=width(s)
