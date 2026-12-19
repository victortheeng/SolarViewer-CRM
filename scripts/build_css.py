"""V700 item 81: junta os CSS do CRM (static/index.html) em um arquivo só.

As camadas continuam em arquivos separados (fáceis de copiar para o original). Este script só
cola todas, na mesma ordem em que o index.html carregava, em static/crm.bundle.css, e troca as
<link> do index.html por uma. A ordem igual mantém a cascata idêntica.

Uso: python3 scripts/build_css.py   (rodar de novo depois de mudar qualquer CSS da lista)
"""
import hashlib, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parent.parent / 'static'
ORDER = ROOT / 'css-bundle.txt'
INDEX = ROOT / 'index.html'
OUT = ROOT / 'crm.bundle.css'
START, END = '<!--css-bundle-start-->', '<!--css-bundle-end-->'

files = [l.strip() for l in ORDER.read_text(encoding='utf-8').splitlines() if l.strip() and not l.startswith('#')]
parts, imports = [], []
IMPORT = re.compile(r"@import\s+url\(\s*['\"]?([^'\")]+)['\"]?\s*\)\s*;")
for name in files:
    css = (ROOT / name).read_text(encoding='utf-8')
    if re.search(r'@import', css) and name != files[0]:
        raise SystemExit(f'{name} tem @import: só o primeiro arquivo pode ter')
    # V730: o @import das fontes do Google sai do CSS e vira <link> no index.html, carregando junto com o CSS
    # (antes o navegador só descobria as fontes depois de baixar e ler o CSS inteiro). Só tem @font-face, então a ordem não importa.
    imports += IMPORT.findall(css)
    css = IMPORT.sub('', css)
    if '@import' in css:
        raise SystemExit(f'{name}: @import em formato desconhecido')
    parts.append(f'/* ===== {name} ===== */\n{css.rstrip()}\n')
bundle = '\n'.join(parts)
OUT.write_text(bundle, encoding='utf-8')
ver = hashlib.sha1(bundle.encode()).hexdigest()[:10]

html = INDEX.read_text(encoding='utf-8')
# V730: fontes locais usadas logo na primeira tela começam a baixar junto com o CSS
FONTS = ['outfit-latin-wght-normal.woff2']
head = ''
if imports:
    head += '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
for f in FONTS:
    if (ROOT / 'fonts' / f).exists() and f'/static/fonts/{f})' in bundle:
        head += f'<link rel="preload" href="/static/fonts/{f}" as="font" type="font/woff2" crossorigin>'
head += ''.join(f'<link rel="stylesheet" href="{u}">' for u in imports)
link = f'{START}{head}<link rel="stylesheet" href="/static/crm.bundle.css?v={ver}">{END}'
if START in html:
    html = re.sub(re.escape(START) + '.*?' + re.escape(END), link, html, flags=re.S)
else:
    links = re.findall(r'<link rel="stylesheet" href="/static/[^"]+"/?>', html)
    names = [re.search(r'/static/([^"?]+)', l).group(1) for l in links]
    if names != files:
        raise SystemExit('a lista css-bundle.txt não bate com as <link> do index.html')
    first = html.index(links[0])
    html = html[:first] + link + html[first + len(links[0]):]
    for l in links[1:]:
        html = html.replace(l, '', 1)
INDEX.write_text(html, encoding='utf-8')
print(f'{len(files)} arquivos, {len(bundle)//1024} KB, v={ver}')
