"""Literal DOCX substitution without executing template code."""
import io,re,shutil,subprocess,tempfile,zipfile
from pathlib import Path
from lxml import etree
LIMIT=5*1024*1024
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
SPACE='{http://www.w3.org/XML/1998/namespace}space'
VAR=re.compile(r'\{\{\s*([^{}\r\n]{1,120}?)\s*\}\}')
PART=re.compile(r'word/(document|header\d+|footer\d+|footnotes|endnotes)\.xml$')
class TemplateError(ValueError):pass
def parse(data):
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():raise TemplateError('XML externo não permitido.')
    return etree.fromstring(data,etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
def transform(raw,values=None):
    if not raw or len(raw)>LIMIT:raise TemplateError('Importe um Word .docx de até 5 MB.')
    keys=set();dst=io.BytesIO()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as src,zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as out:
            infos=src.infolist();names=[i.filename for i in infos]
            if len(infos)>1000 or len(set(names))!=len(names) or sum(i.file_size for i in infos)>40*1024*1024 or 'word/document.xml' not in names or '[Content_Types].xml' not in names:raise TemplateError('Arquivo Word inválido ou muito complexo.')
            for i in infos:
                name=i.filename;lower=name.lower()
                if name.startswith('/') or '\\' in name or '..' in name.split('/') or any(x in lower for x in ('vbaproject','word/embeddings/','word/activex/','word/afchunk','customui/')):raise TemplateError('Conteúdo ativo ou anexos não permitidos.')
                data=src.read(i)
                if name.endswith('.rels'):
                    for rel in parse(data):
                        if rel.get('TargetMode','').lower()=='external' and not rel.get('Type','').endswith('/hyperlink'):raise TemplateError('Remova referências a arquivos externos.')
                if PART.fullmatch(name):
                    root=parse(data)
                    for node in root.iter():
                        if node.tag in {W+'altChunk',W+'object',W+'fldSimple',W+'instrText'}:
                            instr=(node.get(W+'instr','')+' '+(node.text or '')).upper()
                            if node.tag in {W+'altChunk',W+'object'} or re.search(r'\b(INCLUDETEXT|INCLUDEPICTURE|DDE|DDEAUTO|LINK|DATABASE)\b',instr):raise TemplateError('Remova campos ativos ou externos.')
                    for para in root.iter(W+'p'):
                        nodes=[t for t in para.iter(W+'t') if next(t.iterancestors(W+'p'),None) is para]
                        parts=[t.text or '' for t in nodes];combined=''.join(parts);matches=list(VAR.finditer(combined))
                        rest=VAR.sub('',combined)
                        if '{{' in rest or '}}' in rest:raise TemplateError('Variável malformada. Use {{nome_do_campo}}.')
                        for m in matches:keys.add(m.group(1).strip())
                        if values is not None and matches:
                            spans=[];pos=0
                            for part in parts:spans.append((pos,pos+len(part)));pos+=len(part)
                            for m in reversed(matches):
                                key=m.group(1).strip()
                                if key not in values:raise TemplateError('Variável não vinculada: '+key)
                                value=str(values[key]);hits=[idx for idx,(a,b) in enumerate(spans) if a<m.end() and b>m.start()]
                                if not hits:raise TemplateError('Não foi possível preencher '+key)
                                first,last=hits[0],hits[-1];a=m.start()-spans[first][0];b=m.end()-spans[last][0]
                                if first==last:parts[first]=parts[first][:a]+value+parts[first][b:]
                                else:
                                    parts[first]=parts[first][:a]+value
                                    for idx in hits[1:-1]:parts[idx]=''
                                    parts[last]=parts[last][b:]
                            for node,value in zip(nodes,parts):node.text=value;node.set(SPACE,'preserve')
                    if values is not None:data=etree.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
                elif name.startswith('word/') and name.endswith('.xml'):
                    root=parse(data)
                    if VAR.search(''.join(t.text or '' for t in root.iter(W+'t'))):raise TemplateError('Variáveis em partes especiais do Word não suportadas.')
                out.writestr(name,data)
    except (zipfile.BadZipFile,RuntimeError,etree.XMLSyntaxError,KeyError,NotImplementedError) as e:raise TemplateError('Arquivo .docx inválido ou protegido.') from e
    if not keys:raise TemplateError('O Word precisa conter variáveis como {{nome}}, {{cpf}} e {{valor}}.')
    return sorted(keys),dst.getvalue()
def template_keys(raw):return transform(raw)[0]
def make_pdf(raw,values):
    _,filled=transform(raw,values)
    if not shutil.which('libreoffice'):raise TemplateError('Conversor Word/PDF indisponível.')
    with tempfile.TemporaryDirectory(prefix='sv-contract-') as tmp:
        root=Path(tmp);source=root/'contrato.docx';source.write_bytes(filled)
        try:subprocess.run(['libreoffice','-env:UserInstallation='+(root/'profile').as_uri(),'--headless','--convert-to','pdf:writer_pdf_Export','--outdir',tmp,str(source)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=40,check=True)
        except (subprocess.SubprocessError,OSError) as e:raise TemplateError('Não foi possível converter o Word em PDF.') from e
        target=root/'contrato.pdf'
        if not target.exists() or target.stat().st_size>LIMIT:raise TemplateError('PDF não gerado ou acima de 5 MB.')
        pdf=target.read_bytes()
        if not pdf.startswith(b'%PDF-'):raise TemplateError('PDF inválido.')
        return pdf
