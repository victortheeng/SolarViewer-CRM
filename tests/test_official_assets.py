"""A página oficial liga tudo que as telas novas precisam e nada do modo demonstração."""
import re
from pathlib import Path
STATIC = Path(__file__).resolve().parents[1] / 'static'
PAGES = ('index.html', 'acompanhar.html', 'quero.html', 'sair.html', 'usina.html', 'admin.html')


def test_every_linked_file_exists_and_after_sales_has_style():
    for page in PAGES:
        for ref in re.findall(r'(?:src|href)="/static/([^"?]+)', (STATIC / page).read_text(encoding='utf-8')):
            assert (STATIC / ref).is_file(), (page, ref)
    index = (STATIC / 'index.html').read_text(encoding='utf-8')
    for ref in ('pos-ui.js', 'fin-ui.js', 'growth-ui.js', 'growth-map.js', 'support-desk.js', 'eng-ui.js'):
        assert '/static/' + ref in index, ref
    bundle = (STATIC / 'css-bundle.txt').read_text(encoding='utf-8')
    built = (STATIC / 'crm.bundle.css').read_text(encoding='utf-8')
    assert '.pos-guide' in built and '.eng-guide' in built
    assert all(x in bundle for x in ('eng-pages.css', 'pos.css', 'fin-v900.css', 'growth.css', 'support-desk.css'))


def test_demo_mode_never_ships():
    assert not [p.name for p in STATIC.glob('*demo*')]
    for page in STATIC.glob('*.html'):
        assert not re.search(r'/static/[a-z-]*demo[a-z-]*\.js', page.read_text(encoding='utf-8')), page.name
