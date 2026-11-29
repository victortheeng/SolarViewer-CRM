"""Consistent online SQLite backup, no cloud transfer. Keep archive and .env private."""
from pathlib import Path
from datetime import datetime
import sqlite3,os,shutil
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parent
conf=dotenv_values(ROOT/'.env');url=conf.get('DATABASE_URL') or 'sqlite:///./solarviewer.db'
if not url.startswith('sqlite:///'):raise SystemExit('Use pg_dump para PostgreSQL; este script é somente SQLite.')
source=Path(url[len('sqlite:///'):]);source=source if source.is_absolute() else ROOT/source
if not source.is_file():raise SystemExit('Banco não encontrado. Inicie o sistema antes.')
folder=ROOT/'backups'/datetime.now().strftime('%Y%m%d-%H%M%S-%f');folder.mkdir(parents=True,mode=0o700)
with sqlite3.connect(str(source)) as src,sqlite3.connect(str(folder/'solarviewer.db')) as dest:
    src.backup(dest)
    if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise SystemExit('Backup não passou na verificação de integridade.')
if (ROOT/'.env').exists():shutil.copy2(ROOT/'.env',folder/'.env')
print('Backup verificado em:',folder,'\nContém dados privados e chaves. Proteja e copie para um armazenamento seguro.')
