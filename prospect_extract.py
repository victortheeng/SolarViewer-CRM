"""Conservative extraction of individual companies from public search evidence."""
import re,hashlib,unicodedata
from urllib.parse import urlsplit
def norm(x):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(x or '').casefold()) if not unicodedata.combining(c)).split())
LABEL=r'(?:Endereço(?: completo)?|Endereco|Telefone(?: comercial)?|Tel\.?|Fone|WhatsApp|CNPJ|E-mail|Email|Site(?: oficial)?|Website|Instagram|Razão social|Nome fantasia|CEP)'
FIELD=re.compile(r'(?i)(?<!\w)('+LABEL+r')\s*:\s*')
PHONE=re.compile(r'(?<!\d)(?:\+55\s*)?\(?[1-9]\d\)?\s*(?:9\d{4}|\d{4})[-–.\s]?\d{4}(?!\d)')
CNPJ=re.compile(r'(?<!\w)(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})(?!\w)')
MAIL=re.compile(r'(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b')
STREET=re.compile(r'(?i)\b(?:Rua|Av\.|Avenida|Praça|Travessa|Rodovia|Estrada|Alameda)\s+[^;\n]{3,200}')
UF='AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split()
def clean(s):return re.sub(r'^(?:[#*>\s\-–•]+|\d+[.)]\s+)+','',str(s or '')).strip(' *#\t')
def valid_name(s,b):
    n=norm(s); city=norm(b.city); seg=norm(b.segment)
    if not 2<=len(s)<=160 or not re.search(r'[a-z]',n):return False
    if n in (city,seg,city+' '+b.uf.lower()):return False
    if re.search(r'\b(total de|lista de|melhores|top \d+|encontre|resultados|guia de|empresas em|empresas de|lojas cadastradas|distribuidoras de alimentos em|com telefone|horas de funcionamento|ver mais|como chegar|saiba mais|proximo|pagina inicial|enderecos e telefones)\b',n):return False
    if re.match(r'^(?:\d+\s|https?://|'+LABEL+r'\s*:)',s,re.I):return False
    if re.fullmatch(re.escape(city)+r'\s*(?:24 horas|[-/]\s*'+b.uf.lower()+r')',n):return False
    if len(n.split())>14 or len(re.findall(r'[.!?]',s))>2:return False
    return True
def local(s,b,strict=False):
    n=norm(s);city=norm(b.city);uf=b.uf.lower()
    # A municipality must be named as such, not merely as a street.
    pattern=r'\b'+re.escape(city)+r'\s*[,/\-–—]?\s*'+re.escape(uf)+r'\b'
    if re.search(pattern,n):return True
    if strict:return False
    if re.search(r'\b(?:avenida|av\.?|rua)\s+'+re.escape(city)+r'\b',n):return False
    return bool(re.search(r'\b'+re.escape(city)+r'\b',n))
def unique(pattern,s):
    v=list(dict.fromkeys(pattern.findall(s)))
    return v[0] if len(v)==1 else ''
def fields(s):
    parts=list(FIELD.finditer(s)); labelled={}
    for i,m in enumerate(parts):
        value=s[m.end():parts[i+1].start() if i+1<len(parts) else len(s)].strip(' \n\t*;|')
        key=norm(m.group(1));labelled.setdefault(key,[]).append(value.split('\n')[0].strip())
    def vals(prefix):return ' '.join(v for k,vs in labelled.items() if any(k.startswith(p) for p in prefix) for v in vs)
    phone=unique(PHONE,vals(('telefone','tel','fone','whatsapp')) or s)
    cnpj=unique(CNPJ,vals(('cnpj',)) or s)
    email=unique(MAIL,vals(('e-mail','email')) or s)
    address=vals(('endereco',))
    if not address:
        matches=STREET.findall(s);address=matches[0] if len(matches)==1 else ''
    address=re.split(r'(?i)\b(?:telefone|cnpj|e-mail|whatsapp|site oficial|como chegar)\s*:?',address)[0].strip(' ,;.')
    website=vals(('site','website'))
    m=re.search(r'https?://[^\s<>"\])]+',website);website=m.group(0).rstrip('.,;') if m else ''
    try:
        if website and (not urlsplit(website).hostname or urlsplit(website).username):website=''
    except ValueError:website=''
    return {'phone':phone[:40],'cnpj':re.sub(r'\D','',cnpj),'email':email[:150],'address':address[:250],'website':website[:500],'legalName':vals(('razao social',))[:180],'tradeName':vals(('nome fantasia',))[:180]}
def title_name(title):
    return clean(re.split(r'\s+[–—|]\s+|\s+-\s+| na TotalPass\b| no Wellhub\b| on Instagram\b| no Instagram\b',title,1,flags=re.I)[0])
def directory_blocks(s,b):
    # An entity heading followed by labelled fields owns only those fields,
    # until the next entity heading. Never use the directory title as a business.
    lines=[l.strip() for l in s.splitlines() if l.strip()]
    heads=[]
    for i,line in enumerate(lines[:-1]):
        if FIELD.search(line):continue
        candidate=clean(line)
        if not valid_name(candidate,b):continue
        if FIELD.match(lines[i+1].lstrip('* ')) and len(candidate.split())<=12:
            heads.append((i,candidate))
    out=[]
    for j,(i,name) in enumerate(heads):
        block='\n'.join(lines[i+1:heads[j+1][0] if j+1<len(heads) else len(lines)])
        if not FIELD.search(block):continue
        # Explicit municipality in the record is required for directory pages.
        if not local(block,b,strict=True):continue
        f=fields(block)
        if any(f[k] for k in ('phone','cnpj','address','email','website')):out.append((name,block,f))
    return out
def extract(raw,b,safe_url,score):
    result=[];seen={}
    for x in raw.get('results',[])[:20]:
        if not isinstance(x,dict):continue
        url=safe_url(x.get('url',''));title=str(x.get('title') or '')[:180].strip();snippet=str(x.get('content') or '')[:12000];full=str(x.get('raw_content') or '')[:28000]
        if not url or not title:continue
        blocks=directory_blocks(snippet,b)
        if full:blocks+=directory_blocks(full,b)
        if not blocks:
            name=title_name(title)
            if not valid_name(name,b) or not local(title+' '+snippet,b):continue
            if re.search(r'\b(?:sao paulo|rio de janeiro|belo horizonte)\s*[-/,]\s*(?:sp|rj|mg)\b',norm(title)) and not local(title,b,strict=True):continue
            # Multiple unrelated names/phone numbers in a page are not one entity.
            if len(set(PHONE.findall(snippet)))>1 or len(set(CNPJ.findall(snippet)))>1:continue
            f=fields(snippet)
            # Use a longer page only if no multiple candidate headings/contacts appear.
            if full and len(set(PHONE.findall(full)))<=1 and len(set(CNPJ.findall(full)))<=1 and local(full,b):
                for k,v in fields(full).items():
                    if not f.get(k):f[k]=v
            if not any(f[k] for k in ('phone','cnpj','address','email','website')) and not local(title+' '+snippet,b,strict=True):continue
            blocks=[(name,snippet,f)]
        for name,block,f in blocks:
            if not valid_name(name,b):continue
            identity=re.sub(r'\b(?:ltda|s/a|sa|me|epp)\b','',norm(name)).strip(' .')
            # Preserve separate units if they have conflicting CNPJs/addresses.
            matches=seen.setdefault(identity,[])
            p=next((p for p in matches if not (p.get('cnpj') and f['cnpj'] and p['cnpj']!=f['cnpj']) and not (p.get('address') and f['address'] and norm(p['address'])!=norm(f['address']))),None)
            if p is None:
                rid='web:'+hashlib.sha256((url+'|'+identity+'|'+f['address']+'|'+f['cnpj']).encode()).hexdigest()[:24]
                p={'id':rid,'name':name,'city':b.city,'uf':b.uf,'segment':b.segment,**f,'source':url,'sourceName':'Tavily','sourceTitle':title,'snippet':block[:1000],'status':'Encontrada','verified':False,'searchOnly':True,'fieldSources':{k:url for k,v in f.items() if v}}
                matches.append(p);result.append(p)
            else:
                for k,v in f.items():
                    if v and not p.get(k):p[k]=v;p['fieldSources'][k]=url
            p['score']=score(p)
    return result[:10]
