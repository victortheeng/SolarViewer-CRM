"""V21: assisted quotation, local bill reading and explicitly sourced calculations."""
import base64, binascii, calendar, csv, io, json, math, re, subprocess, sys, tempfile, time, unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update, Column, String, Text, Integer, DateTime
from sqlalchemy.exc import IntegrityError
import hashlib
import httpx

MONTHS=('JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC')
POWER_URL='https://power.larc.nasa.gov/api/temporal/climatology/point'
NOTICE='Estimativa preliminar. Não é projeto elétrico, cotação bancária nem garantia de geração/economia.'
class Input(BaseModel):
    model_config=ConfigDict(allow_inf_nan=False,extra='forbid')
class BillText(Input):
    text:str=Field(min_length=1,max_length=40000)
class BillFile(Input):
    fileType:str=Field(pattern='^(pdf|image)$')
    content:str=Field(min_length=4,max_length=6990512)
class Location(Input):
    latitude:float=Field(ge=-90,le=90)
    longitude:float=Field(ge=-180,le=180)
class Kit(Input):
    kwp:float=Field(gt=0,le=1000)
    minRatio:float=Field(default=1,ge=.7,le=1.8)
    maxRatio:float=Field(default=1.35,ge=.7,le=1.8)
    includeDemo:bool=True
    systemType:str=Field(default="On-grid",pattern="^(On-grid|Off-grid / Híbrido|Off-grid|Híbrido)$")
class Stock(Input):
    delta:int=Field(ge=-1000000,le=1000000)
    reason:str=Field(min_length=3,max_length=250)
    requestId:str=Field(min_length=16,max_length=100)
class Finance(Input):
    investment:float=Field(gt=0,le=1e8)
    downPayment:float=Field(default=0,ge=0,le=1e8)
    months:int=Field(default=60,ge=1,le=240)
    monthlyInterestPct:float=Field(default=1.5,ge=0,le=10)
    monthlySavings:float=Field(default=0,ge=0,le=1e7)
    years:int=Field(default=25,ge=1,le=30)
    tariffGrowthPct:float=Field(default=0,ge=-10,le=20)
    degradationPct:float=Field(default=.5,ge=0,le=5)
    annualMaintenance:float=Field(default=0,ge=0,le=1e7)

def plain(s):return ''.join(c for c in unicodedata.normalize('NFD',str(s)) if unicodedata.category(c)!='Mn').casefold()
def br_number(s):
    s=s.strip();return float(s.replace('.','').replace(',','.')) if ',' in s else float(s)
def money(v):return float(Decimal(str(v)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
def bill_candidates(text):
    # Explicit labels only. Ambiguity is presented to the user, never resolved silently.
    out={'consumption':[],'cep':[],'tariff':[],'name':[],'address':[],'utility':[]}
    def add(k,v):
        if v not in out[k] and len(out[k])<8:out[k].append(v)
    for line in text.splitlines()[:2000]:
        line=line.strip();s=plain(line)
        m=re.search(r'\bconsumo\s+(?:faturado|atual|do mes|mensal)\s*(?:\(\s*kwh\s*\)\s*[:=]?\s*([\d.,]+)|[:=]?\s*([\d.,]+)\s*kwh\b)',s)
        if m:
            try:
                raw=m[1] or m[2];n=br_number(raw);
                if 0<n<=1e7:add('consumption',n)
                if re.fullmatch(r'\d{1,3}(?:\.\d{3})+',raw):
                    grouped=float(raw.replace('.',''))
                    if 0<grouped<=1e7:add('consumption',grouped)
            except ValueError:pass
        for m in re.finditer(r'\bcep\s*[:=-]?\s*(\d{5})-?(\d{3})\b',s):add('cep',m[1]+m[2])
        m=re.search(r'\btarifa\s+(?:unitaria|de referencia)\s*(?:\(r\$/kwh\))?\s*[:=]?\s*(?:r\$\s*)?([\d.,]+)',s)
        if m:
            try:
                n=br_number(m[1]);
                if 0<n<=100:add('tariff',n)
            except ValueError:pass
        for k,p in [('name',r'^(?:titular|nome do cliente|cliente)\s*:\s*(.+)$'),('address',r'^(?:endereco|endereco da unidade)\s*:\s*(.+)$'),('utility',r'^(?:distribuidora|concessionaria)\s*:\s*(.+)$')]:
            m=re.match(p,s)
            if m:
                val=line.split(':',1)[1].strip()[:250]
                if val:add(k,val)
    return out

@lru_cache(maxsize=512)
def fetch_power(lat,lon):
    with httpx.Client(timeout=15,follow_redirects=False) as c:
        r=c.get(POWER_URL,params={'parameters':'ALLSKY_SFC_SW_DWN','community':'RE','longitude':lon,'latitude':lat,'format':'JSON'})
        r.raise_for_status();return r.json()['properties']['parameter']['ALLSKY_SFC_SW_DWN']

def power_result(latitude,longitude):
    lat,lon=round(latitude,2),round(longitude,2)
    try:
        x=fetch_power(lat,lon);monthly=[float(x[m]) for m in MONTHS];annual=float(x['ANN'])
        if not all(math.isfinite(v) and 0<v<=12 for v in [annual,*monthly]):raise ValueError()
    except (httpx.HTTPError,KeyError,TypeError,ValueError,OverflowError):raise HTTPException(502,'NASA POWER indisponível ou sem dados válidos. Use HSP manual, sem substituir por valores fictícios.') from None
    return {'hsp':annual,'monthly':[{'month':i+1,'hsp':v} for i,v in enumerate(monthly)],'latitude':lat,'longitude':lon,'source':'NASA POWER / ALLSKY_SFC_SW_DWN (média climatológica horizontal, kWh/m²/dia)','notice':'Irradiação horizontal regional; não considera telhado, inclinação ou sombras. Confirme com o técnico.'}

def simulate(x):
    if x.downPayment>x.investment:raise HTTPException(422,'Entrada não pode exceder o investimento.')
    financed=x.investment-x.downPayment;r=x.monthlyInterestPct/100
    installment=money(financed*r/(-math.expm1(-x.months*math.log1p(r))) if r else financed/x.months)
    total=money(x.downPayment+installment*x.months)
    projection=[];acc=0;net=-x.downPayment;payback=None
    for year in range(1,x.years+1):
        savings=x.monthlySavings*12*((1+x.tariffGrowthPct/100)*(1-x.degradationPct/100))**(year-1)-x.annualMaintenance
        payments=installment*max(0,min(12,x.months-(year-1)*12));acc+=savings;net+=savings-payments
        if payback is None and acc>=x.investment and savings>0:payback=round(year-1+(x.investment-(acc-savings))/savings,2)
        projection.append({'year':year,'savings':money(savings),'payments':money(payments),'accumulatedSavings':money(acc),'net':money(net)})
    return {'financed':money(financed),'installment':installment,'totalPaid':total,'interest':money(total-x.investment),'paybackYears':payback,'projection':projection,'notice':'Tabela Price estimada; parcelas arredondadas, sem CET, IOF, tarifas ou seguros. Payback simples à vista; saldo projetado desconta entrada e parcelas. Premissas editáveis, sem garantia.'}

def install(app,g):
    ctx=g['context'];role=g['req_role'];Record=g['Record'];serial=g['serialize'];get=g['get_record'];root=g['ROOT']
    class StockMovement(g['Base']):
        __tablename__='v21_stock_movements'
        id=Column(String,primary_key=True);org_id=Column(String,index=True,nullable=False);equipment_id=Column(String,index=True,nullable=False);user_id=Column(String,nullable=False);delta=Column(Integer,nullable=False);before=Column(Integer,nullable=False);after=Column(Integer,nullable=False);reason=Column(Text,nullable=False);created=Column(DateTime,default=g['utc'])
    g['Base'].metadata.create_all(g['engine'])
    allowed={'owner','admin','manager','seller'}
    def commercial(c):role(c[1],allowed)
    @app.post('/api/v21/bill/text')
    def read_text(body:BillText,c=Depends(ctx)):
        commercial(c);return {'candidates':bill_candidates(body.text),'notice':'Campos candidatos; confira na conta original. Nada salvo automaticamente.'}
    @app.post('/api/v21/bill/file')
    def read_file(body:BillFile,req:Request,c=Depends(ctx)):
        commercial(c);g['throttle'](req,'bill-reader:'+c[1].id)
        try:raw=base64.b64decode(body.content,validate=True)
        except (ValueError,binascii.Error):raise HTTPException(422,'Arquivo inválido.') from None
        if not 0<len(raw)<=5*1024*1024:raise HTTPException(413,'Arquivo de até 5 MB.')
        # Worker with deadline: no external network, no persistence or raw-text logging.
        try:
            with tempfile.TemporaryDirectory(prefix='sv-bill-') as t:
                p=Path(t)/'bill';p.write_bytes(raw)
                result=subprocess.run([sys.executable,str(root/'bill_worker_v21.py'),body.fileType,str(p)],capture_output=True,timeout=30,check=False)
                if result.returncode!=0:raise HTTPException(422,'Não foi possível ler o arquivo. Tente um PDF ou uma foto nítida da primeira página da conta. Use o texto manual como alternativa.')
                text=result.stdout.decode('utf-8',errors='replace')[:40000]
        except subprocess.TimeoutExpired:raise HTTPException(422,'Leitura demorou demais; tente uma página ou cole o texto.') from None
        return {'candidates':bill_candidates(text),'notice':'Confira a conta original. Arquivo temporário descartado; nenhum dado enviado à IA externa.'}
    @app.get('/api/v21/municipality')
    def municipality(city:str,uf:str,c=Depends(ctx)):
        commercial(c)
        from municipios_v21 import find_city
        if not 1<=len(city)<=100 or len(uf)!=2:raise HTTPException(422,'Informe município e UF.')
        try:rows=find_city(city,uf)
        except (ValueError,KeyError,OSError):raise HTTPException(503,'Base de municípios inválida. Instale novamente.') from None
        if rows is None:raise HTTPException(503,'Base de municípios opcional não instalada. Execute baixar_municipios.bat ou informe coordenadas manualmente.')
        if len(rows)!=1:raise HTTPException(404,'Município não encontrado de forma única; informe as coordenadas.')
        return {**rows[0],'source':'Municípios Brasileiros (kelvins), coordenadas aproximadas do município'}
    @app.post('/api/v21/irradiance')
    def irradiance(body:Location,req:Request,c=Depends(ctx)):
        commercial(c)
        # Per-user process-local throttle. Round to a rough location, never send client name/address.
        g['throttle'](req,'nasa-power:'+c[1].id)
        return power_result(body.latitude,body.longitude)
    @app.post('/api/v21/kits/suggest')
    def kits(body:Kit,c=Depends(ctx)):
        commercial(c);d,u,_=c;role(u,{'owner','admin'})
        if body.minRatio>body.maxRatio:raise HTTPException(422,'Faixa CC/CA inválida.')
        g['read_kind']('equipment',u)
        from proposal_policy import allowed_brand
        excluded=g['sv_proposal_policy'](d,u.org_id).excludedBrands
        modules=[];inverters=[]
        for rec in d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind=='equipment').limit(1500)):
            p=serial(rec)
            if not allowed_brand(p,excluded):continue
            if not body.includeDemo and (str(p.get('sku','')).startswith('SV-DEMO-') or str(p.get('name','')).startswith('[DEMO]')):continue
            try:
                power=float(p['power']);price=float(p['price']);stock=float(p['stock'])
                if not all(math.isfinite(v) for v in (power,price,stock)) or power<=0 or price<0 or stock<1:continue
            except (KeyError,TypeError,ValueError):continue
            kind=plain(p.get('kind',''));p={**p,'power':power,'price':price,'stock':int(stock)}
            if ('modulo' in kind or 'painel' in kind) and power<=2000:modules.append(p)
            elif body.systemType=='Off-grid' and 'inversor' in kind and 'off grid' in plain(p.get('name','')+' '+p.get('model','')+' '+kind).replace('-',' '):inverters.append(p)
            elif body.systemType!='Off-grid' and 'inversor' in kind and 'off grid' not in plain(p.get('name','')+' '+p.get('model','')+' '+kind).replace('-',' ') and (('hibrid' in plain(p.get('name','')+' '+p.get('model','')+' '+kind)) == (body.systemType in ('Off-grid / Híbrido','Híbrido'))):inverters.append(p)
        best=[]
        for m in modules:
            n=math.ceil(body.kwp*1000/m['power']-1e-9);dc=n*m['power']/1000
            if not 1<=n<=min(m['stock'],10000):continue
            for inv in inverters:
                ratio=dc*1000/inv['power']
                if not body.minRatio<=ratio<=body.maxRatio:continue
                cost=money(n*m['price']+inv['price']);best.append({'items':[{'equipmentId':m['id'],'quantity':n},{'equipmentId':inv['id'],'quantity':1}],'module':m['name'],'inverter':inv['name'],'kwp':round(dc,3),'ratio':round(ratio,3),'equipmentTotal':cost,'demo':any(str(p.get('sku','')).startswith('SV-DEMO-') or str(p.get('name','')).startswith('[DEMO]') for p in (m,inv))})
                if len(best)>64:best=sorted(best,key=lambda x:(x['equipmentTotal'],abs(x['kwp']-body.kwp)))[:8]
        best.sort(key=lambda x:(x['equipmentTotal'],abs(x['kwp']-body.kwp)))
        return {'options':best[:8],'source':'Catálogo local, estoque não reservado','notice':'Pré-seleção apenas por potência CC/CA e estoque. Não verifica tensão, corrente, MPPT, strings, rede, proteções, estrutura ou normas. Acrescente acessórios manualmente e valide com engenheiro.'}
    @app.get('/api/v21/stock/{rid}')
    def stock_history(rid:str,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});get(d,u.org_id,'equipment',rid)
        return [{'delta':m.delta,'before':m.before,'after':m.after,'reason':m.reason,'at':m.created.isoformat()+'Z'} for m in d.scalars(select(StockMovement).where(StockMovement.org_id==u.org_id,StockMovement.equipment_id==rid).order_by(StockMovement.created.desc()).limit(100))]
    @app.post('/api/v21/stock/{rid}')
    def stock_adjust(rid:str,body:Stock,c=Depends(ctx)):
        d,u,_=c;role(u,{'owner','admin','manager'});r=get(d,u.org_id,'equipment',rid)
        if not body.delta or len(body.reason.strip())<3:raise HTTPException(422,'Informe quantidade diferente de zero e motivo.')
        key=hashlib.sha256((u.org_id+':'+u.id+':'+body.requestId).encode()).hexdigest()
        old=d.get(StockMovement,key)
        if old:
            if old.equipment_id!=rid or old.delta!=body.delta or old.reason!=body.reason.strip():raise HTTPException(409,'Solicitação já utilizada com outros dados.')
            return {'stock':old.after,'replayed':True}
        previous=r.body;x=json.loads(previous)
        try:
            value=float(x['stock']);before=int(value)
            if value!=before or before<0:raise ValueError()
        except (ValueError,KeyError,TypeError,OverflowError):raise HTTPException(422,'Cadastre primeiro um saldo de estoque válido.') from None
        after=before+body.delta
        if not 0<=after<=1000000000:raise HTTPException(422,'Movimento deixaria estoque inválido.')
        x['stock']=after
        # Compare-and-swap: no lost update through this endpoint. Conflicting edit is rejected.
        if d.execute(update(Record).where(Record.id==rid,Record.org_id==u.org_id,Record.body==previous).values(body=json.dumps(x,ensure_ascii=False),updated=g['utc']())).rowcount!=1:
            d.rollback();raise HTTPException(409,'Estoque alterado simultaneamente. Atualize e tente novamente.')
        d.add(StockMovement(id=key,org_id=u.org_id,equipment_id=rid,user_id=u.id,delta=body.delta,before=before,after=after,reason=body.reason.strip()))
        g['add_audit'](d,u,u.org_id,'stock.adjust',{'equipmentId':rid,'delta':body.delta,'before':before,'after':after})
        try:d.commit()
        except IntegrityError:d.rollback();raise HTTPException(409,'Solicitação concorrente. Atualize o estoque.') from None
        return {'stock':after,'replayed':False}
    @app.post('/api/v21/finance/simulate')
    def finance(body:Finance,c=Depends(ctx)):
        commercial(c);return simulate(body)
    def report_data(c,start,end,seller):
        commercial(c);d,u,_=c
        if start>end or (end-start).days>3660:raise HTTPException(422,'Intervalo inválido (máximo 10 anos).')
        leads=[];quotes=[];transactions=[];lead_owners={}
        rows=d.scalars(select(Record).where(Record.org_id==u.org_id,Record.kind.in_(['leads','proposals']+(['transactions'] if g['module_enabled'](d,u.org_id,'transactions') else [])))).all()
        for r in rows:
            if r.kind=='leads':lead_owners[r.id]=serial(r).get('owner','')
        for r in rows:
            if not start<=(r.created-timedelta(hours=3)).date()<=end:continue  # gravado em UTC, filtrado no horário de Brasília
            x=serial(r)
            owner=x.get('owner','') if r.kind=='leads' else lead_owners.get(x.get('leadId'),'')
            if seller and owner!=seller:continue
            if r.kind=='leads':leads.append(x)
            elif r.kind=='proposals':quotes.append(x)
            elif u.role in {'owner','admin','manager'}:transactions.append(x)
        wins=sum(x.get('stage') in ('Fechado','Ganho','Venda fechada') for x in leads)
        return {'start':str(start),'end':str(end),'seller':seller,'leads':len(leads),'wins':wins,'conversion':round(100*wins/len(leads),1) if leads else 0,'proposals':len(quotes),'approved':sum(x.get('status')=='Aprovada' for x in quotes),'finance':g['cashflow'](transactions) if u.role in {'owner','admin','manager'} and g['module_enabled'](d,u.org_id,'transactions') else None,'notice':'Coorte pela data de criação UTC, com situação atual dos registros; não representa vendas ou pagamentos ocorridos no período. Filtro vendedor usa responsável atual do lead vinculado.'}
    @app.get('/api/v21/report')
    def report(start:date,end:date,seller:str='',c=Depends(ctx)):
        return report_data(c,start,end,seller[:100])
    @app.get('/api/v21/report/export')
    def report_export(start:date,end:date,seller:str='',format:str='xlsx',c=Depends(ctx)):
        x=report_data(c,start,end,seller[:100]);rows=[('Início',x['start']),('Fim',x['end']),('Responsável',x['seller'] or 'Todos'),('Leads',x['leads']),('Fechados',x['wins']),('Conversão (%)',x['conversion']),('Propostas',x['proposals']),('Aprovadas',x['approved'])]
        if x['finance']:rows.extend((k,x['finance'].get(k,0)) for k in ('financeIn','financeOut','financePendingIn','financePendingOut'))
        rows.append(('Metodologia',x['notice']));buf=io.BytesIO()
        if format=='xlsx':
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            w=Workbook();s=w.active;s.title='Relatório SolarViewer';s.append(['Indicador','Valor'])
            for key,value in rows:
                # Prevent formula interpretation in exported user-controlled strings.
                s.append([key,"'"+value if isinstance(value,str) and value[:1] in ('=','+','-','@','\t','\r') else value])
            for cell in s[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='6940B6')
            s.column_dimensions['A'].width=32;s.column_dimensions['B'].width=75;s.freeze_panes='A2';w.save(buf);mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        elif format=='pdf':
            from reportlab.pdfgen.canvas import Canvas
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.utils import simpleSplit
            cv=Canvas(buf,pagesize=A4);cv.setTitle('Relatório SolarViewer');cv.setFont('Helvetica-Bold',19);cv.drawString(42,790,'SolarViewer | Relatório do período');y=750
            for k,v in rows:
                cv.setFont('Helvetica-Bold',10);cv.drawString(42,y,k);y-=15;cv.setFont('Helvetica',10)
                for line in simpleSplit(str(v),'Helvetica',10,500):cv.drawString(42,y,line);y-=13
                y-=7
            cv.save();mime='application/pdf'
        else:raise HTTPException(422,'Formato inválido.')
        return Response(buf.getvalue(),media_type=mime,headers={'Content-Disposition':f'attachment; filename="solarviewer-relatorio.{format}"'})
