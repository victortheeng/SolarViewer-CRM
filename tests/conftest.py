import os,tempfile,atexit,shutil,sys
from pathlib import Path
# Never use a real database, even if an old .env was copied. Override for this pytest process.
root=tempfile.mkdtemp(prefix='solarviewer-v5-test-')
os.environ['DATABASE_URL']='sqlite:///'+str(Path(root)/'test.db').replace('\\','/')
os.environ['COOKIE_SECURE']='false'
os.environ['SV_PRODUCTION_MODE']='false'
atexit.register(shutil.rmtree,root,ignore_errors=True)
sys.path.insert(0,str(Path(__file__).parents[1]))
