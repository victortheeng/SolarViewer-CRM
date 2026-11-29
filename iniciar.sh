#!/usr/bin/env sh
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 configurar_local.py
printf 'Abra no navegador: http://127.0.0.1:8000\n'
python3 -m uvicorn server:app --host 127.0.0.1 --port 8000
