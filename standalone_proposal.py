"""Extract explicitly labelled data only; never reuse the source PDF as a template."""
import re
import fitz

def extract_fields(raw):
    if not raw.startswith(b'%PDF') or len(raw)>12*1024*1024:
        raise ValueError('Envie um PDF válido de até 12 MB.')
    try:
        with fitz.open(stream=raw,filetype='pdf') as doc:
            if doc.is_encrypted or not 1<=len(doc)<=20:raise ValueError('PDF protegido ou com mais de 20 páginas.')
            text='\n'.join(page.get_text()[:30000] for page in doc)
    except ValueError:raise
    except Exception:raise ValueError('Não foi possível ler o PDF.') from None
    fields={}
    def get(pattern):
        m=re.search(pattern,text,re.I|re.M)
        return m.group(1).strip()[:300] if m else None
    def number(key,pattern):
        v=get(pattern)
        if v:
            try:fields[key]=float(v.replace('.','').replace(',','.')) if ',' in v else float(v)
            except ValueError:pass
    for k,p in {
        'name':r'^\s*(?:cliente|nome do cliente|preparada para)\s*[:\-]?\s*([^\n]{2,160})',
        'phone':r'^\s*(?:telefone|whatsapp|contato|celular)\s*[:\-]?\s*([+0-9() .-]{10,40})',
        'deliveryCity':r'^\s*(?:munic[ií]pio|cidade|local da instala[cç][aã]o)\s*[:\-]?\s*([^\n]{2,160})',
        'moduleModel':r'^\s*(?:marca / modelo dos m[oó]dulos|modelo do m[oó]dulo|m[oó]dulos?)\s*[:\-]\s*([^\n]+)',
        'inverter':r'^\s*(?:inversor(?:es)?|modelo do inversor)\s*[:\-]\s*([^\n]+)',
    }.items():
        v=get(p)
        if v:fields[k]=v
    number('kwp',r'(\d+(?:[.,]\d+)?)\s*kWp\b')
    number('consumption',r'^\s*(?:consumo(?: mensal)?(?:\s*\(kWh\))?)\s*[:\-]?\s*([\d.,]+)')
    number('panels',r'(\d+)\s*(?:placas|m[oó]dulos)\b')
    number('moduleWatts',r'(\d{3,4}(?:[.,]\d+)?)\s*Wp\b')
    number('inverterKw',r'^\s*inversor[^\n]*?(\d+(?:[.,]\d+)?)\s*kW\b')
    number('price',r'(?:valor total(?: da proposta)?|investimento total|pre[cç]o total)\s*[:\-]?\s*R\$\s*([\d.,]+)')
    # Match explicit electrical and roof labels, preserving the existing CRM vocabulary.
    phase=get(r'^\s*(?:liga[cç][aã]o el[eé]trica|conex[aã]o|fase e tens[aã]o)\s*[:\-]?\s*((?:Monof[aá]sico|Bif[aá]sico|Trif[aá]sico)\s+\d{3}(?:/\d{3})?\s*V)')
    if phase:
        import unicodedata
        n=unicodedata.normalize('NFKD',phase.lower()).encode('ascii','ignore').decode()
        for prefix,label in [('monofasico','Monofásico'),('bifasico','Bifásico'),('trifasico','Trifásico')]:
            if n.startswith(prefix):fields['phases']=label+' '+n.split()[1]+' V'
    roof=get(r'^\s*(?:estrutura|telhado|tipo de telhado)\s*[:\-]\s*([^\n]+)')
    if roof:
        import unicodedata
        n=unicodedata.normalize('NFKD',roof.lower()).encode('ascii','ignore').decode()
        if 'fibrocimento' in n and 'madeira' in n:fields['surface']='group:fibro-madeira'
        elif 'fibrocimento' in n and any(x in n for x in ('metal','aco')):fields['surface']='group:fibro-metal'
        elif 'metal' in n:fields['surface']='group:metalico'
        elif 'laje' in n:fields['surface']='group:laje'
        elif 'solo' in n:fields['surface']='group:solo'
    if not fields:return {'fields':{},'warning':'Não encontrei dados textuais suficientes. PDF digitalizado ou layout não reconhecido; preencha manualmente.'}
    return {'fields':fields,'warning':'Dados extraídos automaticamente. Confira todos os campos, especialmente o preço, a potência e os equipamentos; complete os dados não encontrados.'}
