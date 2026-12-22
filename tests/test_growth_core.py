import shutil, subprocess
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_growth_core_rules():
    if not shutil.which('node'):
        pytest.skip('node indisponível')
    r = subprocess.run(['node', str(ROOT / 'tests' / 'growth_core_check.js')], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
