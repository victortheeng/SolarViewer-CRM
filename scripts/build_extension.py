"""Empacota extensao-solfacil/ em static/extensao-solfacil.zip (o CRM oferece esse arquivo para baixar).

Uso: python3 scripts/build_extension.py   (rodar de novo depois de mudar a extensão)
"""
import pathlib, zipfile
ROOT = pathlib.Path(__file__).resolve().parent.parent
def build(out):
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in sorted((ROOT / 'extensao-solfacil').iterdir()):
            z.writestr(zipfile.ZipInfo('extensao-solfacil/' + p.name, (2027, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)
if __name__ == '__main__':
    build(ROOT / 'static' / 'extensao-solfacil.zip')
