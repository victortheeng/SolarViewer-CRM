"""Synthetic sequential benchmark; never touches an existing DB. Not a concurrent load test.
Usage: python tests/benchmark_v22.py [path-to-project]
"""
import json, os, sys, tempfile, time, statistics, uuid
from pathlib import Path
from datetime import timedelta
from fastapi.testclient import TestClient
project=Path(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parents[1]).resolve()
with tempfile.TemporaryDirectory(prefix='sv-benchmark-') as tmp:
 os.environ['DATABASE_URL']='sqlite:///'+str(Path(tmp)/'benchmark.db').replace('\\','/');os.environ['COOKIE_SECURE']='false';os.environ['SV_AUTO_BACKUP_DIR']='';sys.path.insert(0,str(project));import server
 with server.SessionLocal() as d:
  o=server.Org(name='Benchmark',slug='benchmark',plan='starter');d.add(o);d.flush();oid=o.id
  d.add(server.User(org_id=oid,name='Teste',email='bench@example.invalid',password=server.PH.hash('Benchmark-ficticio-123!'),role='owner'));d.add(server.ManualSubscription(org_id=oid,plan='starter',status='ACTIVE',valid_until=(server.utc().date()+timedelta(days=30)).isoformat()));d.commit()
 c=TestClient(server.app);r=c.post('/api/auth/login',json={'email':'bench@example.invalid','password':'Benchmark-ficticio-123!'});assert r.status_code==200,r.text
 def timed(url):
  times=[];last=None
  for _ in range(4):
   t=time.perf_counter();last=c.get(url);times.append((time.perf_counter()-t)*1000);assert last.status_code==200,last.text
  return round(statistics.median(times[1:]),2),last.json()
 old=0
 for count in (100,1000,10000,50000):
  with server.engine.begin() as cn:
   for start in range(old,count,1000):
    batch=[]
    for i in range(start,min(start+1000,count)):
     when=server.utc() if i else server.utc()-timedelta(days=100)
     batch.append(dict(id=str(uuid.uuid4()),org_id=oid,kind='leads',body=json.dumps({'name':'Registro especial antigo' if i==0 else f'Cliente {i:06d}','stage':'Novo lead','city':'Recife','value':1000}),created=when,updated=when))
     batch.append(dict(id=str(uuid.uuid4()),org_id=oid,kind='equipment',body=json.dumps({'name':f'Produto {i:06d}','kind':'Módulo','price':100,'stock':10,'description':'A'*500}),created=when,updated=when))
    cn.execute(server.Record.__table__.insert(),batch)
  old=count
  dash,body=timed('/api/dashboard');assert body['leads']==count
  listing,_=timed('/api/r/leads?limit=100')
  search,body=timed('/api/search?q=registro%20especial%20antigo')
  print(json.dumps({'leads':count,'records':count*2,'dashboardMs':dash,'list100Ms':listing,'searchOldMs':search,'foundOld':len(body['results'])==1}),flush=True)
