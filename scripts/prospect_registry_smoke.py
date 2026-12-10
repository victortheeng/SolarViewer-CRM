"""Opt-in live smoke test of free public data sources. No secret or contact data logged."""
import httpx
from prospect_registry import BASE,municipality_code,items,company,enrich_batch
from prospecting import Radar,score
def main():
    with httpx.Client(timeout=20,follow_redirects=False) as c:
        r=c.get(BASE+'/api/v1/municipios',params={'uf':'PE'})
        print('Registry municipality HTTP',r.status_code,flush=True)
        r.raise_for_status()
        code=municipality_code(r.json(),'Paulista')
        if not code:
            obj=r.json();print('Municipality structure:',str(obj)[:1600],flush=True)
            raise RuntimeError('Municipality response incompatible')
        r=c.get(BASE+'/api/v1/filtro',params={'uf':'PE','municipio':code,'cnae':'4711302','limite':10})
        print('Registry filter HTTP',r.status_code,flush=True)
        if r.status_code==410:
            print('::warning::Olho CNPJ retired its company-search endpoint (HTTP 410). Live company lookup is unavailable; fallback behavior is covered by test_retired_registry_falls_back_without_fabricating_records. No live registry lookup was validated.',flush=True)
            return
        r.raise_for_status()
        q=Radar(city='Paulista',uf='PE',segment='Supermercados')
        candidates=[company(x,q,score,active_filter=True,municipality=code) for x in items(r.json())]
        count=sum(x is not None for x in candidates)
        print('Registry accepted company records:',count,flush=True)
        if count<1:
            obj=r.json();print('Filter example locality/CNAE:', [(x.get('uf'),x.get('municipio'),x.get('cnae')) for x in items(obj)[:1] if isinstance(x,dict)],flush=True)
            print('Filter structure:', list(obj) if isinstance(obj,dict) else type(obj).__name__, 'first row keys:',list(items(obj)[0]) if items(obj) and isinstance(items(obj)[0],dict) else [],flush=True)
            raise RuntimeError('No compatible active company records returned')
        valid=[x for x in candidates if x][:10]
        r=c.post(BASE+'/api/v1/lote',json={'cnpjs':[x['cnpj'] for x in valid]})
        print('Registry batch HTTP',r.status_code,flush=True)
        r.raise_for_status()
        obj=r.json();enrich_batch(valid,obj,q,score)
        matched=sum(bool(x.get('registryBatchChecked')) for x in valid)
        if items(obj) and isinstance(items(obj)[0],dict):
            d=items(obj)[0].get('dados') or {};print('Registry full row keys:',sorted(d.keys()),flush=True)
        print('Registry batch matched:',matched,'phone fields:',sum(bool(x['phone']) for x in valid),'email fields:',sum(bool(x['email']) for x in valid),flush=True)
        if not matched:
            print('Batch shape:',list(obj) if isinstance(obj,dict) else type(obj).__name__,flush=True)
            records=items(obj)
            print('Batch row keys:',list(records[0]) if records and isinstance(records[0],dict) else [],flush=True)
            raise RuntimeError('Batch response incompatible')
        # Real read-only compatibility checks, no contact values or secrets logged.
        n=valid[0]['cnpj']
        from prospect_registry import contact_fields,open_cnpj_record
        for source,url in [('BrasilAPI','https://brasilapi.com.br/api/cnpj/v1/'+n),('OpenCNPJ','https://api.opencnpj.com.br/cnpj/'+n)]:
            try:
                resp=c.get(url)
                print(source,'HTTP',resp.status_code,flush=True)
                if resp.status_code==200:
                    record=resp.json()
                    if source=='OpenCNPJ':record=open_cnpj_record(record)
                    f=contact_fields(record)
                    print(source,'CNPJ match',str(record.get('cnpj'))==n,'phone available',bool(f['phone']),'generic email available',bool(f['email']),flush=True)
            except httpx.HTTPError:
                print(source,'temporarily unavailable',flush=True)
if __name__=='__main__':main()
