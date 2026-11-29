"""Opt-in verified SQLite backup, separate directory. Never overwrites live database."""
from pathlib import Path
from datetime import datetime,timezone
import os,sqlite3,shutil,sys

def copy_verified(source:Path,dest:Path):
    if not source.is_file():raise ValueError('Banco de origem não encontrado.')
    if dest.exists() or source.resolve()==dest.resolve():raise ValueError('Destino deve ser novo; nunca sobrescreve o banco.')
    dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    try:
        with sqlite3.connect(str(source)) as a,sqlite3.connect(str(dest)) as b:
            a.backup(b)
            if b.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Banco de destino inválido.')
        if os.name!='nt':dest.chmod(0o600)
    except Exception:
        dest.unlink(missing_ok=True);raise
    return dest

def daily_backup(source:Path,root:Path,env:Path):
    day=datetime.now(timezone.utc).date().isoformat();folder=root/day
    if folder.exists():return False
    folder.mkdir(parents=True,mode=0o700)
    try:
        copy_verified(source,folder/'solarviewer.db')
        if env.is_file():
            shutil.copy2(env,folder/'.env')
            if os.name!='nt':(folder/'.env').chmod(0o600)
    except Exception:
        shutil.rmtree(folder);raise
    return True

def install(app,g):
    import asyncio,logging
    folder=os.getenv('SV_AUTO_BACKUP_DIR','').strip();root=g['ROOT'];url=g['DB_URL']
    if not folder:return
    if not url.startswith('sqlite:///') or url.startswith('sqlite:///:memory:'):
        logging.getLogger('solarviewer').warning('Backup V17 local suporta SQLite; PostgreSQL requer pg_dump.');return
    target=Path(folder).expanduser().resolve();source=Path(url[len('sqlite:///'):]).resolve();task=None
    if target==root.resolve() or root.resolve() in target.parents:
        logging.getLogger('solarviewer').warning('Configure SV_AUTO_BACKUP_DIR fora da pasta do CRM.');return
    async def loop():
        while True:
            try:await asyncio.to_thread(daily_backup,source,target,root/'.env')
            except Exception:logging.getLogger('solarviewer').error('Backup automático falhou; verifique a pasta e as permissões.')
            await asyncio.sleep(3600)
    @app.on_event('startup')
    async def start():
        nonlocal task
        task=asyncio.create_task(loop())
    @app.on_event('shutdown')
    async def stop():
        if task:task.cancel()

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('Uso: python backup_v17.py CAMINHO_BACKUP.db CAMINHO_NOVO_TESTE.db')
    copy_verified(Path(sys.argv[1]),Path(sys.argv[2]));print('Cópia de restauração verificada. Banco original não modificado.')
