"""Optional public municipality dataset. No user or customer data sent to provider."""
import csv, io, os, tempfile, unicodedata
from pathlib import Path
import httpx
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
URL='https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/csv/municipios.csv'
UF=dict(zip('11 12 13 14 15 16 17 21 22 23 24 25 26 27 28 29 31 32 33 35 41 42 43 50 51 52 53'.split(),'RO AC AM RR PA AP TO MA PI CE RN PB PE AL SE BA MG ES RJ SP PR SC RS MS MT GO DF'.split()))
def norm(x):return ''.join(c for c in unicodedata.normalize('NFD',str(x)) if unicodedata.category(c)!='Mn').casefold().strip()
def read_rows(raw):
    out=[]
    for r in csv.DictReader(io.StringIO(raw.lstrip('\ufeff'))):
        lat,lon=float(r['latitude']),float(r['longitude']);uf=UF.get(r['codigo_uf'])
        if not uf or not -35<=lat<=6 or not -75<=lon<=-28 or not r['nome'].strip():raise ValueError('Dados fora do formato esperado.')
        out.append({'city':r['nome'],'uf':uf,'latitude':lat,'longitude':lon,'id':str(r.get('codigo_ibge') or '')})
    return out

@lru_cache(maxsize=4)
def _cached_rows(path,mtime,size):
    return read_rows(Path(path).read_text(encoding='utf-8-sig'))
def load_rows(path=None):
    p=path or ROOT/'data'/'municipios.csv'
    if not p.is_file():return None
    stat=p.stat()
    if stat.st_size>3_000_000:raise ValueError('Base muito grande.')
    return _cached_rows(str(p.resolve()),stat.st_mtime_ns,stat.st_size)
def find_city(city,uf,path=None):
    rows=load_rows(path)
    return None if rows is None else [r for r in rows if norm(r['city'])==norm(city) and r['uf']==uf.upper()]

def download():
    # Download only when explicitly run by administrator. Keep source license in repository docs.
    with httpx.Client(timeout=25,follow_redirects=False) as c:
        with c.stream('GET',URL) as r:
            r.raise_for_status();buf=bytearray()
            for chunk in r.iter_bytes():
                buf.extend(chunk)
                if len(buf)>3_000_000:raise ValueError('Arquivo maior que o esperado.')
    rows=read_rows(buf.decode('utf-8-sig'))
    if not 5000<=len(rows)<=6000:raise ValueError('Quantidade de municípios inesperada.')
    dst=ROOT/'data'/'municipios.csv';dst.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as f:f.write(buf);temp=Path(f.name)
    try:os.replace(temp,dst)
    finally:temp.unlink(missing_ok=True)
    print(f'{len(rows)} municípios instalados. Reinicie o CRM se necessário.')
if __name__=='__main__':
    try:download()
    except Exception:raise SystemExit('Não foi possível baixar/validar a base pública. Verifique a internet; a entrada de coordenadas manuais continua disponível.')
