"""Production-only frontend guards: no demo auth or stale service worker."""
from pathlib import Path
import hashlib,re
ROOT=Path(__file__).resolve().parents[1]/'static'

def test_production_glass_assets():
    index=(ROOT/'index.html').read_text()
    assert 'demo-mode' not in index and 'crm2.' not in index
    assert not (ROOT/'demo-mode.js').exists() and not (ROOT/'demo-fixtures.json').exists()
    assert 'serviceWorker.register' not in (ROOT/'fx-v700.js').read_text()
    for path in ('index.html','admin.html','client17.html','portal.html','quote.html'):
        html=(ROOT/path).read_text()
        for asset in re.findall(r'(?:src|href)="(/static/[^"?]+)',html):
            assert (ROOT/asset.removeprefix('/static/')).is_file(), (path,asset)

def test_css_bundle_matches_manifest_and_version():
    files=[l.strip() for l in (ROOT/'css-bundle.txt').read_text().splitlines() if l.strip() and not l.startswith('#')]
    chunks=[]
    for path in files:
        source=(ROOT/path).read_text()
        source=re.sub(r"@import\s+url\(\s*['\"]?([^'\")]+)['\"]?\s*\)\s*;",'',source)
        chunks.append(f'/* ===== {path} ===== */\n{source.rstrip()}\n')
    bundle='\n'.join(chunks)
    assert (ROOT/'crm.bundle.css').read_text()==bundle
    assert f'crm.bundle.css?v={hashlib.sha1(bundle.encode()).hexdigest()[:10]}' in (ROOT/'index.html').read_text()
