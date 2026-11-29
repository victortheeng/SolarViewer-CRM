"""Compatibility launcher: configure Groq, not paid OpenAI."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name('configurar_groq.py')),run_name='__main__')
