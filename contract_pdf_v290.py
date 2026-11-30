"""Validate and flatten text-only PDF contract templates, with bounded layout."""
import re
import fitz
from contract_docx_v287 import TemplateError
from contract_original_v292 import render_original, MARK

LIMIT=5*1024*1024

def open_template(raw):
    if not raw.startswith(b'%PDF-') or len(raw)>LIMIT:
        raise TemplateError('Importe um PDF preenchível de até 5 MB.')
    try:doc=fitz.open(stream=raw,filetype='pdf')
    except Exception:raise TemplateError('PDF inválido.') from None
    try:
        if doc.is_encrypted or not 1<=len(doc)<=30 or doc.xref_length()>30000:
            raise TemplateError('PDF protegido ou muito complexo.')
        if doc.embfile_count():
            # Generated templates can include a C2PA content-credentials manifest.
            # Strip only this metadata; no attachments are passed to the signed contract.
            if doc.embfile_names()!=['Content Credentials']:
                raise TemplateError('Remova os anexos do PDF.')
            manifests=[doc.xref_object(i,compressed=True) for i in range(1,doc.xref_length()) if '/C2PA_Manifest' in doc.xref_object(i,compressed=True)]
            if len(manifests)!=1 or '/application/c2pa' not in manifests[0]:
                raise TemplateError('Remova os anexos do PDF.')
            doc.embfile_del(0)
            doc.xref_set_key(doc.pdf_catalog(),'AF','null')
            doc.xref_set_key(doc.pdf_catalog(),'PageMode','null')
            stripped=doc.tobytes(garbage=4,deflate=True)
            doc.close();doc=fitz.open(stream=stripped,filetype='pdf')
            if doc.embfile_count():raise TemplateError('Remova os anexos do PDF.')
        for i in range(1,doc.xref_length()):
            obj=doc.xref_object(i,compressed=True)
            if re.search(r'/(?:JavaScript|JS|Launch|OpenAction|AA|RichMedia|XFA|SubmitForm|ImportData|EmbeddedFile|GoToR)\b',obj):
                raise TemplateError('Remova ações, scripts ou anexos do PDF.')
        keys=set();count=0
        for page in doc:
            if page.rotation or page.rect.width>1500 or page.rect.height>2000 or list(page.annots() or []) or page.get_links():
                raise TemplateError('Use páginas sem rotação, links ou anotações externas.')
            for w in page.widgets() or []:
                count+=1
                name=w.field_name or ''
                if w.field_type!=fitz.PDF_WIDGET_TYPE_TEXT or not name or len(name)>120 or not page.rect.contains(w.rect) or w.rect.is_empty or w.rect.width<15 or w.rect.height<10:
                    raise TemplateError('O modelo deve conter somente campos de texto válidos.')
                if w.field_value not in (None,''):raise TemplateError('Apague os valores preenchidos antes de importar o PDF padrão.')
                keys.add(name)
        if not keys or count>200:raise TemplateError('O PDF precisa ter campos de formulário preenchíveis (AcroForm).')
        return doc,sorted(keys)
    except Exception:
        doc.close();raise

def pdf_template_keys(raw):
    try:doc,keys=open_template(raw)
    except TemplateError:raise
    except Exception:raise TemplateError('Não foi possível ler o formulário PDF.') from None
    doc.close();return keys

def fill_pdf(raw,values):
    doc,keys=open_template(raw)
    try:
        for page in doc:
            widgets=[(w.field_name,fitz.Rect(w.rect),w.field_label or '',w.text_fontsize,w.text_color) for w in page.widgets() or []]
            for key,rect,label,size,color in widgets:
                if key not in values:raise TemplateError('Campo não vinculado: '+key)
                text=str(values[key]).strip()
                if len(text)>3000:raise TemplateError('Texto muito longo no campo '+key)
                if label.startswith(MARK+' | '):
                    if not 5<=size<=18:raise TemplateError('Tamanho de fonte inválido no campo '+key)
                    try:render_original(page,key,rect,text,size,tuple(color or (0,0,0)))
                    except ValueError as e:raise TemplateError(str(e)) from None
                    continue
                # Do not let a PDF field overlap fixed clauses; fail if text cannot fit at readable size.
                for size in (11,10.5,10,9.5,9,8.5,8):
                    shape=page.new_shape()
                    remain=shape.insert_textbox(rect,text,fontname='tiro',fontsize=size,lineheight=1.14,color=(0,0,0))
                    if remain>=0:
                        shape.commit();break
                else:raise TemplateError('O texto não cabe no campo PDF '+key+'. Amplie o campo no modelo.')
            for w in list(page.widgets() or []):page.delete_widget(w)
        result=doc.tobytes(garbage=4,deflate=True)
        if len(result)>LIMIT:raise TemplateError('PDF preenchido acima de 5 MB.')
        return result
    finally:doc.close()
