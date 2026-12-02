"""Quote-only supplier XLSX import, with strict headers and bounded parsing."""
import io, json, math, re, unicodedata, zipfile, uuid
from decimal import Decimal, InvalidOperation
from fastapi import Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import Column, String, Text
from openpyxl import load_workbook, Workbook

def norm(x):
    return re.sub(r'[^a-z0-9]','',unicodedata.normalize('NFKD',str(x or '')).encode('ascii','ignore').decode().lower())
ALIASES={'name':{'produto','descricao','material','equipamento','item','nome'},'quantity':{'quantidade','qtd','qtde'},'price':{'precounitario','valorunitario','unitario','preco'},'total':{'valortotal','totalitem','total'},'kind':{'tipo','categoria'},'power':{'potenciaw','potenciawp','potencia','wp'},'brand':{'marca'},'model':{'modelo'}}
def number(value):
    if isinstance(value,bool):raise ValueError()
    if isinstance(value,str):
        value=value.replace('R$','').replace(' ','')
        if ',' in value:value=value.replace('.','').replace(',','.')
    d=Decimal(str(value))
    if not d.is_finite():raise ValueError()
    return d
def parse(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if len(infos)>500 or sum(x.file_size for x in infos)>30_000_000:raise ValueError()
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            ws=wb.active;rows=ws.iter_rows(min_row=1,max_row=min(ws.max_row or 500,500),max_col=40,values_only=True);header=None;items=[]
            for line,row in enumerate(rows,1):
                if header is None:
                    found={k:i for i,x in enumerate(row) for k,aliases in ALIASES.items() if norm(x) in aliases}
                    if {'name','quantity'}<=found.keys() and ('price'in found or 'total'in found):header=found
                    if line>=25 and header is None:raise ValueError('Cabeçalho não encontrado. Use Produto, Quantidade e Preço unitário (ou Valor total).')
                    continue
                val=lambda k:row[header[k]] if k in header else None
                if not any(x is not None and str(x).strip() for x in row):continue
                name=str(val('name') or '').strip()
                if norm(name) in {'total','subtotal','totalgeral','frete'} and not val('quantity'):continue
                if not name:raise ValueError('Linha '+str(line)+': descrição ausente.')
                q=number(val('quantity'));price=number(val('price')) if val('price') is not None else number(val('total'))/q
                power=number(val('power')) if val('power') not in (None,'') else Decimal(0)
                if q!=int(q) or not 1<=q<=10000 or not 0<price<=100000000 or not 0<=power<=1000000:raise ValueError('Linha '+str(line)+': quantidade, preço ou potência inválida.')
                kind=str(val('kind') or '').strip()
                if not kind:kind='Módulo' if any(t in norm(name) for t in ('modulo','painel','placasolar')) else 'Inversor' if 'inversor'in norm(name) else 'Acessório'
                if norm(kind) in {'modulo','painel','placa','placasolar'} and power<=0:raise ValueError('Linha '+str(line)+': informe a potência do módulo em W.')
                items.append({'id':'xls-'+uuid.uuid4().hex,'name':name[:250],'quantity':int(q),'price':float(price.quantize(Decimal('.01'))),'power':float(power),'kind':kind[:80],'brand':str(val('brand') or '')[:100],'model':str(val('model') or '')[:100],'stock':int(q),'supplier':'Planilha de fornecedor','source':'excel','hasPhoto':False})
                if len(items)>30:raise ValueError('Limite de 30 itens por proposta.')
            if not header or not items:raise ValueError('Nenhum material encontrado.')
            return items
        finally:wb.close()
    except (ValueError,InvalidOperation,ZeroDivisionError,TypeError,zipfile.BadZipFile,KeyError,OSError,OverflowError) as e:raise HTTPException(422,str(e)[:200] if isinstance(e,ValueError) and str(e) else 'Planilha inválida. Use o modelo XLSX.') from None
def install(app,g):
    class Imported(g['Base']):
        __tablename__='sv272_quote_excel_items'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);body=Column(Text,nullable=False)
    g['Base'].metadata.create_all(g['engine'])
    ctx=g['context'];allowed={'owner','admin','manager','seller'}
    def item(d,oid,rid):
        x=d.get(Imported,rid)
        if not x or x.org_id!=oid:raise HTTPException(404,'Material importado não encontrado.')
        data=json.loads(x.body)
        if not g['sv_catalog_allowed'](d,oid,data):raise HTTPException(422,'Equipamento de marca não autorizada pela empresa.')
        return data
    g['sv272_excel_item']=item
    @app.get('/api/sv272/excel/template')
    def template(c=Depends(ctx)):
        g['req_role'](c[1],allowed);wb=Workbook();ws=wb.active;ws.append(['Produto','Quantidade','Preço unitário','Tipo','Potência W','Marca','Modelo']);out=io.BytesIO();wb.save(out);wb.close();return Response(out.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="modelo-materiais.xlsx"'})
    @app.post('/api/sv272/excel')
    async def upload(file:UploadFile=File(...),c=Depends(ctx)):
        d,u,_=c;g['req_role'](u,{'owner','admin'});raw=await file.read(2_000_001)
        if len(raw)>2_000_000:raise HTTPException(413,'Planilha até 2 MB.')
        items=parse(raw)
        if any(not g['sv_catalog_allowed'](d,u.org_id,x) for x in items):raise HTTPException(422,'A planilha contém marca não autorizada pela empresa.')
        for x in items:d.add(Imported(id=x['id'],org_id=u.org_id,body=json.dumps(x,ensure_ascii=False)))
        g['add_audit'](d,u,u.org_id,'quote.excel_import',{'count':len(items)});d.commit();return items
    @app.get('/api/sv272/excel/{rid}')
    def get_item(rid:str,c=Depends(ctx)):
        d,u,_=c;g['req_role'](u,allowed);x=item(d,u.org_id,rid);return x if g['sv351_can_cost'](u) else g['sv351_redact'](x,True)
